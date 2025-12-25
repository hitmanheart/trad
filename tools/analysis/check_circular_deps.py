#!/usr/bin/env python3
"""检测项目中的循环依赖问题"""

import importlib
import traceback


def check_circular_dependencies():
    """检测循环依赖的模块"""
    modules_to_check = [
        "zinfra.persistence.data_loader_factory",
        "zinfra.di.market_env_factory",
        "zcore.evaluation.rl_environment_factory",
        "strategies.training_manager",
        "strategies.training_evaluator_selector",
    ]

    print("=== 循环依赖检测 ===")
    issues_found = []

    for module in modules_to_check:
        try:
            print(f"检测模块: {module}")
            importlib.import_module(module)
            print(f"✅ {module} - 导入成功")
        except ImportError as e:
            print(f"❌ {module} - 导入失败: {e}")
            if "circular import" in str(e).lower():
                print(f"🔄 检测到循环依赖: {module}")
                issues_found.append(f"循环依赖: {module} - {e}")
            else:
                issues_found.append(f"导入错误: {module} - {e}")
        except Exception as e:
            print(f"⚠️  {module} - 其他错误: {e}")
            issues_found.append(f"其他错误: {module} - {e}")
            traceback.print_exc()
        print("---")

    if issues_found:
        print("\n=== 发现的问题 ===")
        for issue in issues_found:
            print(f"- {issue}")
    else:
        print("\n✅ 未发现循环依赖问题")

    return issues_found


if __name__ == "__main__":
    check_circular_dependencies()
