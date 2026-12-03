"""Provider message conversion (Anthropic native and OpenAI-compatible)."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用

from yotcode.providers.anthropic import convert_messages as to_anthropic  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.providers.openai_compat import OpenAIProvider  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.providers.openai_compat import convert_messages as to_openai  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    Message,  # 执行一行 Python 代码
    TextBlock,  # 执行一行 Python 代码
    ThinkingBlock,  # 执行一行 Python 代码
    ToolResultBlock,  # 执行一行 Python 代码
    ToolUseBlock,  # 执行一行 Python 代码
    assistant_message,  # 执行一行 Python 代码
    tool_result_message,  # 执行一行 Python 代码
    user_message,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def conversation() -> list[Message]:  # 定义函数 conversation：self 相当于 Java 的 this，必须写在第一个参数
    return [  # 返回结果并结束当前函数；没有值就返回 None
        user_message("read a.py"),  # 执行一行 Python 代码
        assistant_message([  # 执行一行 Python 代码
            TextBlock("Reading."),  # 执行一行 Python 代码
            ToolUseBlock(id="tool_1", name="Read", input={"file_path": "a.py"}),  # 执行一行 Python 代码
        ]),  # 执行一行 Python 代码
        tool_result_message([  # 执行一行 Python 代码
            ToolResultBlock("tool_1", "1\tprint('hi')"),  # 执行一行 Python 代码
        ]),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def test_openai_tool_call_and_result_shape():  # 定义函数 test_openai_tool_call_and_result_shape：self 相当于 Java 的 this，必须写在第一个参数
    converted = to_openai(conversation())  # 给变量 converted 赋值；冒号后面是类型提示，不强制检查
    assert [m["role"] for m in converted] == ["user", "assistant", "tool"]  # 执行一行 Python 代码
    assistant = converted[1]  # 给变量 assistant 赋值；冒号后面是类型提示，不强制检查
    assert assistant["content"] == "Reading."  # 执行一行 Python 代码
    call = assistant["tool_calls"][0]  # 给变量 call 赋值；冒号后面是类型提示，不强制检查
    assert call["id"] == "tool_1"  # 执行一行 Python 代码
    assert call["function"]["name"] == "Read"  # 执行一行 Python 代码
    assert json.loads(call["function"]["arguments"]) == {"file_path": "a.py"}  # 把 JSON 字符串解析成 Python 字典/列表
    assert converted[2]["tool_call_id"] == "tool_1"  # 执行一行 Python 代码


def test_openai_skips_empty_assistant_messages():  # 定义函数 test_openai_skips_empty_assistant_messages：self 相当于 Java 的 this，必须写在第一个参数
    converted = to_openai([assistant_message([]), user_message("hello")])  # 给变量 converted 赋值；冒号后面是类型提示，不强制检查
    assert converted == [{"role": "user", "content": "hello"}]  # 执行一行 Python 代码


def test_anthropic_converts_blocks_and_merges_consecutive_roles():  # 定义函数 test_anthropic_converts_blocks_and_merges_consecutive_roles：self 相当于 Java 的 this，必须写在第一个参数
    converted = to_anthropic(conversation())  # 给变量 converted 赋值；冒号后面是类型提示，不强制检查
    assert [m["role"] for m in converted] == ["user", "assistant", "user"]  # 执行一行 Python 代码
    assistant = converted[1]  # 给变量 assistant 赋值；冒号后面是类型提示，不强制检查
    kinds = [b["type"] for b in assistant["content"]]  # 给变量 kinds 赋值；冒号后面是类型提示，不强制检查
    assert kinds == ["text", "tool_use"]  # 执行一行 Python 代码
    assert assistant["content"][1]["input"] == {"file_path": "a.py"}  # 执行一行 Python 代码
    result = converted[2]["content"][0]  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert result["type"] == "tool_result"  # 执行一行 Python 代码
    assert result["content"] == "1\tprint('hi')"  # 执行一行 Python 代码
    assert "is_error" not in result  # 执行一行 Python 代码


def test_anthropic_marks_tool_errors():  # 定义函数 test_anthropic_marks_tool_errors：self 相当于 Java 的 this，必须写在第一个参数
    converted = to_anthropic([tool_result_message([  # 给变量 converted 赋值；冒号后面是类型提示，不强制检查
        ToolResultBlock("tool_1", "boom", is_error=True),  # 执行一行 Python 代码
    ])])  # 执行一行 Python 代码
    assert converted[0]["content"][0]["is_error"] is True  # 执行一行 Python 代码


def test_anthropic_drops_unsigned_thinking():  # 定义函数 test_anthropic_drops_unsigned_thinking：self 相当于 Java 的 this，必须写在第一个参数
    converted = to_anthropic([assistant_message([  # 给变量 converted 赋值；冒号后面是类型提示，不强制检查
        ThinkingBlock("internal monologue"),  # 执行一行 Python 代码
        TextBlock("visible"),  # 执行一行 Python 代码
    ])])  # 执行一行 Python 代码
    kinds = [b["type"] for b in converted[0]["content"]]  # 给变量 kinds 赋值；冒号后面是类型提示，不强制检查
    assert kinds == ["text"]  # 执行一行 Python 代码


def test_deepseek_reasoner_uses_max_tokens_not_completion_tokens():  # 定义函数 test_deepseek_reasoner_uses_max_tokens_not_completion_tokens：self 相当于 Java 的 this，必须写在第一个参数
    provider = OpenAIProvider(  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
        api_key="test",  # 给变量 api_key 赋值；冒号后面是类型提示，不强制检查
        base_url="https://api.deepseek.com/v1",  # 给变量 base_url 赋值；冒号后面是类型提示，不强制检查
        model="deepseek-reasoner",  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    body = provider._body(  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        system="", messages=[user_message("hi")], tools=[],  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
        max_tokens=2048, temperature=0.7, stream=False,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert body["max_tokens"] == 2048  # 执行一行 Python 代码
    assert "max_completion_tokens" not in body  # 执行一行 Python 代码
    assert "temperature" not in body  # 执行一行 Python 代码


def test_openai_o3_uses_max_completion_tokens():  # 定义函数 test_openai_o3_uses_max_completion_tokens：self 相当于 Java 的 this，必须写在第一个参数
    provider = OpenAIProvider(  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
        api_key="test", base_url="https://api.openai.com/v1", model="o3"  # 给变量 api_key 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    body = provider._body(  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        system="", messages=[user_message("hi")], tools=[],  # 给变量 system 赋值；冒号后面是类型提示，不强制检查
        max_tokens=4096, temperature=0.7, stream=False,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert body["max_completion_tokens"] == 4096  # 执行一行 Python 代码
    assert "max_tokens" not in body  # 执行一行 Python 代码
    assert "temperature" not in body  # 执行一行 Python 代码


def test_anthropic_keeps_signed_thinking():  # 定义函数 test_anthropic_keeps_signed_thinking：self 相当于 Java 的 this，必须写在第一个参数
    converted = to_anthropic([assistant_message([  # 给变量 converted 赋值；冒号后面是类型提示，不强制检查
        ThinkingBlock("internal monologue", signature="sig"),  # 执行一行 Python 代码
        TextBlock("visible"),  # 执行一行 Python 代码
    ])])  # 执行一行 Python 代码
    kinds = [b["type"] for b in converted[0]["content"]]  # 给变量 kinds 赋值；冒号后面是类型提示，不强制检查
    assert kinds == ["thinking", "text"]  # 执行一行 Python 代码
    assert converted[0]["content"][0]["signature"] == "sig"  # 执行一行 Python 代码
