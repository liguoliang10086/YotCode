"""交互类工具：Task（启动子代理）、AskUserQuestion、ExitPlanMode。

这些工具没有实际“副作用”，但会让 Agent 暂停等待用户或子代理返回，
因此需要 UI 回调配合（见 Agent.ask_user / request_plan_approval）。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）


class TaskTool(Tool):  # 定义类 TaskTool，继承 Tool
    name = "Task"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    # plan 模式下子代理会继承只读限制，因此允许用它做调查。
    plan_mode_ok = True  # 给变量 plan_mode_ok 赋值；冒号后面是类型提示，不强制检查
    # 子代理有自己的上下文和工具集，互不干扰。
    # 同一轮里请求多个 Task 时它们会真正并发执行（各自独立跑完整循环），
    # 所以"同时派 3 个代理去查 3 个不同目录"这种用法才真正省时间。
    # 权限弹窗由 Agent 侧的一把共享锁串行化，不会并发弹窗。
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Launch a sub-agent to handle a self-contained piece of work and return its "  # 执行一行 Python 代码
        "final report. The sub-agent has its own context window, so this is ideal for "  # 执行一行 Python 代码
        "broad exploration ('find every place that uses X') or parallel research; it "  # 执行一行 Python 代码
        "keeps your main context small. Give it a detailed, self-sufficient prompt -- "  # 执行一行 Python 代码
        "it cannot see our conversation. subagent_type: 'general-purpose' (all tools) or "  # 执行一行 Python 代码
        "'Explore' (read-only, fast). Several Task calls in the same turn run "  # 执行一行 Python 代码
        "concurrently, so use one call per independent area to research."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "description": {"type": "string", "description": "Short 3-5 word task label."},  # 执行一行 Python 代码
            "prompt": {"type": "string", "description": "Complete, self-contained instructions."},  # 执行一行 Python 代码
            "subagent_type": {  # 执行一行 Python 代码
                "type": "string",  # 执行一行 Python 代码
                "description": "general-purpose | Explore | a custom agent name from .yotcode/agents.",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["description", "prompt"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("description") or "subagent")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        prompt = str(data.get("prompt") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not prompt:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("prompt is required")  # 返回结果并结束当前函数；没有值就返回 None
        agent_type = str(data.get("subagent_type") or "general-purpose")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if ctx.agent is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("subagents are not available in this context")  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            report = await ctx.agent.run_subagent(  # 给变量 report 赋值；冒号后面是类型提示，不强制检查
                description=str(data.get("description") or "subtask"),  # 安全读取字典的值：键不存在时返回默认值而不报错
                prompt=prompt,  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
                agent_type=agent_type,  # 给变量 agent_type 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Sub-agent failed: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        return self.ok(report, subagent_type=agent_type)  # 返回结果并结束当前函数；没有值就返回 None


class AskUserQuestionTool(Tool):  # 定义类 AskUserQuestionTool，继承 Tool
    name = "AskUserQuestion"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    plan_mode_ok = True  # 给变量 plan_mode_ok 赋值；冒号后面是类型提示，不强制检查
    description = "Ask the user 1-4 options only when blocked on a decision only they can make."  # 一行描述：只在确实需要用户决定时才提问
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "question": {"type": "string", "description": "The question to ask."},  # 执行一行 Python 代码
            "header": {"type": "string", "description": "Very short label (max 20 chars)."},  # 执行一行 Python 代码
            "options": {  # 执行一行 Python 代码
                "type": "array",  # 执行一行 Python 代码
                "minItems": 2,  # 执行一行 Python 代码
                "maxItems": 4,  # 执行一行 Python 代码
                "items": {  # 执行一行 Python 代码
                    "type": "object",  # 执行一行 Python 代码
                    "properties": {  # 执行一行 Python 代码
                        "label": {"type": "string"},  # 执行一行 Python 代码
                        "description": {"type": "string"},  # 执行一行 Python 代码
                    },  # 执行一行 Python 代码
                    "required": ["label"],  # 执行一行 Python 代码
                },  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "multi_select": {"type": "boolean"},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["question", "options"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("question") or "")  # 返回结果并结束当前函数；没有值就返回 None

    def validate(self, data: dict[str, Any]) -> str | None:  # 定义函数 validate：self 相当于 Java 的 this，必须写在第一个参数
        options = data.get("options")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not isinstance(options, list) or len(options) < 2:  # 条件判断：条件成立才执行下面缩进的代码
            return "options must contain at least 2 choices"  # 返回结果并结束当前函数；没有值就返回 None
        if len(options) > 4:  # 条件判断：条件成立才执行下面缩进的代码
            return "options must contain at most 4 choices"  # 返回结果并结束当前函数；没有值就返回 None
        return None  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        if ctx.agent is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("user interaction is not available")  # 返回结果并结束当前函数；没有值就返回 None
        answer = await ctx.agent.ask_user(  # 给变量 answer 赋值；冒号后面是类型提示，不强制检查
            question=str(data.get("question") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            header=str(data.get("header") or "Question"),  # 安全读取字典的值：键不存在时返回默认值而不报错
            options=[str(o.get("label") if isinstance(o, dict) else o) for o in data.get("options") or []],  # 安全读取字典的值：键不存在时返回默认值而不报错
            descriptions=[  # 给变量 descriptions 赋值；冒号后面是类型提示，不强制检查
                str(o.get("description") or "") if isinstance(o, dict) else ""  # 安全读取字典的值：键不存在时返回默认值而不报错
                for o in data.get("options") or []  # 循环遍历：依次取出序列里的每个元素
            ],  # 执行一行 Python 代码
            multi_select=bool(data.get("multi_select")),  # 安全读取字典的值：键不存在时返回默认值而不报错
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if answer is None:  # 条件判断：条件成立才执行下面缩进的代码
            return ToolResult("The user did not answer (cancelled).", is_error=True)  # 返回结果并结束当前函数；没有值就返回 None
        return self.ok(f"User answered: {answer}", answer=answer)  # 返回结果并结束当前函数；没有值就返回 None


class ExitPlanModeTool(Tool):  # 定义类 ExitPlanModeTool，继承 Tool
    name = "ExitPlanMode"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    # 关键：plan 模式下必须先允许调用它，否则永远无法请求退出计划模式。
    plan_mode_ok = True  # 给变量 plan_mode_ok 赋值；冒号后面是类型提示，不强制检查
    description = "Request approval of your written plan and exit plan mode (include the plan in your message)."  # 一行描述：写完计划后请求批准并退出计划模式
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "plan": {"type": "string", "description": "The plan you are proposing."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return "Plan ready for approval"  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        if ctx.agent is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("plan mode is not available")  # 返回结果并结束当前函数；没有值就返回 None
        approved = await ctx.agent.request_plan_approval(str(data.get("plan") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if approved:  # 条件判断：条件成立才执行下面缩进的代码
            ctx.agent.set_permission_mode("acceptEdits")  # 执行一行 Python 代码
            return self.ok(  # 返回结果并结束当前函数；没有值就返回 None
                "User approved the plan. Plan mode is now off -- you may implement it. "  # 执行一行 Python 代码
                "Keep the user informed as you go."  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        return ToolResult(  # 返回结果并结束当前函数；没有值就返回 None
            "User rejected the plan. Stay in plan mode, revise your approach and ask "  # 执行一行 Python 代码
            "again when ready.",  # 执行一行 Python 代码
            is_error=True,  # 给变量 is_error 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
