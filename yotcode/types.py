"""全局统一的消息 / 内容块数据模型。

内部结构刻意贴近 Anthropic Messages API：
  Message(role, content=[TextBlock | ThinkingBlock | ToolUseBlock | ToolResultBlock | ImageBlock])

这样做的好处：
  * 会话 JSONL、上下文压缩、UI 渲染只需要处理一种格式；
  * OpenAI 兼容供应商在 providers/openai_compat.py 里做一次转换即可；
  * 新增供应商时不必改动 Agent 主循环。

一条典型的工具调用对话：
  user      -> TextBlock("帮我读一下 a.py")
  assistant -> ToolUseBlock("Read", {"file_path": "a.py"})
  user      -> ToolResultBlock(tool_use_id=..., content="文件内容")
  assistant -> TextBlock("这个文件的作用是……")

小白导读：
  把“消息”想成一个信封，里面可以装多种“内容块”（Block）：文字、思考、工具调用、
  工具结果、图片。整个项目只认这一种信封格式，所以保存会话、渲染界面、发给模型
  都不用各写一套转换；只有 OpenAI 兼容供应商需要在 providers/openai_compat.py
  里把信封翻译成它要求的格式。

Java 背景速览（本文件常见写法）
--------------------------------
* ``@dataclass``：装饰器，自动帮你生成 __init__、__eq__、__repr__ 等样板代码。
  可以想象成 Java 的 POJO + Lombok 的 @Data，但它是 Python 标准库自带的。
* ``field(default_factory=list)``：可变默认值必须这样写。如果直接写 ``x: list = []``，
  所有实例会共享同一个列表（Java 里每个 new 出来的对象字段是独立的，Python 这里容易踩坑）。
* ``Union[A, B]`` 或 ``A | B``：类型提示“要么是 A，要么是 B”，类似 Java 的联合类型思路。
* ``@property``：把方法伪装成属性，访问时不用加括号：``msg.text`` 而不是 ``msg.text()``，
  类似 Java Bean 的 getText()，但用起来像字段。
* ``Iterable[T]``：类型提示“可以 for 循环遍历的东西”，类似 Java 的 Iterable<T>。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import uuid  # 导入 uuid 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any, Iterable, Union  # 从指定模块导入名称（相对导入时点号表示当前包）


# --------------------------------------------------------------------------
# content blocks
# --------------------------------------------------------------------------
@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class TextBlock:  # 定义类 TextBlock
    text: str  # 执行一行 Python 代码
    type: str = "text"  # 给变量 type 赋值；冒号后面是类型提示，不强制检查


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ThinkingBlock:  # 定义类 ThinkingBlock
    thinking: str  # 执行一行 Python 代码
    signature: str | None = None  # 给变量 signature 赋值；冒号后面是类型提示，不强制检查
    type: str = "thinking"  # 给变量 type 赋值；冒号后面是类型提示，不强制检查


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ToolUseBlock:  # 定义类 ToolUseBlock
    id: str  # 执行一行 Python 代码
    name: str  # 执行一行 Python 代码
    input: dict[str, Any]  # 执行一行 Python 代码
    type: str = "tool_use"  # 给变量 type 赋值；冒号后面是类型提示，不强制检查

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def new(name: str, data: dict[str, Any]) -> "ToolUseBlock":  # 定义函数 new：self 相当于 Java 的 this，必须写在第一个参数
        return ToolUseBlock(id=f"toolu_{uuid.uuid4().hex[:16]}", name=name, input=data)  # 返回结果并结束当前函数；没有值就返回 None


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ToolResultBlock:  # 定义类 ToolResultBlock
    tool_use_id: str  # 执行一行 Python 代码
    content: Union[str, list["Block"]]  # 执行一行 Python 代码
    is_error: bool = False  # 给变量 is_error 赋值；冒号后面是类型提示，不强制检查
    type: str = "tool_result"  # 给变量 type 赋值；冒号后面是类型提示，不强制检查


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ImageBlock:  # 定义类 ImageBlock
    media_type: str  # 执行一行 Python 代码
    data: str  # base64
    type: str = "image"  # 给变量 type 赋值；冒号后面是类型提示，不强制检查
    # 可选的文件名，仅用于 UI 筹码展示；不影响发给模型的协议内容。
    # 放在 type 之后且给默认值，保证旧代码的位置参数构造不受影响。
    filename: str | None = None  # 给变量 filename 赋值；冒号后面是类型提示，不强制检查

    def to_data_url(self) -> str:  # 定义函数 to_data_url：self 相当于 Java 的 this，必须写在第一个参数
        return f"data:{self.media_type};base64,{self.data}"  # 返回结果并结束当前函数；没有值就返回 None


Block = Union[TextBlock, ThinkingBlock, ToolUseBlock, ToolResultBlock, ImageBlock]  # 给变量 Block 赋值；冒号后面是类型提示，不强制检查


# --------------------------------------------------------------------------
# messages
# --------------------------------------------------------------------------
@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class Message:  # 定义类 Message
    role: str  # "user" | "assistant"
    content: list[Block] = field(default_factory=list)  # 给变量 content 赋值；冒号后面是类型提示，不强制检查

    # -- convenience -------------------------------------------------------
    def text(self) -> str:  # 定义函数 text：self 相当于 Java 的 this，必须写在第一个参数
        return "\n".join(b.text for b in self.content if isinstance(b, TextBlock))  # 返回结果并结束当前函数；没有值就返回 None

    def tool_uses(self) -> list[ToolUseBlock]:  # 定义函数 tool_uses：self 相当于 Java 的 this，必须写在第一个参数
        return [b for b in self.content if isinstance(b, ToolUseBlock)]  # 返回结果并结束当前函数；没有值就返回 None

    def images(self) -> list[ImageBlock]:  # 定义函数 images：self 相当于 Java 的 this，必须写在第一个参数
        return [b for b in self.content if isinstance(b, ImageBlock)]  # 返回结果并结束当前函数；没有值就返回 None

    def copy(self) -> "Message":  # 定义函数 copy：self 相当于 Java 的 this，必须写在第一个参数
        return message_from_dict(message_to_dict(self))  # 返回结果并结束当前函数；没有值就返回 None


def user_message(content: str | list[Block]) -> Message:  # 定义函数 user_message：self 相当于 Java 的 this，必须写在第一个参数
    if isinstance(content, str):  # 条件判断：条件成立才执行下面缩进的代码
        return Message("user", [TextBlock(content)])  # 返回结果并结束当前函数；没有值就返回 None
    return Message("user", list(content))  # 返回结果并结束当前函数；没有值就返回 None


def assistant_message(content: str | list[Block]) -> Message:  # 定义函数 assistant_message：self 相当于 Java 的 this，必须写在第一个参数
    if isinstance(content, str):  # 条件判断：条件成立才执行下面缩进的代码
        return Message("assistant", [TextBlock(content)])  # 返回结果并结束当前函数；没有值就返回 None
    return Message("assistant", list(content))  # 返回结果并结束当前函数；没有值就返回 None


def tool_result_message(results: Iterable[ToolResultBlock]) -> Message:  # 定义函数 tool_result_message：self 相当于 Java 的 this，必须写在第一个参数
    return Message("user", list(results))  # 返回结果并结束当前函数；没有值就返回 None


# --------------------------------------------------------------------------
# usage
# --------------------------------------------------------------------------
@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class Usage:  # 定义类 Usage
    input_tokens: int = 0  # 给变量 input_tokens 赋值；冒号后面是类型提示，不强制检查
    output_tokens: int = 0  # 给变量 output_tokens 赋值；冒号后面是类型提示，不强制检查
    cache_creation_input_tokens: int = 0  # 给变量 cache_creation_input_tokens 赋值；冒号后面是类型提示，不强制检查
    cache_read_input_tokens: int = 0  # 给变量 cache_read_input_tokens 赋值；冒号后面是类型提示，不强制检查

    def add(self, other: "Usage") -> "Usage":  # 定义函数 add：self 相当于 Java 的 this，必须写在第一个参数
        return Usage(  # 返回结果并结束当前函数；没有值就返回 None
            input_tokens=self.input_tokens + other.input_tokens,  # 给变量 input_tokens 赋值；冒号后面是类型提示，不强制检查
            output_tokens=self.output_tokens + other.output_tokens,  # 给变量 output_tokens 赋值；冒号后面是类型提示，不强制检查
            cache_creation_input_tokens=self.cache_creation_input_tokens  # 给变量 cache_creation_input_tokens 赋值；冒号后面是类型提示，不强制检查
            + other.cache_creation_input_tokens,  # 执行一行 Python 代码
            cache_read_input_tokens=self.cache_read_input_tokens  # 给变量 cache_read_input_tokens 赋值；冒号后面是类型提示，不强制检查
            + other.cache_read_input_tokens,  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def prompt_tokens(self) -> int:  # 定义函数 prompt_tokens：self 相当于 Java 的 this，必须写在第一个参数
        return (  # 返回结果并结束当前函数；没有值就返回 None
            self.input_tokens  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            + self.cache_creation_input_tokens  # 执行一行 Python 代码
            + self.cache_read_input_tokens  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def total_tokens(self) -> int:  # 定义函数 total_tokens：self 相当于 Java 的 this，必须写在第一个参数
        return self.prompt_tokens + self.output_tokens  # 返回结果并结束当前函数；没有值就返回 None

    def to_dict(self) -> dict[str, int]:  # 定义函数 to_dict：self 相当于 Java 的 this，必须写在第一个参数
        return {  # 返回结果并结束当前函数；没有值就返回 None
            "input_tokens": self.input_tokens,  # 执行一行 Python 代码
            "output_tokens": self.output_tokens,  # 执行一行 Python 代码
            "cache_creation_input_tokens": self.cache_creation_input_tokens,  # 执行一行 Python 代码
            "cache_read_input_tokens": self.cache_read_input_tokens,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def from_dict(data: dict[str, Any] | None) -> "Usage":  # 定义函数 from_dict：self 相当于 Java 的 this，必须写在第一个参数
        data = data or {}  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
        return Usage(  # 返回结果并结束当前函数；没有值就返回 None
            int(data.get("input_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
            int(data.get("output_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
            int(data.get("cache_creation_input_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
            int(data.get("cache_read_input_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


# --------------------------------------------------------------------------
# (de)serialisation
# --------------------------------------------------------------------------
def block_to_dict(block: Block) -> dict[str, Any]:  # 定义函数 block_to_dict：self 相当于 Java 的 this，必须写在第一个参数
    if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
        return {"type": "text", "text": block.text}  # 返回结果并结束当前函数；没有值就返回 None
    if isinstance(block, ThinkingBlock):  # 条件判断：条件成立才执行下面缩进的代码
        out = {"type": "thinking", "thinking": block.thinking}  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
        if block.signature:  # 条件判断：条件成立才执行下面缩进的代码
            out["signature"] = block.signature  # 执行一行 Python 代码
        return out  # 返回结果并结束当前函数；没有值就返回 None
    if isinstance(block, ToolUseBlock):  # 条件判断：条件成立才执行下面缩进的代码
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}  # 返回结果并结束当前函数；没有值就返回 None
    if isinstance(block, ToolResultBlock):  # 条件判断：条件成立才执行下面缩进的代码
        content = block.content  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        if isinstance(content, list):  # 条件判断：条件成立才执行下面缩进的代码
            content = [block_to_dict(b) for b in content]  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        return {  # 返回结果并结束当前函数；没有值就返回 None
            "type": "tool_result",  # 执行一行 Python 代码
            "tool_use_id": block.tool_use_id,  # 执行一行 Python 代码
            "content": content,  # 执行一行 Python 代码
            "is_error": block.is_error,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if isinstance(block, ImageBlock):  # 条件判断：条件成立才执行下面缩进的代码
        out: dict[str, Any] = {  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
            "type": "image",  # 执行一行 Python 代码
            "source": {"type": "base64", "media_type": block.media_type, "data": block.data},  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        # 文件名是 UI 用的元数据，有就一起存，恢复会话后还能显示出来。
        if block.filename:  # 条件判断：条件成立才执行下面缩进的代码
            out["filename"] = block.filename  # 执行一行 Python 代码
        return out  # 返回结果并结束当前函数；没有值就返回 None
    raise TypeError(f"unknown block {block!r}")  # 主动抛出异常，交给上层 except 处理


def block_from_dict(data: dict[str, Any]) -> Block:  # 定义函数 block_from_dict：self 相当于 Java 的 this，必须写在第一个参数
    kind = data.get("type")  # 安全读取字典的值：键不存在时返回默认值而不报错
    if kind == "text":  # 条件判断：条件成立才执行下面缩进的代码
        return TextBlock(data.get("text", ""))  # 返回结果并结束当前函数；没有值就返回 None
    if kind == "thinking":  # 条件判断：条件成立才执行下面缩进的代码
        return ThinkingBlock(data.get("thinking", ""), data.get("signature"))  # 返回结果并结束当前函数；没有值就返回 None
    if kind == "tool_use":  # 条件判断：条件成立才执行下面缩进的代码
        return ToolUseBlock(  # 返回结果并结束当前函数；没有值就返回 None
            id=data.get("id") or f"toolu_{uuid.uuid4().hex[:16]}",  # 安全读取字典的值：键不存在时返回默认值而不报错
            name=data.get("name", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            input=data.get("input") or {},  # 安全读取字典的值：键不存在时返回默认值而不报错
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if kind == "tool_result":  # 条件判断：条件成立才执行下面缩进的代码
        content = data.get("content", "")  # 安全读取字典的值：键不存在时返回默认值而不报错
        if isinstance(content, list):  # 条件判断：条件成立才执行下面缩进的代码
            content = [block_from_dict(b) for b in content]  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
        return ToolResultBlock(  # 返回结果并结束当前函数；没有值就返回 None
            tool_use_id=data.get("tool_use_id", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            content=content,  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
            is_error=bool(data.get("is_error")),  # 安全读取字典的值：键不存在时返回默认值而不报错
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if kind == "image":  # 条件判断：条件成立才执行下面缩进的代码
        source = data.get("source") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
        return ImageBlock(  # 返回结果并结束当前函数；没有值就返回 None
            source.get("media_type", "image/png"),  # 安全读取字典的值：键不存在时返回默认值而不报错
            source.get("data", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            filename=data.get("filename"),  # 安全读取字典的值：键不存在时返回默认值而不报错
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if kind == "image_url":  # tolerated for imported transcripts
        return TextBlock("[image]")  # 返回结果并结束当前函数；没有值就返回 None
    return TextBlock(str(data))  # 返回结果并结束当前函数；没有值就返回 None


def message_to_dict(message: Message) -> dict[str, Any]:  # 定义函数 message_to_dict：self 相当于 Java 的 this，必须写在第一个参数
    return {"role": message.role, "content": [block_to_dict(b) for b in message.content]}  # 返回结果并结束当前函数；没有值就返回 None


def message_from_dict(data: dict[str, Any]) -> Message:  # 定义函数 message_from_dict：self 相当于 Java 的 this，必须写在第一个参数
    return Message(  # 返回结果并结束当前函数；没有值就返回 None
        role=data.get("role", "user"),  # 安全读取字典的值：键不存在时返回默认值而不报错
        content=[block_from_dict(b) for b in (data.get("content") or [])],  # 安全读取字典的值：键不存在时返回默认值而不报错
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def extract_text(content: str | list[Block]) -> str:  # 定义函数 extract_text：self 相当于 Java 的 this，必须写在第一个参数
    if isinstance(content, str):  # 条件判断：条件成立才执行下面缩进的代码
        return content  # 返回结果并结束当前函数；没有值就返回 None
    parts: list[str] = []  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    for block in content:  # 循环遍历：依次取出序列里的每个元素
        if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
            parts.append(block.text)  # 往列表末尾追加一个元素
        elif isinstance(block, ToolResultBlock):  # 否则如果：前面条件都不成立时，再判断这个条件
            if isinstance(block.content, str):  # 条件判断：条件成立才执行下面缩进的代码
                parts.append(block.content)  # 往列表末尾追加一个元素
            else:  # 否则：上面条件都不成立时执行这里
                parts.append(extract_text(block.content))  # 往列表末尾追加一个元素
    return "\n".join(p for p in parts if p)  # 返回结果并结束当前函数；没有值就返回 None
