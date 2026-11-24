"""
文件路径：tools/diagnostics/backfill_unified_metadata_ssot.py
文件名：backfill_unified_metadata_ssot.py
文件职责：
- B0: 从 trad_data/unified/raw/** 回填 unified/metadata/*.meta.json（元数据 SSOT）
- 输出 facts-only 回填校验报告（避免 meta.json 错误被当作"真相"）

设计约束：
- 不改变任何回测/训练/下载业务语义；只生成/修复元数据索引。
- 可重复执行：用于诊断与修复"数据落盘但索引缺失/不一致"。
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from hashlib import file_digest
from pathlib import Path
from typing import Any

_REPO_ROOT = Path("/app") if Path("/app").exists() else Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.core.unified_storage_layout import (
    FILE_SUFFIX_BY_TYPE as _FILE_SUFFIX_BY_TYPE,
    RAW_SUBDIR_BY_TYPE as _RAW_SUBDIR_BY_TYPE,
)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "metadata_backfill_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "metadata_backfill_history"


# SSOT: reuse the single source of truth for unified raw layout.
SUBDIR_BY_TYPE: dict[DataType, str] = dict(_RAW_SUBDIR_BY_TYPE)
SUFFIX_BY_TYPE: dict[DataType, str] = dict(_FILE_SUFFIX_BY_TYPE)


@dataclass(frozen=True)
class EntryFacts:
    key: str
    file_rel_path: str
    record_count: int
    file_size_kb: float
    start_date: str | None
    end_date: str | None


def _normalize_yyyymmdd(s: str | None) -> str | None:
    v = str(s or "").strip()
    if not v:
        return None
    v = v.replace("-", "")
    if len(v) >= 8 and v[:8].isdigit():
        return v[:8]
    return None


def _read_first_data_line(path: Path) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            _ = f.readline()  # header
            while True:
                line = f.readline()
                if not line:
                    return None
                if line.strip():
                    return line.strip("\n")
    except OSError:
        return None


def _read_last_data_line(path: Path, *, block_size: int = 65536) -> str | None:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            if size <= 0:
                return None
            pos = max(0, size - block_size)
            f.seek(pos, 0)
            buf = f.read()
        text = buf.decode("utf-8", errors="ignore")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if not lines:
            return None
        # If we started in the middle of a line, drop the first partial line.
        if pos > 0 and len(lines) > 1:
            lines = lines[1:]
        # last non-empty line should be a data row (CSV).
        return lines[-1]
    except (OSError, UnicodeDecodeError):
        return None


def _count_records(path: Path) -> int:
    try:
        with open(path, encoding="utf-8") as f:
            # Count lines excluding header.
            _ = f.readline()
            return max(0, sum(1 for _ in f))
    except OSError:
        return 0


def _extract_key_symbol_from_filename(path: Path) -> str | None:
    stem = path.stem
    if "_" not in stem:
        return None
    return stem.split("_", 1)[0]


def _extract_key_yyyymmdd_from_filename(path: Path) -> str | None:
    m = re.search(r"(\d{8})", path.name)
    if not m:
        return None
    return m.group(1)


def _extract_date_from_csv_line(header: str, line: str) -> str | None:
    cols = [c.strip() for c in header.split(",")]
    vals = [v.strip() for v in line.split(",")]
    if not cols or len(vals) < len(cols):
        # best-effort: allow missing trailing columns
        pass

    cand_cols = ["trade_date", "date", "ann_date", "end_date"]
    for c in cand_cols:
        if c in cols:
            idx = cols.index(c)
            if idx < len(vals):
                return _normalize_yyyymmdd(vals[idx])
    return None


def _derive_entry_facts_for_symbol_file(*, raw_root: Path, file_path: Path) -> EntryFacts | None:
    try:
        rel = str(file_path.relative_to(raw_root)).replace("\\", "/")
    except (OSError, RuntimeError, ValueError):
        rel = str(file_path).replace("\\", "/")

    key = _extract_key_symbol_from_filename(file_path)
    if not key:
        return None

    try:
        header = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
    except (OSError, IndexError):
        header = ""

    first = _read_first_data_line(file_path)
    last = _read_last_data_line(file_path)
    start = _extract_date_from_csv_line(header, first) if first else None
    end = _extract_date_from_csv_line(header, last) if last else None

    rc = _count_records(file_path)
    size_kb = round(file_path.stat().st_size / 1024.0, 2) if file_path.exists() else 0.0
    return EntryFacts(
        key=str(key),
        file_rel_path=rel,
        record_count=int(rc),
        file_size_kb=float(size_kb),
        start_date=start,
        end_date=end,
    )


def _derive_entry_facts_for_date_file(*, raw_root: Path, file_path: Path) -> EntryFacts | None:
    try:
        rel = str(file_path.relative_to(raw_root)).replace("\\", "/")
    except (OSError, RuntimeError, ValueError):
        rel = str(file_path).replace("\\", "/")

    key = _extract_key_yyyymmdd_from_filename(file_path)
    if not key:
        return None

    rc = _count_records(file_path)
    size_kb = round(file_path.stat().st_size / 1024.0, 2) if file_path.exists() else 0.0
    k = _normalize_yyyymmdd(key)
    return EntryFacts(
        key=str(key),
        file_rel_path=rel,
        record_count=int(rc),
        file_size_kb=float(size_kb),
        start_date=k,
        end_date=k,
    )


def _derive_margin_metadata_extras(
    *, file_path: Path, facts: EntryFacts, previous_metadata: MetadataManager
) -> dict[str, object]:
    """Reuse the download core's canonical exchange-coverage calculation."""
    if not facts.start_date:
        return {}
    import pandas as pd

    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    frame = pd.read_csv(file_path)
    _start, _end, extras = UnifiedDataDownloadCore._build_metadata_range_and_extras(
        DataType.MARGIN,
        frame,
        facts.start_date,
        facts.end_date,
    )
    entry = previous_metadata.get_metadata(DataType.MARGIN, facts.key)
    if not entry or entry.get("file_path") != facts.file_rel_path:
        return dict(extras)
    publication = entry.get("snapshot_publication")
    if not isinstance(publication, dict):
        return dict(extras)
    timestamp = publication.get("committed_at_utc")
    if not isinstance(timestamp, str):
        return dict(extras)
    try:
        if datetime.fromisoformat(timestamp).utcoffset() is None:
            return dict(extras)
        with file_path.open("rb") as source:
            digest = file_digest(source, "sha256").hexdigest()
    except (ValueError, OSError):
        return dict(extras)
    if publication.get("sha256") == digest:
        extras["snapshot_publication"] = {"sha256": digest, "committed_at_utc": timestamp}
    return dict(extras)


