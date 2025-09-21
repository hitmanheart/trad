#!/usr/bin/env python3
"""
缺口检测测试执行器
提供便捷的测试模式,支持多种测试场景:
1. 模拟数据测试:默认
2. 集成测试:需要数据源接入
3. 性能测试
4. 全部测试项
"""

import argparse
import subprocess
import sys
from pathlib import Path


def run_pytest_command(
    test_files: list[str],
    markers: list[str] | None = None,
    verbose: bool = True,
    capture: str = "no",
) -> int:
    """
    执行pytest命令

    Args:
        test_files: 测试文件列表
        markers: pytest标记列表
        verbose: 是否显示详细输出
        capture: 输出捕获模式 ('no', 'sys', 'fd')

    Returns:
        pytest退出代码
    """
    cmd = ["python", "-m", "pytest"]

    # 添加测试文件
    cmd.extend(test_files)

    # 添加标记过滤
    if markers:
        for marker in markers:
            cmd.extend(["-m", marker])

    # 添加输出选项
    if verbose:
        cmd.append("-v")

    if capture:
        cmd.extend(["-s"] if capture == "no" else [f"--capture={capture}"])

    # 添加其他常用选项
    cmd.extend(
        [
            "--tb=short",  # 简短traceback
            "--strict-markers",  # 严格标记模式
            "--disable-warnings",  # 禁止警告
        ]
    )

    print(f"执行命令: {' '.join(cmd)}")
    print("-" * 60)

    try:
        result = subprocess.run(cmd, cwd=Path.cwd())
        return result.returncode
    except KeyboardInterrupt:
        print("\n测试被用户中断")
        return 1
    except Exception as e:
        print(f"执行测试时出错: {e}")
        return 1


def run_simulation_tests() -> int:
    """
    执行模拟数据测试

    这种测试使用模拟数据,不需要真实的数据库接入,执行效率高
    """
    print("▶ 执行模拟数据测试...")
    print("这种测试使用模拟缺口检测模块的正确性")
    print()

    test_files = ["tests/services/test_gap_detection_simulation.py"]
    return run_pytest_command(test_files)


def run_integration_tests() -> int:
    """
    执行集成测试

    这种测试需要真实的数据库接入,验证在真实环境中的功能
    """
    print("▶ 执行集成测试...")
    print("这种测试需要数据库接入,验证真实环境中的缺口检测")
    print("⚠️  请确保数据库正常运行")
    print()

    test_files = ["tests/services/test_gap_detection_integration.py"]
    markers = ["integration"]
    return run_pytest_command(test_files, markers)


def run_performance_tests() -> int:
    """
    执行性能测试

    测试大数据量下的缺口检测性能
    """
    print("⚠ 执行性能测试...")
    print("测试大数据量下的缺口检测性能")
    print("⚠️  这种测试可能需要较长时间")
    print()

    test_files = ["tests/services/test_gap_detection_integration.py"]
    markers = ["performance"]
    return run_pytest_command(test_files, markers)


def run_all_tests() -> int:
    """
    执行全部测试项

    顺序执行:模拟测试 -> 集成测试 -> 性能测试
    """
    print("▶ 执行全部测试项...")
    print("将顺序执行:模拟测试 -> 集成测试 -> 性能测试")
    print()

    # 1. 模拟测试
    print("第一步:模拟数据测试")
    result = run_simulation_tests()
    if result != 0:
        print("⚠ 模拟测试失败,停止继续测试")
        return result
    print("✅ 模拟测试通过")
    print()

    # 2. 集成测试
    print("第二步:集成测试")
    result = run_integration_tests()
    if result != 0:
        print("⚠️  集成测试失败,继续性能测试")
    else:
        print("✅ 集成测试通过")
    print()

    # 3. 性能测试
    print("第三步:性能测试")
    perf_result = run_performance_tests()
    if perf_result != 0:
        print("⚠️  性能测试失败")
    else:
        print("✅ 性能测试通过")
    print()

    # 综合
    if result == 0 and perf_result == 0:
        print("✅ 全部测试通过!")
        return 0
    else:
        print("⚠️  部分测试失败,请检查上述错误")
        return 1


