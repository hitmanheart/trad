#!/usr/bin/env python3
"""检查Python文件语法错误的脚本"""

import ast
import sys


def check_syntax(filename):
    try:
        with open(filename, encoding="utf-8") as f:
            content = f.read()
        ast.parse(content)
        print(f"{filename}: 语法正确")
        return True
    except SyntaxError as e:
        print(f"{filename}: 语法错误")
        print(f"  第{e.lineno}行 第{e.offset}列: {e.msg}")
        if e.text:
            print(f"  错误文本: {e.text.strip()}")
        return False
    except Exception as e:
        print(f"{filename}: 其他错误: {e}")
        return False


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("用法: python check_syntax.py <文件名>")
        sys.exit(1)

    filename = sys.argv[1]
    success = check_syntax(filename)
    sys.exit(0 if success else 1)
