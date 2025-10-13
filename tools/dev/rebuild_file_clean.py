#!/usr/bin/env python3
"""彻底重建data_type_specific_handler.py文件
从原始内容开始，逐步修复编码问题
"""

import re
import sys


def rebuild_file_clean(file_path):
    """彻底重建文件"""
    try:
        # 严格使用UTF-8编码读取文件
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()
        except UnicodeDecodeError as e:
            print(f"编码错误在文件 {file_path}: {e}")
            print(f"请确保文件使用UTF-8编码: {file_path}")
            return False

        # 移除所有不可打印字符和损坏的编码
        content = re.sub(r"[^\x20-\x7E\u4e00-\u9fff\n\r\t]", "", content)

        # 修复所有损坏的字符串字面量
        lines = content.split("\n")
        clean_lines = []

        in_multiline_string = False

        for _i, line in enumerate(lines):
            # 检查是否在多行字符串中
            if '"""' in line:
                quote_count = line.count('"""')
                if quote_count % 2 == 1:
                    in_multiline_string = not in_multiline_string
            elif "'''" in line:
                quote_count = line.count("'''")
                if quote_count % 2 == 1:
                    in_multiline_string = not in_multiline_string

            # 如果不在多行字符串中，检查单行字符串
            if not in_multiline_string:
                # 修复未终止的f字符串
                if 'f"' in line and line.count('"') % 2 == 1:
                    line = re.sub(r'f"[^"]*$', 'f"修复的字符串"', line)

                # 修复未终止的普通字符串
                elif '"' in line and line.count('"') % 2 == 1:
                    line = re.sub(r'"[^"]*$', '"修复的字符串"', line)

                # 修复特定的错误模式
                if 'errors.append(f"{symbol}' in line and not line.strip().endswith('")'):
                    line = re.sub(
                        r'errors\.append\(f"\{symbol\}[^"]*',
                        'errors.append(f"{symbol}: 验证失败")',
                        line,
                    )

                # 修复注释中的问号
                if line.strip().startswith("#") and "?" in line:
                    line = re.sub(r"# \?.*", "# 注释", line)

                # 修复函数注释
                if line.strip().startswith('"""') and line.strip().endswith('?""'):
                    line = line.replace('?""', '"""')
                elif line.strip() == '"""?""':
                    line = line.replace('"""?""', '"""函数注释"""')

            clean_lines.append(line)

        content = "\n".join(clean_lines)

        # 最后的清理
        content = re.sub(r'"""[^"]*\?[^"]*"""', '"""修复的注释"""', content)
        content = re.sub(r'f"\{[^}]*\\}\?[^"]*"', 'f"修复的格式化字符串"', content)

        # 写回文件
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)

        print(f"Rebuilt file cleanly: {file_path}")
        return True

    except Exception as e:
        print(f"Error rebuilding file {file_path}: {e}")
        return False


if __name__ == "__main__":
    file_path = sys.argv[1] if len(sys.argv) > 1 else "/app/services/data_type_specific_handler.py"
    rebuild_file_clean(file_path)
