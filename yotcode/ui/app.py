"""Textual 主应用：对话记录、输入框、流式渲染与命令分发。

UI 与 Agent 通过 UICallbacks 解耦：
  Agent 回调 on_text / on_tool_start / on_usage ...
    -> UICallbacks 转发给 YotCodeApp.stream_text / tool_started / ...
      -> 更新 AssistantMessage、ToolCard、TodoPanel、StatusBar

用户提交内容后（handle_submit）按前缀分流：
  !command   直接执行 shell（不经过模型）
  #note      追加到项目记忆 CLAUDE.md
  /command   内置或自定义斜杠命令
  其他       作为 prompt 交给 Agent；忙时进入队列

小白导读：
  这是用户真正看到的“外壳”。它自己不实现 AI，也不实现工具；它负责把输入框里的
  文字分发给正确的地方，再把 Agent 通过回调送来的文字、工具卡片、权限请求画到
  屏幕上。UICallbacks 是 Agent 与界面之间的“翻译官”，这样核心逻辑不用认识 Textual。

Java 背景速览（本文件常见写法）
--------------------------------
* ``class YotCodeApp(App[None]):``：继承 Textual 的 App 类，方括号是泛型参数；
  Java 里写作 ``extends App<Void>``。
* ``BINDINGS = [Binding("ctrl+c", "action_name", "说明")]``：类变量，声明快捷键；
  Textual 框架会读取它，类似 Java 注解驱动的框架配置。
* ``async def on_key(self, event: events.Key)``：事件处理器；方法名以 on_ 开头是
  Textual 的约定，框架自动调用。Java 里通常要手动 addListener。
* ``await self.push_screen_wait(...)``：异步等待弹窗返回结果时才继续往下走；
  Java 里相当于 future.get()，但不会卡住事件循环。
* ``self.query_one(...)``：按 CSS 选择器找控件，类似 Java UI 框架里的 findViewById。
* 装饰器（如 ``@on(...)``）：给函数/方法“贴标签”，框架看到标签就注册回调；
  Java 里对应注解（annotation）。
"""
from __future__ import annotations  # 让类型注解延迟求值，避免循环导入

import asyncio  # 导入 asyncio 模块
import json  # 导入 json 模块
import os  # 导入 os 模块
import platform  # 导入 platform 模块
import sys  # 导入 sys 模块
import time  # 导入 time 模块
from pathlib import Path  # 从模块导入需要的名称
from typing import Any  # 从模块导入需要的名称

from rich.text import Text  # 从模块导入需要的名称
from textual import events  # 从模块导入需要的名称
from textual.app import App, ComposeResult  # 从模块导入需要的名称
from textual.binding import Binding  # 从模块导入需要的名称
from textual.containers import VerticalScroll  # 从模块导入需要的名称
from textual.screen import Screen  # 从模块导入需要的名称
from textual.theme import Theme  # 从模块导入需要的名称
from textual.widgets import Static  # 从模块导入需要的名称

from .. import __version__, models  # 从模块导入需要的名称
from ..agent import Agent, AgentCallbacks, PermissionRequest  # 从模块导入需要的名称
from ..commands import (  # 从模块导入需要的名称
    BUILTIN_COMMANDS,  # 执行一行界面相关代码
    expand_custom_command,  # 执行一行界面相关代码
    help_markdown,  # 执行一行界面相关代码
    init_prompt,  # 执行一行界面相关代码
    load_custom_commands,  # 执行一行界面相关代码
    parse_slash,  # 执行一行界面相关代码
)  # 多行语句的结束括号
from ..checkpoints import CheckpointStore  # 从模块导入需要的名称
from ..config import Config, build_config  # 从模块导入需要的名称
from ..memory import append_memory, memory_summary  # 从模块导入需要的名称
from ..permissions import PermissionDecision  # 从模块导入需要的名称
from ..providers import create_provider  # 从模块导入需要的名称
from ..session import Session, SessionMeta  # 从模块导入需要的名称
from ..skills import skill_listing  # 从模块导入需要的名称
from ..subagents import subagent_listing  # 从模块导入需要的名称
from ..utils import display_path  # 从模块导入需要的名称
from ..tools import ToolResult, create_tools  # 从模块导入需要的名称
from ..types import (  # 从模块导入需要的名称
    Block,  # 执行一行界面相关代码
    ImageBlock,  # 执行一行界面相关代码
    TextBlock,  # 执行一行界面相关代码
    ToolResultBlock,  # 执行一行界面相关代码
    ToolUseBlock,  # 执行一行界面相关代码
    Usage,  # 执行一行界面相关代码
    extract_text,  # 执行一行界面相关代码
)  # 多行语句的结束括号
from ..utils import (  # 从模块导入需要的名称
    expand_path,  # 执行一行界面相关代码
    git_info,  # 执行一行界面相关代码
    human_tokens,  # 执行一行界面相关代码
    read_text,  # 执行一行界面相关代码
    write_text,  # 执行一行界面相关代码
)  # 多行语句的结束括号
from .modals import (  # 从模块导入需要的名称
    CommandPaletteScreen,  # 执行一行界面相关代码
    HelpScreen,  # 执行一行界面相关代码
    ModelPickerScreen,  # 执行一行界面相关代码
    PermissionScreen,  # 执行一行界面相关代码
    QuestionScreen,  # 执行一行界面相关代码
    SessionPickerScreen,  # 执行一行界面相关代码
)  # 多行语句的结束括号
from .render import (  # 从模块导入需要的名称
    ACCENT,  # 执行一行界面相关代码
    ACCENT_SOFT,  # 执行一行界面相关代码
    BG,  # 执行一行界面相关代码
    BLUE,  # 执行一行界面相关代码
    DIM,  # 执行一行界面相关代码
    FAINT,  # 执行一行界面相关代码
    GREEN,  # 执行一行界面相关代码
    LINE,  # 执行一行界面相关代码
    MUTED,  # 执行一行界面相关代码
    RED,  # 执行一行界面相关代码
    SURFACE,  # 执行一行界面相关代码
    SURFACE_2,  # 执行一行界面相关代码
    TEXT,  # 执行一行界面相关代码
    TEXT_STRONG,  # 执行一行界面相关代码
    YELLOW,  # 执行一行界面相关代码
)  # 多行语句的结束括号
from .widgets import (  # 从模块导入需要的名称
    AssistantMessage,  # 执行一行界面相关代码
    HeaderBar,  # 执行一行界面相关代码
    InfoPanel,  # 执行一行界面相关代码
    NoticePanel,  # 执行一行界面相关代码
    PromptArea,  # 执行一行界面相关代码
    StatusBar,  # 执行一行界面相关代码
    ThinkingIndicator,  # 执行一行界面相关代码
    ThinkingPanel,  # 执行一行界面相关代码
    TodoPanel,  # 执行一行界面相关代码
    ToolCard,  # 执行一行界面相关代码
    UserMessage,  # 执行一行界面相关代码
    WelcomePanel,  # 执行一行界面相关代码
)  # 多行语句的结束括号

MODE_ORDER = ("default", "acceptEdits", "plan")  # 调用 ()，把结果保存到变量 MODE_ORDER
# 参考 Claude Code 的状态栏文案，符号全部用 CP437 安全字形（cmd.exe 不乱码）。
MODE_LABELS = {  # 给变量 MODE_LABELS 赋值：{
    "default": "default",  # 执行一行界面相关代码
    "acceptEdits": ">> accept edits",  # 执行一行界面相关代码
    "plan": "# plan",  # 执行一行 Python 代码
    "bypassPermissions": "! bypass",  # 执行一行界面相关代码
}  # 多行语句的结束括号
MODE_COLORS = {  # 给变量 MODE_COLORS 赋值：{
    "default": DIM,  # 执行一行界面相关代码
    "acceptEdits": GREEN,  # 执行一行界面相关代码
    "plan": BLUE,  # 执行一行界面相关代码
    "bypassPermissions": YELLOW,  # 执行一行界面相关代码
}  # 多行语句的结束括号


class UICallbacks(AgentCallbacks):  # 定义一个类：括号里是它继承的父类
    """把 Agent 的事件“翻译”成 Textual 界面能显示的内容。

    例如 on_text -> stream_text()、on_tool_start -> tool_started()。
    这就是依赖倒置：核心逻辑不 import 界面库，界面来适配核心。
    """

    def __init__(self, app: "YotCodeApp") -> None:  # 定义方法 __init__：构造函数：保存传入对象并初始化实例状态
        self.app = app  # 把右侧的值保存到实例属性 self.app（self 相当于 this）

    def on_turn_start(self, index: int) -> None:  # 定义方法 on_turn_start：Agent 回调：新一轮对话开始，界面切换到生成中状态
        self.app.begin_turn(index)  # 调用界面的 begin_turn() 方法：一轮对话开始时清空临时状态并显示指示器

    def on_text(self, text: str) -> None:  # 定义方法 on_text：Agent 回调：把模型流式吐出的文字追加到当前回复
        self.app.stream_text(text)  # 调用界面的 stream_text() 方法：把模型输出的文字流式追加到当前消息

    def on_thinking(self, text: str) -> None:  # 定义方法 on_thinking：Agent 回调：显示模型的思考内容
        self.app.stream_thinking(text)  # 调用界面的 stream_thinking() 方法：把模型思考内容流式追加到界面

    def on_tool_start(self, block: ToolUseBlock) -> None:  # 定义方法 on_tool_start：Agent 回调：在界面上插入一个工具执行卡片
        self.app.tool_started(block)  # 调用界面的 tool_started() 方法：工具开始执行时创建工具卡片

    def on_tool_result(self, block: ToolUseBlock, result: ToolResult,  # 定义方法 on_tool_result：Agent 回调：工具执行结束后更新卡片内容
                       duration: float) -> None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        self.app.tool_finished(block, result, duration)  # 调用界面的 tool_finished() 方法：工具执行完毕后更新工具卡片

    def on_notice(self, message: str, level: str = "info") -> None:  # 定义方法 on_notice：Agent 回调：在聊天区显示一条通知
        self.app.add_notice(message, level)  # 调用界面的 add_notice() 方法：在聊天区加入一条普通通知

    def on_todos(self, todos: list[dict[str, Any]]) -> None:  # 定义方法 on_todos：Agent 回调：更新待办列表显示
        self.app.update_todos(todos)  # 调用界面的 update_todos() 方法：更新待办面板内容

    def on_usage(self, usage: Usage, cost: float, total_usage: Usage,  # 定义方法 on_usage：Agent 回调：更新本次调用的 token 与费用
                 total_cost: float) -> None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        self.app.usage_updated(usage, cost, total_usage, total_cost)  # 调用界面的 usage_updated() 方法：更新 token 与费用显示

    def on_turn_end(self, usage: Usage, stop_reason: str,  # 定义方法 on_turn_end：Agent 回调：一轮对话结束，恢复输入状态
                    interrupted: bool = False) -> None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        self.app.turn_ended(stop_reason, interrupted)  # 调用界面的 turn_ended() 方法：一轮对话结束，隐藏指示器并恢复输入框

    def on_status(self, status: str, detail: str = "") -> None:  # 定义方法 on_status：Agent 回调：更新底部状态栏文字
        self.app.set_status(status, detail)  # 调用界面的 set_status() 方法：更新底部状态栏显示的文字

    def on_compaction(self, summary: str, auto: bool) -> None:  # 定义方法 on_compaction：Agent 回调：上下文压缩完成，提示用户
        title = "Conversation compacted" if auto else "Compacted on request"  # 给变量 title 赋值："Conversation compacted" if auto else "C
        self.app.add_info_markdown(title, summary)  # 调用界面的 add_info_markdown() 方法：在聊天区加入一条 Markdown 渲染的信息卡片

    def on_subagent_start(self, description: str, agent_type: str) -> None:  # 定义方法 on_subagent_start：Agent 回调：子代理开始执行
        self.app.add_notice(f"Sub-agent started: {description} ({agent_type})", "info")  # 调用界面的 add_notice() 方法：在聊天区加入一条普通通知

    def on_subagent_progress(self, description: str, text: str) -> None:  # 定义方法 on_subagent_progress：Agent 回调：显示子代理的中间输出
        self.app.subagent_progress(description, text)  # 调用界面的 subagent_progress() 方法：显示子代理的进度内容

    def on_subagent_end(self, description: str, report: str) -> None:  # 定义方法 on_subagent_end：Agent 回调：子代理执行完毕，显示报告
        self.app.add_notice(f"Sub-agent finished: {description}", "success")  # 调用界面的 add_notice() 方法：在聊天区加入一条普通通知

    async def request_permission(self, request: PermissionRequest) -> PermissionDecision:  # 定义异步方法 request_permission：Agent 回调：弹出权限确认框，等待用户允许或拒绝
        return await self.app.ask_permission(request)  # 等待 self.app.ask_permission 完成，期间让出执行权给界面的其他任务

    async def ask_user(self, question: str, header: str, options: list[str],  # 定义异步方法 ask_user：Agent 回调：弹出选择题，等待用户作答
                       descriptions: list[str], multi_select: bool) -> str | None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        return await self.app.ask_question(  # 等待 self.app.ask_question 完成，期间让出执行权给界面的其他任务
            question, header, options, descriptions, multi_select  # 执行一行界面相关代码
        )  # 多行语句的结束括号


