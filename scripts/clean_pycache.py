#!/usr/bin/env python3
"""清理__pycache__文件的脚本

该脚本用于：
1. 定期清理项目中的__pycache__目录
2. 确保Git不会意外追踪Python字节码文件
3. 维护干净的开发环境

使用方法：
    python scripts/clean_pycache.py [--dry-run] [--git-remove]
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_pycache_dirs(project_root: Path) -> list[Path]:
    """查找所有__pycache__目录"""
    pycache_dirs = []

    for root, _dirs, _files in os.walk(project_root):
        if "__pycache__" in _dirs:
            pycache_path = Path(root) / "__pycache__"
            pycache_dirs.append(pycache_path)
            # 避免递归进入__pycache__目录
            _dirs.remove("__pycache__")

    return pycache_dirs


def find_pyc_files(project_root: Path) -> list[Path]:
    """查找所有.pyc文件"""
    pyc_files = []

    for root, _dirs, files in os.walk(project_root):
        for file in files:
            if file.endswith((".pyc", ".pyo", ".pyd")):
                pyc_files.append(Path(root) / file)

    return pyc_files


def remove_pycache_dirs(pycache_dirs: list[Path], dry_run: bool = False) -> int:
    """删除__pycache__目录"""
    removed_count = 0

    for pycache_dir in pycache_dirs:
        if pycache_dir.exists():
            print(f"{'[DRY RUN] ' if dry_run else ''}删除目录: {pycache_dir}")
            if not dry_run:
                shutil.rmtree(pycache_dir)
            removed_count += 1

    return removed_count


def remove_pyc_files(pyc_files: list[Path], dry_run: bool = False) -> int:
    """删除.pyc文件"""
    removed_count = 0

    for pyc_file in pyc_files:
        if pyc_file.exists():
            print(f"{'[DRY RUN] ' if dry_run else ''}删除文件: {pyc_file}")
            if not dry_run:
                pyc_file.unlink()
            removed_count += 1

    return removed_count


def git_remove_cached(
    pycache_dirs: list[Path],
    pyc_files: list[Path],
    dry_run: bool = False,
) -> bool:
    """从Git缓存中移除文件"""
    all_paths = []

    # 添加__pycache__目录
    for pycache_dir in pycache_dirs:
        all_paths.append(str(pycache_dir))

    # 添加.pyc文件
    for pyc_file in pyc_files:
        all_paths.append(str(pyc_file))

    if not all_paths:
        return True

    try:
        # 检查这些文件是否被Git追踪
        result = subprocess.run(
            ["git", "ls-files"] + all_paths,
            check=False, capture_output=True,
            text=True,
            cwd=Path.cwd(),
        )

        tracked_files = result.stdout.strip().split("\n") if result.stdout.strip() else []

        if tracked_files:
            print(f"{'[DRY RUN] ' if dry_run else ''}发现被Git追踪的Python缓存文件:")
            for file in tracked_files:
                print(f"  - {file}")

            if not dry_run:
                # 从Git缓存中移除
                subprocess.run(
                    ["git", "rm", "-r", "--cached"] + tracked_files,
                    check=True,
                    cwd=Path.cwd(),
                )
                print("已从Git缓存中移除这些文件")

        return True

    except subprocess.CalledProcessError as e:
        print(f"Git操作失败: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="清理Python缓存文件")
    parser.add_argument("--dry-run", action="store_true", help="仅显示将要删除的文件，不实际删除")
    parser.add_argument("--git-remove", action="store_true", help="同时从Git缓存中移除这些文件")

    args = parser.parse_args()

    # 获取项目根目录
    project_root = Path(__file__).parent.parent

    print(f"扫描项目目录: {project_root}")
    print("=" * 50)

    # 查找__pycache__目录
    pycache_dirs = find_pycache_dirs(project_root)
    print(f"发现 {len(pycache_dirs)} 个__pycache__目录")

    # 查找.pyc文件
    pyc_files = find_pyc_files(project_root)
    print(f"发现 {len(pyc_files)} 个.pyc/.pyo/.pyd文件")

    if not pycache_dirs and not pyc_files:
        print("✅ 没有发现需要清理的文件")
        return 0

    print("\n清理操作:")
    print("-" * 30)

    # 删除__pycache__目录
    removed_dirs = remove_pycache_dirs(pycache_dirs, args.dry_run)

    # 删除.pyc文件
    removed_files = remove_pyc_files(pyc_files, args.dry_run)

    # Git处理
    if args.git_remove:
        print("\nGit缓存清理:")
        print("-" * 30)
        git_remove_cached(pycache_dirs, pyc_files, args.dry_run)

    print("\n" + "=" * 50)
    if args.dry_run:
        print(f"[DRY RUN] 将删除 {removed_dirs} 个目录和 {removed_files} 个文件")
    else:
        print(f"✅ 已删除 {removed_dirs} 个目录和 {removed_files} 个文件")

        if args.git_remove:
            print("✅ 已从Git缓存中移除相关文件")

    return 0


if __name__ == "__main__":
    sys.exit(main())
