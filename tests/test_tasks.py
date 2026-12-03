"""任务编排：任务图校验 + 调度器行为。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用

from yotcode.tasks import DONE, FAILED, SKIPPED, TaskGraph  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.orchestration import TaskPlanTool, run_graph  # 从指定模块导入名称（相对导入时点号表示当前包）


class FakeAgent:  # 定义类 FakeAgent
    """假的 Agent：只实现 run_subagent，用来验证调度逻辑。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, fail_ids=(), delay: float = 0.0) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.fail_ids = set(fail_ids)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.delay = delay  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.calls: list[tuple[str, str, str]] = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.max_concurrent = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._running = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    async def run_subagent(self, description, prompt, agent_type="general-purpose",  # 定义异步函数 run_subagent：调用时要 await，不会卡住整个程序
                           raise_on_error: bool = False) -> str:  # 主动抛出异常，交给上层 except 处理
        self.calls.append((description, prompt, agent_type))  # 往列表末尾追加一个元素
        self._running += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.max_concurrent = max(self.max_concurrent, self._running)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            if self.delay:  # 条件判断：条件成立才执行下面缩进的代码
                await asyncio.sleep(self.delay)  # 等待异步操作完成，期间让出执行权给别的任务
            task_id = description.split()[0] if description else ""  # 给变量 task_id 赋值；冒号后面是类型提示，不强制检查
            if task_id in self.fail_ids:  # 条件判断：条件成立才执行下面缩进的代码
                raise RuntimeError(f"{task_id} 故意失败")  # 主动抛出异常，交给上层 except 处理
            return f"{task_id} 的报告"  # 返回结果并结束当前函数；没有值就返回 None
        finally:  # finally 块：无论是否发生异常，最后都会执行
            self._running -= 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


# -- 任务图校验 ----------------------------------------------------------
def test_graph_rejects_unknown_dependency():  # 定义函数 test_graph_rejects_unknown_dependency：self 相当于 Java 的 this，必须写在第一个参数
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a", "depends_on": ["nope"]},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    error = graph.validate()  # 给变量 error 赋值；冒号后面是类型提示，不强制检查
    assert error is not None  # 执行一行 Python 代码
    assert "nope" in error  # 执行一行 Python 代码


def test_graph_rejects_cycle():  # 定义函数 test_graph_rejects_cycle：self 相当于 Java 的 this，必须写在第一个参数
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a", "depends_on": ["t2"]},  # 执行一行 Python 代码
        {"id": "t2", "prompt": "b", "depends_on": ["t1"]},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    error = graph.validate()  # 给变量 error 赋值；冒号后面是类型提示，不强制检查
    assert error is not None  # 执行一行 Python 代码
    assert "环" in error  # 执行一行 Python 代码


def test_graph_rejects_self_dependency():  # 定义函数 test_graph_rejects_self_dependency：self 相当于 Java 的 this，必须写在第一个参数
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a", "depends_on": ["t1"]},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    assert graph.validate() is not None  # 执行一行 Python 代码


def test_graph_accepts_valid_dag():  # 定义函数 test_graph_accepts_valid_dag：self 相当于 Java 的 this，必须写在第一个参数
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a"},  # 执行一行 Python 代码
        {"id": "t2", "prompt": "b", "depends_on": ["t1"]},  # 执行一行 Python 代码
        {"id": "t3", "prompt": "c", "depends_on": ["t1"]},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    assert graph.validate() is None  # 执行一行 Python 代码
    # t1 没有任何依赖，所以第一个就绪
    ready = graph.ready()  # 给变量 ready 赋值；冒号后面是类型提示，不强制检查
    assert [n.id for n in ready] == ["t1"]  # 执行一行 Python 代码


# -- 调度器 --------------------------------------------------------------
async def test_runs_independent_tasks_concurrently():  # 定义异步函数 test_runs_independent_tasks_concurrently：调用时要 await，不会卡住整个程序
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a"},  # 执行一行 Python 代码
        {"id": "t2", "prompt": "b"},  # 执行一行 Python 代码
        {"id": "t3", "prompt": "c"},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    agent = FakeAgent(delay=0.2)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    begin = time.perf_counter()  # 给变量 begin 赋值；冒号后面是类型提示，不强制检查
    report = await run_graph(graph, agent, max_parallel=3)  # 给变量 report 赋值；冒号后面是类型提示，不强制检查
    elapsed = time.perf_counter() - begin  # 给变量 elapsed 赋值；冒号后面是类型提示，不强制检查

    assert all(n.status == DONE for n in graph.nodes.values())  # 执行一行 Python 代码
    # 三个并发跑，耗时应接近单个任务的耗时，而不是三倍
    assert elapsed < 0.2 * 2, f"没有并发执行，耗时 {elapsed:.3f}s"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    assert agent.max_concurrent == 3  # 执行一行 Python 代码
    assert "[OK]" in report  # 执行一行 Python 代码


