@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "DB=%~dp0instance\orchard.db"
if not exist "%DB%" (
  echo 数据库文件还不存在：%DB%
  echo 请先双击「启动系统.bat」完成首次启动。
  pause
  exit /b 1
)
if exist "%~dp0tools\DBBrowser\DB Browser for SQLite.exe" (
  start "" "%~dp0tools\DBBrowser\DB Browser for SQLite.exe" "%DB%"
  exit /b 0
)
echo 未找到便携版 DB Browser for SQLite（tools\DBBrowser）。
echo 数据库路径：%DB%
echo 可用任意 SQLite 工具（Navicat / DBeaver / sqlite3）打开该文件。
pause
