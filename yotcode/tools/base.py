"""工具协议：内置工具与 MCP 代理工具都实现同一个 Tool 接口。

一个工具需要提供：
  name / description / input_schema   -> 发给模型看的元数据
  run(data, ctx)                      -> 真正执行，返回 ToolResult
  summary(data)                       -> UI 卡片上显示的一行摘要
  get_diff(data, ctx)                 -> 可选，权限弹窗里预览文件改动
  read_only / requires_permission     -> 权限系统据此快速判断

ToolContext 携带当前工作目录、配置、取消事件、后台 Shell 管理器和 Agent
引用；工具不应该自己保存全局状态，否则子代理之间会互相污染。

Java 背景速览（本文件常见写法）
--------------------------------
* ``ABC`` / ``@abstractmethod``：抽象类和抽象方法，等价于 Java 的 abstract class。
* ``field(default_factory=dict)``：每个实例独立创建空字典。
  Python 里直接写 ``x = {}`` 会让所有实例共享同一个字典，这是新手最容易踩的坑之一。
* ``str | list[Any]``：类型提示“字符串或列表”，类似 Java 的联合类型思路。
* ``TYPE_CHECKING``：一个特殊常量，运行时为 False。写在 ``if TYPE_CHECKING:`` 里的
  import 只给类型检查器看，运行时不执行——用来避免循环导入（A 引用 B、B 又引用 A），
  Java 里没有这个麻烦，因为 import 不会触发类初始化循环。
* ``@property``：把方法变成“像字段一样访问”的属性。
* ``self`` 是实例本身，等价于 Java 的 this，但 Python 要求显式写在参数第一位。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
from abc import ABC, abstractmethod  # 从指定模块导入名称（相对导入时点号表示当前包）
from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any, TYPE_CHECKING  # 从指定模块导入名称（相对导入时点号表示当前包）

if TYPE_CHECKING:  # pragma: no cover
    from ..agent import Agent  # 从指定模块导入名称（相对导入时点号表示当前包）
    from ..config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ToolResult:  # 定义类 ToolResult
    """工具执行完的返回值。content 可以是纯文字，也可以是内容块列表。

    is_error=True 表示执行失败（比如文件不存在），Agent 会照样把错误
    告诉大模型，让它自己决定怎么补救。meta 放额外信息给 UI 用。
    """
    content: str | list[Any]  # 执行一行 Python 代码
    is_error: bool = False  # 给变量 is_error 赋值；冒号后面是类型提示，不强制检查
    meta: dict[str, Any] = field(default_factory=dict)  # 每个实例独立的空字典

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def text(self) -> str:  # 定义函数 text：self 相当于 Java 的 this，必须写在第一个参数
        """把 content 统一转成纯文字，方便显示和拼接。property 让它能像属性一样用：result.text"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if isinstance(self.content, str):  # 条件判断：条件成立才执行下面缩进的代码
            return self.content  # 返回结果并结束当前函数；没有值就返回 None
        parts: list[str] = []  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
        for block in self.content:  # 循环遍历：依次取出序列里的每个元素
            text = getattr(block, "text", None)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
            if text:  # 条件判断：条件成立才执行下面缩进的代码
                parts.append(text)  # 往列表末尾追加一个元素
            elif getattr(block, "type", "") == "image":  # 否则如果：前面条件都不成立时，再判断这个条件
                parts.append("[image]")  # 往列表末尾追加一个元素
        return "\n".join(parts)  # 返回结果并结束当前函数；没有值就返回 None


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ToolContext:  # 定义类 ToolContext
    """工具执行时的"上下文"：工具干活需要的环境信息都打包在这里传进去。

    cwd = 当前目录；config = 配置；cancel = 取消信号；
    state = 工具之间共享的小抽屉（比如后台 shell 管理器就存在这里）。
    """
    cwd: Path  # 执行一行 Python 代码
    config: "Config"  # 执行一行 Python 代码
    cancel: asyncio.Event  # 执行一行 Python 代码
    session_id: str = ""  # 给变量 session_id 赋值；冒号后面是类型提示，不强制检查
    state: dict[str, Any] = field(default_factory=dict)  # 给变量 state 赋值；冒号后面是类型提示，不强制检查
    agent: "Agent | None" = None  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查

    def check_cancel(self) -> None:  # 定义函数 check_cancel：self 相当于 Java 的 this，必须写在第一个参数
        # 用户在界面上按了打断键就抛出异常，让工具尽快停下来
        if self.cancel.is_set():  # 条件判断：条件成立才执行下面缩进的代码
            from ..providers.base import Interrupted  # 从指定模块导入名称（相对导入时点号表示当前包）

            raise Interrupted()  # 主动抛出异常，交给上层 except 处理

    def resolve(self, raw: str) -> Path:  # 定义函数 resolve：self 相当于 Java 的 this，必须写在第一个参数
        from ..utils import expand_path  # 从指定模块导入名称（相对导入时点号表示当前包）

        path = expand_path(raw, self.cwd)  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
        return path  # 返回结果并结束当前函数；没有值就返回 None

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def shells(self) -> Any:  # 定义函数 shells：self 相当于 Java 的 this，必须写在第一个参数
        if "shells" not in self.state:  # 条件判断：条件成立才执行下面缩进的代码
            from .shell_tools import ShellManager  # 从指定模块导入名称（相对导入时点号表示当前包）

            self.state["shells"] = ShellManager(self.config.home / "tmp")  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        return self.state["shells"]  # 返回结果并结束当前函数；没有值就返回 None


