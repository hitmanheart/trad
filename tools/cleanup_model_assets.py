#!/usr/bin/env python3
"""
文件路径：tools/cleanup_model_assets.py
文件名：cleanup_model_assets.py
文件职责：仅执行模型资产保留索引中经现场复核仍无引用的物理清理候选。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from tools.build_model_asset_retention_index import build_index

_CLEANUP_STATUS = "unreferenced_cleanup_candidate"


def _dict_or_empty(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, Mapping) else {}


def _read_index(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise RuntimeError(f"retention_index_read_failed:{path.as_posix()}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise RuntimeError("retention_index_schema_invalid")
    if payload.get("dry_run") is not True:
        raise RuntimeError("retention_index_must_be_dry_run")
    return dict(payload)


def _candidate_map(payload: Mapping[str, object]) -> dict[str, str]:
    candidates: dict[str, str] = {}
    families = _dict_or_empty(payload.get("families"))
    for family_value in families.values():
        family = _dict_or_empty(family_value)
        assets = family.get("assets")
        if not isinstance(assets, list):
            continue
        for asset_value in assets:
            asset = _dict_or_empty(asset_value)
            if str(asset.get("status") or "") != _CLEANUP_STATUS:
                continue
            path = str(asset.get("path") or "").strip().replace("\\", "/")
            kind = str(asset.get("asset_kind") or "").strip()
            if not path or kind not in {"file", "directory"}:
                raise RuntimeError("retention_index_candidate_invalid")
            if path in candidates and candidates[path] != kind:
                raise RuntimeError(f"retention_index_candidate_kind_conflict:{path}")
            candidates[path] = kind
    return candidates


def _safe_target(project_root: Path, relative_path: str) -> Path:
    root = project_root.resolve()
    target = (root / relative_path).resolve(strict=False)
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(f"cleanup_target_outside_project:{relative_path}") from exc
    if target == root:
        raise RuntimeError("cleanup_target_is_project_root")
    return target


def _size_bytes(path: Path) -> int:
    total = 0
    try:
        if path.is_file():
            return int(path.stat().st_size)
        if not path.is_dir():
            return 0
        for child in path.rglob("*"):
            if child.is_file():
                total += int(child.stat().st_size)
    except OSError:
        # Another maintenance pass may remove an already-unreferenced candidate
        # while this best-effort size read is walking it.
        return total
    return total


def _int_or_zero(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _delete(path: Path, *, kind: str) -> None:
    if kind == "directory":
        if path.exists() and not path.is_dir():
            raise RuntimeError(f"cleanup_target_kind_changed:{path.as_posix()}")
        if path.is_dir():
            shutil.rmtree(path)
        return
    if path.exists() and not path.is_file():
        raise RuntimeError(f"cleanup_target_kind_changed:{path.as_posix()}")
    if path.is_file():
        path.unlink()


def execute_cleanup(
    *,
    project_root: Path,
    retention_index_path: Path,
    receipt_path: Path,
    apply: bool,
) -> dict[str, object]:
    root = project_root.resolve()
    indexed = _read_index(retention_index_path)
    indexed_candidates = _candidate_map(indexed)
    fresh = build_index(root)
    fresh_candidates = _candidate_map(fresh)
    stale = sorted(
        path
        for path, kind in indexed_candidates.items()
        if fresh_candidates.get(path) != kind
    )

    rows: list[dict[str, object]] = []
    for relative_path, kind in sorted(indexed_candidates.items()):
        target = _safe_target(root, relative_path)
        rows.append(
            {
                "path": relative_path,
                "asset_kind": kind,
                "exists_before": target.exists(),
                "size_bytes_before": _size_bytes(target),
            }
        )

    receipt: dict[str, object] = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": "dry_run",
        "apply_requested": bool(apply),
        "classification_source": "tools/build_model_asset_retention_index.py",
        "retention_index_path": retention_index_path.as_posix(),
        "project_root": root.as_posix(),
        "candidate_count": len(rows),
        "candidate_size_bytes": sum(_int_or_zero(row.get("size_bytes_before")) for row in rows),
        "stale_or_reclassified_paths": stale,
        "candidates": rows,
        "deleted": [],
        "errors": [],
    }
    if stale:
        receipt["status"] = "refused_stale_index"
    elif apply:
        deleted: list[str] = []
        errors: list[dict[str, str]] = []
        for relative_path, kind in sorted(indexed_candidates.items()):
            target = _safe_target(root, relative_path)
            try:
                _delete(target, kind=kind)
                deleted.append(relative_path)
            except (OSError, RuntimeError) as exc:
                errors.append({"path": relative_path, "error": str(exc)})
        receipt["deleted"] = deleted
        receipt["errors"] = errors
        receipt["status"] = "ok" if not errors else "partial_failure"

    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return receipt


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Apply a model asset retention index.")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--retention-index", required=True)
    parser.add_argument("--receipt", default="")
    parser.add_argument("--apply", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    receipt_path = (
        Path(str(args.receipt))
        if str(args.receipt or "").strip()
        else Path("runtime_data/tmp") / f"model_asset_cleanup_{stamp}_{'apply' if args.apply else 'dryrun'}.json"
    )
    receipt = execute_cleanup(
        project_root=Path(str(args.project_root)),
        retention_index_path=Path(str(args.retention_index)),
        receipt_path=receipt_path,
        apply=bool(args.apply),
    )
    sys.stdout.write(
        json.dumps(
            {
                "status": receipt["status"],
                "candidate_count": receipt["candidate_count"],
                "candidate_size_bytes": receipt["candidate_size_bytes"],
                "receipt_path": receipt_path.as_posix(),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    return 0 if receipt["status"] in {"dry_run", "ok"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
