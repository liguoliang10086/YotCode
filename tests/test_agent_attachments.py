"""Agent 附件测试：run(list[Block])、@图片展开、序列化往返。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import tempfile  # 导入 tempfile 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.agent import Agent  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.providers.mock import MockProvider  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    ImageBlock,  # 执行一行 Python 代码
    TextBlock,  # 执行一行 Python 代码
    block_from_dict,  # 执行一行 Python 代码
    block_to_dict,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _agent(tmp: Path) -> Agent:  # 定义函数 _agent：self 相当于 Java 的 this，必须写在第一个参数
    cfg = build_config(tmp, mock=True)  # 给变量 cfg 赋值；冒号后面是类型提示，不强制检查
    return Agent(cfg, MockProvider())  # 返回结果并结束当前函数；没有值就返回 None


def test_expand_mentions_image_becomes_imageblock():  # 定义函数 test_expand_mentions_image_becomes_imageblock：self 相当于 Java 的 this，必须写在第一个参数
    tmp = Path(tempfile.mkdtemp())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    img = tmp / "shot.png"  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    img.write_bytes(b"\x89PNG\r\n\x1a\nxxx")  # 执行一行 Python 代码
    agent = _agent(tmp)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查

    blocks = agent.expand_mentions("看 @shot.png")  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    assert any(isinstance(b, ImageBlock) for b in blocks)  # 执行一行 Python 代码
    imgs = [b for b in blocks if isinstance(b, ImageBlock)]  # 给变量 imgs 赋值；冒号后面是类型提示，不强制检查
    assert imgs[0].filename == "shot.png"  # 执行一行 Python 代码


def test_expand_mentions_text_keeps_file_wrapper():  # 定义函数 test_expand_mentions_text_keeps_file_wrapper：self 相当于 Java 的 this，必须写在第一个参数
    tmp = Path(tempfile.mkdtemp())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    code = tmp / "a.py"  # 给变量 code 赋值；冒号后面是类型提示，不强制检查
    code.write_text("print(1)\n", encoding="utf-8")  # 把文本写入文件
    agent = _agent(tmp)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查

    blocks = agent.expand_mentions("读 @a.py")  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    assert any(isinstance(b, TextBlock) and "<referenced-files>" in b.text for b in blocks)  # 执行一行 Python 代码
    assert not any(isinstance(b, ImageBlock) for b in blocks)  # 执行一行 Python 代码


def test_expand_mentions_keeps_existing_imageblock():  # 定义函数 test_expand_mentions_keeps_existing_imageblock：self 相当于 Java 的 this，必须写在第一个参数
    tmp = Path(tempfile.mkdtemp())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    agent = _agent(tmp)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    img = ImageBlock("image/png", "AAAA", filename="pasted.png")  # 给变量 img 赋值；冒号后面是类型提示，不强制检查

    blocks = agent.expand_mentions([TextBlock("看这张"), img])  # 给变量 blocks 赋值；冒号后面是类型提示，不强制检查
    assert img in blocks  # 执行一行 Python 代码
    assert len([b for b in blocks if isinstance(b, ImageBlock)]) == 1  # 执行一行 Python 代码


def test_run_accepts_list_of_blocks():  # 定义函数 test_run_accepts_list_of_blocks：self 相当于 Java 的 this，必须写在第一个参数
    import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用

    tmp = Path(tempfile.mkdtemp())  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    agent = _agent(tmp)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    img = ImageBlock("image/png", "AAAA", filename="shot.png")  # 给变量 img 赋值；冒号后面是类型提示，不强制检查

    result = asyncio.run(agent.run([TextBlock("描述一下"), img]))  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(result, str)  # 执行一行 Python 代码

    # 用户消息已持久化，含图片块
    user_msgs = [m for m in agent.session.messages if m.role == "user"]  # 给变量 user_msgs 赋值；冒号后面是类型提示，不强制检查
    assert user_msgs, "应该存下用户消息"  # 执行一行 Python 代码
    assert any(isinstance(b, ImageBlock) for b in user_msgs[0].content)  # 执行一行 Python 代码


def test_imageblock_serialization_roundtrip_preserves_filename():  # 定义函数 test_imageblock_serialization_roundtrip_preserves_filename：self 相当于 Java 的 this，必须写在第一个参数
    img = ImageBlock("image/png", "QUJD", filename="shot.png")  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    restored = block_from_dict(block_to_dict(img))  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(restored, ImageBlock)  # 执行一行 Python 代码
    assert restored.filename == "shot.png"  # 执行一行 Python 代码
    assert restored.data == "QUJD"  # 执行一行 Python 代码
    assert restored.media_type == "image/png"  # 执行一行 Python 代码
