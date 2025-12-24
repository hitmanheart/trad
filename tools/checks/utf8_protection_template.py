#!/usr/bin/env python3
"""
文件操作编码保护模板
"""

from pathlib import Path


def safe_read_file(file_path: str | Path, encoding: str = 'utf-8') -> str:
    """安全读取文件"""
    with open(file_path, encoding=encoding) as f:
        return f.read()


def safe_write_file(file_path: str | Path, content: str,
                   encoding: str = 'utf-8', newline: str = '') -> None:
    """安全写入文件，保持原始行尾"""
    with open(file_path, 'w', encoding=encoding, newline=newline) as f:
        f.write(content)


def safe_append_file(file_path: str | Path, content: str,
                    encoding: str = 'utf-8', newline: str = '') -> None:
    """安全追加文件"""
    with open(file_path, 'a', encoding=encoding, newline=newline) as f:
        f.write(content)


# 使用示例:
if __name__ == "__main__":
    # 正确的文件操作方式
    content = safe_read_file("example.py")
    safe_write_file("output.py", content)

    print("✅ 文件操作完成，编码安全")
