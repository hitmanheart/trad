#!/usr/bin/env python3
"""统一测试执行器 - 负责运行所有单元测试和集成测试"""

import os
import sys
import time
import traceback
import unittest


def initialize_config_for_testing() -> None:
    """为测试环境初始化配置。
    确保必要的测试数据目录存在。
    """
    # 使用绝对路径设置测试环境
    # 确保测试所需的临时数据目录存在
    project_root = os.path.dirname(os.path.abspath(__file__))
    test_data_dir = os.path.join(project_root, "trad_data", "test_unified")

    # 创建测试数据目录
    os.makedirs(test_data_dir, exist_ok=True)

    # 注意：测试配置的设置可能需要根据具体需求调整
    # 测试数据目录可以用于存储临时测试文件，避免污染正式数据


def run_all_tests() -> bool:
    """查找并运行所有测试。"""
    # 初始化测试环境
    initialize_config_for_testing()

    # 确保当前目录在Python路径中
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)

    print("开始运行测试...")
    start_time = time.time()

    try:
        # 创建测试加载器
        loader = unittest.TestLoader()
        start_dir = os.path.join(current_dir, "tests")

        # 只查找test_开头的.py文件
        print(f"查找测试: {start_dir}")
        suite = loader.discover(start_dir=start_dir, pattern="test_*.py", top_level_dir=current_dir)

        print(f"发现测试用例: {suite.countTestCases()}")

        # 运行测试
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)

        end_time = time.time()
        elapsed_time = end_time - start_time

        # 显示测试结果
        print(f"\n{'=' * 50}")
        print("测试结果:")
        print(f"运行测试数: {result.testsRun}")
        print(f"失败数: {len(result.failures)}")
        print(f"错误数: {len(result.errors)}")
        print(f"运行时间: {elapsed_time:.2f}秒")
        print(f"{'=' * 50}")

        # 根据测试结果，提供CI/CD集成支持
        if not result.wasSuccessful():
            print("测试失败!")
            # 显示失败详情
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
        print("所有测试通过!")
        return True

    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as e:
        end_time = time.time()
        elapsed_time = end_time - start_time
        print(f"运行测试时发生异常: {e}")
        print(f"运行时间: {elapsed_time:.2f}秒")
        traceback.print_exc()
        return False


if __name__ == "__main__":
    try:
        success = run_all_tests()
        raise SystemExit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n测试被用户中断")
        raise SystemExit(1) from None
    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as e:
        print(f"运行测试时发生未知异常: {e}")
        traceback.print_exc()
        raise SystemExit(1) from None
