"""Rich 渲染组件：Markdown、diff、工具结果、待办列表等。

把“数据 -> Rich renderable”的逻辑集中在这里，widgets.py 只负责布局和交互。

视觉语言来自 Claude Code 终端界面：
  - 暖炭背景（#1e1d1b）+ 陶土橙强调色（#d97757）+ 浅橙渐变标题；
  - 只有 diff 使用真正的卡片，其它内容靠行首符号、缩进和色阶分层；
  - 工具调用是一行 `└ Name arg  ✓ 0.4s`，输出用 `⎿` 缩进；
  - 字号无法在终端里改，但可以通过减少粗体、收紧留白让视觉更轻。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import difflib  # 导入 difflib 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from rich import box  # 从指定模块导入名称（相对导入时点号表示当前包）
from rich.console import Group  # 从指定模块导入名称（相对导入时点号表示当前包）
from rich.markdown import Markdown as RichMarkdown  # 从指定模块导入名称（相对导入时点号表示当前包）
from rich.panel import Panel  # 从指定模块导入名称（相对导入时点号表示当前包）
from rich.rule import Rule  # 从指定模块导入名称（相对导入时点号表示当前包）
from rich.table import Table  # 从指定模块导入名称（相对导入时点号表示当前包）
from rich.text import Text  # 从指定模块导入名称（相对导入时点号表示当前包）

from .. import __version__  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..utils import human_tokens  # 从指定模块导入名称（相对导入时点号表示当前包）

# ── 设计令牌（暖炭 Terminal Noir）────────────────────────────────────
BG = "#1e1d1b"            # 页面背景：暖炭（参考界面）
SURFACE = "#262523"       # 输入框 / 卡片表面
SURFACE_2 = "#2a2927"     # 胶囊、浮层
SURFACE_3 = "#33312e"     # 悬停
LINE = "#4d4b48"          # 常规分隔线 / 卡片边框（参考 BORDER）
LINE_SOFT = "#3a3835"     # 极淡分隔线 / 时间线（参考 SEP）
TEXT = "#e8e6e3"          # 主文字（参考 FG）
TEXT_STRONG = "#f5f2ed"   # 标题
MUTED = "#a8a59f"         # 次要文字
DIM = "#8a8a85"           # 弱化文字（参考 DIM）
FAINT = "#5f5e5b"         # 提示 / 时间（参考 FAINT）
ACCENT = "#d97757"        # Claude 陶土橙
ACCENT_SOFT = "#f5b98f"   # 浅橙（渐变起点）
ACCENT_DIM = "#8f4f38"    # 橙色边框
GREEN = "#8db78d"         # 成功（参考工具结果绿）
GREEN_TEXT = "#b7dbb7"    # diff 新增文字
GREEN_BG = "#1c241c"      # diff 新增行背景
RED = "#ff7b72"           # 错误
RED_TEXT = "#ffb0ab"      # diff 删除文字
RED_BG = "#261a19"        # diff 删除行背景
BLUE = "#7fb0e6"          # 读取类工具 / 链接
PURPLE = "#c297ff"        # 编辑类工具 / 变量名
YELLOW = "#e3b341"        # 进行中 / 警告
CYAN = "#56d4dd"          # 网页 / 提示

# 渐变标题：浅橙 → Claude 橙（逐字符插值）
GRAD_START = (0xF5, 0xB9, 0x8F)  # 给变量 GRAD_START 赋值；冒号后面是类型提示，不强制检查
GRAD_END = (0xD9, 0x77, 0x57)  # 给变量 GRAD_END 赋值；冒号后面是类型提示，不强制检查
# 转圈图标：四象限圆循环旋转，像一个转动的圆环。
# 实测 conhost 默认字体支持 ◐◓◑◒，而 ► 在部分字体里会变成方框，
# 所以转圈只用这四个字符，保证 cmd.exe 下不乱码。
SPINNER = ("◐", "◓", "◑", "◒")  # 给变量 SPINNER 赋值；冒号后面是类型提示，不强制检查

# 工具名按类别取色：只改变名字本身，避免整行花花绿绿。
TOOL_COLORS = {  # 给变量 TOOL_COLORS 赋值；冒号后面是类型提示，不强制检查
    "Read": BLUE,  # 执行一行 Python 代码
    "Grep": BLUE,  # 执行一行 Python 代码
    "Glob": BLUE,  # 执行一行 Python 代码
    "LS": BLUE,  # 执行一行 Python 代码
    "Edit": PURPLE,  # 执行一行 Python 代码
    "Write": PURPLE,  # 执行一行 Python 代码
    "MultiEdit": PURPLE,  # 执行一行 Python 代码
    "Bash": GREEN,  # 执行一行 Python 代码
    "BashOutput": GREEN,  # 执行一行 Python 代码
    "KillShell": GREEN,  # 执行一行 Python 代码
    "TodoWrite": YELLOW,  # 执行一行 Python 代码
    "Task": PURPLE,  # 执行一行 Python 代码
    "AskUserQuestion": PURPLE,  # 执行一行 Python 代码
    "ExitPlanMode": PURPLE,  # 执行一行 Python 代码
    "WebFetch": CYAN,  # 执行一行 Python 代码
    "WebSearch": CYAN,  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def tool_name_style(name: str) -> str:  # 定义函数 tool_name_style：self 相当于 Java 的 this，必须写在第一个参数
    """返回工具名的 Rich 颜色。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    return TOOL_COLORS.get(name, TEXT)  # 返回结果并结束当前函数；没有值就返回 None


