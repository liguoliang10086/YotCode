"""终端缩放后的布局：输入框和状态栏不能重叠、不能跑出屏幕。"""  # 执行一行 Python 代码
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）


def _app(tmp_path: Path) -> YotCodeApp:  # 定义函数 _app：self 相当于 Java 的 this，必须写在第一个参数
    return YotCodeApp(Config(cwd=tmp_path, mock=True))  # 返回结果并结束当前函数；没有值就返回 None


async def test_resize_keeps_layout_consistent(tmp_path):  # 定义异步函数 test_resize_keeps_layout_consistent：调用时要 await，不会卡住整个程序
    """反复改窗口大小，底部布局都要保持整齐。

    以前的问题是 app._size、screen 高度、终端缓冲区三者各说各话，
    拖一下窗口，底部就会叠行。
    """
    app = _app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(100, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务
        for width, height in ((100, 30), (60, 20), (120, 40), (80, 24), (100, 30)):  # 循环遍历：依次取出序列里的每个元素
            await pilot.resize_terminal(width, height)  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务

            screen = app.screen  # 给变量 screen 赋值；冒号后面是类型提示，不强制检查
            row = app.query_one("#prompt-row").region  # 给变量 row 赋值；冒号后面是类型提示，不强制检查
            status = app.query_one("#status").region  # 给变量 status 赋值；冒号后面是类型提示，不强制检查
            row_bottom = row.y + row.height  # 给变量 row_bottom 赋值；冒号后面是类型提示，不强制检查
            status_bottom = status.y + status.height  # 给变量 status_bottom 赋值；冒号后面是类型提示，不强制检查

            assert row_bottom <= status.y, (  # 执行一行 Python 代码
                f"{width}x{height}: 输入框压到了状态栏 "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                f"(prompt-row.bottom={row_bottom}, status.top={status.y})"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            assert status_bottom <= screen.size.height, (  # 执行一行 Python 代码
                f"{width}x{height}: 状态栏超出屏幕 "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                f"(status.bottom={status_bottom}, screen={screen.size.height})"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


async def test_input_height_follows_width(tmp_path):  # 定义异步函数 test_input_height_follows_width：调用时要 await，不会卡住整个程序
    """窗口变窄后，长文本的输入框要变高（否则内容会被裁掉）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        area = app.query_one("#prompt")  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.text = "x" * 200  # 执行一行 Python 代码
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务
        tall = area.size.height  # 给变量 tall 赋值；冒号后面是类型提示，不强制检查

        await pilot.resize_terminal(40, 30)  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务
        assert area.size.height > tall, "变窄后输入框应该变高"  # 执行一行 Python 代码
