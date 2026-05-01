#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_market_breadth_daily.py
文件名：build_market_breadth_daily.py
文件职责：生成市场涨跌家数广度 facts-only 快照，供人工复盘、周治理和三源交叉验证使用。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.market_env.market_breadth_service import (
    DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_SECTOR_DAILY_DIR,
    DEFAULT_STOCK_DAILY_DIR,
    MarketBreadthConfig,
    generate_market_breadth_daily_report,
)


def _short(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": payload.get("status"),
        "reason": payload.get("reason"),
        "schema_version": payload.get("schema_version"),
        "as_of_date": payload.get("as_of_date"),
        "source_trade_date": payload.get("source_trade_date"),
        "symbol_count": payload.get("symbol_count"),
        "up_count": payload.get("up_count"),
        "down_count": payload.get("down_count"),
        "flat_count": payload.get("flat_count"),
        "breadth": payload.get("breadth"),
        "breadth_3d_avg": payload.get("breadth_3d_avg"),
        "breadth_5d_avg": payload.get("breadth_5d_avg"),
        "breadth_7d_avg": payload.get("breadth_7d_avg"),
        "health_state": payload.get("health_state"),
        "market_state_crosscheck": payload.get("market_state_crosscheck"),
        "no_behavior_change": payload.get("no_behavior_change"),
        "artifacts": payload.get("artifacts"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成市场涨跌家数广度只读快照")
    parser.add_argument("--as-of-date", default=None, help="可选：YYYY-MM-DD；默认使用最新 stock_daily 快照")
    parser.add_argument("--stock-daily-dir", default=str(DEFAULT_STOCK_DAILY_DIR), help="stock_daily 日快照目录")
    parser.add_argument("--sector-daily-dir", default=str(DEFAULT_SECTOR_DAILY_DIR), help="ths_daily 日快照目录")
    parser.add_argument(
        "--market-env-daily-facts-pointer",
        default=str(DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER),
        help="MarketEnv daily facts pointer 路径",
    )
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录，默认 runtime_data")
    parser.add_argument("--min-valid-symbols", type=int, default=MarketBreadthConfig().min_valid_symbols)
    parser.add_argument("--no-write", action="store_true", help="只在 stdout 输出，不写 latest/history")
    args = parser.parse_args(argv)

    payload = generate_market_breadth_daily_report(
        as_of_date=args.as_of_date,
        stock_daily_dir=Path(args.stock_daily_dir),
        sector_daily_dir=Path(args.sector_daily_dir),
        market_env_daily_facts_pointer=Path(args.market_env_daily_facts_pointer),
        output_root=Path(args.output_root),
        write=not bool(args.no_write),
        config=MarketBreadthConfig(min_valid_symbols=int(args.min_valid_symbols)),
    )
    print(json.dumps(_short(payload), ensure_ascii=False, indent=2))
    return 0 if str(payload.get("status") or "") in {"ready", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
