#!/usr/bin/env python3
"""
运行测试并将结果写入文件的脚本
"""

import subprocess
import sys

from datetime import datetime


def run_tests_to_file():
    """运行测试并将结果写入文件"""

    # 要测试的具体测试用例
    test_cases = [
        "tests/test_strategy_manager.py::TestStrategyManager::test_strategy_loading_and_decision_fusion",
        "tests/integration/test_optimization_integration.py::TestOptimizationIntegration::test_gating_feedback_adjusts_rules_when_warn_is_high",
        "tests/services/test_strategy_generation_service.py::TestStrategyGenerationService::test_run_generation_cycle_success",
        "tests/services/test_strategy_generation_service.py::TestStrategyGenerationService::test_process_best_strategy_incomplete_report",
    ]

    output_file = "test_results.txt"

    with open(output_file, "w", encoding="utf-8") as f:
        f.write(f"测试执行时间: {datetime.now()}\n")
        f.write("=" * 50 + "\n\n")

        for test_case in test_cases:
            f.write(f"正在运行: {test_case}\n")
            f.write("-" * 40 + "\n")

            try:
                # 运行pytest并捕获输出
                result = subprocess.run(
                    [sys.executable, "-m", "pytest", test_case, "-v", "--tb=short"],
                    capture_output=True,
                    text=True,
                    timeout=300,  # 5分钟超时
                )

                f.write(f"返回码: {result.returncode}\n")
                f.write("STDOUT:\n")
                f.write(result.stdout)
                f.write("\nSTDERR:\n")
                f.write(result.stderr)
                f.write("\n" + "=" * 50 + "\n\n")

            except subprocess.TimeoutExpired:
                f.write("测试超时\n")
                f.write("=" * 50 + "\n\n")
            except Exception as e:
                f.write(f"运行失败: {e}\n")
                f.write("=" * 50 + "\n\n")

    print(f"测试结果已写入 {output_file}")


if __name__ == "__main__":
    run_tests_to_file()
