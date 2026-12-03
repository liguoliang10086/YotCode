"""Agent 主循环：流式输出 → 工具调用 → 权限检查 → 结果回填 → 继续。

一次 run() 的流程：
  用户输入
    └─> provider.stream() 逐块产出 TextDelta / ThinkingDelta / ToolUseReady
        └─> 如果模型请求了工具：先跑 PreToolUse hook，再走权限判断
            └─> 执行工具，把 ToolResultBlock 作为 user 消息追加
                └─> 进入下一轮，让模型根据工具结果继续
                    └─> 没有 tool_use / 达到 max_turns / 用户打断时结束

所有消息都保存在 Session 中（JSONL），因此可以 --continue 恢复。  # 跳到下一个工具
本文件只负责“编排”：API 协议在 providers/，工具实现在 tools/，
权限规则在 permissions.py，上下文压缩在同文件 maybe_compact()。

小白导读：
  这里是整个软件的“大脑”，但大脑不亲自干所有活：它只按固定顺序把别人产出的
  事件串起来——先让 provider 吐出文字/工具请求，再问权限，再调用工具拿到结果，
  最后把结果塞回消息列表进入下一轮。UI 和无头模式都不在这里，它们通过回调
  接口接收事件，所以同一套大脑能驱动两种外壳。

Java 背景速览（本文件常见写法）
--------------------------------
* ``async def run(...)``：异步方法，调用时必须 ``await run(...)``。
  Java 里类似返回 CompletableFuture<T> 的方法，但 Python 写起来像普通函数。
* ``async for event in provider.stream():``：异步迭代，每产出一条事件就处理一次，
  不必等所有结果都到齐，这样才能边生成边显示。
* ``yield`` / ``async yield``：生成器，函数可以“吐出”多个值而不是只 return 一个；  # 提前返回，不往下走
  Java 里没有直接对应物，通常要实现 Iterator。
* ``Callable[[参数类型], 返回类型]``：类型提示“可调用对象”，类似 Java 的 Function 接口。
* ``copy.deepcopy(msg)``：深拷贝；Python 对象默认赋值只是引用，Java 里也要区分 = 和 clone。
* ``for ... else:``：for 循环正常跑完（没 break）才执行 else，Java 没有这个语法。  # 跳出主循环
* ``if not result:``：判断“空/假”。空字符串、空列表、0、None 都是假值。

建议阅读路线（按这个顺序看最容易懂）：
  1. __init__()      —— 看清 Agent 持有哪些零件：配置、供应商、工具、会话、提示词。
  2. tool_specs()    —— 看工具如何变成大模型能理解的 JSON Schema。
  3. run()           —— ★主循环，最重要：发请求 → 收流 → 执行工具 → 回填结果 → 重复。
  4. _stream_assistant() —— 真正的网络请求在这里，看系统提示词/消息/工具怎样一起发出去。
  5. _execute_tool_batch() / _execute_tool() —— 工具如何并发、如何检查权限、如何回填结果。
  6. _api_messages() / maybe_compact() —— 历史太长时怎样裁剪与压缩。
  7. prompts.py / skills.py / tools/mcp.py —— 系统提示词、Skill 清单、MCP 工具的来源。
  8. providers/openai_compat.py —— 请求体怎样拼成 OpenAI 格式，流式响应怎样翻译回来。
"""
from __future__ import annotations  # 让类型注解延迟求值，避免循环导入时报错

import asyncio  # 导入异步框架：本文件的 async/await 都靠它
import copy  # 导入拷贝工具：复制配置对象时避免改到原对象
import fnmatch  # 导入通配符匹配：工具黑白名单用 *.py 这类模式
import time  # 导入计时器：统计每个工具执行耗时
import traceback  # 导入堆栈工具：debug 模式下打印工具异常的完整堆栈
from dataclasses import dataclass, field  # 导入数据类装饰器：PermissionRequest 用它定义
from pathlib import Path  # 导入路径类：@文件提及解析成绝对路径时用
from typing import Any, Callable  # 导入类型提示：只给 IDE 看，运行时不强制

from .attachments import is_image_path, path_to_block  # 导入附件处理：图片路径转 ImageBlock
from .checkpoints import CheckpointStore  # 导入检查点：改文件前存快照，方便 /revert
from .config import Config  # 导入配置类型：模型、权限、路径等都在里面
from .hooks import HookRunner  # 导入钩子引擎：在关键节点跑外部脚本
from .memory import memory_summary  # 导入记忆摘要：读取 CLAUDE.md / YOTCODE.md
from .models import cost_for_usage  # 导入计价函数：按模型把 token 换算成美元
from .permissions import (  # 导入权限判断所需的类型和函数
    PermissionDecision,
    PermissionManager,
    persist_allow_rule,
    suggest_rule,
)
from .prompts import build_system_prompt, compaction_prompt  # 导入系统提示词构造器：Skill 清单也在这里拼进去
from .providers.base import (  # 导入供应商抽象层：流式事件类型都定义在这里
    Interrupted,
    ModelError,
    Provider,
    TextDelta,
    ThinkingDelta,
    ToolUseReady,
    TurnDone,
)
from .session import Session, SessionMeta  # 导入会话：消息历史存成 JSONL，可 --continue 恢复
from .subagents import SubagentSpec, load_subagents  # 导入子代理配置：Task 工具派活时按它限定工具
from .tools import (  # 导入内置工具注册中心：create_tools 造出全部内置工具
    ShellManager,
    Tool,
    ToolContext,
    ToolResult,
    create_tools,
    filter_tools,
)
from .tools.interaction import ExitPlanModeTool  # 导入退出计划模式工具：plan 模式批准时用
from .types import (  # 导入消息/内容块类型：TextBlock、ToolUseBlock 等
    Block,
    ImageBlock,
    Message,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
    assistant_message,
    message_from_dict,
    message_to_dict,
    tool_result_message,
    user_message,
)
from .utils import read_text  # 导入安全读取文本工具：@文件提及时读取内容


# --------------------------------------------------------------------------
# callback plumbing
# --------------------------------------------------------------------------
@dataclass
class PermissionRequest:
    tool: Tool  # 触发这次权限请求的工具对象
    data: dict[str, Any]  # 这次工具调用的参数字典
    summary: str  # 给弹窗显示的简短说明
    suggestion: str  # 可记住的权限规则建议（允许用户选「总是允许」）
    preview: tuple[str, str, str] | None = None  # 改动预览（文件路径、旧内容、新内容），没有则 None
    kind: str = "tool"  # 请求类型：tool=普通工具，plan=计划批准
    warning: str = ""  # 危险操作警告文案，默认空


class AgentCallbacks:
    """Agent 通知外界的接口：只重写自己关心的事件即可。

    事件回调是同步的（例如打印一段文字），需要“问用户”的回调是异步的（要 await）。
    Agent 只认识这个接口，不认识 Textual，所以界面和无头输出可以共用同一套大脑。
    """

    def on_turn_start(self, index: int) -> None: ...  # 回调：新一轮模型请求开始，界面可重置本轮显示
    def on_text(self, text: str) -> None: ...  # 回调：收到模型吐出的一段文字（流式）
    def on_thinking(self, text: str) -> None: ...  # 回调：收到模型的一段思考内容（流式）
    def on_tool_start(self, block: ToolUseBlock) -> None: ...  # 回调：模型请求调用某个工具，界面显示工具名
    def on_tool_result(self, block: ToolUseBlock, result: ToolResult,  # 回调：工具执行完成，把结果交给界面显示
                       duration: float) -> None: ...
    def on_notice(self, message: str, level: str = "info") -> None: ...  # 回调：普通通知/警告/错误提示
    def on_todos(self, todos: list[dict[str, Any]]) -> None: ...  # 回调：待办列表变化，界面刷新任务面板
    def on_usage(self, usage: Usage, cost: float, total_usage: Usage,  # 回调：token 用量与费用更新
                 total_cost: float) -> None: ...
    def on_turn_end(self, usage: Usage, stop_reason: str,  # 回调：一轮模型输出结束
                    interrupted: bool = False) -> None: ...
    def on_status(self, status: str, detail: str = "") -> None: ...  # 回调：状态变化（thinking / tool / idle）
    def on_compaction(self, summary: str, auto: bool) -> None: ...  # 回调：上下文压缩完成，通知界面
    def on_subagent_progress(self, description: str, text: str) -> None: ...  # 回调：子代理产出了一点内容
    def on_subagent_start(self, description: str, agent_type: str) -> None: ...  # 回调：子代理开始运行
    def on_subagent_end(self, description: str, report: str) -> None: ...  # 回调：子代理结束并返回报告

    async def request_permission(self, request: PermissionRequest) -> PermissionDecision:  # 异步回调：向用户弹窗请求权限；默认无界面直接拒绝
        return PermissionDecision(False, reason="No interactive UI available to ask for permission")  # 提前返回，不往下走

    async def ask_user(self, question: str, header: str, options: list[str],  # 异步回调：向用户提问；默认无界面返回 None
                       descriptions: list[str], multi_select: bool) -> str | None:
        return None  # 提前返回，不往下走


