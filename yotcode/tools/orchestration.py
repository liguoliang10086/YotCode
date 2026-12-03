"""任务编排工具：模型声明一张任务图，代码负责调度执行。

和 `Task` 工具的区别：

  - `Task`      —— 一次开一个子代理，跑完返回，适合"一件事"；
  - `TaskPlan`  —— 一次声明一整张任务图（带依赖），由调度器并发执行、
                   自动重试、把上游结果传给下游，适合"一件大事拆成好几块"。

调度循环长这样：

    while 还有没跑完的任务:
        就绪 = 依赖都满足、还没跑过的任务
        if 没有就绪的:
            把"上游挂了所以轮不到"的标记成跳过，然后结束
        并发执行就绪的这一批（最多 max_parallel 个）
        成功 → 标记 done；失败 → 还没用完重试次数就再来一次
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..tasks import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    DONE,  # 执行一行 Python 代码
    FAILED,  # 执行一行 Python 代码
    RUNNING,  # 执行一行 Python 代码
    TaskGraph,  # 执行一行 Python 代码
    TaskNode,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）

# 一批最多同时跑几个任务（子代理并发也不能无限开，否则会打爆 API 配额）
DEFAULT_MAX_PARALLEL = 4  # 给变量 DEFAULT_MAX_PARALLEL 赋值；冒号后面是类型提示，不强制检查


class TaskPlanTool(Tool):  # 定义类 TaskPlanTool，继承 Tool
    name = "TaskPlan"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Plan and execute a multi-step task as a dependency graph. Declare every "  # 执行一行 Python 代码
        "sub-task up front (id, title, prompt, depends_on); the scheduler then runs "  # 执行一行 Python 代码
        "independent tasks concurrently, waits for dependencies, passes each finished "  # 执行一行 Python 代码
        "report into the tasks that depend on it, and retries failures. Each task is "  # 执行一行 Python 代码
        "executed by a sub-agent with its own context. Use this for work that splits "  # 执行一行 Python 代码
        "into several independent pieces; use the plain Task tool for a single piece."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "tasks": {  # 执行一行 Python 代码
                "type": "array",  # 执行一行 Python 代码
                "description": "Sub-tasks to execute.",  # 执行一行 Python 代码
                "items": {  # 执行一行 Python 代码
                    "type": "object",  # 执行一行 Python 代码
                    "properties": {  # 执行一行 Python 代码
                        "id": {"type": "string", "description": "Unique short id, e.g. 't1'."},  # 执行一行 Python 代码
                        "title": {"type": "string", "description": "Short label."},  # 执行一行 Python 代码
                        "prompt": {  # 执行一行 Python 代码
                            "type": "string",  # 执行一行 Python 代码
                            "description": "Complete, self-contained instructions for the sub-agent.",  # 执行一行 Python 代码
                        },  # 执行一行 Python 代码
                        "depends_on": {  # 执行一行 Python 代码
                            "type": "array",  # 执行一行 Python 代码
                            "items": {"type": "string"},  # 执行一行 Python 代码
                            "description": "Ids that must finish first. Empty = can start now.",  # 执行一行 Python 代码
                        },  # 执行一行 Python 代码
                        "subagent_type": {  # 执行一行 Python 代码
                            "type": "string",  # 执行一行 Python 代码
                            "description": "general-purpose (default) or Explore (read-only).",  # 执行一行 Python 代码
                        },  # 执行一行 Python 代码
                        "max_attempts": {  # 执行一行 Python 代码
                            "type": "integer",  # 执行一行 Python 代码
                            "description": "How many times to try (default 2, max 5).",  # 执行一行 Python 代码
                        },  # 执行一行 Python 代码
                    },  # 执行一行 Python 代码
                    "required": ["id", "prompt"],  # 执行一行 Python 代码
                },  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "max_parallel": {  # 执行一行 Python 代码
                "type": "integer",  # 执行一行 Python 代码
                "description": "How many tasks to run at once (default 4).",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["tasks"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    # 只是跑子代理，不直接改文件；并发安全
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        tasks = data.get("tasks") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
        return f"{len(tasks)} 个任务"  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        graph = TaskGraph.from_spec(data.get("tasks") or [])  # 安全读取字典的值：键不存在时返回默认值而不报错
        error = graph.validate()  # 给变量 error 赋值；冒号后面是类型提示，不强制检查
        if error:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(error)  # 返回结果并结束当前函数；没有值就返回 None
        agent = ctx.agent  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
        if agent is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("当前环境不支持任务编排（没有可用的 Agent）。")  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            max_parallel = int(data.get("max_parallel") or DEFAULT_MAX_PARALLEL)  # 安全读取字典的值：键不存在时返回默认值而不报错
        except (TypeError, ValueError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            max_parallel = DEFAULT_MAX_PARALLEL  # 给变量 max_parallel 赋值；冒号后面是类型提示，不强制检查
        max_parallel = max(1, min(max_parallel, 8))  # 给变量 max_parallel 赋值；冒号后面是类型提示，不强制检查

        report = await run_graph(graph, agent, max_parallel=max_parallel)  # 给变量 report 赋值；冒号后面是类型提示，不强制检查
        return self.ok(report)  # 返回结果并结束当前函数；没有值就返回 None


async def run_graph(graph: TaskGraph, agent: Any, *,  # 定义异步函数 run_graph：调用时要 await，不会卡住整个程序
                    max_parallel: int = DEFAULT_MAX_PARALLEL) -> str:  # 给变量 max_parallel 赋值；冒号后面是类型提示，不强制检查
    """执行整张任务图，返回汇总报告。

    agent 需要提供 `run_subagent(description, prompt, agent_type)` 方法
    （见 yotcode/agent.py 的 Agent.run_subagent）。
    """
    while graph.pending_count() > 0:  # 循环：只要条件成立就反复执行
        ready = graph.ready()  # 给变量 ready 赋值；冒号后面是类型提示，不强制检查
        if not ready:  # 条件判断：条件成立才执行下面缩进的代码
            # 没有就绪的了 → 剩下的都是"上游挂了"，标记跳过
            graph.mark_unreachable()  # 执行一行 Python 代码
            break  # 跳出当前循环，不再继续
        batch = ready[:max_parallel]  # 给变量 batch 赋值；冒号后面是类型提示，不强制检查
        for node in batch:  # 循环遍历：依次取出序列里的每个元素
            node.status = RUNNING  # 执行一行 Python 代码
        # 这一批并发跑
        outcomes = await asyncio.gather(  # 给变量 outcomes 赋值；冒号后面是类型提示，不强制检查
            *(run_one_task(node, graph, agent) for node in batch),  # 执行一行 Python 代码
            return_exceptions=True,  # 返回结果并结束当前函数；没有值就返回 None
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        for node, outcome in zip(batch, outcomes):  # 循环遍历：依次取出序列里的每个元素
            # run_one_task 内部已经把成功/失败状态写进 node 了，
            # 这里只兜底处理"连 run_one_task 本身都炸了"的情况
            if isinstance(outcome, BaseException):  # 条件判断：条件成立才执行下面缩进的代码
                node.status = FAILED  # 执行一行 Python 代码
                node.error = f"{type(outcome).__name__}: {outcome}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    graph.mark_unreachable()  # 执行一行 Python 代码
    return graph.report()  # 返回结果并结束当前函数；没有值就返回 None


async def run_one_task(node: TaskNode, graph: TaskGraph, agent: Any) -> None:  # 定义异步函数 run_one_task：调用时要 await，不会卡住整个程序
    """跑一个任务，失败自动重试。

    重试次数用完还是失败 → 标记 FAILED，它的下游会被 mark_unreachable 跳过。
    """
    prompt = build_prompt(node, graph)  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
    last_error = ""  # 给变量 last_error 赋值；冒号后面是类型提示，不强制检查
    for attempt in range(node.max_attempts):  # 循环遍历：依次取出序列里的每个元素
        node.attempts = attempt + 1  # 执行一行 Python 代码
        node.status = RUNNING  # 执行一行 Python 代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            report = await agent.run_subagent(  # 给变量 report 赋值；冒号后面是类型提示，不强制检查
                node.title, prompt, node.subagent_type, raise_on_error=True,  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            node.result = report or ""  # 执行一行 Python 代码
            node.status = DONE  # 执行一行 Python 代码
            node.error = ""  # 执行一行 Python 代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            last_error = f"{type(exc).__name__}: {exc}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            node.error = last_error  # 执行一行 Python 代码
            if attempt + 1 < node.max_attempts:  # 条件判断：条件成立才执行下面缩进的代码
                # 还有重试机会，稍等一下再试（避免立刻打同一个坏点）
                await asyncio.sleep(0.5)  # 等待异步操作完成，期间让出执行权给别的任务
    node.status = FAILED  # 执行一行 Python 代码
    node.error = last_error or "任务失败"  # 执行一行 Python 代码


def build_prompt(node: TaskNode, graph: TaskGraph) -> str:  # 定义函数 build_prompt：self 相当于 Java 的 this，必须写在第一个参数
    """拼出子代理的提示词：任务本身 + 上游任务的报告。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    parts = [node.prompt]  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    upstream = []  # 给变量 upstream 赋值；冒号后面是类型提示，不强制检查
    for dep_id in node.depends_on:  # 循环遍历：依次取出序列里的每个元素
        dep = graph.nodes.get(dep_id)  # 安全读取字典的值：键不存在时返回默认值而不报错
        if dep is None or dep.status != DONE:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        upstream.append(f"### 上游任务 {dep.id}：{dep.title}\n{dep.result}")  # 往列表末尾追加一个元素
    if upstream:  # 条件判断：条件成立才执行下面缩进的代码
        parts.append(  # 往列表末尾追加一个元素
            "以下是已经完成的上游任务结果，请基于它们继续：\n\n"  # 执行一行 Python 代码
            + "\n\n".join(upstream)  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    return "\n\n".join(parts)  # 返回结果并结束当前函数；没有值就返回 None

