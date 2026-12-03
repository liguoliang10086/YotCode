"""聊天记录组件与输入框。

AssistantMessage 用一个小型“排空任务”平滑消费流式文本：
模型可能在一秒内推来几百个小片段，如果每个片段都立即 append Markdown，
Textual 会忙于重排导致卡顿；_drain() 每次合并当前缓冲区、渲染后再让出
20ms，从而既保持流畅又不会丢字。

布局参考新版 Claude Code：
  - 用户消息用 `❯` 开头，助手消息用 `⏺` 开头；
  - 工具调用是一行 `└ Name arg  ✓ 0.4s`，输出用 `⎿` 缩进；
  - 顶部一行上下文胶囊，底部一行状态与上下文进度；
  - 不用大卡片，只有 diff 是真正的卡片。

Java 背景速览（本文件常见写法）
--------------------------------
* ``class X(Static):``：继承 Textual 的控件类，等价于 Java 的 extends Widget；
  ``compose()`` 返回子控件列表，类似 Java Swing 的自定义 Component 组装。
* ``@on(Click)``：装饰器注册事件监听器，Java 里要 addMouseListener。
* ``asyncio.create_task(self._drain())``：把异步方法放到后台跑，不阻塞当前事件处理；
  Java 里类似 executor.submit(...)。
* ``self.set_timer(0.02, ...)``：定时器，20ms 后再执行一次，用来批量合并流式文本。
* ``difflib.unified_diff(...)``：标准库生成 diff，类似 Java 的 diff-match-patch 库。
* ``dataclasses.replace(obj, ...)``：复制对象并替换部分字段，比逐个赋值安全。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import dataclasses  # 导入 dataclasses 模块，之后可以用 模块名.功能 调用
import difflib  # 导入 difflib 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import TYPE_CHECKING, Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from rich.style import Style  # 从指定模块导入名称（相对导入时点号表示当前包）
from rich.text import Text  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual import events  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.app import ComposeResult  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.containers import Horizontal, Vertical  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.widgets import Collapsible, Markdown, OptionList, Static, TextArea  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.widgets._text_area import TextAreaTheme  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.widgets.option_list import Option  # 从指定模块导入名称（相对导入时点号表示当前包）

from .. import __version__  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..types import Block, ImageBlock, TextBlock  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..utils import display_path, format_duration, git_info  # 从指定模块导入名称（相对导入时点号表示当前包）
from .render import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    ACCENT,  # 执行一行 Python 代码
    ACCENT_SOFT,  # 执行一行 Python 代码
    BLUE,  # 执行一行 Python 代码
    CYAN,  # 执行一行 Python 代码
    DIM,  # 执行一行 Python 代码
    FAINT,  # 执行一行 Python 代码
    GREEN,  # 执行一行 Python 代码
    MUTED,  # 执行一行 Python 代码
    PURPLE,  # 执行一行 Python 代码
    RED,  # 执行一行 Python 代码
    SPINNER,  # 执行一行 Python 代码
    SURFACE_2,  # 执行一行 Python 代码
    TEXT,  # 执行一行 Python 代码
    YELLOW,  # 执行一行 Python 代码
    gradient_text,  # 执行一行 Python 代码
    info_renderable,  # 执行一行 Python 代码
    todos_renderable,  # 执行一行 Python 代码
    tool_body,  # 执行一行 Python 代码
    tool_name_style,  # 执行一行 Python 代码
    version_pill,  # 执行一行 Python 代码
    welcome_renderable,  # 执行一行 Python 代码
    with_gutter,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

if TYPE_CHECKING:  # pragma: no cover
    from .app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）


def _short_cwd(cwd: Path, limit: int = 48) -> str:  # 定义函数 _short_cwd：self 相当于 Java 的 this，必须写在第一个参数
    raw = str(cwd).replace("\\", "/")  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
    home = str(Path.home()).replace("\\", "/")  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    if raw.lower().startswith(home.lower()):  # 条件判断：条件成立才执行下面缩进的代码
        raw = "~" + raw[len(home):]  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
    if len(raw) <= limit:  # 条件判断：条件成立才执行下面缩进的代码
        return raw  # 返回结果并结束当前函数；没有值就返回 None
    parts = raw.split("/")  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    tail = "/".join(parts[-3:])  # 给变量 tail 赋值；冒号后面是类型提示，不强制检查
    return "…/" + tail if len(tail) + 2 <= limit else "…" + raw[-limit:]  # 返回结果并结束当前函数；没有值就返回 None


def _model_label(model: str, context_label: str) -> str:  # 定义函数 _model_label：self 相当于 Java 的 this，必须写在第一个参数
    label = (context_label or "").strip()  # 给变量 label 赋值；冒号后面是类型提示，不强制检查
    if label and label != "?":  # 条件判断：条件成立才执行下面缩进的代码
        return f"{model}  ·  {label}"  # 返回结果并结束当前函数；没有值就返回 None
    return model  # 返回结果并结束当前函数；没有值就返回 None


def _model_pill(model: str, context_label: str) -> Text:  # 定义函数 _model_pill：self 相当于 Java 的 this，必须写在第一个参数
    """模型胶囊：深色背景上的蓝字，长度只包住文字本身。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    label = (context_label or "").strip()  # 给变量 label 赋值；冒号后面是类型提示，不强制检查
    pill = Text()  # 给变量 pill 赋值；冒号后面是类型提示，不强制检查
    pill.append(" ", style=f"on {SURFACE_2}")  # 往列表末尾追加一个元素
    pill.append(model, style=f"{BLUE} on {SURFACE_2}")  # 往列表末尾追加一个元素
    if label and label != "?":  # 条件判断：条件成立才执行下面缩进的代码
        pill.append(f" · {label}", style=f"{FAINT} on {SURFACE_2}")  # 往列表末尾追加一个元素
    pill.append(" ", style=f"on {SURFACE_2}")  # 往列表末尾追加一个元素
    return pill  # 返回结果并结束当前函数；没有值就返回 None


def _branch_pill(branch: str) -> Text:  # 定义函数 _branch_pill：self 相当于 Java 的 this，必须写在第一个参数
    branch = branch[:18] + ("…" if len(branch) > 18 else "")  # 给变量 branch 赋值；冒号后面是类型提示，不强制检查
    pill = Text()  # 给变量 pill 赋值；冒号后面是类型提示，不强制检查
    pill.append(" ", style=f"on {SURFACE_2}")  # 往列表末尾追加一个元素
    pill.append("●", style=f"{GREEN} on {SURFACE_2}")  # 往列表末尾追加一个元素
    pill.append(f" {branch} ", style=f"{MUTED} on {SURFACE_2}")  # 往列表末尾追加一个元素
    return pill  # 返回结果并结束当前函数；没有值就返回 None


