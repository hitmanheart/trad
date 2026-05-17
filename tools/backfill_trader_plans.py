"""
文件路径：tools/backfill_trader_plans.py
文件名：backfill_trader_plans.py
主要功能/职责：回填缺失的 trader plan SSOT 文件（reports/trader_plans/<date>/trading_plan_{trader}.json）。

设计原则（长期/干净/可回滚）：
- 只补缺口：已存在的计划文件不覆盖，避免破坏历史产物；
- 不引入未来数据：对每个 as_of_date 只读取 <= as_of_date 的本地 OHLCV；
- 依赖输入 SSOT：优先使用 runtime_data/stock_selection_history/<date>_stock_selection_by_trader.json；
- 纯本地：不访问外网。

运行建议：
- 为避免生成 __pycache__，请使用：PYTHONDONTWRITEBYTECODE=1 python tools/backfill_trader_plans.py ...
"""

from __future__ import annotations

import argparse
from datetime import datetime

from zservices.trading.trading_plan_backfill_service import (
    backfill_missing_trader_plans,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument(
        "--account-snapshot-root",
        default="runtime_data/accounting",
        help="历史账户快照根目录；用于给 RL serving 注入研究口径账户上下文。",
    )
    parser.add_argument("--start-date", default=None, help="YYYY-MM-DD (optional explicit start day)")
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD (default: latest day under plan_root)")
    parser.add_argument("--horizon-trading-days", type=int, default=60)
    parser.add_argument(
        "--traders",
        default="stable,trend,opportunistic,explorer",
        help="comma-separated trader types to backfill",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--rewrite-no-signals-reason",
        default=None,
        help="Deprecated no-op. Backfill is missing-only and never rewrites existing plan files.",
    )
    args = parser.parse_args()

    traders = [x.strip() for x in str(args.traders).split(",") if x.strip()]
    started_at = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    res = backfill_missing_trader_plans(
        plan_root=str(args.plan_root),
        snapshot_root=str(args.snapshot_root),
        account_snapshot_root=str(args.account_snapshot_root) if args.account_snapshot_root else None,
        start_date=str(args.start_date) if args.start_date else None,
        end_date=str(args.end_date) if args.end_date else None,
        horizon_trading_days=int(args.horizon_trading_days),
        trader_types=traders,
        dry_run=bool(args.dry_run),
        rewrite_no_signals_reason=str(args.rewrite_no_signals_reason)
        if args.rewrite_no_signals_reason
        else None,
    )
    finished_at = datetime.utcnow().isoformat(timespec="seconds") + "Z"

    mode = "dry_run" if args.dry_run else "write"
    print(
        "backfill_trader_plans",
        {
            "mode": mode,
            "started_at": started_at,
            "finished_at": finished_at,
            "plan_root": str(args.plan_root),
            "snapshot_root": str(args.snapshot_root),
            "account_snapshot_root": str(args.account_snapshot_root),
            "start_date": str(args.start_date),
            "considered_days": res.considered_days,
            "days_with_missing_snapshot": res.days_with_missing_snapshot,
            "missing_files_total": res.missing_files_total,
            "missing_files_by_trader": dict(res.missing_files_by_trader),
            "files_written": res.files_written,
            "errors": res.errors,
            "facts_only": True,
        },
    )


if __name__ == "__main__":
    main()
