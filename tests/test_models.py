"""Model catalogue lookups and pricing."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from yotcode import models  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import Usage  # 从指定模块导入名称（相对导入时点号表示当前包）


def test_alias_resolution():  # 定义函数 test_alias_resolution：self 相当于 Java 的 this，必须写在第一个参数
    assert models.resolve_model_id("sonnet") == "claude-sonnet-4-5"  # 执行一行 Python 代码
    assert models.resolve_model_id("DEEPSEEK") == "deepseek-chat"  # 执行一行 Python 代码
    assert models.resolve_model_id("sonnet-3.7") == "claude-3-7-sonnet-20250219"  # 执行一行 Python 代码
    assert models.resolve_model_id("nope") is None  # 执行一行 Python 代码


def test_guess_provider():  # 定义函数 test_guess_provider：self 相当于 Java 的 this，必须写在第一个参数
    assert models.guess_provider("claude-opus-4-5") == "anthropic"  # 执行一行 Python 代码
    assert models.guess_provider("some-claude-proxy") == "anthropic"  # 执行一行 Python 代码
    assert models.guess_provider("gpt-4o") == "openai"  # 执行一行 Python 代码
    assert models.guess_provider("o4-mini") == "openai"  # 执行一行 Python 代码
    assert models.guess_provider(None) is None  # 执行一行 Python 代码


def test_context_and_output_defaults():  # 定义函数 test_context_and_output_defaults：self 相当于 Java 的 this，必须写在第一个参数
    assert models.context_window("sonnet") == 200_000  # 执行一行 Python 代码
    assert models.context_window("unknown-model", default=42) == 42  # 执行一行 Python 代码
    assert models.max_output_tokens("gpt-4.1") == 32_768  # 执行一行 Python 代码


def test_cost_uses_per_million_pricing():  # 定义函数 test_cost_uses_per_million_pricing：self 相当于 Java 的 this，必须写在第一个参数
    usage = Usage(input_tokens=1_000_000, output_tokens=1_000_000)  # 给变量 usage 赋值；冒号后面是类型提示，不强制检查
    cost = models.cost_for_usage("claude-sonnet-4-5", usage)  # 给变量 cost 赋值；冒号后面是类型提示，不强制检查
    assert round(cost, 6) == 18.0  # 执行一行 Python 代码
    assert models.cost_for_usage("not-a-model", usage) == 0.0  # 执行一行 Python 代码


def test_list_models_filters_provider():  # 定义函数 test_list_models_filters_provider：self 相当于 Java 的 this，必须写在第一个参数
    openai_models = models.list_models("openai")  # 给变量 openai_models 赋值；冒号后面是类型提示，不强制检查
    assert openai_models  # 执行一行 Python 代码
    assert all(spec.provider == "openai" for spec in openai_models)  # 执行一行 Python 代码
