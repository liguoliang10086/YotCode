"""文件系统工具：Read / Write / Edit / MultiEdit / LS / Glob / Grep。

几个容易踩坑的细节：
  * 路径通过 ctx.resolve() 展开 ~ 和相对路径，最终以当前 cwd 为基准；
  * Read 会检测编码与 BOM，按 `cat -n` 风格返回行号，并拒绝明显二进制文件；
  * Edit 要求 old_string 精确且唯一，避免模型“猜”错位置改坏文件；
  * 写入时保留原文件的编码、BOM 和换行风格（CRLF/LF）；
  * 遍历目录时跳过 .git、node_modules、.venv 等大目录。

小白导读：
  这一组工具就是 AI 的“手”：读文件、写文件、改文件、列目录、搜文件、搜内容。
  Edit 要求 old_string 唯一，是为了不让模型猜错位置；写入时保留原编码和换行，
  是为了不把 Windows 的 CRLF 文件改成 LF 导致整个文件 diff 爆炸。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import base64  # 导入 base64 模块，之后可以用 模块名.功能 调用
import fnmatch  # 导入 fnmatch 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import re  # 导入 re 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
import subprocess  # 导入 subprocess 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..types import ImageBlock, TextBlock  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..utils import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    IMAGE_EXTS,  # 执行一行 Python 代码
    detect_newline,  # 执行一行 Python 代码
    display_path,  # 执行一行 Python 代码
    format_size,  # 执行一行 Python 代码
    is_probably_binary,  # 执行一行 Python 代码
    read_text,  # 执行一行 Python 代码
    truncate_middle,  # 执行一行 Python 代码
    which,  # 执行一行 Python 代码
    write_text,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）

IGNORED_DIRS = {  # 给变量 IGNORED_DIRS 赋值；冒号后面是类型提示，不强制检查
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",  # 执行一行 Python 代码
    "env", ".env", ".idea", ".vscode", ".mypy_cache", ".pytest_cache",  # 执行一行 Python 代码
    ".ruff_cache", ".next", ".nuxt", "dist", "build", "target", "vendor",  # 执行一行 Python 代码
    ".tox", ".gradle", ".cache", "coverage", "htmlcov", ".svelte-kit",  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

TYPE_GLOBS = {  # 给变量 TYPE_GLOBS 赋值；冒号后面是类型提示，不强制检查
    "py": "*.py", "python": "*.py", "js": "*.js", "jsx": "*.jsx",  # 执行一行 Python 代码
    "ts": "*.ts", "tsx": "*.tsx", "rust": "*.rs", "go": "*.go",  # 执行一行 Python 代码
    "java": "*.java", "kotlin": "*.kt", "c": "*.c", "h": "*.h",  # 执行一行 Python 代码
    "cpp": "*.cpp", "cxx": "*.cc", "cs": "*.cs", "rb": "*.rb",  # 执行一行 Python 代码
    "php": "*.php", "swift": "*.swift", "md": "*.md", "json": "*.json",  # 执行一行 Python 代码
    "yaml": "*.yaml", "yml": "*.yml", "toml": "*.toml", "html": "*.html",  # 执行一行 Python 代码
    "css": "*.css", "scss": "*.scss", "sh": "*.sh", "sql": "*.sql",  # 执行一行 Python 代码
    "vue": "*.vue", "svelte": "*.svelte", "lua": "*.lua", "r": "*.r",  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _glob_to_regex(pattern: str) -> re.Pattern[str]:  # 定义函数 _glob_to_regex：self 相当于 Java 的 this，必须写在第一个参数
    pattern = pattern.replace("\\", "/")  # 给变量 pattern 赋值；冒号后面是类型提示，不强制检查
    out = ["^"]  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    i = 0  # 给变量 i 赋值；冒号后面是类型提示，不强制检查
    while i < len(pattern):  # 循环：只要条件成立就反复执行
        if pattern.startswith("**/", i):  # 条件判断：条件成立才执行下面缩进的代码
            out.append("(?:.*/)?")  # 往列表末尾追加一个元素
            i += 3  # 执行一行 Python 代码
        elif pattern.startswith("**", i):  # 否则如果：前面条件都不成立时，再判断这个条件
            out.append(".*")  # 往列表末尾追加一个元素
            i += 2  # 执行一行 Python 代码
        elif pattern[i] == "*":  # 否则如果：前面条件都不成立时，再判断这个条件
            out.append("[^/]*")  # 往列表末尾追加一个元素
            i += 1  # 执行一行 Python 代码
        elif pattern[i] == "?":  # 否则如果：前面条件都不成立时，再判断这个条件
            out.append("[^/]")  # 往列表末尾追加一个元素
            i += 1  # 执行一行 Python 代码
        else:  # 否则：上面条件都不成立时执行这里
            out.append(re.escape(pattern[i]))  # 往列表末尾追加一个元素
            i += 1  # 执行一行 Python 代码
    out.append("$")  # 往列表末尾追加一个元素
    return re.compile("".join(out))  # 返回结果并结束当前函数；没有值就返回 None


def _walk_files(base: Path, ignore: list[str] | None = None,  # 定义函数 _walk_files：self 相当于 Java 的 this，必须写在第一个参数
                max_files: int = 20000) -> list[Path]:  # 给变量 max_files 赋值；冒号后面是类型提示，不强制检查
    base = Path(base)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    if base.is_file():  # 条件判断：条件成立才执行下面缩进的代码
        return [base]  # 返回结果并结束当前函数；没有值就返回 None
    ignored = set(IGNORED_DIRS) | {i.strip("/\\") for i in (ignore or []) if i}  # 给变量 ignored 赋值；冒号后面是类型提示，不强制检查
    found: list[Path] = []  # 给变量 found 赋值；冒号后面是类型提示，不强制检查
    for root, dirs, files in os.walk(base):  # 循环遍历：依次取出序列里的每个元素
        dirs[:] = [d for d in dirs if d not in ignored and not d.startswith(".") or d in (".claude", ".yotcode", ".github")]  # 执行一行 Python 代码
        for name in files:  # 循环遍历：依次取出序列里的每个元素
            found.append(Path(root) / name)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
            if len(found) >= max_files:  # 条件判断：条件成立才执行下面缩进的代码
                return found  # 返回结果并结束当前函数；没有值就返回 None
    return found  # 返回结果并结束当前函数；没有值就返回 None


# --------------------------------------------------------------------------
# Read
# --------------------------------------------------------------------------
class ReadTool(Tool):  # 定义类 ReadTool，继承 Tool
    name = "Read"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    # 读文件互不干扰，可以和同一轮里的其它读操作并发执行
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Read a file from the local filesystem, with line numbers (`cat -n` style). "  # 执行一行 Python 代码
        "Use offset/limit for large files. Prefer this over `cat` in Bash."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "file_path": {"type": "string", "description": "Absolute or relative path to the file."},  # 执行一行 Python 代码
            "offset": {"type": "integer", "description": "1-based line number to start from."},  # 执行一行 Python 代码
            "limit": {"type": "integer", "description": "Maximum number of lines to read (default 2000)."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["file_path"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return display_path(Path(str(data.get("file_path", ""))), Path.cwd()) if data.get("file_path") else ""  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        raw = str(data.get("file_path") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not raw:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("file_path is required")  # 返回结果并结束当前函数；没有值就返回 None
        path = ctx.resolve(raw)  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
        if not path.exists():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"File does not exist: {path}")  # 返回结果并结束当前函数；没有值就返回 None
        if path.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"Illegal operation: {path} is a directory. Use LS instead.")  # 返回结果并结束当前函数；没有值就返回 None
        suffix = path.suffix.lower()  # 给变量 suffix 赋值；冒号后面是类型提示，不强制检查
        if suffix in IMAGE_EXTS:  # 条件判断：条件成立才执行下面缩进的代码
            size = path.stat().st_size  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
            if size > 5 * 1024 * 1024:  # 条件判断：条件成立才执行下面缩进的代码
                return self.error(f"Image too large ({format_size(size)}); limit is 5MB.")  # 返回结果并结束当前函数；没有值就返回 None
            provider = getattr(ctx.agent, "provider", None)  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
            if provider is not None and getattr(provider, "supports_images", False):  # 条件判断：条件成立才执行下面缩进的代码
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")  # 给变量 encoded 赋值；冒号后面是类型提示，不强制检查
                return ToolResult(  # 返回结果并结束当前函数；没有值就返回 None
                    [  # 执行一行 Python 代码
                        TextBlock(f"Image: {path} ({IMAGE_EXTS[suffix]}, {format_size(size)})"),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                        ImageBlock(IMAGE_EXTS[suffix], encoded),  # 执行一行 Python 代码
                    ],  # 执行一行 Python 代码
                    meta={"path": str(path), "image": True},  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                f"{path} is an image and the current model does not accept image input."  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if is_probably_binary(path):  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                f"Cannot read binary file: {path} ({format_size(path.stat().st_size)})."  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

        offset = max(1, int(data.get("offset") or 1))  # 安全读取字典的值：键不存在时返回默认值而不报错
        limit = int(data.get("limit") or 2000)  # 安全读取字典的值：键不存在时返回默认值而不报错
        limit = max(1, min(limit, 20000))  # 给变量 limit 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            text, _, _ = read_text(path)  # 执行一行 Python 代码
        except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Could not read {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None

        all_lines = text.splitlines()  # 给变量 all_lines 赋值；冒号后面是类型提示，不强制检查
        total = len(all_lines)  # 给变量 total 赋值；冒号后面是类型提示，不强制检查
        if offset > total and total > 0:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"offset {offset} is beyond end of file ({total} lines)")  # 返回结果并结束当前函数；没有值就返回 None
        chunk = all_lines[offset - 1: offset - 1 + limit]  # 给变量 chunk 赋值；冒号后面是类型提示，不强制检查
        rendered = []  # 给变量 rendered 赋值；冒号后面是类型提示，不强制检查
        for i, line in enumerate(chunk, start=offset):  # 循环遍历：依次取出序列里的每个元素
            if len(line) > 2000:  # 条件判断：条件成立才执行下面缩进的代码
                line = line[:2000] + " … [line truncated]"  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
            rendered.append(f"{i:>6}\t{line}")  # 往列表末尾追加一个元素
        if not rendered and total == 0:  # 条件判断：条件成立才执行下面缩进的代码
            body = "(file is empty)"  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            body = "\n".join(rendered)  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        remaining = total - (offset - 1 + len(chunk))  # 给变量 remaining 赋值；冒号后面是类型提示，不强制检查
        header = f"{display_path(path, ctx.cwd)} ({total} lines)"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if remaining > 0:  # 条件判断：条件成立才执行下面缩进的代码
            body += f"\n\n... ({remaining} more lines, use offset={offset + len(chunk)} to continue)"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return ToolResult(f"{header}\n{body}", meta={"path": str(path), "lines": total})  # 返回结果并结束当前函数；没有值就返回 None


# --------------------------------------------------------------------------
# Write
# --------------------------------------------------------------------------
class WriteTool(Tool):  # 定义类 WriteTool，继承 Tool
    name = "Write"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Writes a file to the local filesystem, overwriting it if it exists and "  # 执行一行 Python 代码
        "creating parent directories as needed. Prefer Edit for modifying existing "  # 执行一行 Python 代码
        "files; use Write for brand new files or complete rewrites. You MUST read a "  # 执行一行 Python 代码
        "file before overwriting it unless you just created it."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "file_path": {"type": "string", "description": "Absolute or relative path to write."},  # 执行一行 Python 代码
            "content": {"type": "string", "description": "The complete file content."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["file_path", "content"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("file_path") or "")  # 返回结果并结束当前函数；没有值就返回 None

    def touched_paths(self, data: dict[str, Any], ctx: ToolContext) -> list[Path]:  # 定义函数 touched_paths：self 相当于 Java 的 this，必须写在第一个参数
        """Write 会覆盖这个文件 → 改动前留个检查点。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        return [ctx.resolve(str(data.get("file_path") or ""))]  # 返回结果并结束当前函数；没有值就返回 None

    def get_diff(self, data: dict[str, Any], ctx: ToolContext) -> tuple[str, str, str] | None:  # 定义函数 get_diff：self 相当于 Java 的 this，必须写在第一个参数
        path = ctx.resolve(str(data.get("file_path") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
        before = ""  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
        if path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                before, _, _ = read_text(path)  # 执行一行 Python 代码
            except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                before = ""  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
        return str(path), before, str(data.get("content") or "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        path = ctx.resolve(str(data.get("file_path") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
        content = data.get("content")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if content is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("content is required")  # 返回结果并结束当前函数；没有值就返回 None
        content = str(content)  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        if path.exists() and path.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"{path} is a directory")  # 返回结果并结束当前函数；没有值就返回 None
        existed = path.exists()  # 判断文件或目录是否存在
        encoding, bom, newline = "utf-8", False, None  # 执行一行 Python 代码
        if existed:  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                before, encoding, bom = read_text(path)  # 执行一行 Python 代码
                newline = detect_newline(before)  # 给变量 newline 赋值；冒号后面是类型提示，不强制检查
                if before == content:  # 条件判断：条件成立才执行下面缩进的代码
                    return self.error(f"No changes made to {path}: the content is identical.")  # 返回结果并结束当前函数；没有值就返回 None
                if "\r\n" not in content and newline == "\r\n":  # 条件判断：条件成立才执行下面缩进的代码
                    content = content.replace("\r\n", "\n").replace("\n", "\r\n")  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
                if "\r\n" in content and newline == "\n":  # 条件判断：条件成立才执行下面缩进的代码
                    content = content.replace("\r\n", "\n")  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
            except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                return self.error(f"Could not read existing file {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            write_text(path, content, encoding=encoding, bom=bom)  # 执行一行 Python 代码
        except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Could not write {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        lines = content.count("\n") + 1  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        verb = "updated" if existed else "created"  # 给变量 verb 赋值；冒号后面是类型提示，不强制检查
        return self.ok(  # 返回结果并结束当前函数；没有值就返回 None
            f"File {verb} successfully: {path} ({lines} lines, {format_size(len(content.encode('utf-8')))})",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            path=str(path), created=not existed,  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


# --------------------------------------------------------------------------
# Edit
# --------------------------------------------------------------------------
def _apply_edit(text: str, old: str, new: str, replace_all: bool) -> tuple[str | None, str | None]:  # 定义函数 _apply_edit：self 相当于 Java 的 this，必须写在第一个参数
    """执行精确字符串替换；返回 (新内容, 错误信息)。

    故意不提供“模糊匹配”：模型必须先 Read 文件，再给出足够上下文，
    否则一次错误替换可能悄悄破坏代码。
    """
    if old == "":  # 条件判断：条件成立才执行下面缩进的代码
        return None, "old_string cannot be empty -- use Write to create or replace a file"  # 返回结果并结束当前函数；没有值就返回 None
    count = text.count(old)  # 给变量 count 赋值；冒号后面是类型提示，不强制检查
    if count == 0:  # 条件判断：条件成立才执行下面缩进的代码
        return None, "old_string not found in the file. Re-read the file and match the text exactly, including whitespace/indentation."  # 返回结果并结束当前函数；没有值就返回 None
    if count > 1 and not replace_all:  # 条件判断：条件成立才执行下面缩进的代码
        return None, (  # 返回结果并结束当前函数；没有值就返回 None
            f"old_string appears {count} times. Add more surrounding context to make it "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            "unique, or set replace_all=true."  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if replace_all:  # 条件判断：条件成立才执行下面缩进的代码
        return text.replace(old, new), None  # 返回结果并结束当前函数；没有值就返回 None
    return text.replace(old, new, 1), None  # 返回结果并结束当前函数；没有值就返回 None


def _snippet(path: Path, text: str, needle: str, ctx: ToolContext) -> str:  # 定义函数 _snippet：self 相当于 Java 的 this，必须写在第一个参数
    lines = text.splitlines()  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    start = 0  # 给变量 start 赋值；冒号后面是类型提示，不强制检查
    for i, line in enumerate(lines):  # 循环遍历：依次取出序列里的每个元素
        if needle and needle.splitlines()[0] in line:  # 条件判断：条件成立才执行下面缩进的代码
            start = i  # 给变量 start 赋值；冒号后面是类型提示，不强制检查
            break  # 跳出当前循环，不再继续
    lo = max(0, start - 4)  # 给变量 lo 赋值；冒号后面是类型提示，不强制检查
    hi = min(len(lines), start + max(6, len(needle.splitlines()) + 4))  # 给变量 hi 赋值；冒号后面是类型提示，不强制检查
    rendered = [f"{i + 1:>6}\t{lines[i]}" for i in range(lo, hi)]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    return (  # 返回结果并结束当前函数；没有值就返回 None
        f"The file {display_path(path, ctx.cwd)} has been updated. "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        f"Here's the result of running `cat -n` on a snippet:\n\n"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        + "\n".join(rendered)  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class EditTool(Tool):  # 定义类 EditTool，继承 Tool
    name = "Edit"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Performs an exact string replacement in a file. The old_string must match the "  # 执行一行 Python 代码
        "file exactly (including whitespace) and must be unique unless replace_all is "  # 执行一行 Python 代码
        "true. Read the file first. Prefer several small, precise edits over rewriting "  # 执行一行 Python 代码
        "whole files."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "file_path": {"type": "string"},  # 执行一行 Python 代码
            "old_string": {"type": "string", "description": "Exact text to replace."},  # 执行一行 Python 代码
            "new_string": {"type": "string", "description": "Replacement text (must differ)."},  # 执行一行 Python 代码
            "replace_all": {"type": "boolean", "description": "Replace every occurrence (default false)."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["file_path", "old_string", "new_string"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("file_path") or "")  # 返回结果并结束当前函数；没有值就返回 None

    def touched_paths(self, data: dict[str, Any], ctx: ToolContext) -> list[Path]:  # 定义函数 touched_paths：self 相当于 Java 的 this，必须写在第一个参数
        """Edit 会改这个文件 → 改动前留个检查点。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        return [ctx.resolve(str(data.get("file_path") or ""))]  # 返回结果并结束当前函数；没有值就返回 None

    def validate(self, data: dict[str, Any]) -> str | None:  # 定义函数 validate：self 相当于 Java 的 this，必须写在第一个参数
        err = super().validate(data)  # 给变量 err 赋值；冒号后面是类型提示，不强制检查
        if err:  # 条件判断：条件成立才执行下面缩进的代码
            return err  # 返回结果并结束当前函数；没有值就返回 None
        if data.get("old_string") == data.get("new_string"):  # 条件判断：条件成立才执行下面缩进的代码
            return "old_string and new_string are identical -- no change would be made"  # 返回结果并结束当前函数；没有值就返回 None
        return None  # 返回结果并结束当前函数；没有值就返回 None

    def get_diff(self, data: dict[str, Any], ctx: ToolContext) -> tuple[str, str, str] | None:  # 定义函数 get_diff：self 相当于 Java 的 this，必须写在第一个参数
        path = ctx.resolve(str(data.get("file_path") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            before, _, _ = read_text(path)  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return None  # 返回结果并结束当前函数；没有值就返回 None
        old = str(data.get("old_string") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        new = str(data.get("new_string") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        after, _ = _apply_edit(before.replace("\r\n", "\n"), old.replace("\r\n", "\n"),  # 执行一行 Python 代码
                               new.replace("\r\n", "\n"), bool(data.get("replace_all")))  # 安全读取字典的值：键不存在时返回默认值而不报错
        return str(path), before, after if after is not None else before  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        path = ctx.resolve(str(data.get("file_path") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not path.exists():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"File does not exist: {path}. Use Write to create it.")  # 返回结果并结束当前函数；没有值就返回 None
        if path.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"{path} is a directory")  # 返回结果并结束当前函数；没有值就返回 None
        old = str(data.get("old_string") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        new = str(data.get("new_string") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            before, encoding, bom = read_text(path)  # 执行一行 Python 代码
        except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Could not read {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        newline = detect_newline(before)  # 给变量 newline 赋值；冒号后面是类型提示，不强制检查
        normalized = before.replace("\r\n", "\n")  # 给变量 normalized 赋值；冒号后面是类型提示，不强制检查
        old_n = old.replace("\r\n", "\n")  # 给变量 old_n 赋值；冒号后面是类型提示，不强制检查
        new_n = new.replace("\r\n", "\n")  # 给变量 new_n 赋值；冒号后面是类型提示，不强制检查
        after, err = _apply_edit(normalized, old_n, new_n, bool(data.get("replace_all")))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if err or after is None:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(err or "edit failed")  # 返回结果并结束当前函数；没有值就返回 None
        if after == normalized:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("No changes were made (old and new content are equivalent).")  # 返回结果并结束当前函数；没有值就返回 None
        out = after if newline == "\n" else after.replace("\n", "\r\n")  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            write_text(path, out, encoding=encoding, bom=bom)  # 执行一行 Python 代码
        except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Could not write {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        return self.ok(_snippet(path, after, new_n, ctx), path=str(path))  # 返回结果并结束当前函数；没有值就返回 None


class MultiEditTool(Tool):  # 定义类 MultiEditTool，继承 Tool
    name = "MultiEdit"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Applies several exact string replacements to a single file in order. All edits "  # 执行一行 Python 代码
        "are validated against the evolving content; if any edit fails, nothing is "  # 执行一行 Python 代码
        "written. Prefer this over many sequential Edit calls for one file."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "file_path": {"type": "string"},  # 执行一行 Python 代码
            "edits": {  # 执行一行 Python 代码
                "type": "array",  # 执行一行 Python 代码
                "items": {  # 执行一行 Python 代码
                    "type": "object",  # 执行一行 Python 代码
                    "properties": {  # 执行一行 Python 代码
                        "old_string": {"type": "string"},  # 执行一行 Python 代码
                        "new_string": {"type": "string"},  # 执行一行 Python 代码
                        "replace_all": {"type": "boolean"},  # 执行一行 Python 代码
                    },  # 执行一行 Python 代码
                    "required": ["old_string", "new_string"],  # 执行一行 Python 代码
                },  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["file_path", "edits"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("file_path") or "")  # 返回结果并结束当前函数；没有值就返回 None

    def touched_paths(self, data: dict[str, Any], ctx: ToolContext) -> list[Path]:  # 定义函数 touched_paths：self 相当于 Java 的 this，必须写在第一个参数
        """MultiEdit 会改这个文件 → 改动前留个检查点。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        return [ctx.resolve(str(data.get("file_path") or ""))]  # 返回结果并结束当前函数；没有值就返回 None

    def get_diff(self, data: dict[str, Any], ctx: ToolContext) -> tuple[str, str, str] | None:  # 定义函数 get_diff：self 相当于 Java 的 this，必须写在第一个参数
        path = ctx.resolve(str(data.get("file_path") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            before, _, _ = read_text(path)  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return None  # 返回结果并结束当前函数；没有值就返回 None
        current = before.replace("\r\n", "\n")  # 给变量 current 赋值；冒号后面是类型提示，不强制检查
        for edit in data.get("edits") or []:  # 循环遍历：依次取出序列里的每个元素
            current, _ = _apply_edit(  # 执行一行 Python 代码
                current,  # 执行一行 Python 代码
                str(edit.get("old_string") or "").replace("\r\n", "\n"),  # 安全读取字典的值：键不存在时返回默认值而不报错
                str(edit.get("new_string") or "").replace("\r\n", "\n"),  # 安全读取字典的值：键不存在时返回默认值而不报错
                bool(edit.get("replace_all")),  # 安全读取字典的值：键不存在时返回默认值而不报错
            ) or (current, None)  # 执行一行 Python 代码
        return str(path), before, current  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        path = ctx.resolve(str(data.get("file_path") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
        edits = data.get("edits")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not isinstance(edits, list) or not edits:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("edits must be a non-empty array")  # 返回结果并结束当前函数；没有值就返回 None
        if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"File does not exist: {path}")  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            before, encoding, bom = read_text(path)  # 执行一行 Python 代码
        except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Could not read {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        newline = detect_newline(before)  # 给变量 newline 赋值；冒号后面是类型提示，不强制检查
        current = before.replace("\r\n", "\n")  # 给变量 current 赋值；冒号后面是类型提示，不强制检查
        for index, edit in enumerate(edits):  # 循环遍历：依次取出序列里的每个元素
            old = str(edit.get("old_string") or "").replace("\r\n", "\n")  # 安全读取字典的值：键不存在时返回默认值而不报错
            new = str(edit.get("new_string") or "").replace("\r\n", "\n")  # 安全读取字典的值：键不存在时返回默认值而不报错
            updated, err = _apply_edit(current, old, new, bool(edit.get("replace_all")))  # 安全读取字典的值：键不存在时返回默认值而不报错
            if err or updated is None:  # 条件判断：条件成立才执行下面缩进的代码
                return self.error(f"Edit #{index + 1} failed: {err}. No changes were written.")  # 返回结果并结束当前函数；没有值就返回 None
            current = updated  # 给变量 current 赋值；冒号后面是类型提示，不强制检查
        if current == before.replace("\r\n", "\n"):  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("No changes were made.")  # 返回结果并结束当前函数；没有值就返回 None
        out = current if newline == "\n" else current.replace("\n", "\r\n")  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            write_text(path, out, encoding=encoding, bom=bom)  # 执行一行 Python 代码
        except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Could not write {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        return self.ok(  # 返回结果并结束当前函数；没有值就返回 None
            _snippet(path, current, str(edits[-1].get("new_string") or ""), ctx)  # 安全读取字典的值：键不存在时返回默认值而不报错
            + f"\n\n({len(edits)} edits applied)",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            path=str(path),  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


# --------------------------------------------------------------------------
# LS
# --------------------------------------------------------------------------
class LSTool(Tool):  # 定义类 LSTool，继承 Tool
    name = "LS"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Lists files and directories at a path. Shows sizes for files. Use Glob for "  # 执行一行 Python 代码
        "recursive pattern matching instead."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "path": {"type": "string", "description": "Directory to list (default: cwd)."},  # 执行一行 Python 代码
            "ignore": {"type": "array", "items": {"type": "string"}, "description": "Glob patterns to ignore."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("path") or ".")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        path = ctx.resolve(str(data.get("path") or "."))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not path.exists():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"Path does not exist: {path}")  # 返回结果并结束当前函数；没有值就返回 None
        if path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            return self.ok(f"{display_path(path, ctx.cwd)} ({format_size(path.stat().st_size)})")  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))  # 给变量 entries 赋值；冒号后面是类型提示，不强制检查
        except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Could not list {path}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        ignore = [str(p) for p in (data.get("ignore") or [])]  # 安全读取字典的值：键不存在时返回默认值而不报错
        rows: list[str] = []  # 给变量 rows 赋值；冒号后面是类型提示，不强制检查
        for entry in entries:  # 循环遍历：依次取出序列里的每个元素
            if any(fnmatch.fnmatch(entry.name, pat) for pat in ignore):  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            if entry.name in (".DS_Store", "Thumbs.db"):  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            if entry.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
                rows.append(f"{entry.name}/")  # 往列表末尾追加一个元素
            else:  # 否则：上面条件都不成立时执行这里
                try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                    size = format_size(entry.stat().st_size)  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
                except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                    size = "?"  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
                rows.append(f"{entry.name}  ({size})")  # 往列表末尾追加一个元素
            if len(rows) >= 500:  # 条件判断：条件成立才执行下面缩进的代码
                rows.append("... (truncated)")  # 往列表末尾追加一个元素
                break  # 跳出当前循环，不再继续
        header = f"{display_path(path, ctx.cwd)}/"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        body = "\n".join(rows) if rows else "(empty directory)"  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        return self.ok(f"{header}\n{body}")  # 返回结果并结束当前函数；没有值就返回 None


# --------------------------------------------------------------------------
# Glob
# --------------------------------------------------------------------------
class GlobTool(Tool):  # 定义类 GlobTool，继承 Tool
    name = "Glob"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Fast file pattern matching. Supports patterns like '**/*.py' or 'src/**/*.ts'. "  # 执行一行 Python 代码
        "Returns matching paths sorted by modification time (newest first)."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "pattern": {"type": "string", "description": "Glob pattern, e.g. '**/*.py'."},  # 执行一行 Python 代码
            "path": {"type": "string", "description": "Directory to search (default: cwd)."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["pattern"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("pattern") or "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        pattern = str(data.get("pattern") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not pattern:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("pattern is required")  # 返回结果并结束当前函数；没有值就返回 None
        base = ctx.resolve(str(data.get("path") or "."))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not base.exists():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"Path does not exist: {base}")  # 返回结果并结束当前函数；没有值就返回 None
        if base.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            files = [base]  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            files = _walk_files(base)  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
        normalized = pattern.replace("\\", "/")  # 给变量 normalized 赋值；冒号后面是类型提示，不强制检查
        regex = _glob_to_regex(normalized)  # 给变量 regex 赋值；冒号后面是类型提示，不强制检查
        basename_only = "/" not in normalized  # 给变量 basename_only 赋值；冒号后面是类型提示，不强制检查
        matches: list[Path] = []  # 给变量 matches 赋值；冒号后面是类型提示，不强制检查
        for file in files:  # 循环遍历：依次取出序列里的每个元素
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                rel = file.relative_to(base).as_posix()  # 给变量 rel 赋值；冒号后面是类型提示，不强制检查
            except ValueError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                rel = file.as_posix()  # 给变量 rel 赋值；冒号后面是类型提示，不强制检查
            target = file.name if basename_only else rel  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
            if regex.match(target):  # 条件判断：条件成立才执行下面缩进的代码
                matches.append(file)  # 往列表末尾追加一个元素
        matches.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)  # 判断文件或目录是否存在
        truncated = len(matches) > 100  # 给变量 truncated 赋值；冒号后面是类型提示，不强制检查
        matches = matches[:100]  # 给变量 matches 赋值；冒号后面是类型提示，不强制检查
        if not matches:  # 条件判断：条件成立才执行下面缩进的代码
            return self.ok(f"No files found matching pattern '{pattern}' in {display_path(base, ctx.cwd)}")  # 返回结果并结束当前函数；没有值就返回 None
        lines = [display_path(p, ctx.cwd) for p in matches]  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        if truncated:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append("... (showing first 100 results)")  # 往列表末尾追加一个元素
        return self.ok("\n".join(lines), count=len(matches))  # 返回结果并结束当前函数；没有值就返回 None


# --------------------------------------------------------------------------
# Grep
# --------------------------------------------------------------------------
class GrepTool(Tool):  # 定义类 GrepTool，继承 Tool
    name = "Grep"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission = False  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    parallel_safe = True  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Search file contents with a regular expression. Prefer this over `grep` or "  # 执行一行 Python 代码
        "`rg` in Bash. Output modes: 'content' (matching lines with line numbers), "  # 执行一行 Python 代码
        "'files_with_matches' (paths only) and 'count'. Supports glob/type filters and "  # 执行一行 Python 代码
        "context lines."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "pattern": {"type": "string", "description": "Regular expression to search for."},  # 执行一行 Python 代码
            "path": {"type": "string", "description": "File or directory to search (default: cwd)."},  # 执行一行 Python 代码
            "glob": {"type": "string", "description": "Glob filter, e.g. '*.py'."},  # 执行一行 Python 代码
            "type": {"type": "string", "description": "File type shorthand: py, js, ts, rust, go, md ..."},  # 执行一行 Python 代码
            "output_mode": {  # 执行一行 Python 代码
                "type": "string",  # 执行一行 Python 代码
                "enum": ["content", "files_with_matches", "count"],  # 执行一行 Python 代码
                "description": "Default: files_with_matches.",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "-i": {"type": "boolean", "description": "Case insensitive."},  # 执行一行 Python 代码
            "-A": {"type": "integer", "description": "Lines of trailing context."},  # 执行一行 Python 代码
            "-B": {"type": "integer", "description": "Lines of leading context."},  # 执行一行 Python 代码
            "-C": {"type": "integer", "description": "Lines of context on both sides."},  # 执行一行 Python 代码
            "head_limit": {"type": "integer", "description": "Max output lines (default 250)."},  # 执行一行 Python 代码
            "multiline": {"type": "boolean"},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        pat = str(data.get("pattern") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        path = data.get("path")  # 安全读取字典的值：键不存在时返回默认值而不报错
        return f"{pat}" + (f"  in {path}" if path else "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        pattern = str(data.get("pattern") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not pattern:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("pattern is required")  # 返回结果并结束当前函数；没有值就返回 None
        base = ctx.resolve(str(data.get("path") or "."))  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not base.exists():  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(f"Path does not exist: {base}")  # 返回结果并结束当前函数；没有值就返回 None
        mode = str(data.get("output_mode") or "files_with_matches")  # 安全读取字典的值：键不存在时返回默认值而不报错
        head_limit = int(data.get("head_limit") or (250 if mode == "content" else 200))  # 安全读取字典的值：键不存在时返回默认值而不报错
        glob_filter = data.get("glob")  # 安全读取字典的值：键不存在时返回默认值而不报错
        type_filter = data.get("type")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if type_filter and str(type_filter) in TYPE_GLOBS:  # 条件判断：条件成立才执行下面缩进的代码
            glob_filter = TYPE_GLOBS[str(type_filter)]  # 给变量 glob_filter 赋值；冒号后面是类型提示，不强制检查
        ignore_case = bool(data.get("-i"))  # 安全读取字典的值：键不存在时返回默认值而不报错
        before = int(data.get("-B") or 0)  # 安全读取字典的值：键不存在时返回默认值而不报错
        after = int(data.get("-A") or 0)  # 安全读取字典的值：键不存在时返回默认值而不报错
        context = int(data.get("-C") or 0)  # 安全读取字典的值：键不存在时返回默认值而不报错
        if context:  # 条件判断：条件成立才执行下面缩进的代码
            before = after = context  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
        multiline = bool(data.get("multiline"))  # 安全读取字典的值：键不存在时返回默认值而不报错

        rg = which("rg")  # 给变量 rg 赋值；冒号后面是类型提示，不强制检查
        if rg:  # 条件判断：条件成立才执行下面缩进的代码
            cmd = [rg, "--no-heading", "--color", "never", "--line-number"]  # 给变量 cmd 赋值；冒号后面是类型提示，不强制检查
            if ignore_case:  # 条件判断：条件成立才执行下面缩进的代码
                cmd.append("-i")  # 往列表末尾追加一个元素
            if multiline:  # 条件判断：条件成立才执行下面缩进的代码
                cmd.append("-U")  # 往列表末尾追加一个元素
            if before:  # 条件判断：条件成立才执行下面缩进的代码
                cmd += ["-B", str(before)]  # 执行一行 Python 代码
            if after:  # 条件判断：条件成立才执行下面缩进的代码
                cmd += ["-A", str(after)]  # 执行一行 Python 代码
            if glob_filter:  # 条件判断：条件成立才执行下面缩进的代码
                cmd += ["--glob", str(glob_filter)]  # 执行一行 Python 代码
            if mode == "files_with_matches":  # 条件判断：条件成立才执行下面缩进的代码
                cmd.append("-l")  # 往列表末尾追加一个元素
            elif mode == "count":  # 否则如果：前面条件都不成立时，再判断这个条件
                cmd.append("-c")  # 往列表末尾追加一个元素
            cmd += ["-e", pattern, "."]  # 执行一行 Python 代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                proc = subprocess.run(  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
                    cmd, cwd=str(base if base.is_dir() else base.parent),  # 执行一行 Python 代码
                    capture_output=True, timeout=45, encoding="utf-8", errors="replace",  # 给变量 capture_output 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                if proc.returncode in (0, 1):  # 条件判断：条件成立才执行下面缩进的代码
                    out = proc.stdout.strip()  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
                    if not out:  # 条件判断：条件成立才执行下面缩进的代码
                        return self.ok(f"No matches found for '{pattern}'")  # 返回结果并结束当前函数；没有值就返回 None
                    lines = out.splitlines()  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
                    truncated = len(lines) > head_limit  # 给变量 truncated 赋值；冒号后面是类型提示，不强制检查
                    out = "\n".join(lines[:head_limit])  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
                    if truncated:  # 条件判断：条件成立才执行下面缩进的代码
                        out += f"\n... ({len(lines) - head_limit} more lines truncated)"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                    return self.ok(out, count=len(lines))  # 返回结果并结束当前函数；没有值就返回 None
                # ripgrep failed (bad regex etc.) -> fall through to python
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整

        return self._python_grep(  # 返回结果并结束当前函数；没有值就返回 None
            pattern, base, ctx, mode, glob_filter, ignore_case,  # 执行一行 Python 代码
            before, after, head_limit, multiline,  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def _python_grep(self, pattern: str, base: Path, ctx: ToolContext, mode: str,  # 定义函数 _python_grep：self 相当于 Java 的 this，必须写在第一个参数
                     glob_filter: str | None, ignore_case: bool, before: int,  # 执行一行 Python 代码
                     after: int, head_limit: int, multiline: bool) -> ToolResult:  # 执行一行 Python 代码
        flags = re.MULTILINE | (re.IGNORECASE if ignore_case else 0)  # 给变量 flags 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            regex = re.compile(pattern, flags)  # 给变量 regex 赋值；冒号后面是类型提示，不强制检查
        except re.error as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return self.error(f"Invalid regular expression: {exc}")  # 返回结果并结束当前函数；没有值就返回 None
        files = _walk_files(base) if base.is_dir() else [base]  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
        if glob_filter:  # 条件判断：条件成立才执行下面缩进的代码
            files = [f for f in files if fnmatch.fnmatch(f.name, str(glob_filter))]  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
        content_rows: list[str] = []  # 给变量 content_rows 赋值；冒号后面是类型提示，不强制检查
        file_hits: list[str] = []  # 给变量 file_hits 赋值；冒号后面是类型提示，不强制检查
        counts: list[tuple[str, int]] = []  # 给变量 counts 赋值；冒号后面是类型提示，不强制检查
        total_lines = 0  # 给变量 total_lines 赋值；冒号后面是类型提示，不强制检查
        for file in files:  # 循环遍历：依次取出序列里的每个元素
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                if file.stat().st_size > 4 * 1024 * 1024 or is_probably_binary(file):  # 条件判断：条件成立才执行下面缩进的代码
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                text, _, _ = read_text(file)  # 执行一行 Python 代码
            except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            rel = display_path(file, ctx.cwd)  # 给变量 rel 赋值；冒号后面是类型提示，不强制检查
            if multiline:  # 条件判断：条件成立才执行下面缩进的代码
                matches = list(regex.finditer(text))  # 给变量 matches 赋值；冒号后面是类型提示，不强制检查
                if matches:  # 条件判断：条件成立才执行下面缩进的代码
                    file_hits.append(rel)  # 往列表末尾追加一个元素
                    counts.append((rel, len(matches)))  # 往列表末尾追加一个元素
                    if mode == "content":  # 条件判断：条件成立才执行下面缩进的代码
                        for m in matches[:20]:  # 循环遍历：依次取出序列里的每个元素
                            line_no = text[:m.start()].count("\n") + 1  # 给变量 line_no 赋值；冒号后面是类型提示，不强制检查
                            snippet = text[m.start():m.end()].replace("\n", "\\n")  # 给变量 snippet 赋值；冒号后面是类型提示，不强制检查
                            content_rows.append(f"{rel}:{line_no}:{snippet[:400]}")  # 往列表末尾追加一个元素
                    total_lines += len(matches)  # 执行一行 Python 代码
            else:  # 否则：上面条件都不成立时执行这里
                lines = text.splitlines()  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
                file_count = 0  # 给变量 file_count 赋值；冒号后面是类型提示，不强制检查
                for i, line in enumerate(lines):  # 循环遍历：依次取出序列里的每个元素
                    if regex.search(line):  # 条件判断：条件成立才执行下面缩进的代码
                        file_count += 1  # 执行一行 Python 代码
                        if mode == "content" and len(content_rows) < head_limit + 50:  # 条件判断：条件成立才执行下面缩进的代码
                            lo = max(0, i - before)  # 给变量 lo 赋值；冒号后面是类型提示，不强制检查
                            hi = min(len(lines), i + after + 1)  # 给变量 hi 赋值；冒号后面是类型提示，不强制检查
                            if before or after:  # 条件判断：条件成立才执行下面缩进的代码
                                content_rows.append("--")  # 往列表末尾追加一个元素
                            for j in range(lo, hi):  # 循环遍历：依次取出序列里的每个元素
                                marker = ":" if j == i else "-"  # 给变量 marker 赋值；冒号后面是类型提示，不强制检查
                                content_rows.append(f"{rel}{marker}{j + 1}{marker}{lines[j][:500]}")  # 往列表末尾追加一个元素
                if file_count:  # 条件判断：条件成立才执行下面缩进的代码
                    file_hits.append(rel)  # 往列表末尾追加一个元素
                    counts.append((rel, file_count))  # 往列表末尾追加一个元素
                    total_lines += file_count  # 执行一行 Python 代码
            if len(file_hits) > 500:  # 条件判断：条件成立才执行下面缩进的代码
                break  # 跳出当前循环，不再继续

        if mode == "files_with_matches":  # 条件判断：条件成立才执行下面缩进的代码
            if not file_hits:  # 条件判断：条件成立才执行下面缩进的代码
                return self.ok(f"No matches found for '{pattern}'")  # 返回结果并结束当前函数；没有值就返回 None
            lines = file_hits[:head_limit]  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            extra = len(file_hits) - len(lines)  # 给变量 extra 赋值；冒号后面是类型提示，不强制检查
            out = "\n".join(lines)  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
            if extra > 0:  # 条件判断：条件成立才执行下面缩进的代码
                out += f"\n... ({extra} more files)"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            return self.ok(out, count=len(file_hits))  # 返回结果并结束当前函数；没有值就返回 None
        if mode == "count":  # 条件判断：条件成立才执行下面缩进的代码
            if not counts:  # 条件判断：条件成立才执行下面缩进的代码
                return self.ok(f"No matches found for '{pattern}'")  # 返回结果并结束当前函数；没有值就返回 None
            return self.ok("\n".join(f"{p}:{n}" for p, n in counts[:head_limit]),  # 返回结果并结束当前函数；没有值就返回 None
                           count=sum(n for _, n in counts))  # 给变量 count 赋值；冒号后面是类型提示，不强制检查
        if not content_rows:  # 条件判断：条件成立才执行下面缩进的代码
            return self.ok(f"No matches found for '{pattern}'")  # 返回结果并结束当前函数；没有值就返回 None
        out = "\n".join(content_rows[:head_limit])  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
        if len(content_rows) > head_limit:  # 条件判断：条件成立才执行下面缩进的代码
            out += f"\n... ({len(content_rows) - head_limit} more lines truncated)"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return self.ok(out, count=total_lines)  # 返回结果并结束当前函数；没有值就返回 None
