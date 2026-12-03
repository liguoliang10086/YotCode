"""供应商抽象层：统一的流式事件、重试与错误转换。

上层 Agent 只认识四种事件：
  TextDelta     一段正文增量
  ThinkingDelta 一段思考/推理增量
  ToolUseReady  一个完整的工具调用（参数已拼好 JSON）
  TurnDone      本轮结束，带完整内容、usage 和 stop_reason

具体供应商负责把自家 SSE 协议翻译成这些事件。网络错误、429、5xx 在
stream() 里统一重试；一旦已经输出过内容就不再重试，避免 UI 出现重复文本。

Java 背景速览（本文件常见写法）
--------------------------------
* ``ABC`` + ``@abstractmethod``：抽象基类 + 抽象方法，等价于 Java 的 abstract class
  和 abstract 方法；子类必须实现，否则不能实例化。
* ``@dataclass``：自动生成构造器，类似 Lombok @Data。
* ``AsyncIterator[StreamEvent]``：类型提示“异步迭代器”，可以 ``async for`` 遍历；
  Java 里类似 CompletionStage 流，但 Python 语法更直接。
* ``Union[A, B, C]``：类型提示“多种类型之一”；新版 Python 可以写 ``A | B | C``。
* ``ClassVar``：类型提示“这是类变量，不是实例字段”，类似 Java 的 static 字段。
* ``ContextVar``：上下文变量，异步任务各自有独立值；类似 Java 的 ThreadLocal，
  但适配 async 并发。
* ``yield``：生成器，函数可以多次“吐出”值；Java 里要自己实现 Iterator。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
from abc import ABC, abstractmethod  # 从指定模块导入名称（相对导入时点号表示当前包）
from contextvars import ContextVar  # 从指定模块导入名称（相对导入时点号表示当前包）
from dataclasses import dataclass  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any, AsyncIterator, ClassVar, Union  # 从指定模块导入名称（相对导入时点号表示当前包）

import httpx  # 导入 httpx 模块，之后可以用 模块名.功能 调用

from ..types import Message, ToolUseBlock, Usage  # 从指定模块导入名称（相对导入时点号表示当前包）


# --------------------------------------------------------------------------
# events —— 供应商和 Agent 之间的"通用语言"
# --------------------------------------------------------------------------
# 每家大模型 API 返回的流式数据格式都不一样。这里定义了 4 种统一事件，
# anthropic.py / openai_compat.py 负责把自家格式翻译过来，Agent 只认这 4 种。
@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class TextDelta:  # 定义类 TextDelta
    text: str  # 一小段正文（模型一个字一个字吐出来的）


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ThinkingDelta:  # 定义类 ThinkingDelta
    text: str  # 一小段"思考过程"（部分模型支持）


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ToolUseReady:  # 定义类 ToolUseReady
    block: ToolUseBlock  # 一个拼装好的工具调用（参数 JSON 已完整）


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class TurnDone:  # 定义类 TurnDone
    content: list[Any]   # 本轮完整内容块列表
    usage: Usage         # 用了多少 token
    stop_reason: str     # 为什么停（正常结束/工具调用/超长等）


# Union 表示 StreamEvent 可以是上面 4 种里的任意一种
StreamEvent = Union[TextDelta, ThinkingDelta, ToolUseReady, TurnDone]  # 给变量 StreamEvent 赋值；冒号后面是类型提示，不强制检查


class ModelError(Exception):  # 定义类 ModelError，继承 Exception
    def __init__(self, message: str, *, status: int | None = None,  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
                 retryable: bool = False, retry_after: float | None = None,  # 给变量 retryable 赋值；冒号后面是类型提示，不强制检查
                 kind: str = "api_error"):  # 给变量 kind 赋值；冒号后面是类型提示，不强制检查
        super().__init__(message)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.status = status  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.retryable = retryable  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.retry_after = retry_after  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.kind = kind  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class Interrupted(Exception):  # 定义类 Interrupted，继承 Exception
    """Raised when the user presses escape / ctrl+c mid-turn."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def make_timeout(read: float = 600.0) -> httpx.Timeout:  # 定义函数 make_timeout：self 相当于 Java 的 this，必须写在第一个参数
    return httpx.Timeout(connect=30.0, read=read, write=60.0, pool=30.0)  # 返回结果并结束当前函数；没有值就返回 None


