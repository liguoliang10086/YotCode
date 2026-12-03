"""安装后自动配置 PATH 的引导模块（由 site-packages 里的 .pth 在 Python 启动时导入）。

为什么需要它
------------
pip 安装命令行工具时，会把 ``yot.exe`` / ``yot`` 放进当前 Python 环境的
Scripts 目录，但**不会**把这个目录加入系统 PATH。于是用户安装完敲 ``yot``
会提示"不是内部或外部命令"。而 PATH 没配时用户又敲不出 ``yot --setup-path``，
形成死锁——必须有一种"不依赖用户先运行 yot"的自动配置方式。

pip 本身没有标准的"安装后脚本"钩子，但 Python 的 ``.pth`` 文件提供了等价能力：
放在 site-packages 里的 ``.pth``，会在每次 Python 解释器启动时被 ``site`` 模块
执行。我们借此让下面这段代码在用户机器上运行一次，把 Scripts 目录写进用户级
PATH。写完即幂等，之后每次启动读一下注册表发现已存在就直接返回。

设计原则
--------
* **幂等**：注册表里已有该目录就不再写入。
* **安全**：只有当 Scripts 目录里确实存在 yot launcher 时才动手，避免构建隔离
  环境或其他无关的 Python 环境被误写入 PATH。
* **静默**：绝不 print —— .pth 在 Python 启动早期执行，任何输出都会污染 pip、
  python 等命令的标准输出。
* **容错**：所有异常都吞掉，绝不能因为 PATH 配置失败导致 Python 无法启动。

Java 背景速览（本文件常见写法）
--------------------------------
* ``os.name == "nt"``：字符串比较判断操作系统，"nt" 就是 Windows。
* ``Path(...)``：路径对象；``/`` 被重载成“拼接路径”，类似 Java 的 Paths.get(a, b)。
* ``os.environ.get("名字")``：读环境变量，等价于 Java 的 System.getenv("名字")。
* ``f"字符串{变量}"``：f-string，把变量值嵌进字符串，等价于 Java 的 "..." + var
  或 String.format，但更简洁。
* ``list[Path]`` / ``set[Path]``：类型提示，表示“元素是 Path 的列表/集合”，
  类似 Java 的 List<Path> / Set<Path>；Python 运行时不强制检查。
* ``try/except Exception: pass``：Java 的 try/catch 后什么都不做。
* ``with winreg.OpenKey(...) as key:``：上下文管理器，离开 with 自动关掉资源，
  类似 Java 的 try-with-resources。
* ``winreg`` 是 Windows 注册表 API；``ctypes`` 用来调用系统 DLL，广播环境变量变更。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import os  # 导入 os 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

# 测试专用环境变量：设置后只把检测到的 Scripts 目录写进指定文件，
# 不真的改注册表，方便在隔离环境里验证引导逻辑而不污染真实用户 PATH。
_PROBE_ENV = "YOTCODE_BOOT_PROBE"  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用


def _scripts_dir() -> Path:  # 定义函数 _scripts_dir：self 相当于 Java 的 this，必须写在第一个参数
    """返回当前 Python 环境安装 console script 的目录（pip 装 yot 的地方）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    import sysconfig  # 导入 sysconfig 模块，之后可以用 模块名.功能 调用
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        path = sysconfig.get_path("scripts")  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
        if path:  # 条件判断：条件成立才执行下面缩进的代码
            return Path(path)  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 空语句：什么都不做，仅用于占位保证语法完整
    import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
    return Path(sys.executable).parent  # 返回结果并结束当前函数；没有值就返回 None


def _has_launcher(scripts: Path) -> bool:  # 定义函数 _has_launcher：self 相当于 Java 的 this，必须写在第一个参数
    """确认这个目录里真的装了 yot，避免误改别的 Python 环境的 PATH。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    return (scripts / "yot.exe").exists() or (scripts / "yot").exists()  # 返回结果并结束当前函数；没有值就返回 None


# 两个命令行入口都要能直接用，缺一个都不算配置完成。
_SHIM_NAMES = ("yot", "yotcode")  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用


def _is_user_dir(path: Path) -> bool:  # 定义函数 _is_user_dir：self 相当于 Java 的 this，必须写在第一个参数
    """只允许用户目录下的 PATH 条目被写入转发脚本，绝不碰系统目录。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        resolved = path.resolve()  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
        roots = [Path.home().resolve()]  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
        for env_name in ("LOCALAPPDATA", "APPDATA"):  # 循环遍历：依次取出序列里的每个元素
            value = os.environ.get(env_name)  # 读取环境变量，不存在时返回 None 或默认值
            if value:  # 条件判断：条件成立才执行下面缩进的代码
                roots.append(Path(value).resolve())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        return any(resolved == root or root in resolved.parents for root in roots)  # 返回结果并结束当前函数；没有值就返回 None
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return False  # 返回结果并结束当前函数；没有值就返回 None


