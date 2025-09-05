#!/usr/bin/env python3
"""
运行所有测试并报告结果
"""

import os
import sys
import unittest


def run_all_tests():
    """
    运行所有测试并报告结果
    """
    print("开始运行所有测试...")

    # 确保当前目录在Python路径中
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)

    # 从 'tests' 目录开始发现测试
    loader = unittest.TestLoader()
    start_dir = os.path.join(current_dir, "tests")

    print(f"正在发现测试: {start_dir}")
    suite = loader.discover(start_dir=start_dir, pattern="test*.py", top_level_dir=current_dir)

    print(f"发现测试套件，测试数量: {suite.countTestCases()}")

    # 运行测试
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    # 打印测试结果摘要
    print(f"\n{'='*50}")
    print("测试结果摘要:")
    print(f"运行测试数: {result.testsRun}")
    print(f"失败数: {len(result.failures)}")
    print(f"错误数: {len(result.errors)}")
    print(f"{'='*50}")

    # 根据测试结果返回退出码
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


if __name__ == "__main__":
    try:
        success = run_all_tests()
        exit(0 if success else 1)
    except Exception as e:
        print(f"运行测试时发生错误: {e}")
        import traceback

        traceback.print_exc()
        exit(1)