def _iter_files_for_type(*, raw_root: Path, dt: DataType, storage_mode: str) -> Iterable[Path]:
    subdir = SUBDIR_BY_TYPE.get(dt)
    if not subdir:
        return []
    base = raw_root / subdir
    if not base.exists():
        return []

    suffix = SUFFIX_BY_TYPE.get(dt, "")

    if storage_mode in {"symbol_based", "event_based"}:
        # Prefer explicit symbol store when present (dual-store types keep snapshots elsewhere).
        # Some dirs (index/daily) contain both symbol files and date snapshots; we keep only symbol-like files.
        pat = f"*_{suffix}.csv" if suffix else "*.csv"
        out = []
        for p in base.glob(pat):
            # Filter out date-snapshot noise when dir is mixed (e.g., index/daily has 20221116_index_daily.csv).
            key = _extract_key_symbol_from_filename(p) or ""
            if dt == DataType.INDEX_DAILY and _normalize_yyyymmdd(key):
                continue
            out.append(p)
        return sorted(out)

    if storage_mode in {"date_based", "period_based"}:
        # Most date snapshots live in ".../daily", except some top-level ones (fund_flow_YYYYMMDD.csv, dragon_tiger).
        daily_dir = base / "daily"
        d = daily_dir if daily_dir.exists() else base
        pat = "*.csv"
        return sorted(d.glob(pat))

    if storage_mode == "global_versioned":
        return sorted(base.glob("*.csv"))

    return []


