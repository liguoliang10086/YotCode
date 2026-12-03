"""附件转换核心：把用户提供的图片 / 文件统一转成内容块（Block）。

设计目标
--------
项目的数据层（types.ImageBlock）与两个 provider 的协议转换都已经支持图片，
真正缺的是"输入端"。本模块负责所有输入入口的共通逻辑：

  * 文件路径 / 图片路径 -> Block（图片为 ImageBlock，文本为 TextBlock）
  * 系统剪贴板里的截图 -> ImageBlock
  * 粘贴文本中夹带的文件路径 -> Block 列表
  * 把用户输入文字与待发送附件合并成一份 list[Block]

所有对外函数都遵循"出错返回可读提示、绝不抛未捕获异常"的原则，
并统一做大小 / 类型校验，避免超大 base64 撑爆会话 JSONL 与 API 请求体。

为什么这样设计
--------------
1. 复用已有的 ImageBlock / Block 类型，不新增并行的数据模型；
   这样会话序列化、provider 转换、工具结果回填全部自动生效。
2. 图片统一走 base64 data URL；Anthropic provider 会转成 source.base64，
   OpenAI 兼容 provider 会转成 image_url，两条链路都已验证可用。
3. 文本附件沿用 agent.expand_mentions 的 <file> 包装风格，保持提示词一致。

Java 背景速览（本文件常见写法）
--------------------------------
* ``base64.b64encode(data).decode("utf-8")``：字节数组转 base64 字符串；
  Java 里是 Base64.getEncoder().encodeToString(bytes)。
* ``mimetypes.guess_type(path)``：根据扩展名猜 MIME 类型，类似 Java 的
  Files.probeContentType。
* ``isinstance(value, str)``：类型判断，等价于 Java 的 ``value instanceof String``。
* ``bytes`` 是 Python 的字节类型（不可变数组），对应 Java 的 byte[]。
* 这里大量用 ``try/except`` 把异常转成“可读提示字符串”返回，而不是往外抛：
  因为附件来自用户操作，出错不该让整个程序崩。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import base64  # 导入 base64 模块，之后可以用 模块名.功能 调用
import mimetypes  # 导入 mimetypes 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from .types import Block, ImageBlock, TextBlock  # 从指定模块导入名称（相对导入时点号表示当前包）

# ---- 限制常量 -------------------------------------------------------------
# 与 tools/file_tools.py 里 Read 工具读图片的上限保持一致（5MB）。
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 给变量 MAX_IMAGE_BYTES 赋值；冒号后面是类型提示，不强制检查
# 单个文本文件读进 prompt 的最大字符数，与 agent.expand_mentions 一致。
MAX_TEXT_CHARS = 60_000  # 给变量 MAX_TEXT_CHARS 赋值；冒号后面是类型提示，不强制检查
# 一次最多附加多少个文件，避免请求体膨胀。
MAX_ATTACHMENTS = 10  # 给变量 MAX_ATTACHMENTS 赋值；冒号后面是类型提示，不强制检查

# 常见图片扩展名 -> MIME。mimetypes 在少数系统上不全，这里兜底。
_IMAGE_MIME = {  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    ".png": "image/png",  # 执行一行 Python 代码
    ".jpg": "image/jpeg",  # 执行一行 Python 代码
    ".jpeg": "image/jpeg",  # 执行一行 Python 代码
    ".gif": "image/gif",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ".webp": "image/webp",  # 执行一行 Python 代码
    ".bmp": "image/bmp",  # 执行一行 Python 代码
    ".tif": "image/tiff",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    ".tiff": "image/tiff",  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def is_image_path(path: str | Path) -> bool:  # 定义函数 is_image_path：self 相当于 Java 的 this，必须写在第一个参数
    """按扩展名判断一个路径是否图片文件（大小写不敏感）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    return Path(path).suffix.lower() in _IMAGE_MIME  # 返回结果并结束当前函数；没有值就返回 None


def image_mime_type(path: str | Path) -> str:  # 定义函数 image_mime_type：self 相当于 Java 的 this，必须写在第一个参数
    """返回图片的 MIME 类型；未知扩展名回退到 image/png。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    return _IMAGE_MIME.get(Path(path).suffix.lower(), "image/png")  # 返回结果并结束当前函数；没有值就返回 None


def _resolve(path: str | Path, base_dir: Path | None) -> Path:  # 定义函数 _resolve：self 相当于 Java 的 this，必须写在第一个参数
    """把相对路径按 base_dir（默认 cwd）解析成绝对路径。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    candidate = Path(os.path.expanduser(str(path)))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    if not candidate.is_absolute():  # 条件判断：条件成立才执行下面缩进的代码
        candidate = (base_dir or Path.cwd()) / candidate  # 给变量 candidate 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        return candidate.resolve()  # 返回结果并结束当前函数；没有值就返回 None
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return candidate  # 返回结果并结束当前函数；没有值就返回 None


