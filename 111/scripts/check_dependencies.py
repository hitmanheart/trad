#!/usr/bin/env python3
"""
依赖检查脚本
用于验证关键依赖在 Docker 环境中的可用性
避免因命名冲突或模块缺失导致的问题
"""

import importlib
import os
import sys

from typing import Dict, List

# 将项目根目录添加到 Python 路径中
# 这使得脚本可以从任何位置运行，并能正确导入项目模块
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

print(f"项目根目录: {project_root}")
print(f"Python 路径已更新: {project_root in sys.path}")


def check_dependencies(dep_list: List[str], check_type: str) -> Dict[str, bool]:
    """
    通用依赖检查函数

    :param dep_list: 要检查的依赖项列表
    :param check_type: 检查类型（例如 "关键依赖" 或 "项目模块"）
    :return: 包含检查结果的字典
    """
    print(f"\n=== 检查 {check_type} ===")
    results = {}
    for dep in dep_list:
        try:
            importlib.import_module(dep)
            print(f"✅ {dep} - 正常")
            results[dep] = True
        except ImportError as e:
            print(f"❌ {dep} - 缺失或导入失败: {e}")
            results[dep] = False
        except Exception as e:
            print(f"⚠️  {dep} - 检查时出现意外异常: {e}")
            results[dep] = False
    return results


def check_dotenv_functionality() -> bool:
    """
    专门检查 dotenv 功能是否正常

    :return: 如果功能正常则返回 True，否则返回 False
    """
    print("\n=== 检查 dotenv 功能 ===")
    try:
        from dotenv import load_dotenv

        # 测试基本导入
        print("✅ dotenv 模块导入成功")

        # 创建一个临时的 .env 文件用于测试
        temp_env_file = os.path.join(project_root, ".env.test_check")
        with open(temp_env_file, "w") as f:
            f.write("TEST_DOTENV_VAR=success")

        # 测试加载功能
        load_dotenv(dotenv_path=temp_env_file)
        print("✅ load_dotenv 执行成功")

        # 测试环境变量读取
        test_var = os.getenv("TEST_DOTENV_VAR")
        if test_var == "success":
            print("✅ 环境变量读取成功")
            status = True
        else:
            print("❌ 环境变量读取失败")
            status = False

        # 清理临时文件
        os.remove(temp_env_file)
        return status

    except Exception as e:
        print(f"❌ dotenv 功能异常: {e}")
        return False


def main() -> int:
    """
    主检查函数，执行所有检查并报告结果

    :return: 成功返回 0，失败返回 1
    """
    print("--- 开始依赖检查 ---")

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
        "config.env_loader",
        "config.config_manager",
        "data.data_loader",
        "strategies.base_trader",
        "utils.logger",
    ]

    # 执行检查
    dep_results = check_dependencies(critical_deps, "关键依赖模块")
    module_results = check_dependencies(project_modules, "项目核心模块")
    dotenv_ok = check_dotenv_functionality()

    # 汇总失败的项
    failed_deps = [dep for dep, ok in dep_results.items() if not ok]
    failed_modules = [mod for mod, ok in module_results.items() if not ok]

    # 打印最终报告
    print("\n--- 检查结果汇总 ---")
    has_errors = False

    if failed_deps:
        print(f"❌ 缺失的关键依赖: {', '.join(failed_deps)}")
        has_errors = True

    if failed_modules:
        print(f"❌ 导入失败的项目模块: {', '.join(failed_modules)}")
        has_errors = True

    if not dotenv_ok:
        print("❌ dotenv 功能异常")
        has_errors = True

    if not has_errors:
        print("✅ 所有检查通过！")
        return 0
    else:
        print("\n❌ 发现问题，请检查上述输出")
        return 1


if __name__ == "__main__":
    sys.exit(main())
