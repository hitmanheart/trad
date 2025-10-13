#!/usr/bin/env python3
import os
import sys


def detect_encoding(file_path):
    """检测文件编码 - 仅支持UTF-8检查"""
    try:
        # 读取文件的前几个字节来检测编码
        with open(file_path, "rb") as f:
            raw_data = f.read(10000)  # 读取前10000字节

        # 严格检查是否是UTF-8编码
        try:
            raw_data.decode("utf-8")
            return "utf-8"
        except UnicodeDecodeError as e:
            return f"非UTF-8编码，错误: {e}"

    except Exception as e:
        return f"检测编码时出错: {e}"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python detect_file_encoding.py <file_path>")
        sys.exit(1)

    file_path = sys.argv[1]
    if not os.path.exists(file_path):
        print(f"File not found: {file_path}")
        sys.exit(1)

    encoding = detect_encoding(file_path)
    print(f"File: {file_path}")
    print(f"Detected encoding: {encoding}")
