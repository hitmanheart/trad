#!/usr/bin/env python3
"""Dependency check script
Verify all critical dependencies are correctly installed, especially environment
configuration in Docker containers, and detect issues caused by missing
dependencies.

Enhanced for ZUI module refactoring dependency checks.
"""

import importlib
import os
import sys

# Add project root directory to Python path
# So this script can be run from any location and correctly import project root modules
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

print(f"Project root: {project_root}")
print(f"Python path includes: {project_root in sys.path}")


def check_dependencies(dep_list: list[str], check_type: str) -> dict[str, bool]:
    """Dependency check function
    :param dep_list: List of dependencies to check
    :param check_type: Check type, e.g. "Critical Dependencies" or "Project Modules"
    :return: Dictionary containing check results
    """
    print(f"\n=== Checking {check_type} ===")
    results = {}
    for dep in dep_list:
        try:
            importlib.import_module(dep)
            print(f"[ok] {dep} - OK")
            results[dep] = True
        except ImportError as e:
            print(f"[fail] {dep} - Missing or import failed: {e}")
            results[dep] = False
        except (AttributeError, OSError, RuntimeError) as e:
            print(f"[warn]️  {dep} - Exception during check: {e}")
            results[dep] = False
    return results


def check_zui_dependencies() -> dict[str, bool]:
    """Check ZUI module specific dependencies"""
    print("\n=== Checking ZUI Module Dependencies ===")

    zui_modules = [
        # ZUI核心模块
        "zui",
        "zui.utils",
        "zui.base",
        "zui.base.base_page",
        "zui.base.ui_base",
        # 新增组件模块
        "zui.components",
        "zui.components.metrics_grid",
        "zui.config",
        "zui.config.metrics_config",
        # 页面模块
        "zui.pages",
        "zui.pages.system_overview_page",
        "zui.pages.background_service_page",
    ]

    results = {}
    failed_imports = []

    for module in zui_modules:
        try:
            importlib.import_module(module)
            print(f"[ok] {module}")
            results[module] = True
        except ImportError as e:
            print(f"[fail] {module}: {e}")
            results[module] = False
            failed_imports.append((module, str(e)))
        except (AttributeError, OSError, RuntimeError) as e:
            print(f"[warn]️  {module}: Unexpected error: {e}")
            results[module] = False
            failed_imports.append((module, f"Unexpected error: {str(e)}"))

    # 分析失败的导入并提供修复建议
    if failed_imports:
        print(f"\n[alert] Found {len(failed_imports)} import issues:")
        print("=" * 60)

        for module, error in failed_imports:
            print(f"\nModule: {module}")
            print(f"Error: {error}")

            # 提供修复建议
            suggestions = get_fix_suggestions(module, error)
            if suggestions:
                print("Fix suggestions:")
                for suggestion in suggestions:
                    print(f"  • {suggestion}")

    return results


def get_fix_suggestions(module: str, error: str) -> list[str]:
    """Get fix suggestions based on error"""
    suggestions = []

    if "cannot import name" in error:
        if "unified_refresh_manager" in error:
            suggestions.extend(
                [
                    "Check if zinfra.web_performance.smart_refresh_engine module exists",
                    "Consider adding try-except handling in zui/utils/__init__.py",
                    "Provide Mock implementation as fallback",
                ]
            )

        if "unified_base_manager" in error:
            suggestions.extend(
                [
                    "Check correct import path for zinfra.base module",
                    "Verify UnifiedBaseManager class name is correct",
                    "Consider using alias import: from zinfra.base.unified_base_manager "
                    "import UnifiedManager as UnifiedBaseManager",
                ]
            )

    elif "No module named" in error:
        if "zservices" in error:
            suggestions.extend(
                [
                    "Check if zservices module is installed",
                    "Verify module path is correct",
                    "Consider adding conditional import handling",
                ]
            )

        if "zinfra" in error:
            suggestions.extend(
                [
                    "Check if zinfra module is in Python path",
                    "Verify project dependencies are fully installed",
                    "Check PYTHONPATH environment variable",
                ]
            )

    return suggestions


