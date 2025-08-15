@echo off
rem detect_python_env.bat - Universal Python environment detection
rem Sets PYTHON_EXE variable to the appropriate Python executable
rem Priority (方案B): 1) ..\TRAD.VENV\Scripts\python.exe  2) .venv\Scripts\python.exe  3) python

setlocal ENABLEDELAYEDEXPANSION

rem Priority 1: Check for parent dir TRAD.VENV (absolute/local convention)
if exist "..\TRAD.VENV\Scripts\python.exe" (
  set "PYTHON_EXE=..\TRAD.VENV\Scripts\python.exe"
  echo [INFO] Using: ..\TRAD.VENV\Scripts\python.exe
  goto :done
)

rem Priority 2: Check for local .venv (portable across machines)
if exist ".venv\Scripts\python.exe" (
  set "PYTHON_EXE=.venv\Scripts\python.exe"
  echo [INFO] Using: .venv\Scripts\python.exe
  goto :done
)

rem Priority 3: Fallback to system python
where python >nul 2>nul
if not errorlevel 1 (
  set "PYTHON_EXE=python"
  echo [INFO] Using: python (system PATH)
  goto :done
)

rem No Python found
echo [ERROR] Python not found. Please:
echo   1) Create ..\TRAD.VENV virtual environment, OR
echo   2) Create .venv virtual environment, OR
echo   3) Install Python to system PATH
exit /b 1

:done
endlocal & set "PYTHON_EXE=%PYTHON_EXE%"