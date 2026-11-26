"""
文件路径：tools/backfill_trader_plans.py
文件名：backfill_trader_plans.py
主要功能/职责：补齐隔离目录中缺失的历史计划，或盘点正式计划缺口。

设计原则（长期/干净/可回滚）：
- 写入仅限隔离目录，只补缺口并保留已有文件。正式计划缺口由 scheduler 补齐；
- 不引入未来数据：对每个 as_of_date 只读取 <= as_of_date 的本地 OHLCV；
- 依赖输入 SSOT：优先使用 runtime_data/stock_selection_history/<date>_stock_selection_by_trader.json；
- 纯本地：不访问外网。

运行建议：
- 为避免生成 __pycache__，请使用：PYTHONDONTWRITEBYTECODE=1 python tools/backfill_trader_plans.py ...
"""

from __future__ import annotations

import argparse

from share.utils.utc_time import utc_now
from zinfra.di.bootstrap import get_container
from zinfra.di.service_bootstrap import bootstrap_services
from zservices.trading.replay.index_service import run_replay_tool


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--plan-root",
        default="reports/trader_plans",
        help="写入时指定隔离计划根目录。默认正式目录仅用于 --dry-run 盘点。",
    )
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument(
        "--account-snapshot-root",
        default="",
        help="历史账户快照根目录；留空时不再默认回落到 runtime_data/accounting。",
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

    bootstrap_services(get_container())
    traders = [x.strip() for x in str(args.traders).split(",") if x.strip()]
    started_at = utc_now().isoformat(timespec="seconds") + "Z"
    res = run_replay_tool(
        tool_kind="trading_plan_backfill",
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
    finished_at = utc_now().isoformat(timespec="seconds") + "Z"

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
