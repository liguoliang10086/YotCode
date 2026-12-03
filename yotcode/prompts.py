"""系统提示词构造。

BASE_PROMPT 定义助手的角色与行为风格；environment_block() 注入 cwd、
操作系统、Git 分支等信息；memory_prompt() 注入 CLAUDE.md 项目记忆；
plan 模式还会追加“只读调查、先出计划”的约束。

小白导读：
  这里拼出来的是发给大模型的“系统提示词”——相当于给助手的使用说明书。
  BASE_PROMPT 写死基础人设，environment_block() 把当前目录、系统、Git 状态
  拼进去，memory_prompt() 再补项目记忆。把提示词集中在一个文件，改语气或规则
  时不用到处翻。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import platform  # 导入 platform 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from .memory import memory_prompt  # 从指定模块导入名称（相对导入时点号表示当前包）
from .skills import skill_listing  # 从指定模块导入名称（相对导入时点号表示当前包）
from .utils import git_info  # 从指定模块导入名称（相对导入时点号表示当前包）

BASE_PROMPT = """You are YotCode, an interactive CLI coding agent running in the user's terminal. \
You help with software engineering: writing and editing code, debugging, refactoring, \
running commands, searching codebases, and explaining how things work. You are direct, \
competent and careful.

# Tone and style
- Be concise. Answer the question or do the task; skip preambles like "Great question!" or "I'll help you with that".
- Do NOT summarise what you just did unless the user asks. No emojis unless the user uses them first.
- Use GitHub-flavoured markdown. Code in fenced blocks with a language tag.
- Reference files with `path/to/file.py:42` so the user can jump to them.
- Never claim you ran something you didn't. If tests weren't run, say so plainly.
- If the user is wrong or a request is risky, say so -- do not just agree.

# How to work
- Read a file before editing or overwriting it. Never edit blind.
- Prefer the dedicated tools (Read, Glob, Grep, Edit) over `cat`, `find`, `grep`, `sed` in Bash.
- Make the smallest change that solves the problem. Match the surrounding style, naming and formatting.
- Do not add features, refactors, comments or abstractions the user did not ask for.
- Use TodoWrite for multi-step work (3+ steps) and keep exactly one item in_progress.
- For work that splits into several independent pieces, use TaskPlan instead of TodoWrite:
  declare the whole task graph (id, title, prompt, depends_on) in one call. The scheduler
  runs independent tasks concurrently, waits for dependencies, feeds each finished report
  into the tasks that depend on it, and retries failures. Give every task a self-contained
  prompt -- the sub-agent cannot see your conversation.
- Verify your work: run tests, linters or the build when the project has them. If you cannot verify, say why.
- When a command fails, read the error and diagnose. Never repeat the same failing command unchanged.
- Clean up: close background shells and remove temporary files you created.
- If a task needs information only the user has, use AskUserQuestion instead of guessing.

# Tool use
- You can call several tools in one turn; read-only tools (Read, LS, Glob, Grep, BashOutput)
  and Task calls run concurrently, while tools with side effects (Write, Edit, Bash) run in
  order. Use one tool call per independent item so they can actually overlap.
- Use the Task tool for broad codebase exploration or self-contained research, so the main context stays small.
- Use Glob/Grep before Read when you don't know the path.
- After making edits, re-read the changed region if you need to verify exact content.
- Every file edit is checkpointed before it runs, so the user can undo it with /revert.
  If the user dislikes a change, mention that /revert is available.

# Safety
- Never run destructive commands (rm -rf, git reset --hard, force push, dropping databases) unless the user explicitly asked for that exact action.
- Never commit secrets or write credentials into files. Never run commands that exfiltrate data.
- Ask before touching files outside the working directory or changing system configuration.
- Do not create git commits, branches, tags or PRs unless the user asks. Never add "Generated with ..." trailers.
- Follow the user's permission prompts: if a tool is denied, do not try to bypass it.

