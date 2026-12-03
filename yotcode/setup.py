"""首次运行引导：生成带注释的用户级配置模板 + 配置命令行 PATH。

设计目标：用户执行 pip install 之后，
1. 第一次运行 yot 时，自动在 ~/.yotcode/ 下生成全注释的 .env 与 settings.json，
   用户想用哪个参数就删掉对应的注释符号，不必从零记忆格式。
2. 提供 `yot --setup-path`（或 python -m yotcode --setup-path）把 yot / yotcode
   所在目录写入用户级 PATH，解决 pip 装完后"命令找不到"的问题。

所有写入都遵循"文件已存在则绝不覆盖"原则，避免破坏用户的真实配置。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import home_dir  # 从指定模块导入名称（相对导入时点号表示当前包）

# ---------------------------------------------------------------------------
# 带注释的模板内容
# ---------------------------------------------------------------------------

# .env 模板：所有变量都注释掉，用户按需取消注释。
# 变量清单来自代码中实际读取的名字（config.py / apilog.py / console_font.py 等）。
ENV_TEMPLATE = """\
# ============================================================================
# YotCode 全局环境变量配置（~/.yotcode/.env）
# ----------------------------------------------------------------------------
# 所有行默认都是注释。想启用哪一项，就把行首的 # 删掉并填上你自己的值。
# 真实环境变量 > 本文件 > settings.json 的 env 字段。
# 类别说明：provider 只有两类——anthropic（Claude 官方）与 openai（所有兼容接口）。
# ============================================================================

# ---- A 类：Anthropic 官方 API（provider = anthropic）-----------------------
# 只需 API Key，Base URL 默认 https://api.anthropic.com，一般不用填。
# ANTHROPIC_API_KEY=sk-ant-你的密钥
# ANTHROPIC_BASE_URL=https://api.anthropic.com
# ANTHROPIC_AUTH_TOKEN=你的授权令牌        # 也可替代 API_KEY

# ---- B 类：OpenAI 兼容接口（provider = openai）-----------------------------
# 各家 Key 只需设置其中一个；对应的 Base URL 会自动识别，无需手填。
# OPENAI_API_KEY=sk-你的密钥
# OPENAI_BASE_URL=https://api.openai.com/v1  # 自建服务/网关才需要手填
# DEEPSEEK_API_KEY=sk-你的密钥               # 自动 https://api.deepseek.com/v1
# DASHSCOPE_API_KEY=sk-你的密钥              # 通义千问，自动兼容模式地址
# MOONSHOT_API_KEY=sk-你的密钥               # Kimi，自动地址
# ZHIPUAI_API_KEY=你的密钥                   # 智谱 GLM，自动地址
# YOTCODE_API_KEY=sk-你的密钥                # 通用 openai key（不写具体厂商时用）

# ---- 模型 / 供应商 / shell（可选）------------------------------------------
# YOTCODE_MODEL=claude-sonnet-4-5            # 默认模型，可被 settings.json 覆盖
# YOTCODE_PROVIDER=anthropic                 # anthropic 或 openai
# YOTCODE_SHELL=bash                         # 指定 Bash 工具使用的 shell

# ---- 联网搜索的密钥（可选）--------------------------------------------------
# BRAVE_API_KEY=你的密钥
# TAVILY_API_KEY=你的密钥

