#!/usr/bin/env python3
"""
依赖检查脚本
用于验证关键依赖在 Docker 环境中的可用性
避免因命名冲突或模块缺失导致的问题
"""

import importlib
import os
import sys

from typing import Dict

# 确保项目根目录在 Python 路径中
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

print(f"项目根目录: {project_root}")
print(f"Python 路径已更新: {project_root in sys.path}")


def check_critical_dependencies() -> Dict[str, bool]:
    """检查关键依赖模块"""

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

    results = {}

    print("=== 检查关键依赖模块 ===")
    for dep in critical_deps:
        try:
            importlib.import_module(dep)
            print(f"✅ {dep} - 正常")
            results[dep] = True
        except ImportError as e:
            print(f"❌ {dep} - 缺失: {e}")
            results[dep] = False
        except Exception as e:
            print(f"⚠️  {dep} - 异常: {e}")
            results[dep] = False

    return results


def check_project_modules() -> Dict[str, bool]:
    """检查项目核心模块"""

    project_modules = [
        "config.env_loader",
        "config.config_manager",
        "data.data_loader",
        "strategies.base_trader",
        "utils.logger",
    ]

    results = {}

    print("\n=== 检查项目核心模块 ===")
    for module in project_modules:
        try:
            importlib.import_module(module)
            print(f"✅ {module} - 正常")
            results[module] = True
        except ImportError as e:
            print(f"❌ {module} - 导入失败: {e}")
            results[module] = False
        except Exception as e:
            print(f"⚠️  {module} - 异常: {e}")
            results[module] = False

    return results


def check_dotenv_functionality():
    """专门检查 dotenv 功能"""
    print("\n=== 检查 dotenv 功能 ===")

    try:
        import os

        from dotenv import load_dotenv

        # 测试基本导入
        print("✅ dotenv 模块导入成功")

        # 测试加载功能
        load_dotenv()
        print("✅ load_dotenv 执行成功")

        # 测试环境变量读取
        test_var = os.getenv("TEST_VAR", "default_value")
        print(f"✅ 环境变量读取功能正常: TEST_VAR={test_var}")

        return True

    except Exception as e:
        print(f"❌ dotenv 功能异常: {e}")
        return False


def main():
    """主检查函数"""
    print("开始依赖检查...")

    # 检查关键依赖
    dep_results = check_critical_dependencies()

    # 检查项目模块
    proj_results = check_project_modules()

    # 检查 dotenv 功能
    dotenv_ok = check_dotenv_functionality()

    # 汇总结果
    print("\n=== 检查结果汇总 ===")

    failed_deps = [dep for dep, ok in dep_results.items() if not ok]
    failed_modules = [mod for mod, ok in proj_results.items() if not ok]

    if failed_deps:
        print(f"❌ 缺失依赖: {', '.join(failed_deps)}")

    if failed_modules:
        print(f"❌ 模块问题: {', '.join(failed_modules)}")

    if not dotenv_ok:
        print("❌ dotenv 功能异常")

    if not failed_deps and not failed_modules and dotenv_ok:
        print("✅ 所有检查通过！")
        return 0
    else:
        print("❌ 发现问题，请检查上述输出")
        return 1


if __name__ == "__main__":
    sys.exit(main())
