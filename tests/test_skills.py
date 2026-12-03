"""Skill（技能包）的加载、清单生成与 Skill 工具。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import asyncio  # 导入 asyncio 模块，之后可以用 模块名.功能 调用

from yotcode.config import Config  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.skills import load_skills, skill_body, skill_listing  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.base import ToolContext  # 从指定模块导入名称（相对导入时点号表示当前包）
from yotcode.tools.skill_tools import SkillTool  # 从指定模块导入名称（相对导入时点号表示当前包）


def _write_skill(root, name: str, frontmatter: str, body: str) -> None:  # 定义函数 _write_skill：self 相当于 Java 的 this，必须写在第一个参数
    directory = root / name  # 给变量 directory 赋值；冒号后面是类型提示，不强制检查
    directory.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
    (directory / "SKILL.md").write_text(  # 把文本写入文件
        f"---\n{frontmatter}\n---\n\n{body}\n", encoding="utf-8"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def test_load_skill_from_project_dir(tmp_path):  # 定义函数 test_load_skill_from_project_dir：self 相当于 Java 的 this，必须写在第一个参数
    _write_skill(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        tmp_path / ".yotcode" / "skills",  # 执行一行 Python 代码
        "release",  # 执行一行 Python 代码
        "name: release\ndescription: 发布流程",  # 执行一行 Python 代码
        "# 发布\n\n先跑测试。",  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    skills = load_skills(tmp_path, tmp_path / "home")  # 给变量 skills 赋值；冒号后面是类型提示，不强制检查
    assert "release" in skills  # 执行一行 Python 代码
    assert skills["release"].description == "发布流程"  # 执行一行 Python 代码
    assert "先跑测试" in skill_body(skills["release"])  # 执行一行 Python 代码


def test_project_skill_overrides_user_skill(tmp_path):  # 定义函数 test_project_skill_overrides_user_skill：self 相当于 Java 的 this，必须写在第一个参数
    home = tmp_path / "home"  # 给变量 home 赋值；冒号后面是类型提示，不强制检查
    _write_skill(home / ".yotcode" / "skills", "dup",  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                 "name: dup\ndescription: 用户级", "用户级正文")  # 执行一行 Python 代码
    _write_skill(tmp_path / ".yotcode" / "skills", "dup",  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                 "name: dup\ndescription: 项目级", "项目级正文")  # 执行一行 Python 代码

    skills = load_skills(tmp_path, home)  # 给变量 skills 赋值；冒号后面是类型提示，不强制检查
    assert skills["dup"].description == "项目级"  # 执行一行 Python 代码
    assert "项目级正文" in skill_body(skills["dup"])  # 执行一行 Python 代码


def test_listing_only_contains_metadata(tmp_path):  # 定义函数 test_listing_only_contains_metadata：self 相当于 Java 的 this，必须写在第一个参数
    """清单里只能有名字和描述，不能把正文塞进去（那会毁掉渐进式披露）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    _write_skill(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        tmp_path / ".yotcode" / "skills",  # 执行一行 Python 代码
        "big",  # 执行一行 Python 代码
        "name: big\ndescription: 一个很长的技能",  # 执行一行 Python 代码
        "正文" + "X" * 5000,  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    listing = skill_listing(tmp_path, tmp_path / "home")  # 给变量 listing 赋值；冒号后面是类型提示，不强制检查
    assert "big" in listing  # 执行一行 Python 代码
    assert "一个很长的技能" in listing  # 执行一行 Python 代码
    assert "X" * 100 not in listing  # 执行一行 Python 代码


def test_skill_body_expands_at_file_imports(tmp_path):  # 定义函数 test_skill_body_expands_at_file_imports：self 相当于 Java 的 this，必须写在第一个参数
    directory = tmp_path / ".yotcode" / "skills" / "release"  # 给变量 directory 赋值；冒号后面是类型提示，不强制检查
    directory.mkdir(parents=True)  # 创建目录；parents=True 表示父目录也一并创建
    (directory / "helper.txt").write_text("辅助内容", encoding="utf-8")  # 把文本写入文件
    (directory / "SKILL.md").write_text(  # 把文本写入文件
        "---\nname: release\ndescription: d\n---\n\n# 步骤\n@helper.txt\n", encoding="utf-8"  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    skills = load_skills(tmp_path, tmp_path / "home")  # 给变量 skills 赋值；冒号后面是类型提示，不强制检查
    body = skill_body(skills["release"])  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    assert "辅助内容" in body  # 执行一行 Python 代码
    assert "@helper.txt" not in body  # 执行一行 Python 代码


async def test_skill_tool_loads_body(tmp_path):  # 定义异步函数 test_skill_tool_loads_body：调用时要 await，不会卡住整个程序
    _write_skill(  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        tmp_path / ".yotcode" / "skills",  # 执行一行 Python 代码
        "release",  # 执行一行 Python 代码
        "name: release\ndescription: 发布流程\nallowed-tools: Bash, Read",  # 执行一行 Python 代码
        "# 发布\n\n记得先跑测试。",  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    ctx = ToolContext(  # 给变量 ctx 赋值；冒号后面是类型提示，不强制检查
        cwd=tmp_path,  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        config=Config(cwd=tmp_path),  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        cancel=asyncio.Event(),  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    tool = SkillTool()  # 给变量 tool 赋值；冒号后面是类型提示，不强制检查
    result = await tool.run({"name": "release"}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert not result.is_error  # 执行一行 Python 代码
    assert "记得先跑测试" in result.text  # 执行一行 Python 代码
    assert "Bash" in result.text  # 允许的工具会一起交给模型


async def test_skill_tool_reports_unknown_name(tmp_path):  # 定义异步函数 test_skill_tool_reports_unknown_name：调用时要 await，不会卡住整个程序
    ctx = ToolContext(  # 给变量 ctx 赋值；冒号后面是类型提示，不强制检查
        cwd=tmp_path,  # 给变量 cwd 赋值；冒号后面是类型提示，不强制检查
        config=Config(cwd=tmp_path),  # 给变量 config 赋值；冒号后面是类型提示，不强制检查
        cancel=asyncio.Event(),  # 给变量 cancel 赋值；冒号后面是类型提示，不强制检查
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    result = await SkillTool().run({"name": "nope"}, ctx)  # 给变量 result 赋值；冒号后面是类型提示，不强制检查
    assert result.is_error  # 执行一行 Python 代码
    assert "No skill named" in result.text  # 执行一行 Python 代码

