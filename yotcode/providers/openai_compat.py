"""OpenAI 兼容的 /chat/completions 供应商。

OpenAI、DeepSeek、Qwen/DashScope、Kimi/Moonshot、智谱 GLM、Ollama、vLLM、
LM Studio 等都可以用这一个类，区别只在 base_url、api_key 和 model。

两个关键适配点：
  1. 内部 Anthropic 风格消息 -> OpenAI 的 system/user/assistant/tool 消息；
  2. 流式 delta 里的 tool_calls 分片按 index 拼接，最后解析成 ToolUseBlock。

推理模型（o1/o3/o4/gpt-5、*-reasoner、qwq 等）使用 max_completion_tokens，
并且不接受 temperature；DeepSeek 的 reasoning_content 会转成 ThinkingDelta。

小白导读：
  大模型的接口都有“流式返回”：不是等整段回答出来，而是一小块一小块地吐。
  这个文件把 OpenAI 风格的碎片拼成项目内部统一的事件（文字 / 思考 / 工具调用）。
  工具调用常常被拆成好几片 JSON，这里按 index 攒齐后再解析，避免半截 JSON 报错。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
from typing import Any, AsyncIterator  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..types import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    ImageBlock,  # 执行一行 Python 代码
    Message,  # 执行一行 Python 代码
    TextBlock,  # 执行一行 Python 代码
    ThinkingBlock,  # 执行一行 Python 代码
    ToolResultBlock,  # 执行一行 Python 代码
    ToolUseBlock,  # 执行一行 Python 代码
    Usage,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from .base import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    ModelError,  # 执行一行 Python 代码
    Provider,  # 执行一行 Python 代码
    StreamEvent,  # 执行一行 Python 代码
    TextDelta,  # 执行一行 Python 代码
    ThinkingDelta,  # 执行一行 Python 代码
    ToolUseReady,  # 执行一行 Python 代码
    TurnDone,  # 执行一行 Python 代码
    _raise_for_status,  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    iter_sse,  # 执行一行 Python 代码
    usage_from_openai,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _result_text(content: str | list[Any]) -> str:  # 定义函数 _result_text：self 相当于 Java 的 this，必须写在第一个参数
    if isinstance(content, str):  # 条件判断：条件成立才执行下面缩进的代码
        return content  # 返回结果并结束当前函数；没有值就返回 None
    parts: list[str] = []  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    for block in content:  # 循环遍历：依次取出序列里的每个元素
        if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
            parts.append(block.text)  # 往列表末尾追加一个元素
        elif isinstance(block, ImageBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
            # OpenAI 协议不允许在 role="tool" 消息里放图片，无法像 Anthropic
            # 那样透传 base64。这里给出明确的占位说明（含文件名/类型），
            # 让模型知道"这里本应有一张图"，而不是静默丢失、毫无提示。
            name = getattr(block, "filename", None)  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
            label = name or block.media_type  # 给变量 label 赋值；冒号后面是类型提示，不强制检查
            parts.append(f"[图片已省略：{label}；当前供应商不支持在工具结果中传图]")  # 往列表末尾追加一个元素
    return "\n".join(parts) or "(empty)"  # 返回结果并结束当前函数；没有值就返回 None


def convert_messages(messages: list[Message]) -> list[dict[str, Any]]:  # 定义函数 convert_messages：self 相当于 Java 的 this，必须写在第一个参数
    out: list[dict[str, Any]] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    for message in messages:  # 循环遍历：依次取出序列里的每个元素
        # OpenAI 要求工具结果放在独立的 role="tool" 消息里，且必须紧跟在
        # 带 tool_calls 的 assistant 消息之后；因此这里先拆出 ToolResultBlock。
        tool_results = [b for b in message.content if isinstance(b, ToolResultBlock)]  # 给变量 tool_results 赋值；冒号后面是类型提示，不强制检查
        others = [b for b in message.content if not isinstance(b, ToolResultBlock)]  # 给变量 others 赋值；冒号后面是类型提示，不强制检查

        if message.role == "assistant":  # 条件判断：条件成立才执行下面缩进的代码
            text_parts: list[str] = []  # 给变量 text_parts 赋值；冒号后面是类型提示，不强制检查
            tool_calls: list[dict[str, Any]] = []  # 给变量 tool_calls 赋值；冒号后面是类型提示，不强制检查
            for block in message.content:  # 循环遍历：依次取出序列里的每个元素
                if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
                    text_parts.append(block.text)  # 往列表末尾追加一个元素
                elif isinstance(block, ToolUseBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
                    tool_calls.append({  # 往列表末尾追加一个元素
                        "id": block.id,  # 执行一行 Python 代码
                        "type": "function",  # 执行一行 Python 代码
                        "function": {  # 执行一行 Python 代码
                            "name": block.name,  # 执行一行 Python 代码
                            "arguments": json.dumps(block.input or {}, ensure_ascii=False),  # 把 Python 对象序列化成 JSON 字符串
                        },  # 执行一行 Python 代码
                    })  # 执行一行 Python 代码
            if not text_parts and not tool_calls:  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            item: dict[str, Any] = {  # 给变量 item 赋值；冒号后面是类型提示，不强制检查
                "role": "assistant",  # 执行一行 Python 代码
                "content": "".join(text_parts) if text_parts else None,  # 执行一行 Python 代码
            }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            if tool_calls:  # 条件判断：条件成立才执行下面缩进的代码
                item["tool_calls"] = tool_calls  # 执行一行 Python 代码
            out.append(item)  # 往列表末尾追加一个元素
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮

        # user turn: tool results must directly follow the assistant tool calls
        for result in tool_results:  # 循环遍历：依次取出序列里的每个元素
            out.append({  # 往列表末尾追加一个元素
                "role": "tool",  # 执行一行 Python 代码
                "tool_call_id": result.tool_use_id,  # 执行一行 Python 代码
                "content": _result_text(result.content),  # 执行一行 Python 代码
            })  # 执行一行 Python 代码

        texts: list[str] = []  # 给变量 texts 赋值；冒号后面是类型提示，不强制检查
        images: list[ImageBlock] = []  # 给变量 images 赋值；冒号后面是类型提示，不强制检查
        for block in others:  # 循环遍历：依次取出序列里的每个元素
            if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
                texts.append(block.text)  # 往列表末尾追加一个元素
            elif isinstance(block, ImageBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
                images.append(block)  # 往列表末尾追加一个元素
        if images:  # 条件判断：条件成立才执行下面缩进的代码
            parts: list[dict[str, Any]] = []  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
            if texts:  # 条件判断：条件成立才执行下面缩进的代码
                parts.append({"type": "text", "text": "\n".join(texts)})  # 往列表末尾追加一个元素
            for image in images:  # 循环遍历：依次取出序列里的每个元素
                parts.append({  # 往列表末尾追加一个元素
                    "type": "image_url",  # 执行一行 Python 代码
                    "image_url": {"url": image.to_data_url()},  # 执行一行 Python 代码
                })  # 执行一行 Python 代码
            out.append({"role": "user", "content": parts})  # 往列表末尾追加一个元素
        elif texts:  # 否则如果：前面条件都不成立时，再判断这个条件
            out.append({"role": "user", "content": "\n".join(texts)})  # 往列表末尾追加一个元素
    return out  # 返回结果并结束当前函数；没有值就返回 None


def _is_openai_reasoning_model(model: str) -> bool:  # 定义函数 _is_openai_reasoning_model：self 相当于 Java 的 this，必须写在第一个参数
    """OpenAI 自家推理模型（o1/o3/o4/gpt-5）必须用 max_completion_tokens。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    return model.lower().startswith(("o1", "o3", "o4", "gpt-5"))  # 返回结果并结束当前函数；没有值就返回 None


