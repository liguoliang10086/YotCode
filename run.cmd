@echo off
REM ============================================================================
REM run.cmd —— 日常启动脚本
REM
REM 它做什么：
REM   1. 尽量用 Windows Terminal 打开（显示效果更好）
REM   2. 切 UTF-8 编码、清屏、切到项目根目录
REM   3. 找到虚拟环境里的 yot.exe / yotcode.exe，启动它
REM   4. 如果连虚拟环境都没有，就先自动调用 setup.cmd 安装，再启动
REM
REM 批处理语法速览（看下面代码时会遇到）：
REM   %*             : 用户在 run.cmd 后面写的全部参数，原样转发
REM   %~f0           : 当前 .cmd 文件的完整路径（f = full path, 0 = 脚本自己）
REM   %~dp0          : 当前 .cmd 文件所在目录
REM   if not defined : 变量未定义时执行
REM   where 名字     : 在 PATH 里找有没有这个可执行文件
REM   >nul 2>nul     : 把标准输出和错误输出都丢掉，不显示
REM   &&             : 前面命令成功才执行后面的
REM   start "" 程序  : 新开一个窗口启动程序；空引号是窗口标题占位
REM   exit /b        : 退出当前批处理（不带参数表示返回 0）
REM   call 另一个.cmd: 调用另一个批处理，执行完还能回到这里继续
REM   if exist       : 判断文件是否存在
REM   else if        : 否则如果（必须和前面的 if 写在同一行或括号后）
REM   set "VAR=值"   : 设置环境变量；引号只是保护值，不会成为值的一部分
REM ============================================================================

REM ----------------------------------------------------------------------------
REM 几个最容易懵的点，展开讲（小白必看）
REM ----------------------------------------------------------------------------
REM 【REM 和 echo 的区别】
REM   echo 是命令：往屏幕打印文字。
REM        echo 你好        -> 屏幕显示“你好”
REM        echo.            -> 打印一个空行，用来分隔输出
REM   REM 是注释：整行给机器忽略，屏幕什么都不显示，也不执行。
REM        REM 这行是给人看的说明
REM   @echo off 的作用：
REM     cmd 默认执行每行前会先把命令本身显示出来；echo off 关掉这个行为；
REM     前面的 @ 表示“连 echo off 这一行自己也别显示”。

REM 【setlocal / endlocal】
REM   setlocal = 开启一个临时环境沙盒；endlocal = 销毁沙盒、恢复原环境。
REM   从 setlocal 到 endlocal 之间用 set 设的变量，只在沙盒里有效。
REM   为什么需要：
REM     本脚本会设置 PYTHONPATH；如果不用 setlocal，这个变量会残留在你的
REM     cmd 窗口里，关闭脚本后依然影响你后面执行的命令。
REM   类比 Java：
REM     沙盒里的变量像方法局部变量，方法结束就消失；
REM     没有沙盒时 set 的变量像静态全局变量，整个窗口都看得到。

REM 【if defined / if not defined】
REM   判断“环境变量是否存在”，不判断值是 true 还是 false。
REM       if defined WT_SESSION        -> 变量存在（Windows Terminal 里会自动定义它）
REM       if not defined WT_SESSION    -> 变量不存在（说明可能是经典 cmd）
REM   坑点：
REM       set "FOO="      定义 FOO 为空字符串，它仍然是“已定义”
REM       if defined FOO  成立
REM       if "%FOO%"==""  才是判断值为空
REM   脚本里用 if not defined WT_SESSION 来判断要不要尝试切换到 Windows Terminal。

REM 【cd /d "%~dp0"】
REM   cd 切换当前目录；/d 表示“连盘符一起切”（默认 cd 只能在同盘符里切）。
REM   %~dp0 是当前 .cmd 文件所在目录：
REM       d = 盘符，p = 路径，0 = 脚本自己
REM     假设脚本在 D:\work\YotCode\run.cmd
REM     那么 %~dp0 就是 D:\work\YotCode\
REM   引号是防止路径里有空格（如 C:\Program Files\...）。
REM   作用：无论从哪个目录调用 run.cmd，都切到项目根目录，
REM   这样 .venv\Scripts\yot.exe 这种相对路径才找得到。

