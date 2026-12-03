"""JSONL session persistence and replay."""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from yotcode.session import Session  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import TextBlock, Usage, assistant_message, user_message  # 从指定模块导入名称（相对导入时点号表示当前包）


def make_session(tmp_path: Path) -> Session:  # 定义函数 make_session：self 相当于 Java 的 this，必须写在第一个参数
    return Session.create(tmp_path / "sessions", tmp_path, "mock-claude", "mock")  # 返回结果并结束当前函数；没有值就返回 None


def test_create_writes_meta(tmp_path):  # 定义函数 test_create_writes_meta：self 相当于 Java 的 this，必须写在第一个参数
    session = make_session(tmp_path)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    meta_path = tmp_path / "sessions" / f"{session.meta.id}.meta.json"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    assert meta_path.is_file()  # 执行一行 Python 代码
    session.append_message(user_message("hi"))  # 执行一行 Python 代码
    assert session.path.is_file()  # 执行一行 Python 代码
    metas = Session.list_sessions(tmp_path / "sessions")  # 给变量 metas 赋值；冒号后面是类型提示，不强制检查
    assert [m.id for m in metas] == [session.meta.id]  # 执行一行 Python 代码


def test_append_and_reload(tmp_path):  # 定义函数 test_append_and_reload：self 相当于 Java 的 this，必须写在第一个参数
    session = make_session(tmp_path)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message("Fix the bug"))  # 执行一行 Python 代码
    session.append_message(assistant_message("On it."))  # 执行一行 Python 代码
    session.append_message(assistant_message([TextBlock("Done.")]))  # 执行一行 Python 代码
    session.set_todos([{"content": "fix", "status": "completed", "activeForm": "fixing"}])  # 执行一行 Python 代码
    session.add_usage(Usage(100, 20), 0.001)  # 执行一行 Python 代码

    restored = Session.load(tmp_path / "sessions", session.meta.id)  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    assert restored is not None  # 执行一行 Python 代码
    assert [m.role for m in restored.messages] == ["user", "assistant", "assistant"]  # 执行一行 Python 代码
    assert restored.messages[0].text() == "Fix the bug"  # 执行一行 Python 代码
    assert restored.todos[0]["status"] == "completed"  # 执行一行 Python 代码
    assert restored.total_usage.input_tokens == 100  # 执行一行 Python 代码
    assert restored.total_cost == 0.001  # 执行一行 Python 代码
    assert restored.meta.title == "Fix the bug"  # 执行一行 Python 代码
    assert restored.meta.turns == 2  # 执行一行 Python 代码


def test_reset_event_clears_history(tmp_path):  # 定义函数 test_reset_event_clears_history：self 相当于 Java 的 this，必须写在第一个参数
    session = make_session(tmp_path)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message("hello"))  # 执行一行 Python 代码
    session.replace_messages([user_message("summary")], "compacted")  # 执行一行 Python 代码
    restored = Session.load(tmp_path / "sessions", session.meta.id)  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    assert [m.text() for m in restored.messages] == ["summary"]  # 执行一行 Python 代码


def test_reset_persists_clear(tmp_path):  # 定义函数 test_reset_persists_clear：self 相当于 Java 的 this，必须写在第一个参数
    session = make_session(tmp_path)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message("hello"))  # 执行一行 Python 代码
    session.append_message(assistant_message("hi"))  # 执行一行 Python 代码
    session.set_todos([{"content": "x", "status": "pending", "activeForm": "x"}])  # 执行一行 Python 代码
    session.add_usage(Usage(100, 20), 0.001)  # 执行一行 Python 代码

    session.reset("clear")  # 执行一行 Python 代码
    restored = Session.load(tmp_path / "sessions", session.meta.id)  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    assert restored.messages == []  # 执行一行 Python 代码
    assert restored.todos == []  # 执行一行 Python 代码
    assert restored.total_usage.total_tokens == 0  # 执行一行 Python 代码
    assert restored.total_cost == 0.0  # 执行一行 Python 代码
    assert restored.meta.turns == 0  # 执行一行 Python 代码


def test_compaction_reset_keeps_usage_and_todos(tmp_path):  # 定义函数 test_compaction_reset_keeps_usage_and_todos：self 相当于 Java 的 this，必须写在第一个参数
    session = make_session(tmp_path)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message("old"))  # 执行一行 Python 代码
    session.set_todos([{"content": "keep", "status": "pending", "activeForm": "keep"}])  # 执行一行 Python 代码
    session.add_usage(Usage(100, 20), 0.001)  # 执行一行 Python 代码
    session.replace_messages([user_message("summary")], "compacted")  # 执行一行 Python 代码

    restored = Session.load(tmp_path / "sessions", session.meta.id)  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    assert [m.text() for m in restored.messages] == ["summary"]  # 执行一行 Python 代码
    assert restored.todos[0]["content"] == "keep"  # 执行一行 Python 代码
    assert restored.total_usage.prompt_tokens == 100  # 执行一行 Python 代码
    assert restored.total_cost == 0.001  # 执行一行 Python 代码


def test_memory_session_does_not_touch_disk(tmp_path):  # 定义函数 test_memory_session_does_not_touch_disk：self 相当于 Java 的 this，必须写在第一个参数
    session = Session.memory(tmp_path, "m", "p")  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message("sub-agent prompt"))  # 执行一行 Python 代码
    assert not list(tmp_path.glob("*.jsonl"))  # 执行一行 Python 代码


def test_export_markdown(tmp_path):  # 定义函数 test_export_markdown：self 相当于 Java 的 this，必须写在第一个参数
    session = make_session(tmp_path)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message("hello"))  # 执行一行 Python 代码
    session.append_message(assistant_message("world"))  # 执行一行 Python 代码
    markdown = session.export_markdown()  # 给变量 markdown 赋值；冒号后面是类型提示，不强制检查
    assert "# YotCode session" in markdown  # 执行一行 Python 代码
    assert "## ❯ User" in markdown  # 执行一行 Python 代码
    assert "hello" in markdown and "world" in markdown  # 执行一行 Python 代码


def test_load_skips_corrupt_lines(tmp_path):  # 定义函数 test_load_skips_corrupt_lines：self 相当于 Java 的 this，必须写在第一个参数
    session = make_session(tmp_path)  # 给变量 session 赋值；冒号后面是类型提示，不强制检查
    session.append_message(user_message("ok"))  # 执行一行 Python 代码
    with open(session.path, "a", encoding="utf-8") as fh:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        fh.write("{not json}\n")  # 执行一行 Python 代码
    restored = Session.load(tmp_path / "sessions", session.meta.id)  # 给变量 restored 赋值；冒号后面是类型提示，不强制检查
    assert len(restored.messages) == 1  # 执行一行 Python 代码


def test_load_missing_session_returns_none(tmp_path):  # 定义函数 test_load_missing_session_returns_none：self 相当于 Java 的 this，必须写在第一个参数
    assert Session.load(tmp_path / "sessions", "nope") is None  # 执行一行 Python 代码
