#!/usr/bin/env python3
"""
文件路径：tools/cleanup_tmp_storage.py
文件名：cleanup_tmp_storage.py
文件职责：
- 按白名单目录对 `/tmp` 下的临时缓存做轻量清理；
- 默认 dry-run，只在显式 `--apply` 时删除；
- 只清理明确可重建的业务目录，不碰正式结果与未知目录。
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from typing import Any

DEFAULT_ALLOWED_DIRS: tuple[str, ...] = (
    "selector_quality_repair",
    "rl_training_prepared",
    "sector_feature_provider_cache",
    "position_sizing_mode_offline_compare",
    "max_position_size_offline_compare",
    "exit_policy_offline_compare",
    "pytest-of-root",
)
PROTECTED_DIRECT_FILE_MARKERS: tuple[str, ...] = (
    "__exception__",
    "__rl_training_batch__",
    "__rl_reward_regression__",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _walk_size(path: Path) -> int:
    total = 0
    try:
        for item in path.rglob("*"):
            try:
                if item.is_file():
                    total += int(item.stat().st_size)
            except OSError:
                continue
    except OSError:
        return 0
    return int(total)


def _walk_latest_mtime_ns(path: Path) -> int:
    latest = 0
    try:
        latest = int(path.stat().st_mtime_ns)
    except OSError:
        latest = 0
    try:
        for item in path.rglob("*"):
            try:
                item_mtime_ns = int(item.stat().st_mtime_ns)
            except OSError:
                continue
            if item_mtime_ns > latest:
                latest = item_mtime_ns
    except OSError:
        return latest
    return int(latest)


def _safe_rmtree(path: Path) -> None:
    def _onerror(
        func: Any,
        p: str,
        exc_info: tuple[type[BaseException], BaseException, TracebackType | None],
    ) -> None:
        try:
            Path(p).chmod(0o666)
        except OSError:
            pass
        func(p)

    shutil.rmtree(path, onerror=_onerror)


def _collect_candidates(
    *,
    tmp_root: Path,
    allowed_dirs: set[str],
    keep_last_per_dir: int,
    allow_direct_files: bool = False,
    file_retention_days: int = 90,
) -> dict[str, list[dict[str, Any]]]:
    by_dir: dict[str, list[dict[str, Any]]] = {}
    if not tmp_root.exists() or not tmp_root.is_dir():
        return by_dir
    for name in sorted(allowed_dirs):
        root = tmp_root / name
        if not root.exists() or not root.is_dir():
            continue
        rows: list[dict[str, Any]] = []
        try:
            recency_by_child = {
                item: _walk_latest_mtime_ns(item)
                for item in root.iterdir()
                if item.is_dir()
            }
            children = sorted(
                list(recency_by_child.keys()),
                key=lambda p: (int(recency_by_child.get(p) or 0), str(p.name)),
                reverse=True,
            )
        except OSError:
            continue
        for idx, child in enumerate(children):
            try:
                child_stat = child.stat()
            except OSError:
                continue
            latest_mtime_ns = int(recency_by_child.get(child) or int(child_stat.st_mtime_ns))
            rows.append(
                {
                    "kind": "directory",
                    "path": str(child.as_posix()),
                    "mtime_utc": datetime.fromtimestamp(child_stat.st_mtime, tz=timezone.utc).isoformat(),
                    "mtime_ns": int(child_stat.st_mtime_ns),
                    "latest_mtime_ns": latest_mtime_ns,
                    "size_bytes": _walk_size(child),
                    "keep": bool(idx < max(0, int(keep_last_per_dir))),
                }
            )
        if allow_direct_files:
            try:
                direct_files = [item for item in root.iterdir() if item.is_file()]
            except OSError:
                direct_files = []
            now = datetime.now(timezone.utc).timestamp()
            retention_seconds = max(0, int(file_retention_days)) * 86400
            def _file_sort_key(path: Path) -> tuple[int, str]:
                try:
                    return (int(path.stat().st_mtime_ns), path.name)
                except OSError:
                    return (0, path.name)

            for item in sorted(direct_files, key=_file_sort_key, reverse=True):
                try:
                    item_stat = item.stat()
                except OSError:
                    continue
                age_seconds = max(0.0, now - float(item_stat.st_mtime))
                protected = any(marker in item.name for marker in PROTECTED_DIRECT_FILE_MARKERS)
                rows.append(
                    {
                        "kind": "file",
                        "path": str(item.as_posix()),
                        "mtime_utc": datetime.fromtimestamp(item_stat.st_mtime, tz=timezone.utc).isoformat(),
                        "mtime_ns": int(item_stat.st_mtime_ns),
                        "latest_mtime_ns": int(item_stat.st_mtime_ns),
                        "size_bytes": int(item_stat.st_size),
                        "keep": bool(protected or age_seconds < retention_seconds),
                        "keep_reason": (
                            "protected_marker"
                            if protected
                            else ("within_file_retention" if age_seconds < retention_seconds else "expired")
                        ),
                    }
                )
        by_dir[name] = rows
    return by_dir


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmp-root", default="/tmp")
    ap.add_argument("--keep-last-per-dir", type=int, default=2)
    ap.add_argument(
        "--allow-direct-files",
        action="store_true",
        help="显式允许清理白名单目录下直接存放的文件；默认关闭。",
    )
    ap.add_argument(
        "--file-retention-days",
        type=int,
        default=90,
        help="direct file 的保留天数；仅在 --allow-direct-files 时生效。",
    )
    ap.add_argument(
        "--allowed-dir",
        action="append",
        default=[],
        help="可重复；默认内置白名单。只会清理这些一级目录下的二级子目录。",
    )
    ap.add_argument("--apply", action="store_true", help="实际执行删除；默认 dry-run")
    args = ap.parse_args()

    tmp_root = Path(str(args.tmp_root)).expanduser()
    allowed_dirs = set(DEFAULT_ALLOWED_DIRS) | {str(x).strip() for x in list(args.allowed_dir or []) if str(x).strip()}
    by_dir = _collect_candidates(
        tmp_root=tmp_root,
        allowed_dirs=allowed_dirs,
        keep_last_per_dir=max(0, int(args.keep_last_per_dir)),
        allow_direct_files=bool(args.allow_direct_files),
        file_retention_days=max(0, int(args.file_retention_days)),
    )

    delete_rows: list[dict[str, Any]] = []
    keep_rows: list[dict[str, Any]] = []
    for dir_name, rows in by_dir.items():
        for row in rows:
            entry = {"group": str(dir_name), **dict(row)}
            if bool(row.get("keep")):
                keep_rows.append(entry)
            else:
                delete_rows.append(entry)

    receipt = {
        "facts_only": True,
        "generated_at_utc": _utc_now_iso(),
        "apply": bool(args.apply),
        "tmp_root": str(tmp_root.as_posix()),
        "rules": {
            "keep_last_per_dir": int(args.keep_last_per_dir),
            "allowed_dirs": sorted(allowed_dirs),
        },
        "keep": keep_rows,
        "delete": delete_rows,
        "stats": {
            "keep_count": int(len(keep_rows)),
            "delete_count": int(len(delete_rows)),
            "delete_size_bytes": int(sum(int(row.get("size_bytes") or 0) for row in delete_rows)),
        },
    }

    receipt_dir = tmp_root
    receipt_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = receipt_dir / f"cleanup_tmp_storage_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{'apply' if args.apply else 'dryrun'}.json"
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if not args.apply:
        print(
            json.dumps(
                {
                    "status": "dry_run",
                    "receipt_path": str(receipt_path.as_posix()),
                    "stats": receipt["stats"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    deleted: list[str] = []
    for row in delete_rows:
        path = Path(str(row.get("path") or "")).expanduser()
        try:
            kind = str(row.get("kind") or "directory")
            if kind == "file" and path.exists() and path.is_file():
                path.unlink()
                deleted.append(str(path.as_posix()))
            elif kind == "directory" and path.exists() and path.is_dir():
                _safe_rmtree(path)
                deleted.append(str(path.as_posix()))
        except OSError:
            continue

    receipt["applied_delete"] = deleted
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "applied",
                "receipt_path": str(receipt_path.as_posix()),
                "deleted_count": len(deleted),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