class YotCodeApp(App[None]):  # 定义一个类：括号里是它继承的父类
    CSS_PATH = "theme.tcss"  # 定义界面配置常量，Textual 启动时会读取
    TITLE = "YotCode"  # 给变量 TITLE 赋值："YotCode"
    SUB_TITLE = "Python edition"  # 给变量 SUB_TITLE 赋值："Python edition"
    ENABLE_COMMAND_PALETTE = False  # 给变量 ENABLE_COMMAND_PALETTE 赋值：False
    # 禁用 Textual 的任意文本选择：在终端里用鼠标点击对话区时，Textual 默认
    # 会选中并高亮文字，看起来像“界面乱了”。关掉它，点击不再产生高亮块；
    # 输入框自身的文本选择不受影响（TextArea 有内置支持）。
    ALLOW_SELECT = False  # 给变量 ALLOW_SELECT 赋值：False

    BINDINGS = [  # 定义界面配置常量，Textual 启动时会读取
        Binding("ctrl+c", "interrupt_or_quit", "Interrupt", priority=True, show=False),  # 执行一行界面相关代码
        Binding("escape", "escape", "Interrupt", show=False),  # 执行一行界面相关代码
        Binding("shift+tab", "cycle_mode", "Permission mode", priority=True, show=False),  # 执行一行界面相关代码
        Binding("ctrl+d", "ctrl_d", "Exit", priority=True, show=False),  # 执行一行界面相关代码
        Binding("ctrl+l", "clear_screen", "Clear screen", priority=True, show=False),  # 执行一行界面相关代码
        Binding("ctrl+o", "toggle_tools", "Expand tools", priority=True, show=False),  # 执行一行界面相关代码
        Binding("ctrl+p", "command_palette", "Commands", priority=True, show=False),  # 执行一行界面相关代码
        Binding("ctrl+r", "resume_picker", "Resume session", priority=True, show=False),  # 执行一行界面相关代码
        Binding("ctrl+t", "show_todos", "Todos", priority=True, show=False),  # 执行一行界面相关代码
        Binding("f1", "help", "Help", priority=True, show=False),  # 执行一行界面相关代码
    ]  # 多行语句的结束括号

    def __init__(self, config: Config, initial_prompt: str | list[Block] | None = None,  # 定义方法 __init__：构造函数：保存传入对象并初始化实例状态
                 session: Session | None = None) -> None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        # 使用 Textual 原生 WindowsDriver。曾经注入过自定义 driver 并在进入
        # 备用屏幕后手动 \x1b[2J，又叠加 _on_resize override + LINES=-1 +
        # 定时 poll，几套机制互相打架，制造了 app/screen/driver 三者尺寸不
        # 一致（54 vs 53），conhost 差量渲染随即错位、底部堆积重影行。
        # Textual 原生驱动在 conhost 下可以正确处理尺寸与渲染，无需这些 hack。
        super().__init__()  # 执行一行界面相关代码
        self.config = config  # 把右侧的值保存到实例属性 self.config（self 相当于 this）
        self.initial_prompt = initial_prompt  # 把右侧的值保存到实例属性 self.initial_prompt（self 相当于 this）
        self.provider = create_provider(config)  # 把右侧的值保存到实例属性 self.provider（self 相当于 this）
        self.callbacks = UICallbacks(self)  # 把右侧的值保存到实例属性 self.callbacks（self 相当于 this）
        self.agent = Agent(  # 把右侧的值保存到实例属性 self.agent（self 相当于 this）
            config, self.provider, create_tools(),  # 执行一行界面相关代码
            callbacks=self.callbacks, session=session,  # 给变量 callbacks 赋值：self.callbacks, session=session,
        )  # 多行语句的结束括号
        self.session = self.agent.session  # 把右侧的值保存到实例属性 self.session（self 相当于 this）
        self.mcp_manager: Any = None  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.mcp_tools: list[Any] = []  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.custom_commands = load_custom_commands(config.cwd)  # 把右侧的值保存到实例属性 self.custom_commands（self 相当于 this）
        self.busy = False  # 把右侧的值保存到实例属性 self.busy（self 相当于 this）
        self.current_assistant: AssistantMessage | None = None  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.current_thinking: ThinkingPanel | None = None  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self._thinking_indicator: ThinkingIndicator | None = None  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.cards: dict[str, ToolCard] = {}  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.task_cards: dict[str, ToolCard] = {}  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.queue: list[str | list[Block]] = []  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self._last_ctrl_c = 0.0  # 把右侧的值保存到实例属性 self._last_ctrl_c（self 相当于 this）
        self._last_scroll = 0.0  # 把右侧的值保存到实例属性 self._last_scroll（self 相当于 this）
        self._file_cache: list[tuple[str, bool]] | None = None  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self._file_cache_at = 0.0  # 把右侧的值保存到实例属性 self._file_cache_at（self 相当于 this）
        self._pending_initial = bool(initial_prompt)  # 把右侧的值保存到实例属性 self._pending_initial（self 相当于 this）

    # -- layout ------------------------------------------------------------
    def compose(self) -> ComposeResult:  # 定义方法 compose：Textual 生命周期：组装界面的控件树
        yield VerticalScroll(id="transcript")  # compose 生命周期：把控件加入界面树
        yield TodoPanel()  # compose 生命周期：把控件加入界面树
        yield PromptArea(self)  # compose 生命周期：把控件加入界面树
        yield StatusBar()  # compose 生命周期：把控件加入界面树
        # 末尾预留一个空行：conhost 写入屏幕缓冲区最后一行时会把整屏上滚，
        # BottomBar/status 更新就会在下方留下旧行残影（多行状态栏 / 输入框
        # 边框重复）。用一行空白占住物理末行，状态栏落在倒数第二行，避开它。
        yield Static("  ", id="bottom-guard", markup=False)  # compose 生命周期：把控件加入界面树

    async def on_mount(self) -> None:  # 定义异步方法 on_mount：Textual 生命周期：界面挂载完成后做初始化
        self._install_theme()  # 调用当前对象的 _install_theme() 方法：读取并应用用户选定的主题配色
        self.show_welcome()  # 调用当前对象的 show_welcome() 方法：显示欢迎信息和快捷提示
        self.replay_session()  # 调用当前对象的 replay_session() 方法：把已有会话记录重新显示到界面
        self.update_todos(self.session.todos)  # 调用当前对象的 update_todos() 方法：更新待办面板内容
        self.set_status("idle")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
        self._refresh_usage()  # 调用当前对象的 _refresh_usage() 方法：重新读取 token 用量和费用并刷新显示
        # 启动后滚回顶部即可。不做任何手动整屏重绘：Textual 自己在备用
        # 屏幕缓冲区里渲染，手动调 compositor 重写会和它的差量渲染打架，
        # 在 conhost 下产生重影行（如状态栏出现两条）。
        self.call_after_refresh(self._startup_settle)  # 调用当前对象的 call_after_refresh() 方法：调用当前对象自己的方法
        if self.config.mcp_servers:  # 如果 self.config.mcp_servers 成立，就执行下面缩进的代码
            self.run_worker(self._connect_mcp(), group="mcp", exclusive=True)  # 调用当前对象的 run_worker() 方法：调用当前对象自己的方法
        if self.initial_prompt:  # 如果 self.initial_prompt 成立，就执行下面缩进的代码
            self.call_after_refresh(self._start_initial_prompt)  # 调用当前对象的 call_after_refresh() 方法：调用当前对象自己的方法

    def _startup_settle(self) -> None:  # 定义内部辅助方法 _startup_settle：只在当前类内部使用
        """布局稳定后的启动收尾：滚回顶部、同步真实光标。"""  # 执行一行界面相关代码
        try:  # 捕获下面代码可能抛出的异常
            if not self.session.messages:  # 如果 not self.session.messages 成立，就执行下面缩进的代码
                self.transcript().scroll_home(animate=False)  # 调用当前对象的 transcript() 方法：返回承载聊天消息的滚动容器
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        self.sync_cursor()  # 调用当前对象的 sync_cursor() 方法：同步终端光标位置，避免 TUI 退出后留下错位光标

    def sync_cursor(self) -> None:  # 定义方法 sync_cursor：同步终端光标位置，避免 TUI 退出后留下错位光标
        """把 Textual 记录的真实光标位置同步到输入框。

        只更新 app.cursor_position 这一个属性，让 Textual 在它自己的渲染
        周期里统一定位光标。绝不直接往终端写 VT 序列——那会和 Textual 的
        差量渲染打架，造成屏幕抖动和残留横线。
        """
        try:  # 捕获下面代码可能抛出的异常
            prompt = self.prompt_area().prompt  # 调用 prompt_area()，把结果保存到变量 prompt
            if prompt.has_focus:  # 如果 prompt.has_focus 成立，就执行下面缩进的代码
                self.cursor_position = prompt.cursor_screen_offset  # 把右侧的值保存到实例属性 self.cursor_position（self 相当于 this）
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做

    def on_click(self, event: events.Click) -> None:  # 定义方法 on_click：处理鼠标点击事件
        """点击对话区等非输入区域后，把焦点交还输入框。

        ALLOW_SELECT=False 关闭了文本高亮，但点击仍会把焦点转给 VerticalScroll，
        导致之后敲键盘输不进文字。这里在主界面（非模态框）的任何点击后，
        延迟一帧把焦点拉回输入框，保证随时可以打字。
        """
        # 有模态框/弹窗打开时不要抢焦点（它们需要自己的输入控件）
        if len(self.screen_stack) > 1:  # 如果 len(self.screen_stack) > 1 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        try:  # 捕获下面代码可能抛出的异常
            prompt = self.prompt_area().prompt  # 调用 prompt_area()，把结果保存到变量 prompt
        except Exception:  # 捕获到异常时执行这里
            return  # 返回结果并结束当前方法
        if not prompt.has_focus:  # 如果 not prompt.has_focus 成立，就执行下面缩进的代码
            # 立即抢回焦点：延迟到下一帧会让点击后立刻输入的第一个字符
            # 落给被点击的滚动容器，看起来像“输入框和焦点错位”。
            prompt.focus()  # 把键盘焦点交给这个控件
            self.sync_cursor()  # 调用当前对象的 sync_cursor() 方法：同步终端光标位置，避免 TUI 退出后留下错位光标

    async def on_unmount(self) -> None:  # 定义异步方法 on_unmount：Textual 生命周期：界面关闭前做清理
        try:  # 捕获下面代码可能抛出的异常
            await self.agent.close()  # 等待 self.agent.close 完成，期间让出执行权给界面的其他任务
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        if self.mcp_manager is not None:  # 如果 self.mcp_manager is not None 成立，就执行下面缩进的代码
            try:  # 捕获下面代码可能抛出的异常
                await self.mcp_manager.close()  # 等待 self.mcp_manager.close 完成，期间让出执行权给界面的其他任务
            except Exception:  # 捕获到异常时执行这里
                pass  # 空语句：占位，什么都不做

    def _install_theme(self) -> None:  # 定义方法 _install_theme：读取并应用用户选定的主题配色
        try:  # 捕获下面代码可能抛出的异常
            self.register_theme(Theme(  # 调用当前对象的 register_theme() 方法：调用当前对象自己的方法
                name="yotcode",  # 给变量 name 赋值："yotcode",
                primary=ACCENT,  # 给变量 primary 赋值：ACCENT,
                secondary=ACCENT_SOFT,  # 给变量 secondary 赋值：ACCENT_SOFT,
                warning=YELLOW,  # 给变量 warning 赋值：YELLOW,
                error=RED,  # 给变量 error 赋值：RED,
                success=GREEN,  # 给变量 success 赋值：GREEN,
                accent=ACCENT,  # 给变量 accent 赋值：ACCENT,
                foreground=TEXT,  # 给变量 foreground 赋值：TEXT,
                background=BG,  # 给变量 background 赋值：BG,
                surface=SURFACE,  # 给变量 surface 赋值：SURFACE,
                panel=SURFACE_2,  # 给变量 panel 赋值：SURFACE_2,
                dark=True,  # 给变量 dark 赋值：True,
            ))  # 执行一行界面相关代码
            self.theme = "yotcode"  # 把右侧的值保存到实例属性 self.theme（self 相当于 this）
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做

    # -- transcript helpers ------------------------------------------------
    def transcript(self) -> VerticalScroll:  # 定义方法 transcript：返回承载聊天消息的滚动容器
        return self.query_one("#transcript", VerticalScroll)  # 返回结果并结束当前函数；没有值就返回 None

    def scroll_down(self, force: bool = False) -> None:  # 定义方法 scroll_down：把消息区滚动到底部，让用户看到最新内容
        now = time.time()  # 调用 time()，把结果保存到变量 now
        if not force and now - self._last_scroll < 0.12:  # 如果 not force and now - self._last_scroll < 0.12 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self._last_scroll = now  # 把右侧的值保存到实例属性 self._last_scroll（self 相当于 this）
        try:  # 捕获下面代码可能抛出的异常
            self.transcript().scroll_end(animate=False)  # 调用当前对象的 transcript() 方法：返回承载聊天消息的滚动容器
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做

    def _scroll_soon(self) -> None:  # 定义方法 _scroll_soon：安排一次稍后滚动，避免频繁刷新
        self.call_after_refresh(self.scroll_down, True)  # 调用当前对象的 call_after_refresh() 方法：调用当前对象自己的方法

    def show_welcome(self) -> None:  # 定义方法 show_welcome：显示欢迎信息和快捷提示
        resumed = bool(self.session.messages)  # 调用 bool()，把结果保存到变量 resumed
        panel = WelcomePanel(  # 调用 WelcomePanel()，把结果保存到变量 panel
            self.config,  # 读写当前对象的属性或调用它的方法（self 就是 this）
            resumed=resumed,  # 给变量 resumed 赋值：resumed,
            session_title=self.session.meta.title,  # 给变量 session_title 赋值：self.session.meta.title,
        )  # 多行语句的结束括号
        self.transcript().mount(panel)  # 把新控件挂载到当前界面容器上

    def add_user(self, content: str | list[Block]) -> None:  # 定义方法 add_user：把用户输入作为一条消息加入聊天区
        """显示一条用户消息。content 可为纯文本或内容块（含图片/文件附件）。"""  # 执行一行界面相关代码
        self.transcript().add_class("has-messages")  # 添加 CSS 类，改变控件的显示样式
        self.transcript().mount(UserMessage(content))  # 把新控件挂载到当前界面容器上
        self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    def add_notice(self, message: str, level: str = "info") -> None:  # 定义方法 add_notice：在聊天区加入一条普通通知
        self.transcript().mount(NoticePanel(message, level))  # 把新控件挂载到当前界面容器上
        self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    def add_info(self, title: str, body: str) -> None:  # 定义方法 add_info：在聊天区加入一条纯文本信息卡片
        self.transcript().mount(InfoPanel.plain(title, body))  # 把新控件挂载到当前界面容器上
        self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    def add_info_markdown(self, title: str, body: str) -> None:  # 定义方法 add_info_markdown：在聊天区加入一条 Markdown 渲染的信息卡片
        self.transcript().mount(InfoPanel.markdown(title, body))  # 把新控件挂载到当前界面容器上
        self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    # -- 检查点 / 回退 ------------------------------------------------------
    def _checkpoint_store(self) -> CheckpointStore:  # 定义方法 _checkpoint_store：获取文件检查点存储对象，用于回退文件修改
        """检查点仓库（存在项目里的 .yotcode/checkpoints/）。"""  # 执行一行界面相关代码
        return CheckpointStore(self.config.project_dir)  # 返回结果并结束当前方法

    def _checkpoints_report(self) -> str:  # 定义方法 _checkpoints_report：生成检查点/改动文件的汇总文字
        """`/checkpoints` 的输出：列出本次会话留下的检查点。"""  # 执行一行界面相关代码
        store = self._checkpoint_store()  # 调用 _checkpoint_store()，把结果保存到变量 store
        try:  # 捕获下面代码可能抛出的异常
            checkpoints = store.list(self.session.meta.id)  # 调用 list()，把结果保存到变量 checkpoints
        except Exception as exc:  # 捕获到异常时执行这里
            return f"读取检查点失败：{exc}"  # 返回结果并结束当前方法
        if not checkpoints:  # 如果 not checkpoints 成立，就执行下面缩进的代码
            return ("本次会话还没有检查点。\n\n"  # 返回结果并结束当前方法
                    "AI 每次改文件之前会自动存一份原内容，"  # 执行一行界面相关代码
                    "改坏了可以用 /revert 退回去。")  # 执行一行界面相关代码
        lines = [  # 给变量 lines 赋值：[
            f"共 {len(checkpoints)} 个检查点（新的在前）：",  # 执行一行界面相关代码
            "",  # 执行一行界面相关代码
        ]  # 多行语句的结束括号
        for checkpoint in checkpoints:  # 循环遍历：依次取出每个元素执行下面代码
            lines.append(f"- {checkpoint.summary()}")  # 执行一行界面相关代码
        lines += [  # 执行一行界面相关代码
            "",  # 执行一行界面相关代码
            "用 /revert <检查点ID> 恢复指定的那一次改动；"  # 执行一行界面相关代码
            "直接 /revert 则回退最近一次。",  # 执行一行界面相关代码
        ]  # 多行语句的结束括号
        return "\n".join(lines)  # 返回结果并结束当前方法

    def _revert(self, arg: str) -> None:  # 定义方法 _revert：处理 /revert 命令，把文件恢复到检查点状态
        """`/revert [id]`：把文件恢复成检查点记录的样子。

        不给 id 就回退最近一个检查点。恢复完会明确告诉你动了哪些文件。
        """
        store = self._checkpoint_store()  # 调用 _checkpoint_store()，把结果保存到变量 store
        arg = arg.strip()  # 调用 strip()，把结果保存到变量 arg
        try:  # 捕获下面代码可能抛出的异常
            if arg:  # 如果 arg 成立，就执行下面缩进的代码
                checkpoint = store.get(arg, self.session.meta.id)  # 调用 get()，把结果保存到变量 checkpoint
                if checkpoint is None:  # 如果 checkpoint is None 成立，就执行下面缩进的代码
                    # 允许不带会话限制地找（万一用户记的是别的会话的 id）
                    checkpoint = store.get(arg)  # 调用 get()，把结果保存到变量 checkpoint
                if checkpoint is None:  # 如果 checkpoint is None 成立，就执行下面缩进的代码
                    self.add_notice(f"找不到检查点 {arg}，用 /checkpoints 看看有哪些。",  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                                    "error")  # 执行一行界面相关代码
                    return  # 返回结果并结束当前方法
            else:  # 否则：上面条件都不成立时执行这里
                checkpoints = store.list(self.session.meta.id)  # 调用 list()，把结果保存到变量 checkpoints
                if not checkpoints:  # 如果 not checkpoints 成立，就执行下面缩进的代码
                    self.add_notice("本次会话还没有检查点可以回退。", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                    return  # 返回结果并结束当前方法
                checkpoint = checkpoints[0]  # 给变量 checkpoint 赋值：checkpoints[0]
            result = store.restore(checkpoint.id, checkpoint.session_id)  # 调用 restore()，把结果保存到变量 result
        except Exception as exc:  # 捕获到异常时执行这里
            self.add_notice(f"回退失败：{exc}", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        if result.failed and not result.restored and not result.deleted:  # 如果 result.failed and not result.restored and not result.deleted 成立，就执行下面缩进的代码
            self.add_notice(result.report(), "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        self.add_notice(  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            f"已回退到检查点 {checkpoint.id}（{checkpoint.time_text}，{checkpoint.tool}）\n"  # 执行一行界面相关代码
            + result.report(),  # 执行一行界面相关代码
            "success",  # 执行一行界面相关代码
        )  # 多行语句的结束括号

    # -- streaming ---------------------------------------------------------
    def _mount_thinking_indicator(self) -> None:  # 定义方法 _mount_thinking_indicator：在界面上挂载“正在思考”的提示控件
        """在对话流末尾挂一个 `◐ Thinking Ns` 转圈指示器（用户消息下方）。

        幂等：已存在时不重复挂。首个回答内容到达后由 _remove 移除。
        """
        if self._thinking_indicator is not None:  # 如果 self._thinking_indicator is not None 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        indicator = ThinkingIndicator()  # 调用 ThinkingIndicator()，把结果保存到变量 indicator
        self._thinking_indicator = indicator  # 把右侧的值保存到实例属性 self._thinking_indicator（self 相当于 this）
        self.transcript().mount(indicator)  # 把新控件挂载到当前界面容器上
        self.scroll_down()  # 调用当前对象的 scroll_down() 方法：把消息区滚动到底部，让用户看到最新内容

    def _remove_thinking_indicator(self) -> None:  # 定义方法 _remove_thinking_indicator：移除“正在思考”提示控件
        indicator = self._thinking_indicator  # 给变量 indicator 赋值：self._thinking_indicator
        if indicator is None:  # 如果 indicator is None 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self._thinking_indicator = None  # 把右侧的值保存到实例属性 self._thinking_indicator（self 相当于 this）
        indicator.stop()  # 执行一行界面相关代码
        try:  # 捕获下面代码可能抛出的异常
            indicator.remove()  # 从界面上移除控件
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做

    def begin_turn(self, index: int) -> None:  # 定义方法 begin_turn：一轮对话开始时清空临时状态并显示指示器
        self.current_assistant = None  # 把右侧的值保存到实例属性 self.current_assistant（self 相当于 this）
        self.current_thinking = None  # 把右侧的值保存到实例属性 self.current_thinking（self 相当于 this）
        # 工具循环的下一回合：在工具卡片下方重新出现转圈指示器
        self._mount_thinking_indicator()  # 调用当前对象的 _mount_thinking_indicator() 方法：在界面上挂载“正在思考”的提示控件
        self.set_status("thinking")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字

    def stream_text(self, text: str) -> None:  # 定义方法 stream_text：把模型输出的文字流式追加到当前消息
        if self.current_assistant is None:  # 如果 self.current_assistant is None 成立，就执行下面缩进的代码
            self._remove_thinking_indicator()  # 调用当前对象的 _remove_thinking_indicator() 方法：移除“正在思考”提示控件
            widget = AssistantMessage()  # 调用 AssistantMessage()，把结果保存到变量 widget
            self.transcript().mount(widget)  # 把新控件挂载到当前界面容器上
            widget.start()  # 执行一行界面相关代码
            self.current_assistant = widget  # 把右侧的值保存到实例属性 self.current_assistant（self 相当于 this）
            self.current_thinking = None  # 把右侧的值保存到实例属性 self.current_thinking（self 相当于 this）
        self.current_assistant.feed(text)  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.scroll_down()  # 调用当前对象的 scroll_down() 方法：把消息区滚动到底部，让用户看到最新内容

    def stream_thinking(self, text: str) -> None:  # 定义方法 stream_thinking：把模型思考内容流式追加到界面
        if self.current_thinking is None:  # 如果 self.current_thinking is None 成立，就执行下面缩进的代码
            self._remove_thinking_indicator()  # 调用当前对象的 _remove_thinking_indicator() 方法：移除“正在思考”提示控件
            panel = ThinkingPanel()  # 调用 ThinkingPanel()，把结果保存到变量 panel
            self.transcript().mount(panel)  # 把新控件挂载到当前界面容器上
            self.current_thinking = panel  # 把右侧的值保存到实例属性 self.current_thinking（self 相当于 this）
        self.current_thinking.feed(text)  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.scroll_down()  # 调用当前对象的 scroll_down() 方法：把消息区滚动到底部，让用户看到最新内容

    def tool_started(self, block: ToolUseBlock) -> None:  # 定义方法 tool_started：工具开始执行时创建工具卡片
        self._remove_thinking_indicator()  # 调用当前对象的 _remove_thinking_indicator() 方法：移除“正在思考”提示控件
        tool = self.agent.tools.get(block.name)  # 调用 get()，把结果保存到变量 tool
        diff = None  # 给变量 diff 赋值：None
        if tool is not None:  # 如果 tool is not None 成立，就执行下面缩进的代码
            try:  # 捕获下面代码可能抛出的异常
                diff = tool.get_diff(block.input, self.agent.ctx)  # 调用 get_diff()，把结果保存到变量 diff
                if diff:  # 如果 diff 成立，就执行下面缩进的代码
                    diff = (  # 调用 ()，把结果保存到变量 diff
                        display_path(Path(diff[0]), self.config.cwd),  # 执行一行界面相关代码
                        diff[1],  # 执行一行界面相关代码
                        diff[2],  # 执行一行界面相关代码
                    )  # 多行语句的结束括号
            except Exception:  # 捕获到异常时执行这里
                diff = None  # 给变量 diff 赋值：None
        card = ToolCard(block, tool, diff)  # 调用 ToolCard()，把结果保存到变量 card
        self.cards[block.id] = card  # 读写当前对象的属性或调用它的方法（self 就是 this）
        if block.name == "Task":  # 如果 block.name == "Task" 成立，就执行下面缩进的代码
            description = str(block.input.get("description") or "")  # 调用 str()，把结果保存到变量 description
            if description:  # 如果 description 成立，就执行下面缩进的代码
                self.task_cards[description] = card  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.transcript().mount(card)  # 把新控件挂载到当前界面容器上
        self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    def tool_finished(self, block: ToolUseBlock, result: ToolResult,  # 定义方法 tool_finished：工具执行完毕后更新工具卡片
                      duration: float) -> None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        card = self.cards.get(block.id)  # 调用 get()，把结果保存到变量 card
        if card is not None:  # 如果 card is not None 成立，就执行下面缩进的代码
            try:  # 捕获下面代码可能抛出的异常
                card.set_result(result, duration)  # 执行一行界面相关代码
            except Exception:  # 捕获到异常时执行这里
                pass  # 空语句：占位，什么都不做
        self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    def subagent_progress(self, description: str, text: str) -> None:  # 定义方法 subagent_progress：显示子代理的进度内容
        card = self.task_cards.get(description)  # 调用 get()，把结果保存到变量 card
        if card is not None:  # 如果 card is not None 成立，就执行下面缩进的代码
            card.add_progress(text)  # 执行一行界面相关代码
        self.scroll_down()  # 调用当前对象的 scroll_down() 方法：把消息区滚动到底部，让用户看到最新内容

    def update_todos(self, todos: list[dict[str, Any]]) -> None:  # 定义方法 update_todos：更新待办面板内容
        try:  # 捕获下面代码可能抛出的异常
            self.query_one(TodoPanel).update_todos(todos)  # 按选择器查找一个界面控件
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        # todo 带会移动输入框位置，布局稳定后同步真实光标
        self.call_after_refresh(self.sync_cursor)  # 调用当前对象的 call_after_refresh() 方法：调用当前对象自己的方法

    def usage_updated(self, usage: Usage, cost: float, total_usage: Usage,  # 定义方法 usage_updated：更新 token 与费用显示
                      total_cost: float) -> None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        self._refresh_usage()  # 调用当前对象的 _refresh_usage() 方法：重新读取 token 用量和费用并刷新显示

    def turn_ended(self, stop_reason: str, interrupted: bool) -> None:  # 定义方法 turn_ended：一轮对话结束，隐藏指示器并恢复输入框
        pass  # 空语句：占位，什么都不做

    # -- status ------------------------------------------------------------
    def set_status(self, status: str, detail: str = "") -> None:  # 定义方法 set_status：更新底部状态栏显示的文字
        try:  # 捕获下面代码可能抛出的异常
            bar = self.query_one(StatusBar)  # 按选择器查找一个界面控件
        except Exception:  # 捕获到异常时执行这里
            return  # 返回结果并结束当前方法
        if status == "thinking":  # 如果 status == "thinking" 成立，就执行下面缩进的代码
            # thinking 只在对话流里显示（用户消息正下方的转圈指示器），
            # 输入框下方的状态栏不再重复一遍，底栏保持只显示权限模式。
            self._set_mode_status(bar)  # 调用当前对象的 _set_mode_status() 方法：把权限模式显示到状态栏
            return  # 返回结果并结束当前方法
        if status == "tool":  # 如果 status == "tool" 成立，就执行下面缩进的代码
            bar.start_spinner(f"{detail} running…" if detail else "Running…", YELLOW)  # 执行一行界面相关代码
            return  # 返回结果并结束当前方法
        if status == "error":  # 如果 status == "error" 成立，就执行下面缩进的代码
            label = Text("x ", style=RED)  # 调用 Text()，把结果保存到变量 label
            label.append("Error", style=RED)  # 执行一行界面相关代码
        else:  # 否则：上面条件都不成立时执行这里
            label = self._mode_status_label()  # 调用 _mode_status_label()，把结果保存到变量 label
        bar.set_left(label)  # 执行一行界面相关代码

    def _mode_status_label(self) -> Text:  # 定义内部辅助方法 _mode_status_label：只在当前类内部使用
        color = MODE_COLORS.get(self.config.permission_mode, DIM)  # 调用 get()，把结果保存到变量 color
        label = Text("● ", style=color)  # 调用 Text()，把结果保存到变量 label
        label.append(self._idle_text(), style=color)  # 执行一行界面相关代码
        return label  # 返回结果并结束当前方法

    def _set_mode_status(self, bar: StatusBar) -> None:  # 定义内部辅助方法 _set_mode_status：只在当前类内部使用
        bar.set_left(self._mode_status_label())  # 执行一行界面相关代码

    def _idle_text(self) -> str:  # 定义内部辅助方法 _idle_text：只在当前类内部使用
        label = MODE_LABELS.get(self.config.permission_mode, self.config.permission_mode)  # 调用 get()，把结果保存到变量 label
        if self.queue:  # 如果 self.queue 成立，就执行下面缩进的代码
            return f"{label}  ·  {len(self.queue)} queued"  # 返回结果并结束当前方法
        # 精简：输入区已显示快捷键提示，状态栏只保留模式，避免重复和拥挤
        return label  # 返回结果并结束当前方法

    def _refresh_usage(self) -> None:  # 定义内部辅助方法 _refresh_usage：只在当前类内部使用
        """右下角状态：token 用量、费用、上下文占用条和帮助提示。"""  # 执行一行界面相关代码
        try:  # 捕获下面代码可能抛出的异常
            bar = self.query_one(StatusBar)  # 按选择器查找一个界面控件
        except Exception:  # 捕获到异常时执行这里
            return  # 返回结果并结束当前方法
        usage = self.agent.total_usage  # 给变量 usage 赋值：self.agent.total_usage
        cost = self.agent.total_cost  # 给变量 cost 赋值：self.agent.total_cost
        right = Text()  # 调用 Text()，把结果保存到变量 right
        first = True  # 给变量 first 赋值：True

        def sep() -> None:  # 定义方法 sep：返回分隔符字符串，分隔状态栏里的不同信息
            nonlocal first  # 执行一行界面相关代码
            if not first:  # 如果 not first 成立，就执行下面缩进的代码
                right.append("  ·  ", style=LINE)  # 执行一行界面相关代码
            first = False  # 给变量 first 赋值：False

        if usage.prompt_tokens or usage.output_tokens:  # 如果 usage.prompt_tokens or usage.output_tokens 成立，就执行下面缩进的代码
            sep()  # 执行一行界面相关代码
            right.append(f"{human_tokens(usage.prompt_tokens)} in", style=FAINT)  # 执行一行界面相关代码
            right.append(" / ", style=LINE)  # 执行一行界面相关代码
            right.append(f"{human_tokens(usage.output_tokens)} out", style=FAINT)  # 执行一行界面相关代码
        if cost > 0:  # 如果 cost > 0 成立，就执行下面缩进的代码
            sep()  # 执行一行界面相关代码
            right.append(f"${cost:.4f}", style=GREEN)  # 执行一行界面相关代码

        window = self.config.context_window  # 给变量 window 赋值：self.config.context_window
        if window:  # 如果 window 成立，就执行下面缩进的代码
            pct = round(self.agent.last_usage.prompt_tokens / window * 100)  # 调用 round()，把结果保存到变量 pct
            pct = max(0, min(100, pct))  # 调用 max()，把结果保存到变量 pct
            sep()  # 执行一行界面相关代码
            right.append("ctx ", style=FAINT)  # 执行一行界面相关代码
            filled = round(pct / 100 * 8)  # 调用 round()，把结果保存到变量 filled
            for index in range(8):  # 循环遍历：依次取出每个元素执行下面代码
                right.append("█" if index < filled else "░",  # 执行一行界面相关代码
                             style=ACCENT if index < filled else LINE)  # 给变量 style 赋值：ACCENT if index < filled else LINE)
            right.append(f" {pct}%", style=FAINT)  # 执行一行界面相关代码

        sep()  # 执行一行界面相关代码
        right.append("? help", style=FAINT)  # 执行一行界面相关代码
        bar.set_right(right)  # 执行一行界面相关代码

    def _update_header(self) -> None:  # 定义内部辅助方法 _update_header：只在当前类内部使用
        try:  # 捕获下面代码可能抛出的异常
            self.query_one(HeaderBar).update_model(  # 按选择器查找一个界面控件
                self.config.model, self.config.model_context_label()  # 读取 self.config 对象的 model 属性
            )  # 多行语句的结束括号
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做

    # -- prompt plumbing ---------------------------------------------------
    def prompt_area(self) -> PromptArea:  # 定义方法 prompt_area：获取输入框所在容器
        return self.query_one(PromptArea)  # 按选择器查找一个界面控件

    def handle_submit(self, content: str | list[Block]) -> None:  # 定义方法 handle_submit：处理用户在输入框按下回车后的提交动作
        """输入框回车后的总入口：区分 shell、记忆、斜杠命令和普通提问。

        content 可以是纯文本，也可以是带图片/文件附件的内容块列表。
        shell / 记忆 / 斜杠命令只对纯文本有意义；带附件时一律当作普通提问。
        """
        # 从内容块里抽出纯文本，用于前缀判断（! / # / /）；图片块会被忽略。
        text = (  # 调用 ()，把结果保存到变量 text
            content.strip()  # 执行一行界面相关代码
            if isinstance(content, str)  # 如果 isinstance(content, str) 成立，就执行下面缩进的代码
            else "\n".join(b.text for b in content if isinstance(b, TextBlock)).strip()  # 否则：上面条件都不成立时执行这里
        )  # 多行语句的结束括号
        has_attachments = isinstance(content, list) and any(  # 调用 isinstance()，把结果保存到变量 has_attachments
            isinstance(b, ImageBlock) for b in content  # 执行一行界面相关代码
        )  # 多行语句的结束括号
        if not text and not has_attachments:  # 如果 not text and not has_attachments 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        # 只有纯文本消息才解析 ! / # / 斜杠命令；带附件的消息直接发给模型。
        if not has_attachments:  # 如果 not has_attachments 成立，就执行下面缩进的代码
            # "!!" 是转义写法，表示把 "!xxx" 作为普通消息发给模型。
            if text.startswith("!!"):  # 如果 text.startswith("!!") 成立，就执行下面缩进的代码
                text = text[1:]  # 给变量 text 赋值：text[1:]
            if text.startswith("!"):  # 如果 text.startswith("!") 成立，就执行下面缩进的代码
                self.run_worker(self._run_shell(text[1:].strip()), group="shell", exclusive=True)  # 调用当前对象的 run_worker() 方法：调用当前对象自己的方法
                return  # 返回结果并结束当前方法
            if text.startswith("#"):  # 条件判断：条件成立才执行下面缩进的代码
                self._remember(text[1:].strip())  # 调用当前对象的 _remember() 方法：把用户笔记写入项目记忆文件
                return  # 返回结果并结束当前方法
            parsed = parse_slash(text)  # 调用 parse_slash()，把结果保存到变量 parsed
            if parsed is not None:  # 如果 parsed is not None 成立，就执行下面缩进的代码
                name, args = parsed  # 执行一行界面相关代码
                self.run_worker(self._handle_slash(name, args), group="command", exclusive=True)  # 调用当前对象的 run_worker() 方法：调用当前对象自己的方法
                return  # 返回结果并结束当前方法
        if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
            # 模型正在输出时继续提交不会丢，先排队，当前回合结束后自动发送。
            self.queue.append(content)  # 读写当前对象的属性或调用它的方法（self 就是 this）
            self.add_notice("Queued — I'll send it when the current turn finishes.", "info")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            self.set_status("idle")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
            return  # 返回结果并结束当前方法
        self.send_prompt(content)  # 调用当前对象的 send_prompt() 方法：把用户输入发送给 Agent 开始执行

    def send_prompt(self, content: str | list[Block]) -> None:  # 定义方法 send_prompt：把用户输入发送给 Agent 开始执行
        self.add_user(content)  # 调用当前对象的 add_user() 方法：把用户输入作为一条消息加入聊天区
        # 用户消息正下方立即出现转圈指示器（不等模型首包）
        self._mount_thinking_indicator()  # 调用当前对象的 _mount_thinking_indicator() 方法：在界面上挂载“正在思考”的提示控件
        self.busy = True  # 把右侧的值保存到实例属性 self.busy（self 相当于 this）
        self.set_status("thinking")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
        self.run_worker(self._agent_worker(content), group="agent", exclusive=True)  # 调用当前对象的 run_worker() 方法：调用当前对象自己的方法

    def _start_initial_prompt(self) -> None:  # 定义内部辅助方法 _start_initial_prompt：只在当前类内部使用
        if not self._pending_initial:  # 如果 not self._pending_initial 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self._pending_initial = False  # 把右侧的值保存到实例属性 self._pending_initial（self 相当于 this）
        initial = self.initial_prompt  # 给变量 initial 赋值：self.initial_prompt
        if isinstance(initial, list):  # 如果 isinstance(initial, list) 成立，就执行下面缩进的代码
            # 命令行 --image/--file 传入的内容块，直接作为一条带附件的消息。
            if initial:  # 如果 initial 成立，就执行下面缩进的代码
                self.handle_submit(initial)  # 调用当前对象的 handle_submit() 方法：处理用户在输入框按下回车后的提交动作
            return  # 返回结果并结束当前方法
        prompt = (initial or "").strip()  # 调用 ()，把结果保存到变量 prompt
        if prompt:  # 如果 prompt 成立，就执行下面缩进的代码
            self.handle_submit(prompt)  # 调用当前对象的 handle_submit() 方法：处理用户在输入框按下回车后的提交动作

    async def _agent_worker(self, prompt: str | list[Block]) -> None:  # 定义异步方法 _agent_worker：在后台任务里运行 Agent 主循环
        try:  # 捕获下面代码可能抛出的异常
            await self.agent.run(prompt)  # 等待 self.agent.run 完成，期间让出执行权给界面的其他任务
        except asyncio.CancelledError:  # 捕获到异常时执行这里
            raise  # 执行一行界面相关代码
        except Exception as exc:  # 捕获到异常时执行这里
            detail = ""  # 给变量 detail 赋值：""
            if self.config.debug:  # 如果 self.config.debug 成立，就执行下面缩进的代码
                import traceback  # 导入 traceback 模块

                detail = "\n" + traceback.format_exc()  # 调用 format_exc()，把结果保存到变量 detail
            self.add_notice(f"{type(exc).__name__}: {exc}{detail}", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
        finally:  # 执行一行界面相关代码
            await self._finish_turn()  # 等待 self._finish_turn 完成，期间让出执行权给界面的其他任务

    async def _finish_turn(self) -> None:  # 定义异步方法 _finish_turn：收尾一轮对话：隐藏指示器并恢复输入框
        self._remove_thinking_indicator()  # 调用当前对象的 _remove_thinking_indicator() 方法：移除“正在思考”提示控件
        assistant = self.current_assistant  # 给变量 assistant 赋值：self.current_assistant
        if assistant is not None:  # 如果 assistant is not None 成立，就执行下面缩进的代码
            try:  # 捕获下面代码可能抛出的异常
                await asyncio.wait_for(assistant.finish(), timeout=5)  # 等待 asyncio.wait_for 完成，期间让出执行权给界面的其他任务
            except Exception:  # 捕获到异常时执行这里
                pass  # 空语句：占位，什么都不做
        self.busy = False  # 把右侧的值保存到实例属性 self.busy（self 相当于 this）
        self._refresh_usage()  # 调用当前对象的 _refresh_usage() 方法：重新读取 token 用量和费用并刷新显示
        self.set_status("idle")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
        self.scroll_down(force=True)  # 调用当前对象的 scroll_down() 方法：把消息区滚动到底部，让用户看到最新内容
        if self.queue:  # 如果 self.queue 成立，就执行下面缩进的代码
            next_text = self.queue.pop(0)  # 调用 pop()，把结果保存到变量 next_text
            self.call_after_refresh(lambda: self.send_prompt(next_text))  # 调用当前对象的 call_after_refresh() 方法：调用当前对象自己的方法

    # -- shell / memory shortcuts -----------------------------------------
    async def _run_shell(self, command: str) -> None:  # 定义异步方法 _run_shell：通过 Shell 工具执行用户要求的命令
        if not command:  # 如果 not command 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self.add_user("!" + command)  # 调用当前对象的 add_user() 方法：把用户输入作为一条消息加入聊天区
        tool = self.agent.tools.get("Bash")  # 调用 get()，把结果保存到变量 tool
        if tool is None:  # 如果 tool is None 成立，就执行下面缩进的代码
            self.add_notice("Bash tool unavailable.", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        self.set_status("tool", "Bash")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
        panel = InfoPanel.markdown(  # 调用 markdown()，把结果保存到变量 panel
            "Shell", f"```console\n$ {command}\n```\n*Running…*"  # 执行一行界面相关代码
        )  # 多行语句的结束括号
        self.transcript().mount(panel)  # 把新控件挂载到当前界面容器上
        self.scroll_down(force=True)  # 调用当前对象的 scroll_down() 方法：把消息区滚动到底部，让用户看到最新内容
        try:  # 捕获下面代码可能抛出的异常
            result = await tool.run({"command": command}, self.agent.ctx)  # 等待 tool.run 完成，期间让出执行权给界面的其他任务
            output = result.text  # 给变量 output 赋值：result.text
            if len(output) > 20_000:  # 如果 len(output) > 20_000 成立，就执行下面缩进的代码
                output = output[:20_000] + "\n… (truncated)"  # 调用 output[:20_000] + "\n… ()，把结果保存到变量 output
            body = f"```console\n$ {command}\n{output}\n```"  # 给变量 body 赋值：f"```console\n$ {command}\n{output}\n```
            if result.is_error:  # 如果 result.is_error 成立，就执行下面缩进的代码
                body += "\n\n**exit: error**"  # 执行一行界面相关代码
            panel.update_markdown("Shell", body)  # 执行一行界面相关代码
        except Exception as exc:  # 捕获到异常时执行这里
            panel.update_markdown(  # 执行一行界面相关代码
                "Shell",  # 执行一行界面相关代码
                f"```console\n$ {command}\n```\n\n**{type(exc).__name__}:** {exc}",  # 执行一行界面相关代码
            )  # 多行语句的结束括号
        finally:  # 执行一行界面相关代码
            self.set_status("idle")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
            self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    def _remember(self, note: str) -> None:  # 定义内部辅助方法 _remember：只在当前类内部使用
        if not note:  # 如果 not note 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        try:  # 捕获下面代码可能抛出的异常
            path = append_memory(self.config.cwd, note)  # 调用 append_memory()，把结果保存到变量 path
        except Exception as exc:  # 捕获到异常时执行这里
            self.add_notice(f"Could not update memory: {exc}", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        self.add_notice(f"Added to {path}", "success")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    # -- permissions / questions ------------------------------------------
    async def ask_permission(self, request: PermissionRequest) -> PermissionDecision:  # 定义异步方法 ask_permission：向用户请求工具调用权限
        try:  # 捕获下面代码可能抛出的异常
            decision = await self.push_screen_wait(  # 弹出模态框，并等待用户操作后返回结果
                PermissionScreen(request, self.config.permission_mode)  # 执行一行界面相关代码
            )  # 多行语句的结束括号
        except Exception as exc:  # 捕获到异常时执行这里
            return PermissionDecision(False, reason=f"permission dialog failed: {exc}")  # 返回结果并结束当前方法
        if decision is None:  # 如果 decision is None 成立，就执行下面缩进的代码
            return PermissionDecision(False, reason="the user closed the dialog")  # 返回结果并结束当前方法
        return decision  # 返回结果并结束当前方法

    async def ask_question(self, question: str, header: str, options: list[str],  # 定义异步方法 ask_question：向用户提出选择题
                           descriptions: list[str], multi_select: bool) -> str | None:  # 方法签名续行：继续声明参数与返回值类型（类型提示，运行时不强制）
        try:  # 捕获下面代码可能抛出的异常
            return await self.push_screen_wait(QuestionScreen(  # 弹出模态框，并等待用户操作后返回结果
                question, header, options, descriptions, multi_select  # 执行一行界面相关代码
            ))  # 执行一行界面相关代码
        except Exception:  # 捕获到异常时执行这里
            return None  # 返回结果并结束当前方法

    # -- slash commands ----------------------------------------------------
    async def _handle_slash(self, name: str, args: str) -> None:  # 定义异步方法 _handle_slash：处理用户输入的斜杠命令
        name = name.lower()  # 调用 lower()，把结果保存到变量 name
        try:  # 捕获下面代码可能抛出的异常
            handled = await self._builtin_slash(name, args)  # 等待 self._builtin_slash 完成，期间让出执行权给界面的其他任务
            if handled:  # 如果 handled 成立，就执行下面缩进的代码
                return  # 返回结果并结束当前方法
            custom = load_custom_commands(self.config.cwd)  # 调用 load_custom_commands()，把结果保存到变量 custom
            self.custom_commands = custom  # 把右侧的值保存到实例属性 self.custom_commands（self 相当于 this）
            command = custom.get(name)  # 调用 get()，把结果保存到变量 command
            if command is None:  # 如果 command is None 成立，就执行下面缩进的代码
                self.add_notice(  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                    f"Unknown command: /{name}. Type /help to see the list.", "error"  # 执行一行界面相关代码
                )  # 多行语句的结束括号
                return  # 返回结果并结束当前方法
            expanded = await expand_custom_command(command, args, self.config)  # 等待 expand_custom_command 完成，期间让出执行权给界面的其他任务
            display = f"/{name} {args}".strip()  # 调用 strip()，把结果保存到变量 display
            if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
                self.add_notice("Finish or interrupt the current turn first.", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                return  # 返回结果并结束当前方法
            self.add_user(display)  # 调用当前对象的 add_user() 方法：把用户输入作为一条消息加入聊天区
            self.busy = True  # 把右侧的值保存到实例属性 self.busy（self 相当于 this）
            self.set_status("thinking")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
            await self._agent_worker(expanded)  # 等待 self._agent_worker 完成，期间让出执行权给界面的其他任务
        except Exception as exc:  # 捕获到异常时执行这里
            self.add_notice(f"/{name} failed: {type(exc).__name__}: {exc}", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    async def _builtin_slash(self, name: str, args: str) -> bool:  # 定义异步方法 _builtin_slash：执行内置的斜杠命令
        if name in ("exit", "quit"):  # 如果 name in ("exit", "quit") 成立，就执行下面缩进的代码
            await self._quit()  # 等待 self._quit 完成，期间让出执行权给界面的其他任务
            return True  # 返回结果并结束当前方法
        if name == "help":  # 如果 name == "help" 成立，就执行下面缩进的代码
            self.push_screen(HelpScreen(help_markdown(self.config, self.custom_commands)))  # 弹出模态框，不等待用户结果
            return True  # 返回结果并结束当前方法
        if name == "clear":  # 如果 name == "clear" 成立，就执行下面缩进的代码
            if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
                self.add_notice("Interrupt the current turn before clearing.", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                return True  # 返回结果并结束当前方法
            await self._clear_conversation()  # 等待 self._clear_conversation 完成，期间让出执行权给界面的其他任务
            return True  # 返回结果并结束当前方法
        if name == "compact":  # 如果 name == "compact" 成立，就执行下面缩进的代码
            if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
                self.add_notice("Cannot compact while a turn is running.", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                return True  # 返回结果并结束当前方法
            ok = await self.agent.maybe_compact(force=True, instructions=args)  # 等待 self.agent.maybe_compact 完成，期间让出执行权给界面的其他任务
            if not ok:  # 如果 not ok 成立，就执行下面缩进的代码
                self.add_notice("Nothing to compact yet.", "info")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return True  # 返回结果并结束当前方法
        if name == "cost":  # 如果 name == "cost" 成立，就执行下面缩进的代码
            self.add_info("Usage and cost", self._cost_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "status":  # 如果 name == "status" 成立，就执行下面缩进的代码
            self.add_info("Status", self._status_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "doctor":  # 如果 name == "doctor" 成立，就执行下面缩进的代码
            self.add_info("Doctor", self._doctor_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "model":  # 如果 name == "model" 成立，就执行下面缩进的代码
            if args.strip():  # 如果 args.strip() 成立，就执行下面缩进的代码
                await self._switch_model(models.resolve_model_id(args.strip()) or args.strip())  # 等待 self._switch_model 完成，期间让出执行权给界面的其他任务
            else:  # 否则：上面条件都不成立时执行这里
                choice = await self.push_screen_wait(  # 弹出模态框，并等待用户操作后返回结果
                    ModelPickerScreen(self.config.model, mock=self.config.mock)  # 执行一行界面相关代码
                )  # 多行语句的结束括号
                if choice:  # 如果 choice 成立，就执行下面缩进的代码
                    await self._switch_model(choice)  # 等待 self._switch_model 完成，期间让出执行权给界面的其他任务
            return True  # 返回结果并结束当前方法
        if name == "config":  # 如果 name == "config" 成立，就执行下面缩进的代码
            self.add_info("Configuration", self._config_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "permissions":  # 如果 name == "permissions" 成立，就执行下面缩进的代码
            self.add_info("Permissions", self._permissions_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "memory":  # 如果 name == "memory" 成立，就执行下面缩进的代码
            self.add_info("Memory", memory_summary(self.config.cwd))  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "init":  # 如果 name == "init" 成立，就执行下面缩进的代码
            if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
                self.add_notice("Finish the current turn first.", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                return True  # 返回结果并结束当前方法
            self.add_user("/init")  # 调用当前对象的 add_user() 方法：把用户输入作为一条消息加入聊天区
            self.busy = True  # 把右侧的值保存到实例属性 self.busy（self 相当于 this）
            self.set_status("thinking")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
            await self._agent_worker(init_prompt())  # 等待 self._agent_worker 完成，期间让出执行权给界面的其他任务
            return True  # 返回结果并结束当前方法
        if name == "todos":  # 如果 name == "todos" 成立，就执行下面缩进的代码
            self.add_info("Todos", self._todos_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "agents":  # 如果 name == "agents" 成立，就执行下面缩进的代码
            self.add_info("Sub-agents", subagent_listing(self.config.cwd))  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "skills":  # 如果 name == "skills" 成立，就执行下面缩进的代码
            listing = skill_listing(self.config.cwd, self.config.home)  # 调用 skill_listing()，把结果保存到变量 listing
            self.add_info("Skills", listing or "No skills found.")  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "checkpoints":  # 如果 name == "checkpoints" 成立，就执行下面缩进的代码
            self.add_info("Checkpoints", self._checkpoints_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "revert":  # 如果 name == "revert" 成立，就执行下面缩进的代码
            self._revert(args.strip())  # 调用当前对象的 _revert() 方法：处理 /revert 命令，把文件恢复到检查点状态
            return True  # 返回结果并结束当前方法
        if name == "mcp":  # 如果 name == "mcp" 成立，就执行下面缩进的代码
            self.add_info("MCP servers", self._mcp_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
            return True  # 返回结果并结束当前方法
        if name == "resume":  # 如果 name == "resume" 成立，就执行下面缩进的代码
            await self._pick_session()  # 等待 self._pick_session 完成，期间让出执行权给界面的其他任务
            return True  # 返回结果并结束当前方法
        if name == "export":  # 如果 name == "export" 成立，就执行下面缩进的代码
            self._export(args.strip())  # 调用当前对象的 _export() 方法：导出当前会话
            return True  # 返回结果并结束当前方法
        if name == "add-dir":  # 如果 name == "add-dir" 成立，就执行下面缩进的代码
            self._add_dir(args.strip())  # 调用当前对象的 _add_dir() 方法：添加允许访问的目录
            return True  # 返回结果并结束当前方法
        return False  # 返回结果并结束当前方法

    async def _clear_conversation(self) -> None:  # 定义异步方法 _clear_conversation：清空当前聊天记录和界面消息
        self.agent.reset_conversation()  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.cards.clear()  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.task_cards.clear()  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.current_assistant = None  # 把右侧的值保存到实例属性 self.current_assistant（self 相当于 this）
        self.current_thinking = None  # 把右侧的值保存到实例属性 self.current_thinking（self 相当于 this）
        self._thinking_indicator = None  # transcript 将被清空，引用一并作废
        try:  # 捕获下面代码可能抛出的异常
            await self.transcript().remove_children()  # 等待 self.transcript 完成，期间让出执行权给界面的其他任务
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        self.transcript().remove_class("has-messages")  # 移除 CSS 类，恢复控件的默认样式
        self.show_welcome()  # 调用当前对象的 show_welcome() 方法：显示欢迎信息和快捷提示
        self.add_notice("Conversation cleared. The session id is unchanged.", "success")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
        self._refresh_usage()  # 调用当前对象的 _refresh_usage() 方法：重新读取 token 用量和费用并刷新显示
        self.set_status("idle")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字

    async def _switch_model(self, model: str) -> None:  # 定义异步方法 _switch_model：打开模型选择弹窗并切换模型
        if not model:  # 如果 not model 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        if model == self.config.model:  # 如果 model == self.config.model 成立，就执行下面缩进的代码
            self.add_notice(f"Already using {model}.", "info")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        spec = models.get_spec(model)  # 调用 get_spec()，把结果保存到变量 spec
        provider = spec.provider if spec else self.config.provider  # 给变量 provider 赋值：spec.provider if spec else self.config.p
        try:  # 捕获下面代码可能抛出的异常
            fresh = build_config(  # 调用 build_config()，把结果保存到变量 fresh
                self.config.cwd, model=model, provider=provider,  # 读取 self.config 对象的 cwd 属性
                mock=self.config.mock,  # 给变量 mock 赋值：self.config.mock,
            )  # 多行语句的结束括号
        except Exception as exc:  # 捕获到异常时执行这里
            self.add_notice(f"Could not build config: {exc}", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        if not fresh.provider_ready():  # 如果 not fresh.provider_ready() 成立，就执行下面缩进的代码
            self.add_notice(  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                f"No API key configured for provider '{provider}'.", "error"  # 执行一行界面相关代码
            )  # 多行语句的结束括号
            return  # 返回结果并结束当前方法
        await self.agent.set_model(fresh.model, fresh.provider, fresh.api_key,  # 等待 self.agent.set_model 完成，期间让出执行权给界面的其他任务
                                   fresh.base_url)  # 执行一行界面相关代码
        self.config.model = fresh.model  # 读取 self.config 对象的 model 属性
        self.config.provider = fresh.provider  # 读取 self.config 对象的 provider 属性
        self._update_header()  # 调用当前对象的 _update_header() 方法：更新顶部标题栏显示
        self.add_notice(f"Model: {self.config.model} ({self.config.provider})", "success")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    async def _pick_session(self) -> None:  # 定义异步方法 _pick_session：打开会话选择弹窗
        if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
            self.add_notice("Interrupt the current turn before resuming.", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        metas = Session.list_sessions(self.config.session_dir)  # 调用 list_sessions()，把结果保存到变量 metas
        if not metas:  # 如果 not metas 成立，就执行下面缩进的代码
            self.add_notice("No saved sessions for this directory.", "info")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        meta = await self.push_screen_wait(  # 弹出模态框，并等待用户操作后返回结果
            SessionPickerScreen(metas, self.session.meta.id)  # 执行一行界面相关代码
        )  # 多行语句的结束括号
        if meta is None:  # 如果 meta is None 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        await self._load_session(meta)  # 等待 self._load_session 完成，期间让出执行权给界面的其他任务

    async def _load_session(self, meta: SessionMeta) -> None:  # 定义异步方法 _load_session：把选中的历史会话加载到界面
        session = Session.load(self.config.session_dir, meta.id)  # 调用 load()，把结果保存到变量 session
        if session is None:  # 如果 session is None 成立，就执行下面缩进的代码
            self.add_notice(f"Session {meta.id} could not be loaded.", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        try:  # 捕获下面代码可能抛出的异常
            await self.agent.close()  # 等待 self.agent.close 完成，期间让出执行权给界面的其他任务
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        self.provider = create_provider(self.config)  # 把右侧的值保存到实例属性 self.provider（self 相当于 this）
        self.agent = Agent(  # 把右侧的值保存到实例属性 self.agent（self 相当于 this）
            self.config, self.provider, create_tools(),  # 读写当前对象的属性或调用它的方法（self 就是 this）
            callbacks=self.callbacks, session=session,  # 给变量 callbacks 赋值：self.callbacks, session=session,
        )  # 多行语句的结束括号
        if self.mcp_tools:  # 如果 self.mcp_tools 成立，就执行下面缩进的代码
            self.agent.add_tools(self.mcp_tools)  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.session = session  # 把右侧的值保存到实例属性 self.session（self 相当于 this）
        self.cards.clear()  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.task_cards.clear()  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.current_assistant = None  # 把右侧的值保存到实例属性 self.current_assistant（self 相当于 this）
        self.current_thinking = None  # 把右侧的值保存到实例属性 self.current_thinking（self 相当于 this）
        self._thinking_indicator = None  # transcript 将被清空，引用一并作废
        try:  # 捕获下面代码可能抛出的异常
            await self.transcript().remove_children()  # 等待 self.transcript 完成，期间让出执行权给界面的其他任务
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        self.show_welcome()  # 调用当前对象的 show_welcome() 方法：显示欢迎信息和快捷提示
        self.replay_session()  # 调用当前对象的 replay_session() 方法：把已有会话记录重新显示到界面
        self.update_todos(session.todos)  # 调用当前对象的 update_todos() 方法：更新待办面板内容
        self._refresh_usage()  # 调用当前对象的 _refresh_usage() 方法：重新读取 token 用量和费用并刷新显示
        self.set_status("idle")  # 调用当前对象的 set_status() 方法：更新底部状态栏显示的文字
        self.add_notice(f"Resumed session {meta.id}", "success")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    def replay_session(self) -> None:  # 定义方法 replay_session：把已有会话记录重新显示到界面
        if not self.session.messages:  # 如果 not self.session.messages 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self.transcript().add_class("has-messages")  # 添加 CSS 类，改变控件的显示样式
        results: dict[str, ToolResultBlock] = {}  # 给变量 results 赋值：{}
        for message in self.session.messages:  # 循环遍历：依次取出每个元素执行下面代码
            for block in message.content:  # 循环遍历：依次取出每个元素执行下面代码
                if isinstance(block, ToolResultBlock):  # 如果 isinstance(block, ToolResultBlock) 成立，就执行下面缩进的代码
                    results[block.tool_use_id] = block  # 执行一行界面相关代码
        for message in self.session.messages:  # 循环遍历：依次取出每个元素执行下面代码
            if message.role == "user":  # 如果 message.role == "user" 成立，就执行下面缩进的代码
                texts = [  # 给变量 texts 赋值：[
                    block.text for block in message.content  # 执行一行界面相关代码
                    if isinstance(block, TextBlock) and block.text.strip()  # 如果 isinstance(block, TextBlock) and block.text.strip() 成立，就执行下面缩进的代码
                ]  # 多行语句的结束括号
                # 保留图片附件块，恢复会话后仍能看到用户当时发的图。
                image_blocks = [b for b in message.content if isinstance(b, ImageBlock)]  # 调用 content if isinstance()，把结果保存到变量 image_blocks
                text = "\n".join(texts)  # 调用 join()，把结果保存到变量 text
                if text.startswith("<hook-context>") or text.startswith("<referenced-files>"):  # 如果 text.startswith("<hook-context>") or text.startswith("<referenced-files>") 成立，就执行下面缩进的代码
                    continue  # 执行一行界面相关代码
                if text.startswith("This session is being continued"):  # 如果 text.startswith("This session is being continued") 成立，就执行下面缩进的代码
                    self.add_notice("Resumed from a compaction summary.", "info")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
                    continue  # 执行一行界面相关代码
                # 构造要显示的内容：文本块 + 图片块（UserMessage 已支持块列表）。
                display: str | list[Block] = (  # 调用 ()，把结果保存到变量 display
                    [TextBlock(text), *image_blocks] if image_blocks else text  # 执行一行界面相关代码
                )  # 多行语句的结束括号
                if not text and not image_blocks:  # 如果 not text and not image_blocks 成立，就执行下面缩进的代码
                    continue  # 执行一行界面相关代码
                self.transcript().mount(UserMessage(display))  # 把新控件挂载到当前界面容器上
                continue  # 执行一行界面相关代码
            for block in message.content:  # 循环遍历：依次取出每个元素执行下面代码
                if isinstance(block, TextBlock) and block.text.strip():  # 如果 isinstance(block, TextBlock) and block.text.strip() 成立，就执行下面缩进的代码
                    widget = AssistantMessage(block.text)  # 调用 AssistantMessage()，把结果保存到变量 widget
                    self.transcript().mount(widget)  # 把新控件挂载到当前界面容器上
                    widget.start()  # 执行一行界面相关代码
                elif isinstance(block, ToolUseBlock):  # 否则如果：前面的条件都不成立时再判断这个条件
                    tool = self.agent.tools.get(block.name)  # 调用 get()，把结果保存到变量 tool
                    diff = None  # 给变量 diff 赋值：None
                    if tool is not None:  # 如果 tool is not None 成立，就执行下面缩进的代码
                        try:  # 捕获下面代码可能抛出的异常
                            diff = tool.get_diff(block.input, self.agent.ctx)  # 调用 get_diff()，把结果保存到变量 diff
                        except Exception:  # 捕获到异常时执行这里
                            diff = None  # 给变量 diff 赋值：None
                    card = ToolCard(block, tool, diff)  # 调用 ToolCard()，把结果保存到变量 card
                    result_block = results.get(block.id)  # 调用 get()，把结果保存到变量 result_block
                    if result_block is not None:  # 如果 result_block is not None 成立，就执行下面缩进的代码
                        content = result_block.content  # 给变量 content 赋值：result_block.content
                        if isinstance(content, list):  # 如果 isinstance(content, list) 成立，就执行下面缩进的代码
                            content = extract_text(content)  # 调用 extract_text()，把结果保存到变量 content
                        card.set_result(  # 执行一行界面相关代码
                            ToolResult(str(content), is_error=result_block.is_error), 0.0  # 执行一行界面相关代码
                        )  # 多行语句的结束括号
                    self.transcript().mount(card)  # 把新控件挂载到当前界面容器上
        self._scroll_soon()  # 调用当前对象的 _scroll_soon() 方法：安排一次稍后滚动，避免频繁刷新

    # -- reports -----------------------------------------------------------
    def _cost_report(self) -> str:  # 定义内部辅助方法 _cost_report：只在当前类内部使用
        usage = self.agent.total_usage  # 给变量 usage 赋值：self.agent.total_usage
        cost = self.agent.total_cost  # 给变量 cost 赋值：self.agent.total_cost
        spec = models.get_spec(self.config.model)  # 调用 get_spec()，把结果保存到变量 spec
        lines = [  # 给变量 lines 赋值：[
            f"- Model: {self.config.model}",  # 执行一行界面相关代码
            f"- Input tokens: {usage.input_tokens:,}",  # 执行一行界面相关代码
            f"- Output tokens: {usage.output_tokens:,}",  # 执行一行界面相关代码
            f"- Cache write: {usage.cache_creation_input_tokens:,}",  # 执行一行界面相关代码
            f"- Cache read: {usage.cache_read_input_tokens:,}",  # 执行一行界面相关代码
            f"- Estimated cost: ${cost:.4f}",  # 执行一行界面相关代码
        ]  # 多行语句的结束括号
        if spec:  # 如果 spec 成立，就执行下面缩进的代码
            lines += [  # 执行一行界面相关代码
                "",  # 执行一行界面相关代码
                "Estimated prices (USD per 1M tokens):",  # 执行一行界面相关代码
                f"- Input: ${spec.input_price:g}",  # 执行一行界面相关代码
                f"- Output: ${spec.output_price:g}",  # 执行一行界面相关代码
                f"- Cache read: ${spec.cache_read_price:g}",  # 执行一行界面相关代码
                f"- Cache write: ${spec.cache_write_price:g}",  # 执行一行界面相关代码
            ]  # 多行语句的结束括号
        if self.config.mock:  # 如果 self.config.mock 成立，就执行下面缩进的代码
            lines += ["", "Offline mock provider — no real tokens are billed."]  # 执行一行界面相关代码
        return "\n".join(lines)  # 返回结果并结束当前方法

    def _status_report(self) -> str:  # 定义内部辅助方法 _status_report：只在当前类内部使用
        usage = self.agent.total_usage  # 给变量 usage 赋值：self.agent.total_usage
        lines = [  # 给变量 lines 赋值：[
            f"- Model: {self.config.model} · provider {self.config.provider}",  # 执行一行界面相关代码
            f"- Working directory: {self.config.cwd}",  # 执行一行界面相关代码
            f"- Permission mode: {self.config.permission_mode}",  # 执行一行界面相关代码
            f"- Session: {self.session.meta.id} · {self.session.meta.turns} turns",  # 执行一行界面相关代码
            f"- Tokens: {human_tokens(usage.prompt_tokens)} in / "  # 执行一行界面相关代码
            f"{human_tokens(usage.output_tokens)} out · ${self.agent.total_cost:.4f}",  # 执行一行界面相关代码
            f"- Context window: {self.config.context_window:,} tokens",  # 执行一行界面相关代码
            f"- Shell: {self.config.shell}",  # 执行一行界面相关代码
            f"- Todos: {len(self.agent.todos)}",  # 执行一行界面相关代码
        ]  # 多行语句的结束括号
        git = git_info(self.config.cwd)  # 调用 git_info()，把结果保存到变量 git
        if git.get("is_repo"):  # 如果 git.get("is_repo") 成立，就执行下面缩进的代码
            lines.append(f"- Git branch: {git.get('branch')}")  # 执行一行界面相关代码
        return "\n".join(lines)  # 返回结果并结束当前方法

    def _doctor_report(self) -> str:  # 定义内部辅助方法 _doctor_report：只在当前类内部使用
        checks: list[str] = []  # 给变量 checks 赋值：[]
        checks.append(f"- Python {sys.version.split()[0]} on {platform.system()} "  # 执行一行界面相关代码
                      f"{platform.release()}")  # 执行一行界面相关代码
        checks.append(f"- YotCode v{__version__}")  # 执行一行界面相关代码
        checks.append(f"- Terminal: {'interactive' if sys.stdin.isatty() else 'not a tty'}")  # 执行一行界面相关代码
        checks.append(f"- Working directory: {self.config.cwd}")  # 执行一行界面相关代码
        writable = os.access(self.config.cwd, os.W_OK)  # 调用 access()，把结果保存到变量 writable
        checks.append(f"- Working directory writable: {'yes' if writable else 'no'}")  # 执行一行界面相关代码
        shell = self.config.shell  # 给变量 shell 赋值：self.config.shell
        shell_ok = Path(shell).is_file() if os.path.isabs(shell) else bool(  # 调用 Path()，把结果保存到变量 shell_ok
            __import__("shutil").which(shell)  # 执行一行界面相关代码
        )  # 多行语句的结束括号
        checks.append(f"- Shell: {shell} ({'found' if shell_ok else 'not found'})")  # 执行一行界面相关代码
        key = self.config.api_key or ""  # 给变量 key 赋值：self.config.api_key or ""
        masked = (key[:6] + "…" + key[-4:]) if len(key) > 12 else ("set" if key else "missing")  # 调用 ()，把结果保存到变量 masked
        checks.append(f"- Provider: {self.config.provider} · API key: {masked}")  # 执行一行界面相关代码
        checks.append(f"- Base URL: {self.config.base_url}")  # 执行一行界面相关代码
        checks.append(f"- Context window: {self.config.context_window:,} tokens")  # 执行一行界面相关代码
        settings = self.config.settings_files or []  # 给变量 settings 赋值：self.config.settings_files or []
        checks.append("- Settings files: " + (  # 执行一行界面相关代码
            ", ".join(settings) if settings else "none (defaults)"  # 执行一行界面相关代码
        ))  # 执行一行界面相关代码
        memory = memory_summary(self.config.cwd)  # 调用 memory_summary()，把结果保存到变量 memory
        checks.append("- " + memory.replace("\n", "\n  "))  # 执行一行界面相关代码
        git = git_info(self.config.cwd)  # 调用 git_info()，把结果保存到变量 git
        checks.append("- Git: " + (  # 执行一行界面相关代码
            f"branch {git.get('branch')}" if git.get("is_repo") else "not a repository"  # 执行一行界面相关代码
        ))  # 执行一行界面相关代码
        if self.config.mcp_servers:  # 如果 self.config.mcp_servers 成立，就执行下面缩进的代码
            connected = len(getattr(self.mcp_manager, "clients", {}) or {})  # 调用 len()，把结果保存到变量 connected
            checks.append(f"- MCP servers: {connected}/{len(self.config.mcp_servers)} connected")  # 执行一行界面相关代码
        else:  # 否则：上面条件都不成立时执行这里
            checks.append("- MCP servers: none configured")  # 执行一行界面相关代码
        sessions = Session.list_sessions(self.config.session_dir)  # 调用 list_sessions()，把结果保存到变量 sessions
        checks.append(f"- Saved sessions here: {len(sessions)}")  # 执行一行界面相关代码
        return "\n".join(checks)  # 返回结果并结束当前方法

    def _config_report(self) -> str:  # 定义内部辅助方法 _config_report：只在当前类内部使用
        files = self.config.settings_files  # 给变量 files 赋值：self.config.settings_files
        lines = ["Settings files (later files win):", ""]  # 调用 ["Settings files ()，把结果保存到变量 lines
        lines += [f"- {path}" for path in files] or ["- none found; defaults are in use"]  # 执行一行界面相关代码
        lines.append("")  # 执行一行界面相关代码
        lines.append("Effective values:")  # 执行一行界面相关代码
        lines.append("")  # 执行一行界面相关代码
        for key, value in [  # 循环遍历：依次取出每个元素执行下面代码
            ("model", self.config.model),  # 执行一行界面相关代码
            ("provider", self.config.provider),  # 执行一行界面相关代码
            ("permission mode", self.config.permission_mode),  # 执行一行界面相关代码
            ("max tokens", self.config.max_tokens),  # 执行一行界面相关代码
            ("max turns", self.config.max_turns),  # 执行一行界面相关代码
            ("auto compact", self.config.auto_compact),  # 执行一行界面相关代码
            ("compact threshold", self.config.compact_threshold),  # 执行一行界面相关代码
            ("thinking", self.config.thinking),  # 执行一行界面相关代码
            ("shell", self.config.shell),  # 执行一行界面相关代码
        ]:  # 执行一行界面相关代码
            lines.append(f"- {key}: {value}")  # 执行一行界面相关代码
        return "\n".join(lines)  # 返回结果并结束当前方法

    def _permissions_report(self) -> str:  # 定义内部辅助方法 _permissions_report：只在当前类内部使用
        perms = self.config.permissions or {}  # 给变量 perms 赋值：self.config.permissions or {}
        lines = [f"Mode: {self.config.permission_mode}", ""]  # 给变量 lines 赋值：[f"Mode: {self.config.permission_mode}",
        for label, key in (  # 循环遍历：依次取出每个元素执行下面代码
            ("Allow", "allow"), ("Ask", "ask"), ("Deny", "deny"),  # 执行一行界面相关代码
            ("Additional directories", "additionalDirectories"),  # 执行一行界面相关代码
        ):  # 执行一行界面相关代码
            values = perms.get(key) or []  # 调用 get()，把结果保存到变量 values
            lines.append(f"{label}:")  # 执行一行界面相关代码
            if values:  # 如果 values 成立，就执行下面缩进的代码
                lines += [f"- {value}" for value in values]  # 执行一行界面相关代码
            else:  # 否则：上面条件都不成立时执行这里
                lines.append("- (none)")  # 执行一行界面相关代码
            lines.append("")  # 执行一行界面相关代码
        session_allow = sorted(self.agent.permissions.session_allow)  # 调用 sorted()，把结果保存到变量 session_allow
        if session_allow:  # 如果 session_allow 成立，就执行下面缩进的代码
            lines.append("Allowed this session:")  # 执行一行界面相关代码
            lines += [f"- {rule}" for rule in session_allow]  # 执行一行界面相关代码
        lines += [  # 执行一行界面相关代码
            "",  # 执行一行界面相关代码
            "Shift+Tab cycles default → accept edits → plan. "  # 执行一行界面相关代码
            "Rules are saved to .yotcode/settings.local.json when you choose "  # 执行一行界面相关代码
            "\"always allow\".",  # 执行一行界面相关代码
        ]  # 多行语句的结束括号
        return "\n".join(lines)  # 返回结果并结束当前方法

    def _todos_report(self) -> str:  # 定义内部辅助方法 _todos_report：只在当前类内部使用
        todos = self.agent.todos  # 给变量 todos 赋值：self.agent.todos
        if not todos:  # 如果 not todos 成立，就执行下面缩进的代码
            return "No todos yet. Ask YotCode to plan multi-step work."  # 返回结果并结束当前方法
        symbols = {  # 给变量 symbols 赋值：{
            "completed": "√", "in_progress": "~", "pending": "○",  # 执行一行界面相关代码
        }  # 多行语句的结束括号
        done = sum(1 for t in todos if t.get("status") == "completed")  # 调用 sum()，把结果保存到变量 done
        lines = [f"{done}/{len(todos)} complete", ""]  # 调用 [f"{done}/{len()，把结果保存到变量 lines
        for todo in todos:  # 循环遍历：依次取出每个元素执行下面代码
            mark = symbols.get(str(todo.get("status")), "○")  # 调用 get()，把结果保存到变量 mark
            lines.append(f"- {mark} {todo.get('content') or ''}")  # 执行一行界面相关代码
        return "\n".join(lines)  # 返回结果并结束当前方法

    def _mcp_report(self) -> str:  # 定义内部辅助方法 _mcp_report：只在当前类内部使用
        servers = self.config.mcp_servers or {}  # 给变量 servers 赋值：self.config.mcp_servers or {}
        if not servers:  # 如果 not servers 成立，就执行下面缩进的代码
            return "No MCP servers configured. Add mcpServers to settings.json."  # 返回结果并结束当前方法
        lines: list[str] = []  # 给变量 lines 赋值：[]
        clients = getattr(self.mcp_manager, "clients", {}) or {}  # 调用 getattr()，把结果保存到变量 clients
        errors = getattr(self.mcp_manager, "errors", {}) or {}  # 调用 getattr()，把结果保存到变量 errors
        for name, cfg in servers.items():  # 循环遍历：依次取出每个元素执行下面代码
            if name in clients:  # 如果 name in clients 成立，就执行下面缩进的代码
                count = len(getattr(clients[name], "tools", []) or [])  # 调用 len()，把结果保存到变量 count
                lines.append(f"- {name}: connected ({count} tools)")  # 执行一行界面相关代码
            elif name in errors:  # 否则如果：前面的条件都不成立时再判断这个条件
                lines.append(f"- {name}: error: {errors[name]}")  # 执行一行界面相关代码
            else:  # 否则：上面条件都不成立时执行这里
                lines.append(f"- {name}: not connected")  # 执行一行界面相关代码
        tools = [tool.name for tool in self.mcp_tools]  # 给变量 tools 赋值：[tool.name for tool in self.mcp_tools]
        if tools:  # 如果 tools 成立，就执行下面缩进的代码
            lines += ["", "Tools:", ""] + [f"- {tool}" for tool in tools]  # 执行一行界面相关代码
        return "\n".join(lines)  # 返回结果并结束当前方法

    def _export(self, target: str) -> None:  # 定义内部辅助方法 _export：只在当前类内部使用
        if target:  # 如果 target 成立，就执行下面缩进的代码
            path = expand_path(target, self.config.cwd)  # 调用 expand_path()，把结果保存到变量 path
        else:  # 否则：上面条件都不成立时执行这里
            stamp = time.strftime("%Y%m%d-%H%M%S")  # 调用 strftime()，把结果保存到变量 stamp
            path = self.config.cwd / f"yotcode-session-{stamp}.md"  # 给变量 path 赋值：self.config.cwd / f"yotcode-session-{sta
        try:  # 捕获下面代码可能抛出的异常
            write_text(path, self.session.export_markdown(), newline="\n")  # 执行一行界面相关代码
        except Exception as exc:  # 捕获到异常时执行这里
            self.add_notice(f"Export failed: {exc}", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        self.add_notice(f"Exported transcript to {path}", "success")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    def _add_dir(self, raw: str) -> None:  # 定义内部辅助方法 _add_dir：只在当前类内部使用
        if not raw:  # 如果 not raw 成立，就执行下面缩进的代码
            self.add_notice("Usage: /add-dir <path>", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        path = expand_path(raw, self.config.cwd)  # 调用 expand_path()，把结果保存到变量 path
        if not path.is_dir():  # 如果 not path.is_dir() 成立，就执行下面缩进的代码
            self.add_notice(f"Not a directory: {path}", "error")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        dirs = self.config.permissions.setdefault("additionalDirectories", [])  # 调用 setdefault()，把结果保存到变量 dirs
        if str(path) not in dirs:  # 如果 str(path) not in dirs 成立，就执行下面缩进的代码
            dirs.append(str(path))  # 执行一行界面相关代码
        if path not in self.agent.permissions.additional_dirs:  # 如果 path not in self.agent.permissions.additional_dirs 成立，就执行下面缩进的代码
            self.agent.permissions.additional_dirs.append(path)  # 读写当前对象的属性或调用它的方法（self 就是 this）
        self.add_notice(f"Additional directory allowed: {path}", "success")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    # -- MCP ---------------------------------------------------------------
    async def _connect_mcp(self) -> None:  # 定义异步方法 _connect_mcp：连接 MCP 服务器
        from ..tools.mcp import MCPManager  # 从模块导入需要的名称

        self.mcp_manager = MCPManager(self.config.mcp_servers, self.config.cwd)  # 把右侧的值保存到实例属性 self.mcp_manager（self 相当于 this）
        tools = await self.mcp_manager.connect_all(self.callbacks.on_notice)  # 等待 self.mcp_manager.connect_all 完成，期间让出执行权给界面的其他任务
        self.mcp_tools = tools  # 把右侧的值保存到实例属性 self.mcp_tools（self 相当于 this）
        if tools:  # 如果 tools 成立，就执行下面缩进的代码
            self.agent.add_tools(tools)  # 读写当前对象的属性或调用它的方法（self 就是 this）

    # -- completions -------------------------------------------------------
    def command_completions(self, prefix: str) -> list[tuple[str, str, str]]:  # 定义方法 command_completions：生成斜杠命令的补全候选
        prefix = prefix.lower()  # 调用 lower()，把结果保存到变量 prefix
        items: list[tuple[str, str, str]] = []  # 给变量 items 赋值：[]
        for item in BUILTIN_COMMANDS:  # 循环遍历：依次取出每个元素执行下面代码
            name = item["name"]  # 给变量 name 赋值：item["name"]
            if prefix and not name.lower().startswith(prefix):  # 如果 prefix and not name.lower().startswith(prefix) 成立，就执行下面缩进的代码
                continue  # 执行一行界面相关代码
            display = "/" + name + ((" " + item["args"]) if item["args"] else "")  # 调用 "/" + name + ()，把结果保存到变量 display
            items.append((display, "/" + name, item["description"]))  # 执行一行界面相关代码
        for name, command in self.custom_commands.items():  # 循环遍历：依次取出每个元素执行下面代码
            if prefix and not name.lower().startswith(prefix):  # 如果 prefix and not name.lower().startswith(prefix) 成立，就执行下面缩进的代码
                continue  # 执行一行界面相关代码
            items.append(("/" + name, "/" + name, command.description))  # 执行一行界面相关代码
        return items  # 返回结果并结束当前方法

    def _files(self) -> list[tuple[str, bool]]:  # 定义内部辅助方法 _files：只在当前类内部使用
        now = time.time()  # 调用 time()，把结果保存到变量 now
        if self._file_cache is not None and now - self._file_cache_at < 30:  # 如果 self._file_cache is not None and now - self._file_cache_at < 30 成立，就执行下面缩进的代码
            return self._file_cache  # 返回结果并结束当前方法
        from ..tools.file_tools import IGNORED_DIRS  # 从模块导入需要的名称

        cwd = self.config.cwd  # 给变量 cwd 赋值：self.config.cwd
        entries: list[tuple[str, bool]] = []  # 给变量 entries 赋值：[]
        try:  # 捕获下面代码可能抛出的异常
            for root, dirs, files in os.walk(cwd):  # 循环遍历：依次取出每个元素执行下面代码
                dirs[:] = [  # 执行一行界面相关代码
                    d for d in dirs  # 执行一行界面相关代码
                    if d not in IGNORED_DIRS  # 如果 d not in IGNORED_DIRS 成立，就执行下面缩进的代码
                    and (not d.startswith(".") or d in (".claude", ".yotcode", ".github"))  # 执行一行界面相关代码
                ]  # 多行语句的结束括号
                rel_root = os.path.relpath(root, cwd).replace("\\", "/")  # 调用 relpath()，把结果保存到变量 rel_root
                for directory in dirs:  # 循环遍历：依次取出每个元素执行下面代码
                    rel = directory if rel_root == "." else f"{rel_root}/{directory}"  # 给变量 rel 赋值：directory if rel_root == "." else f"{rel
                    entries.append((rel + "/", True))  # 执行一行界面相关代码
                for name in files:  # 循环遍历：依次取出每个元素执行下面代码
                    rel = name if rel_root == "." else f"{rel_root}/{name}"  # 给变量 rel 赋值：name if rel_root == "." else f"{rel_root
                    entries.append((rel, False))  # 执行一行界面相关代码
                if len(entries) > 25_000:  # 如果 len(entries) > 25_000 成立，就执行下面缩进的代码
                    break  # 执行一行界面相关代码
        except OSError:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        self._file_cache = entries  # 把右侧的值保存到实例属性 self._file_cache（self 相当于 this）
        self._file_cache_at = now  # 把右侧的值保存到实例属性 self._file_cache_at（self 相当于 this）
        return entries  # 返回结果并结束当前方法

    def file_completions(self, prefix: str) -> list[tuple[str, str, str]]:  # 定义方法 file_completions：生成文件路径的补全候选
        needle = prefix.lower().replace("\\", "/")  # 调用 lower()，把结果保存到变量 needle
        files = self._files()  # 调用 _files()，把结果保存到变量 files
        if needle:  # 如果 needle 成立，就执行下面缩进的代码
            matches = [entry for entry in files if needle in entry[0].lower()]  # 调用 lower()，把结果保存到变量 matches
            matches.sort(key=lambda entry: (  # 执行一行界面相关代码
                not entry[0].lower().startswith(needle),  # 执行一行界面相关代码
                entry[0].count("/"),  # 执行一行界面相关代码
                len(entry[0]),  # 执行一行界面相关代码
            ))  # 执行一行界面相关代码
        else:  # 否则：上面条件都不成立时执行这里
            matches = sorted(files, key=lambda entry: (entry[0].count("/"), entry[0]))[:200]  # 调用 sorted()，把结果保存到变量 matches
        out: list[tuple[str, str, str]] = []  # 给变量 out 赋值：[]
        for rel, is_dir in matches[:60]:  # 循环遍历：依次取出每个元素执行下面代码
            label = rel if is_dir else rel.rsplit("/", 1)[-1]  # 调用 rsplit()，把结果保存到变量 label
            description = "" if is_dir else (rel.rsplit("/", 1)[0] if "/" in rel else "")  # 调用 "" if is_dir else ()，把结果保存到变量 description
            out.append((label, "@" + rel, description))  # 执行一行界面相关代码
        return out  # 返回结果并结束当前方法

    # -- palette -----------------------------------------------------------
    def _palette_items(self) -> list[tuple[str, str, str]]:  # 定义内部辅助方法 _palette_items：只在当前类内部使用
        items = [(item["name"], item["args"], item["description"])  # 调用 [()，把结果保存到变量 items
                 for item in BUILTIN_COMMANDS]  # 循环遍历：依次取出每个元素执行下面代码
        items += [(name, "", command.description)  # 执行一行界面相关代码
                  for name, command in self.custom_commands.items()]  # 循环遍历：依次取出每个元素执行下面代码
        return items  # 返回结果并结束当前方法

    # -- actions -----------------------------------------------------------
    def _modal_open(self) -> bool:  # 定义内部辅助方法 _modal_open：只在当前类内部使用
        return isinstance(self.screen, (  # 返回结果并结束当前方法
            PermissionScreen, HelpScreen, ModelPickerScreen,  # 执行一行界面相关代码
            SessionPickerScreen, QuestionScreen, CommandPaletteScreen,  # 执行一行界面相关代码
        ))  # 执行一行界面相关代码

    def action_interrupt_or_quit(self) -> None:  # 定义快捷键动作 interrupt_or_quit：Textual 按绑定自动调用
        screen = self.screen  # 给变量 screen 赋值：self.screen
        if isinstance(screen, PermissionScreen):  # 如果 isinstance(screen, PermissionScreen) 成立，就执行下面缩进的代码
            screen.dismiss(PermissionDecision(False, reason="the user interrupted"))  # 执行一行界面相关代码
            return  # 返回结果并结束当前方法
        if isinstance(screen, (HelpScreen, ModelPickerScreen, SessionPickerScreen,  # 如果 isinstance(screen, (HelpScreen, ModelPickerScreen, SessionPickerScreen, 成立，就执行下面缩进的代码
                               QuestionScreen, CommandPaletteScreen)):  # 执行一行界面相关代码
            screen.dismiss(None)  # 执行一行界面相关代码
            return  # 返回结果并结束当前方法
        if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
            self.agent.interrupt()  # 读写当前对象的属性或调用它的方法（self 就是 this）
            self.add_notice("Interrupting the current turn…", "warning")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知
            return  # 返回结果并结束当前方法
        prompt = self.prompt_area().prompt  # 调用 prompt_area()，把结果保存到变量 prompt
        if prompt.text:  # 如果 prompt.text 成立，就执行下面缩进的代码
            prompt.clear()  # 执行一行界面相关代码
            return  # 返回结果并结束当前方法
        now = time.time()  # 调用 time()，把结果保存到变量 now
        if now - self._last_ctrl_c < 1.5:  # 如果 now - self._last_ctrl_c < 1.5 成立，就执行下面缩进的代码
            self.action_quit_app()  # 调用当前对象的 action_quit_app() 方法：退出应用程序
        else:  # 否则：上面条件都不成立时执行这里
            self._last_ctrl_c = now  # 把右侧的值保存到实例属性 self._last_ctrl_c（self 相当于 this）
            self.add_notice("Press Ctrl+C again to exit, or use /exit.", "info")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    def action_escape(self) -> None:  # 定义方法 action_escape：响应 Esc 键
        if self.busy:  # 如果 self.busy 成立，就执行下面缩进的代码
            self.agent.interrupt()  # 读写当前对象的属性或调用它的方法（self 就是 this）
            return  # 返回结果并结束当前方法
        try:  # 捕获下面代码可能抛出的异常
            area = self.prompt_area()  # 调用 prompt_area()，把结果保存到变量 area
            area._hide_completions()  # 执行一行界面相关代码
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做

    def action_cycle_mode(self) -> None:  # 定义方法 action_cycle_mode：切换权限模式（default/acceptEdits/plan/bypass）
        current = self.config.permission_mode  # 给变量 current 赋值：self.config.permission_mode
        if current in MODE_ORDER:  # 如果 current in MODE_ORDER 成立，就执行下面缩进的代码
            index = MODE_ORDER.index(current)  # 调用 index()，把结果保存到变量 index
            next_mode = MODE_ORDER[(index + 1) % len(MODE_ORDER)]  # 调用 MODE_ORDER[()，把结果保存到变量 next_mode
        else:  # 否则：上面条件都不成立时执行这里
            next_mode = "default"  # 给变量 next_mode 赋值："default"
        self.agent.set_permission_mode(next_mode)  # 读写当前对象的属性或调用它的方法（self 就是 this）
        # 模式同时体现在输入框前缀和输入框下方的状态栏。
        # set_permission_mode() 内部已经通过 on_status 回调更新了状态栏，
        # 这里只更新输入框前缀，避免同一帧内二次重绘整行底栏（conhost 下
        # 二次重绘会让上一行模式文案残留，出现多行状态栏）。
        try:  # 捕获下面代码可能抛出的异常
            self.prompt_area().set_mode(next_mode)  # 调用当前对象的 prompt_area() 方法：获取输入框所在容器
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做

    def action_ctrl_d(self) -> None:  # 定义快捷键动作 ctrl_d：Textual 按绑定自动调用
        prompt = self.prompt_area().prompt  # 调用 prompt_area()，把结果保存到变量 prompt
        if prompt.text:  # 如果 prompt.text 成立，就执行下面缩进的代码
            try:  # 捕获下面代码可能抛出的异常
                prompt.action_delete_right()  # 执行一行界面相关代码
            except Exception:  # 捕获到异常时执行这里
                pass  # 空语句：占位，什么都不做
            return  # 返回结果并结束当前方法
        self.action_quit_app()  # 调用当前对象的 action_quit_app() 方法：退出应用程序

    def action_quit_app(self) -> None:  # 定义快捷键动作 quit_app：Textual 按绑定自动调用
        self.run_worker(self._quit(), group="quit", exclusive=True)  # 调用当前对象的 run_worker() 方法：调用当前对象自己的方法

    async def _quit(self) -> None:  # 定义异步方法 _quit：执行退出前的清理并退出
        try:  # 捕获下面代码可能抛出的异常
            await self.agent.close()  # 等待 self.agent.close 完成，期间让出执行权给界面的其他任务
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        if self.mcp_manager is not None:  # 如果 self.mcp_manager is not None 成立，就执行下面缩进的代码
            try:  # 捕获下面代码可能抛出的异常
                await self.mcp_manager.close()  # 等待 self.mcp_manager.close 完成，期间让出执行权给界面的其他任务
            except Exception:  # 捕获到异常时执行这里
                pass  # 空语句：占位，什么都不做
        self.exit()  # 调用当前对象的 exit() 方法：调用当前对象自己的方法

    def action_clear_screen(self) -> None:  # 定义方法 action_clear_screen：清空聊天区
        if self._modal_open():  # 如果 self._modal_open() 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self.run_worker(self._clear_screen(), group="ui", exclusive=True)  # 调用当前对象的 run_worker() 方法：调用当前对象自己的方法

    async def _clear_screen(self) -> None:  # 定义异步方法 _clear_screen：真正执行清空聊天区动作
        try:  # 捕获下面代码可能抛出的异常
            await self.transcript().remove_children()  # 等待 self.transcript 完成，期间让出执行权给界面的其他任务
        except Exception:  # 捕获到异常时执行这里
            pass  # 空语句：占位，什么都不做
        self.transcript().remove_class("has-messages")  # 移除 CSS 类，恢复控件的默认样式
        self.show_welcome()  # 调用当前对象的 show_welcome() 方法：显示欢迎信息和快捷提示
        self.add_notice("Screen cleared — the conversation is still in context.", "info")  # 调用当前对象的 add_notice() 方法：在聊天区加入一条普通通知

    def action_toggle_tools(self) -> None:  # 定义方法 action_toggle_tools：展开或折叠工具详情
        if self._modal_open():  # 如果 self._modal_open() 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        for card in self.query(ToolCard):  # 按选择器查找多个界面控件
            card.toggle()  # 执行一行界面相关代码
        self.scroll_down(force=True)  # 调用当前对象的 scroll_down() 方法：把消息区滚动到底部，让用户看到最新内容

    def action_help(self) -> None:  # 定义方法 action_help：显示帮助弹窗
        if self._modal_open():  # 如果 self._modal_open() 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self.push_screen(HelpScreen(help_markdown(self.config, self.custom_commands)))  # 弹出模态框，不等待用户结果

    def action_command_palette(self) -> None:  # 定义方法 action_command_palette：打开命令面板
        if self._modal_open():  # 如果 self._modal_open() 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self.push_screen(  # 弹出模态框，不等待用户结果
            CommandPaletteScreen(self._palette_items()), self._palette_chosen  # 执行一行界面相关代码
        )  # 多行语句的结束括号

    def _palette_chosen(self, name: str | None) -> None:  # 定义内部辅助方法 _palette_chosen：只在当前类内部使用
        if not name:  # 如果 not name 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        area = self.prompt_area()  # 调用 prompt_area()，把结果保存到变量 area
        area._set_text("/" + name + " ")  # 执行一行界面相关代码
        area.prompt.focus()  # 把键盘焦点交给这个控件

    def action_resume_picker(self) -> None:  # 定义方法 action_resume_picker：打开会话恢复面板
        if self._modal_open():  # 如果 self._modal_open() 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self.run_worker(self._pick_session(), group="command", exclusive=True)  # 调用当前对象的 run_worker() 方法：调用当前对象自己的方法

    def action_show_todos(self) -> None:  # 定义方法 action_show_todos：显示待办面板
        if self._modal_open():  # 如果 self._modal_open() 成立，就执行下面缩进的代码
            return  # 返回结果并结束当前方法
        self.add_info("Todos", self._todos_report())  # 调用当前对象的 add_info() 方法：在聊天区加入一条纯文本信息卡片
