#!/usr/bin/env python3
"""
扫描仓库内超过阈值行数的 Python 源文件。
在 Docker 容器内运行：
docker compose exec app python scripts/scan_large_py.py

默认规则：
- 起始根目录：/app
- 仅统计 .py 文件
- 排除以下目录（前缀匹配）：
  /app/tests, /app/reports, /app/docker_data, /app/data, /app/hpo_results,
  /app/_audit_out, /app/models/news_weights, /app/.venv, /app/venv,
  /app/.git, /app/build, /app/dist, /app/.pytest_cache, /app/.mypy_cache,
  /app/reports/coverage/html
- 阈值行数：> 500
- 输出格式："<lines>\t<path>"，path 为相对 /app 的 POSIX 风格路径
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable

# --- 配置 ---
ROOT_DIR = "/app"
THRESHOLD = 500
EXCLUDED_DIRS: tuple[str, ...] = (
    "/app/tests",
    "/app/reports",
    "/app/docker_data",
    "/app/data",
    "/app/hpo_results",
    "/app/_audit_out",
    "/app/models/news_weights",
    "/app/.venv",
    "/app/venv",
    "/app/.git",
    "/app/build",
    "/app/dist",
    "/app/.pytest_cache",
    "/app/.mypy_cache",
    "/app/reports/coverage/html",
)


def should_skip_dir(abs_dir: str) -> bool:
    """判断目录是否应被跳过"""
    return any(abs_dir.startswith(excluded) for excluded in EXCLUDED_DIRS)


def iter_python_files(root: str) -> Iterable[str]:
    """递归遍历并过滤出 Python 文件，同时进行目录剪枝"""
    for cur_root, dirs, files in os.walk(root, topdown=True):
        # 剪枝：原地修改 dirs 列表可以阻止 os.walk 进入这些目录
        dirs[:] = [d for d in dirs if not should_skip_dir(os.path.join(cur_root, d))]

        for f in files:
            if f.endswith(".py"):
                yield os.path.join(cur_root, f)


def safe_count_lines(path: str) -> int:
    """安全地计算文件行数，出错时返回 -1"""
    try:
        with open(path, "rb") as fh:
            # 逐行读取计数，避免将大文件一次性读入内存
            return sum(1 for _ in fh)
    except Exception as e:
        print(f"Error counting lines in {path}: {e}", file=sys.stderr)
        return -1


def main() -> int:
    """主函数"""
    results: list[tuple[int, str]] = []

    for abs_path in iter_python_files(ROOT_DIR):
        n_lines = safe_count_lines(abs_path)
        if n_lines > THRESHOLD:
            # 转换为相对 POSIX 路径
            rel_path = os.path.relpath(abs_path, ROOT_DIR)
            posix_path = rel_path.replace("\\", "/")
            results.append((n_lines, posix_path))

    # 按行数降序排序
    results.sort(key=lambda x: x[0], reverse=True)

    # 输出
    for n, rel in results:
        print(f"{n}\t{rel}")

    # 退出码：找到则0；未找到也返回0，但打印提示
    if not results:
        print(f"No Python files over threshold {THRESHOLD} lines found.", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
