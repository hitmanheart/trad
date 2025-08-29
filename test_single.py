#!/usr/bin/env python3

import os
import sys

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# 运行特定的测试
if __name__ == "__main__":
    import unittest

    from tests.services.test_strategy_generation_service import TestStrategyGenerationService

    # 创建测试套件
    suite = unittest.TestSuite()
    suite.addTest(TestStrategyGenerationService('test_run_generation_cycle_success'))

    # 运行测试
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    # 输出结果
    if result.wasSuccessful():
        print("测试通过!")
        sys.exit(0)
    else:
        print("测试失败!")
        for failure in result.failures:
            print(f"FAILURE: {failure[0]}")
            print(failure[1])
        for error in result.errors:
            print(f"ERROR: {error[0]}")
            print(error[1])
        sys.exit(1)
