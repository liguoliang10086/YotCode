"""Skill（技能包）：把一套可复用的流程/知识写成文件，模型按需加载。

思路和 Claude Code 的 Skills 一致，叫「渐进式披露」：

  1. 启动时只在 system prompt 里放每个 skill 的 name + description（几十 token）；
  2. 模型判断某个 skill 和当前任务相关时，调用 Skill 工具把正文读进来；
  3. 这样既不会让无关知识污染上下文，也不会白白占满 token。

为什么需要它：CLAUDE.md 是「无条件全量塞进 system prompt」的，
项目一大就又长又吵，而且模型分不清哪段记忆和当前任务有关。
Skill 把它拆成一个个独立的小包，由模型自己决定要不要打开。

文件格式（目录任选其一，项目级优先于用户级）：

    .yotcode/skills/<名字>/SKILL.md
    .claude/skills/<名字>/SKILL.md
    ~/.yotcode/skills/<名字>/SKILL.md
    ~/.claude/skills/<名字>/SKILL.md

内容示例：

    ---
    name: release
    description: 发布流程：跑测试、打 tag、写 changelog
    allowed-tools: Bash, Read
    ---

    # 发布步骤

    1. 先跑 `pytest -q`
    2. 再按 CHANGELOG 更新版本号
    @scripts/release.py

约定：
  - name 缺省用目录名；
  - description 强烈建议写清楚「什么时候该用它」——它是模型唯一的判断依据；
  - allowed-tools 可选，目前只是随正文一起交给模型的提示，不做强制拦截；
  - 正文里可以单独一行写 `@相对路径` 导入其它文件（相对 skill 所在目录）。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

from dataclasses import dataclass, field  # 从指定模块导入名称（相对导入时点号表示当前包）
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

from .config import home_dir, project_config_dir  # 从指定模块导入名称（相对导入时点号表示当前包）
from .memory import expand_imports  # 从指定模块导入名称（相对导入时点号表示当前包）
from .utils import parse_frontmatter, read_text  # 从指定模块导入名称（相对导入时点号表示当前包）

# skill 正文最多读多少字节，防止一个手滑写进巨型文件把上下文撑爆
MAX_SKILL_BYTES = 200_000  # 给变量 MAX_SKILL_BYTES 赋值；冒号后面是类型提示，不强制检查


@dataclass  # 装饰器：自动生成 __init__、__eq__ 等样板代码，类似 Lombok @Data
class SkillSpec:  # 定义类 SkillSpec
    """一个技能包的元信息。body 是正文（按需加载时才读）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__

    name: str  # 执行一行 Python 代码
    description: str  # 执行一行 Python 代码
    path: Path  # 执行一行 Python 代码
    body: str = ""  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
    allowed_tools: list[str] = field(default_factory=list)  # 给变量 allowed_tools 赋值；冒号后面是类型提示，不强制检查
    source: str = ""  # 来自哪个目录，方便 UI 展示来源

    @property  # 装饰器：把方法变成像属性一样访问，不用加括号
    def directory(self) -> Path:  # 定义函数 directory：self 相当于 Java 的 this，必须写在第一个参数
        return self.path.parent  # 返回结果并结束当前函数；没有值就返回 None


