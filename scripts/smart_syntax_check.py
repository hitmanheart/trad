#!/usr/bin/env python3
"""智能语法检查脚本

优化策略：
1. 文件修改时间缓存 - 只检查修改过的文件
2. 检查结果缓存 - 避免重复检查
3. 快速失败 - 遇到错误立即停止
4. 并行检查 - 多进程提升速度
"""

import argparse
import hashlib
import json
import py_compile
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

# 缓存文件路径
CACHE_FILE = Path(".syntax_check_cache.json")

# 核心目录配置
CORE_DIRS = [
    "zservices/market_env",  # 优先检查新开发的模块
    "share/contracts",
    "share/types",
    "zcore/domain",
    "zinfra/di",
    "zapi",
]

# 排除目录
EXCLUDE_DIRS = {
    ".mypy_cache", "__pycache__", ".git", "666",
    "vendor_zhconv", "mutants", ".benchmarks",
    "data_cache", "runtime_data", "test_models", "models",
}

def load_cache():
    """加载检查缓存"""
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_cache(cache_data):
    """保存检查缓存"""
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, indent=2)
    except Exception as e:
        print(f"⚠️  缓存保存失败: {e}")

def get_file_hash(file_path):
    """获取文件内容哈希"""
    try:
        with open(file_path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except Exception:
        return None

def check_file_syntax(file_info):
    """检查单个文件语法（用于多进程）"""
    file_path, file_hash = file_info
    try:
        py_compile.compile(str(file_path), doraise=True)
        return file_path, True, None, file_hash
    except py_compile.PyCompileError as e:
        return file_path, False, str(e), file_hash
    except Exception as e:
        return file_path, False, f"Unexpected error: {e}", file_hash

def find_changed_files(directories, cache_data, exclude_dirs=None):
    """查找需要检查的文件（基于修改时间和内容哈希）"""
    exclude_dirs = exclude_dirs or set()
    files_to_check = []

    for directory in directories:
        dir_path = Path(directory)
        if not dir_path.exists():
            print(f"⚠️  目录不存在: {directory}")
            continue

        for py_file in dir_path.rglob("*.py"):
            # 检查排除目录
            if any(exclude_dir in py_file.parts for exclude_dir in exclude_dirs):
                continue

            file_str = str(py_file)
            file_hash = get_file_hash(py_file)

            if not file_hash:
                continue

            # 检查缓存
            cached_info = cache_data.get(file_str, {})
            if cached_info.get("hash") == file_hash and cached_info.get("success"):
                continue  # 文件未修改且之前检查通过

            files_to_check.append((py_file, file_hash))

    return files_to_check

def main():
    parser = argparse.ArgumentParser(description="智能Python语法检查")
    parser.add_argument("--force", "-f", action="store_true",
                       help="强制检查所有文件，忽略缓存")
    parser.add_argument("--fast", action="store_true",
                       help="快速模式：只检查market_env相关文件")
    parser.add_argument("--workers", type=int, default=4,
                       help="并行工作进程数")

    args = parser.parse_args()

    print("🧠 智能语法检查开始...")
    start_time = time.time()

    # 加载缓存
    cache_data = {} if args.force else load_cache()

    # 确定检查目录
    check_dirs = CORE_DIRS
    if args.fast:
        check_dirs = ["zservices/market_env", "share/contracts", "share/types"]
        print("⚡ 快速模式：只检查核心模块")

    # 查找需要检查的文件
    files_to_check = find_changed_files(check_dirs, cache_data, EXCLUDE_DIRS)

    if not files_to_check:
        print("✅ 所有文件都已检查过且无修改")
        return 0

    print(f"📁 需要检查 {len(files_to_check)} 个文件")

    # 并行检查
    errors = []
    success_count = 0
    new_cache_data = cache_data.copy()

    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        # 提交任务
        future_to_file = {
            executor.submit(check_file_syntax, file_info): file_info[0]
            for file_info in files_to_check
        }

        # 处理结果
        for future in as_completed(future_to_file):
            file_path, success, error, file_hash = future.result()

            # 更新缓存
            new_cache_data[str(file_path)] = {
                "hash": file_hash,
                "success": success,
                "checked_at": datetime.now().isoformat(),
            }

            if success:
                success_count += 1
            else:
                errors.append((file_path, error))
                if not args.force:  # 快速失败模式
                    print(f"❌ 发现语法错误，停止检查: {file_path}")
                    break

    # 保存缓存
    save_cache(new_cache_data)

    # 输出结果
    elapsed_time = time.time() - start_time
    print(f"\n📊 检查完成 (耗时: {elapsed_time:.2f}秒)")
    print(f"✅ 成功: {success_count} 个文件")
    print(f"❌ 错误: {len(errors)} 个文件")

    if errors:
        print("\n🚨 语法错误详情:")
        for file_path, error in errors[:5]:  # 只显示前5个错误
            print(f"  {file_path}: {error}")
        if len(errors) > 5:
            print(f"  ... 还有 {len(errors) - 5} 个错误")
        return 1
    print("\n🎉 所有检查的文件语法正确!")
    return 0

if __name__ == "__main__":
    sys.exit(main())
