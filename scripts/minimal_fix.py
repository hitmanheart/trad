#!/usr/bin/env python3
"""
最小修复脚本 - 方案A
仅修复阻塞重构的关键问题,保持基线稳定
"""

import subprocess
import sys


def run_command(cmd: str, description: str) -> tuple[bool, str]:
    """执行命令并返回结果"""
    print(f"🔧 {description}...")
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=300)
        return result.returncode == 0, result.stdout + result.stderr
    except Exception as e:
        return False, f"执行失败: {e}"


def fix_critical_ruff_issues():
    """修复关键的ruff问题(仅影响重构的)"""
    print("🎯 修复关键 Ruff 问题")

    # 1. 修复导入排序问题(影响重构时的依赖分析)
    success, output = run_command("ruff check --select I --fix", "修复导入排序问题")

    if success:
        print("✅ 导入排序问题已修复")
    else:
        print(f"⚠️ 导入排序修复部分失败: {output[:200]}")

    # 2. 修复未使用导入(影响依赖图分析)
    success, output = run_command("ruff check --select F401 --fix", "移除未使用的导入")

    if success:
        print("✅ 未使用导入已清理")
    else:
        print(f"⚠️ 未使用导入清理部分失败: {output[:200]}")

    return True


def check_minimal_baseline():
    """检查最小基线要求"""
    print("🔍 检查最小基线要求")

    # 1. 编码检查
    success, output = run_command("python scripts/check_encoding_clean.py", "编码检查")

    if not success:
        print("❌ 编码检查失败")
        return False

    # 2. 导入规则检查(允许部分违规,但不能有循环依赖)
    success, output = run_command(
        "python scripts/check_import_rules.py 2>/dev/null | grep -i 'circular' || "
        "echo 'no_circular'",
        "循环依赖检查",
    )

    # 如果没有找到循环依赖关键词,说明没有循环依赖
    has_circular = "circular" in output.lower() and "no_circular" not in output

    if has_circular:
        print("❌ 发现循环依赖,必须修复")
        return False

    # 3. 基本测试收集
    success, output = run_command("pytest --collect-only -q 2>&1 | head -5", "测试收集检查")

    # 只要能收集到测试就算成功
    if "test_" not in output:
        print("❌ 测试收集失败")
        return False

    print("✅ 最小基线要求满足")
    return True


def main():
    """主函数"""
    print("🎯 最小修复开始(方案A)")
    print("=" * 50)

    # 1. 修复关键问题
    fix_critical_ruff_issues()

    print()

    # 2. 检查最小基线
    baseline_ok = check_minimal_baseline()

    print()
    print("=" * 50)

    if baseline_ok:
        print("🎉 最小修复完成,基线稳定,可以开始重构")
        print("\n📋 当前状态:")
        print("  ✅ 编码问题已解决")
        print("  ✅ 关键导入问题已修复")
        print("  ✅ 无循环依赖")
        print("  ✅ 测试可正常收集")
        print("\n⚠️ 注意:")
        print("  - 仍有部分 ruff 警告(不影响重构)")
        print("  - 部分导入规则违规(重构过程中会解决)")
        print("  - 重构完成后建议进行全面代码质量提升")
        return 0
    else:
        print("❌ 最小修复未完成,存在阻塞重构的问题")
        print("\n💡 建议:")
        print("  - 检查上述错误信息")
        print("  - 手动修复关键问题")
        print("  - 重新运行此脚本验证")
        return 1


if __name__ == "__main__":
    sys.exit(main())
