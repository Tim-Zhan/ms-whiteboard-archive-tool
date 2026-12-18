@echo off
chcp 65001 >nul
cd /d "%~dp0"
title MSWB 存档工具

if exist "MSWB存档工具.exe" (
    start "" "MSWB存档工具.exe"
    exit /b
)

where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" pyw "mswb_gui.py"
    exit /b
)
where py >nul 2>nul
if %errorlevel%==0 (
    start "" py "mswb_gui.py"
    exit /b
)
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "mswb_gui.py"
    exit /b
)
where python >nul 2>nul
if %errorlevel%==0 (
    start "" python "mswb_gui.py"
    exit /b
)

echo.
echo   未找到 MSWB存档工具.exe 或 Python 运行环境。
echo.
echo   常规使用：直接运行目录中的 MSWB存档工具.exe，无需安装 Python。
echo   源码运行：安装 Python 3.8 或更高版本，安装时勾选 "Add python.exe to PATH"。
echo   下载：https://www.python.org/downloads/windows/
echo.
pause
