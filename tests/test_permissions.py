"""Permission modes, rule matching and persistence."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

import pytest  # 导入 pytest 模块，之后可以用 模块名.功能 调用

from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.permissions import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    PermissionManager,  # 执行一行 Python 代码
    match_bash_rule,  # 执行一行 Python 代码
    match_file_rule,  # 执行一行 Python 代码
    match_rule,  # 执行一行 Python 代码
    parse_rule,  # 执行一行 Python 代码
    persist_allow_rule,  # 执行一行 Python 代码
    suggest_rule,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class FakeTool:  # 定义类 FakeTool
    def __init__(self, name: str, *, read_only: bool = False,  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
                 requires_permission: bool = True) -> None:  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
        self.name = name  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.read_only = read_only  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.requires_permission = requires_permission  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


def make_manager(tmp_path: Path, mode: str = "default", **permissions) -> PermissionManager:  # 定义函数 make_manager：self 相当于 Java 的 this，必须写在第一个参数
    config = Config(cwd=tmp_path, permission_mode=mode)  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
    config.permissions = {  # 执行一行 Python 代码
        "allow": permissions.get("allow", []),  # 安全读取字典的值：键不存在时返回默认值而不报错
        "deny": permissions.get("deny", []),  # 安全读取字典的值：键不存在时返回默认值而不报错
        "ask": permissions.get("ask", []),  # 安全读取字典的值：键不存在时返回默认值而不报错
        "additionalDirectories": [],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    return PermissionManager(config)  # 返回结果并结束当前函数；没有值就返回 None


def test_parse_rule():  # 定义函数 test_parse_rule：self 相当于 Java 的 this，必须写在第一个参数
    assert parse_rule("Bash(npm run test:*)") == ("Bash", "npm run test:*")  # 执行一行 Python 代码
    assert parse_rule("Read") == ("Read", None)  # 执行一行 Python 代码


@pytest.mark.parametrize("pattern,command,expected", [  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    ("npm test", "npm test", True),  # 执行一行 Python 代码
    ("npm test", "npm test -- --watch", False),  # 执行一行 Python 代码
    ("npm:*", "npm install", True),  # 执行一行 Python 代码
    ("npm:*", "npm", True),  # 执行一行 Python 代码
    ("npm:*", "npmx install", False),  # 执行一行 Python 代码
    ("git status", "git status && git diff", False),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ("git status", "git status && rm -rf /", False),  # 执行一行 Python 代码
    ("git:*", "git status && git diff", True),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
])  # 执行一行 Python 代码
def test_bash_rule_matching(pattern, command, expected):  # 定义函数 test_bash_rule_matching：self 相当于 Java 的 this，必须写在第一个参数
    assert match_bash_rule(pattern, command) is expected  # 执行一行 Python 代码


def test_file_rule_matching(tmp_path):  # 定义函数 test_file_rule_matching：self 相当于 Java 的 this，必须写在第一个参数
    target = tmp_path / "src" / "app.py"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    assert match_file_rule("src/**/*.py", target, tmp_path)  # 执行一行 Python 代码
    assert match_file_rule("./src/**/*.py", target, tmp_path)  # 执行一行 Python 代码
    assert match_file_rule("./src/app.py", target, tmp_path)  # 执行一行 Python 代码
    assert match_file_rule(str(target), target, tmp_path)  # 执行一行 Python 代码
    assert not match_file_rule("src/**/*.ts", target, tmp_path)  # 执行一行 Python 代码
    assert match_file_rule("src/", tmp_path / "src" / "nested" / "x.py", tmp_path)  # 执行一行 Python 代码


def test_default_mode_allows_reads_and_asks_for_writes(tmp_path):  # 定义函数 test_default_mode_allows_reads_and_asks_for_writes：self 相当于 Java 的 this，必须写在第一个参数
    manager = make_manager(tmp_path)  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
    assert manager.evaluate(FakeTool("Read", requires_permission=False), {})[0] == "allow"  # 执行一行 Python 代码
    assert manager.evaluate(FakeTool("Write"), {"file_path": "a.txt"})[0] == "ask"  # 执行一行 Python 代码


def test_accept_edits_only_inside_project(tmp_path):  # 定义函数 test_accept_edits_only_inside_project：self 相当于 Java 的 this，必须写在第一个参数
    manager = make_manager(tmp_path, "acceptEdits")  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
    inside = tmp_path / "src" / "a.py"  # 给变量 inside 赋值；冒号后面是类型提示，不强制检查
    outside = tmp_path.parent / "elsewhere" / "b.py"  # 给变量 outside 赋值；冒号后面是类型提示，不强制检查
    assert manager.evaluate(FakeTool("Write"), {"file_path": str(inside)})[0] == "allow"  # 执行一行 Python 代码
    assert manager.evaluate(FakeTool("Write"), {"file_path": str(outside)})[0] == "ask"  # 执行一行 Python 代码


def test_plan_mode_blocks_side_effects(tmp_path):  # 定义函数 test_plan_mode_blocks_side_effects：self 相当于 Java 的 this，必须写在第一个参数
    manager = make_manager(tmp_path, "plan")  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
    assert manager.evaluate(FakeTool("Read", read_only=True), {})[0] == "allow"  # 执行一行 Python 代码
    assert manager.evaluate(FakeTool("Write"), {"file_path": "a.txt"})[0] == "plan-deny"  # 执行一行 Python 代码


def test_plan_mode_allows_plan_and_readonly_tools(tmp_path):  # 定义函数 test_plan_mode_allows_plan_and_readonly_tools：self 相当于 Java 的 this，必须写在第一个参数
    from yotcode.tools.interaction import ExitPlanModeTool, TaskTool  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.tools.web_tools import WebFetchTool, WebSearchTool  # 从指定模块导入名称（相对导入时点号表示当前包）

    manager = make_manager(tmp_path, "plan")  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
    for tool in (ExitPlanModeTool(), TaskTool(), WebFetchTool(), WebSearchTool()):  # 循环遍历：依次取出序列里的每个元素
        assert manager.evaluate(tool, {})[0] == "allow"  # 执行一行 Python 代码
    assert manager.evaluate(FakeTool("Bash"), {"command": "npm install"})[0] == "plan-deny"  # 执行一行 Python 代码


def test_bypass_permissions_allows_everything(tmp_path):  # 定义函数 test_bypass_permissions_allows_everything：self 相当于 Java 的 this，必须写在第一个参数
    manager = make_manager(tmp_path, "bypassPermissions")  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
    assert manager.evaluate(FakeTool("Bash"), {"command": "rm -rf build"})[0] == "allow"  # 执行一行 Python 代码


def test_deny_wins_over_allow(tmp_path):  # 定义函数 test_deny_wins_over_allow：self 相当于 Java 的 this，必须写在第一个参数
    manager = make_manager(  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
        tmp_path,  # 执行一行 Python 代码
        allow=["Bash(git status)", "Bash"],  # 给变量 allow 赋值；冒号后面是类型提示，不强制检查
        deny=["Bash(git status)"],  # 给变量 deny 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert manager.evaluate(FakeTool("Bash"), {"command": "git status"})[0] == "deny"  # 执行一行 Python 代码


def test_ask_rule_beats_allow(tmp_path):  # 定义函数 test_ask_rule_beats_allow：self 相当于 Java 的 this，必须写在第一个参数
    manager = make_manager(  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
        tmp_path,  # 执行一行 Python 代码
        allow=["Bash(*)"],  # 给变量 allow 赋值；冒号后面是类型提示，不强制检查
        ask=["Bash(rm:*)"],  # 给变量 ask 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert manager.evaluate(FakeTool("Bash"), {"command": "rm -rf x"})[0] == "ask"  # 执行一行 Python 代码


def test_session_allow_short_circuits(tmp_path):  # 定义函数 test_session_allow_short_circuits：self 相当于 Java 的 this，必须写在第一个参数
    manager = make_manager(tmp_path)  # 给变量 manager 赋值；冒号后面是类型提示，不强制检查
    manager.session_allow.add("Bash(pytest:*)")  # 执行一行 Python 代码
    verdict, rule = manager.evaluate(FakeTool("Bash"), {"command": "pytest -q"})  # 执行一行 Python 代码
    assert verdict == "allow" and rule == "Bash(pytest:*)"  # 执行一行 Python 代码


def test_suggest_rule(tmp_path):  # 定义函数 test_suggest_rule：self 相当于 Java 的 this，必须写在第一个参数
    assert suggest_rule("Bash", {"command": "npm run build"}, tmp_path) == "Bash(npm run:*)"  # 执行一行 Python 代码
    assert suggest_rule("Write", {"file_path": str(tmp_path / "src" / "a.py")},  # 执行一行 Python 代码
                        tmp_path) == "Write(./src/a.py)"  # 执行一行 Python 代码
    assert suggest_rule("WebFetch", {"url": "https://docs.python.org/3/"}, tmp_path) == \
        "WebFetch(domain:docs.python.org)"  # 执行一行 Python 代码


def test_persist_allow_rule(tmp_path):  # 定义函数 test_persist_allow_rule：self 相当于 Java 的 this，必须写在第一个参数
    path = persist_allow_rule(tmp_path, "Bash(pytest:*)")  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    assert path == tmp_path / ".yotcode" / "settings.local.json"  # 执行一行 Python 代码
    data = json.loads(path.read_text(encoding="utf-8"))  # 把 JSON 字符串解析成 Python 字典/列表
    assert data["permissions"]["allow"] == ["Bash(pytest:*)"]  # 执行一行 Python 代码
    # calling again must not duplicate the rule
    persist_allow_rule(tmp_path, "Bash(pytest:*)")  # 执行一行 Python 代码
    data = json.loads(path.read_text(encoding="utf-8"))  # 把 JSON 字符串解析成 Python 字典/列表
    assert data["permissions"]["allow"].count("Bash(pytest:*)") == 1  # 执行一行 Python 代码


def test_match_rule_ignores_other_tools(tmp_path):  # 定义函数 test_match_rule_ignores_other_tools：self 相当于 Java 的 this，必须写在第一个参数
    assert not match_rule("Read(./a.py)", "Write", {"file_path": "a.py"}, tmp_path)  # 执行一行 Python 代码
    assert match_rule("*", "Write", {"file_path": "a.py"}, tmp_path)  # 执行一行 Python 代码
