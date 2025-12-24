@echo off
REM 开发环境快速语法检查脚本 (Windows版本)
REM 替代 "docker compose exec app sh -lc 'python -m compileall .'" 调用

echo 🚀 开发环境语法检查...

REM 检查Docker是否运行
docker info >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ Docker未运行，请先启动Docker
    exit /b 1
)

REM 执行智能语法检查
docker compose exec app sh -lc "python tools/checks/smart_syntax_check.py --fast"

if %errorlevel% equ 0 (
    echo ✅ 语法检查完成
) else (
    echo ❌ 语法检查失败
    exit /b 1
)
