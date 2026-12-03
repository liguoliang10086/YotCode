"""Windows 经典控制台（conhost）字号调整、最大化与缓冲区同步。

终端程序的转义序列改不了字形大小，但 conhost 提供了
SetCurrentConsoleFontEx 可以调小字号；
ShowWindow(SW_MAXIMIZE) 可以最大化窗口；
SetConsoleScreenBufferSize 可以让缓冲区匹配窗口，消除滚动条和底部空白。

只在经典 cmd.exe 窗口生效：
  - Windows Terminal（有 WT_SESSION）自己管理字号/窗口/缓冲区，直接跳过；
  - 输出被重定向（管道/--print）时句柄无效，静默返回。

目标字号来自 config.font_size（可由 .env 里的 YOTCODE_FONT_SIZE 或
settings.json 的 ui.fontSize 指定），没配置时用 DEFAULT_TARGET。
字号是设定值：每次启动都会设成目标值，往大往小都生效。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import ctypes  # 导入 ctypes 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import time  # 导入 time 模块，之后可以用 模块名.功能 调用
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）

# 终端字号：经典 conhost 的默认字号偏大，消息正文显得很粗。
# 调到 13 后正文大小适中，整屏信息密度接近 Claude Code CLI。
DEFAULT_TARGET = 13  # 给变量 DEFAULT_TARGET 赋值；冒号后面是类型提示，不强制检查

# 允许的字号范围，防止 .env 里写错值把终端弄成看不清 / 装不下。
FONT_SIZE_MIN = 8  # 给变量 FONT_SIZE_MIN 赋值；冒号后面是类型提示，不强制检查
FONT_SIZE_MAX = 40  # 给变量 FONT_SIZE_MAX 赋值；冒号后面是类型提示，不强制检查


def resolve_font_size(value: object | None) -> int | None:  # 定义函数 resolve_font_size：self 相当于 Java 的 this，必须写在第一个参数
    """把用户给的字号解析成合法值；无法解析时返回 None（用默认值）。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if value is None:  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        size = int(str(value).strip())  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
    except (TypeError, ValueError):  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return None  # 返回结果并结束当前函数；没有值就返回 None
    return max(FONT_SIZE_MIN, min(size, FONT_SIZE_MAX))  # 返回结果并结束当前函数；没有值就返回 None


class _COORD(ctypes.Structure):  # 定义类 _COORD，继承 ctypes.Structure
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用


class _SMALL_RECT(ctypes.Structure):  # 定义类 _SMALL_RECT，继承 ctypes.Structure
    _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short),  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]  # 执行一行 Python 代码


