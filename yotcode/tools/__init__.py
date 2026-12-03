"""内置工具注册中心：把所有工具装配成一份清单交给 Agent。

Built-in tool registry.

create_tools() 在这里 new 出全部内置工具（Read / Write / Edit / Bash / Grep 等），
再按配置里的白名单 / 黑名单过滤。Agent 拿到清单后，把每个工具的 name、
description、input_schema 告诉大模型；模型请求某个工具时，Agent 按名字从这份
清单里找到对应实例并调用它的 run()。

想加一个新工具：写好子类后，来这里的 create_tools() 里注册一次即可。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import fnmatch  # 导入 fnmatch 模块，之后可以用 模块名.功能 调用
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）
from .file_tools import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    EditTool,  # 执行一行 Python 代码
    GlobTool,  # 执行一行 Python 代码
    GrepTool,  # 执行一行 Python 代码
    LSTool,  # 执行一行 Python 代码
    MultiEditTool,  # 执行一行 Python 代码
    ReadTool,  # 执行一行 Python 代码
    WriteTool,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from .interaction import AskUserQuestionTool, ExitPlanModeTool, TaskTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from .mcp import MCPManager, MCPTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from .orchestration import TaskPlanTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from .planning import TodoWriteTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from .shell_tools import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    BashOutputTool,  # 执行一行 Python 代码
    BashTool,  # 执行一行 Python 代码
    KillShellTool,  # 执行一行 Python 代码
    ShellManager,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from .skill_tools import SkillTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from .web_tools import WebFetchTool, WebSearchTool  # 从指定模块导入名称（相对导入时点号表示当前包）

__all__ = [  # 给变量 __all__ 赋值；冒号后面是类型提示，不强制检查
    "Tool", "ToolContext", "ToolResult", "ShellManager", "MCPManager", "MCPTool",  # 执行一行 Python 代码
    "create_tools", "filter_tools", "READ_ONLY_NAMES",  # 执行一行 Python 代码
]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

READ_ONLY_NAMES = {  # 给变量 READ_ONLY_NAMES 赋值；冒号后面是类型提示，不强制检查
    "Read", "LS", "Glob", "Grep", "BashOutput", "WebFetch", "WebSearch",  # 执行一行 Python 代码
    "Task", "AskUserQuestion", "ExitPlanMode", "Skill", "TaskPlan",  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def create_tools() -> list[Tool]:  # 定义函数 create_tools：self 相当于 Java 的 this，必须写在第一个参数
    return [  # 返回结果并结束当前函数；没有值就返回 None
        ReadTool(),  # 执行一行 Python 代码
        WriteTool(),  # 执行一行 Python 代码
        EditTool(),  # 执行一行 Python 代码
        MultiEditTool(),  # 执行一行 Python 代码
        LSTool(),  # 执行一行 Python 代码
        GlobTool(),  # 执行一行 Python 代码
        GrepTool(),  # 执行一行 Python 代码
        BashTool(),  # 执行一行 Python 代码
        BashOutputTool(),  # 执行一行 Python 代码
        KillShellTool(),  # 执行一行 Python 代码
        WebFetchTool(),  # 执行一行 Python 代码
        WebSearchTool(),  # 执行一行 Python 代码
        TodoWriteTool(),  # 执行一行 Python 代码
        TaskTool(),  # 执行一行 Python 代码
        AskUserQuestionTool(),  # 执行一行 Python 代码
        ExitPlanModeTool(),  # 执行一行 Python 代码
        SkillTool(),  # 执行一行 Python 代码
        TaskPlanTool(),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def filter_tools(  # 定义函数 filter_tools：self 相当于 Java 的 this，必须写在第一个参数
    tools: list[Tool],  # 执行一行 Python 代码
    *,  # 执行一行 Python 代码
    allowed: list[str] | None = None,  # 给变量 allowed 赋值；冒号后面是类型提示，不强制检查
    disallowed: list[str] | None = None,  # 给变量 disallowed 赋值；冒号后面是类型提示，不强制检查
    permission_mode: str = "default",  # 给变量 permission_mode 赋值；冒号后面是类型提示，不强制检查
) -> list[Tool]:  # 执行一行 Python 代码
    result: list[Tool] = []  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    allowed = [a for a in (allowed or []) if a]  # 给变量 allowed 赋值；冒号后面是类型提示，不强制检查
    disallowed = [d for d in (disallowed or []) if d]  # 给变量 disallowed 赋值；冒号后面是类型提示，不强制检查
    for tool in tools:  # 循环遍历：依次取出序列里的每个元素
        name = tool.name  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
        if allowed and not any(fnmatch.fnmatch(name, pattern) for pattern in allowed):  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if disallowed and any(fnmatch.fnmatch(name, pattern) for pattern in disallowed):  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        result.append(tool)  # 往列表末尾追加一个元素
    return result  # 返回结果并结束当前函数；没有值就返回 None