def _sample_verify(entries: list[EntryFacts], *, raw_root: Path, sample_n: int, seed: int) -> dict[str, Any]:
    random.seed(int(seed))
    if not entries or sample_n <= 0:
        return {"sample_n": 0, "ok": 0, "failed": 0, "examples": []}

    chosen = random.sample(entries, k=min(int(sample_n), len(entries)))
    ok = 0
    failed = 0
    examples: list[dict[str, Any]] = []

    for e in chosen:
        p = raw_root / e.file_rel_path
        try:
            header = p.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
        except (OSError, IndexError):
            header = ""

        first = _read_first_data_line(p)
        last = _read_last_data_line(p)
        start = _extract_date_from_csv_line(header, first) if first else None
        end = _extract_date_from_csv_line(header, last) if last else None
        same = (start == e.start_date) and (end == e.end_date)
        if same:
            ok += 1
        else:
            failed += 1
            examples.append(
                {
                    "key": e.key,
                    "file": e.file_rel_path,
                    "meta_start": e.start_date,
                    "meta_end": e.end_date,
                    "actual_start": start,
                    "actual_end": end,
                }
            )

    return {"sample_n": int(len(chosen)), "ok": int(ok), "failed": int(failed), "examples": examples[:20]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", default="trad_data/unified/raw")
    ap.add_argument("--metadata-root", default="trad_data/unified/metadata")
    ap.add_argument("--data-types", default="")  # comma-separated; empty => all supported
    ap.add_argument("--sample-n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    raw_root = Path(str(args.raw_root))
    meta_root = Path(str(args.metadata_root))
    mm = MetadataManager(metadata_root=str(meta_root))

    if str(args.data_types).strip():
        wanted = []
        for s in str(args.data_types).split(","):
            s = s.strip()
            if not s:
                continue
            wanted.append(DataType.from_string(s))
        dts = wanted
    else:
        dts = [dt for dt in SUBDIR_BY_TYPE.keys()]

    started = time.time()
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")

    per_type: dict[str, Any] = {}
    verify_pool: list[EntryFacts] = []

    for dt in dts:
        previous_metadata = MetadataManager(metadata_root=str(meta_root)) if dt == DataType.MARGIN else None
        # Rebuild-from-scratch（facts-only）：
        # - 避免历史 meta.json 的 storage_mode 错误导致"写入到错误 index_key"
        # - 避免残留的"无文件/无路径"旧条目持续污染 SSOT
        mm._cache[dt.value] = mm._create_empty_metadata(dt)
        mm._cache_timestamps[dt.value] = datetime.now()

        storage_mode = mm._get_storage_mode(dt)
        subdir = SUBDIR_BY_TYPE.get(dt, "unknown")
        base = raw_root / subdir
        if not base.exists():
            per_type[dt.value] = {
                "storage_mode": storage_mode,
                "subdir": subdir,
                "status": "missing_dir",
                "scanned_files": 0,
                "ok": 0,
                "failed": 0,
            }
            continue

        files = list(_iter_files_for_type(raw_root=raw_root, dt=dt, storage_mode=storage_mode))
        ok = 0
        failed = 0
        entries: list[EntryFacts] = []
        errors: list[str] = []

        for fp in files:
            try:
                if storage_mode in {"symbol_based", "event_based"}:
                    facts = _derive_entry_facts_for_symbol_file(raw_root=raw_root, file_path=fp)
                else:
                    facts = _derive_entry_facts_for_date_file(raw_root=raw_root, file_path=fp)
                if not facts:
                    failed += 1
                    continue
                entries.append(facts)
                extras = (
                    _derive_margin_metadata_extras(file_path=fp, facts=facts, previous_metadata=previous_metadata)
                    if previous_metadata is not None
                    else {}
                )
                mm.update_metadata(
                    data_type=dt,
                    key=facts.key,
                    file_path=facts.file_rel_path,
                    start_date=facts.start_date,
                    end_date=facts.end_date,
                    record_count=int(facts.record_count),
                    file_size_kb=float(facts.file_size_kb),
                    downloaded=True,
                    **extras,
                )
                ok += 1
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                failed += 1
                errors.append(f"{fp}: {exc}")

        # Persist per-type metadata (atomic in manager.save).
        try:
            mm.save(dt)
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
            errors.append(f"save_failed: {exc}")

        per_type[dt.value] = {
            "storage_mode": storage_mode,
            "subdir": subdir,
            "status": "ok",
            "scanned_files": int(len(files)),
            "ok": int(ok),
            "failed": int(failed),
            "errors": errors[:20],
        }

        # Add to verification pool (sample across all types).
        verify_pool.extend(entries)

    verify = _sample_verify(verify_pool, raw_root=raw_root, sample_n=int(args.sample_n), seed=int(args.seed))
    finished = time.time()

    out: dict[str, Any] = {
        "run_id": f"metadata_backfill_{run_id}",
        "started_at": datetime.fromtimestamp(started).isoformat(),
        "finished_at": datetime.fromtimestamp(finished).isoformat(),
        "duration_sec": float(round(finished - started, 3)),
        "raw_root": str(raw_root).replace("\\", "/"),
        "metadata_root": str(meta_root).replace("\\", "/"),
        "per_type": per_type,
        "sample_verify": verify,
        "note": "facts-only; safe to rerun",
    }

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    OUT_LAST.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_HIST_DIR / f"{out['run_id']}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(json.dumps({"ok": True, "run_id": out["run_id"], "duration_sec": out["duration_sec"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
