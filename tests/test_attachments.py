"""附件转换核心测试：路径转块、大小校验、粘贴路径识别、合并。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import base64  # 导入 base64 模块，之后可以用 模块名.功能 调用

from yotcode.attachments import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    MAX_IMAGE_BYTES,  # 执行一行 Python 代码
    attachment_candidates,  # 执行一行 Python 代码
    is_image_path,  # 执行一行 Python 代码
    merge_prompt_blocks,  # 执行一行 Python 代码
    path_to_block,  # 执行一行 Python 代码
    paths_to_blocks,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from yotcode.types import ImageBlock, TextBlock  # 从指定模块导入名称（相对导入时点号表示当前包）


def _make_image(path, size: int = 100) -> None:  # 定义函数 _make_image：self 相当于 Java 的 this，必须写在第一个参数
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * size)  # 执行一行 Python 代码


def test_is_image_path():  # 定义函数 test_is_image_path：self 相当于 Java 的 this，必须写在第一个参数
    assert is_image_path("shot.PNG")  # 执行一行 Python 代码
    assert is_image_path("a.jpg")  # 执行一行 Python 代码
    assert is_image_path("b.webp")  # 执行一行 Python 代码
    assert not is_image_path("code.py")  # 执行一行 Python 代码
    assert not is_image_path("note.txt")  # 执行一行 Python 代码


def test_image_path_to_block(tmp_path):  # 定义函数 test_image_path_to_block：self 相当于 Java 的 this，必须写在第一个参数
    img = tmp_path / "shot.png"  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    _make_image(img)  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    block = path_to_block(img)  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(block, ImageBlock)  # 执行一行 Python 代码
    assert block.media_type == "image/png"  # 执行一行 Python 代码
    assert block.filename == "shot.png"  # 执行一行 Python 代码
    # base64 能解回原字节
    assert base64.b64decode(block.data).startswith(b"\x89PNG")  # 执行一行 Python 代码


def test_text_path_to_block(tmp_path):  # 定义函数 test_text_path_to_block：self 相当于 Java 的 this，必须写在第一个参数
    code = tmp_path / "a.py"  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
    code.write_text("print('hi')\n", encoding="utf-8")  # 把文本写入文件
    block = path_to_block(code)  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(block, TextBlock)  # 执行一行 Python 代码
    assert '<file path="a.py">' in block.text  # 执行一行 Python 代码
    assert "print('hi')" in block.text  # 执行一行 Python 代码


def test_missing_file_returns_readable_text(tmp_path):  # 定义函数 test_missing_file_returns_readable_text：self 相当于 Java 的 this，必须写在第一个参数
    block = path_to_block(tmp_path / "nope.png")  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(block, TextBlock)  # 执行一行 Python 代码
    assert "找不到文件" in block.text  # 执行一行 Python 代码


def test_oversized_image_returns_warning(tmp_path):  # 定义函数 test_oversized_image_returns_warning：self 相当于 Java 的 this，必须写在第一个参数
    img = tmp_path / "big.png"  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    img.write_bytes(b"x" * (MAX_IMAGE_BYTES + 1))  # 执行一行 Python 代码
    block = path_to_block(img)  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(block, TextBlock)  # 执行一行 Python 代码
    assert "上限" in block.text  # 执行一行 Python 代码


def test_paths_to_blocks_limit(tmp_path):  # 定义函数 test_paths_to_blocks_limit：self 相当于 Java 的 this，必须写在第一个参数
    code = tmp_path / "a.txt"  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
    code.write_text("x", encoding="utf-8")  # 把文本写入文件
    blocks = paths_to_blocks([str(code)] * 15, tmp_path)  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    # 超过 10 个会追加一条提示块
    assert any(isinstance(b, TextBlock) and "最多" in b.text for b in blocks)  # 执行一行 Python 代码


def test_attachment_candidates_from_pasted_paths(tmp_path):  # 定义函数 test_attachment_candidates_from_pasted_paths：self 相当于 Java 的 this，必须写在第一个参数
    img = tmp_path / "shot.png"  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    _make_image(img)  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    code = tmp_path / "a.py"  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
    code.write_text("print(1)", encoding="utf-8")  # 把文本写入文件
    pasted = f'这里是一句话\n"{img}"\n{code}\nhttps://example.com/x'  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    blocks = attachment_candidates(pasted, tmp_path)  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    # 只识别真实存在的文件路径，URL / 普通句子忽略
    assert len(blocks) == 2  # 执行一行 Python 代码
    assert any(isinstance(b, ImageBlock) for b in blocks)  # 执行一行 Python 代码
    assert any(isinstance(b, TextBlock) and "<file" in b.text for b in blocks)  # 执行一行 Python 代码


def test_merge_prompt_blocks():  # 定义函数 test_merge_prompt_blocks：self 相当于 Java 的 this，必须写在第一个参数
    img = ImageBlock("image/png", "AAAA")  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    blocks = merge_prompt_blocks("看这张图", [img])  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    assert len(blocks) == 2  # 执行一行 Python 代码
    assert isinstance(blocks[0], TextBlock)  # 执行一行 Python 代码
    assert blocks[0].text == "看这张图"  # 执行一行 Python 代码
    assert blocks[1] is img  # 执行一行 Python 代码


def test_merge_empty_text_only_attachments():  # 定义函数 test_merge_empty_text_only_attachments：self 相当于 Java 的 this，必须写在第一个参数
    img = ImageBlock("image/png", "AAAA")  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    blocks = merge_prompt_blocks("", [img])  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    assert len(blocks) == 1  # 执行一行 Python 代码
    assert blocks[0] is img  # 执行一行 Python 代码
