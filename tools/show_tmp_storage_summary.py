#!/usr/bin/env python3
"""
文件路径：tools/show_tmp_storage_summary.py
文件名：show_tmp_storage_summary.py
文件职责：
- 读取容器本地 `/tmp` 的占盘概况；
- 按一级/二级目录输出大小与文件数，帮助快速判断哪类临时业务正在吃快层空间；
- 只读展示，不修改任何训练、交易、缓存产物。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

JsonDict = dict[str, object]


def _resolve_tmp_root(explicit_path: str | None) -> Path:
    if explicit_path:
        return Path(str(explicit_path)).expanduser()
    return Path("/tmp")


def _walk_size_and_files(path: Path) -> tuple[int, int]:
    total_bytes = 0
    total_files = 0
    try:
        if path.is_file():
            return int(path.stat().st_size), 1
        for item in path.rglob("*"):
            try:
                if item.is_file():
                    total_bytes += int(item.stat().st_size)
                    total_files += 1
            except OSError:
                continue
    except OSError:
        return 0, 0
    return int(total_bytes), int(total_files)


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0


def _as_float(value: object) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


def _format_bytes(size_bytes: object) -> str:
    value = _as_float(size_bytes)
    units = ["B", "KB", "MB", "GB", "TB"]
    unit_index = 0
    while value >= 1024.0 and unit_index < len(units) - 1:
        value /= 1024.0
        unit_index += 1
    return f"{value:.2f}{units[unit_index]}"


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _collect_rows(tmp_root: Path, *, max_depth: int) -> list[JsonDict]:
    rows: list[JsonDict] = []
    if not tmp_root.exists() or not tmp_root.is_dir():
        return rows
    try:
        first_level = sorted([item for item in tmp_root.iterdir() if item.is_dir()], key=lambda p: p.name)
    except OSError:
        return rows
    for item in first_level:
        size_bytes, file_count = _walk_size_and_files(item)
        rows.append(
            {
                "depth": 1,
                "path": str(item.as_posix()),
                "name": item.name,
                "size_bytes": int(size_bytes),
                "file_count": int(file_count),
            }
        )
        if max_depth < 2:
            continue
        try:
            second_level = sorted([child for child in item.iterdir() if child.is_dir()], key=lambda p: p.name)
        except OSError:
            continue
        for child in second_level:
            child_bytes, child_files = _walk_size_and_files(child)
            rows.append(
                {
                    "depth": 2,
                    "path": str(child.as_posix()),
                    "name": child.name,
                    "size_bytes": int(child_bytes),
                    "file_count": int(child_files),
                }
            )
    rows.sort(key=lambda row: (_as_int(row.get("depth")), -_as_int(row.get("size_bytes")), str(row.get("path") or "")))
    return rows


def _build_payload(tmp_root: Path, *, max_depth: int) -> JsonDict:
    rows = _collect_rows(tmp_root, max_depth=max_depth)
    total_bytes = sum(_as_int(row.get("size_bytes")) for row in rows if _as_int(row.get("depth")) == 1)
    total_files = sum(_as_int(row.get("file_count")) for row in rows if _as_int(row.get("depth")) == 1)
    return {
        "facts_only": True,
        "tmp_root": str(tmp_root.as_posix()),
        "summary": {
            "dir_count_level1": int(sum(1 for row in rows if _as_int(row.get("depth")) == 1)),
            "total_size_bytes_level1": int(total_bytes),
            "total_file_count_level1": int(total_files),
        },
        "rows": rows,
    }


def _print_text(payload: JsonDict) -> None:
    print(f"tmp_root: {str(payload.get('tmp_root') or '')}")
    summary = _as_dict(payload.get("summary"))
    print(
        "tmp_summary:"
        f" level1_dirs={_as_int(summary.get('dir_count_level1'))}"
        f" total_size={_format_bytes(summary.get('total_size_bytes_level1') or 0)}"
        f" total_files={_as_int(summary.get('total_file_count_level1'))}"
    )
    rows = payload.get("rows")
    if not isinstance(rows, list):
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        depth = _as_int(row.get("depth"))
        indent = "  " if depth == 2 else ""
        print(
            f"{indent}tmp[{str(row.get('name') or '')}]:"
            f" path={str(row.get('path') or '')}"
            f" size={_format_bytes(row.get('size_bytes') or 0)}"
            f" files={_as_int(row.get('file_count'))}"
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmp-root", default=None, help="默认 /tmp")
    ap.add_argument("--max-depth", type=int, default=2, help="默认输出到二级目录")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    payload = _build_payload(_resolve_tmp_root(args.tmp_root), max_depth=max(1, int(args.max_depth)))
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_text(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