class SubagentCallbacks(AgentCallbacks):
    def __init__(self, parent: "Agent", description: str) -> None:
        self.parent = parent  # 记住父代理：进度要转发给父代理的界面
        self.description = description  # 记住任务描述：界面显示进度时带上它
        self.parts: list[str] = []  # 收集子代理产出的文字片段，最后拼成报告

    def on_text(self, text: str) -> None:  # 回调：收到模型吐出的一段文字（流式）
        self.parts.append(text)  # 把子代理吐出的文字存进报告
        self.parent.callbacks.on_subagent_progress(self.description, text)  # 把进度实时转发给父代理界面

    def on_thinking(self, text: str) -> None:  # 回调：收到模型的一段思考内容（流式）
        self.parent.callbacks.on_subagent_progress(self.description, "")  # 思考内容不显示文字，只推送一个空进度表示还在干活

    def on_tool_start(self, block: ToolUseBlock) -> None:  # 回调：模型请求调用某个工具，界面显示工具名
        self.parent.callbacks.on_subagent_progress(
            self.description, f"\n· {block.name} {_short(block.input)}\n"
        )

    def on_notice(self, message: str, level: str = "info") -> None:  # 回调：普通通知/警告/错误提示
        self.parent.callbacks.on_notice(message, level)

    def on_todos(self, todos: list[dict[str, Any]]) -> None:  # 回调：待办列表变化，界面刷新任务面板
        pass  # 什么都不做，继续往下

    def on_usage(self, usage: Usage, cost: float, total_usage: Usage,  # 回调：token 用量与费用更新
                 total_cost: float) -> None:
        pass  # 什么都不做，继续往下

    async def request_permission(self, request: PermissionRequest) -> PermissionDecision:  # 异步回调：向用户弹窗请求权限；默认无界面直接拒绝
        return await self.parent.callbacks.request_permission(request)  # 权限弹窗交给父代理处理，保证全局只有一个弹窗

    async def ask_user(self, question: str, header: str, options: list[str],  # 异步回调：向用户提问；默认无界面返回 None
                       descriptions: list[str], multi_select: bool) -> str | None:
        return await self.parent.callbacks.ask_user(  # 提问弹窗同样委托给父代理
            question, header, options, descriptions, multi_select
        )


def _short(data: dict[str, Any], limit: int = 70) -> str:  # 把参数字典压成短字符串，日志里不刷屏
    text = ", ".join(
        f"{k}={v}" if not isinstance(v, str) else f"{k}={v!r}"
        for k, v in list(data.items())[:2]
    )
    return text[:limit] + ("..." if len(text) > limit else "")  # 提前返回，不往下走


def _estimate_tokens(messages: list[Message]) -> int:  # 粗估消息占多少 token：字符数/3.2，再按条数补偿
    chars = 0  # 累加器：所有内容块的字符数
    for message in messages:
        for block in message.content:
            if isinstance(block, TextBlock):
                chars += len(block.text)  # 文字块的字符数计入总量
            elif isinstance(block, ThinkingBlock):
                chars += len(block.thinking)  # 思考块的字符数计入总量
            elif isinstance(block, ToolUseBlock):
                chars += len(str(block.input)) + len(block.name)  # 工具调用块：工具名+参数字符串都计入
            elif isinstance(block, ToolResultBlock):
                content = block.content
                if isinstance(content, str):  # 工具结果是纯文本
                    chars += len(content)  # 工具结果（纯文本）计入字符数
                else:  # 工具结果是内容块列表而非纯文本
                    chars += sum(len(getattr(b, "text", "")) for b in content)  # 工具结果（内容块列表）逐块计入
    return int(chars / 3.2) + 32 * len(messages)  # 经验公式：约 3.2 字符一个 token，每条消息另有固定开销


