@echo off
setlocal

echo 智能股票交易决策系统 - Docker服务启动脚本
echo ============================================================
echo 此脚本启动 MongoDB 和 Redis 数据服务
echo 注意: 应用本身在本机 .venv 环境中运行，不在 Docker 中
echo ============================================================

cd /d "%~dp0"

REM 检查是否已安装Docker
where docker >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到Docker。请先安装Docker Desktop。
    echo 参考: https://docs.docker.com/get-docker/
    pause
    exit /b 1
)

REM 检查是否存在.env文件
if not exist .env (
    echo [警告] 未找到.env文件。正在从模板创建...
    copy .env.example .env >nul
    echo 请编辑.env文件，填写必要的配置信息（特别是TUSHARE_TOKEN）
    notepad .env
    pause
)

REM 尝试使用新版docker compose命令
docker compose version >nul 2>nul
if not errorlevel 1 (
    echo 使用: docker compose
    echo 正在启动 MongoDB 和 Redis 服务...
    docker compose up -d mongo redis
    goto :check_result
)

REM 回退到旧版docker-compose
where docker-compose >nul 2>nul
if not errorlevel 1 (
    echo 使用: docker-compose
    echo 正在启动 MongoDB 和 Redis 服务...
    docker-compose up -d mongo redis
    goto :check_result
)

echo [错误] 未找到 'docker compose' 或 'docker-compose' 命令。
pause
exit /b 1

:check_result
if errorlevel 1 (
    echo [错误] 服务启动失败。
    pause
    exit /b 1
)

echo.
echo ============================================================
echo 数据服务已成功启动！
echo - MongoDB: localhost:27017
echo - Redis: localhost:6379
echo.
echo 现在可以运行应用:
echo   one_click_dev.bat        (推荐: 一键启动应用)
echo   start_app.bat           (直接启动应用)
echo.
echo 管理服务:
echo   停止服务: docker compose down
echo   查看MongoDB日志: docker compose logs -f mongo
echo   查看Redis日志: docker compose logs -f redis
echo ============================================================

pause
endlocal
exit /b 0