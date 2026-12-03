#!/usr/bin/env python3
"""YotCode 一键安装脚本（跨平台）。

用法：
    python install.py                # 安装 YotCode + 配置 PATH + 生成全局模板
    python install.py --path-only    # 只配置 PATH（已 pip 安装过时用）
    python install.py --no-install   # 跳过 pip 安装，只做 PATH 与模板

也可以完全不用本脚本，直接：
    python -m pip install "git+https://github.com/liguoliang10086/YotCode.git"
    python -m yotcode --setup-path

给 Java 背景读者的 Python 速览
------------------------------
* ``from __future__ import annotations``：让类型注解“延迟求值”。
  类型注解本来就是给 IDE/阅读者看的，Python 运行时通常不强制检查；这行让它们在
  运行时不立刻计算，避免 A 引用 B、B 又引用 A 时的循环导入问题。
* ``def f() -> bool:``：定义函数，``-> bool`` 是返回值类型提示，类似 Java 的 boolean。
  它不强制生效，只是提示。
* ``try/except 异常类型 as e:``：Java 的 try/catch(Exception e)。
* ``list[str]``：类型提示“元素是字符串的列表”，类似 Java 的 List<String>。
* ``f"字符串{变量}"``：f-string，把变量值嵌进字符串，等价于 Java 的字符串拼接/format。
* ``if __name__ == "__main__":``：Python 没有 Java 的 main 方法入口约定，
  靠这个判断“本文件是直接运行的，还是被别的文件 import 的”。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

# 导入标准库模块：argparse 处理命令行参数，subprocess 启动外部命令，sys 访问解释器本身。
# Java 里大概是 import java.util.* / ProcessBuilder / System 这类感觉。
import argparse  # 导入 argparse 模块，之后可以用 模块名.功能 调用
import subprocess  # 导入 subprocess 模块，之后可以用 模块名.功能 调用
import sys  # 导入 sys 模块，之后可以用 模块名.功能 调用


# 常量：远程仓库地址。Python 约定全大写变量名表示“常量”（实际仍可改，只是习惯）。
REPO = "https://github.com/liguoliang10086/YotCode.git"  # 给变量 REPO 赋值；冒号后面是类型提示，不强制检查


def pip_install() -> bool:  # 定义函数 pip_install：self 相当于 Java 的 this，必须写在第一个参数
    """调用 pip 从 GitHub 安装 YotCode；成功返回 True，失败返回 False。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    print("[1/3] 安装 YotCode ...")  # 打印内容到标准输出（屏幕）

    # sys.executable 是“当前正在运行的 Python 解释器的完整路径”。
    # 为什么不用裸写 python？因为用户可能有多个 Python，直接写 python 可能调到别的版本。
    # 这个列表就是一条命令，等价于在终端敲：
    #   C:\...\python.exe -m pip install git+https://github.com/liguoliang10086/YotCode.git
    # -m pip 的意思是“把这个 Python 自带的 pip 模块当脚本运行”，更可靠。
    cmd = [sys.executable, "-m", "pip", "install", f"git+{REPO}"]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接

    # " ".join(cmd) 把列表元素用空格拼成一个字符串，只用于打印给人看。
    print("      " + " ".join(cmd))  # 打印内容到标准输出（屏幕）

    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住

        # 如果子进程返回码是 0（成功），check_call 正常返回；
        # 如果返回码非 0（失败），它会自动抛 CalledProcessError 异常。
        # Java 里类似 ProcessBuilder + waitFor，但 Java 不会自动因非零退出码抛异常。
        subprocess.check_call(cmd)  # subprocess：启动或管理外部进程，类似 Java ProcessBuilder
        print("      安装完成。")  # 打印内容到标准输出（屏幕）
        return True  # 返回结果并结束当前函数；没有值就返回 None
    except subprocess.CalledProcessError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        # 只有 pip 返回非零时才进到这里。exc.returncode 就是 pip 的退出码。
        print(f"      安装失败（退出码 {exc.returncode}）。")  # 打印内容到标准输出（屏幕）
        print("      可尝试镜像源：")  # 打印内容到标准输出（屏幕）
        # 这行只是打印一条可复制的命令，并不自动执行。
        print(f'      {sys.executable} -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple "git+{REPO}"')  # 打印内容到标准输出（屏幕）
        return False  # 返回结果并结束当前函数；没有值就返回 None


