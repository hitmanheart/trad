from __future__ import annotations

import json
from pathlib import Path

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    generate_trading_plan_for_date,
)


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_stock_selection_snapshot(
    *,
    path: Path,
    trader_type: str,
    symbols: list[str],
    scores: list[float] | None = None,
) -> None:
    snapshot = {
        "stock_selection_by_trader": {
            trader_type: {
                "selected_symbols": list(symbols),
                "scores": list(scores) if scores is not None else [1.0] * len(symbols),
            }
        }
    }
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def test_prefer_governed_output_writes_canonical_and_preserves_baseline(tmp_path: Path) -> None:
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        trader_type="stable",
        symbols=["AAPL", "MSFT"],
        scores=[0.9, 0.8],
    )
    plan_inputs = {
        "stable": {
            "as_of_date": "2025-01-02",
            "trader_type": "stable",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
            "governance": {"cap_factor": 0.5, "grade": "B"},
        }
    }

    generate_trading_plan_for_date(
        as_of_date="2025-01-02",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        # Unit tests here focus on governed/baseline file semantics, not local market data completeness.
        # Disable preflight to avoid coupling to local SSOT fixtures.
        config=TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        prefer_governed_output=True,
    )

    canonical = out_dir / "trading_plan_stable.json"
    baseline = out_dir / "trading_plan_baseline_stable.json"
    governed_parallel = out_dir / "trading_plan_governed_stable.json"

    assert canonical.exists()
    assert baseline.exists()
    assert governed_parallel.exists()

    canonical_obj = _read_json(canonical)
    baseline_obj = _read_json(baseline)

    trade_gate = canonical_obj.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"

    assert canonical_obj["plan_metadata"]["governed"] is True
    assert "tp_v1_governed" in canonical_obj["plan_metadata"]["generator_id"]
    assert baseline_obj["plan_metadata"].get("governed") is None
    assert (
        "tp_v2_team_pipeline" in baseline_obj["plan_metadata"]["generator_id"]
    )
    # Guard: per-trader orders are bounded by config default.
    assert len((canonical_obj.get("trading_plan") or {}).get("orders") or []) <= 3


def test_default_behavior_keeps_baseline_canonical_and_writes_parallel_governed(tmp_path: Path) -> None:
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        trader_type="stable",
        symbols=["AAPL", "MSFT"],
        scores=[0.9, 0.8],
    )
    plan_inputs = {
        "stable": {
            "as_of_date": "2025-01-02",
            "trader_type": "stable",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
            "governance": {"cap_factor": 0.5, "grade": "B"},
        }
    }

    generate_trading_plan_for_date(
        as_of_date="2025-01-02",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        # Unit tests here focus on governed/baseline file semantics, not local market data completeness.
        # Disable preflight to avoid coupling to local SSOT fixtures.
        config=TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        prefer_governed_output=False,
    )

    canonical = out_dir / "trading_plan_stable.json"
    baseline = out_dir / "trading_plan_baseline_stable.json"
    governed_parallel = out_dir / "trading_plan_governed_stable.json"

    assert canonical.exists()
    assert governed_parallel.exists()
    assert not baseline.exists()

    canonical_obj = _read_json(canonical)
    trade_gate = canonical_obj.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"
    assert (
        "tp_v2_team_pipeline" in canonical_obj["plan_metadata"]["generator_id"]
    )
    assert len((canonical_obj.get("trading_plan") or {}).get("orders") or []) <= 3
