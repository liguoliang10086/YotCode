"""模态窗口：权限确认、模型/会话选择、帮助、提问和命令面板。

所有模态都通过 push_screen_wait() 返回结果，调用方 await 即可，
这样 Agent 的异步流程可以在等待用户操作时自然暂停。

小白导读：
  模态框就是“弹出来让你做选择的小窗口”：同意改文件、选模型、恢复旧会话、回答
  模型提出的问题等。它们都遵循同一个套路——弹窗、等用户点、把结果返回给调用方。
  这样主流程只要 await 一下，不用自己写一堆键盘监听。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
from typing import Any, Iterable  # 从指定模块导入名称（相对导入时点号表示当前包）

from rich.text import Text  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.app import ComposeResult  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.binding import Binding  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.containers import Horizontal, Vertical, VerticalScroll  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.screen import ModalScreen  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.widgets import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    Button,  # 执行一行 Python 代码
    Input,  # 执行一行 Python 代码
    Markdown,  # 执行一行 Python 代码
    OptionList,  # 执行一行 Python 代码
    SelectionList,  # 执行一行 Python 代码
    Static,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from textual.widgets.option_list import Option  # 从指定模块导入名称（相对导入时点号表示当前包）
from textual.widgets.selection_list import Selection  # 从指定模块导入名称（相对导入时点号表示当前包）

from .. import models  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..agent import PermissionRequest  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..permissions import PermissionDecision  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..session import SessionMeta  # 从指定模块导入名称（相对导入时点号表示当前包）
from .render import ACCENT, DIM, FAINT, GREEN, RED, TEXT, YELLOW, diff_renderable  # 从指定模块导入名称（相对导入时点号表示当前包）


# --------------------------------------------------------------------------
# permission
# --------------------------------------------------------------------------
class PermissionScreen(ModalScreen[PermissionDecision]):  # 定义类 PermissionScreen，继承 ModalScreen[PermissionDecision]
    """权限确认弹窗：展示工具参数与 diff，让用户选允许 / 始终允许 / 拒绝。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    BINDINGS = [  # 给变量 BINDINGS 赋值；冒号后面是类型提示，不强制检查
        Binding("y", "allow", "Allow", show=False),  # 执行一行 Python 代码
        Binding("a", "always", "Always allow", show=False),  # 执行一行 Python 代码
        Binding("n", "deny", "Deny", show=False),  # 执行一行 Python 代码
        Binding("escape", "deny", "Deny", show=False),  # 执行一行 Python 代码
        Binding("tab", "focus_reason", "Why not", show=False),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self, request: PermissionRequest, permission_mode: str = "") -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__()  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.request = request  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.permission_mode = permission_mode  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._allow_button: Button | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._always_button: Button | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._deny_button: Button | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- layout ------------------------------------------------------------
    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        request = self.request  # 给变量 request 赋值；冒号后面是类型提示，不强制检查
        is_plan = request.kind == "plan"  # 给变量 is_plan 赋值；冒号后面是类型提示，不强制检查
        title = "Plan ready for approval" if is_plan else "Permission required"  # 给变量 title 赋值；冒号后面是类型提示，不强制检查
        subtitle = request.summary if not is_plan else (  # 给变量 subtitle 赋值；冒号后面是类型提示，不强制检查
            "Review the plan below. Approving switches to accept-edits mode "  # 执行一行 Python 代码
            "so the work can be implemented."  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        subtitle_text = Text()  # 给变量 subtitle_text 赋值；冒号后面是类型提示，不强制检查
        if not is_plan:  # 条件判断：条件成立才执行下面缩进的代码
            subtitle_text.append(f"{request.tool.name}  ", style=f"bold {ACCENT}")  # 往列表末尾追加一个元素
        subtitle_text.append(subtitle, style=TEXT)  # 往列表末尾追加一个元素
        with Vertical(id="dialog"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield Static(Text(title, style=f"bold {TEXT}"), classes="dialog-title")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(subtitle_text, classes="dialog-subtitle")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            if request.warning:  # 条件判断：条件成立才执行下面缩进的代码
                yield Static(Text("! " + request.warning, style=f"bold {RED}"),  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                             classes="dialog-warning")  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            # acceptEdits 只自动放行"改文件"，执行命令仍然要确认。
            # 说清楚，免得用户以为模式没生效、白白重复确认。
            if (not is_plan and self.permission_mode == "acceptEdits"  # 条件判断：条件成立才执行下面缩进的代码
                    and request.tool.name == "Bash"):  # 执行一行 Python 代码
                yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    Text("acceptEdits 只自动放行改文件（Write/Edit/MultiEdit）；"  # 执行一行 Python 代码
                         "执行命令仍需确认 —— 按 a 可记住这条命令。", style=FAINT),  # 执行一行 Python 代码
                    classes="dialog-hint",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            preview = self._preview()  # 给变量 preview 赋值；冒号后面是类型提示，不强制检查
            if preview is not None:  # 条件判断：条件成立才执行下面缩进的代码
                with VerticalScroll(id="dialog-preview"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                    yield preview  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            if request.suggestion and not is_plan:  # 条件判断：条件成立才执行下面缩进的代码
                rule = Text()  # 给变量 rule 赋值；冒号后面是类型提示，不强制检查
                rule.append("Remember with: ", style=FAINT)  # 往列表末尾追加一个元素
                rule.append(request.suggestion, style=f"{GREEN}")  # 往列表末尾追加一个元素
                rule.append("   (press a)", style=FAINT)  # 往列表末尾追加一个元素
                yield Static(rule, id="dialog-rule")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            with Horizontal(classes="dialog-buttons"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                if is_plan:  # 条件判断：条件成立才执行下面缩进的代码
                    self._allow_button = Button(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                        "Approve plan", variant="success", id="btn-allow"  # 执行一行 Python 代码
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    self._deny_button = Button("Keep planning", id="btn-deny")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                else:  # 否则：上面条件都不成立时执行这里
                    self._allow_button = Button(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                        "Yes, allow once", variant="success", id="btn-allow"  # 执行一行 Python 代码
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    if request.suggestion:  # 条件判断：条件成立才执行下面缩进的代码
                        self._always_button = Button(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                            "Yes, and don't ask again", id="btn-always"  # 执行一行 Python 代码
                        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    self._deny_button = Button("No", variant="error", id="btn-deny")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                yield self._allow_button  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                if self._always_button is not None:  # 条件判断：条件成立才执行下面缩进的代码
                    yield self._always_button  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                yield self._deny_button  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                Text(  # 执行一行 Python 代码
                    "y allow · a always · n / esc deny · tab add a reason",  # 执行一行 Python 代码
                    style=FAINT,  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
                ),  # 执行一行 Python 代码
                classes="dialog-hint",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            if not is_plan:  # 条件判断：条件成立才执行下面缩进的代码
                yield Input(placeholder="Optional: tell YotCode why (n)", id="deny-reason")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走

    def _preview(self) -> Any:  # 定义函数 _preview：self 相当于 Java 的 this，必须写在第一个参数
        request = self.request  # 给变量 request 赋值；冒号后面是类型提示，不强制检查
        if request.kind == "plan":  # 条件判断：条件成立才执行下面缩进的代码
            plan = str(request.data.get("plan") or "")  # 安全读取字典的值：键不存在时返回默认值而不报错
            return Markdown(plan or "(no plan text provided)")  # 返回结果并结束当前函数；没有值就返回 None
        if request.preview:  # 条件判断：条件成立才执行下面缩进的代码
            path, before, after = request.preview  # 执行一行 Python 代码
            return Static(  # 返回结果并结束当前函数；没有值就返回 None
                diff_renderable(path, before, after, max_lines=400),  # 执行一行 Python 代码
                markup=False,  # 给变量 markup 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        data = request.data or {}  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
        if not data:  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        if request.tool.name == "Bash" and set(data) <= {  # 条件判断：条件成立才执行下面缩进的代码
            "command", "description", "timeout", "run_in_background",  # 执行一行 Python 代码
        }:  # 执行一行 Python 代码
            # The command is already the subtitle; a JSON echo adds no value.
            return None  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            rendered = json.dumps(data, indent=2, ensure_ascii=False)  # 把 Python 对象序列化成 JSON 字符串
        except (TypeError, ValueError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            rendered = str(data)  # 给变量 rendered 赋值；冒号后面是类型提示，不强制检查
        if len(rendered) > 12_000:  # 条件判断：条件成立才执行下面缩进的代码
            rendered = rendered[:12_000] + "\n… (truncated)"  # 给变量 rendered 赋值；冒号后面是类型提示，不强制检查
        return Static(Text(rendered, style=DIM), markup=False)  # 返回结果并结束当前函数；没有值就返回 None

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        if self._deny_button is not None:  # 条件判断：条件成立才执行下面缩进的代码
            self._deny_button.focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- actions -----------------------------------------------------------
    def action_allow(self) -> None:  # 定义函数 action_allow：self 相当于 Java 的 this，必须写在第一个参数
        self.dismiss(PermissionDecision(True))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def action_always(self) -> None:  # 定义函数 action_always：self 相当于 Java 的 this，必须写在第一个参数
        request = self.request  # 给变量 request 赋值；冒号后面是类型提示，不强制检查
        if not request.suggestion:  # 条件判断：条件成立才执行下面缩进的代码
            self.action_allow()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        self.dismiss(PermissionDecision(  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            True, remember=True, persist=True, rule=request.suggestion  # 执行一行 Python 代码
        ))  # 执行一行 Python 代码

    def action_deny(self) -> None:  # 定义函数 action_deny：self 相当于 Java 的 this，必须写在第一个参数
        reason = ""  # 给变量 reason 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            reason = self.query_one("#deny-reason", Input).value.strip()  # 给变量 reason 赋值；冒号后面是类型提示，不强制检查
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
        self.dismiss(PermissionDecision(False, reason=reason or "the user denied this action"))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def action_focus_reason(self) -> None:  # 定义函数 action_focus_reason：self 相当于 Java 的 this，必须写在第一个参数
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.query_one("#deny-reason", Input).focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def on_input_submitted(self, event: Input.Submitted) -> None:  # 定义函数 on_input_submitted：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id == "deny-reason":  # 条件判断：条件成立才执行下面缩进的代码
            self.action_deny()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_button_pressed(self, event: Button.Pressed) -> None:  # 定义函数 on_button_pressed：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        if event.button.id == "btn-allow":  # 条件判断：条件成立才执行下面缩进的代码
            self.action_allow()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        elif event.button.id == "btn-always":  # 否则如果：前面条件都不成立时，再判断这个条件
            self.action_always()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        elif event.button.id == "btn-deny":  # 否则如果：前面条件都不成立时，再判断这个条件
            self.action_deny()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


# --------------------------------------------------------------------------
# model picker
# --------------------------------------------------------------------------
class ModelPickerScreen(ModalScreen[str | None]):  # 定义类 ModelPickerScreen，继承 ModalScreen[str | None]
    BINDINGS = [  # 给变量 BINDINGS 赋值；冒号后面是类型提示，不强制检查
        Binding("escape", "cancel", "Cancel", show=False),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self, current: str, *, mock: bool = False) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__()  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.current = current  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.mock = mock  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._specs: list[models.ModelSpec] = models.list_models()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        with Vertical(id="picker-dialog"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield Static(Text("Select a model", style=f"bold {TEXT}"), classes="dialog-title")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                Text(  # 执行一行 Python 代码
                    "Prices are estimates. Switching to another provider requires "  # 执行一行 Python 代码
                    "that provider's API key.",  # 执行一行 Python 代码
                    style=FAINT,  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
                ),  # 执行一行 Python 代码
                classes="dialog-subtitle",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            yield Input(placeholder="Filter models…", id="picker-input")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield OptionList(id="picker-list")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                Text("enter select · esc cancel", style=FAINT), classes="dialog-hint"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        self._populate("")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.query_one("#picker-input", Input).focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def _populate(self, needle: str) -> None:  # 定义函数 _populate：self 相当于 Java 的 this，必须写在第一个参数
        needle = needle.strip().lower()  # 给变量 needle 赋值；冒号后面是类型提示，不强制检查
        options = self.query_one("#picker-list", OptionList)  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
        options.clear_options()  # 执行一行 Python 代码
        for spec in self._specs:  # 循环遍历：依次取出序列里的每个元素
            haystack = f"{spec.id} {spec.label} {spec.provider}".lower()  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            if needle and needle not in haystack:  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            marker = "●" if spec.id == self.current else " "  # 给变量 marker 赋值；冒号后面是类型提示，不强制检查
            prompt = Text()  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
            prompt.append(f"{marker} ", style=ACCENT)  # 往列表末尾追加一个元素
            prompt.append(f"{spec.label}", style=TEXT)  # 往列表末尾追加一个元素
            prompt.append(f"  {spec.id}", style=DIM)  # 往列表末尾追加一个元素
            prompt.append(f"  · {spec.context_label}", style=FAINT)  # 往列表末尾追加一个元素
            prompt.append(f"  · {spec.provider}", style=FAINT)  # 往列表末尾追加一个元素
            options.add_option(Option(prompt, id=spec.id))  # 执行一行 Python 代码
        if options.option_count:  # 条件判断：条件成立才执行下面缩进的代码
            options.highlighted = 0  # 执行一行 Python 代码

    def on_input_changed(self, event: Input.Changed) -> None:  # 定义函数 on_input_changed：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id == "picker-input":  # 条件判断：条件成立才执行下面缩进的代码
            self._populate(event.value)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_input_submitted(self, event: Input.Submitted) -> None:  # 定义函数 on_input_submitted：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id != "picker-input":  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        options = self.query_one("#picker-list", OptionList)  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
        option = options.highlighted_option or (  # 给变量 option 赋值；冒号后面是类型提示，不强制检查
            options.get_option_at_index(0) if options.option_count else None  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if option is not None and option.id:  # 条件判断：条件成立才执行下面缩进的代码
            self.dismiss(str(option.id))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:  # 定义函数 on_option_list_option_selected：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        if event.option.id:  # 条件判断：条件成立才执行下面缩进的代码
            self.dismiss(str(event.option.id))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def action_cancel(self) -> None:  # 定义函数 action_cancel：self 相当于 Java 的 this，必须写在第一个参数
        self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


# --------------------------------------------------------------------------
# session picker
# --------------------------------------------------------------------------
class SessionPickerScreen(ModalScreen[SessionMeta | None]):  # 定义类 SessionPickerScreen，继承 ModalScreen[SessionMeta | None]
    BINDINGS = [  # 给变量 BINDINGS 赋值；冒号后面是类型提示，不强制检查
        Binding("escape", "cancel", "Cancel", show=False),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self, metas: Iterable[SessionMeta], current_id: str = "") -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__()  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.metas = list(metas)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.current_id = current_id  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        with Vertical(id="picker-dialog"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield Static(Text("Resume a session", style=f"bold {TEXT}"),  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                         classes="dialog-title")  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                Text(f"{len(self.metas)} session(s) in this directory", style=FAINT),  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                classes="dialog-subtitle",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            yield Input(placeholder="Filter sessions…", id="picker-input")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield OptionList(id="picker-list")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                Text("enter resume · esc cancel", style=FAINT), classes="dialog-hint"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        self._populate("")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.query_one("#picker-input", Input).focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def _populate(self, needle: str) -> None:  # 定义函数 _populate：self 相当于 Java 的 this，必须写在第一个参数
        needle = needle.strip().lower()  # 给变量 needle 赋值；冒号后面是类型提示，不强制检查
        options = self.query_one("#picker-list", OptionList)  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
        options.clear_options()  # 执行一行 Python 代码
        for meta in self.metas:  # 循环遍历：依次取出序列里的每个元素
            title = meta.title or "(untitled)"  # 给变量 title 赋值；冒号后面是类型提示，不强制检查
            haystack = f"{meta.id} {title} {meta.model}".lower()  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            if needle and needle not in haystack:  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(meta.updated))  # 给变量 when 赋值；冒号后面是类型提示，不强制检查
            prompt = Text()  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
            marker = "●" if meta.id == self.current_id else " "  # 给变量 marker 赋值；冒号后面是类型提示，不强制检查
            prompt.append(f"{marker} ", style=ACCENT)  # 往列表末尾追加一个元素
            prompt.append(f"{when}  ", style=DIM)  # 往列表末尾追加一个元素
            prompt.append(title, style=TEXT)  # 往列表末尾追加一个元素
            prompt.append(f"\n   {meta.id}  · {meta.turns} turns", style=FAINT)  # 往列表末尾追加一个元素
            options.add_option(Option(prompt, id=meta.id))  # 执行一行 Python 代码
        if options.option_count:  # 条件判断：条件成立才执行下面缩进的代码
            options.highlighted = 0  # 执行一行 Python 代码

    def on_input_changed(self, event: Input.Changed) -> None:  # 定义函数 on_input_changed：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id == "picker-input":  # 条件判断：条件成立才执行下面缩进的代码
            self._populate(event.value)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_input_submitted(self, event: Input.Submitted) -> None:  # 定义函数 on_input_submitted：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id != "picker-input":  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        options = self.query_one("#picker-list", OptionList)  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
        option = options.highlighted_option or (  # 给变量 option 赋值；冒号后面是类型提示，不强制检查
            options.get_option_at_index(0) if options.option_count else None  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if option is not None and option.id:  # 条件判断：条件成立才执行下面缩进的代码
            self._resolve(str(option.id))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:  # 定义函数 on_option_list_option_selected：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        if event.option.id:  # 条件判断：条件成立才执行下面缩进的代码
            self._resolve(str(event.option.id))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def _resolve(self, session_id: str) -> None:  # 定义函数 _resolve：self 相当于 Java 的 this，必须写在第一个参数
        for meta in self.metas:  # 循环遍历：依次取出序列里的每个元素
            if meta.id == session_id:  # 条件判断：条件成立才执行下面缩进的代码
                self.dismiss(meta)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                return  # 返回结果并结束当前函数；没有值就返回 None
        self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def action_cancel(self) -> None:  # 定义函数 action_cancel：self 相当于 Java 的 this，必须写在第一个参数
        self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


# --------------------------------------------------------------------------
# help
# --------------------------------------------------------------------------
class HelpScreen(ModalScreen[None]):  # 定义类 HelpScreen，继承 ModalScreen[None]
    BINDINGS = [  # 给变量 BINDINGS 赋值；冒号后面是类型提示，不强制检查
        Binding("escape", "close", "Close", show=False),  # 执行一行 Python 代码
        Binding("q", "close", "Close", show=False),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self, markdown: str) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__()  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.markdown_text = markdown  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        with Vertical(id="help-dialog"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield Static(Text("YotCode help", style=f"bold {TEXT}"), classes="dialog-title")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            with VerticalScroll(id="help-scroll"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                yield Markdown(self.markdown_text)  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                Text("esc or q to close · scroll with ↑ ↓ / pgup / pgdn", style=FAINT),  # 执行一行 Python 代码
                classes="dialog-hint",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def action_close(self) -> None:  # 定义函数 action_close：self 相当于 Java 的 this，必须写在第一个参数
        self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


# --------------------------------------------------------------------------
# question
# --------------------------------------------------------------------------
class QuestionScreen(ModalScreen[str | None]):  # 定义类 QuestionScreen，继承 ModalScreen[str | None]
    BINDINGS = [  # 给变量 BINDINGS 赋值；冒号后面是类型提示，不强制检查
        Binding("escape", "cancel", "Cancel", show=False),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self, question: str, header: str, options: list[str],  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
                 descriptions: list[str], multi_select: bool = False) -> None:  # 给变量 descriptions 赋值；冒号后面是类型提示，不强制检查
        super().__init__()  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.question = question  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.header = header or "Question"  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.option_labels = options  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.descriptions = descriptions  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.multi_select = multi_select  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._selection: SelectionList[int] | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        with Vertical(id="dialog"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield Static(Text(self.header, style=f"bold {TEXT}"), classes="dialog-title")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(Text(self.question, style=TEXT), classes="dialog-subtitle")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            if self.multi_select:  # 条件判断：条件成立才执行下面缩进的代码
                selections = []  # 给变量 selections 赋值；冒号后面是类型提示，不强制检查
                for index, label in enumerate(self.option_labels):  # 循环遍历：依次取出序列里的每个元素
                    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
                        self.descriptions[index]  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                        if index < len(self.descriptions) else ""  # 条件判断：条件成立才执行下面缩进的代码
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    text = label + (f"  — {description}" if description else "")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                    selections.append(Selection(text, index, False))  # 往列表末尾追加一个元素
                self._selection = SelectionList(*selections, id="question-options")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                yield self._selection  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                with Horizontal(classes="dialog-buttons"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                    yield Button("Submit", variant="success", id="btn-submit")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    yield Button("Cancel", id="btn-cancel")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    Text(  # 执行一行 Python 代码
                        "space toggles · tab to buttons · enter submits · esc cancels",  # 执行一行 Python 代码
                        style=FAINT,  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
                    ),  # 执行一行 Python 代码
                    classes="dialog-hint",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            else:  # 否则：上面条件都不成立时执行这里
                options = OptionList(id="question-options")  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
                for index, label in enumerate(self.option_labels):  # 循环遍历：依次取出序列里的每个元素
                    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
                        self.descriptions[index]  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                        if index < len(self.descriptions) else ""  # 条件判断：条件成立才执行下面缩进的代码
                    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    prompt = Text()  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
                    prompt.append(f"{index + 1}. ", style=FAINT)  # 往列表末尾追加一个元素
                    prompt.append(label, style=TEXT)  # 往列表末尾追加一个元素
                    if description:  # 条件判断：条件成立才执行下面缩进的代码
                        prompt.append(f"  — {description}", style=DIM)  # 往列表末尾追加一个元素
                    options.add_option(Option(prompt, id=str(index)))  # 执行一行 Python 代码
                yield options  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                yield Input(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    placeholder="Or type your own answer…", id="question-input"  # 给变量 placeholder 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                    Text(  # 执行一行 Python 代码
                        "enter select · type a custom answer · esc cancel",  # 执行一行 Python 代码
                        style=FAINT,  # 给变量 style 赋值；冒号后面是类型提示，不强制检查
                    ),  # 执行一行 Python 代码
                    classes="dialog-hint",  # 给变量 classes 赋值；冒号后面是类型提示，不强制检查
                )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        if self.multi_select:  # 条件判断：条件成立才执行下面缩进的代码
            if self._selection is not None:  # 条件判断：条件成立才执行下面缩进的代码
                self._selection.focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            options = self.query_one("#question-options", OptionList)  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
            if options.option_count:  # 条件判断：条件成立才执行下面缩进的代码
                options.highlighted = 0  # 执行一行 Python 代码
            options.focus()  # 执行一行 Python 代码
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:  # 定义函数 on_option_list_option_selected：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        if event.option.id is not None:  # 条件判断：条件成立才执行下面缩进的代码
            index = int(str(event.option.id))  # 给变量 index 赋值；冒号后面是类型提示，不强制检查
            if 0 <= index < len(self.option_labels):  # 条件判断：条件成立才执行下面缩进的代码
                self.dismiss(self.option_labels[index])  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_input_submitted(self, event: Input.Submitted) -> None:  # 定义函数 on_input_submitted：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id == "question-input":  # 条件判断：条件成立才执行下面缩进的代码
            value = event.value.strip()  # 给变量 value 赋值；冒号后面是类型提示，不强制检查
            if value:  # 条件判断：条件成立才执行下面缩进的代码
                self.dismiss(value)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_button_pressed(self, event: Button.Pressed) -> None:  # 定义函数 on_button_pressed：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        if event.button.id == "btn-cancel":  # 条件判断：条件成立才执行下面缩进的代码
            self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        if event.button.id == "btn-submit" and self._selection is not None:  # 条件判断：条件成立才执行下面缩进的代码
            chosen = sorted(self._selection.selected)  # 给变量 chosen 赋值；冒号后面是类型提示，不强制检查
            if not chosen:  # 条件判断：条件成立才执行下面缩进的代码
                self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
                return  # 返回结果并结束当前函数；没有值就返回 None
            labels = [self.option_labels[i] for i in chosen]  # 给变量 labels 赋值；冒号后面是类型提示，不强制检查
            self.dismiss(", ".join(labels))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def action_cancel(self) -> None:  # 定义函数 action_cancel：self 相当于 Java 的 this，必须写在第一个参数
        self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


# --------------------------------------------------------------------------
# command palette
# --------------------------------------------------------------------------
class CommandPaletteScreen(ModalScreen[str | None]):  # 定义类 CommandPaletteScreen，继承 ModalScreen[str | None]
    BINDINGS = [  # 给变量 BINDINGS 赋值；冒号后面是类型提示，不强制检查
        Binding("escape", "cancel", "Cancel", show=False),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self, items: Iterable[tuple[str, str, str]]) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        """items: (name, args, description)."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        super().__init__()  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.items = list(items)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def compose(self) -> ComposeResult:  # 定义函数 compose：self 相当于 Java 的 this，必须写在第一个参数
        with Vertical(id="picker-dialog"):  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            yield Static(Text("Commands", style=f"bold {TEXT}"), classes="dialog-title")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Input(placeholder="Type to filter…", id="picker-input")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield OptionList(id="picker-list")  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
            yield Static(  # 生成器：产出一个值，函数暂停，下次继续从这里往下走
                Text("enter run · esc cancel", style=FAINT), classes="dialog-hint"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def on_mount(self) -> None:  # 定义函数 on_mount：self 相当于 Java 的 this，必须写在第一个参数
        self._populate("")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            self.query_one("#picker-input", Input).focus()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def _populate(self, needle: str) -> None:  # 定义函数 _populate：self 相当于 Java 的 this，必须写在第一个参数
        needle = needle.strip().lower()  # 给变量 needle 赋值；冒号后面是类型提示，不强制检查
        options = self.query_one("#picker-list", OptionList)  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
        options.clear_options()  # 执行一行 Python 代码
        for name, args, description in self.items:  # 循环遍历：依次取出序列里的每个元素
            haystack = f"{name} {description}".lower()  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            if needle and needle not in haystack and not _fuzzy(needle, name):  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            prompt = Text()  # 给变量 prompt 赋值；冒号后面是类型提示，不强制检查
            prompt.append("/" + name, style=ACCENT)  # 往列表末尾追加一个元素
            if args:  # 条件判断：条件成立才执行下面缩进的代码
                prompt.append(" " + args, style=DIM)  # 往列表末尾追加一个元素
            if description:  # 条件判断：条件成立才执行下面缩进的代码
                prompt.append("  " + description, style=FAINT)  # 往列表末尾追加一个元素
            options.add_option(Option(prompt, id=name))  # 执行一行 Python 代码
        if options.option_count:  # 条件判断：条件成立才执行下面缩进的代码
            options.highlighted = 0  # 执行一行 Python 代码

    def on_input_changed(self, event: Input.Changed) -> None:  # 定义函数 on_input_changed：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id == "picker-input":  # 条件判断：条件成立才执行下面缩进的代码
            self._populate(event.value)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_input_submitted(self, event: Input.Submitted) -> None:  # 定义函数 on_input_submitted：self 相当于 Java 的 this，必须写在第一个参数
        if event.input.id != "picker-input":  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        options = self.query_one("#picker-list", OptionList)  # 给变量 options 赋值；冒号后面是类型提示，不强制检查
        option = options.highlighted_option or (  # 给变量 option 赋值；冒号后面是类型提示，不强制检查
            options.get_option_at_index(0) if options.option_count else None  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if option is not None and option.id:  # 条件判断：条件成立才执行下面缩进的代码
            self.dismiss(str(option.id))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:  # 定义函数 on_option_list_option_selected：self 相当于 Java 的 this，必须写在第一个参数
        event.stop()  # 执行一行 Python 代码
        if event.option.id:  # 条件判断：条件成立才执行下面缩进的代码
            self.dismiss(str(event.option.id))  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def action_cancel(self) -> None:  # 定义函数 action_cancel：self 相当于 Java 的 this，必须写在第一个参数
        self.dismiss(None)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）


def _fuzzy(needle: str, haystack: str) -> bool:  # 定义函数 _fuzzy：self 相当于 Java 的 this，必须写在第一个参数
    """Tiny subsequence match so `cmp` finds `compact`."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    needle = needle.replace(" ", "")  # 给变量 needle 赋值；冒号后面是类型提示，不强制检查
    haystack = haystack.lower().replace(" ", "")  # 给变量 haystack 赋值；冒号后面是类型提示，不强制检查
    position = 0  # 给变量 position 赋值；冒号后面是类型提示，不强制检查
    for char in needle:  # 循环遍历：依次取出序列里的每个元素
        position = haystack.find(char, position)  # 给变量 position 赋值；冒号后面是类型提示，不强制检查
        if position < 0:  # 条件判断：条件成立才执行下面缩进的代码
            return False  # 返回结果并结束当前函数；没有值就返回 None
        position += 1  # 执行一行 Python 代码
    return True  # 返回结果并结束当前函数；没有值就返回 None
