"""
Promotion evidence report generator (CLI wrapper).

It calls the canonical service:
  zservices.trading.promotion_evidence_service.generate_promotion_evidence_report

CN Header:
文件路径: tools/trading/promotion_evidence.py
文件名: promotion_evidence.py
主要功能/职责: CLI 方式生成晋升/切换证据（facts-only），包含 D0-2 “赚钱门槛”profitability gate（多周/多窗口不劣于 equal_weight），并落盘到 runtime_data。
"""

from __future__ import annotations

import argparse
import logging

from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

logger = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    ap = argparse.ArgumentParser()
    ap.add_argument("--preferred-horizon", type=int, default=60)
    ap.add_argument("--min-traders-with-governed", type=int, default=2)
    ap.add_argument("--profit-gate-min-weeks", type=int, default=4)
    ap.add_argument("--profit-gate-horizons", nargs="*", type=int, default=[20, 60])
    ap.add_argument("--profit-gate-epsilon-ret", type=float, default=0.0)
    ap.add_argument("--no-write", action="store_true", help="do not write runtime_data outputs")
    args = ap.parse_args()

    try:
        out = generate_promotion_evidence_report(
            preferred_horizon=int(args.preferred_horizon),
            min_traders_with_governed=int(args.min_traders_with_governed),
            profit_gate_min_weeks=int(args.profit_gate_min_weeks),
            profit_gate_horizons=[int(x) for x in (args.profit_gate_horizons or [])],
            profit_gate_epsilon_ret=float(args.profit_gate_epsilon_ret),
            write=(not bool(args.no_write)),
        )
        rec = out.get("recommendation") if isinstance(out.get("recommendation"), dict) else {}
        gate = out.get("profitability_gate") if isinstance(out.get("profitability_gate"), dict) else {}
        logger.info(
            "promotion_evidence ok: decision=%s status=%s profitability_gate=%s",
            rec.get("decision"),
            rec.get("status"),
            gate.get("status"),
        )
        return 0
    except Exception as exc:
        logger.error("promotion_evidence failed: %s", exc, exc_info=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
