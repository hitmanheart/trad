from __future__ import annotations

import importlib
import json
from pathlib import Path

import pandas as pd
import pytest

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


def _install_fake_rl_serving(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as tpg

    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    df = pd.DataFrame({"close": pd.Series(range(1, 81), dtype="float64"), "volume": 1000.0})

    monkeypatch.setattr(tpg, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(tpg, "try_load_local_ohlcv", lambda **kwargs: df)

    def _fake_rl_serving(**kwargs):  # noqa: ANN001
        trader_type = str(kwargs.get("trader_type") or "")
        symbol = str((kwargs.get("ranked_symbols") or ["AAA.SZ"])[0] or "AAA.SZ")
        return (
            {
                symbol: {
                    "target_position": 0.10,
                    "signal_strength": 0.70,
                    "confidence": 0.82,
                    "policy_entry_score": 0.82,
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "source_traders": [trader_type],
                    "owner_trader": trader_type,
                    "seat_id": trader_type,
                    "raw_strength": 0.70,
                    "selection_score": 0.90,
                    "selection_score_raw": 0.90,
                    "effective_selection_score": 0.90,
                    "rank_reason": "rl_incumbent_target_position",
                    "signal_action": "buy",
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "reasoning": f"{trader_type}_rl_buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.10,
                    "local_urgency_before_rebalance_scheduler": 0.90,
                    "local_urgency_source": "rl_target_gap_v1",
                    "decision_source": "trader_rl_incumbent_serving",
                    "local_intended_target_position_before_position_sizing": 0.10,
                    "training_run_id": f"rl_{trader_type}_001",
                    "training_manifest_path": f"runtime_data/training_runs/rl_{trader_type}_001/manifest.json",
                    "rl_manifest_path": f"runtime_data/training_runs/rl_{trader_type}_001/manifest.json",
                    "rl_artifact_id": f"artifact-{trader_type}-001",
                }
            },
            {
                "reason": "ok",
                "rl_serving_summary": {
                    "status": "ready",
                    "decision_source": "trader_rl_incumbent_serving",
                    "artifact_id": f"artifact-{trader_type}-001",
                },
                "learned_fields_summary": {
                    "hook_present": False,
                    "learning_fields_emitted_symbol_count": 0,
                    "local_intended_target_position_before_position_sizing_count": 0,
                    "local_urgency_before_rebalance_scheduler_count": 0,
                    "training_reference_count": 0,
                    "training_evidence_ready_count": 0,
                    "shadow_symbol_count": 0,
                },
            },
        )

    monkeypatch.setattr(rl_mod, "try_build_trader_signals_from_rl_serving", _fake_rl_serving)


def _install_trade_gate_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trade_gate_service as trade_gate_service

    monkeypatch.setattr(
        trade_gate_service,
        "_configured_trade_gate_factory",
        trade_gate_service.TradeGateServiceFactory(),
    )


def test_prefer_governed_output_writes_canonical_and_preserves_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_trade_gate_factory(monkeypatch)
    _install_fake_rl_serving(monkeypatch)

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
    legacy_baseline = out_dir / "trading_plan_baseline_stable.json"
    governed_parallel = out_dir / "trading_plan_governed_stable.json"

    assert canonical.exists()
    assert not legacy_baseline.exists()
    assert governed_parallel.exists()

    canonical_obj = _read_json(canonical)

    trade_gate = canonical_obj.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"

    assert canonical_obj["plan_metadata"]["governed"] is True
    assert "tp_v1_governed" in canonical_obj["plan_metadata"]["generator_id"]
    # Guard: per-trader orders are bounded by config default.
    assert len((canonical_obj.get("trading_plan") or {}).get("orders") or []) <= 3


def test_default_behavior_keeps_baseline_canonical_and_writes_parallel_governed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_trade_gate_factory(monkeypatch)
    _install_fake_rl_serving(monkeypatch)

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
    legacy_baseline = out_dir / "trading_plan_baseline_stable.json"
    governed_parallel = out_dir / "trading_plan_governed_stable.json"

    assert canonical.exists()
    assert not legacy_baseline.exists()
    assert governed_parallel.exists()

    canonical_obj = _read_json(canonical)
    trade_gate = canonical_obj.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"
    assert (
        "tp_v2_team_pipeline" in canonical_obj["plan_metadata"]["generator_id"]
    )
    assert len((canonical_obj.get("trading_plan") or {}).get("orders") or []) <= 3
