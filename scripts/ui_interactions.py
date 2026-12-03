"""Interaction tests for the TUI (keybindings, completions, commands, resume)."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import tempfile  # 导入 tempfile 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径

from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.session import Session  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.modals import CommandPaletteScreen, HelpScreen, ModelPickerScreen  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.widgets import InfoPanel, NoticePanel, UserMessage  # 从指定模块导入名称（相对导入时点号表示当前包）

FAILS: list[str] = []  # 给变量 FAILS 赋值；冒号后面是类型提示，不强制检查


def check(label: str, condition: bool, extra: str = "") -> None:  # 定义函数 check：self 相当于 Java 的 this，必须写在第一个参数
    print(("  ok  " if condition else "  FAIL") + f"  {label}" + (f"  ({extra})" if extra else ""))  # 打印内容到标准输出（屏幕）
    if not condition:  # 条件判断：条件成立才执行下面缩进的代码
        FAILS.append(label)  # 往列表末尾追加一个元素


async def idle(app: YotCodeApp, pilot, timeout: float = 30.0) -> None:  # 定义异步函数 idle：调用时要 await，不会卡住整个程序
    await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务
    deadline = asyncio.get_event_loop().time() + timeout  # 给变量 deadline 赋值；冒号后面是类型提示，不强制检查
    while app.busy and asyncio.get_event_loop().time() < deadline:  # 循环：只要条件成立就反复执行
        await pilot.pause(0.05)  # 等待异步操作完成，期间让出执行权给别的任务
    for _ in range(40):  # 循环遍历：依次取出序列里的每个元素
        await pilot.pause(0.05)  # 等待异步操作完成，期间让出执行权给别的任务
        if not app.busy:  # 条件判断：条件成立才执行下面缩进的代码
            break  # 跳出当前循环，不再继续


async def main() -> int:  # 定义异步函数 main：调用时要 await，不会卡住整个程序
    with tempfile.TemporaryDirectory() as tmp:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        root = Path(tmp)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        (root / "hello.py").write_text("print('hi')\n", encoding="utf-8")  # 把文本写入文件
        config = build_config(root, mock=True)  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        app = YotCodeApp(config)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
        async with app.run_test(size=(120, 40)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务

            # --- permission mode cycle -----------------------------------
            await pilot.press("shift+tab")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
            check("shift+tab -> acceptEdits", config.permission_mode == "acceptEdits",  # 执行一行 Python 代码
                  config.permission_mode)  # 执行一行 Python 代码
            await pilot.press("shift+tab")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
            check("shift+tab -> plan", config.permission_mode == "plan",  # 执行一行 Python 代码
                  config.permission_mode)  # 执行一行 Python 代码
            await pilot.press("shift+tab")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
            check("shift+tab -> default", config.permission_mode == "default",  # 执行一行 Python 代码
                  config.permission_mode)  # 执行一行 Python 代码

            # --- slash completion ---------------------------------------
            area = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
            area.prompt.focus()  # 执行一行 Python 代码
            area.prompt.load_text("/he")  # 执行一行 Python 代码
            area.prompt.move_cursor((0, 3))  # 执行一行 Python 代码
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            check("completion list visible", area.completions.display,  # 执行一行 Python 代码
                  str(area.completions.option_count))  # 执行一行 Python 代码
            await pilot.press("tab")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            check("tab completes /help", area.prompt.text.strip() == "/help",  # 执行一行 Python 代码
                  repr(area.prompt.text))  # 执行一行 Python 代码
            area.prompt.load_text("")  # 执行一行 Python 代码
            await pilot.pause(0.1)  # 等待异步操作完成，期间让出执行权给别的任务

            # --- file completion ----------------------------------------
            area.prompt.load_text("@hel")  # 执行一行 Python 代码
            area.prompt.move_cursor((0, 4))  # 执行一行 Python 代码
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            check("file completion visible", area.completions.display)  # 执行一行 Python 代码
            await pilot.press("tab")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            check("tab completes @hello.py", area.prompt.text.strip() == "@hello.py",  # 执行一行 Python 代码
                  repr(area.prompt.text))  # 执行一行 Python 代码
            area.prompt.load_text("")  # 执行一行 Python 代码
            await pilot.pause(0.1)  # 等待异步操作完成，期间让出执行权给别的任务

            # --- command palette ----------------------------------------
            await pilot.press("ctrl+p")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            check("palette opens", isinstance(app.screen, CommandPaletteScreen))  # 执行一行 Python 代码
            await pilot.press("c", "o", "s", "t")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.press("enter")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            check("palette prefills prompt", app.prompt_area().prompt.text.strip() == "/cost",  # 执行一行 Python 代码
                  repr(app.prompt_area().prompt.text))  # 执行一行 Python 代码

            # --- run /cost ----------------------------------------------
            before = len(app.query(InfoPanel))  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
            app.handle_submit("/cost")  # 执行一行 Python 代码
            await pilot.pause(0.5)  # 等待异步操作完成，期间让出执行权给别的任务
            check("/cost renders info panel", len(app.query(InfoPanel)) > before)  # 执行一行 Python 代码
            app.prompt_area().prompt.load_text("")  # 执行一行 Python 代码
            await pilot.pause(0.1)  # 等待异步操作完成，期间让出执行权给别的任务

            # --- shell shortcut -----------------------------------------
            before = len(app.query(InfoPanel))  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
            app.handle_submit("!echo hi")  # 执行一行 Python 代码
            await pilot.pause(0.6)  # 等待异步操作完成，期间让出执行权给别的任务
            check("!cmd renders shell output", len(app.query(InfoPanel)) > before)  # 执行一行 Python 代码

            # --- memory shortcut ----------------------------------------
            app.handle_submit("#remember the milk")  # 执行一行 Python 代码
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            check("memory file updated", (root / "CLAUDE.md").is_file())  # 执行一行 Python 代码
            if (root / "CLAUDE.md").is_file():  # 条件判断：条件成立才执行下面缩进的代码
                check("memory content", "remember the milk" in  # 执行一行 Python 代码
                      (root / "CLAUDE.md").read_text(encoding="utf-8"))  # 从文件读取文本

            # --- queue while busy ---------------------------------------
            app.handle_submit("hello there")  # 执行一行 Python 代码
            await pilot.pause(0.02)  # 等待异步操作完成，期间让出执行权给别的任务
            app.handle_submit("queue this one")  # 执行一行 Python 代码
            await pilot.pause(0.1)  # 等待异步操作完成，期间让出执行权给别的任务
            check("second prompt queued", len(app.queue) == 1, str(app.queue))  # 执行一行 Python 代码
            await idle(app, pilot, 40)  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            check("queue drained", not app.queue, str(app.queue))  # 执行一行 Python 代码
            check("both prompts have user bubbles",  # 执行一行 Python 代码
                  len(app.query(UserMessage)) >= 3, str(len(app.query(UserMessage))))  # 执行一行 Python 代码

            # --- interrupt ----------------------------------------------
            app.handle_submit("tell me about this project")  # 执行一行 Python 代码
            await pilot.pause(0.05)  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.press("escape")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            await idle(app, pilot, 10)  # 等待异步操作完成，期间让出执行权给别的任务
            check("escape interrupts", not app.busy)  # 执行一行 Python 代码

            # --- help modal ---------------------------------------------
            await pilot.press("f1")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            check("f1 opens help", isinstance(app.screen, HelpScreen))  # 执行一行 Python 代码
            await pilot.press("escape")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            check("escape closes help", not isinstance(app.screen, HelpScreen))  # 执行一行 Python 代码

            # --- model picker -------------------------------------------
            app.handle_submit("/model")  # 执行一行 Python 代码
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            check("model picker opens", isinstance(app.screen, ModelPickerScreen))  # 执行一行 Python 代码
            await pilot.press("enter")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.6)  # 等待异步操作完成，期间让出执行权给别的任务
            check("model switched", config.model != "mock-claude", config.model)  # 执行一行 Python 代码

            # --- export -------------------------------------------------
            app.handle_submit("/export")  # 执行一行 Python 代码
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            exports = list(root.glob("yotcode-session-*.md"))  # 给变量 exports 赋值；冒号后面是类型提示，不强制检查
            check("/export writes markdown", bool(exports), str(exports))  # 执行一行 Python 代码

            # --- resume the saved session -------------------------------
            session_id = app.session.meta.id  # 给变量 session_id 赋值；冒号后面是类型提示，不强制检查
            loaded = Session.load(config.session_dir, session_id)  # 给变量 loaded 赋值；冒号后面是类型提示，不强制检查
            check("session reload has messages",  # 执行一行 Python 代码
                  loaded is not None and len(loaded.messages) > 0,  # 执行一行 Python 代码
                  str(len(loaded.messages)) if loaded else "none")  # 执行一行 Python 代码
            replay_app = YotCodeApp(config, session=loaded)  # 给变量 replay_app 赋值；冒号后面是类型提示，不强制检查
            async with replay_app.run_test(size=(120, 40)) as pilot2:  # 异步上下文管理器：离开时自动释放异步资源
                await pilot2.pause(0.8)  # 等待异步操作完成，期间让出执行权给别的任务
                check("resume renders assistant bubbles",  # 执行一行 Python 代码
                      len(replay_app.query("AssistantMessage")) >= 2,  # 执行一行 Python 代码
                      str(len(replay_app.query("AssistantMessage"))))  # 执行一行 Python 代码
                check("resume renders user bubbles",  # 执行一行 Python 代码
                      len(replay_app.query(UserMessage)) >= 2,  # 执行一行 Python 代码
                      str(len(replay_app.query(UserMessage))))  # 执行一行 Python 代码

            # --- new session / clear ------------------------------------
            app.handle_submit("/clear")  # 执行一行 Python 代码
            await pilot.pause(0.5)  # 等待异步操作完成，期间让出执行权给别的任务
            check("/clear empties messages", len(app.agent.messages) == 0,  # 执行一行 Python 代码
                  str(len(app.agent.messages)))  # 执行一行 Python 代码

            # chart of the final screen
            print("session:", session_id)  # 打印内容到标准输出（屏幕）
            Path("scripts/chat-shot.svg").write_text(app.export_screenshot(), encoding="utf-8")  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径

    print("\nFAILURES:", FAILS if FAILS else "none")  # 打印内容到标准输出（屏幕）
    return 0 if not FAILS else 1  # 返回结果并结束当前函数；没有值就返回 None


if __name__ == "__main__":  # 条件判断：条件成立才执行下面缩进的代码
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        raise SystemExit(asyncio.run(main()))  # 主动抛出异常，交给上层 except 处理
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        import traceback  # 导入 traceback 模块，之后可以用 模块名.功能 调用

        traceback.print_exc()  # 执行一行 Python 代码
        raise SystemExit(1)  # 主动抛出异常，交给上层 except 处理
