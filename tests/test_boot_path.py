"""安装后 PATH 自动引导测试（yotcode._boot）。

这些测试不碰真实注册表/shell 配置：add_user_path 被 monkeypatch 掉，
只验证"何时应该配置、目标目录是否正确、是否幂等"这些决策逻辑。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

import pytest  # 导入 pytest 模块，之后可以用 模块名.功能 调用

from yotcode import _boot  # 从指定模块导入名称（相对导入时点号表示当前包）


def test_scripts_dir_from_sysconfig():  # 定义函数 test_scripts_dir_from_sysconfig：self 相当于 Java 的 this，必须写在第一个参数
    """_scripts_dir 应返回一个绝对路径目录。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    d = _boot._scripts_dir()  # 给变量 d 赋值；冒号后面是类型提示，不强制检查
    assert d.is_absolute()  # 执行一行 Python 代码


def test_has_launcher(tmp_path):  # 定义函数 test_has_launcher：self 相当于 Java 的 this，必须写在第一个参数
    """只有 Scripts 里真的有 yot launcher 才算数。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    assert not _boot._has_launcher(tmp_path)  # 执行一行 Python 代码
    (tmp_path / "yot.exe").write_bytes(b"x")  # 执行一行 Python 代码
    assert _boot._has_launcher(tmp_path)  # 执行一行 Python 代码


def test_no_launcher_does_not_write(monkeypatch, tmp_path):  # 定义函数 test_no_launcher_does_not_write：self 相当于 Java 的 this，必须写在第一个参数
    """Scripts 里没有 yot 时绝不改 PATH（保护其他 Python 环境）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    monkeypatch.setattr(_boot, "_scripts_dir", lambda: tmp_path)  # 执行一行 Python 代码
    written = []  # 给变量 written 赋值；冒号后面是类型提示，不强制检查
    shims = []  # 给变量 shims 赋值；冒号后面是类型提示，不强制检查
    monkeypatch.setattr(_boot, "add_user_path", lambda d: written.append(d))  # 往列表末尾追加一个元素
    monkeypatch.setattr(_boot, "ensure_command_shims", lambda d: shims.append(d))  # 往列表末尾追加一个元素
    _boot.ensure_path()  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    assert written == []  # 执行一行 Python 代码
    assert shims == []  # 执行一行 Python 代码


