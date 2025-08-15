@echo off
setlocal enableextensions enabledelayedexpansion
chcp 65001 >nul

REM ===== Dev Tools =====

if "%1"=="format" goto format
if "%1"=="lint" goto lint
if "%1"=="type" goto type
if "%1"=="security" goto security
if "%1"=="test" goto test
if "%1"=="quality" goto quality
if "%1"=="analyze" goto analyze
if "%1"=="strict" goto strict
if "%1"=="all" goto all
if "%1"=="help" goto help
if "%1"=="" goto help

:help
echo Usage: dev_tools.bat [command]
echo.
echo Commands:
	echo   format    - Format code (ruff format + black)
	echo   lint      - Lint code (ruff check)
	echo   type      - Type check (mypy + pyright)
	echo   security  - Security scan (bandit + pip-audit)
	echo   test      - Run tests (pytest)
	echo   quality   - Personalized quality check (quality_check.py)
	echo   analyze   - Comprehensive data source test (stability + speed + field coverage)
	echo   strict    - Strict mode: lint+type+security+quality
	echo   all       - Run all checks
	echo   help      - Show this help

echo Example: dev_tools.bat format
goto end

:ensureenv
rem detect env and export PYTHON_EXE
call detect_python_env.bat
if errorlevel 1 (
    echo [ERROR] No Python env found (.venv/TRAD.VENV). Please run setup_env.bat first.
    exit /b 1
)
rem Try to activate the venv if available (to get scripts on PATH)
set "VENV_ACTIVATE="
if exist "..\TRAD.VENV\Scripts\activate.bat" set "VENV_ACTIVATE=..\TRAD.VENV\Scripts\activate.bat"
if exist ".venv\Scripts\activate.bat" set "VENV_ACTIVATE=.venv\Scripts\activate.bat"
exit /b 0

:format
call :ensureenv || goto end
if defined VENV_ACTIVATE (
  echo [1/2] ruff format ...
  call "%VENV_ACTIVATE%" && ruff format . || goto :fail
  echo [2/2] black format ...
  call "%VENV_ACTIVATE%" && black . --line-length=120 || goto :fail
) else (
  echo [1/2] ruff format ...
  "%PYTHON_EXE%" -m ruff format . || goto :fail
  echo [2/2] black format ...
  "%PYTHON_EXE%" -m black . --line-length=120 || goto :fail
)
echo [OK] Format done.
goto end

:lint
call :ensureenv || goto end
if defined VENV_ACTIVATE (
  echo [1/1] ruff check ...
  call "%VENV_ACTIVATE%" && ruff check . || goto :fail
) else (
  echo [1/1] ruff check ...
  "%PYTHON_EXE%" -m ruff check . || goto :fail
)
echo [OK] Lint done.
goto end

:type
call :ensureenv || goto end
if defined VENV_ACTIVATE (
  echo [1/2] mypy ...
  call "%VENV_ACTIVATE%" && mypy . --config-file pyproject.toml --install-types --non-interactive || goto :fail
  echo [2/2] pyright ...
  call "%VENV_ACTIVATE%" && pyright . || goto :fail
) else (
  echo [1/2] mypy ...
  "%PYTHON_EXE%" -m mypy . --config-file pyproject.toml --install-types --non-interactive || goto :fail
  echo [2/2] pyright ...
  npx -y pyright . || goto :fail
)
echo [OK] Type check done.
goto end

:security
call :ensureenv || goto end
if defined VENV_ACTIVATE (
  echo [1/2] bandit ...
  call "%VENV_ACTIVATE%" && bandit -r . -x tests,examples,ui,docs,tushare_api_docs || goto :fail
  echo [2/2] pip-audit ...
  call "%VENV_ACTIVATE%" && pip-audit || goto :fail
) else (
  echo [1/2] bandit ...
  "%PYTHON_EXE%" -m bandit -r . -x tests,examples,ui,docs,tushare_api_docs || goto :fail
  echo [2/2] pip-audit ...
  "%PYTHON_EXE%" -m pip_audit || goto :fail
)
echo [OK] Security scan done.
goto end

:test
call :ensureenv || goto end
if defined VENV_ACTIVATE (
  echo [1/1] pytest ...
  call "%VENV_ACTIVATE%" && pytest || goto :fail
) else (
  echo [1/1] pytest ...
  "%PYTHON_EXE%" -m pytest || goto :fail
)
echo [OK] Tests done.
goto end

:quality
call :ensureenv || goto end
if defined VENV_ACTIVATE (
  echo [1/1] personalized quality check ...
  call "%VENV_ACTIVATE%" && "%PYTHON_EXE%" quality_check.py . --format text || goto :fail
) else (
  echo [1/1] personalized quality check ...
  "%PYTHON_EXE%" quality_check.py . --format text || goto :fail
)
echo [OK] Quality check done.
goto end

:analyze
call :ensureenv || goto end
if defined VENV_ACTIVATE (
  echo [1/1] comprehensive data source test ...
  call "%VENV_ACTIVATE%" && "%PYTHON_EXE%" comprehensive_data_source_test.py || goto :fail
) else (
  echo [1/1] comprehensive data source test ...
  "%PYTHON_EXE%" comprehensive_data_source_test.py || goto :fail
)
echo [OK] Comprehensive data source test done.
goto end

:strict
call :lint || goto :fail
call :type || goto :fail
call :security || goto :fail
call :quality || goto :fail

echo [OK] Strict checks passed.
goto end

:all
call :format || goto :fail
call :lint || goto :fail
call :type || goto :fail
call :security || goto :fail
call :quality || goto :fail
call :test || goto :fail

echo [OK] All checks passed.
goto end

:fail
echo [FAIL] Task failed. See logs above.
exit /b 1

:end
endlocal