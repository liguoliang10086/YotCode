"""供应商工厂：根据配置创建合适的大模型供应商。

Provider factory. 调用 create_provider(config) 时会按优先级选一个实现：
  * 命令行带了 --mock      -> MockProvider（离线模拟，不需要 Key）
  * provider == anthropic  -> AnthropicProvider（Claude 系列）
  * 其他（openai 兼容）    -> OpenAIProvider（DeepSeek / Qwen / Kimi / GLM / Ollama 等）

所有供应商都继承 base.py 里的 Provider，对外提供统一的 stream() 接口，
所以 agent.py 不需要关心当前用的是哪家模型。这里还顺带挂上全局的 API 日志器。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import os  # 导入 os 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from ..apilog import ApiLogger  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from ..httplog import HttpLogger  # 从指定模块导入名称（相对导入时点号表示当前包）
from .anthropic import AnthropicProvider  # 从指定模块导入名称（相对导入时点号表示当前包）
from .base import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    Interrupted,  # 执行一行 Python 代码
    ModelError,  # 执行一行 Python 代码
    Provider,  # 执行一行 Python 代码
    StreamEvent,  # 执行一行 Python 代码
    TextDelta,  # 执行一行 Python 代码
    ThinkingDelta,  # 执行一行 Python 代码
    ToolUseReady,  # 执行一行 Python 代码
    TurnDone,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
from .mock import MockProvider  # 从指定模块导入名称（相对导入时点号表示当前包）
from .openai_compat import OpenAIProvider  # 从指定模块导入名称（相对导入时点号表示当前包）

__all__ = [  # 给变量 __all__ 赋值；冒号后面是类型提示，不强制检查
    "Provider",  # 执行一行 Python 代码
    "StreamEvent",  # 执行一行 Python 代码
    "TextDelta",  # 执行一行 Python 代码
    "ThinkingDelta",  # 执行一行 Python 代码
    "ToolUseReady",  # 执行一行 Python 代码
    "TurnDone",  # 执行一行 Python 代码
    "ModelError",  # 执行一行 Python 代码
    "Interrupted",  # 执行一行 Python 代码
    "create_provider",  # 执行一行 Python 代码
]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


# 同一个进程里所有 provider 共用一套 logger，日志始终追加不清空。
_shared_logger: ApiLogger | None = None  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
_shared_http_logger: HttpLogger | None = None  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
_shared_logger_path: Path | None = None  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用


def _shared_loggers(config: Config) -> tuple[ApiLogger | None, HttpLogger | None]:  # 定义函数 _shared_loggers：self 相当于 Java 的 this，必须写在第一个参数
    """返回进程级共享的 (正文日志, HTTP 报文日志)，按环境变量开关。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    global _shared_logger, _shared_http_logger, _shared_logger_path  # 执行一行 Python 代码
    log_setting = (os.environ.get("YOTCODE_API_LOG") or "1").strip()  # 执行一行 Python 代码
    if log_setting.lower() in ("0", "false", "off", "no"):  # 条件判断：条件成立才执行下面缩进的代码
        return None, None  # 返回结果并结束当前函数；没有值就返回 None
    log_path = (  # 给变量 log_path 赋值；冒号后面是类型提示，不强制检查
        Path(log_setting).expanduser()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        if log_setting != "1"  # 条件判断：条件成立才执行下面缩进的代码
        else config.project_dir / "api-log.txt"  # 否则：上面条件都不成立时执行这里
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if _shared_logger is None or _shared_logger_path != log_path:  # 条件判断：条件成立才执行下面缩进的代码
        _shared_logger = ApiLogger(log_path)  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        _shared_logger.clear()      # 追加一条"新会话开始"分隔，不清空历史
        # HTTP 原始报日志文件与正文日志同目录，固定名 api-http.txt
        http_path = log_path.parent / "api-http.txt"  # 给变量 http_path 赋值；冒号后面是类型提示，不强制检查
        _shared_http_logger = HttpLogger(http_path)  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        _shared_http_logger.clear()  # 同上：追加分隔标记，不清空历史
        _shared_logger_path = log_path  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    return _shared_logger, _shared_http_logger  # 返回结果并结束当前函数；没有值就返回 None


def create_provider(config: Config) -> Provider:  # 定义函数 create_provider：self 相当于 Java 的 this，必须写在第一个参数
    provider: Provider  # 执行一行 Python 代码
    if config.mock:  # 条件判断：条件成立才执行下面缩进的代码
        provider = MockProvider(  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
            model=config.model if config.model else "mock-claude",  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
            max_tokens=config.max_tokens,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    elif config.provider == "anthropic":  # 否则如果：前面条件都不成立时，再判断这个条件
        provider = AnthropicProvider(  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
            api_key=config.api_key or "",  # 给变量 api_key 赋值；冒号后面是类型提示，不强制检查
            base_url=config.base_url,  # 给变量 base_url 赋值；冒号后面是类型提示，不强制检查
            model=config.model,  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
            max_tokens=config.max_tokens,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    else:  # 否则：上面条件都不成立时执行这里
        provider = OpenAIProvider(  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
            api_key=config.api_key or "",  # 给变量 api_key 赋值；冒号后面是类型提示，不强制检查
            base_url=config.base_url,  # 给变量 base_url 赋值；冒号后面是类型提示，不强制检查
            model=config.model,  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
            max_tokens=config.max_tokens,  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    logger, http_logger = _shared_loggers(config)  # 执行一行 Python 代码
    if logger:  # 条件判断：条件成立才执行下面缩进的代码
        provider.set_logger(logger)  # 执行一行 Python 代码
    if http_logger:  # 条件判断：条件成立才执行下面缩进的代码
        provider._http_logger = http_logger  # 执行一行 Python 代码
    return provider  # 返回结果并结束当前函数；没有值就返回 None
