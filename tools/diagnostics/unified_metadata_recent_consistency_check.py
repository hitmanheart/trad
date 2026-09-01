#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/unified_metadata_recent_consistency_check.py
文件名：unified_metadata_recent_consistency_check.py
文件职责：
- 轻量一致性校验（facts-only）：只校验最近 N 天（如 7/30 天）unified/raw 的落盘文件与 unified/metadata 的索引是否一致
- 目标是尽早发现"数据已落盘但 meta.json 未更新"或"meta.json 指向的文件不存在"的情况

设计约束：
- 只读诊断：不触发下载、不访问外网、不扫描 legacy `trad_data/metadata/**`
- 不改变任何回测/训练/下载业务语义；默认不写入/修复元数据

产物（facts-only）：
- runtime_data/unified_metadata_recent_consistency_last.json
- runtime_data/unified_metadata_recent_consistency_history/unified_metadata_recent_consistency_*.json
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "unified_metadata_recent_consistency_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "unified_metadata_recent_consistency_history"

_DATE_RE = re.compile(r"(\d{8})")


def _ensure_repo_on_path() -> None:
    # Allow both container (/app) and local execution.
    repo = Path("/app") if Path("/app").exists() else Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo))


_ensure_repo_on_path()

from config.path_manager import get_path_manager  # noqa: E402
from share.types import DataType  # noqa: E402
from zservices.data.core.metadata_manager import MetadataManager  # noqa: E402


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _extract_yyyymmdd_from_name(name: str) -> str | None:
    m = _DATE_RE.search(name or "")
    if not m:
        return None
    return m.group(1)


def _sorted_unique(seq: Iterable[str]) -> list[str]:
    out = sorted({str(x) for x in seq if str(x)})
    return out


def _tail_sorted_dates(dates: Iterable[str], *, k: int) -> list[str]:
    ds = sorted({d for d in dates if isinstance(d, str) and len(d) >= 8 and d[:8].isdigit()})
    if k <= 0:
        return []
    return ds[-k:]


def _safe_list_dir_csv(dir_path: Path) -> list[Path]:
    try:
        if dir_path.exists() and dir_path.is_dir():
            return sorted([p for p in dir_path.glob("*.csv") if p.is_file()])
    except OSError:
        return []
    return []


def _read_margin_exchange_coverage(
    path: Path,
    *,
    trade_date: str,
) -> tuple[int, list[str], list[str]]:
    """Read the exchange coverage of one margin snapshot without changing it."""

    observed: set[str] = set()
    record_count = 0
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                record_count += 1
                symbol = str(row.get("symbol") or row.get("ts_code") or "").strip()
                match = re.search(r"\.([A-Za-z]{2})$", symbol)
                if match and match.group(1).upper() in {"SH", "SZ", "BJ"}:
                    observed.add(match.group(1).upper())
    except (OSError, UnicodeDecodeError, csv.Error, TypeError, ValueError):
        return 0, [], []

    expected = ["SH", "SZ"]
    if str(trade_date).replace("-", "")[:8] >= "20211115":
        expected.append("BJ")
    missing = [exchange for exchange in expected if exchange not in observed]
    return record_count, sorted(observed), missing


