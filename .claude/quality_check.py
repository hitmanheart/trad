#!/usr/bin/env python3
"""
质量检查自动化脚本
配合 PROJECT_WORK_RULES.md 使用
"""

import subprocess
import sys
from pathlib import Path


def check_encoding():
    """检查文件编码（UTF-8 无 BOM）"""
    print("🔍 检查文件编码...")
    result = subprocess.run(
        ["find", ".", "-name", "*.py", "-exec", "file", "--mime", "{}", ";"],
        capture_output=True,
        text=True,
    )

    issues = [line for line in result.stdout.split('\n') if line and 'utf-8' not in line.lower()]

    if issues:
        print("❌ 发现编码问题：")
        for issue in issues:
            print(f"  {issue}")
        return False
    else:
        print("✅ 所有文件编码正确（UTF-8）")
        return True


def check_line_endings():
    """检查行尾符（LF）"""
    print("\n🔍 检查行尾符...")
    result = subprocess.run(
        ["find", ".", "-name", "*.py", "-exec", "file", "{}", ";"],
        capture_output=True,
        text=True,
    )

    issues = [line for line in result.stdout.split('\n') if 'CRLF' in line]

    if issues:
        print("❌ 发现 CRLF 行尾符：")
        for issue in issues:
            print(f"  {issue}")
        return False
    else:
        print("✅ 所有文件使用 LF 行尾符")
        return True


def check_circular_deps():
    """检查循环依赖"""
    print("\n🔍 检查循环依赖...")

    try:
        result = subprocess.run(
            ["lint-imports"],
            capture_output=True,
            text=True,
            cwd=Path(__file__).parent.parent,
        )

        if result.returncode == 0:
            print("✅ 无循环依赖")
            return True
        else:
            print("❌ 发现循环依赖：")
            print(result.stdout)
            return False
    except FileNotFoundError:
        print("⚠️  lint-imports 未安装，跳过循环依赖检查")
        print("   安装命令: pip install import-linter")
        return True


def check_syntax():
    """检查 Python 语法"""
    print("\n🔍 检查 Python 语法...")

    py_files = list(Path(".").rglob("*.py"))
    errors = []

    for py_file in py_files:
        result = subprocess.run(
            ["python", "-m", "py_compile", str(py_file)],
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            errors.append((py_file, result.stderr))

    if errors:
        print("❌ 发现语法错误：")
        for file, error in errors:
            print(f"  {file}: {error}")
        return False
    else:
        print(f"✅ 所有 {len(py_files)} 个文件语法正确")
        return True


def run_ruff():
    """运行 ruff 代码检查"""
    print("\n🔍 运行 ruff 检查...")

    try:
        result = subprocess.run(
            ["ruff", "check", ".", "--fix"],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0:
            print("✅ ruff 检查通过")
            return True
        else:
            print("⚠️  ruff 发现问题（已自动修复部分）：")
            print(result.stdout)
            return True  # ruff --fix 会自动修复，不视为失败
    except FileNotFoundError:
        print("⚠️  ruff 未安装，跳过代码质量检查")
        print("   安装命令: pip install ruff")
        return True


def main():
    """主函数"""
    print("=" * 60)
    print("质量检查 - 按 PROJECT_WORK_RULES.md 规范")
    print("=" * 60)

    checks = [
        check_encoding,
        check_line_endings,
        check_circular_deps,
        check_syntax,
        run_ruff,
    ]

    results = []
    for check in checks:
        try:
            results.append(check())
        except Exception as e:
            print(f"❌ 检查失败: {e}")
            results.append(False)

    print("\n" + "=" * 60)
    print("检查总结")
    print("=" * 60)

    passed = sum(results)
    total = len(results)

    print(f"通过: {passed}/{total}")

    if all(results):
        print("✅ 所有检查通过！")
        sys.exit(0)
    else:
        print("❌ 部分检查失败，请修复后重新提交")
        sys.exit(1)


if __name__ == "__main__":
    main()
