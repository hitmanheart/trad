#!/usr/bin/env python3
"""
文件路径：tools/refresh_trading_plan_fair25d_weights_once.py
文件名：refresh_trading_plan_fair25d_weights_once.py
文件职责：显式刷新 TradingPlan fair25d offline_eval 与 Team Gate arbitration weights，避免走周末全链长尾。
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from typing import Any

FORMAL_TEAM_TRADER_TYPES = ["stable", "trend", "opportunistic", "explorer"]


def _bootstrap_cli_services() -> None:
    """Register the standard DI lifecycle services for this standalone writer."""
    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.bootstrap import get_container

    register_di_lifecycle_services(get_container())


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _missing_weight_keys(*, report: dict[str, Any], horizon: int) -> list[str]:
    results = _dict_or_empty(report.get("results"))
    missing: list[str] = []
    for trader_type in FORMAL_TEAM_TRADER_TYPES:
        key = f"{trader_type}__{int(horizon)}"
        if not isinstance(results.get(key), dict):
            missing.append(key)
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Refresh the official fair-window offline_eval report and arbitration weights "
            "without running weekly governance or tuning side effects."
        )
    )
    parser.add_argument(
        "--plan-root",
        default="reports/trader_plans",
        help="Trading plan root; default=reports/trader_plans.",
    )
    parser.add_argument(
        "--window-end",
        default=None,
        help="Optional YYYY-MM-DD window_end. Default resolves latest available plan day.",
    )
    parser.add_argument(
        "--horizon",
        type=int,
        default=None,
        help="Optional fair comparison horizon. Default reads trading_plan config offline_eval_horizon.",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="Write only trading_plan_offline_eval_last.json, not history.",
    )
    args = parser.parse_args()

    _bootstrap_cli_services()
    from zservices.trading.trading_plan_generation_service import (
        load_trader_weights_from_offline_eval,
        try_build_trading_plan_generation_config_from_ssot,
    )
    from zservices.trading.trading_plan_offline_evaluation_service import (
        generate_trading_plan_offline_evaluation_report,
    )

    cfg = try_build_trading_plan_generation_config_from_ssot()
    horizon = int(args.horizon if args.horizon is not None else getattr(cfg, "offline_eval_horizon", 25) or 25)
    if horizon <= 0:
        raise SystemExit("invalid_horizon")
    if int(getattr(cfg, "offline_eval_horizon", horizon) or horizon) != horizon:
        cfg = replace(cfg, offline_eval_horizon=int(horizon))

    report = generate_trading_plan_offline_evaluation_report(
        plan_root=str(args.plan_root),
        window_end=str(args.window_end) if args.window_end else None,
        trader_types=None,
        horizons=[int(horizon)],
        write=True,
        write_last=True,
        write_history=not bool(args.no_history),
    )
    window_end = str(report.get("window_end") or "").strip()
    if not window_end:
        print("offline_eval.status=failed reason=missing_window_end")
        return 2

    missing_keys = _missing_weight_keys(report=report, horizon=int(horizon))
    print(
        "offline_eval.status=generated "
        f"window_end={window_end} horizon={int(horizon)} missing_weight_keys={','.join(missing_keys) or '-'}"
    )
    if missing_keys:
        print("arbitration_weights.status=skipped reason=offline_eval_missing_required_weight_keys")
        return 2

    weights, weights_diag = load_trader_weights_from_offline_eval(
        cfg=cfg,
        trader_types=list(FORMAL_TEAM_TRADER_TYPES),
        as_of_date=window_end,
        market_env_trader_suggestions=None,
    )
    mode = str(_dict_or_empty(weights_diag).get("mode") or "")
    reason = str(_dict_or_empty(weights_diag).get("reason") or "")
    artifacts = _dict_or_empty(_dict_or_empty(weights_diag).get("artifacts"))
    last_path = str(artifacts.get("last_path") or "runtime_data/trading_plan_arbitration_weights_last.json")
    weights_text = ",".join(f"{k}={float(v):.6f}" for k, v in sorted((weights or {}).items()))
    print(
        "arbitration_weights.status="
        f"{mode or 'unknown'} reason={reason or '-'} path={last_path} weights={weights_text or '-'}"
    )
    return 0 if mode == "offline_eval_applied" else 2


if __name__ == "__main__":
    raise SystemExit(main())
