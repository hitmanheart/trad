#!/usr/bin/env python3
"""检查Python文件中三引号的配对情况"""

def check_triple_quotes(filename):
    with open(filename, encoding="utf-8") as f:
        content = f.read()

    count = content.count('"""')
    print(f"Total triple quotes in {filename}: {count}")

    if count % 2 != 0:
        print("ERROR: Unmatched triple quotes!")
        lines = content.split("\n")
        for i, line in enumerate(lines, 1):
            if '"""' in line:
                print(f"Line {i}: {line.strip()}")
        return False
    print("Triple quotes are properly matched")
    return True

if __name__ == "__main__":
    check_triple_quotes("zservices/backtest/engine/backtest_engine.py")
