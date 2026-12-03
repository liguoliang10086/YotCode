from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import tempfile  # 导入 tempfile 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径

from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）


async def main() -> None:  # 定义异步函数 main：调用时要 await，不会卡住整个程序
    with tempfile.TemporaryDirectory() as tmp:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        root = Path(tmp)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        (root / "a.py").write_text("print(1)\n", encoding="utf-8")  # 把文本写入文件
        app = YotCodeApp(build_config(root, mock=True))  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
        async with app.run_test(size=(120, 40)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            app.handle_submit("list files")  # 执行一行 Python 代码
            for i in range(40):  # 循环遍历：依次取出序列里的每个元素
                await pilot.pause(0.1)  # 等待异步操作完成，期间让出执行权给别的任务
                if not app.busy:  # 条件判断：条件成立才执行下面缩进的代码
                    break  # 跳出当前循环，不再继续
            await pilot.pause(1.0)  # 等待异步操作完成，期间让出执行权给别的任务
            print("busy", app.busy)  # 打印内容到标准输出（屏幕）
            children = list(app.transcript().children)  # 给变量 children 赋值；冒号后面是类型提示，不强制检查
            print("children:", [type(w).__name__ for w in children])  # 打印内容到标准输出（屏幕）
            for w in children:  # 循环遍历：依次取出序列里的每个元素
                print(type(w).__name__, "display", w.display, "size", w.size, "region", w.region)  # 打印内容到标准输出（屏幕）
            print("messages:", [(m.role, [type(b).__name__ for b in m.content]) for m in app.agent.messages])  # 打印内容到标准输出（屏幕）
            print("assistant widget count:", len(app.query("AssistantMessage")))  # 打印内容到标准输出（屏幕）
            svg = app.export_screenshot()  # 给变量 svg 赋值；冒号后面是类型提示，不强制检查
            Path("scripts/debug-shot.svg").write_text(svg, encoding="utf-8")  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径


asyncio.run(main())  # 执行一行 Python 代码
