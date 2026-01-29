from __future__ import annotations

import json
from pathlib import Path

from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date


def test_generate_trading_plan_for_date_no_candidates_writes_no_signals_plan(
    tmp_path: Path,
) -> None:
    out_dir = tmp_path / "plans"
    generate_trading_plan_for_date(
        as_of_date="2025-01-01",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs={"stable": {"as_of_date": "2025-01-01", "trader_type": "stable"}},
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_stable.json"
    assert plan_path.exists()
    full_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan = full_plan.get("trading_plan") or {}
    trade_gate = full_plan.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"
    assert (plan.get("status") or "").lower() == "no_signals"
    # More specific reason than "no_candidates": no snapshot path => no signals.
    assert "missing_stock_selection_snapshot_path" in str(plan.get("reason") or "")
    assert plan.get("orders") == []
