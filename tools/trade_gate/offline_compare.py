"""
Offline TradeGate comparison report generator (CLI wrapper).

It calls the canonical service:
  zservices.trading.trade_gate_offline_compare_service.generate_trade_gate_offline_compare_report

CN Header:
文件路径: tools/trade_gate/offline_compare.py
文件名: offline_compare.py
主要功能/职责: CLI 方式生成 TradeGate 离线对照报告(对比 preview recommendation vs 回测表现), 并落盘到 runtime_data 供人工审核中心提示.
"""

from __future__ import annotations

import argparse
import logging

from zservices.trading.trade_gate_offline_compare_service import (
    generate_trade_gate_offline_compare_report,
)

logger = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--window-mode",
        type=str,
        default="calendar_month_last_full",
        choices=["calendar_month_last_full", "trading_days"],
        help="evidence window mode: previous full calendar month or rolling trading days",
    )
    ap.add_argument(
        "--window-days",
        type=int,
        default=20,
        help="number of recent joined days to include (only used when --window-mode=trading_days)",
    )
    ap.add_argument("--initial-capital", type=float, default=100000.0)
    ap.add_argument(
        "--commission",
        type=float,
        default=None,
        help="commission rate; default uses SSOT config.backtest.commission (user-provided: 0.00012).",
    )
    ap.add_argument(
        "--slippage",
        type=float,
        default=None,
        help="slippage rate; default uses SSOT config.backtest.slippage.",
    )
    ap.add_argument("--no-write", action="store_true", help="do not write runtime_data outputs")
    args = ap.parse_args()

    try:
        generate_trade_gate_offline_compare_report(
            window_days=int(args.window_days),
            window_mode=str(args.window_mode),
            initial_capital=float(args.initial_capital),
            commission=(float(args.commission) if args.commission is not None else None),
            slippage=(float(args.slippage) if args.slippage is not None else None),
            write=(not bool(args.no_write)),
        )
        return 0
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        logger.error("offline compare failed: %s", exc, exc_info=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
