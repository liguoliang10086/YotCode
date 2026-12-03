"""检查点（Checkpoint）：AI 改文件之前先留个后路，出问题能一键回退。

为什么需要：AI 编程助手最让人抓狂的场景就是"它把你的代码改坏了"。
本模块的思路很简单——**任何会改文件的操作执行前，先把原文件内容存一份**，
之后用 `/revert` 就能把文件恢复成改之前的样子。

存哪儿（都在项目里，不污染用户主目录）：

    <项目>/.yotcode/checkpoints/<会话ID>/<检查点ID>/
        meta.json      元信息：时间、哪个工具改的、涉及哪些文件
        blobs/0.txt    每个文件改之前的内容（0、1、2…对应 meta 里的 blob 序号）

按会话分目录，是因为检查点应该只回退"这次会话里改的东西"，
不会误伤你之前就有的工作。

恢复语义：
  - 文件改之前就存在 → 把旧内容写回去；
  - 文件改之前不存在（是这次新建的）→ 直接删掉。

保留策略：每个会话默认最多留 50 个检查点，超出的从旧到新删掉，
免得磁盘无限膨胀。

Java 背景速览（本文件常见写法）
--------------------------------
* ``Path.glob("*/meta.json")``：按通配符找文件，类似 Java 的 Files.walk + filter。
* ``sorted(items, key=lambda p: p.stat().st_mtime, reverse=True)``：
  按修改时间倒序排列。``lambda`` 是匿名函数，Java 里用 ``p -> p.stat().st_mtime``。
* ``json.dump(obj, fh, ensure_ascii=False, indent=2)``：把 dict 写成格式化 JSON 文件。
* ``shutil.copy2(src, dst)``：复制文件并保留元数据，类似 Java 的 Files.copy(..., COPY_ATTRIBUTES)。
* ``uuid.uuid4().hex``：生成随机 ID 的十六进制字符串，类似 Java 的 UUID.randomUUID().toString()
  但去掉了横线。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
import uuid  # 导入 uuid 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from .utils import read_text, write_text  # 从指定模块导入名称（相对导入时点号表示当前包）

# 每个会话最多保留多少个检查点
MAX_CHECKPOINTS_PER_SESSION = 50  # 给变量 MAX_CHECKPOINTS_PER_SESSION 赋值；冒号后面是类型提示，不强制检查
# 单个文件快照的上限（10MB），超了就只记个标记不存内容
MAX_BLOB_BYTES = 10 * 1024 * 1024  # 给变量 MAX_BLOB_BYTES 赋值；冒号后面是类型提示，不强制检查


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class FileSnapshot:  # 定义类 FileSnapshot
    """一个文件的改前状态。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    path: str          # 绝对路径（存成字符串，方便跨平台序列化）
    existed: bool      # 改之前这个文件存在吗
    blob: str = ""     # 内容在 blobs/ 下的文件名；为空表示没存内容
    truncated: bool = False  # 文件太大，只记了标记没存内容


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class Checkpoint:  # 定义类 Checkpoint
    """一次改动的快照。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    id: str  # 执行一行 Python 代码
    session_id: str  # 执行一行 Python 代码
    created_at: float  # 执行一行 Python 代码
    tool: str  # 执行一行 Python 代码
    note: str = ""  # 给变量 note 赋值；冒号后面是类型提示，不强制检查
    files: list[FileSnapshot] = field(default_factory=list)  # 给变量 files 赋值；冒号后面是类型提示，不强制检查

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def time_text(self) -> str:  # 定义函数 time_text：self 相当于 Java 的 this，必须写在第一个参数
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.created_at))  # 返回结果并结束当前函数；没有值就返回 None

    def summary(self) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        """一行摘要，给 `/checkpoints` 列表用。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        names = ", ".join(Path(f.path).name for f in self.files[:3])  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        if len(self.files) > 3:  # 条件判断：条件成立才执行下面缩进的代码
            names += f" 等 {len(self.files)} 个文件"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return f"{self.id}  {self.time_text}  {self.tool}  {names}"  # 返回结果并结束当前函数；没有值就返回 None


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class RestoreResult:  # 定义类 RestoreResult
    """恢复结果，告诉用户到底动了哪些文件。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    ok: bool = True  # 给变量 ok 赋值；冒号后面是类型提示，不强制检查
    restored: list[str] = field(default_factory=list)  # 写回旧内容的文件
    deleted: list[str] = field(default_factory=list)    # 删掉的新建文件
    failed: list[tuple[str, str]] = field(default_factory=list)  # (路径, 原因)

    def report(self) -> str:  # 定义函数 report：self 相当于 Java 的 this，必须写在第一个参数
        if not self.ok and not self.restored and not self.deleted:  # 条件判断：条件成立才执行下面缩进的代码
            return "没有需要恢复的文件。"  # 返回结果并结束当前函数；没有值就返回 None
        lines = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        if self.restored:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append("已恢复（写回改前内容）：")  # 往列表末尾追加一个元素
            lines += [f"  - {p}" for p in self.restored]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if self.deleted:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append("已删除（改之前不存在）：")  # 往列表末尾追加一个元素
            lines += [f"  - {p}" for p in self.deleted]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        if self.failed:  # 条件判断：条件成立才执行下面缩进的代码
            lines.append("恢复失败：")  # 往列表末尾追加一个元素
            lines += [f"  - {p}：{why}" for p, why in self.failed]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None


class CheckpointStore:  # 定义类 CheckpointStore
    """检查点仓库：负责存、列、恢复。

    目录结构见本模块顶部说明。所有写盘操作都做了异常保护——
    快照失败绝不能把主流程带崩（快照只是"保险"，不是必需品）。
    """

    def __init__(self, project_dir: Path) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        # project_dir 一般是 <项目>/.yotcode
        self.root = Path(project_dir) / "checkpoints"  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径

    # -- 内部工具 ---------------------------------------------------------
    def _session_dir(self, session_id: str) -> Path:  # 定义函数 _session_dir：self 相当于 Java 的 this，必须写在第一个参数
        # 会话 id 里可能有路径分隔符之类的字符，净化一下
        safe = "".join(c for c in session_id if c.isalnum() or c in "-_") or "default"  # 给变量 safe 赋值；冒号后面是类型提示，不强制检查
        return self.root / safe  # 返回结果并结束当前函数；没有值就返回 None

    def _checkpoint_dir(self, session_id: str, checkpoint_id: str) -> Path:  # 定义函数 _checkpoint_dir：self 相当于 Java 的 this，必须写在第一个参数
        return self._session_dir(session_id) / checkpoint_id  # 返回结果并结束当前函数；没有值就返回 None

    # -- 保存 --------------------------------------------------------------
    def save(self, *, session_id: str, tool: str, paths: list[Path],  # 定义函数 save：self 相当于 Java 的 this，必须写在第一个参数
             note: str = "") -> Checkpoint | None:  # 给变量 note 赋值；冒号后面是类型提示，不强制检查
        """在改动发生**之前**调用，把这些文件的当前内容存下来。

        返回 None 表示快照没成功（调用方应该忽略，不要因此中断工具执行）。
        """
        if not paths:  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        checkpoint_id = uuid.uuid4().hex[:12]  # 给变量 checkpoint_id 赋值；冒号后面是类型提示，不强制检查
        directory = self._checkpoint_dir(session_id, checkpoint_id)  # 给变量 directory 赋值；冒号后面是类型提示，不强制检查
        blobs_dir = directory / "blobs"  # 给变量 blobs_dir 赋值；冒号后面是类型提示，不强制检查
        files: list[FileSnapshot] = []  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            blobs_dir.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
            for index, path in enumerate(paths):  # 循环遍历：依次取出序列里的每个元素
                path = Path(path)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
                existed = path.is_file()  # 给变量 existed 赋值；冒号后面是类型提示，不强制检查
                snapshot = FileSnapshot(path=str(path), existed=existed)  # 给变量 snapshot 赋值；冒号后面是类型提示，不强制检查
                if existed:  # 条件判断：条件成立才执行下面缩进的代码
                    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                        size = path.stat().st_size  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
                    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                        size = 0  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
                    if size > MAX_BLOB_BYTES:  # 条件判断：条件成立才执行下面缩进的代码
                        # 文件太大了，只记个标记，恢复时跳过它
                        snapshot.truncated = True  # 执行一行 Python 代码
                    else:  # 否则：上面条件都不成立时执行这里
                        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                            content, _, _ = read_text(path)  # 执行一行 Python 代码
                        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                            content = ""  # 给变量 content 赋值；冒号后面是类型提示，不强制检查
                        blob_name = f"{index}.txt"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                        write_text(blobs_dir / blob_name, content)  # 执行一行 Python 代码
                        snapshot.blob = blob_name  # 执行一行 Python 代码
                files.append(snapshot)  # 往列表末尾追加一个元素
            meta = {  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
                "id": checkpoint_id,  # 执行一行 Python 代码
                "session_id": session_id,  # 执行一行 Python 代码
                "created_at": time.time(),  # 执行一行 Python 代码
                "tool": tool,  # 执行一行 Python 代码
                "note": note,  # 执行一行 Python 代码
                "files": [  # 执行一行 Python 代码
                    {  # 执行一行 Python 代码
                        "path": f.path,  # 执行一行 Python 代码
                        "existed": f.existed,  # 执行一行 Python 代码
                        "blob": f.blob,  # 执行一行 Python 代码
                        "truncated": f.truncated,  # 执行一行 Python 代码
                    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                    for f in files  # 循环遍历：依次取出序列里的每个元素
                ],  # 执行一行 Python 代码
            }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            write_text(directory / "meta.json",  # 执行一行 Python 代码
                       json.dumps(meta, ensure_ascii=False, indent=2))  # 把 Python 对象序列化成 JSON 字符串
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            # 快照是保险，保险本身出问题不能影响主流程
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                shutil.rmtree(directory, ignore_errors=True)  # 执行一行 Python 代码
            except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整
            return None  # 返回结果并结束当前函数；没有值就返回 None
        self.prune(session_id)  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        return Checkpoint(  # 返回结果并结束当前函数；没有值就返回 None
            id=checkpoint_id,  # 给变量 id 赋值；冒号后面是类型提示，不强制检查
            session_id=session_id,  # 给变量 session_id 赋值；冒号后面是类型提示，不强制检查
            created_at=meta["created_at"],  # 给变量 created_at 赋值；冒号后面是类型提示，不强制检查
            tool=tool,  # 给变量 tool 赋值；冒号后面是类型提示，不强制检查
            note=note,  # 给变量 note 赋值；冒号后面是类型提示，不强制检查
            files=files,  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    # -- 读取 --------------------------------------------------------------
    def list(self, session_id: str | None = None) -> list[Checkpoint]:  # 定义函数 list：self 相当于 Java 的 this，必须写在第一个参数
        """列出检查点，新的在前。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        directories = (  # 给变量 directories 赋值；冒号后面是类型提示，不强制检查
            [self._session_dir(session_id)] if session_id  # 执行一行 Python 代码
            else (sorted(self.root.iterdir()) if self.root.is_dir() else [])  # 否则：上面条件都不成立时执行这里
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        result: list[Checkpoint] = []  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        for session_dir in directories:  # 循环遍历：依次取出序列里的每个元素
            if not session_dir.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            for meta_path in session_dir.glob("*/meta.json"):  # 循环遍历：依次取出序列里的每个元素
                checkpoint = self._read_meta(meta_path)  # 给变量 checkpoint 赋值；冒号后面是类型提示，不强制检查
                if checkpoint is not None:  # 条件判断：条件成立才执行下面缩进的代码
                    result.append(checkpoint)  # 往列表末尾追加一个元素
        result.sort(key=lambda c: c.created_at, reverse=True)  # 执行一行 Python 代码
        return result  # 返回结果并结束当前函数；没有值就返回 None

    def _read_meta(self, meta_path: Path) -> Checkpoint | None:  # 定义函数 _read_meta：self 相当于 Java 的 this，必须写在第一个参数
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            data = json.loads(meta_path.read_text(encoding="utf-8"))  # 把 JSON 字符串解析成 Python 字典/列表
        except (OSError, ValueError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            return None  # 返回结果并结束当前函数；没有值就返回 None
        files = [  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
            FileSnapshot(  # 执行一行 Python 代码
                path=str(item.get("path") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                existed=bool(item.get("existed")),  # 安全读取字典的值：键不存在时返回默认值而不报错
                blob=str(item.get("blob") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                truncated=bool(item.get("truncated")),  # 安全读取字典的值：键不存在时返回默认值而不报错
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            for item in data.get("files") or []  # 循环遍历：依次取出序列里的每个元素
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        return Checkpoint(  # 返回结果并结束当前函数；没有值就返回 None
            id=str(data.get("id") or meta_path.parent.name),  # 安全读取字典的值：键不存在时返回默认值而不报错
            session_id=str(data.get("session_id") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            created_at=float(data.get("created_at") or 0),  # 安全读取字典的值：键不存在时返回默认值而不报错
            tool=str(data.get("tool") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            note=str(data.get("note") or ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            files=files,  # 给变量 files 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def get(self, checkpoint_id: str, session_id: str | None = None) -> Checkpoint | None:  # 定义函数 get：self 相当于 Java 的 this，必须写在第一个参数
        """按 id 找检查点。给了 session_id 就只在该会话里找。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        if session_id:  # 条件判断：条件成立才执行下面缩进的代码
            meta = self._checkpoint_dir(session_id, checkpoint_id) / "meta.json"  # 给变量 meta 赋值；冒号后面是类型提示，不强制检查
            if meta.is_file():  # 条件判断：条件成立才执行下面缩进的代码
                return self._read_meta(meta)  # 返回结果并结束当前函数；没有值就返回 None
            return None  # 返回结果并结束当前函数；没有值就返回 None
        for checkpoint in self.list():  # 循环遍历：依次取出序列里的每个元素
            if checkpoint.id == checkpoint_id:  # 条件判断：条件成立才执行下面缩进的代码
                return checkpoint  # 返回结果并结束当前函数；没有值就返回 None
        return None  # 返回结果并结束当前函数；没有值就返回 None

    # -- 恢复 --------------------------------------------------------------
    def restore(self, checkpoint_id: str, session_id: str | None = None) -> RestoreResult:  # 定义函数 restore：self 相当于 Java 的 this，必须写在第一个参数
        """把文件恢复成检查点记录的样子。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        checkpoint = self.get(checkpoint_id, session_id)  # 安全读取字典的值：键不存在时返回默认值而不报错
        if checkpoint is None:  # 条件判断：条件成立才执行下面缩进的代码
            result = RestoreResult(ok=False)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
            result.failed.append(("", f"找不到检查点 {checkpoint_id}"))  # 往列表末尾追加一个元素
            return result  # 返回结果并结束当前函数；没有值就返回 None
        result = RestoreResult()  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        base = self._checkpoint_dir(checkpoint.session_id, checkpoint.id)  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
        for snapshot in checkpoint.files:  # 循环遍历：依次取出序列里的每个元素
            path = Path(snapshot.path)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                if not snapshot.existed:  # 条件判断：条件成立才执行下面缩进的代码
                    # 改之前没有这个文件 → 是这次新建的，恢复就是删掉
                    if path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
                        path.unlink()  # 执行一行 Python 代码
                    result.deleted.append(str(path))  # 往列表末尾追加一个元素
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                if snapshot.truncated or not snapshot.blob:  # 条件判断：条件成立才执行下面缩进的代码
                    # 太大了没存内容，跳过并说明原因
                    result.failed.append((str(path), "文件过大，快照未保存内容"))  # 往列表末尾追加一个元素
                    continue  # 跳过本轮循环剩下的代码，直接进入下一轮
                blob_path = base / "blobs" / snapshot.blob  # 给变量 blob_path 赋值；冒号后面是类型提示，不强制检查
                content, _, _ = read_text(blob_path)  # 执行一行 Python 代码
                path.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
                write_text(path, content)  # 执行一行 Python 代码
                result.restored.append(str(path))  # 往列表末尾追加一个元素
            except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                result.failed.append((str(path), str(exc)))  # 往列表末尾追加一个元素
        if result.failed and not result.restored and not result.deleted:  # 条件判断：条件成立才执行下面缩进的代码
            result.ok = False  # 执行一行 Python 代码
        return result  # 返回结果并结束当前函数；没有值就返回 None

    # -- 清理 --------------------------------------------------------------
    def prune(self, session_id: str, keep: int = MAX_CHECKPOINTS_PER_SESSION) -> None:  # 定义函数 prune：self 相当于 Java 的 this，必须写在第一个参数
        """只保留最近 keep 个检查点，旧的删掉。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        session_dir = self._session_dir(session_id)  # 给变量 session_dir 赋值；冒号后面是类型提示，不强制检查
        if not session_dir.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        metas = sorted(session_dir.glob("*/meta.json"),  # 给变量 metas 赋值；冒号后面是类型提示，不强制检查
                       key=lambda p: p.stat().st_mtime, reverse=True)  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        for meta_path in metas[keep:]:  # 循环遍历：依次取出序列里的每个元素
            shutil.rmtree(meta_path.parent, ignore_errors=True)  # 执行一行 Python 代码

    def clear(self, session_id: str | None = None) -> int:  # 定义函数 clear：self 相当于 Java 的 this，必须写在第一个参数
        """清空检查点，返回删掉的数量。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
        directories = (  # 给变量 directories 赋值；冒号后面是类型提示，不强制检查
            [self._session_dir(session_id)] if session_id  # 执行一行 Python 代码
            else ([self.root] if self.root.is_dir() else [])  # 否则：上面条件都不成立时执行这里
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        count = 0  # 给变量 count 赋值；冒号后面是类型提示，不强制检查
        for directory in directories:  # 循环遍历：依次取出序列里的每个元素
            if not directory.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            for child in directory.iterdir():  # 循环遍历：依次取出序列里的每个元素
                if child.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
                    count += 1  # 执行一行 Python 代码
                    shutil.rmtree(child, ignore_errors=True)  # 执行一行 Python 代码
        return count  # 返回结果并结束当前函数；没有值就返回 None

