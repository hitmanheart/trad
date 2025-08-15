@echo off
setlocal enabledelayedexpansion

rem ============================================================
rem One-click dev bootstrap for multi-machine usage (方案B)
rem - Prefers ..\TRAD.VENV, falls back to .venv
rem - Ensures env via setup_env.bat if missing
rem - Copies .env from .env.example if needed
rem - Creates logs/models directories
rem - Optionally starts MongoDB/Redis via Docker Compose (when --with-services)
rem - Prints venv Python info via test_env.bat
rem - Starts the application via start_app.bat
rem Usage:
rem   one_click_dev.bat [--no-services] [--help|-h]
rem ============================================================

rem 1) Self-locate to project root regardless of where it's launched
cd /d "%~dp0"

rem 2) Parse arguments (默认启动服务，除非指定 --no-services)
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

rem 3) Detect env (prefer TRAD.VENV, fallback .venv)
call detect_python_env.bat
if errorlevel 1 (
  echo [INFO] No env found. Running setup_env.bat to create and install dependencies...
  call setup_env.bat || exit /b 1
  call detect_python_env.bat || exit /b 1
)

echo [OK] Env detected: %PYTHON_EXE%

rem 4) Initialize essential files/directories
if not exist ".env" (
  if exist ".env.example" (
    copy /Y ".env.example" ".env" >nul
    if errorlevel 1 (
      echo [WARN] Failed to copy .env.example to .env. Please copy manually.
    ) else (
      echo [INFO] Created .env from .env.example
    )
  ) else (
    echo [WARN] .env not found and .env.example missing. Proceeding without it.
  )
)

if not exist "logs" (
  mkdir "logs" >nul 2>&1
  if errorlevel 1 (
    echo [WARN] Failed to create logs directory.
  ) else (
    echo [INFO] Ensured logs directory exists.
  )
)

if not exist "models" (
  mkdir "models" >nul 2>&1
  if errorlevel 1 (
    echo [WARN] Failed to create models directory.
  ) else (
    echo [INFO] Ensured models directory exists.
  )
)

rem 5) Start services (默认开启，如需跳过请使用 --no-services)
if "%START_SERVICES%"=="1" (
  echo [INFO] Starting services (MongoDB & Redis) via Docker Compose...
  call start_services.bat
  if errorlevel 1 (
    echo [WARN] start_services encountered issues. You can run it again later.
  ) else (
    echo [OK] Services start command executed.
  )
) else (
  echo [INFO] Skipping services startup (--no-services specified).
)

rem 6) Quick environment self-check
if exist "test_env.bat" (
  call test_env.bat
  if errorlevel 1 (
    echo [WARN] test_env reported an issue. Verify that env is correctly set up.
  )
) else (
  echo [INFO] test_env.bat not found. Skipping env check.
)

rem 7) Start application (start_app.bat now uses detect_python_env internally)
if exist "start_app.bat" (
  echo [INFO] Launching application via start_app.bat ...
  call start_app.bat
  set "EXITCODE=%ERRORLEVEL%"
) else if exist "simple_start.bat" (
  echo [INFO] start_app.bat not found. Falling back to simple_start.bat ...
  call simple_start.bat
  set "EXITCODE=%ERRORLEVEL%"
) else (
  echo [ERROR] Neither start_app.bat nor simple_start.bat found. Cannot start the application.
  set "EXITCODE=2"
)

if "%EXITCODE%"=="0" (
  echo [OK] Application exited successfully.
) else (
  echo [ERROR] Application exited with code %EXITCODE%.
)

exit /b %EXITCODE%

:print_help
echo Usage: one_click_dev.bat [--no-services] [--help ^| -h]
echo.
echo Steps performed:
echo   1. Self-locate to project root
echo   2. Detect env preferring ..\TRAD.VENV, fallback .venv (runs setup_env.bat if missing)
echo   3. Initialize .env, logs, models
echo   4. Start MongoDB/Redis via start_services.bat by default (use ^--no-services to skip)
echo   5. Print env Python info via test_env.bat
echo   6. Start the application via start_app.bat (fallback to simple_start.bat)
echo.
echo Default behavior: services are STARTED unless ^--no-services is provided.
exit /b 0