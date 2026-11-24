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
"""
from __future__ import annotations

import os
from pathlib import Path

# 测试专用环境变量：设置后只把检测到的 Scripts 目录写进指定文件，
# 不真的改注册表，方便在隔离环境里验证引导逻辑而不污染真实用户 PATH。
_PROBE_ENV = "YOTCODE_BOOT_PROBE"


def _scripts_dir() -> Path:
    """返回当前 Python 环境安装 console script 的目录（pip 装 yot 的地方）。"""
    import sysconfig
    try:
        path = sysconfig.get_path("scripts")
        if path:
            return Path(path)
    except Exception:
        pass
    import sys
    return Path(sys.executable).parent


def _has_launcher(scripts: Path) -> bool:
    """确认这个目录里真的装了 yot，避免误改别的 Python 环境的 PATH。"""
    return (scripts / "yot.exe").exists() or (scripts / "yot").exists()


# 两个命令行入口都要能直接用，缺一个都不算配置完成。
_SHIM_NAMES = ("yot", "yotcode")


def _is_user_dir(path: Path) -> bool:
    """只允许用户目录下的 PATH 条目被写入转发脚本，绝不碰系统目录。"""
    try:
        resolved = path.resolve()
        roots = [Path.home().resolve()]
        for env_name in ("LOCALAPPDATA", "APPDATA"):
            value = os.environ.get(env_name)
            if value:
                roots.append(Path(value).resolve())
        return any(resolved == root or root in resolved.parents for root in roots)
    except OSError:
        return False


def _shim_dirs(exclude: Path) -> list[Path]:
    """从当前 PATH 中挑出可以安全放置转发脚本的用户目录。"""
    result: list[Path] = []
    seen: set[Path] = set()
    try:
        excluded = exclude.resolve()
    except OSError:
        excluded = exclude
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry:
            continue
        try:
            directory = Path(entry).expanduser()
            if not directory.is_absolute() or not directory.is_dir():
                continue
            resolved = directory.resolve()
            if resolved == excluded or resolved in seen or not _is_user_dir(directory):
                continue
            # pip 构建隔离环境的临时 Scripts 也可能在用户 Temp 下，别把脚本写进去。
            if "pip-build-env" in str(directory).lower():
                continue
            seen.add(resolved)
            result.append(directory)
        except OSError:
            continue
    return result


def _shim_text(name: str, scripts: Path) -> str:
    """生成转发脚本：直接调用 pip 安装的真实 launcher。"""
    executable = scripts / (f"{name}.exe" if os.name == "nt" else name)
    if os.name == "nt":
        # 用 .cmd 而不是 .exe：无需管理员权限，也不会覆盖 pip 装的启动器。
        return f'@echo off\r\n"{executable}" %*\r\n'
    return f'#!/bin/sh\nexec "{executable}" "$@"\n'


def ensure_command_shims(scripts: Path, require_launcher: bool = True) -> list[Path]:
    """在已有 PATH 的用户目录里放 yot / yotcode 转发脚本。

    Windows 下子进程改不了父终端的环境变量：只写注册表的话，用户敲完 pip
    install 的**当前窗口**依然找不到命令。这些转发脚本放进当前 PATH 中已存在
    的用户目录（典型是 %LOCALAPPDATA%\\Microsoft\\WindowsApps），安装命令一返回
    就能直接敲 yot。注册表 PATH 仍然照常写入，保证换环境后也长期可用。

    require_launcher=False 供 pip 构建阶段使用：那时 yot.exe 还没被复制进
    Scripts，但目录已经确定，可以先放好转发脚本。
    """
    if require_launcher and not _has_launcher(scripts):
        return []
    created: list[Path] = []
    for directory in _shim_dirs(scripts):
        written = False
        for name in _SHIM_NAMES:
            target = directory / (f"{name}.cmd" if os.name == "nt" else name)
            text = _shim_text(name, scripts)
            try:
                if (
                    target.exists()
                    and target.read_bytes().decode("utf-8", errors="replace") == text
                ):
                    written = True
                    continue
                # newline="" 防止 Windows 把 \r\n 再翻译成 \r\r\n / \n。
                with target.open("w", encoding="utf-8", newline="") as fh:
                    fh.write(text)
                if os.name != "nt":
                    target.chmod(0o755)
                written = True
            except OSError:
                break
        if written:
            created.append(directory)
    return created


def add_user_path(directory: Path) -> bool:
    """把目录写进用户级 PATH（幂等），返回本次是否真的写入。

    Windows 写注册表 HKCU\\Environment 并广播；类 Unix 追加到 shell 启动文件。
    这是公开 API：既被 .pth 引导（ensure_path）调用，也被 setup.py 在构建阶段
    调用，保证两条路径行为一致。任何异常都向外抛，由调用方决定如何处理。
    """
    dir_str = str(directory)
    if os.name == "nt":
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ)
        try:
            try:
                current, _ = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                current = ""
        finally:
            winreg.CloseKey(key)

        parts = [p for p in current.split(";") if p]
        if any(p.lower().rstrip("\\/") == dir_str.lower().rstrip("\\/") for p in parts):
            return False  # 已存在，幂等返回

        parts.append(dir_str)
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE)
        try:
            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(parts))
        finally:
            winreg.CloseKey(key)

        # 广播环境变量变更：新开的终端会立即看到（已开着的窗口仍需重开）。
        try:
            import ctypes
            result = ctypes.c_ulong()
            ctypes.windll.user32.SendMessageTimeoutW(
                0xFFFF, 0x001A, 0, "Environment",
                0x0002, 5000, ctypes.byref(result),
            )
        except Exception:
            pass
        return True

    # 类 Unix：追加到 shell 启动文件。
    shell = os.environ.get("SHELL", "")
    home = Path.home()
    if "zsh" in shell:
        rc = home / ".zshrc"
    elif "bash" in shell:
        rc = home / ".bashrc"
    else:
        rc = home / ".profile"
    line = f'export PATH="{dir_str}:$PATH"  # YotCode CLI'
    try:
        text = rc.read_text(encoding="utf-8", errors="ignore") if rc.exists() else ""
        if "YotCode CLI" in text and dir_str in text:
            return False
        with rc.open("a", encoding="utf-8") as fh:
            fh.write("\n" + line + "\n")
        return True
    except OSError:
        return False


def ensure_path() -> None:
    """在 Python 启动时被调用：如需要则自动把 yot 所在目录加入用户 PATH。"""
    try:
        scripts = _scripts_dir()
        if not _has_launcher(scripts):
            return

        probe = os.environ.get(_PROBE_ENV)
        if probe:
            # 测试模式：不碰注册表，只记录检测到的目录。
            Path(probe).write_text(str(scripts), encoding="utf-8")
            return

        add_user_path(scripts)
        # 顺手补上当前 PATH 里的转发脚本：老版本安装过的用户只要运行过一次
        # python，就能在当前终端直接用 yot，不必手工配环境变量。
        ensure_command_shims(scripts)
    except Exception:
        # .pth 在解释器启动早期执行，任何异常都必须吞掉。
        pass


# 被 .pth 导入时立即执行一次。
ensure_path()
