"""离线模拟供应商：不需要 API Key 就能跑通整个流程（yot --mock）。

Deterministic offline provider used for demos and tests.

为什么需要它：
  * 新手体验：没有 Key 也能 run.cmd --mock 看完整界面和工具链；
  * 自动化测试：返回内容固定（deterministic），测试断言才稳定。

它和其他供应商一样实现 Provider.stream()，会"假装"流式吐出一段 Markdown
文本，并在你问到特定关键词时模拟工具调用，从而把 agent.py 的主循环
（请求 -> 工具 -> 回填 -> 再来一轮）完整走一遍。真实请求不会发生。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
from typing import Any, AsyncIterator  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..types import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    Message,  # 执行一行 Python 代码
    TextBlock,  # 执行一行 Python 代码
    ToolResultBlock,  # 执行一行 Python 代码
    ToolUseBlock,  # 执行一行 Python 代码
    Usage,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from .base import Provider, StreamEvent, TextDelta, ThinkingDelta, ToolUseReady, TurnDone  # 从指定模块导入名称（相对导入时点号表示当前包）


# 经典 conhost（cmd.exe）的控制台字体不含 emoji 字形，实测 📖 ✏️ 🖥️ 🌐 🗂️ 🤖
# 会被渲染成方框（豆腐块）。这里统一改用「实测一定能显示」的几何符号：
# ▤ ▣ » → ▦ ◆ —— 语义对应且在 cmd.exe / Windows Terminal 下都正常。
DEMO_TEXT = """## 你好，我是 **YotCode**

这是一个 Python 复刻版的 Claude Code —— 终端里的 AI 编程搭档。当前运行在 **mock 模式**（无需 API Key），所有 UI 与工具链都是真实的。

### 我可以做什么

- ▤ 读取、搜索并理解整个代码库
- ▣ 精确编辑文件（带 diff 预览）
- » 执行 shell 命令、后台任务
- → 抓取网页、搜索资料
- ▦ 维护 TODO 列表，拆解复杂任务
- ◆ 派生子 agent 并行探索代码
- ⛓ 用任务图编排多步工作（依赖、并发、失败重试）
- ⏪ 改文件前自动留检查点，一条命令就能回退

### 快速开始

```bash
# 配置密钥后即可连接真实模型
export ANTHROPIC_API_KEY=sk-ant-...
yot
```

> 提示：输入 `/help` 查看所有命令；按 `Shift+Tab` 切换权限模式；`Esc` 可随时打断生成。

