#!/usr/bin/env python3
"""
文件路径：tools/checks/check_index_minute_30m_backfill_plan.py
文件名：check_index_minute_30m_backfill_plan.py
文件职责：只读生成 INDEX_MINUTE_30M 三年回填计划与当前覆盖摘要，不触发下载。
"""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from config.data_download_config import INDEX_MINUTE_30M_SYMBOLS
from share.contracts.unified_storage_layout import get_file_suffix, get_raw_subdir
from share.types import DataType

DEFAULT_RAW_ROOT = Path("trad_data") / "unified" / "raw"
DEFAULT_METADATA_ROOT = Path("trad_data") / "unified" / "metadata"
DEFAULT_YEARS = 3
DEFAULT_BARS_PER_TRADE_DAY = 8
DEFAULT_MAX_ROWS_PER_REQUEST = 8000
TRADING_DAY_RATIO = 5 / 7


@dataclass(frozen=True)
class CoverageSummary:
    file_exists: bool
    row_count: int
    trade_time_min: str | None
    trade_time_max: str | None
    duplicate_trade_time_rows: int
    invalid_trade_time_rows: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "file_exists": self.file_exists,
            "row_count": self.row_count,
            "trade_time_min": self.trade_time_min,
            "trade_time_max": self.trade_time_max,
            "duplicate_trade_time_rows": self.duplicate_trade_time_rows,
            "invalid_trade_time_rows": self.invalid_trade_time_rows,
        }


def _parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def _format_tushare_date(value: date) -> str:
    return value.strftime("%Y%m%d")


def _parse_trade_time(value: str | None) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y%m%d %H:%M:%S", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(raw[: len(fmt.replace("%", ""))] if fmt == "%Y%m%d%H%M%S" else raw, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _symbol_file(raw_root: Path, symbol: str) -> Path:
    return raw_root / get_raw_subdir(DataType.INDEX_MINUTE_30M) / f"{symbol}_{get_file_suffix(DataType.INDEX_MINUTE_30M)}.csv"


def _read_coverage(csv_path: Path) -> CoverageSummary:
    if not csv_path.exists():
        return CoverageSummary(
            file_exists=False,
            row_count=0,
            trade_time_min=None,
            trade_time_max=None,
            duplicate_trade_time_rows=0,
            invalid_trade_time_rows=0,
        )

    row_count = 0
    invalid = 0
    seen: set[str] = set()
    duplicates = 0
    min_dt: datetime | None = None
    max_dt: datetime | None = None

    try:
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                row_count += 1
                raw_trade_time = str(row.get("trade_time") or "").strip()
                if raw_trade_time in seen:
                    duplicates += 1
                elif raw_trade_time:
                    seen.add(raw_trade_time)
                parsed = _parse_trade_time(raw_trade_time)
                if parsed is None:
                    invalid += 1
                    continue
                min_dt = parsed if min_dt is None else min(min_dt, parsed)
                max_dt = parsed if max_dt is None else max(max_dt, parsed)
    except (OSError, UnicodeDecodeError, csv.Error):
        return CoverageSummary(
            file_exists=True,
            row_count=row_count,
            trade_time_min=None,
            trade_time_max=None,
            duplicate_trade_time_rows=duplicates,
            invalid_trade_time_rows=max(invalid, 1),
        )

    return CoverageSummary(
        file_exists=True,
        row_count=row_count,
        trade_time_min=min_dt.strftime("%Y-%m-%d %H:%M:%S") if min_dt else None,
        trade_time_max=max_dt.strftime("%Y-%m-%d %H:%M:%S") if max_dt else None,
        duplicate_trade_time_rows=duplicates,
        invalid_trade_time_rows=invalid,
    )


def _read_metadata(metadata_root: Path) -> dict[str, Any]:
    path = metadata_root / f"{DataType.INDEX_MINUTE_30M.value}.meta.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    symbol_index = payload.get("symbol_index")
    return symbol_index if isinstance(symbol_index, dict) else {}


def _estimated_rows(start: date, end: date, *, bars_per_trade_day: int) -> int:
    calendar_days = max((end - start).days + 1, 0)
    estimated_trade_days = int(calendar_days * TRADING_DAY_RATIO)
    return estimated_trade_days * bars_per_trade_day