class HeaderBar(Horizontal):  # 定义类 HeaderBar，继承 Horizontal
    """顶部一行式上下文条：品牌、路径、分支/模型胶囊、快捷键提示。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, config: Config) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(id="header")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.config = config  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        # 品牌：浅橙→陶土橙渐变字 + 反色版本胶囊
        brand = gradient_text("yotcode")  # 给变量 brand 赋值；冒号后面是类型提示，不强制检查
        brand.append("  ")  # 往列表末尾追加一个元素
        brand.append_text(version_pill(__version__))  # 执行一行 Python 代码
        yield Static(brand, classes="brand", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

        # 竖向细分隔：把品牌与路径信息分开
        yield Static(Text("│", style=FAINT), classes="sep", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

        # 路径：短路径（符号全部用 CP437 安全字形，cmd.exe 不乱码）
        cwd = Text()  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        cwd.append("► ", style=FAINT)  # 往列表末尾追加一个元素
        cwd.append(_short_cwd(self.config.cwd), style=DIM)  # 往列表末尾追加一个元素
        yield Static(cwd, classes="cwd", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

        branch = ""  # 给变量 branch 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            branch = str(git_info(self.config.cwd).get("branch") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            branch = ""  # 给变量 branch 赋值；冒号后面是类型提示，不强制检查
        if branch:  # 条件判断：条件成立才执行下面缩进的代码
            yield Static(_branch_pill(branch), classes="branch", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            _model_pill(self.config.model, self.config.model_context_label()),  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
            classes="model",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            id="header-model",  # 给变量 id 赋值；冒号后面是类型提示，不强制检查
            markup=False,  # 给变量 markup 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        key = Text()  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        key.append(" ^P ", style=f"{DIM} on {SURFACE_2}")  # 往列表末尾追加一个元素
        yield Static(key, classes="keyhint", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    def update_model(self, model: str, context_label: str) -> None:  # 定义函数 update_model：self 相当于 Java 的 this，必须写在第一个参数
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.query_one("#header-model", Static).update(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                _model_pill(model, context_label)  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整


class WelcomePanel(Static):  # 定义类 WelcomePanel，继承 Static
    def __init__(self, config: Config, resumed: bool = False,  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
                 session_title: str = "") -> None:  # 给变量 session_title 赋值；冒号后面是类型提示，不强制检查
        super().__init__(  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
            welcome_renderable(config, resumed, session_title),  # 执行一行 Python 代码
            classes="welcome",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class UserMessage(Vertical):  # 定义类 UserMessage，继承 Vertical
    """用户消息：`>` + 正文，正文自动换行并对齐到符号右侧。

    图标参考 Claude Code：用户输入用橙色右尖括号。
    支持附件：若传入 list[Block]，图片/文件会以一行占位标签显示在正文下方，
    让用户和模型都能看到"这条消息带了哪些附件"。终端 TUI 不渲染缩略图，
    只显示 `[图片 name.png]` / `[文件 xxx]` 这样的标记。
    """

    def __init__(self, content: str | list[Block]) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(classes="user-message")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        # 兼容旧调用：传进来的是 str，转成 TextBlock 统一处理。
        self.blocks: list[Block] = (  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            [TextBlock(content)] if isinstance(content, str) else list(content)  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        from ..attachments import describe_block  # 延迟导入，避免循环依赖

        # 正文：`>` 图标 + 所有文本块拼接。
        text_parts = [b.text for b in self.blocks if isinstance(b, TextBlock)]  # 给变量 text_parts 赋值；冒号后面是类型提示，不强制检查
        text = "\n".join(part for part in text_parts if part)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        with Horizontal(classes="user-line"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield Static(">", classes="msg-bullet user-bullet", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(Text(text, style=TEXT), classes="user-text", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        # 附件：图片 / 文件各占一行占位标记。
        for block in self.blocks:  # 循环遍历：依次取出序列里的每个元素
            if isinstance(block, ImageBlock):  # 条件判断：条件成立才执行下面缩进的代码
                name = getattr(block, "filename", None) or block.media_type  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
                yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    Text(f"  [图片] {name}", style=ACCENT_SOFT),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                    classes="user-attachment",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
                    markup=False,  # 给变量 markup 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            elif not isinstance(block, TextBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
                yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    Text(f"  {describe_block(block)}", style=DIM),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                    classes="user-attachment",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
                    markup=False,  # 给变量 markup 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class AssistantMessage(Horizontal):  # 定义类 AssistantMessage，继承 Horizontal
    """A streaming markdown block, prefixed by a Claude-style bullet.

    图标参考 Claude Code：助手回答用实心圆点 `●`（对应官方的 ⏺）。
    """

    def __init__(self, initial: str = "") -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(classes="assistant-message")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self._buffer = initial  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._ready = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._mounted = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._drain_task: asyncio.Task | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        yield Static("●", classes="msg-bullet assistant-bullet", markup=False)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield Markdown("", classes="assistant-md")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        self._mounted = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if self._ready and self._buffer:  # 条件判断：条件成立才执行下面缩进的代码
            self._kick()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def start(self) -> None:  # 定义函数 start：self 相当于 Java 的 this，必须写在第一个参数
        self._ready = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if self._mounted and self._buffer:  # 条件判断：条件成立才执行下面缩进的代码
            self._kick()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def feed(self, text: str) -> None:  # 定义函数 feed：self 相当于 Java 的 this，必须写在第一个参数
        self._buffer += text  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if self._ready and self._mounted:  # 条件判断：条件成立才执行下面缩进的代码
            self._kick()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _kick(self) -> None:  # 定义函数 _kick：self 相当于 Java 的 this，必须写在第一个参数
        if self._drain_task is None or self._drain_task.done():  # 条件判断：条件成立才执行下面缩进的代码
            self._drain_task = asyncio.get_running_loop().create_task(self._drain())  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    async def _drain(self) -> None:  # 定义异步函数 _drain：调用时要 await，不会卡住整个程序
        """把缓冲区里的增量成批刷到 Markdown 组件，避免每个 token 都重排。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        markdown = self.query_one(Markdown)  # 给变量 markdown 赋值；冒号后面是类型提示，不强制检查
        while self._buffer:  # 循环：只要条件成立就反复执行
            chunk, self._buffer = self._buffer, ""  # 执行一行 Python 代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                await markdown.append(chunk)  # 等待异步操作完成，期间让出执行权给别的任务
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                return  # 返回结果并结束当前函数；没有值就返回 None
            await asyncio.sleep(0.02)  # 等待异步操作完成，期间让出执行权给别的任务

    async def finish(self) -> None:  # 定义异步函数 finish：调用时要 await，不会卡住整个程序
        if self._drain_task is not None:  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                await self._drain_task  # 等待异步操作完成，期间让出执行权给别的任务
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整
        if self._buffer:  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                await self.query_one(Markdown).append(self._buffer)  # 等待异步操作完成，期间让出执行权给别的任务
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整
            self._buffer = ""  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class ThinkingPanel(Collapsible):  # 定义类 ThinkingPanel，继承 Collapsible
    def __init__(self) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        self._text = ""  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._body = Static(Text("", style=f"italic {DIM}"), classes="thinking-body")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        super().__init__(self._body, title="thinking", collapsed=True,  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
                         classes="thinking-panel")  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查

    def feed(self, text: str) -> None:  # 定义函数 feed：self 相当于 Java 的 this，必须写在第一个参数
        self._text += text  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._body.update(Text(self._text, style=f"italic {DIM}"))  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接

    def finish(self) -> None:  # 定义函数 finish：self 相当于 Java 的 this，必须写在第一个参数
        if self._text:  # 条件判断：条件成立才执行下面缩进的代码
            self.title = f"thinking · {len(self._text)} chars"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接