async def iter_sse(  # 定义异步函数 iter_sse：调用时要 await，不会卡住整个程序
    response: httpx.Response, capture: list[str] | None = None  # 给变量 response 赋值；冒号后面是类型提示，不强制检查
) -> AsyncIterator[dict[str, Any]]:  # 执行一行 Python 代码
    """解析 SSE（Server-Sent Events）流式响应，逐条产出 JSON 数据。

    SSE 是大模型 API 常用的推送格式：服务器一行一行发数据，每行以 "data:" 开头。
    AsyncIterator + yield 表示调用方可以用 `async for data in iter_sse(...)` 边收边处理，
    不用等全部数据到齐 —— 这就是你能看到文字逐字出现的原因。

    capture 不为 None 时，把每条 data 原文（含 [DONE]）追加进去，供 HTTP 日志记录。
    """
    async for line in response.aiter_lines():  # 异步逐行读取（不阻塞程序）
        if not line:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if line.startswith("data:"):  # 条件判断：条件成立才执行下面缩进的代码
            payload = line[5:].strip()  # 去掉 "data:" 前缀和空白
        elif line.startswith("{"):  # 否则如果：前面条件都不成立时，再判断这个条件
            payload = line.strip()      # 有些服务直接发裸 JSON，没有前缀
        else:  # 否则：上面条件都不成立时执行这里
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if capture is not None:  # 条件判断：条件成立才执行下面缩进的代码
            capture.append(payload)     # 原样记录，供 HTTP 报文日志使用
        if payload == "[DONE]":  # 条件判断：条件成立才执行下面缩进的代码
            return  # OpenAI 兼容接口用这个标记表示流结束
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            data = json.loads(payload)  # 把 JSON 字符串解析成 Python 字典/列表
        except json.JSONDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if isinstance(data, dict):  # 条件判断：条件成立才执行下面缩进的代码
            yield data  # 生成器：产出一个值，函数暂停，下次继续从这里往下走


def _raise_for_status(status: int, body: str, retry_after: str | None) -> None:  # 定义函数 _raise_for_status：self 相当于 Java 的 this，必须写在第一个参数
    message = body.strip()  # 给变量 message 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        parsed = json.loads(body)  # 把 JSON 字符串解析成 Python 字典/列表
        if isinstance(parsed, dict):  # 条件判断：条件成立才执行下面缩进的代码
            err = parsed.get("error")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if isinstance(err, dict):  # 条件判断：条件成立才执行下面缩进的代码
                message = err.get("message") or err.get("type") or message  # 安全读取字典的值：键不存在时返回默认值而不报错
            elif isinstance(err, str):  # 否则如果：前面条件都不成立时，再判断这个条件
                message = err  # 给变量 message 赋值；冒号后面是类型提示，不强制检查
            elif parsed.get("message"):  # 否则如果：前面条件都不成立时，再判断这个条件
                message = str(parsed["message"])  # 给变量 message 赋值；冒号后面是类型提示，不强制检查
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 空语句：什么都不做，仅用于占位保证语法完整
    message = message[:1200] or f"HTTP {status}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    retryable = status in (408, 409, 429, 500, 502, 503, 504, 529) or "overloaded" in message.lower()  # 给变量 retryable 赋值；冒号后面是类型提示，不强制检查
    delay: float | None = None  # 给变量 delay 赋值；冒号后面是类型提示，不强制检查
    if retry_after:  # 条件判断：条件成立才执行下面缩进的代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            delay = float(retry_after)  # 给变量 delay 赋值；冒号后面是类型提示，不强制检查
        except ValueError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            delay = None  # 给变量 delay 赋值；冒号后面是类型提示，不强制检查
    kind = "rate_limit" if status == 429 else "server_error" if status >= 500 else "api_error"  # 给变量 kind 赋值；冒号后面是类型提示，不强制检查
    if status == 401:  # 条件判断：条件成立才执行下面缩进的代码
        kind = "auth_error"  # 给变量 kind 赋值；冒号后面是类型提示，不强制检查
        message += "  (check your API key / base URL)"  # 执行一行 Python 代码
    elif status == 404:  # 否则如果：前面条件都不成立时，再判断这个条件
        kind = "not_found"  # 给变量 kind 赋值；冒号后面是类型提示，不强制检查
    raise ModelError(message, status=status, retryable=retryable,  # 主动抛出异常，交给上层 except 处理
                     retry_after=delay, kind=kind)  # 给变量 retry_after 赋值；冒号后面是类型提示，不强制检查


