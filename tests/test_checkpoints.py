"""检查点：快照、列举、恢复。

分两层测：
  1. 存储层（CheckpointStore）：存、列、恢复、清理；
  2. Agent 层：改文件之前到底有没有自动留下检查点。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from yotcode.checkpoints import CheckpointStore  # 从指定模块导入名称（相对导入时点号表示当前包）


def _store(tmp_path) -> CheckpointStore:  # 定义函数 _store：self 相当于 Java 的 this，必须写在第一个参数
    # 项目目录一般是 <项目>/.yotcode
    return CheckpointStore(tmp_path / ".yotcode")  # 返回结果并结束当前函数；没有值就返回 None


def test_save_and_list(tmp_path):  # 定义函数 test_save_and_list：self 相当于 Java 的 this，必须写在第一个参数
    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    target = tmp_path / "a.txt"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    target.write_text("原始内容", encoding="utf-8")  # 把文本写入文件

    checkpoint = store.save(session_id="s1", tool="Write", paths=[target])  # 给变量 checkpoint 赋值；冒号后面是类型提示，不强制检查
    assert checkpoint is not None  # 执行一行 Python 代码
    assert checkpoint.files[0].existed is True  # 执行一行 Python 代码

    listed = store.list("s1")  # 给变量 listed 赋值；冒号后面是类型提示，不强制检查
    assert len(listed) == 1  # 执行一行 Python 代码
    assert listed[0].id == checkpoint.id  # 执行一行 Python 代码
    assert listed[0].tool == "Write"  # 执行一行 Python 代码


def test_restore_existing_file(tmp_path):  # 定义函数 test_restore_existing_file：self 相当于 Java 的 this，必须写在第一个参数
    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    target = tmp_path / "a.txt"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    target.write_text("原始内容", encoding="utf-8")  # 把文本写入文件
    checkpoint = store.save(session_id="s1", tool="Edit", paths=[target])  # 给变量 checkpoint 赋值；冒号后面是类型提示，不强制检查

    # 模拟 AI 把文件改坏了
    target.write_text("改坏了", encoding="utf-8")  # 把文本写入文件

    result = store.restore(checkpoint.id, "s1")  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert result.ok  # 执行一行 Python 代码
    assert result.restored  # 执行一行 Python 代码
    assert target.read_text(encoding="utf-8") == "原始内容"  # 从文件读取文本


def test_restore_deletes_newly_created_file(tmp_path):  # 定义函数 test_restore_deletes_newly_created_file：self 相当于 Java 的 this，必须写在第一个参数
    """文件改之前不存在 → 恢复时应该删掉它。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    target = tmp_path / "new.txt"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    checkpoint = store.save(session_id="s1", tool="Write", paths=[target])  # 给变量 checkpoint 赋值；冒号后面是类型提示，不强制检查
    assert checkpoint is not None  # 执行一行 Python 代码
    assert checkpoint.files[0].existed is False  # 执行一行 Python 代码

    target.write_text("新文件", encoding="utf-8")  # 把文本写入文件
    result = store.restore(checkpoint.id, "s1")  # 给变量 result 赋值；冒号后面是类型提示，不强制检查

    assert result.deleted  # 执行一行 Python 代码
    assert not target.exists()  # 判断文件或目录是否存在


def test_restore_multiple_files(tmp_path):  # 定义函数 test_restore_multiple_files：self 相当于 Java 的 this，必须写在第一个参数
    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    a = tmp_path / "a.txt"  # 给变量 a 赋值；冒号后面是类型提示，不强制检查
    b = tmp_path / "b.txt"  # 给变量 b 赋值；冒号后面是类型提示，不强制检查
    a.write_text("A", encoding="utf-8")  # 把文本写入文件
    b.write_text("B", encoding="utf-8")  # 把文本写入文件
    checkpoint = store.save(session_id="s1", tool="MultiEdit", paths=[a, b])  # 给变量 checkpoint 赋值；冒号后面是类型提示，不强制检查

    a.write_text("A2", encoding="utf-8")  # 把文本写入文件
    b.write_text("B2", encoding="utf-8")  # 把文本写入文件
    store.restore(checkpoint.id, "s1")  # 执行一行 Python 代码

    assert a.read_text(encoding="utf-8") == "A"  # 从文件读取文本
    assert b.read_text(encoding="utf-8") == "B"  # 从文件读取文本


def test_restore_unknown_checkpoint(tmp_path):  # 定义函数 test_restore_unknown_checkpoint：self 相当于 Java 的 this，必须写在第一个参数
    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    result = store.restore("nope", "s1")  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert not result.ok  # 执行一行 Python 代码
    assert result.failed  # 执行一行 Python 代码


def test_checkpoints_are_scoped_per_session(tmp_path):  # 定义函数 test_checkpoints_are_scoped_per_session：self 相当于 Java 的 this，必须写在第一个参数
    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    target = tmp_path / "a.txt"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    target.write_text("x", encoding="utf-8")  # 把文本写入文件
    store.save(session_id="s1", tool="Write", paths=[target])  # 执行一行 Python 代码
    store.save(session_id="s2", tool="Write", paths=[target])  # 执行一行 Python 代码

    assert len(store.list("s1")) == 1  # 执行一行 Python 代码
    assert len(store.list("s2")) == 1  # 执行一行 Python 代码
    assert len(store.list()) == 2  # 不带会话过滤就是全部