# ---- YotCode 高级选项（可选）------------------------------------------------
# YOTCODE_HOME=~/.yotcode                    # 全局配置目录，可改到别处
# YOTCODE_FONT_SIZE=14                       # 经典 conhost 终端字号（像素高）
# YOTCODE_API_LOG=~/.yotcode/logs/api.log    # API 请求日志文件路径
"""

# settings.json 模板：JSONC（支持 // 注释），所有字段都注释掉。
SETTINGS_TEMPLATE = """\
{
  // ==========================================================================
  // YotCode 全局配置（~/.yotcode/settings.json）——支持 // 与 /* */ 注释
  // 所有字段默认注释。想启用哪个就删掉它前面的 // 并按需要改值。
  // 没写的字段使用内置默认值。项目级配置放在 <项目>/.yotcode/settings.json。
  // ==========================================================================

  // ---- 模型与供应商（provider 只有 anthropic / openai 两类）---------------
  // "provider": "anthropic",          // Claude 官方
  // "provider": "openai",             // OpenAI / DeepSeek / 千问 / Kimi / GLM / Ollama
  // "model": "claude-sonnet-4-5",     // 主模型名
  // "model": "deepseek-chat",         // openai 类示例
  // "smallModel": "claude-sonnet-4-5",// 轻量任务模型，省略则同主模型
  // "maxTokens": 8192,                // 单次回复最大 token 数
  // "maxTurns": 60,                   // 一轮输入内最多工具调用轮数
  // "temperature": 0.7,               // 采样温度，省略用服务端默认

  // ---- API 地址（Key 放 .env，这里一般只放 baseUrl）-----------------------
  // anthropic 类默认 https://api.anthropic.com，通常不用填 baseUrl。
  // openai 类各家地址不同，多数由 *_API_KEY 自动识别；自建/Ollama 才需手填：
  // "providers": {
  //   "anthropic": {
  //     "baseUrl": "https://api.anthropic.com"
  //   },
  //   "openai": {
  //     "baseUrl": "https://api.deepseek.com/v1"
  //   }
  // },

  // ---- 行为开关 ------------------------------------------------------------
  // "permissionMode": "default",      // default | acceptEdits | plan | bypassPermissions
  // "autoCompact": true,              // 上下文快满时自动压缩
  // "compactThreshold": 0.82,         // 触发压缩的上下文占比 0~1
  // "thinking": true,                 // 是否展示思考过程
  // "autoApproveEdits": false,        // 是否自动批准文件编辑
  // "shell": "bash",                  // Bash 工具使用的 shell
  // "theme": "yotcode",               // 主题名
  // "systemPromptAppend": "",         // 追加到系统提示词末尾

  // ---- 权限规则（列表会与项目级配置合并，全局 deny 不会被清掉）------------
  // "permissions": {
  //   "allow": ["Bash(npm test:*)", "Read(./src/**)"],
  //   "ask":   ["Bash(git push:*)"],
  //   "deny":  ["Read(./.env)"],
  //   "additionalDirectories": ["../shared-lib"]
  // },

  // ---- 钩子 / MCP / 联网搜索 ----------------------------------------------
  // "hooks": {
  //   "PreToolUse": [
  //     { "matcher": "Bash", "command": "python .yotcode/check_command.py" }
  //   ]
  // },
  // "mcpServers": {
  //   "filesystem": {
  //     "command": "npx",
  //     "args": ["-y", "@modelcontextprotocol/server-filesystem", "."]
  //   }
  // },
  // "webSearch": { "provider": "brave" },

  // ---- 环境变量（可放 Key，但别提交到 Git）--------------------------------
  // "env": {
  //   "DEEPSEEK_API_KEY": "sk-示例0000000000000000000000000000"
  // },

  // ---- 界面细节 ------------------------------------------------------------
  // "ui": {
  //   "showTips": true,
  //   "showThinking": true,
  //   "compactOutput": false,
  //   "checkpoints": true,
  //   "fontSize": 14
  // }
}
"""


def ensure_user_templates() -> list[str]:  # 定义函数 ensure_user_templates：self 相当于 Java 的 this，必须写在第一个参数
    """首次运行时生成全注释的 ~/.yotcode/.env 与 settings.json。

    只在目标文件不存在时创建，绝不覆盖用户已有配置。返回本次创建的文件路径
    列表，供调用方打印提示。目录不存在时一并创建。
    """
    created: list[str] = []  # 给变量 created 赋值；冒号后面是类型提示，不强制检查
    home = home_dir()  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        home.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return created  # 返回结果并结束当前函数；没有值就返回 None

    for filename, content in (  # 循环遍历：依次取出序列里的每个元素
        (".env", ENV_TEMPLATE),  # 执行一行 Python 代码
        ("settings.json", SETTINGS_TEMPLATE),  # 执行一行 Python 代码
    ):  # 执行一行 Python 代码
        target = home / filename  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
        if target.exists():  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            target.write_text(content, encoding="utf-8")  # 把文本写入文件
            created.append(str(target))  # 往列表末尾追加一个元素
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            pass  # 空语句：什么都不做，仅用于占位保证语法完整
    return created  # 返回结果并结束当前函数；没有值就返回 None


# ---------------------------------------------------------------------------
# PATH 配置
# ---------------------------------------------------------------------------

def _scripts_dir() -> Path:  # 定义函数 _scripts_dir：self 相当于 Java 的 this，必须写在第一个参数
    """返回当前 Python 环境安装 console script 的目录。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        import sysconfig  # 导入 sysconfig 模块，之后可以用 模块名.功能 调用
        path = sysconfig.get_path("scripts")  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
        if path:  # 条件判断：条件成立才执行下面缩进的代码
            return Path(path)  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 空语句：什么都不做，仅用于占位保证语法完整
    return Path(sys.executable).parent  # 返回结果并结束当前函数；没有值就返回 None


