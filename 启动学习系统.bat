@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Agent Eval Studio - 30-Day Learning System
cd /d "%~dp0"

set "HOST=127.0.0.1"
set "PORT=8765"
set "URL=http://%HOST%:%PORT%"

echo ==================================================
echo   Agent 评测与 Langfuse 30 天实战学习系统
echo ==================================================

rem 1. Fast millisecond health probe using Windows built-in curl.exe
set "HEALTH_OUT="
for /f "delims=" %%i in ('curl.exe -fsS --max-time 1 "%URL%/api/health" 2^>nul') do set "HEALTH_OUT=%%i"
if defined HEALTH_OUT (
    echo %HEALTH_OUT% | findstr /C:"agent-eval-studio" >nul 2>&1
    if not errorlevel 1 (
        echo [提示] 检测到学习系统已在运行，正在为你直接打开浏览器...
        start "" "%URL%"
        timeout /t 2 >nul
        exit /b 0
    ) else (
        echo [错误] 端口 %PORT% 已被其他 Web 服务占用（非本学习系统），无法启动！
        echo 请先关闭占用 %HOST%:%PORT% 的程序，或手动指定 --port 启动。
        pause
        exit /b 2
    )
)

rem 2. Check if port 8765 is occupied by a non-HTTP process
netstat -ano -p tcp | findstr /R /C:":%PORT% .*LISTENING" >nul 2>&1
if not errorlevel 1 (
    echo [错误] 端口 %PORT% 已被其他程序占用且未响应本系统健康检查！
    echo 可运行 netstat -ano ^| findstr :%PORT% 排查占用进程后重试。
    pause
    exit /b 2
)

rem 3. Detect real Python (skip Microsoft Store empty stub)
set "PY_CMD="
python -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=python"
) else (
    py -3 -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
    if not errorlevel 1 (
        set "PY_CMD=py -3"
    )
)

if not defined PY_CMD (
    echo [错误] 未检测到可用的 Python 3.10+ 运行环境（或命中了 Microsoft Store 空壳）。
    echo 请确认已安装 Python 3.10+ 并加入 PATH，或在终端运行 py -3 检查。
    pause
    exit /b 1
)

echo [启动] 使用 %PY_CMD% 拉起本地学习系统服务 (%URL%) ...
echo [提示] 关闭本窗口会停止本地服务；下次学习双击本文件即可重新打开。
echo.
%PY_CMD% "learning_system\server.py" --host %HOST% --port %PORT% --open-browser
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [异常退出] server.py 返回退出码 %EXIT_CODE%，请查看上方错误日志排查。
    pause
    exit /b %EXIT_CODE%
)