class ToolHeader(Horizontal):  # 定义类 ToolHeader，继承 Horizontal
    """一行工具标题：`└ Read  src/app.py   ✓ 0.4s`。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, card: "ToolCard", tool_name: str, summary: str) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(classes="tool-header")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.card = card  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.tool_name = tool_name  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.summary = summary  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        summary = " ".join((summary or "").split())  # 给变量 summary 赋值；冒号后面是类型提示，不强制检查
        if len(summary) > 100:  # 条件判断：条件成立才执行下面缩进的代码
            summary = summary[:99] + "…"  # 给变量 summary 赋值；冒号后面是类型提示，不强制检查
        self._mark = Static("└", classes="tool-mark", markup=False)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._label = Static(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            Text(tool_name, style=tool_name_style(tool_name)),  # 执行一行 Python 代码
            classes="tool-name",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            markup=False,  # 给变量 markup 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self._arg = Static(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            Text(summary, style=MUTED) if summary else "",  # 执行一行 Python 代码
            classes="tool-arg",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            markup=False,  # 给变量 markup 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self._status = Static("", classes="tool-status", markup=False)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._duration = Static("", classes="tool-duration", markup=False)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        # 左侧是树形分支符号，中间是名字和参数，右侧是状态与耗时。
        yield self._mark  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self._label  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self._arg  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self._status  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self._duration  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    def on_click(self, event: events.Click) -> None:  # 定义函数 on_click：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        self.card.toggle()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_status(self, icon: str, css_class: str) -> None:  # 定义函数 set_status：self 相当于 Java 的 this，必须写在第一个参数
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self._status.update(Text(icon, style={  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                "done": GREEN,  # 执行一行 Python 代码
                "error": RED,  # 执行一行 Python 代码
                "waiting": CYAN,  # 执行一行 Python 代码
                "running": YELLOW,  # 执行一行 Python 代码
            }.get(css_class, FAINT)))  # 安全读取字典的值：键不存在时返回默认值而不报错
            self._status.remove_class("done", "error", "waiting", "running")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            self._status.add_class(css_class)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def set_duration(self, duration: float) -> None:  # 定义函数 set_duration：self 相当于 Java 的 this，必须写在第一个参数
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self._duration.update(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                Text(format_duration(duration), style=FAINT) if duration else ""  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整


class ToolCard(Vertical):  # 定义类 ToolCard，继承 Vertical
    def __init__(self, block: Any, tool: Any,  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
                 diff: tuple[str, str, str] | None = None) -> None:  # 给变量 diff 赋值；冒号后面是类型提示，不强制检查
        super().__init__(classes="tool-card running")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.block = block  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.tool = tool  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.diff = diff  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.result: Any = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.duration = 0.0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.expanded = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.progress = ""  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._body = Static("", classes="tool-body")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._body.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._footer = Static("", classes="tool-footer")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._header = ToolHeader(self, block.name, tool.summary(block.input)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                                  if tool is not None else "")  # 条件判断：条件成立才执行下面缩进的代码

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        yield self._header  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self._body  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self._footer  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        self._refresh_body()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- state -------------------------------------------------------------
    def set_waiting(self) -> None:  # 定义函数 set_waiting：self 相当于 Java 的 this，必须写在第一个参数
        self._header.set_status("○", "waiting")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._body.update(with_gutter(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            Text("Waiting for permission…", style=f"italic {YELLOW}")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        ))  # 执行一行 Python 代码
        self._body.display = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_running(self) -> None:  # 定义函数 set_running：self 相当于 Java 的 this，必须写在第一个参数
        self.remove_class("waiting")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.add_class("running")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._header.set_status("~", "running")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if self.result is None and not self.progress:  # 条件判断：条件成立才执行下面缩进的代码
            self._body.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_result(self, result: Any, duration: float = 0.0) -> None:  # 定义函数 set_result：self 相当于 Java 的 this，必须写在第一个参数
        self.result = result  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.duration = duration  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.remove_class("running", "waiting")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if result.is_error:  # 条件判断：条件成立才执行下面缩进的代码
            self.add_class("error")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            self._header.set_status("x", "error")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        else:  # 否则：上面条件都不成立时执行这里
            self.add_class("done")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            self._header.set_status("√", "done")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._header.set_duration(duration)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._refresh_body()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def add_progress(self, text: str) -> None:  # 定义函数 add_progress：self 相当于 Java 的 this，必须写在第一个参数
        if not text:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        self.progress += text  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._refresh_body()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def toggle(self) -> None:  # 定义函数 toggle：self 相当于 Java 的 this，必须写在第一个参数
        self.expanded = not self.expanded  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._refresh_body()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- rendering ---------------------------------------------------------
    def _is_diff(self) -> bool:  # 定义函数 _is_diff：self 相当于 Java 的 this，必须写在第一个参数
        return bool(self.diff) and self.block.name in ("Edit", "MultiEdit", "Write")  # 返回结果并结束当前函数；没有值就返回 None

    def _refresh_body(self) -> None:  # 定义函数 _refresh_body：self 相当于 Java 的 this，必须写在第一个参数
        if self.result is None:  # 条件判断：条件成立才执行下面缩进的代码
            if self.progress:  # 条件判断：条件成立才执行下面缩进的代码
                self._body.update(with_gutter(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                    Text(self.progress[-4000:], style=FAINT)  # 执行一行 Python 代码
                ))  # 执行一行 Python 代码
                self._body.display = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            else:  # 否则：上面条件都不成立时执行这里
                self._body.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        self._body.display = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        output = self.result.text  # 给变量 output 赋值；冒号后面是类型提示，不强制检查
        body = tool_body(  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
            self.block.name, self.block.input, output,  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            diff=self.diff, expanded=self.expanded,  # 给变量 diff 赋值；冒号后面是类型提示，不强制检查
            error=self.result.is_error, progress=self.progress,  # 给变量 error 赋值；冒号后面是类型提示，不强制检查
            meta=getattr(self.result, "meta", {}) or {},  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
            duration=self.duration,  # 给变量 duration 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        # diff 本身就是一张卡片，再套 `⎿` 会显得拥挤。
        if self._is_diff():  # 条件判断：条件成立才执行下面缩进的代码
            self._body.update(body)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        else:  # 否则：上面条件都不成立时执行这里
            self._body.update(with_gutter(body))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

        if self._is_diff():  # 条件判断：条件成立才执行下面缩进的代码
            before = self.diff[1].replace("\r\n", "\n").splitlines()  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
            after = self.diff[2].replace("\r\n", "\n").splitlines()  # 给变量 after 赋值；冒号后面是类型提示，不强制检查
            total = len(list(difflib.unified_diff(before, after, lineterm="", n=3)))  # 给变量 total 赋值；冒号后面是类型提示，不强制检查
            has_more = total > 40  # 给变量 has_more 赋值；冒号后面是类型提示，不强制检查
            label = f"… {max(0, total - 40)} more diff lines · click to expand"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        else:  # 否则：上面条件都不成立时执行这里
            lines = len(output.splitlines())  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
            has_more = lines > 10  # 给变量 has_more 赋值；冒号后面是类型提示，不强制检查
            label = f"… {max(0, lines - 10)} more lines · click to expand"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if self.expanded:  # 条件判断：条件成立才执行下面缩进的代码
            self._footer.update(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                Text("click to collapse", style=FAINT) if has_more else ""  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        elif has_more:  # 否则如果：前面条件都不成立时，再判断这个条件
            self._footer.update(Text(label, style=FAINT))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        else:  # 否则：上面条件都不成立时执行这里
            self._footer.update("")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class TodoPanel(Static):  # 定义类 TodoPanel，继承 Static
    def __init__(self) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__("", classes="todo-panel")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def update_todos(self, todos: list[dict[str, Any]]) -> None:  # 定义函数 update_todos：self 相当于 Java 的 this，必须写在第一个参数
        self.todos = todos  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if not todos:  # 条件判断：条件成立才执行下面缩进的代码
            self.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        self.display = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.update(todos_renderable(todos))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class InfoPanel(Static):  # 定义类 InfoPanel，继承 Static
    def __init__(self, title: str, body: str) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(info_renderable(title, body), classes="info-panel")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()

    @classmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def markdown(cls, title: str, body: str) -> "InfoPanel":  # 定义函数 markdown：self 相当于 Java 的 this，必须写在第一个参数
        panel = cls(title, "")  # 给变量 panel 赋值；冒号后面是类型提示，不强制检查
        panel.update_markdown(title, body)  # 执行一行 Python 代码
        return panel  # 返回结果并结束当前函数；没有值就返回 None

    @classmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def plain(cls, title: str, body: str) -> "InfoPanel":  # 定义函数 plain：self 相当于 Java 的 this，必须写在第一个参数
        """报告类信息用纯文本渲染：没有 Markdown 列表的额外上下留白。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        panel = cls(title, "")  # 给变量 panel 赋值；冒号后面是类型提示，不强制检查
        panel.update_plain(title, body)  # 执行一行 Python 代码
        return panel  # 返回结果并结束当前函数；没有值就返回 None

    def update_markdown(self, title: str, body: str) -> None:  # 定义函数 update_markdown：self 相当于 Java 的 this，必须写在第一个参数
        self.update(info_renderable(title, body))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def update_plain(self, title: str, body: str) -> None:  # 定义函数 update_plain：self 相当于 Java 的 this，必须写在第一个参数
        renderable = Text()  # 给变量 renderable 赋值；冒号后面是类型提示，不强制检查
        renderable.append("• ", style=ACCENT)  # 往列表末尾追加一个元素
        renderable.append(title, style=ACCENT_SOFT)  # 往列表末尾追加一个元素
        renderable.append("\n")  # 往列表末尾追加一个元素
        for line in body.splitlines():  # 循环遍历：依次取出序列里的每个元素
            stripped = line.strip()  # 给变量 stripped 赋值；冒号后面是类型提示，不强制检查
            if not stripped:  # 条件判断：条件成立才执行下面缩进的代码
                renderable.append("\n")  # 往列表末尾追加一个元素
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            if line.startswith("- "):  # 条件判断：条件成立才执行下面缩进的代码
                renderable.append("  • ", style=FAINT)  # 往列表末尾追加一个元素
                renderable.append(line[2:], style=TEXT)  # 往列表末尾追加一个元素
            elif stripped.endswith(":") and len(stripped) < 48:  # 否则如果：前面条件都不成立时，再判断这个条件
                renderable.append("  " + line, style=ACCENT_SOFT)  # 往列表末尾追加一个元素
            elif line.startswith("  "):  # 否则如果：前面条件都不成立时，再判断这个条件
                renderable.append("  " + line, style=DIM)  # 往列表末尾追加一个元素
            else:  # 否则：上面条件都不成立时执行这里
                renderable.append("  " + line, style=MUTED)  # 往列表末尾追加一个元素
            renderable.append("\n")  # 往列表末尾追加一个元素
        self.update(renderable)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class NoticePanel(Static):  # 定义类 NoticePanel，继承 Static
    def __init__(self, message: str, level: str = "info") -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        color = {"error": RED, "warning": YELLOW, "success": GREEN}.get(level, DIM)  # 安全读取字典的值：键不存在时返回默认值而不报错
        icon = {"error": "x", "warning": "!", "success": "√"}.get(level, "·")  # 安全读取字典的值：键不存在时返回默认值而不报错
        renderable = Text()  # 给变量 renderable 赋值；冒号后面是类型提示，不强制检查
        renderable.append(f"{icon} ", style=color)  # 往列表末尾追加一个元素
        renderable.append(message, style=color if level != "info" else DIM)  # 往列表末尾追加一个元素
        super().__init__(renderable, classes="notice-panel", markup=False)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()