def test_prune_keeps_recent(tmp_path):  # 定义函数 test_prune_keeps_recent：self 相当于 Java 的 this，必须写在第一个参数
    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    target = tmp_path / "a.txt"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    target.write_text("x", encoding="utf-8")  # 把文本写入文件
    for _ in range(5):  # 循环遍历：依次取出序列里的每个元素
        store.save(session_id="s1", tool="Write", paths=[target])  # 执行一行 Python 代码
    store.prune("s1", keep=3)  # 执行一行 Python 代码
    assert len(store.list("s1")) == 3  # 执行一行 Python 代码


# --------------------------------------------------------------------------
# Agent 层：改文件之前到底有没有自动留检查点
# --------------------------------------------------------------------------
class _FakeProvider:  # 定义类 _FakeProvider
    """这里不跟模型打交道，只要能构造出 Agent 就行。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    name = "fake"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查

    async def complete(self, **kwargs):  # pragma: no cover - 测试里不会调用
        return ""  # 返回结果并结束当前函数；没有值就返回 None

    async def aclose(self) -> None:  # 定义异步函数 aclose：调用时要 await，不会卡住整个程序
        return None  # 返回结果并结束当前函数；没有值就返回 None


def _agent(tmp_path, *, checkpoints: bool = True):  # 定义函数 _agent：self 相当于 Java 的 this，必须写在第一个参数
    from yotcode.agent import Agent  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
    from yotcode.tools import create_tools  # 从指定模块导入名称（相对导入时点号表示当前包）

    config = Config(  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        cwd=tmp_path,  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        permission_mode="bypassPermissions",  # 给变量 permission_mode 赋值；冒号后面是类型提示，不强制检查
        ui={"checkpoints": checkpoints},  # 给变量 ui 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    return Agent(config, _FakeProvider(), create_tools())  # 返回结果并结束当前函数；没有值就返回 None


async def test_agent_snapshots_before_write(tmp_path):  # 定义异步函数 test_agent_snapshots_before_write：调用时要 await，不会卡住整个程序
    """Agent 改文件之前应该自动留检查点，并且能原样退回去。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    from yotcode.types import ToolUseBlock  # 从指定模块导入名称（相对导入时点号表示当前包）

    target = tmp_path / "demo.py"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    target.write_text("print('原始')\n", encoding="utf-8")  # 把文本写入文件

    agent = _agent(tmp_path)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    result = await agent._execute_tool(ToolUseBlock(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        id="toolu_1",  # 给变量 id 赋值；冒号后面是类型提示，不强制检查
        name="Write",  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
        input={"file_path": str(target), "content": "print('改坏了')\n"},  # 给变量 input 赋值；冒号后面是类型提示，不强制检查
    ))  # 执行一行 Python 代码
    assert not result.is_error  # 执行一行 Python 代码
    assert target.read_text(encoding="utf-8") == "print('改坏了')\n"  # 从文件读取文本

    store = _store(tmp_path)  # 给变量 store 赋值；冒号后面是类型提示，不强制检查
    checkpoints = store.list(agent.session.meta.id)  # 给变量 checkpoints 赋值；冒号后面是类型提示，不强制检查
    assert len(checkpoints) == 1  # 执行一行 Python 代码
    assert checkpoints[0].tool == "Write"  # 执行一行 Python 代码

    # 回退之后应该变回原始内容
    restore = store.restore(checkpoints[0].id, agent.session.meta.id)  # 给变量 restore 赋值；冒号后面是类型提示，不强制检查
    assert restore.ok  # 执行一行 Python 代码
    assert target.read_text(encoding="utf-8") == "print('原始')\n"  # 从文件读取文本


async def test_agent_snapshot_disabled(tmp_path):  # 定义异步函数 test_agent_snapshot_disabled：调用时要 await，不会卡住整个程序
    """关掉检查点之后就不该产生任何快照。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    from yotcode.types import ToolUseBlock  # 从指定模块导入名称（相对导入时点号表示当前包）

    target = tmp_path / "demo.py"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    target.write_text("x", encoding="utf-8")  # 把文本写入文件

    agent = _agent(tmp_path, checkpoints=False)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    await agent._execute_tool(ToolUseBlock(  # 等待异步操作完成，期间让出执行权给别的任务
        id="toolu_1",  # 给变量 id 赋值；冒号后面是类型提示，不强制检查
        name="Write",  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
        input={"file_path": str(target), "content": "y"},  # 给变量 input 赋值；冒号后面是类型提示，不强制检查
    ))  # 执行一行 Python 代码

    assert _store(tmp_path).list(agent.session.meta.id) == []  # 执行一行 Python 代码


async def test_read_only_tool_creates_no_checkpoint(tmp_path):  # 定义异步函数 test_read_only_tool_creates_no_checkpoint：调用时要 await，不会卡住整个程序
    """只读工具不改文件，就不该留检查点。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    from yotcode.types import ToolUseBlock  # 从指定模块导入名称（相对导入时点号表示当前包）

    target = tmp_path / "demo.py"  # 给变量 target 赋值；冒号后面是类型提示，不强制检查
    target.write_text("hello", encoding="utf-8")  # 把文本写入文件

    agent = _agent(tmp_path)  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查
    result = await agent._execute_tool(ToolUseBlock(  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
        id="toolu_1", name="Read", input={"file_path": str(target)},  # 给变量 id 赋值；冒号后面是类型提示，不强制检查
    ))  # 执行一行 Python 代码
    assert not result.is_error  # 执行一行 Python 代码
    assert _store(tmp_path).list(agent.session.meta.id) == []  # 执行一行 Python 代码

