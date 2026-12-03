"""模型目录：上下文窗口、价格、别名和供应商归属。

价格单位是“美元 / 百万 token”，仅用于界面上估算成本，不是账单依据；
厂商调价后可以直接改这里。aliases 让用户能用 sonnet、deepseek、r1 等
短名字，resolve_model_id() 会统一成正式模型 ID。

小白导读：
  这张表相当于模型的“字典”。每个模型记下：属于哪家供应商、能装多少 token、
  价格多少、有哪些别名。界面显示费用、判断上下文是否够用、把 sonnet 这种短名
  换成正式 ID，都只查这里。价格是估算值，不是账单依据。

Java 背景速览（本文件常见写法）
--------------------------------
* ``@dataclass``：自动构造器，类似 Lombok @Data；字段后面的 ``= 0.0`` 是默认值。
* ``field(default_factory=tuple)``：每个实例独立的空元组。可变默认值不能直接写 ``= []``。
* ``@property``：把 ``context_label()`` 变成 ``context_label``，访问时不用括号。
* ``tuple[str, ...]``：类型提示“元素都是字符串的元组”，类似 Java 的 String[]，
  但元组不可修改。
* ``for spec in MODELS: if ...``：增强 for 循环 + 条件判断，Java 里就是 for-each + if。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class ModelSpec:  # 定义类 ModelSpec
    id: str  # 执行一行 Python 代码
    provider: str  # "anthropic" | "openai"
    label: str  # 执行一行 Python 代码
    context: int = 128_000  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    max_output: int = 8192  # 给变量 max_output 赋值；冒号后面是类型提示，不强制检查
    input_price: float = 0.0  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    output_price: float = 0.0  # 给变量 output_price 赋值；冒号后面是类型提示，不强制检查
    cache_write_price: float = 0.0  # 给变量 cache_write_price 赋值；冒号后面是类型提示，不强制检查
    cache_read_price: float = 0.0  # 给变量 cache_read_price 赋值；冒号后面是类型提示，不强制检查
    thinking: bool = False  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
    aliases: tuple[str, ...] = field(default_factory=tuple)  # 给变量 aliases 赋值；冒号后面是类型提示，不强制检查

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def context_label(self) -> str:  # 定义函数 context_label：self 相当于 Java 的 this，必须写在第一个参数
        if self.context >= 1_000_000:  # 条件判断：条件成立才执行下面缩进的代码
            return f"{self.context / 1_000_000:g}M"  # 返回结果并结束当前函数；没有值就返回 None
        return f"{self.context // 1000}k"  # 返回结果并结束当前函数；没有值就返回 None


MODELS: dict[str, ModelSpec] = {}  # 给变量 MODELS 赋值；冒号后面是类型提示，不强制检查


def _add(spec: ModelSpec) -> None:  # 定义函数 _add：self 相当于 Java 的 this，必须写在第一个参数
    MODELS[spec.id] = spec  # 执行一行 Python 代码


# -- Anthropic -------------------------------------------------------------
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "claude-opus-4-5", "anthropic", "Claude Opus 4.5",  # 执行一行 Python 代码
    context=200_000, max_output=32_000,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=5.0, output_price=25.0, cache_write_price=6.25, cache_read_price=0.5,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    thinking=True, aliases=("opus", "opus-4.5", "claude-opus-4-5-20251101"),  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "claude-sonnet-4-5", "anthropic", "Claude Sonnet 4.5",  # 执行一行 Python 代码
    context=200_000, max_output=64_000,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=3.0, output_price=15.0, cache_write_price=3.75, cache_read_price=0.3,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    thinking=True, aliases=("sonnet", "sonnet-4.5", "claude-sonnet-4-5-20250929"),  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "claude-haiku-4-5", "anthropic", "Claude Haiku 4.5",  # 执行一行 Python 代码
    context=200_000, max_output=32_000,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=1.0, output_price=5.0, cache_write_price=1.25, cache_read_price=0.1,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    thinking=True, aliases=("haiku", "haiku-4.5"),  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "claude-3-7-sonnet-20250219", "anthropic", "Claude Sonnet 3.7",  # 执行一行 Python 代码
    context=200_000, max_output=64_000,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=3.0, output_price=15.0, cache_write_price=3.75, cache_read_price=0.3,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    thinking=True, aliases=("sonnet-3.7",),  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "claude-3-5-haiku-latest", "anthropic", "Claude Haiku 3.5",  # 执行一行 Python 代码
    context=200_000, max_output=8192,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=0.8, output_price=4.0, cache_write_price=1.0, cache_read_price=0.08,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    aliases=("haiku-3.5",),  # 给变量 aliases 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码

# -- DeepSeek --------------------------------------------------------------
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "deepseek-chat", "openai", "DeepSeek V3.2",  # 执行一行 Python 代码
    context=128_000, max_output=8192,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=0.28, output_price=0.42, cache_read_price=0.028,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    aliases=("deepseek", "deepseek-v3"),  # 给变量 aliases 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "deepseek-reasoner", "openai", "DeepSeek R1 (reasoner)",  # 执行一行 Python 代码
    context=128_000, max_output=65_536,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=0.55, output_price=2.19, cache_read_price=0.14,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
    thinking=True, aliases=("deepseek-r1",),  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码

# -- OpenAI ---------------------------------------------------------------
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "gpt-4.1", "openai", "GPT-4.1",  # 执行一行 Python 代码
    context=1_000_000, max_output=32_768,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=2.0, output_price=8.0, cache_read_price=0.5,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "gpt-4.1-mini", "openai", "GPT-4.1 mini",  # 执行一行 Python 代码
    context=1_000_000, max_output=32_768,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=0.4, output_price=1.6, cache_read_price=0.1,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "gpt-4o", "openai", "GPT-4o",  # 执行一行 Python 代码
    context=128_000, max_output=16_384,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=2.5, output_price=10.0, cache_read_price=1.25,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "gpt-4o-mini", "openai", "GPT-4o mini",  # 执行一行 Python 代码
    context=128_000, max_output=16_384,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=0.15, output_price=0.6, cache_read_price=0.075,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "o3", "openai", "OpenAI o3",  # 执行一行 Python 代码
    context=200_000, max_output=100_000,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=2.0, output_price=8.0, cache_read_price=0.5, thinking=True,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "o4-mini", "openai", "OpenAI o4-mini",  # 执行一行 Python 代码
    context=200_000, max_output=100_000,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=1.1, output_price=4.4, cache_read_price=0.275, thinking=True,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码

# -- Chinese providers (OpenAI compatible) --------------------------------
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "qwen3-coder-plus", "openai", "Qwen3 Coder Plus",  # 执行一行 Python 代码
    context=256_000, max_output=32_768,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=1.0, output_price=5.0,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "qwen-max", "openai", "Qwen Max",  # 执行一行 Python 代码
    context=32_000, max_output=8192,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=1.6, output_price=6.4,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "kimi-k2-0905-preview", "openai", "Kimi K2",  # 执行一行 Python 代码
    context=256_000, max_output=16_384,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=0.6, output_price=2.5,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码
_add(ModelSpec(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    "glm-4.6", "openai", "GLM-4.6",  # 执行一行 Python 代码
    context=200_000, max_output=16_384,  # 给变量 context 赋值；冒号后面是类型提示，不强制检查
    input_price=0.6, output_price=2.2,  # 给变量 input_price 赋值；冒号后面是类型提示，不强制检查
))  # 执行一行 Python 代码

ALIASES: dict[str, str] = {}  # 给变量 ALIASES 赋值；冒号后面是类型提示，不强制检查
for _spec in MODELS.values():  # 循环遍历：依次取出序列里的每个元素
    for _alias in _spec.aliases:  # 循环遍历：依次取出序列里的每个元素
        ALIASES[_alias.lower()] = _spec.id  # 执行一行 Python 代码


def resolve_model_id(name: str | None) -> str | None:  # 定义函数 resolve_model_id：self 相当于 Java 的 this，必须写在第一个参数
    if not name:  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    key = name.strip()  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
    if key in MODELS:  # 条件判断：条件成立才执行下面缩进的代码
        return key  # 返回结果并结束当前函数；没有值就返回 None
    return ALIASES.get(key.lower())  # 返回结果并结束当前函数；没有值就返回 None


def get_spec(name: str | None) -> ModelSpec | None:  # 定义函数 get_spec：self 相当于 Java 的 this，必须写在第一个参数
    resolved = resolve_model_id(name)  # 给变量 resolved 赋值；冒号后面是类型提示，不强制检查
    return MODELS.get(resolved) if resolved else None  # 返回结果并结束当前函数；没有值就返回 None


def guess_provider(name: str | None) -> str | None:  # 定义函数 guess_provider：self 相当于 Java 的 this，必须写在第一个参数
    spec = get_spec(name)  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
    if spec:  # 条件判断：条件成立才执行下面缩进的代码
        return spec.provider  # 返回结果并结束当前函数；没有值就返回 None
    if not name:  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    lowered = name.lower()  # 给变量 lowered 赋值；冒号后面是类型提示，不强制检查
    if "claude" in lowered:  # 条件判断：条件成立才执行下面缩进的代码
        return "anthropic"  # 返回结果并结束当前函数；没有值就返回 None
    if any(k in lowered for k in ("gpt", "o1", "o3", "o4")):  # 条件判断：条件成立才执行下面缩进的代码
        return "openai"  # 返回结果并结束当前函数；没有值就返回 None
    return None  # 返回结果并结束当前函数；没有值就返回 None


def context_window(name: str | None, default: int = 128_000) -> int:  # 定义函数 context_window：self 相当于 Java 的 this，必须写在第一个参数
    spec = get_spec(name)  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
    return spec.context if spec else default  # 返回结果并结束当前函数；没有值就返回 None


def max_output_tokens(name: str | None, default: int = 8192) -> int:  # 定义函数 max_output_tokens：self 相当于 Java 的 this，必须写在第一个参数
    spec = get_spec(name)  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
    return spec.max_output if spec else default  # 返回结果并结束当前函数；没有值就返回 None


def cost_for_usage(name: str | None, usage) -> float:  # 定义函数 cost_for_usage：self 相当于 Java 的 this，必须写在第一个参数
    spec = get_spec(name)  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
    if not spec:  # 条件判断：条件成立才执行下面缩进的代码
        return 0.0  # 返回结果并结束当前函数；没有值就返回 None
    million = 1_000_000  # 给变量 million 赋值；冒号后面是类型提示，不强制检查
    return (  # 返回结果并结束当前函数；没有值就返回 None
        usage.input_tokens * spec.input_price  # 执行一行 Python 代码
        + usage.output_tokens * spec.output_price  # 执行一行 Python 代码
        + usage.cache_creation_input_tokens * spec.cache_write_price  # 执行一行 Python 代码
        + usage.cache_read_input_tokens * spec.cache_read_price  # 执行一行 Python 代码
    ) / million  # 执行一行 Python 代码


def list_models(provider: str | None = None) -> list[ModelSpec]:  # 定义函数 list_models：self 相当于 Java 的 this，必须写在第一个参数
    specs = [s for s in MODELS.values() if provider is None or s.provider == provider]  # 给变量 specs 赋值；冒号后面是类型提示，不强制检查
    return sorted(specs, key=lambda s: (s.provider, s.label))  # 返回结果并结束当前函数；没有值就返回 None
