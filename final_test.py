#!/usr/bin/env python3

import os
import subprocess
import sys

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# 输出到文件
output_file = open("final_test_result.txt", "w", encoding="utf-8")


def log(msg):
    print(msg)
    output_file.write(msg + "\n")
    output_file.flush()


try:
    log("=== 最终测试验证 ===")

    # 运行特定的测试
    cmd = [
        "python",
        "-m",
        "pytest",
        "tests/services/test_strategy_generation_service.py::TestStrategyGenerationService::test_run_generation_cycle_success",
        "-v",
        "--tb=short",
        "--no-header",
    ]

    log(f"执行命令: {' '.join(cmd)}")

    result = subprocess.run(cmd, capture_output=True, text=True, cwd=project_root)

    log(f"返回码: {result.returncode}")
    log(f"标准输出:\n{result.stdout}")
    if result.stderr:
        log(f"标准错误:\n{result.stderr}")

    if result.returncode == 0:
        log("\n🎉 测试通过! 问题已成功修复!")
    else:
        log("\n❌ 测试仍然失败")

    log("\n=== 测试完成 ===")

except Exception as e:
    log(f"运行测试时出现异常: {e}")
    import traceback

    log(traceback.format_exc())

finally:
    output_file.close()

print("测试结果已保存到 final_test_result.txt")