setlocal

REM ----------------------------------------------------------------------------
REM 1. 尽量改用 Windows Terminal
REM ----------------------------------------------------------------------------
REM WT_SESSION 是 Windows Terminal 自动设置的环境变量：
REM   已经定义了  -> 说明当前就在 Windows Terminal 里，不用再开新窗口；
REM   没有定义    -> 可能在经典 cmd.exe 里，尝试切过去。
if not defined WT_SESSION (
    REM where wt 找不到时返回非 0，&& 后面的括号就不会执行。
    where wt >nul 2>nul && (
        REM 新式启动命令拆解：
        REM   start ""              开新窗口，"" 是窗口标题占位
        REM   wt --maximize         用 Windows Terminal 打开并最大化
        REM   -d "%~dp0"            新窗口的工作目录设为脚本所在目录
        REM   cmd /c ""%~f0" %*"    在新窗口里执行：本脚本完整路径 + 原来的全部参数
        REM 启动新窗口后，当前这个 cmd 就没必要继续了，直接退出。
        start "" wt --maximize -d "%~dp0" cmd /c ""%~f0" %*"
        exit /b
    )

    REM 如果系统没装 Windows Terminal，给个提示，不影响继续使用经典 cmd。
    echo [yot] Tip: classic cmd.exe windows can show ghost text / stray cursors.
    echo [yot] Install Windows Terminal for the best experience:
    echo [yot]     winget install Microsoft.WindowsTerminal
)

REM ----------------------------------------------------------------------------
REM 2. 经典 cmd.exe 的显示修正
REM ----------------------------------------------------------------------------
REM 65001 是 UTF-8 代码页。不改的话，中文和 Unicode 符号可能显示成乱码。
REM >nul 2>&1 把 chcp 自己的输出藏起来，终端上只留我们想要的提示。
chcp 65001 >nul 2>&1

REM 清屏：让 Textual TUI 从终端顶部开始画。
REM 经典 cmd 的滚动缓冲区里如果残留旧内容，界面会整体下移几行，logo 被裁掉。
cls

REM 切到脚本所在目录（项目根目录）。
REM 这样不管从哪个文件夹调用 run.cmd，项目级配置和会话都基于同一个目录。
cd /d "%~dp0"

REM ----------------------------------------------------------------------------
REM 3. 选择启动方式（按优先级）
REM ----------------------------------------------------------------------------
REM 优先级解释：
REM   pip install -e 生成的启动器可能叫 yot.exe，也可能叫 yotcode.exe，
REM   所以两个都试一下；再退一步用 python -m yotcode；
REM   最后实在没有虚拟环境，就自动跑一次 setup.cmd 再启动。
if exist ".venv\Scripts\yot.exe" (
    REM %* 把 run.cmd 后面的参数原样传进去，例如 run.cmd --mock
    ".venv\Scripts\yot.exe" %*
) else if exist ".venv\Scripts\yotcode.exe" (
    ".venv\Scripts\yotcode.exe" %*
) else if exist ".venv\Scripts\python.exe" (
    REM 连 exe 启动器都没有，但虚拟环境在：直接告诉 Python 去哪找包。
    REM PYTHONPATH 类似 Java 的 classpath，Python 会去这个目录找 yotcode 包。
    set "PYTHONPATH=%~dp0"
    ".venv\Scripts\python.exe" -m yotcode %*
) else (
    REM 什么都没有：先自动安装环境。
    REM 必须用 call，否则批处理会跳到 setup.cmd 而不回来。
    echo [yot] No virtual environment found. Running setup.cmd first...
    call setup.cmd
    if errorlevel 1 exit /b 1
    ".venv\Scripts\yotcode.exe" %*
)

REM 恢复调用前的环境变量（setlocal 的配对命令）。
endlocal
