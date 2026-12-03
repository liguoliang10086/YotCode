"""配置系统：设置文件合并、环境变量、API Key 与模型/供应商解析。

配置优先级（从低到高，后者覆盖前者）：
  1. 代码内置默认值 DEFAULT_SETTINGS
  2. ~/.yotcode/settings.json
  3. <项目>/.yotcode/settings.json
  4. <项目>/.yotcode/settings.local.json
  5. 命令行参数（--model / --provider / --api-key ...）

只读取 YotCode 自己的 .yotcode 目录；Claude Code 的 .claude/settings.json
不会被当作配置来源，避免两个工具的全局设置互相串味。

凭据查找顺序：真实环境变量 > .env 文件 > settings.json 的 env 字段 >
settings.json 的 providers.*.apiKey。真实环境变量永远优先，避免仓库里的
.env 意外覆盖 shell 中已经导出的值。

OpenAI 兼容供应商（DeepSeek/Qwen/Kimi/GLM/Ollama/vLLM）共用同一个
OpenAIProvider，只是 base_url 与 model 不同；具体推断逻辑见 build_config()。

小白导读：
  这个文件回答三个问题：“我用什么模型？”“Key 和接口地址从哪来？”“用户还能
  改哪些行为？”它按固定优先级把默认值、用户配置、项目配置、命令行参数叠在一起；
  build_config() 是最终出口，返回一个 Config 对象，后面所有模块都只看这个对象。
  把决策集中在这里，可以避免每个文件各自读环境变量、各自猜模型。

Java 背景速览（本文件常见写法）
--------------------------------
* ``@dataclass``：自动生成构造器/相等判断等，类似 Lombok @Data。
* ``@property``：方法当属性用，例如 ``cfg.home`` 实际调用 home() 方法。
* ``a or b or c``：链式默认值——取第一个“非空/真”的值。Java 里要写多层三元表达式
  或 Optional.orElse；Python 用 or 串起来就行。注意空字符串、0、None 都会被视为“假”。
* ``settings.get("model") or ""``：dict.get 取不到就返回默认空串，再 or 做兜底。
* ``json.loads(json.dumps(obj))``：快速深拷贝一份纯字典数据，避免改到原对象；
  Java 里通常要手写序列化/克隆。
* ``**kwargs``：把字典展开成关键字参数；``f(**{"a":1})`` 等价于 ``f(a=1)``。
* ``str | None``：类型提示“可以是字符串，也可以是 None”，类似 Java 的 @Nullable。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

from . import models  # 从指定模块导入名称（相对导入时点号表示当前包）
from .console_font import resolve_font_size  # 从指定模块导入名称（相对导入时点号表示当前包）
from .utils import deep_merge, load_dotenv, read_text  # 从指定模块导入名称（相对导入时点号表示当前包）

APP_NAME = "yotcode"  # 给变量 APP_NAME 赋值；冒号后面是类型提示，不强制检查
DEFAULT_ANTHROPIC_BASE = "https://api.anthropic.com"  # 给变量 DEFAULT_ANTHROPIC_BASE 赋值；冒号后面是类型提示，不强制检查
DEFAULT_OPENAI_BASE = "https://api.openai.com/v1"  # 给变量 DEFAULT_OPENAI_BASE 赋值；冒号后面是类型提示，不强制检查
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-5"  # 给变量 DEFAULT_ANTHROPIC_MODEL 赋值；冒号后面是类型提示，不强制检查
DEFAULT_OPENAI_MODEL = "gpt-4.1"  # 给变量 DEFAULT_OPENAI_MODEL 赋值；冒号后面是类型提示，不强制检查
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"  # 给变量 DEFAULT_DEEPSEEK_MODEL 赋值；冒号后面是类型提示，不强制检查

PERMISSION_MODES = ("default", "acceptEdits", "plan", "bypassPermissions")  # 给变量 PERMISSION_MODES 赋值；冒号后面是类型提示，不强制检查


def home_dir() -> Path:  # 定义函数 home_dir：self 相当于 Java 的 this，必须写在第一个参数
    """用户级配置根目录（默认 ~/.yotcode）。

    可以通过 YOTCODE_HOME 环境变量覆盖。
    """
    raw = os.environ.get("YOTCODE_HOME")  # 读取环境变量，不存在时返回 None 或默认值
    if raw:  # 条件判断：条件成立才执行下面缩进的代码
        return Path(os.path.expanduser(raw))  # 返回结果并结束当前函数；没有值就返回 None
    return Path.home() / f".{APP_NAME}"  # 返回结果并结束当前函数；没有值就返回 None


def project_config_dir(cwd: Path) -> Path:  # 定义函数 project_config_dir：self 相当于 Java 的 this，必须写在第一个参数
    """项目级配置目录（<项目>/.yotcode）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    return Path(cwd) / f".{APP_NAME}"  # 返回结果并结束当前函数；没有值就返回 None


