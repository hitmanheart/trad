#!/usr/bin/env python3
# File: tools/diagnostics/backfill_missing_date_snapshots.py
# Purpose: 缺口补齐工具（仅补缺口，不重下全量）：针对 date snapshot SSOT（如 fund_data）。
#
# 约束：
# - 只写入目标数据类型的 date snapshot 文件（通过 UnifiedDataDownloadCore 的落盘事实路径）。
# - 默认 force=False：仅补齐缺失文件，不覆盖已有历史数据（降低"改写历史"的风险）。
# - 通过 DataDownloadWebService 触发下载，确保 download_status.db 记录与告警链路可用。
from __future__ import annotations

import argparse
import json
import os
import warnings
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from share.types import DataType


@dataclass(frozen=True, slots=True)
class BackfillStats:
    data_type: str
    lookback_years: float
    start_day: str
    end_day: str
    open_days: int
    present: int
    missing: int
    attempted: int
    succeeded: int
    failed: int
    generated_at: str


def _yyyymmdd_to_dash(day: str) -> str:
    s = str(day).strip()
    if len(s) != 8 or not s.isdigit():
        raise ValueError(f"invalid YYYYMMDD: {day!r}")
    return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"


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


def _ensure_writable_download_lane() -> None:
    """Reject write backfills in the read-only research runner."""

    lane = str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip().lower()
    if lane == "research_iofast":
        raise RuntimeError(
            "backfill_write_requires_scheduler_lane: "
            "research_iofast uses a read-only unified snapshot; run the existing "
            "data_download entry through scheduler/app"
        )


def main() -> int:
    # Keep diagnostics output facts-only: suppress noisy third-party deprecation warnings.
    warnings.filterwarnings(
        "ignore",
        message=r"pkg_resources is deprecated as an API\..*",
        category=UserWarning,
    )
    parser = argparse.ArgumentParser(
        description="Backfill missing date snapshot files for a given data type (missing-only by default)."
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
        default="trad_data/unified/trading_calendar.csv",
        help="trading calendar SSOT path",
    )
    parser.add_argument("--max-days", type=int, default=0, help="limit how many missing days to attempt (0=all)")
    parser.add_argument("--force", action="store_true", help="force overwrite snapshots (default: missing-only)")
    parser.add_argument("--stop-on-failure", action="store_true", help="stop at first failed day")
    parser.add_argument("--dry-run", action="store_true", help="only report missing days; do not download")
    parser.add_argument(
        "--write-progress",
        action="store_true",
        help="write progress json to runtime_data/backfill_<data_type>_missing_progress.json",
    )
    args = parser.parse_args()

    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.bootstrap import get_container
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.data.gap_analysis_service import get_gap_analysis_service

    register_di_lifecycle_services(get_container())
    dt = DataType(str(args.data_type).strip())
    end_day = str(args.end_day).strip().replace("-", "")
    start_day = str(args.start_day).strip().replace("-", "") if args.start_day else _default_start_day(end_day=end_day, lookback_years=float(args.lookback_years))

    calendar_path = Path(str(args.calendar_path))
    open_days = _load_open_days(calendar_path=calendar_path, start_day=start_day, end_day=end_day)
    core = UnifiedDataDownloadCore(gap_analysis_service=get_gap_analysis_service())

    present = 0
    missing_days: list[str] = []
    for day in open_days:
        rel = core._get_snapshot_rel_path(data_type=dt, trade_date=day)
        full = core.data_root / rel
        if full.exists() and full.stat().st_size > 0:
            present += 1
        else:
            missing_days.append(day)

    if args.max_days and args.max_days > 0:
        missing_days = missing_days[: int(args.max_days)]

    if args.dry_run:
        print(
            json.dumps(
                {
                    "status": "success",
                    "data_type": dt.value,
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

    _ensure_writable_download_lane()

    # Heavy import: only needed when actually performing downloads.
    from zservices.data.data_download_web_service import DataDownloadWebService

    service_cls: Any = DataDownloadWebService
    svc = service_cls()
    attempted = 0
    succeeded = 0
    failed = 0
    failures: list[dict[str, Any]] = []

    for day in missing_days:
        attempted += 1
        date_dash = _yyyymmdd_to_dash(day)
        result = svc.download_single_day(
            date=date_dash,
            data_types=[dt],
            force=bool(args.force),
            post_process_symbol=False,
        )
        ok = (
            result.get("status") == "completed"
            and isinstance(result.get("results"), list)
            and len(result["results"]) == 1
            and (result["results"][0] or {}).get("status") == "success"
        )
        if ok:
            succeeded += 1
            continue
        failed += 1
        failures.append({"day": day, "result": result})
        if args.stop_on_failure:
            break

    stats = BackfillStats(
        data_type=dt.value,
        lookback_years=float(args.lookback_years),
        start_day=start_day,
        end_day=end_day,
        open_days=len(open_days),
        present=present,
        missing=len(missing_days),
        attempted=attempted,
        succeeded=succeeded,
        failed=failed,
        generated_at=datetime.now().replace(microsecond=0).isoformat(),
    )
    payload: dict[str, Any] = {
        "status": "success" if failed == 0 else "partial",
        "facts_only": True,
        "stats": asdict(stats),
        "failures_sample": failures[:5],
    }

    # Post-check: recompute coverage *after* downloads.
    # This prevents users from misreading `stats.missing` (pre-scan) as the current state.
    present_after = 0
    missing_after: list[str] = []
    for day in open_days:
        rel = core._get_snapshot_rel_path(data_type=dt, trade_date=day)
        full = core.data_root / rel
        if full.exists() and full.stat().st_size > 0:
            present_after += 1
        else:
            missing_after.append(day)
    payload["note"] = (
        "stats.present/stats.missing reflect the pre-scan before backfill; "
        "use post_check for the post-backfill state; "
        "for the SSOT coverage view prefer runtime_data/raw_snapshot_coverage_last.json."
    )
    payload["post_check"] = {
        "checked_at": datetime.now().replace(microsecond=0).isoformat(),
        "open_days": len(open_days),
        "present": present_after,
        "missing": len(missing_after),
        "missing_tail_sample": missing_after[-10:],
    }

    if args.write_progress:
        out = Path("runtime_data") / f"backfill_{dt.value}_missing_progress.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["progress_path"] = str(out)

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
