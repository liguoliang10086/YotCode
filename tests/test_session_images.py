"""会话持久化：图片块写入 JSONL 并能完整还原。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from yotcode.session import Session  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import ImageBlock, TextBlock, user_message  # 从指定模块导入名称（相对导入时点号表示当前包）


def test_image_survives_session_roundtrip(tmp_path):  # 定义函数 test_image_survives_session_roundtrip：self 相当于 Java 的 this，必须写在第一个参数
    session = Session.create(tmp_path, tmp_path, "model", "provider")  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    img = ImageBlock("image/png", "QUJDREVGRw==", filename="shot.png")  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message([TextBlock("看这张"), img]))  # 执行一行 Python 代码

    loaded = Session.load(tmp_path, session.meta.id)  # 给变量 loaded 赋值；冒号后面是类型提示，不强制检查
    assert loaded.messages  # 执行一行 Python 代码
    restored_imgs = [  # 给变量 restored_imgs 赋值；冒号后面是类型提示，不强制检查
        b for b in loaded.messages[0].content if isinstance(b, ImageBlock)  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert len(restored_imgs) == 1  # 执行一行 Python 代码
    assert restored_imgs[0].data == "QUJDREVGRw=="  # 执行一行 Python 代码
    assert restored_imgs[0].media_type == "image/png"  # 执行一行 Python 代码
    assert restored_imgs[0].filename == "shot.png"  # 执行一行 Python 代码


def test_pure_image_message_does_not_crash(tmp_path):  # 定义函数 test_pure_image_message_does_not_crash：self 相当于 Java 的 this，必须写在第一个参数
    session = Session.create(tmp_path, tmp_path, "model", "provider")  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    img = ImageBlock("image/jpeg", "AAAA", filename="only.jpg")  # 给变量 img 赋值；冒号后面是类型提示，不强制检查
    # 纯图片消息（没有文本）不应让标题生成逻辑崩溃
    session.append_message(user_message([img]))  # 执行一行 Python 代码
    loaded = Session.load(tmp_path, session.meta.id)  # 给变量 loaded 赋值；冒号后面是类型提示，不强制检查
    assert loaded.messages[0].images()  # 执行一行 Python 代码
