"""Shell 工具：Bash / BashOutput / KillShell，以及后台进程管理。

Windows 上没有 bash 时会自动退回 PowerShell；Git Bash 存在时优先用它，
这样模型写出的 `ls`、`grep`、`&&` 等命令可以直接工作。
所有命令都通过 build_shell_invocation() 组装，统一 UTF-8 输出。

run_in_background=true 时进程交给 ShellManager，输出写入
~/.yotcode/tmp/bash_xxx.log，之后用 BashOutput 增量读取、KillShell 结束。

Java 背景速览（本文件常见写法）
--------------------------------
* ``asyncio.create_subprocess_shell(cmd)``：异步启动 shell 进程；
  Java 里用 ProcessBuilder.start()，但要自己处理流和线程。
* ``await asyncio.gather(...)``：并发等多个异步任务都完成；
  Java 里类似 CompletableFuture.allOf(...).get()。
* ``os.name == "nt"`` 判断 Windows；``uuid.uuid4().hex[:8]`` 生成短随机 ID。
* ``signal.SIGTERM``：给后台进程发终止信号；Windows 下要转成 taskkill，所以有分支判断。
* ``list[str]`` 类型提示 + ``" ".join(args)``：把参数列表拼成命令行字符串，
  Java 里用 String.join(" ", args)。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import re  # 导入 re 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
import signal  # 导入 signal 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
import uuid  # 导入 uuid 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..utils import format_duration, truncate_middle  # 从指定模块导入名称（相对导入时点号表示当前包）
from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）

MAX_OUTPUT = 30_000  # 给变量 MAX_OUTPUT 赋值；冒号后面是类型提示，不强制检查
DANGEROUS_PATTERNS = [  # 给变量 DANGEROUS_PATTERNS 赋值；冒号后面是类型提示，不强制检查
    r"\brm\s+-[a-z]*[rf]", r"\bgit\s+(reset\s+--hard|clean\s+-[a-z]*f)",  # 执行一行 Python 代码
    r"\bformat\b", r"\bmkfs\b", r"\bdd\s+if=", r"\bshutdown\b", r"\breboot\b",  # 执行一行 Python 代码
    r"\bdel\s+/[sq]\b", r"\brmdir\s+/s\b", r">\s*/dev/sd", r":\(\)\s*\{",  # 执行一行 Python 代码
]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def is_dangerous(command: str) -> bool:  # 定义函数 is_dangerous：self 相当于 Java 的 this，必须写在第一个参数
    """粗粒度危险命令检测，仅用于权限弹窗里的红色警告。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    lowered = command.lower()  # 给变量 lowered 赋值；冒号后面是类型提示，不强制检查
    return any(re.search(pat, lowered) for pat in DANGEROUS_PATTERNS)  # 返回结果并结束当前函数；没有值就返回 None


