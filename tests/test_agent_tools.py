"""Agent 主循环的回归测试。

这里放"以前真的炸过"的坑，防止再犯：
工具执行完要回填结果给模型，这段路径上有个变量必须先初始化。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from yotcode.agent import Agent  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.providers.mock import MockProvider  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools import create_tools  # 从指定模块导入名称（相对导入时点号表示当前包）


async def test_run_with_tool_call_returns_normally(tmp_path):  # 定义异步函数 test_run_with_tool_call_returns_normally：调用时要 await，不会卡住整个程序
    """模型请求工具 → 执行 → 回填结果 → 再问一次模型 → 正常收尾。

    回归点：工具跑完后要判断"要不要立刻收尾"，那个标志位以前没初始化，
    走到那行就是 UnboundLocalError，AI 一调工具就崩。
    """
    provider = MockProvider(api_key="", base_url="mock://local", model="mock-claude")  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
    config = Config(cwd=tmp_path, permission_mode="bypassPermissions")  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
    agent = Agent(config, provider, create_tools())  # 给变量 agent 赋值；冒号后面是类型提示，不强制检查

    text = await agent.run("列出当前目录的文件")  # 给变量 text 赋值；冒号后面是类型提示，不强制检查

    assert text, "应该返回模型的最终回答"  # 执行一行 Python 代码
    # 工具结果确实回填进了历史
    tool_results = [  # 给变量 tool_results 赋值；冒号后面是类型提示，不强制检查
        block  # 执行一行 Python 代码
        for message in agent.session.messages  # 循环遍历：依次取出序列里的每个元素
        for block in message.content  # 循环遍历：依次取出序列里的每个元素
        if block.__class__.__name__ == "ToolResultBlock"  # 条件判断：条件成立才执行下面缩进的代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    assert tool_results, "工具结果应该被回填"  # 执行一行 Python 代码
