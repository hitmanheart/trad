#!/usr/bin/env python3
# File: tools/diagnostics/backfill_missing_date_snapshots.py
# Purpose: 只读盘点按日快照缺口。实际补缺统一由 scheduler 的 data_download 收件入口处理。
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from share.contracts.unified_storage_layout import get_daily_snapshot_path_spec
from share.types import DataType
from zinfra.config.path_settings import resolve_data_dir


def _default_end_day() -> str:
    # 默认：昨天（避免把"今天未收盘/未落盘"误判为缺口）
    return (datetime.now() - timedelta(days=1)).strftime("%Y%m%d")


def _default_start_day(*, end_day: str, lookback_years: float) -> str:
    end_dt = datetime.strptime(end_day, "%Y%m%d")
    start_dt = end_dt - timedelta(days=int(float(lookback_years) * 365.25))
    return start_dt.strftime("%Y%m%d")


def _load_open_days(*, calendar_path: Path, start_day: str, end_day: str) -> list[str]:
    if not calendar_path.exists():
        raise FileNotFoundError(f"calendar not found: {calendar_path}")
    open_days: list[str] = []
    with calendar_path.open("r", encoding="utf-8") as f:
        header = f.readline().strip().split(",")
        try:
            idx_date = header.index("cal_date")
            idx_open = header.index("is_open")
        except ValueError as e:
            raise ValueError(f"unexpected calendar header: {header!r}") from e
        for line in f:
            parts = line.strip().split(",")
            if len(parts) <= max(idx_date, idx_open):
                continue
            day = parts[idx_date].strip()
            is_open = parts[idx_open].strip()
            if day < start_day or day > end_day:
                continue
            if is_open == "1":
                open_days.append(day)
    return open_days


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Report missing date snapshots. Submit repairs via scheduler data_download."
    )
    parser.add_argument(
        "--data-type",
        default="fund_data",
        help="share.types.DataType value (default: fund_data)",
    )
    parser.add_argument("--lookback-years", type=float, default=3.0)
    parser.add_argument("--end-day", default=_default_end_day(), help="YYYYMMDD (default: yesterday)")
    parser.add_argument("--start-day", default=None, help="YYYYMMDD (optional; default derived from lookback-years)")
    parser.add_argument(
        "--calendar-path",
        help="trading calendar path (default: unified/trading_calendar.csv in the data root)",
    )
    parser.add_argument("--max-days", type=int, default=0, help="limit reported missing days (0=all)")
    parser.add_argument("--dry-run", action="store_true", help="report missing days without writing")
    args = parser.parse_args()
    if not args.dry_run:
        parser.error("legacy direct writes retired; use --dry-run or submit via scheduler data_download")

    data_type = DataType(str(args.data_type).strip())
    spec = get_daily_snapshot_path_spec(data_type)
    if spec is None:
        parser.error(f"unsupported snapshot data type: {data_type.value}")
    rel_dir, file_name_template = spec
    end_day = str(args.end_day).strip().replace("-", "")
    start_day = (
        str(args.start_day).strip().replace("-", "")
        if args.start_day
        else _default_start_day(end_day=end_day, lookback_years=float(args.lookback_years))
    )

    unified_dir = Path(resolve_data_dir()) / "unified"
    calendar_path = Path(args.calendar_path) if args.calendar_path else unified_dir / "trading_calendar.csv"
    open_days = _load_open_days(calendar_path=calendar_path, start_day=start_day, end_day=end_day)
    snapshot_dir = unified_dir / "raw" / rel_dir

    present = 0
    missing_days: list[str] = []
    for day in open_days:
        full = snapshot_dir / file_name_template.format(trade_date=day)
        if full.is_file() and full.stat().st_size > 0:
            present += 1
        else:
            missing_days.append(day)

    if args.max_days and args.max_days > 0:
        missing_days = missing_days[: int(args.max_days)]

    print(
        json.dumps(
            {
                "status": "success",
                "data_type": data_type.value,
                "start_day": start_day,
                "end_day": end_day,
                "open_days": len(open_days),
                "present": present,
                "missing": len(missing_days),
                "missing_sample": missing_days[:10],
                "missing_tail_sample": missing_days[-10:],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
