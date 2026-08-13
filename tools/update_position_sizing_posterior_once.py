"""
文件路径：tools/update_position_sizing_posterior_once.py
文件名：update_position_sizing_posterior_once.py
文件职责：
- 一次性生成/更新 position_sizing_posterior SSOT（显式 research/compare 后验证据层）。

用法示例：
  python tools/update_position_sizing_posterior_once.py --offline-eval-history-dir <isolated-root> --max-windows 52

当前定位：
- 不属于正式交易计划默认刷新链；
- 默认窗口跟随当前公平对比口径：25 个交易日。
"""

from __future__ import annotations

import argparse

from zcore.position_sizing.bayes_posterior import BayesPosteriorConfig
from zservices.trading.position_sizing_posterior_service import (
    PositionSizingPosteriorInputs,
    generate_position_sizing_posterior_report,
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline-eval-history-dir", required=True, help="显式隔离 replay 的 offline_eval_reports 目录")
    ap.add_argument("--max-windows", type=int, default=52)
    ap.add_argument("--retention-days", type=int, default=400)
    ap.add_argument("--horizons-days", default="25", help="Comma-separated trading days, e.g. 25")
    ap.add_argument("--trader-types", default="", help="Comma-separated; empty => infer from history")
    ap.add_argument("--min-windows-per-trader", type=int, default=12)
    ap.add_argument("--max-age-days", type=int, default=21)
    ap.add_argument("--z-lcb", type=float, default=1.28, help="Bayes LCB multiplier; 1.28~90%% one-sided; 0.84~84%%; 0.0 means use mean only")
    ap.add_argument(
        "--edge-definition",
        default="excess_vs_equal_weight",
        choices=["excess_vs_equal_weight", "absolute_total_return"],
        help="Posterior label definition (business semantics).",
    )
    args = ap.parse_args()

    horizons = []
    try:
        horizons = [int(x) for x in str(args.horizons_days).split(",") if str(x).strip()]
    except (TypeError, ValueError):
        horizons = [25]

    trader_types = []
    if str(args.trader_types).strip():
        trader_types = [str(x).strip() for x in str(args.trader_types).split(",") if str(x).strip()]

    rep = generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            offline_eval_history_dir=str(args.offline_eval_history_dir),
            max_windows=int(args.max_windows),
            retention_days=int(args.retention_days),
            horizons_days=list(horizons),
            trader_types=list(trader_types) if trader_types else None,
            min_windows_per_trader=int(args.min_windows_per_trader),
            max_age_days=int(args.max_age_days),
            edge_definition=str(args.edge_definition),
            bayes_cfg=BayesPosteriorConfig(z_lcb=float(args.z_lcb)),
        ),
        write=True,
    )

    diag_obj = rep.get("diagnostics")
    diag = diag_obj if isinstance(diag_obj, dict) else {}
    print(
        "position_sizing_posterior_done",
        "status=" + str(diag.get("status")),
        "reason=" + str(diag.get("reason")),
        "ready_governed=" + str(diag.get("ready_for_governed_enforce")),
        "ready_paper=" + str(diag.get("ready_for_paper_enforce")),
    )


if __name__ == "__main__":
    main()
