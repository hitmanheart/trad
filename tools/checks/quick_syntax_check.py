#!/usr/bin/env python3
"""快速语法检查脚本

优化策略：
1. 只检查项目核心代码目录
2. 排除第三方库和缓存目录
3. 支持增量检查（只检查修改过的文件）
4. 提供详细的错误报告
"""

import argparse
import py_compile
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

# 需要检查的核心目录
CORE_DIRS = [
    "zservices",
    "zcore",
    "zinfra",
    "share",
    "zapi",
    "zui",
]

# 排除的目录
EXCLUDE_DIRS = {
    ".mypy_cache",
    "__pycache__",
    ".git",
    "666",
    "vendor_zhconv",
    "mutants",
    ".benchmarks",
    "data_cache",
    "runtime_data",
    "test_models",
    "models",
}

def find_python_files(directories, exclude_dirs=None, modified_since=None):
    """查找Python文件"""
    exclude_dirs = exclude_dirs or set()
    python_files = []

    for directory in directories:
        dir_path = Path(directory)
        if not dir_path.exists():
            print(f"⚠️  目录不存在: {directory}")
            continue

        for py_file in dir_path.rglob("*.py"):
            # 检查是否在排除目录中
            if any(exclude_dir in py_file.parts for exclude_dir in exclude_dirs):
                continue

            # 检查修改时间
            if modified_since:
                file_mtime = datetime.fromtimestamp(py_file.stat().st_mtime)
                if file_mtime < modified_since:
                    continue

            python_files.append(py_file)

    return python_files

def check_syntax(file_path):
    """检查单个文件语法"""
    try:
        py_compile.compile(str(file_path), doraise=True)
        return True, None
    except py_compile.PyCompileError as e:
        return False, str(e)
    except Exception as e:
        return False, f"Unexpected error: {e}"

def main():
    parser = argparse.ArgumentParser(description="快速Python语法检查")
    parser.add_argument("--incremental", "-i", action="store_true",
                       help="只检查24小时内修改的文件")
    parser.add_argument("--hours", type=int, default=24,
                       help="增量检查的时间范围（小时）")
    parser.add_argument("--dirs", nargs="+", default=CORE_DIRS,
                       help="要检查的目录列表")

    args = parser.parse_args()

    print("🔍 快速语法检查开始...")
    start_time = time.time()

    # 确定检查范围
    modified_since = None
    if args.incremental:
        modified_since = datetime.now() - timedelta(hours=args.hours)
        print(f"📅 增量模式：检查 {args.hours} 小时内修改的文件")

    # 查找文件
    python_files = find_python_files(
        args.dirs,
        EXCLUDE_DIRS,
        modified_since,
    )

    if not python_files:
        print("✅ 没有找到需要检查的Python文件")
        return 0

    print(f"📁 找到 {len(python_files)} 个Python文件")

    # 检查语法
    errors = []
    success_count = 0

    for i, file_path in enumerate(python_files, 1):
        if i % 50 == 0:  # 每50个文件显示进度
            print(f"⏳ 进度: {i}/{len(python_files)}")

        success, error = check_syntax(file_path)
        if success:
            success_count += 1
        else:
            errors.append((file_path, error))

    # 输出结果
    elapsed_time = time.time() - start_time
    print(f"\n📊 检查完成 (耗时: {elapsed_time:.2f}秒)")
    print(f"✅ 成功: {success_count} 个文件")
    print(f"❌ 错误: {len(errors)} 个文件")

    if errors:
        print("\n🚨 语法错误详情:")
        for file_path, error in errors:
            print(f"  {file_path}: {error}")
        return 1
    print("\n🎉 所有文件语法检查通过!")
    return 0

if __name__ == "__main__":
    sys.exit(main())
