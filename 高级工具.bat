@echo off
chcp 65001 >nul
setlocal EnableExtensions
title 高级工具
cd /d "%~dp0"

:menu
cls
echo ============================================================
echo   陈皮柑果园智慧管理系统 - 高级工具
echo   日常启动请双击 启动系统.bat；这里只放维护工具。
echo ============================================================
echo.
echo   [1] 诊断环境（Python / 依赖 / 数据库 / 模型 / 端口）
echo   [2] 重置管理员密码（仅备用）
echo   [3] 安装 GPU 加速（可选，NVIDIA）
echo   [4] 生成演示数据（会清空业务数据，必须输入 YES）
echo   [5] 允许手机访问（防火墙放行 5000，需管理员确认）
echo   [0] 退出
echo.
set "CHOICE="
set /p CHOICE=请输入编号后回车：
if "%CHOICE%"=="1" goto diagnose
if "%CHOICE%"=="2" goto resetpw
if "%CHOICE%"=="3" goto gpu
if "%CHOICE%"=="4" goto seed
if "%CHOICE%"=="5" goto firewall
if "%CHOICE%"=="0" exit /b 0
echo 无效编号，请重新输入。
pause
goto menu

:diagnose
call "%~dp0scripts\find_python.bat"
if not defined PYCMD goto nopython
%PYCMD% "scripts\bootstrap.py" diagnose
pause
goto menu

:resetpw
call "%~dp0scripts\find_python.bat"
if not defined PYCMD goto nopython
echo 将只修改当前项目数据库中的指定用户密码，不影响其他账号与业务数据。
%PYCMD% "scripts\reset_admin.py"
pause
goto menu

:gpu
call "%~dp0scripts\find_python.bat"
if not defined PYCMD goto nopython
%PYCMD% "scripts\bootstrap.py" gpu
pause
goto menu

:seed
echo 警告：会清空当前业务数据并重建演示数据；用户表不会被清空。
echo 演示数据仅用于答辩演示，不是真实生产数据。
set "CONFIRM="
set /p CONFIRM=确认请输入 YES 后回车（其他输入取消）：
if /i not "%CONFIRM%"=="YES" (
  echo 已取消，未修改任何数据。
  pause
  goto menu
)
call "%~dp0scripts\find_python.bat"
if not defined PYCMD goto nopython
%PYCMD% "scripts\seed_industry.py"
pause
goto menu

:firewall
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\allow_lan_firewall.ps1"
pause
goto menu

:nopython
echo [错误] 未找到 Python 3.10-3.12，请先双击「启动系统.bat」自动安装。
pause
goto menu
