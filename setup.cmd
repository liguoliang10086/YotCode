@echo off
REM ============================================================================
REM setup.cmd —— 一次性“安装/修复环境”脚本
REM
REM 它做什么：
REM   1. 在项目根目录创建 Python 虚拟环境 .venv（如果还没有）
REM   2. 升级 pip
REM   3. 用 pip install -e ".[dev]" 把当前项目“可编辑安装”进虚拟环境
REM
REM Python/批处理语法速览（看下面代码时会遇到）：
REM   @echo off      : 不把每一行命令本身打印到屏幕上，只显示 echo 的文字
REM   setlocal       : 开启“局部变量作用域”，脚本里设置的环境变量不会污染父窗口
REM   endlocal       : 结束局部作用域，恢复调用前的环境变量
REM   %VAR%          : 读取环境变量 VAR 的值
REM   set "VAR=值"   : 设置变量；用引号包起来可以避免值里有空格时出错
REM   if not defined : 如果变量不存在，就执行后面的命令
REM   if exist       : 如果文件/目录存在
REM   if errorlevel 1: 上一条命令返回码 >= 1（也就是失败了）
REM   exit /b 1      : 退出当前批处理，并把退出码 1 交给调用者
REM   %~dp0          : 当前 .cmd 文件所在目录（d=盘符, p=路径），末尾带反斜杠
REM   ( ... )        : 多行命令块，作为一个整体使用
REM ============================================================================

REM ----------------------------------------------------------------------------
REM 几个最容易懵的点，展开讲（小白必看）
REM ----------------------------------------------------------------------------
REM 【REM 和 echo 的区别】
REM   echo 是一个“命令”，作用是往屏幕写文字。
REM        echo 你好        -> 屏幕显示：你好
REM        echo.            -> 显示一个空行（常用于排版）
REM   REM 是“注释”（Remark），这行完全不执行，屏幕上也什么都不显示。
REM        REM 这是给人看的说明，机器忽略
REM   那 @echo off 是什么？
REM   cmd 默认每执行一行，都会先把这行命令本身打印出来，再执行。
REM   echo off   = 关掉这种“打印命令本身”的行为；
REM   @echo off  = 连 echo off 这一行自己也别打印。@ 就是“别显示我”的意思。
REM   所以它俩不冲突：@echo off 管“显示的开关”，REM 管“写给人看的注释”。

REM 【setlocal / endlocal】
REM   把 setlocal 想象成“开了一个临时沙盒”。
REM   从 setlocal 这一行开始，脚本里用 set 设置的变量只在这个沙盒里有效；
REM   到 endlocal 时沙盒销毁，变量自动恢复成脚本运行前的样子。
REM   为什么要这样？
REM     如果不加 setlocal，脚本里 set 的变量会留在你当前这个 cmd 窗口里，
REM     关掉脚本后还在，可能影响你后面执行的其他命令。
REM   类比 Java：
REM     setlocal 之后设置的变量像“方法里的局部变量”，方法结束就没了；
REM     没有 setlocal 时设置的变量像“静态全局变量”，整个窗口都能看到。
REM   注意：setlocal 和 endlocal 要成对出现；中间可以有 return（exit /b）。

REM 【if defined / if not defined】
REM   判断的是“这个环境变量有没有被定义过”，不是判断它的值是不是 true。
REM       if defined 变量名 命令       -> 变量存在就执行命令
REM       if not defined 变量名 命令   -> 变量不存在才执行命令
REM   重要坑点：
REM       set "FOO="        这行把 FOO 定义成一个空字符串，它仍然是“已定义”
REM       if defined FOO    依然成立
REM       if "%FOO%"==""    这才是判断“值为空”
REM   而 %FOO% 是“取变量的值”：变量不存在时，%FOO% 会展开成空字符串。
REM   所以脚本里这句：
REM       if not defined YOTCODE_PIP_INDEX set "YOTCODE_PIP_INDEX=默认值"
REM   翻译成人话就是：如果用户没自己设过这个变量，我才给它填默认值；
REM   用户设过了就尊重用户的值，不覆盖。