def _shim_dirs(exclude: Path) -> list[Path]:  # 定义函数 _shim_dirs：self 相当于 Java 的 this，必须写在第一个参数
    """从当前 PATH 中挑出可以安全放置转发脚本的用户目录。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    result: list[Path] = []  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    seen: set[Path] = set()  # 给变量 seen 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        excluded = exclude.resolve()  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        excluded = exclude  # 给变量 excluded 赋值；冒号后面是类型提示，不强制检查
    for entry in os.environ.get("PATH", "").split(os.pathsep):  # 循环遍历：依次取出序列里的每个元素
        if not entry:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            directory = Path(entry).expanduser()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
            if not directory.is_absolute() or not directory.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            resolved = directory.resolve()  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
            if resolved == excluded or resolved in seen or not _is_user_dir(directory):  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            # pip 构建隔离环境的临时 Scripts 也可能在用户 Temp 下，别把脚本写进去。
            if "pip-build-env" in str(directory).lower():  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            seen.add(resolved)  # 执行一行 Python 代码
            result.append(directory)  # 往列表末尾追加一个元素
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
    return result  # 返回结果并结束当前函数；没有值就返回 None


def _shim_text(name: str, scripts: Path) -> str:  # 定义函数 _shim_text：self 相当于 Java 的 this，必须写在第一个参数
    """生成转发脚本：直接调用 pip 安装的真实 launcher。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    executable = scripts / (f"{name}.exe" if os.name == "nt" else name)  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    if os.name == "nt":  # 条件判断：条件成立才执行下面缩进的代码
        # 用 .cmd 而不是 .exe：无需管理员权限，也不会覆盖 pip 装的启动器。
        return f'@echo off\r\n"{executable}" %*\r\n'  # 返回结果并结束当前函数；没有值就返回 None
    return f'#!/bin/sh\nexec "{executable}" "$@"\n'  # 返回结果并结束当前函数；没有值就返回 None


def ensure_command_shims(scripts: Path, require_launcher: bool = True) -> list[Path]:  # 定义函数 ensure_command_shims：self 相当于 Java 的 this，必须写在第一个参数
    """在已有 PATH 的用户目录里放 yot / yotcode 转发脚本。

    Windows 下子进程改不了父终端的环境变量：只写注册表的话，用户敲完 pip
    install 的**当前窗口**依然找不到命令。这些转发脚本放进当前 PATH 中已存在
    的用户目录（典型是 %LOCALAPPDATA%\\Microsoft\\WindowsApps），安装命令一返回
    就能直接敲 yot。注册表 PATH 仍然照常写入，保证换环境后也长期可用。

    require_launcher=False 供 pip 构建阶段使用：那时 yot.exe 还没被复制进
    Scripts，但目录已经确定，可以先放好转发脚本。
    """
    if require_launcher and not _has_launcher(scripts):  # 条件判断：条件成立才执行下面缩进的代码
        return []  # 返回结果并结束当前函数；没有值就返回 None
    created: list[Path] = []  # 给变量 created 赋值；冒号后面是类型提示，不强制检查
    for directory in _shim_dirs(scripts):  # 循环遍历：依次取出序列里的每个元素
        written = False  # 给变量 written 赋值；冒号后面是类型提示，不强制检查
        for name in _SHIM_NAMES:  # 循环遍历：依次取出序列里的每个元素
            target = directory / (f"{name}.cmd" if os.name == "nt" else name)  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            text = _shim_text(name, scripts)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                if (  # 条件判断：条件成立才执行下面缩进的代码
                    target.exists()  # 判断文件或目录是否存在
                    and target.read_bytes().decode("utf-8", errors="replace") == text  # 执行一行 Python 代码
                ):  # 执行一行 Python 代码
                    written = True  # 给变量 written 赋值；冒号后面是类型提示，不强制检查
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                # newline="" 防止 Windows 把 \r\n 再翻译成 \r\r\n / \n。
                with target.open("w", encoding="utf-8", newline="") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                    fh.write(text)  # 执行一行 Python 代码
                if os.name != "nt":  # 条件判断：条件成立才执行下面缩进的代码
                    target.chmod(0o755)  # 执行一行 Python 代码
                written = True  # 给变量 written 赋值；冒号后面是类型提示，不强制检查
            except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                break  # 跳出当前循环，不再继续
        if written:  # 条件判断：条件成立才执行下面缩进的代码
            created.append(directory)  # 往列表末尾追加一个元素
    return created  # 返回结果并结束当前函数；没有值就返回 None


