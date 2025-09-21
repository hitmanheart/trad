#!/usr/bin/env python3
"""
修复B007错误：未使用的循环变量
将未使用的循环变量前缀添加下划线
"""

import re
from pathlib import Path


def fix_b007_errors():
    """修复B007错误：未使用的循环变量"""

    # 需要修复的文件列表，根据Ruff报告
    files_to_fix = [
        "tests/services/test_data_type_specific_handler.py",
        "tests/services/test_gap_analysis_performance.py",
        "tests/services/test_gap_detection_integration.py",
        "tests/test_index_list_cache.py",
        "tests/unit/core/di/test_bootstrap.py",
    ]

    # 匹配模式
    patterns = [
        # for循环模式
        re.compile(r"^\s*for\s+(\w+)\s*,\s*(\w+)\s+in\s+.*:$"),
        re.compile(r"^\s*for\s+(\w+)\s+in\s+.*:$"),
        # while循环模式
        re.compile(r"^\s*while\s+(\w+)\s+.*:$"),
    ]

    fixed_count = 0

    for file_path in files_to_fix:
        full_path = Path(file_path)
        if not full_path.exists():
            print(f"警告：文件不存在 {file_path}")
            continue

        print(f"处理文件: {file_path}")

        # 读取文件内容
        with open(full_path, encoding="utf-8") as f:
            lines = f.readlines()

        # 检查是否修改
        modified = False
        for i, line in enumerate(lines):
            for pattern in patterns:
                match = pattern.match(line)
                if match:
                    # 获取循环变量
                    loop_vars = match.groups()
                    if len(loop_vars) == 2:
                        # for var1, var2 in ... 模式
                        var1, var2 = loop_vars
                        # 检查变量是否在循环体中被使用
                        if not is_variable_used(lines, i, var1):
                            # 如果未使用，添加下划线前缀
                            new_line = line.replace(f"{var1}, {var2}", f"_{var1}, {var2}")
                            lines[i] = new_line
                            modified = True
                            fixed_count += 1
                            print(f"  第{i + 1}行 {var1} -> _{var1}")
                    elif len(loop_vars) == 1:
                        # for var in ... 或while var 模式
                        var = loop_vars[0]
                        if not is_variable_used(lines, i, var):
                            # 如果未使用，添加下划线前缀
                            new_line = line.replace(f"{var} ", f"_{var} ")
                            lines[i] = new_line
                            modified = True
                            fixed_count += 1
                            print(f"  第{i + 1}行 {var} -> _{var}")

        # 如果文件被修改，则保存
        if modified:
            with open(full_path, "w", encoding="utf-8") as f:
                f.writelines(lines)
            print("  文件已更新")

    print(f"\n总共修复了 {fixed_count} 个B007错误")


def is_variable_used(lines, start_line, variable_name):
    """
    检查变量在循环中是否被使用
    """
    # 获取循环体的缩进级别
    indent_level = get_indent_level(lines[start_line])

    for i in range(start_line + 1, len(lines)):
        current_indent = get_indent_level(lines[i])

        # 如果缩进级别小于等于循环体，则说明循环结束
        if current_indent <= indent_level:
            break

        # 检查变量是否被使用
        if re.search(rf"\b{variable_name}\b", lines[i]):
            return True

    return False


def get_indent_level(line):
    "计算缩进级别"
    return len(line) - len(line.lstrip())


if __name__ == "__main__":
    fix_b007_errors()
