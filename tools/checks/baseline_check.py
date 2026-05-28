#!/usr/bin/env python3
"""Baseline validation script
Run ruff and pytest in container to ensure current state is green
Used for baseline confirmation before refactoring
"""

import subprocess
import sys


def run_command(cmd: str, description: str) -> tuple[bool, str]:
    """Execute command and return result"""
    print(f"ð {description}...")
    try:
        result = subprocess.run(
            cmd,
            check=False,
            shell=True,
            capture_output=True,
            text=True,
            timeout=300,  # 5 minute timeout
        )
        return result.returncode == 0, result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        return False, "Command execution timeout"
    except (subprocess.SubprocessError, OSError) as e:
        return False, f"Execution failed: {e}"


def check_ruff() -> tuple[bool, int, str]:
    """Check ruff code quality"""
    success, output = run_command(
        "ruff check --select E,F,B,I,UP --output-format=concise",
        "Ruff code quality check",
    )

    if success:
        return True, 0, "â Ruff check passed"

    # Count errors
    error_count = len([line for line in output.split("\n") if line.strip()])
    return False, error_count, output


def check_pytest() -> tuple[bool, str]:
    """Check pytest tests"""
    # First check if tests can be collected
    success, output = run_command("pytest --collect-only -q", "Collecting test cases")

    if not success:
        return False, f"Test collection failed:\n{output}"

    # Execute tests (limit failures and time)
    success, output = run_command(
        "pytest -q --tb=short --maxfail=10 --timeout=60", "Executing test cases"
    )

    return success, output


def main() -> int:
    """Main function"""
    print("ð¯ Baseline validation started")
    print("=" * 50)

    all_passed = True

    # 1. Ruff check
    ruff_passed, error_count, ruff_output = check_ruff()
    if ruff_passed:
        print("â Ruff check: Passed")
    else:
        print(f"â Ruff check: Found {error_count} issues")
        if error_count <= 20:  # Show details for few errors
            print("Details:")
            print(ruff_output[:1000])  # Limit output length
        all_passed = False

    print()

    # 2. Pytest check
    pytest_passed, pytest_output = check_pytest()
    if pytest_passed:
        print("â Pytest check: Passed")
    else:
        print("â Pytest check: Failed")
        print("Details:")
        print(pytest_output[:1500])  # Limit output length
        all_passed = False

    print()
    print("=" * 50)

    if all_passed:
        print("ð Baseline validation passed, ready to refactor")
        return 0
    print("â ï¸  Baseline validation failed, fix issues before refactoring")
    print("\nð¡ Fix suggestions:")
    if not ruff_passed:
        print("  - Run 'ruff check --fix' to auto-fix some issues")
        print("  - Manually fix remaining code quality issues")
    if not pytest_passed:
        print("  - Check test environment and dependencies")
        print("  - Fix failed test cases")

    print("\nð Re-run after fix: python tools/checks/baseline_check.py")
    return 1


if __name__ == "__main__":
    sys.exit(main())
