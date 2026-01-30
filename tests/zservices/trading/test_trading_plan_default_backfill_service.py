# tests/zservices/trading/test_trading_plan_default_backfill_service.py

from __future__ import annotations

from zservices.trading.trading_plan_default_backfill_service import (
    build_default_plan_payload_from_per_trader_plans,
)
from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig


def test_build_default_plan_payload_from_per_trader_plans_caps_and_scales() -> None:
    cfg = TradingPlanGenerationConfig(max_position_size=0.1, exposure_cap=0.9)
    per_trader = {
        "stable": {
            "plan_metadata": {"as_of_date": "2026-01-01", "trader_type": "stable", "cost_model": {"commission": 0.0, "slippage": 0.0}},
            "signals": [
                {"symbol": "AAA", "target_position": 0.1, "raw_strength": 1.0},
                {"symbol": "BBB", "target_position": 0.1, "raw_strength": 0.8},
            ],
            "plan_inputs": {"stable": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_history": "runtime_data/stock_selection_history/2026-01-01_stock_selection_by_trader.json"}}}},
            "trader_evidence": {"facts_only": True, "trader": "stable"},
        },
        "trend": {
            "plan_metadata": {"as_of_date": "2026-01-01", "trader_type": "trend"},
            "signals": [
                {"symbol": "AAA", "target_position": 0.1, "raw_strength": 0.5},
                {"symbol": "CCC", "target_position": 0.1, "raw_strength": 0.6},
            ],
            "plan_inputs": {"trend": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_history": "runtime_data/stock_selection_history/2026-01-01_stock_selection_by_trader.json"}}}},
            "trader_evidence": {"facts_only": True, "trader": "trend"},
        },
    }

    out = build_default_plan_payload_from_per_trader_plans(
        as_of_date="2026-01-01", per_trader_payloads=per_trader, cfg=cfg
    )

    assert out.get("plan_metadata", {}).get("trader_type") == "default"
    assert out.get("plan_metadata", {}).get("generator_id") == "backfill_default_team_plan_v1"

    sigs = out.get("signals")
    assert isinstance(sigs, list)
    # At least AAA/BBB/CCC appear.
    syms = {s.get("symbol") for s in sigs if isinstance(s, dict)}
    assert {"AAA", "BBB", "CCC"} <= set(syms)

    # Cap per name and exposure.
    total = 0.0
    for s in sigs:
        assert isinstance(s, dict)
        tp = float(s.get("target_position") or 0.0)
        assert tp <= 0.1 + 1e-9
        total += tp
    assert total <= 0.9 + 1e-9

    diag = out.get("diagnostics")
    assert isinstance(diag, dict)
    backfill = diag.get("backfill")
    assert isinstance(backfill, dict)
    assert float(backfill.get("exposure_cap") or 0.0) == 0.9

