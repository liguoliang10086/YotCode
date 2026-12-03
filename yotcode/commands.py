"""斜杠命令：内置命令元数据 + 自定义 Markdown 命令。

自定义命令放在 .yotcode/commands/*.md（或 .claude/commands），
文件开头可写 YAML frontmatter（description、allowed-tools 等）；
正文支持 $ARGUMENTS、!`shell 命令` 和 @文件 三种插值。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import Config, home_dir, project_config_dir  # 从指定模块导入名称（相对导入时点号表示当前包）
from .utils import parse_frontmatter, read_text  # 从指定模块导入名称（相对导入时点号表示当前包）

BUILTIN_COMMANDS: list[dict[str, str]] = [  # 给变量 BUILTIN_COMMANDS 赋值；冒号后面是类型提示，不强制检查
    {"name": "help", "args": "", "description": "Show commands and keyboard shortcuts"},  # 执行一行 Python 代码
    {"name": "clear", "args": "", "description": "Start a fresh conversation"},  # 执行一行 Python 代码
    {"name": "compact", "args": "[instructions]", "description": "Summarise the conversation to free context"},  # 执行一行 Python 代码
    {"name": "cost", "args": "", "description": "Show token usage and estimated cost"},  # 执行一行 Python 代码
    {"name": "status", "args": "", "description": "Show model, cwd, permissions and session info"},  # 执行一行 Python 代码
    {"name": "doctor", "args": "", "description": "Check the environment and configuration"},  # 执行一行 Python 代码
    {"name": "model", "args": "[name]", "description": "Switch the model"},  # 执行一行 Python 代码
    {"name": "config", "args": "", "description": "Show settings files and effective values"},  # 执行一行 Python 代码
    {"name": "permissions", "args": "", "description": "Show permission rules and mode"},  # 执行一行 Python 代码
    {"name": "memory", "args": "", "description": "List loaded CLAUDE.md memory files"},  # 执行一行 Python 代码
    {"name": "init", "args": "", "description": "Analyse the repo and create/update CLAUDE.md"},  # 执行一行 Python 代码
    {"name": "todos", "args": "", "description": "Show the current todo list"},  # 执行一行 Python 代码
    {"name": "agents", "args": "", "description": "List available sub-agents"},  # 执行一行 Python 代码
    {"name": "skills", "args": "", "description": "List available skills"},  # 执行一行 Python 代码
    {"name": "checkpoints", "args": "", "description": "List file checkpoints"},  # 执行一行 Python 代码
    {"name": "revert", "args": "[id]", "description": "Restore files from a checkpoint"},  # 执行一行 Python 代码
    {"name": "mcp", "args": "", "description": "Show MCP server status"},  # 执行一行 Python 代码
    {"name": "resume", "args": "[id]", "description": "Resume a previous session"},  # 执行一行 Python 代码
    {"name": "export", "args": "[path]", "description": "Export the transcript as markdown"},  # 执行一行 Python 代码
    {"name": "add-dir", "args": "<path>", "description": "Allow edits in another directory"},  # 执行一行 Python 代码
    {"name": "exit", "args": "", "description": "Exit YotCode"},  # 执行一行 Python 代码
]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

KEYBINDINGS = [  # 给变量 KEYBINDINGS 赋值；冒号后面是类型提示，不强制检查
    ("Enter", "Send message"),  # 执行一行 Python 代码
    ("Shift+Enter / Ctrl+J", "New line"),  # 执行一行 Python 代码
    ("Esc", "Interrupt the current response"),  # 执行一行 Python 代码
    ("Ctrl+C", "Interrupt, or clear input / exit when idle"),  # 执行一行 Python 代码
    ("Ctrl+D", "Exit"),  # 执行一行 Python 代码
    ("Ctrl+L", "Clear the screen"),  # 执行一行 Python 代码
    ("Ctrl+O", "Expand / collapse tool output"),  # 执行一行 Python 代码
    ("Shift+Tab", "Cycle permission mode"),  # 执行一行 Python 代码
    ("Ctrl+P", "Command palette"),  # 执行一行 Python 代码
    ("Up / Down", "Prompt history, or navigate completions"),  # 执行一行 Python 代码
    ("Tab", "Accept a completion"),  # 执行一行 Python 代码
    ("Ctrl+R", "Choose a session to resume"),  # 执行一行 Python 代码
]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class CustomCommand:  # 定义类 CustomCommand
    name: str  # 执行一行 Python 代码
    description: str  # 执行一行 Python 代码
    body: str  # 执行一行 Python 代码
    argument_hint: str = ""  # 给变量 argument_hint 赋值；冒号后面是类型提示，不强制检查
    allowed_tools: list[str] = field(default_factory=list)  # 给变量 allowed_tools 赋值；冒号后面是类型提示，不强制检查
    model: str | None = None  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
    source: Path | None = None  # 给变量 source 赋值；冒号后面是类型提示，不强制检查
    namespace: str = ""  # 给变量 namespace 赋值；冒号后面是类型提示，不强制检查

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def full_name(self) -> str:  # 定义函数 full_name：self 相当于 Java 的 this，必须写在第一个参数
        return f"{self.namespace}:{self.name}" if self.namespace else self.name  # 返回结果并结束当前函数；没有值就返回 None


def _command_dirs(cwd: Path) -> list[tuple[Path, str]]:  # 定义函数 _command_dirs：self 相当于 Java 的 this，必须写在第一个参数
    home = Path.home()  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    return [  # 返回结果并结束当前函数；没有值就返回 None
        (project_config_dir(cwd) / "commands", ""),  # 执行一行 Python 代码
        (Path(cwd) / ".claude" / "commands", ""),  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        (home_dir() / "commands", "user"),  # 执行一行 Python 代码
        (home / ".claude" / "commands", "user"),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def load_custom_commands(cwd: Path) -> dict[str, CustomCommand]:  # 定义函数 load_custom_commands：self 相当于 Java 的 this，必须写在第一个参数
    commands: dict[str, CustomCommand] = {}  # 给变量 commands 赋值；冒号后面是类型提示，不强制检查
    for directory, namespace in _command_dirs(cwd):  # 循环遍历：依次取出序列里的每个元素
        if not directory.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        for path in sorted(directory.rglob("*.md")):  # 循环遍历：依次取出序列里的每个元素
            if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                text, _, _ = read_text(path)  # 执行一行 Python 代码
            except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            meta, body = parse_frontmatter(text)  # 执行一行 Python 代码
            name = str(meta.get("name") or path.stem)  # 安全读取字典的值：键不存在时返回默认值而不报错
            if not namespace:  # 条件判断：条件成立才执行下面缩进的代码
                rel = path.relative_to(directory)  # 给变量 rel 赋值；冒号后面是类型提示，不强制检查
                if len(rel.parts) > 1:  # 条件判断：条件成立才执行下面缩进的代码
                    name = f"{rel.parent.as_posix()}/{name}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            tools = meta.get("allowed-tools") or meta.get("allowedTools") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
            if isinstance(tools, str):  # 条件判断：条件成立才执行下面缩进的代码
                tools = [t.strip() for t in tools.split(",") if t.strip()]  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
            command = CustomCommand(  # 给变量 command 赋值；冒号后面是类型提示，不强制检查
                name=name,  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
                description=str(meta.get("description") or "Custom command"),  # 安全读取字典的值：键不存在时返回默认值而不报错
                body=body.strip(),  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
                argument_hint=str(meta.get("argument-hint") or meta.get("argumentHint") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                allowed_tools=[str(t) for t in tools],  # 给变量 allowed_tools 赋值；冒号后面是类型提示，不强制检查
                model=str(meta["model"]) if meta.get("model") else None,  # 安全读取字典的值：键不存在时返回默认值而不报错
                source=path,  # 给变量 source 赋值；冒号后面是类型提示，不强制检查
                namespace=namespace,  # 给变量 namespace 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            commands[command.full_name] = command  # 执行一行 Python 代码
    return commands  # 返回结果并结束当前函数；没有值就返回 None


async def _run_shell(command: str, config: Config) -> str:  # 定义异步函数 _run_shell：调用时要 await，不会卡住整个程序
    from .tools.shell_tools import ShellManager, build_shell_invocation  # 从指定模块导入名称（相对导入时点号表示当前包）

    argv = build_shell_invocation(config.shell, command)  # 给变量 argv 赋值；冒号后面是类型提示，不强制检查
    process = await asyncio.create_subprocess_exec(  # 给变量 process 赋值；冒号后面是类型提示，不强制检查
        *argv,  # 执行一行 Python 代码
        cwd=str(config.cwd),  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        env={**os.environ, **{str(k): str(v) for k, v in (config.env or {}).items()}},  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
        stdout=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
        stderr=asyncio.subprocess.STDOUT,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    out, _ = await process.communicate()  # 执行一行 Python 代码
    return out.decode("utf-8", errors="replace").strip()  # 返回结果并结束当前函数；没有值就返回 None


async def expand_custom_command(command: CustomCommand, args: str,  # 定义异步函数 expand_custom_command：调用时要 await，不会卡住整个程序
                                config: Config) -> str:  # 执行一行 Python 代码
    body = command.body  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    parts = args.split()  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    body = body.replace("$ARGUMENTS", args)  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    for index in range(1, 10):  # 循环遍历：依次取出序列里的每个元素
        value = parts[index - 1] if len(parts) >= index else ""  # 给变量 value 赋值；冒号后面是类型提示，不强制检查
        body = body.replace(f"${index}", value)  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接

    # !`command` -> inject shell output
    import re  # 导入 re 模块，之后可以用 模块名.功能 调用

    pattern = re.compile(r"!`([^`]+)`")  # 给变量 pattern 赋值；冒号后面是类型提示，不强制检查

    async def run_block(match: re.Match[str]) -> str:  # 定义异步函数 run_block：调用时要 await，不会卡住整个程序
        return await _run_shell(match.group(1), config)  # 返回结果并结束当前函数；没有值就返回 None

    out: list[str] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    last = 0  # 给变量 last 赋值；冒号后面是类型提示，不强制检查
    for match in pattern.finditer(body):  # 循环遍历：依次取出序列里的每个元素
        out.append(body[last:match.start()])  # 往列表末尾追加一个元素
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            out.append(await run_block(match))  # 往列表末尾追加一个元素
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            out.append(f"(command failed: {exc})")  # 往列表末尾追加一个元素
        last = match.end()  # 给变量 last 赋值；冒号后面是类型提示，不强制检查
    out.append(body[last:])  # 往列表末尾追加一个元素
    body = "".join(out)  # 给变量 body 赋值；冒号后面是类型提示，不强制检查

    # @file includes
    def include_file(match: re.Match[str]) -> str:  # 定义函数 include_file：self 相当于 Java 的 this，必须写在第一个参数
        token = match.group(1)  # 给变量 token 赋值；冒号后面是类型提示，不强制检查
        path = Path(token)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        if not path.is_absolute():  # 条件判断：条件成立才执行下面缩进的代码
            path = config.cwd / path  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
        if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            return match.group(0)  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            text, _, _ = read_text(path)  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return match.group(0)  # 返回结果并结束当前函数；没有值就返回 None
        return f"<file path=\"{token}\">\n{text[:80_000]}\n</file>"  # 返回结果并结束当前函数；没有值就返回 None

    body = re.sub(r"(?<![\w@])@([^\s@]+)", include_file, body)  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    if args and "$ARGUMENTS" not in command.body and not re.search(r"\$\d", command.body):  # 条件判断：条件成立才执行下面缩进的代码
        body += f"\n\nArguments: {args}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    return body  # 返回结果并结束当前函数；没有值就返回 None


def parse_slash(text: str) -> tuple[str, str] | None:  # 定义函数 parse_slash：self 相当于 Java 的 this，必须写在第一个参数
    stripped = text.strip()  # 给变量 stripped 赋值；冒号后面是类型提示，不强制检查
    if not stripped.startswith("/"):  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    body = stripped[1:]  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    if not body:  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    name, _, args = body.partition(" ")  # 执行一行 Python 代码
    return name.strip(), args.strip()  # 返回结果并结束当前函数；没有值就返回 None


def help_markdown(config: Config, custom: dict[str, CustomCommand]) -> str:  # 定义函数 help_markdown：self 相当于 Java 的 this，必须写在第一个参数
    lines = ["# YotCode commands", "", "## Built-in", ""]  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    for item in BUILTIN_COMMANDS:  # 循环遍历：依次取出序列里的每个元素
        args = f" {item['args']}" if item["args"] else ""  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        lines.append(f"- `/{item['name']}{args}` — {item['description']}")  # 往列表末尾追加一个元素
    if custom:  # 条件判断：条件成立才执行下面缩进的代码
        lines += ["", "## Custom commands", ""]  # 执行一行 Python 代码
        for command in custom.values():  # 循环遍历：依次取出序列里的每个元素
            extra = f" {command.argument_hint}" if command.argument_hint else ""  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            lines.append(  # 往列表末尾追加一个元素
                f"- `/{command.full_name}{extra}` — {command.description}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                f"  <sub>({command.source})</sub>"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    lines += ["", "## Keyboard shortcuts", ""]  # 执行一行 Python 代码
    for key, description in KEYBINDINGS:  # 循环遍历：依次取出序列里的每个元素
        lines.append(f"- `{key}` — {description}")  # 往列表末尾追加一个元素
    lines += [  # 执行一行 Python 代码
        "",  # 执行一行 Python 代码
        "## Tips",  # 执行一行 Python 代码
        "",  # 执行一行 Python 代码
        "- `@path/to/file` in a message attaches the file contents.",  # 执行一行 Python 代码
        "- `!command` runs a shell command directly.",  # 执行一行 Python 代码
        "- `#note` appends a note to CLAUDE.md.",  # 执行一行 Python 代码
        "- `Shift+Tab` cycles: default → accept edits → plan mode.",  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None


def init_prompt() -> str:  # 定义函数 init_prompt：self 相当于 Java 的 this，必须写在第一个参数
    return (  # 返回结果并结束当前函数；没有值就返回 None
        "Analyse this codebase and create a CLAUDE.md file at the project root that "  # 执行一行 Python 代码
        "will help future coding agents work effectively. Include: the project's "  # 执行一行 Python 代码
        "purpose, the tech stack, key commands (install, build, test, lint, run), the "  # 执行一行 Python 代码
        "architecture and important directories, coding conventions, and any gotchas. "  # 执行一行 Python 代码
        "If CLAUDE.md already exists, improve it rather than duplicating it. Be concise "  # 执行一行 Python 代码
        "and use bullet points. Do not list every file."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
