"""Anthropic Messages API 供应商（流式）。

请求地址默认为 https://api.anthropic.com/v1/messages，鉴权头是 x-api-key。
流式响应是一串 SSE 事件，核心映射关系：
  message_start                  -> 初始 usage
  content_block_start            -> 新建 text / thinking / tool_use 块
  content_block_delta            -> text_delta / thinking_delta / input_json_delta
  content_block_stop             -> tool_use 的 JSON 参数拼接完成，产出 ToolUseReady
  message_delta                  -> stop_reason 与最终 usage
  message_stop                   -> 本轮结束

系统提示和工具定义都加了 cache_control，命中 Anthropic prompt caching 时可省钱。

Java 背景速览（本文件常见写法）
--------------------------------
* ``async with httpx.AsyncClient() as client:``：异步 HTTP 客户端 + 上下文管理器，
  离开 with 自动关闭连接；类似 Java 的 try-with-resources 包住 OkHttp client。
* ``client.stream("POST", url, json=body, headers=headers)``：流式请求；
  ``json=`` 参数会自动把 dict 序列化成 JSON 请求体。
* ``async for line in response.aiter_lines():``：逐行读 SSE；Java 里要用 BufferedReader
  自己循环 readLine()。
* ``json.loads(data[6:])``：SSE 的 data 行以 "data: " 开头，切掉前 6 个字符再解析。
* 这里没有用类继承，而是把 SSE 事件用一串 if/elif 翻译，是因为协议种类固定、
  映射逻辑集中在一处更好读；Java 里可能会用 switch + 策略类。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
from typing import Any, AsyncIterator  # 从指定模块导入名称（相对导入时点号表示当前包）

import httpx  # 导入 httpx 模块，之后可以用 模块名.功能 调用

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
    Interrupted,  # 执行一行 Python 代码
    ModelError,  # 执行一行 Python 代码
    Provider,  # 执行一行 Python 代码
    StreamEvent,  # 执行一行 Python 代码
    TextDelta,  # 执行一行 Python 代码
    ThinkingDelta,  # 执行一行 Python 代码
    ToolUseReady,  # 执行一行 Python 代码
    TurnDone,  # 执行一行 Python 代码
    _raise_for_status,  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    iter_sse,  # 执行一行 Python 代码
    usage_from_anthropic,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

ANTHROPIC_VERSION = "2023-06-01"  # 给变量 ANTHROPIC_VERSION 赋值；冒号后面是类型提示，不强制检查


def _convert_result_content(content: str | list[Any]) -> Any:  # 定义函数 _convert_result_content：self 相当于 Java 的 this，必须写在第一个参数
    if isinstance(content, str):  # 条件判断：条件成立才执行下面缩进的代码
        return content  # 返回结果并结束当前函数；没有值就返回 None
    out: list[dict[str, Any]] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    for block in content:  # 循环遍历：依次取出序列里的每个元素
        if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
            out.append({"type": "text", "text": block.text})  # 往列表末尾追加一个元素
        elif isinstance(block, ImageBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
            out.append({  # 往列表末尾追加一个元素
                "type": "image",  # 执行一行 Python 代码
                "source": {  # 执行一行 Python 代码
                    "type": "base64",  # 执行一行 Python 代码
                    "media_type": block.media_type,  # 执行一行 Python 代码
                    "data": block.data,  # 执行一行 Python 代码
                },  # 执行一行 Python 代码
            })  # 执行一行 Python 代码
    return out or "(empty)"  # 返回结果并结束当前函数；没有值就返回 None


def convert_messages(messages: list[Message]) -> list[dict[str, Any]]:  # 定义函数 convert_messages：self 相当于 Java 的 this，必须写在第一个参数
    out: list[dict[str, Any]] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    for message in messages:  # 循环遍历：依次取出序列里的每个元素
        blocks: list[dict[str, Any]] = []  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
        for block in message.content:  # 循环遍历：依次取出序列里的每个元素
            if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
                if block.text:  # 条件判断：条件成立才执行下面缩进的代码
                    blocks.append({"type": "text", "text": block.text})  # 往列表末尾追加一个元素
            elif isinstance(block, ImageBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
                blocks.append({  # 往列表末尾追加一个元素
                    "type": "image",  # 执行一行 Python 代码
                    "source": {  # 执行一行 Python 代码
                        "type": "base64",  # 执行一行 Python 代码
                        "media_type": block.media_type,  # 执行一行 Python 代码
                        "data": block.data,  # 执行一行 Python 代码
                    },  # 执行一行 Python 代码
                })  # 执行一行 Python 代码
            elif isinstance(block, ThinkingBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
                # The API only accepts signed thinking blocks from a previous turn.
                if block.signature:  # 条件判断：条件成立才执行下面缩进的代码
                    blocks.append({  # 往列表末尾追加一个元素
                        "type": "thinking",  # 执行一行 Python 代码
                        "thinking": block.thinking,  # 执行一行 Python 代码
                        "signature": block.signature,  # 执行一行 Python 代码
                    })  # 执行一行 Python 代码
            elif isinstance(block, ToolUseBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
                blocks.append({  # 往列表末尾追加一个元素
                    "type": "tool_use",  # 执行一行 Python 代码
                    "id": block.id,  # 执行一行 Python 代码
                    "name": block.name,  # 执行一行 Python 代码
                    "input": block.input or {},  # 执行一行 Python 代码
                })  # 执行一行 Python 代码
            elif isinstance(block, ToolResultBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
                item = {  # 给变量 item 赋值；冒号后面是类型提示，不强制检查
                    "type": "tool_result",  # 执行一行 Python 代码
                    "tool_use_id": block.tool_use_id,  # 执行一行 Python 代码
                    "content": _convert_result_content(block.content),  # 执行一行 Python 代码
                }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                if block.is_error:  # 条件判断：条件成立才执行下面缩进的代码
                    item["is_error"] = True  # 执行一行 Python 代码
                blocks.append(item)  # 往列表末尾追加一个元素
        if not blocks:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if out and out[-1]["role"] == message.role:  # 条件判断：条件成立才执行下面缩进的代码
            out[-1]["content"].extend(blocks)  # 执行一行 Python 代码
        else:  # 否则：上面条件都不成立时执行这里
            out.append({"role": message.role, "content": blocks})  # 往列表末尾追加一个元素
    return out  # 返回结果并结束当前函数；没有值就返回 None


class AnthropicProvider(Provider):  # 定义类 AnthropicProvider，继承 Provider
    name = "anthropic"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    supports_thinking = True  # 给变量 supports_thinking 赋值；冒号后面是类型提示，不强制检查

    def _headers(self, thinking: bool = False) -> dict[str, str]:  # 定义函数 _headers：self 相当于 Java 的 this，必须写在第一个参数
        headers = {  # 给变量 headers 赋值；冒号后面是类型提示，不强制检查
            "content-type": "application/json",  # 执行一行 Python 代码
            "x-api-key": self.api_key or "",  # 执行一行 Python 代码
            "anthropic-version": ANTHROPIC_VERSION,  # 执行一行 Python 代码
            "user-agent": "yotcode/0.1.0",  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if self.api_key:  # 条件判断：条件成立才执行下面缩进的代码
            # Helpful for proxies / Anthropic-compatible gateways.
            headers["authorization"] = f"Bearer {self.api_key}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if thinking:  # 条件判断：条件成立才执行下面缩进的代码
            headers["anthropic-beta"] = "interleaved-thinking-2025-05-14"  # 执行一行 Python 代码
        return headers  # 返回结果并结束当前函数；没有值就返回 None

    def _body(  # 定义函数 _body：self 相当于 Java 的 this，必须写在第一个参数
        self,  # 执行一行 Python 代码
        *,  # 执行一行 Python 代码
        system: str,  # 执行一行 Python 代码
        messages: list[Message],  # 执行一行 Python 代码
        tools: list[dict[str, Any]],  # 执行一行 Python 代码
        max_tokens: int,  # 执行一行 Python 代码
        temperature: float | None,  # 执行一行 Python 代码
        thinking: bool,  # 执行一行 Python 代码
        stream: bool,  # 执行一行 Python 代码
    ) -> dict[str, Any]:  # 执行一行 Python 代码
        body: dict[str, Any] = {  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
            "model": self.model,  # 执行一行 Python 代码
            "max_tokens": max_tokens,  # 执行一行 Python 代码
            "messages": convert_messages(messages),  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if system:  # 条件判断：条件成立才执行下面缩进的代码
            body["system"] = [{  # 执行一行 Python 代码
                "type": "text",  # 执行一行 Python 代码
                "text": system,  # 执行一行 Python 代码
                "cache_control": {"type": "ephemeral"},  # 执行一行 Python 代码
            }]  # 执行一行 Python 代码
        if tools:  # 条件判断：条件成立才执行下面缩进的代码
            tool_defs = []  # 给变量 tool_defs 赋值；冒号后面是类型提示，不强制检查
            for tool in tools:  # 循环遍历：依次取出序列里的每个元素
                item = {  # 给变量 item 赋值；冒号后面是类型提示，不强制检查
                    "name": tool["name"],  # 执行一行 Python 代码
                    "description": tool.get("description", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                    "input_schema": tool.get("input_schema") or {"type": "object"},  # 安全读取字典的值：键不存在时返回默认值而不报错
                }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                tool_defs.append(item)  # 往列表末尾追加一个元素
            # Cache the tool definitions too -- they are stable per session.
            tool_defs[-1]["cache_control"] = {"type": "ephemeral"}  # 执行一行 Python 代码
            body["tools"] = tool_defs  # 执行一行 Python 代码
        if thinking and self.supports_thinking:  # 条件判断：条件成立才执行下面缩进的代码
            budget = max(1024, min(8192, max_tokens // 2))  # 给变量 budget 赋值；冒号后面是类型提示，不强制检查
            if budget >= max_tokens:  # 条件判断：条件成立才执行下面缩进的代码
                budget = max(512, max_tokens - 1024)  # 给变量 budget 赋值；冒号后面是类型提示，不强制检查
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}  # 执行一行 Python 代码
            body["max_tokens"] = max(max_tokens, budget + 1024)  # 执行一行 Python 代码
            # Extended thinking requires temperature=1; omit the parameter.
        elif temperature is not None:  # 否则如果：前面条件都不成立时，再判断这个条件
            body["temperature"] = temperature  # 执行一行 Python 代码
        if stream:  # 条件判断：条件成立才执行下面缩进的代码
            body["stream"] = True  # 执行一行 Python 代码
        return body  # 返回结果并结束当前函数；没有值就返回 None

    def _url(self) -> str:  # 定义函数 _url：self 相当于 Java 的 this，必须写在第一个参数
        base = self.base_url  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
        if base.endswith("/v1/messages"):  # 条件判断：条件成立才执行下面缩进的代码
            return base  # 返回结果并结束当前函数；没有值就返回 None
        if base.endswith("/v1"):  # 条件判断：条件成立才执行下面缩进的代码
            return base + "/messages"  # 返回结果并结束当前函数；没有值就返回 None
        return base + "/v1/messages"  # 返回结果并结束当前函数；没有值就返回 None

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
        body = self._body(  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
            system=system, messages=messages, tools=tools,  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
            max_tokens=max_tokens, temperature=temperature,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
            thinking=thinking, stream=True,  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        # Anthropic 的流式事件按 index 推送；这里用字典累积每个内容块，
        # 等 content_block_stop 时再组装成完整的 ToolUseBlock。
        blocks: dict[int, dict[str, Any]] = {}  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
        tool_blocks: dict[int, ToolUseBlock] = {}  # 给变量 tool_blocks 赋值；冒号后面是类型提示，不强制检查
        usage = Usage()  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
        stop_reason = "end_turn"  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查
        order: list[int] = []  # 给变量 order 赋值；冒号后面是类型提示，不强制检查

        # 初始化 SSE 原文捕获（HTTP 报文日志用）；非流式响应时为 None
        if self._http_logger:  # 条件判断：条件成立才执行下面缩进的代码
            self._sse_capture.set([])  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        async with self._client.stream(  # 异步上下文管理器：离开时自动释放异步资源
            "POST", self._url(), headers=self._headers(thinking), json=body  # 执行一行 Python 代码
        ) as response:  # 执行一行 Python 代码
            if response.status_code >= 400:  # 条件判断：条件成立才执行下面缩进的代码
                raw = (await response.aread()).decode("utf-8", errors="replace")  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
                _raise_for_status(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                    response.status_code, raw, response.headers.get("retry-after")  # 安全读取字典的值：键不存在时返回默认值而不报错
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            async for data in iter_sse(response, self._sse_capture.get()):  # 异步循环：逐个获取异步迭代器产出的值
                self.check_cancel(cancel)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                kind = data.get("type")  # 安全读取字典的值：键不存在时返回默认值而不报错
                if kind == "message_start":  # 条件判断：条件成立才执行下面缩进的代码
                    msg = data.get("message") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                    usage = usage_from_anthropic(msg.get("usage") or {})  # 安全读取字典的值：键不存在时返回默认值而不报错
                elif kind == "content_block_start":  # 否则如果：前面条件都不成立时，再判断这个条件
                    index = int(data.get("index", len(order)))  # 安全读取字典的值：键不存在时返回默认值而不报错
                    block = data.get("content_block") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                    order.append(index)  # 往列表末尾追加一个元素
                    if block.get("type") == "tool_use":  # 条件判断：条件成立才执行下面缩进的代码
                        blocks[index] = {  # 执行一行 Python 代码
                            "type": "tool_use",  # 执行一行 Python 代码
                            "id": block.get("id") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
                            "name": block.get("name") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
                            "json": "",  # 执行一行 Python 代码
                            "input": block.get("input") or {},  # 安全读取字典的值：键不存在时返回默认值而不报错
                        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    elif block.get("type") == "thinking":  # 否则如果：前面条件都不成立时，再判断这个条件
                        blocks[index] = {  # 执行一行 Python 代码
                            "type": "thinking",  # 执行一行 Python 代码
                            "text": block.get("thinking") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
                            "signature": "",  # 执行一行 Python 代码
                        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    else:  # 否则：上面条件都不成立时执行这里
                        blocks[index] = {  # 执行一行 Python 代码
                            "type": "text",  # 执行一行 Python 代码
                            "text": block.get("text") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
                        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                elif kind == "content_block_delta":  # 否则如果：前面条件都不成立时，再判断这个条件
                    index = int(data.get("index", 0))  # 安全读取字典的值：键不存在时返回默认值而不报错
                    delta = data.get("delta") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                    dtype = delta.get("type")  # 安全读取字典的值：键不存在时返回默认值而不报错
                    entry = blocks.setdefault(index, {"type": "text", "text": ""})  # 给变量 entry 赋值；冒号后面是类型提示，不强制检查
                    if dtype == "text_delta":  # 条件判断：条件成立才执行下面缩进的代码
                        text = delta.get("text") or ""  # 安全读取字典的值：键不存在时返回默认值而不报错
                        entry["text"] = entry.get("text", "") + text  # 安全读取字典的值：键不存在时返回默认值而不报错
                        if text:  # 条件判断：条件成立才执行下面缩进的代码
                            yield TextDelta(text)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    elif dtype == "thinking_delta":  # 否则如果：前面条件都不成立时，再判断这个条件
                        text = delta.get("thinking") or ""  # 安全读取字典的值：键不存在时返回默认值而不报错
                        entry["text"] = entry.get("text", "") + text  # 安全读取字典的值：键不存在时返回默认值而不报错
                        if text:  # 条件判断：条件成立才执行下面缩进的代码
                            yield ThinkingDelta(text)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    elif dtype == "signature_delta":  # 否则如果：前面条件都不成立时，再判断这个条件
                        entry["signature"] = entry.get("signature", "") + (  # 安全读取字典的值：键不存在时返回默认值而不报错
                            delta.get("signature") or ""  # 安全读取字典的值：键不存在时返回默认值而不报错
                        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    elif dtype == "input_json_delta":  # 否则如果：前面条件都不成立时，再判断这个条件
                        entry["json"] = entry.get("json", "") + (  # 安全读取字典的值：键不存在时返回默认值而不报错
                            delta.get("partial_json") or ""  # 安全读取字典的值：键不存在时返回默认值而不报错
                        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                elif kind == "content_block_stop":  # 否则如果：前面条件都不成立时，再判断这个条件
                    index = int(data.get("index", 0))  # 安全读取字典的值：键不存在时返回默认值而不报错
                    entry = blocks.get(index)  # 安全读取字典的值：键不存在时返回默认值而不报错
                    if entry and entry.get("type") == "tool_use":  # 条件判断：条件成立才执行下面缩进的代码
                        raw_json = entry.get("json") or ""  # 安全读取字典的值：键不存在时返回默认值而不报错
                        parsed = entry.get("input") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                        if raw_json.strip():  # 条件判断：条件成立才执行下面缩进的代码
                            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                                parsed = json.loads(raw_json)  # 把 JSON 字符串解析成 Python 字典/列表
                            except json.JSONDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                                parsed = {"_raw_input": raw_json}  # 给变量 parsed 赋值；冒号后面是类型提示，不强制检查
                        block = ToolUseBlock(  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
                            id=entry.get("id") or f"toolu_{index:04d}",  # 安全读取字典的值：键不存在时返回默认值而不报错
                            name=entry.get("name") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
                            input=parsed if isinstance(parsed, dict) else {"value": parsed},  # 给变量 input 赋值；冒号后面是类型提示，不强制检查
                        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                        tool_blocks[index] = block  # 执行一行 Python 代码
                        yield ToolUseReady(block)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                elif kind == "message_delta":  # 否则如果：前面条件都不成立时，再判断这个条件
                    delta = data.get("delta") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                    if delta.get("stop_reason"):  # 条件判断：条件成立才执行下面缩进的代码
                        stop_reason = delta["stop_reason"]  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查
                    u = data.get("usage") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                    if u.get("output_tokens") is not None:  # 条件判断：条件成立才执行下面缩进的代码
                        usage.output_tokens = int(u["output_tokens"])  # 执行一行 Python 代码
                    if u.get("input_tokens") is not None:  # 条件判断：条件成立才执行下面缩进的代码
                        usage.input_tokens = int(u["input_tokens"])  # 执行一行 Python 代码
                    if u.get("cache_read_input_tokens") is not None:  # 条件判断：条件成立才执行下面缩进的代码
                        usage.cache_read_input_tokens = int(u["cache_read_input_tokens"])  # 执行一行 Python 代码
                    if u.get("cache_creation_input_tokens") is not None:  # 条件判断：条件成立才执行下面缩进的代码
                        usage.cache_creation_input_tokens = int(  # 执行一行 Python 代码
                            u["cache_creation_input_tokens"]  # 执行一行 Python 代码
                        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                elif kind == "error":  # 否则如果：前面条件都不成立时，再判断这个条件
                    err = data.get("error") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                    raise ModelError(  # 主动抛出异常，交给上层 except 处理
                        err.get("message") or "Anthropic API error",  # 安全读取字典的值：键不存在时返回默认值而不报错
                        retryable=err.get("type") in ("overloaded_error", "api_error"),  # 安全读取字典的值：键不存在时返回默认值而不报错
                        kind=str(err.get("type") or "api_error"),  # 安全读取字典的值：键不存在时返回默认值而不报错
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                elif kind == "message_stop":  # 否则如果：前面条件都不成立时，再判断这个条件
                    break  # 跳出当前循环，不再继续
            # 流读取完毕，把捕获到的 SSE data 原文回填到 HTTP 日志
            self.log_sse_body()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

        content: list[Any] = []  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        for index in sorted(blocks.keys()):  # 循环遍历：依次取出序列里的每个元素
            entry = blocks[index]  # 给变量 entry 赋值；冒号后面是类型提示，不强制检查
            if entry["type"] == "text":  # 条件判断：条件成立才执行下面缩进的代码
                if entry.get("text"):  # 条件判断：条件成立才执行下面缩进的代码
                    content.append(TextBlock(entry["text"]))  # 往列表末尾追加一个元素
            elif entry["type"] == "thinking":  # 否则如果：前面条件都不成立时，再判断这个条件
                if entry.get("text"):  # 条件判断：条件成立才执行下面缩进的代码
                    content.append(  # 往列表末尾追加一个元素
                        ThinkingBlock(entry["text"], entry.get("signature") or None)  # 安全读取字典的值：键不存在时返回默认值而不报错
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            elif entry["type"] == "tool_use":  # 否则如果：前面条件都不成立时，再判断这个条件
                block = tool_blocks.get(index)  # 安全读取字典的值：键不存在时返回默认值而不报错
                if block:  # 条件判断：条件成立才执行下面缩进的代码
                    content.append(block)  # 往列表末尾追加一个元素
        if stop_reason == "tool_use":  # 条件判断：条件成立才执行下面缩进的代码
            # Ensure tool blocks are present even if parsing was odd.
            for block in tool_blocks.values():  # 循环遍历：依次取出序列里的每个元素
                if block not in content:  # 条件判断：条件成立才执行下面缩进的代码
                    content.append(block)  # 往列表末尾追加一个元素
        yield TurnDone(content=content, usage=usage, stop_reason=stop_reason)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    async def _complete_once(self, *, system: str, messages: list[Message],  # 定义异步函数 _complete_once：调用时要 await，不会卡住整个程序
                             max_tokens: int, temperature: float) -> str:  # 执行一行 Python 代码
        body = self._body(  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
            system=system, messages=messages, tools=[],  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
            max_tokens=max_tokens, temperature=temperature,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
            thinking=False, stream=False,  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        response = await self._client.post(self._url(), headers=self._headers(), json=body)  # 给变量 response 赋值；冒号后面是类型提示，不强制检查
        if response.status_code >= 400:  # 条件判断：条件成立才执行下面缩进的代码
            _raise_for_status(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                response.status_code, response.text, response.headers.get("retry-after")  # 安全读取字典的值：键不存在时返回默认值而不报错
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        data = response.json()  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
        parts = []  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
        for block in data.get("content") or []:  # 循环遍历：依次取出序列里的每个元素
            if block.get("type") == "text":  # 条件判断：条件成立才执行下面缩进的代码
                parts.append(block.get("text") or "")  # 往列表末尾追加一个元素
        return "".join(parts).strip()  # 返回结果并结束当前函数；没有值就返回 None
