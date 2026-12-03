"""Headless UI smoke test: run the app with the mock provider."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import tempfile  # 导入 tempfile 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径

from yotcode.agent import PermissionRequest  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.permissions import PermissionDecision  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.shell_tools import BashTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）


async def wait_idle(app: YotCodeApp, pilot, timeout: float = 20.0) -> None:  # 定义异步函数 wait_idle：调用时要 await，不会卡住整个程序
    deadline = asyncio.get_event_loop().time() + timeout  # 给变量 deadline 赋值；冒号后面是类型提示，不强制检查
    await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务
    while app.busy and asyncio.get_event_loop().time() < deadline:  # 循环：只要条件成立就反复执行
        await pilot.pause(0.05)  # 等待异步操作完成，期间让出执行权给别的任务
    await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务


async def main() -> int:  # 定义异步函数 main：调用时要 await，不会卡住整个程序
    with tempfile.TemporaryDirectory() as tmp:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        root = Path(tmp)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        (root / "hello.py").write_text("print('hi')\n", encoding="utf-8")  # 把文本写入文件
        (root / "sub").mkdir()  # 创建目录；parents=True 表示父目录也一并创建
        (root / "sub" / "mod.py").write_text("x = 1\n", encoding="utf-8")  # 把文本写入文件
        config = build_config(root, mock=True)  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        app = YotCodeApp(config)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
        async with app.run_test(size=(120, 40)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            print("mounted widgets:", len(app.query("*")))  # 打印内容到标准输出（屏幕）
            print("screen:", type(app.screen).__name__)  # 打印内容到标准输出（屏幕）
            # 1. plain prompt -> mock agent should call LS
            app.handle_submit("list the files please")  # 执行一行 Python 代码
            await wait_idle(app, pilot, 25)  # 等待异步操作完成，期间让出执行权给别的任务
            from yotcode.ui.widgets import ToolCard, AssistantMessage, UserMessage  # 从指定模块导入名称（相对导入时点号表示当前包）
            print("tool cards:", len(app.query(ToolCard)))  # 打印内容到标准输出（屏幕）
            print("assistant blocks:", len(app.query(AssistantMessage)))  # 打印内容到标准输出（屏幕）
            print("user blocks:", len(app.query(UserMessage)))  # 打印内容到标准输出（屏幕）
            print("busy:", app.busy)  # 打印内容到标准输出（屏幕）
            # 2. todo prompt
            app.handle_submit("add a todo for tests")  # 执行一行 Python 代码
            await wait_idle(app, pilot, 25)  # 等待异步操作完成，期间让出执行权给别的任务
            print("todos:", app.agent.todos)  # 打印内容到标准输出（屏幕）
            # 3. slash commands
            app.handle_submit("/cost")  # 执行一行 Python 代码
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            app.handle_submit("/status")  # 执行一行 Python 代码
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            app.handle_submit("/model")  # 执行一行 Python 代码
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            from yotcode.ui.modals import ModelPickerScreen  # 从指定模块导入名称（相对导入时点号表示当前包）
            print("model picker:", isinstance(app.screen, ModelPickerScreen))  # 打印内容到标准输出（屏幕）
            await pilot.press("escape")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            print("after escape:", type(app.screen).__name__)  # 打印内容到标准输出（屏幕）
            # 4. permission dialog
            request = PermissionRequest(  # 给变量 request 赋值；冒号后面是类型提示，不强制检查
                tool=BashTool(),  # 给变量 tool 赋值；冒号后面是类型提示，不强制检查
                data={"command": "echo hi"},  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
                summary="echo hi",  # 给变量 summary 赋值；冒号后面是类型提示，不强制检查
                suggestion="Bash(echo:*)",  # 给变量 suggestion 赋值；冒号后面是类型提示，不强制检查
                preview=None,  # 给变量 preview 赋值；冒号后面是类型提示，不强制检查
                kind="tool",  # 给变量 kind 赋值；冒号后面是类型提示，不强制检查
                warning="",  # 给变量 warning 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            result_box: list[PermissionDecision] = []  # 给变量 result_box 赋值；冒号后面是类型提示，不强制检查

            async def ask() -> None:  # 定义异步函数 ask：调用时要 await，不会卡住整个程序
                result_box.append(await app.ask_permission(request))  # 往列表末尾追加一个元素

            app.run_worker(ask(), group="test", exclusive=True)  # 执行一行 Python 代码
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            print("permission screen:", type(app.screen).__name__)  # 打印内容到标准输出（屏幕）
            await pilot.press("a")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            print("decision:", result_box[0] if result_box else None)  # 打印内容到标准输出（屏幕）
            # 5. help
            app.action_help()  # 执行一行 Python 代码
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            print("help screen:", type(app.screen).__name__)  # 打印内容到标准输出（屏幕）
            await pilot.press("escape")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            # save screenshot
            out = Path(__file__).resolve().parents[1] / "scripts" / "ui-shot.svg"  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                svg = app.export_screenshot()  # 给变量 svg 赋值；冒号后面是类型提示，不强制检查
                out.write_text(svg, encoding="utf-8")  # 把文本写入文件
                print("screenshot:", out)  # 打印内容到标准输出（屏幕）
            except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                print("screenshot failed:", exc)  # 打印内容到标准输出（屏幕）
        print("session:", app.session.meta.id, "messages:", len(app.session.messages))  # 打印内容到标准输出（屏幕）
        return 0  # 返回结果并结束当前函数；没有值就返回 None


if __name__ == "__main__":  # 条件判断：条件成立才执行下面缩进的代码
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        raise SystemExit(asyncio.run(main()))  # 主动抛出异常，交给上层 except 处理
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        import traceback  # 导入 traceback 模块，之后可以用 模块名.功能 调用

        traceback.print_exc()  # 执行一行 Python 代码
        raise SystemExit(1)  # 主动抛出异常，交给上层 except 处理