def check_problematic_imports() -> dict[str, bool]:
    """Check known problematic imports"""
    print("\n=== Checking Known Problematic Imports ===")

    problematic_imports = [
        "zinfra.base.unified_base_manager",
        "zinfra.web_performance.smart_refresh_engine.unified_refresh_manager",
        "zservices.data.data_type_specific_handler",
    ]

    results = {}

    for module in problematic_imports:
        try:
            importlib.import_module(module)
            print(f"[ok] {module}")
            results[module] = True
        except ImportError as e:
            print(f"[fail] {module}: {e}")
            results[module] = False
        except (AttributeError, OSError, RuntimeError) as e:
            print(f"[warn]️  {module}: {e}")
            results[module] = False

    return results


def check_dotenv_functionality() -> bool:
    """Additional check for dotenv functionality

    :return: True if functionality is normal, False otherwise
    """
    print("\n=== Checking dotenv functionality ===")
    try:
        # Try to import dotenv
        dotenv_module = importlib.import_module("dotenv")
        load_dotenv = dotenv_module.load_dotenv

        # Test module import
        print("[ok] dotenv module imported successfully")

        # Create a temporary .env file for testing
        temp_env_file = os.path.join(project_root, ".env.test_check")
        with open(temp_env_file, "w") as f:
            f.write("TEST_DOTENV_VAR=success")

        # Test loading function
        load_dotenv(dotenv_path=temp_env_file)
        print("[ok] load_dotenv executed successfully")

        # Test environment variable reading
        test_var = os.getenv("TEST_DOTENV_VAR")
        if test_var == "success":
            print("[ok] Environment variable read successfully")
            status = True
        else:
            print("[fail] Environment variable read failed")
            status = False

        # Clean up temporary file
        os.remove(temp_env_file)
        return status

    except (ImportError, OSError, AttributeError) as e:
        print(f"[fail] dotenv functionality exception: {e}")
        return False


def main() -> int:
    """Main check function, performs various checks and summarizes results

    :return: Returns 0 on success, 1 on failure
    """
    print("--- Starting dependency check ---")

    critical_deps = [
        "pandas",
        "numpy",
        "requests",
        "pymongo",
        "redis",
        "dotenv",
        "tushare",
        "akshare",
        "matplotlib",
        "seaborn",
        "torch",
        "transformers",
        "sklearn",
        "optuna",
    ]
    project_modules = [
        "config.unified_config_v2",
        "trad_data.loader.data_loader",
        "strategies.base_trader",
        "zinfra.logging",
    ]

    # Perform checks
    dep_results = check_dependencies(critical_deps, "Critical Dependency Modules")
    module_results = check_dependencies(project_modules, "Core Project Modules")

    # ZUI specific checks
    zui_results = check_zui_dependencies()
    problematic_results = check_problematic_imports()

    dotenv_ok = check_dotenv_functionality()

    # Summarize failed items
    failed_deps = [dep for dep, ok in dep_results.items() if not ok]
    failed_modules = [mod for mod, ok in module_results.items() if not ok]
    failed_zui = [mod for mod, ok in zui_results.items() if not ok]
    failed_problematic = [mod for mod, ok in problematic_results.items() if not ok]

    # Print summary results
    print("\n--- Check Results Summary ---")
    has_errors = False

    if failed_deps:
        print(f"[fail] Missing critical dependencies: {', '.join(failed_deps)}")
        has_errors = True

    if failed_modules:
        print(f"[fail] Failed to import project modules: {', '.join(failed_modules)}")
        has_errors = True

    if failed_zui:
        print(f"[fail] Failed ZUI modules: {', '.join(failed_zui)}")
        has_errors = True

    if failed_problematic:
        print(f"[fail] Known problematic imports: {', '.join(failed_problematic)}")
        print("   These are expected issues that need to be addressed for ZUI refactoring")

    if not dotenv_ok:
        print("[fail] dotenv functionality exception")
        has_errors = True

    # Statistics
    total_checks = (
        len(dep_results) + len(module_results) + len(zui_results) + len(problematic_results)
    )
    successful_checks = (
        sum(dep_results.values())
        + sum(module_results.values())
        + sum(zui_results.values())
        + sum(problematic_results.values())
    )

    print("\n[stats] Overall Statistics:")
    print(f"Total modules checked: {total_checks}")
    print(f"Successful imports: {successful_checks}")
    print(f"Failed imports: {total_checks - successful_checks}")
    print(f"Success rate: {successful_checks / total_checks * 100:.1f}%")

    if not has_errors:
        print("[ok] All checks passed!")
        return 0
    print("\n[fail] Issues found, please check the above!")
    return 1


if __name__ == "__main__":
    sys.exit(main())
