"""MCP 客户端：连接外部 MCP 服务器，把它提供的工具"借"进来给模型用。

Minimal MCP (Model Context Protocol) stdio client.

MCP 是一个开放协议，很多第三方工具（数据库、浏览器、各种 SaaS）都提供 MCP 服务。
本模块用子进程启动 MCP 服务器，通过 stdin/stdout 交换"一行一条"的 JSON-RPC 消息，
只实现两个方法就够了：
  * tools/list  -> 问服务器"你有哪些工具"
  * tools/call  -> 让服务器执行某个工具

拿到的工具会被包装成普通 Tool（见 MCPTool），混进内置工具清单里，模型用起来
和用 Read / Grep 没有区别。这样 YotCode 不用为每个第三方服务单独写适配代码。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..config import project_config_dir  # 从指定模块导入名称（相对导入时点号表示当前包）
from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）


class MCPError(Exception):  # 定义类 MCPError，继承 Exception
    pass  # 空语句：什么都不做，仅用于占位保证语法完整


class MCPClient:  # 定义类 MCPClient
    def __init__(self, name: str, config: dict[str, Any], cwd: Path) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.name = name  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.config = config  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.cwd = cwd  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.process: asyncio.subprocess.Process | None = None  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
        self.tools: list[dict[str, Any]] = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._next_id = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._pending: dict[int, asyncio.Future] = {}  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._reader_task: asyncio.Task | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._stderr_task: asyncio.Task | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.error: str | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.log_path = project_config_dir(cwd) / f"mcp-{name}.log"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接

    async def start(self, timeout: float = 25.0) -> None:  # 定义异步函数 start：调用时要 await，不会卡住整个程序
        command = self.config.get("command")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not command:  # 条件判断：条件成立才执行下面缩进的代码
            raise MCPError("stdio MCP server requires a 'command'")  # 主动抛出异常，交给上层 except 处理
        args = [str(a) for a in (self.config.get("args") or [])]  # 安全读取字典的值：键不存在时返回默认值而不报错
        env = dict(os.environ)  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
        env.update({str(k): str(v) for k, v in (self.config.get("env") or {}).items()})  # 安全读取字典的值：键不存在时返回默认值而不报错
        exe = shutil.which(command) or command  # 给变量 exe 赋值；冒号后面是类型提示，不强制检查
        self.process = await asyncio.create_subprocess_exec(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            exe, *args,  # 执行一行 Python 代码
            cwd=str(self.cwd),  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
            env=env,  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
            stdin=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
            stdout=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
            stderr=asyncio.subprocess.PIPE,  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self._reader_task = asyncio.create_task(self._read_loop())  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._stderr_task = asyncio.create_task(self._drain_stderr())  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            await asyncio.wait_for(self._initialize(), timeout=timeout)  # 等待异步操作完成，期间让出执行权给别的任务
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            await self.close()  # 等待异步操作完成，期间让出执行权给别的任务
            raise MCPError(f"MCP server '{self.name}' failed to initialize: {exc}") from exc  # 主动抛出异常，交给上层 except 处理

    async def _initialize(self) -> None:  # 定义异步函数 _initialize：调用时要 await，不会卡住整个程序
        result = await self._request("initialize", {  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
            "protocolVersion": "2024-11-05",  # 执行一行 Python 代码
            "capabilities": {},  # 执行一行 Python 代码
            "clientInfo": {"name": "yotcode", "version": "0.1.0"},  # 执行一行 Python 代码
        })  # 执行一行 Python 代码
        await self._notify("notifications/initialized", {})  # 等待异步操作完成，期间让出执行权给别的任务
        listed = await self._request("tools/list", {})  # 给变量 listed 赋值；冒号后面是类型提示，不强制检查
        self.tools = list(listed.get("tools") or [])  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.server_info = result.get("serverInfo") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错

    async def _read_loop(self) -> None:  # 定义异步函数 _read_loop：调用时要 await，不会卡住整个程序
        assert self.process is not None and self.process.stdout is not None  # 执行一行 Python 代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            while True:  # 循环：只要条件成立就反复执行
                line = await self.process.stdout.readline()  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
                if not line:  # 条件判断：条件成立才执行下面缩进的代码
                    break  # 跳出当前循环，不再继续
                text = line.decode("utf-8", errors="replace").strip()  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
                if not text:  # 条件判断：条件成立才执行下面缩进的代码
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                    message = json.loads(text)  # 把 JSON 字符串解析成 Python 字典/列表
                except json.JSONDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                if "id" in message and message["id"] in self._pending:  # 条件判断：条件成立才执行下面缩进的代码
                    future = self._pending.pop(message["id"])  # 给变量 future 赋值；冒号后面是类型提示，不强制检查
                    if future.done():  # 条件判断：条件成立才执行下面缩进的代码
                        continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                    if "error" in message:  # 条件判断：条件成立才执行下面缩进的代码
                        err = message["error"]  # 给变量 err 赋值；冒号后面是类型提示，不强制检查
                        future.set_exception(  # 执行一行 Python 代码
                            MCPError(err.get("message") if isinstance(err, dict) else str(err))  # 安全读取字典的值：键不存在时返回默认值而不报错
                        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    else:  # 否则：上面条件都不成立时执行这里
                        future.set_result(message.get("result") or {})  # 安全读取字典的值：键不存在时返回默认值而不报错
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            self.error = str(exc)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        finally:  # finally 块：无论是否发生异常，最后都会执行
            for future in self._pending.values():  # 循环遍历：依次取出序列里的每个元素
                if not future.done():  # 条件判断：条件成立才执行下面缩进的代码
                    future.set_exception(MCPError("MCP server disconnected"))  # 执行一行 Python 代码

    async def _drain_stderr(self) -> None:  # 定义异步函数 _drain_stderr：调用时要 await，不会卡住整个程序
        assert self.process is not None and self.process.stderr is not None  # 执行一行 Python 代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.log_path.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
            with open(self.log_path, "ab") as log:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                while True:  # 循环：只要条件成立就反复执行
                    line = await self.process.stderr.readline()  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
                    if not line:  # 条件判断：条件成立才执行下面缩进的代码
                        break  # 跳出当前循环，不再继续
                    log.write(line)  # 执行一行 Python 代码
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    async def _send(self, message: dict[str, Any]) -> None:  # 定义异步函数 _send：调用时要 await，不会卡住整个程序
        if not self.process or not self.process.stdin:  # 条件判断：条件成立才执行下面缩进的代码
            raise MCPError("MCP server is not running")  # 主动抛出异常，交给上层 except 处理
        data = json.dumps(message, ensure_ascii=False) + "\n"  # 把 Python 对象序列化成 JSON 字符串
        self.process.stdin.write(data.encode("utf-8"))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        await self.process.stdin.drain()  # 等待异步操作完成，期间让出执行权给别的任务

    async def _request(self, method: str, params: dict[str, Any],  # 定义异步函数 _request：调用时要 await，不会卡住整个程序
                       timeout: float = 60.0) -> dict[str, Any]:  # 给变量 timeout 赋值；冒号后面是类型提示，不强制检查
        self._next_id += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        request_id = self._next_id  # 给变量 request_id 赋值；冒号后面是类型提示，不强制检查
        future: asyncio.Future = asyncio.get_running_loop().create_future()  # 给变量 future 赋值；冒号后面是类型提示，不强制检查
        self._pending[request_id] = future  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        await self._send({  # 等待异步操作完成，期间让出执行权给别的任务
            "jsonrpc": "2.0", "id": request_id, "method": method, "params": params,  # 执行一行 Python 代码
        })  # 执行一行 Python 代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            return await asyncio.wait_for(future, timeout=timeout)  # 返回结果并结束当前函数；没有值就返回 None
        except asyncio.TimeoutError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            self._pending.pop(request_id, None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            raise MCPError(f"MCP request '{method}' timed out") from exc  # 主动抛出异常，交给上层 except 处理

    async def _notify(self, method: str, params: dict[str, Any]) -> None:  # 定义异步函数 _notify：调用时要 await，不会卡住整个程序
        await self._send({"jsonrpc": "2.0", "method": method, "params": params})  # 等待异步操作完成，期间让出执行权给别的任务

    async def call_tool(self, name: str, arguments: dict[str, Any],  # 定义异步函数 call_tool：调用时要 await，不会卡住整个程序
                        timeout: float = 180.0) -> ToolResult:  # 给变量 timeout 赋值；冒号后面是类型提示，不强制检查
        result = await self._request(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
            "tools/call", {"name": name, "arguments": arguments}, timeout=timeout  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        parts: list[str] = []  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
        for item in result.get("content") or []:  # 循环遍历：依次取出序列里的每个元素
            kind = item.get("type")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if kind == "text":  # 条件判断：条件成立才执行下面缩进的代码
                parts.append(item.get("text") or "")  # 往列表末尾追加一个元素
            elif kind == "image":  # 否则如果：前面条件都不成立时，再判断这个条件
                parts.append(f"[image: {item.get('mimeType', 'image')}]")  # 往列表末尾追加一个元素
            elif kind == "resource":  # 否则如果：前面条件都不成立时，再判断这个条件
                resource = item.get("resource") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
                parts.append(str(resource.get("text") or resource.get("uri") or "[resource]"))  # 往列表末尾追加一个元素
            else:  # 否则：上面条件都不成立时执行这里
                parts.append(json.dumps(item, ensure_ascii=False)[:2000])  # 把 Python 对象序列化成 JSON 字符串
        text = "\n".join(parts) or "(no content)"  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        return ToolResult(text, is_error=bool(result.get("isError")))  # 返回结果并结束当前函数；没有值就返回 None

    async def close(self) -> None:  # 定义异步函数 close：调用时要 await，不会卡住整个程序
        for task in (self._reader_task, self._stderr_task):  # 循环遍历：依次取出序列里的每个元素
            if task and not task.done():  # 条件判断：条件成立才执行下面缩进的代码
                task.cancel()  # 执行一行 Python 代码
        if self.process and self.process.returncode is None:  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                self.process.terminate()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                await asyncio.wait_for(self.process.wait(), timeout=5)  # 等待异步操作完成，期间让出执行权给别的任务
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                    self.process.kill()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                    pass  # 空语句：什么都不做，仅用于占位保证语法完整


class MCPTool(Tool):  # 定义类 MCPTool，继承 Tool
    """A remote MCP tool exposed through the normal Tool interface."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, client: MCPClient, definition: dict[str, Any]) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.client = client  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.remote_name = definition.get("name") or "tool"  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.name = f"mcp__{client.name}__{self.remote_name}".replace("-", "_")[:64]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        self.description = (  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            f"[MCP:{client.name}] "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            + (definition.get("description") or self.remote_name)  # 安全读取字典的值：键不存在时返回默认值而不报错
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        schema = definition.get("inputSchema") or {"type": "object", "properties": {}}  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.input_schema = schema if isinstance(schema, dict) else {"type": "object"}  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        annotations = definition.get("annotations") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.read_only = bool(annotations.get("readOnlyHint"))  # 安全读取字典的值：键不存在时返回默认值而不报错

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        if not data:  # 条件判断：条件成立才执行下面缩进的代码
            return self.remote_name  # 返回结果并结束当前函数；没有值就返回 None
        preview = json.dumps(data, ensure_ascii=False)  # 把 Python 对象序列化成 JSON 字符串
        return preview[:90] + ("..." if len(preview) > 90 else "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            return await self.client.call_tool(self.remote_name, data)  # 返回结果并结束当前函数；没有值就返回 None
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"MCP tool call failed: {exc}")  # 返回结果并结束当前函数；没有值就返回 None


