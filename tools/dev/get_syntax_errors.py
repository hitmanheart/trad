#!/usr/bin/env python3
"""获取语法错误文件清单的脚本"""

import os
import py_compile
import re


def get_syntax_errors():
    """获取所有语法错误文件的详细信息"""
    errors = []

    for root, dirs, files in os.walk("."):
        # 跳过一些不需要检查的目录
        dirs[:] = [
            d for d in dirs if not d.startswith(".") and d not in ["__pycache__", "node_modules"]
        ]

        for file in files:
            if file.endswith(".py"):
                filepath = os.path.join(root, file)
                try:
                    py_compile.compile(filepath, doraise=True)
                except py_compile.PyCompileError as e:
                    errors.append((filepath, str(e)))
                except Exception as e:
                    errors.append((filepath, str(e)))

    return errors


def categorize_errors(errors):
    """将错误按复杂度分类"""
    simple_errors = []  # 简单修复：单行字符串、字符问题
    medium_errors = []  # 中等修复：三引号、括号匹配等
    complex_errors = []  # 复杂修复：需要深入分析的问题

    for filepath, error in errors:
        error_lower = error.lower()

        # 简单修复：单行字符串不闭合、无效字符
        if any(
            x in error_lower
            for x in [
                "unterminated string literal",
                "invalid character '、'",
                "invalid character '。'",
                "invalid character '…'",
                "invalid character '，'",
            ]
        ):
            # 提取行号
            line_match = re.search(r"line (\d+)", error)
            line_num = line_match.group(1) if line_match else "unknown"
            simple_errors.append((filepath, error, line_num))

        # 中等修复：三引号字符串、括号匹配
        elif any(
            x in error_lower
            for x in [
                "unterminated triple-quoted",
                "unmatched ')'",
            ]
        ):
            medium_errors.append((filepath, error))

        # 复杂修复：其他问题
        else:
            complex_errors.append((filepath, error))

    return simple_errors, medium_errors, complex_errors


def main():
    print("正在扫描语法错误...")
    errors = get_syntax_errors()
    simple_errors, medium_errors, complex_errors = categorize_errors(errors)

    print(f"\n总计发现 {len(errors)} 个语法错误文件")
    print(f"- 简单修复: {len(simple_errors)} 个")
    print(f"- 中等修复: {len(medium_errors)} 个")
    print(f"- 复杂修复: {len(complex_errors)} 个")

    print("\n" + "=" * 80)
    print("简单修复任务清单 (单行字符串/字符问题)")
    print("=" * 80)

    for i, (filepath, error, line_num) in enumerate(simple_errors[:15], 1):
        # 提取错误类型
        if "invalid character" in error:
            char_match = re.search(r"invalid character '(.+?)'", error)
            char = char_match.group(1) if char_match else "unknown"
            error_type = f"无效字符 '{char}'"
        elif "unterminated string literal" in error:
            error_type = "字符串未闭合"
        else:
            error_type = "其他字符问题"

        print(f"{i:2d}. 文件: {filepath}")
        print(f"    行号: {line_num}")
        print(f"    问题: {error_type}")
        print("    修复: 替换无效字符或闭合字符串")
        print()

    print("=" * 80)
    print("中等修复任务清单 (三引号/括号匹配问题)")
    print("=" * 80)

    for i, (filepath, error) in enumerate(medium_errors[:10], 1):
        if "unterminated triple-quoted" in error:
            error_type = "三引号字符串未闭合"
            fix_hint = "找到并闭合三引号字符串"
        elif "unmatched" in error:
            error_type = "括号不匹配"
            fix_hint = "检查并修复括号匹配"
        else:
            error_type = "其他结构问题"
            fix_hint = "需要分析具体问题"

        print(f"{i:2d}. 文件: {filepath}")
        print(f"    问题: {error_type}")
        print(f"    修复: {fix_hint}")
        print()


if __name__ == "__main__":
    main()
