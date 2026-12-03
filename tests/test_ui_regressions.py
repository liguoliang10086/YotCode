"""回归测试：状态栏多行、输入框焦点错位、鼠标导致的重复提交。

这些测试在无头 Textual 驱动下运行，验证应用层的行为不变量：
- 状态栏始终是唯一一个 Static，内容永远是一行；
- 切换权限模式只更新一次状态栏，不产生重复控件；
- 输入框在挂载/切换模式/鼠标点击后始终保持焦点；
- 鼠标在底部移动/点击不会重新提交消息。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

import pytest  # 导入 pytest 模块，之后可以用 模块名.功能 调用

from textual.widgets import Static  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.widgets import PromptArea, PromptTextArea, StatusBar  # 从指定模块导入名称（相对导入时点号表示当前包）


def _make_app(tmp_path: Path) -> YotCodeApp:  # 定义函数 _make_app：self 相当于 Java 的 this，必须写在第一个参数
    return YotCodeApp(build_config(tmp_path, mock=True))  # 返回结果并结束当前函数；没有值就返回 None


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_single_status_bar_and_single_line_after_mode_switches(tmp_path):  # 定义异步函数 test_single_status_bar_and_single_line_after_mode_switches：调用时要 await，不会卡住整个程序
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        assert len(app.query(StatusBar)) == 1  # 执行一行 Python 代码
        for _ in range(8):  # 循环遍历：依次取出序列里的每个元素
            app.action_cycle_mode()  # 执行一行 Python 代码
            await pilot.pause(0.08)  # 等待异步操作完成，期间让出执行权给别的任务
        bars = app.query(StatusBar)  # 给变量 bars 赋值；冒号后面是类型提示，不强制检查
        assert len(bars) == 1  # 执行一行 Python 代码
        line = bars.first().render().plain  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
        assert "\n" not in line  # 执行一行 Python 代码
        assert line.strip()  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_focus_stays_in_prompt_after_mode_switches_and_clicks(tmp_path):  # 定义异步函数 test_focus_stays_in_prompt_after_mode_switches_and_clicks：调用时要 await，不会卡住整个程序
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        assert isinstance(app.focused, PromptTextArea)  # 执行一行 Python 代码
        for _ in range(5):  # 循环遍历：依次取出序列里的每个元素
            app.action_cycle_mode()  # 执行一行 Python 代码
            await pilot.pause(0.08)  # 等待异步操作完成，期间让出执行权给别的任务
        assert isinstance(app.focused, PromptTextArea)  # 执行一行 Python 代码
        await pilot.click(None, offset=(2, 2))  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause(0.15)  # 等待异步操作完成，期间让出执行权给别的任务
        assert isinstance(app.focused, PromptTextArea)  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_mouse_events_do_not_resubmit_messages(tmp_path):  # 定义异步函数 test_mouse_events_do_not_resubmit_messages：调用时要 await，不会卡住整个程序
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        prompt = app.prompt_area().prompt  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
        prompt.load_text("say hi")  # 执行一行 Python 代码
        app.prompt_area()._update_height()  # 执行一行 Python 代码
        for x in range(1, 20):  # 循环遍历：依次取出序列里的每个元素
            await pilot.hover(None, offset=(x, 28))  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        assert len(app.query(".user-message")) == 0  # 执行一行 Python 代码
        assert prompt.text == "say hi"  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_send_hint_debounces_rapid_clicks(tmp_path):  # 定义异步函数 test_send_hint_debounces_rapid_clicks：调用时要 await，不会卡住整个程序
    class FakeEvent:  # 定义类 FakeEvent
        def stop(self) -> None:  # 定义函数 stop：self 相当于 Java 的 this，必须写在第一个参数
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        area = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.prompt.load_text("hello")  # 执行一行 Python 代码
        calls: list[str] = []  # 给变量 calls 赋值；冒号后面是类型提示，不强制检查
        original = app.handle_submit  # 给变量 original 赋值；冒号后面是类型提示，不强制检查

        def spy(text: str) -> None:  # 定义函数 spy：self 相当于 Java 的 this，必须写在第一个参数
            calls.append(text)  # 往列表末尾追加一个元素

        app.handle_submit = spy  # type: ignore[method-assign]
        for _ in range(4):  # 循环遍历：依次取出序列里的每个元素
            area.send.on_click(FakeEvent())  # type: ignore[arg-type]
        assert len(calls) <= 1  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_bottom_guard_spacer_is_last_widget(tmp_path):  # 定义异步函数 test_bottom_guard_spacer_is_last_widget：调用时要 await，不会卡住整个程序
    """末尾必须有空行守卫，让 conhost 末行的 wrap-pending 上滚不会污染状态栏。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        guard = app.query_one("#bottom-guard", Static)  # 给变量 guard 赋值；冒号后面是类型提示，不强制检查
        assert guard is not None  # 执行一行 Python 代码
        assert guard.styles.height.value >= 2  # 执行一行 Python 代码
        # guard 必须是 compose 树的最后一个子元素
        children = list(app.screen.children)  # 给变量 children 赋值；冒号后面是类型提示，不强制检查
        assert children[-1] is guard  # 执行一行 Python 代码


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_mode_prefix_keeps_constant_width(tmp_path):  # 定义异步函数 test_mode_prefix_keeps_constant_width：调用时要 await，不会卡住整个程序
    """切模式时前缀宽度必须恒定，否则 conhost 差量渲染会残留输入框边框。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        area = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        widths: set[int] = set()  # 给变量 widths 赋值；冒号后面是类型提示，不强制检查
        for mode in ("default", "acceptEdits", "plan", "bypassPermissions"):  # 循环遍历：依次取出序列里的每个元素
            area.set_mode(mode)  # 执行一行 Python 代码
            await pilot.pause(0.05)  # 等待异步操作完成，期间让出执行权给别的任务
            widths.add(area.chevron.render().cell_length)  # 执行一行 Python 代码
        assert len(widths) == 1, f"前缀宽度不一致: {widths}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接


@pytest.mark.asyncio  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
async def test_prompt_height_uses_own_content_width(tmp_path):  # 定义异步函数 test_prompt_height_uses_own_content_width：调用时要 await，不会卡住整个程序
    app = _make_app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test(size=(120, 30)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        await pilot.pause(0.2)  # 等待异步操作完成，期间让出执行权给别的任务
        area: PromptArea = app.prompt_area()  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        assert area.prompt.styles.height.value == 1  # 执行一行 Python 代码
        area.prompt.load_text("x" * 400)  # 执行一行 Python 代码
        area._update_height()  # 执行一行 Python 代码
        assert 1 <= area.prompt.styles.height.value <= 10  # 执行一行 Python 代码
        area.prompt.load_text("")  # 执行一行 Python 代码
        area._update_height()  # 执行一行 Python 代码
        assert area.prompt.styles.height.value == 1  # 执行一行 Python 代码