class Tool(ABC):  # 定义类 Tool，继承 ABC
    """所有工具的"模板"（抽象基类）。每个具体工具（Read、Bash 等）都继承它。

    ABC = Abstract Base Class，abstractmethod 标记的方法必须由子类实现。
    这样 Agent 不需要知道工具有多少种，只要按统一方式调用 run() 即可 ——
    这就是所谓的"插件式架构"。

    下面的类属性是给不同对象看的：
      name / description / input_schema → 发给大模型，告诉它工具怎么用
      read_only / requires_permission / dangerous → 给权限系统判断要不要问用户
      parallel_safe → 给 Agent 判断这个工具能不能和别的工具并发执行
    """
    name: str = ""  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    description: str = ""  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
    input_schema: dict[str, Any] = {"type": "object", "properties": {}}  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
    read_only: bool = False  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    requires_permission: bool = True  # 给变量 requires_permission 赋值；冒号后面是类型提示，不强制检查
    dangerous: bool = False  # 给变量 dangerous 赋值；冒号后面是类型提示，不强制检查
    hidden: bool = False  # 给变量 hidden 赋值；冒号后面是类型提示，不强制检查
    # parallel_safe = True 表示这个工具可以在同一轮里和别的工具「并发」执行。
    #
    # 为什么要区分：模型经常一轮里同时请求几个互不相关的调用
    # （一次读 5 个文件、同时开 3 个子代理探索不同目录）。
    # 如果一个个排队等，这些操作的总耗时就是各自耗时之和；
    # 只要它们互不干扰、也不需要弹权限窗，并发执行能把总耗时压到接近最慢那一个。
    #
    # 判定标准（保守起见，两条都要满足才标 True）：
    #   1) 不修改任何共享状态，也不依赖别的工具的执行结果；
    #   2) 不需要弹权限对话框（弹窗一次只能弹一个，并发弹会乱）。
    #
    # 注意：即使标了 True，Agent 返回给模型的 tool_result 顺序仍然和模型
    # 请求的顺序一致（Anthropic 协议要求两者一一对应），并发只是内部提速。
    parallel_safe: bool = False  # 给变量 parallel_safe 赋值；冒号后面是类型提示，不强制检查

    # -- metadata ----------------------------------------------------------
    def spec(self) -> dict[str, Any]:  # 定义函数 spec：self 相当于 Java 的 this，必须写在第一个参数
        """把工具的元数据打包成字典，发给大模型当"工具说明书" """  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        return {  # 返回结果并结束当前函数；没有值就返回 None
            "name": self.name,  # 执行一行 Python 代码
            "description": self.description,  # 执行一行 Python 代码
            "input_schema": self.input_schema,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        for key in ("file_path", "path", "pattern", "command", "url", "query",  # 循环遍历：依次取出序列里的每个元素
                    "description", "shell_id", "bash_id"):  # 执行一行 Python 代码
            value = data.get(key)  # 安全读取字典的值：键不存在时返回默认值而不报错
            if value:  # 条件判断：条件成立才执行下面缩进的代码
                text = str(value).replace("\n", " ")  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
                return text if len(text) <= 90 else text[:87] + "..."  # 返回结果并结束当前函数；没有值就返回 None
        return ""  # 返回结果并结束当前函数；没有值就返回 None

    def validate(self, data: dict[str, Any]) -> str | None:  # 定义函数 validate：self 相当于 Java 的 this，必须写在第一个参数
        schema = self.input_schema or {}  # 给变量 schema 赋值；冒号后面是类型提示，不强制检查
        for key in schema.get("required", []):  # 循环遍历：依次取出序列里的每个元素
            if key not in data or data[key] in (None, ""):  # 条件判断：条件成立才执行下面缩进的代码
                return f"Missing required parameter: {key}"  # 返回结果并结束当前函数；没有值就返回 None
        return None  # 返回结果并结束当前函数；没有值就返回 None

    def get_diff(self, data: dict[str, Any], ctx: ToolContext) -> tuple[str, str, str] | None:  # 定义函数 get_diff：self 相当于 Java 的 this，必须写在第一个参数
        """Return (path, before, after) so the UI can show a diff preview."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        return None  # 返回结果并结束当前函数；没有值就返回 None

    def touched_paths(self, data: dict[str, Any], ctx: ToolContext) -> list[Path]:  # 定义函数 touched_paths：self 相当于 Java 的 this，必须写在第一个参数
        """这次调用会改动哪些文件？返回空列表表示"不知道"。

        Agent 在执行工具**之前**会用它来决定给哪些文件留检查点
        （见 yotcode/checkpoints.py），这样 AI 改错了可以用 /revert 退回去。

        只读工具不用重写这个方法；会改文件的工具（Write / Edit / MultiEdit）
        应该返回它将要写入的路径。
        """
        return []  # 返回结果并结束当前函数；没有值就返回 None

    # -- execution ---------------------------------------------------------
    @abstractmethod  # 装饰器：声明抽象方法，子类必须实现它
    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        ...  # 执行一行 Python 代码

    # -- helpers for subclasses -------------------------------------------
    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def error(message: str, **meta: Any) -> ToolResult:  # 定义函数 error：self 相当于 Java 的 this，必须写在第一个参数
        return ToolResult(message, is_error=True, meta=meta)  # 返回结果并结束当前函数；没有值就返回 None

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def ok(content: str | list[Any], **meta: Any) -> ToolResult:  # 定义函数 ok：self 相当于 Java 的 this，必须写在第一个参数
        return ToolResult(content, meta=meta)  # 返回结果并结束当前函数；没有值就返回 None
