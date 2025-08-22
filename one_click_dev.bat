@echo off
setlocal enabledelayedexpansion

rem ============================================================
rem One-click dev bootstrap for Docker-based workflow
rem - Starts services (MongoDB/Redis) via Docker Compose
rem - Starts the application via Docker Compose
rem Usage:
rem   one_click_dev.bat [--no-services] [--help|-h]
rem ============================================================

rem 1) Self-locate to project root
cd /d "%~dp0"

rem 2) Parse arguments
set "START_SERVICES=1"
if "%~1"=="" goto args_done
:parse_args
  for %%A in (%*) do (
    if /I "%%~A"=="--no-services" set "START_SERVICES=0"
    if /I "%%~A"=="--help" goto :print_help
    if /I "%%~A"=="-h" goto :print_help
  )
:args_done

echo [INFO] Working directory: %CD%

rem 3) Start services (default, use --no-services to skip)
if "%START_SERVICES%"=="1" (
  echo [INFO] Starting services (MongoDB & Redis) via Docker Compose...
  docker compose up -d mongo redis
  if errorlevel 1 (
    echo [WARN] Docker Compose encountered issues starting services.
  ) else (
    echo [OK] Services start command executed.
  )
) else (
  echo [INFO] Skipping services startup (--no-services specified).
)

rem 4) Start application
echo [INFO] Launching application via Docker Compose...
docker compose up -d app

if errorlevel 1 (
    echo [ERROR] Application failed to start.
    exit /b 1
)

echo [OK] Application is starting in the background.

exit /b 0

:print_help
echo Usage: one_click_dev.bat [--no-services] [--help ^| -h]
echo.
echo Steps performed:
echo   1. Self-locate to project root
echo   2. Start MongoDB/Redis via Docker Compose (use ^--no-services to skip)
echo   3. Start the application via Docker Compose
echo.
echo Default behavior: services are STARTED unless ^--no-services is provided.
exit /b 0