试着让我「列出当前目录的文件」，我会真的调用工具去查看。"""


class MockProvider(Provider):  # 定义类 MockProvider，继承 Provider
    name = "mock"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    supports_images = False  # 给变量 supports_images 赋值；冒号后面是类型提示，不强制检查

    def __init__(self, **kwargs: Any) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        kwargs.setdefault("api_key", "")  # 执行一行 Python 代码
        kwargs.setdefault("base_url", "mock://local")  # 执行一行 Python 代码
        kwargs.setdefault("model", "mock-claude")  # 执行一行 Python 代码
        super().__init__(**kwargs)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self._turns = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    async def _stream_once(self, *, system: str, messages: list[Message],  # 定义异步函数 _stream_once：调用时要 await，不会卡住整个程序
                           tools: list[dict[str, Any]], max_tokens: int,  # 执行一行 Python 代码
                           temperature: float | None, thinking: bool,  # 执行一行 Python 代码
                           cancel: asyncio.Event | None = None) -> AsyncIterator[StreamEvent]:  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
        self._turns += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        last = messages[-1] if messages else None  # 给变量 last 赋值；冒号后面是类型提示，不强制检查
        last_text = last.text() if last else ""  # 给变量 last_text 赋值；冒号后面是类型提示，不强制检查
        has_results = bool(  # 给变量 has_results 赋值；冒号后面是类型提示，不强制检查
            last and any(isinstance(b, ToolResultBlock) for b in last.content)  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

        if has_results:  # 条件判断：条件成立才执行下面缩进的代码
            results = [b for b in last.content if isinstance(b, ToolResultBlock)]  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
            lines = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            for result in results[-3:]:  # 循环遍历：依次取出序列里的每个元素
                text = str(result.content)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
                preview = "\n".join(text.splitlines()[:12])  # 给变量 preview 赋值；冒号后面是类型提示，不强制检查
                lines.append(f"```text\n{preview}\n```")  # 往列表末尾追加一个元素
            summary = (  # 给变量 summary 赋值；冒号后面是类型提示，不强制检查
                "### 工具执行完成\n\n"  # 执行一行 Python 代码
                + "\n\n".join(lines)  # 执行一行 Python 代码
                + "\n\n这就是真实的工具调用结果 —— 换成真实模型后，我会根据它们继续推理。"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            async for event in self._emit_text(summary, cancel):  # 异步循环：逐个获取异步迭代器产出的值
                yield event  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            return  # 返回结果并结束当前函数；没有值就返回 None

        lowered = last_text.lower()  # 给变量 lowered 赋值；冒号后面是类型提示，不强制检查
        if any(k in lowered for k in ("列", "list", "目录", "文件")):  # 条件判断：条件成立才执行下面缩进的代码
            block = ToolUseBlock.new("LS", {"path": ".", "ignore": []})  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
            yield ToolUseReady(block)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            for event in self._done_with([block]):  # 循环遍历：依次取出序列里的每个元素
                yield event  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            return  # 返回结果并结束当前函数；没有值就返回 None
        if "todo" in lowered or "待办" in lowered:  # 条件判断：条件成立才执行下面缩进的代码
            block = ToolUseBlock.new("TodoWrite", {"todos": [  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
                {"content": "阅读项目结构", "status": "completed", "activeForm": "阅读项目结构"},  # 执行一行 Python 代码
                {"content": "实现一个 demo 功能", "status": "in_progress", "activeForm": "实现 demo 功能"},  # 执行一行 Python 代码
                {"content": "运行测试并验证", "status": "pending", "activeForm": "运行测试"},  # 执行一行 Python 代码
            ]})  # 执行一行 Python 代码
            yield ToolUseReady(block)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            for event in self._done_with([block]):  # 循环遍历：依次取出序列里的每个元素
                yield event  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            return  # 返回结果并结束当前函数；没有值就返回 None

        if thinking:  # 条件判断：条件成立才执行下面缩进的代码
            thinking_text = (  # 给变量 thinking_text 赋值；冒号后面是类型提示，不强制检查
                "用户在体验这个 Python 版 Claude Code。先展示一段结构清晰、"  # 执行一行 Python 代码
                "带代码块和列表的 markdown，再提示可用命令。"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            for chunk in self._chunks(thinking_text, 12):  # 循环遍历：依次取出序列里的每个元素
                self.check_cancel(cancel)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                yield ThinkingDelta(chunk)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                await asyncio.sleep(0.01)  # 等待异步操作完成，期间让出执行权给别的任务

        async for event in self._emit_text(DEMO_TEXT, cancel):  # 异步循环：逐个获取异步迭代器产出的值
            yield event  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self._done(DEMO_TEXT)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    async def _emit_text(self, text: str, cancel: asyncio.Event | None) -> AsyncIterator[StreamEvent]:  # 定义异步函数 _emit_text：调用时要 await，不会卡住整个程序
        for chunk in self._chunks(text, 18):  # 循环遍历：依次取出序列里的每个元素
            self.check_cancel(cancel)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            yield TextDelta(chunk)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            await asyncio.sleep(0.006)  # 等待异步操作完成，期间让出执行权给别的任务

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def _chunks(text: str, size: int) -> list[str]:  # 定义函数 _chunks：self 相当于 Java 的 this，必须写在第一个参数
        return [text[i:i + size] for i in range(0, len(text), size)]  # 返回结果并结束当前函数；没有值就返回 None

    def _done_with(self, blocks: list[Any]) -> list[StreamEvent]:  # 定义函数 _done_with：self 相当于 Java 的 this，必须写在第一个参数
        return [TurnDone(  # 返回结果并结束当前函数；没有值就返回 None
            content=blocks,  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
            usage=Usage(input_tokens=120, output_tokens=32),  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
            stop_reason="tool_use",  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查
        )]  # 执行一行 Python 代码

    def _done(self, text: str) -> StreamEvent:  # 定义函数 _done：self 相当于 Java 的 this，必须写在第一个参数
        return TurnDone(  # 返回结果并结束当前函数；没有值就返回 None
            content=[TextBlock(text)] if text else [],  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
            usage=Usage(input_tokens=120, output_tokens=max(1, len(text) // 4)),  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
            stop_reason="end_turn",  # 给变量 stop_reason 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    async def _complete_once(self, *, system: str, messages: list[Message],  # 定义异步函数 _complete_once：调用时要 await，不会卡住整个程序
                             max_tokens: int, temperature: float) -> str:  # 执行一行 Python 代码
        last = messages[-1].text() if messages else ""  # 给变量 last 赋值；冒号后面是类型提示，不强制检查
        return f"(mock summary) {last[:400]}"  # 返回结果并结束当前函数；没有值就返回 None
