#!/usr/bin/env python3
"""
修复版测试运行器 - 能够正确运行所有测试
"""

import os
import sys
import time
import traceback
import unittest

# 在导入任何其他模块之前，优先初始化配置
# 这确保了所有在模块级别依赖配置的代码都能正确工作
from config.config_manager import ConfigManager


def initialize_config_for_testing():
    """
    为测试环境设置和初始化配置。
    可以根据需要在这里覆盖特定的测试配置。
    """
    # 使用一个字典来设置测试特定的配置
    # 例如，我们可以指向一个测试专用的数据目录
    project_root = os.path.dirname(os.path.abspath(__file__))
    test_data_dir = os.path.join(project_root, "trad_data", "test_unified")

    # 确保测试数据目录存在
    os.makedirs(test_data_dir, exist_ok=True)

    test_config = {"data_dir": test_data_dir}

    # 获取 ConfigManager 实例
    config_manager = ConfigManager.get_instance()

    # 使用测试配置更新（或覆盖）默认配置
    config_manager.update_from_dict(test_config)


def run_all_tests():
    """
    发现并运行所有单元测试。
    """
    # 初始化配置
    initialize_config_for_testing()

    # 确保当前目录在Python路径中
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)

    print("开始运行所有测试...")
    start_time = time.time()

    try:
        # 从 'tests' 目录开始发现测试
        loader = unittest.TestLoader()
        start_dir = os.path.join(current_dir, "tests")

        # 只发现以test_开头的.py文件，排除备份文件
        print(f"正在发现测试: {start_dir}")
        suite = loader.discover(start_dir=start_dir, pattern="test_*.py", top_level_dir=current_dir)

        print(f"发现测试套件，测试数量: {suite.countTestCases()}")

        # 运行测试
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)

        end_time = time.time()
        elapsed_time = end_time - start_time

        # 打印测试结果摘要
        print(f"\n{'='*50}")
        print("测试结果摘要:")
        print(f"运行测试数: {result.testsRun}")
        print(f"失败数: {len(result.failures)}")
        print(f"错误数: {len(result.errors)}")
        print(f"运行时间: {elapsed_time:.2f}秒")
        print(f"{'='*50}")

        # 根据测试结果返回退出码，以便CI/CD集成
        if not result.wasSuccessful():
            print("测试失败!")
            # 打印失败详情
            if result.failures:
                print("\n失败的测试:")
                for test, traceback_info in result.failures:
                    print(f"  {test}:")
                    print(f"    {traceback_info}")
            if result.errors:
                print("\n错误的测试:")
                for test, traceback_info in result.errors:
                    print(f"  {test}:")
                    print(f"    {traceback_info}")
            return False
        else:
            print("所有测试通过!")
            return True

    except Exception as e:
        end_time = time.time()
        elapsed_time = end_time - start_time
        print(f"运行测试时发生错误: {e}")
        print(f"运行时间: {elapsed_time:.2f}秒")
        traceback.print_exc()
        return False


if __name__ == "__main__":
    try:
        success = run_all_tests()
        exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n测试被用户中断")
        exit(1)
    except Exception as e:
        print(f"运行测试时发生未预期的错误: {e}")
        traceback.print_exc()
        exit(1)