def run_recent_consistency_check(
    *,
    raw_root: Path,
    metadata_root: Path,
    data_types: list[DataType],
    recent_days: int,
    sample_symbols: int,
    seed: int,
) -> dict[str, Any]:
    """核心逻辑：返回 facts-only 报告 dict（不写文件）。"""
    started = datetime.now().isoformat()
    mm = MetadataManager(metadata_root=str(metadata_root))

    per_type: dict[str, Any] = {}
    summary = {
        "types_ok": 0,
        "types_with_findings": 0,
        "findings_total": 0,
    }

    random.seed(int(seed))

    for dt in data_types:
        dt_key = dt.value
        meta_path = metadata_root / f"{dt.value.lower()}.meta.json"

        info: dict[str, Any] = {
            "data_type": dt.value,
            "meta_path": str(meta_path).replace("\\", "/"),
            "meta_exists": bool(meta_path.exists()),
            "storage_mode": None,
            "status": "unknown",
            "findings": {},
        }

        if not meta_path.exists():
            info["status"] = "missing_meta"
            per_type[dt_key] = info
            summary["types_with_findings"] += 1
            summary["findings_total"] += 1
            continue

        try:
            md = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            info["status"] = "meta_parse_failed"
            info["findings"] = {"meta_parse_error": str(exc)}
            per_type[dt_key] = info
            summary["types_with_findings"] += 1
            summary["findings_total"] += 1
            continue

        storage_mode = str(md.get("storage_mode") or "")
        info["storage_mode"] = storage_mode

        # Index keys from SSOT (O(1)).
        try:
            keys = mm.get_all_keys(dt)
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
            info["status"] = "keys_query_failed"
            info["findings"] = {"keys_query_error": str(exc)}
            per_type[dt_key] = info
            summary["types_with_findings"] += 1
            summary["findings_total"] += 1
            continue

        findings: dict[str, Any] = {}
        margin_exchange_coverage: dict[str, dict[str, Any]] = {}

        # Check meta -> raw existence for a small recent window / sample.
        missing_raw_files: list[str] = []
        missing_meta_entries: list[str] = []
        checked_keys: list[str] = []

        if storage_mode in {"date_based", "period_based", "global_versioned"}:
            # fina_indicator has two intentional physical namespaces under one
            # DataType: daily PIT snapshots and report-period quarterly files.
            # Compare period metadata only with quarterly files; otherwise a
            # PIT date tail creates a false raw-only/meta-only finding.
            consistency_keys = list(keys)
            if dt == DataType.FINA_INDICATOR:
                idx_for_filter = md.get("date_index")
                if isinstance(idx_for_filter, dict):
                    consistency_keys = [
                        str(key)
                        for key, value in idx_for_filter.items()
                        if isinstance(value, dict)
                        and "/quarterly/" in str(value.get("file_path") or "").replace("\\", "/")
                    ]
            recent_keys = _tail_sorted_dates(consistency_keys, k=int(recent_days))
            checked: list[str] = []
            for k in recent_keys:
                entry = mm.get_metadata(dt, str(k))
                if not isinstance(entry, dict):
                    missing_meta_entries.append(str(k))
                    continue
                # downloaded=False 表示"索引存在但无落盘文件"（例如非交易日/无数据），不应要求 file_path 存在。
                if entry.get("downloaded") is False:
                    continue
                checked.append(str(k))
                fp = str(entry.get("file_path") or "")
                if not fp:
                    missing_raw_files.append(f"{k}:missing_file_path")
                    continue
                p = raw_root / fp
                if not p.exists():
                    missing_raw_files.append(f"{k}:{fp}")
                elif dt == DataType.MARGIN:
                    record_count, observed, missing = _read_margin_exchange_coverage(
                        p,
                        trade_date=str(k),
                    )
                    expected = ["SH", "SZ"]
                    if str(k).replace("-", "")[:8] >= "20211115":
                        expected.append("BJ")
                    margin_exchange_coverage[str(k)] = {
                        "record_count": int(record_count),
                        "observed_exchanges": list(observed),
                        "expected_exchanges": expected,
                        "missing_exchanges": list(missing),
                        "status": (
                            "unknown" if not observed else "partial" if missing else "complete"
                        ),
                    }
            checked_keys = checked

            # raw -> meta check (only within the directory implied by metadata)
            # This is intentionally shallow (one directory, last N dates) to avoid "全量扫盘"。
            base_dir: Path | None = None
            try:
                idx = None
                if storage_mode in {"date_based", "period_based"}:
                    idx = md.get("date_index") or {}
                elif storage_mode == "global_versioned":
                    idx = md.get("version_index") or {}
                if isinstance(idx, dict) and idx:
                    if dt == DataType.FINA_INDICATOR:
                        idx = {
                            key: value
                            for key, value in idx.items()
                            if isinstance(value, dict)
                            and "/quarterly/" in str(value.get("file_path") or "").replace("\\", "/")
                        }
                    any_entry = next(iter(idx.values()))
                    if isinstance(any_entry, dict) and any_entry.get("file_path"):
                        base_dir = (raw_root / str(any_entry["file_path"])).parent
            except (OSError, StopIteration, TypeError, ValueError, KeyError):
                base_dir = None

            raw_dates: list[str] = []
            if base_dir and base_dir.exists():
                for p in _safe_list_dir_csv(base_dir):
                    d = _extract_yyyymmdd_from_name(p.name)
                    if d:
                        raw_dates.append(d)
            raw_recent_dates = _tail_sorted_dates(raw_dates, k=int(recent_days))
            meta_recent_dates = [str(x) for x in checked_keys]
            # The shared fina_indicator metadata key can be overwritten by a
            # PIT snapshot on quarter-end dates.  A physical quarterly file
            # without the surviving quarterly index entry is therefore an
            # observability limitation, not proof of a missing download.
            raw_only = (
                []
                if dt == DataType.FINA_INDICATOR
                else sorted(set(raw_recent_dates) - set(meta_recent_dates))
            )
            meta_only = sorted(set(meta_recent_dates) - set(raw_recent_dates))

            if dt == DataType.FINA_INDICATOR:
                info["namespace_note"] = "quarterly_meta_only; PIT freshness is checked separately"

            if margin_exchange_coverage:
                incomplete = {
                    day: row
                    for day, row in margin_exchange_coverage.items()
                    if str(row.get("status") or "") != "complete"
                }
                if incomplete:
                    findings["margin_exchange_coverage"] = incomplete

            if raw_only:
                findings["raw_only_dates_recent"] = raw_only
            if meta_only:
                findings["meta_only_dates_recent"] = meta_only

        elif storage_mode in {"symbol_based", "event_based"}:
            # Too many keys in general; sample a subset.
            sample_n = max(0, min(int(sample_symbols), len(keys)))
            chosen = random.sample(list(keys), k=sample_n) if sample_n else []
            checked_keys = [str(x) for x in chosen]

            for k in chosen:
                entry = mm.get_metadata(dt, str(k))
                if not isinstance(entry, dict):
                    missing_meta_entries.append(str(k))
                    continue
                if entry.get("downloaded") is False:
                    continue
                fp = str(entry.get("file_path") or "")
                if not fp:
                    missing_raw_files.append(f"{k}:missing_file_path")
                    continue
                p = raw_root / fp
                if not p.exists():
                    missing_raw_files.append(f"{k}:{fp}")
        else:
            info["status"] = "unsupported_storage_mode"
            info["findings"] = {"storage_mode": storage_mode}
            per_type[dt_key] = info
            summary["types_with_findings"] += 1
            summary["findings_total"] += 1
            continue

        if missing_meta_entries:
            findings["missing_meta_entries"] = missing_meta_entries[:50]
        if missing_raw_files:
            findings["missing_raw_files"] = missing_raw_files[:50]

        if findings:
            info["status"] = "findings"
            info["findings"] = findings
            info["checked_keys_count"] = int(len(checked_keys))
            info["checked_keys_sample"] = checked_keys[:10]
            summary["types_with_findings"] += 1
            summary["findings_total"] += sum(
                1 for _k, v in findings.items() if isinstance(v, list) and len(v) > 0 or bool(v)
            )
        else:
            info["status"] = "ok"
            info["checked_keys_count"] = int(len(checked_keys))
            info["checked_keys_sample"] = checked_keys[:10]
            summary["types_ok"] += 1

        per_type[dt_key] = info

    finished = datetime.now().isoformat()
    out: dict[str, Any] = {
        "run_id": f"unified_metadata_recent_consistency_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "started_at": started,
        "finished_at": finished,
        "raw_root": str(raw_root).replace("\\", "/"),
        "metadata_root": str(metadata_root).replace("\\", "/"),
        "args": {
            "data_types": [dt.value for dt in data_types],
            "recent_days": int(recent_days),
            "sample_symbols": int(sample_symbols),
            "seed": int(seed),
        },
        "per_type": per_type,
        "summary": summary,
        "note": "facts-only; safe to rerun; no legacy scan; no automatic repair",
    }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", default="")  # empty => PathManager default
    ap.add_argument("--metadata-root", default="")  # empty => PathManager default
    ap.add_argument("--data-types", default="")  # comma-separated; empty => common set
    ap.add_argument("--recent-days", type=int, default=7)
    ap.add_argument("--sample-symbols", type=int, default=50)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    pm = get_path_manager()
    raw_root = Path(str(args.raw_root)).resolve() if str(args.raw_root).strip() else (pm.get_trad_data_root() / "unified" / "raw")
    metadata_root = (
        Path(str(args.metadata_root)).resolve()
        if str(args.metadata_root).strip()
        else Path(str(pm.get_data_dir("metadata"))).resolve()
    )

    if str(args.data_types).strip():
        dts = [DataType.from_string(s.strip()) for s in str(args.data_types).split(",") if s.strip()]
    else:
        # Common, high-impact types: daily prices, technical snapshots, margin, PIT fundamentals.
        dts = [DataType.STOCK, DataType.INDEX_DAILY, DataType.STOCK_TECHNICAL, DataType.MARGIN, DataType.FINA_INDICATOR]

    out = run_recent_consistency_check(
        raw_root=raw_root,
        metadata_root=metadata_root,
        data_types=dts,
        recent_days=int(args.recent_days),
        sample_symbols=int(args.sample_symbols),
        seed=int(args.seed),
    )

    # Persist facts-only report.
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(OUT_LAST, out)
    _atomic_write_json(OUT_HIST_DIR / f"{out['run_id']}.json", out)

    print(json.dumps({"ok": True, "run_id": out["run_id"], "summary": out["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
