"""计划类工具：TodoWrite。

模型的待办列表会同步到 TUI 的 TodoPanel，并写入会话 JSONL；
状态只允许 pending / in_progress / completed 三种。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）

VALID_STATUS = {"pending", "in_progress", "completed"}  # 给变量 VALID_STATUS 赋值；冒号后面是类型提示，不强制检查


class TodoWriteTool(Tool):  # 定义类 TodoWriteTool，继承 Tool
    name = "TodoWrite"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    plan_mode_ok = True  # 给变量 plan_mode_ok 赋值；冒号后面是类型提示，不强制检查
    description = "Track a 3+ step task list; keep exactly one task in_progress, mark done promptly."  # 一行描述：多步骤任务列表，同时只有一个进行中
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "todos": {  # 执行一行 Python 代码
                "type": "array",  # 执行一行 Python 代码
                "description": "The complete todo list (it replaces the previous one).",  # 执行一行 Python 代码
                "items": {  # 执行一行 Python 代码
                    "type": "object",  # 执行一行 Python 代码
                    "properties": {  # 执行一行 Python 代码
                        "content": {"type": "string", "description": "Imperative form, e.g. 'Run tests'."},  # 执行一行 Python 代码
                        "status": {"type": "string", "enum": sorted(VALID_STATUS)},  # 执行一行 Python 代码
                        "activeForm": {"type": "string", "description": "Present continuous, e.g. 'Running tests'."},  # 执行一行 Python 代码
                    },  # 执行一行 Python 代码
                    "required": ["content", "status", "activeForm"],  # 执行一行 Python 代码
                },  # 执行一行 Python 代码
            }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        },  # 执行一行 Python 代码
        "required": ["todos"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        todos = data.get("todos") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
        done = sum(1 for t in todos if isinstance(t, dict) and t.get("status") == "completed")  # 安全读取字典的值：键不存在时返回默认值而不报错
        return f"{done}/{len(todos)} tasks"  # 返回结果并结束当前函数；没有值就返回 None

    def validate(self, data: dict[str, Any]) -> str | None:  # 定义函数 validate：self 相当于 Java 的 this，必须写在第一个参数
        todos = data.get("todos")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not isinstance(todos, list):  # 条件判断：条件成立才执行下面缩进的代码
            return "todos must be an array"  # 返回结果并结束当前函数；没有值就返回 None
        if len(todos) > 100:  # 条件判断：条件成立才执行下面缩进的代码
            return "too many todos (max 100)"  # 返回结果并结束当前函数；没有值就返回 None
        for index, todo in enumerate(todos):  # 循环遍历：依次取出序列里的每个元素
            if not isinstance(todo, dict):  # 条件判断：条件成立才执行下面缩进的代码
                return f"todos[{index}] must be an object"  # 返回结果并结束当前函数；没有值就返回 None
            if not str(todo.get("content") or "").strip():  # 条件判断：条件成立才执行下面缩进的代码
                return f"todos[{index}].content is required"  # 返回结果并结束当前函数；没有值就返回 None
            if todo.get("status") not in VALID_STATUS:  # 条件判断：条件成立才执行下面缩进的代码
                return f"todos[{index}].status must be one of {sorted(VALID_STATUS)}"  # 返回结果并结束当前函数；没有值就返回 None
            if not str(todo.get("activeForm") or "").strip():  # 条件判断：条件成立才执行下面缩进的代码
                return f"todos[{index}].activeForm is required"  # 返回结果并结束当前函数；没有值就返回 None
        return None  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        todos = [  # 给变量 todos 赋值；冒号后面是类型提示，不强制检查
            {  # 执行一行 Python 代码
                "content": str(todo["content"]).strip(),  # 执行一行 Python 代码
                "status": todo["status"],  # 执行一行 Python 代码
                "activeForm": str(todo["activeForm"]).strip(),  # 执行一行 Python 代码
            }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            for todo in data.get("todos") or []  # 循环遍历：依次取出序列里的每个元素
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if ctx.agent is not None:  # 条件判断：条件成立才执行下面缩进的代码
            ctx.agent.set_todos(todos)  # 执行一行 Python 代码
        return self.ok(  # 返回结果并结束当前函数；没有值就返回 None
            "Todos have been modified successfully. Keep using the todo list to track "  # 执行一行 Python 代码
            "your progress; mark items completed as soon as they are done.",  # 执行一行 Python 代码
            todos=todos,  # 给变量 todos 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
