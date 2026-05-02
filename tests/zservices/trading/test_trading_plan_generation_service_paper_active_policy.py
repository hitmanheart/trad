# tests/zservices/trading/test_trading_plan_generation_service_paper_active_policy.py

from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    generate_trading_plan_for_date,
)


def _write_stock_selection_snapshot(
    *,
    path: Path,
    by_trader: dict[str, tuple[list[str], list[float]]],
) -> None:
    snapshot = {"stock_selection_by_trader": {}}
    for trader_type, (symbols, scores) in by_trader.items():
        snapshot["stock_selection_by_trader"][trader_type] = {
            "selected_symbols": list(symbols),
            "scores": list(scores),
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def test_team_plan_uses_paper_active_trading_policy_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    override_cfg = {
        "schema_version": 1,
        "policy_version": "tp_policy_override_test",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {"target_cash_ratio": 0.10, "max_daily_turnover_buy": 0.20, "max_daily_turnover_sell": 0.25, "entry_delta_score": 0.05},
            "medium": {"target_cash_ratio": 0.20, "max_daily_turnover_buy": 0.15, "max_daily_turnover_sell": 0.20, "entry_delta_score": 0.07},
            "high": {"target_cash_ratio": 0.35, "max_daily_turnover_buy": 0.10, "max_daily_turnover_sell": 0.15, "entry_delta_score": 0.10},
        },
        "take_profit_ladder": [{"profit_pct": 0.15, "sell_fraction": 0.3333333333}],
    }

    # Patch market data + prediction to keep deterministic.
    import pandas as pd

    import zinfra.persistence.unified_data_manager as udm
    import zservices.trading.trading_plan_generation_service as tpg

    class _DummyDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False):
            _ = (symbol, start_date, end_date, with_indicators)
            n = 80
            close = pd.Series(range(1, n + 1), dtype="float64")
            return pd.DataFrame({"close": close, "volume": 1000.0})

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _DummyDM())
    monkeypatch.setattr(
        tpg,
        "_predict_trader_rl_target_rows",
        lambda **kwargs: {
            "status": "ready",
            "rows": [
                {
                    "symbol": str((kwargs.get("ranked_symbols") or ["AAPL"])[0]),
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "raw_strength": 0.8,
                    "confidence": 0.8,
                    "effective_selection_score": 0.9,
                    "selection_score_raw": 0.9,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 100000.0,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.8,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "rl_incumbent_target(slot=0,delta=0.0500)",
                }
            ],
            "diagnostics": {"status": "ready", "decision_source": "trader_rl_incumbent_serving"},
        },
    )
    monkeypatch.setattr(
        tpg,
        "_try_load_paper_active_trading_policy_override",
        lambda: (dict(override_cfg), "runtime_data/paper_active/trading_policy_config.json"),
    )

    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={
            "stable": (["AAPL", "MSFT"], [0.9, 0.2]),
            "trend": (["AAPL", "TSLA"], [0.7, 0.8]),
        },
    )

    plan_inputs = {
        "default": {
            "as_of_date": "2025-01-03",
            "trader_type": "default",
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}},
        }
    }

    cfg = TradingPlanGenerationConfig(
        enable_local_market_data_preflight=False,
        enable_offline_eval_weights=False,
        offline_eval_report_path=str(tmp_path / "offline_eval_missing.json"),
        offline_eval_horizon=60,
    )
    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    full_plan = json.loads((out_dir / "trading_plan_default.json").read_text(encoding="utf-8"))
    diag = full_plan.get("diagnostics") or {}
    tp = diag.get("trading_policy") or {}
    assert str(tp.get("policy_version") or "") == "tp_policy_override_test"

    src = diag.get("trading_policy_active_source") or {}
    assert src.get("status") == "success"
    assert str(src.get("path") or "").endswith("runtime_data/paper_active/trading_policy_config.json")
