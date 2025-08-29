#!/usr/bin/env python3
"""
项目启动配置
确保 Python 路径正确设置，支持项目模块导入
"""

import os
import sys


def setup_project_paths():
    """设置项目 Python 路径"""

    # 获取项目根目录
    project_root = os.path.dirname(os.path.abspath(__file__))

    # 添加到 Python 路径
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

    return project_root


def verify_imports():
    """验证关键模块可以正确导入"""

    test_modules = [
        "config.env_loader",
        "config.config_manager",
        "data.data_loader",
        "strategies.base_trader",
        "utils.logger",
    ]

    results = {}

    for module in test_modules:
        try:
            __import__(module)
            results[module] = True
        except ImportError as e:
            print(f"⚠️  无法导入 {module}: {e}")
            results[module] = False

    success_count = sum(results.values())
    total_count = len(results)

    if success_count == total_count:
        print(f"✅ 所有模块导入成功 ({success_count}/{total_count})")
        return True
    else:
        print(f"❌ 模块导入部分失败 ({success_count}/{total_count})")
        return False


if __name__ == "__main__":
    print("=== 项目启动配置 ===")

    # 设置路径
    root = setup_project_paths()
    print(f"项目根目录: {root}")

    # 验证导入
    success = verify_imports()

    if success:
        print("✅ 项目配置完成，可以正常使用")
    else:
        print("❌ 项目配置存在问题，请检查")
        sys.exit(1)
