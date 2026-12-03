"""跨模块共用的小工具：编码、读写、路径、Git 信息、Markdown 解析等。

这里刻意不引入第三方依赖（除了标准库），方便单独测试。

小白导读：
  这个文件是项目的“工具箱”。read_text / write_text 负责兼容各种编码和换行；
  deep_merge 负责把多层配置叠在一起；expand_path / display_path 统一路径写法；
  git_info、parse_frontmatter、load_dotenv 分别给系统提示词和命令文件供料。
  它几乎不依赖项目里其他模块，所以你可以单独把任意函数拿出来测试。

Java 背景速览（本文件常见写法）
--------------------------------
* ``def f(...) -> tuple[str, str, bool]:``：返回多个值其实是返回一个 tuple（元组），
  Java 里没有原生多返回值，通常用数组/对象包装；Python 可以直接 ``a, b, c = f()`` 拆开。
* ``with open(path, "rb") as fh:``：上下文管理器，离开 with 自动关文件，
  等价于 Java 的 try-with-resources。
* ``[... for x in xs if 条件]``：列表推导式，一行代码生成列表；
  Java 里要写 for 循环 + add。``{}`` 附近的是字典推导式，生成 Map。
* ``dict.get(key, 默认值)``：Java Map.getOrDefault 的感觉。
* ``re.fullmatch(r"-?\\d+", value)``：正则；前面的 ``r`` 表示原始字符串，
  反斜杠不用转义两次（Java 字符串里要写 "\\d"，Python 写 r"\\d"）。
* ``json.dumps(item, sort_keys=True)``：把任意对象序列化成稳定字符串，
  这里用来给列表元素算“指纹”去重。
* ``os.pathsep``：Windows 是分号，Linux/macOS 是冒号；不要自己写死。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import re  # 导入 re 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
import subprocess  # 导入 subprocess 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）


# --------------------------------------------------------------------------
# stdio
# --------------------------------------------------------------------------
def configure_stdio() -> None:  # 定义函数 configure_stdio：self 相当于 Java 的 this，必须写在第一个参数
    """把标准输出改成 UTF-8，避免 Windows 控制台遇到中文/框线字符时乱码或崩溃。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    for stream in (sys.stdout, sys.stderr):  # 循环遍历：依次取出序列里的每个元素
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
    if os.name == "nt":  # 条件判断：条件成立才执行下面缩进的代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            import ctypes  # 导入 ctypes 模块，之后可以用 模块名.功能 调用

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)  # type: ignore[attr-defined]
            ctypes.windll.kernel32.SetConsoleCP(65001)  # type: ignore[attr-defined]
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整


