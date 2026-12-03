"""Tool implementations against a temporary workspace."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用

import pytest  # 导入 pytest 模块，之后可以用 模块名.功能 调用

from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.base import ToolContext  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.file_tools import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    EditTool,  # 执行一行 Python 代码
    GlobTool,  # 执行一行 Python 代码
    GrepTool,  # 执行一行 Python 代码
    LSTool,  # 执行一行 Python 代码
    MultiEditTool,  # 执行一行 Python 代码
    ReadTool,  # 执行一行 Python 代码
    WriteTool,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


@pytest.fixture  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
def ctx(tmp_path):  # 定义函数 ctx：self 相当于 Java 的 this，必须写在第一个参数
    return ToolContext(cwd=tmp_path, config=Config(cwd=tmp_path),  # 返回结果并结束当前函数；没有值就返回 None
                       cancel=asyncio.Event())  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查


async def test_write_then_read(tmp_path, ctx):  # 定义异步函数 test_write_then_read：调用时要 await，不会卡住整个程序
    write = WriteTool()  # 给变量 write 赋值；冒号后面是类型提示，不强制检查
    result = await write.run({"file_path": "pkg/mod.py", "content": "print('hi')\n"}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert not result.is_error  # 执行一行 Python 代码
    assert (tmp_path / "pkg" / "mod.py").read_text(encoding="utf-8") == "print('hi')\n"  # 从文件读取文本

    read = ReadTool()  # 给变量 read 赋值；冒号后面是类型提示，不强制检查
    result = await read.run({"file_path": "pkg/mod.py"}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert not result.is_error  # 执行一行 Python 代码
    assert "print('hi')" in result.text  # 执行一行 Python 代码
    assert "1\t" in result.text  # 执行一行 Python 代码


async def test_read_respects_offset_and_limit(tmp_path, ctx):  # 定义异步函数 test_read_respects_offset_and_limit：调用时要 await，不会卡住整个程序
    (tmp_path / "lines.txt").write_text("\n".join(f"L{i}" for i in range(1, 11)),  # 把文本写入文件
                                        encoding="utf-8")  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
    result = await ReadTool().run(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        {"file_path": "lines.txt", "offset": 4, "limit": 2}, ctx)  # 执行一行 Python 代码
    assert "L4" in result.text and "L5" in result.text  # 执行一行 Python 代码
    assert "L3" not in result.text and "L6" not in result.text  # 执行一行 Python 代码


async def test_read_missing_file_is_error(tmp_path, ctx):  # 定义异步函数 test_read_missing_file_is_error：调用时要 await，不会卡住整个程序
    result = await ReadTool().run({"file_path": "nope.txt"}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert result.is_error and "does not exist" in result.text.lower()  # 执行一行 Python 代码


async def test_edit_replaces_unique_string(tmp_path, ctx):  # 定义异步函数 test_edit_replaces_unique_string：调用时要 await，不会卡住整个程序
    path = tmp_path / "app.py"  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    path.write_text("x = 1\ny = 2\n", encoding="utf-8")  # 把文本写入文件
    result = await EditTool().run(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        {"file_path": "app.py", "old_string": "y = 2", "new_string": "y = 3"}, ctx)  # 执行一行 Python 代码
    assert not result.is_error  # 执行一行 Python 代码
    assert path.read_text(encoding="utf-8") == "x = 1\ny = 3\n"  # 从文件读取文本


async def test_edit_rejects_ambiguous_match(tmp_path, ctx):  # 定义异步函数 test_edit_rejects_ambiguous_match：调用时要 await，不会卡住整个程序
    path = tmp_path / "app.py"  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    path.write_text("a\na\na\n", encoding="utf-8")  # 把文本写入文件
    result = await EditTool().run(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        {"file_path": "app.py", "old_string": "a", "new_string": "b"}, ctx)  # 执行一行 Python 代码
    assert result.is_error  # 执行一行 Python 代码
    assert "unique" in result.text.lower()  # 执行一行 Python 代码


async def test_edit_replace_all(tmp_path, ctx):  # 定义异步函数 test_edit_replace_all：调用时要 await，不会卡住整个程序
    path = tmp_path / "app.py"  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    path.write_text("a\na\n", encoding="utf-8")  # 把文本写入文件
    result = await EditTool().run(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        {"file_path": "app.py", "old_string": "a", "new_string": "b",  # 执行一行 Python 代码
         "replace_all": True}, ctx)  # 执行一行 Python 代码
    assert not result.is_error  # 执行一行 Python 代码
    assert path.read_text(encoding="utf-8") == "b\nb\n"  # 从文件读取文本


async def test_multi_edit_applies_in_order(tmp_path, ctx):  # 定义异步函数 test_multi_edit_applies_in_order：调用时要 await，不会卡住整个程序
    path = tmp_path / "app.py"  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    path.write_text("one two three\n", encoding="utf-8")  # 把文本写入文件
    result = await MultiEditTool().run({  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        "file_path": "app.py",  # 执行一行 Python 代码
        "edits": [  # 执行一行 Python 代码
            {"old_string": "one", "new_string": "1"},  # 执行一行 Python 代码
            {"old_string": "two", "new_string": "2"},  # 执行一行 Python 代码
        ],  # 执行一行 Python 代码
    }, ctx)  # 执行一行 Python 代码
    assert not result.is_error, result.text  # 执行一行 Python 代码
    assert path.read_text(encoding="utf-8") == "1 2 three\n"  # 从文件读取文本


async def test_ls_lists_dirs_first(tmp_path, ctx):  # 定义异步函数 test_ls_lists_dirs_first：调用时要 await，不会卡住整个程序
    (tmp_path / "z.txt").write_text("z", encoding="utf-8")  # 把文本写入文件
    (tmp_path / "adir").mkdir()  # 创建目录；parents=True 表示父目录也一并创建
    result = await LSTool().run({"path": "."}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert not result.is_error  # 执行一行 Python 代码
    lines = result.text.splitlines()  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    assert lines[1].endswith("/")  # 执行一行 Python 代码
    assert "z.txt" in result.text  # 执行一行 Python 代码


async def test_glob_finds_python_files(tmp_path, ctx):  # 定义异步函数 test_glob_finds_python_files：调用时要 await，不会卡住整个程序
    (tmp_path / "src").mkdir()  # 创建目录；parents=True 表示父目录也一并创建
    (tmp_path / "src" / "a.py").write_text("a", encoding="utf-8")  # 把文本写入文件
    (tmp_path / "src" / "b.ts").write_text("b", encoding="utf-8")  # 把文本写入文件
    result = await GlobTool().run({"pattern": "**/*.py"}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert not result.is_error  # 执行一行 Python 代码
    assert "a.py" in result.text and "b.ts" not in result.text  # 执行一行 Python 代码


async def test_grep_content_mode(tmp_path, ctx):  # 定义异步函数 test_grep_content_mode：调用时要 await，不会卡住整个程序
    (tmp_path / "a.py").write_text("import os\nprint('needle')\n", encoding="utf-8")  # 把文本写入文件
    (tmp_path / "b.py").write_text("pass\n", encoding="utf-8")  # 把文本写入文件
    result = await GrepTool().run(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        {"pattern": "needle", "output_mode": "content"}, ctx)  # 执行一行 Python 代码
    assert not result.is_error  # 执行一行 Python 代码
    assert "needle" in result.text  # 执行一行 Python 代码
    assert "b.py" not in result.text  # 执行一行 Python 代码


async def test_grep_files_with_matches(tmp_path, ctx):  # 定义异步函数 test_grep_files_with_matches：调用时要 await，不会卡住整个程序
    (tmp_path / "a.py").write_text("needle\n", encoding="utf-8")  # 把文本写入文件
    (tmp_path / "b.py").write_text("hay\n", encoding="utf-8")  # 把文本写入文件
    result = await GrepTool().run({"pattern": "needle"}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert not result.is_error  # 执行一行 Python 代码
    assert "a.py" in result.text and "b.py" not in result.text  # 执行一行 Python 代码
