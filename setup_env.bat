@echo off
setlocal ENABLEDELAYEDEXPANSION

rem ----------------------------------------------------------------------------
rem One-click environment initialization for this project (Windows)
rem Usage:
rem   1) Double-click or run in terminal:  setup_env.bat
rem   2) Optionally run with tests:        setup_env.bat --test
rem ----------------------------------------------------------------------------

rem Ensure running from project root
cd /d "%~dp0"
set PROJECT_DIR=%cd%

echo ============================================================
echo Project root: %PROJECT_DIR%
echo Initializing Python virtual environment and dependencies...
echo ============================================================

rem Check Python exists
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Please install Python 3.11.x from https://www.python.org/downloads/
  exit /b 1
)

for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set PY_VER=%%v
for /f "tokens=1-3 delims=." %%a in ("%PY_VER%") do (
  set PY_MAJOR=%%a
  set PY_MINOR=%%b
  set PY_PATCH=%%c
)

echo Detected Python version: %PY_MAJOR%.%PY_MINOR%.%PY_PATCH%
if not "%PY_MAJOR%"=="3" (
  echo [WARN] Recommended Python 3.11.x. Current: %PY_VER%
) else (
  if not "%PY_MINOR%"=="11" (
    echo [WARN] Recommended Python 3.11.x. Current: %PY_VER%
  )
)

rem Use universal env detection (TRAD.VENV preferred, fallback to .venv)
call detect_python_env.bat
if errorlevel 1 (
  echo [INFO] 未检测到现有虚拟环境，将创建本地 .venv ...
  python -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    exit /b 1
  )
  rem Re-detect after creating .venv
  call detect_python_env.bat
  if errorlevel 1 (
    echo [ERROR] Failed to detect newly created virtual environment.
    exit /b 1
  )
) else (
  echo [INFO] 已检测到环境解释器：%PYTHON_EXE%
)

rem Upgrade pip
%PYTHON_EXE% -m pip install --upgrade pip
if errorlevel 1 (
  echo [ERROR] Failed to upgrade pip.
  exit /b 1
)

echo Installing dependencies from requirements.txt ...
if exist requirements.txt (
  %PYTHON_EXE% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] pip install -r requirements.txt failed.
    exit /b 1
  )
) else (
  echo [WARN] requirements.txt not found. Skipping -r installation.
)

echo Ensuring key optional dependencies are available (pymongo, redis) ...
%PYTHON_EXE% -m pip install pymongo redis
if errorlevel 1 (
  echo [WARN] Failed to ensure pymongo/redis via pip. You can retry later: pip install pymongo redis
)

rem Prepare .env from example if missing
if not exist .env (
  if exist .env.example (
    echo Creating .env from .env.example ...
    copy /Y .env.example .env >nul
    echo [INFO] Please edit .env to set tokens, database URIs, and other secrets.
  ) else (
    echo [WARN] .env and .env.example not found. You may need to create .env manually.
  )
) else (
  echo .env already exists.
)

rem Optional smoke tests
if /i "%1"=="--test" (
  echo Running smoke tests ...
  if exist test_pymongo_fix.py (
    %PYTHON_EXE% test_pymongo_fix.py
  ) else (
    echo [INFO] test_pymongo_fix.py not found, skipping.
  )
  if exist tests\test_clean_transform.py (
    %PYTHON_EXE% -m pytest -q tests\test_clean_transform.py
  ) else (
    echo [INFO] tests\test_clean_transform.py not found, skipping.
  )
)

echo.
echo ============================================================
echo Environment initialization completed.
echo Next steps:
echo  - Edit .env as needed ^(tokens, MongoDB/Redis URIs, etc.^)
if exist docker-compose.yml (
  echo  - To start services with Docker:   docker-compose up -d
)
echo  - To run quick tests:                setup_env.bat --test
if exist start_app.bat echo  - To start app:                     start_app.bat
if exist run_tests.py echo  - To run project tests:              %PYTHON_EXE% run_tests.py

echo Done.
endlocal
exit /b 0