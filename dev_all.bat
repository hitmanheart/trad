@echo off
REM dev_all.bat: A master script for development workflow.

REM This script orchestrates the entire development quality assurance process, 
REM ensuring that code formatting, linting, and testing are executed in a 
REM consistent and sequential manner. It is designed to be the primary entry 
REM point for developers before committing code, helping to maintain a high 
REM standard of code quality and prevent the introduction of common errors.

REM The script is structured to be fail-fast. If any step in the sequence fails, 
REM the script will exit immediately, preventing subsequent, potentially 
REM flawed, processes from running. This ensures that developers are alerted 
REM to issues at the earliest possible stage.

REM Step 1: Format the code using the Black code formatter.
REM This ensures a consistent code style across the entire project.
call .\dev_format.bat
if %errorlevel% neq 0 (
    echo Formatting failed, exiting.
    exit /b %errorlevel%
)

REM Step 2: Lint the code using Ruff.
REM This checks for common programming errors and style issues.
call .\dev_lint.bat
if %errorlevel% neq 0 (
    echo Linting failed, exiting.
    exit /b %errorlevel%
)

REM Step 3: Run unit tests using pytest.
REM This verifies that all existing functionality is working as expected.
call .\dev_test.bat
if %errorlevel% neq 0 (
    echo Tests failed, exiting.
    exit /b %errorlevel%
)

echo All checks passed successfully!