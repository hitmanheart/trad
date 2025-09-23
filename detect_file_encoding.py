#!/usr/bin/env python3
import os
import sys


def detect_encoding(file_path):
    """检测文件编码"""
    try:
        # 读取文件的前几个字节来检测编码
        with open(file_path, "rb") as f:
            raw_data = f.read(10000)  # 读取前10000字节

        # 检查是否是UTF-8编码
        try:
            raw_data.decode("utf-8")
            return "utf-8"
        except UnicodeDecodeError:
            pass

        # 检查是否是GBK编码
        try:
            raw_data.decode("gbk")
            return "gbk"
        except UnicodeDecodeError:
            pass

        # 检查是否是GB2312编码
        try:
            raw_data.decode("gb2312")
            return "gb2312"
        except UnicodeDecodeError:
            pass

        # 如果都无法解码，返回binary
        return "binary (unknown)"

    except Exception as e:
        return f"Error detecting encoding: {e}"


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