def _strip_json_comments(text: str) -> str:  # 定义函数 _strip_json_comments：self 相当于 Java 的 this，必须写在第一个参数
    """去掉 // 与 /* */ 注释，保留字符串里的 //（URL 不会被误删）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    out: list[str] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    in_string = False  # 给变量 in_string 赋值；冒号后面是类型提示，不强制检查
    escaped = False  # 给变量 escaped 赋值；冒号后面是类型提示，不强制检查
    i = 0  # 给变量 i 赋值；冒号后面是类型提示，不强制检查
    while i < len(text):  # 循环：只要条件成立就反复执行
        ch = text[i]  # 给变量 ch 赋值；冒号后面是类型提示，不强制检查
        if in_string:  # 条件判断：条件成立才执行下面缩进的代码
            out.append(ch)  # 往列表末尾追加一个元素
            if escaped:  # 条件判断：条件成立才执行下面缩进的代码
                escaped = False  # 给变量 escaped 赋值；冒号后面是类型提示，不强制检查
            elif ch == "\\":  # 否则如果：前面条件都不成立时，再判断这个条件
                escaped = True  # 给变量 escaped 赋值；冒号后面是类型提示，不强制检查
            elif ch == '"':  # 否则如果：前面条件都不成立时，再判断这个条件
                in_string = False  # 给变量 in_string 赋值；冒号后面是类型提示，不强制检查
            i += 1  # 执行一行 Python 代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if ch == '"':  # 条件判断：条件成立才执行下面缩进的代码
            in_string = True  # 给变量 in_string 赋值；冒号后面是类型提示，不强制检查
            out.append(ch)  # 往列表末尾追加一个元素
            i += 1  # 执行一行 Python 代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if ch == "/" and i + 1 < len(text) and text[i + 1] == "/":  # 条件判断：条件成立才执行下面缩进的代码
            while i < len(text) and text[i] != "\n":  # 循环：只要条件成立就反复执行
                i += 1  # 执行一行 Python 代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if ch == "/" and i + 1 < len(text) and text[i + 1] == "*":  # 条件判断：条件成立才执行下面缩进的代码
            i += 2  # 执行一行 Python 代码
            while i + 1 < len(text) and not (text[i] == "*" and text[i + 1] == "/"):  # 循环：只要条件成立就反复执行
                i += 1  # 执行一行 Python 代码
            i += 2  # 执行一行 Python 代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        out.append(ch)  # 往列表末尾追加一个元素
        i += 1  # 执行一行 Python 代码
    return "".join(out)  # 返回结果并结束当前函数；没有值就返回 None


def _remove_trailing_commas(text: str) -> str:  # 定义函数 _remove_trailing_commas：self 相当于 Java 的 this，必须写在第一个参数
    """删除 } / ] 前的尾随逗号（只作用于注释已剥离后的文本）。

    模板里最后一个启用的字段后面常留着逗号，后面还隔着若干注释行；
    先去注释再去逗号才能覆盖这种情况，同时不碰字符串里的内容。
    """
    out: list[str] = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
    in_string = False  # 给变量 in_string 赋值；冒号后面是类型提示，不强制检查
    escaped = False  # 给变量 escaped 赋值；冒号后面是类型提示，不强制检查
    i = 0  # 给变量 i 赋值；冒号后面是类型提示，不强制检查
    while i < len(text):  # 循环：只要条件成立就反复执行
        ch = text[i]  # 给变量 ch 赋值；冒号后面是类型提示，不强制检查
        if in_string:  # 条件判断：条件成立才执行下面缩进的代码
            out.append(ch)  # 往列表末尾追加一个元素
            if escaped:  # 条件判断：条件成立才执行下面缩进的代码
                escaped = False  # 给变量 escaped 赋值；冒号后面是类型提示，不强制检查
            elif ch == "\\":  # 否则如果：前面条件都不成立时，再判断这个条件
                escaped = True  # 给变量 escaped 赋值；冒号后面是类型提示，不强制检查
            elif ch == '"':  # 否则如果：前面条件都不成立时，再判断这个条件
                in_string = False  # 给变量 in_string 赋值；冒号后面是类型提示，不强制检查
            i += 1  # 执行一行 Python 代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if ch == '"':  # 条件判断：条件成立才执行下面缩进的代码
            in_string = True  # 给变量 in_string 赋值；冒号后面是类型提示，不强制检查
            out.append(ch)  # 往列表末尾追加一个元素
            i += 1  # 执行一行 Python 代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if ch == ",":  # 条件判断：条件成立才执行下面缩进的代码
            j = i + 1  # 给变量 j 赋值；冒号后面是类型提示，不强制检查
            while j < len(text) and text[j].isspace():  # 循环：只要条件成立就反复执行
                j += 1  # 执行一行 Python 代码
            if j < len(text) and text[j] in "}]":  # 条件判断：条件成立才执行下面缩进的代码
                i += 1  # 执行一行 Python 代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        out.append(ch)  # 往列表末尾追加一个元素
        i += 1  # 执行一行 Python 代码
    return "".join(out)  # 返回结果并结束当前函数；没有值就返回 None


def load_json_file(path: Path) -> dict[str, Any]:  # 定义函数 load_json_file：self 相当于 Java 的 this，必须写在第一个参数
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        text, _, _ = read_text(path)  # 执行一行 Python 代码
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return {}  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        data = json.loads(_remove_trailing_commas(_strip_json_comments(text)))  # 把 JSON 字符串解析成 Python 字典/列表
        return data if isinstance(data, dict) else {}  # 返回结果并结束当前函数；没有值就返回 None
    except json.JSONDecodeError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        # 静默忽略会让用户以为配置生效了，实际却跑着默认值。明确提示出来。
        sys.stderr.write(f"[yotcode] 忽略无效配置文件 {path}: {exc}\n")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        return {}  # 返回结果并结束当前函数；没有值就返回 None


def settings_paths(cwd: Path) -> list[Path]:  # 定义函数 settings_paths：self 相当于 Java 的 this，必须写在第一个参数
    """返回按优先级从低到高排列的设置文件路径。

    后面的文件覆盖前面的标量配置；permissions 的 allow/deny/ask 与 hooks
    列表则在 deep_merge() 中做“追加合并”，所以全局 deny 规则不会被项目配置清掉。
    """
    hd = home_dir()  # 给变量 hd 赋值；冒号后面是类型提示，不强制检查
    paths = [  # 给变量 paths 赋值；冒号后面是类型提示，不强制检查
        hd / "settings.json",  # 执行一行 Python 代码
        project_config_dir(cwd) / "settings.json",  # 执行一行 Python 代码
        project_config_dir(cwd) / "settings.local.json",  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    # cwd 恰好是用户家目录时，全局与项目配置会指向同一个文件；去重只为
    # 让 settings_files 列表干净，不影响合并结果。
    seen: set[Path] = set()  # 给变量 seen 赋值；冒号后面是类型提示，不强制检查
    unique: list[Path] = []  # 给变量 unique 赋值；冒号后面是类型提示，不强制检查
    for path in paths:  # 循环遍历：依次取出序列里的每个元素
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            resolved = path.resolve()  # 把路径展开成绝对路径（含 ~、.、.. 都规范化）
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            resolved = path  # 给变量 resolved 赋值；冒号后面是类型提示，不强制检查
        if resolved not in seen:  # 条件判断：条件成立才执行下面缩进的代码
            seen.add(resolved)  # 执行一行 Python 代码
            unique.append(path)  # 往列表末尾追加一个元素
    return unique  # 返回结果并结束当前函数；没有值就返回 None


DEFAULT_SETTINGS: dict[str, Any] = {  # 给变量 DEFAULT_SETTINGS 赋值；冒号后面是类型提示，不强制检查
    "model": None,  # 执行一行 Python 代码
    "provider": None,  # 执行一行 Python 代码
    "smallModel": None,  # 执行一行 Python 代码
    "maxTokens": 8192,  # 执行一行 Python 代码
    "maxTurns": 60,  # 执行一行 Python 代码
    "permissionMode": "default",  # 执行一行 Python 代码
    "autoCompact": True,  # 执行一行 Python 代码
    "compactThreshold": 0.82,  # 执行一行 Python 代码
    "shell": None,  # 执行一行 Python 代码
    "theme": "yotcode",  # 执行一行 Python 代码
    "temperature": None,  # 执行一行 Python 代码
    "systemPromptAppend": "",  # 执行一行 Python 代码
    "autoApproveEdits": False,  # 执行一行 Python 代码
    "thinking": True,  # 执行一行 Python 代码
    "permissions": {  # 执行一行 Python 代码
        "allow": [],  # 执行一行 Python 代码
        "deny": [],  # 执行一行 Python 代码
        "ask": [],  # 执行一行 Python 代码
        "additionalDirectories": [],  # 执行一行 Python 代码
    },  # 执行一行 Python 代码
    "hooks": {},  # 执行一行 Python 代码
    "mcpServers": {},  # 执行一行 Python 代码
    "env": {},  # 执行一行 Python 代码
    "providers": {},  # 执行一行 Python 代码
    "webSearch": {"provider": None},  # 执行一行 Python 代码
    "ui": {  # 执行一行 Python 代码
        "showTips": True,  # 执行一行 Python 代码
        "showThinking": True,  # 执行一行 Python 代码
        "compactOutput": False,  # 执行一行 Python 代码
        # 改文件之前是否自动留检查点（/revert 回退要用）。false = 关掉。
        "checkpoints": True,  # 执行一行 Python 代码
        # 经典 conhost 的终端字号（像素高）。null = 用程序默认值。
        # 也可以写进 .env：YOTCODE_FONT_SIZE=14
        "fontSize": None,  # 执行一行 Python 代码
    },  # 执行一行 Python 代码
}  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
# The "hooks" list-merge in deep_merge only fires for dict values; keep a copy
# of the pristine defaults.
_BASE_SETTINGS = json.loads(json.dumps(DEFAULT_SETTINGS))  # 把 JSON 字符串解析成 Python 字典/列表


def default_shell() -> str:  # 定义函数 default_shell：self 相当于 Java 的 this，必须写在第一个参数
    configured = os.environ.get("YOTCODE_SHELL")  # 读取环境变量，不存在时返回 None 或默认值
    if configured:  # 条件判断：条件成立才执行下面缩进的代码
        return configured  # 返回结果并结束当前函数；没有值就返回 None
    if os.name == "nt":  # 条件判断：条件成立才执行下面缩进的代码
        bash = shutil.which("bash")  # 给变量 bash 赋值；冒号后面是类型提示，不强制检查
        if not bash:  # 条件判断：条件成立才执行下面缩进的代码
            for candidate in (  # 循环遍历：依次取出序列里的每个元素
                r"C:\Program Files\Git\bin\bash.exe",  # 执行一行 Python 代码
                r"C:\Program Files\Git\usr\bin\bash.exe",  # 执行一行 Python 代码
                r"C:\Program Files (x86)\Git\bin\bash.exe",  # 执行一行 Python 代码
            ):  # 执行一行 Python 代码
                if os.path.isfile(candidate):  # 条件判断：条件成立才执行下面缩进的代码
                    bash = candidate  # 给变量 bash 赋值；冒号后面是类型提示，不强制检查
                    break  # 跳出当前循环，不再继续
        if bash:  # 条件判断：条件成立才执行下面缩进的代码
            return bash  # 返回结果并结束当前函数；没有值就返回 None
        return "powershell"  # 返回结果并结束当前函数；没有值就返回 None
    return os.environ.get("SHELL") or "/bin/bash"  # 返回结果并结束当前函数；没有值就返回 None


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class Config:  # 定义类 Config
    cwd: Path  # 执行一行 Python 代码
    model: str = DEFAULT_ANTHROPIC_MODEL  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
    provider: str = "anthropic"  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
    small_model: str = DEFAULT_ANTHROPIC_MODEL  # 给变量 small_model 赋值；冒号后面是类型提示，不强制检查
    max_tokens: int = 8192  # 给变量 max_tokens 赋值；冒号后面是类型提示，不强制检查
    max_turns: int = 200  # 给变量 max_turns 赋值；冒号后面是类型提示，不强制检查
    permission_mode: str = "default"  # 给变量 permission_mode 赋值；冒号后面是类型提示，不强制检查
    auto_compact: bool = True  # 给变量 auto_compact 赋值；冒号后面是类型提示，不强制检查
    compact_threshold: float = 0.82  # 给变量 compact_threshold 赋值；冒号后面是类型提示，不强制检查
    shell: str = ""  # 给变量 shell 赋值；冒号后面是类型提示，不强制检查
    theme: str = "yotcode"  # 给变量 theme 赋值；冒号后面是类型提示，不强制检查
    temperature: float | None = None  # 给变量 temperature 赋值；冒号后面是类型提示，不强制检查
    system_prompt_append: str = ""  # 给变量 system_prompt_append 赋值；冒号后面是类型提示，不强制检查
    thinking: bool = True  # 给变量 thinking 赋值；冒号后面是类型提示，不强制检查
    permissions: dict[str, list[str]] = field(default_factory=dict)  # 给变量 permissions 赋值；冒号后面是类型提示，不强制检查
    hooks: dict[str, Any] = field(default_factory=dict)  # 给变量 hooks 赋值；冒号后面是类型提示，不强制检查
    mcp_servers: dict[str, Any] = field(default_factory=dict)  # 给变量 mcp_servers 赋值；冒号后面是类型提示，不强制检查
    env: dict[str, str] = field(default_factory=dict)  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
    ui: dict[str, Any] = field(default_factory=dict)  # 给变量 ui 赋值；冒号后面是类型提示，不强制检查
    # 经典 conhost 的终端字号；None = 用 console_font.DEFAULT_TARGET。
    font_size: int | None = None  # 给变量 font_size 赋值；冒号后面是类型提示，不强制检查
    allowed_tools: list[str] = field(default_factory=list)  # 给变量 allowed_tools 赋值；冒号后面是类型提示，不强制检查
    disallowed_tools: list[str] = field(default_factory=list)  # 给变量 disallowed_tools 赋值；冒号后面是类型提示，不强制检查
    api_key: str | None = None  # 给变量 api_key 赋值；冒号后面是类型提示，不强制检查
    base_url: str = DEFAULT_ANTHROPIC_BASE  # 给变量 base_url 赋值；冒号后面是类型提示，不强制检查
    mock: bool = False  # 给变量 mock 赋值；冒号后面是类型提示，不强制检查
    verbose: bool = False  # 给变量 verbose 赋值；冒号后面是类型提示，不强制检查
    debug: bool = False  # 给变量 debug 赋值；冒号后面是类型提示，不强制检查
    settings_files: list[str] = field(default_factory=list)  # 给变量 settings_files 赋值；冒号后面是类型提示，不强制检查
    loaded_settings: dict[str, Any] = field(default_factory=dict)  # 给变量 loaded_settings 赋值；冒号后面是类型提示，不强制检查
    web_search_provider: str | None = None  # 给变量 web_search_provider 赋值；冒号后面是类型提示，不强制检查
    extra: dict[str, Any] = field(default_factory=dict)  # 给变量 extra 赋值；冒号后面是类型提示，不强制检查

    # -- derived -----------------------------------------------------------
    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def spec(self) -> models.ModelSpec | None:  # 定义函数 spec：self 相当于 Java 的 this，必须写在第一个参数
        return models.get_spec(self.model)  # 返回结果并结束当前函数；没有值就返回 None

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def context_window(self) -> int:  # 定义函数 context_window：self 相当于 Java 的 this，必须写在第一个参数
        return models.context_window(self.model)  # 返回结果并结束当前函数；没有值就返回 None

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def home(self) -> Path:  # 定义函数 home：self 相当于 Java 的 this，必须写在第一个参数
        return home_dir()  # 返回结果并结束当前函数；没有值就返回 None

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def project_dir(self) -> Path:  # 定义函数 project_dir：self 相当于 Java 的 this，必须写在第一个参数
        return project_config_dir(self.cwd)  # 返回结果并结束当前函数；没有值就返回 None

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def checkpoints_enabled(self) -> bool:  # 定义函数 checkpoints_enabled：self 相当于 Java 的 this，必须写在第一个参数
        """是否在改文件之前自动留检查点（可以用 ui.checkpoints 关掉）。

        关掉以后 /revert 就没东西可退了，但能省下磁盘占用。
        """
        return bool(self.ui.get("checkpoints", True))  # 返回结果并结束当前函数；没有值就返回 None

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def session_dir(self) -> Path:  # 定义函数 session_dir：self 相当于 Java 的 this，必须写在第一个参数
        from .utils import slug_path  # 从指定模块导入名称（相对导入时点号表示当前包）

        return home_dir() / "projects" / slug_path(self.cwd)  # 返回结果并结束当前函数；没有值就返回 None

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def model_label(self) -> str:  # 定义函数 model_label：self 相当于 Java 的 this，必须写在第一个参数
        spec = self.spec  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
        return spec.label if spec else self.model  # 返回结果并结束当前函数；没有值就返回 None

    def model_context_label(self) -> str:  # 定义函数 model_context_label：self 相当于 Java 的 this，必须写在第一个参数
        spec = self.spec  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
        return spec.context_label if spec else "?"  # 返回结果并结束当前函数；没有值就返回 None

    def provider_ready(self) -> bool:  # 定义函数 provider_ready：self 相当于 Java 的 this，必须写在第一个参数
        """是否具备发起模型请求的条件。

        本地推理服务（Ollama / vLLM / LM Studio）通常不需要 API Key，
        因此 localhost、127.0.0.1 等地址即使没有 key 也视为可用。
        """
        if self.mock or self.api_key:  # 条件判断：条件成立才执行下面缩进的代码
            return True  # 返回结果并结束当前函数；没有值就返回 None
        base = (self.base_url or "").lower()  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
        return any(host in base for host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"))  # 返回结果并结束当前函数；没有值就返回 None

    def ensure_dirs(self) -> None:  # 定义函数 ensure_dirs：self 相当于 Java 的 this，必须写在第一个参数
        for path in (home_dir(), self.session_dir, home_dir() / "logs"):  # 循环遍历：依次取出序列里的每个元素
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                path.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
            except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                pass  # 空语句：什么都不做，仅用于占位保证语法完整
        # 首次运行时在用户目录生成全注释的 .env / settings.json 模板，
        # 用户想启用哪个参数就取消哪行注释。已存在的文件绝不覆盖。
        # 延迟导入以避免 setup.py <-> config.py 循环导入。
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            from .setup import ensure_user_templates  # 从指定模块导入名称（相对导入时点号表示当前包）
            ensure_user_templates()  # 执行一行 Python 代码
        except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整

    def describe(self) -> str:  # 定义函数 describe：self 相当于 Java 的 this，必须写在第一个参数
        return (  # 返回结果并结束当前函数；没有值就返回 None
            f"model={self.model} provider={self.provider} "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            f"mode={self.permission_mode} cwd={self.cwd}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def to_settings_dict(self) -> dict[str, Any]:  # 定义函数 to_settings_dict：self 相当于 Java 的 this，必须写在第一个参数
        return {  # 返回结果并结束当前函数；没有值就返回 None
            "model": self.model,  # 执行一行 Python 代码
            "provider": self.provider,  # 执行一行 Python 代码
            "permissionMode": self.permission_mode,  # 执行一行 Python 代码
            "shell": self.shell,  # 执行一行 Python 代码
            "theme": self.theme,  # 执行一行 Python 代码
            "maxTokens": self.max_tokens,  # 执行一行 Python 代码
            "maxTurns": self.max_turns,  # 执行一行 Python 代码
            "autoCompact": self.auto_compact,  # 执行一行 Python 代码
            "thinking": self.thinking,  # 执行一行 Python 代码
            "permissions": {  # 执行一行 Python 代码
                "allow": list(self.permissions.get("allow", [])),  # 安全读取字典的值：键不存在时返回默认值而不报错
                "deny": list(self.permissions.get("deny", [])),  # 安全读取字典的值：键不存在时返回默认值而不报错
                "ask": list(self.permissions.get("ask", [])),  # 安全读取字典的值：键不存在时返回默认值而不报错
                "additionalDirectories": list(  # 执行一行 Python 代码
                    self.permissions.get("additionalDirectories", [])  # 安全读取字典的值：键不存在时返回默认值而不报错
                ),  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "hooks": self.hooks,  # 执行一行 Python 代码
            "mcpServers": self.mcp_servers,  # 执行一行 Python 代码
        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def load_settings(cwd: Path) -> tuple[dict[str, Any], list[str]]:  # 定义函数 load_settings：self 相当于 Java 的 this，必须写在第一个参数
    merged = json.loads(json.dumps(_BASE_SETTINGS))  # 把 JSON 字符串解析成 Python 字典/列表
    used: list[str] = []  # 给变量 used 赋值；冒号后面是类型提示，不强制检查
    for path in settings_paths(cwd):  # 循环遍历：依次取出序列里的每个元素
        if path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            data = load_json_file(path)  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
            if data:  # 条件判断：条件成立才执行下面缩进的代码
                merged = deep_merge(merged, data)  # 给变量 merged 赋值；冒号后面是类型提示，不强制检查
                used.append(str(path))  # 往列表末尾追加一个元素
    return merged, used  # 返回结果并结束当前函数；没有值就返回 None


def _env_value(name: str, settings_env: dict[str, str]) -> str | None:  # 定义函数 _env_value：self 相当于 Java 的 this，必须写在第一个参数
    return os.environ.get(name) or settings_env.get(name) or None  # 返回结果并结束当前函数；没有值就返回 None


def _infer_openai_defaults(base_url: str | None) -> tuple[str | None, str]:  # 定义函数 _infer_openai_defaults：self 相当于 Java 的 this，必须写在第一个参数
    """根据 base_url 猜测该服务商常用的默认模型。

    返回 (建议模型, 规范化后的 base_url)。例如只设置 DEEPSEEK_API_KEY 时，
    会得到 ("deepseek-chat", "https://api.deepseek.com/v1")，用户无需再写 --model。
    未知服务商返回 (None, base)，由 DEFAULT_OPENAI_MODEL 兜底。
    """
    base = (base_url or "").rstrip("/")  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
    lowered = base.lower()  # 给变量 lowered 赋值；冒号后面是类型提示，不强制检查
    if not base:  # 条件判断：条件成立才执行下面缩进的代码
        return None, DEFAULT_OPENAI_BASE  # 返回结果并结束当前函数；没有值就返回 None
    if "deepseek" in lowered:  # 条件判断：条件成立才执行下面缩进的代码
        return DEFAULT_DEEPSEEK_MODEL, base  # 返回结果并结束当前函数；没有值就返回 None
    if "dashscope" in lowered or "aliyuncs" in lowered:  # 条件判断：条件成立才执行下面缩进的代码
        return "qwen3-coder-plus", base  # 返回结果并结束当前函数；没有值就返回 None
    if "moonshot" in lowered:  # 条件判断：条件成立才执行下面缩进的代码
        return "kimi-k2-0905-preview", base  # 返回结果并结束当前函数；没有值就返回 None
    if "zhipu" in lowered or "bigmodel" in lowered:  # 条件判断：条件成立才执行下面缩进的代码
        return "glm-4.6", base  # 返回结果并结束当前函数；没有值就返回 None
    if "localhost" in lowered or "127.0.0.1" in lowered:  # 条件判断：条件成立才执行下面缩进的代码
        return None, base  # 返回结果并结束当前函数；没有值就返回 None
    return None, base  # 返回结果并结束当前函数；没有值就返回 None


def build_config(  # 定义函数 build_config：self 相当于 Java 的 this，必须写在第一个参数
    cwd: Path,  # 执行一行 Python 代码
    *,  # 执行一行 Python 代码
    model: str | None = None,  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
    provider: str | None = None,  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
    permission_mode: str | None = None,  # 给变量 permission_mode 赋值；冒号后面是类型提示，不强制检查
    allowed_tools: list[str] | None = None,  # 给变量 allowed_tools 赋值；冒号后面是类型提示，不强制检查
    disallowed_tools: list[str] | None = None,  # 给变量 disallowed_tools 赋值；冒号后面是类型提示，不强制检查
    max_turns: int | None = None,  # 给变量 max_turns 赋值；冒号后面是类型提示，不强制检查
    mock: bool = False,  # 给变量 mock 赋值；冒号后面是类型提示，不强制检查
    verbose: bool = False,  # 给变量 verbose 赋值；冒号后面是类型提示，不强制检查
    debug: bool = False,  # 给变量 debug 赋值；冒号后面是类型提示，不强制检查
    api_key: str | None = None,  # 给变量 api_key 赋值；冒号后面是类型提示，不强制检查
    base_url: str | None = None,  # 给变量 base_url 赋值；冒号后面是类型提示，不强制检查
    system_prompt_append: str | None = None,  # 给变量 system_prompt_append 赋值；冒号后面是类型提示，不强制检查
    env_overrides: dict[str, str] | None = None,  # 给变量 env_overrides 赋值；冒号后面是类型提示，不强制检查
) -> Config:  # 执行一行 Python 代码
    """把所有配置来源合并、推断出最终模型/供应商/密钥，返回唯一的配置对象 Config。

    这里是“配置系统的出口”：后面的 Agent、Provider、UI 都只接收这个对象，
    不再自己读 settings.json 或环境变量。
    """
    # Path(cwd).resolve() 做两件事：
    #   1. 把字符串变成 Path 对象（不只是字符串，能调用 .exists() / / 拼接等）；
    #   2. resolve() 展开 ~、环境变量、. 和 ..，并转成绝对路径。
    #      例如 Path("../YotCode").resolve() -> C:\Users\LGL\YotCode
    # 为什么要绝对化？因为后面要按这个目录找 .yotcode/settings.json、
    # 存会话、显示相对路径；如果路径里混着 . 和 ..，不同地方算出来的结果会不一致。
    # Java 里类似 Paths.get(cwd).toAbsolutePath().normalize()。
    cwd = Path(cwd).resolve()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    settings, used_files = load_settings(cwd)  # 执行一行 Python 代码

    # .env 文件：先项目根目录，再 ~/.yotcode/.env。
    # 只补充真实环境变量里不存在的键，绝不覆盖 shell 中已经导出的值。
    dotenv: dict[str, str] = {}  # 给变量 dotenv 赋值；冒号后面是类型提示，不强制检查
    for dotenv_path in (Path(cwd) / ".env", home_dir() / ".env"):  # 循环遍历：依次取出序列里的每个元素
        if dotenv_path.is_file():  # 条件判断：条件成立才执行下面缩进的代码
            for key, value in load_dotenv(dotenv_path).items():  # 循环遍历：依次取出序列里的每个元素
                if key not in os.environ:  # 条件判断：条件成立才执行下面缩进的代码
                    dotenv[key] = value  # 执行一行 Python 代码
    settings_env = {**dotenv, **(settings.get("env") or {}), **(env_overrides or {})}  # 安全读取字典的值：键不存在时返回默认值而不报错

    providers_cfg = settings.get("providers") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错

    # ---- 凭据与 API 地址 ----------------------------------------------
    # 不同厂商共用 OpenAI 协议，但 key 的环境变量名不同。
    # 只设置 DEEPSEEK_API_KEY 也能工作：下面会自动补上 DeepSeek 的 base_url。
    anthropic_cfg = providers_cfg.get("anthropic") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错
    openai_cfg = providers_cfg.get("openai") or {}  # 安全读取字典的值：键不存在时返回默认值而不报错

    anthropic_key = (  # 给变量 anthropic_key 赋值；冒号后面是类型提示，不强制检查
        api_key  # 执行一行 Python 代码
        if provider == "anthropic" and api_key  # 条件判断：条件成立才执行下面缩进的代码
        else _env_value("ANTHROPIC_API_KEY", settings_env)  # 否则：上面条件都不成立时执行这里
        or _env_value("ANTHROPIC_AUTH_TOKEN", settings_env)  # 执行一行 Python 代码
        or anthropic_cfg.get("apiKey")  # 安全读取字典的值：键不存在时返回默认值而不报错
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    openai_key = (  # 给变量 openai_key 赋值；冒号后面是类型提示，不强制检查
        api_key  # 执行一行 Python 代码
        if provider == "openai" and api_key  # 条件判断：条件成立才执行下面缩进的代码
        else _env_value("YOTCODE_API_KEY", settings_env)  # 否则：上面条件都不成立时执行这里
        or _env_value("OPENAI_API_KEY", settings_env)  # 执行一行 Python 代码
        or _env_value("DEEPSEEK_API_KEY", settings_env)  # 执行一行 Python 代码
        or _env_value("DASHSCOPE_API_KEY", settings_env)  # 执行一行 Python 代码
        or _env_value("MOONSHOT_API_KEY", settings_env)  # 执行一行 Python 代码
        or _env_value("ZHIPUAI_API_KEY", settings_env)  # 执行一行 Python 代码
        or openai_cfg.get("apiKey")  # 安全读取字典的值：键不存在时返回默认值而不报错
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    # --base-url 是“无论最终选中哪个供应商都用这个地址”，因此这里直接用它
    # 覆盖对应分支；否则只传 --base-url --model 时地址会被悄悄忽略。
    an_base = (  # 给变量 an_base 赋值；冒号后面是类型提示，不强制检查
        base_url  # 执行一行 Python 代码
        or _env_value("ANTHROPIC_BASE_URL", settings_env)  # 执行一行 Python 代码
        or anthropic_cfg.get("baseUrl")  # 安全读取字典的值：键不存在时返回默认值而不报错
        or DEFAULT_ANTHROPIC_BASE  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    oa_base = (  # 给变量 oa_base 赋值；冒号后面是类型提示，不强制检查
        base_url  # 执行一行 Python 代码
        or _env_value("OPENAI_BASE_URL", settings_env)  # 执行一行 Python 代码
        or openai_cfg.get("baseUrl")  # 安全读取字典的值：键不存在时返回默认值而不报错
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if not oa_base and _env_value("DEEPSEEK_API_KEY", settings_env):  # 条件判断：条件成立才执行下面缩进的代码
        oa_base = "https://api.deepseek.com/v1"  # 给变量 oa_base 赋值；冒号后面是类型提示，不强制检查
    elif not oa_base and _env_value("DASHSCOPE_API_KEY", settings_env):  # 否则如果：前面条件都不成立时，再判断这个条件
        oa_base = "https://dashscope.aliyuncs.com/compatible-mode/v1"  # 给变量 oa_base 赋值；冒号后面是类型提示，不强制检查
    elif not oa_base and _env_value("MOONSHOT_API_KEY", settings_env):  # 否则如果：前面条件都不成立时，再判断这个条件
        oa_base = "https://api.moonshot.cn/v1"  # 给变量 oa_base 赋值；冒号后面是类型提示，不强制检查
    elif not oa_base and _env_value("ZHIPUAI_API_KEY", settings_env):  # 否则如果：前面条件都不成立时，再判断这个条件
        oa_base = "https://open.bigmodel.cn/api/paas/v4"  # 给变量 oa_base 赋值；冒号后面是类型提示，不强制检查
    oa_base = oa_base or DEFAULT_OPENAI_BASE  # 给变量 oa_base 赋值；冒号后面是类型提示，不强制检查
    oa_suggested_model, oa_base = _infer_openai_defaults(oa_base)  # 执行一行 Python 代码

    # 供应商解析顺序：CLI --provider > YOTCODE_PROVIDER > settings.provider，
    # 其次根据模型名猜测（deepseek-* / gpt-* → openai），最后看哪个 key 存在。
    # 注意：同时配置 Anthropic 和 OpenAI 的 key 时默认会选 Anthropic；
    # 想用 GPT/DeepSeek 请显式传 --provider openai 或 --model。
    provider_name = (  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查
        provider  # 执行一行 Python 代码
        or _env_value("YOTCODE_PROVIDER", settings_env)  # 执行一行 Python 代码
        or settings.get("provider")  # 安全读取字典的值：键不存在时返回默认值而不报错
        or ""  # 执行一行 Python 代码
    ).strip() or None  # 执行一行 Python 代码
    requested_model = (  # 给变量 requested_model 赋值；冒号后面是类型提示，不强制检查
        model  # 执行一行 Python 代码
        or _env_value("YOTCODE_MODEL", settings_env)  # 执行一行 Python 代码
        or settings.get("model")  # 安全读取字典的值：键不存在时返回默认值而不报错
        or ""  # 执行一行 Python 代码
    ).strip() or None  # 执行一行 Python 代码
    if provider_name not in (None, "anthropic", "openai"):  # 条件判断：条件成立才执行下面缩进的代码
        provider_name = None  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查
    if not provider_name and requested_model:  # 条件判断：条件成立才执行下面缩进的代码
        provider_name = models.guess_provider(requested_model)  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查
    if not provider_name and base_url and "anthropic" not in base_url.lower():  # 条件判断：条件成立才执行下面缩进的代码
        # 显式给了非 Anthropic 的地址（localhost / vLLM / 自建网关）时，
        # 默认按 OpenAI 兼容协议处理，否则没有 key 的 Ollama 会被误判成 Anthropic。
        provider_name = "openai"  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查
    if not provider_name:  # 条件判断：条件成立才执行下面缩进的代码
        if anthropic_key:  # 条件判断：条件成立才执行下面缩进的代码
            provider_name = "anthropic"  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查
        elif openai_key:  # 否则如果：前面条件都不成立时，再判断这个条件
            provider_name = "openai"  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            provider_name = "anthropic"  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查

    if provider_name == "anthropic":  # 条件判断：条件成立才执行下面缩进的代码
        key = api_key or anthropic_key  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        base = an_base.rstrip("/")  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
        default_model = DEFAULT_ANTHROPIC_MODEL  # 给变量 default_model 赋值；冒号后面是类型提示，不强制检查
        spec_provider = "anthropic"  # 给变量 spec_provider 赋值；冒号后面是类型提示，不强制检查
    else:  # 否则：上面条件都不成立时执行这里
        key = api_key or openai_key  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        base = oa_base.rstrip("/")  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
        default_model = oa_suggested_model or DEFAULT_OPENAI_MODEL  # 给变量 default_model 赋值；冒号后面是类型提示，不强制检查
        spec_provider = "openai"  # 给变量 spec_provider 赋值；冒号后面是类型提示，不强制检查

    chosen_spec = models.get_spec(requested_model)  # 给变量 chosen_spec 赋值；冒号后面是类型提示，不强制检查
    if requested_model and chosen_spec and chosen_spec.provider != spec_provider:  # 条件判断：条件成立才执行下面缩进的代码
        # 显式模型优先于猜测的供应商：--model deepseek-chat --provider anthropic
        # 最终仍会走 OpenAI 兼容协议，因为模型目录里 deepseek 属于 openai。
        spec_provider = chosen_spec.provider  # 给变量 spec_provider 赋值；冒号后面是类型提示，不强制检查
        provider_name = chosen_spec.provider  # 给变量 provider_name 赋值；冒号后面是类型提示，不强制检查
        if provider_name == "anthropic":  # 条件判断：条件成立才执行下面缩进的代码
            key = key or anthropic_key  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
            base = an_base.rstrip("/")  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            key = key or openai_key  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
            base = oa_base.rstrip("/")  # 给变量 base 赋值；冒号后面是类型提示，不强制检查
    resolved_model = models.resolve_model_id(requested_model) or requested_model or default_model  # 给变量 resolved_model 赋值；冒号后面是类型提示，不强制检查

    small_model = settings.get("smallModel") or (  # 安全读取字典的值：键不存在时返回默认值而不报错
        "claude-haiku-4-5" if provider_name == "anthropic" else resolved_model  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    perm_mode = (  # 给变量 perm_mode 赋值；冒号后面是类型提示，不强制检查
        permission_mode  # 执行一行 Python 代码
        or settings.get("permissionMode")  # 安全读取字典的值：键不存在时返回默认值而不报错
        or "default"  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if perm_mode not in PERMISSION_MODES:  # 条件判断：条件成立才执行下面缩进的代码
        perm_mode = "default"  # 给变量 perm_mode 赋值；冒号后面是类型提示，不强制检查

    permissions = json.loads(json.dumps(settings.get("permissions") or {}))  # 把 JSON 字符串解析成 Python 字典/列表
    permissions.setdefault("allow", [])  # 执行一行 Python 代码
    permissions.setdefault("deny", [])  # 执行一行 Python 代码
    permissions.setdefault("ask", [])  # 执行一行 Python 代码
    permissions.setdefault("additionalDirectories", [])  # 执行一行 Python 代码

    # ---- 终端字号（经典 conhost）-----------------------------------------
    # 优先级：真实环境变量 > .env / settings.json 的 env > ui.fontSize。
    # 注意 .env 里的值只存在于 settings_env，不会进入 os.environ，
    # 所以这里必须显式解析，否则 .env 里写 YOTCODE_FONT_SIZE 完全无效。
    font_size = (  # 给变量 font_size 赋值；冒号后面是类型提示，不强制检查
        resolve_font_size(_env_value("YOTCODE_FONT_SIZE", settings_env))  # 执行一行 Python 代码
        or resolve_font_size((settings.get("ui") or {}).get("fontSize"))  # 安全读取字典的值：键不存在时返回默认值而不报错
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    cfg = Config(  # 给变量 cfg 赋值；冒号后面是类型提示，不强制检查
        cwd=cwd,  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        model=resolved_model,  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
        provider=provider_name,  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
        small_model=small_model,  # 给变量 small_model 赋值；冒号后面是类型提示，不强制检查
        max_tokens=int(settings.get("maxTokens") or 8192),  # 安全读取字典的值：键不存在时返回默认值而不报错
        max_turns=int(max_turns or settings.get("maxTurns") or 60),  # 安全读取字典的值：键不存在时返回默认值而不报错
        permission_mode=perm_mode,  # 给变量 permission_mode 赋值；冒号后面是类型提示，不强制检查
        auto_compact=bool(settings.get("autoCompact", True)),  # 安全读取字典的值：键不存在时返回默认值而不报错
        compact_threshold=float(settings.get("compactThreshold") or 0.82),  # 安全读取字典的值：键不存在时返回默认值而不报错
        shell=settings.get("shell") or default_shell(),  # 安全读取字典的值：键不存在时返回默认值而不报错
        theme=settings.get("theme") or "yotcode",  # 安全读取字典的值：键不存在时返回默认值而不报错
        temperature=settings.get("temperature"),  # 安全读取字典的值：键不存在时返回默认值而不报错
        system_prompt_append=(  # 给变量 system_prompt_append 赋值；冒号后面是类型提示，不强制检查
            system_prompt_append  # 执行一行 Python 代码
            if system_prompt_append is not None  # 条件判断：条件成立才执行下面缩进的代码
            else (settings.get("systemPromptAppend") or "")  # 否则：上面条件都不成立时执行这里
        ),  # 执行一行 Python 代码
        thinking=bool(settings.get("thinking", True)),  # 安全读取字典的值：键不存在时返回默认值而不报错
        permissions=permissions,  # 给变量 permissions 赋值；冒号后面是类型提示，不强制检查
        hooks=settings.get("hooks") or {},  # 安全读取字典的值：键不存在时返回默认值而不报错
        mcp_servers=settings.get("mcpServers") or {},  # 安全读取字典的值：键不存在时返回默认值而不报错
        env=settings_env,  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
        ui=settings.get("ui") or {},  # 安全读取字典的值：键不存在时返回默认值而不报错
        font_size=font_size,  # 给变量 font_size 赋值；冒号后面是类型提示，不强制检查
        allowed_tools=allowed_tools or [],  # 给变量 allowed_tools 赋值；冒号后面是类型提示，不强制检查
        disallowed_tools=disallowed_tools or [],  # 给变量 disallowed_tools 赋值；冒号后面是类型提示，不强制检查
        api_key=key,  # 给变量 api_key 赋值；冒号后面是类型提示，不强制检查
        base_url=base,  # 给变量 base_url 赋值；冒号后面是类型提示，不强制检查
        mock=mock,  # 给变量 mock 赋值；冒号后面是类型提示，不强制检查
        verbose=verbose,  # 给变量 verbose 赋值；冒号后面是类型提示，不强制检查
        debug=debug,  # 给变量 debug 赋值；冒号后面是类型提示，不强制检查
        settings_files=used_files,  # 给变量 settings_files 赋值；冒号后面是类型提示，不强制检查
        loaded_settings=settings,  # 给变量 loaded_settings 赋值；冒号后面是类型提示，不强制检查
        web_search_provider=(settings.get("webSearch") or {}).get("provider"),  # 安全读取字典的值：键不存在时返回默认值而不报错
        extra=settings,  # 给变量 extra 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if not cfg.mock and not cfg.api_key:  # 条件判断：条件成立才执行下面缩进的代码
        # Leave config usable so the UI can show a friendly setup screen.
        cfg.mock = mock  # 执行一行 Python 代码
    if cfg.mock:  # 条件判断：条件成立才执行下面缩进的代码
        cfg.provider = "mock"  # 执行一行 Python 代码
        if not requested_model:  # 条件判断：条件成立才执行下面缩进的代码
            cfg.model = "mock-claude"  # 执行一行 Python 代码
        cfg.base_url = "mock://local"  # 执行一行 Python 代码
        cfg.api_key = ""  # 执行一行 Python 代码
    cfg.ensure_dirs()  # 执行一行 Python 代码
    return cfg  # 返回结果并结束当前函数；没有值就返回 None
