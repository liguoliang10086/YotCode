"""斜杠命令补全面板：回车应该是"接受补全"，而不是把输入发出去。"""  # 执行一行 Python 代码
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.widgets import PromptArea  # 从指定模块导入名称（相对导入时点号表示当前包）


def _app(tmp_path: Path) -> YotCodeApp:  # 定义函数 _app：self 相当于 Java 的 this，必须写在第一个参数
    return YotCodeApp(Config(cwd=tmp_path, mock=True))  # 返回结果并结束当前函数；没有值就返回 None


async def test_enter_accepts_completion_instead_of_sending(tmp_path):  # 定义异步函数 test_enter_accepts_completion_instead_of_sending：调用时要 await，不会卡住整个程序
    """输入 / 后按回车：补全成命令，但**不**提交。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test() as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        area = app.query_one(PromptArea)  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.prompt.insert("/")  # 执行一行 Python 代码
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务

        assert area.completions.display, "输入 / 应该弹出命令列表"  # 执行一行 Python 代码
        assert area.completions.option_count > 0  # 执行一行 Python 代码

        await pilot.press("enter")  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务

        # 补全生效：输入框里变成了某个命令
        assert area.prompt.text.startswith("/"), area.prompt.text  # 执行一行 Python 代码
        assert area.prompt.text.strip() != "/", "回车应该补全出命令"  # 执行一行 Python 代码
        # 关键：没有提交出去
        assert not app.busy, "回车不应该把内容发送出去"  # 执行一行 Python 代码
        assert area.prompt.text.strip(), "提交后输入框会被清空，这里应该还留着"  # 执行一行 Python 代码


async def test_tab_also_accepts_completion(tmp_path):  # 定义异步函数 test_tab_also_accepts_completion：调用时要 await，不会卡住整个程序
    """Tab 同样是接受补全（老行为不变）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test() as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        area = app.query_one(PromptArea)  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.prompt.insert("/")  # 执行一行 Python 代码
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务

        await pilot.press("tab")  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务

        assert area.prompt.text.strip() != "/"  # 执行一行 Python 代码
        assert not app.busy  # 执行一行 Python 代码


async def test_enter_without_completion_sends(tmp_path):  # 定义异步函数 test_enter_without_completion_sends：调用时要 await，不会卡住整个程序
    """没有补全面板时，回车照常提交。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    app = _app(tmp_path)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
    async with app.run_test() as pilot:  # 异步上下文管理器：离开时自动释放异步资源
        area = app.query_one(PromptArea)  # 给变量 area 赋值；冒号后面是类型提示，不强制检查
        area.prompt.insert("hello")  # 执行一行 Python 代码
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务

        assert not area.completions.display  # 执行一行 Python 代码

        await pilot.press("enter")  # 等待异步操作完成，期间让出执行权给别的任务
        await pilot.pause()  # 等待异步操作完成，期间让出执行权给别的任务

        # 内容被提交走了，输入框清空
        assert area.prompt.text.strip() == ""  # 执行一行 Python 代码