def skill_dirs(cwd: Path, home: Path | None = None) -> list[Path]:  # 定义函数 skill_dirs：self 相当于 Java 的 this，必须写在第一个参数
    """返回所有会被扫描的 skill 目录，按优先级从高到低排列。

    项目级目录排在用户级前面：同名 skill 以先扫到的为准，
    也就是项目里的定义会覆盖用户全局的定义。
    """
    base = Path(cwd)  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    user_home = Path(home) if home is not None else home_dir()  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
    return [  # 返回结果并结束当前函数；没有值就返回 None
        project_config_dir(base) / "skills",  # 执行一行 Python 代码
        base / ".claude" / "skills",  # 执行一行 Python 代码
        user_home / "skills",  # 执行一行 Python 代码
        user_home / ".claude" / "skills",  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _read_skill_file(path: Path) -> tuple[dict, str]:  # 定义函数 _read_skill_file：self 相当于 Java 的 this，必须写在第一个参数
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        if path.stat().st_size > MAX_SKILL_BYTES:  # 条件判断：条件成立才执行下面缩进的代码
            text, _, _ = read_text(path)  # 执行一行 Python 代码
            raw = text[:MAX_SKILL_BYTES] + "\n... (skill file truncated)"  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            raw, _, _ = read_text(path)  # 执行一行 Python 代码
    except OSError:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return {}, ""  # 返回结果并结束当前函数；没有值就返回 None
    meta, body = parse_frontmatter(raw)  # 执行一行 Python 代码
    return meta, body  # 返回结果并结束当前函数；没有值就返回 None


def load_skills(cwd: Path, home: Path | None = None) -> dict[str, SkillSpec]:  # 定义函数 load_skills：self 相当于 Java 的 this，必须写在第一个参数
    """扫描所有 skill 目录，返回 {名字: SkillSpec}。

    同名 skill 只保留优先级最高的那个（项目级覆盖用户级）。
    只读元信息（frontmatter），正文留到真正调用 Skill 工具时才读。
    """
    skills: dict[str, SkillSpec] = {}  # 给变量 skills 赋值；冒号后面是类型提示，不强制检查
    for directory in skill_dirs(cwd, home):  # 循环遍历：依次取出序列里的每个元素
        if not directory.is_dir():  # 条件判断：条件成立才执行下面缩进的代码
            continue  # 跳过本轮循环剩下的代码，直接进入下一轮
        # 两种放法都支持：<目录>/SKILL.md 和 <目录>/<名字>.md
        candidates = sorted(directory.glob("*/SKILL.md"))  # 给变量 candidates 赋值；冒号后面是类型提示，不强制检查
        candidates += sorted(directory.glob("*.md"))  # 执行一行 Python 代码
        for path in candidates:  # 循环遍历：依次取出序列里的每个元素
            meta, _ = _read_skill_file(path)  # 执行一行 Python 代码
            # SKILL.md 用它所在的目录名兜底，普通 .md 用文件名兜底
            default_name = path.parent.name if path.name == "SKILL.md" else path.stem  # 给变量 default_name 赋值；冒号后面是类型提示，不强制检查
            name = str(meta.get("name") or default_name).strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
            if not name:  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            if name in skills:  # 条件判断：条件成立才执行下面缩进的代码
                # 已经有更高优先级的同名 skill 了，跳过
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            tools = meta.get("allowed-tools") or meta.get("allowed_tools")  # 安全读取字典的值：键不存在时返回默认值而不报错
            if isinstance(tools, str):  # 条件判断：条件成立才执行下面缩进的代码
                tools = [t.strip() for t in tools.split(",") if t.strip()]  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
            elif not isinstance(tools, list):  # 否则如果：前面条件都不成立时，再判断这个条件
                tools = []  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
            skills[name] = SkillSpec(  # 执行一行 Python 代码
                name=name,  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
                description=str(meta.get("description") or "").strip(),  # 安全读取字典的值：键不存在时返回默认值而不报错
                path=path,  # 给变量 path 赋值；冒号后面是类型提示，不强制检查
                allowed_tools=[str(t) for t in tools],  # 给变量 allowed_tools 赋值；冒号后面是类型提示，不强制检查
                source=str(directory),  # 给变量 source 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    return skills  # 返回结果并结束当前函数；没有值就返回 None


def skill_body(spec: SkillSpec) -> str:  # 定义函数 skill_body：self 相当于 Java 的 this，必须写在第一个参数
    """读取 skill 正文，并把 `@相对路径` 展开成文件内容。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    meta, body = _read_skill_file(spec.path)  # 执行一行 Python 代码
    if not body.strip():  # 条件判断：条件成立才执行下面缩进的代码
        return ""  # 返回结果并结束当前函数；没有值就返回 None
    # 相对路径以 skill 文件所在目录为基准
    return expand_imports(body, spec.path.parent).strip()  # 返回结果并结束当前函数；没有值就返回 None


def skill_listing(cwd: Path, home: Path | None = None) -> str:  # 定义函数 skill_listing：self 相当于 Java 的 this，必须写在第一个参数
    """生成放进 system prompt 的清单：只有名字和描述，不含正文。

    这是「渐进式披露」的关键——几百个 skill 也只占几十 token，
    正文要等模型自己决定要用时再通过 Skill 工具读。
    """
    skills = load_skills(cwd, home)  # 给变量 skills 赋值；冒号后面是类型提示，不强制检查
    if not skills:  # 条件判断：条件成立才执行下面缩进的代码
        return ""  # 返回结果并结束当前函数；没有值就返回 None
    lines = [  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        "# Skills",  # 执行一行 Python 代码
        "",  # 执行一行 Python 代码
        "这些是可复用的流程/知识包。只有当任务和某个 skill 相关时，"  # 执行一行 Python 代码
        "才调用 Skill 工具把它的正文读进来；不需要就完全不要碰。",  # 执行一行 Python 代码
        "",  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    for name, spec in skills.items():  # 循环遍历：依次取出序列里的每个元素
        desc = spec.description or "(no description)"  # 给变量 desc 赋值；冒号后面是类型提示，不强制检查
        tools = ""  # 给变量 tools 赋值；冒号后面是类型提示，不强制检查
        if spec.allowed_tools:  # 条件判断：条件成立才执行下面缩进的代码
            tools = f"  (建议只用这些工具: {', '.join(spec.allowed_tools)})"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        lines.append(f"- {name}: {desc}{tools}")  # 往列表末尾追加一个元素
    return "\n".join(lines)  # 返回结果并结束当前函数；没有值就返回 None
 
