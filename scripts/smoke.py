import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.agent import Agent, AgentCallbacks  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.providers import create_provider  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools import ToolContext, create_tools  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.utils import configure_stdio  # 从指定模块导入名称（相对导入时点号表示当前包）

configure_stdio()  # 执行一行 Python 代码
ROOT = Path(__file__).resolve().parent  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
SANDBOX = ROOT / "sandbox"  # 给变量 SANDBOX 赋值；冒号后面是类型提示，不强制检查


class CB(AgentCallbacks):  # 定义类 CB，继承 AgentCallbacks
    def on_text(self, text):  # 定义函数 on_text：self 相当于 Java 的 this，必须写在第一个参数
        print(text, end="", flush=True)  # 打印内容到标准输出（屏幕）

    def on_thinking(self, text):  # 定义函数 on_thinking：self 相当于 Java 的 this，必须写在第一个参数
        pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def on_tool_start(self, block):  # 定义函数 on_tool_start：self 相当于 Java 的 this，必须写在第一个参数
        print(f"\n[tool_start] {block.name} {block.input}")  # 打印内容到标准输出（屏幕）

    def on_tool_result(self, block, result, duration):  # 定义函数 on_tool_result：self 相当于 Java 的 this，必须写在第一个参数
        print(f"[tool_result] {block.name} err={result.is_error} {duration:.2f}s -> {result.text[:200]!r}")  # 打印内容到标准输出（屏幕）

    def on_notice(self, message, level="info"):  # 定义函数 on_notice：self 相当于 Java 的 this，必须写在第一个参数
        print(f"\n[notice:{level}] {message}")  # 打印内容到标准输出（屏幕）

    def on_todos(self, todos):  # 定义函数 on_todos：self 相当于 Java 的 this，必须写在第一个参数
        print(f"\n[todos] {todos}")  # 打印内容到标准输出（屏幕）

    def on_usage(self, usage, cost, total_usage, total_cost):  # 定义函数 on_usage：self 相当于 Java 的 this，必须写在第一个参数
        print(f"\n[usage] in={usage.input_tokens} out={usage.output_tokens} cost=${cost:.4f} total=${total_cost:.4f}")  # 打印内容到标准输出（屏幕）


async def main():  # 定义异步函数 main：调用时要 await，不会卡住整个程序
    shutil.rmtree(SANDBOX, ignore_errors=True)  # 执行一行 Python 代码
    SANDBOX.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
    (SANDBOX / "hello.py").write_text("def greet(name):\n    return f'hi {name}'\n", encoding="utf-8")  # 把文本写入文件
    (SANDBOX / "README.md").write_text("# Demo project\n\nSome docs.\n", encoding="utf-8")  # 把文本写入文件

    cfg = build_config(SANDBOX, mock=True)  # 给变量 cfg 赋值；冒号后面是类型提示，不强制检查
    tools = {t.name: t for t in create_tools()}  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
    ctx = ToolContext(cwd=SANDBOX, config=cfg, cancel=asyncio.Event(), session_id="test")  # 给变量 ctx 赋值；冒号后面是类型提示，不强制检查

    print("== Write ==")  # 打印内容到标准输出（屏幕）
    r = await tools["Write"].run({"file_path": "src/app.py", "content": "print('hello')\n"}, ctx)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
    print(r.is_error, r.text)  # 打印内容到标准输出（屏幕）

    print("== Read ==")  # 打印内容到标准输出（屏幕）
    r = await tools["Read"].run({"file_path": "src/app.py"}, ctx)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
    print(r.is_error, repr(r.text))  # 打印内容到标准输出（屏幕）

    print("== Edit ==")  # 打印内容到标准输出（屏幕）
    r = await tools["Edit"].run({"file_path": "src/app.py", "old_string": "hello", "new_string": "world"}, ctx)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
    print(r.is_error, r.text[:200])  # 打印内容到标准输出（屏幕）

    print("== MultiEdit ==")  # 打印内容到标准输出（屏幕）
    r = await tools["MultiEdit"].run({"file_path": "src/app.py", "edits": [  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
        {"old_string": "world", "new_string": "there"},  # 执行一行 Python 代码
        {"old_string": "print", "new_string": "console.log"},  # 执行一行 Python 代码
    ]}, ctx)  # 执行一行 Python 代码
    print(r.is_error, r.text[:200], "| file:", (SANDBOX / "src/app.py").read_text())  # 打印内容到标准输出（屏幕）

    print("== Glob ==")  # 打印内容到标准输出（屏幕）
    r = await tools["Glob"].run({"pattern": "**/*.py"}, ctx)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
    print(r.is_error, repr(r.text))  # 打印内容到标准输出（屏幕）

    print("== Grep ==")  # 打印内容到标准输出（屏幕）
    r = await tools["Grep"].run({"pattern": "def ", "output_mode": "content"}, ctx)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
    print(r.is_error, repr(r.text))  # 打印内容到标准输出（屏幕）

    print("== LS ==")  # 打印内容到标准输出（屏幕）
    r = await tools["LS"].run({"path": "."}, ctx)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
    print(r.is_error, r.text[:300])  # 打印内容到标准输出（屏幕）

    print("== Bash ==")  # 打印内容到标准输出（屏幕）
    r = await tools["Bash"].run({"command": "echo hello-from-bash && python --version"}, ctx)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
    print(r.is_error, repr(r.text), r.meta)  # 打印内容到标准输出（屏幕）

    print("== Todo ==")  # 打印内容到标准输出（屏幕）
    r = await tools["TodoWrite"].run({"todos": [  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
        {"content": "a", "status": "completed", "activeForm": "doing a"},  # 执行一行 Python 代码
        {"content": "b", "status": "in_progress", "activeForm": "doing b"},  # 执行一行 Python 代码
    ]}, ctx)  # 执行一行 Python 代码
    print(r.is_error, r.text[:80])  # 打印内容到标准输出（屏幕）

    print("\n== Agent (mock) ==")  # 打印内容到标准输出（屏幕）
    provider = create_provider(cfg)  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
    agent = Agent(cfg, provider, list(tools.values()), callbacks=CB())  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    text = await agent.run("请列出当前目录的文件")  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
    print("\n\nFINAL:", text)  # 打印内容到标准输出（屏幕）
    await agent.close()  # 等待异步操作完成，期间让出执行权给别的任务


asyncio.run(main())  # 执行一行 Python 代码
