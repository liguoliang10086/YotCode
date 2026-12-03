"""并发工具执行的测试。

覆盖四件事：
  1. 标了 parallel_safe 的工具在同一轮里真的会并发跑（总耗时 ≈ 最慢那一个）；
  2. 回填给模型的 tool_result 顺序必须和模型请求的顺序一致；
  3. 有副作用的工具仍然串行，不会和别的工具抢同一个文件；
  4. 用户打断后，剩下的工具要明确标记成"未执行"，不能静默丢掉。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用

from yotcode.agent import Agent  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.base import Tool, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import ToolUseBlock  # 从指定模块导入名称（相对导入时点号表示当前包）


class _FakeProvider:  # 定义类 _FakeProvider
    """并发测试用不到真实模型，这里只要能构造出 Agent 即可。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    name = "fake"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查

    async def complete(self, **kwargs):  # pragma: no cover - 测试里不会调用
        return ""  # 返回结果并结束当前函数；没有值就返回 None

    async def aclose(self) -> None:  # 定义异步函数 aclose：调用时要 await，不会卡住整个程序
        return None  # 返回结果并结束当前函数；没有值就返回 None


class _ParallelTool(Tool):  # 定义类 _ParallelTool，继承 Tool
    """假的"只读"工具，只用来告诉 Agent 这个工具名可以并发。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, name: str) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.name = name  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.parallel_safe = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.read_only = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.requires_permission = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    async def run(self, data, ctx):  # pragma: no cover - 测试里不会真的调用
        return ToolResult("ok")  # 返回结果并结束当前函数；没有值就返回 None


class _SerialTool(_ParallelTool):  # 定义类 _SerialTool，继承 _ParallelTool
    """假的"有副作用"工具。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, name: str) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(name)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.parallel_safe = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.read_only = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


def _agent(tmp_path) -> Agent:  # 定义函数 _agent：self 相当于 Java 的 this，必须写在第一个参数
    return Agent(Config(cwd=tmp_path), _FakeProvider(), [])  # 返回结果并结束当前函数；没有值就返回 None


def _block(name: str, index: int) -> ToolUseBlock:  # 定义函数 _block：self 相当于 Java 的 this，必须写在第一个参数
    return ToolUseBlock(id=f"toolu_{index}", name=name, input={"i": index})  # 返回结果并结束当前函数；没有值就返回 None


async def test_parallel_safe_tools_overlap(tmp_path, monkeypatch):  # 定义异步函数 test_parallel_safe_tools_overlap：调用时要 await，不会卡住整个程序
    """三个只读工具应该同时跑起来，总耗时远小于三者之和。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    agent = _agent(tmp_path)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    started: list[str] = []  # 给变量 started 赋值；冒号后面是类型提示，不强制检查
    finished: list[str] = []  # 给变量 finished 赋值；冒号后面是类型提示，不强制检查

    async def fake_execute(block: ToolUseBlock) -> ToolResult:  # 定义异步函数 fake_execute：调用时要 await，不会卡住整个程序
        started.append(block.id)  # 往列表末尾追加一个元素
        await asyncio.sleep(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
        finished.append(block.id)  # 往列表末尾追加一个元素
        return ToolResult(f"done:{block.id}")  # 返回结果并结束当前函数；没有值就返回 None

    events: list[str] = []  # 给变量 events 赋值；冒号后面是类型提示，不强制检查

    async def fake_execute_tracked(block: ToolUseBlock) -> ToolResult:  # 定义异步函数 fake_execute_tracked：调用时要 await，不会卡住整个程序
        events.append(f"start:{block.id}")  # 往列表末尾追加一个元素
        result = await fake_execute(block)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        events.append(f"end:{block.id}")  # 往列表末尾追加一个元素
        return result  # 返回结果并结束当前函数；没有值就返回 None

    monkeypatch.setattr(agent, "_execute_tool", fake_execute_tracked)  # 执行一行 Python 代码
    for name in ("Read", "LS", "Glob"):  # 循环遍历：依次取出序列里的每个元素
        agent.tools[name] = _ParallelTool(name)  # 执行一行 Python 代码

    blocks = [_block("Read", 1), _block("LS", 2), _block("Glob", 3)]  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    begin = time.perf_counter()  # 给变量 begin 赋值；冒号后面是类型提示，不强制检查
    results = await agent._execute_tool_batch(blocks)  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
    elapsed = time.perf_counter() - begin  # 给变量 elapsed 赋值；冒号后面是类型提示，不强制检查

    # 并发：三个都跑完了，且总耗时约等于单个工具的耗时
    assert len(started) == 3  # 执行一行 Python 代码
    assert len(finished) == 3  # 执行一行 Python 代码
    assert elapsed < 0.15 * 2, f"工具没有并发执行，耗时 {elapsed:.3f}s"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    # 真正的并发判据：三个工具都"开始了"之后，才有一个"结束"
    assert events[:3] == [f"start:{b.id}" for b in blocks], events  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    assert len(results) == 3  # 执行一行 Python 代码


async def test_results_keep_request_order(tmp_path, monkeypatch):  # 定义异步函数 test_results_keep_request_order：调用时要 await，不会卡住整个程序
    """回填给模型的 tool_result 顺序必须和模型请求的顺序一致。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    agent = _agent(tmp_path)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查

    async def fake_execute(block: ToolUseBlock) -> ToolResult:  # 定义异步函数 fake_execute：调用时要 await，不会卡住整个程序
        # 故意让后面的先返回，验证 Agent 仍然按请求顺序组装结果
        await asyncio.sleep(0.05 * (5 - int(block.input["i"])))  # 等待异步操作完成，期间让出执行权给别的任务
        return ToolResult(f"done:{block.id}")  # 返回结果并结束当前函数；没有值就返回 None

    monkeypatch.setattr(agent, "_execute_tool", fake_execute)  # 执行一行 Python 代码
    for name in ("Read", "LS", "Glob"):  # 循环遍历：依次取出序列里的每个元素
        agent.tools[name] = _ParallelTool(name)  # 执行一行 Python 代码

    blocks = [_block("Read", 1), _block("LS", 2), _block("Glob", 3)]  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    results = await agent._execute_tool_batch(blocks)  # 给变量 results 赋值；冒号后面是类型提示，不强制检查

    assert [r.tool_use_id for r in results] == [b.id for b in blocks]  # 执行一行 Python 代码