def add_user_path(directory: Path) -> bool:  # 定义函数 add_user_path：self 相当于 Java 的 this，必须写在第一个参数
    """把目录写进用户级 PATH（幂等），返回本次是否真的写入。

    Windows 写注册表 HKCU\\Environment 并广播；类 Unix 追加到 shell 启动文件。
    这是公开 API：既被 .pth 引导（ensure_path）调用，也被 setup.py 在构建阶段
    调用，保证两条路径行为一致。任何异常都向外抛，由调用方决定如何处理。
    """
    dir_str = str(directory)  # 给变量 dir_str 赋值；冒号后面是类型提示，不强制检查
    if os.name == "nt":  # 条件判断：条件成立才执行下面缩进的代码
        import winreg  # 导入 winreg 模块，之后可以用 模块名.功能 调用

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ)  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                current, _ = winreg.QueryValueEx(key, "Path")  # 执行一行 Python 代码
            except FileNotFoundError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                current = ""  # 给变量 current 赋值；冒号后面是类型提示，不强制检查
        finally:  # finally 块：无论是否发生异常，最后都会执行
            winreg.CloseKey(key)  # 执行一行 Python 代码

        parts = [p for p in current.split(";") if p]  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
        if any(p.lower().rstrip("\\/") == dir_str.lower().rstrip("\\/") for p in parts):  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 已存在，幂等返回

        parts.append(dir_str)  # 往列表末尾追加一个元素
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE)  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(parts))  # 执行一行 Python 代码
        finally:  # finally 块：无论是否发生异常，最后都会执行
            winreg.CloseKey(key)  # 执行一行 Python 代码

        # 广播环境变量变更：新开的终端会立即看到（已开着的窗口仍需重开）。
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            import ctypes  # 导入 ctypes 模块，之后可以用 模块名.功能 调用
            result = ctypes.c_ulong()  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
            ctypes.windll.user32.SendMessageTimeoutW(  # 执行一行 Python 代码
                0xFFFF, 0x001A, 0, "Environment",  # 执行一行 Python 代码
                0x0002, 5000, ctypes.byref(result),  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
        return True  # 返回结果并结束当前函数；没有值就返回 None

    # 类 Unix：追加到 shell 启动文件。
    shell = os.environ.get("SHELL", "")  # 读取环境变量，不存在时返回 None 或默认值
    home = Path.home()  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    if "zsh" in shell:  # 条件判断：条件成立才执行下面缩进的代码
        rc = home / ".zshrc"  # 给变量 rc 赋值；冒号后面是类型提示，不强制检查
    elif "bash" in shell:  # 否则如果：前面条件都不成立时，再判断这个条件
        rc = home / ".bashrc"  # 给变量 rc 赋值；冒号后面是类型提示，不强制检查
    else:  # 否则：上面条件都不成立时执行这里
        rc = home / ".profile"  # 给变量 rc 赋值；冒号后面是类型提示，不强制检查
    line = f'export PATH="{dir_str}:$PATH"  # YotCode CLI'  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        text = rc.read_text(encoding="utf-8", errors="ignore") if rc.exists() else ""  # 从文件读取文本
        if "YotCode CLI" in text and dir_str in text:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        with rc.open("a", encoding="utf-8") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            fh.write("\n" + line + "\n")  # 执行一行 Python 代码
        return True  # 返回结果并结束当前函数；没有值就返回 None
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return False  # 返回结果并结束当前函数；没有值就返回 None


def ensure_path() -> None:  # 定义函数 ensure_path：self 相当于 Java 的 this，必须写在第一个参数
    """在 Python 启动时被调用：如需要则自动把 yot 所在目录加入用户 PATH。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        scripts = _scripts_dir()  # 给变量 scripts 赋值；冒号后面是类型提示，不强制检查
        if not _has_launcher(scripts):  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None

        probe = os.environ.get(_PROBE_ENV)  # 读取环境变量，不存在时返回 None 或默认值
        if probe:  # 条件判断：条件成立才执行下面缩进的代码
            # 测试模式：不碰注册表，只记录检测到的目录。
            Path(probe).write_text(str(scripts), encoding="utf-8")  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
            return  # 返回结果并结束当前函数；没有值就返回 None

        add_user_path(scripts)  # 执行一行 Python 代码
        # 顺手补上当前 PATH 里的转发脚本：老版本安装过的用户只要运行过一次
        # python，就能在当前终端直接用 yot，不必手工配环境变量。
        ensure_command_shims(scripts)  # 执行一行 Python 代码
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        # .pth 在解释器启动早期执行，任何异常都必须吞掉。
        pass  # 空语句：什么都不做，仅用于占位保证语法完整


# 被 .pth 导入时立即执行一次。
ensure_path()  # 执行一行 Python 代码
