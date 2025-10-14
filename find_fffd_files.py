#!/usr/bin/env python3
"""
查找包含U+FFFD字符的Python文件
"""

import os


def find_files_with_fffd(directory="."):
    """查找包含U+FFFD字符的文件"""
    files_with_fffd = []

    for root, dirs, files in os.walk(directory):
        # 跳过一些不需要检查的目录
        skip_dirs = [".git", "__pycache__", ".vscode", ".idea", ".qoder"]
        dirs[:] = [d for d in dirs if d not in skip_dirs]

        for file in files:
            if file.endswith(".py"):
                file_path = os.path.join(root, file)
                try:
                    with open(file_path, "rb") as f:
                        content = f.read()
                        if b"\xef\xbf\xbd" in content:  # U+FFFD的UTF-8编码
                            # 计算FFFD字符的数量
                            count = content.count(b"\xef\xbf\xbd")
                            files_with_fffd.append((file_path, count))
                except Exception as e:
                    print(f"Error reading {file_path}: {e}")

    # 按FFFD字符数量排序，从少到多
    files_with_fffd.sort(key=lambda x: x[1])
    return files_with_fffd


if __name__ == "__main__":
    files = find_files_with_fffd()
    if files:
        print("Files containing U+FFFD characters (sorted by count):")
        for file_path, count in files:
            print(f"{file_path}: {count} occurrences")
    else:
        print("No files with U+FFFD characters found.")
