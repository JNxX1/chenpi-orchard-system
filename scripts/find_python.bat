@echo off
rem 查找 Python 3.10-3.12（优先 3.10），成功时在调用方设置 PYCMD；不弹任何选择。
set "PYCMD="

py -3.10 -c "import sys;raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,12) else 1)" >nul 2>&1
if not errorlevel 1 if not defined PYCMD set "PYCMD=py -3.10"
if defined PYCMD exit /b 0

py -3.11 -c "import sys;raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,12) else 1)" >nul 2>&1
if not errorlevel 1 if not defined PYCMD set "PYCMD=py -3.11"
if defined PYCMD exit /b 0

py -3.12 -c "import sys;raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,12) else 1)" >nul 2>&1
if not errorlevel 1 if not defined PYCMD set "PYCMD=py -3.12"
if defined PYCMD exit /b 0

python -c "import sys;raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,12) else 1)" >nul 2>&1
if not errorlevel 1 if not defined PYCMD set "PYCMD=python"
if defined PYCMD exit /b 0

if exist "%LocalAppData%\Programs\Python\Python310\python.exe" set PYCMD="%LocalAppData%\Programs\Python\Python310\python.exe"
if defined PYCMD exit /b 0
exit /b 1