def run_quick_check() -> int:
    """
    快速检查
    只执行关键的测试用例,用于快速验证
    """
    print("✅ 执行快速检查...")
    print("只执行关键的测试用例")
    print()

    test_files = [
        "tests/services/test_gap_detection_simulation.py::TestGapDetectionSimulation::test_single_day_gap_detection",
        "tests/services/test_gap_detection_simulation.py::TestGapDetectionSimulation::test_consecutive_gap_detection",
        "tests/services/test_gap_detection_simulation.py::TestGapDetectionSimulation::test_no_gaps_scenario",
    ]
    return run_pytest_command(test_files)


def check_test_environment() -> bool:
    """
    检查测试环境
    验证必要的依赖是否就绪
    """
    print("✅ 检查测试环境...")

    # 检查pytest是否可用
    try:
        result = subprocess.run(
            ["python", "-m", "pytest", "--version"], capture_output=True, text=True
        )
        if result.returncode != 0:
            print("⚠ pytest不可用")
            return False
        print(f"✅ pytest可用: {result.stdout.strip()}")
    except Exception as e:
        print(f"⚠ 检查pytest时出错: {e}")
        return False

    # 检查测试文件是否存在
    test_files = [
        "tests/services/test_gap_detection_simulation.py",
        "tests/services/test_gap_detection_integration.py",
    ]

    for test_file in test_files:
        if not Path(test_file).exists():
            print(f"⚠ 测试文件不存在: {test_file}")
            return False
        print(f"✅ 测试文件存在: {test_file}")

    # 检查核心模块
    core_modules = [
        "services.gap_analysis_service",
        "services.unified_data_status_service",
        "core.enums",
    ]

    for module in core_modules:
        try:
            __import__(module)
            print(f"✅ 模块可导入: {module}")
        except ImportError as e:
            print(f"⚠ 模块导入失败: {module} - {e}")
            return False

    print("✅ 测试环境检查通过")
    return True


def main():
    """
    主函数 - 解析命令行参数并执行相应测试
    """
    parser = argparse.ArgumentParser(
        description="缺口检测测试执行器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
测试模式说明:
  simulation  - 模拟数据测试,假设数据源
  integration - 集成测试,需要数据源接入
  performance - 性能测试,需要数据源接入
  all         - 全部测试项
  quick       - 快速检查,核心功能验证
  check       - 环境检查

示例:
  python run_gap_detection_tests.py simulation
  python run_gap_detection_tests.py integration
  python run_gap_detection_tests.py all
        """,
    )

    parser.add_argument(
        "mode",
        choices=["simulation", "integration", "performance", "all", "quick", "check"],
        default="simulation",
        nargs="",
        help="测试模式,默认为 simulation",
    )

    parser.add_argument("--verbose", "-v", action="store_true", help="显示详细输出")

    args = parser.parse_args()

    print("=" * 60)
    print("▶ 缺口检测自动化测试套件")
    print("=" * 60)
    print()

    # 环境检查
    if args.mode == "check":
        success = check_test_environment()
        return 0 if success else 1

    # 其他模式先检查环境
    if not check_test_environment():
        print("⚠ 环境检查失败,请解决上述问题")
        return 1

    print()

    # 执行相应测试
    if args.mode == "simulation":
        result = run_simulation_tests()
    elif args.mode == "integration":
        result = run_integration_tests()
    elif args.mode == "performance":
        result = run_performance_tests()
    elif args.mode == "all":
        result = run_all_tests()
    elif args.mode == "quick":
        result = run_quick_check()
    else:
        print(f"⚠ 未知的测试模式: {args.mode}")
        return 1

    print()
    print("=" * 60)
    if result == 0:
        print("✅ 测试完成!")
    else:
        print("⚠ 测试失败,请检查上述错误")
    print("=" * 60)

    return result


if __name__ == "__main__":
    sys.exit(main())
