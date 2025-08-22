@echo off
setlocal enableextensions enabledelayedexpansion
chcp 65001 >nul

REM ===== Dev Tools (Dockerized) =====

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
echo.
echo Example: dev_tools.bat format
goto end

:format
echo [1/2] ruff format ...
docker compose exec app ruff format . || goto :fail
echo [2/2] black format ...
docker compose exec app black . --line-length=120 || goto :fail
echo [OK] Format done.
goto end

:lint
echo [1/1] ruff check ...
docker compose exec app ruff check . || goto :fail
echo [OK] Lint done.
goto end

:type
echo [1/2] mypy ...
docker compose exec app mypy . --config-file pyproject.toml --install-types --non-interactive || goto :fail
echo [2/2] pyright ...
docker compose exec app pyright . || goto :fail
echo [OK] Type check done.
goto end

:security
echo [1/2] bandit ...
docker compose exec app bandit -r . -x tests,examples,ui,docs,tushare_api_docs || goto :fail
echo [2/2] pip-audit ...
docker compose exec app pip-audit || goto :fail
echo [OK] Security scan done.
goto end

:test
echo [1/1] pytest ...
docker compose exec app pytest || goto :fail
echo [OK] Tests done.
goto end

:quality
echo [1/1] personalized quality check ...
docker compose exec app python quality_check.py . --format text || goto :fail
echo [OK] Quality check done.
goto end

:analyze
echo [1/1] comprehensive data source test ...
docker compose exec app python comprehensive_data_source_test.py || goto :fail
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