class _CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):  # 定义类 _CONSOLE_SCREEN_BUFFER_INFO，继承 ctypes.Structure
    _fields_ = [  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        ("dwSize", _COORD),  # 执行一行 Python 代码
        ("dwCursorPosition", _COORD),  # 执行一行 Python 代码
        ("wAttributes", ctypes.c_ushort),  # 执行一行 Python 代码
        ("srWindow", _SMALL_RECT),  # 执行一行 Python 代码
        ("dwMaximumWindowSize", _COORD),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


class _CONSOLE_SCREEN_BUFFER_INFOEX(ctypes.Structure):  # 定义类 _CONSOLE_SCREEN_BUFFER_INFOEX，继承 ctypes.Structure
    _fields_ = [  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        ("cbSize", ctypes.c_ulong),  # 执行一行 Python 代码
        ("dwFlags", ctypes.c_ulong),  # 执行一行 Python 代码
        ("ColorTable", ctypes.c_ulong * 16),  # 执行一行 Python 代码
        ("srWindow", _SMALL_RECT),  # 执行一行 Python 代码
        ("dwMaximumWindowSize", _COORD),  # 执行一行 Python 代码
    ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束


def _set_console_background(handle: int, kernel32: Any,  # 定义函数 _set_console_background：self 相当于 Java 的 this，必须写在第一个参数
                            rgb: tuple[int, int, int]) -> None:  # 执行一行 Python 代码
    """把控制台默认背景色改成应用背景色，让预留的最后一Row看不出断层。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    red, green, blue = rgb  # 执行一行 Python 代码
    color = red | (green << 8) | (blue << 16)  # 给变量 color 赋值；冒号后面是类型提示，不强制检查
    info = _CONSOLE_SCREEN_BUFFER_INFOEX()  # 给变量 info 赋值；冒号后面是类型提示，不强制检查
    info.cbSize = ctypes.sizeof(_CONSOLE_SCREEN_BUFFER_INFOEX)  # 执行一行 Python 代码
    if not kernel32.GetConsoleScreenBufferInfoEx(handle, ctypes.byref(info)):  # 条件判断：条件成立才执行下面缩进的代码
        return  # 返回结果并结束当前函数；没有值就返回 None
    if info.ColorTable[0] == color:  # 条件判断：条件成立才执行下面缩进的代码
        return  # 返回结果并结束当前函数；没有值就返回 None
    info.ColorTable[0] = color  # 执行一行 Python 代码
    kernel32.SetConsoleScreenBufferInfoEx(handle, ctypes.byref(info))  # 执行一行 Python 代码


def _window_rect(handle: int, kernel32: Any) -> tuple[int, int, int, int] | None:  # 定义函数 _window_rect：self 相当于 Java 的 this，必须写在第一个参数
    """返回当前可见窗口矩形 (left, top, right, bottom)。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    info = _CONSOLE_SCREEN_BUFFER_INFO()  # 给变量 info 赋值；冒号后面是类型提示，不强制检查
    if not kernel32.GetConsoleScreenBufferInfo(handle, ctypes.byref(info)):  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    rect = (info.srWindow.Left, info.srWindow.Top,  # 给变量 rect 赋值；冒号后面是类型提示，不强制检查
            info.srWindow.Right, info.srWindow.Bottom)  # 执行一行 Python 代码
    if rect[2] < rect[0] or rect[3] < rect[1]:  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    return rect  # 返回结果并结束当前函数；没有值就返回 None


def _wait_window_stable(handle: int, kernel32: Any, *, tries: int = 40,  # 定义函数 _wait_window_stable：self 相当于 Java 的 this，必须写在第一个参数
                        delay: float = 0.1, stable_checks: int = 6  # 给变量 delay 赋值；冒号后面是类型提示，不强制检查
                        ) -> tuple[int, int, int, int] | None:  # 执行一行 Python 代码
    """轮询等待窗口矩形稳定（最大化/改字号是异步生效的）。

    连续 6 次读到相同尺寸才认为稳定，避免拿旧矩形做同步。之前只等 3 次
    ×50ms，字号变化常常还没生效，Textual 拿到的是旧的小尺寸，右边和底部
    就不会被重绘，留下灰块和黑带。
    """
    last_rect: tuple[int, int, int, int] | None = None  # 给变量 last_rect 赋值；冒号后面是类型提示，不强制检查
    last_size: tuple[int, int] | None = None  # 给变量 last_size 赋值；冒号后面是类型提示，不强制检查
    stable = 0  # 给变量 stable 赋值；冒号后面是类型提示，不强制检查
    for _ in range(tries):  # 循环遍历：依次取出序列里的每个元素
        rect = _window_rect(handle, kernel32)  # 给变量 rect 赋值；冒号后面是类型提示，不强制检查
        size = None if rect is None else (  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
            rect[2] - rect[0] + 1, rect[3] - rect[1] + 1  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        if size is not None and size == last_size:  # 条件判断：条件成立才执行下面缩进的代码
            stable += 1  # 执行一行 Python 代码
            if stable >= stable_checks:  # 条件判断：条件成立才执行下面缩进的代码
                return rect  # 返回结果并结束当前函数；没有值就返回 None
        else:  # 否则：上面条件都不成立时执行这里
            stable = 0  # 给变量 stable 赋值；冒号后面是类型提示，不强制检查
            last_size = size  # 给变量 last_size 赋值；冒号后面是类型提示，不强制检查
        last_rect = rect  # 给变量 last_rect 赋值；冒号后面是类型提示，不强制检查
        time.sleep(delay)  # 执行一行 Python 代码
    return last_rect  # 返回结果并结束当前函数；没有值就返回 None


def _disable_quick_edit() -> None:  # 定义函数 _disable_quick_edit：self 相当于 Java 的 this，必须写在第一个参数
    """关闭 conhost 快速编辑，避免点击/拖选留下灰色高亮块。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # 给变量 kernel32 赋值；冒号后面是类型提示，不强制检查
    handle = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
    if not handle or handle == -1:  # 条件判断：条件成立才执行下面缩进的代码
        return  # 返回结果并结束当前函数；没有值就返回 None
    mode = ctypes.c_ulong()  # 给变量 mode 赋值；冒号后面是类型提示，不强制检查
    if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):  # 条件判断：条件成立才执行下面缩进的代码
        return  # 返回结果并结束当前函数；没有值就返回 None
    enable_quick_edit = 0x0040  # 给变量 enable_quick_edit 赋值；冒号后面是类型提示，不强制检查
    new_mode = mode.value & ~enable_quick_edit  # 给变量 new_mode 赋值；冒号后面是类型提示，不强制检查
    if new_mode != mode.value:  # 条件判断：条件成立才执行下面缩进的代码
        kernel32.SetConsoleMode(handle, new_mode)  # 执行一行 Python 代码


def console_view_rows() -> int:  # 定义函数 console_view_rows：self 相当于 Java 的 this，必须写在第一个参数
    """返回控制台当前可见的行数。"""  # 文档字符串：说明模块/函数/类的作用，Python 会把它保存为 __doc__
    if os.name != "nt":  # 条件判断：条件成立才执行下面缩进的代码
        return 0  # 返回结果并结束当前函数；没有值就返回 None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # 给变量 kernel32 赋值；冒号后面是类型提示，不强制检查
    handle = kernel32.GetStdHandle(-11)  # 给变量 handle 赋值；冒号后面是类型提示，不强制检查
    if not handle or handle == -1:  # 条件判断：条件成立才执行下面缩进的代码
        return 0  # 返回结果并结束当前函数；没有值就返回 None
    rect = _window_rect(handle, kernel32)  # 给变量 rect 赋值；冒号后面是类型提示，不强制检查
    if rect is None:  # 条件判断：条件成立才执行下面缩进的代码
        return 0  # 返回结果并结束当前函数；没有值就返回 None
    return rect[3] - rect[1] + 1  # 返回结果并结束当前函数；没有值就返回 None


def console_view_size() -> tuple[int, int]:  # 定义函数 console_view_size：self 相当于 Java 的 this，必须写在第一个参数
    """返回控制台当前可见区的 (列, 行)。

    拿不到时返回 (0, 0)。
    """
    if os.name != "nt":  # 条件判断：条件成立才执行下面缩进的代码
        return 0, 0  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # 给变量 kernel32 赋值；冒号后面是类型提示，不强制检查
        handle = kernel32.GetStdHandle(-11)  # 给变量 handle 赋值；冒号后面是类型提示，不强制检查
        if not handle or handle == -1:  # 条件判断：条件成立才执行下面缩进的代码
            return 0, 0  # 返回结果并结束当前函数；没有值就返回 None
        rect = _window_rect(handle, kernel32)  # 给变量 rect 赋值；冒号后面是类型提示，不强制检查
        if rect is None:  # 条件判断：条件成立才执行下面缩进的代码
            return 0, 0  # 返回结果并结束当前函数；没有值就返回 None
        left, top, right, bottom = rect  # 执行一行 Python 代码
        return right - left + 1, bottom - top + 1  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return 0, 0  # 返回结果并结束当前函数；没有值就返回 None


def sync_console_buffer() -> tuple[int, int] | None:  # 定义函数 sync_console_buffer：self 相当于 Java 的 this，必须写在第一个参数
    """把控制台缓冲区尺寸同步到当前窗口可见区，返回同步后的 (列, 行)。

    为什么需要它：conhost 的屏幕缓冲区**不会**自动跟随窗口大小。
    用户把窗口拉大时缓冲区没变，Textual 的 driver 收不到
    WINDOW_BUFFER_SIZE_EVENT，于是界面停在旧尺寸上——底部就会错位：
    输入框和状态栏叠在一起、或者被挤到屏幕外面。

    这里主动把缓冲区改成可见区大小：缓冲区一变，事件随之发出，
    Textual 就能正常重排。缓冲区已经等于可见区时什么都不做，
    免得白白触发一次全屏重绘。

    失败（管道、重定向、非 Windows）返回 None。
    """
    if os.name != "nt":  # 条件判断：条件成立才执行下面缩进的代码
        return None  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # 给变量 kernel32 赋值；冒号后面是类型提示，不强制检查
        handle = kernel32.GetStdHandle(-11)  # 给变量 handle 赋值；冒号后面是类型提示，不强制检查
        if not handle or handle == -1:  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        rect = _window_rect(handle, kernel32)  # 给变量 rect 赋值；冒号后面是类型提示，不强制检查
        if rect is None:  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        left, top, right, bottom = rect  # 执行一行 Python 代码
        view_cols = right - left + 1  # 给变量 view_cols 赋值；冒号后面是类型提示，不强制检查
        view_rows = bottom - top + 1  # 给变量 view_rows 赋值；冒号后面是类型提示，不强制检查
        if view_cols <= 0 or view_rows <= 0:  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None

        # 已经是可见区大小就不用动了
        info = _CONSOLE_SCREEN_BUFFER_INFO()  # 给变量 info 赋值；冒号后面是类型提示，不强制检查
        if kernel32.GetConsoleScreenBufferInfo(handle, ctypes.byref(info)):  # 条件判断：条件成立才执行下面缩进的代码
            if (info.dwSize.X, info.dwSize.Y) == (view_cols, view_rows):  # 条件判断：条件成立才执行下面缩进的代码
                return view_cols, view_rows  # 返回结果并结束当前函数；没有值就返回 None

        # 缓冲区不能比窗口小，先把窗口复位到 (0,0) 再改缓冲区
        if left or top:  # 条件判断：条件成立才执行下面缩进的代码
            visible = _SMALL_RECT(0, 0, view_cols - 1, view_rows - 1)  # 给变量 visible 赋值；冒号后面是类型提示，不强制检查
            kernel32.SetConsoleWindowInfo(handle, True, ctypes.byref(visible))  # 执行一行 Python 代码
        if not kernel32.SetConsoleScreenBufferSize(handle, _COORD(view_cols, view_rows)):  # 条件判断：条件成立才执行下面缩进的代码
            return None  # 返回结果并结束当前函数；没有值就返回 None
        return view_cols, view_rows  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return None  # 返回结果并结束当前函数；没有值就返回 None


def read_console_screen() -> list[str]:  # 定义函数 read_console_screen：self 相当于 Java 的 this，必须写在第一个参数
    """把当前控制台屏幕的每一行读成字符串（去掉行尾空白）。

    用来验证"界面到底画成了什么样"：经典 conhost 会出现残影、
    重复行，这类问题光看代码看不出来，必须把屏幕内容读出来核对。

    读不到（管道、重定向、非 Windows）返回空列表。
    """
    if os.name != "nt":  # 条件判断：条件成立才执行下面缩进的代码
        return []  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # 给变量 kernel32 赋值；冒号后面是类型提示，不强制检查
        handle = kernel32.GetStdHandle(-11)  # 给变量 handle 赋值；冒号后面是类型提示，不强制检查
        if not handle or handle == -1:  # 条件判断：条件成立才执行下面缩进的代码
            return []  # 返回结果并结束当前函数；没有值就返回 None
        info = _CONSOLE_SCREEN_BUFFER_INFO()  # 给变量 info 赋值；冒号后面是类型提示，不强制检查
        if not kernel32.GetConsoleScreenBufferInfo(handle, ctypes.byref(info)):  # 条件判断：条件成立才执行下面缩进的代码
            return []  # 返回结果并结束当前函数；没有值就返回 None
        width = info.dwSize.X  # 给变量 width 赋值；冒号后面是类型提示，不强制检查
        height = info.dwSize.Y  # 给变量 height 赋值；冒号后面是类型提示，不强制检查
        if width <= 0 or height <= 0:  # 条件判断：条件成立才执行下面缩进的代码
            return []  # 返回结果并结束当前函数；没有值就返回 None
        buffer = ctypes.create_unicode_buffer(width)  # 给变量 buffer 赋值；冒号后面是类型提示，不强制检查
        read = ctypes.c_ulong()  # 给变量 read 赋值；冒号后面是类型提示，不强制检查
        lines: list[str] = []  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        for y in range(height):  # 循环遍历：依次取出序列里的每个元素
            coord = _COORD(0, y)  # 给变量 coord 赋值；冒号后面是类型提示，不强制检查
            ok = kernel32.ReadConsoleOutputCharacterW(  # 给变量 ok 赋值；冒号后面是类型提示，不强制检查
                handle, buffer, ctypes.c_ushort(width), coord, ctypes.byref(read)  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            if not ok:  # 条件判断：条件成立才执行下面缩进的代码
                lines.append("")  # 往列表末尾追加一个元素
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            lines.append(buffer.value[: read.value].rstrip())  # 往列表末尾追加一个元素
        return lines  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return []  # 返回结果并结束当前函数；没有值就返回 None


def bind_console_handles() -> bool:  # 定义函数 bind_console_handles：self 相当于 Java 的 this，必须写在第一个参数
    """把三个标准句柄绑到真正的控制台设备（CONIN$ / CONOUT$）。

    进程被管道、NUL 之类接管时，Textual 的 driver 拿不到控制台，
    只能退回默认的 80x25 布局，界面就会和实际窗口对不上。
    这里把句柄重新指回控制台设备。

    已经有真控制台时什么都不做，返回 True。
    """
    if os.name != "nt":  # 条件判断：条件成立才执行下面缩进的代码
        return False  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # 给变量 kernel32 赋值；冒号后面是类型提示，不强制检查
        GENERIC_READ = 0x80000000  # 给变量 GENERIC_READ 赋值；冒号后面是类型提示，不强制检查
        GENERIC_WRITE = 0x40000000  # 给变量 GENERIC_WRITE 赋值；冒号后面是类型提示，不强制检查
        OPEN_EXISTING = 3  # 给变量 OPEN_EXISTING 赋值；冒号后面是类型提示，不强制检查
        bound = False  # 给变量 bound 赋值；冒号后面是类型提示，不强制检查
        for std_handle, device in (  # 循环遍历：依次取出序列里的每个元素
            (-10, "CONIN$"),  # 执行一行 Python 代码
            (-11, "CONOUT$"),  # 执行一行 Python 代码
            (-12, "CONOUT$"),  # 执行一行 Python 代码
        ):  # 执行一行 Python 代码
            handle = kernel32.CreateFileW(  # 给变量 handle 赋值；冒号后面是类型提示，不强制检查
                device, GENERIC_WRITE | GENERIC_READ, 3, None, OPEN_EXISTING, 0, None  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            if handle and handle != -1:  # 条件判断：条件成立才执行下面缩进的代码
                kernel32.SetStdHandle(std_handle, handle)  # 执行一行 Python 代码
                bound = True  # 给变量 bound 赋值；冒号后面是类型提示，不强制检查
        return bound  # 返回结果并结束当前函数；没有值就返回 None
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        return False  # 返回结果并结束当前函数；没有值就返回 None


def prepare_console(target: int | None = None) -> None:  # 定义函数 prepare_console：self 相当于 Java 的 this，必须写在第一个参数
    """按正确顺序准备经典 cmd 控制台：最大化 → 调字号 → 关快速编辑 → 同步缓冲区。

    target 是目标字号（像素高）。None 时用 DEFAULT_TARGET。

    字号是「设定值」而不是「只减不增的上限」：早期版本只在当前字号大于目标时
    才下调，于是控制台一旦被调小就再也调不回来——用户后来想调大字号，改配置
    完全没反应。现在每次都把字号设成目标值，往大往小都能生效。

    缓冲区尺寸必须用窗口矩形的 right+1 / bottom+1 覆盖完整可视区，但 Textual
    的布局尺寸要取真实可见行列数。窗口滚动过时 left/top 可能不为 0，只按行列数
    收缩会截掉底部。

    另外必须给控制台预留最后一行：conhost 在写入屏幕缓冲区最后一行时会把整个
    缓冲区上滚一行，表现为界面不断上移、输入文字掉到输入框外面、底部堆出
    重复状态栏。所以 COLUMNS/LINES 用“可见行数 - 1”，最后一行留给控制台，
    并把控制台背景色改成应用背景色，让这条预留行看不出断层。
    """
    if os.name != "nt":  # 条件判断：条件成立才执行下面缩进的代码
        return  # 返回结果并结束当前函数；没有值就返回 None
    if os.environ.get("WT_SESSION"):  # 条件判断：条件成立才执行下面缩进的代码
        return  # 返回结果并结束当前函数；没有值就返回 None
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # 给变量 kernel32 赋值；冒号后面是类型提示，不强制检查
        user32 = ctypes.WinDLL("user32", use_last_error=True)  # 给变量 user32 赋值；冒号后面是类型提示，不强制检查
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        if not handle or handle == -1:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None

        # 关闭 conhost 快速编辑：否则点击/拖选会在 Logo、输入框右侧留下灰色块。
        _disable_quick_edit()  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用

        # 1) 最大化窗口
        hwnd = kernel32.GetConsoleWindow()  # 给变量 hwnd 赋值；冒号后面是类型提示，不强制检查
        if hwnd:  # 条件判断：条件成立才执行下面缩进的代码
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE

        # 2) 设置字号（可大可小），失败不影响后续
        target = resolve_font_size(target) or DEFAULT_TARGET  # 给变量 target 赋值；冒号后面是类型提示，不强制检查

        class _FONT_INFO(ctypes.Structure):  # 定义类 _FONT_INFO，继承 ctypes.Structure
            _fields_ = [  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
                ("cbSize", ctypes.c_ulong),  # 执行一行 Python 代码
                ("nFont", ctypes.c_ulong),  # 执行一行 Python 代码
                ("dwFontSize", _COORD),  # 执行一行 Python 代码
                ("FontFamily", ctypes.c_uint),  # 执行一行 Python 代码
                ("FontWeight", ctypes.c_uint),  # 执行一行 Python 代码
                ("FaceName", ctypes.c_wchar * 32),  # 执行一行 Python 代码
            ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

        font = _FONT_INFO()  # 给变量 font 赋值；冒号后面是类型提示，不强制检查
        font.cbSize = ctypes.sizeof(_FONT_INFO)  # 执行一行 Python 代码
        if kernel32.GetCurrentConsoleFontEx(handle, False, ctypes.byref(font)):  # 条件判断：条件成立才执行下面缩进的代码
            if font.dwFontSize.Y != target:  # 条件判断：条件成立才执行下面缩进的代码
                font.dwFontSize.Y = target  # 执行一行 Python 代码
                kernel32.SetCurrentConsoleFontEx(handle, False, ctypes.byref(font))  # 执行一行 Python 代码

        # 改字号后，ShowWindow(SW_MAXIMIZE) 对已经最大化的窗口常常不再生效。
        # 先还原再最大化，强制 conhost 按新字号重新计算满屏行列数。
        if hwnd:  # 条件判断：条件成立才执行下面缩进的代码
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            time.sleep(0.1)  # 执行一行 Python 代码
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE

        # 3) 等待最大化 + 改字号真正稳定后，同步缓冲区并复位可视区。
        #    字号变化可能比窗口最大化晚很多，所以这里循环复查一次。
        for _ in range(2):  # 循环遍历：依次取出序列里的每个元素
            rect = _wait_window_stable(handle, kernel32)  # 给变量 rect 赋值；冒号后面是类型提示，不强制检查
            if rect is None:  # 条件判断：条件成立才执行下面缩进的代码
                return  # 返回结果并结束当前函数；没有值就返回 None
            left, top, right, bottom = rect  # 执行一行 Python 代码
            view_cols = right - left + 1  # 给变量 view_cols 赋值；冒号后面是类型提示，不强制检查
            view_rows = bottom - top + 1  # 给变量 view_rows 赋值；冒号后面是类型提示，不强制检查
            # 只有窗口曾滚动过才复位左上角；复位时保持当前宽高，
            # 绝不能把已经最大化的窗口收缩成旧尺寸。
            if left or top:  # 条件判断：条件成立才执行下面缩进的代码
                visible = _SMALL_RECT(0, 0, view_cols - 1, view_rows - 1)  # 给变量 visible 赋值；冒号后面是类型提示，不强制检查
                kernel32.SetConsoleWindowInfo(handle, True, ctypes.byref(visible))  # 执行一行 Python 代码
            kernel32.SetConsoleScreenBufferSize(  # 执行一行 Python 代码
                handle, _COORD(view_cols, view_rows)  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            # 关键：不要设置 COLUMNS / LINES 环境变量。
            # Textual 的 WindowsDriver 会以 WINDOW_BUFFER_SIZE_EVENT 报上来的
            # 缓冲区尺寸为准；这里若把 LINES 设成 rows-1，driver 初始拿到
            # rows-1，但 conhost 随后又发来 rows 的 resize，两者不一致会让
            # app._size 与 screen/driver 各用一套尺寸，差量渲染错位、底部
            # 堆积重影行。让 driver 与缓冲区用同一个尺寸即可。
            os.environ.pop("COLUMNS", None)  # 执行一行 Python 代码
            os.environ.pop("LINES", None)  # 执行一行 Python 代码
            _set_console_background(handle, kernel32, (0x1E, 0x1D, 0x1B))  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用

            time.sleep(0.2)  # 执行一行 Python 代码
            current = _window_rect(handle, kernel32)  # 给变量 current 赋值；冒号后面是类型提示，不强制检查
            if current is not None and (current[2], current[3]) == (right, bottom):  # 条件判断：条件成立才执行下面缩进的代码
                break  # 跳出当前循环，不再继续
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 任何失败都不能影响程序启动
