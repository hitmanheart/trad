#!/usr/bin/env python3

import os
import subprocess
import sys

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# 运行特定测试并捕获结果
try:
    cmd = [
        "python",
        "-m",
        "pytest",
        "tests/services/test_strategy_generation_service.py::TestStrategyGenerationService::test_run_generation_cycle_success",
        "-v",
        "--tb=short",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=project_root)

    with open("test_result.txt", "w", encoding="utf-8") as f:
        f.write(f"Return code: {result.returncode}\n")
        f.write("STDOUT:\n")
        f.write(result.stdout)
        f.write("\nSTDERR:\n")
        f.write(result.stderr)

    # 输出到控制台
    print(f"测试返回码: {result.returncode}")
    if result.returncode == 0:
        print("✅ 测试通过!")
    else:
        print("❌ 测试失败")

    print("详细结果已写入 test_result.txt")

except Exception as e:
    print(f"运行测试时出错: {e}")
    with open("test_result.txt", "w", encoding="utf-8") as f:
        f.write(f"测试执行异常: {e}\n")