def test_with_launcher_writes_scripts_dir(monkeypatch, tmp_path):  # 定义函数 test_with_launcher_writes_scripts_dir：self 相当于 Java 的 this，必须写在第一个参数
    """检测到 yot launcher 时，把该 Scripts 目录写入用户 PATH 并补转发脚本。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    (tmp_path / "yot.exe").write_bytes(b"x")  # 执行一行 Python 代码
    monkeypatch.setattr(_boot, "_scripts_dir", lambda: tmp_path)  # 执行一行 Python 代码
    written = []  # 给变量 written 赋值；冒号后面是类型提示，不强制检查
    shims = []  # 给变量 shims 赋值；冒号后面是类型提示，不强制检查
    monkeypatch.setattr(_boot, "add_user_path", lambda d: written.append(d))  # 往列表末尾追加一个元素
    monkeypatch.setattr(_boot, "ensure_command_shims", lambda d: shims.append(d))  # 往列表末尾追加一个元素
    _boot.ensure_path()  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    assert written == [tmp_path]  # 执行一行 Python 代码
    assert shims == [tmp_path]  # 执行一行 Python 代码


def test_probe_mode_writes_file_not_registry(monkeypatch, tmp_path):  # 定义函数 test_probe_mode_writes_file_not_registry：self 相当于 Java 的 this，必须写在第一个参数
    """probe 模式只写检测到的目录到文件，不碰真实 PATH/转发脚本。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    (tmp_path / "yot.exe").write_bytes(b"x")  # 执行一行 Python 代码
    probe = tmp_path / "probe.txt"  # 给变量 probe 赋值；冒号后面是类型提示，不强制检查
    monkeypatch.setattr(_boot, "_scripts_dir", lambda: tmp_path)  # 执行一行 Python 代码
    monkeypatch.setenv(_boot._PROBE_ENV, str(probe))  # 执行一行 Python 代码
    monkeypatch.setattr(  # 执行一行 Python 代码
        _boot, "add_user_path", lambda d: pytest.fail("probe 模式不应写 PATH")  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    monkeypatch.setattr(  # 执行一行 Python 代码
        _boot,  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        "ensure_command_shims",  # 执行一行 Python 代码
        lambda d: pytest.fail("probe 模式不应写转发脚本"),  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    _boot.ensure_path()  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    assert probe.read_text(encoding="utf-8") == str(tmp_path)  # 从文件读取文本


def test_exceptions_are_swallowed(monkeypatch):  # 定义函数 test_exceptions_are_swallowed：self 相当于 Java 的 this，必须写在第一个参数
    """引导逻辑抛任何异常都不能向外传播。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    def boom():  # 定义函数 boom：self 相当于 Java 的 this，必须写在第一个参数
        raise RuntimeError("boom")  # 主动抛出异常，交给上层 except 处理
    monkeypatch.setattr(_boot, "_scripts_dir", boom)  # 执行一行 Python 代码
    _boot.ensure_path()  # 不应抛


def test_command_shims_created_in_existing_path_dir(monkeypatch, tmp_path):  # 定义函数 test_command_shims_created_in_existing_path_dir：self 相当于 Java 的 this，必须写在第一个参数
    """当前 PATH 里的用户目录应拿到 yot / yotcode 两个转发脚本。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    scripts = tmp_path / "Scripts"  # 给变量 scripts 赋值；冒号后面是类型提示，不强制检查
    scripts.mkdir()  # 创建目录；parents=True 表示父目录也一并创建
    (scripts / "yot.exe").write_bytes(b"x")  # 执行一行 Python 代码
    shim_dir = tmp_path / "bin"  # 给变量 shim_dir 赋值；冒号后面是类型提示，不强制检查
    shim_dir.mkdir()  # 创建目录；parents=True 表示父目录也一并创建
    monkeypatch.setenv("PATH", str(shim_dir))  # 执行一行 Python 代码
    monkeypatch.setattr(_boot.os, "name", "nt")  # 执行一行 Python 代码

    created = _boot.ensure_command_shims(scripts)  # 给变量 created 赋值；冒号后面是类型提示，不强制检查
    assert created == [shim_dir]  # 执行一行 Python 代码
    expected = '@echo off\r\n"{}" %*\r\n'.format(scripts / "yot.exe")  # 给变量 expected 赋值；冒号后面是类型提示，不强制检查
    assert (shim_dir / "yot.cmd").read_bytes().decode("utf-8") == expected  # 执行一行 Python 代码
    assert (shim_dir / "yotcode.cmd").exists()  # 判断文件或目录是否存在
    # 重复调用幂等，内容不会被改写。
    assert _boot.ensure_command_shims(scripts) == [shim_dir]  # 执行一行 Python 代码


def test_command_shims_skip_missing_launcher_unless_build_time(monkeypatch, tmp_path):  # 定义函数 test_command_shims_skip_missing_launcher_unless_build_time：self 相当于 Java 的 this，必须写在第一个参数
    """运行时没有 launcher 就不写；构建阶段允许提前放脚本。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    scripts = tmp_path / "Scripts"  # 给变量 scripts 赋值；冒号后面是类型提示，不强制检查
    scripts.mkdir()  # 创建目录；parents=True 表示父目录也一并创建
    shim_dir = tmp_path / "bin"  # 给变量 shim_dir 赋值；冒号后面是类型提示，不强制检查
    shim_dir.mkdir()  # 创建目录；parents=True 表示父目录也一并创建
    monkeypatch.setenv("PATH", str(shim_dir))  # 执行一行 Python 代码
    monkeypatch.setattr(_boot.os, "name", "nt")  # 执行一行 Python 代码

    assert _boot.ensure_command_shims(scripts) == []  # 执行一行 Python 代码
    assert not (shim_dir / "yot.cmd").exists()  # 判断文件或目录是否存在
    assert _boot.ensure_command_shims(scripts, require_launcher=False) == [shim_dir]  # 执行一行 Python 代码
    assert (shim_dir / "yot.cmd").exists()  # 判断文件或目录是否存在


def test_add_user_path_windows_writes_and_is_idempotent(monkeypatch, tmp_path):  # 定义函数 test_add_user_path_windows_writes_and_is_idempotent：self 相当于 Java 的 this，必须写在第一个参数
    """用假 winreg 验证 add_user_path 在 Windows 下写入且幂等，不碰真实注册表。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    monkeypatch.setattr(_boot.os, "name", "nt")  # 执行一行 Python 代码
    target = str(tmp_path / "Scripts")  # 给变量 target 赋值；冒号后面是类型提示，不强制检查

    class FakeWinreg:  # 定义类 FakeWinreg
        HKEY_CURRENT_USER = object()  # 给变量 HKEY_CURRENT_USER 赋值；冒号后面是类型提示，不强制检查
        KEY_READ = 0  # 给变量 KEY_READ 赋值；冒号后面是类型提示，不强制检查
        KEY_SET_VALUE = 1  # 给变量 KEY_SET_VALUE 赋值；冒号后面是类型提示，不强制检查
        REG_EXPAND_SZ = 2  # 给变量 REG_EXPAND_SZ 赋值；冒号后面是类型提示，不强制检查
        store = {"Path": "C:\\existing"}  # 给变量 store 赋值；冒号后面是类型提示，不强制检查

        @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
        def OpenKey(root, sub, reserved=0, flags=0):  # 定义函数 OpenKey：self 相当于 Java 的 this，必须写在第一个参数
            return object()  # 返回结果并结束当前函数；没有值就返回 None

        @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
        def CloseKey(key):  # 定义函数 CloseKey：self 相当于 Java 的 this，必须写在第一个参数
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

        @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
        def QueryValueEx(key, name):  # 定义函数 QueryValueEx：self 相当于 Java 的 this，必须写在第一个参数
            return FakeWinreg.store[name], 1  # 返回结果并结束当前函数；没有值就返回 None

        @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
        def SetValueEx(key, name, reserved, value_type, value):  # 定义函数 SetValueEx：self 相当于 Java 的 this，必须写在第一个参数
            FakeWinreg.store[name] = value  # 执行一行 Python 代码

    import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
    monkeypatch.setitem(sys.modules, "winreg", FakeWinreg)  # 执行一行 Python 代码
    # 屏蔽广播（ctypes 在假环境里无所谓，但保持一致静默）
    monkeypatch.delenv("YOTCODE_BOOT_PROBE", raising=False)  # 执行一行 Python 代码

    first = _boot.add_user_path(Path(target))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    assert first is True  # 执行一行 Python 代码
    assert target in FakeWinreg.store["Path"]  # 执行一行 Python 代码
    second = _boot.add_user_path(Path(target))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    assert second is False  # 幂等
    assert FakeWinreg.store["Path"].count(target) == 1  # 执行一行 Python 代码
