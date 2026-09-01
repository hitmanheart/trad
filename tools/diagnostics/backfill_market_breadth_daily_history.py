#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/backfill_market_breadth_daily_history.py
文件名：backfill_market_breadth_daily_history.py
文件职责：按交易日回填市场涨跌家数广度 facts-only 历史，不改变训练、交易、仓位或正式 registry。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from zservices.market_env.market_breadth_service import (
    DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_SECTOR_DAILY_DIR,
    DEFAULT_STOCK_DAILY_DIR,
    MARKET_BREADTH_DAILY_HISTORY_DIR_NAME,
    MarketBreadthConfig,
    generate_market_breadth_daily_report,
)

DEFAULT_TRADING_CALENDAR = Path("trad_data") / "unified" / "trading_calendar.csv"


def _normalize_yyyymmdd(value: str) -> str:
    return str(value or "").strip().replace("-", "")[:8]


def _read_open_days(*, calendar_path: Path, start_day: str, end_day: str) -> list[str]:
    if not calendar_path.exists():
        return []
    out: list[str] = []
    for line in calendar_path.read_text(encoding="utf-8").splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 2:
            continue
        day = _normalize_yyyymmdd(parts[0])
        if len(day) != 8 or not day.isdigit():
            continue
        try:
            is_open = int(parts[1])
        except (TypeError, ValueError, OverflowError):
            continue
        if is_open != 1:
            continue
        if start_day <= day <= end_day:
            out.append(day)
    return sorted(set(out))


def _history_has_day(*, output_root: Path, day: str) -> bool:
    history_dir = output_root / MARKET_BREADTH_DAILY_HISTORY_DIR_NAME
    if not history_dir.exists():
        return False
    dashed = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
    return any(history_dir.glob(f"{dashed}_*market_breadth_daily.json")) or any(
        history_dir.glob(f"{day}_*market_breadth_daily.json")
    )


def _published_last_day(*, output_root: Path) -> str:
    """读取当前 latest 指针日期；读取失败时按空值处理。"""
    path = output_root / "market_breadth_daily_last.json"
    if not path.exists():
        return ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return _normalize_yyyymmdd(payload.get("as_of_date") or payload.get("source_trade_date") or "")


def _resolve_start_day(*, start_day: str | None, end_day: str, lookback_days: int | None) -> str:
    if start_day:
        return _normalize_yyyymmdd(start_day)
    days = int(lookback_days or 30)
    end_dt = datetime.strptime(end_day, "%Y%m%d")
    return (end_dt - timedelta(days=max(1, days))).strftime("%Y%m%d")


