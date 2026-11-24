"""
文件路径：tests/unit/zservices/test_phaseC1_stable_reduce_signal_routing.py
文件名：test_phaseC1_stable_reduce_signal_routing.py
文件职责：保护 Phase C1 中 stable trader 的最小 held keep / add / reduce 语义从 trader -> trader snapshot -> team/default 融合层的透传，避免持仓观察/加仓/减仓意图在中间层被静默抹平。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _mapping_or_empty(value: object | None) -> dict[str, object]:
    return {} if value is None else _require_mapping(value)


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _patch_rl_serving_row(
    monkeypatch: pytest.MonkeyPatch,
    *,
    action_hint: str,
    target_position: float,
    current_position: float,
    seat_action_mode: str,
) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_rl_serving as rl_mod,
    )

    def _predict(**kwargs: object) -> dict[str, object]:
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "000001.SZ",
                    "action_hint": action_hint,
                    "target_position": float(target_position),
                    "current_position": float(current_position),
                    "delta_target_position": float(target_position - current_position),
                    "raw_strength": 0.8,
                    "confidence": 0.8,
                    "effective_selection_score": 1.0,
                    "selection_score_raw": 1.0,
                    "seat_action_mode": seat_action_mode,
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 8000.0,
                    "deployable_cash": 8000.0,
                    "sellable_shares": 1000.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                    "has_position": True,
                    "local_urgency_before_rebalance_scheduler": 0.8,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": f"rl_incumbent_target(slot=0,delta={float(target_position - current_position):.4f})",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
            },
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _predict)


def test_build_trader_signals_snapshot_preserves_reduce_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    monkeypatch.chdir(tmp_path)

    df = pd.DataFrame(
        [
            {"trade_date": "2026-01-21", "close": 10.0, "open": 10.0, "high": 10.1, "low": 9.9, "volume": 1.0},
            {"trade_date": "2026-01-22", "close": 10.1, "open": 10.1, "high": 10.2, "low": 10.0, "volume": 1.0},
            {"trade_date": "2026-01-23", "close": 10.2, "open": 10.2, "high": 10.3, "low": 10.1, "volume": 1.0},
        ]
    )
    monkeypatch.setattr(m, "try_load_local_ohlcv", lambda **kwargs: df)
    _patch_rl_serving_row(
        monkeypatch,
        action_hint="reduce",
        target_position=0.03,
        current_position=0.10,
        seat_action_mode="held_reduce",
    )


    sigs, diag = m.build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={"seats": {"stable": {"positions": {"000001.SZ": {"owner_trader": "stable", "shares_total": 1000.0, "sellable_shares": 1000.0, "locked_shares_today": 0.0, "avg_cost": 10.0}}}}},
    )

    row = sigs["000001.SZ"]
    assert _require_float(row["target_position"]) == 0.03
    assert row.get("local_intended_target_position_before_position_sizing") is not None
    assert "trader_intended_target_position" not in row
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("rank_reason") or "") == "rl_incumbent_target_position"
    assert str(diag.get("reason") or "") == "ok"
    lfs = _mapping_or_empty(_require_mapping(diag).get("learned_fields_summary"))
    assert _require_float(lfs.get("learning_fields_emitted_symbol_count") or 0) == 0
    assert _require_float(lfs.get("local_intended_target_position_before_position_sizing_count") or 0) == 0


def test_build_team_signals_preserves_reduce_target_from_owner_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    def _fake_build(
        snapshot: object,
        *,
        trader_type: object,
        **kwargs: object,
    ) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
        _ = snapshot, kwargs
        if str(trader_type) == "stable":
            return {
                "000001.SZ": {
                    "target_position": 0.03,
                    "signal_strength": 0.8,
                    "confidence": 0.8,
                    "policy_entry_score": 0.8,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "source_traders": ["stable"],
                    "raw_strength": 0.8,
                    "selection_score": 1.0,
                    "signal_action": "reduce",
                    "local_intended_target_position_before_position_sizing": 0.03,
                    "local_action_intent_before_h3_team_gate_orders": "reduce",
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                    "has_position": True,
                    "reasoning": "held_reduce_minimal(...)",
                }
            }, {"reason": "ok", "candidate_count": 1}
        return {}, {"reason": "ok", "candidate_count": 0}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        m,
        "build_fixed_equal_seat_weights",
        lambda **kwargs: ({"stable": 1.0}, {"status": "ok"}),
    )

    signals, diag = m.build_team_signals_from_trader_models(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        plan_inputs=None,
        account_config=None,
    )

    row = signals["000001.SZ"]
    assert _require_float(row["target_position"]) == 0.03
    assert _require_float(row["local_intended_target_position_before_position_sizing"]) == 0.03
    assert str(row.get("local_action_intent_before_h3_team_gate_orders") or "") == "reduce"
    assert "trader_intended_target_position" not in row
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("owner_trader") or "") == "stable"
    assert "team_reduce" in str(row.get("rank_reason") or "")
    assert str(diag.get("fallback_mode") or "") == "trader_models"


@pytest.mark.parametrize(
    ("trend_action", "trend_target", "trend_strength", "expected_sources"),
    [
        ("sell", 0.0, 0.9, ["stable", "trend"]),
        ("sell", 0.0, 0.0, ["stable"]),
        ("hold", 0.05, 0.9, ["stable"]),
        ("buy", 0.12, 0.9, ["stable"]),
        ("reduce", 0.02, 0.9, ["stable"]),
    ],
)
def test_team_force_sell_sources_contain_only_explicit_exit_contributors(
    monkeypatch: pytest.MonkeyPatch,
    trend_action: str,
    trend_target: float,
    trend_strength: float,
    expected_sources: list[str],
) -> None:
    from zservices.trading import trading_plan_generation_service as plan
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as team,
    )
    from zservices.trading.trading_policy_service import apply_trading_policy

    symbol = "600111.SH"

    def build(_snapshot: object, *, trader_type: str, **_kwargs: object) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
        if trader_type == "stable":
            action, target, strength = "sell", 0.0, 0.4
        else:
            action, target, strength = trend_action, trend_target, trend_strength
        return {
            symbol: {
                "signal_action": action,
                "target_position": target,
                "raw_strength": strength,
                "confidence": strength,
                "owner_trader": trader_type,
                "seat_id": trader_type,
                "has_position": True,
            },
        }, {}

    monkeypatch.setattr(plan, "get_unified_data_manager", lambda: None)
    monkeypatch.setattr(plan, "build_trader_signals_from_stock_selection_snapshot", build)
    # The facts-only readouts scan separate research artifacts; they do not control order intent.
    monkeypatch.setattr(team, "_load_team_learned_fields_verify_summary", lambda *_: {})
    monkeypatch.setattr(team, "_load_team_phase25_verify_summary", lambda **_: {})
    cfg = plan.TradingPlanGenerationConfig(enable_local_market_data_preflight=False)
    day = "2026-11-06"
    signals, _ = plan.build_team_signals_from_trader_models(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": [symbol]}, "trend": {"selected_symbols": [symbol]}}},
        as_of_date=day,
        cfg=cfg,
    )
    adjusted, _ = apply_trading_policy(
        as_of_date=day,
        cfg=cfg,
        signals=signals,
        market_env_evidence=None,
        portfolio={"cash": 6000.0, "total_value": 10000.0, "positions": {symbol: 0.4}},
        shares_by_symbol={symbol: 400.0},
    )
    for rows in (signals, adjusted):
        row = rows[symbol]
        assert row["rank_reason"] == "team_force_sell(owner_sell_signal_preserved)"
        assert row["signal_action"] == "sell"
        assert row["target_position"] == 0.0
        assert row["source_traders"] == expected_sources
        assert row.get("policy_scope", "seat") == "seat"


def test_build_trader_signals_snapshot_preserves_hold_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    monkeypatch.chdir(tmp_path)

    df = pd.DataFrame(
        [
            {"trade_date": "2026-01-21", "close": 10.0, "open": 10.0, "high": 10.1, "low": 9.9, "volume": 1.0},
            {"trade_date": "2026-01-22", "close": 10.1, "open": 10.1, "high": 10.2, "low": 10.0, "volume": 1.0},
            {"trade_date": "2026-01-23", "close": 10.2, "open": 10.2, "high": 10.3, "low": 10.1, "volume": 1.0},
        ]
    )
    monkeypatch.setattr(m, "try_load_local_ohlcv", lambda **kwargs: df)
    _patch_rl_serving_row(
        monkeypatch,
        action_hint="hold",
        target_position=0.10,
        current_position=0.10,
        seat_action_mode="held_keep",
    )

    # Inline account_config.seats is the only holdings fixture.

    sigs, diag = m.build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={"seats": {"stable": {"positions": {"000001.SZ": {"owner_trader": "stable", "shares_total": 1000.0, "sellable_shares": 1000.0, "locked_shares_today": 0.0, "avg_cost": 10.0}}}}},
    )

    row = sigs["000001.SZ"]
    assert _require_float(row["target_position"]) == 0.10
    assert str(row.get("signal_action") or "") == "hold"
    assert str(row.get("seat_action_mode") or "") == "held_keep"
    assert row.get("local_intended_target_position_before_position_sizing") is not None
    assert str(diag.get("reason") or "") == "ok"


def test_build_team_signals_preserves_hold_target_from_owner_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    def _fake_build(
        snapshot: object,
        *,
        trader_type: object,
        **kwargs: object,
    ) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
        _ = snapshot, kwargs
        if str(trader_type) == "stable":
            return {
                "000001.SZ": {
                    "target_position": 0.10,
                    "signal_strength": 0.8,
                    "confidence": 0.8,
                    "policy_entry_score": 0.8,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "source_traders": ["stable"],
                    "raw_strength": 0.8,
                    "selection_score": 1.0,
                    "selection_score_raw": 1.0,
                    "effective_selection_score": 1.0,
                    "signal_action": "hold",
                    "seat_action_mode": "held_keep",
                    "local_intended_target_position_before_position_sizing": 0.10,
                    "local_action_intent_before_h3_team_gate_orders": "hold",
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                    "has_position": True,
                    "reasoning": "held_keep_minimal(...)",
                }
            }, {"reason": "ok", "candidate_count": 1}
        return {}, {"reason": "ok", "candidate_count": 0}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        m,
        "build_fixed_equal_seat_weights",
        lambda **kwargs: ({"stable": 1.0}, {"status": "ok"}),
    )

    signals, diag = m.build_team_signals_from_trader_models(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        plan_inputs=None,
        account_config=None,
    )

    row = signals["000001.SZ"]
    assert _require_float(row["target_position"]) == 0.10
    assert str(row.get("signal_action") or "") == "hold"
    assert str(row.get("seat_action_mode") or "") == "held_keep"
    assert _require_float(row["local_intended_target_position_before_position_sizing"]) == 0.10
    assert str(row.get("local_action_intent_before_h3_team_gate_orders") or "") == "hold"
    assert str(row.get("owner_trader") or "") == "stable"
    assert "team_hold" in str(row.get("rank_reason") or "")
    assert str(diag.get("fallback_mode") or "") == "trader_models"


def test_build_trader_signals_snapshot_preserves_held_add_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    monkeypatch.chdir(tmp_path)

    df = pd.DataFrame(
        [
            {"trade_date": "2026-01-21", "close": 10.0, "open": 10.0, "high": 10.1, "low": 9.9, "volume": 1.0},
            {"trade_date": "2026-01-22", "close": 10.1, "open": 10.1, "high": 10.2, "low": 10.0, "volume": 1.0},
            {"trade_date": "2026-01-23", "close": 10.2, "open": 10.2, "high": 10.3, "low": 10.1, "volume": 1.0},
        ]
    )
    monkeypatch.setattr(m, "try_load_local_ohlcv", lambda **kwargs: df)
    _patch_rl_serving_row(
        monkeypatch,
        action_hint="buy",
        target_position=0.05,
        current_position=0.02,
        seat_action_mode="active_buy",
    )


    sigs, diag = m.build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={"seats": {"stable": {"positions": {"000001.SZ": {"owner_trader": "stable", "shares_total": 1000.0, "sellable_shares": 1000.0, "locked_shares_today": 0.0, "avg_cost": 10.0, "has_position": True}}}}},
    )

    row = sigs["000001.SZ"]
    assert row.get("local_intended_target_position_before_position_sizing") is not None
    assert "trader_intended_target_position" not in row
    assert bool(row.get("has_position")) is True
    assert _require_float(row["sellable_shares"]) == 1000.0
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert str(row.get("reasoning") or "").startswith("rl_incumbent_target(")
    assert str(diag.get("reason") or "") == "ok"


def test_build_team_signals_preserves_held_add_evidence_from_owner_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    def _fake_build(
        snapshot: object,
        *,
        trader_type: object,
        **kwargs: object,
    ) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
        _ = snapshot, kwargs
        if str(trader_type) == "stable":
            return {
                "000001.SZ": {
                    "target_position": 0.05,
                    "signal_strength": 0.8,
                    "confidence": 0.8,
                    "policy_entry_score": 0.8,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "source_traders": ["stable"],
                    "raw_strength": 0.8,
                    "selection_score": 1.0,
                    "local_intended_target_position_before_position_sizing": 0.05,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                    "has_position": True,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "reasoning": "held_add_minimal(...)",
                }
            }, {"reason": "ok", "candidate_count": 1}
        return {}, {"reason": "ok", "candidate_count": 0}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        m,
        "build_fixed_equal_seat_weights",
        lambda **kwargs: ({"stable": 1.0}, {"status": "ok"}),
    )

    signals, diag = m.build_team_signals_from_trader_models(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        plan_inputs=None,
        account_config=None,
    )

    row = signals["000001.SZ"]
    assert _require_float(row["target_position"]) > 0.0
    assert str(row.get("owner_trader") or "") == "stable"
    assert bool(row.get("has_position")) is True
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert bool(row.get("seat_state_applied")) is True
    assert "held_add_minimal" in str(row.get("reasoning") or "")
    assert str(diag.get("fallback_mode") or "") == "trader_models"
