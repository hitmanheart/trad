# tests/zservices/trading/test_trading_plan_default_backfill_service.py

from __future__ import annotations

from zservices.trading.trading_plan_default_backfill_service import (
    build_default_plan_payload_from_per_trader_plans,
)
from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig


def test_build_default_plan_payload_from_per_trader_plans_caps_and_scales() -> None:
    cfg = TradingPlanGenerationConfig(max_position_size=0.1, exposure_cap=0.9)
    # 4 traders * 3 unique symbols => raw sum target ~= 1.2, should be scaled down to exposure_cap=0.9.
    per_trader = {}
    snap = "runtime_data/stock_selection_history/2026-01-01_stock_selection_by_trader.json"
    for tr, base in [
        ("stable", "A"),
        ("trend", "B"),
        ("opportunistic", "C"),
        ("explorer", "D"),
    ]:
        per_trader[tr] = {
            "plan_metadata": {"as_of_date": "2026-01-01", "trader_type": tr, "cost_model": {"commission": 0.0, "slippage": 0.0}},
            "signals": [
                {"symbol": f"{base}1", "target_position": 0.1, "raw_strength": 1.0},
                {"symbol": f"{base}2", "target_position": 0.1, "raw_strength": 0.9},
                {"symbol": f"{base}3", "target_position": 0.1, "raw_strength": 0.8},
            ],
            "plan_inputs": {tr: {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_history": snap}}}},
            "trader_evidence": {"facts_only": True, "trader": tr},
        }

    out = build_default_plan_payload_from_per_trader_plans(
        as_of_date="2026-01-01", per_trader_payloads=per_trader, cfg=cfg
    )

    assert out.get("plan_metadata", {}).get("trader_type") == "default"
    assert out.get("plan_metadata", {}).get("generator_id") == "backfill_default_team_plan_v1"

    sigs = out.get("signals")
    assert isinstance(sigs, list)
    # All 12 unique symbols should be present (scaled).
    syms = {str(s.get("symbol")) for s in sigs if isinstance(s, dict)}
    assert len(syms) == 12

    # Cap per name and exposure.
    total = 0.0
    for s in sigs:
        assert isinstance(s, dict)
        tp = float(s.get("target_position") or 0.0)
        assert tp <= 0.1 + 1e-9
        total += tp
    assert abs(total - 0.9) <= 1e-6

    diag = out.get("diagnostics")
    assert isinstance(diag, dict)
    backfill = diag.get("backfill")
    assert isinstance(backfill, dict)
    assert float(backfill.get("exposure_cap") or 0.0) == 0.9