def _already_on_path(directory: Path) -> bool:  # 定义函数 _already_on_path：self 相当于 Java 的 this，必须写在第一个参数
    wanted = str(directory).lower().rstrip("\\/")  # 给变量 wanted 赋值；冒号后面是类型提示，不强制检查
    for entry in os.environ.get("PATH", "").split(os.pathsep):  # 循环遍历：依次取出序列里的每个元素
        if entry and str(entry).lower().rstrip("\\/") == wanted:  # 条件判断：条件成立才执行下面缩进的代码
            return True  # 返回结果并结束当前函数；没有值就返回 None
    return False  # 返回结果并结束当前函数；没有值就返回 None


def _add_path_windows(directory: Path) -> tuple[bool, str]:  # 定义函数 _add_path_windows：self 相当于 Java 的 this，必须写在第一个参数
    """把目录写入 Windows 用户级 PATH（注册表 HKCU\\Environment），并广播变更。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        import winreg  # 导入 winreg 模块，之后可以用 模块名.功能 调用
    except ImportError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return False, "无法导入 winreg（非 Windows 环境）"  # 返回结果并结束当前函数；没有值就返回 None

    dir_str = str(directory)  # 给变量 dir_str 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ)  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            current, _ = winreg.QueryValueEx(key, "Path")  # 执行一行 Python 代码
        finally:  # finally 块：无论是否发生异常，最后都会执行
            winreg.CloseKey(key)  # 执行一行 Python 代码
    except FileNotFoundError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        current = ""  # 给变量 current 赋值；冒号后面是类型提示，不强制检查

    parts = [p for p in current.split(";") if p]  # 给变量 parts 赋值；冒号后面是类型提示，不强制检查
    if any(p.lower().rstrip("\\/") == dir_str.lower().rstrip("\\/") for p in parts):  # 条件判断：条件成立才执行下面缩进的代码
        return False, "已在用户 PATH 中，无需重复添加"  # 返回结果并结束当前函数；没有值就返回 None

    parts.append(dir_str)  # 往列表末尾追加一个元素
    new_value = ";".join(parts)  # 给变量 new_value 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE)  # 给变量 key 赋值；冒号后面是类型提示，不强制检查
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, new_value)  # 执行一行 Python 代码
        finally:  # finally 块：无论是否发生异常，最后都会执行
            winreg.CloseKey(key)  # 执行一行 Python 代码
    except OSError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return False, f"写入注册表失败：{exc}"  # 返回结果并结束当前函数；没有值就返回 None

    # 广播环境变量变更，让新开的终端立即看到（已开的窗口仍需重开）
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        import ctypes  # 导入 ctypes 模块，之后可以用 模块名.功能 调用
        from ctypes import wintypes  # 从指定模块导入名称（相对导入时点号表示当前包）
        result = ctypes.c_ulong()  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        ctypes.windll.user32.SendMessageTimeoutW(  # 执行一行 Python 代码
            0xFFFF, 0x001A, 0, "Environment",  # 执行一行 Python 代码
            0x0002, 5000, ctypes.byref(result),  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 空语句：什么都不做，仅用于占位保证语法完整
    return True, "已写入用户 PATH，请重新打开终端后生效"  # 返回结果并结束当前函数；没有值就返回 None


def _add_path_posix(directory: Path) -> tuple[bool, str]:  # 定义函数 _add_path_posix：self 相当于 Java 的 this，必须写在第一个参数
    """把 export PATH 行追加到用户的 shell 启动文件。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    shell = os.environ.get("SHELL", "")  # 读取环境变量，不存在时返回 None 或默认值
    home = Path.home()  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    candidates = []  # 给变量 candidates 赋值；冒号后面是类型提示，不强制检查
    if "zsh" in shell:  # 条件判断：条件成立才执行下面缩进的代码
        candidates = [home / ".zshrc", home / ".zprofile"]  # 给变量 candidates 赋值；冒号后面是类型提示，不强制检查
    elif "bash" in shell:  # 否则如果：前面条件都不成立时，再判断这个条件
        candidates = [home / ".bashrc", home / ".bash_profile", home / ".profile"]  # 给变量 candidates 赋值；冒号后面是类型提示，不强制检查
    else:  # 否则：上面条件都不成立时执行这里
        candidates = [home / ".profile", home / ".bashrc"]  # 给变量 candidates 赋值；冒号后面是类型提示，不强制检查

    line = f'export PATH="{directory}:$PATH"  # YotCode CLI'  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    for rc in candidates:  # 循环遍历：依次取出序列里的每个元素
        if not rc.exists():  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            text = rc.read_text(encoding="utf-8", errors="ignore")  # 从文件读取文本
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        if "YotCode CLI" in text and str(directory) in text:  # 条件判断：条件成立才执行下面缩进的代码
            return False, f"已在 {rc} 中配置，无需重复添加"  # 返回结果并结束当前函数；没有值就返回 None
        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            with rc.open("a", encoding="utf-8") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
                fh.write("\n" + line + "\n")  # 执行一行 Python 代码
            return True, f"已追加到 {rc}，请重新打开终端或执行 source {rc}"  # 返回结果并结束当前函数；没有值就返回 None
        except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
    return False, "未找到可写的 shell 启动文件，请手动把脚本目录加入 PATH"  # 返回结果并结束当前函数；没有值就返回 None