def backfill_market_breadth_daily_history(
    *,
    start_day: str | None,
    end_day: str,
    lookback_days: int | None = None,
    trading_calendar: Path = DEFAULT_TRADING_CALENDAR,
    stock_daily_dir: Path = DEFAULT_STOCK_DAILY_DIR,
    sector_daily_dir: Path = DEFAULT_SECTOR_DAILY_DIR,
    market_env_daily_facts_pointer: Path = DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    min_valid_symbols: int = MarketBreadthConfig().min_valid_symbols,
    overwrite: bool = False,
    write: bool = True,
) -> dict[str, Any]:
    end_day_n = _normalize_yyyymmdd(end_day)
    start_day_n = _resolve_start_day(start_day=start_day, end_day=end_day_n, lookback_days=lookback_days)
    open_days = _read_open_days(calendar_path=trading_calendar, start_day=start_day_n, end_day=end_day_n)
    results: list[dict[str, Any]] = []
    latest_day = max(open_days) if open_days else ""
    published_last_day = _published_last_day(output_root=output_root) if write else ""
    for day in open_days:
        if write and not overwrite and _history_has_day(output_root=output_root, day=day):
            results.append({"day": day, "status": "skipped_existing"})
            continue
        as_of_date = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
        payload = generate_market_breadth_daily_report(
            as_of_date=as_of_date,
            stock_daily_dir=stock_daily_dir,
            sector_daily_dir=sector_daily_dir,
            market_env_daily_facts_pointer=market_env_daily_facts_pointer,
            output_root=output_root,
            write=write,
            # Historical backfill must never regress the canonical latest pointer.
            publish_last=day == latest_day and (not published_last_day or day >= published_last_day),
            config=MarketBreadthConfig(min_valid_symbols=int(min_valid_symbols)),
        )
        artifacts = payload.get("artifacts")
        history_path = artifacts.get("history_path") if isinstance(artifacts, dict) else None
        results.append(
            {
                "day": day,
                "status": payload.get("status"),
                "reason": payload.get("reason"),
                "source_trade_date": payload.get("source_trade_date"),
                "history_path": history_path,
                "no_behavior_change": payload.get("no_behavior_change"),
            }
        )
    ready_count = sum(1 for item in results if str(item.get("status") or "") == "ready")
    partial_count = sum(1 for item in results if str(item.get("status") or "") == "partial")
    skipped_count = sum(1 for item in results if str(item.get("status") or "") == "skipped_existing")
    error_count = len(results) - ready_count - partial_count - skipped_count
    return {
        "status": "success" if error_count == 0 else "partial",
        "facts_only": True,
        "no_training_or_trading_behavior_change": True,
        "inputs": {
            "start_day": start_day_n,
            "end_day": end_day_n,
            "lookback_days": lookback_days,
            "trading_calendar": trading_calendar.as_posix(),
            "stock_daily_dir": stock_daily_dir.as_posix(),
            "sector_daily_dir": sector_daily_dir.as_posix(),
            "output_root": output_root.as_posix(),
            "write": bool(write),
            "overwrite": bool(overwrite),
        },
        "summary": {
            "open_days": len(open_days),
            "ready": ready_count,
            "partial": partial_count,
            "skipped_existing": skipped_count,
            "errors": error_count,
        },
        "results_sample": results[:10],
        "results_tail_sample": results[-10:] if len(results) > 10 else results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="回填市场涨跌家数广度 facts-only 历史")
    parser.add_argument("--start-day", default=None, help="YYYYMMDD/YYYY-MM-DD；优先级高于 --lookback-days")
    parser.add_argument("--end-day", required=True, help="YYYYMMDD/YYYY-MM-DD")
    parser.add_argument("--lookback-days", type=int, default=None, help="未传 --start-day 时向前回看天数，默认 30")
    parser.add_argument("--trading-calendar", default=str(DEFAULT_TRADING_CALENDAR))
    parser.add_argument("--stock-daily-dir", default=str(DEFAULT_STOCK_DAILY_DIR))
    parser.add_argument("--sector-daily-dir", default=str(DEFAULT_SECTOR_DAILY_DIR))
    parser.add_argument("--market-env-daily-facts-pointer", default=str(DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--min-valid-symbols", type=int, default=MarketBreadthConfig().min_valid_symbols)
    parser.add_argument("--overwrite", action="store_true", help="已存在同日 history 时也重新生成")
    parser.add_argument("--no-write", action="store_true", help="只打印计划和样例，不写 latest/history")
    args = parser.parse_args(argv)

    payload = backfill_market_breadth_daily_history(
        start_day=args.start_day,
        end_day=args.end_day,
        lookback_days=args.lookback_days,
        trading_calendar=Path(args.trading_calendar),
        stock_daily_dir=Path(args.stock_daily_dir),
        sector_daily_dir=Path(args.sector_daily_dir),
        market_env_daily_facts_pointer=Path(args.market_env_daily_facts_pointer),
        output_root=Path(args.output_root),
        min_valid_symbols=int(args.min_valid_symbols),
        overwrite=bool(args.overwrite),
        write=not bool(args.no_write),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if str(payload.get("status") or "") in {"success", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
