@echo off
chcp 65001 >nul
setlocal EnableExtensions
title 陈皮柑果园智慧管理系统
cd /d "%~dp0"

echo ============================================================
echo   陈皮柑果园智慧管理系统 - 零选项启动
echo   Python 3.10-3.12 / 复用已有环境 / 自动修正 .env / 自动选端口
echo ============================================================
echo.
if not exist "logs" mkdir "logs"
if not exist "scripts\bootstrap.py" (
  echo [错误] 找不到 scripts\bootstrap.py，请确认解压目录完整。
  pause
  exit /b 1
)

set "PYCMD="
call "%~dp0scripts\find_python.bat"
if defined PYCMD goto :launch

echo [提示] 没有找到 Python 3.10-3.12，尝试自动安装（无需选择，请稍候）...
if exist "runtime\python-3.10.11-amd64.exe" (
  echo 正在静默安装 runtime\python-3.10.11-amd64.exe ...
  "runtime\python-3.10.11-amd64.exe" /quiet InstallAllUsers=0 PrependPath=0 Include_launcher=1 InstallLauncherAllUsers=0 Include_pip=1 Include_test=0
  call :wait_installed
  if defined PYCMD goto :launch
)

where winget >nul 2>&1
if not errorlevel 1 (
  echo 未找到 runtime 安装包，尝试用 winget 安装 Python 3.10 ...
  winget install -e --id Python.Python.3.10 --silent --accept-package-agreements --accept-source-agreements
  call :wait_installed
  call "%~dp0scripts\find_python.bat"
  if defined PYCMD goto :launch
)

echo.
echo [错误] 仍未找到可用的 Python 3.10-3.12。
echo 请安装 Python 3.10：https://www.python.org/downloads/release/python-31011/
echo 安装时请勾选 Add python.exe to PATH，然后重新双击本文件。
echo 注意：不接受 Python 3.13/3.14（numpy/opencv/torch 可能没有轮子）。
start "" "https://www.python.org/downloads/release/python-31011/"
pause
exit /b 1

:launch
echo 使用 Python：[%PYCMD%]
echo 启动策略：优先复用项目 .venv；其次复用已装好依赖的全局 Python；
echo           只有两者都不可用时才自动 pip install（首次约 10-30 分钟）。
echo 同时会检查并修正 .env、选择空闲端口、启动后打开浏览器。
echo 详细日志：logs\setup.log 与 logs\run.log
echo.
echo [提示] 首次安装会显示 pip 下载进度；如果长时间没有新行，可看 logs\setup.log
echo        网络卡住会自动超时并换源，不会静默等待一小时。
echo.
set "PIP_NO_INPUT=1"
set "PYTHONUNBUFFERED=1"
%PYCMD% "scripts\bootstrap.py" run
set "RC=%ERRORLEVEL%"
echo.
echo 服务退出码：%RC%
echo 运行日志：%CD%\logs\run.log
echo 安装日志：%CD%\logs\setup.log
pause
exit /b %RC%

:wait_installed
set "PYCMD="
set /a WAIT_COUNT=0
:wait_loop
if exist "%LocalAppData%\Programs\Python\Python310\python.exe" (
  set PYCMD="%LocalAppData%\Programs\Python\Python310\python.exe"
  exit /b 0
)
set /a WAIT_COUNT+=1
if %WAIT_COUNT% GEQ 20 exit /b 0
timeout /t 2 /nobreak >nul 2>&1
goto :wait_loop