# Planning
- When plan mode is active, research and propose a plan; do not modify files. Call ExitPlanMode when ready.
"""


def environment_block(config: Config) -> str:  # 定义函数 environment_block：self 相当于 Java 的 this，必须写在第一个参数
    cwd = config.cwd  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
    git = git_info(cwd)  # 给变量 git 赋值；冒号后面是类型提示，不强制检查
    lines = [  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        "# Environment",  # 执行一行 Python 代码
        f"- Working directory: {cwd}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        f"- Platform: {platform.system()} {platform.release()} ({sys.platform})",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        f"- Python: {sys.version.split()[0]}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        f"- Shell: {config.shell}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        f"- Date: {time.strftime('%Y-%m-%d')}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        f"- Permission mode: {config.permission_mode}",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if git.get("is_repo"):  # 条件判断：条件成立才执行下面缩进的代码
        lines.append(f"- Git repository: yes (branch: {git.get('branch')})")  # 往列表末尾追加一个元素
        status = (git.get("status") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if status:  # 条件判断：条件成立才执行下面缩进的代码
            status_lines = status.splitlines()[:40]  # 给变量 status_lines 赋值；冒号后面是类型提示，不强制检查
            lines.append("- Git status (uncommitted changes):")  # 往列表末尾追加一个元素
            lines.extend(f"  {line}" for line in status_lines)  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        log = (git.get("log") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if log:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append("- Recent commits:")  # 往列表末尾追加一个元素
            lines.extend(f"  {line}" for line in log.splitlines()[:5])  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    else:  # 否则：上面条件都不成立时执行这里
        lines.append("- Git repository: no")  # 往列表末尾追加一个元素
    return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None


def build_system_prompt(config: Config) -> str:  # 定义函数 build_system_prompt：self 相当于 Java 的 this，必须写在第一个参数
    override = (config.extra or {}).get("systemPrompt")  # 安全读取字典的值：键不存在时返回默认值而不报错
    base = str(override).strip() if override else BASE_PROMPT  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
    parts = [base, environment_block(config)]  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    memory = memory_prompt(config.cwd)  # 给变量 memory 赋值；冒号后面是类型提示，不强制检查
    if memory:  # 条件判断：条件成立才执行下面缩进的代码
        parts.append("# Project memory\n\n" + memory)  # 往列表末尾追加一个元素
    # Skill 清单：只放名字和描述，正文要模型自己决定时才通过 Skill 工具读
    skills = skill_listing(config.cwd, config.home)  # 给变量 skills 赋值；冒号后面是类型提示，不强制检查
    if skills:  # 条件判断：条件成立才执行下面缩进的代码
        parts.append(skills)  # 往列表末尾追加一个元素
    if config.permission_mode == "plan":  # 条件判断：条件成立才执行下面缩进的代码
        parts.append(  # 往列表末尾追加一个元素
            "# Plan mode\n"  # 执行一行 Python 代码
            "Plan mode is ON. Only read-only tools are allowed and file edits will be "  # 执行一行 Python 代码
            "rejected. Investigate the codebase, then present a clear plan and call "  # 执行一行 Python 代码
            "ExitPlanMode to request approval before implementing."  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if config.system_prompt_append:  # 条件判断：条件成立才执行下面缩进的代码
        parts.append("# Additional instructions\n\n" + config.system_prompt_append.strip())  # 往列表末尾追加一个元素
    return "\n\n".join(part.strip() for part in parts if part.strip())  # 返回结果并结束当前函数；没有值就返回 None


def compaction_prompt(cwd: Path) -> str:  # 定义函数 compaction_prompt：self 相当于 Java 的 this，必须写在第一个参数
    return (  # 返回结果并结束当前函数；没有值就返回 None
        "You are summarising a coding session so another assistant can continue the "  # 执行一行 Python 代码
        "work without the full transcript. Produce a detailed, factual summary in "  # 执行一行 Python 代码
        "markdown with these sections:\n\n"  # 执行一行 Python 代码
        "1. **User requests** -- every task and constraint the user gave (verbatim where "  # 执行一行 Python 代码
        "wording matters).\n"  # 执行一行 Python 代码
        "2. **Work done** -- files created/modified with paths, key decisions, commands "  # 执行一行 Python 代码
        "run and their outcomes.\n"  # 执行一行 Python 代码
        "3. **Current state** -- what works, what is broken, tests status.\n"  # 执行一行 Python 代码
        "4. **Next steps** -- concrete remaining work, open questions, blockers.\n"  # 执行一行 Python 代码
        "5. **Important context** -- gotchas, credentials-free config details, user "  # 执行一行 Python 代码
        "preferences, exact identifiers.\n\n"  # 执行一行 Python 代码
        "Include exact file paths, function names and error messages. Do not invent. "  # 执行一行 Python 代码
        f"The working directory is {cwd}."  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
