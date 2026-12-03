"""生命周期 Hook：在 settings.json 里配置外部命令，扩展 Agent 行为。

支持的事件：SessionStart / UserPromptSubmit / PreToolUse / PostToolUse /
Stop / SessionEnd。Hook 通过 stdin 收到 JSON 上下文，可以返回
{"decision":"block"} 阻止操作，或返回 {"context":"..."} 向对话注入额外信息。

小白导读：
  Hook 就是“在固定时间点插一脚”的外部脚本。比如用户提交一句话之前，可以跑一个
  脚本把额外说明塞进对话；工具真正执行之前，也可以让脚本说“不行，拦下来”。
  这样不用改主程序，用户就能通过 settings.json 定制行为。

Java 背景速览（本文件常见写法）
--------------------------------
* ``await asyncio.create_subprocess_shell(...)``：启动外部进程但不阻塞，
  类似 Java 的 ProcessBuilder + 异步等待；``await proc.communicate()`` 拿到输出。
* ``asyncio.wait_for(...)``：给异步操作设超时，超时就抛 TimeoutError；
  Java 里要自己用 Future.get(timeout)。
* ``json.loads(stdout)``：把外部脚本输出的字符串解析成 dict，
  类似 Jackson/Gson 的 readValue。
* ``outcome.get("decision") == "block"``：dict.get 安全取值，避免键不存在报错。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from .tools.shell_tools import build_shell_invocation  # 从指定模块导入名称（相对导入时点号表示当前包）

HOOK_EVENTS = (  # 给变量 HOOK_EVENTS 赋值；冒号后面是类型提示，不强制检查
    "SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SessionEnd",  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class HookOutcome:  # 定义类 HookOutcome
    blocked: bool = False  # 给变量 blocked 赋值；冒号后面是类型提示，不强制检查
    reason: str = ""  # 给变量 reason 赋值；冒号后面是类型提示，不强制检查
    context: str = ""  # 给变量 context 赋值；冒号后面是类型提示，不强制检查


class HookRunner:  # 定义类 HookRunner
    def __init__(self, config: Config) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.config = config  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.hooks = config.hooks or {}  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _entries(self, event: str, tool_name: str | None) -> list[dict[str, Any]]:  # 定义函数 _entries：self 相当于 Java 的 this，必须写在第一个参数
        configured = self.hooks.get(event) or []  # 安全读取字典的值：键不存在时返回默认值而不报错
        if isinstance(configured, dict):  # 条件判断：条件成立才执行下面缩进的代码
            configured = [configured]  # 给变量 configured 赋值；冒号后面是类型提示，不强制检查
        out: list[dict[str, Any]] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
        for entry in configured:  # 循环遍历：依次取出序列里的每个元素
            if not isinstance(entry, dict):  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            matcher = str(entry.get("matcher") or "*")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if tool_name and matcher not in ("*", "") and matcher != tool_name:  # 条件判断：条件成立才执行下面缩进的代码
                # allow simple glob-ish prefix matching
                if not tool_name.startswith(matcher.replace("*", "")):  # 条件判断：条件成立才执行下面缩进的代码
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            # 标准写法：{"matcher": "Bash", "hooks": [{"command": "..."}]}。
            # 为了兼容更简洁的配置，也接受把 command 直接写在 entry 上：
            # {"matcher": "Bash", "command": "..."}。
            commands = entry.get("hooks") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
            if isinstance(commands, dict):  # 条件判断：条件成立才执行下面缩进的代码
                commands = [commands]  # 给变量 commands 赋值；冒号后面是类型提示，不强制检查
            if not commands and entry.get("command"):  # 条件判断：条件成立才执行下面缩进的代码
                commands = [entry]  # 给变量 commands 赋值；冒号后面是类型提示，不强制检查
            for command in commands:  # 循环遍历：依次取出序列里的每个元素
                if isinstance(command, dict) and command.get("command"):  # 条件判断：条件成立才执行下面缩进的代码
                    out.append(command)  # 往列表末尾追加一个元素
        return out  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, event: str, payload: dict[str, Any],  # 定义异步函数 run：调用时要 await，不会卡住整个程序
                  tool_name: str | None = None) -> HookOutcome:  # 给变量 tool_name 赋值；冒号后面是类型提示，不强制检查
        outcome = HookOutcome()  # 给变量 outcome 赋值；冒号后面是类型提示，不强制检查
        for hook in self._entries(event, tool_name):  # 循环遍历：依次取出序列里的每个元素
            command = str(hook.get("command") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if not command:  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            timeout = float(hook.get("timeout") or 60)  # 安全读取字典的值：键不存在时返回默认值而不报错
            argv = build_shell_invocation(self.config.shell, command)  # 给变量 argv 赋值；冒号后面是类型提示，不强制检查
            env = dict(os.environ)  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
            env.update({str(k): str(v) for k, v in (self.config.env or {}).items()})  # 执行一行 Python 代码
            env["CLAUDE_PROJECT_DIR"] = str(self.config.cwd)  # 执行一行 Python 代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                process = await asyncio.create_subprocess_exec(  # 给变量 process 赋值；冒号后面是类型提示，不强制检查
                    *argv,  # 执行一行 Python 代码
                    cwd=str(self.config.cwd),  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
                    env=env,  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
                    stdin=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
                    stdout=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
                    stderr=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                    stdout, stderr = await asyncio.wait_for(  # 执行一行 Python 代码
                        process.communicate(  # 执行一行 Python 代码
                            json.dumps(payload, ensure_ascii=False).encode("utf-8")  # 把 Python 对象序列化成 JSON 字符串
                        ),  # 执行一行 Python 代码
                        timeout=timeout,  # 给变量 timeout 赋值；冒号后面是类型提示，不强制检查
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                except asyncio.TimeoutError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                    process.kill()  # 执行一行 Python 代码
                    outcome.reason = f"Hook timed out after {timeout:.0f}s: {command}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                    outcome.blocked = event == "PreToolUse"  # 执行一行 Python 代码
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                outcome.reason = f"Hook failed to start: {exc}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            out_text = stdout.decode("utf-8", errors="replace").strip()  # 给变量 out_text 赋值；冒号后面是类型提示，不强制检查
            err_text = stderr.decode("utf-8", errors="replace").strip()  # 给变量 err_text 赋值；冒号后面是类型提示，不强制检查
            if process.returncode == 2:  # 条件判断：条件成立才执行下面缩进的代码
                outcome.blocked = True  # 执行一行 Python 代码
                outcome.reason = err_text or out_text or "Blocked by hook"  # 执行一行 Python 代码
            elif process.returncode not in (0, None):  # 否则如果：前面条件都不成立时，再判断这个条件
                outcome.reason = err_text or f"Hook exited with {process.returncode}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            if event == "UserPromptSubmit" and out_text:  # 条件判断：条件成立才执行下面缩进的代码
                outcome.context = (outcome.context + "\n" + out_text).strip()  # 执行一行 Python 代码
            if event == "PreToolUse" and out_text:  # 条件判断：条件成立才执行下面缩进的代码
                outcome.context = (outcome.context + "\n" + out_text).strip()  # 执行一行 Python 代码
        return outcome  # 返回结果并结束当前函数；没有值就返回 None
