"""Shared pytest fixtures."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import pytest  # 导入 pytest 模块，之后可以用 模块名.功能 调用


@pytest.fixture(autouse=True)  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
def isolated_home(tmp_path, monkeypatch):  # 定义函数 isolated_home：self 相当于 Java 的 this，必须写在第一个参数
    """Keep every test away from the real ~/.yotcode directory."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    home = tmp_path / "yotcode-home"  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    home.mkdir()  # 创建目录；parents=True 表示父目录也一并创建
    monkeypatch.setenv("YOTCODE_HOME", str(home))  # 执行一行 Python 代码
    return home  # 返回结果并结束当前函数；没有值就返回 None
