"""TUI 附件交互回归测试。

重点覆盖 Textual 8.x 下的鼠标点击：Click 事件只有 widget 属性、没有 target，
PromptArea.on_click 若访问 event.target 会在输入区任何点击时崩溃退出。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from unittest.mock import patch  # 从指定模块导入名称（相对导入时点号表示当前包）

import pytest  # 导入 pytest 模块，之后可以用 模块名.功能 调用
from textual import events  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import ImageBlock, TextBlock  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.widgets import PromptArea, PromptTextArea  # 从指定模块导入名称（相对导入时点号表示当前包）


def _make_app(tmp_path: Path) -> YotCodeApp:  # 定义函数 _make_app：self 相当于 Java 的 this，必须写在第一个参数
    return YotCodeApp(build_config(tmp_path, mock=True))  # 返回结果并结束当前函数；没有值就返回 None


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_chip_renders_icon_filename_and_has_height(tmp_path):  # 定义异步函数 test_chip_renders_icon_filename_and_has_height：调用时要 await，不会卡住整个程序
    """附件筹码必须显示图标+文件名且高度>0，否则旧 conhost 下只剩纯色块看不懂。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        area: PromptArea = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.add_attachments([ImageBlock("image/png", "AAAA", filename="shot.png")])  # 执行一行 Python 代码
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        chip = list(app.query(".attachment-chip"))[0]  # 给变量 chip 赋值；冒号后面是类型提示，不强制检查
        rendered = chip.render().plain  # 给变量 rendered 赋值；冒号后面是类型提示，不强制检查
        assert "IMG" in rendered  # 执行一行 Python 代码
        assert "shot.png" in rendered  # 执行一行 Python 代码
        assert "x" in rendered  # 执行一行 Python 代码
        assert chip.size.height > 0, "筹码高度不能为 0，否则文字不显示只剩色块"  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_clipboard_image_gets_default_filename(tmp_path):  # 定义异步函数 test_clipboard_image_gets_default_filename：调用时要 await，不会卡住整个程序
    """剪贴板截图应带默认文件名，筹码才能显示可读名称而非空白。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    from PIL import Image  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.attachments import clipboard_image_block  # 从指定模块导入名称（相对导入时点号表示当前包）
    with patch(  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        "PIL.ImageGrab.grabclipboard",  # 执行一行 Python 代码
        return_value=Image.new("RGB", (2, 2)),  # 返回结果并结束当前函数；没有值就返回 None
    ):  # 执行一行 Python 代码
        block = clipboard_image_block()  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
    assert block is not None  # 执行一行 Python 代码
    assert getattr(block, "filename", None)  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_clicking_attachment_chip_removes_it_without_crash(tmp_path):  # 定义异步函数 test_clicking_attachment_chip_removes_it_without_crash：调用时要 await，不会卡住整个程序
    """真实鼠标点击附件筹码：不能崩溃，并正确移除该附件。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        area: PromptArea = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.add_attachments([ImageBlock("image/png", "AAAA", filename="shot.png")])  # 执行一行 Python 代码
        await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
        assert len(list(app.query(".attachment-chip"))) == 1  # 执行一行 Python 代码

        # 真实点击（不是构造 FakeEvent）：会走到 PromptArea.on_click。
        await pilot.click(".attachment-chip")  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
        assert area.attachments == []  # 执行一行 Python 代码
        assert len(list(app.query(".attachment-chip"))) == 0  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_clicking_plain_input_area_does_not_crash(tmp_path):  # 定义异步函数 test_clicking_plain_input_area_does_not_crash：调用时要 await，不会卡住整个程序
    """空附件时点击输入区任意位置也不能因 event.target 崩溃。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        # 输入区内的多次点击；修复前这里会抛 AttributeError: Click has no attribute target
        for x in range(30, 90, 10):  # 循环遍历：依次取出序列里的每个元素
            await pilot.click(None, offset=(x, 27))  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause(0.1)  # 等待异步操作完成，期间让出执行权给别的任务


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_multiple_chips_remove_correct_index(tmp_path):  # 定义异步函数 test_multiple_chips_remove_correct_index：调用时要 await，不会卡住整个程序
    """多个附件时，点击第二个筹码应只移除第二个。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        area: PromptArea = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.add_attachments([  # 执行一行 Python 代码
            ImageBlock("image/png", "AAAA", filename="first.png"),  # 执行一行 Python 代码
            TextBlock('<file path="a.py">\nprint(1)\n</file>'),  # 执行一行 Python 代码
        ])  # 执行一行 Python 代码
        await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
        chips = list(app.query(".attachment-chip"))  # 给变量 chips 赋值；冒号后面是类型提示，不强制检查
        assert len(chips) == 2  # 执行一行 Python 代码

        # 点击第二个筹码（文本文件附件）
        await pilot.click(chips[1])  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
        assert len(area.attachments) == 1  # 执行一行 Python 代码
        assert isinstance(area.attachments[0], ImageBlock)  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_ctrl_v_key_reads_clipboard_image(tmp_path):  # 定义异步函数 test_ctrl_v_key_reads_clipboard_image：调用时要 await，不会卡住整个程序
    """终端里 Ctrl+V 截图只发 Key 事件（无 Paste 事件），应主动读剪贴板图片为附件。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    fake = ImageBlock("image/png", "BBBB")  # 给变量 fake 赋值；冒号后面是类型提示，不强制检查
    with patch("yotcode.attachments.clipboard_image_block", return_value=fake):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            area: PromptArea = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
            # 真实按键：终端里 Ctrl+V 的剪贴板图片不会转成 Paste 事件
            await pilot.press("ctrl+v")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            assert len(area.attachments) == 1  # 执行一行 Python 代码
            assert isinstance(area.attachments[0], ImageBlock)  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_ctrl_v_without_image_falls_through(tmp_path):  # 定义异步函数 test_ctrl_v_without_image_falls_through：调用时要 await，不会卡住整个程序
    """Ctrl+V 但剪贴板没有图片时不应拦截，交给默认粘贴流程。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    with patch("yotcode.attachments.clipboard_image_block", return_value=None):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            area: PromptArea = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
            await pilot.press("ctrl+v")  # 等待异步操作完成，期间让出执行权给别的任务
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            assert area.attachments == []  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_plain_text_paste_does_not_read_clipboard(tmp_path):  # 定义异步函数 test_plain_text_paste_does_not_read_clipboard：调用时要 await，不会卡住整个程序
    """粘贴普通文本时应保持默认行为，不误读剪贴板里的残留图片。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    with patch(  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        "yotcode.attachments.clipboard_image_block",  # 执行一行 Python 代码
        side_effect=AssertionError("不应读取剪贴板"),  # 给变量 side_effect 赋值；冒号后面是类型提示，不强制检查
    ):  # 执行一行 Python 代码
        async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            area: PromptArea = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
            prompt: PromptTextArea = area.prompt  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
            prompt.post_message(events.Paste("hello world"))  # 执行一行 Python 代码
            await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
            assert area.attachments == []  # 执行一行 Python 代码
            assert "hello world" in prompt.text  # 执行一行 Python 代码