class Provider(ABC):  # 定义类 Provider，继承 ABC
    name = "base"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    supports_images = True  # 给变量 supports_images 赋值；冒号后面是类型提示，不强制检查
    supports_thinking = False  # 给变量 supports_thinking 赋值；冒号后面是类型提示，不强制检查

    # 当前请求正在捕获的 SSE data 原文（只给 HTTP 调试日志用）。
    #
    # 用 ContextVar 而不是普通实例属性，是因为现在允许多个请求并发
    # （主代理 + 多个子代理同时问模型）。普通属性会被后一个请求覆盖，
    # 导致日志里两个请求的 SSE 原文混在一起；
    # ContextVar 则是「每个任务一份」，asyncio 每个 Task 都拷贝一份上下文，
    # 天然互不干扰。
    _sse_capture: ClassVar[ContextVar[list[str] | None]] = ContextVar(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        "yotcode_sse_capture", default=None  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self, *, api_key: str, base_url: str, model: str,  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
                 max_tokens: int = 8192, timeout: float = 600.0,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
                 max_retries: int = 4) -> None:  # 给变量 max_retries 赋值；冒号后面是类型提示，不强制检查
        self.api_key = api_key  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.base_url = base_url.rstrip("/")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.model = model  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.max_tokens = max_tokens  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.max_retries = max_retries  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        # 用 event_hooks 在网络层拦截真实请求/响应，记录原汁原味的 HTTP 报文。
        # hook 闭包引用 self，因此 logger 可以稍后由工厂注入。
        self._http_logger: Any = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._client = httpx.AsyncClient(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            timeout=make_timeout(timeout),  # 给变量 timeout 赋值；冒号后面是类型提示，不强制检查
            follow_redirects=True,  # 给变量 follow_redirects 赋值；冒号后面是类型提示，不强制检查
            event_hooks={  # 给变量 event_hooks 赋值；冒号后面是类型提示，不强制检查
                "request": [self._on_http_request],  # 执行一行 Python 代码
                "response": [self._on_http_response],  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self._closed = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._logger: Any = None  # ApiLogger，工厂函数可选注入

    def start_interaction(self, prompt: str = "") -> None:
        """标记一次完整交互开始；转发给正文/HTTP 两个 logger（未注入则忽略）。"""
        if self._logger is not None:
            self._logger.start_interaction(prompt)
        if self._http_logger is not None:
            self._http_logger.start_interaction(prompt)

    def finish_interaction(self) -> None:
        """标记本次交互结束；转发给正文/HTTP 两个 logger（未注入则忽略）。"""
        if self._logger is not None:
            self._logger.finish_interaction()
        if self._http_logger is not None:
            self._http_logger.finish_interaction()

    async def _on_http_request(self, request: httpx.Request) -> None:  # 定义异步函数 _on_http_request：调用时要 await，不会卡住整个程序
        """httpx 请求钩子：记录真正要发出去的报文。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if self._http_logger:  # 条件判断：条件成立才执行下面缩进的代码
            self._http_logger.log_request(request)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    async def _on_http_response(self, response: httpx.Response) -> None:  # 定义异步函数 _on_http_response：调用时要 await，不会卡住整个程序
        """httpx 响应钩子：记录真实响应。
        非流式响应体此刻已就绪，直接完整记录；SSE 流式响应体尚未读取，
        只记状态行和响应头，body 由 iter_sse 捕获后回填。
        """
        if not self._http_logger:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        content_type = response.headers.get("content-type", "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if "text/event-stream" in content_type or "event-stream" in content_type:  # 条件判断：条件成立才执行下面缩进的代码
            self._http_logger.log_sse_response(response)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        else:  # 否则：上面条件都不成立时执行这里
            self._http_logger.log_response(response)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def log_sse_body(self) -> None:  # 定义函数 log_sse_body：self 相当于 Java 的 this，必须写在第一个参数
        """流式响应读完后调用，把捕获到的 SSE 原文完整写进 HTTP 日志（不截断）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        capture = self._sse_capture.get()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not self._http_logger or capture is None:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        self._http_logger.log_sse_data(capture)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._sse_capture.set(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    async def aclose(self) -> None:  # 定义异步函数 aclose：调用时要 await，不会卡住整个程序
        if not self._closed:  # 条件判断：条件成立才执行下面缩进的代码
            self._closed = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            await self._client.aclose()  # 等待异步操作完成，期间让出执行权给别的任务

    def set_logger(self, logger: Any) -> None:  # 定义函数 set_logger：self 相当于 Java 的 this，必须写在第一个参数
        """由工厂函数注入 ApiLogger（可选）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        self._logger = logger  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- public API --------------------------------------------------------
    async def stream(  # 定义异步函数 stream：调用时要 await，不会卡住整个程序
        self,  # 执行一行 Python 代码
        *,  # 执行一行 Python 代码
        system: str,  # 执行一行 Python 代码
        messages: list[Message],  # 执行一行 Python 代码
        tools: list[dict[str, Any]],  # 执行一行 Python 代码
        max_tokens: int | None = None,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
        temperature: float | None = None,  # 给变量 temperature 赋值；冒号后面是类型提示，不强制检查
        thinking: bool = False,  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
        cancel: asyncio.Event | None = None,  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
    ) -> AsyncIterator[StreamEvent]:  # 执行一行 Python 代码
        # 一旦已经向 UI 输出过内容，就不能安全重试，否则会出现重复的半截回答。
        emitted = False  # 给变量 emitted 赋值；冒号后面是类型提示，不强制检查
        last_error: ModelError | None = None  # 给变量 last_error 赋值；冒号后面是类型提示，不强制检查
        for attempt in range(self.max_retries):  # 循环遍历：依次取出序列里的每个元素
            # 每次尝试（含重试）单独记一次日志上下文，便于对比失败原因
            log_ctx = self._logger.start_call() if self._logger else None  # 给变量 log_ctx 赋值；冒号后面是类型提示，不强制检查
            if log_ctx and attempt == 0:  # 重试不重复写请求，只在首次写
                self._logger.record_request(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                    log_ctx, provider=self.name, model=self.model,  # 执行一行 Python 代码
                    system=system, messages=messages, tools=tools,  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
                    max_tokens=max_tokens or self.max_tokens,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
                    temperature=temperature, thinking=thinking,  # 给变量 temperature 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                async for event in self._stream_once(  # 异步循环：逐个获取异步迭代器产出的值
                    system=system,  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
                    messages=messages,  # 给变量 messages 赋值；冒号后面是类型提示，不强制检查
                    tools=tools,  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
                    max_tokens=max_tokens or self.max_tokens,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
                    temperature=temperature,  # 给变量 temperature 赋值；冒号后面是类型提示，不强制检查
                    thinking=thinking,  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
                    cancel=cancel,  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
                ):  # 执行一行 Python 代码
                    if isinstance(event, (TextDelta, ThinkingDelta, ToolUseReady)):  # 条件判断：条件成立才执行下面缩进的代码
                        emitted = True  # 给变量 emitted 赋值；冒号后面是类型提示，不强制检查
                    if log_ctx:  # 条件判断：条件成立才执行下面缩进的代码
                        self._logger.record_event(log_ctx, event)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                    yield event  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                if log_ctx:  # 条件判断：条件成立才执行下面缩进的代码
                    self._logger.finish_call(log_ctx)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                return  # 返回结果并结束当前函数；没有值就返回 None
            except Interrupted:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                if log_ctx:  # 条件判断：条件成立才执行下面缩进的代码
                    self._logger.finish_call(log_ctx, error="用户打断")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                raise  # 主动抛出异常，交给上层 except 处理
            except ModelError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                last_error = exc  # 给变量 last_error 赋值；冒号后面是类型提示，不强制检查
                if log_ctx:  # 条件判断：条件成立才执行下面缩进的代码
                    self._logger.finish_call(log_ctx, error=f"ModelError: {exc}")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                if emitted or not exc.retryable or attempt >= self.max_retries - 1:  # 条件判断：条件成立才执行下面缩进的代码
                    raise  # 主动抛出异常，交给上层 except 处理
                delay = exc.retry_after if exc.retry_after is not None else min(2 ** attempt, 8)  # 给变量 delay 赋值；冒号后面是类型提示，不强制检查
                await asyncio.sleep(delay)  # 等待异步操作完成，期间让出执行权给别的任务
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError,  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                    httpx.WriteError, httpx.PoolTimeout) as exc:  # 执行一行 Python 代码
                if log_ctx:  # 条件判断：条件成立才执行下面缩进的代码
                    self._logger.finish_call(log_ctx, error=f"网络错误: {exc}")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                if emitted or attempt >= self.max_retries - 1:  # 条件判断：条件成立才执行下面缩进的代码
                    raise ModelError(  # 主动抛出异常，交给上层 except 处理
                        f"Network error talking to {self.base_url}: {exc}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                        retryable=True, kind="network_error",  # 给变量 retryable 赋值；冒号后面是类型提示，不强制检查
                    ) from exc  # 执行一行 Python 代码
                await asyncio.sleep(min(2 ** attempt, 8))  # 等待异步操作完成，期间让出执行权给别的任务
            finally:  # finally 块：无论是否发生异常，最后都会执行
                # 无论正常结束、用户打断还是中途报错，都把已捕获的 SSE 原文
                # 回填到 HTTP 日志（幂等：写入后置空，重复调用无副作用）。
                self.log_sse_body()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if last_error:  # 条件判断：条件成立才执行下面缩进的代码
            raise last_error  # 主动抛出异常，交给上层 except 处理
        raise ModelError("Model request failed")  # 主动抛出异常，交给上层 except 处理

    async def complete(  # 定义异步函数 complete：调用时要 await，不会卡住整个程序
        self,  # 执行一行 Python 代码
        *,  # 执行一行 Python 代码
        system: str,  # 执行一行 Python 代码
        messages: list[Message],  # 执行一行 Python 代码
        max_tokens: int = 2048,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
        temperature: float = 0.2,  # 给变量 temperature 赋值；冒号后面是类型提示，不强制检查
    ) -> str:  # 执行一行 Python 代码
        last_error: ModelError | None = None  # 给变量 last_error 赋值；冒号后面是类型提示，不强制检查
        for attempt in range(3):  # 循环遍历：依次取出序列里的每个元素
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                return await self._complete_once(  # 返回结果并结束当前函数；没有值就返回 None
                    system=system, messages=messages,  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
                    max_tokens=max_tokens, temperature=temperature,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            except ModelError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                last_error = exc  # 给变量 last_error 赋值；冒号后面是类型提示，不强制检查
                if not exc.retryable or attempt >= 2:  # 条件判断：条件成立才执行下面缩进的代码
                    raise  # 主动抛出异常，交给上层 except 处理
                await asyncio.sleep(min(2 ** attempt, 6))  # 等待异步操作完成，期间让出执行权给别的任务
        if last_error:  # 条件判断：条件成立才执行下面缩进的代码
            raise last_error  # 主动抛出异常，交给上层 except 处理
        return ""  # 返回结果并结束当前函数；没有值就返回 None

    # -- to implement ------------------------------------------------------
    @abstractmethod  # 装饰器：声明抽象方法，子类必须实现它
    def _stream_once(self, **kwargs: Any) -> AsyncIterator[StreamEvent]:  # 定义函数 _stream_once：self 相当于 Java 的 this，必须写在第一个参数
        ...  # 执行一行 Python 代码

    @abstractmethod  # 装饰器：声明抽象方法，子类必须实现它
    async def _complete_once(self, **kwargs: Any) -> str:  # 定义异步函数 _complete_once：调用时要 await，不会卡住整个程序
        ...  # 执行一行 Python 代码

    # -- shared helpers ----------------------------------------------------
    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def check_cancel(cancel: asyncio.Event | None) -> None:  # 定义函数 check_cancel：self 相当于 Java 的 this，必须写在第一个参数
        if cancel is not None and cancel.is_set():  # 条件判断：条件成立才执行下面缩进的代码
            raise Interrupted()  # 主动抛出异常，交给上层 except 处理


def usage_from_anthropic(data: dict[str, Any]) -> Usage:  # 定义函数 usage_from_anthropic：self 相当于 Java 的 this，必须写在第一个参数
    return Usage(  # 返回结果并结束当前函数；没有值就返回 None
        input_tokens=int(data.get("input_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
        output_tokens=int(data.get("output_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
        cache_creation_input_tokens=int(data.get("cache_creation_input_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
        cache_read_input_tokens=int(data.get("cache_read_input_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def usage_from_openai(data: dict[str, Any]) -> Usage:  # 定义函数 usage_from_openai：self 相当于 Java 的 this，必须写在第一个参数
    details = data.get("prompt_tokens_details") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
    cached = int(details.get("cached_tokens") or 0)  # 安全读取字典的值：键不存在时返回默认值而不报错
    prompt = int(data.get("prompt_tokens") or 0)  # 安全读取字典的值：键不存在时返回默认值而不报错
    completion = int(data.get("completion_tokens") or 0)  # 安全读取字典的值：键不存在时返回默认值而不报错
    return Usage(  # 返回结果并结束当前函数；没有值就返回 None
        input_tokens=max(prompt - cached, 0),  # 给变量 input_tokens 赋值；冒号后面是类型提示，不强制检查
        output_tokens=completion,  # 给变量 output_tokens 赋值；冒号后面是类型提示，不强制检查
        cache_read_input_tokens=cached,  # 给变量 cache_read_input_tokens 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
