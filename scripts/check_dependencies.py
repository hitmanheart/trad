#!/usr/bin/env python3
"""
依赖检查脚本
用于验证所有关键依赖是否正确安装，特别是在Docker 容器中的环境配置是否完整，以及检测缺失导致的问题。
"""

import importlib
import os
import sys

# 将项目根目录添加到Python 路径中
# 以便此脚本可以从任何位置运行，并能正确导入项目根目录
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

print(f"项目根目录: {project_root}")
print(f"Python 路径已包含: {project_root in sys.path}")


def check_dependencies(dep_list: list[str], check_type: str) -> dict[str, bool]:
    """
    依赖检查函数
    :param dep_list: 要检查的依赖列表
    :param check_type: 检查类型，例如 "关键依赖" 或 "项目模块"
    :return: 包含检查结果的字典
    """
    print(f"\n=== 检查{check_type} ===")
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
            print(f"⚠️  {dep} - 检查过程中出现异常: {e}")
            results[dep] = False
    return results


def check_dotenv_functionality() -> bool:
    """
    额外检查dotenv 功能是否正常

    :return: 如果功能正常返回True，否则返回False
    """
    print("\n=== 检查dotenv 功能 ===")
    try:
        # 尝试导入 dotenv
        dotenv_module = importlib.import_module("dotenv")
        load_dotenv = dotenv_module.load_dotenv

        # 测试模块导入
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
    主检查函数，执行各种检查并汇总结果

    :return: 成功返回 0，失败返回1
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
        "config.unified_config_v2",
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

    # 打印汇总结果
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
        print("✅ 所有检查通过!")
        return 0
    else:
        print("\n❌ 出现问题，请检查上述内容!")
        return 1


if __name__ == "__main__":
    sys.exit(main())
