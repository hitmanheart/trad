"""
文件路径：tests/unit/zservices/test_trading_plan_order_builder.py
文件名：test_trading_plan_order_builder.py
文件职责：
- 回归保护：订单层必须尊重席位预算，避免产生注定会被执行层拒绝的买单；
- 验证同席位卖出释放资金后，后续买单仍可复用释放的预算。
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (str, int, float)):
        return int(value)
    return 0


def _float_or_zero(value: object) -> float:
    if isinstance(value, (str, int, float)):
        return float(value)
    return 0.0


def test_order_builder_accepts_bayes_kelly_sized_signal_with_nonfuture_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    cfg = m.TradingPlanGenerationConfig(
        total_value_default=100_000.0,
        max_position_size=0.4,
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
        position_sizing_candidate_behavior_allowed_override=True,
    )
    signals = {
        "000001.SZ": {
            "target_position": 0.20,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
            "owner_trader": "trend",
            "seat_id": "trend",
            "reward": 1.23,
            "observation": {"kept": True},
            "action_space": ["hold", "buy"],
            "training_label": "rl_label_kept",
        }
    }
    current_shares_by_symbol = {"000001.SZ": 1000.0}
    baseline_orders, baseline_order_diag = m.build_executable_orders_from_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        portfolio={"cash": 100_000.0, "total_value": 100_000.0},
        shares_by_symbol=current_shares_by_symbol,
        signals=signals,
        seat_state_snapshot={
            "seats": {
                "trend": {
                    "owner_trader": "trend",
                    "status": "active",
                    "approved_buying_power": 100_000.0,
                    "deployable_cash": 100_000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )
    policy: dict[str, object] = {
        "status": "ok",
        "inputs": {"max_age_days": 21},
        "evidence": {"window_end_max": "2026-03-02"},
        "diagnostics": {"ready_for_governed_enforce": True},
        "decision": {"mode_selected": "bayes_kelly", "reason": "manual_authorized_small_scope"},
    }
    calibration = {
        "inputs": {
            "bucket_edges": [0.0, 1.0],
            "window_end_latest": "2026-03-02",
            "max_age_days": 21,
        },
        "results": {
            "default": {
                "60": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            "expected_net_return_p10": 0.03,
                            "expected_net_return_p90": 0.20,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }
    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-03-02",
            "posteriors": {"trend": {"60": {"edge": {"lcb": 0.06}}}},
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    sized_signals, sizing_diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence={"status": "success", "annualized_volatility_by_symbol": {"000001.SZ": 0.3}},
        mode_requested="auto",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
        mode_policy_evidence=policy,
    )
    assert sizing_diag["mode_effective"] == "bayes_kelly"
    assert sizing_diag["apply_mode_effective"] == "enforce"
    inputs = _mapping_or_empty(sizing_diag.get("inputs"))
    assert _int_or_zero(inputs.get("mode_policy_age_days_vs_as_of")) == 0
    assert _int_or_zero(inputs.get("posterior_age_days_vs_as_of")) == 0
    assert _int_or_zero(inputs.get("calibration_age_days_vs_as_of")) == 0
    assert abs(_float_or_zero(sized_signals["000001.SZ"].get("target_position")) - 0.20) < 1e-9
    assert sized_signals["000001.SZ"]["reward"] == signals["000001.SZ"]["reward"]
    assert sized_signals["000001.SZ"]["observation"] == signals["000001.SZ"]["observation"]
    assert sized_signals["000001.SZ"]["action_space"] == signals["000001.SZ"]["action_space"]
    assert sized_signals["000001.SZ"]["training_label"] == signals["000001.SZ"]["training_label"]

    orders, order_diag = m.build_executable_orders_from_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        portfolio={"cash": 100_000.0, "total_value": 100_000.0},
        shares_by_symbol=current_shares_by_symbol,
        signals=sized_signals,
        seat_state_snapshot={
            "seats": {
                "trend": {
                    "owner_trader": "trend",
                    "status": "active",
                    "approved_buying_power": 100_000.0,
                    "deployable_cash": 100_000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )

    assert order_diag["status"] == "success"
    assert order_diag["order_count"] == 1
    assert order_diag["summary"]["reason_code"] == "buy_only"
    assert baseline_order_diag["status"] == "success"
    assert baseline_order_diag["order_count"] == 1
    assert orders[0]["symbol"] == "000001.SZ"
    assert orders[0]["action"] == "buy"
    assert int(orders[0]["quantity"]) > 0
    assert int(orders[0]["quantity"]) == int(baseline_orders[0]["quantity"])
    assert float(orders[0]["value"]) == float(baseline_orders[0]["value"])
    baseline_planned_shares = float(current_shares_by_symbol["000001.SZ"]) + float(baseline_orders[0]["quantity"])
    sized_planned_shares = float(current_shares_by_symbol["000001.SZ"]) + float(orders[0]["quantity"])
    assert baseline_planned_shares == 2200.0
    assert sized_planned_shares == 2200.0
    assert sized_planned_shares == baseline_planned_shares > float(current_shares_by_symbol["000001.SZ"])


def test_order_builder_bayes_kelly_uses_ready_20d_when_60d_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    cfg = m.TradingPlanGenerationConfig(
        total_value_default=100_000.0,
        max_position_size=0.4,
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
        position_sizing_candidate_behavior_allowed_override=True,
    )
    signals = {
        "000001.SZ": {
            "target_position": 0.20,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
            "owner_trader": "trend",
            "seat_id": "trend",
        }
    }
    policy: dict[str, object] = {
        "status": "ok",
        "inputs": {"max_age_days": 21},
        "evidence": {"window_end_max": "2026-03-02"},
        "diagnostics": {"ready_for_governed_enforce": True},
        "decision": {"mode_selected": "bayes_kelly", "reason": "manual_authorized_small_scope"},
    }
    calibration = {
        "inputs": {"bucket_edges": [0.0, 1.0], "window_end_latest": "2026-03-02", "max_age_days": 21},
        "results": {
            "default": {
                "20": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            "expected_net_return_p10": 0.03,
                            "expected_net_return_p90": 0.20,
                        }
                    ]
                },
                "60": {"buckets": []},
            }
        },
        "diagnostics": {
            "status": "success",
            "reason": "ok",
            "ready_for_governed_enforce": True,
            "ready_horizons": [20],
        },
    }
    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-03-02",
            "posteriors": {"trend": {"20": {"edge": {"lcb": 0.06}}}},
            "diagnostics": {"ready_horizons": [20]},
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    sized_signals, sizing_diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence={"status": "success", "annualized_volatility_by_symbol": {"000001.SZ": 0.3}},
        mode_requested="auto",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
        mode_policy_evidence=policy,
    )

    assert sizing_diag["mode_effective"] == "bayes_kelly"
    bayes_gate = _mapping_or_empty(sizing_diag.get("bayes_gate"))
    assert _int_or_zero(bayes_gate.get("selected_horizon_days")) == 20
    per_symbol = _mapping_or_empty(sizing_diag.get("per_symbol"))
    symbol_diag = _mapping_or_empty(per_symbol.get("000001.SZ"))
    edge = _mapping_or_empty(symbol_diag.get("bayes_edge"))
    assert _int_or_zero(edge.get("horizon_days")) == 20
    assert abs(_float_or_zero(sized_signals["000001.SZ"].get("target_position")) - 0.20) < 1e-9


def test_order_builder_caps_buys_by_seat_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 30000.0, "total_value": 30000.0},
        shares_by_symbol={},
        signals={
            "000001.SZ": {"target_position": 0.8, "owner_trader": "stable", "seat_id": "stable"},
            "000002.SZ": {"target_position": 0.8, "owner_trader": "stable", "seat_id": "stable"},
        },
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "approved_buying_power": 5000.0,
                    "deployable_cash": 5000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )

    total_buy_value = sum(float(row.get("value") or 0.0) for row in orders if str(row.get("action") or "") == "buy")
    assert total_buy_value <= 5000.0 + 1e-9
    guard = _mapping_or_empty(diag.get("seat_budget_guard"))
    assert guard.get("enabled") is True
    assert str(guard.get("constraint_role") or "") == "execution_constraint_input"
    assert str(guard.get("consumer") or "") == "order_builder"
    assert _int_or_zero(diag.get("seat_budget_buy_qty_adjusted_count")) >= 1


def test_order_builder_allows_sell_then_buy_with_same_seat_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(
        m,
        "try_get_last_close_price",
        lambda data_manager, symbol, as_of_date: 10.0,
    )

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 0.0, "total_value": 10000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={
            "000001.SZ": {"target_position": 0.0, "owner_trader": "stable", "seat_id": "stable"},
            "000002.SZ": {"target_position": 0.5, "owner_trader": "stable", "seat_id": "stable"},
        },
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "approved_buying_power": 0.0,
                    "deployable_cash": 0.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )

    actions = [str(row.get("action") or "") for row in orders]
    assert "sell" in actions
    assert "buy" in actions
    guard = _mapping_or_empty(diag.get("seat_budget_guard"))
    remaining = _mapping_or_empty(guard.get("remaining_by_seat"))
    assert _float_or_zero(remaining.get("stable")) >= 0.0


def test_order_builder_sell_proceeds_first_cover_negative_seat_cash(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(
        m,
        "try_get_last_close_price",
        lambda data_manager, symbol, as_of_date: 10.0,
    )

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 10000.0, "total_value": 60000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={
            "000001.SZ": {"target_position": 0.0, "owner_trader": "stable", "seat_id": "stable"},
            "000002.SZ": {"target_position": 0.5, "owner_trader": "stable", "seat_id": "stable"},
        },
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "cash": -15000.0,
                    "approved_buying_power": 0.0,
                    "deployable_cash": 0.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )

    actions = [str(row.get("action") or "") for row in orders]
    assert "sell" in actions
    assert "buy" not in actions
    guard = _mapping_or_empty(diag.get("seat_budget_guard"))
    offsets = _mapping_or_empty(guard.get("negative_cash_offset_by_seat"))
    assert _float_or_zero(offsets.get("stable")) > 0.0


def test_order_builder_does_not_auto_sell_unmentioned_holdings(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 10000.0, "total_value": 20000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={"000002.SZ": {"target_position": 0.2, "owner_trader": "stable", "seat_id": "stable"}},
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "approved_buying_power": 10000.0,
                    "deployable_cash": 10000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=True,
    )

    assert all(row.get("symbol") != "000001.SZ" for row in orders)
    assert all(str(row.get("action") or "") != "sell" for row in orders)
    assert _int_or_zero(diag.get("auto_sell_added")) == 0
    assert _int_or_zero(diag.get("auto_sell_skipped_unmentioned_holdings")) == 1
    assert diag.get("auto_sell_unmentioned_holdings_policy") == "disabled_requires_explicit_sell_signal"


def test_order_builder_formal_default_rebalance_scheduler_uses_static_urgency_v1(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    cfg = m.TradingPlanGenerationConfig(
        total_value_default=100_000.0,
        max_position_size=0.4,
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-06-04",
        cfg=cfg,
        portfolio={"cash": 100_000.0, "total_value": 100_000.0},
        shares_by_symbol={},
        signals={
            "000001.SZ": {
                "target_position": 0.2,
                "policy_entry_score": 1.0,
                "team_score": 1.0,
                "owner_trader": "trend",
                "seat_id": "trend",
            }
        },
        seat_state_snapshot={
            "seats": {
                "trend": {
                    "owner_trader": "trend",
                    "status": "active",
                    "approved_buying_power": 100_000.0,
                    "deployable_cash": 100_000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=True,
    )

    sched = _mapping_or_empty(diag.get("rebalance_scheduler"))
    per_symbol = _mapping_or_empty(sched.get("per_symbol"))
    row = _mapping_or_empty(per_symbol.get("000001.SZ"))

    assert sched.get("mode_requested") == "static_urgency_v1"
    assert sched.get("mode_effective") == "static_urgency_v1"
    assert sched.get("apply_mode_effective") == "enforce"
    assert row.get("local_urgency_source") == "static_urgency_v1_baseline"
    assert abs(_float_or_zero(row.get("scheduled_target_today")) - 0.1) < 1e-9
    assert len(orders) == 1
    assert orders[0]["symbol"] == "000001.SZ"
    assert orders[0]["action"] == "buy"
    assert int(orders[0]["quantity"]) == 1000


def test_order_builder_allows_sell_but_blocks_buy_under_risk_sell_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(
        m,
        "try_get_last_close_price",
        lambda data_manager, symbol, as_of_date: 10.0,
    )

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 0.0, "total_value": 20000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={
            "000001.SZ": {"target_position": 0.0, "owner_trader": "stable", "seat_id": "stable"},
            "000002.SZ": {"target_position": 0.4, "owner_trader": "stable", "seat_id": "stable"},
        },
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "approved_buying_power": 5000.0,
                    "deployable_cash": 5000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        risk_hard_limits={
            "status": "risk_blocked",
            "effective_position_limit": 0.0,
            "trade_permissions": {
                "allow_new_buy": False,
                "allow_reduce_sell": True,
                "allow_hold": True,
                "permission_mode": "sell_only",
            },
        },
        enable_rebalance=False,
    )

    actions = [str(row.get("action") or "") for row in orders]
    assert actions == ["sell"]
    permissions = _mapping_or_empty(diag.get("risk_trade_permissions"))
    assert permissions.get("permission_mode") == "sell_only"
    assert _int_or_zero(diag.get("risk_permission_buy_blocked_count")) >= 1
    assert _int_or_zero(diag.get("risk_permission_sell_blocked_count")) == 0


def test_order_builder_blocks_buy_when_snapshot_budget_is_zero_even_if_signal_has_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 30.0)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 30000.0, "total_value": 100000.0},
        shares_by_symbol={},
        signals={
            "000001.SZ": {
                "target_position": 0.4,
                "owner_trader": "trend",
                "seat_id": "trend",
                "seat_budget_ok": True,
                "approved_buying_power": 5000.0,
                "deployable_cash": 5000.0,
            },
        },
        seat_state_snapshot={
            "seats": {
                "trend": {
                    "owner_trader": "trend",
                    "status": "limited",
                    "approved_buying_power": 5000.0,
                    "deployable_cash": 5000.0,
                    "reserved_cash": 0.0,
                    "constraints_applied": ["no_owned_signals_today"],
                }
            }
        },
        enable_rebalance=False,
    )

    buys = [row for row in orders if str(row.get("action") or "") == "buy"]
    assert buys == []
    assert _int_or_zero(diag.get("seat_budget_buy_qty_blocked_count")) == 1
    assert "seat_budget_signal_fallback_count" not in diag
    assert "seat_budget_signal_fallback_preview" not in diag


def test_order_builder_carries_h3_formal_apply_contract_for_order_attribution(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    cfg = m.TradingPlanGenerationConfig(
        total_value_default=100_000.0,
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    h3_contract = {
        "status": "applied_held_signal_all_traders",
        "owner": "h3_independent_override",
        "mode": "all_held_signals",
        "trader": "trend",
        "current_held_action": "held_keep",
        "candidate_held_action": "held_reduce",
        "explained_signal_fields": [
            "seat_action_mode",
            "signal_action",
            "target_position",
            "target_pct",
            "action_hint",
            "projection",
        ],
        "before": {"target_position": 0.5, "action_hint": "hold"},
        "after": {"target_position": 0.2, "action_hint": "reduce"},
        "forbidden_fields_unchanged": [
            "reward",
            "observation",
            "action_space",
            "training_label",
            "serving_default_inputs",
        ],
    }
    h3_decision = {
        "stage": "h3_formal_owner_handoff",
        "mode": "all_held_signals_formal_apply",
        "owner": "h3_independent_override",
        "previous_owner": "rl_or_existing_adapter_held_mainline",
        "formal_behavior_delta_allowed": True,
        "behavior_changed": True,
    }

    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        portfolio={"cash": 100_000.0, "total_value": 100_000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={
            "000001.SZ": {
                "target_position": 0.2,
                "target_pct": 0.2,
                "signal_action": "reduce",
                "action_hint": "reduce",
                "seat_action_mode": "held_reduce",
                "owner_trader": "trend",
                "seat_id": "trend",
                "h3_formal_apply_contract": dict(h3_contract),
                "h3_held_main_decision": dict(h3_decision),
                "reward": {"kept": True},
                "observation": {"kept": True},
                "action_space": ["hold", "reduce"],
                "training_label": "kept",
            },
        },
        seat_state_snapshot={
            "seats": {
                "trend": {
                    "owner_trader": "trend",
                    "status": "active",
                    "approved_buying_power": 100_000.0,
                    "deployable_cash": 100_000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )

    assert diag["status"] == "success"
    assert diag["h3_formal_apply_contract_order_count"] == 1
    assert len(orders) == 1
    order = orders[0]
    assert order["symbol"] == "000001.SZ"
    assert order["action"] == "buy"
    assert order["owner_trader"] == "trend"
    assert order["h3_formal_apply_contract"] == h3_contract
    assert order["h3_formal_apply_contract_status"] == "applied_held_signal_all_traders"
    assert order["h3_formal_apply_contract_mode"] == "all_held_signals"
    assert order["h3_formal_apply_contract_owner"] == "h3_independent_override"
    assert order["h3_held_main_decision"] == h3_decision
    assert order["h3_held_main_decision_mode"] == "all_held_signals_formal_apply"
