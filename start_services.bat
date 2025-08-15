@echo off
setlocal

rem Start MongoDB and Redis services using Docker Compose
cd /d "%~dp0"

echo ============================================================
echo Starting MongoDB and Redis services using Docker...
echo ============================================================

rem Check if Docker is available
where docker >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Docker not found. Please install Docker Desktop.
    pause
    exit /b 1
)

rem Try docker compose first (newer syntax)
docker compose version >nul 2>nul
if not errorlevel 1 (
    echo Using: docker compose
    docker compose up -d mongo redis
    goto :check_result
)

rem Fallback to docker-compose
where docker-compose >nul 2>nul
if not errorlevel 1 (
    echo Using: docker-compose
    docker-compose up -d mongo redis
    goto :check_result
)

echo [ERROR] Neither 'docker compose' nor 'docker-compose' available.
pause
exit /b 1

:check_result
if errorlevel 1 (
    echo [ERROR] Failed to start services.
    pause
    exit /b 1
)

echo.
echo Services started successfully!
echo - MongoDB: localhost:27017
echo - Redis: localhost:6379
echo.
echo To stop: docker compose down
echo To view logs: docker compose logs -f mongo redis
echo.
pause

endlocal
exit /b 0