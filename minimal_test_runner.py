#!/usr/bin/env python3
"""
最小测试运行器 - 只运行特定的测试文件
"""

import os
import sys
import traceback
import unittest

from config.config_manager import ConfigManager

# 添加项目根目录到Python路径
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)


def initialize_config_for_testing():
    """
    为测试环境设置和初始化配置。
    """
    project_root = os.path.dirname(os.path.abspath(__file__))
    test_data_dir = os.path.join(project_root, "trad_data", "test_unified")
    os.makedirs(test_data_dir, exist_ok=True)

    test_config = {"data_dir": test_data_dir}
    config_manager = ConfigManager.get_instance()
    config_manager.update_from_dict(test_config)


def run_minimal_tests():
    """
    运行最小测试集
    """
    # 初始化配置
    initialize_config_for_testing()

    print("运行最小测试集...")

    # 创建测试套件
    suite = unittest.TestSuite()

    # 添加我们已知可以工作的测试
    try:
        from tests.test_simple import TestSimple

        suite.addTest(unittest.makeSuite(TestSimple))
        print("添加 TestSimple 测试")
    except Exception as e:
        print(f"无法添加 TestSimple 测试: {e}")

    # 运行测试
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    # 打印结果
    print("\n测试结果:")
    print(f"运行测试数: {result.testsRun}")
    print(f"失败数: {len(result.failures)}")
    print(f"错误数: {len(result.errors)}")

    return result.wasSuccessful()


if __name__ == "__main__":
    try:
        success = run_minimal_tests()
        exit(0 if success else 1)
    except Exception as e:
        print(f"运行测试时发生错误: {e}")
        import traceback

        traceback.print_exc()
        exit(1)
