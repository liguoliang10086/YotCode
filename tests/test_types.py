"""Message / block / usage serialisation."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用

from yotcode.types import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    ImageBlock,  # 执行一行 Python 代码
    Message,  # 执行一行 Python 代码
    TextBlock,  # 执行一行 Python 代码
    ThinkingBlock,  # 执行一行 Python 代码
    ToolResultBlock,  # 执行一行 Python 代码
    ToolUseBlock,  # 执行一行 Python 代码
    Usage,  # 执行一行 Python 代码
    assistant_message,  # 执行一行 Python 代码
    extract_text,  # 执行一行 Python 代码
    message_from_dict,  # 执行一行 Python 代码
    message_to_dict,  # 执行一行 Python 代码
    tool_result_message,  # 执行一行 Python 代码
    user_message,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def test_user_and_assistant_helpers():  # 定义函数 test_user_and_assistant_helpers：self 相当于 Java 的 this，必须写在第一个参数
    user = user_message("hello")  # 给变量 user 赋值；冒号后面是类型提示，不强制检查
    assert user.role == "user"  # 执行一行 Python 代码
    assert user.text() == "hello"  # 执行一行 Python 代码

    assistant = assistant_message([TextBlock("hi"), TextBlock("there")])  # 给变量 assistant 赋值；冒号后面是类型提示，不强制检查
    assert assistant.role == "assistant"  # 执行一行 Python 代码
    assert assistant.text() == "hi\nthere"  # 执行一行 Python 代码


def test_message_json_round_trip():  # 定义函数 test_message_json_round_trip：self 相当于 Java 的 this，必须写在第一个参数
    message = Message("assistant", [  # 给变量 message 赋值；冒号后面是类型提示，不强制检查
        TextBlock("Let me look."),  # 执行一行 Python 代码
        ThinkingBlock("need a file", signature="sig"),  # 执行一行 Python 代码
        ToolUseBlock.new("Read", {"file_path": "a.py"}),  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    restored = message_from_dict(json.loads(json.dumps(message_to_dict(message))))  # 把 JSON 字符串解析成 Python 字典/列表
    assert isinstance(restored.content[0], TextBlock)  # 执行一行 Python 代码
    assert isinstance(restored.content[1], ThinkingBlock)  # 执行一行 Python 代码
    assert restored.content[1].signature == "sig"  # 执行一行 Python 代码
    assert isinstance(restored.content[2], ToolUseBlock)  # 执行一行 Python 代码
    assert restored.tool_uses()[0].name == "Read"  # 执行一行 Python 代码


def test_tool_result_round_trip_with_nested_blocks():  # 定义函数 test_tool_result_round_trip_with_nested_blocks：self 相当于 Java 的 this，必须写在第一个参数
    result = ToolResultBlock("toolu_1", [TextBlock("ok"), ImageBlock("image/png", "AAA")])  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    restored = message_from_dict(message_to_dict(Message("user", [result])))  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    block = restored.content[0]  # 给变量 block 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(block, ToolResultBlock)  # 执行一行 Python 代码
    assert isinstance(block.content, list)  # 执行一行 Python 代码
    assert block.content[1].to_data_url().startswith("data:image/png;base64,")  # 执行一行 Python 代码


def test_unknown_block_type_is_tolerated():  # 定义函数 test_unknown_block_type_is_tolerated：self 相当于 Java 的 this，必须写在第一个参数
    restored = message_from_dict({"role": "user", "content": [{"type": "wat"}]})  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    assert isinstance(restored.content[0], TextBlock)  # 执行一行 Python 代码


def test_usage_math():  # 定义函数 test_usage_math：self 相当于 Java 的 this，必须写在第一个参数
    usage = Usage(input_tokens=10, output_tokens=5,  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
                  cache_creation_input_tokens=2, cache_read_input_tokens=3)  # 给变量 cache_creation_input_tokens 赋值；冒号后面是类型提示，不强制检查
    assert usage.prompt_tokens == 15  # 执行一行 Python 代码
    assert usage.total_tokens == 20  # 执行一行 Python 代码
    assert usage.add(Usage(1, 1)).to_dict()["input_tokens"] == 11  # 执行一行 Python 代码


def test_extract_text_walks_tool_results():  # 定义函数 test_extract_text_walks_tool_results：self 相当于 Java 的 this，必须写在第一个参数
    message = tool_result_message([  # 给变量 message 赋值；冒号后面是类型提示，不强制检查
        ToolResultBlock("t1", "stdout"),  # 执行一行 Python 代码
        ToolResultBlock("t2", [TextBlock("nested")]),  # 执行一行 Python 代码
    ])  # 执行一行 Python 代码
    assert extract_text(message.content) == "stdout\nnested"  # 执行一行 Python 代码