def _read_image_block(path: Path) -> Block:  # 定义函数 _read_image_block：self 相当于 Java 的 this，必须写在第一个参数
    """读取图片文件并构造 ImageBlock；超限 / 出错返回提示性 TextBlock。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
        return TextBlock(f"[附件] 找不到文件：{path}")  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        size = path.stat().st_size  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
    except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return TextBlock(f"[附件] 无法读取文件信息：{path}（{exc}）")  # 返回结果并结束当前函数；没有值就返回 None
    if size > MAX_IMAGE_BYTES:  # 条件判断：条件成立才执行下面缩进的代码
        return TextBlock(  # 返回结果并结束当前函数；没有值就返回 None
            f"[附件] 图片超过 {MAX_IMAGE_BYTES // 1024 // 1024}MB 上限，已跳过：{path}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        raw = path.read_bytes()  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
        encoded = base64.b64encode(raw).decode("ascii")  # 给变量 encoded 赋值；冒号后面是类型提示，不强制检查
    except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return TextBlock(f"[附件] 读取图片失败：{path}（{exc}）")  # 返回结果并结束当前函数；没有值就返回 None
    # 带上文件名，UI 筹码与会话回放时能显示来源。
    return ImageBlock(  # 返回结果并结束当前函数；没有值就返回 None
        media_type=image_mime_type(path), data=encoded, filename=path.name  # 给变量 media_type 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _read_text_block(path: Path) -> Block:  # 定义函数 _read_text_block：self 相当于 Java 的 this，必须写在第一个参数
    """读取文本文件并构造带 <file> 包装的 TextBlock（与其他引用方式一致）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if not path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
        return TextBlock(f"[附件] 找不到文件：{path}")  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        size = path.stat().st_size  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
    except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return TextBlock(f"[附件] 无法读取文件信息：{path}（{exc}）")  # 返回结果并结束当前函数；没有值就返回 None
    if size > MAX_IMAGE_BYTES:  # 条件判断：条件成立才执行下面缩进的代码
        # 文本文件也设一个粗上限，避免把超大文件整段塞进 prompt。
        return TextBlock(  # 返回结果并结束当前函数；没有值就返回 None
            f"[附件] 文件超过 {MAX_IMAGE_BYTES // 1024 // 1024}MB 上限，已跳过：{path}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        text = path.read_text(encoding="utf-8", errors="replace")  # 从文件读取文本
    except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return TextBlock(f"[附件] 读取文件失败：{path}（{exc}）")  # 返回结果并结束当前函数；没有值就返回 None
    if len(text) > MAX_TEXT_CHARS:  # 条件判断：条件成立才执行下面缩进的代码
        text = text[:MAX_TEXT_CHARS] + "\n... (truncated)"  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
    return TextBlock(f'<file path="{path.name}">\n{text}\n</file>')  # 返回结果并结束当前函数；没有值就返回 None


def path_to_block(path: str | Path, base_dir: Path | None = None) -> Block:  # 定义函数 path_to_block：self 相当于 Java 的 this，必须写在第一个参数
    """把单个文件或图片路径转成内容块。

    图片（png/jpg/...）-> ImageBlock；其他文件 -> 文本包装的 TextBlock。
    这是四种发送入口（CLI / 粘贴 / 拖放 / @文件）共用的转换函数。
    """
    resolved = _resolve(path, base_dir)  # 给变量 resolved 赋值；冒号后面是类型提示，不强制检查
    if is_image_path(resolved):  # 条件判断：条件成立才执行下面缩进的代码
        return _read_image_block(resolved)  # 返回结果并结束当前函数；没有值就返回 None
    return _read_text_block(resolved)  # 返回结果并结束当前函数；没有值就返回 None


def paths_to_blocks(paths: list[str | Path], base_dir: Path | None = None) -> list[Block]:  # 定义函数 paths_to_blocks：self 相当于 Java 的 this，必须写在第一个参数
    """批量转换路径，超过 MAX_ATTACHMENTS 的部分丢弃并给出提示块。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    blocks: list[Block] = []  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    for index, raw in enumerate(paths):  # 循环遍历：依次取出序列里的每个元素
        if index >= MAX_ATTACHMENTS:  # 条件判断：条件成立才执行下面缩进的代码
            blocks.append(  # 往列表末尾追加一个元素
                TextBlock(f"[附件] 一次最多附加 {MAX_ATTACHMENTS} 个文件，其余已忽略。")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            break  # 跳出当前循环，不再继续
        blocks.append(path_to_block(raw, base_dir))  # 往列表末尾追加一个元素
    return blocks  # 返回结果并结束当前函数；没有值就返回 None


def clipboard_image_block() -> ImageBlock | None:  # 定义函数 clipboard_image_block：self 相当于 Java 的 this，必须写在第一个参数
    """从系统剪贴板读取截图并转成 ImageBlock；没有图片或环境不支持时返回 None。

    终端里的普通 Ctrl+V 只会传来文本，不会携带剪贴板位图，因此这里直接读
    操作系统剪贴板。Pillow 已是必需依赖，但这里仍做防御性处理：环境异常时
    返回 None，由调用方给出友好提示，不让剪贴板问题拖垮整个附件功能。
    """
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        from PIL import ImageGrab  # type: ignore[import-not-found]
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return None  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        image = ImageGrab.grabclipboard()  # type: ignore[attr-defined]
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return None  # 返回结果并结束当前函数；没有值就返回 None
    if image is None:  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    # grabclipboard 可能返回文件名列表（复制的是文件而非位图），这里只处理位图。
    if isinstance(image, list):  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        import io  # 导入 io 模块，之后可以用 模块名.功能 调用
        buffer = io.BytesIO()  # 给变量 buffer 赋值；冒号后面是类型提示，不强制检查
        image.save(buffer, format="PNG")  # 执行一行 Python 代码
        data = buffer.getvalue()  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return None  # 返回结果并结束当前函数；没有值就返回 None
    if len(data) > MAX_IMAGE_BYTES:  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    # 给剪贴板截图一个默认文件名，让 UI 筹码与会话回放能显示成
    # "image.png" 这样的可读标签，而不是空白的"图片"。
    return ImageBlock(  # 返回结果并结束当前函数；没有值就返回 None
        media_type="image/png",  # 给变量 media_type 赋值；冒号后面是类型提示，不强制检查
        data=base64.b64encode(data).decode("ascii"),  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
        filename="clipboard-image.png",  # 给变量 filename 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def attachment_candidates(pasted_text: str, base_dir: Path | None = None) -> list[Block]:  # 定义函数 attachment_candidates：self 相当于 Java 的 this，必须写在第一个参数
    """从粘贴的文本里识别文件路径并转成附件块。

    常见场景：用户从资源管理器复制了文件，粘贴到输入框得到的是一段路径文本
    （可能带引号、换行，或每行一个）。这里逐行尝试识别为存在的文件，
    识别成功的转成附件；没有识别到任何文件时返回空列表。
    """
    if not pasted_text or not pasted_text.strip():  # 条件判断：条件成立才执行下面缩进的代码
        return []  # 返回结果并结束当前函数；没有值就返回 None
    blocks: list[Block] = []  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    seen: set[str] = set()  # 给变量 seen 赋值；冒号后面是类型提示，不强制检查
    for line in pasted_text.splitlines():  # 循环遍历：依次取出序列里的每个元素
        token = line.strip().strip('"').strip("'").strip()  # 给变量 token 赋值；冒号后面是类型提示，不强制检查
        # 只处理看起来像路径的行，避免把普通一句话当文件。
        if not token or "\n" in token or len(token) > 1024:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if "://" in token:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        resolved = _resolve(token, base_dir)  # 给变量 resolved 赋值；冒号后面是类型提示，不强制检查
        if not resolved.is_file() or str(resolved) in seen:  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        seen.add(str(resolved))  # 执行一行 Python 代码
        blocks.append(path_to_block(resolved, base_dir))  # 往列表末尾追加一个元素
        if len(blocks) >= MAX_ATTACHMENTS:  # 条件判断：条件成立才执行下面缩进的代码
            break  # 跳出当前循环，不再继续
    return blocks  # 返回结果并结束当前函数；没有值就返回 None


def merge_prompt_blocks(text: str, attachments: list[Block]) -> list[Block]:  # 定义函数 merge_prompt_blocks：self 相当于 Java 的 this，必须写在第一个参数
    """把用户输入的文字与待发送附件合并成一份内容块列表。

    顺序：文字在前，附件在后；文字为空时只发附件。
    这样模型先看到指令，再看到附件内容，符合直觉。
    """
    blocks: list[Block] = []  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    if text and text.strip():  # 条件判断：条件成立才执行下面缩进的代码
        blocks.append(TextBlock(text))  # 往列表末尾追加一个元素
    blocks.extend(attachments)  # 执行一行 Python 代码
    return blocks  # 返回结果并结束当前函数；没有值就返回 None


def describe_block(block: Block) -> str:  # 定义函数 describe_block：self 相当于 Java 的 this，必须写在第一个参数
    """为 UI 筹码展示生成一句简短描述（文件名 / 类型 / 文本摘要）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if isinstance(block, ImageBlock):  # 条件判断：条件成立才执行下面缩进的代码
        name = getattr(block, "filename", None)  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
        return f"图片 {name}" if name else "图片"  # 返回结果并结束当前函数；没有值就返回 None
    if isinstance(block, TextBlock):  # 条件判断：条件成立才执行下面缩进的代码
        first = block.text.strip().splitlines()[0] if block.text.strip() else ""  # 给变量 first 赋值；冒号后面是类型提示，不强制检查
        return (first[:28] + "…") if len(first) > 28 else (first or "文件")  # 返回结果并结束当前函数；没有值就返回 None
    return "附件"  # 返回结果并结束当前函数；没有值就返回 None


def attach_filename(block: Block, filename: str) -> Block:  # 定义函数 attach_filename：self 相当于 Java 的 this，必须写在第一个参数
    """给图片块附加文件名元数据（用于 UI 展示），非图片块原样返回。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if isinstance(block, ImageBlock):  # 条件判断：条件成立才执行下面缩进的代码
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            block.filename = filename  # type: ignore[attr-defined]
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
    return block  # 返回结果并结束当前函数；没有值就返回 None
