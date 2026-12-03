"""Hook configuration compatibility."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.hooks import HookRunner  # 从指定模块导入名称（相对导入时点号表示当前包）


def test_hook_entries_accept_standard_and_shorthand():  # 定义函数 test_hook_entries_accept_standard_and_shorthand：self 相当于 Java 的 this，必须写在第一个参数
    config = Config(  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        cwd=Path.cwd(),  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        hooks={  # 给变量 hooks 赋值；冒号后面是类型提示，不强制检查
            "PreToolUse": [  # 执行一行 Python 代码
                {"matcher": "Bash", "hooks": [{"command": "check.sh"}]},  # 执行一行 Python 代码
                {"matcher": "Write", "command": "check_write.sh"},  # 执行一行 Python 代码
            ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        },  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    runner = HookRunner(config)  # 给变量 runner 赋值；冒号后面是类型提示，不强制检查
    assert runner._entries("PreToolUse", "Bash")[0]["command"] == "check.sh"  # 执行一行 Python 代码
    assert runner._entries("PreToolUse", "Write")[0]["command"] == "check_write.sh"  # 执行一行 Python 代码
    assert runner._entries("PreToolUse", "Read") == []  # 执行一行 Python 代码
