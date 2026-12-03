"""Render modal screenshots for visual review."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import tempfile  # 导入 tempfile 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径

from yotcode.agent import PermissionRequest  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.commands import help_markdown  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.shell_tools import BashTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.modals import HelpScreen, ModelPickerScreen, PermissionScreen  # 从指定模块导入名称（相对导入时点号表示当前包）

ROOT = Path(__file__).resolve().parents[1]  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径


async def shot(app: YotCodeApp, pilot, name: str) -> None:  # 定义异步函数 shot：调用时要 await，不会卡住整个程序
    await pilot.pause(0.5)  # 等待异步操作完成，期间让出执行权给别的任务
    (ROOT / "scripts" / f"{name}.svg").write_text(  # 把文本写入文件
        app.export_screenshot(), encoding="utf-8"  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    print("wrote", name)  # 打印内容到标准输出（屏幕）


async def main() -> int:  # 定义异步函数 main：调用时要 await，不会卡住整个程序
    with tempfile.TemporaryDirectory() as tmp:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        root = Path(tmp)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        config = build_config(root, mock=True)  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        app = YotCodeApp(config)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
        async with app.run_test(size=(120, 40)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务
            app.push_screen(ModelPickerScreen(config.model, mock=True))  # 执行一行 Python 代码
            await shot(app, pilot, "modal-model")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.press("escape")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务

            request = PermissionRequest(  # 给变量 request 赋值；冒号后面是类型提示，不强制检查
                tool=BashTool(),  # 给变量 tool 赋值；冒号后面是类型提示，不强制检查
                data={"command": "python -m pytest -q", "description": "Run tests"},  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
                summary="python -m pytest -q",  # 给变量 summary 赋值；冒号后面是类型提示，不强制检查
                suggestion="Bash(python -m pytest:*)",  # 给变量 suggestion 赋值；冒号后面是类型提示，不强制检查
                preview=None,  # 给变量 preview 赋值；冒号后面是类型提示，不强制检查
                kind="tool",  # 给变量 kind 赋值；冒号后面是类型提示，不强制检查
                warning="",  # 给变量 warning 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            app.push_screen(PermissionScreen(request))  # 执行一行 Python 代码
            await shot(app, pilot, "modal-permission")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.press("escape")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务

            app.push_screen(HelpScreen(help_markdown(config, {})))  # 执行一行 Python 代码
            await shot(app, pilot, "modal-help")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.press("escape")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
    return 0  # 返回结果并结束当前函数；没有值就返回 None


if __name__ == "__main__":  # 条件判断：条件成立才执行下面缩进的代码
    raise SystemExit(asyncio.run(main()))  # 主动抛出异常，交给上层 except 处理
