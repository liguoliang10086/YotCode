"""权限规则与 allow / ask / deny 决策引擎。

规则写法与 Claude Code 类似：
  Bash(npm test:*)          前缀匹配（冒号星号是 Bash 专用语法）
  Bash(git push:*)          只允许 git push 开头的命令
  Read(./src/**)            项目内相对路径 glob
  Read(~/notes/*.md)        家目录路径
  WebFetch(domain:github.com)
  Write                       整个工具（不带括号）
  *                           所有工具

评估顺序（见 PermissionManager.evaluate）：
  1. 本会话临时允许（用户刚才选了 “always”）
  2. deny 规则（永远最高优先级）
  3. bypassPermissions 模式 -> 全部允许
  4. plan 模式 -> 只允许只读工具
  5. ask 规则 -> 弹窗询问
  6. allow 规则 -> 直接允许
  7. 工具本身声明不需要权限 -> 允许
  8. acceptEdits 模式下项目内的写文件 -> 允许
  9. 其余 -> 询问用户

小白导读：
  工具本身只声明“我是读文件 / 我会改文件 / 我危险吗”，不自己决定要不要问用户。
  所有“要不要弹窗”的判断集中在这里：deny 永远赢，ask 会弹确认框，allow 直接放行，
  plan 模式只允许只读工具。这样新增工具时只要填好元数据，不用重复写审批代码。

Java 背景速览（本文件常见写法）
--------------------------------
* ``tuple[bool, str]``：返回两个值组成的元组；Java 里通常要定义一个小 DTO 类。
* ``fnmatch.fnmatch(name, pattern)``：glob 风格匹配（如 *.py），
  类似 Java 的 PathMatcher，但这里用来匹配权限规则。
* ``for rule in rules:``：增强 for 循环，Java 的 ``for (Rule r : rules)``。
* ``any(...)`` / ``all(...)``：内置函数，判断“至少一个满足”/“全部满足”；
  Java 里要写 Stream.anyMatch/allMatch。
* 这里大量使用 ``or`` 串默认值和 ``if 条件: return`` 提前返回，
  是为了减少嵌套层级，读起来像“守卫 clause”，Java 里也推荐这种写法。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import fnmatch  # 导入 fnmatch 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import re  # 导入 re 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import Config, project_config_dir  # 从指定模块导入名称（相对导入时点号表示当前包）


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class PermissionDecision:  # 定义类 PermissionDecision
    allowed: bool  # 执行一行 Python 代码
    remember: bool = False  # 给变量 remember 赋值；冒号后面是类型提示，不强制检查
    persist: bool = False  # 给变量 persist 赋值；冒号后面是类型提示，不强制检查
    rule: str | None = None  # 给变量 rule 赋值；冒号后面是类型提示，不强制检查
    reason: str = ""  # 给变量 reason 赋值；冒号后面是类型提示，不强制检查

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def denied(self) -> bool:  # 定义函数 denied：self 相当于 Java 的 this，必须写在第一个参数
        return not self.allowed  # 返回结果并结束当前函数；没有值就返回 None


def _norm(value: str) -> str:  # 定义函数 _norm：self 相当于 Java 的 this，必须写在第一个参数
    """Normalise a path for rule matching using forward slashes on every OS."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    value = str(value).replace("\\", "/")  # 给变量 value 赋值；冒号后面是类型提示，不强制检查
    return value.casefold() if os.name == "nt" else value  # 返回结果并结束当前函数；没有值就返回 None


def _glob_regex(pattern: str) -> re.Pattern[str]:  # 定义函数 _glob_regex：self 相当于 Java 的 this，必须写在第一个参数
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
    return re.compile("".join(out), re.IGNORECASE if os.name == "nt" else 0)  # 返回结果并结束当前函数；没有值就返回 None


