"""CLI 附件与会话选择器测试。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import subprocess  # 导入 subprocess 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import tempfile  # 导入 tempfile 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）


def _env(tmp: Path) -> dict[str, str]:  # 定义函数 _env：self 相当于 Java 的 this，必须写在第一个参数
    return {  # 返回结果并结束当前函数；没有值就返回 None
        **os.environ,  # 执行一行 Python 代码
        "YOTCODE_HOME": str(tmp / "home"),  # 执行一行 Python 代码
        "PYTHONIOENCODING": "utf-8",  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _run(tmp: Path, args: list[str], stdin: str = "") -> subprocess.CompletedProcess:  # 定义函数 _run：self 相当于 Java 的 this，必须写在第一个参数
    return subprocess.run(  # 返回结果并结束当前函数；没有值就返回 None
        [sys.executable, "-m", "yotcode", *args],  # 执行一行 Python 代码
        input=stdin,  # 给变量 input 赋值；冒号后面是类型提示，不强制检查
        capture_output=True,  # 给变量 capture_output 赋值；冒号后面是类型提示，不强制检查
        text=True,  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        env=_env(tmp),  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
        cwd=str(tmp),  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        timeout=60,  # 给变量 timeout 赋值；冒号后面是类型提示，不强制检查
        encoding="utf-8",  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
        errors="replace",  # 给变量 errors 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def test_parser_accepts_image_and_file_args():  # 定义函数 test_parser_accepts_image_and_file_args：self 相当于 Java 的 this，必须写在第一个参数
    from yotcode.cli import build_parser  # 从指定模块导入名称（相对导入时点号表示当前包）

    parser = build_parser()  # 给变量 parser 赋值；冒号后面是类型提示，不强制检查
    args = parser.parse_args([  # 给变量 args 赋值；冒号后面是类型提示，不强制检查
        "-p", "hi", "--image", "a.png", "--image", "b.jpg", "--file", "c.txt"  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    assert args.image == ["a.png", "b.jpg"]  # 执行一行 Python 代码
    assert args.file == ["c.txt"]  # 执行一行 Python 代码


def test_headless_image_and_file_are_persisted():  # 定义函数 test_headless_image_and_file_are_persisted：self 相当于 Java 的 this，必须写在第一个参数
    tmp = Path(tempfile.mkdtemp())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    img = tmp / "shot.png"  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    img.write_bytes(b"\x89PNG\r\n\x1a\nfake")  # 执行一行 Python 代码
    code = tmp / "note.txt"  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
    code.write_text("unique-marker-text", encoding="utf-8")  # 把文本写入文件

    result = _run(tmp, [  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        "--mock", "-p", "describe", "--image", str(img), "--file", str(code)  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    assert result.returncode == 0  # 执行一行 Python 代码

    sessions = list((tmp / "home" / "projects").rglob("*.jsonl"))  # 给变量 sessions 赋值；冒号后面是类型提示，不强制检查
    assert sessions  # 执行一行 Python 代码
    content = sessions[0].read_text(encoding="utf-8")  # 从文件读取文本
    assert '"type": "image"' in content or '"type":"image"' in content  # 执行一行 Python 代码
    assert "unique-marker-text" in content  # 执行一行 Python 代码


def test_resume_without_id_shows_picker():  # 定义函数 test_resume_without_id_shows_picker：self 相当于 Java 的 this，必须写在第一个参数
    tmp = Path(tempfile.mkdtemp())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    # 造两条会话
    for i in range(2):  # 循环遍历：依次取出序列里的每个元素
        result = _run(tmp, ["--mock", "-p", f"session {i}"])  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        assert result.returncode == 0  # 执行一行 Python 代码

    result = _run(tmp, ["--mock", "--resume", "-p", "continue"], stdin="1\n")  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert result.returncode == 0  # 执行一行 Python 代码
    assert "Select a session" in (result.stdout or "")  # 执行一行 Python 代码