class ThinkingIndicator(Static):  # 定义类 ThinkingIndicator，继承 Static
    """对话流里的转圈指示器：`◐ Thinking 3s`，出现在用户消息下方。

    样式参考 Claude Code：一个灰色的小圆环在转，后面跟着灰色的 Thinking
    文字，整体弱化，不抢正文的视觉重心。输入框下方的状态栏不再重复显示
    thinking，避免同一件事出现两次。
    """

    def __init__(self) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__("", classes="thinking-indicator", markup=False)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self._index = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._start = 0.0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._timer = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        self._start = time.monotonic()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._timer = self.set_interval(0.12, self._tick)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._tick()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _tick(self) -> None:  # 定义函数 _tick：self 相当于 Java 的 this，必须写在第一个参数
        self._index = (self._index + 1) % len(SPINNER)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        glyph = SPINNER[self._index]  # 给变量 glyph 赋值；冒号后面是类型提示，不强制检查
        secs = int(time.monotonic() - self._start)  # 给变量 secs 赋值；冒号后面是类型提示，不强制检查
        text = Text()  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        # 转圈和文字都用灰色：思考是背景噪音，正文才是主角
        text.append(f"{glyph} ", style=MUTED)  # 往列表末尾追加一个元素
        text.append("Thinking", style=DIM)  # 往列表末尾追加一个元素
        if secs:  # 条件判断：条件成立才执行下面缩进的代码
            text.append(f" {secs}s", style=FAINT)  # 往列表末尾追加一个元素
        self.update(text)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def stop(self) -> None:  # 定义函数 stop：self 相当于 Java 的 this，必须写在第一个参数
        if self._timer is not None:  # 条件判断：条件成立才执行下面缩进的代码
            self._timer.stop()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            self._timer = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class StatusBar(Static):  # 定义类 StatusBar，继承 Static
    """单行底栏：整行作为一个 Static 更新。

    conhost 下把左右两段分别 update，会在切换模式时留下上一行残影；
    这里拼成一整行一次性写入，避免差量渲染产生重复状态栏。
    """

    def __init__(self) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__("", id="status")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self._left: Text = Text("")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._right: Text = Text("")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_index = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_label = ""  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_color = ACCENT  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_start = 0.0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_timer = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_left(self, text: str | Text, color: str = DIM) -> None:  # 定义函数 set_left：self 相当于 Java 的 this，必须写在第一个参数
        self.stop_spinner()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._left = text if isinstance(text, Text) else Text(text, style=color)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._refresh_line()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_right(self, text: str | Text, color: str = FAINT) -> None:  # 定义函数 set_right：self 相当于 Java 的 this，必须写在第一个参数
        self._right = text if isinstance(text, Text) else Text(text, style=color)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._refresh_line()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_resize(self) -> None:  # 定义函数 on_resize：self 相当于 Java 的 this，必须写在第一个参数
        self._refresh_line()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def start_spinner(self, label: str, color: str = ACCENT) -> None:  # 定义函数 start_spinner：self 相当于 Java 的 this，必须写在第一个参数
        """启动转圈指示器：► Label… 3s（状态栏左侧）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        self._spin_label = label  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_color = color  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_start = time.monotonic()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._spin_index = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._render_spinner()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if self._spin_timer is None:  # 条件判断：条件成立才执行下面缩进的代码
            self._spin_timer = self.set_interval(0.12, self._tick_spinner)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def stop_spinner(self) -> None:  # 定义函数 stop_spinner：self 相当于 Java 的 this，必须写在第一个参数
        if self._spin_timer is not None:  # 条件判断：条件成立才执行下面缩进的代码
            self._spin_timer.stop()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            self._spin_timer = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _tick_spinner(self) -> None:  # 定义函数 _tick_spinner：self 相当于 Java 的 this，必须写在第一个参数
        self._spin_index = (self._spin_index + 1) % len(SPINNER)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._render_spinner()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _render_spinner(self) -> None:  # 定义函数 _render_spinner：self 相当于 Java 的 this，必须写在第一个参数
        glyph = SPINNER[self._spin_index]  # 给变量 glyph 赋值；冒号后面是类型提示，不强制检查
        secs = int(time.monotonic() - self._spin_start)  # 给变量 secs 赋值；冒号后面是类型提示，不强制检查
        text = Text()  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        text.append(f"{glyph} ", style=ACCENT)  # 往列表末尾追加一个元素
        text.append(self._spin_label, style=self._spin_color)  # 往列表末尾追加一个元素
        text.append(f" {secs}s", style=FAINT)  # 往列表末尾追加一个元素
        self._left = text  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._refresh_line()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _refresh_line(self) -> None:  # 定义函数 _refresh_line：self 相当于 Java 的 this，必须写在第一个参数
        # 首帧布局前 size 可能是 0；此时写整行会让 Rich 把内容按 1 列折行，
        # conhost 下这些折行会残留在输入框和状态栏之间。等 on_resize 拿到真实
        # 宽度再渲染。
        content_width = getattr(self, "content_size", self.size).width  # 给变量 content_width 赋值；冒号后面是类型提示，不强制检查
        if content_width <= 1:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        # 末尾留一列空白，避免 conhost wrap-pending 把整屏上滚。
        width = content_width - 1  # 给变量 width 赋值；冒号后面是类型提示，不强制检查
        left = self._left  # 给变量 left 赋值；冒号后面是类型提示，不强制检查
        right = self._right  # 给变量 right 赋值；冒号后面是类型提示，不强制检查
        left_len = len(left.plain)  # 给变量 left_len 赋值；冒号后面是类型提示，不强制检查
        right_len = len(right.plain)  # 给变量 right_len 赋值；冒号后面是类型提示，不强制检查
        if left_len + right_len + 1 > width:  # 条件判断：条件成立才执行下面缩进的代码
            keep = max(width - right_len - 1, 0)  # 给变量 keep 赋值；冒号后面是类型提示，不强制检查
            left = Text(left.plain[:keep], style=left.style)  # 给变量 left 赋值；冒号后面是类型提示，不强制检查
            left_len = len(left.plain)  # 给变量 left_len 赋值；冒号后面是类型提示，不强制检查
        gap = max(1, width - left_len - right_len)  # 给变量 gap 赋值；冒号后面是类型提示，不强制检查
        line = Text()  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
        line.append_text(left)  # 执行一行 Python 代码
        line.append(" " * gap)  # 往列表末尾追加一个元素
        line.append_text(right)  # 执行一行 Python 代码
        # 硬性禁止折行：即使某帧 width 计算偏小，底栏也只能被裁切，绝不能
        # 溢出成第二行——conhost 下多出的那一行会留在屏幕上，表现为“多行
        # 状态栏 / 多行重发”。
        line.no_wrap = True  # 执行一行 Python 代码
        line.overflow = "crop"  # 执行一行 Python 代码
        self.update(line)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class SendHint(Static):  # 定义类 SendHint，继承 Static
    """输入框右侧的发送按钮，点击等价于回车。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    def __init__(self, owner: "PromptArea") -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(">", id="send-hint", markup=False)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.owner = owner  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._last_click = 0.0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_click(self, event: events.Click) -> None:  # 定义函数 on_click：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        # 防抖：conhost 下鼠标停在底栏附近时，一次物理点击偶尔会被 Windows
        # 上报成多次 Click，导致同一条消息被重复发送（多行“重发”）。
        now = time.monotonic()  # 给变量 now 赋值；冒号后面是类型提示，不强制检查
        if now - self._last_click < 0.25:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        self._last_click = now  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.owner.prompt.focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.owner.submit()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


