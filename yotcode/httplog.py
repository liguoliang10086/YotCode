"""HTTP 报文日志：原汁原味记录发给大模型的 HTTP 请求/响应。

和 apilog.py（结构化摘要）不同，这个模块记录的是**网络层真实报文**：
  - 请求行、请求头（API Key 脱敏）、请求体（实际发送的 JSON 字节）
  - 响应状态行、响应头、响应体（SSE 流式逐条 data 原文 / 非流式 JSON 原文）

日志文件：项目根目录/.yotcode/api-http.txt（追加模式，历史永久保留）。
通过 httpx 的 event_hooks 在网络层拦截，因此无论哪个供应商都自动覆盖。

重要行为（为研究日志而设计）：
  - 追加模式：每次启动、每次请求都往同一个文件尾部追加，绝不覆盖历史。
  - 不截断：请求体、响应体、SSE 流式每条 data 原文全部完整写入。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
from datetime import datetime  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

import httpx  # 导入 httpx 模块，之后可以用 模块名.功能 调用


# 请求头里这些字段含密钥，只显示前后少量字符
_SECRET_HEADERS = {"authorization", "x-api-key", "api-key"}  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用


class HttpLogger:  # 定义类 HttpLogger
    """把真实 HTTP 请求/响应写成报文风格的文本日志。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, path: Path) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.path = path  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.enabled = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._seq = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def clear(self) -> None:  # 定义函数 clear：self 相当于 Java 的 this，必须写在第一个参数
        """确保日志文件存在并以追加方式写入会话分隔（绝不清空历史）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.path.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
            marker = (  # 给变量 marker 赋值；冒号后面是类型提示，不强制检查
                "\n\n"  # 执行一行 Python 代码
                + "#" * 72 + "\n"  # 执行一行 Python 代码
                + f"# HTTP 报文日志 · 新会话开始  {datetime.now():%Y-%m-%d %H:%M:%S}\n"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                + "#" * 72 + "\n"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            with self.path.open("a", encoding="utf-8") as handle:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                handle.write(marker)  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            self.enabled = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def start_interaction(self, prompt: str = "") -> None:
        """标记【一次完整交互】开始（和 ApiLogger 的同名方法配套）。"""
        if not self.enabled:
            return
        self._interaction_started = time.time()
        self._interaction_requests = 0
        preview = " ".join(str(prompt).split())[:160]
        marker = (
            "\n\n"
            + "▶" * 36 + "\n"
            + f"▶ HTTP 交互开始  {datetime.now():%Y-%m-%d %H:%M:%S}\n"
            + f"▶ 用户输入: {preview}\n"
            + "▶" * 36 + "\n"
        )
        self._write(marker)

    def finish_interaction(self) -> None:
        """标记本次交互结束，汇总这次交互里发生了几次 HTTP 请求。"""
        if not self.enabled:
            return
        started = getattr(self, "_interaction_started", time.time())
        count = getattr(self, "_interaction_requests", 0)
        marker = (
            "\n"
            + "■" * 36 + "\n"
            + f"■ HTTP 交互结束    {datetime.now():%Y-%m-%d %H:%M:%S}\n"
            + f"■ 本次交互共 {count} 次 HTTP 请求，耗时 {time.time() - started:.2f}s\n"
            + "■" * 36 + "\n"
        )
        self._write(marker)

    def log_request(self, request: httpx.Request) -> None:  # 定义函数 log_request：self 相当于 Java 的 this，必须写在第一个参数
        """记录真实发出的请求：请求行 + 全部请求头 + 请求体原文。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        self._seq += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._interaction_requests = getattr(self, "_interaction_requests", 0) + 1
        lines = [  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            f"【HTTP 请求 #{self._seq}】{datetime.now():%H:%M:%S}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            f"{request.method} {request.url}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        lines.append("── 请求头 (Headers) ──")  # 往列表末尾追加一个元素
        for key, value in request.headers.items():  # 循环遍历：依次取出序列里的每个元素
            lines.append(f"{key}: {_mask(key, value)}")  # 往列表末尾追加一个元素

        lines.append("── 请求体 (Body) ──")  # 往列表末尾追加一个元素
        raw = request.content  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
        if not raw:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append("(无请求体)")  # 往列表末尾追加一个元素
        else:  # 否则：上面条件都不成立时执行这里
            text = raw.decode("utf-8", errors="replace")  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
            lines.append(_pretty_json_or_raw(text))  # 往列表末尾追加一个元素
        lines.append("")  # 请求与响应之间留空行，便于区分
        self._write("\n".join(lines))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def log_response(self, response: httpx.Response) -> None:  # 定义函数 log_response：self 相当于 Java 的 this，必须写在第一个参数
        """记录非流式响应：状态行 + 全部响应头 + 响应体原文。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        lines = [  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            f"── HTTP 响应 #{self._seq} ──",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            f"{_http_version(response)} {response.status_code} {response.reason_phrase}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        lines.append("── 响应头 (Headers) ──")  # 往列表末尾追加一个元素
        for key, value in response.headers.items():  # 循环遍历：依次取出序列里的每个元素
            lines.append(f"{key}: {_mask(key, value)}")  # 往列表末尾追加一个元素
        lines.append("── 响应体 (Body) ──")  # 往列表末尾追加一个元素
        body = _response_text(response)  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        lines.append(_pretty_json_or_raw(body) if body else "(无响应体)")  # 往列表末尾追加一个元素
        lines += ["", "=" * 72, ""]  # 执行一行 Python 代码
        self._write("\n".join(lines))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def log_sse_response(self, response: httpx.Response) -> None:  # 定义函数 log_sse_response：self 相当于 Java 的 this，必须写在第一个参数
        """SSE 流式响应：先记状态行和响应头，body 留待 log_sse_data 回填。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        lines = [  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            f"── HTTP 响应 #{self._seq} ──",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            f"{_http_version(response)} {response.status_code} {response.reason_phrase}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        lines.append("── 响应头 (Headers) ──")  # 往列表末尾追加一个元素
        for key, value in response.headers.items():  # 循环遍历：依次取出序列里的每个元素
            lines.append(f"{key}: {_mask(key, value)}")  # 往列表末尾追加一个元素
        lines.append("── 响应体 (Body, SSE 流式) ──")  # 往列表末尾追加一个元素
        self._write("\n".join(lines))  # 不换行结尾，等 body 追加

    def log_sse_data(self, sse_lines: list[str]) -> None:  # 定义函数 log_sse_data：self 相当于 Java 的 this，必须写在第一个参数
        """把流式响应逐条 data 原文追加到刚写的响应体后面（完整不截断）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        lines = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        if sse_lines:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append(f"[共 {len(sse_lines)} 条 data 事件]")  # 往列表末尾追加一个元素
            for index, payload in enumerate(sse_lines, 1):  # 循环遍历：依次取出序列里的每个元素
                lines.append(f"data #{index}: {payload}")  # 往列表末尾追加一个元素
        else:  # 否则：上面条件都不成立时执行这里
            lines.append("(无 data 事件)")  # 往列表末尾追加一个元素
        lines += ["", "=" * 72, ""]  # 执行一行 Python 代码
        self._write("\n".join(lines))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _write(self, text: str) -> None:  # 定义函数 _write：self 相当于 Java 的 this，必须写在第一个参数
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            with self.path.open("a", encoding="utf-8") as handle:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                handle.write(text + "\n")  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            self.enabled = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


def _mask(key: str, value: str) -> str:  # 定义函数 _mask：self 相当于 Java 的 this，必须写在第一个参数
    """对密钥类请求头脱敏，其余原样显示。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if key.lower() not in _SECRET_HEADERS or len(value) <= 8:  # 条件判断：条件成立才执行下面缩进的代码
        return value  # 返回结果并结束当前函数；没有值就返回 None
    return f"{value[:4]}...{value[-4:]}  <已脱敏>"  # 返回结果并结束当前函数；没有值就返回 None


def _http_version(response: httpx.Response) -> str:  # 定义函数 _http_version：self 相当于 Java 的 this，必须写在第一个参数
    """返回状态码前的协议串，如 HTTP/1.1（httpx 已带 HTTP/ 前缀）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    version = getattr(response, "http_version", None)  # 给变量 version 赋值；冒号后面是类型提示，不强制检查
    if version:  # 条件判断：条件成立才执行下面缩进的代码
        return str(version)  # httpx 里是 "HTTP/1.1"
    return "HTTP/1.1"  # 返回结果并结束当前函数；没有值就返回 None


def _response_text(response: httpx.Response) -> str:  # 定义函数 _response_text：self 相当于 Java 的 this，必须写在第一个参数
    """安全读取响应体；流式响应未读会报错，返回空。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        content = response.content  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
    except (httpx.ResponseNotRead, RuntimeError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return ""  # 返回结果并结束当前函数；没有值就返回 None
    return content.decode("utf-8", errors="replace")  # 返回结果并结束当前函数；没有值就返回 None


def _pretty_json_or_raw(text: str) -> str:  # 定义函数 _pretty_json_or_raw：self 相当于 Java 的 this，必须写在第一个参数
    """尽量按 JSON 美化输出；不是 JSON 就原样输出，绝不截断。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    stripped = text.strip()  # 给变量 stripped 赋值；冒号后面是类型提示，不强制检查
    if stripped.startswith(("{", "[")):  # 条件判断：条件成立才执行下面缩进的代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            text = json.dumps(json.loads(stripped), ensure_ascii=False, indent=2)  # 把 JSON 字符串解析成 Python 字典/列表
        except (json.JSONDecodeError, ValueError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 不是合法 JSON，保持原文
    return text  # 返回结果并结束当前函数；没有值就返回 None
