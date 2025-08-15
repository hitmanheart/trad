@echo off
setlocal
chcp 65001>nul
cd /d "%~dp0"

call detect_python_env.bat
if errorlevel 1 (
    echo [ERROR] 未找到虚拟环境，请先运行 setup_env.bat
    pause
    exit /b 1
)

:: 运行脚本
%PYTHON_EXE% run_tushare_explorer.py

pause
endlocal