# --------------------------------------------------------------------------
# files
# --------------------------------------------------------------------------
BINARY_EXTS = {  # 给变量 BINARY_EXTS 赋值；冒号后面是类型提示，不强制检查
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".zip",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ".gz", ".tar", ".7z", ".rar", ".exe", ".dll", ".so", ".dylib", ".woff",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".mov", ".avi", ".pyc", ".class",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ".jar", ".wasm", ".db", ".sqlite", ".bin",  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

IMAGE_EXTS = {  # 给变量 IMAGE_EXTS 赋值；冒号后面是类型提示，不强制检查
    ".png": "image/png",  # 执行一行 Python 代码
    ".jpg": "image/jpeg",  # 执行一行 Python 代码
    ".jpeg": "image/jpeg",  # 执行一行 Python 代码
    ".gif": "image/gif",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ".webp": "image/webp",  # 执行一行 Python 代码
    ".bmp": "image/bmp",  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def is_probably_binary(path: Path) -> bool:  # 定义函数 is_probably_binary：self 相当于 Java 的 this，必须写在第一个参数
    if path.suffix.lower() in BINARY_EXTS:  # 条件判断：条件成立才执行下面缩进的代码
        return True  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        with open(path, "rb") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            chunk = fh.read(8192)  # 给变量 chunk 赋值；冒号后面是类型提示，不强制检查
        return b"\x00" in chunk  # 返回结果并结束当前函数；没有值就返回 None
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return False  # 返回结果并结束当前函数；没有值就返回 None


def read_text(path: Path) -> tuple[str, str, bool]:  # 定义函数 read_text：self 相当于 Java 的 this，必须写在第一个参数
    """读取文本文件，尽量兼容 UTF-8、BOM、GB18030、cp1252 等编码。

    返回三元组 (文本内容, 实际编码, 是否带 BOM)。写回文件时带上原编码和 BOM，
    才不会把用户已有文件改乱码。
    """
    data = Path(path).read_bytes()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    had_bom = data.startswith(b"\xef\xbb\xbf")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    if had_bom:  # 条件判断：条件成立才执行下面缩进的代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            return data.decode("utf-8-sig"), "utf-8", True  # 返回结果并结束当前函数；没有值就返回 None
        except UnicodeDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
    for enc in ("utf-8", "gb18030", "cp1252"):  # 循环遍历：依次取出序列里的每个元素
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            return data.decode(enc), enc, False  # 返回结果并结束当前函数；没有值就返回 None
        except UnicodeDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
    return data.decode("utf-8", errors="replace"), "utf-8", False  # 返回结果并结束当前函数；没有值就返回 None


def write_text(path: Path, text: str, encoding: str = "utf-8", bom: bool = False,  # 定义函数 write_text：self 相当于 Java 的 this，必须写在第一个参数
               newline: str | None = None) -> None:  # 给变量 newline 赋值；冒号后面是类型提示，不强制检查
    """安全地写文本文件：先写临时文件再替换，避免中途失败留下半截文件。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    path = Path(path)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    path.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
    if newline is not None:  # 条件判断：条件成立才执行下面缩进的代码
        text = text.replace("\r\n", "\n").replace("\n", newline)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
    elif "\r\n" in text:  # 否则如果：前面条件都不成立时，再判断这个条件
        # keep whatever the caller passed in
        pass  # 空语句：什么都不做，仅用于占位保证语法完整
    data = text.encode("utf-8" if encoding == "utf-8" else encoding, errors="replace")  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
    if bom:  # 条件判断：条件成立才执行下面缩进的代码
        data = b"\xef\xbb\xbf" + data  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        tmp.write_bytes(data)  # 执行一行 Python 代码
        os.replace(tmp, path)  # 执行一行 Python 代码
    finally:  # finally 块：无论是否发生异常，最后都会执行
        if tmp.exists():  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                tmp.unlink()  # 执行一行 Python 代码
            except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整


def atomic_write_bytes(path: Path, data: bytes) -> None:  # 定义函数 atomic_write_bytes：self 相当于 Java 的 this，必须写在第一个参数
    path = Path(path)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    path.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    tmp.write_bytes(data)  # 执行一行 Python 代码
    os.replace(tmp, path)  # 执行一行 Python 代码


def detect_newline(text: str) -> str:  # 定义函数 detect_newline：self 相当于 Java 的 this，必须写在第一个参数
    return "\r\n" if "\r\n" in text else "\n"  # 返回结果并结束当前函数；没有值就返回 None


def format_size(num: int) -> str:  # 定义函数 format_size：self 相当于 Java 的 this，必须写在第一个参数
    for unit in ("B", "KB", "MB", "GB"):  # 循环遍历：依次取出序列里的每个元素
        if num < 1024 or unit == "GB":  # 条件判断：条件成立才执行下面缩进的代码
            return f"{num:.0f}{unit}" if unit == "B" else f"{num:.1f}{unit}"  # 返回结果并结束当前函数；没有值就返回 None
        num /= 1024  # type: ignore[assignment]
    return f"{num:.1f}GB"  # 返回结果并结束当前函数；没有值就返回 None


def truncate_middle(text: str, max_chars: int = 30_000,  # 定义函数 truncate_middle：self 相当于 Java 的 this，必须写在第一个参数
                    head_ratio: float = 0.6) -> tuple[str, bool]:  # 给变量 head_ratio 赋值；冒号后面是类型提示，不强制检查
    if len(text) <= max_chars:  # 条件判断：条件成立才执行下面缩进的代码
        return text, False  # 返回结果并结束当前函数；没有值就返回 None
    head = int(max_chars * head_ratio)  # 给变量 head 赋值；冒号后面是类型提示，不强制检查
    tail = max_chars - head  # 给变量 tail 赋值；冒号后面是类型提示，不强制检查
    omitted = len(text) - max_chars  # 给变量 omitted 赋值；冒号后面是类型提示，不强制检查
    return (  # 返回结果并结束当前函数；没有值就返回 None
        text[:head]  # 执行一行 Python 代码
        + f"\n\n... [{omitted} characters truncated] ...\n\n"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        + text[-tail:],  # 执行一行 Python 代码
        True,  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def truncate_lines(text: str, max_lines: int, keep: str = "tail") -> tuple[str, int]:  # 定义函数 truncate_lines：self 相当于 Java 的 this，必须写在第一个参数
    lines = text.splitlines()  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    if len(lines) <= max_lines:  # 条件判断：条件成立才执行下面缩进的代码
        return text, 0  # 返回结果并结束当前函数；没有值就返回 None
    omitted = len(lines) - max_lines  # 给变量 omitted 赋值；冒号后面是类型提示，不强制检查
    if keep == "head":  # 条件判断：条件成立才执行下面缩进的代码
        kept = lines[:max_lines]  # 给变量 kept 赋值；冒号后面是类型提示，不强制检查
    elif keep == "middle":  # 否则如果：前面条件都不成立时，再判断这个条件
        head = max_lines * 2 // 3  # 给变量 head 赋值；冒号后面是类型提示，不强制检查
        tail = max_lines - head  # 给变量 tail 赋值；冒号后面是类型提示，不强制检查
        kept = lines[:head] + [f"... [{omitted} lines omitted] ..."] + lines[-tail:]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return "\n".join(kept), omitted  # 返回结果并结束当前函数；没有值就返回 None
    else:  # 否则：上面条件都不成立时执行这里
        kept = lines[-max_lines:]  # 给变量 kept 赋值；冒号后面是类型提示，不强制检查
    return "\n".join(kept), omitted  # 返回结果并结束当前函数；没有值就返回 None


def is_binary_bytes(data: bytes) -> bool:  # 定义函数 is_binary_bytes：self 相当于 Java 的 this，必须写在第一个参数
    return b"\x00" in data[:8192]  # 返回结果并结束当前函数；没有值就返回 None


# --------------------------------------------------------------------------
# paths
# --------------------------------------------------------------------------
def expand_path(raw: str, base: Path | None = None) -> Path:  # 定义函数 expand_path：self 相当于 Java 的 this，必须写在第一个参数
    """把 ~/xxx、$HOME、%USERPROFILE% 等写法展开成绝对路径。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    p = Path(os.path.expandvars(os.path.expanduser(str(raw))))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    if not p.is_absolute() and base is not None:  # 条件判断：条件成立才执行下面缩进的代码
        p = base / p  # 给变量 p 赋值；冒号后面是类型提示，不强制检查
    return p.resolve()  # 返回结果并结束当前函数；没有值就返回 None


def display_path(path: Path, cwd: Path) -> str:  # 定义函数 display_path：self 相当于 Java 的 this，必须写在第一个参数
    """显示给用户看时尽量用相对路径，并把 Windows 反斜杠换成 /。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        rel = Path(path).resolve().relative_to(Path(cwd).resolve())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        return str(rel).replace("\\", "/")  # 返回结果并结束当前函数；没有值就返回 None
    except (ValueError, OSError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return str(path).replace("\\", "/")  # 返回结果并结束当前函数；没有值就返回 None


def slug_path(path: Path, max_len: int = 60) -> str:  # 定义函数 slug_path：self 相当于 Java 的 this，必须写在第一个参数
    raw = str(Path(path).resolve()).replace("\\", "/")  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-").lower()  # 给变量 slug 赋值；冒号后面是类型提示，不强制检查
    if len(slug) > max_len:  # 条件判断：条件成立才执行下面缩进的代码
        slug = slug[:max_len]  # 给变量 slug 赋值；冒号后面是类型提示，不强制检查
    import hashlib  # 导入 hashlib 模块，之后可以用 模块名.功能 调用

    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]  # 给变量 digest 赋值；冒号后面是类型提示，不强制检查
    return f"{slug}-{digest}"  # 返回结果并结束当前函数；没有值就返回 None


def which(name: str) -> str | None:  # 定义函数 which：self 相当于 Java 的 this，必须写在第一个参数
    return shutil.which(name)  # 返回结果并结束当前函数；没有值就返回 None


# --------------------------------------------------------------------------
# git
# --------------------------------------------------------------------------
def run_capture(cmd: list[str], cwd: Path, timeout: float = 5.0) -> str:  # 定义函数 run_capture：self 相当于 Java 的 this，必须写在第一个参数
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        proc = subprocess.run(  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
            cmd, cwd=str(cwd), capture_output=True, timeout=timeout,  # 执行一行 Python 代码
            encoding="utf-8", errors="replace",  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        return (proc.stdout or "").strip()  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return ""  # 返回结果并结束当前函数；没有值就返回 None


def find_git_root(path: Path) -> Path | None:  # 定义函数 find_git_root：self 相当于 Java 的 this，必须写在第一个参数
    cur = Path(path).resolve()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    for parent in [cur, *cur.parents]:  # 循环遍历：依次取出序列里的每个元素
        if (parent / ".git").exists():  # 条件判断：条件成立才执行下面缩进的代码
            return parent  # 返回结果并结束当前函数；没有值就返回 None
    return None  # 返回结果并结束当前函数；没有值就返回 None


def git_info(cwd: Path) -> dict[str, Any]:  # 定义函数 git_info：self 相当于 Java 的 this，必须写在第一个参数
    root = find_git_root(cwd)  # 给变量 root 赋值；冒号后面是类型提示，不强制检查
    if not root:  # 条件判断：条件成立才执行下面缩进的代码
        return {"is_repo": False}  # 返回结果并结束当前函数；没有值就返回 None
    branch = run_capture(["git", "rev-parse", "--abbrev-ref", "HEAD"], root)  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    status = run_capture(["git", "status", "--short"], root)  # 给变量 status 赋值；冒号后面是类型提示，不强制检查
    log = run_capture(["git", "log", "--oneline", "-5"], root)  # 给变量 log 赋值；冒号后面是类型提示，不强制检查
    return {  # 返回结果并结束当前函数；没有值就返回 None
        "is_repo": True,  # 执行一行 Python 代码
        "root": str(root),  # 执行一行 Python 代码
        "branch": branch or "detached",  # 执行一行 Python 代码
        "status": status,  # 执行一行 Python 代码
        "log": log,  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


# --------------------------------------------------------------------------
# misc
# --------------------------------------------------------------------------
def human_tokens(n: int) -> str:  # 定义函数 human_tokens：self 相当于 Java 的 this，必须写在第一个参数
    if n >= 1_000_000:  # 条件判断：条件成立才执行下面缩进的代码
        return f"{n / 1_000_000:.2f}M"  # 返回结果并结束当前函数；没有值就返回 None
    if n >= 1_000:  # 条件判断：条件成立才执行下面缩进的代码
        return f"{n / 1_000:.1f}k"  # 返回结果并结束当前函数；没有值就返回 None
    return str(n)  # 返回结果并结束当前函数；没有值就返回 None


def format_duration(seconds: float) -> str:  # 定义函数 format_duration：self 相当于 Java 的 this，必须写在第一个参数
    if seconds < 1:  # 条件判断：条件成立才执行下面缩进的代码
        return f"{seconds * 1000:.0f}ms"  # 返回结果并结束当前函数；没有值就返回 None
    if seconds < 60:  # 条件判断：条件成立才执行下面缩进的代码
        return f"{seconds:.1f}s"  # 返回结果并结束当前函数；没有值就返回 None
    minutes = int(seconds // 60)  # 给变量 minutes 赋值；冒号后面是类型提示，不强制检查
    return f"{minutes}m {int(seconds % 60)}s"  # 返回结果并结束当前函数；没有值就返回 None


def format_elapsed(seconds: float) -> str:  # 定义函数 format_elapsed：self 相当于 Java 的 this，必须写在第一个参数
    m, s = divmod(int(seconds), 60)  # 执行一行 Python 代码
    return f"{m}:{s:02d}"  # 返回结果并结束当前函数；没有值就返回 None


def safe_json_loads(text: str, default: Any = None) -> Any:  # 定义函数 safe_json_loads：self 相当于 Java 的 this，必须写在第一个参数
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        return json.loads(text)  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return default  # 返回结果并结束当前函数；没有值就返回 None


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:  # 定义函数 parse_frontmatter：self 相当于 Java 的 this，必须写在第一个参数
    """Parse the tiny YAML subset used by commands/agents files."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if not text.startswith("---"):  # 条件判断：条件成立才执行下面缩进的代码
        return {}, text  # 返回结果并结束当前函数；没有值就返回 None
    end = text.find("\n---", 3)  # 给变量 end 赋值；冒号后面是类型提示，不强制检查
    if end == -1:  # 条件判断：条件成立才执行下面缩进的代码
        return {}, text  # 返回结果并结束当前函数；没有值就返回 None
    raw = text[3:end].strip("\n")  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
    body = text[end + 4:].lstrip("\r\n")  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    meta: dict[str, Any] = {}  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
    current_key: str | None = None  # 给变量 current_key 赋值；冒号后面是类型提示，不强制检查
    for line in raw.splitlines():  # 循环遍历：依次取出序列里的每个元素
        if not line.strip() or line.strip().startswith("#"):  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if line.startswith((" ", "\t")) and current_key:  # 条件判断：条件成立才执行下面缩进的代码
            item = line.strip().lstrip("-").strip()  # 给变量 item 赋值；冒号后面是类型提示，不强制检查
            if isinstance(meta.get(current_key), list):  # 条件判断：条件成立才执行下面缩进的代码
                meta[current_key].append(_coerce(item))  # 往列表末尾追加一个元素
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if ":" not in line:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        key, _, value = line.partition(":")  # 执行一行 Python 代码
        key = key.strip()  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        value = value.strip()  # 给变量 value 赋值；冒号后面是类型提示，不强制检查
        current_key = key  # 给变量 current_key 赋值；冒号后面是类型提示，不强制检查
        if not value:  # 条件判断：条件成立才执行下面缩进的代码
            meta[key] = []  # 执行一行 Python 代码
        elif value.startswith("[") and value.endswith("]"):  # 否则如果：前面条件都不成立时，再判断这个条件
            meta[key] = [_coerce(v.strip()) for v in value[1:-1].split(",") if v.strip()]  # 执行一行 Python 代码
        else:  # 否则：上面条件都不成立时执行这里
            meta[key] = _coerce(value)  # 执行一行 Python 代码
    return meta, body  # 返回结果并结束当前函数；没有值就返回 None


def _coerce(value: str) -> Any:  # 定义函数 _coerce：self 相当于 Java 的 this，必须写在第一个参数
    lower = value.lower()  # 给变量 lower 赋值；冒号后面是类型提示，不强制检查
    if lower in ("true", "yes"):  # 条件判断：条件成立才执行下面缩进的代码
        return True  # 返回结果并结束当前函数；没有值就返回 None
    if lower in ("false", "no"):  # 条件判断：条件成立才执行下面缩进的代码
        return False  # 返回结果并结束当前函数；没有值就返回 None
    if lower in ("null", "none", "~"):  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    if re.fullmatch(r"-?\d+", value):  # 条件判断：条件成立才执行下面缩进的代码
        return int(value)  # 返回结果并结束当前函数；没有值就返回 None
    if re.fullmatch(r"-?\d+\.\d+", value):  # 条件判断：条件成立才执行下面缩进的代码
        return float(value)  # 返回结果并结束当前函数；没有值就返回 None
    if (value.startswith('"') and value.endswith('"')) or (  # 条件判断：条件成立才执行下面缩进的代码
        value.startswith("'") and value.endswith("'")  # 执行一行 Python 代码
    ):  # 执行一行 Python 代码
        return value[1:-1]  # 返回结果并结束当前函数；没有值就返回 None
    return value  # 返回结果并结束当前函数；没有值就返回 None


_MERGE_LIST_KEYS = {"hooks", "allow", "deny", "ask", "additionalDirectories"}  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用


def deep_merge(base: dict, override: dict) -> dict:  # 定义函数 deep_merge：self 相当于 Java 的 this，必须写在第一个参数
    """递归合并两层配置；权限规则和 hooks 列表是“追加去重”，不是覆盖。

    这样用户级 deny 规则不会被项目配置悄悄清掉。普通标量（如 model）才允许
    高优先级直接覆盖低优先级。
    """
    out = dict(base)  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    for key, value in (override or {}).items():  # 循环遍历：依次取出序列里的每个元素
        if isinstance(value, dict) and isinstance(out.get(key), dict):  # 条件判断：条件成立才执行下面缩进的代码
            out[key] = deep_merge(out[key], value)  # 执行一行 Python 代码
        elif isinstance(value, list) and isinstance(out.get(key), list) and key in _MERGE_LIST_KEYS:  # 否则如果：前面条件都不成立时，再判断这个条件
            merged = out[key] + value  # 给变量 merged 赋值；冒号后面是类型提示，不强制检查
            seen: set[str] = set()  # 给变量 seen 赋值；冒号后面是类型提示，不强制检查
            deduped: list = []  # 给变量 deduped 赋值；冒号后面是类型提示，不强制检查
            for item in merged:  # 循环遍历：依次取出序列里的每个元素
                marker = json.dumps(item, sort_keys=True, ensure_ascii=False)  # 把 Python 对象序列化成 JSON 字符串
                if marker in seen:  # 条件判断：条件成立才执行下面缩进的代码
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                seen.add(marker)  # 执行一行 Python 代码
                deduped.append(item)  # 往列表末尾追加一个元素
            out[key] = deduped  # 执行一行 Python 代码
        else:  # 否则：上面条件都不成立时执行这里
            out[key] = value  # 执行一行 Python 代码
    return out  # 返回结果并结束当前函数；没有值就返回 None


def load_dotenv(path: Path) -> dict[str, str]:  # 定义函数 load_dotenv：self 相当于 Java 的 this，必须写在第一个参数
    """读取 .env 文件，支持 KEY=VALUE、# 注释和可选引号。

    刻意不依赖 python-dotenv：这里的规则很简单，自己实现反而更容易控制行为。
    """
    values: dict[str, str] = {}  # 给变量 values 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        text, _, _ = read_text(path)  # 执行一行 Python 代码
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return values  # 返回结果并结束当前函数；没有值就返回 None
    for line in text.splitlines():  # 循环遍历：依次取出序列里的每个元素
        line = line.strip()  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
        if not line or line.startswith("#") or "=" not in line:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        key, _, value = line.partition("=")  # 执行一行 Python 代码
        key = key.strip().removeprefix("export ").strip()  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        value = value.strip()  # 给变量 value 赋值；冒号后面是类型提示，不强制检查
        if value[:1] in ("'", '"') and value[-1:] == value[:1]:  # 条件判断：条件成立才执行下面缩进的代码
            value = value[1:-1]  # 给变量 value 赋值；冒号后面是类型提示，不强制检查
        values[key] = value  # 执行一行 Python 代码
    return values  # 返回结果并结束当前函数；没有值就返回 None


def utc_timestamp() -> str:  # 定义函数 utc_timestamp：self 相当于 Java 的 this，必须写在第一个参数
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # 返回结果并结束当前函数；没有值就返回 None


def local_timestamp(fmt: str = "%Y-%m-%d %H:%M") -> str:  # 定义函数 local_timestamp：self 相当于 Java 的 this，必须写在第一个参数
    return time.strftime(fmt, time.localtime())  # 返回结果并结束当前函数；没有值就返回 None
