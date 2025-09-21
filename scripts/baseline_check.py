#!/usr/bin/env python3
"""
基线校验脚本
在容器内执行 ruff 与 pytest,确保当前为绿
用于重构前的基线确认
"""

import subprocess
import sys


def run_command(cmd: str, description: str) -> tuple[bool, str]:
    """执行命令并返回结果"""
    print(f"🔍 {description}...")
    try:
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=300,  # 5分钟超时
        )
        return result.returncode == 0, result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        return False, "命令执行超时"
    except Exception as e:
        return False, f"执行失败: {e}"


def check_ruff() -> tuple[bool, int, str]:
    """检查 ruff 代码质量"""
    success, output = run_command(
        "ruff check --select E,F,B,I,UP --output-format=concise", "Ruff 代码质量检查"
    )

    if success:
        return True, 0, "✅ Ruff 检查通过"

    # 统计错误数量
    error_count = len([line for line in output.split("\n") if line.strip()])
    return False, error_count, output


def check_pytest() -> tuple[bool, str]:
    """检查 pytest 测试"""
    # 先检查是否有可收集的测试
    success, output = run_command("pytest --collect-only -q", "收集测试用例")

    if not success:
        return False, f"测试收集失败:\n{output}"

    # 执行测试(限制失败数量和时间)
    success, output = run_command("pytest -q --tb=short --maxfail=10 --timeout=60", "执行测试用例")

    return success, output


def main():
    """主函数"""
    print("🎯 基线校验开始")
    print("=" * 50)

    all_passed = True

    # 1. Ruff 检查
    ruff_passed, error_count, ruff_output = check_ruff()
    if ruff_passed:
        print("✅ Ruff 检查: 通过")
    else:
        print(f"❌ Ruff 检查: 发现 {error_count} 个问题")
        if error_count <= 20:  # 少量错误时显示详情
            print("详细信息:")
            print(ruff_output[:1000])  # 限制输出长度
        all_passed = False

    print()

    # 2. Pytest 检查
    pytest_passed, pytest_output = check_pytest()
    if pytest_passed:
        print("✅ Pytest 检查: 通过")
    else:
        print("❌ Pytest 检查: 失败")
        print("详细信息:")
        print(pytest_output[:1500])  # 限制输出长度
        all_passed = False

    print()
    print("=" * 50)

    if all_passed:
        print("🎉 基线校验通过,可以开始重构")
        return 0
    else:
        print("⚠️  基线校验未通过,建议先修复问题再重构")
        print("\n💡 修复建议:")
        if not ruff_passed:
            print("  - 运行 'ruff check --fix' 自动修复部分问题")
            print("  - 手动修复剩余的代码质量问题")
        if not pytest_passed:
            print("  - 检查测试环境和依赖")
            print("  - 修复失败的测试用例")

        print("\n🔄 修复后重新运行: python scripts/baseline_check.py")
        return 1


if __name__ == "__main__":
    sys.exit(main())