class MCPManager:  # 定义类 MCPManager
    def __init__(self, servers: dict[str, Any], cwd: Path) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self.servers = servers or {}  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.cwd = cwd  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.clients: dict[str, MCPClient] = {}  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.errors: dict[str, str] = {}  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    async def connect_all(self, notify=None) -> list[MCPTool]:  # 定义异步函数 connect_all：调用时要 await，不会卡住整个程序
        tools: list[MCPTool] = []  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
        for name, config in self.servers.items():  # 循环遍历：依次取出序列里的每个元素
            if not isinstance(config, dict) or not config.get("command"):  # 条件判断：条件成立才执行下面缩进的代码
                self.errors[name] = "missing command (only stdio servers are supported)"  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            client = MCPClient(name, config, self.cwd)  # 给变量 client 赋值；冒号后面是类型提示，不强制检查
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                await client.start()  # 等待异步操作完成，期间让出执行权给别的任务
                self.clients[name] = client  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                for definition in client.tools:  # 循环遍历：依次取出序列里的每个元素
                    tools.append(MCPTool(client, definition))  # 往列表末尾追加一个元素
                if notify:  # 条件判断：条件成立才执行下面缩进的代码
                    notify(f"MCP server '{name}' connected ({len(client.tools)} tools)", "info")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                self.errors[name] = str(exc)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                if notify:  # 条件判断：条件成立才执行下面缩进的代码
                    notify(f"MCP server '{name}': {exc}", "error")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return tools  # 返回结果并结束当前函数；没有值就返回 None

    async def close(self) -> None:  # 定义异步函数 close：调用时要 await，不会卡住整个程序
        for client in self.clients.values():  # 循环遍历：依次取出序列里的每个元素
            await client.close()  # 等待异步操作完成，期间让出执行权给别的任务
        self.clients.clear()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