def setup_path() -> None:  # 定义函数 setup_path：self 相当于 Java 的 this，必须写在第一个参数
    """调用 yotcode 包里的 setup_path()，把命令目录写进用户 PATH。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    print("[2/3] 配置命令行 PATH ...")  # 打印内容到标准输出（屏幕）
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        # 这行 import 写在函数内部，而不是文件开头：
        # 因为安装脚本运行时 yotcode 包可能刚被 pip 装好才可用，延迟导入更稳妥。
        # as do_setup_path 是给函数起别名，避免和外层的 setup_path() 重名。
        from yotcode.setup import setup_path as do_setup_path  # 从指定模块导入名称（相对导入时点号表示当前包）

        # 这个函数返回三样东西，Python 用“解包赋值”一次接住：
        #   _changed       是否真的改了 PATH（下划线开头表示“我不用这个变量”）
        #   message        给用户看的提示文字
        #   directory      被写入 PATH 的目录
        _changed, message, directory = do_setup_path()  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        print(f"      命令目录：{directory}")  # 打印内容到标准输出（屏幕）
        print(f"      {message}")  # 打印内容到标准输出（屏幕）
    except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        # 兜底：PATH 配置失败也不能让整个安装脚本崩掉。
        print(f"      跳过 PATH 配置：{exc}")  # 打印内容到标准输出（屏幕）


def setup_templates() -> None:  # 定义函数 setup_templates：self 相当于 Java 的 this，必须写在第一个参数
    """在 ~/.yotcode 下生成全注释的 .env / settings.json 模板。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    print("[3/3] 生成全局配置模板 ...")  # 打印内容到标准输出（屏幕）
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        from yotcode.config import home_dir  # 从指定模块导入名称（相对导入时点号表示当前包）
        from yotcode.setup import ensure_user_templates  # 从指定模块导入名称（相对导入时点号表示当前包）

        created = ensure_user_templates()  # 给变量 created 赋值；冒号后面是类型提示，不强制检查
        # home_dir() 返回用户配置目录，例如 C:\Users\LGL\.yotcode
        print(f"      全局配置目录：{home_dir()}")  # 打印内容到标准输出（屏幕）
        # for 循环遍历 created 列表，每个路径打印一行。
        for path in created:  # 循环遍历：依次取出序列里的每个元素
            print(f"      已生成：{path}")  # 打印内容到标准输出（屏幕）
        if not created:  # 条件判断：条件成立才执行下面缩进的代码
            # 空列表在 if 里被视为“假”，所以 not created 表示“没有新文件被创建”。
            print("      模板已存在，未覆盖。")  # 打印内容到标准输出（屏幕）
    except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        print(f"      跳过模板生成：{exc}")  # 打印内容到标准输出（屏幕）


def main() -> int:  # 定义函数 main：self 相当于 Java 的 this，必须写在第一个参数
    """主流程：解析参数 → 按需安装 → 配置 PATH → 生成模板 → 返回退出码。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    # argparse 是标准库命令行参数解析器。
    # description 会在 --help 时显示。
    parser = argparse.ArgumentParser(description="YotCode 一键安装脚本")  # 给变量 parser 赋值；冒号后面是类型提示，不强制检查

    # add_argument 声明一个可选参数。
    # action="store_true" 表示：用户写了 --path-only，args.path_only 就是 True；
    # 没写就是 False。Java 里要自己判断 args 数组里有没有这个字符串。
    parser.add_argument("--path-only", action="store_true", help="只配置 PATH，不安装")  # 执行一行 Python 代码
    parser.add_argument("--no-install", action="store_true", help="跳过 pip 安装")  # 执行一行 Python 代码

    # parse_args() 真正去读 sys.argv（命令行参数），返回一个 Namespace 对象。
    # 于是可以用 args.path_only 这种“点属性”的方式取值。
    args = parser.parse_args()  # 给变量 args 赋值；冒号后面是类型提示，不强制检查

    ok = True  # 给变量 ok 赋值；冒号后面是类型提示，不强制检查

    # 只有既不是 --path-only、也不是 --no-install 时，才真的执行 pip 安装。
    if not args.path_only and not args.no_install:  # 条件判断：条件成立才执行下面缩进的代码
        ok = pip_install()  # 给变量 ok 赋值；冒号后面是类型提示，不强制检查

    # --path-only：只配 PATH，然后提前 return 0，后面的模板生成就不做了。
    if args.path_only:  # 条件判断：条件成立才执行下面缩进的代码
        setup_path()  # 执行一行 Python 代码
        return 0  # 返回结果并结束当前函数；没有值就返回 None

    # 安装成功（或 --no-install）才继续做 PATH 和模板。
    if ok:  # 条件判断：条件成立才执行下面缩进的代码
        setup_path()  # 执行一行 Python 代码
        setup_templates()  # 执行一行 Python 代码
        print("\n完成。请重新打开终端，然后运行：yot --version")  # 打印内容到标准输出（屏幕）
        print("配置模型：编辑 ~/.yotcode/.env 取消注释需要的 API Key，")  # 打印内容到标准输出（屏幕）
        print("或用 yot --setup 查看完整配置指引。")  # 打印内容到标准输出（屏幕）

    # 三元表达式：ok 为 True 返回 0（成功），否则返回 1（失败）。
    # Java 里写 return ok ? 0 : 1;
    return 0 if ok else 1  # 返回结果并结束当前函数；没有值就返回 None


# 当这个文件被直接 `python install.py` 运行时，__name__ 的值是 "__main__"；
# 如果被别的 Python 文件 import，__name__ 是模块名 "install"，下面的就不会执行。
# Java 没有这个语法，只能靠约定一个 static main 方法。
if __name__ == "__main__":  # 条件判断：条件成立才执行下面缩进的代码
    # sys.exit(码) 把 main() 的返回值作为进程退出码交给操作系统：
    #   0 = 成功，非 0 = 失败。CI/脚本会根据它判断安装是否成功。
    sys.exit(main())  # 退出程序并把括号里的值作为退出码交给操作系统