def gradient_text(text: str, *, bold: bool = True) -> Text:  # 定义函数 gradient_text：self 相当于 Java 的 this，必须写在第一个参数
    """水平渐变文字：逐字符在浅橙与 Claude 橙之间插值。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    out = Text()  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    n = max(len(text) - 1, 1)  # 给变量 n 赋值；冒号后面是类型提示，不强制检查
    for index, char in enumerate(text):  # 循环遍历：依次取出序列里的每个元素
        k = index / n  # 给变量 k 赋值；冒号后面是类型提示，不强制检查
        r = int(GRAD_START[0] + (GRAD_END[0] - GRAD_START[0]) * k)  # 给变量 r 赋值；冒号后面是类型提示，不强制检查
        g = int(GRAD_START[1] + (GRAD_END[1] - GRAD_START[1]) * k)  # 给变量 g 赋值；冒号后面是类型提示，不强制检查
        b = int(GRAD_START[2] + (GRAD_END[2] - GRAD_START[2]) * k)  # 给变量 b 赋值；冒号后面是类型提示，不强制检查
        style = f"#{r:02x}{g:02x}{b:02x}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if bold:  # 条件判断：条件成立才执行下面缩进的代码
            style = f"bold {style}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        out.append(char, style=style)  # 往列表末尾追加一个元素
    return out  # 返回结果并结束当前函数；没有值就返回 None


def version_pill(version: str) -> Text:  # 定义函数 version_pill：self 相当于 Java 的 this，必须写在第一个参数
    """反色版本胶囊：深色字落在橙底上。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    pill = Text()  # 给变量 pill 赋值；冒号后面是类型提示，不强制检查
    pill.append(f" v{version} ", style=f"bold {BG} on {ACCENT}")  # 往列表末尾追加一个元素
    return pill  # 返回结果并结束当前函数；没有值就返回 None


