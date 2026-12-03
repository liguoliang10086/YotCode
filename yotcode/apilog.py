"""API 交互日志：把"发给大模型的请求"和"大模型返回的内容"完整写进文本日志。

日志文件位置：项目根目录/.yotcode/api-log.txt

重要行为（为研究日志而设计）：
  - 追加模式：每次启动、每次调用都往同一个文件尾部追加，绝不覆盖历史。
  - 不截断：system 提示词、全部 messages、每个流式事件的完整内容、工具结果、
    甚至图片的 base64 数据，全部原样完整写入。文件会持续增长，请自行管理磁盘。
  - 日志失败绝不影响正常对话：写文件出错时静默关闭日志。

记录内容（每一轮模型请求一条）：
  - 请求：system 提示词、messages（每条消息的内容块，标准 JSON）、工具清单、参数
  - 响应：每个流式事件的完整内容（thinking / text / tool_use / usage）
  - 元信息：时间、供应商、模型、耗时、第几次调用
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
from datetime import datetime  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .types import Message, block_to_dict  # 从指定模块导入名称（相对导入时点号表示当前包）


class ApiLogger:  # 定义类 ApiLogger
    """把每次请求/响应完整追加进日志文件（不截断、不清空历史）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, path: Path) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.path = path  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.enabled = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._call_no = 0          # 本次进程里第几次调用模型
        self._started_at = time.time()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def clear(self) -> None:  # 定义函数 clear：self 相当于 Java 的 this，必须写在第一个参数
        """确保日志文件存在并写入一个会话分隔标记。

        注意：这里【不会清空】已有内容——只用追加方式写一条"新会话开始"分隔，
        历史日志永久保留，方便跨多次启动研究。
        """
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.path.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
            marker = (  # 给变量 marker 赋值；冒号后面是类型提示，不强制检查
                "\n\n"  # 执行一行 Python 代码
                + "#" * 72 + "\n"  # 执行一行 Python 代码
                + f"# 新会话开始  {datetime.now():%Y-%m-%d %H:%M:%S}\n"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                + "#" * 72 + "\n"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            with self.path.open("a", encoding="utf-8") as handle:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                handle.write(marker)  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            self.enabled = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def start_interaction(self, prompt: str = "") -> None:
        """标记【一次完整交互】开始：一次 Agent.run() 可能包含多轮 HTTP 请求。

        和 clear() 的区别：clear() 是进程启动标记；这里是用户每说一句话的标记。
        交互结束后配对调用 finish_interaction()，中间的所有模型调用都归属这一次。
        """
        if not self.enabled:
            return
        self._interaction_started = time.time()
        self._interaction_calls = 0
        preview = " ".join(str(prompt).split())[:160]  # 只取一行摘要，完整问题仍在每个请求里
        marker = (
            "\n\n"
            + "▶" * 36 + "\n"
            + f"▶ 交互开始 (INTERACTION START)  {datetime.now():%Y-%m-%d %H:%M:%S}\n"
            + f"▶ 用户输入: {preview}\n"
            + "▶" * 36 + "\n"
        )
        self._write(marker)

    def finish_interaction(self) -> None:
        """标记本次交互结束，并汇总这次交互里发生了几次模型调用。"""
        if not self.enabled:
            return
        started = getattr(self, "_interaction_started", time.time())
        count = getattr(self, "_interaction_calls", 0)
        marker = (
            "\n"
            + "■" * 36 + "\n"
            + f"■ 交互结束 (INTERACTION END)    {datetime.now():%Y-%m-%d %H:%M:%S}\n"
            + f"■ 本次交互共 {count} 次模型调用，耗时 {time.time() - started:.2f}s\n"
            + "■" * 36 + "\n"
        )
        self._write(marker)

    def start_call(self) -> dict[str, Any]:  # 定义函数 start_call：self 相当于 Java 的 this，必须写在第一个参数
        """开始一次模型调用，返回上下文字典供 record_event / finish_call 使用。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        self._call_no += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._interaction_calls = getattr(self, "_interaction_calls", 0) + 1
        return {  # 返回结果并结束当前函数；没有值就返回 None
            "call_no": self._call_no,  # 执行一行 Python 代码
            "started": time.time(),  # 执行一行 Python 代码
            "events": [],          # (相对秒, 事件类型, 完整内容)
            "parts": {"text": [], "thinking": [], "tool": []},  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def record_request(  # 定义函数 record_request：self 相当于 Java 的 this，必须写在第一个参数
        self,  # 执行一行 Python 代码
        ctx: dict[str, Any],  # 执行一行 Python 代码
        *,  # 执行一行 Python 代码
        provider: str,  # 执行一行 Python 代码
        model: str,  # 执行一行 Python 代码
        system: str,  # 执行一行 Python 代码
        messages: list[Message],  # 执行一行 Python 代码
        tools: list[dict[str, Any]],  # 执行一行 Python 代码
        max_tokens: int | None,  # 执行一行 Python 代码
        temperature: float | None,  # 执行一行 Python 代码
        thinking: bool,  # 执行一行 Python 代码
    ) -> None:  # 执行一行 Python 代码
        """把发出去的完整请求写进日志（system / messages / 工具 / 参数全部完整）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        lines = [  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            f"【第 {ctx['call_no']} 次模型调用】"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            f"{datetime.now():%H:%M:%S}  provider={provider}  model={model}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            "",  # 执行一行 Python 代码
            "─── 请求 (REQUEST) ───",  # 执行一行 Python 代码
            f"参数: max_tokens={max_tokens}  temperature={temperature}  thinking={thinking}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            f"工具数: {len(tools)}  ->  {', '.join(t.get('name', '?') for t in tools) or '(无)'}",  # 安全读取字典的值：键不存在时返回默认值而不报错
            "",  # 执行一行 Python 代码
            "system 提示词:",  # 执行一行 Python 代码
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        lines.append(_indent(system) if system else "(空)")  # 往列表末尾追加一个元素
        lines.append("")  # 往列表末尾追加一个元素
        lines.append("messages（发给模型的完整对话历史，标准 JSON 格式）:")  # 往列表末尾追加一个元素
        for index, msg in enumerate(messages):  # 循环遍历：依次取出序列里的每个元素
            lines.append(f"  [{index}] role={msg.role}")  # 往列表末尾追加一个元素
            for block in msg.content:  # 循环遍历：依次取出序列里的每个元素
                lines.append(_indent(_format_block_json(block), 6))  # 往列表末尾追加一个元素
        lines.append("")  # 往列表末尾追加一个元素
        # 完整的工具 schema 也写进去，方便研究发给模型的工具定义
        if tools:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append("tools schema（发给模型的完整工具定义，标准 JSON 格式）:")  # 往列表末尾追加一个元素
            lines.append(json.dumps(tools, ensure_ascii=False, indent=2))  # 把 Python 对象序列化成 JSON 字符串
            lines.append("")  # 往列表末尾追加一个元素
        self._write("\n".join(lines))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def record_event(self, ctx: dict[str, Any], event: Any) -> None:  # 定义函数 record_event：self 相当于 Java 的 this，必须写在第一个参数
        """记录流式返回里的每一个事件的【完整内容】（不截断）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        offset = time.time() - ctx["started"]  # 给变量 offset 赋值；冒号后面是类型提示，不强制检查
        kind = type(event).__name__  # 给变量 kind 赋值；冒号后面是类型提示，不强制检查
        if kind == "TextDelta":  # 条件判断：条件成立才执行下面缩进的代码
            ctx["parts"]["text"].append(event.text)  # 往列表末尾追加一个元素
            content = event.text  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        elif kind == "ThinkingDelta":  # 否则如果：前面条件都不成立时，再判断这个条件
            ctx["parts"]["thinking"].append(event.text)  # 往列表末尾追加一个元素
            content = event.text  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        elif kind == "ToolUseReady":  # 否则如果：前面条件都不成立时，再判断这个条件
            blk = event.block  # 给变量 blk 赋值；冒号后面是类型提示，不强制检查
            ctx["parts"]["tool"].append(blk)  # 往列表末尾追加一个元素
            # 工具名 + 完整参数 JSON（不截断）
            content = f"{blk.name} {json.dumps(blk.input, ensure_ascii=False)}"  # 把 Python 对象序列化成 JSON 字符串
        elif kind == "TurnDone":  # 否则如果：前面条件都不成立时，再判断这个条件
            # 结束事件：stop_reason + 用量 + 完整内容块
            usage = getattr(event, "usage", None)  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
            usage_json = _usage_to_json(usage)  # 给变量 usage_json 赋值；冒号后面是类型提示，不强制检查
            content = (  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
                f"stop_reason={event.stop_reason}  blocks={len(event.content)}  "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                f"usage={usage_json}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        else:  # 否则：上面条件都不成立时执行这里
            content = str(event)  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        ctx["events"].append((offset, kind, content))  # 往列表末尾追加一个元素

    def finish_call(self, ctx: dict[str, Any], *, error: str = "") -> None:  # 定义函数 finish_call：self 相当于 Java 的 this，必须写在第一个参数
        """把响应汇总和耗时写进日志（每次调用结束必须调用）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.enabled:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        elapsed = time.time() - ctx["started"]  # 给变量 elapsed 赋值；冒号后面是类型提示，不强制检查
        parts = ctx["parts"]  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
        lines = [  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            "─── 响应 (RESPONSE) ───",  # 执行一行 Python 代码
            f"耗时: {elapsed:.2f}s",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if error:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append(f"错误: {error}")  # 往列表末尾追加一个元素
        if parts["thinking"]:  # 条件判断：条件成立才执行下面缩进的代码
            lines += ["", "thinking（思考过程，完整）:", _indent("".join(parts["thinking"]))]  # 执行一行 Python 代码
        if parts["text"]:  # 条件判断：条件成立才执行下面缩进的代码
            lines += ["", "text（正文回答，完整）:", _indent("".join(parts["text"]))]  # 执行一行 Python 代码
        if parts["tool"]:  # 条件判断：条件成立才执行下面缩进的代码
            lines += ["", "tool_use（工具调用请求，完整）:"]  # 执行一行 Python 代码
            for blk in parts["tool"]:  # 循环遍历：依次取出序列里的每个元素
                lines.append(_indent(f"{blk.name}: {json.dumps(blk.input, ensure_ascii=False)}"))  # 把 Python 对象序列化成 JSON 字符串
        # 每个流式事件的完整内容（不截断，含时间戳）
        lines += ["", f"事件流共 {len(ctx['events'])} 个事件（完整内容）:"]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        for offset, kind, content in ctx["events"]:  # 循环遍历：依次取出序列里的每个元素
            lines.append(f"  +{offset:6.2f}s  {kind:<14} {content}")  # 往列表末尾追加一个元素
        lines += ["", "=" * 72, ""]  # 执行一行 Python 代码
        self._write("\n".join(lines))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _write(self, text: str) -> None:  # 定义函数 _write：self 相当于 Java 的 this，必须写在第一个参数
        """以追加模式写入（绝不覆盖）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            with self.path.open("a", encoding="utf-8") as handle:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                handle.write(text + "\n")  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            self.enabled = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


def _indent(text: str, spaces: int = 4) -> str:  # 定义函数 _indent：self 相当于 Java 的 this，必须写在第一个参数
    """给多行文本统一加缩进，方便在日志里区分层级。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    pad = " " * spaces  # 给变量 pad 赋值；冒号后面是类型提示，不强制检查
    return "\n".join(pad + line for line in str(text).splitlines())  # 返回结果并结束当前函数；没有值就返回 None


def _usage_to_json(usage: Any) -> str:  # 定义函数 _usage_to_json：self 相当于 Java 的 this，必须写在第一个参数
    """把 Usage 对象转成 JSON 字符串（不截断）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if usage is None:  # 条件判断：条件成立才执行下面缩进的代码
        return "null"  # 返回结果并结束当前函数；没有值就返回 None
    if isinstance(usage, dict):  # 条件判断：条件成立才执行下面缩进的代码
        return json.dumps(usage, ensure_ascii=False)  # 返回结果并结束当前函数；没有值就返回 None
    data = getattr(usage, "__dict__", None)  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
    if data is not None:  # 条件判断：条件成立才执行下面缩进的代码
        return json.dumps(data, ensure_ascii=False, default=str)  # 返回结果并结束当前函数；没有值就返回 None
    return str(usage)  # 返回结果并结束当前函数；没有值就返回 None


def _format_block_json(block: Any) -> str:  # 定义函数 _format_block_json：self 相当于 Java 的 this，必须写在第一个参数
    """把内容块转成标准 JSON（双引号、true/false），完整保留所有内容不截断。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if type(block).__name__ == "ImageBlock":  # 条件判断：条件成立才执行下面缩进的代码
        # 图片 base64 也完整写入（用户要求不截断）；有文件名则一并记录。
        payload = {  # 给变量 payload 赋值；冒号后面是类型提示，不强制检查
            "type": "image",  # 执行一行 Python 代码
            "media_type": block.media_type,  # 执行一行 Python 代码
            "data": block.data,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        filename = getattr(block, "filename", None)  # 给变量 filename 赋值；冒号后面是类型提示，不强制检查
        if filename:  # 条件判断：条件成立才执行下面缩进的代码
            payload["filename"] = filename  # 执行一行 Python 代码
        return json.dumps(payload, ensure_ascii=False)  # 返回结果并结束当前函数；没有值就返回 None
    data = block_to_dict(block)  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
    return json.dumps(data, ensure_ascii=False, indent=2)  # 返回结果并结束当前函数；没有值就返回 None
