#!/usr/bin/env python3
"""只读 UTF-8 编码检查（pre-commit / CI 可用）

目标：
- 不依赖项目内部模块（避免在最小环境/CI 中 import 失败）
- 仅做检查，不做自动修复（避免改动超出预期）

检查规则：
1) 文件必须可用 UTF-8 解码
2) 文件不得包含 UTF-8 BOM（EF BB BF）
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _check_one(path: Path) -> list[str]:
    issues: list[str] = []

    if not path.exists():
        return issues
    if not path.is_file():
        return issues

    try:
        data = path.read_bytes()
    except OSError as exc:
        return [f"{path}: 无法读取文件 ({exc})"]

    if not data:
        return issues

    if data.startswith(b"\xef\xbb\xbf"):
        issues.append(f"{path}: 包含 UTF-8 BOM，请以 UTF-8（无 BOM）保存")

    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        # 给出可定位的信息，便于快速修复
        b = exc.object[exc.start : exc.start + 4]
        issues.append(f"{path}: 非 UTF-8 编码（offset={exc.start}, bytes={b!r}）")

    return issues


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify files are UTF-8 without BOM (read-only)")
    parser.add_argument("filenames", nargs="*", help="Files to validate.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])

    all_issues: list[str] = []
    for name in args.filenames:
        all_issues.extend(_check_one(Path(name)))

    if all_issues:
        for msg in all_issues:
            print(msg, file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
