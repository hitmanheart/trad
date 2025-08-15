@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

call detect_python_env.bat
if errorlevel 1 (
  pause
  exit /b 1
)

REM Optional: Start services if using Docker (uncomment next line if desired)
REM call start_services.bat

REM Strict guard: check services before launching dashboard
%PYTHON_EXE% check_services.py
if errorlevel 2 (
  echo [ERROR] MongoDB/Redis 均不可用，请先启动服务：
  echo        - Windows: start_services.bat
  echo        - Docker:  docker compose up -d mongo redis
  pause
  exit /b 2
) else if errorlevel 1 (
  echo [WARN] 有服务不可用，Dashboard 需要完整服务，尝试继续但可能失败。
)

echo [INFO] 使用新的统一入口 app.py 启动Web界面...
%PYTHON_EXE% app.py --web
pause
endlocal