def _expand_file_pattern(pattern: str, cwd: Path) -> str:  # 定义函数 _expand_file_pattern：self 相当于 Java 的 this，必须写在第一个参数
    p = pattern.strip()  # 给变量 p 赋值；冒号后面是类型提示，不强制检查
    if p.startswith("//"):  # 条件判断：条件成立才执行下面缩进的代码
        return p[1:]  # 返回结果并结束当前函数；没有值就返回 None
    if p.startswith("~/"):  # 条件判断：条件成立才执行下面缩进的代码
        return str(Path.home() / p[2:])  # 返回结果并结束当前函数；没有值就返回 None
    if p.startswith("./"):  # 条件判断：条件成立才执行下面缩进的代码
        return str(Path(cwd) / p[2:])  # 返回结果并结束当前函数；没有值就返回 None
    return p  # 返回结果并结束当前函数；没有值就返回 None


def match_file_rule(pattern: str, path: Path, cwd: Path) -> bool:  # 定义函数 match_file_rule：self 相当于 Java 的 this，必须写在第一个参数
    raw = pattern.strip()  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
    relative_pattern = raw[2:] if raw.startswith("./") else None  # 给变量 relative_pattern 赋值；冒号后面是类型提示，不强制检查
    expanded = _expand_file_pattern(pattern, cwd)  # 给变量 expanded 赋值；冒号后面是类型提示，不强制检查

    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        rel_path: Path | None = Path(path).resolve().relative_to(Path(cwd).resolve())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    except (ValueError, OSError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        rel_path = None  # 给变量 rel_path 赋值；冒号后面是类型提示，不强制检查
    candidate_abs = _norm(str(Path(path).resolve()))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    candidate_rel = _norm(str(rel_path)) if rel_path is not None else candidate_abs  # 给变量 candidate_rel 赋值；冒号后面是类型提示，不强制检查
    target = _norm(expanded)  # 给变量 target 赋值；冒号后面是类型提示，不强制检查

    if any(ch in expanded for ch in "*?["):  # 条件判断：条件成立才执行下面缩进的代码
        patterns = [expanded]  # 给变量 patterns 赋值；冒号后面是类型提示，不强制检查
        if relative_pattern:  # 条件判断：条件成立才执行下面缩进的代码
            patterns.append(relative_pattern)  # 往列表末尾追加一个元素
        for pat in patterns:  # 循环遍历：依次取出序列里的每个元素
            regex = _glob_regex(_norm(pat))  # 给变量 regex 赋值；冒号后面是类型提示，不强制检查
            if regex.match(candidate_abs) or regex.match(candidate_rel):  # 条件判断：条件成立才执行下面缩进的代码
                return True  # 返回结果并结束当前函数；没有值就返回 None
        return False  # 返回结果并结束当前函数；没有值就返回 None
    if expanded.endswith(("/", "\\")):  # 条件判断：条件成立才执行下面缩进的代码
        return candidate_abs.startswith(target) or candidate_rel.startswith(target)  # 返回结果并结束当前函数；没有值就返回 None
    return candidate_abs == target or candidate_rel == target  # 返回结果并结束当前函数；没有值就返回 None


def _is_relative_to(path: Path, base: Path) -> bool:  # 定义函数 _is_relative_to：self 相当于 Java 的 this，必须写在第一个参数
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        Path(path).resolve().relative_to(Path(base).resolve())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        return True  # 返回结果并结束当前函数；没有值就返回 None
    except (ValueError, OSError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return False  # 返回结果并结束当前函数；没有值就返回 None


def _split_compound(command: str) -> list[str]:  # 定义函数 _split_compound：self 相当于 Java 的 this，必须写在第一个参数
    # Conservative split; if we can't confidently split, treat as one command.
    parts = re.split(r"\s*(?:&&|\|\||;)\s*", command.strip())  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    return [p for p in parts if p]  # 返回结果并结束当前函数；没有值就返回 None


def match_bash_rule(pattern: str, command: str) -> bool:  # 定义函数 match_bash_rule：self 相当于 Java 的 this，必须写在第一个参数
    pattern = pattern.strip()  # 给变量 pattern 赋值；冒号后面是类型提示，不强制检查
    command = command.strip()  # 给变量 command 赋值；冒号后面是类型提示，不强制检查
    segments = _split_compound(command)  # 给变量 segments 赋值；冒号后面是类型提示，不强制检查
    if not segments:  # 条件判断：条件成立才执行下面缩进的代码
        return False  # 返回结果并结束当前函数；没有值就返回 None

    def one(cmd: str) -> bool:  # 定义函数 one：self 相当于 Java 的 this，必须写在第一个参数
        if pattern.endswith(":*"):  # 条件判断：条件成立才执行下面缩进的代码
            prefix = pattern[:-2].strip()  # 给变量 prefix 赋值；冒号后面是类型提示，不强制检查
            return cmd == prefix or cmd.startswith(prefix + " ") or cmd.startswith(prefix + "\t")  # 返回结果并结束当前函数；没有值就返回 None
        if pattern.endswith(" *"):  # 条件判断：条件成立才执行下面缩进的代码
            prefix = pattern[:-2].strip()  # 给变量 prefix 赋值；冒号后面是类型提示，不强制检查
            return cmd.startswith(prefix + " ")  # 返回结果并结束当前函数；没有值就返回 None
        if any(ch in pattern for ch in "*?["):  # 条件判断：条件成立才执行下面缩进的代码
            return fnmatch.fnmatch(cmd, pattern)  # 返回结果并结束当前函数；没有值就返回 None
        return cmd == pattern  # 返回结果并结束当前函数；没有值就返回 None

    if any(sep in command for sep in ("&&", "||", ";")) and len(segments) > 1:  # 条件判断：条件成立才执行下面缩进的代码
        return all(one(seg) for seg in segments)  # 返回结果并结束当前函数；没有值就返回 None
    return one(command)  # 返回结果并结束当前函数；没有值就返回 None


def parse_rule(rule: str) -> tuple[str, str | None]:  # 定义函数 parse_rule：self 相当于 Java 的 this，必须写在第一个参数
    rule = rule.strip()  # 给变量 rule 赋值；冒号后面是类型提示，不强制检查
    if "(" in rule and rule.endswith(")"):  # 条件判断：条件成立才执行下面缩进的代码
        name, _, rest = rule.partition("(")  # 执行一行 Python 代码
        return name.strip(), rest[:-1]  # 返回结果并结束当前函数；没有值就返回 None
    return rule, None  # 返回结果并结束当前函数；没有值就返回 None


def match_rule(rule: str, tool_name: str, data: dict[str, Any], cwd: Path) -> bool:  # 定义函数 match_rule：self 相当于 Java 的 this，必须写在第一个参数
    name, pattern = parse_rule(rule)  # 执行一行 Python 代码
    if name != tool_name and name != "*":  # 条件判断：条件成立才执行下面缩进的代码
        return False  # 返回结果并结束当前函数；没有值就返回 None
    if pattern is None or pattern.strip() in ("", "*"):  # 条件判断：条件成立才执行下面缩进的代码
        return True  # 返回结果并结束当前函数；没有值就返回 None
    pattern = pattern.strip()  # 给变量 pattern 赋值；冒号后面是类型提示，不强制检查
    if tool_name == "Bash":  # 条件判断：条件成立才执行下面缩进的代码
        return match_bash_rule(pattern, str(data.get("command") or ""))  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name == "WebFetch":  # 条件判断：条件成立才执行下面缩进的代码
        if pattern.startswith("domain:"):  # 条件判断：条件成立才执行下面缩进的代码
            from urllib.parse import urlparse  # 从指定模块导入名称（相对导入时点号表示当前包）

            host = (urlparse(str(data.get("url") or "")).hostname or "").lower()  # 安全读取字典的值：键不存在时返回默认值而不报错
            wanted = pattern.split(":", 1)[1].strip().lower()  # 给变量 wanted 赋值；冒号后面是类型提示，不强制检查
            return host == wanted or host.endswith("." + wanted)  # 返回结果并结束当前函数；没有值就返回 None
        return fnmatch.fnmatch(str(data.get("url") or ""), pattern)  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name == "WebSearch":  # 条件判断：条件成立才执行下面缩进的代码
        return fnmatch.fnmatch(str(data.get("query") or ""), pattern)  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name in ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "LS", "Glob", "Grep"):  # 条件判断：条件成立才执行下面缩进的代码
        raw = data.get("file_path") or data.get("path")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not raw:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        return match_file_rule(pattern, Path(str(raw)), cwd)  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name == "Task":  # 条件判断：条件成立才执行下面缩进的代码
        return fnmatch.fnmatch(str(data.get("subagent_type") or "general-purpose"), pattern)  # 返回结果并结束当前函数；没有值就返回 None
    return fnmatch.fnmatch(str(data.get("description") or ""), pattern)  # 返回结果并结束当前函数；没有值就返回 None


def suggest_rule(tool_name: str, data: dict[str, Any], cwd: Path) -> str:  # 定义函数 suggest_rule：self 相当于 Java 的 this，必须写在第一个参数
    if tool_name == "Bash":  # 条件判断：条件成立才执行下面缩进的代码
        command = str(data.get("command") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        first = _split_compound(command)[0] if command else ""  # 给变量 first 赋值；冒号后面是类型提示，不强制检查
        tokens = first.split()  # 给变量 tokens 赋值；冒号后面是类型提示，不强制检查
        prefix = " ".join(tokens[:2]) if len(tokens) > 1 else first  # 给变量 prefix 赋值；冒号后面是类型提示，不强制检查
        return f"Bash({prefix}:*)"  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name in ("Read", "Write", "Edit", "MultiEdit", "LS", "Glob", "Grep"):  # 条件判断：条件成立才执行下面缩进的代码
        raw = data.get("file_path") or data.get("path")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if raw:  # 条件判断：条件成立才执行下面缩进的代码
            path = Path(str(raw))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
            if not path.is_absolute():  # 条件判断：条件成立才执行下面缩进的代码
                path = cwd / path  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                rel = path.resolve().relative_to(cwd.resolve()).as_posix()  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
                return f"{tool_name}(./{rel})"  # 返回结果并结束当前函数；没有值就返回 None
            except (ValueError, OSError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                return f"{tool_name}({path.as_posix()})"  # 返回结果并结束当前函数；没有值就返回 None
        return f"{tool_name}"  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name == "WebFetch":  # 条件判断：条件成立才执行下面缩进的代码
        from urllib.parse import urlparse  # 从指定模块导入名称（相对导入时点号表示当前包）

        host = urlparse(str(data.get("url") or "")).hostname or ""  # 安全读取字典的值：键不存在时返回默认值而不报错
        return f"WebFetch(domain:{host})" if host else "WebFetch"  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name == "WebSearch":  # 条件判断：条件成立才执行下面缩进的代码
        return f"WebSearch({data.get('query') or '*'})"  # 返回结果并结束当前函数；没有值就返回 None
    if tool_name.startswith("mcp__"):  # 条件判断：条件成立才执行下面缩进的代码
        return tool_name  # 返回结果并结束当前函数；没有值就返回 None
    return tool_name  # 返回结果并结束当前函数；没有值就返回 None


class PermissionManager:  # 定义类 PermissionManager
    def __init__(self, config: Config) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        perms = config.permissions or {}  # 给变量 perms 赋值；冒号后面是类型提示，不强制检查
        self.allow: list[str] = list(perms.get("allow") or [])  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.deny: list[str] = list(perms.get("deny") or [])  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.ask: list[str] = list(perms.get("ask") or [])  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.additional_dirs = [  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            Path(os.path.expanduser(p)) for p in (perms.get("additionalDirectories") or [])  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self.mode = config.permission_mode  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.cwd = Path(config.cwd)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        self.session_allow: set[str] = set()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- mode --------------------------------------------------------------
    def set_mode(self, mode: str) -> None:  # 定义函数 set_mode：self 相当于 Java 的 this，必须写在第一个参数
        self.mode = mode  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _in_project(self, path: Path) -> bool:  # 定义函数 _in_project：self 相当于 Java 的 this，必须写在第一个参数
        if _is_relative_to(path, self.cwd):  # 条件判断：条件成立才执行下面缩进的代码
            return True  # 返回结果并结束当前函数；没有值就返回 None
        return any(_is_relative_to(path, d) for d in self.additional_dirs)  # 返回结果并结束当前函数；没有值就返回 None

    # -- evaluation --------------------------------------------------------
    def evaluate(self, tool, data: dict[str, Any]) -> tuple[str, str | None]:  # 定义函数 evaluate：self 相当于 Java 的 this，必须写在第一个参数
        """判断这次工具调用该怎么处理，返回 (结论, 命中的规则)。

        结论有 allow / deny / ask / plan-deny 四种。判断顺序固定在文件头 docstring
        里；deny 永远最高，ask 会触发弹窗。把决策集中在这里，工具自己就不用判断。
        """
        name = tool.name  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
        # Session approvals
        for rule in list(self.session_allow):  # 循环遍历：依次取出序列里的每个元素
            if match_rule(rule, name, data, self.cwd):  # 条件判断：条件成立才执行下面缩进的代码
                return "allow", rule  # 返回结果并结束当前函数；没有值就返回 None
        # Deny rules always win
        for rule in self.deny:  # 循环遍历：依次取出序列里的每个元素
            if match_rule(rule, name, data, self.cwd):  # 条件判断：条件成立才执行下面缩进的代码
                return "deny", rule  # 返回结果并结束当前函数；没有值就返回 None
        if self.mode == "bypassPermissions":  # 条件判断：条件成立才执行下面缩进的代码
            return "allow", "bypassPermissions"  # 返回结果并结束当前函数；没有值就返回 None
        if self.mode == "plan":  # 条件判断：条件成立才执行下面缩进的代码
            if getattr(tool, "read_only", False) or getattr(tool, "plan_mode_ok", False):  # 条件判断：条件成立才执行下面缩进的代码
                return "allow", "plan-mode"  # 返回结果并结束当前函数；没有值就返回 None
            return "plan-deny", "plan-mode"  # 返回结果并结束当前函数；没有值就返回 None
        for rule in self.ask:  # 循环遍历：依次取出序列里的每个元素
            if match_rule(rule, name, data, self.cwd):  # 条件判断：条件成立才执行下面缩进的代码
                return "ask", rule  # 返回结果并结束当前函数；没有值就返回 None
        for rule in self.allow:  # 循环遍历：依次取出序列里的每个元素
            if match_rule(rule, name, data, self.cwd):  # 条件判断：条件成立才执行下面缩进的代码
                return "allow", rule  # 返回结果并结束当前函数；没有值就返回 None
        if not getattr(tool, "requires_permission", True):  # 条件判断：条件成立才执行下面缩进的代码
            return "allow", "read-only"  # 返回结果并结束当前函数；没有值就返回 None
        if self.mode == "acceptEdits" and name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):  # 条件判断：条件成立才执行下面缩进的代码
            raw = data.get("file_path") or ""  # 安全读取字典的值：键不存在时返回默认值而不报错
            path = Path(str(raw))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
            if not path.is_absolute():  # 条件判断：条件成立才执行下面缩进的代码
                path = self.cwd / path  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
            if self._in_project(path):  # 条件判断：条件成立才执行下面缩进的代码
                return "allow", "acceptEdits"  # 返回结果并结束当前函数；没有值就返回 None
        return "ask", None  # 返回结果并结束当前函数；没有值就返回 None


def persist_allow_rule(cwd: Path, rule: str) -> Path:  # 定义函数 persist_allow_rule：self 相当于 Java 的 this，必须写在第一个参数
    """Add an allow rule to <project>/.yotcode/settings.local.json."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    import json  # 导入 json 模块，之后可以用 模块名.功能 调用

    from .utils import read_text  # 从指定模块导入名称（相对导入时点号表示当前包）

    path = project_config_dir(Path(cwd)) / "settings.local.json"  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    data = {}  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
    if path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            data = json.loads(read_text(path)[0])  # 把 JSON 字符串解析成 Python 字典/列表
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            data = {}  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
    if not isinstance(data, dict):  # 条件判断：条件成立才执行下面缩进的代码
        data = {}  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
    permissions = data.setdefault("permissions", {})  # 给变量 permissions 赋值；冒号后面是类型提示，不强制检查
    allow = permissions.setdefault("allow", [])  # 给变量 allow 赋值；冒号后面是类型提示，不强制检查
    if rule not in allow:  # 条件判断：条件成立才执行下面缩进的代码
        allow.append(rule)  # 往列表末尾追加一个元素
    path.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
    with open(path, "w", encoding="utf-8", newline="\n") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        json.dump(data, fh, ensure_ascii=False, indent=2)  # 执行一行 Python 代码
    return path  # 返回结果并结束当前函数；没有值就返回 None