def build_backfill_segments(
    *,
    start: date,
    end: date,
    max_rows_per_request: int = DEFAULT_MAX_ROWS_PER_REQUEST,
    bars_per_trade_day: int = DEFAULT_BARS_PER_TRADE_DAY,
) -> list[dict[str, Any]]:
    if start > end:
        return []
    max_calendar_days = max(int(max_rows_per_request / max(bars_per_trade_day, 1) / TRADING_DAY_RATIO), 1)
    segments: list[dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        seg_end = min(cursor + timedelta(days=max_calendar_days - 1), end)
        segments.append(
            {
                "start_date": _format_tushare_date(cursor),
                "end_date": _format_tushare_date(seg_end),
                "estimated_rows": _estimated_rows(cursor, seg_end, bars_per_trade_day=bars_per_trade_day),
            }
        )
        cursor = seg_end + timedelta(days=1)
    return segments


def _coverage_status(coverage: CoverageSummary, *, required_start: date, required_end: date) -> str:
    if not coverage.file_exists:
        return "missing"
    if coverage.invalid_trade_time_rows > 0:
        return "invalid_trade_time"
    if coverage.duplicate_trade_time_rows > 0:
        return "duplicate_trade_time"
    if coverage.trade_time_min is None or coverage.trade_time_max is None:
        return "empty"
    min_dt = _parse_trade_time(coverage.trade_time_min)
    max_dt = _parse_trade_time(coverage.trade_time_max)
    if min_dt is None or max_dt is None:
        return "invalid_trade_time"
    if min_dt.date() <= required_start and max_dt.date() >= required_end:
        return "ready"
    return "partial"


def build_backfill_plan(
    *,
    raw_root: Path = DEFAULT_RAW_ROOT,
    metadata_root: Path = DEFAULT_METADATA_ROOT,
    as_of_date: date | None = None,
    years: int = DEFAULT_YEARS,
    max_rows_per_request: int = DEFAULT_MAX_ROWS_PER_REQUEST,
    bars_per_trade_day: int = DEFAULT_BARS_PER_TRADE_DAY,
) -> dict[str, Any]:
    as_of = as_of_date or date.today()
    required_start = as_of - timedelta(days=365 * years)
    metadata = _read_metadata(metadata_root)
    segments = build_backfill_segments(
        start=required_start,
        end=as_of,
        max_rows_per_request=max_rows_per_request,
        bars_per_trade_day=bars_per_trade_day,
    )

    symbols: dict[str, Any] = {}
    ready_count = 0
    for symbol in INDEX_MINUTE_30M_SYMBOLS:
        coverage = _read_coverage(_symbol_file(raw_root, symbol))
        status = _coverage_status(coverage, required_start=required_start, required_end=as_of)
        if status == "ready":
            ready_count += 1
        symbols[symbol] = {
            "status": status,
            "coverage": coverage.as_dict(),
            "metadata": metadata.get(symbol) if isinstance(metadata.get(symbol), dict) else None,
            "planned_segments": [] if status == "ready" else segments,
        }

    return {
        "data_type": DataType.INDEX_MINUTE_30M.value,
        "mode": "dry_run_no_download",
        "raw_root": str(raw_root).replace("\\", "/"),
        "metadata_root": str(metadata_root).replace("\\", "/"),
        "required_start_date": _format_tushare_date(required_start),
        "required_end_date": _format_tushare_date(as_of),
        "years": years,
        "fixed_symbols": list(INDEX_MINUTE_30M_SYMBOLS),
        "max_rows_per_request": max_rows_per_request,
        "bars_per_trade_day_assumption": bars_per_trade_day,
        "ready_count": ready_count,
        "required_count": len(INDEX_MINUTE_30M_SYMBOLS),
        "symbols": symbols,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate INDEX_MINUTE_30M backfill dry-run plan.")
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT))
    parser.add_argument("--metadata-root", default=str(DEFAULT_METADATA_ROOT))
    parser.add_argument("--as-of-date", default=None, help="YYYY-MM-DD; default: today")
    parser.add_argument("--years", type=int, default=DEFAULT_YEARS)
    parser.add_argument("--max-rows-per-request", type=int, default=DEFAULT_MAX_ROWS_PER_REQUEST)
    parser.add_argument("--bars-per-trade-day", type=int, default=DEFAULT_BARS_PER_TRADE_DAY)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    plan = build_backfill_plan(
        raw_root=Path(args.raw_root),
        metadata_root=Path(args.metadata_root),
        as_of_date=_parse_date(args.as_of_date) if args.as_of_date else None,
        years=args.years,
        max_rows_per_request=args.max_rows_per_request,
        bars_per_trade_day=args.bars_per_trade_day,
    )
    print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
