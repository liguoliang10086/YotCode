"""Skill 工具：让模型按需加载技能包正文。

system prompt 里只放 skill 的名字和描述（几十 token），
模型判断某个 skill 和当前任务相关时，才调用这个工具把正文读进来。
这就是「渐进式披露」——不相关的 skill 永远不会占用上下文。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..skills import load_skills, skill_body  # 从指定模块导入名称（相对导入时点号表示当前包）
from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）


class SkillTool(Tool):  # 定义类 SkillTool，继承 Tool
    name = "Skill"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Load the full instructions of a skill listed in the system prompt. A skill is a "  # 执行一行 Python 代码
        "reusable playbook or knowledge pack stored as a markdown file (SKILL.md). Call "  # 执行一行 Python 代码
        "this only when a skill's description matches the current task, then follow the "  # 执行一行 Python 代码
        "instructions it returns."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "name": {  # 执行一行 Python 代码
                "type": "string",  # 执行一行 Python 代码
                "description": "Skill name, exactly as listed in the system prompt.",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["name"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    # 只是读文件，不改任何东西，也不需要弹权限窗 → 可以和别的工具并发
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("name") or "skill")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        name = str(data.get("name") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not name:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("Skill name is required.")  # 返回结果并结束当前函数；没有值就返回 None
        skills = load_skills(ctx.cwd, ctx.config.home)  # 给变量 skills 赋值；冒号后面是类型提示，不强制检查
        spec = skills.get(name)  # 安全读取字典的值：键不存在时返回默认值而不报错
        if spec is None:  # 条件判断：条件成立才执行下面缩进的代码
            # 名字对不上时把可选项列出来，模型可以自己纠正
            available = ", ".join(sorted(skills)) or "(none)"  # 给变量 available 赋值；冒号后面是类型提示，不强制检查
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                f"No skill named '{name}'. Available skills: {available}."  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        body = skill_body(spec)  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        if not body.strip():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"Skill '{name}' is empty.")  # 返回结果并结束当前函数；没有值就返回 None
        header = [f"# Skill: {spec.name}"]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if spec.description:  # 条件判断：条件成立才执行下面缩进的代码
            header.append(spec.description)  # 往列表末尾追加一个元素
        if spec.allowed_tools:  # 条件判断：条件成立才执行下面缩进的代码
            header.append(  # 往列表末尾追加一个元素
                "Suggested tools for this skill: " + ", ".join(spec.allowed_tools)  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        header.append(f"Source: {spec.path}")  # 往列表末尾追加一个元素
        return self.ok("\n".join(header) + "\n\n" + body)  # 返回结果并结束当前函数；没有值就返回 None