async def test_side_effect_tools_stay_sequential(tmp_path, monkeypatch):  # 定义异步函数 test_side_effect_tools_stay_sequential：调用时要 await，不会卡住整个程序
    """Write 这类有副作用的工具必须夹在只读工具中间按序执行。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    agent = _agent(tmp_path)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    order: list[str] = []  # 给变量 order 赋值；冒号后面是类型提示，不强制检查

    async def fake_execute(block: ToolUseBlock) -> ToolResult:  # 定义异步函数 fake_execute：调用时要 await，不会卡住整个程序
        order.append(f"start:{block.id}")  # 往列表末尾追加一个元素
        await asyncio.sleep(0.02)  # 等待异步操作完成，期间让出执行权给别的任务
        order.append(f"end:{block.id}")  # 往列表末尾追加一个元素
        return ToolResult(f"done:{block.id}")  # 返回结果并结束当前函数；没有值就返回 None

    monkeypatch.setattr(agent, "_execute_tool", fake_execute)  # 执行一行 Python 代码
    agent.tools["Read"] = _ParallelTool("Read")  # 执行一行 Python 代码
    agent.tools["Write"] = _SerialTool("Write")  # 执行一行 Python 代码

    blocks = [  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
        _block("Read", 1),  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        _block("Write", 2),  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        _block("Read", 3),  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    results = await agent._execute_tool_batch(blocks)  # 给变量 results 赋值；冒号后面是类型提示，不强制检查

    assert [r.tool_use_id for r in results] == [b.id for b in blocks]  # 执行一行 Python 代码
    # Write 必须在两个 Read 之间完整跑完，不能和 Read 交错
    assert order.index("start:toolu_2") > order.index("end:toolu_1")  # 执行一行 Python 代码
    assert order.index("end:toolu_2") < order.index("start:toolu_3")  # 执行一行 Python 代码


async def test_cancel_marks_remaining_tools(tmp_path, monkeypatch):  # 定义异步函数 test_cancel_marks_remaining_tools：调用时要 await，不会卡住整个程序
    """用户打断后，剩下的工具要标记成"未执行"，而不是静默丢掉。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    agent = _agent(tmp_path)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查

    async def fake_execute(block: ToolUseBlock) -> ToolResult:  # 定义异步函数 fake_execute：调用时要 await，不会卡住整个程序
        return ToolResult(f"done:{block.id}")  # 返回结果并结束当前函数；没有值就返回 None

    monkeypatch.setattr(agent, "_execute_tool", fake_execute)  # 执行一行 Python 代码
    agent.tools["Read"] = _ParallelTool("Read")  # 执行一行 Python 代码
    agent.cancel.set()  # 执行一行 Python 代码

    blocks = [_block("Read", 1), _block("LS", 2)]  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    results = await agent._execute_tool_batch(blocks)  # 给变量 results 赋值；冒号后面是类型提示，不强制检查

    assert len(results) == 2  # 执行一行 Python 代码
    assert all(r.is_error for r in results)  # 执行一行 Python 代码
    assert "Not executed" in str(results[0].content)  # 执行一行 Python 代码


async def test_parallel_safe_flags():  # 定义异步函数 test_parallel_safe_flags：调用时要 await，不会卡住整个程序
    """只读工具和 Task 标了可并发，写操作没有。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    from yotcode.tools.file_tools import GlobTool, GrepTool, LSTool, ReadTool, WriteTool  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.tools.interaction import TaskTool  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.tools.shell_tools import BashOutputTool, BashTool  # 从指定模块导入名称（相对导入时点号表示当前包）

    for tool_cls in (ReadTool, LSTool, GlobTool, GrepTool, BashOutputTool, TaskTool):  # 循环遍历：依次取出序列里的每个元素
        assert tool_cls.parallel_safe is True, tool_cls.__name__  # 执行一行 Python 代码

    for tool_cls in (WriteTool, BashTool):  # 循环遍历：依次取出序列里的每个元素
        assert tool_cls.parallel_safe is False, tool_cls.__name__  # 执行一行 Python 代码

