"""Generate deterministic screenshots for the redesigned TUI.

This is a development helper, not part of the test suite. It mounts sample
messages/tool cards directly so the visual design can be reviewed without
calling a real model.
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用
import tempfile  # 导入 tempfile 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径

from yotcode.config import build_config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools import ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.file_tools import EditTool, ReadTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.shell_tools import BashTool  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.types import ToolUseBlock  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.app import YotCodeApp  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.ui.widgets import AssistantMessage, ToolCard  # 从指定模块导入名称（相对导入时点号表示当前包）

ROOT = Path(__file__).resolve().parents[1]  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径


async def main() -> int:  # 定义异步函数 main：调用时要 await，不会卡住整个程序
    with tempfile.TemporaryDirectory() as tmp:  # with 块：进入时获取资源，离开时自动释放，类似 Java try-with-resources
        root = Path(tmp)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        (root / "hello.py").write_text("print('hi')\n", encoding="utf-8")  # 把文本写入文件
        config = build_config(root, mock=True)  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        app = YotCodeApp(config)  # 给变量 app 赋值；冒号后面是类型提示，不强制检查
        async with app.run_test(size=(120, 40)) as pilot:  # 异步上下文管理器：离开时自动释放异步资源
            await pilot.pause(0.4)  # 等待异步操作完成，期间让出执行权给别的任务

            app.add_user(  # 执行一行 Python 代码
                "Add a DeepSeek provider example to the docs and run the tests."  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

            assistant = AssistantMessage(  # 给变量 assistant 赋值；冒号后面是类型提示，不强制检查
                "I'll update the provider documentation, then run the test suite.\n\n"  # 执行一行 Python 代码
                "**Plan**\n"  # 执行一行 Python 代码
                "1. Add a DeepSeek section with environment variables and `settings.json`.\n"  # 执行一行 Python 代码
                "2. Verify the example configs against the real CLI.\n"  # 执行一行 Python 代码
                "3. Run the test suite."  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            app.transcript().mount(assistant)  # 执行一行 Python 代码
            assistant.start()  # 执行一行 Python 代码
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            await assistant.finish()  # 等待异步操作完成，期间让出执行权给别的任务

            read_block = ToolUseBlock(  # 给变量 read_block 赋值；冒号后面是类型提示，不强制检查
                "tool-read", "Read", {"file_path": "docs/使用手册.md"}  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            read_card = ToolCard(read_block, ReadTool())  # 给变量 read_card 赋值；冒号后面是类型提示，不强制检查
            app.transcript().mount(read_card)  # 执行一行 Python 代码
            read_card.set_result(  # 执行一行 Python 代码
                ToolResult(  # 执行一行 Python 代码
                    "1→# 使用手册\n"  # 执行一行 Python 代码
                    "2→\n"  # 执行一行 Python 代码
                    "3→## 安装\n"  # 执行一行 Python 代码
                    "4→\n"  # 执行一行 Python 代码
                    "5→```bash\n"  # 执行一行 Python 代码
                    "6→pip install -e .\n"  # 执行一行 Python 代码
                    "7→```"  # 执行一行 Python 代码
                ),  # 执行一行 Python 代码
                0.4,  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

            before = "## 配置\n\n- Anthropic\n"  # 给变量 before 赋值；冒号后面是类型提示，不强制检查
            after = (  # 给变量 after 赋值；冒号后面是类型提示，不强制检查
                "## 配置\n\n"  # 执行一行 Python 代码
                "- Anthropic\n"  # 执行一行 Python 代码
                "- DeepSeek（OpenAI 兼容）\n"  # 执行一行 Python 代码
                "- Ollama（本地，无需 API key）\n"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            edit_block = ToolUseBlock(  # 给变量 edit_block 赋值；冒号后面是类型提示，不强制检查
                "tool-edit",  # 执行一行 Python 代码
                "Edit",  # 执行一行 Python 代码
                {  # 执行一行 Python 代码
                    "file_path": "docs/使用手册.md",  # 执行一行 Python 代码
                    "old_string": "- Anthropic\n",  # 执行一行 Python 代码
                    "new_string": after,  # 执行一行 Python 代码
                },  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            edit_card = ToolCard(  # 给变量 edit_card 赋值；冒号后面是类型提示，不强制检查
                edit_block, EditTool(),  # 执行一行 Python 代码
                diff=("docs/使用手册.md", before, after),  # 给变量 diff 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            app.transcript().mount(edit_card)  # 执行一行 Python 代码
            edit_card.set_result(  # 执行一行 Python 代码
                ToolResult("Updated docs/使用手册.md with 2 additions."), 0.8  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

            bash_block = ToolUseBlock(  # 给变量 bash_block 赋值；冒号后面是类型提示，不强制检查
                "tool-bash", "Bash",  # 执行一行 Python 代码
                {"command": "python -m pytest -q", "description": "Run tests"},  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            bash_card = ToolCard(bash_block, BashTool())  # 给变量 bash_card 赋值；冒号后面是类型提示，不强制检查
            app.transcript().mount(bash_card)  # 执行一行 Python 代码
            bash_card.set_result(  # 执行一行 Python 代码
                ToolResult("........................................................\n"  # 执行一行 Python 代码
                           "72 passed in 6.41s"),  # 执行一行 Python 代码
                2.6,  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

            app.update_todos([  # 执行一行 Python 代码
                {"content": "阅读现有文档结构", "status": "completed",  # 执行一行 Python 代码
                 "activeForm": "阅读现有文档结构"},  # 执行一行 Python 代码
                {"content": "补充 DeepSeek / Ollama 示例", "status": "in_progress",  # 执行一行 Python 代码
                 "activeForm": "补充示例"},  # 执行一行 Python 代码
                {"content": "运行测试并检查手册链接", "status": "pending",  # 执行一行 Python 代码
                 "activeForm": "运行测试"},  # 执行一行 Python 代码
            ])  # 执行一行 Python 代码
            app.add_info("Status", app._status_report())  # 执行一行 Python 代码
            app.add_info("Usage and cost", app._cost_report())  # 执行一行 Python 代码
            app.prompt_area()._set_text("Also add an Ollama example")  # 执行一行 Python 代码
            await pilot.pause(0.5)  # 等待异步操作完成，期间让出执行权给别的任务

            app.transcript().scroll_home(animate=False)  # 执行一行 Python 代码
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            (ROOT / "scripts" / "preview-top.svg").write_text(  # 把文本写入文件
                app.export_screenshot(), encoding="utf-8"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

            app.transcript().scroll_end(animate=False)  # 执行一行 Python 代码
            await pilot.pause(0.3)  # 等待异步操作完成，期间让出执行权给别的任务
            (ROOT / "scripts" / "preview-bottom.svg").write_text(  # 把文本写入文件
                app.export_screenshot(), encoding="utf-8"  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            print("wrote preview-top.svg and preview-bottom.svg")  # 打印内容到标准输出（屏幕）
    return 0  # 返回结果并结束当前函数；没有值就返回 None


if __name__ == "__main__":  # 条件判断：条件成立才执行下面缩进的代码
    raise SystemExit(asyncio.run(main()))  # 主动抛出异常，交给上层 except 处理
