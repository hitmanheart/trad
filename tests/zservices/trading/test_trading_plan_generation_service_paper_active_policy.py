# tests/zservices/trading/test_trading_plan_generation_service_paper_active_policy.py

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    generate_trading_plan_for_date,
)
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path


def _write_stock_selection_snapshot(
    *,
    path: Path,
    by_trader: dict[str, tuple[list[str], list[float]]],
) -> None:
    snapshot: dict[str, Any] = {"stock_selection_by_trader": {}}
    for trader_type, (symbols, scores) in by_trader.items():
        snapshot["stock_selection_by_trader"][trader_type] = {
            "selected_symbols": list(symbols),
            "scores": list(scores),
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_current_formal_team_plan(out_dir: Path) -> dict[str, Any]:
    plan_path = resolve_current_formal_team_plan_path(out_dir)
    assert plan_path is not None
    assert plan_path.name == "trading_plan_final.json"
    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    return cast(dict[str, Any], payload)


def test_team_plan_does_not_auto_use_paper_active_trading_policy_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    formal_cfg = json.loads(Path("config/system/trading_policy_config.json").read_text(encoding="utf-8"))
    expected_policy_version = str(formal_cfg.get("policy_version") or "")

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
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> Any:
            _ = (symbol, start_date, end_date, with_indicators)
            n = 80
            close = pd.Series(range(1, n + 1), dtype="float64")
            return pd.DataFrame({"close": close, "volume": 1000.0})

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _DummyDM())
    monkeypatch.setattr(
        tpg,
        "predict_trader_rl_target_rows",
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
        "try_load_paper_active_trading_policy_override",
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

    full_plan = _read_current_formal_team_plan(out_dir)
    diag = full_plan.get("diagnostics") or {}
    tp = diag.get("trading_policy") or {}
    assert str(tp.get("policy_version") or "") == expected_policy_version
    assert str(((tp.get("config") or {}).get("source")) or "").endswith("config/system/trading_policy_config.json")

    src = diag.get("trading_policy_active_source") or {}
    assert str(src.get("path") or "").endswith("runtime_data/paper_active/trading_policy_config.json") is False


def test_team_plan_uses_explicit_trading_policy_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    import pandas as pd

    import zinfra.persistence.unified_data_manager as udm
    import zservices.trading.trading_plan_generation_service as tpg

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> Any:
            _ = (symbol, start_date, end_date, with_indicators)
            n = 80
            close = pd.Series(range(1, n + 1), dtype="float64")
            return pd.DataFrame({"close": close, "volume": 1000.0})

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _DummyDM())
    monkeypatch.setattr(
        tpg,
        "predict_trader_rl_target_rows",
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
        policy_config_override=override_cfg,
        policy_config_override_source="runtime_data/paper_active/trading_policy_config.json",
    )

    full_plan = _read_current_formal_team_plan(out_dir)
    diag = full_plan.get("diagnostics") or {}
    tp = diag.get("trading_policy") or {}
    assert str(tp.get("policy_version") or "") == "tp_policy_override_test"

    src = diag.get("trading_policy_active_source") or {}
    assert src.get("status") == "success"
    assert str(src.get("path") or "").endswith("runtime_data/paper_active/trading_policy_config.json")


def test_default_team_live_budget_uses_post_policy_signals_and_surfaces_mainline_diag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, dict[str, dict[str, float]]] = {}

    import pandas as pd

    import zinfra.persistence.unified_data_manager as udm
    import zservices.trading.trading_plan_generation_service as tpg
    import zservices.trading.trading_policy_service as policy_mod
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as plan_inputs_mod,
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> Any:
            _ = (symbol, start_date, end_date, with_indicators)
            n = 80
            close = pd.Series(range(1, n + 1), dtype="float64")
            return pd.DataFrame({"close": close, "volume": 1000.0})

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _DummyDM())
    monkeypatch.setattr(
        tpg,
        "predict_trader_rl_target_rows",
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

    def _fake_apply_trading_policy(**kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        signals = dict(kwargs.get("signals") or {})
        row = dict(signals.get("AAPL") or {})
        row["target_position"] = 0.03
        signals["AAPL"] = row
        return signals, {"status": "success", "policy_version": "tp_policy_test"}

    monkeypatch.setattr(policy_mod, "apply_trading_policy", _fake_apply_trading_policy)

    original_live_budget_builder = plan_inputs_mod._build_default_order_builder_plan_inputs_with_live_team_budget

    def _capture_live_budget_builder(**kwargs: Any) -> dict[str, Any] | None:
        captured["signals"] = dict(kwargs.get("signals") or {})
        return original_live_budget_builder(**kwargs)

    monkeypatch.setattr(
        plan_inputs_mod,
        "_build_default_order_builder_plan_inputs_with_live_team_budget",
        _capture_live_budget_builder,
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

    assert abs(float(((captured.get("signals") or {}).get("AAPL") or {}).get("target_position") or 0.0) - 0.03) < 1e-9

    full_plan = _read_current_formal_team_plan(out_dir)
    diag = full_plan.get("diagnostics") or {}
    pipeline = diag.get("mainline_behavior_pipeline") or {}
    execution = diag.get("execution_constraint_layer") or {}
    assert str(pipeline.get("formal_plan_context") or "") == "default_team_canonical"
    assert "order_builder_seat_budget_constraint" in list(pipeline.get("order_affecting_layers") or [])
    assert str(execution.get("consumer") or "") == "order_builder"
    assert "execution_constraint_input" in str(execution.get("team_seat_budget_semantics") or "")
