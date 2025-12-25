#!/usr/bin/env python3
"""查找文件中所有三引号的位置"""

import sys


def find_triple_quotes(filename):
    """查找文件中所有三引号的位置"""
    try:
        with open(filename, encoding="utf-8") as f:
            lines = f.readlines()

        triple_quotes = []
        for i, line in enumerate(lines, 1):
            if '"""' in line:
                # 找到所有三引号的位置
                pos = 0
                while True:
                    pos = line.find('"""', pos)
                    if pos == -1:
                        break
                    triple_quotes.append((i, pos + 1, line.strip()))
                    pos += 3
        print(f"在文件 {filename} 中找到 {len(triple_quotes)} 个三引号:")
        for line_num, col_num, line_content in triple_quotes:
            print(f"第 {line_num} 行, 第 {col_num} 列: {line_content}")
        # 检查三引号是否成对出现
        if len(triple_quotes) % 2 != 0:
            print(f"\n警告: 三引号数量为奇数 ({len(triple_quotes)}),可能存在未闭合的三引号字符!")
            print("最后一个三引号位置:")
            last_quote = triple_quotes[-1]
            print(f"第 {last_quote[0]} 行, 第 {last_quote[1]} 列: {last_quote[2]}")
        else:
            print(f"\n三引号数量为偶数 ({len(triple_quotes)}),看起来是成对的.")
    except Exception as e:
        print(f"错误: {e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("用法: python find_quotes.py <filename>")
        sys.exit(1)
    find_triple_quotes(sys.argv[1])