class PromptTextArea(TextArea):  # 定义类 PromptTextArea，继承 TextArea
    """TextArea with Claude-Code-ish key handling.

    注意：prompt 被包在 `#prompt-row` 这个 Horizontal 里，所以不能再用
    `self.parent` 找 PromptArea；进入输入框时把 owner 引用传进来即可。
    """

    owner: "PromptArea | None" = None  # 给变量 owner 赋值；冒号后面是类型提示，不强制检查

    async def _on_key(self, event: events.Key) -> None:  # 定义异步函数 _on_key：调用时要 await，不会卡住整个程序
        key = event.key  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        owner = self.owner  # 给变量 owner 赋值；冒号后面是类型提示，不强制检查
        # Ctrl+Shift+V / Ctrl+Alt+V：显式从系统剪贴板读取截图作为图片附件。
        if key in ("ctrl+shift+v", "ctrl+alt+v"):  # 条件判断：条件成立才执行下面缩进的代码
            event.stop()  # 执行一行 Python 代码
            event.prevent_default()  # 执行一行 Python 代码
            if owner is not None:  # 条件判断：条件成立才执行下面缩进的代码
                owner.attach_clipboard_image()  # 执行一行 Python 代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        # Ctrl+V：终端粘贴截图时，图片位图不会随 Paste 事件进来（终端只能传文本，
        # 剪贴板是图片时往往只发这个按键、不发 Paste 事件）。所以在这里主动读一次
        # 系统剪贴板：有图片就作为附件；没有图片则放行，交给 TextArea 默认行为
        # 处理普通文本/文件路径的粘贴。
        if key == "ctrl+v" and owner is not None:  # 条件判断：条件成立才执行下面缩进的代码
            from ..attachments import clipboard_image_block  # 从指定模块导入名称（相对导入时点号表示当前包）
            block = clipboard_image_block()  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
            if block is not None:  # 条件判断：条件成立才执行下面缩进的代码
                event.stop()  # 执行一行 Python 代码
                event.prevent_default()  # 执行一行 Python 代码
                owner.add_attachments([block])  # 执行一行 Python 代码
                owner.yot.notify("已从剪贴板附加图片", severity="information")  # 执行一行 Python 代码
                return  # 返回结果并结束当前函数；没有值就返回 None
            # 没有图片：不拦截，继续走 TextArea 的 paste 流程。
        # 空输入时按 ? 打开帮助；有内容时正常输入问号。
        if key in ("question_mark", "?") and not self.text.strip():  # 条件判断：条件成立才执行下面缩进的代码
            event.stop()  # 执行一行 Python 代码
            event.prevent_default()  # 执行一行 Python 代码
            if owner is not None:  # 条件判断：条件成立才执行下面缩进的代码
                owner.yot.action_help()  # 执行一行 Python 代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        if key == "enter":  # 条件判断：条件成立才执行下面缩进的代码
            event.stop()  # 执行一行 Python 代码
            event.prevent_default()  # 执行一行 Python 代码
            if owner is not None:  # 条件判断：条件成立才执行下面缩进的代码
                # 补全面板开着时，回车 = 接受当前高亮的那一项（而不是把内容发出去）。
                # 没有补全面板时才是"发送"。
                if not owner.accept_completion():  # 条件判断：条件成立才执行下面缩进的代码
                    owner.submit()  # 执行一行 Python 代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        if key in ("ctrl+j", "shift+enter"):  # 条件判断：条件成立才执行下面缩进的代码
            event.stop()  # 执行一行 Python 代码
            event.prevent_default()  # 执行一行 Python 代码
            self.insert("\n")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        if key == "tab":  # 条件判断：条件成立才执行下面缩进的代码
            # Tab 只用于补全；没有补全时也吞掉，避免焦点跳出发送按钮。
            if owner is not None:  # 条件判断：条件成立才执行下面缩进的代码
                owner.accept_completion()  # 执行一行 Python 代码
            event.stop()  # 执行一行 Python 代码
            event.prevent_default()  # 执行一行 Python 代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        await super()._on_key(event)  # 等待异步操作完成，期间让出执行权给别的任务

    async def _on_paste(self, event: events.Paste) -> None:  # 定义异步函数 _on_paste：调用时要 await，不会卡住整个程序
        """粘贴处理，覆盖三类场景：

        1. 粘贴的是文件路径（资源管理器复制文件 / 拖放后的路径文本）→ 转成附件；
        2. 粘贴内容为空或纯空白（典型于终端里 Ctrl+V 一张截图：终端只传文本，
           位图不会随 Paste 事件进来）→ 尝试从系统剪贴板读图片作为附件；
        3. 其他有实义的文本（粘贴代码、普通文字）→ 走 TextArea 默认行为。

        Ctrl+Shift+V 仍可直接读剪贴板图片（见 _on_key），两种方式并存。
        """
        owner = self.owner  # 给变量 owner 赋值；冒号后面是类型提示，不强制检查
        if owner is None:  # 条件判断：条件成立才执行下面缩进的代码
            await super()._on_paste(event)  # 等待异步操作完成，期间让出执行权给别的任务
            return  # 返回结果并结束当前函数；没有值就返回 None

        text = event.text or ""  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if text.strip():  # 条件判断：条件成立才执行下面缩进的代码
            # 有实义文本：优先识别其中夹带的文件路径。
            from ..attachments import attachment_candidates  # 从指定模块导入名称（相对导入时点号表示当前包）
            candidates = attachment_candidates(text, owner.yot.config.cwd)  # 给变量 candidates 赋值；冒号后面是类型提示，不强制检查
            if candidates:  # 条件判断：条件成立才执行下面缩进的代码
                event.stop()  # 执行一行 Python 代码
                event.prevent_default()  # 执行一行 Python 代码
                owner.add_attachments(candidates)  # 执行一行 Python 代码
                owner.yot.notify(f"已附加 {len(candidates)} 个文件", severity="information")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                return  # 返回结果并结束当前函数；没有值就返回 None
            # 普通文本，按默认行为插入输入框，不去碰剪贴板里的残留图片。
            await super()._on_paste(event)  # 等待异步操作完成，期间让出执行权给别的任务
            return  # 返回结果并结束当前函数；没有值就返回 None

        # 空粘贴内容：尝试读系统剪贴板截图（Ctrl+V 截图时终端只给空文本）。
        from ..attachments import clipboard_image_block  # 从指定模块导入名称（相对导入时点号表示当前包）
        block = clipboard_image_block()  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
        if block is not None:  # 条件判断：条件成立才执行下面缩进的代码
            event.stop()  # 执行一行 Python 代码
            event.prevent_default()  # 执行一行 Python 代码
            owner.add_attachments([block])  # 执行一行 Python 代码
            owner.yot.notify("已从剪贴板附加图片", severity="information")  # 执行一行 Python 代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        await super()._on_paste(event)  # 等待异步操作完成，期间让出执行权给别的任务

    def action_cursor_up(self, select: bool = False) -> None:  # type: ignore[override]
        if not select and self.cursor_location[0] == 0 and self.owner is not None:  # 条件判断：条件成立才执行下面缩进的代码
            if self.owner.navigate_up():  # 条件判断：条件成立才执行下面缩进的代码
                return  # 返回结果并结束当前函数；没有值就返回 None
        super().action_cursor_up(select)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()

    def action_cursor_down(self, select: bool = False) -> None:  # type: ignore[override]
        total = max(1, len(self.text.splitlines()))  # 给变量 total 赋值；冒号后面是类型提示，不强制检查
        if not select and self.cursor_location[0] >= total - 1 and self.owner is not None:  # 条件判断：条件成立才执行下面缩进的代码
            if self.owner.navigate_down():  # 条件判断：条件成立才执行下面缩进的代码
                return  # 返回结果并结束当前函数；没有值就返回 None
        super().action_cursor_down(select)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()


