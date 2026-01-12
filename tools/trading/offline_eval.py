"""
TradingPlan offline evaluation report generator (CLI wrapper).

It calls the canonical service:
  zservices.trading.trading_plan_offline_evaluation_service.generate_trading_plan_offline_evaluation_report

CN Header:
文件路径: tools/trading/offline_eval.py
文件名: offline_eval.py
主要功能/职责: CLI 方式生成 TradingPlan 离线评估报告（cash/equal_weight/index baseline），并落盘到 runtime_data 作为 SSOT（facts-only 输出，不改变交易行为）。
"""

from __future__ import annotations

import argparse
import logging

from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_trading_plan_offline_evaluation_report,
)

logger = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-root", type=str, default="reports/trader_plans")
    ap.add_argument("--trader-types", nargs="*", default=None)
    ap.add_argument("--horizons", nargs="*", type=int, default=[5, 20, 60])
    ap.add_argument("--initial-capital", type=float, default=100000.0)
    ap.add_argument("--commission", type=float, default=None)
    ap.add_argument("--slippage", type=float, default=None)
    ap.add_argument("--index-symbol", type=str, default="000300.SH")
    ap.add_argument("--retention-days", type=int, default=90)
    ap.add_argument("--no-write", action="store_true", help="do not write runtime_data outputs")
    args = ap.parse_args()

    try:
        report = generate_trading_plan_offline_evaluation_report(
            plan_root=str(args.plan_root),
            trader_types=[str(x) for x in args.trader_types] if args.trader_types else None,
            horizons=[int(x) for x in (args.horizons or [])],
            initial_capital=float(args.initial_capital),
            commission=float(args.commission) if args.commission is not None else None,
            slippage=float(args.slippage) if args.slippage is not None else None,
            index_symbol=str(args.index_symbol) if args.index_symbol else None,
            retention_days=int(args.retention_days),
            write=(not bool(args.no_write)),
        )
        logger.info(
            "offline_eval ok: window_end=%s run_id=%s",
            report.get("window_end"),
            report.get("run_id"),
        )
        return 0
    except Exception as exc:
        logger.error("offline_eval failed: %s", exc, exc_info=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