# ── ASCII Logo（ANSI Shadow 风格，每字母宽 9，6 行等高）───────────────
_LETTERS = {  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "C": (" ██████╗ ", "██╔════╝ ", "██║      ", "██║      ",  # 执行一行 Python 代码
          "╚██████╗ ", " ╚═════╝ "),  # 执行一行 Python 代码
    "L": ("██╗      ", "██║      ", "██║      ", "██║      ",  # 执行一行 Python 代码
          "███████╗ ", "╚══════╝ "),  # 执行一行 Python 代码
    "A": (" █████╗  ", "██╔══██╗ ", "███████║ ", "██╔══██║ ",  # 执行一行 Python 代码
          "██║  ██║ ", "╚═╝  ╚═╝ "),  # 执行一行 Python 代码
    "U": ("██╗   ██╗", "██║   ██║", "██║   ██║", "██║   ██║",  # 执行一行 Python 代码
          "╚██████╔╝", " ╚═════╝ "),  # 执行一行 Python 代码
    "D": ("██████╗  ", "██╔══██╗ ", "██║  ██║ ", "██║  ██║ ",  # 执行一行 Python 代码
          "██████╔╝ ", "╚═════╝  "),  # 执行一行 Python 代码
    "E": ("███████╗ ", "██╔════╝ ", "█████╗   ", "██╔══╝   ",  # 执行一行 Python 代码
          "███████╗ ", "╚══════╝ "),  # 执行一行 Python 代码
    "P": ("██████╗  ", "██╔══██╗ ", "██████╔╝ ", "██╔═══╝  ",  # 执行一行 Python 代码
          "██║      ", "╚═╝      "),  # 执行一行 Python 代码
    "Y": ("██╗   ██╗", "╚██╗ ██╔╝", " ╚████╔╝ ", "  ╚██╔╝  ",  # 执行一行 Python 代码
          "   ██║   ", "   ╚═╝   "),  # 执行一行 Python 代码
    # ── YOTCODE 用到的字母 ───────────────────────────────────────────
    "V": ("██╗   ██╗", "██║   ██║", "██║   ██║", "╚██╗ ██╔╝",  # 执行一行 Python 代码
          " ╚████╔╝ ", "  ╚═══╝  "),  # 执行一行 Python 代码
    "I": ("   ██╗   ", "   ██║   ", "   ██║   ", "   ██║   ",  # 执行一行 Python 代码
          "   ██║   ", "   ╚═╝   "),  # 执行一行 Python 代码
    "S": ("███████╗ ", "██╔════╝ ", "███████╗ ", "╚════██║ ",  # 执行一行 Python 代码
          "███████║ ", "╚══════╝ "),  # 执行一行 Python 代码
    "O": (" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║",  # 执行一行 Python 代码
          "╚██████╔╝", " ╚═════╝ "),  # 执行一行 Python 代码
    "N": ("███╗   ██╗", "████╗  ██║", "██╔██╗ ██║", "██║╚██╗██║",  # 执行一行 Python 代码
          "██║ ╚████║", "╚═╝  ╚═══╝"),  # 执行一行 Python 代码
    "K": ("██╔╗  ██╗", "██║╚██╗██║", "██║ ╚████║", "██║  ██╔╝",  # 执行一行 Python 代码
          "██║  ██║ ", "╚═╝  ╚═╝ "),  # 执行一行 Python 代码
    # 竖笔用实心块 ██（而非 ═══ 双横线），且每行严格 9 宽，
    # 避免笔画像断裂的短横、也避免后续字母整体错位一格。
    "T": ("████████╗", "╚══██╔══╝", "   ██║   ", "   ██║   ",  # 执行一行 Python 代码
          "   ██║   ", "   ╚═╝   "),  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def logo_renderable(word: str = "YOTCODE") -> Text:  # 定义函数 logo_renderable：self 相当于 Java 的 this，必须写在第一个参数
    """渐变 ASCII Logo：同一列的字符取同一渐变色，横向扫过整块 Logo。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    letters = tuple(_LETTERS[ch] for ch in word.upper())  # 给变量 letters 赋值；冒号后面是类型提示，不强制检查
    rows = ["".join(letter[i] for letter in letters) for i in range(6)]  # 给变量 rows 赋值；冒号后面是类型提示，不强制检查
    out = Text()  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    for row in rows:  # 循环遍历：依次取出序列里的每个元素
        out.append_text(gradient_text(row.rstrip(), bold=False))  # 执行一行 Python 代码
        out.append("\n")  # 往列表末尾追加一个元素
    return out  # 返回结果并结束当前函数；没有值就返回 None


def _chip(text: str, color: str, bg: str = SURFACE_2) -> Text:  # 定义函数 _chip：self 相当于 Java 的 this，必须写在第一个参数
    """用带背景的空格拼出一个胶囊标签，避免为一行文字画边框。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    chip = Text()  # 给变量 chip 赋值；冒号后面是类型提示，不强制检查
    chip.append(" ", style=f"on {bg}")  # 往列表末尾追加一个元素
    chip.append(text, style=f"{color} on {bg}")  # 往列表末尾追加一个元素
    chip.append(" ", style=f"on {bg}")  # 往列表末尾追加一个元素
    return chip  # 返回结果并结束当前函数；没有值就返回 None


def welcome_renderable(config: Config, resumed: bool = False,  # 定义函数 welcome_renderable：self 相当于 Java 的 this，必须写在第一个参数
                       session_title: str = "") -> Any:  # 给变量 session_title 赋值；冒号后面是类型提示，不强制检查
    """欢迎屏：新会话先展示渐变 ASCII Logo，再接圆角面板。

    风格参考 Claude Code：Logo 逐列渐变，版本是反色胶囊，
    快捷键用两列表格对齐，整块内容用低调的圆角边框收拢。
    恢复会话时不显示 Logo，保持紧凑。
    """
    from .. import __version__  # 从指定模块导入名称（相对导入时点号表示当前包）

    spec = config.spec  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
    model_label = config.model  # 给变量 model_label 赋值；冒号后面是类型提示，不强制检查
    if spec:  # 条件判断：条件成立才执行下面缩进的代码
        model_label += f"  {spec.context_label}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接

    # ── 标题：恢复会话用品牌；新会话已有大 Logo，改用轻量小标题 ──
    title = gradient_text("yotcode" if resumed else "quick start")  # 给变量 title 赋值；冒号后面是类型提示，不强制检查
    title.append("  ")  # 往列表末尾追加一个元素
    title.append_text(version_pill(__version__))  # 执行一行 Python 代码

    # ── 上下文信息：model / provider / mode / cwd ──────────────────
    info = Text()  # 给变量 info 赋值；冒号后面是类型提示，不强制检查
    info.append("model    ", style=FAINT)  # 往列表末尾追加一个元素
    info.append(model_label, style=TEXT)  # 往列表末尾追加一个元素
    info.append("\n")  # 往列表末尾追加一个元素
    info.append("provider ", style=FAINT)  # 往列表末尾追加一个元素
    info.append(config.provider, style=BLUE)  # 往列表末尾追加一个元素
    info.append("    ", style="")  # 往列表末尾追加一个元素
    info.append("mode ", style=FAINT)  # 往列表末尾追加一个元素
    info.append(config.permission_mode, style=GREEN)  # 往列表末尾追加一个元素
    if config.mock:  # 条件判断：条件成立才执行下面缩进的代码
        info.append("    ", style="")  # 往列表末尾追加一个元素
        info.append("offline demo", style=YELLOW)  # 往列表末尾追加一个元素

    cwd = Text()  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
    cwd.append("cwd ", style=FAINT)  # 往列表末尾追加一个元素
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        cwd_raw = str(config.cwd).replace("\\", "/")  # 给变量 cwd_raw 赋值；冒号后面是类型提示，不强制检查
        home = str(Path.home()).replace("\\", "/")  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
        if cwd_raw.lower().startswith(home.lower()):  # 条件判断：条件成立才执行下面缩进的代码
            cwd_raw = "~" + cwd_raw[len(home):]  # 给变量 cwd_raw 赋值；冒号后面是类型提示，不强制检查
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        cwd_raw = str(config.cwd)  # 给变量 cwd_raw 赋值；冒号后面是类型提示，不强制检查
    cwd.append(cwd_raw, style=DIM)  # 往列表末尾追加一个元素

    body: list[Any] = [info, cwd]  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    if resumed and session_title:  # 条件判断：条件成立才执行下面缩进的代码
        resume = Text()  # 给变量 resume 赋值；冒号后面是类型提示，不强制检查
        resume.append("resumed  ", style=YELLOW)  # 往列表末尾追加一个元素
        resume.append(session_title, style=DIM)  # 往列表末尾追加一个元素
        body.insert(1, resume)  # 执行一行 Python 代码

    panel = Panel(  # 给变量 panel 赋值；冒号后面是类型提示，不强制检查
        Group(*body),  # 执行一行 Python 代码
        title=title,  # 给变量 title 赋值；冒号后面是类型提示，不强制检查
        title_align="left",  # 给变量 title_align 赋值；冒号后面是类型提示，不强制检查
        box=box.ROUNDED,  # 给变量 box 赋值；冒号后面是类型提示，不强制检查
        border_style=LINE_SOFT,  # 给变量 border_style 赋值；冒号后面是类型提示，不强制检查
        padding=(0, 2),  # 给变量 padding 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if resumed:  # 条件判断：条件成立才执行下面缩进的代码
        return panel  # 返回结果并结束当前函数；没有值就返回 None
    # 新会话：渐变大 Logo 打头，隔一行再接面板，类似 Claude Code 启动画面
    return Group(logo_renderable(), Text(""), panel)  # 返回结果并结束当前函数；没有值就返回 None


def _limit_lines(text: str, limit: int) -> tuple[list[str], int]:  # 定义函数 _limit_lines：self 相当于 Java 的 this，必须写在第一个参数
    lines = text.splitlines()  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    if len(lines) <= limit:  # 条件判断：条件成立才执行下面缩进的代码
        return lines, 0  # 返回结果并结束当前函数；没有值就返回 None
    return lines[:limit], len(lines) - limit  # 返回结果并结束当前函数；没有值就返回 None


def _truncate_line(line: str, width: int = 400) -> str:  # 定义函数 _truncate_line：self 相当于 Java 的 this，必须写在第一个参数
    if len(line) <= width:  # 条件判断：条件成立才执行下面缩进的代码
        return line  # 返回结果并结束当前函数；没有值就返回 None
    return line[:width] + " …"  # 返回结果并结束当前函数；没有值就返回 None


def _join_lines(lines: list[Text]) -> Text:  # 定义函数 _join_lines：self 相当于 Java 的 this，必须写在第一个参数
    """用换行连接多行 Text，避免末尾多出一个空行。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if not lines:  # 条件判断：条件成立才执行下面缩进的代码
        return Text()  # 返回结果并结束当前函数；没有值就返回 None
    return Text("\n").join(lines)  # 返回结果并结束当前函数；没有值就返回 None


def _diff_counts(before: str, after: str) -> tuple[int, int]:  # 定义函数 _diff_counts：self 相当于 Java 的 this，必须写在第一个参数
    diff = difflib.unified_diff(  # 给变量 diff 赋值；冒号后面是类型提示，不强制检查
        before.replace("\r\n", "\n").splitlines(),  # 执行一行 Python 代码
        after.replace("\r\n", "\n").splitlines(),  # 执行一行 Python 代码
        lineterm="", n=0,  # 给变量 lineterm 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))  # 给变量 added 赋值；冒号后面是类型提示，不强制检查
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))  # 给变量 removed 赋值；冒号后面是类型提示，不强制检查
    return added, removed  # 返回结果并结束当前函数；没有值就返回 None


def diff_renderable(path: str, before: str, after: str, *, max_lines: int = 160,  # 定义函数 diff_renderable：self 相当于 Java 的 this，必须写在第一个参数
                    show_path: bool = True, show_stats: bool = True) -> Any:  # 给变量 show_path 赋值；冒号后面是类型提示，不强制检查
    """渲染一张带边框的 diff 卡片。

    卡片结构参考参考界面：顶部是文件名和 `+n −m`，下面每行由
    1 列符号 + 1 列代码组成；新增/删除行用很淡的绿色/红色背景铺满整行。
    用 Rich Table(expand=True) 而不是 Text，才能让背景色覆盖整行宽度。
    """
    before_lines = before.replace("\r\n", "\n").splitlines()  # 给变量 before_lines 赋值；冒号后面是类型提示，不强制检查
    after_lines = after.replace("\r\n", "\n").splitlines()  # 给变量 after_lines 赋值；冒号后面是类型提示，不强制检查
    diff = list(difflib.unified_diff(  # 给变量 diff 赋值；冒号后面是类型提示，不强制检查
        before_lines, after_lines,  # 执行一行 Python 代码
        fromfile=f"a/{path}" if show_path else "",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        tofile=f"b/{path}" if show_path else "",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        lineterm="", n=3,  # 给变量 lineterm 赋值；冒号后面是类型提示，不强制检查
    ))  # 执行一行 Python 代码
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))  # 给变量 added 赋值；冒号后面是类型提示，不强制检查
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))  # 给变量 removed 赋值；冒号后面是类型提示，不强制检查

    # 顶部：左边文件名（或 "diff"），右边统计。
    header = Table.grid(expand=True, padding=0)  # 给变量 header 赋值；冒号后面是类型提示，不强制检查
    header.add_column(ratio=1, no_wrap=True, overflow="ellipsis")  # 执行一行 Python 代码
    header.add_column(justify="right", no_wrap=True)  # 执行一行 Python 代码
    if show_path and path:  # 条件判断：条件成立才执行下面缩进的代码
        left = Text(str(path), style=f"bold {TEXT}")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    else:  # 否则：上面条件都不成立时执行这里
        left = Text("diff", style=FAINT)  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    stats = Text()  # 给变量 stats 赋值；冒号后面是类型提示，不强制检查
    if show_stats:  # 条件判断：条件成立才执行下面缩进的代码
        stats.append(f"+{added}", style=GREEN_TEXT)  # 往列表末尾追加一个元素
        stats.append("  ", style=FAINT)  # 往列表末尾追加一个元素
        stats.append(f"−{removed}", style=RED_TEXT)  # 往列表末尾追加一个元素
    header.add_row(left, stats)  # 执行一行 Python 代码

    if not diff:  # 条件判断：条件成立才执行下面缩进的代码
        body: list[Any] = [header, Rule(style=LINE_SOFT),  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
                           Text("(no changes)", style=DIM)]  # 执行一行 Python 代码
        return Panel(  # 返回结果并结束当前函数；没有值就返回 None
            Group(*body), box=box.ROUNDED, border_style=LINE,  # 执行一行 Python 代码
            padding=(0, 1), style="",  # 给变量 padding 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    rows = Table.grid(expand=True, padding=0, collapse_padding=True)  # 给变量 rows 赋值；冒号后面是类型提示，不强制检查
    rows.add_column(width=1, no_wrap=True)  # 执行一行 Python 代码
    rows.add_column(ratio=1, no_wrap=True, overflow="ellipsis")  # 执行一行 Python 代码

    shown = 0  # 给变量 shown 赋值；冒号后面是类型提示，不强制检查
    hidden = 0  # 给变量 hidden 赋值；冒号后面是类型提示，不强制检查
    for line in diff:  # 循环遍历：依次取出序列里的每个元素
        if line.startswith(("+++", "---")):  # 条件判断：条件成立才执行下面缩进的代码
            # 文件头已经在卡片顶部展示，不再重复。
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if shown >= max_lines:  # 条件判断：条件成立才执行下面缩进的代码
            hidden += 1  # 执行一行 Python 代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        line = _truncate_line(line, 600)  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
        if line.startswith("@@"):  # 条件判断：条件成立才执行下面缩进的代码
            sign = Text(" ", style=FAINT)  # 给变量 sign 赋值；冒号后面是类型提示，不强制检查
            code = Text(line, style=PURPLE)  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
            rows.add_row(sign, code)  # 执行一行 Python 代码
        elif line.startswith("+"):  # 否则如果：前面条件都不成立时，再判断这个条件
            sign = Text("+", style=GREEN_TEXT)  # 给变量 sign 赋值；冒号后面是类型提示，不强制检查
            code = Text(line[1:], style=GREEN_TEXT)  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
            rows.add_row(sign, code, style=f"on {GREEN_BG}")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        elif line.startswith("-"):  # 否则如果：前面条件都不成立时，再判断这个条件
            sign = Text("-", style=RED_TEXT)  # 给变量 sign 赋值；冒号后面是类型提示，不强制检查
            code = Text(line[1:], style=RED_TEXT)  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
            rows.add_row(sign, code, style=f"on {RED_BG}")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        else:  # 否则：上面条件都不成立时执行这里
            sign = Text(" ", style=FAINT)  # 给变量 sign 赋值；冒号后面是类型提示，不强制检查
            code = Text(line[1:] if line.startswith(" ") else line, style=MUTED)  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
            rows.add_row(sign, code)  # 执行一行 Python 代码
        shown += 1  # 执行一行 Python 代码

    body = [header, Rule(style=LINE_SOFT), rows]  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    if hidden:  # 条件判断：条件成立才执行下面缩进的代码
        body.append(Text(f"… {hidden} more diff lines", style=FAINT))  # 往列表末尾追加一个元素
    return Panel(  # 返回结果并结束当前函数；没有值就返回 None
        Group(*body), box=box.ROUNDED, border_style=LINE,  # 执行一行 Python 代码
        padding=(0, 1), style="",  # 给变量 padding 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _ansi_text(raw: str) -> Text:  # 定义函数 _ansi_text：self 相当于 Java 的 this，必须写在第一个参数
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        return Text.from_ansi(raw)  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return Text(raw)  # 返回结果并结束当前函数；没有值就返回 None


def grep_text(output: str) -> Text:  # 定义函数 grep_text：self 相当于 Java 的 this，必须写在第一个参数
    lines: list[Text] = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    for line in output.splitlines():  # 循环遍历：依次取出序列里的每个元素
        if line.startswith("--"):  # 条件判断：条件成立才执行下面缩进的代码
            lines.append(Text(line, style=FAINT))  # 往列表末尾追加一个元素
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        match = line.split(":", 2)  # 模式匹配：按值的结构分支执行（类似 Java switch 的增强版）
        if len(match) == 3 and match[1].isdigit():  # 条件判断：条件成立才执行下面缩进的代码
            parsed = Text()  # 给变量 parsed 赋值；冒号后面是类型提示，不强制检查
            parsed.append(match[0], style=BLUE)  # 往列表末尾追加一个元素
            parsed.append(":", style=FAINT)  # 往列表末尾追加一个元素
            parsed.append(match[1], style=YELLOW)  # 往列表末尾追加一个元素
            parsed.append(":", style=FAINT)  # 往列表末尾追加一个元素
            parsed.append(match[2], style=TEXT)  # 往列表末尾追加一个元素
            lines.append(parsed)  # 往列表末尾追加一个元素
        else:  # 否则：上面条件都不成立时执行这里
            lines.append(Text(line, style=MUTED))  # 往列表末尾追加一个元素
    return _join_lines(lines)  # 返回结果并结束当前函数；没有值就返回 None


def read_text(output: str) -> Text:  # 定义函数 read_text：self 相当于 Java 的 this，必须写在第一个参数
    """把 Read 工具的 `行号\\t内容` 输出渲染成带彩色行号的代码块。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    lines: list[Text] = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    for index, line in enumerate(output.splitlines()):  # 循环遍历：依次取出序列里的每个元素
        number = code = None  # 给变量 number 赋值；冒号后面是类型提示，不强制检查
        for separator in ("\t", "→"):  # 循环遍历：依次取出序列里的每个元素
            if separator in line:  # 条件判断：条件成立才执行下面缩进的代码
                left, right = line.split(separator, 1)  # 执行一行 Python 代码
                if left.strip().isdigit():  # 条件判断：条件成立才执行下面缩进的代码
                    number, code = left, right  # 执行一行 Python 代码
                    break  # 跳出当前循环，不再继续
        if number is not None:  # 条件判断：条件成立才执行下面缩进的代码
            parsed = Text()  # 给变量 parsed 赋值；冒号后面是类型提示，不强制检查
            parsed.append(number.rjust(5), style=FAINT)  # 往列表末尾追加一个元素
            parsed.append("  ", style=FAINT)  # 往列表末尾追加一个元素
            parsed.append(_truncate_line(code, 600), style=TEXT)  # 往列表末尾追加一个元素
            lines.append(parsed)  # 往列表末尾追加一个元素
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if index == 0 and " lines)" in line:  # 条件判断：条件成立才执行下面缩进的代码
            # Read 的第一行是 "path (N lines)"，用蓝色区分于正文。
            lines.append(Text(line, style=BLUE))  # 往列表末尾追加一个元素
        elif line.startswith("... ("):  # 否则如果：前面条件都不成立时，再判断这个条件
            lines.append(Text(line, style=FAINT))  # 往列表末尾追加一个元素
        else:  # 否则：上面条件都不成立时执行这里
            lines.append(Text(_truncate_line(line, 600), style=MUTED))  # 往列表末尾追加一个元素
    return _join_lines(lines)  # 返回结果并结束当前函数；没有值就返回 None


def paths_text(output: str) -> Text:  # 定义函数 paths_text：self 相当于 Java 的 this，必须写在第一个参数
    lines: list[Text] = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    for line in output.splitlines():  # 循环遍历：依次取出序列里的每个元素
        if line.startswith("...") or line.startswith("No "):  # 条件判断：条件成立才执行下面缩进的代码
            lines.append(Text(line, style=FAINT))  # 往列表末尾追加一个元素
        elif line.endswith("/"):  # 否则如果：前面条件都不成立时，再判断这个条件
            lines.append(Text(line, style=BLUE))  # 往列表末尾追加一个元素
        else:  # 否则：上面条件都不成立时执行这里
            lines.append(Text(line, style=TEXT))  # 往列表末尾追加一个元素
    return _join_lines(lines)  # 返回结果并结束当前函数；没有值就返回 None


def todos_renderable(todos: list[dict[str, Any]], *,  # 定义函数 todos_renderable：self 相当于 Java 的 this，必须写在第一个参数
                     show_header: bool = True) -> Text:  # 给变量 show_header 赋值；冒号后面是类型提示，不强制检查
    """任务清单：√ 完成 / ~ 进行中 / ○ 待办（全部用 CP437 安全字形）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    total = len(todos)  # 给变量 total 赋值；冒号后面是类型提示，不强制检查
    done = sum(1 for t in todos if t.get("status") == "completed")  # 安全读取字典的值：键不存在时返回默认值而不报错
    lines: list[Text] = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
    if show_header:  # 条件判断：条件成立才执行下面缩进的代码
        head = Text()  # 给变量 head 赋值；冒号后面是类型提示，不强制检查
        head.append("Tasks", style=ACCENT)  # 往列表末尾追加一个元素
        head.append("  ", style=FAINT)  # 往列表末尾追加一个元素
        filled = 10 if not total else round(done / total * 10)  # 给变量 filled 赋值；冒号后面是类型提示，不强制检查
        for index in range(10):  # 循环遍历：依次取出序列里的每个元素
            head.append("█" if index < filled else "░",  # 往列表末尾追加一个元素
                        style=GREEN if index < filled else LINE)  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
        head.append(f"  {done}/{total}", style=FAINT)  # 往列表末尾追加一个元素
        lines.append(head)  # 往列表末尾追加一个元素
    for todo in todos:  # 循环遍历：依次取出序列里的每个元素
        status = todo.get("status")  # 安全读取字典的值：键不存在时返回默认值而不报错
        content = str(todo.get("content") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        line = Text()  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
        if status == "completed":  # 条件判断：条件成立才执行下面缩进的代码
            line.append("  √ ", style=GREEN)  # 往列表末尾追加一个元素
            line.append(content, style=f"strike {FAINT}")  # 往列表末尾追加一个元素
        elif status == "in_progress":  # 否则如果：前面条件都不成立时，再判断这个条件
            line.append("  ~ ", style=ACCENT)  # 往列表末尾追加一个元素
            line.append(content, style=TEXT)  # 往列表末尾追加一个元素
        else:  # 否则：上面条件都不成立时执行这里
            line.append("  ○ ", style=FAINT)  # 往列表末尾追加一个元素
            line.append(content, style=MUTED)  # 往列表末尾追加一个元素
        lines.append(line)  # 往列表末尾追加一个元素
    return _join_lines(lines)  # 返回结果并结束当前函数；没有值就返回 None


def with_gutter(body: Any, marker: str = "└") -> Table:  # 定义函数 with_gutter：self 相当于 Java 的 this，必须写在第一个参数
    """给工具输出加 Claude Code 式的 `└` 引导线。

    用 Rich 的两列表格实现：左列只有首行有 `└`，右列承载真正的输出。
    这样多行输出会自动在右侧缩进，而不会每行都重复符号。
    """
    if isinstance(body, str):  # 条件判断：条件成立才执行下面缩进的代码
        body = Text(body)  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    grid = Table.grid(padding=(0, 1), expand=True)  # 给变量 grid 赋值；冒号后面是类型提示，不强制检查
    grid.add_column(width=2, no_wrap=True)  # 执行一行 Python 代码
    grid.add_column(ratio=1)  # 执行一行 Python 代码
    grid.add_row(Text(marker, style=FAINT), body)  # 执行一行 Python 代码
    return grid  # 返回结果并结束当前函数；没有值就返回 None


def tool_body(tool_name: str, data: dict[str, Any], output: str,  # 定义函数 tool_body：self 相当于 Java 的 this，必须写在第一个参数
              diff: tuple[str, str, str] | None = None, *,  # 给变量 diff 赋值；冒号后面是类型提示，不强制检查
              expanded: bool = False, error: bool = False,  # 给变量 expanded 赋值；冒号后面是类型提示，不强制检查
              progress: str = "", meta: dict[str, Any] | None = None,  # 给变量 progress 赋值；冒号后面是类型提示，不强制检查
              duration: float = 0.0) -> Any:  # 给变量 duration 赋值；冒号后面是类型提示，不强制检查
    limit = 400 if expanded else 10  # 给变量 limit 赋值；冒号后面是类型提示，不强制检查
    meta = meta or {}  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查

    if tool_name in ("Edit", "MultiEdit", "Write") and diff:  # 条件判断：条件成立才执行下面缩进的代码
        path, before, after = diff  # 执行一行 Python 代码
        return diff_renderable(  # 返回结果并结束当前函数；没有值就返回 None
            path, before, after,  # 执行一行 Python 代码
            max_lines=400 if expanded else 40,  # 给变量 max_lines 赋值；冒号后面是类型提示，不强制检查
            show_path=False,  # 给变量 show_path 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    if tool_name == "Bash":  # 条件判断：条件成立才执行下面缩进的代码
        # 命令本身已经显示在工具标题 `Bash(...)` 里，正文直接从输出开始。
        if not output or output.strip() in ("", "(no output)"):  # 条件判断：条件成立才执行下面缩进的代码
            exit_code = meta.get("exit_code")  # 安全读取字典的值：键不存在时返回默认值而不报错
            label = "done" if not error else "failed"  # 给变量 label 赋值；冒号后面是类型提示，不强制检查
            if exit_code is not None:  # 条件判断：条件成立才执行下面缩进的代码
                label = f"exit {exit_code}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            return Text(f"√ {label}" if not error else f"x {label}",  # 返回结果并结束当前函数；没有值就返回 None
                        style=GREEN if not error else RED)  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
        lines, hidden = _limit_lines(output, limit)  # 执行一行 Python 代码
        text = _ansi_text("\n".join(lines))  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if hidden:  # 条件判断：条件成立才执行下面缩进的代码
            text.append(f"\n… {hidden} lines hidden (ctrl+o to expand)", style=FAINT)  # 往列表末尾追加一个元素
        return text  # 返回结果并结束当前函数；没有值就返回 None

    if tool_name == "TodoWrite":  # 条件判断：条件成立才执行下面缩进的代码
        todos = data.get("todos") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
        return todos_renderable(todos, show_header=False)  # 返回结果并结束当前函数；没有值就返回 None

    if tool_name == "Read":  # 条件判断：条件成立才执行下面缩进的代码
        lines, hidden = _limit_lines(output, limit)  # 执行一行 Python 代码
        text = read_text("\n".join(lines))  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if hidden:  # 条件判断：条件成立才执行下面缩进的代码
            text.append(f"\n… {hidden} lines hidden (ctrl+o to expand)", style=FAINT)  # 往列表末尾追加一个元素
        return text  # 返回结果并结束当前函数；没有值就返回 None

    if tool_name == "Grep":  # 条件判断：条件成立才执行下面缩进的代码
        lines, hidden = _limit_lines(output, limit)  # 执行一行 Python 代码
        text = grep_text("\n".join(lines))  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if hidden:  # 条件判断：条件成立才执行下面缩进的代码
            text.append(f"\n… {hidden} lines hidden", style=FAINT)  # 往列表末尾追加一个元素
        return text  # 返回结果并结束当前函数；没有值就返回 None

    if tool_name in ("Glob", "LS"):  # 条件判断：条件成立才执行下面缩进的代码
        lines, hidden = _limit_lines(output, limit)  # 执行一行 Python 代码
        text = paths_text("\n".join(lines))  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if hidden:  # 条件判断：条件成立才执行下面缩进的代码
            text.append(f"\n… {hidden} lines hidden", style=FAINT)  # 往列表末尾追加一个元素
        return text  # 返回结果并结束当前函数；没有值就返回 None

    if tool_name == "Task":  # 条件判断：条件成立才执行下面缩进的代码
        parts: list[Text] = []  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
        if progress:  # 条件判断：条件成立才执行下面缩进的代码
            for line in progress.splitlines()[-limit:]:  # 循环遍历：依次取出序列里的每个元素
                parts.append(Text(line[:500], style=FAINT))  # 往列表末尾追加一个元素
        if output:  # 条件判断：条件成立才执行下面缩进的代码
            lines, hidden = _limit_lines(output, limit)  # 执行一行 Python 代码
            if progress:  # 条件判断：条件成立才执行下面缩进的代码
                parts.append(Text(""))  # 往列表末尾追加一个元素
            parts.append(Text(  # 往列表末尾追加一个元素
                "\n".join(_truncate_line(line, 300) for line in lines),  # 执行一行 Python 代码
                style=TEXT,  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
            ))  # 执行一行 Python 代码
            if hidden:  # 条件判断：条件成立才执行下面缩进的代码
                parts.append(Text(f"… {hidden} lines hidden", style=FAINT))  # 往列表末尾追加一个元素
        return _join_lines(parts) if parts else Text("(no output)", style=FAINT)  # 返回结果并结束当前函数；没有值就返回 None

    if tool_name in ("WebFetch", "WebSearch", "Write"):  # 条件判断：条件成立才执行下面缩进的代码
        lines, hidden = _limit_lines(output, limit)  # 执行一行 Python 代码
        text = Text(  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
            "\n".join(_truncate_line(line, 500) for line in lines),  # 执行一行 Python 代码
            style=RED if error else TEXT,  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if hidden:  # 条件判断：条件成立才执行下面缩进的代码
            text.append(f"\n… {hidden} lines hidden (ctrl+o to expand)", style=FAINT)  # 往列表末尾追加一个元素
        return text  # 返回结果并结束当前函数；没有值就返回 None

    lines, hidden = _limit_lines(output or "(no output)", limit)  # 执行一行 Python 代码
    text = Text(  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        "\n".join(_truncate_line(line, 400) for line in lines),  # 执行一行 Python 代码
        style=RED if error else TEXT,  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if hidden:  # 条件判断：条件成立才执行下面缩进的代码
        text.append(f"\n… {hidden} lines hidden", style=FAINT)  # 往列表末尾追加一个元素
    return text  # 返回结果并结束当前函数；没有值就返回 None


def result_preview(result_text: str, max_chars: int = 400) -> str:  # 定义函数 result_preview：self 相当于 Java 的 this，必须写在第一个参数
    text = result_text.strip().replace("\n", " ")  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
    return text[:max_chars] + ("…" if len(text) > max_chars else "")  # 返回结果并结束当前函数；没有值就返回 None


def info_renderable(title: str, body_markdown: str) -> Group:  # 定义函数 info_renderable：self 相当于 Java 的 this，必须写在第一个参数
    head = Text()  # 给变量 head 赋值；冒号后面是类型提示，不强制检查
    head.append("• ", style=ACCENT)  # 往列表末尾追加一个元素
    head.append(title, style=ACCENT_SOFT)  # 往列表末尾追加一个元素
    return Group(head, Text(""), RichMarkdown(body_markdown))  # 返回结果并结束当前函数；没有值就返回 None


def usage_text(usage, cost: float) -> Text:  # 定义函数 usage_text：self 相当于 Java 的 this，必须写在第一个参数
    text = Text()  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
    text.append(human_tokens(usage.prompt_tokens), style=TEXT)  # 往列表末尾追加一个元素
    text.append(" in / ", style=FAINT)  # 往列表末尾追加一个元素
    text.append(human_tokens(usage.output_tokens), style=TEXT)  # 往列表末尾追加一个元素
    text.append(" out", style=FAINT)  # 往列表末尾追加一个元素
    if cost > 0:  # 条件判断：条件成立才执行下面缩进的代码
        text.append("  ·  ", style=FAINT)  # 往列表末尾追加一个元素
        text.append(f"${cost:.4f}", style=GREEN)  # 往列表末尾追加一个元素
    return text  # 返回结果并结束当前函数；没有值就返回 None