async def test_dependency_is_respected():  # 定义异步函数 test_dependency_is_respected：调用时要 await，不会卡住整个程序
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a"},  # 执行一行 Python 代码
        {"id": "t2", "prompt": "b", "depends_on": ["t1"]},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    agent = FakeAgent()  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    await run_graph(graph, agent)  # 等待异步操作完成，期间让出执行权给别的任务
    order = [c[0].split()[0] for c in agent.calls]  # 给变量 order 赋值；冒号后面是类型提示，不强制检查
    assert order.index("t1") < order.index("t2")  # 执行一行 Python 代码


async def test_upstream_result_is_passed_downstream():  # 定义异步函数 test_upstream_result_is_passed_downstream：调用时要 await，不会卡住整个程序
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a"},  # 执行一行 Python 代码
        {"id": "t2", "prompt": "b", "depends_on": ["t1"]},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    agent = FakeAgent()  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    await run_graph(graph, agent)  # 等待异步操作完成，期间让出执行权给别的任务
    t2_prompt = agent.calls[1][1]  # 给变量 t2_prompt 赋值；冒号后面是类型提示，不强制检查
    assert "t1 的报告" in t2_prompt  # 执行一行 Python 代码


async def test_failure_is_retried_then_marked_failed():  # 定义异步函数 test_failure_is_retried_then_marked_failed：调用时要 await，不会卡住整个程序
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a", "max_attempts": 3},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    agent = FakeAgent(fail_ids={"t1"})  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    await run_graph(graph, agent)  # 等待异步操作完成，期间让出执行权给别的任务
    node = graph.nodes["t1"]  # 给变量 node 赋值；冒号后面是类型提示，不强制检查
    assert node.status == FAILED  # 执行一行 Python 代码
    assert node.attempts == 3  # 执行一行 Python 代码


async def test_failure_skips_dependents():  # 定义异步函数 test_failure_skips_dependents：调用时要 await，不会卡住整个程序
    graph = TaskGraph.from_spec([  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a", "max_attempts": 1},  # 执行一行 Python 代码
        {"id": "t2", "prompt": "b", "depends_on": ["t1"]},  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    agent = FakeAgent(fail_ids={"t1"})  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    await run_graph(graph, agent)  # 等待异步操作完成，期间让出执行权给别的任务
    assert graph.nodes["t1"].status == FAILED  # 执行一行 Python 代码
    assert graph.nodes["t2"].status == SKIPPED  # 执行一行 Python 代码
    # t2 不该真的被跑起来
    assert not any(c[0].startswith("t2") for c in agent.calls)  # 执行一行 Python 代码


async def test_tool_reports_validation_error(tmp_path):  # 定义异步函数 test_tool_reports_validation_error：调用时要 await，不会卡住整个程序
    from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.tools.base import ToolContext  # 从指定模块导入名称（相对导入时点号表示当前包）

    ctx = ToolContext(cwd=tmp_path, config=Config(cwd=tmp_path),  # 给变量 ctx 赋值；冒号后面是类型提示，不强制检查
                      cancel=asyncio.Event())  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
    tool = TaskPlanTool()  # 给变量 tool 赋值；冒号后面是类型提示，不强制检查
    result = await tool.run({"tasks": [  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a", "depends_on": ["ghost"]},  # 执行一行 Python 代码
    ]}, ctx)  # 执行一行 Python 代码
    assert result.is_error  # 执行一行 Python 代码
    assert "ghost" in result.text  # 执行一行 Python 代码


async def test_tool_runs_graph(tmp_path):  # 定义异步函数 test_tool_runs_graph：调用时要 await，不会卡住整个程序
    from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.tools.base import ToolContext  # 从指定模块导入名称（相对导入时点号表示当前包）

    ctx = ToolContext(cwd=tmp_path, config=Config(cwd=tmp_path),  # 给变量 ctx 赋值；冒号后面是类型提示，不强制检查
                      cancel=asyncio.Event())  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
    agent = FakeAgent()  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    ctx.agent = agent  # type: ignore[assignment]
    tool = TaskPlanTool()  # 给变量 tool 赋值；冒号后面是类型提示，不强制检查
    result = await tool.run({"tasks": [  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        {"id": "t1", "prompt": "a"},  # 执行一行 Python 代码
        {"id": "t2", "prompt": "b", "depends_on": ["t1"]},  # 执行一行 Python 代码
    ]}, ctx)  # 执行一行 Python 代码
    assert not result.is_error  # 执行一行 Python 代码
    assert "[OK]" in result.text  # 执行一行 Python 代码

