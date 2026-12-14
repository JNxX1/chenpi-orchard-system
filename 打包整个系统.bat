@echo off
chcp 65001 >nul
setlocal EnableExtensions
title 打包整个系统（完整版）
cd /d "%~dp0"

echo ============================================================
echo   陈皮柑果园系统 - 完整打包（零提问）
echo   包含：代码 + 数据库 + storage + models + .env
echo   不重置账号、不删除业务数据、不修改源项目
echo ============================================================
echo.
if not exist "scripts\portable.py" (
  echo [错误] 找不到 scripts\portable.py。
  pause
  exit /b 1
)
set "PYCMD="
call "%~dp0scripts\find_python.bat"
if not defined PYCMD (
  echo [错误] 未找到 Python 3.10-3.12，无法打包。
  echo 请先双击「启动系统.bat」自动安装 Python，或手动安装 Python 3.10。
  pause
  exit /b 1
)

echo 使用 Python：[%PYCMD%]
echo 正在用 sqlite3 backup 生成数据库一致快照（服务运行中也可以打包）...
echo 正在复制 storage、models、.env 与代码 ...
echo.
%PYCMD% "scripts\portable.py" package
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
  echo 打包完成，zip 在 dist 目录。
  echo 把 zip 发给另一台电脑，解压后双击「启动系统.bat」即可。
) else (
  echo [错误] 打包失败，退出码 %RC%。请查看上面的提示。
)
pause
exit /b %RC%
