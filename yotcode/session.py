"""会话持久化：JSONL 事件日志 + 单独的 meta.json 侧车文件。

每个会话位于 ~/.yotcode/projects/<cwd-slug>/<session-id>.jsonl，
一行一个 JSON 事件，便于追加写入和崩溃后恢复：
  {"type":"message", "message": {...}}   一条完整消息
  {"type":"todos",   "todos": [...]}     待办列表快照
  {"type":"usage",   "usage": {...}}     单轮 token / 成本
  {"type":"model",   ...}                切换模型
  {"type":"reset",   "reason": "clear"}  清空对话（/clear 或压缩）
  {"type":"compaction", "summary": ...}  压缩摘要

加载时按顺序重放事件，遇到 reset 就清空之前的内容；这样 /clear 和
/compact 都不需要重写整个文件。导出的 Markdown 见 export_markdown()。

小白导读：
  会话不是把整个聊天记录反复覆盖写，而是像记账本一样“只往后追加一行”。
  每条消息、每次切换模型、每次压缩都是一个事件。恢复会话时从头读一遍事件，
  遇到 reset 就把之前的内容扔掉。这样程序崩溃也不容易写坏文件。

Java 背景速览（本文件常见写法）
--------------------------------
* ``dataclass`` + ``field(default_factory=list)``：自动构造器 + 每个实例独立的列表，
  类似 Java 的 POJO 并在构造器里 new ArrayList<>()。
* ``json.dumps(obj, ensure_ascii=False)``：把对象序列化成 JSON 字符串；
  ensure_ascii=False 让中文原样输出而不是变成 \\uXXXX。
* ``with open(path, "a", encoding="utf-8") as fh:``：追加模式打开文件，
  离开 with 自动关闭；Java 里是 Files.writeString(..., APPEND)。
* ``for line in text.splitlines():``：逐行处理；Java 里用 BufferedReader.readLine()。
* ``dict.get("key", 默认值)``：安全取 Map 值，避免 KeyNotFound。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
import uuid  # 导入 uuid 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .types import Message, Usage, message_from_dict, message_to_dict  # 从指定模块导入名称（相对导入时点号表示当前包）
from .utils import read_text  # 从指定模块导入名称（相对导入时点号表示当前包）


def _new_id() -> str:  # 定义函数 _new_id：self 相当于 Java 的 this，必须写在第一个参数
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]  # 返回结果并结束当前函数；没有值就返回 None


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class SessionMeta:  # 定义类 SessionMeta
    id: str  # 执行一行 Python 代码
    title: str = ""  # 给变量 title 赋值；冒号后面是类型提示，不强制检查
    cwd: str = ""  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
    model: str = ""  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
    provider: str = ""  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
    created: float = field(default_factory=time.time)  # 给变量 created 赋值；冒号后面是类型提示，不强制检查
    updated: float = field(default_factory=time.time)  # 给变量 updated 赋值；冒号后面是类型提示，不强制检查
    turns: int = 0  # 给变量 turns 赋值；冒号后面是类型提示，不强制检查
    cost: float = 0.0  # 给变量 cost 赋值；冒号后面是类型提示，不强制检查
    input_tokens: int = 0  # 给变量 input_tokens 赋值；冒号后面是类型提示，不强制检查
    output_tokens: int = 0  # 给变量 output_tokens 赋值；冒号后面是类型提示，不强制检查

    def to_dict(self) -> dict[str, Any]:  # 定义函数 to_dict：self 相当于 Java 的 this，必须写在第一个参数
        return {  # 返回结果并结束当前函数；没有值就返回 None
            "id": self.id, "title": self.title, "cwd": self.cwd,  # 执行一行 Python 代码
            "model": self.model, "provider": self.provider,  # 执行一行 Python 代码
            "created": self.created, "updated": self.updated,  # 执行一行 Python 代码
            "turns": self.turns, "cost": self.cost,  # 执行一行 Python 代码
            "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def from_dict(data: dict[str, Any]) -> "SessionMeta":  # 定义函数 from_dict：self 相当于 Java 的 this，必须写在第一个参数
        return SessionMeta(  # 返回结果并结束当前函数；没有值就返回 None
            id=data.get("id") or _new_id(),  # 安全读取字典的值：键不存在时返回默认值而不报错
            title=data.get("title") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
            cwd=data.get("cwd") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
            model=data.get("model") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
            provider=data.get("provider") or "",  # 安全读取字典的值：键不存在时返回默认值而不报错
            created=float(data.get("created") or time.time()),  # 安全读取字典的值：键不存在时返回默认值而不报错
            updated=float(data.get("updated") or time.time()),  # 安全读取字典的值：键不存在时返回默认值而不报错
            turns=int(data.get("turns") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
            cost=float(data.get("cost") or 0.0),  # 安全读取字典的值：键不存在时返回默认值而不报错
            input_tokens=int(data.get("input_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
            output_tokens=int(data.get("output_tokens") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class Session:  # 定义类 Session
    def __init__(self, directory: Path, meta: SessionMeta,  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
                 messages: list[Message] | None = None,  # 给变量 messages 赋值；冒号后面是类型提示，不强制检查
                 todos: list[dict[str, Any]] | None = None,  # 给变量 todos 赋值；冒号后面是类型提示，不强制检查
                 total_usage: Usage | None = None, persist: bool = True) -> None:  # 给变量 total_usage 赋值；冒号后面是类型提示，不强制检查
        self.directory = directory  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta = meta  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.messages: list[Message] = messages or []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.todos: list[dict[str, Any]] = todos or []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.total_usage = total_usage or Usage()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.total_cost = meta.cost  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.persist = persist  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.path = directory / f"{meta.id}.jsonl"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        self._meta_path = directory / f"{meta.id}.meta.json"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        self._dirty = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    # -- creation / loading ------------------------------------------------
    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def create(directory: Path, cwd: Path, model: str, provider: str) -> "Session":  # 定义函数 create：self 相当于 Java 的 this，必须写在第一个参数
        directory.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
        meta = SessionMeta(id=_new_id(), cwd=str(cwd), model=model, provider=provider)  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
        session = Session(directory, meta)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
        session._write_meta()  # 执行一行 Python 代码
        return session  # 返回结果并结束当前函数；没有值就返回 None

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def memory(cwd: Path, model: str, provider: str) -> "Session":  # 定义函数 memory：self 相当于 Java 的 this，必须写在第一个参数
        meta = SessionMeta(id="sub-" + _new_id(), cwd=str(cwd),  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
                          model=model, provider=provider)  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
        return Session(Path(cwd), meta, persist=False)  # 返回结果并结束当前函数；没有值就返回 None

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def load(directory: Path, session_id: str) -> "Session | None":  # 定义函数 load：self 相当于 Java 的 this，必须写在第一个参数
        path = directory / f"{session_id}.jsonl"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        meta_path = directory / f"{session_id}.meta.json"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        meta = SessionMeta(id=session_id)  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
        if meta_path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                meta = SessionMeta.from_dict(json.loads(read_text(meta_path)[0]))  # 把 JSON 字符串解析成 Python 字典/列表
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整
        messages: list[Message] = []  # 给变量 messages 赋值；冒号后面是类型提示，不强制检查
        todos: list[dict[str, Any]] = []  # 给变量 todos 赋值；冒号后面是类型提示，不强制检查
        usage = Usage()  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
        cost = 0.0  # 给变量 cost 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            text, _, _ = read_text(path)  # 执行一行 Python 代码
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            text = ""  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
        for line in text.splitlines():  # 循环遍历：依次取出序列里的每个元素
            line = line.strip()  # 给变量 line 赋值；冒号后面是类型提示，不强制检查
            if not line:  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                event = json.loads(line)  # 把 JSON 字符串解析成 Python 字典/列表
            except json.JSONDecodeError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            kind = event.get("type")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if kind == "message":  # 条件判断：条件成立才执行下面缩进的代码
                try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                    messages.append(message_from_dict(event["message"]))  # 往列表末尾追加一个元素
                except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            elif kind == "reset":  # 否则如果：前面条件都不成立时，再判断这个条件
                messages = []  # 给变量 messages 赋值；冒号后面是类型提示，不强制检查
                if event.get("reason") == "clear":  # 条件判断：条件成立才执行下面缩进的代码
                    todos = []  # 给变量 todos 赋值；冒号后面是类型提示，不强制检查
                    usage = Usage()  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
                    cost = 0.0  # 给变量 cost 赋值；冒号后面是类型提示，不强制检查
            elif kind == "todos":  # 否则如果：前面条件都不成立时，再判断这个条件
                todos = event.get("todos") or []  # 安全读取字典的值：键不存在时返回默认值而不报错
            elif kind == "usage":  # 否则如果：前面条件都不成立时，再判断这个条件
                usage = usage.add(Usage.from_dict(event.get("usage")))  # 安全读取字典的值：键不存在时返回默认值而不报错
                cost += float(event.get("cost") or 0.0)  # 安全读取字典的值：键不存在时返回默认值而不报错
        session = Session(directory, meta, messages, todos, usage)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
        session.total_cost = cost  # 执行一行 Python 代码
        return session  # 返回结果并结束当前函数；没有值就返回 None

    @staticmethod  # 装饰器：给下面的函数或类附加框架行为（类似 Java 注解）
    def list_sessions(directory: Path) -> list[SessionMeta]:  # 定义函数 list_sessions：self 相当于 Java 的 this，必须写在第一个参数
        if not directory.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            return []  # 返回结果并结束当前函数；没有值就返回 None
        metas: list[SessionMeta] = []  # 给变量 metas 赋值；冒号后面是类型提示，不强制检查
        for path in directory.glob("*.meta.json"):  # 循环遍历：依次取出序列里的每个元素
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                metas.append(SessionMeta.from_dict(json.loads(read_text(path)[0])))  # 把 JSON 字符串解析成 Python 字典/列表
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        metas.sort(key=lambda m: m.updated, reverse=True)  # 执行一行 Python 代码
        return metas  # 返回结果并结束当前函数；没有值就返回 None

    # -- writing -----------------------------------------------------------
    def _append(self, event: dict[str, Any]) -> None:  # 定义函数 _append：self 相当于 Java 的 this，必须写在第一个参数
        if not self.persist:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        self.directory.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
        event.setdefault("ts", time.time())  # 执行一行 Python 代码
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")  # 把 Python 对象序列化成 JSON 字符串

    def _write_meta(self) -> None:  # 定义函数 _write_meta：self 相当于 Java 的 this，必须写在第一个参数
        if not self.persist:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        self.directory.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
        self.meta.updated = time.time()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        with open(self._meta_path, "w", encoding="utf-8", newline="\n") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
            fh.write(json.dumps(self.meta.to_dict(), ensure_ascii=False, indent=2))  # 把 Python 对象序列化成 JSON 字符串

    def append_message(self, message: Message) -> None:  # 定义函数 append_message：self 相当于 Java 的 this，必须写在第一个参数
        self.messages.append(message)  # 往列表末尾追加一个元素
        self._append({"type": "message", "message": message_to_dict(message)})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if message.role == "assistant":  # 条件判断：条件成立才执行下面缩进的代码
            self.meta.turns += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if not self.meta.title and message.role == "user":  # 条件判断：条件成立才执行下面缩进的代码
            text = message.text().strip().replace("\n", " ")  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
            if text and not text.startswith("/"):  # 条件判断：条件成立才执行下面缩进的代码
                self.meta.title = text[:70]  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._write_meta()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_todos(self, todos: list[dict[str, Any]]) -> None:  # 定义函数 set_todos：self 相当于 Java 的 this，必须写在第一个参数
        self.todos = todos  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._append({"type": "todos", "todos": todos})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._write_meta()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def add_usage(self, usage: Usage, cost: float) -> None:  # 定义函数 add_usage：self 相当于 Java 的 this，必须写在第一个参数
        self.total_usage = self.total_usage.add(usage)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.total_cost += cost  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.cost = self.total_cost  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.input_tokens = self.total_usage.prompt_tokens  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.output_tokens = self.total_usage.output_tokens  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._append({"type": "usage", "usage": usage.to_dict(), "cost": cost})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._write_meta()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def set_model(self, model: str, provider: str) -> None:  # 定义函数 set_model：self 相当于 Java 的 this，必须写在第一个参数
        self.meta.model = model  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.provider = provider  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._append({"type": "model", "model": model, "provider": provider})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._write_meta()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def update_title(self, title: str) -> None:  # 定义函数 update_title：self 相当于 Java 的 this，必须写在第一个参数
        self.meta.title = title[:90]  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._write_meta()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def reset(self, reason: str = "clear") -> None:  # 定义函数 reset：self 相当于 Java 的 this，必须写在第一个参数
        """Forget the conversation (used by /clear) and persist the reset."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        self.messages.clear()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.todos = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.total_usage = Usage()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.total_cost = 0.0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.turns = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.cost = 0.0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.input_tokens = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.meta.output_tokens = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._append({"type": "reset", "reason": reason})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._append({"type": "todos", "todos": []})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._write_meta()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def replace_messages(self, messages: list[Message], summary: str) -> None:  # 定义函数 replace_messages：self 相当于 Java 的 this，必须写在第一个参数
        """Used by /compact: keep a marker plus the surviving messages."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        self._append({"type": "compaction", "summary": summary, "kept": len(messages)})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._append({"type": "reset", "reason": "compaction", "messages": len(messages)})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        for message in messages:  # 循环遍历：依次取出序列里的每个元素
            self._append({"type": "message", "message": message_to_dict(message)})  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._write_meta()  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def export_markdown(self) -> str:  # 定义函数 export_markdown：self 相当于 Java 的 this，必须写在第一个参数
        lines = [f"# YotCode session {self.meta.id}", ""]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if self.meta.title:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append(f"**{self.meta.title}**")  # 往列表末尾追加一个元素
        lines.append(f"- cwd: `{self.meta.cwd}`")  # 往列表末尾追加一个元素
        lines.append(f"- model: `{self.meta.model}`")  # 往列表末尾追加一个元素
        lines.append(f"- created: {time.strftime('%Y-%m-%d %H:%M', time.localtime(self.meta.created))}")  # 往列表末尾追加一个元素
        lines.append("")  # 往列表末尾追加一个元素
        for message in self.messages:  # 循环遍历：依次取出序列里的每个元素
            if message.role == "user":  # 条件判断：条件成立才执行下面缩进的代码
                texts = [b for b in message.content if getattr(b, "type", "") == "text"]  # 给变量 texts 赋值；冒号后面是类型提示，不强制检查
                if texts:  # 条件判断：条件成立才执行下面缩进的代码
                    lines.append("## ❯ User")  # 往列表末尾追加一个元素
                    lines.append("\n".join(b.text for b in texts))  # 往列表末尾追加一个元素
                    lines.append("")  # 往列表末尾追加一个元素
            else:  # 否则：上面条件都不成立时执行这里
                texts = [b for b in message.content if getattr(b, "type", "") == "text"]  # 给变量 texts 赋值；冒号后面是类型提示，不强制检查
                tools = [b for b in message.content if getattr(b, "type", "") == "tool_use"]  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
                if texts:  # 条件判断：条件成立才执行下面缩进的代码
                    lines.append("## ✻ Assistant")  # 往列表末尾追加一个元素
                    lines.append("\n".join(b.text for b in texts))  # 往列表末尾追加一个元素
                    lines.append("")  # 往列表末尾追加一个元素
                for tool in tools:  # 循环遍历：依次取出序列里的每个元素
                    lines.append(f"<sub>🔧 `{tool.name}` {json.dumps(tool.input, ensure_ascii=False)[:300]}</sub>")  # 把 Python 对象序列化成 JSON 字符串
        return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None