class PromptArea(Vertical):  # 定义类 PromptArea，继承 Vertical
    def __init__(self, app: "YotCodeApp") -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(id="prompt-area")  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.yot = app  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.history: list[str] = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.history_pos = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._suppress = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._completion_token: tuple[int, int, str] | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        # 待发送附件列表：图片 ImageBlock / 文件 TextBlock，发送前展示成筹码。
        self.attachments: list[Block] = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.attachment_bar = Horizontal(id="attachment-bar")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.chevron = Static("> ", id="prompt-chevron", markup=False)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.prompt = PromptTextArea(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            soft_wrap=True, show_line_numbers=False, tab_behavior="focus",  # 给变量 soft_wrap 赋值；冒号后面是类型提示，不强制检查
            # 不使用 TextArea 自带的 placeholder：部分终端/宽度下 Textual 会
            # 把它重复渲染到多行，且光标会盖住首字母，故留空。
            placeholder="",  # 给变量 placeholder 赋值；冒号后面是类型提示，不强制检查
            id="prompt",  # 给变量 id 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self.prompt.owner = self  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        # 细光标：用下划线代替占满整格的实心反色块，视觉上更小、更像
        # Claude Code 的竖线光标。CSS 的组件类无法覆盖 theme.cursor_style，
        # 必须注册一个只改 cursor_style 的 TextAreaTheme。
        theme = TextAreaTheme.get_builtin_theme("monokai")  # 给变量 theme 赋值；冒号后面是类型提示，不强制检查
        if theme is not None:  # 条件判断：条件成立才执行下面缩进的代码
            self.prompt.register_theme(dataclasses.replace(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                theme,  # 执行一行 Python 代码
                name="yotcode-cursor",  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
                cursor_style=Style(color=ACCENT, underline=True),  # 给变量 cursor_style 赋值；冒号后面是类型提示，不强制检查
            ))  # 执行一行 Python 代码
            self.prompt.theme = "yotcode-cursor"  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.completions = OptionList(id="completions")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.send = SendHint(self)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        yield self.completions  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        yield self.attachment_bar  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
        with Horizontal(id="prompt-row"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield self.chevron  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield self.prompt  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield self.send  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        self.completions.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.attachment_bar.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.set_mode(self.yot.config.permission_mode)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        # 首帧布局可能改变输入框位置/高度，等布局稳定后再设置焦点与高度，
        # 避免光标落在旧坐标上（“输入框和输入焦点错位”）。
        self.yot.call_after_refresh(self._focus_and_size)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _focus_and_size(self) -> None:  # 定义函数 _focus_and_size：self 相当于 Java 的 this，必须写在第一个参数
        self._update_height()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.prompt.focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.yot.sync_cursor()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_mode(self, mode: str) -> None:  # 定义函数 set_mode：self 相当于 Java 的 this，必须写在第一个参数
        # 前缀一律占 2 列（不足补空格）。宽度恒定，切模式时 Horizontal 不会
        # 重新布局输入框边框——conhost 差量渲染下宽度变化会让旧边框行残留。
        prefixes = {  # 给变量 prefixes 赋值；冒号后面是类型提示，不强制检查
            "default": "> ",  # 执行一行 Python 代码
            "acceptEdits": ">>",  # 执行一行 Python 代码
            "plan": "# ",  # 执行一行 Python 代码
            "bypassPermissions": "! ",  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        colors = {  # 给变量 colors 赋值；冒号后面是类型提示，不强制检查
            "default": ACCENT,  # 执行一行 Python 代码
            "acceptEdits": GREEN,  # 执行一行 Python 代码
            "plan": BLUE,  # 执行一行 Python 代码
            "bypassPermissions": YELLOW,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self.chevron.update(prefixes.get(mode, "> "))  # 安全读取字典的值：键不存在时返回默认值而不报错
        self.chevron.styles.color = colors.get(mode, ACCENT)  # 安全读取字典的值：键不存在时返回默认值而不报错

    # -- attachments -------------------------------------------------------
    def add_attachments(self, blocks: list[Block]) -> None:  # 定义函数 add_attachments：self 相当于 Java 的 this，必须写在第一个参数
        """把附件加入待发送列表并刷新筹码条。超过上限时提示并截断。

        即使 blocks 为空也继续重建筹码条，让它始终与 self.attachments 一致；
        否则移除最后一个附件后旧筹码会残留在界面上。
        """
        from ..attachments import describe_block  # 延迟导入，避免循环依赖

        room = max(0, 10 - len(self.attachments))  # 给变量 room 赋值；冒号后面是类型提示，不强制检查
        added = blocks[:room]  # 给变量 added 赋值；冒号后面是类型提示，不强制检查
        self.attachments.extend(added)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if len(blocks) > room:  # 条件判断：条件成立才执行下面缩进的代码
            self.yot.notify("一次最多附加 10 个文件，其余已忽略", severity="warning")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        # 重建筹码条：每个附件一个可点击移除的标签（图标 + 文件名 + ×）。
        self.attachment_bar.remove_children()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        for index, block in enumerate(self.attachments):  # 循环遍历：依次取出序列里的每个元素
            # 图标用 ASCII（conhost 的 GBK/终端字体对 ▣ 等几何符号支持很差，
            # 会显示成方块）；图片标 IMG，文本文件标 TXT，文件名取不到时回退类型名。
            if isinstance(block, ImageBlock):  # 条件判断：条件成立才执行下面缩进的代码
                icon = "IMG"  # 给变量 icon 赋值；冒号后面是类型提示，不强制检查
                name = getattr(block, "filename", None) or "image.png"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
            else:  # 否则：上面条件都不成立时执行这里
                icon = "TXT"  # 给变量 icon 赋值；冒号后面是类型提示，不强制检查
                # 文本文件块内容是 <file path="...">，尽量抽出里面的文件名。
                name = self._attachment_name(block)  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
            label = Text.assemble(  # 给变量 label 赋值；冒号后面是类型提示，不强制检查
                (f"[", "#8f4f38"),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                (f"{icon}", "bold #f5b98f"),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                ("] ", "#8f4f38"),  # 执行一行 Python 代码
                (f"{name}", "#e8e6e3"),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                ("  x", "bold #d97757"),  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            chip = Static(label, classes="attachment-chip", markup=False)  # 给变量 chip 赋值；冒号后面是类型提示，不强制检查
            # 记住索引，点击时移除对应附件（见 on_click）。
            chip.index = index  # type: ignore[attr-defined]
            self.attachment_bar.mount(chip)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.attachment_bar.display = bool(self.attachments)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.yot.call_after_refresh(self._update_height)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def _attachment_name(block: Block) -> str:  # 定义函数 _attachment_name：self 相当于 Java 的 this，必须写在第一个参数
        """从附件块里取一个简短、可读的文件名用于筹码展示。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if isinstance(block, ImageBlock):  # 条件判断：条件成立才执行下面缩进的代码
            return getattr(block, "filename", None) or "image.png"  # 返回结果并结束当前函数；没有值就返回 None
        if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
            # 形如 <file path="a.py">\n...\n</file>，抽 path 属性。
            import re  # 导入 re 模块，之后可以用 模块名.功能 调用
            match = re.search(r'<file path="([^"]+)"', block.text)  # 模式匹配：按值的结构分支执行（类似 Java switch 的增强版）
            if match:  # 条件判断：条件成立才执行下面缩进的代码
                return match.group(1)  # 返回结果并结束当前函数；没有值就返回 None
            first = block.text.strip().splitlines()[0] if block.text.strip() else ""  # 给变量 first 赋值；冒号后面是类型提示，不强制检查
            return (first[:24] + "…") if len(first) > 24 else (first or "file")  # 返回结果并结束当前函数；没有值就返回 None
        return "attachment"  # 返回结果并结束当前函数；没有值就返回 None

    def on_click(self, event: events.Click) -> None:  # 定义函数 on_click：self 相当于 Java 的 this，必须写在第一个参数
        """点击附件筹码 × 移除该附件。

        Textual 8.x 的 Click 事件用 widget 表示「被点击的控件」，旧的 target
        属性已被移除；若仍访问 event.target，输入区任何点击都会抛
        AttributeError 导致应用退出。这里改用 event.widget 并做防御。
        """
        target = getattr(event, "widget", None)  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
        index = getattr(target, "index", None)  # 给变量 index 赋值；冒号后面是类型提示，不强制检查
        if index is not None and "attachment-chip" in (getattr(target, "classes", None) or ()):  # 条件判断：条件成立才执行下面缩进的代码
            event.stop()  # 执行一行 Python 代码
            self.remove_attachment(int(index))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def remove_attachment(self, index: int) -> None:  # 定义函数 remove_attachment：self 相当于 Java 的 this，必须写在第一个参数
        if 0 <= index < len(self.attachments):  # 条件判断：条件成立才执行下面缩进的代码
            self.attachments.pop(index)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            # 索引变了，整体重建筹码条。
            current = list(self.attachments)  # 给变量 current 赋值；冒号后面是类型提示，不强制检查
            self.attachments = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            self.add_attachments(current)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def attach_clipboard_image(self) -> None:  # 定义函数 attach_clipboard_image：self 相当于 Java 的 this，必须写在第一个参数
        """读取系统剪贴板截图作为图片附件（Pillow 已随项目安装）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        from ..attachments import clipboard_image_block  # 从指定模块导入名称（相对导入时点号表示当前包）
        block = clipboard_image_block()  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
        if block is None:  # 条件判断：条件成立才执行下面缩进的代码
            self.yot.notify(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                "剪贴板中没有图片，或无法读取剪贴板（请确认已安装 Pillow）",  # 执行一行 Python 代码
                severity="warning",  # 给变量 severity 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            return  # 返回结果并结束当前函数；没有值就返回 None
        self.add_attachments([block])  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.yot.notify("已从剪贴板附加图片", severity="information")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- submission / history ---------------------------------------------
    def submit(self) -> None:  # 定义函数 submit：self 相当于 Java 的 this，必须写在第一个参数
        from ..attachments import merge_prompt_blocks  # 从指定模块导入名称（相对导入时点号表示当前包）
        text = self.prompt.text.strip()  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if not text and not self.attachments:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        # 把文字和附件合并成内容块一起发出；没有附件时仍是单 TextBlock，
        # 旧的处理逻辑（! / # / 命令前缀）在 handle_submit 里照常工作。
        content: str | list[Block] = (  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
            merge_prompt_blocks(text, list(self.attachments))  # 执行一行 Python 代码
            if self.attachments else text  # 条件判断：条件成立才执行下面缩进的代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        self.history.append(text)  # 往列表末尾追加一个元素
        self.history_pos = len(self.history)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.prompt.clear()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.attachments.clear()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.attachment_bar.remove_children()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.attachment_bar.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._hide_completions()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.yot.handle_submit(content)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def navigate_up(self) -> bool:  # 定义函数 navigate_up：self 相当于 Java 的 this，必须写在第一个参数
        if self.completions.display and self.completions.option_count:  # 条件判断：条件成立才执行下面缩进的代码
            self.completions.action_cursor_up()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return True  # 返回结果并结束当前函数；没有值就返回 None
        if not self.history:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        if self.history_pos == 0:  # 条件判断：条件成立才执行下面缩进的代码
            return True  # 返回结果并结束当前函数；没有值就返回 None
        self.history_pos -= 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._set_text(self.history[self.history_pos])  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        return True  # 返回结果并结束当前函数；没有值就返回 None

    def navigate_down(self) -> bool:  # 定义函数 navigate_down：self 相当于 Java 的 this，必须写在第一个参数
        if self.completions.display and self.completions.option_count:  # 条件判断：条件成立才执行下面缩进的代码
            self.completions.action_cursor_down()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return True  # 返回结果并结束当前函数；没有值就返回 None
        if not self.history:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        if self.history_pos >= len(self.history) - 1:  # 条件判断：条件成立才执行下面缩进的代码
            self.history_pos = len(self.history)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            self._set_text("")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return True  # 返回结果并结束当前函数；没有值就返回 None
        self.history_pos += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._set_text(self.history[self.history_pos])  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        return True  # 返回结果并结束当前函数；没有值就返回 None

    def _set_text(self, text: str) -> None:  # 定义函数 _set_text：self 相当于 Java 的 this，必须写在第一个参数
        self._suppress = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.prompt.load_text(text)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        last_row = max(0, len(text.splitlines()) - 1)  # 给变量 last_row 赋值；冒号后面是类型提示，不强制检查
        line = text.splitlines()[-1] if text else ""  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
        self.prompt.move_cursor((last_row, len(line)))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._suppress = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._update_height()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- completions -------------------------------------------------------
    def accept_completion(self) -> bool:  # 定义函数 accept_completion：self 相当于 Java 的 this，必须写在第一个参数
        if not self.completions.display or not self.completions.option_count:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        option = self.completions.highlighted_option or self.completions.get_option_at_index(0)  # 给变量 option 赋值；冒号后面是类型提示，不强制检查
        if option is None or option.id is None:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        value = str(option.id)  # 给变量 value 赋值；冒号后面是类型提示，不强制检查
        token = self._completion_token  # 给变量 token 赋值；冒号后面是类型提示，不强制检查
        if token is None:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        start, end, _ = token  # 执行一行 Python 代码
        prefix = self.prompt.text[:start]  # 给变量 prefix 赋值；冒号后面是类型提示，不强制检查
        suffix = self.prompt.text[end:]  # 给变量 suffix 赋值；冒号后面是类型提示，不强制检查
        insert = value + ("" if value.endswith("/") else " ")  # 给变量 insert 赋值；冒号后面是类型提示，不强制检查
        new_text = prefix + insert + suffix  # 给变量 new_text 赋值；冒号后面是类型提示，不强制检查
        self._suppress = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.prompt.load_text(new_text)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        row = new_text[:start + len(insert)].count("\n")  # 给变量 row 赋值；冒号后面是类型提示，不强制检查
        col = len(new_text[:start + len(insert)].split("\n")[-1])  # 给变量 col 赋值；冒号后面是类型提示，不强制检查
        self.prompt.move_cursor((row, col))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._suppress = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._hide_completions()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._update_height()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        return True  # 返回结果并结束当前函数；没有值就返回 None

    def _hide_completions(self) -> None:  # 定义函数 _hide_completions：self 相当于 Java 的 this，必须写在第一个参数
        self.completions.display = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._completion_token = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.yot.call_after_refresh(self.yot.sync_cursor)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _current_token(self) -> tuple[int, int, str] | None:  # 定义函数 _current_token：self 相当于 Java 的 this，必须写在第一个参数
        text = self.prompt.text  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        row, col = self.prompt.cursor_location  # 执行一行 Python 代码
        lines = text.splitlines(keepends=True)  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        if row >= len(lines):  # 条件判断：条件成立才执行下面缩进的代码
            cursor = len(text)  # 给变量 cursor 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            cursor = sum(len(line) for line in lines[:row]) + col  # 给变量 cursor 赋值；冒号后面是类型提示，不强制检查
        before = text[:cursor]  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
        match = None  # 模式匹配：按值的结构分支执行（类似 Java switch 的增强版）
        for index in range(len(before) - 1, -1, -1):  # 循环遍历：依次取出序列里的每个元素
            if before[index].isspace():  # 条件判断：条件成立才执行下面缩进的代码
                match = index + 1  # 模式匹配：按值的结构分支执行（类似 Java switch 的增强版）
                break  # 跳出当前循环，不再继续
        start = 0 if match is None else match  # 给变量 start 赋值；冒号后面是类型提示，不强制检查
        token = before[start:]  # 给变量 token 赋值；冒号后面是类型提示，不强制检查
        if not token or token[0] not in "/@":  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        if token.startswith("/") and start != 0:  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        return start, cursor, token  # 返回结果并结束当前函数；没有值就返回 None

    def on_text_area_changed(self, event: TextArea.Changed) -> None:  # 定义函数 on_text_area_changed：self 相当于 Java 的 this，必须写在第一个参数
        if event.text_area is not self.prompt:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        self._update_height()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if self._suppress:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        token = self._current_token()  # 给变量 token 赋值；冒号后面是类型提示，不强制检查
        if token is None:  # 条件判断：条件成立才执行下面缩进的代码
            self._hide_completions()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        start, end, value = token  # 执行一行 Python 代码
        if value.startswith("/"):  # 条件判断：条件成立才执行下面缩进的代码
            items = self.yot.command_completions(value[1:])  # 给变量 items 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            items = self.yot.file_completions(value[1:])  # 给变量 items 赋值；冒号后面是类型提示，不强制检查
        if not items:  # 条件判断：条件成立才执行下面缩进的代码
            self._hide_completions()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        self._completion_token = (start, end, value)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.completions.clear_options()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        for display, insert, description in items[:40]:  # 循环遍历：依次取出序列里的每个元素
            prompt = Text()  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
            prompt.append(display, style=f"bold {TEXT}")  # 往列表末尾追加一个元素
            if description:  # 条件判断：条件成立才执行下面缩进的代码
                prompt.append("  " + description, style=FAINT)  # 往列表末尾追加一个元素
            self.completions.add_option(Option(prompt, id=insert))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.completions.display = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if self.completions.option_count:  # 条件判断：条件成立才执行下面缩进的代码
            self.completions.highlighted = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        # 补全列表弹出会移动输入框，布局稳定后同步真实光标
        self.yot.call_after_refresh(self.yot.sync_cursor)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:  # 定义函数 on_option_list_option_selected：self 相当于 Java 的 this，必须写在第一个参数
        if event.option_list is not self.completions:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        event.stop()  # 执行一行 Python 代码
        self.accept_completion()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- cosmetics ---------------------------------------------------------
    def _update_height(self, width: int | None = None) -> None:  # 定义函数 _update_height：self 相当于 Java 的 this，必须写在第一个参数
        """按输入内容自适应输入框高度。

        TextArea 无自身边框，内容高度直接等于文本行数（上限 10 行）。
        换行数必须以 **TextArea 自己的内容宽度** 为准：它已经扣除了外层
        边框、chevron、发送按钮和 padding。以前 resize 路径传进来的是
        PromptArea 宽度（再减 8），而输入路径传进来的是 TextArea 宽度
        （又减 8），两条路径算出的可用宽度不一致，导致打字和拖动窗口时
        输入框高度跳变、光标看起来跑到框外。现在统一用 TextArea 宽度。
        """
        text = self.prompt.text  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        if not text.strip():  # 条件判断：条件成立才执行下面缩进的代码
            self.prompt.styles.height = 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        usable = max(1, self.prompt.content_size.width or self.prompt.size.width or 80)  # 给变量 usable 赋值；冒号后面是类型提示，不强制检查
        lines = 0  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        for line in text.splitlines() or [""]:  # 循环遍历：依次取出序列里的每个元素
            lines += max(1, -(-len(line) // usable))  # ceil
        self.prompt.styles.height = max(1, min(10, lines))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_resize(self, event: events.Resize) -> None:  # 定义函数 on_resize：self 相当于 Java 的 this，必须写在第一个参数
        """宽度变了 → 换行数变了 → 等布局稳定后重算输入框高度。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        self.yot.call_after_refresh(self._update_height)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
