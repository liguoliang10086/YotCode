"""Settings loading, provider inference and defaults."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import json  # 导入 json 模块，之后可以用 模块名.功能 调用

from yotcode.config import (  # 从指定模块导入名称（相对导入时点号表示当前包）
    DEFAULT_ANTHROPIC_MODEL,  # 执行一行 Python 代码
    _infer_openai_defaults,  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    _strip_json_comments,  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
    build_config,  # 执行一行 Python 代码
    default_shell,  # 执行一行 Python 代码
    load_json_file,  # 执行一行 Python 代码
    load_settings,  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def test_strip_json_comments_keeps_urls_in_strings():  # 定义函数 test_strip_json_comments_keeps_urls_in_strings：self 相当于 Java 的 this，必须写在第一个参数
    source = '{\n  // comment\n  "url": "https://x/y",\n  /* block */\n  "n": 1\n}'  # 给变量 source 赋值；冒号后面是类型提示，不强制检查
    stripped = _strip_json_comments(source)  # 给变量 stripped 赋值；冒号后面是类型提示，不强制检查
    assert json.loads(stripped) == {"url": "https://x/y", "n": 1}  # 把 JSON 字符串解析成 Python 字典/列表


def test_load_json_file_tolerates_comments(tmp_path):  # 定义函数 test_load_json_file_tolerates_comments：self 相当于 Java 的 this，必须写在第一个参数
    path = tmp_path / "settings.json"  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    path.write_text('{\n  // hi\n  "model": "sonnet"\n}\n', encoding="utf-8")  # 把文本写入文件
    assert load_json_file(path) == {"model": "sonnet"}  # 执行一行 Python 代码


def test_load_json_file_tolerates_trailing_commas_after_comments(tmp_path):  # 定义函数 test_load_json_file_tolerates_trailing_commas_after_comments：self 相当于 Java 的 this，必须写在第一个参数
    """启用模板字段后遗留的尾随逗号不能让整份配置被丢弃。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    path = tmp_path / "settings.json"  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    path.write_text(  # 把文本写入文件
        '{\n'  # 执行一行 Python 代码
        '  "provider": "openai",\n'  # 执行一行 Python 代码
        '  "providers": {\n'  # 执行一行 Python 代码
        '    "openai": { "baseUrl": "https://x/v1" }\n'  # 执行一行 Python 代码
        '  },\n'  # 执行一行 Python 代码
        '  // 后面都是注释\n'  # 执行一行 Python 代码
        '}\n',  # 执行一行 Python 代码
        encoding="utf-8",  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert load_json_file(path) == {  # 执行一行 Python 代码
        "provider": "openai",  # 执行一行 Python 代码
        "providers": {"openai": {"baseUrl": "https://x/v1"}},  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def test_load_json_file_warns_on_invalid_json(tmp_path, capsys):  # 定义函数 test_load_json_file_warns_on_invalid_json：self 相当于 Java 的 this，必须写在第一个参数
    """配置写错时要给出提示，不能静默跑默认值。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    path = tmp_path / "settings.json"  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
    path.write_text('{ "model": ', encoding="utf-8")  # 把文本写入文件
    assert load_json_file(path) == {}  # 执行一行 Python 代码
    assert "忽略无效配置文件" in capsys.readouterr().err  # 执行一行 Python 代码


def test_load_settings_merges_project_over_home(tmp_path, monkeypatch):  # 定义函数 test_load_settings_merges_project_over_home：self 相当于 Java 的 this，必须写在第一个参数
    home = tmp_path / "home"  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    project = tmp_path / "project"  # 给变量 project 赋值；冒号后面是类型提示，不强制检查
    (home / ".yotcode").mkdir(parents=True)  # 创建目录；parents=True 表示父目录也一并创建
    (project / ".yotcode").mkdir(parents=True)  # 创建目录；parents=True 表示父目录也一并创建
    monkeypatch.setenv("YOTCODE_HOME", str(home / ".yotcode"))  # 执行一行 Python 代码
    (home / ".yotcode" / "settings.json").write_text(  # 把文本写入文件
        json.dumps({"maxTokens": 100, "permissions": {"allow": ["Read"]}}),  # 把 Python 对象序列化成 JSON 字符串
        encoding="utf-8")  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
    (project / ".yotcode" / "settings.json").write_text(  # 把文本写入文件
        json.dumps({"maxTokens": 200, "permissions": {"allow": ["Write"]}}),  # 把 Python 对象序列化成 JSON 字符串
        encoding="utf-8")  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
    settings, used = load_settings(project)  # 执行一行 Python 代码
    assert settings["maxTokens"] == 200  # 执行一行 Python 代码
    assert set(settings["permissions"]["allow"]) == {"Read", "Write"}  # 执行一行 Python 代码
    assert len(used) == 2  # 执行一行 Python 代码


def test_load_settings_ignores_claude_config(tmp_path, monkeypatch):  # 定义函数 test_load_settings_ignores_claude_config：self 相当于 Java 的 this，必须写在第一个参数
    """Claude Code 的 .claude/settings.json 不能影响 YotCode 配置。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    home = tmp_path / "home"  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    project = tmp_path / "project"  # 给变量 project 赋值；冒号后面是类型提示，不强制检查
    (home / ".claude").mkdir(parents=True)  # 创建目录；parents=True 表示父目录也一并创建
    (home / ".yotcode").mkdir(parents=True)  # 创建目录；parents=True 表示父目录也一并创建
    (project / ".yotcode").mkdir(parents=True)  # 创建目录；parents=True 表示父目录也一并创建
    monkeypatch.setenv("YOTCODE_HOME", str(home / ".yotcode"))  # 执行一行 Python 代码
    (home / ".claude" / "settings.json").write_text(  # 把文本写入文件
        json.dumps({"provider": "anthropic", "model": "claude-sonnet-4-5",  # 把 Python 对象序列化成 JSON 字符串
                    "env": {"ANTHROPIC_AUTH_TOKEN": "sk-should-be-ignored"}}),  # 执行一行 Python 代码
        encoding="utf-8",  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    (home / ".yotcode" / "settings.json").write_text(  # 把文本写入文件
        json.dumps({"provider": "openai", "model": "gpt-6.1-sol"}),  # 把 Python 对象序列化成 JSON 字符串
        encoding="utf-8",  # 给变量 encoding 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    settings, used = load_settings(project)  # 执行一行 Python 代码
    assert settings["provider"] == "openai"  # 执行一行 Python 代码
    assert settings["model"] == "gpt-6.1-sol"  # 执行一行 Python 代码
    assert "ANTHROPIC_AUTH_TOKEN" not in (settings.get("env") or {})  # 安全读取字典的值：键不存在时返回默认值而不报错
    assert all(".claude" not in str(p).replace("\\", "/") for p in used)  # 执行一行 Python 代码


def test_build_config_resolves_alias_and_provider(tmp_path, monkeypatch):  # 定义函数 test_build_config_resolves_alias_and_provider：self 相当于 Java 的 this，必须写在第一个参数
    for key in (  # 循环遍历：依次取出序列里的每个元素
        "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY",  # 执行一行 Python 代码
        "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "MOONSHOT_API_KEY",  # 执行一行 Python 代码
        "ZHIPUAI_API_KEY", "OPENAI_BASE_URL", "YOTCODE_MODEL", "YOTCODE_PROVIDER",  # 执行一行 Python 代码
    ):  # 执行一行 Python 代码
        monkeypatch.delenv(key, raising=False)  # 执行一行 Python 代码
    config = build_config(tmp_path, model="sonnet")  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
    assert config.model == "claude-sonnet-4-5"  # 执行一行 Python 代码
    assert config.provider == "anthropic"  # 执行一行 Python 代码
    assert config.base_url.startswith("https://api.anthropic.com")  # 执行一行 Python 代码
    assert config.context_window == 200_000  # 执行一行 Python 代码
    assert not config.provider_ready()  # 执行一行 Python 代码


def test_build_config_uses_deepseek_key_shortcut(tmp_path, monkeypatch):  # 定义函数 test_build_config_uses_deepseek_key_shortcut：self 相当于 Java 的 this，必须写在第一个参数
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL"):  # 循环遍历：依次取出序列里的每个元素
        monkeypatch.delenv(key, raising=False)  # 执行一行 Python 代码
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")  # 执行一行 Python 代码
    config = build_config(tmp_path, model="deepseek-chat")  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
    assert config.provider == "openai"  # 执行一行 Python 代码
    assert config.api_key == "sk-test"  # 执行一行 Python 代码
    assert config.base_url == "https://api.deepseek.com/v1"  # 执行一行 Python 代码
    assert config.provider_ready()  # 执行一行 Python 代码


def test_explicit_model_wins_over_explicit_provider(tmp_path, monkeypatch):  # 定义函数 test_explicit_model_wins_over_explicit_provider：self 相当于 Java 的 this，必须写在第一个参数
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY"):  # 循环遍历：依次取出序列里的每个元素
        monkeypatch.delenv(key, raising=False)  # 执行一行 Python 代码
    config = build_config(tmp_path, model="deepseek-chat", provider="anthropic")  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
    assert config.provider == "openai"  # 执行一行 Python 代码
    assert config.model == "deepseek-chat"  # 执行一行 Python 代码


def test_default_model_when_nothing_requested(tmp_path, monkeypatch):  # 定义函数 test_default_model_when_nothing_requested：self 相当于 Java 的 this，必须写在第一个参数
    for key in ("YOTCODE_MODEL", "YOTCODE_PROVIDER", "OPENAI_API_KEY",  # 循环遍历：依次取出序列里的每个元素
                "DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY"):  # 执行一行 Python 代码
        monkeypatch.delenv(key, raising=False)  # 执行一行 Python 代码
    config = build_config(tmp_path)  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
    assert config.model == DEFAULT_ANTHROPIC_MODEL  # 执行一行 Python 代码
    assert config.provider == "anthropic"  # 执行一行 Python 代码


def test_infer_openai_defaults():  # 定义函数 test_infer_openai_defaults：self 相当于 Java 的 this，必须写在第一个参数
    assert _infer_openai_defaults("https://api.deepseek.com/v1")[0] == "deepseek-chat"  # 执行一行 Python 代码
    assert _infer_openai_defaults("https://dashscope.aliyuncs.com/compatible-mode/v1")[0] == \
        "qwen3-coder-plus"  # 执行一行 Python 代码
    assert _infer_openai_defaults("https://api.moonshot.cn/v1")[0] == "kimi-k2-0905-preview"  # 执行一行 Python 代码
    assert _infer_openai_defaults("https://open.bigmodel.cn/api/paas/v4")[0] == "glm-4.6"  # 执行一行 Python 代码
    assert _infer_openai_defaults(None)[1] == "https://api.openai.com/v1"  # 执行一行 Python 代码


def test_default_shell_env_override(monkeypatch):  # 定义函数 test_default_shell_env_override：self 相当于 Java 的 this，必须写在第一个参数
    monkeypatch.setenv("YOTCODE_SHELL", "/bin/zsh")  # 执行一行 Python 代码
    assert default_shell() == "/bin/zsh"  # 执行一行 Python 代码


def test_yotcode_model_and_provider_env_shortcuts(tmp_path, monkeypatch):  # 定义函数 test_yotcode_model_and_provider_env_shortcuts：括号里是参数，箭头后面是返回值类型提示
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY",  # 循环遍历：依次取出序列里的每个元素
                "YOTCODE_MODEL", "YOTCODE_PROVIDER"):  # 执行一行 Python 代码
        monkeypatch.delenv(key, raising=False)  # 执行一行 Python 代码
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")  # 执行一行 Python 代码
    monkeypatch.setenv("YOTCODE_MODEL", "deepseek-reasoner")  # 执行一行 Python 代码
    monkeypatch.setenv("YOTCODE_PROVIDER", "openai")  # 执行一行 Python 代码
    config = build_config(tmp_path)  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
    assert config.model == "deepseek-reasoner"  # 执行一行 Python 代码
    assert config.provider == "openai"  # 执行一行 Python 代码


def test_local_openai_endpoint_works_without_key(tmp_path, monkeypatch):  # 定义函数 test_local_openai_endpoint_works_without_key：self 相当于 Java 的 this，必须写在第一个参数
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY",  # 循环遍历：依次取出序列里的每个元素
                "YOTCODE_MODEL", "YOTCODE_PROVIDER"):  # 执行一行 Python 代码
        monkeypatch.delenv(key, raising=False)  # 执行一行 Python 代码
    config = build_config(  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        tmp_path,  # 执行一行 Python 代码
        model="qwen2.5-coder",  # 给变量 model 赋值；冒号后面是类型提示，不强制检查
        base_url="http://localhost:11434/v1",  # 给变量 base_url 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert config.provider == "openai"  # 执行一行 Python 代码
    assert config.base_url == "http://localhost:11434/v1"  # 执行一行 Python 代码
    assert config.provider_ready()  # 执行一行 Python 代码
