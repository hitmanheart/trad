@echo off
setlocal

rem ============================================================
rem Environment diagnostics (方案B)
rem - Prefer ..\TRAD.VENV, fallback .venv, else PATH
rem - Print interpreter, version, where, and core libs importability
rem ============================================================

cd /d "%~dp0"

call detect_python_env.bat
if errorlevel 1 (
  echo [ERROR] No Python interpreter found via TRAD.VENV/.venv/PATH.
  exit /b 1
)

echo [INFO] Using Python: %PYTHON_EXE%
"%PYTHON_EXE%" -c "import sys,platform;print('Python',sys.version.replace('\n',' '));print('Platform',platform.platform())" || echo [WARN] Failed to print Python version/platform

where "%PYTHON_EXE%" >nul 2>&1 && where python

set "CHECKS=pip setuptools wheel numpy pandas tushare akshare baostock torch sklearn requests pydantic rich uvicorn fastapi jinja2"
for %%M in (%CHECKS%) do (
  "%PYTHON_EXE%" -c "import importlib,sys; mod='%%M'; exec('try: importlib.import_module(mod); print(f\"[OK] import {mod}\"); except Exception as e: print(f\"[FAIL] import {mod}: {e}\"); sys.exit(1)')" 2>nul
  if errorlevel 1 (
    echo [WARN] Module check failed for %%M
  )
)

"%PYTHON_EXE%" -m pip --version || echo [WARN] pip not available
"%PYTHON_EXE%" -m pip list --format=columns | more

exit /b 0