from __future__ import annotations

import json
from datetime import date
from pathlib import Path


def test_build_window_end_plan_diagnostics_snapshot_trims_payload(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_diagnostics_snapshot,
    )

    plan_root = tmp_path / "plans"
    day = date.fromisoformat("2026-01-28")
    day_dir = plan_root / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "plan_metadata": {"as_of_date": day.isoformat(), "trader_type": "default", "generator_id": "g1"},
        "signals": [],
        "diagnostics": {
            "universe_exclusions": {"status": "success", "excluded_total": 2, "facts_only": True},
            "candidate_pool_exclusions": {
                "count": 3,
                "preview": ["A", "B", "C"],
                "reason": "short_history",
                "auto_exclusions": {
                    "count": 1,
                    "preview": ["D"],
                    "diagnostics": {
                        "status": "success",
                        "excluded_total": 1,
                        "excluded_by_reason": {"non_positive_volume": 1},
                        "excluded_preview": ["D"] * 50,  # should be trimmed away
                    },
                },
            },
            "executable_orders": {
                "summary": {"reason_code": "ok", "buy_value_ratio_of_decision_value": 0.5},
                "missing_price_preview": ["X"] * 100,  # should not appear in shrunken payload
                "missing_price_count": 0,
                "transaction_cost_rate": 0.001,
                "buy_order_count": 1,
                "buy_value_total": 100.0,
            },
        },
    }
    (day_dir / "trading_plan_default.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    snap = _build_window_end_plan_diagnostics_snapshot(
        plan_root=plan_root,
        window_end_day=day,
        trader_types=["default"],
    )

    assert snap["facts_only"] is True
    assert snap["complete"] is True
    row = snap["by_trader"]["default"]
    diag = row["diagnostics"]
    assert diag["universe_exclusions"]["excluded_total"] == 2
    assert "missing_price_preview" not in json.dumps(diag.get("executable_orders") or {})
    auto = diag["candidate_pool_exclusions"]["auto_exclusions"]["diagnostics"]
    assert "excluded_preview" not in auto
