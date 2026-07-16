from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date


def test_generate_trading_plan_for_date_no_candidates_writes_no_signals_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trade_gate_service as trade_gate_service

    monkeypatch.setattr(
        trade_gate_service,
        "_configured_trade_gate_factory",
        trade_gate_service.TradeGateServiceFactory(),
    )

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


def test_default_team_no_signals_must_not_invoke_trading_policy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as m, trading_policy_service as policy_mod

    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
                    "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
                    "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
                    "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    def _fake_build_team_signals(
        self,
        snapshot,
        *,
        as_of_date,
        market_env_trader_suggestions=None,
        plan_inputs=None,
        account_config=None,
    ):
        _ = (self, snapshot, as_of_date, market_env_trader_suggestions, plan_inputs, account_config)
        return {}, {"reason": "captured_no_team_signals"}

    def _unexpected_apply_trading_policy(**kwargs):  # noqa: ANN001
        raise AssertionError("TradingPolicy must not run when default/team already has no signals")

    monkeypatch.setattr(m.TeamDecisionCoordinator, "build_team_signals", _fake_build_team_signals)
    monkeypatch.setattr(policy_mod, "apply_trading_policy", _unexpected_apply_trading_policy)

    out_dir = tmp_path / "plans"
    generate_trading_plan_for_date(
        as_of_date="2026-04-17",
        trader_types=None,
        account_config={
            "total_value": 200000.0,
            "available_cash": 200000.0,
            "cash": 200000.0,
            "positions": {},
        },
        output_dir=str(out_dir),
        plan_inputs={
            "default": {
                "as_of_date": "2026-04-17",
                "trader_type": "default",
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
                },
            }
        },
        config=m.TradingPlanGenerationConfig(
            enable_local_market_data_preflight=False,
            enable_offline_eval_weights=False,
        ),
        prefer_governed_output=False,
    )

    assert (out_dir / "trading_plan_baseline.json").exists()
    payload = json.loads((out_dir / "trading_plan_final.json").read_text(encoding="utf-8"))
    trading_plan = payload.get("trading_plan") or {}
    assert str(trading_plan.get("status") or "").lower() == "no_signals"
    assert "captured_no_team_signals" in str(trading_plan.get("reason") or "")
    assert trading_plan.get("total_value") == 200000.0
