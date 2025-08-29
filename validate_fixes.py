#!/usr/bin/env python3
"""
验证修复效果的简化脚本
"""


def run_single_test(test_path):
    """运行单个测试并返回结果"""
    try:
        # 使用安全的 subprocess 调用方式
        import shutil
        import subprocess

        # 安全检查：确保test_path是安全的文件路径
        if not isinstance(test_path, str) or ".." in test_path or test_path.startswith("/"):
            raise ValueError(f"Invalid test path: {test_path}")

        python_executable = shutil.which("python") or "python"
        result = subprocess.run(
            [python_executable, "-m", "pytest", test_path, "-xvs", "--tb=short"],
            capture_output=True,
            text=True,
            timeout=120,
        )

        return {"path": test_path, "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except Exception as e:
        return {"path": test_path, "returncode": -1, "error": str(e), "stdout": "", "stderr": ""}


def main():
    # 重点测试这些之前失败的测试用例
    test_cases = [
        "tests/integration/test_optimization_integration.py::TestOptimizationIntegration::test_gating_feedback_adjusts_rules_when_warn_is_high",
        "tests/services/test_strategy_generation_service.py::TestStrategyGenerationService::test_run_generation_cycle_success",
        "tests/services/test_strategy_generation_service.py::TestStrategyGenerationService::test_process_best_strategy_incomplete_report",
        "tests/test_strategy_manager.py::TestStrategyManager::test_strategy_loading_and_decision_fusion",
    ]

    results = []

    print("开始验证修复效果...")
    print("=" * 60)

    for test_case in test_cases:
        print(f"\n运行测试: {test_case}")
        result = run_single_test(test_case)
        results.append(result)

        if result["returncode"] == 0:
            print("✅ PASSED")
        else:
            print("❌ FAILED")
            print(f"Error: {result.get('error', 'Unknown error')}")
            if result["stdout"]:
                print("STDOUT:")
                print(result["stdout"][-500:])  # 只显示最后500字符
            if result["stderr"]:
                print("STDERR:")
                print(result["stderr"][-500:])  # 只显示最后500字符

    # 总结报告
    print("\n" + "=" * 60)
    print("修复验证总结:")
    passed = sum(1 for r in results if r["returncode"] == 0)
    total = len(results)
    print(f"通过: {passed}/{total}")

    if passed == total:
        print("🎉 所有测试都通过了！修复成功！")
    else:
        print("⚠️  仍有测试失败，需要进一步修复。")

    # 保存详细结果到文件
    with open("validation_results.txt", "w", encoding="utf-8") as f:
        f.write("修复验证详细结果\n")
        f.write("=" * 60 + "\n\n")

        for result in results:
            f.write(f"测试: {result['path']}\n")
            f.write(f"结果: {'PASSED' if result['returncode'] == 0 else 'FAILED'}\n")
            f.write(f"返回码: {result['returncode']}\n")

            if result.get("error"):
                f.write(f"错误: {result['error']}\n")

            if result["stdout"]:
                f.write("\nSTDOUT:\n")
                f.write(result["stdout"])
                f.write("\n")

            if result["stderr"]:
                f.write("\nSTDERR:\n")
                f.write(result["stderr"])
                f.write("\n")

            f.write("-" * 40 + "\n\n")

    print("\n详细结果已保存到 validation_results.txt")


if __name__ == "__main__":
    main()
