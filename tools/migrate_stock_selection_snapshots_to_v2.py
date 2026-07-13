"""
文件路径：tools/migrate_stock_selection_snapshots_to_v2.py
文件名：migrate_stock_selection_snapshots_to_v2.py
主要功能/职责：将 stock_selection_history 的旧快照 schema 迁移为新 schema（scores: list[float] 与 selected_symbols 索引对齐）。

迁移目标（更干净/统一，便于删除向后兼容解析）：
- 将每个 trader payload 的 scores 从 legacy 形态：
    scores=[{"symbol": "...", "score": 0.1, ...}, ...]
  迁移为：
    scores=[0.1, 0.05, ...]  # 与 selected_symbols 对齐

安全约束：
- 默认 in-place 写回，但会在 backup_dir 中保存原文件副本（便于回滚）。
- 遇到不确定/无法迁移的文件 fail-fast（跳过写入并计数），不会写入半成品。
- 纯本地，不访问外网。

运行建议（避免生成 __pycache__）：
  PYTHONDONTWRITEBYTECODE=1 python tools/migrate_stock_selection_snapshots_to_v2.py --dry-run
  PYTHONDONTWRITEBYTECODE=1 python tools/migrate_stock_selection_snapshots_to_v2.py
"""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from share.utils.utc_time import utc_now


def _utc_now_stamp() -> str:
    return utc_now().strftime("%Y%m%dT%H%M%SZ")


def _is_iso_date_filename(name: str) -> bool:
    # YYYY-MM-DD_stock_selection_by_trader.json
    return (
        isinstance(name, str)
        and len(name) >= 10
        and name[4] == "-"
        and name[7] == "-"
        and name.endswith("_stock_selection_by_trader.json")
    )


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


@dataclass(frozen=True)
class MigrationStats:
    scanned_files: int
    migrated_files: int
    skipped_files: int
    traders_converted: int
    errors: int


def _convert_trader_payload_scores_to_v2(payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Return (new_payload, changed). Raises ValueError if payload is not migratable."""
    if not isinstance(payload, dict):
        raise ValueError("payload_not_dict")

    syms_obj = payload.get("selected_symbols")
    if not isinstance(syms_obj, list) or not syms_obj:
        # Nothing to migrate; keep as-is.
        return payload, False
    selected_symbols = [str(s) for s in syms_obj if str(s)]
    if not selected_symbols:
        return payload, False

    scores_obj = payload.get("scores")
    if isinstance(scores_obj, list) and scores_obj:
        if isinstance(scores_obj[0], dict):
            score_by_symbol: dict[str, float] = {}
            for row in scores_obj:
                if not isinstance(row, dict):
                    continue
                sym = str(row.get("symbol") or row.get("ts_code") or row.get("code") or "")
                if not sym:
                    continue
                score_obj = row.get("score")
                if score_obj is None:
                    continue
                try:
                    score_by_symbol[sym] = float(score_obj)
                except (TypeError, ValueError, OverflowError):
                    continue
            if not score_by_symbol:
                raise ValueError("legacy_scores_no_numeric_rows")

            aligned: list[float] = []
            missing_syms: list[str] = []
            for sym in selected_symbols:
                if sym not in score_by_symbol:
                    missing_syms.append(sym)
                    aligned.append(0.0)
                else:
                    aligned.append(float(score_by_symbol[sym]))

            new_payload = dict(payload)
            new_payload["scores"] = list(aligned)
            new_payload["score_schema_version"] = "v2_float_aligned"
            new_payload["migration"] = {
                "migrated_from": "legacy_scores_rows",
                "missing_symbol_count": int(len(missing_syms)),
                "missing_symbol_sample": missing_syms[:10],
            }
            return new_payload, True

        # Already looks like numeric list; validate alignment length.
        if all(isinstance(x, (int, float)) for x in scores_obj):
            if len(scores_obj) != len(selected_symbols):
                raise ValueError(
                    f"v2_scores_length_mismatch: selected_symbols={len(selected_symbols)} scores={len(scores_obj)}"
                )
            # Already v2.
            return payload, False

    # Missing/unknown scores schema: do not attempt to synthesize.
    raise ValueError("unknown_scores_schema")


def migrate_snapshots(
    *,
    snapshot_root: Path,
    backup_dir: Path,
    dry_run: bool,
) -> MigrationStats:
    scanned = 0
    migrated = 0
    skipped = 0
    traders_converted = 0
    errors = 0

    files = sorted([p for p in snapshot_root.glob("*_stock_selection_by_trader.json") if p.is_file()])
    for p in files:
        scanned += 1
        obj = _safe_read_json(p)
        if obj is None:
            errors += 1
            continue
        sst = obj.get("stock_selection_by_trader")
        if not isinstance(sst, dict) or not sst:
            skipped += 1
            continue

        changed = False
        new_sst: dict[str, Any] = dict(sst)
        converted_this_file = 0
        for tr, payload in sst.items():
            if not isinstance(payload, dict):
                continue
            # Only migrate legacy scores rows. For v2 keep as-is (or validate).
            try:
                new_payload, payload_changed = _convert_trader_payload_scores_to_v2(payload)
            except ValueError:
                # Skip whole file on any trader error to avoid partial rewrite.
                errors += 1
                changed = False
                new_sst = dict(sst)
                converted_this_file = 0
                break
            if payload_changed:
                changed = True
                converted_this_file += 1
                new_sst[str(tr)] = new_payload

        if not changed:
            continue

        new_obj = dict(obj)
        new_obj["stock_selection_by_trader"] = dict(new_sst)
        new_obj["snapshot_schema_version"] = "v2"
        new_obj["snapshot_migration"] = {
            "migrated_at": _utc_now_stamp(),
            "tool": "tools/migrate_stock_selection_snapshots_to_v2.py",
        }

        if dry_run:
            migrated += 1
            traders_converted += int(converted_this_file)
            continue

        # Backup original file for rollback.
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, backup_dir / p.name)
        _safe_write_json(p, new_obj)
        migrated += 1
        traders_converted += int(converted_this_file)

    return MigrationStats(
        scanned_files=int(scanned),
        migrated_files=int(migrated),
        skipped_files=int(skipped),
        traders_converted=int(traders_converted),
        errors=int(errors),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument(
        "--backup-dir",
        default=None,
        help="Backup dir for original files (default: temp/stock_selection_history_legacy_backup/<timestamp>)",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = Path(str(args.snapshot_root))
    if not root.exists():
        raise SystemExit(f"snapshot_root not found: {root}")

    backup = (
        Path(str(args.backup_dir))
        if args.backup_dir
        else Path("temp") / "stock_selection_history_legacy_backup" / _utc_now_stamp()
    )

    stats = migrate_snapshots(snapshot_root=root, backup_dir=backup, dry_run=bool(args.dry_run))
    mode = "dry_run" if args.dry_run else "write"
    print(
        "migrate_stock_selection_snapshots_to_v2",
        {
            "mode": mode,
            "snapshot_root": str(root).replace("\\", "/"),
            "backup_dir": str(backup).replace("\\", "/"),
            "scanned_files": stats.scanned_files,
            "migrated_files": stats.migrated_files,
            "skipped_files": stats.skipped_files,
            "traders_converted": stats.traders_converted,
            "errors": stats.errors,
            "facts_only": True,
        },
    )


if __name__ == "__main__":
    main()
