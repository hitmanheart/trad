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


def test_order_builder_uses_frozen_prices_without_loading_data_manager(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(
        m,
        "get_unified_data_manager",
        lambda: pytest.fail("frozen-price compilation must not load current market data"),
    )
    monkeypatch.setattr(
        m,
        "try_get_last_close_price",
        lambda **_kwargs: pytest.fail("frozen-price compilation must not query current prices"),
    )

    orders, diagnostics = m.build_executable_orders_from_signals(
        as_of_date="2026-01-05",
        cfg=m.TradingPlanGenerationConfig(
            total_value_default=100_000.0,
            max_position_size=1.0,
            enable_local_market_data_preflight=False,
        ),
        portfolio={"cash": 100_000.0, "total_value": 100_000.0},
        shares_by_symbol={},
        signals={
            "000001.SZ": {
                "target_position": 0.2,
                "owner_trader": "A",
                "seat_id": "A",
            }
        },
        seat_state_snapshot={
            "seats": {
                "A": {
                    "owner_trader": "A",
                    "status": "active",
                    "cash": 100_000.0,
                    "approved_buying_power": 100_000.0,
                    "deployable_cash": 100_000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
        frozen_price_by_symbol={"000001.SZ": 10.0},
    )

    assert orders
    assert diagnostics["data_manager"] == {"reason": "frozen_price_by_symbol"}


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


def test_equal_seat_order_sizing_does_not_depend_on_team_cash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(
        m,
        "try_get_last_close_price",
        lambda data_manager, symbol, as_of_date: 133.48,
    )
    cfg = m.TradingPlanGenerationConfig(
        enable_local_market_data_preflight=False,
    )
    signals = {
        "300395.SZ": {
            "target_position": 0.09,
            "owner_trader": "explorer",
            "seat_id": "explorer",
        }
    }
    seat_state_snapshot = {
        "seats": {
            "explorer": {
                "owner_trader": "explorer",
                "status": "active",
                "approved_buying_power": 45_000.0,
                "deployable_cash": 45_000.0,
                "reserved_cash": 0.0,
                "seat_to_account_position_scale": 0.225,
                "feature_snapshot": {"total_capital_estimate": 45_000.0},
            }
        }
    }

    high_cash_orders, high_cash_diag = m.build_executable_orders_from_signals(
        as_of_date="2026-06-24",
        cfg=cfg,
        portfolio={"cash": 152_305.0, "total_value": 198_793.0},
        shares_by_symbol={},
        signals=signals,
        seat_state_snapshot=seat_state_snapshot,
        enable_rebalance=False,
    )
    low_cash_orders, low_cash_diag = m.build_executable_orders_from_signals(
        as_of_date="2026-06-24",
        cfg=cfg,
        portfolio={"cash": 1_000.0, "total_value": 199_059.0},
        shares_by_symbol={},
        signals=signals,
        seat_state_snapshot=seat_state_snapshot,
        enable_rebalance=False,
    )

    assert high_cash_orders == low_cash_orders
    assert len(low_cash_orders) == 1
    assert int(low_cash_orders[0]["quantity"]) == 100
    assert low_cash_diag["cash_before"] == pytest.approx(45_000.0)
    assert low_cash_diag["decision_value"] == pytest.approx(200_000.0)
    assert (
        low_cash_diag["decision_value_source"]
        == "explicit_equal_seat_capital_div_position_scale"
    )
    assert high_cash_diag["decision_value"] == pytest.approx(200_000.0)


def test_order_builder_allows_sell_then_buy_with_same_seat_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(
        m,
        "try_get_last_close_price",
        lambda data_manager, symbol, as_of_date: 10.0,
    )

    cfg = m.TradingPlanGenerationConfig(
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


@pytest.mark.parametrize(
    ("cash", "allow_buy", "expected_quantity", "expected_blocked"),
    [
        (0.0, True, 0, 1),
        (500.0, True, 0, 1),
        (1000.0, True, 0, 1),
        (1010.2, True, 0, 1),
        (1011.0, True, 100, 0),
        (2000.0, True, 100, 0),
        (500.0, False, 0, 0),
    ],
)
def test_order_builder_records_account_cash_blocked_buy_without_double_counting(
    cash: float,
    allow_buy: bool,
    expected_quantity: int,
    expected_blocked: int,
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    results = [m.build_executable_orders_from_signals(
        as_of_date="2026-01-05",
        cfg=m.TradingPlanGenerationConfig(
            max_position_size=1.0, enable_local_market_data_preflight=False,
        ),
        portfolio={"cash": cash, "total_value": cash + 10000.0},
        shares_by_symbol={"000002.SZ": 1000.0},
        signals={"000001.SZ": {"target_position": 0.2}},
        risk_hard_limits={"trade_permissions": {
            "allow_new_buy": allow_buy, "allow_reduce_sell": True, "allow_hold": True,
        }},
        enable_rebalance=False,
        frozen_price_by_symbol={"000001.SZ": 10.0, "000002.SZ": 10.0},
    ) for _ in range(2)]
    (orders, diag), (repeated_orders, repeated_diag) = results

    assert [row["quantity"] for row in orders] == ([expected_quantity] if expected_quantity else [])
    assert _int_or_zero(diag.get("buy_qty_blocked_count")) == expected_blocked
    assert _int_or_zero(diag.get("buy_lot_size_blocked_count")) == 0
    assert _int_or_zero(diag.get("seat_budget_buy_qty_blocked_count")) == 0
    assert _float_or_zero(diag.get("cash_after")) >= 0.0
    assert repeated_orders == orders
    assert repeated_diag == diag
    if expected_blocked:
        summary = m.build_executable_orders_summary(diag)
        assert summary["reason_code"] == ("no_orders_no_cash" if cash == 0 else "no_orders_buy_qty_blocked")


def test_order_builder_does_not_attribute_unchanged_holdings_to_zero_cash() -> None:
    from zservices.trading import trading_plan_generation_service as m

    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-05",
        cfg=m.TradingPlanGenerationConfig(max_position_size=1.0, enable_local_market_data_preflight=False),
        portfolio={"cash": 0.0, "total_value": 10_000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={"000001.SZ": {"target_position": 1.0}},
        enable_rebalance=False,
        frozen_price_by_symbol={"000001.SZ": 10.0},
    )

    assert orders == []
    assert m.build_executable_orders_summary(diag)["reason_code"] == "no_orders"


def test_order_builder_records_cash_feasible_sub_lot_buy_as_blocked_diagnostic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 100.0)

    orders, diag = m.build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=m.TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        portfolio={"cash": 100_000.0, "total_value": 100_000.0},
        shares_by_symbol={},
        signals={"000001.SZ": {"target_position": 0.05}},
        enable_rebalance=False,
    )

    assert orders == []
    assert _int_or_zero(diag.get("buy_qty_blocked_count")) == 1
    assert _int_or_zero(diag.get("buy_lot_size_blocked_count")) == 1
    preview = diag.get("buy_lot_size_blocked_preview")
    assert isinstance(preview, list) and len(preview) == 1
    blocked = _mapping_or_empty(preview[0])
    assert blocked.get("symbol") == "000001.SZ"
    assert blocked.get("price") == pytest.approx(100.0)
    assert blocked.get("lot_size") == 100
    assert blocked.get("requested_buy_quantity") == 50
    assert blocked.get("one_lot_notional") == pytest.approx(10_000.0)
    assert blocked.get("one_lot_cost_with_fees") == pytest.approx(10_003.2)
    assert blocked.get("reason") == "target_delta_below_one_lot"
    summary = _mapping_or_empty(diag.get("summary"))
    assert summary.get("reason_code") == "no_orders_lot_size_blocked"


@pytest.mark.parametrize(("target_quantity", "budget", "expected"), [
    (199, 100_000.0, 0), (200, 100_000.0, 200),
    (201, 100_000.0, 201), (299, 2011.0, 201), (299, 1999.0, 0),
])
def test_star_builder_formal_validator_named_seat_execution_chain(
    target_quantity: int, budget: float, expected: int,
) -> None:
    from zservices.trading import named_seat_order_execution as execution, trading_plan_generation_service as m
    from zservices.trading.formal_daily_execution_service import _validate_formal_orders

    symbol = "688001.SH"
    orders, diagnostics = m.build_executable_orders_from_signals(
        as_of_date="2026-01-05",
        cfg=m.TradingPlanGenerationConfig(max_position_size=1.0, enable_local_market_data_preflight=False),
        portfolio={"cash": 100_000.0, "total_value": 100_000.0}, shares_by_symbol={},
        signals={symbol: {"target_position": target_quantity / 10_000.0, "owner_trader": "stable", "seat_id": "stable"}},
        seat_state_snapshot={"seats": {"stable": {
            "owner_trader": "stable", "status": "active", "cash": 100_000.0,
            "approved_buying_power": budget, "deployable_cash": budget, "reserved_cash": 0.0,
        }}},
        frozen_price_by_symbol={symbol: 10.0},
    )
    assert [row["quantity"] for row in orders] == ([expected] if expected else [])
    assert all(row.get("lot_size") == 1 for row in orders)
    assert _float_or_zero(diagnostics.get("cash_after")) >= 0.0
    validated = _validate_formal_orders(plan={
        "plan_metadata": {"as_of_date": "2026-01-05"}, "trading_plan": {"orders": orders},
    }, plan_date="2026-01-05")
    result = execution.execute_named_seat_orders_at_open(
        prior_snapshot={"as_of_date": "2026-01-05", "seat_cash_by_id": {"stable": budget}, "positions": {}},
        orders=validated, plan_date="2026-01-05", execution_date="2026-01-06", commission=0.0, slippage=0.0,
        execution_market_snapshot={
            "schema_version": execution.NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
            "plan_date": "2026-01-05", "execution_date": "2026-01-06",
            "daily_by_symbol": {symbol: {"symbol": symbol, "open": 10.0, "high": 10.2, "low": 9.8, "close": 10.1, "volume": 100000.0, "previous_close": 10.0}},
            "limits": {symbol: {"up_limit": 12.0, "down_limit": 8.0}}, "suspended_symbols": [],
            "calendar": {"trading_days": ["2026-01-05", "2026-01-06"]},
        },
    )
    fills = result.get("fills")
    assert isinstance(fills, list)
    assert [_float_or_zero(_mapping_or_empty(row).get("quantity")) for row in fills] == ([float(expected)] if expected else [])


def test_star_minimum_buy_diagnostic_and_offline_facts_use_submission_contract() -> None:
    from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
    from zservices.trading.trading_plan_offline_evaluation_service import _build_execution_snapshot
    from zservices.trading.trading_policy_service import _estimate_min_executable_buy_delta

    assert _estimate_min_executable_buy_delta(
        symbol="688001.SH", total_value=10_000.0, price_by_symbol={"688001.SH": 10.0},
    ) == pytest.approx(0.2)
    assert _estimate_min_executable_buy_delta(
        symbol="000001.SZ", total_value=10_000.0, price_by_symbol={"000001.SZ": 10.0},
    ) == pytest.approx(0.1)
    facts = _build_execution_snapshot(commission=0.0, slippage=0.0)
    rules = _mapping_or_empty(_mapping_or_empty(facts.get("venue")).get("rules"))
    assert rules.get("buy_quantity_contract_version") == BUY_QUANTITY_CONTRACT_VERSION
    assert "lot_size_buy_multiple_of_100" not in rules
