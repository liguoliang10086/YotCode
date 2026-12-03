"""项目 / 用户记忆（CLAUDE.md、YOTCODE.md）。

查找顺序：用户家目录 -> 项目根目录 -> 当前目录，逐级向上收集；
支持在记忆文件里用单独一行 `@相对路径` 导入其他文件（最多递归两层）。
TUI 里的 `#笔记` 会把内容追加到项目根目录的 CLAUDE.md。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import re  # 导入 re 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import home_dir, project_config_dir  # 从指定模块导入名称（相对导入时点号表示当前包）
from .utils import read_text  # 从指定模块导入名称（相对导入时点号表示当前包）

# 记忆文件名：CLAUDE.md 是 Claude Code 的约定（优先），YOTCODE.md 是本项目名字。
MEMORY_NAMES = ("CLAUDE.md", "YOTCODE.md")  # 给变量 MEMORY_NAMES 赋值；冒号后面是类型提示，不强制检查
MAX_FILE_BYTES = 200_000  # 给变量 MAX_FILE_BYTES 赋值；冒号后面是类型提示，不强制检查


def _read(path: Path) -> str:  # 定义函数 _read：self 相当于 Java 的 this，必须写在第一个参数
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        if path.stat().st_size > MAX_FILE_BYTES:  # 条件判断：条件成立才执行下面缩进的代码
            text, _, _ = read_text(path)  # 执行一行 Python 代码
            return text[:MAX_FILE_BYTES] + "\n... (memory file truncated)"  # 返回结果并结束当前函数；没有值就返回 None
        text, _, _ = read_text(path)  # 执行一行 Python 代码
        return text.strip()  # 返回结果并结束当前函数；没有值就返回 None
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return ""  # 返回结果并结束当前函数；没有值就返回 None


def _expand_imports(text: str, base: Path, depth: int = 0) -> str:  # 定义函数 _expand_imports：self 相当于 Java 的 this，必须写在第一个参数
    if depth > 2:  # 条件判断：条件成立才执行下面缩进的代码
        return text  # 返回结果并结束当前函数；没有值就返回 None

    def replace(match: re.Match[str]) -> str:  # 定义函数 replace：self 相当于 Java 的 this，必须写在第一个参数
        rel = match.group(1).strip()  # 给变量 rel 赋值；冒号后面是类型提示，不强制检查
        target = (base / rel).resolve()  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
        if not target.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            return match.group(0)  # 返回结果并结束当前函数；没有值就返回 None
        content = _read(target)  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        return _expand_imports(content, target.parent, depth + 1) if content else ""  # 返回结果并结束当前函数；没有值就返回 None

    return re.sub(r"(?m)^@([^\s]+)\s*$", replace, text)  # 返回结果并结束当前函数；没有值就返回 None


def expand_imports(text: str, base: Path, depth: int = 0) -> str:  # 定义函数 expand_imports：self 相当于 Java 的 this，必须写在第一个参数
    """公开版本：把单独一行的 `@相对路径` 展开成文件内容（最多递归两层）。

    记忆文件和 skill 正文都用这套导入语法，base 是相对路径的基准目录。
    """
    return _expand_imports(text, base, depth)  # 返回结果并结束当前函数；没有值就返回 None


def memory_files(cwd: Path) -> list[Path]:  # 定义函数 memory_files：self 相当于 Java 的 this，必须写在第一个参数
    cwd = Path(cwd).resolve()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    candidates: list[Path] = []  # 给变量 candidates 赋值；冒号后面是类型提示，不强制检查
    home = Path.home()  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    candidates += [  # 执行一行 Python 代码
        home_dir() / "YOTCODE.md",  # 执行一行 Python 代码
        home / ".claude" / "CLAUDE.md",  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    chain = [cwd, *cwd.parents]  # 给变量 chain 赋值；冒号后面是类型提示，不强制检查
    # Stop at the git root (inclusive) if there is one, otherwise walk to the drive root.
    git_root = None  # 给变量 git_root 赋值；冒号后面是类型提示，不强制检查
    for parent in chain:  # 循环遍历：依次取出序列里的每个元素
        if (parent / ".git").exists():  # 条件判断：条件成立才执行下面缩进的代码
            git_root = parent  # 给变量 git_root 赋值；冒号后面是类型提示，不强制检查
            break  # 跳出当前循环，不再继续
    if git_root:  # 条件判断：条件成立才执行下面缩进的代码
        chain = chain[: chain.index(git_root) + 1]  # 给变量 chain 赋值；冒号后面是类型提示，不强制检查
    for directory in reversed(chain):  # 循环遍历：依次取出序列里的每个元素
        for name in MEMORY_NAMES:  # 循环遍历：依次取出序列里的每个元素
            candidates.append(directory / name)  # 往列表末尾追加一个元素
        candidates.append(project_config_dir(directory) / "YOTCODE.md")  # 往列表末尾追加一个元素
        candidates.append(directory / ".claude" / "CLAUDE.md")  # 往列表末尾追加一个元素
    seen: set[Path] = set()  # 给变量 seen 赋值；冒号后面是类型提示，不强制检查
    out: list[Path] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    for path in candidates:  # 循环遍历：依次取出序列里的每个元素
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            resolved = path.resolve()  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if resolved in seen or not resolved.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        seen.add(resolved)  # 执行一行 Python 代码
        out.append(resolved)  # 往列表末尾追加一个元素
    return out  # 返回结果并结束当前函数；没有值就返回 None


def memory_contents(cwd: Path) -> list[tuple[Path, str]]:  # 定义函数 memory_contents：self 相当于 Java 的 this，必须写在第一个参数
    results: list[tuple[Path, str]] = []  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
    seen_text: set[str] = set()  # 给变量 seen_text 赋值；冒号后面是类型提示，不强制检查
    for path in memory_files(cwd):  # 循环遍历：依次取出序列里的每个元素
        text = _read(path)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if not text:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        text = _expand_imports(text, path.parent)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if text in seen_text:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        seen_text.add(text)  # 执行一行 Python 代码
        results.append((path, text))  # 往列表末尾追加一个元素
    return results  # 返回结果并结束当前函数；没有值就返回 None


def memory_prompt(cwd: Path) -> str:  # 定义函数 memory_prompt：self 相当于 Java 的 this，必须写在第一个参数
    entries = memory_contents(cwd)  # 给变量 entries 赋值；冒号后面是类型提示，不强制检查
    if not entries:  # 条件判断：条件成立才执行下面缩进的代码
        return ""  # 返回结果并结束当前函数；没有值就返回 None
    blocks = [  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
        "Codebase and user instructions are shown below. These instructions "  # 执行一行 Python 代码
        "OVERRIDE any default behavior and you MUST follow them exactly.",  # 执行一行 Python 代码
        "",  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    for path, text in entries:  # 循环遍历：依次取出序列里的每个元素
        blocks.append(f"## Memory: {path}\n{text}")  # 往列表末尾追加一个元素
    return "\n\n".join(blocks)  # 返回结果并结束当前函数；没有值就返回 None


def memory_summary(cwd: Path) -> str:  # 定义函数 memory_summary：self 相当于 Java 的 this，必须写在第一个参数
    entries = memory_contents(cwd)  # 给变量 entries 赋值；冒号后面是类型提示，不强制检查
    if not entries:  # 条件判断：条件成立才执行下面缩进的代码
        return "No CLAUDE.md / YOTCODE.md memory files found."  # 返回结果并结束当前函数；没有值就返回 None
    lines = [f"Memory files ({len(entries)}):"]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    for path, text in entries:  # 循环遍历：依次取出序列里的每个元素
        lines.append(f"  - {path}  ({len(text.splitlines())} lines)")  # 往列表末尾追加一个元素
    return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None


def append_memory(cwd: Path, note: str) -> Path:  # 定义函数 append_memory：self 相当于 Java 的 this，必须写在第一个参数
    target = Path(cwd) / "CLAUDE.md"  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    existing = ""  # 给变量 existing 赋值；冒号后面是类型提示，不强制检查
    if target.is_file():  # 条件判断：条件成立才执行下面缩进的代码
        existing, _, _ = read_text(target)  # 执行一行 Python 代码
    prefix = "" if not existing else ("" if existing.endswith("\n") else "\n")  # 给变量 prefix 赋值；冒号后面是类型提示，不强制检查
    block = f"{prefix}\n## Notes\n- {note.strip()}\n"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    with open(target, "w", encoding="utf-8", newline="\n") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        fh.write(existing + block)  # 执行一行 Python 代码
    return target  # 返回结果并结束当前函数；没有值就返回 None
