"""任务编排：把「一个大任务拆成若干带依赖的小任务」这件事交给代码来做。

背景：原来只有 TodoWrite，模型自己在脑子里拆、自己在脑子里排顺序，
代码全程不参与编排。这里补上一套真正的调度器：

  - **依赖关系**：任务 A 依赖 B，那 B 没跑完 A 就不该跑；
  - **自动调度**：每轮挑出所有"依赖已满足"的任务，**并发**执行；
  - **失败重试**：某个任务失败会自动重试，超过次数才判定失败；
  - **失败传播**：依赖失败任务的下游直接标记为跳过，不会白跑；
  - **任务 → 子代理自动绑定**：每个任务默认交给一个子代理去干，
    子代理有自己的上下文，主对话不会被一堆搜索结果撑爆；
  - **结果传递**：上游任务的报告会拼进下游任务的提示词里。

数据流：

    模型调用 TaskPlan 工具，声明一张任务图
        ↓
    TaskGraph 校验（未知依赖 / 环 / 空图）
        ↓
    调度循环：就绪任务并发跑 → 收集结果 → 唤醒下游 → 下一轮
        ↓
    汇总报告返回给模型

Java 背景速览（本文件常见写法）
--------------------------------
* ``dataclass`` + ``field(default_factory=dict)``：POJO + 每个实例独立的 Map。
* ``dict[str, Task]``：类型提示“键是字符串、值是 Task 的字典”，类似 Java 的
  Map<String, Task>。
* ``async def`` / ``await``：异步任务调度。Java 里通常用 ExecutorService + Future，
  Python 用 async/await 写起来像同步代码。
* ``asyncio.Semaphore(4)``：信号量，限制最多 4 个任务并发，防止打爆 API 配额；
  Java 里是 Semaphore(4)。
* ``if task.status in (FAILED, SKIPPED):``：``in`` 判断“属于其中一个”；
  Java 里要写 ``status == FAILED || status == SKIPPED``。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）

# 任务状态
PENDING = "pending"    # 还没开始（等依赖）
RUNNING = "running"    # 正在跑
DONE = "done"          # 成功
FAILED = "failed"      # 失败（重试用尽）
SKIPPED = "skipped"    # 跳过（依赖的上游失败了）

# 状态的中文名，给用户看的
STATUS_LABELS = {  # 给变量 STATUS_LABELS 赋值；冒号后面是类型提示，不强制检查
    PENDING: "待执行",  # 执行一行 Python 代码
    RUNNING: "执行中",  # 执行一行 Python 代码
    DONE: "已完成",  # 执行一行 Python 代码
    FAILED: "失败",  # 执行一行 Python 代码
    SKIPPED: "已跳过",  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class TaskNode:  # 定义类 TaskNode
    """任务图里的一个节点。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    id: str  # 执行一行 Python 代码
    title: str  # 执行一行 Python 代码
    prompt: str  # 执行一行 Python 代码
    depends_on: list[str] = field(default_factory=list)  # 给变量 depends_on 赋值；冒号后面是类型提示，不强制检查
    subagent_type: str = "general-purpose"  # 给变量 subagent_type 赋值；冒号后面是类型提示，不强制检查
    max_attempts: int = 2          # 总共试几次（含第一次）
    status: str = PENDING  # 给变量 status 赋值；冒号后面是类型提示，不强制检查
    attempts: int = 0  # 给变量 attempts 赋值；冒号后面是类型提示，不强制检查
    result: str = ""               # 成功时的报告
    error: str = ""                # 失败时的原因

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def label(self) -> str:  # 定义函数 label：self 相当于 Java 的 this，必须写在第一个参数
        return STATUS_LABELS.get(self.status, self.status)  # 返回结果并结束当前函数；没有值就返回 None


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class TaskGraph:  # 定义类 TaskGraph
    """一张任务图：节点 + 依赖边。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    nodes: dict[str, TaskNode] = field(default_factory=dict)  # 给变量 nodes 赋值；冒号后面是类型提示，不强制检查

    # -- 构造 --------------------------------------------------------------
    @classmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def from_spec(cls, items: list[dict]) -> TaskGraph:  # 定义函数 from_spec：self 相当于 Java 的 this，必须写在第一个参数
        """从模型给的原始列表构造任务图。

        每项支持：id / title / prompt / depends_on / subagent_type / max_attempts。
        """
        graph = cls()  # 给变量 graph 赋值；冒号后面是类型提示，不强制检查
        for index, raw in enumerate(items or []):  # 循环遍历：依次取出序列里的每个元素
            raw = raw or {}  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
            task_id = str(raw.get("id") or f"t{index + 1}").strip() or f"t{index + 1}"  # 安全读取字典的值：键不存在时返回默认值而不报错
            title = str(raw.get("title") or raw.get("description") or task_id).strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
            prompt = str(raw.get("prompt") or title).strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
            depends = raw.get("depends_on") or raw.get("dependsOn") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
            if isinstance(depends, str):  # 条件判断：条件成立才执行下面缩进的代码
                depends = [d.strip() for d in depends.split(",") if d.strip()]  # 给变量 depends 赋值；冒号后面是类型提示，不强制检查
            elif not isinstance(depends, list):  # 否则如果：前面条件都不成立时，再判断这个条件
                depends = []  # 给变量 depends 赋值；冒号后面是类型提示，不强制检查
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                attempts = int(raw.get("max_attempts") or 2)  # 安全读取字典的值：键不存在时返回默认值而不报错
            except (TypeError, ValueError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                attempts = 2  # 给变量 attempts 赋值；冒号后面是类型提示，不强制检查
            graph.nodes[task_id] = TaskNode(  # 执行一行 Python 代码
                id=task_id,  # 给变量 id 赋值；冒号后面是类型提示，不强制检查
                title=title,  # 给变量 title 赋值；冒号后面是类型提示，不强制检查
                prompt=prompt,  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
                depends_on=[str(d) for d in depends],  # 给变量 depends_on 赋值；冒号后面是类型提示，不强制检查
                subagent_type=str(raw.get("subagent_type")  # 安全读取字典的值：键不存在时返回默认值而不报错
                                  or raw.get("subagentType") or "general-purpose"),  # 安全读取字典的值：键不存在时返回默认值而不报错
                max_attempts=max(1, min(attempts, 5)),  # 给变量 max_attempts 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        return graph  # 返回结果并结束当前函数；没有值就返回 None

    # -- 校验 --------------------------------------------------------------
    def validate(self) -> str | None:  # 定义函数 validate：self 相当于 Java 的 this，必须写在第一个参数
        """校验任务图。返回错误说明，None 表示没问题。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if not self.nodes:  # 条件判断：条件成立才执行下面缩进的代码
            return "任务列表为空。"  # 返回结果并结束当前函数；没有值就返回 None
        for node in self.nodes.values():  # 循环遍历：依次取出序列里的每个元素
            for dep in node.depends_on:  # 循环遍历：依次取出序列里的每个元素
                if dep not in self.nodes:  # 条件判断：条件成立才执行下面缩进的代码
                    return (f"任务 {node.id} 依赖了不存在的任务 {dep}。"  # 返回结果并结束当前函数；没有值就返回 None
                            f"可用的任务 id：{', '.join(sorted(self.nodes))}")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                if dep == node.id:  # 条件判断：条件成立才执行下面缩进的代码
                    return f"任务 {node.id} 依赖了自己。"  # 返回结果并结束当前函数；没有值就返回 None
        cycle = self.find_cycle()  # 给变量 cycle 赋值；冒号后面是类型提示，不强制检查
        if cycle:  # 条件判断：条件成立才执行下面缩进的代码
            return "任务依赖存在环：" + " -> ".join(cycle)  # 返回结果并结束当前函数；没有值就返回 None
        return None  # 返回结果并结束当前函数；没有值就返回 None

    def find_cycle(self) -> list[str] | None:  # 定义函数 find_cycle：self 相当于 Java 的 this，必须写在第一个参数
        """用 DFS 找依赖环，找不到返回 None。

        颜色标记法：0=没访问过，1=在当前路径上，2=已完成。
        遇到颜色 1 的节点说明走回了自己 → 有环。
        """
        color: dict[str, int] = {node_id: 0 for node_id in self.nodes}  # 给变量 color 赋值；冒号后面是类型提示，不强制检查
        stack: list[str] = []  # 给变量 stack 赋值；冒号后面是类型提示，不强制检查

        def visit(node_id: str) -> list[str] | None:  # 定义函数 visit：self 相当于 Java 的 this，必须写在第一个参数
            color[node_id] = 1  # 执行一行 Python 代码
            stack.append(node_id)  # 往列表末尾追加一个元素
            for dep in self.nodes[node_id].depends_on:  # 循环遍历：依次取出序列里的每个元素
                if color.get(dep) == 1:  # 条件判断：条件成立才执行下面缩进的代码
                    # 找到环：从 dep 出现在栈里的位置截断
                    index = stack.index(dep)  # 给变量 index 赋值；冒号后面是类型提示，不强制检查
                    return stack[index:] + [dep]  # 返回结果并结束当前函数；没有值就返回 None
                if color.get(dep) == 0:  # 条件判断：条件成立才执行下面缩进的代码
                    found = visit(dep)  # 给变量 found 赋值；冒号后面是类型提示，不强制检查
                    if found:  # 条件判断：条件成立才执行下面缩进的代码
                        return found  # 返回结果并结束当前函数；没有值就返回 None
            stack.pop()  # 执行一行 Python 代码
            color[node_id] = 2  # 执行一行 Python 代码
            return None  # 返回结果并结束当前函数；没有值就返回 None

        for node_id in self.nodes:  # 循环遍历：依次取出序列里的每个元素
            if color.get(node_id) == 0:  # 条件判断：条件成立才执行下面缩进的代码
                found = visit(node_id)  # 给变量 found 赋值；冒号后面是类型提示，不强制检查
                if found:  # 条件判断：条件成立才执行下面缩进的代码
                    return found  # 返回结果并结束当前函数；没有值就返回 None
        return None  # 返回结果并结束当前函数；没有值就返回 None

    # -- 调度辅助 ----------------------------------------------------------
    def ready(self) -> list[TaskNode]:  # 定义函数 ready：self 相当于 Java 的 this，必须写在第一个参数
        """所有"依赖都已完成"、可以立刻执行的任务。

        依赖里只要有一个失败或被跳过，这个任务就永远不该跑——
        那种情况由 mark_unreachable 统一标记成 skipped。
        """
        result: list[TaskNode] = []  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        for node in self.nodes.values():  # 循环遍历：依次取出序列里的每个元素
            if node.status != PENDING:  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            if all(self.nodes[dep].status == DONE for dep in node.depends_on):  # 条件判断：条件成立才执行下面缩进的代码
                result.append(node)  # 往列表末尾追加一个元素
        return result  # 返回结果并结束当前函数；没有值就返回 None

    def mark_unreachable(self) -> list[TaskNode]:  # 定义函数 mark_unreachable：self 相当于 Java 的 this，必须写在第一个参数
        """把"上游挂了所以永远轮不到"的任务标记成跳过。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        skipped: list[TaskNode] = []  # 给变量 skipped 赋值；冒号后面是类型提示，不强制检查
        changed = True  # 给变量 changed 赋值；冒号后面是类型提示，不强制检查
        while changed:  # 循环：只要条件成立就反复执行
            changed = False  # 给变量 changed 赋值；冒号后面是类型提示，不强制检查
            for node in self.nodes.values():  # 循环遍历：依次取出序列里的每个元素
                if node.status != PENDING:  # 条件判断：条件成立才执行下面缩进的代码
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                if any(self.nodes[dep].status in (FAILED, SKIPPED)  # 条件判断：条件成立才执行下面缩进的代码
                       for dep in node.depends_on):  # 循环遍历：依次取出序列里的每个元素
                    node.status = SKIPPED  # 执行一行 Python 代码
                    node.error = "依赖的任务失败了，跳过。"  # 执行一行 Python 代码
                    skipped.append(node)  # 往列表末尾追加一个元素
                    changed = True  # 给变量 changed 赋值；冒号后面是类型提示，不强制检查
        return skipped  # 返回结果并结束当前函数；没有值就返回 None

    def pending_count(self) -> int:  # 定义函数 pending_count：self 相当于 Java 的 this，必须写在第一个参数
        return sum(1 for n in self.nodes.values()  # 返回结果并结束当前函数；没有值就返回 None
                   if n.status in (PENDING, RUNNING))  # 条件判断：条件成立才执行下面缩进的代码

    def report(self) -> str:  # 定义函数 report：self 相当于 Java 的 this，必须写在第一个参数
        """生成给模型看的汇总报告。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        lines = ["# 任务编排结果", ""]  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        for node in self.nodes.values():  # 循环遍历：依次取出序列里的每个元素
            mark = {  # 给变量 mark 赋值；冒号后面是类型提示，不强制检查
                DONE: "OK", FAILED: "FAIL", SKIPPED: "SKIP",  # 执行一行 Python 代码
                RUNNING: "RUN", PENDING: "PEND",  # 执行一行 Python 代码
            }.get(node.status, node.status)  # 安全读取字典的值：键不存在时返回默认值而不报错
            lines.append(f"[{mark}] {node.id} {node.title}"  # 往列表末尾追加一个元素
                         f"（尝试 {node.attempts} 次）")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            if node.error:  # 条件判断：条件成立才执行下面缩进的代码
                lines.append(f"      错误：{node.error}")  # 往列表末尾追加一个元素
        # 附上每个成功任务的报告摘要，方便模型直接用
        for node in self.nodes.values():  # 循环遍历：依次取出序列里的每个元素
            if node.status == DONE and node.result:  # 条件判断：条件成立才执行下面缩进的代码
                lines.append("")  # 往列表末尾追加一个元素
                lines.append(f"## {node.id} {node.title}")  # 往列表末尾追加一个元素
                lines.append(node.result)  # 往列表末尾追加一个元素
        return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None

    def status_line(self) -> str:  # 定义函数 status_line：self 相当于 Java 的 this，必须写在第一个参数
        """一行状态，给 UI 实时显示用。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        done = sum(1 for n in self.nodes.values() if n.status == DONE)  # 给变量 done 赋值；冒号后面是类型提示，不强制检查
        failed = sum(1 for n in self.nodes.values() if n.status == FAILED)  # 给变量 failed 赋值；冒号后面是类型提示，不强制检查
        skipped = sum(1 for n in self.nodes.values() if n.status == SKIPPED)  # 给变量 skipped 赋值；冒号后面是类型提示，不强制检查
        total = len(self.nodes)  # 给变量 total 赋值；冒号后面是类型提示，不强制检查
        return f"{done}/{total} 完成" + (  # 返回结果并结束当前函数；没有值就返回 None
            f" · {failed} 失败" if failed else "") + (  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            f" · {skipped} 跳过" if skipped else "")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接