def _is_reasoning_model(model: str) -> bool:  # 定义函数 _is_reasoning_model：self 相当于 Java 的 this，必须写在第一个参数
    """判断是否为“推理模型”，这类模型通常不接受 temperature。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    m = model.lower()  # 给变量 m 赋值；冒号后面是类型提示，不强制检查
    return (  # 返回结果并结束当前函数；没有值就返回 None
        _is_openai_reasoning_model(m)  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        or "reasoner" in m  # 执行一行 Python 代码
        or "thinking" in m  # 执行一行 Python 代码
        or m.startswith(("qwq", "deepseek-r1"))  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class OpenAIProvider(Provider):  # 定义类 OpenAIProvider，继承 Provider
    name = "openai"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    supports_thinking = True  # 给变量 supports_thinking 赋值；冒号后面是类型提示，不强制检查

    def _headers(self) -> dict[str, str]:  # 定义函数 _headers：self 相当于 Java 的 this，必须写在第一个参数
        headers = {  # 给变量 headers 赋值；冒号后面是类型提示，不强制检查
            "content-type": "application/json",  # 执行一行 Python 代码
            "user-agent": "yotcode/0.1.0",  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if self.api_key:  # 条件判断：条件成立才执行下面缩进的代码
            headers["authorization"] = f"Bearer {self.api_key}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return headers  # 返回结果并结束当前函数；没有值就返回 None

    def _url(self) -> str:  # 定义函数 _url：self 相当于 Java 的 this，必须写在第一个参数
        base = self.base_url.rstrip("/")  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
        if base.endswith("/chat/completions"):  # 条件判断：条件成立才执行下面缩进的代码
            return base  # 返回结果并结束当前函数；没有值就返回 None
        return base + "/chat/completions"  # 返回结果并结束当前函数；没有值就返回 None

    def _body(  # 定义函数 _body：self 相当于 Java 的 this，必须写在第一个参数
        self,  # 执行一行 Python 代码
        *,  # 执行一行 Python 代码
        system: str,  # 执行一行 Python 代码
        messages: list[Message],  # 执行一行 Python 代码
        tools: list[dict[str, Any]],  # 执行一行 Python 代码
        max_tokens: int,  # 执行一行 Python 代码
        temperature: float | None,  # 执行一行 Python 代码
        stream: bool,  # 执行一行 Python 代码
        include_usage: bool = True,  # 给变量 include_usage 赋值；冒号后面是类型提示，不强制检查
    ) -> dict[str, Any]:  # 执行一行 Python 代码
        converted: list[dict[str, Any]] = []  # 给变量 converted 赋值；冒号后面是类型提示，不强制检查
        if system:  # 条件判断：条件成立才执行下面缩进的代码
            converted.append({"role": "system", "content": system})  # 往列表末尾追加一个元素
        converted.extend(convert_messages(messages))  # 执行一行 Python 代码
        body: dict[str, Any] = {  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
            "model": self.model,  # 执行一行 Python 代码
            "messages": converted,  # 执行一行 Python 代码
            "stream": stream,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        reasoning = _is_reasoning_model(self.model)  # 给变量 reasoning 赋值；冒号后面是类型提示，不强制检查
        # 注意：DeepSeek reasoner / Qwen QwQ 等兼容接口仍使用 max_tokens；
        # 只有 OpenAI 自家 o 系列 / gpt-5 要求 max_completion_tokens。
        if _is_openai_reasoning_model(self.model):  # 条件判断：条件成立才执行下面缩进的代码
            body["max_completion_tokens"] = max_tokens  # 执行一行 Python 代码
        else:  # 否则：上面条件都不成立时执行这里
            body["max_tokens"] = max_tokens  # 执行一行 Python 代码
        if temperature is not None and not reasoning:  # 条件判断：条件成立才执行下面缩进的代码
            body["temperature"] = temperature  # 执行一行 Python 代码
        if tools:  # 条件判断：条件成立才执行下面缩进的代码
            body["tools"] = [  # 执行一行 Python 代码
                {  # 执行一行 Python 代码
                    "type": "function",  # 执行一行 Python 代码
                    "function": {  # 执行一行 Python 代码
                        "name": tool["name"],  # 执行一行 Python 代码
                        "description": tool.get("description", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                        "parameters": tool.get("input_schema") or {"type": "object"},  # 安全读取字典的值：键不存在时返回默认值而不报错
                    },  # 执行一行 Python 代码
                }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                for tool in tools  # 循环遍历：依次取出序列里的每个元素
            ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            body["tool_choice"] = "auto"  # 执行一行 Python 代码
        if stream and include_usage:  # 条件判断：条件成立才执行下面缩进的代码
            body["stream_options"] = {"include_usage": True}  # 执行一行 Python 代码
        return body  # 返回结果并结束当前函数；没有值就返回 None

    async def _stream_once(  # 定义异步函数 _stream_once：调用时要 await，不会卡住整个程序
        self,  # 执行一行 Python 代码
        *,  # 执行一行 Python 代码
        system: str,  # 执行一行 Python 代码
        messages: list[Message],  # 执行一行 Python 代码
        tools: list[dict[str, Any]],  # 执行一行 Python 代码
        max_tokens: int,  # 执行一行 Python 代码
        temperature: float | None,  # 执行一行 Python 代码
        thinking: bool,  # 执行一行 Python 代码
        cancel: asyncio.Event | None = None,  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
    ) -> AsyncIterator[StreamEvent]:  # 执行一行 Python 代码
        # 某些自建网关不认 stream_options，会在 400 报错里提到它；
        # 遇到这种情况自动去掉该参数重试一次。
        include_usage = True  # 给变量 include_usage 赋值；冒号后面是类型提示，不强制检查
        for attempt in range(2):  # 循环遍历：依次取出序列里的每个元素
            body = self._body(  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
                system=system, messages=messages, tools=tools,  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
                max_tokens=max_tokens, temperature=temperature,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
                stream=True, include_usage=include_usage,  # 给变量 stream 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            if self._http_logger:  # 条件判断：条件成立才执行下面缩进的代码
                self._sse_capture.set([])  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            async with self._client.stream(  # 异步上下文管理器：离开时自动释放异步资源
                "POST", self._url(), headers=self._headers(), json=body  # 执行一行 Python 代码
            ) as response:  # 执行一行 Python 代码
                if response.status_code >= 400:  # 条件判断：条件成立才执行下面缩进的代码
                    raw = (await response.aread()).decode("utf-8", errors="replace")  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
                    if (  # 条件判断：条件成立才执行下面缩进的代码
                        response.status_code == 400  # 执行一行 Python 代码
                        and include_usage  # 执行一行 Python 代码
                        and "stream_options" in raw.lower()  # 执行一行 Python 代码
                    ):  # 执行一行 Python 代码
                        include_usage = False  # 给变量 include_usage 赋值；冒号后面是类型提示，不强制检查
                        continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                    _raise_for_status(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                        response.status_code, raw, response.headers.get("retry-after")  # 安全读取字典的值：键不存在时返回默认值而不报错
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                content_type = response.headers.get("content-type", "")  # 安全读取字典的值：键不存在时返回默认值而不报错
                if "application/json" in content_type:  # 条件判断：条件成立才执行下面缩进的代码
                    payload = json.loads((await response.aread()).decode("utf-8", "replace"))  # 把 JSON 字符串解析成 Python 字典/列表
                    async for event in self._events_from_completion(payload):  # 异步循环：逐个获取异步迭代器产出的值
                        yield event  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    return  # 返回结果并结束当前函数；没有值就返回 None
                yield_stream = self._parse_stream(response, cancel)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                async for event in yield_stream:  # 异步循环：逐个获取异步迭代器产出的值
                    yield event  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                # 流读取完毕，回填 SSE 原文；非 SSE（如 application/json）分支已在 hook 里记全
                if "event-stream" in content_type:  # 条件判断：条件成立才执行下面缩进的代码
                    self.log_sse_body()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                return  # 返回结果并结束当前函数；没有值就返回 None
        raise ModelError("OpenAI-compatible request failed after retry")  # 主动抛出异常，交给上层 except 处理

    async def _events_from_completion(  # 定义异步函数 _events_from_completion：调用时要 await，不会卡住整个程序
        self, payload: dict[str, Any]  # 执行一行 Python 代码
    ) -> AsyncIterator[StreamEvent]:  # 执行一行 Python 代码
        if payload.get("error"):  # 条件判断：条件成立才执行下面缩进的代码
            err = payload["error"]  # 给变量 err 赋值；冒号后面是类型提示，不强制检查
            raise ModelError(  # 主动抛出异常，交给上层 except 处理
                err.get("message") if isinstance(err, dict) else str(err),  # 安全读取字典的值：键不存在时返回默认值而不报错
                retryable=True,  # 给变量 retryable 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        choices = payload.get("choices") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
        content_blocks: list[Any] = []  # 给变量 content_blocks 赋值；冒号后面是类型提示，不强制检查
        if choices:  # 条件判断：条件成立才执行下面缩进的代码
            message = choices[0].get("message") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
            reasoning = message.get("reasoning_content") or message.get("reasoning")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if reasoning:  # 条件判断：条件成立才执行下面缩进的代码
                content_blocks.append(ThinkingBlock(str(reasoning)))  # 往列表末尾追加一个元素
                yield ThinkingDelta(str(reasoning))  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            text = message.get("content")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if isinstance(text, list):  # 条件判断：条件成立才执行下面缩进的代码
                text = "".join(  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
                    p.get("text", "") for p in text if isinstance(p, dict)  # 安全读取字典的值：键不存在时返回默认值而不报错
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            if text:  # 条件判断：条件成立才执行下面缩进的代码
                content_blocks.append(TextBlock(str(text)))  # 往列表末尾追加一个元素
                yield TextDelta(str(text))  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            for call in message.get("tool_calls") or []:  # 循环遍历：依次取出序列里的每个元素
                fn = call.get("function") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                    args = json.loads(fn.get("arguments") or "{}")  # 把 JSON 字符串解析成 Python 字典/列表
                except json.JSONDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                    args = {"_raw_input": fn.get("arguments")}  # 安全读取字典的值：键不存在时返回默认值而不报错
                block = ToolUseBlock(  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
                    id=call.get("id") or "toolu_openai",  # 安全读取字典的值：键不存在时返回默认值而不报错
                    name=fn.get("name") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
                    input=args if isinstance(args, dict) else {"value": args},  # 给变量 input 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                content_blocks.append(block)  # 往列表末尾追加一个元素
                yield ToolUseReady(block)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            stop = choices[0].get("finish_reason") or "stop"  # 安全读取字典的值：键不存在时返回默认值而不报错
        else:  # 否则：上面条件都不成立时执行这里
            stop = "stop"  # 给变量 stop 赋值；冒号后面是类型提示，不强制检查
        usage = usage_from_openai(payload.get("usage") or {})  # 安全读取字典的值：键不存在时返回默认值而不报错
        yield TurnDone(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            content=content_blocks,  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
            usage=usage,  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
            stop_reason="tool_use" if stop in ("tool_calls", "function_call") else stop,  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    async def _parse_stream(  # 定义异步函数 _parse_stream：调用时要 await，不会卡住整个程序
        self, response, cancel: asyncio.Event | None  # 执行一行 Python 代码
    ) -> AsyncIterator[StreamEvent]:  # 执行一行 Python 代码
        text_parts: list[str] = []  # 给变量 text_parts 赋值；冒号后面是类型提示，不强制检查
        reasoning_parts: list[str] = []  # 给变量 reasoning_parts 赋值；冒号后面是类型提示，不强制检查
        calls: dict[int, dict[str, Any]] = {}  # 给变量 calls 赋值；冒号后面是类型提示，不强制检查
        usage = Usage()  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
        stop_reason = "stop"  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查
        async for data in iter_sse(response, self._sse_capture.get()):  # 异步循环：逐个获取异步迭代器产出的值
            self.check_cancel(cancel)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            if data.get("error"):  # 条件判断：条件成立才执行下面缩进的代码
                err = data["error"]  # 给变量 err 赋值；冒号后面是类型提示，不强制检查
                message = err.get("message") if isinstance(err, dict) else str(err)  # 安全读取字典的值：键不存在时返回默认值而不报错
                raise ModelError(message or "API error", retryable=True)  # 主动抛出异常，交给上层 except 处理
            if data.get("usage"):  # 条件判断：条件成立才执行下面缩进的代码
                usage = usage_from_openai(data["usage"])  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
            for choice in data.get("choices") or []:  # 循环遍历：依次取出序列里的每个元素
                delta = choice.get("delta") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                reasoning = delta.get("reasoning_content") or delta.get("reasoning")  # 安全读取字典的值：键不存在时返回默认值而不报错
                if reasoning:  # 条件判断：条件成立才执行下面缩进的代码
                    reasoning_parts.append(str(reasoning))  # 往列表末尾追加一个元素
                    yield ThinkingDelta(str(reasoning))  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                content = delta.get("content")  # 安全读取字典的值：键不存在时返回默认值而不报错
                if isinstance(content, str) and content:  # 条件判断：条件成立才执行下面缩进的代码
                    text_parts.append(content)  # 往列表末尾追加一个元素
                    yield TextDelta(content)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                elif isinstance(content, list):  # 否则如果：前面条件都不成立时，再判断这个条件
                    for part in content:  # 循环遍历：依次取出序列里的每个元素
                        if isinstance(part, dict) and part.get("text"):  # 条件判断：条件成立才执行下面缩进的代码
                            text_parts.append(part["text"])  # 往列表末尾追加一个元素
                            yield TextDelta(part["text"])  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                for call in delta.get("tool_calls") or []:  # 循环遍历：依次取出序列里的每个元素
                    index = int(call.get("index", 0))  # 安全读取字典的值：键不存在时返回默认值而不报错
                    entry = calls.setdefault(index, {"id": "", "name": "", "args": ""})  # 给变量 entry 赋值；冒号后面是类型提示，不强制检查
                    if call.get("id"):  # 条件判断：条件成立才执行下面缩进的代码
                        entry["id"] = call["id"]  # 执行一行 Python 代码
                    fn = call.get("function") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                    if fn.get("name"):  # 条件判断：条件成立才执行下面缩进的代码
                        entry["name"] = fn["name"]  # 执行一行 Python 代码
                    if fn.get("arguments"):  # 条件判断：条件成立才执行下面缩进的代码
                        entry["args"] += fn["arguments"]  # 执行一行 Python 代码
                if choice.get("finish_reason"):  # 条件判断：条件成立才执行下面缩进的代码
                    stop_reason = choice["finish_reason"]  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查

        content: list[Any] = []  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        if reasoning_parts:  # 条件判断：条件成立才执行下面缩进的代码
            content.append(ThinkingBlock("".join(reasoning_parts)))  # 往列表末尾追加一个元素
        if text_parts:  # 条件判断：条件成立才执行下面缩进的代码
            content.append(TextBlock("".join(text_parts)))  # 往列表末尾追加一个元素
        for index in sorted(calls):  # 循环遍历：依次取出序列里的每个元素
            entry = calls[index]  # 给变量 entry 赋值；冒号后面是类型提示，不强制检查
            if not entry.get("name"):  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            args: Any  # 执行一行 Python 代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                args = json.loads(entry.get("args") or "{}")  # 把 JSON 字符串解析成 Python 字典/列表
            except json.JSONDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                args = {"_raw_input": entry.get("args")}  # 安全读取字典的值：键不存在时返回默认值而不报错
            block = ToolUseBlock(  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
                id=entry.get("id") or f"toolu_{index:04d}",  # 安全读取字典的值：键不存在时返回默认值而不报错
                name=entry["name"],  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
                input=args if isinstance(args, dict) else {"value": args},  # 给变量 input 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            content.append(block)  # 往列表末尾追加一个元素
            yield ToolUseReady(block)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

        if usage.total_tokens == 0:  # 条件判断：条件成立才执行下面缩进的代码
            # 部分本地服务器流式响应里不带 usage，只能粗略估算输出 token。
            usage = Usage(output_tokens=max(1, len("".join(text_parts)) // 4))  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
        yield TurnDone(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            content=content,  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
            usage=usage,  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
            stop_reason="tool_use" if stop_reason in ("tool_calls", "function_call") else stop_reason,  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    async def _complete_once(self, *, system: str, messages: list[Message],  # 定义异步函数 _complete_once：调用时要 await，不会卡住整个程序
                             max_tokens: int, temperature: float) -> str:  # 执行一行 Python 代码
        body = self._body(  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
            system=system, messages=messages, tools=[],  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
            max_tokens=max_tokens, temperature=temperature, stream=False,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        response = await self._client.post(self._url(), headers=self._headers(), json=body)  # 给变量 response 赋值；冒号后面是类型提示，不强制检查
        if response.status_code >= 400:  # 条件判断：条件成立才执行下面缩进的代码
            _raise_for_status(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                response.status_code, response.text, response.headers.get("retry-after")  # 安全读取字典的值：键不存在时返回默认值而不报错
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        data = response.json()  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
        choices = data.get("choices") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not choices:  # 条件判断：条件成立才执行下面缩进的代码
            return ""  # 返回结果并结束当前函数；没有值就返回 None
        text = (choices[0].get("message") or {}).get("content")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if isinstance(text, list):  # 条件判断：条件成立才执行下面缩进的代码
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))  # 安全读取字典的值：键不存在时返回默认值而不报错
        return (text or "").strip()  # 返回结果并结束当前函数；没有值就返回 None