REM 【cd /d "%~dp0"】
REM   cd = change directory，切换当前目录。
REM   普通 cd 只能在同一个盘符里切换：当前在 C 盘，写 cd D:\xxx 不会真的过去。
REM   加 /d 表示“连盘符一起切”，所以 Win 下几乎总写 cd /d。
REM   %~dp0 是批处理里的特殊变量，展开为“当前 .cmd 文件自己所在的目录”：
REM       d = drive（盘符），p = path（路径），0 = 脚本自己
REM     假设本文件是 C:\work\YotCode\setup.cmd
REM     那么 %~dp0 就是 C:\work\YotCode\
REM   加引号是因为路径可能带空格（如 C:\Program Files\...），引号把它包成一个整体。
REM   合起来：不管你从哪个文件夹双击/调用本脚本，都先把当前目录切到项目根目录。
REM   这样后面的 .venv\Scripts\python.exe 这种相对路径才能找得到。

setlocal

REM 先切到脚本自己所在的目录。
REM 这样无论你从哪个文件夹双击/调用 setup.cmd，安装动作都发生在项目根目录。
cd /d "%~dp0"

REM ----------------------------------------------------------------------------
REM 设置 pip 镜像源
REM ----------------------------------------------------------------------------
REM 官方 PyPI 在部分网络下会 TLS 断连，报 "SSL: UNEXPECTED EOF WHILE READING"，
REM 导致构建隔离环境时安装 setuptools 失败。所以默认用清华镜像。
REM 想改回官方源，可在运行 setup.cmd 前先执行：
REM     set YOTCODE_PIP_INDEX=https://pypi.org/simple

if not defined YOTCODE_PIP_INDEX set "YOTCODE_PIP_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"
if not defined YOTCODE_PIP_TRUSTED_HOST set "YOTCODE_PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn"

REM PIP_INDEX_URL / PIP_TRUSTED_HOST 是 pip 自己认识的环境变量名，
REM 上面把我们选的镜像地址传给它们；后面调用 pip 时就会自动使用。
set "PIP_INDEX_URL=%YOTCODE_PIP_INDEX%"
set "PIP_TRUSTED_HOST=%YOTCODE_PIP_TRUSTED_HOST%"
set "PIP_RETRIES=10"
set "PIP_DEFAULT_TIMEOUT=60"
echo [yot] Using PyPI index: %PIP_INDEX_URL%

REM ----------------------------------------------------------------------------
REM 1. 创建虚拟环境（只在不存在时创建）
REM ----------------------------------------------------------------------------
REM ".venv\Scripts\python.exe" 是虚拟环境里的 Python 解释器。
REM 如果它不存在，说明还没有装过环境，调用系统里的 python 创建。
if not exist ".venv\Scripts\python.exe" (
    echo [yot] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [yot] Failed to create .venv. Is Python 3.10+ on PATH?
        exit /b 1
    )
)

REM ----------------------------------------------------------------------------
REM 2. 升级 pip，然后安装项目
REM ----------------------------------------------------------------------------
echo [yot] Installing package in editable mode...

REM 用虚拟环境自己的 pip 升级自己，避免用到系统里旧版本的 pip。
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo [yot] Failed to upgrade pip.
    exit /b 1
)

REM -e 是 editable（可编辑安装）：
REM   * 像普通安装一样生成 yot.exe 启动器；
REM   * 但代码仍然直接引用当前文件夹，改完 .py 文件立刻生效，不用重装。
REM ".[dev]" 表示安装当前目录这个项目，并额外安装 pyproject.toml 里
REM optional-dependencies.dev 列出的开发依赖（例如 pytest）。
".venv\Scripts\python.exe" -m pip install -e ".[dev]"
if errorlevel 1 (
    echo [yot] Installation failed.
    exit /b 1
)

REM ----------------------------------------------------------------------------
REM 完成提示
REM ----------------------------------------------------------------------------
echo.
echo [yot] Done. Run the agent with:
echo     run.cmd
echo or:
echo     .venv\Scripts\yot.exe --help
echo.
echo Configure an API key first, e.g.:
echo     set ANTHROPIC_API_KEY=sk-ant-...
echo     copy .env.example .env      (then edit .env in your editor)
echo.

REM 结束局部环境变量作用域，把上面 set 的变量还原掉。
endlocal