def setup_path() -> tuple[bool, str, Path]:  # 定义函数 setup_path：self 相当于 Java 的 this，必须写在第一个参数
    """把 yot / yotcode 所在目录加入用户级 PATH。返回 (是否改动, 说明, 目录)。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    directory = _scripts_dir()  # 给变量 directory 赋值；冒号后面是类型提示，不强制检查
    if os.name == "nt":  # 条件判断：条件成立才执行下面缩进的代码
        changed, message = _add_path_windows(directory)  # 执行一行 Python 代码
    else:  # 否则：上面条件都不成立时执行这里
        changed, message = _add_path_posix(directory)  # 执行一行 Python 代码

    # 注册表/shell 配置对已打开的终端无效；再放一份转发脚本到当前 PATH 里，
    # 让本次会话也能立刻敲出 yot / yotcode。
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        from . import _boot  # 从指定模块导入名称（相对导入时点号表示当前包）

        shim_dirs = _boot.ensure_command_shims(directory)  # 给变量 shim_dirs 赋值；冒号后面是类型提示，不强制检查
        if shim_dirs:  # 条件判断：条件成立才执行下面缩进的代码
            message += f"；当前窗口也可直接使用（转发脚本：{shim_dirs[0]}）"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 空语句：什么都不做，仅用于占位保证语法完整
    return changed, message, directory  # 返回结果并结束当前函数；没有值就返回 None
