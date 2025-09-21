#!/usr/bin/env python
"""
查找项目中体积大于500行的文件
排除readme、readme2、以及股票数据下载类文件
"""

import os

# 项目根目录
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 要排除的目录
EXCLUDE_DIRS = [
    ".benchmarks",
    ".git",
    ".trae",
    "_audit_out",
    "docker_data",
    "reports",
    "hpo_results",
    "models",
    ".mypy_cache",
    "__pycache__",
    "venv",
    "env",
]

# 要排除的文件名
EXCLUDE_FILENAMES = [
    "tmp_metadata.json",
    "README.md",
    "readme2.md",
    "requirements.txt",
    "requirements-dev.txt",
    "Dockerfile",
    "docker-compose.yml",
    ".gitignore",
    ".gitattributes",
    "mypy.ini",
    "pytest.ini",
    "pytest.safe.ini",
    "pyproject.toml",
    "run_test.sh",
    "fix_data_loader.py",
    "delete_stock_data.py",
    "download_monitor.py",
    "check_real_data.py",
    "check_metadata.py",
    "check_csv_format.py",
    "create_snapshot.py",
    "run_specific_test.py",
    "run_tests_to_file.py",
    "setup_auto_check.py",
    "simple_test.py",
    "simple_type_test.py",
]

# 要排除的文件扩展名
EXCLUDE_EXTENSIONS = [
    ".json",
    ".yml",
    ".yaml",
    ".md",
    ".txt",
    ".example",
    ".sh",
    ".png",
    ".zip",
]

# 要排除的内容类型，例如下载器、股票数据下载等
EXCLUDE_CONTENT_PATTERNS = [
    "download_stock_data",
    "stock_downloader",
    "数据下载器",
    "统计类",
    "cache_manager",
]


def is_excluded(file_path, file_name):
    """判断文件是否应该被排除"""
    # 检查文件路径是否包含在排除的目录中
    for exclude_dir in EXCLUDE_DIRS:
        if f"{os.sep}{exclude_dir}{os.sep}" in file_path or file_path.endswith(
            f"{os.sep}{exclude_dir}"
        ):
            return True

    # 检查文件名是否在排除名单中
    if file_name in EXCLUDE_FILENAMES:
        return True

    # 检查文件扩展名是否在排除名单中
    _, ext = os.path.splitext(file_name)
    if ext in EXCLUDE_EXTENSIONS:
        return True

    return False


def check_file_content(file_path):
    """检查文件内容是否包含应该排除的模式"""
    try:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()
            for pattern in EXCLUDE_CONTENT_PATTERNS:
                if pattern in content:
                    return True
    except Exception:
        # 如果文件无法读取，可能是二进制文件，则排除
        return True
    return False


def find_large_files(root_dir, min_lines=500):
    """查找大文件"""
    large_files = []
    for dirpath, _, filenames in os.walk(root_dir):
        for filename in filenames:
            file_path = os.path.join(dirpath, filename)

            # 排除应于路径和名称的过滤
            if is_excluded(file_path, filename):
                continue

            # 排除应于文件内容的过滤
            if check_file_content(file_path):
                continue

            try:
                with open(file_path, encoding="utf-8") as f:
                    lines = sum(1 for _ in f)

                if lines > min_lines:
                    large_files.append((file_path, lines))
            except UnicodeDecodeError:
                # 当无法解码的文件
                continue
            except Exception as e:
                print(f"Could not process file {file_path}: {e}")

    return large_files


if __name__ == "__main__":
    print(f"Searching for files with more than 500 lines in {ROOT_DIR}...")

    # 排除脚本本身
    EXCLUDE_FILENAMES.append("find_large_files.py")

    large_files_list = find_large_files(ROOT_DIR)

    if large_files_list:
        print("\nFound large files:")
        # 排序，行数多的在前
        large_files_list.sort(key=lambda x: x[1], reverse=True)
        for file, line_count in large_files_list:
            # 计算相对路径
            relative_path = os.path.relpath(file, ROOT_DIR)
            print(f" - {relative_path}: {line_count} lines")
    else:
        print("No large files found.")