def _render_transcript(messages: list[Message], limit: int = 180_000) -> str:  # 把历史消息渲染成可读文本，供压缩时喂给模型
    parts: list[str] = []  # 收集渲染后的各行文本
    for message in messages:
        parts.append(f"### {message.role.upper()}")  # 每条消息前加一个 Markdown 标题标明角色（USER/ASSISTANT）
        for block in message.content:
            if isinstance(block, TextBlock) and block.text.strip():  # 是非空文字块
                parts.append(block.text)  # 文字块原样写入
            elif isinstance(block, ThinkingBlock) and block.thinking.strip():  # 是非空思考块
                parts.append(f"[thinking] {block.thinking[:1500]}")  # 思考块截断到 1500 字，避免摘要超长
            elif isinstance(block, ToolUseBlock):
                parts.append(f"[tool_use {block.name}] {_short(block.input, 800)}")  # 工具调用：只记工具名和截断后的参数
            elif isinstance(block, ToolResultBlock):
                content = block.content
                if isinstance(content, list):  # 工具结果是内容块列表
                    content = "\n".join(getattr(b, "text", "[image]") for b in content)
                text = str(content)
                if len(text) > 2500:  # 工具结果太长，需要截断
                    text = text[:2000] + f"\n... [{len(text) - 2500} chars omitted] ...\n" + text[-500:]  # 超长结果只留头 2000 字和尾 500 字，中间省略
                parts.append(f"[tool_result{' ERROR' if block.is_error else ''}] {text}")  # 工具结果：失败的标注 ERROR，方便模型知道哪步没成功
        parts.append("")  # 每条消息之间空一行，可读性更好
    out = "\n".join(parts)  # 把所有行拼成一整段文本
    if len(out) > limit:  # 渲染结果仍超长，需要再截
        out = out[: limit // 2] + "\n\n... [middle of transcript omitted] ...\n\n" + out[-limit // 2:]  # 总体仍超长就只留前后两半，中间截断
    return out  # 提前返回，不往下走


# --------------------------------------------------------------------------
# agent
# --------------------------------------------------------------------------
class Agent:
    def __init__(
        self,
        config: Config,
        provider: Provider,
        tools: list[Tool] | None = None,
        *,
        callbacks: AgentCallbacks | None = None,
        session: Session | None = None,
        depth: int = 0,
        permission_lock: asyncio.Lock | None = None,
    ) -> None:
        self.config = config  # 保存配置对象：模型、路径、权限规则都从这里读
        self.provider = provider  # 保存供应商对象：真正发网络请求的是它
        self.callbacks = callbacks or AgentCallbacks()  # 保存回调；没传就用空实现（无界面模式）
        self.depth = depth  # 记录代理层级：0=主代理，>0=子代理（限制最多两层）
        self.session = session or Session.create(  # 没有现成会话就新建一个，消息会持久化到 JSONL
            config.session_dir, config.cwd, config.model, config.provider
        )
        self.messages: list[Message] = self.session.messages  # 消息历史直接引用会话里的列表，改它就等于写进会话
        self.todos: list[dict[str, Any]] = list(self.session.todos)  # 待办列表从会话恢复
        self.permissions = PermissionManager(config)  # 创建权限管理器：判断工具要不要弹窗确认
        self.hooks = HookRunner(config)  # 创建钩子引擎：在用户输入/工具前后跑外部脚本
        self.cancel = asyncio.Event()  # 创建取消信号：界面按 Esc 时置位，主循环据此打断
        # 权限弹窗锁：并发执行多个工具时用来把"询问用户"这一步串行化。
        # 子代理会共享父代理的这把锁，保证全局同一时刻只弹一个对话框。
        self._permission_lock = permission_lock or asyncio.Lock()  # 权限弹窗锁：并发工具同时要弹窗时排队，全局只弹一个
        self.tools: dict[str, Tool] = {}  # 工具注册表：工具名 → 工具实例
        self.set_tools(tools or create_tools())  # 注册工具；没传就用全部内置工具
        self.ctx = ToolContext(  # 创建工具上下文：工具 run() 时从这里拿 cwd、配置、取消信号等
            cwd=config.cwd,  # 工具执行时的工作目录
            config=config,  # 把配置传给工具
            cancel=self.cancel,  # 把取消信号传给供应商，按 Esc 时能立刻停
            session_id=self.session.meta.id,  # 关联当前会话
            state={"shells": ShellManager(config.home / "tmp")},  # 共享状态：持久 shell 会话，跨多次 Bash 调用保持 cd 等
            agent=self,  # 把 Agent 自己传给工具，工具需要时可回调（如派子代理）
        )
        self.system_prompt = build_system_prompt(config)  # ★构造系统提示词：环境信息、记忆、Skill 清单都在这里拼进去
        self.total_usage = self.session.total_usage  # 从会话恢复累计 token 用量
        self.total_cost = self.session.total_cost  # 从会话恢复累计费用
        self.last_usage = Usage()  # 上一轮用量，压缩时估算上下文占用会用到
        self.turn_index = 0  # 当前轮次计数器
        self.subagents = load_subagents(config.cwd)  # 加载项目里定义的子代理类型（.claude/agents 等）
        self.closed = False  # 关闭标志：避免重复释放资源

    # -- registry ----------------------------------------------------------
    def set_tools(self, tools: list[Tool]) -> None:  # 用新列表整体替换工具注册表
        self.tools = {tool.name: tool for tool in tools}  # 字典推导式：按工具名建立索引，查找 O(1)

    def add_tools(self, tools: list[Tool]) -> None:  # ★追加工具：MCP 工具连上后就是走这里加进注册表的
        for tool in tools:
            self.tools[tool.name] = tool  # 按名字写入注册表，同名会覆盖

    def tool_specs(self) -> list[dict[str, Any]]:  # ★把工具转成大模型能看懂的 JSON Schema（name/description/input_schema）
        tools = filter_tools(  # 先按配置里的黑名单过滤工具
            list(self.tools.values()),  # 取出注册表里所有工具实例
            allowed=None,
            disallowed=self.config.disallowed_tools,  # 被禁用的工具不发给模型
        )
        if self.config.allowed_tools:  # 如果配了白名单，只允许名单内的工具
            tools = [
                tool for tool in tools
                if any(fnmatch.fnmatch(tool.name, pat) for pat in self.config.allowed_tools)  # 用通配符匹配白名单，如 mcp__* 允许全部 MCP 工具
            ]
        return [tool.spec() for tool in tools if not tool.hidden]  # ★输出工具清单：隐藏工具不告诉模型（但仍可内部调用）

    # -- state -------------------------------------------------------------
    def set_todos(self, todos: list[dict[str, Any]]) -> None:  # 保存待办：内存 + 会话文件 + 通知界面
        self.todos = todos
        self.session.set_todos(todos)  # 持久化待办到会话，重启后可恢复
        self.callbacks.on_todos(todos)  # 通知界面刷新任务列表

    def set_permission_mode(self, mode: str) -> None:  # 切换权限模式（如 plan 模式），并刷新系统提示词
        self.permissions.set_mode(mode)  # 让权限引擎切换到新模式
        self.config.permission_mode = mode  # 同步写回配置
        self.refresh_system_prompt()  # plan 模式会改变提示词约束，必须重建
        self.callbacks.on_status("mode", mode)  # 告诉界面模式变了

    def refresh_system_prompt(self) -> None:  # ★重新拼系统提示词：环境、记忆、Skill 清单、plan 约束
        self.system_prompt = build_system_prompt(self.config)  # 调用 prompts.py 重新生成，结果缓存到 self

    def interrupt(self) -> None:  # 打断当前生成：设置取消信号
        self.cancel.set()  # 置位取消事件，正在 await 的请求/工具会看到它

    def reset_conversation(self) -> None:  # 清空对话（/clear 命令）
        """Clear the transcript (used by /clear)."""
        self.messages.clear()  # 清空内存里的消息历史
        self.session.reset("clear")  # 让会话文件也重置
        self.session.messages = self.messages  # 重新绑定会话的消息列表
        self.todos = []  # 待办一起清空
        self.last_usage = Usage()  # 上一轮用量，压缩时估算上下文占用会用到
        self.total_usage = Usage()  # 重置累计用量
        self.total_cost = 0.0  # 重置累计费用
        self.turn_index = 0  # 当前轮次计数器
        self.callbacks.on_todos([])  # 通知界面清空任务面板

    async def set_model(self, model: str, provider: str | None = None,  # 运行时换模型/供应商，但保留当前对话历史
                        api_key: str | None = None,
                        base_url: str | None = None) -> None:
        """Switch models/providers without losing the conversation."""
        from .providers import create_provider  # 按新配置创建对应的供应商实例

        if provider:  # 如果指定了新供应商
            self.config.provider = provider  # 更新配置里的供应商名
        if api_key is not None:  # 如果提供了新的 API Key
            self.config.api_key = api_key  # 更新 Key
        if base_url:  # 如果提供了新的接口地址
            self.config.base_url = base_url  # 更新地址
        self.config.model = model  # 更新模型名
        old_provider = self.provider  # 暂存旧供应商，稍后关闭它
        self.provider = create_provider(self.config)  # 用新配置造供应商
        try:  # 包住网络请求：可能被用户中断或模型报错
            await old_provider.aclose()  # 关闭旧供应商的 HTTP 连接
        except Exception:  # 快照失败也不能让工具执行失败，静默吞掉
            pass  # 什么都不做，继续往下
        self.session.set_model(self.config.model, self.config.provider)  # 把换模型这件事记进会话元信息
        self.refresh_system_prompt()  # plan 模式会改变提示词约束，必须重建
        self.callbacks.on_status("model", model)  # 告诉界面当前模型变了

    def stats(self) -> dict[str, Any]:  # 返回统计信息，供 UI 状态栏显示
        return {  # 提前返回，不往下走
            "model": self.config.model,  # 当前模型名
            "turns": self.turn_index,  # 已经跑了多少轮
            "input_tokens": self.total_usage.prompt_tokens,  # 累计输入 token
            "output_tokens": self.total_usage.output_tokens,  # 累计输出 token
            "usage": self.total_usage,  # 完整用量对象
            "cost": self.total_cost,  # 累计费用（美元）
            "session_id": self.session.meta.id,  # 会话 ID
            "todos": self.todos,  # 当前待办列表
        }

    # -- main loop ---------------------------------------------------------
    async def run(self, prompt: str | list[Block] | None = None, *, max_turns: int | None = None,
                  auto_compact: bool = True) -> str:
        """★ 整个项目最核心的方法：AI 助手的"思考-行动"主循环。

        下面是逐行阅读指南（配合 docs/代码导读.md 第五节的流程图看）：

        1. 如果传了 prompt（用户刚说的话），先把它存进会话，并跑 UserPromptSubmit
           钩子；钩子可以往消息里塞额外上下文，甚至直接拦下这句话。
        2. 进入 for 循环，每一轮就是"向大模型请求一次"：
           - maybe_compact()：历史太长时先压缩，避免超出模型的上下文长度；
           - _stream_assistant()：向大模型发请求，边收边把文字/工具调用拼起来；
           - 把模型这一轮的输出作为"助手消息"追加进历史；
           - 如果输出里没有工具调用，说明模型已经答完，循环结束；
           - 如果有工具调用：逐个执行（含权限检查），把结果作为"用户消息"
             回填，然后进入下一轮，让模型看到结果继续干活。
        3. 循环结束的三个出口：模型不再要工具 / 达到 max_turns / 用户打断。
        最后跑 Stop 钩子并返回最后一段文字。

        参数说明：
          prompt: 用户这句话。可以是纯文本 str，也可以是内容块列表 list[Block]
                  （图片/文件附件）；None 表示继续已有历史（比如 --continue）  # 跳到下一个工具
          max_turns: 最多循环多少轮，防止无限调用
          auto_compact: 是否自动压缩过长的历史
        """
        self.cancel.clear()  # 清掉上一次遗留的取消信号，从头开始
        # 在日志里标记【一次完整交互】开始：这一次 run 可能包含多轮 HTTP 请求
        # （比如先调 Skill、再调 MCP、最后回答），全部归属这一对开始/结束标记之间。
        _log_prompt = prompt if isinstance(prompt, str) else " ".join(
            b.text for b in (prompt or []) if isinstance(b, TextBlock)
        )
        self.provider.start_interaction(_log_prompt)
        max_turns = max_turns or self.config.max_turns  # 没指定轮数上限就用配置默认值
        if prompt is not None:  # 如果用户说了新话（不是继续历史）
            # 统一展开 @mentions：文本附件仍是 <file> 包装，图片附件变成 ImageBlock。
            # 无论入参是 str 还是 list[Block]，这里都归一成 list[Block]。
            blocks = self.expand_mentions(prompt)  # ★先展开用户话里的 @文件 引用，统一变成内容块列表

            # 仍照常发送（由模型端决定如何响应），只是不让用户困惑"图怎么没反应"。
            if any(isinstance(b, ImageBlock) for b in blocks):  # 如果消息里带了图片
                if not getattr(self.provider, "supports_images", False):  # 而当前供应商声明不支持图片，先提醒用户
                    self.callbacks.on_notice(  # 发一条界面通知（这里是图片警告）
                        "当前模型供应商不支持图片输入，图片可能不会被理解。",  # 警告文案：图照常发，只是可能不被理解
                        "warning",  # 通知级别：警告
                    )
            self._append_message(user_message(blocks))  # ★把用户这句话写进消息历史，模型下一轮会看到
            # hooks 的 prompt 字段要字符串：从块里抽出纯文本，避免把对象塞进 JSON。
            hook_prompt = "\n".join(  # 从内容块里抽出纯文本，给 hook 用（hook 只吃字符串）
                b.text for b in blocks if isinstance(b, TextBlock)  # 只取文字块，图片等附件不进 hook 的 prompt 字段
            )
            outcome = await self.hooks.run("UserPromptSubmit", {  # ★执行 UserPromptSubmit 钩子：外部脚本可注入上下文或直接拦下这句话
                "event": "UserPromptSubmit",  # 钩子事件名
                "prompt": hook_prompt,  # 用户输入的纯文本
                "cwd": str(self.config.cwd),  # 当前工作目录，传给钩子脚本
                "session_id": self.session.meta.id,  # 会话 ID
            })
            if outcome.context:  # 如果钩子注入了额外上下文
                self._append_message(user_message(
                    f"<hook-context>\n{outcome.context}\n</hook-context>"  # 用专门的 XML 标签包起来，和用户输入区分
                ))
            if outcome.blocked:  # 如果钩子决定拦截这句话
                self.callbacks.on_notice(  # 发一条界面通知（这里是图片警告）
                    f"Prompt blocked by hook: {outcome.reason}", "error"  # 告诉用户被拦了及原因
                )
                self.provider.finish_interaction()  # 本次交互结束（被拦截，没有模型调用）
                return ""  # 被拦截，直接结束，不发请求

        # ---- 主循环：一次迭代 = 一次模型请求（可能伴随多个工具调用） ----
        # range(max_turns) 会依次给出 0,1,2...max_turns-1，即最多转这么多圈
        final_text = ""  # 累计最后一段有文字的回答，循环结束返回它
        interrupted = False  # 记录是否被用户打断，最后要告诉 Stop 钩子
        stop_after = False  # 工具跑完后是否立刻收尾（被打断时置 True）
        for turn in range(max_turns):  # ★主循环：一轮 = 一次模型请求（可能带多个工具调用）
            # cancel 是一个 asyncio.Event：界面上按 Esc 时会被 set()，这里检测它
            if self.cancel.is_set():  # 检测用户是否按了 Esc / 点了停止
                interrupted = True  # 标记本次是被打断的
                break  # 跳出主循环
            self.turn_index = turn + 1  # 记录当前是第几轮（从 1 开始）
            if auto_compact:  # 开启了自动压缩就先检查历史长度
                # 历史消息太长就压缩：把旧对话总结成一段，防止超出模型上下文窗口
                await self.maybe_compact()  # 历史太长就先压缩，避免超出模型上下文窗口
            if self.cancel.is_set():  # 检测用户是否按了 Esc / 点了停止
                interrupted = True  # 标记本次是被打断的
                break  # 跳出主循环
            self.callbacks.on_status("thinking")  # 通知界面显示「思考中」
            # _stream_assistant() 做好真正的网络请求：把历史消息发给大模型，
            # 流式接收并把零散数据拼成完整内容块；返回 (内容, 用量, 停止原因, 是否被中断)
            content, usage, stop_reason, was_interrupted = await self._stream_assistant()  # ★核心：发请求给大模型，流式收完，拿到本轮内容/用量/停止原因
            if usage.total_tokens:  # 如果模型返回了 token 统计
                # 按模型的价目表把这轮消耗换成美元，累计到总额并写进会话
                cost = cost_for_usage(self.config.model, usage)  # 按当前模型的价目表换算成美元
                self.total_usage = self.total_usage.add(usage)  # 累加到总用量
                self.total_cost += cost  # 累加到总费用
                self.last_usage = usage  # 记为上一轮用量（压缩判断要用）
                self.session.add_usage(usage, cost)  # 把用量写进会话文件
                self.callbacks.on_usage(usage, cost, self.total_usage, self.total_cost)  # 通知界面刷新 token/费用显示
            else:  # 模型没返回 token 统计，本地估算输入用量
                self.last_usage = Usage(  # 模型没给统计就本地估算一个输入用量
                    input_tokens=_estimate_tokens(self.messages),  # 用字符数粗估输入 token
                    output_tokens=0,  # 输出未知，记 0
                )
            if content:  # 模型这轮确实产出了内容
                self._append_message(assistant_message(content))  # 把助手回复写进历史，下一轮发给模型时带上
            self.callbacks.on_turn_end(usage, stop_reason, was_interrupted)  # 通知界面：这一轮结束了
            text = "\n".join(  # 从内容块里抽出纯文字，拼成一段
                b.text for b in content if isinstance(b, TextBlock) and b.text.strip()  # 只取非空的文字块
            )
            if text:  # 如果有文字
                final_text = text  # 记为当前最终回答（可能后面还有工具调用会更新）
            if was_interrupted:  # 如果模型输出被中断
                interrupted = True  # 标记本次是被打断的
                self.callbacks.on_status("idle")  # 通知界面回到空闲状态
                break  # 跳出主循环
            # 从模型这轮输出里挑出"工具调用"块；列表推导式是 Python 常用写法：
            # 遍历 content，只保留类型是 ToolUseBlock 的项
            tool_uses = [b for b in content if isinstance(b, ToolUseBlock)]  # ★从本轮输出里挑出所有「工具调用」块
            if not tool_uses:  # 没有工具调用 —— 模型已经给出最终回答
                # 模型没有请求工具，说明它已经给出最终回答。
                self.callbacks.on_status("idle")  # 通知界面回到空闲状态
                break  # 跳出主循环
            # 模型一轮里可能同时要求多个工具：只读类工具并发跑，有副作用的按序串行。
            # 具体规则见 _execute_tool_batch。
            results = await self._execute_tool_batch(tool_uses)  # ★执行这批工具（只读并发、有副作用串行）
            if self.cancel.is_set():  # 检测用户是否按了 Esc / 点了停止
                stop_after = True  # 标记工具跑完后就结束
            # 工具结果必须作为 user 消息回填，模型下一轮才能看到。
            self._append_message(tool_result_message(results))  # ★把工具结果作为 user 消息回填，模型下一轮才能看到
            if stop_after:  # 工具跑完后需要立刻收尾
                interrupted = True  # 标记本次是被打断的
                self.callbacks.on_status("idle")  # 通知界面回到空闲状态
                break  # 跳出主循环
        else:  # for 循环正常跑完（没 break）—— 说明达到了轮数上限
            self.callbacks.on_notice(  # 发一条界面通知（这里是图片警告）
                f"Reached the maximum of {max_turns} turns. Send another message to continue.",  # 提醒用户已达上限，再发一条消息可继续
                "warning",  # 通知级别：警告
            )

        self.callbacks.on_status("idle")  # 通知界面回到空闲状态
        await self.hooks.run("Stop", {  # ★执行 Stop 钩子：一轮对话真正结束时通知外部脚本
            "event": "Stop", "cwd": str(self.config.cwd),  # 钩子事件名和工作目录
            "session_id": self.session.meta.id, "interrupted": interrupted,  # 会话 ID 和是否被中断
        })
        self.provider.finish_interaction()  # 本次交互结束（标记日志，含本次 HTTP 次数）
        return final_text  # 返回最后一段文字答复

    # -- streaming ---------------------------------------------------------
    async def _stream_assistant(
        self,
    ) -> tuple[list[Any], Usage, str, bool]:
        text_parts: list[str] = []  # 暂存流式收到的文字片段
        thinking_parts: list[str] = []  # 暂存流式收到的思考片段
        ready_tools: list[ToolUseBlock] = []  # 暂存模型请求的工具调用
        usage = Usage()  # 用量累加器，TurnDone 事件带来真实值
        stop_reason = "end_turn"  # 默认停止原因：正常结束
        interrupted = False  # 记录是否被用户打断，最后要告诉 Stop 钩子
        content: list[Any] = []  # 本轮完整内容块，TurnDone 时填充

        self.callbacks.on_turn_start(self.turn_index - 1)  # 通知界面新一轮开始
        try:  # 包住网络请求：可能被用户中断或模型报错
            async for event in self.provider.stream(  # ★真正发起流式请求：把系统提示词、历史消息、工具清单一起发给模型
                system=self.system_prompt,  # ★系统提示词（含 Skill 清单、记忆、环境）
                messages=self._api_messages(),  # ★历史消息（过长会先裁剪旧工具结果）
                tools=self.tool_specs(),  # ★工具清单：JSON Schema，模型据此决定要不要调工具
                max_tokens=self.config.max_tokens,  # 本次最多生成多少 token
                temperature=self.config.temperature,  # 采样温度：越高越随机
                thinking=self.config.thinking,  # 是否开启扩展思考
                cancel=self.cancel,  # 把取消信号传给供应商，按 Esc 时能立刻停
            ):
                if isinstance(event, TextDelta):  # 收到一段流式文字
                    text_parts.append(event.text)  # 暂存这段文字
                    self.callbacks.on_text(event.text)  # ★立刻推给界面显示 —— 这就是「流式输出」的原理
                elif isinstance(event, ThinkingDelta):  # 收到一段流式思考
                    thinking_parts.append(event.text)  # 暂存思考内容
                    self.callbacks.on_thinking(event.text)  # 把思考推给界面（通常折叠显示）
                elif isinstance(event, ToolUseReady):  # 模型请求调用一个工具
                    ready_tools.append(event.block)  # 暂存这个工具调用块
                    self.callbacks.on_tool_start(event.block)  # 通知界面显示「正在调用 XX 工具」
                elif isinstance(event, TurnDone):  # 本轮输出完整结束
                    content = event.content  # 拿到完整的本轮内容块
                    usage = event.usage  # 拿到真实 token 用量
                    stop_reason = event.stop_reason  # 拿到停止原因（end_turn / tool_use 等）
        except Interrupted:  # 用户中断了请求
            interrupted = True  # 标记本次是被打断的
        except ModelError as exc:  # 模型/网络报错
            self.callbacks.on_notice(f"Model error: {exc}", "error")  # 把错误显示给用户
            partial = self._partial_content(text_parts, thinking_parts)  # 把已经收到的部分内容攒起来，不白丢
            return partial, usage, "error", False  # 带着部分内容返回，停止原因标记为 error

        if interrupted:  # 如果被中断
            content = self._partial_content(text_parts, thinking_parts)  # 用已收到的碎片拼成不完整内容
        if not content and (text_parts or thinking_parts):  # 供应商没给完整内容但有碎片
            content = self._partial_content(text_parts, thinking_parts)  # 用已收到的碎片拼成不完整内容
        return content, usage, stop_reason, interrupted  # 返回 (内容, 用量, 停止原因, 是否中断) 四元组

    @staticmethod
    def _partial_content(text_parts: list[str], thinking_parts: list[str]) -> list[Any]:  # 把中断前收到的碎片拼成内容块
        blocks: list[Any] = []  # 结果块列表
        if thinking_parts:  # 有思考碎片
            blocks.append(ThinkingBlock("".join(thinking_parts)))  # 拼成一个思考块
        if text_parts:  # 有文字碎片
            blocks.append(TextBlock("".join(text_parts)))  # 拼成一个文字块
        return blocks  # 返回拼好的内容块列表

    # -- tool execution ----------------------------------------------------
    def _snapshot_before_change(self, tool: Tool, data: dict[str, Any]) -> None:  # 改文件前存检查点：AI 改坏了能用 /revert 退回
        """工具改文件之前，把原内容存成检查点。

        只有会改文件的工具（Write / Edit / MultiEdit）声明了 touched_paths，
        其它工具这里直接跳过。

        整个过程包在 try 里：快照存不成功（比如磁盘满、目录没权限），
        也不能让工具执行失败——用户顶多是没有回退能力，不该因此中断干活。
        """
        try:  # 包住网络请求：可能被用户中断或模型报错
            if not self.config.checkpoints_enabled:  # 配置关掉了检查点就不存
                return  # 提前返回，不往下走
            paths = tool.touched_paths(data, self.ctx)  # 问工具：这次调用会改哪些文件
            if not paths:  # 没声明改动路径（只读工具）就不用存
                return  # 提前返回，不往下走
            store = CheckpointStore(self.config.project_dir)  # 创建检查点存储
            store.save(  # 保存快照
                session_id=self.session.meta.id,  # 关联当前会话
                tool=tool.name,  # 记录是哪个工具改的
                paths=paths,  # 记录涉及的文件路径
            )
        except Exception:  # 快照失败也不能让工具执行失败，静默吞掉
            pass  # 什么都不做，继续往下

    async def _execute_tool_batch(self, tool_uses: list[ToolUseBlock]) -> list[ToolResultBlock]:  # ★执行一轮里的多个工具：只读并发、有副作用串行、结果按原顺序回填
        """执行同一轮里的多个工具调用，并发能并发的地方并发。

        为什么需要它：模型经常一轮里同时请求几个互不相关的操作
        （一次读 5 个文件、同时派 3 个子代理探索不同目录）。
        早期版本是一个一个 await 过去的，总耗时等于每个工具耗时之和；
        现在只读工具并发执行，总耗时接近其中最慢的那一个。

        三条规则：
          1. 工具自己声明了 parallel_safe = True 才可能并发（见 tools/base.py）。  # 工具声明了可安全并发
             典型的就是 Read / LS / Glob / Grep / BashOutput / Task：
             它们不修改共享状态，也不依赖别的工具的结果。
          2. 有副作用的工具（Write / Edit / Bash 等）仍然按模型请求的顺序
             一个一个执行，避免两个写操作抢同一个文件。
          3. 返回给模型的 tool_result 顺序必须和模型请求的顺序一致
             （Anthropic 协议要求 tool_use 与 tool_result 一一对应），
             所以这里用「攒一批 → 并发跑完 → 按原顺序写回」的方式，
             遇到不能并发的工具就先 flush 掉攒着的那批，保证顺序不乱。
        """
        results: list[ToolResultBlock] = []  # 按请求顺序存放结果
        batch: list[ToolUseBlock] = []  # 正在攒着准备并发执行的一批工具

        async def flush() -> None:  # 把攒着的一批并发跑完，结果按原顺序追加
            """并发跑完当前攒着的这批工具，结果按原顺序追加到 results。"""
            if not batch:  # 没有攒着的工具直接返回
                return  # 提前返回，不往下走
            # gather 保证返回值顺序和传入顺序一致，所以结果天然不会错位
            outputs = await asyncio.gather(  # ★并发执行这批工具；gather 保证返回顺序 = 传入顺序
                *(self._execute_tool(block) for block in batch),  # 把每个工具调用变成协程一次性交给 gather
                return_exceptions=True,  # 某个工具抛异常也不影响其它工具
            )
            for block, output in zip(batch, outputs):  # 按原顺序一一对应地处理输出
                if isinstance(output, ToolResult):  # 正常结果
                    results.append(ToolResultBlock(block.id, output.content,  # 封装成工具结果块，id 必须和请求对应
                                                   is_error=output.is_error))  # 标记是否执行失败
                else:  # 工具抛了意外异常，兜底处理
                    # _execute_tool 内部已经把异常转成 ToolResult 了，
                    # 走到这里说明是意外异常（比如 CancelledError），兜个底别让整轮崩掉
                    detail = f"{type(output).__name__}: {output}"  # 意外异常兜底：转成错误文本
                    results.append(ToolResultBlock(block.id, detail, is_error=True))  # 把异常当作失败结果回填
            batch.clear()  # 清空这一批，准备下一批

        for block in tool_uses:  # 按模型请求的顺序遍历工具调用
            if self.cancel.is_set():  # 检测用户是否按了 Esc / 点了停止
                # 用户已经打断：先把之前攒下的那批跑完（它们会立刻返回"已打断"），
                # 再把没轮到的调用标记成"未执行"，这样结果顺序依然和请求顺序一致
                await flush()  # 先把之前攒的批次跑完，保证顺序
                results.append(ToolResultBlock(  # 把未执行的工具标记为失败
                    block.id, "Not executed: the user interrupted the response.",  # 说明因为用户打断没执行
                    is_error=True,  # 标记为错误
                ))
                continue  # 跳到下一个工具
            tool = self.tools.get(block.name)  # 按名字从注册表取工具实例
            if tool is not None and getattr(tool, "parallel_safe", False):  # 工具声明了可安全并发
                # 先攒着，等遇到不能并发的工具或本轮结束时一次性并发跑
                batch.append(block)  # 先攒着，不立刻执行
                continue  # 跳到下一个工具
            # 遇到有副作用的工具：先把攒着的并发跑完，保证顺序不乱，再执行自己
            await flush()  # 先把之前攒的批次跑完，保证顺序
            result = await self._execute_tool(block)  # 有副作用的工具：立刻串行执行
            results.append(ToolResultBlock(block.id, result.content,  # 把未执行的工具标记为失败
                                           is_error=result.is_error))
        await flush()  # 先把之前攒的批次跑完，保证顺序
        return results  # 返回全部结果（顺序与请求一致）

    async def _execute_tool(self, block: ToolUseBlock) -> ToolResult:  # ★执行单个工具：校验 → PreToolUse → 权限 → run → PostToolUse
        tool = self.tools.get(block.name)  # 按名字从注册表取工具实例
        started = time.time()  # 记开始时间，最后算耗时
        if tool is None:  # 模型请求了一个不存在的工具
            result = ToolResult(  # 造一个错误结果
                f"No such tool available: {block.name}. "  # 告诉模型没有这个工具
                f"Available tools: {', '.join(sorted(self.tools))}",  # 顺便列出可用工具，方便模型改口
                is_error=True,  # 标记为错误
            )
            self.callbacks.on_tool_result(block, result, time.time() - started)  # 通知界面工具结束（失败）
            return result  # 把工具结果返回给调用方
        if not isinstance(block.input, dict):  # 模型给的参数不是对象，格式不对
            result = ToolResult("Invalid tool input: expected an object.", is_error=True)  # 返回参数格式错误
            self.callbacks.on_tool_result(block, result, time.time() - started)  # 通知界面工具结束（失败）
            return result  # 把工具结果返回给调用方

        # 顺序很重要：先校验参数，再跑 PreToolUse hook，最后才询问权限。
        # 参数都不合法的调用不应该打扰用户去点“允许”。
        validation_error = tool.validate(block.input)  # 让工具自己校验参数
        if validation_error:  # 参数不合法
            result = ToolResult(f"Invalid input for {tool.name}: {validation_error}",  # 把校验错误告诉模型
                                is_error=True)
            self.callbacks.on_tool_result(block, result, time.time() - started)  # 通知界面工具结束（失败）
            return result  # 把工具结果返回给调用方

        # 用户已经打断了就别再弹权限窗了。
        # 并发执行时这一点更重要：一批工具里只要有一个先被打断，
        # 其余的都不该再把对话框怼到用户脸上。
        if self.cancel.is_set():  # 检测用户是否按了 Esc / 点了停止
            result = ToolResult("Interrupted by the user.", is_error=True)  # 用户已打断，不再弹窗
            self.callbacks.on_tool_result(block, result, time.time() - started)  # 通知界面工具结束（失败）
            return result  # 把工具结果返回给调用方

        payload = {  # 准备 PreToolUse 钩子的参数
            "event": "PreToolUse",  # 钩子事件名
            "tool_name": tool.name,  # 工具名
            "tool_input": block.input,  # 工具参数
            "cwd": str(self.config.cwd),  # 当前工作目录，传给钩子脚本
            "session_id": self.session.meta.id,  # 会话 ID
        }
        try:  # 包住网络请求：可能被用户中断或模型报错
            hook = await self.hooks.run("PreToolUse", payload, tool.name)  # 跑 PreToolUse 钩子：可拦截或修改调用
        except Exception:  # 快照失败也不能让工具执行失败，静默吞掉
            hook = None  # 钩子异常就当它没发生
        if hook and hook.blocked:  # 钩子决定拦截
            result = ToolResult(f"Blocked by PreToolUse hook: {hook.reason}", is_error=True)  # 把拦截原因告诉模型
            self.callbacks.on_tool_result(block, result, time.time() - started)  # 通知界面工具结束（失败）
            return result  # 把工具结果返回给调用方

        try:  # 包住网络请求：可能被用户中断或模型报错
            # 权限弹窗一次只能弹一个（UI 用的是 push_screen_wait，重入会乱）。
            # 并发执行多个工具时，用这把锁把"弹窗"这一步串行化：
            # 工具本身照样并发跑，只有询问用户的那一瞬间是排队的。
            # 父子 Agent 共用同一把锁，所以子代理和主代理也不会同时弹窗。
            async with self._permission_lock:  # ★拿锁：保证同一时刻全局只弹一个权限窗
                decision = await self.request_permission(tool, block.input)  # ★问用户/规则引擎：这个工具能不能执行
        except Interrupted:  # 用户中断了请求
            self.cancel.set()  # 置位取消事件，正在 await 的请求/工具会看到它
            result = ToolResult("Interrupted while waiting for permission.", is_error=True)  # 返回被中断的结果
            self.callbacks.on_tool_result(block, result, time.time() - started)  # 通知界面工具结束（失败）
            return result  # 把工具结果返回给调用方
        if not decision.allowed:  # 用户/规则拒绝了
            reason = decision.reason or "the user denied this action"  # 取拒绝原因，没有就用默认文案
            result = ToolResult(  # 造一个错误结果
                f"Permission denied: {reason}. Do not retry the exact same action; "  # 明确告诉模型别重试同样的操作
                "explain what you need or try a different approach.",  # 建议模型换个思路
                is_error=True,  # 标记为错误
            )
            self.callbacks.on_tool_result(block, result, time.time() - started)  # 通知界面工具结束（失败）
            return result  # 把工具结果返回给调用方

        self.callbacks.on_status("tool", tool.name)  # 通知界面：正在执行某个工具
        try:  # 包住网络请求：可能被用户中断或模型报错
            if self.cancel.is_set():  # 检测用户是否按了 Esc / 点了停止
                raise Interrupted()  # 主动抛中断异常，走下面的 except
            # 改文件之前先留个检查点，AI 改坏了还能用 /revert 退回去。
            # 快照失败不影响工具执行（快照只是保险，不是必需品）。
            self._snapshot_before_change(tool, block.input)  # 改文件前先留检查点
            result = await tool.run(block.input, self.ctx)  # ★真正执行工具！结果由工具自己产生
        except Interrupted:  # 用户中断了请求
            self.cancel.set()  # 置位取消事件，正在 await 的请求/工具会看到它
            result = ToolResult("Interrupted by the user.", is_error=True)  # 用户已打断，不再弹窗
        except Exception as exc:  # 工具抛了其它异常
            detail = traceback.format_exc() if self.config.debug else ""  # debug 模式附带完整堆栈
            result = ToolResult(  # 造一个错误结果
                f"{type(exc).__name__}: {exc}\n{detail}".strip(), is_error=True  # 把异常转成错误文本回填给模型
            )
        duration = time.time() - started  # 算出工具耗时
        self.callbacks.on_tool_result(block, result, duration)  # 通知界面工具执行完成，附上耗时
        try:  # 包住网络请求：可能被用户中断或模型报错
            await self.hooks.run("PostToolUse", {  # 跑 PostToolUse 钩子：工具执行完后通知外部
                "event": "PostToolUse",
                "tool_name": tool.name,  # 工具名
                "tool_input": block.input,  # 工具参数
                "tool_response": result.text[:5000],  # 工具结果截断到 5000 字传给钩子
                "cwd": str(self.config.cwd),  # 当前工作目录，传给钩子脚本
                "session_id": self.session.meta.id,  # 会话 ID
            }, tool.name)
        except Exception:  # 快照失败也不能让工具执行失败，静默吞掉
            pass  # 什么都不做，继续往下
        return result  # 把工具结果返回给调用方

    # -- permissions -------------------------------------------------------
    async def request_permission(self, tool: Tool, data: dict[str, Any],  # 权限判断：优先查规则，必要时弹窗问用户
                                 *, force_ask: bool = False,
                                 kind: str = "tool") -> PermissionDecision:  # 请求类型：tool=普通工具，plan=计划批准
        verdict, rule = self.permissions.evaluate(tool, data)  # 让权限引擎给出判定：allow / deny / ask / plan-deny
        if verdict == "allow" and not force_ask:  # 规则允许且不是强制询问，直接放行
            return PermissionDecision(True)  # 返回允许
        if verdict == "deny":  # 规则明确拒绝
            return PermissionDecision(  # 提前返回，不往下走
                False, reason=f"blocked by permission rule `{rule}`"  # 说明被哪条规则挡了
            )
        if verdict == "plan-deny":  # plan 模式下禁止改动
            return PermissionDecision(  # 提前返回，不往下走
                False,
                reason=(
                    "plan mode is active -- file edits and destructive commands are "  # 告知处于 plan 模式
                    "disabled. Present a plan and call ExitPlanMode first"  # 提示先出计划再调 ExitPlanMode
                ),
            )
        suggestion = suggest_rule(tool.name, data, self.config.cwd)  # 给弹窗生成一个可记住的规则建议
        warning = ""  # 危险警告默认空
        if tool.name == "Bash":  # Bash 工具额外检查危险性
            from .tools.shell_tools import is_dangerous  # 导入危险命令检测

            if is_dangerous(str(data.get("command") or "")):  # 如果命令看起来有破坏性
                warning = "This command looks destructive. Review it carefully."  # 弹窗上显示警告
        request = PermissionRequest(  # 组装权限请求对象
            tool=tool,  # 是哪个工具
            data=data,  # 调用参数
            summary=tool.summary(data),  # 工具给出的简短说明
            suggestion=suggestion,  # 可记住的规则
            preview=tool.get_diff(data, self.ctx) if kind == "tool" else None,  # 普通工具显示改动预览，plan 批准不显示
            kind=kind,  # 请求类型
            warning=warning,  # 危险警告
        )
        decision = await self.callbacks.request_permission(request)  # ★弹窗问用户，等用户点允许/拒绝
        if decision.allowed and decision.remember and decision.rule:  # 用户选了「允许并记住」
            self.permissions.session_allow.add(decision.rule)  # 本次会话内记住这条规则
            if getattr(decision, "persist", False):  # 如果用户还想永久保存
                persist_allow_rule(self.config.cwd, decision.rule)  # 写进项目配置文件
                self.config.permissions.setdefault("allow", []).append(decision.rule)  # 同时更新内存里的配置
        return decision  # 返回最终决定

    async def request_plan_approval(self, plan: str) -> bool:  # 请求用户批准计划（ExitPlanMode）
        tool = self.tools.get("ExitPlanMode") or ExitPlanModeTool()  # 取现成的退出计划工具，没有就造一个
        decision = await self.callbacks.request_permission(PermissionRequest(  # 弹一个特殊弹窗让用户批准计划
            tool=tool,  # 是哪个工具
            data={"plan": plan},  # 把计划文本放进请求数据
            summary="Approve this plan?",  # 弹窗标题
            suggestion="",  # 计划批准不需要记住规则
            kind="plan",  # 标记为 plan 类型
        ))
        return decision.allowed  # 返回是否批准

    async def ask_user(self, question: str, header: str, options: list[str],  # 异步回调：向用户提问；默认无界面返回 None
                       descriptions: list[str], multi_select: bool) -> str | None:
        return await self.callbacks.ask_user(  # 委托回调层向用户提问
            question, header, options, descriptions, multi_select
        )

    # -- compaction --------------------------------------------------------
    async def maybe_compact(self, force: bool = False, instructions: str = "") -> bool:  # ★历史太长时让模型总结旧对话，压缩上下文窗口占用
        if not self.messages:  # 没有历史可压缩
            return False  # 返回压缩是否成功
        window = self.config.context_window  # 模型的上下文窗口大小
        used = self.last_usage.prompt_tokens or _estimate_tokens(self.messages)  # 已用 token：优先用真实统计，没有就估算
        if not force and not self.config.auto_compact:  # 没强制且配置关了自动压缩
            return False  # 返回压缩是否成功
        if not force and used < window * self.config.compact_threshold:  # 还没到压缩阈值
            return False  # 返回压缩是否成功
        if len(self.messages) < 4 and not force:  # 消息太少不值得压缩
            return False  # 返回压缩是否成功
        # 压缩 = 让另一个模型请求把旧对话总结成摘要，然后用摘要替换旧消息。
        # 摘要里保留用户目标、已改文件、关键决策和待办，避免后续失去上下文。
        self.callbacks.on_notice("Compacting conversation to fit the context window...", "info")  # 通知用户正在压缩
        transcript = _render_transcript(self.messages)  # 把历史渲染成文本
        prompt = (  # 组装压缩请求：历史 + 额外指令 + 要求写摘要
            f"{transcript}\n\n---\n\n"  # 先放历史记录
            + (instructions.strip() + "\n\n" if instructions.strip() else "")  # 有额外要求就加上
            + "Write the summary now."  # 明确要求模型输出摘要
        )
        try:  # 包住网络请求：可能被用户中断或模型报错
            summary = await self.provider.complete(  # 再发一次模型请求，让它总结
                system=compaction_prompt(self.config.cwd),  # 用专门的压缩提示词
                messages=[user_message(prompt)],  # 把历史当用户输入
                max_tokens=4096,  # 摘要最多 4096 token
                temperature=0.2,  # 低温让摘要更稳定
            )
        except Exception as exc:  # 工具抛了其它异常
            self.callbacks.on_notice(f"Compaction failed: {exc}", "error")  # 压缩失败告诉用户
            return False  # 返回压缩是否成功
        if not summary.strip():  # 模型返回了空摘要
            self.callbacks.on_notice("Compaction produced an empty summary; skipped.", "warning")  # 提醒用户跳过压缩
            return False  # 返回压缩是否成功
        marker = (  # 组装「会话已压缩」的提示文本
            "This session is being continued from a previous conversation that ran out "  # 说明这是接着之前的对话
            "of context. The summary below covers the earlier portion.\n\n"  # 下面是早期内容的摘要
            f"<summary>\n{summary}\n</summary>\n\n"  # 把摘要放进 XML 标签
            "Continue the work from where it left off. Do not repeat completed steps."  # 要求模型接着干，别重复
        )
        new_messages = [user_message(marker)]  # 用这条提示作为新的第一条消息
        self.messages = new_messages  # 用摘要替换掉全部旧历史
        self.session.messages = new_messages  # 同步到会话对象
        self.session.replace_messages(new_messages, summary)  # 会话文件里也替换，并保存摘要
        self.last_usage = Usage()  # 上一轮用量，压缩时估算上下文占用会用到
        self.callbacks.on_compaction(summary, not force)  # 通知界面压缩完成
        return True  # 压缩成功

    # -- prompt helpers ----------------------------------------------------
    def expand_mentions(self, prompt: str | list[Block]) -> list[Block]:  # ★展开用户话里的 @文件：文本塞进 <file> 标签，图片转 ImageBlock
        """把 @文件 引用展开成内容块（附件智能识别的单一事实来源）。

        规则（与 UI 的 @补全共用同一套路径解析）：
          * @图片.png / .jpg / ... -> ImageBlock（真正作为图片发给模型）
          * @代码.py 等文本       -> 沿用 <file> 包装塞进 TextBlock
          * 其他二进制文件        -> 一句说明性文本，避免把乱码塞进 prompt
          * 已经是块（UI 传入的附件）-> 原样保留，不重复展开

        返回 list[Block]：文本块在前，附件块在后。旧版返回 str，现在统一成块，
        由 run() 交给 user_message()（它本就支持 list[Block]）。
        """
        import re  # 导入正则：识别 @xxx 形式的引用

        # 1) 先把入参归一成块列表：str 转成一个 TextBlock；已有块原样保留。
        if isinstance(prompt, str):  # 入参是纯文本
            blocks: list[Block] = [TextBlock(prompt)]  # 转成单个文字块
            text_indices = [0]  # 记住哪些块需要展开 @引用
        else:  # 用户输入已经是块列表
            blocks = list(prompt)  # 入参已经是块列表，原样复制
            # 只展开 TextBlock 里的 @mention；ImageBlock 等附件保持不动。
            text_indices = [i for i, b in enumerate(blocks) if isinstance(b, TextBlock)]  # 只在文字块里找 @引用

        pattern = re.compile(r"(?<![\w@])@([^\s@]+)")  # 正则：匹配前面不是字母/数字/@ 的 @路径
        file_refs: list[tuple[str, str]] = []  # 文本文件：(token, 文本内容) 的收集列表
        seen: set[str] = set()  # 去重：同一文件只处理一次
        new_blocks: list[Block] = []  # 展开后的最终结果

        # 引用计数：文本 + 图片合计不超过 5 个（沿用旧上限，防止请求体膨胀）。
        use_attachments = self._attachments()  # 图片附件的累加器

        def replace(match: re.Match[str]) -> str:  # 每匹配到一个 @xxx 就调它决定替换成什么
            token = match.group(1).rstrip(".,;:!?)\"'")  # 去掉路径末尾的标点
            if "://" in token:  # 带 :// 的是 URL，不当文件
                return match.group(0)  # 原样保留这个 @引用
            path = Path(token)  # 把引用转成路径对象
            if not path.is_absolute():  # 相对路径
                path = self.config.cwd / path  # 相对工作目录解析
            try:  # 包住网络请求：可能被用户中断或模型报错
                path = path.resolve()  # 解析成绝对路径（可能抛 OSError）
            except OSError:  # 路径解析失败
                return match.group(0)  # 原样保留这个 @引用
            if not path.is_file() or str(path) in seen:  # 不是文件或已处理过
                return match.group(0)  # 原样保留这个 @引用
            if len(file_refs) + len(use_attachments) >= 5:  # 附件总数已达上限 5 个
                return token  # 保留原文不再展开
            seen.add(str(path))  # 记下已处理，避免重复

            # 图片扩展名 -> 走附件模块转成 ImageBlock（含大小校验）。
            if is_image_path(path):  # 图片扩展名
                block = path_to_block(path)  # 转成 ImageBlock（含大小校验）
                if isinstance(block, ImageBlock):  # 确认转换成功
                    use_attachments.append(block)  # 收集图片，最后统一放到消息末尾
                    return token  # 保留原文不再展开

            # 非图片：尝试按文本读取；读不出来就给一句说明，不塞乱码。
            try:  # 包住网络请求：可能被用户中断或模型报错
                text, _, _ = read_text(path)  # 按文本读取文件内容
            except (OSError, UnicodeError):  # 读不出来（二进制或权限问题）
                file_refs.append((token, f"[二进制文件，已跳过内容：{path.name}]"))  # 给一句说明，不塞乱码进提示词
                return token  # 保留原文不再展开
            if len(text) > 60_000:  # 文件太大
                text = text[:60_000] + "\n... (truncated)"  # 截断到 6 万字
            file_refs.append((token, text))  # 记住这个文件的文本内容
            return token  # 保留原文不再展开

        # 2) 逐块展开：TextBlock 做 @替换，其他块原样带上。
        for index, block in enumerate(blocks):  # 逐块处理
            if index in text_indices:  # 是文字块，展开里面的 @引用
                expanded = pattern.sub(replace, block.text)  # 正则替换所有 @xxx
                new_blocks.append(TextBlock(expanded))  # 把展开后的文字加入结果
            else:  # 不是文字块，原样保留
                new_blocks.append(block)  # 非文字块原样保留

        # 3) 文本文件沿用 <referenced-files> 包装，保持提示词风格不变。
        if file_refs:  # 有文本文件引用
            wrapper = ["<referenced-files>"]  # 开始包装标签
            for name, text in file_refs:  # 逐个文件
                wrapper.append(f'<file path="{name}">\n{text}\n</file>')  # 用 <file> 标签包住内容
            wrapper.append("</referenced-files>")  # 结束包装标签
            new_blocks.append(TextBlock("\n".join(wrapper)))  # 作为一个文字块加入结果

        # 4) 图片附件放最后，交给 provider 转成真正的图片消息。
        new_blocks.extend(use_attachments)  # 图片附件放最后
        return new_blocks  # 返回展开后的内容块列表

    def _attachments(self) -> list[Block]:  # 返回图片累加器（占位实现）
        """返回可变的附件累加器占位（供 expand_mentions 内部收集图片块）。"""
        return []  # 默认返回空列表

    def _api_messages(self) -> list[Message]:  # ★发给模型前裁剪过老的工具结果，避免上下文超限
        """Prune oversized old tool results before sending."""
        window = self.config.context_window  # 模型的上下文窗口大小
        messages = self.messages  # 先直接用全部历史
        if _estimate_tokens(messages) < window * 0.6:  # 用量不到窗口 60%，不用裁剪
            return messages  # 提前返回，不往下走
        keep_from = max(0, len(messages) - 8)  # 最近 8 条消息完整保留
        pruned: list[Message] = []  # 裁剪后的结果
        for index, message in enumerate(messages):  # 逐条处理
            if index >= keep_from:  # 最近的消息
                pruned.append(message)  # 原样保留
                continue  # 跳到下一个工具
            copied = message_from_dict(message_to_dict(message))  # 深拷贝一份，避免改到原历史
            for block in copied.content:  # 遍历消息里的内容块
                if isinstance(block, ToolResultBlock) and isinstance(block.content, str):  # 找到纯文本的工具结果
                    if len(block.content) > 1500:  # 结果超过 1500 字
                        block.content = (  # 截断它
                            block.content[:1000]  # 留前 1000 字
                            + "\n... [old tool result truncated to save context] ..."  # 加省略提示
                        )
            pruned.append(copied)  # 把裁剪过的消息加入结果
        return pruned  # 返回裁剪后的消息列表

    def _append_message(self, message: Message) -> None:  # 把消息写进会话（内存 + JSONL 文件）
        self.session.append_message(message)  # 会话对象负责持久化

    # -- subagents ---------------------------------------------------------
    async def run_subagent(self, description: str, prompt: str,  # ★启动一个子代理独立跑任务，返回它的报告文本
                           agent_type: str = "general-purpose",
                           raise_on_error: bool = False) -> str:  # 原样抛出
        """开一个子代理跑一件事，返回它的报告。

        raise_on_error=False（默认）：子代理失败时把错误当文字返回，  # 原样抛出
        工具调用照样算"成功"，模型自己看报告决定怎么办。
        raise_on_error=True：失败直接抛异常。  # 原样抛出
        任务编排器（TaskPlan）需要知道任务到底成没成功，所以用后者。
        """
        if self.depth >= 2:  # 已经到第二层了，不许再派子代理（防止无限套娃）
            raise RuntimeError("subagents cannot spawn further subagents")  # 抛错拒绝
        spec: SubagentSpec | None = self.subagents.get(agent_type)  # 按类型名找子代理配置
        if spec is None:  # 没找到精确匹配
            matches = [s for n, s in self.subagents.items()  # 用通配符模糊匹配
                       if fnmatch.fnmatch(n.lower(), agent_type.lower())]  # 忽略大小写
            spec = matches[0] if matches else self.subagents["general-purpose"]  # 找到就用，没找到退回通用子代理
        tools = self._tools_for_spec(spec)  # 按配置限制子代理能用的工具
        sub_config = copy.copy(self.config)  # 复制配置，改配置不影响父代理
        if spec.model:  # 子代理指定了模型
            sub_config.model = spec.model  # 用指定模型
        system_append = list(filter(None, [  # 收集要追加到系统提示词的内容
            self.config.system_prompt_append,  # 父代理配置的追加内容
            spec.prompt or "",  # 子代理自己的提示词
        ]))
        sub_config.system_prompt_append = "\n\n".join(system_append)  # 拼起来作为子代理的追加提示词
        callbacks = SubagentCallbacks(self, description)  # 用专用回调：进度转发给父界面
        sub_session = Session.memory(self.config.cwd, sub_config.model, sub_config.provider)  # 子代理用内存会话，不落盘
        sub = Agent(  # 造一个子 Agent
            sub_config, self.provider, tools,  # 传入配置、供应商、受限工具
            callbacks=callbacks, session=sub_session, depth=self.depth + 1,  # 设置回调、会话、层级+1
            # 共享父代理的权限弹窗锁：多个子代理并发跑时，
            # 不会在界面上同时弹出好几个权限对话框
            permission_lock=self._permission_lock,  # ★共享父代理的弹窗锁，避免同时弹多个窗
        )
        sub.cancel = self.cancel  # 共享取消信号：用户打断时子代理也停
        sub.ctx.cancel = self.cancel  # 工具上下文也共享
        self.callbacks.on_subagent_start(description, spec.name)  # 通知界面：子代理开始
        try:  # 包住网络请求：可能被用户中断或模型报错
            report = await sub.run(prompt, max_turns=min(30, self.config.max_turns),  # 跑子代理主循环，最多 30 轮
                                   auto_compact=True)  # 子代理也自动压缩上下文
        except Exception as exc:  # 工具抛了其它异常
            if raise_on_error:  # 调用方要求失败就抛异常
                # 编排器需要知道这个任务失败了，好触发重试 / 跳过下游
                raise  # 原样抛出
            report = f"Sub-agent failed: {exc}"  # 否则把错误当文字报告
        finally:  # 无论成功失败都要清理
            await sub.close()  # 关闭子代理资源
        if not report:  # 子代理没返回文字
            if raise_on_error:  # 调用方要求失败就抛异常
                raise RuntimeError("the sub-agent returned no text")  # 严格模式抛错
            report = "(the sub-agent returned no text)"  # 宽松模式给个占位说明
        self.callbacks.on_subagent_end(description, report)  # 通知界面：子代理结束
        return f"Sub-agent '{spec.name}' report:\n\n{report}"  # 包装成报告文本返回给父代理（最终回填给模型）

    def _tools_for_spec(self, spec: SubagentSpec) -> list[Tool]:  # 按子代理配置过滤工具，限制它的权限范围
        if not spec.tools:  # 配置没限制工具
            return list(self.tools.values())  # 全部工具都给它
        selected: list[Tool] = []  # 筛选结果
        for tool in self.tools.values():  # 逐个工具检查
            if tool.name.startswith("mcp__"):  # MCP 工具单独处理（名字以 mcp__ 开头）
                if any(fnmatch.fnmatch(tool.name, pat) for pat in spec.tools):  # 通配符匹配允许名单
                    selected.append(tool)  # 匹配就加入
                continue  # 跳到下一个工具
            if any(fnmatch.fnmatch(tool.name, pat) for pat in spec.tools):  # 通配符匹配允许名单
                selected.append(tool)  # 匹配就加入
        return selected  # 返回子代理可用工具列表

    # -- lifecycle ---------------------------------------------------------
    async def close(self) -> None:  # 关闭资源：清理 shell、跑 SessionEnd 钩子、关供应商
        if self.closed:  # 已经关过了
            return  # 提前返回，不往下走
        self.closed = True  # 标记已关闭，避免重复
        try:  # 包住网络请求：可能被用户中断或模型报错
            await self.ctx.state["shells"].cleanup()  # 清理持久 shell 进程
        except Exception:  # 快照失败也不能让工具执行失败，静默吞掉
            pass  # 什么都不做，继续往下
        if self.depth == 0:  # 只有主代理结束才跑 SessionEnd（子代理不跑）
            try:  # 包住网络请求：可能被用户中断或模型报错
                await self.hooks.run("SessionEnd", {  # 跑会话结束钩子
                    "event": "SessionEnd",  # 钩子事件名
                    "session_id": self.session.meta.id,  # 会话 ID
                    "cwd": str(self.config.cwd),  # 当前工作目录，传给钩子脚本
                })
            except Exception:  # 快照失败也不能让工具执行失败，静默吞掉
                pass  # 什么都不做，继续往下
            try:  # 包住网络请求：可能被用户中断或模型报错
                await self.provider.aclose()  # 关闭供应商的 HTTP 连接
            except Exception:  # 快照失败也不能让工具执行失败，静默吞掉
                pass  # 什么都不做，继续往下

    def memory_info(self) -> str:  # 返回当前加载的项目记忆摘要
        return memory_summary(self.config.cwd)  # 调用记忆模块读取 CLAUDE.md / YOTCODE.md
