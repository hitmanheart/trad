@echo off
REM 自动更新readme2.md中的项目目录结构

echo 正在更新readme2.md中的目录结构...
python "%~dp0update_readme2.py"

if %ERRORLEVEL% EQU 0 (
    echo 目录结构更新完成！
) else (
    echo 目录结构更新失败！
)

pause
