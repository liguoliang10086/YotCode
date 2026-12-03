"""子代理定义：内置 general-purpose / Explore + .yotcode/agents/*.md。

子代理拥有独立上下文窗口，适合“搜索整个仓库”“独立调查一个模块”等
会污染主对话的任务。自定义文件用 frontmatter 指定 description、tools、
model；tools 全是只读工具时会被标记为 read_only。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import home_dir, project_config_dir  # 从指定模块导入名称（相对导入时点号表示当前包）
from .utils import parse_frontmatter, read_text  # 从指定模块导入名称（相对导入时点号表示当前包）

EXPLORE_TOOLS = [  # 给变量 EXPLORE_TOOLS 赋值；冒号后面是类型提示，不强制检查
    "Read", "LS", "Glob", "Grep", "WebFetch", "WebSearch", "BashOutput", "TodoWrite",  # 执行一行 Python 代码
]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class SubagentSpec:  # 定义类 SubagentSpec
    name: str  # 执行一行 Python 代码
    description: str  # 执行一行 Python 代码
    prompt: str = ""  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
    tools: list[str] = field(default_factory=list)  # empty = all
    model: str | None = None  # 给变量 model 赋值；冒号后面是类型提示，不强制检查

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def read_only(self) -> bool:  # 定义函数 read_only：self 相当于 Java 的 this，必须写在第一个参数
        return bool(self.tools) and all(t in EXPLORE_TOOLS for t in self.tools)  # 返回结果并结束当前函数；没有值就返回 None


def builtin_subagents() -> dict[str, SubagentSpec]:  # 定义函数 builtin_subagents：self 相当于 Java 的 this，必须写在第一个参数
    return {  # 返回结果并结束当前函数；没有值就返回 None
        "general-purpose": SubagentSpec(  # 执行一行 Python 代码
            name="general-purpose",  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
            description="General agent with access to all tools for multi-step tasks.",  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        ),  # 执行一行 Python 代码
        "Explore": SubagentSpec(  # 执行一行 Python 代码
            name="Explore",  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
            description="Fast read-only agent for searching and understanding codebases.",  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
            tools=list(EXPLORE_TOOLS),  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
            prompt=(  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
                "You are a read-only exploration agent. Search the codebase and report "  # 执行一行 Python 代码
                "exactly what you find. Never modify files. Return a concise report with "  # 执行一行 Python 代码
                "file paths and line numbers."  # 执行一行 Python 代码
            ),  # 执行一行 Python 代码
        ),  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _agent_dirs(cwd: Path) -> list[Path]:  # 定义函数 _agent_dirs：self 相当于 Java 的 this，必须写在第一个参数
    home = Path.home()  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    return [  # 返回结果并结束当前函数；没有值就返回 None
        project_config_dir(cwd) / "agents",  # 执行一行 Python 代码
        Path(cwd) / ".claude" / "agents",  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        home_dir() / "agents",  # 执行一行 Python 代码
        home / ".claude" / "agents",  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def load_subagents(cwd: Path) -> dict[str, SubagentSpec]:  # 定义函数 load_subagents：self 相当于 Java 的 this，必须写在第一个参数
    agents = builtin_subagents()  # 给变量 agents 赋值；冒号后面是类型提示，不强制检查
    for directory in _agent_dirs(cwd):  # 循环遍历：依次取出序列里的每个元素
        if not directory.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        for path in sorted(directory.glob("*.md")):  # 循环遍历：依次取出序列里的每个元素
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                text, _, _ = read_text(path)  # 执行一行 Python 代码
            except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            meta, body = parse_frontmatter(text)  # 执行一行 Python 代码
            name = str(meta.get("name") or path.stem)  # 安全读取字典的值：键不存在时返回默认值而不报错
            tools = meta.get("tools")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if isinstance(tools, str):  # 条件判断：条件成立才执行下面缩进的代码
                tools = [t.strip() for t in tools.split(",") if t.strip()]  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
            elif not isinstance(tools, list):  # 否则如果：前面条件都不成立时，再判断这个条件
                tools = []  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
            agents[name] = SubagentSpec(  # 执行一行 Python 代码
                name=name,  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
                description=str(meta.get("description") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                prompt=body.strip(),  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
                tools=[str(t) for t in tools],  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
                model=str(meta["model"]) if meta.get("model") else None,  # 安全读取字典的值：键不存在时返回默认值而不报错
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    return agents  # 返回结果并结束当前函数；没有值就返回 None


def subagent_listing(cwd: Path) -> str:  # 定义函数 subagent_listing：self 相当于 Java 的 this，必须写在第一个参数
    agents = load_subagents(cwd)  # 给变量 agents 赋值；冒号后面是类型提示，不强制检查
    lines = ["Available sub-agents:", ""]  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    for name, spec in agents.items():  # 循环遍历：依次取出序列里的每个元素
        ro = " (read-only)" if spec.read_only else ""  # 给变量 ro 赋值；冒号后面是类型提示，不强制检查
        lines.append(f"- {name}{ro}: {spec.description or 'no description'}")  # 往列表末尾追加一个元素
    return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None
