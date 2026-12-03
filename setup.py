"""构建期辅助脚本（项目主要配置在 pyproject.toml）。

两个用途：
1. 把 ``yotcode_boot.pth`` 打进 wheel 的顶层（安装后落到 site-packages 根目录，
   Python 每次启动都会执行它，触发 yotcode._boot 的 PATH 配置）。
2. 在 pip install 的**构建阶段**就把 Scripts 目录写进用户 PATH。

为什么第 2 点重要
-----------------
只靠 .pth 有个体验断点：它要在「安装后的下一次 Python 启动」才执行，而用户
常见流程是 `pip install ...` 完直接在同一个 cmd 敲 `yot`——中间没有新的 Python
进程，.pth 没机会跑。pip 构建 wheel 时会在用户真实 Python 上执行 setup.py
（实测此时 sys.executable / sysconfig 都指向真实环境），所以趁这个时机先写一次
PATH，pip install 返回时注册表就已配置好，用户重开终端即可用。

写入逻辑复用 yotcode._boot 里的函数，保证与 .pth 引导行为一致（幂等、静默、
无管理员权限）。写入失败绝不影响安装本身。

给 Java 背景读者的 Python 速览（看本文件时会遇到）
------------------------------------------------
* ``from __future__ import annotations``：让类型注解“先记下来、运行时不立刻求值”。
  Java 的泛型/注解是编译期信息；Python 的类型注解默认也不强制检查，这行只是更保守。
* ``def f(x: int) -> str:``：定义函数，``x: int`` 是参数类型提示，``-> str`` 是返回值
  类型提示。它们不强制生效，只是给 IDE 和阅读者看的；相当于 Java 的 `int x` / `String f()`。
* ``import xxx as yyy``：导入并起别名，类似 Java 里给长类名起短名。
* ``from pathlib import Path``：导入 `Path` 类。``Path(a) / b`` 用 `/` 运算符拼接路径，
  类似 Java 的 `Paths.get(a, b)`，比手写字符串拼接安全。
* ``__file__``：Python 自动提供的变量，表示“当前这个 .py 文件自己的路径”。
* ``class A(B):``：继承，等价于 Java 的 ``class A extends B``。
* ``self``：实例自己，等价于 Java 的 ``this``，但必须作为方法的第一个参数显式写出来。
* ``super().run()``：调用父类方法，等价于 Java 的 ``super.run()``。
* ``{}`` 是字典（dict），类似 Java 的 ``Map``：``{"build_py": 类}`` 表示“键 -> 值”。
* ``try/except`` 相当于 Java 的 ``try/catch``；``pass`` 表示“什么都不做，空语句”。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

# 导入标准库模块：shutil 用来复制文件，Path 用来安全地表示文件系统路径。
# Java 里大概是 import java.nio.file.* 这种感觉。
import shutil  # 导入 shutil 模块，之后可以用 模块名.功能 调用
from pathlib import Path  # 从指定模块导入名称（相对导入时点号表示当前包）

# setup() 是 setuptools 提供的“总入口”：告诉构建工具按 pyproject.toml 打包。
from setuptools import setup  # 从指定模块导入名称（相对导入时点号表示当前包）
# 把 setuptools 内部的 build_py 命令类导入进来，并起名为 _build_py。
# 下划线开头是 Python 的命名习惯，表示“这是内部用的名字，不希望外部直接引用”。
# Java 里如果要继承一个类需要 import，这里同理；``as`` 相当于起别名。
from setuptools.command.build_py import build_py as _build_py  # 从指定模块导入名称（相对导入时点号表示当前包）


def _configure_path_during_build() -> None:  # 定义函数 _configure_path_during_build：self 相当于 Java 的 this，必须写在第一个参数
    """构建阶段把真实 Python 的 Scripts 目录写入用户 PATH（幂等、容错）。

    Java 对照：
      * ``def 函数名(参数: 类型) -> 返回类型:`` 定义函数；这里 ``-> None`` 类似 void。
      * 函数体靠缩进表示，不需要 Java 的大括号。
    """
    # 整个函数包在 try 里：配置 PATH 是“锦上添花”，失败也不能让 pip install 报错。
    # Java 里就是 try { ... } catch (Exception e) { /* 忽略 */ }。
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        # sysconfig 是标准库，能问出“当前 Python 的 Scripts 目录在哪”。
        # pip 装的 yot.exe 就放在那个目录里。
        import sysconfig  # 导入 sysconfig 模块，之后可以用 模块名.功能 调用
        scripts = Path(sysconfig.get_path("scripts"))  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        if not scripts:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        # 复用引导模块的注册表写入函数（不检查 launcher：此时 yot.exe 还没装）。
        # importlib.util 允许“按文件路径动态加载一个 .py 文件”，类似 Java 反射/类加载器，
        # 但这里更简单：直接把 _boot.py 当模块执行一遍。
        import importlib.util  # 导入 importlib.util 模块，之后可以用 模块名.功能 调用
        # __file__ 是本文件 setup.py 的路径；.parent 是它所在目录；
        # `/` 被 Path 重载为“拼接路径”，所以得到 <项目>/yotcode/_boot.py。
        boot_src = Path(__file__).parent / "yotcode" / "_boot.py"  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        # spec 相当于“模块说明书”：描述从哪里加载、用什么加载器。
        spec = importlib.util.spec_from_file_location("_yot_boot", boot_src)  # 给变量 spec 赋值；冒号后面是类型提示，不强制检查
        if spec is None or spec.loader is None:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        # 根据说明书造出一个空的模块对象，相当于 Java 里先拿到 Class 对象。
        module = importlib.util.module_from_spec(spec)  # 给变量 module 赋值；冒号后面是类型提示，不强制检查
        # exec_module 真正执行 _boot.py 里的代码，把函数/变量填进 module。
        spec.loader.exec_module(module)  # 执行一行 Python 代码
        # 现在 module.add_user_path 就是 _boot.py 里定义的同名函数，可以直接调用。
        module.add_user_path(scripts)  # 执行一行 Python 代码
        # 更新注册表只影响新终端；再往当前 PATH 里已有的用户目录放转发脚本，
        # 这样 pip install 结束的同一个 cmd 里就能直接敲 yot / yotcode。
        # 构建阶段 yot.exe 还没生成，所以不要求 launcher 已存在。
        module.ensure_command_shims(scripts, require_launcher=False)  # 执行一行 Python 代码
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        # PATH 配置失败绝不能拖垮安装。
        # pass 是 Python 的空语句：捕获异常后什么都不做，程序继续往下走。
        pass  # 空语句：什么都不做，仅用于占位保证语法完整


class _BuildPyWithPth(_build_py):  # 定义类 _BuildPyWithPth，继承 _build_py
    """标准 build_py 之后：打进 .pth，并在构建阶段配置用户 PATH。

    Java 对照：
      * ``class 子类(父类):`` 就是 ``class 子类 extends 父类``。
      * 这里继承 setuptools 自带的 ``build_py`` 命令类，只改写 ``run()`` 一个方法，
        其余行为全部沿用父类。这是 Python 里很常见的“钩子式扩展”：框架留一个类，
        你继承它并覆盖某个方法，框架运行时就会调用你的版本。
      * 为什么起名带下划线？因为它是内部实现类，不打算给用户直接 import。
    """

    def run(self) -> None:  # 定义函数 run：self 相当于 Java 的 this，必须写在第一个参数
        """覆盖父类的 run() 方法。

        ``self`` 就是实例本身（Java 的 this），但 Python 要求写在参数列表第一位。
        返回类型 ``-> None`` 表示这个方法不返回东西，类似 Java 的 void。
        """
        # super() 拿到“父类对象”，.run() 调用父类原本的实现。
        # 等价于 Java 的 super.run()。
        #
        # 为什么必须先调用？
        # 父类的 run() 才是真正干标准打包活的人：它会创建 build/lib 目录、
        # 把 yotcode 包复制进去。如果跳过这一步，下面要写入的 target 目录可能还不存在，
        # 或者我们复制进去的 .pth 会被父类后续清理掉。
        # 所以顺序是：先让父类完成标准流程，再叠加我们的额外动作。
        super().run()  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()

        # 构建期就把 PATH 配好（pip install 过程中执行）。
        # 这一步发生在 pip 构建 wheel 时，此时 sysconfig 指向用户的真实 Python，
        # 所以写注册表写的是正确环境，而不是临时的构建沙箱。
        _configure_path_during_build()  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用

        # 找到项目根目录下的 yotcode_boot.pth 源文件。
        # __file__ = 本文件 setup.py 的路径；.parent = 本文件所在目录；
        # `/ "yotcode_boot.pth"` = 在该目录下拼出这个文件名。
        source = Path(__file__).parent / "yotcode_boot.pth"  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        if not source.exists():  # 条件判断：条件成立才执行下面缩进的代码
            # 模板文件不存在就什么都不做，不能让打包失败。
            return  # 返回结果并结束当前函数；没有值就返回 None

        # self.build_lib 是父类 build_py 提供的属性：构建输出目录（通常是 build/lib）。
        # 我们把 .pth 复制到这个目录，它就会被一起打进 wheel，安装后落到 site-packages。
        target = Path(self.build_lib) / "yotcode_boot.pth"  # 创建 Path 路径对象，比字符串更安全，可用 / 拼接路径
        # parents=True：父目录不存在就一并创建（Java: mkdirs）。
        # exist_ok=True：目录已存在也不报错（Java: Files.createDirectories 的默认行为）。
        target.parent.mkdir(parents=True, exist_ok=True)  # 创建目录；parents=True 表示父目录也一并创建
        # copyfile 只复制文件内容，不复制权限/时间戳；对这个文本文件足够。
        shutil.copyfile(source, target)  # 执行一行 Python 代码


# 最后一行是“注册钩子”：
# setup() 读取 pyproject.toml 的配置；cmdclass 参数是一个字典，
# 意思是“当 setuptools 要执行 build_py 这个步骤时，不要用默认的类，
# 改用我写的 _BuildPyWithPth”。这样上面的 run() 才会在打包时被调用。
# Java 里没有完全一样的语法，可以想象成把某个接口的实现注册进框架。
setup(cmdclass={"build_py": _BuildPyWithPth})  # 执行一行 Python 代码