def build_shell_invocation(shell: str, command: str) -> list[str]:  # 定义函数 build_shell_invocation：self 相当于 Java 的 this，必须写在第一个参数
    shell = shell or ""  # 给变量 shell 赋值；冒号后面是类型提示，不强制检查
    name = Path(shell).name.lower()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    if "powershell" in name or shell.lower() in ("powershell", "pwsh"):  # 条件判断：条件成立才执行下面缩进的代码
        exe = shell if Path(shell).exists() else (shutil.which("pwsh") or "powershell")  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        prefix = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Console]::OutputEncoding; "  # 给变量 prefix 赋值；冒号后面是类型提示，不强制检查
        return [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", prefix + command]  # 返回结果并结束当前函数；没有值就返回 None
    if name in ("cmd.exe",) or shell.lower() == "cmd":  # 条件判断：条件成立才执行下面缩进的代码
        return ["cmd.exe", "/d", "/s", "/c", f"chcp 65001>nul & {command}"]  # 返回结果并结束当前函数；没有值就返回 None
    # bash / sh / zsh / fish / git-bash
    exe = shell  # 给变量 exe 赋值；冒号后面是类型提示，不强制检查
    if not Path(shell).exists():  # 条件判断：条件成立才执行下面缩进的代码
        exe = shutil.which(shell) or shutil.which("bash") or "/bin/sh"  # 给变量 exe 赋值；冒号后面是类型提示，不强制检查
    return [exe, "-c", command]  # 返回结果并结束当前函数；没有值就返回 None


async def _kill_tree(process: asyncio.subprocess.Process) -> None:  # 定义异步函数 _kill_tree：调用时要 await，不会卡住整个程序
    if process.returncode is not None:  # 条件判断：条件成立才执行下面缩进的代码
        return  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        if os.name == "nt":  # 条件判断：条件成立才执行下面缩进的代码
            killer = await asyncio.create_subprocess_exec(  # 给变量 killer 赋值；冒号后面是类型提示，不强制检查
                "taskkill", "/F", "/T", "/PID", str(process.pid),  # 执行一行 Python 代码
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            await killer.wait()  # 等待异步操作完成，期间让出执行权给别的任务
        else:  # 否则：上面条件都不成立时执行这里
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)  # 执行一行 Python 代码
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                process.kill()  # 执行一行 Python 代码
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            process.kill()  # 执行一行 Python 代码
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        await asyncio.wait_for(process.wait(), timeout=5)  # 等待异步操作完成，期间让出执行权给别的任务
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 空语句：什么都不做，仅用于占位保证语法完整


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class BackgroundShell:  # 定义类 BackgroundShell
    id: str  # 执行一行 Python 代码
    command: str  # 执行一行 Python 代码
    process: asyncio.subprocess.Process  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
    log_path: Path  # 执行一行 Python 代码
    output: str = ""  # 给变量 output 赋值；冒号后面是类型提示，不强制检查
    read_offset: int = 0  # 给变量 read_offset 赋值；冒号后面是类型提示，不强制检查
    exit_code: int | None = None  # 给变量 exit_code 赋值；冒号后面是类型提示，不强制检查
    started: float = field(default_factory=time.time)  # 给变量 started 赋值；冒号后面是类型提示，不强制检查
    reader: asyncio.Task | None = None  # 给变量 reader 赋值；冒号后面是类型提示，不强制检查

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def running(self) -> bool:  # 定义函数 running：self 相当于 Java 的 this，必须写在第一个参数
        return self.exit_code is None  # 返回结果并结束当前函数；没有值就返回 None


class ShellManager:  # 定义类 ShellManager
    def __init__(self, tmp_dir: Path) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.tmp_dir = tmp_dir  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.shells: dict[str, BackgroundShell] = {}  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.tmp_dir.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    async def start(self, command: str, ctx: ToolContext) -> BackgroundShell:  # 定义异步函数 start：调用时要 await，不会卡住整个程序
        shell_id = f"bash_{uuid.uuid4().hex[:8]}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        argv = build_shell_invocation(ctx.config.shell, command)  # 给变量 argv 赋值；冒号后面是类型提示，不强制检查
        env = self._env(ctx)  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
        process = await asyncio.create_subprocess_exec(  # 给变量 process 赋值；冒号后面是类型提示，不强制检查
            *argv, cwd=str(ctx.cwd), env=env,  # 执行一行 Python 代码
            stdout=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
            stderr=asyncio.subprocess.STDOUT,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
            **self._popen_kwargs(),  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        log_path = self.tmp_dir / f"{shell_id}.log"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        shell = BackgroundShell(shell_id, command, process, log_path)  # 给变量 shell 赋值；冒号后面是类型提示，不强制检查
        self.shells[shell_id] = shell  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        shell.reader = asyncio.create_task(self._reader(shell))  # 执行一行 Python 代码
        return shell  # 返回结果并结束当前函数；没有值就返回 None

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def _popen_kwargs() -> dict[str, Any]:  # 定义函数 _popen_kwargs：self 相当于 Java 的 this，必须写在第一个参数
        if os.name == "nt":  # 条件判断：条件成立才执行下面缩进的代码
            return {"creationflags": 0x00000200}  # CREATE_NEW_PROCESS_GROUP
        return {"start_new_session": True}  # 返回结果并结束当前函数；没有值就返回 None

    def _env(self, ctx: ToolContext) -> dict[str, str]:  # 定义函数 _env：self 相当于 Java 的 this，必须写在第一个参数
        env = dict(os.environ)  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
        env.update({str(k): str(v) for k, v in (ctx.config.env or {}).items()})  # 执行一行 Python 代码
        env.setdefault("PYTHONIOENCODING", "utf-8")  # 执行一行 Python 代码
        env.setdefault("PYTHONUTF8", "1")  # 执行一行 Python 代码
        env.setdefault("GIT_PAGER", "cat")  # 执行一行 Python 代码
        env.setdefault("PAGER", "cat")  # 执行一行 Python 代码
        env.setdefault("TERM", "xterm-256color")  # 执行一行 Python 代码
        return env  # 返回结果并结束当前函数；没有值就返回 None

    async def _reader(self, shell: BackgroundShell) -> None:  # 定义异步函数 _reader：调用时要 await，不会卡住整个程序
        assert shell.process.stdout is not None  # 执行一行 Python 代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            with open(shell.log_path, "wb") as log:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                while True:  # 循环：只要条件成立就反复执行
                    chunk = await shell.process.stdout.read(4096)  # 给变量 chunk 赋值；冒号后面是类型提示，不强制检查
                    if not chunk:  # 条件判断：条件成立才执行下面缩进的代码
                        break  # 跳出当前循环，不再继续
                    log.write(chunk)  # 执行一行 Python 代码
                    log.flush()  # 执行一行 Python 代码
                    shell.output += chunk.decode("utf-8", errors="replace")  # 执行一行 Python 代码
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
        finally:  # finally 块：无论是否发生异常，最后都会执行
            shell.exit_code = await shell.process.wait()  # 执行一行 Python 代码

    def read(self, shell_id: str) -> tuple[BackgroundShell | None, str]:  # 定义函数 read：self 相当于 Java 的 this，必须写在第一个参数
        shell = self.shells.get(shell_id)  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not shell:  # 条件判断：条件成立才执行下面缩进的代码
            return None, ""  # 返回结果并结束当前函数；没有值就返回 None
        new = shell.output[shell.read_offset:]  # 给变量 new 赋值；冒号后面是类型提示，不强制检查
        shell.read_offset = len(shell.output)  # 执行一行 Python 代码
        return shell, new  # 返回结果并结束当前函数；没有值就返回 None

    async def kill(self, shell_id: str) -> BackgroundShell | None:  # 定义异步函数 kill：调用时要 await，不会卡住整个程序
        shell = self.shells.get(shell_id)  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not shell:  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        await _kill_tree(shell.process)  # 等待异步操作完成，期间让出执行权给别的任务
        if shell.reader:  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                await asyncio.wait_for(shell.reader, timeout=3)  # 等待异步操作完成，期间让出执行权给别的任务
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整
        if shell.exit_code is None:  # 条件判断：条件成立才执行下面缩进的代码
            shell.exit_code = shell.process.returncode if shell.process.returncode is not None else -1  # 执行一行 Python 代码
        return shell  # 返回结果并结束当前函数；没有值就返回 None

    async def cleanup(self) -> None:  # 定义异步函数 cleanup：调用时要 await，不会卡住整个程序
        for shell in list(self.shells.values()):  # 循环遍历：依次取出序列里的每个元素
            if shell.running:  # 条件判断：条件成立才执行下面缩进的代码
                await _kill_tree(shell.process)  # 等待异步操作完成，期间让出执行权给别的任务


class BashTool(Tool):  # 定义类 BashTool，继承 Tool
    name = "Bash"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Executes a shell command in a persistent working directory and returns its "  # 执行一行 Python 代码
        "output. Use it for git, builds, tests, package managers and scripts. Never use "  # 执行一行 Python 代码
        "it for file reading/searching/editing when the dedicated tools can do the job. "  # 执行一行 Python 代码
        "Prefer non-interactive commands. Output is truncated to 30000 characters.\n\n"  # 执行一行 Python 代码
        "Guidelines:\n"  # 执行一行 Python 代码
        "- Quote paths containing spaces.\n"  # 执行一行 Python 代码
        "- Use `timeout` (ms) for long builds.\n"  # 执行一行 Python 代码
        "- Use run_in_background for dev servers / watch tasks, then read output with "  # 执行一行 Python 代码
        "BashOutput and stop it with KillShell.\n"  # 执行一行 Python 代码
        "- Chain dependent commands with `&&`; use `;` only when failures are acceptable."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "command": {"type": "string", "description": "The command to execute."},  # 执行一行 Python 代码
            "description": {  # 执行一行 Python 代码
                "type": "string",  # 执行一行 Python 代码
                "description": "5-10 word description of what the command does.",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "timeout": {  # 执行一行 Python 代码
                "type": "integer",  # 执行一行 Python 代码
                "description": "Timeout in milliseconds (max 600000, default 120000).",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "run_in_background": {  # 执行一行 Python 代码
                "type": "boolean",  # 执行一行 Python 代码
                "description": "Run in the background and return immediately.",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["command"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        # 界面上显示真正的命令，比 description 更有信息量；
        # permission 提示同样需要看到要执行什么。
        command = str(data.get("command") or "").replace("\n", " ; ")  # 安全读取字典的值：键不存在时返回默认值而不报错
        return command[:90] + ("..." if len(command) > 90 else "")  # 返回结果并结束当前函数；没有值就返回 None

    def get_diff(self, data: dict[str, Any], ctx: ToolContext) -> tuple[str, str, str] | None:  # 定义函数 get_diff：self 相当于 Java 的 this，必须写在第一个参数
        return None  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        command = str(data.get("command") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not command:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("command is required")  # 返回结果并结束当前函数；没有值就返回 None
        if len(command) > 30_000:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("command is too long (max 30000 characters)")  # 返回结果并结束当前函数；没有值就返回 None
        timeout_ms = int(data.get("timeout") or 120_000)  # 安全读取字典的值：键不存在时返回默认值而不报错
        timeout_ms = max(1000, min(timeout_ms, 600_000))  # 给变量 timeout_ms 赋值；冒号后面是类型提示，不强制检查
        shells: ShellManager = ctx.shells  # 给变量 shells 赋值；冒号后面是类型提示，不强制检查

        # 后台任务立即返回 shell id，避免 dev server 之类的命令卡住整个回合。
        if data.get("run_in_background"):  # 条件判断：条件成立才执行下面缩进的代码
            shell = await shells.start(command, ctx)  # 给变量 shell 赋值；冒号后面是类型提示，不强制检查
            return self.ok(  # 返回结果并结束当前函数；没有值就返回 None
                f"Command running in background with ID: {shell.id}\n"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                f"Output is being written to {shell.log_path}\n"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                f"Use BashOutput with bash_id='{shell.id}' to read it.",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                bash_id=shell.id, background=True, command=command,  # 给变量 bash_id 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

        argv = build_shell_invocation(ctx.config.shell, command)  # 给变量 argv 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            process = await asyncio.create_subprocess_exec(  # 给变量 process 赋值；冒号后面是类型提示，不强制检查
                *argv, cwd=str(ctx.cwd), env=shells._env(ctx),  # 执行一行 Python 代码
                stdout=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
                stderr=asyncio.subprocess.STDOUT,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
                **ShellManager._popen_kwargs(),  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        except FileNotFoundError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                f"Shell not found: {ctx.config.shell}. Set 'shell' in settings or YOTCODE_SHELL."  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Failed to start command: {exc}")  # 返回结果并结束当前函数；没有值就返回 None

        started = time.time()  # 给变量 started 赋值；冒号后面是类型提示，不强制检查
        chunks: list[str] = []  # 给变量 chunks 赋值；冒号后面是类型提示，不强制检查
        interrupted = False  # 给变量 interrupted 赋值；冒号后面是类型提示，不强制检查
        timed_out = False  # 给变量 timed_out 赋值；冒号后面是类型提示，不强制检查
        assert process.stdout is not None  # 执行一行 Python 代码
        deadline = started + timeout_ms / 1000  # 给变量 deadline 赋值；冒号后面是类型提示，不强制检查
        while True:  # 循环：只要条件成立就反复执行
            if ctx.cancel.is_set():  # 条件判断：条件成立才执行下面缩进的代码
                interrupted = True  # 给变量 interrupted 赋值；冒号后面是类型提示，不强制检查
                await _kill_tree(process)  # 等待异步操作完成，期间让出执行权给别的任务
                break  # 跳出当前循环，不再继续
            remaining = deadline - time.time()  # 给变量 remaining 赋值；冒号后面是类型提示，不强制检查
            if remaining <= 0:  # 条件判断：条件成立才执行下面缩进的代码
                timed_out = True  # 给变量 timed_out 赋值；冒号后面是类型提示，不强制检查
                await _kill_tree(process)  # 等待异步操作完成，期间让出执行权给别的任务
                break  # 跳出当前循环，不再继续
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                chunk = await asyncio.wait_for(process.stdout.read(8192), timeout=min(0.25, remaining))  # 给变量 chunk 赋值；冒号后面是类型提示，不强制检查
            except asyncio.TimeoutError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                break  # 跳出当前循环，不再继续
            if not chunk:  # 条件判断：条件成立才执行下面缩进的代码
                break  # 跳出当前循环，不再继续
            chunks.append(chunk.decode("utf-8", errors="replace"))  # 往列表末尾追加一个元素
            if sum(len(c) for c in chunks) > MAX_OUTPUT * 3:  # 条件判断：条件成立才执行下面缩进的代码
                # keep memory bounded; further output is still drained below
                chunks = ["".join(chunks)[-MAX_OUTPUT * 2:]]  # 给变量 chunks 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            await asyncio.wait_for(process.wait(), timeout=5)  # 等待异步操作完成，期间让出执行权给别的任务
        except asyncio.TimeoutError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            await _kill_tree(process)  # 等待异步操作完成，期间让出执行权给别的任务
        output = "".join(chunks).replace("\r\n", "\n").replace("\r", "\n").strip()  # 给变量 output 赋值；冒号后面是类型提示，不强制检查
        elapsed = time.time() - started  # 给变量 elapsed 赋值；冒号后面是类型提示，不强制检查
        exit_code = process.returncode  # 给变量 exit_code 赋值；冒号后面是类型提示，不强制检查

        if interrupted:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                "Command interrupted by the user."  # 执行一行 Python 代码
                + (f"\n\nPartial output:\n{output}" if output else ""),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                command=command,  # 给变量 command 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if timed_out:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                f"Command timed out after {format_duration(elapsed)} (limit {timeout_ms}ms). "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                "Consider run_in_background for long-running processes."  # 执行一行 Python 代码
                + (f"\n\nPartial output:\n{output}" if output else ""),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                command=command, timed_out=True,  # 给变量 command 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

        display, truncated = truncate_middle(output, MAX_OUTPUT)  # 执行一行 Python 代码
        if not display.strip():  # 条件判断：条件成立才执行下面缩进的代码
            display = "(no output)"  # 给变量 display 赋值；冒号后面是类型提示，不强制检查
        if exit_code not in (0, None):  # 条件判断：条件成立才执行下面缩进的代码
            display += f"\n\n(exit code {exit_code})"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        meta = {"command": command, "exit_code": exit_code, "duration": elapsed}  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
        if truncated:  # 条件判断：条件成立才执行下面缩进的代码
            meta["truncated"] = True  # 执行一行 Python 代码
        return ToolResult(display, is_error=exit_code not in (0, None), meta=meta)  # 返回结果并结束当前函数；没有值就返回 None


class BashOutputTool(Tool):  # 定义类 BashOutputTool，继承 Tool
    name = "BashOutput"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    # 只是读取后台任务的新输出，不影响进程本身，可以并发
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Reads new output from a background shell started with Bash(run_in_background=true). "  # 执行一行 Python 代码
        "Returns output produced since the last read, plus the running status."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "bash_id": {"type": "string", "description": "ID returned by the Bash tool."},  # 执行一行 Python 代码
            "filter": {"type": "string", "description": "Optional regex; only matching lines are returned."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["bash_id"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("bash_id") or "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        shells: ShellManager = ctx.shells  # 给变量 shells 赋值；冒号后面是类型提示，不强制检查
        shell_id = str(data.get("bash_id") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        shell, new = shells.read(shell_id)  # 执行一行 Python 代码
        if shell is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"No background shell with id {shell_id}")  # 返回结果并结束当前函数；没有值就返回 None
        if data.get("filter"):  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                regex = re.compile(str(data["filter"]))  # 给变量 regex 赋值；冒号后面是类型提示，不强制检查
                new = "\n".join(line for line in new.splitlines() if regex.search(line))  # 给变量 new 赋值；冒号后面是类型提示，不强制检查
            except re.error:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整
        status = "running" if shell.running else f"completed (exit code {shell.exit_code})"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if not new.strip():  # 条件判断：条件成立才执行下面缩进的代码
            new = "(no new output)"  # 给变量 new 赋值；冒号后面是类型提示，不强制检查
        display, _ = truncate_middle(new, MAX_OUTPUT)  # 执行一行 Python 代码
        return self.ok(  # 返回结果并结束当前函数；没有值就返回 None
            f"Status: {status}\nDuration: {format_duration(time.time() - shell.started)}\n\n{display}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            bash_id=shell_id, running=shell.running,  # 给变量 bash_id 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class KillShellTool(Tool):  # 定义类 KillShellTool，继承 Tool
    name = "KillShell"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = False  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    description = "Kills a background shell by ID and returns its final status."  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "shell_id": {"type": "string", "description": "Background shell ID (bash_...)."},  # 执行一行 Python 代码
            "bash_id": {"type": "string", "description": "Alias for shell_id."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("shell_id") or data.get("bash_id") or "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        shells: ShellManager = ctx.shells  # 给变量 shells 赋值；冒号后面是类型提示，不强制检查
        shell_id = str(data.get("shell_id") or data.get("bash_id") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        shell = await shells.kill(shell_id)  # 给变量 shell 赋值；冒号后面是类型提示，不强制检查
        if shell is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"No background shell with id {shell_id}")  # 返回结果并结束当前函数；没有值就返回 None
        return self.ok(f"Killed background shell {shell_id} (exit code {shell.exit_code}).")  # 返回结果并结束当前函数；没有值就返回 None
