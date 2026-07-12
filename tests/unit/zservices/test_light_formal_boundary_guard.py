"""
文件路径：tests/unit/zservices/test_light_formal_boundary_guard.py
文件名：test_light_formal_boundary_guard.py
文件职责：保护 light formal 收口后的正式边界，防止已退役的账户级策略改写重新回流正式行为。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _PositionSizingConfigLike,
    )


def _as_float(value: object, default: float = 0.0) -> float:
    if value is None:
        return float(default)
    if not isinstance(value, int | float | str):
        raise AssertionError(f"Expected numeric value, got {type(value).__name__}")
    return float(value)


def _as_dict(value: object) -> dict[str, object]:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


class _DummyCfg:
    max_position_size = 0.1
    target_gross_exposure = 1.0
    position_sizing_candidate_behavior_allowed_override: bool | None = None


def test_trading_policy_exposure_score_curve_must_not_rewrite_formal_targets() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        f"AAA{i}": {"target_position": 0.1, "policy_entry_score": 0.65}
        for i in range(12)
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 1.0,
                "max_daily_turnover_sell": 1.0,
                "entry_delta_score": 0.0,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.0,
            "min_cash_buffer_ratio": 0.1,
            "deployment_fraction": 1.0,
            "max_daily_turnover_buy_cap": 1.0,
            "max_gross_exposure_by_risk": {"low": 0.9},
            "reserve_release_extra_gross_exposure_by_risk": {"low": 0.05},
            "reserve_release_min_score": 0.9,
            "reserve_release_min_buy_signals": 3,
            "exposure_entry_score_curve_by_risk": {
                "low": [
                    {"from": 0.0, "to": 0.6, "min_score": 0.0},
                    {"from": 0.6, "to": 0.8, "min_score": 0.7},
                    {"from": 0.8, "to": 0.9, "min_score": 0.85},
                    {"from": 0.9, "to": 0.95, "min_score": 0.9},
                ]
            },
        },
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={"position_cap_4_state_read": {"bucket_4_state": "strong", "used_for_behavior": True}},
        portfolio={"cash": 100000.0, "total_value": 100000.0, "positions": {}},
        shares_by_symbol={},
        policy_config_override=policy_config,
    )

    total_target = sum(_as_float(_as_dict(row).get("target_position")) for row in out.values())
    budgets = _as_dict(diag.get("budgets"))
    curve = _as_dict(budgets.get("exposure_entry_score_curve"))

    assert curve.get("status") == "diagnostic_only"
    assert curve.get("reason") == "formal_behavior_retired"
    assert curve.get("used_for_behavior") is False
    assert curve.get("no_behavior_change") is True
    assert _as_float(curve.get("blocked_buy_delta")) > 0.0
    assert 0.89 <= total_target <= 0.9000001


def test_trading_policy_must_respect_explicit_zero_target_without_re_growing_holdings() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        "AAA": {"target_position": 0.0, "policy_entry_score": 0.90},
        "DDD": {"target_position": 0.1, "policy_entry_score": 0.95},
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 1.0,
                "max_daily_turnover_sell": 1.0,
                "entry_delta_score": 0.0,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.0,
            "min_cash_buffer_ratio": 0.0,
            "deployment_fraction": 1.0,
            "max_daily_turnover_buy_cap": 1.0,
            "max_gross_exposure_by_risk": {"low": 1.0},
        },
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={"position_cap_4_state_read": {"bucket_4_state": "strong", "used_for_behavior": True}},
        portfolio={
            "cash": 40000.0,
            "total_value": 100000.0,
            "positions": {"AAA": 0.4, "BBB": 0.2},
        },
        shares_by_symbol={"AAA": 1000.0, "BBB": 1000.0},
        policy_config_override=policy_config,
    )

    effects = _as_dict(diag.get("effects"))
    turnover = _as_dict(effects.get("turnover_estimated"))
    aaa_signal = _as_dict(out.get("AAA"))
    bbb_signal = _as_dict(out.get("BBB"))
    ddd_signal = _as_dict(out.get("DDD"))
    aaa_target = aaa_signal.get("target_position")
    assert _as_float(aaa_target, 1.0) == 0.0
    assert _as_float(bbb_signal.get("target_position")) > 0.0
    assert _as_float(ddd_signal.get("target_position")) > 0.0
    assert _as_float(turnover.get("sell_forced")) >= 0.39


def test_trading_policy_explicit_sell_action_with_stale_positive_target_must_keep_upstream_exit_owner() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 1.0,
                "max_daily_turnover_sell": 1.0,
                "entry_delta_score": 0.0,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.0,
            "min_cash_buffer_ratio": 0.0,
            "deployment_fraction": 1.0,
            "max_daily_turnover_buy_cap": 1.0,
            "max_gross_exposure_by_risk": {"low": 1.0},
        },
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals={
            "AAA": {"signal_action": "sell", "target_position": 0.4, "policy_entry_score": 0.90},
            "DDD": {"target_position": 0.1, "policy_entry_score": 0.95},
        },
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={"position_cap_4_state_read": {"bucket_4_state": "strong", "used_for_behavior": True}},
        portfolio={
            "cash": 40000.0,
            "total_value": 100000.0,
            "positions": {"AAA": 0.4},
            "market_data": {
                "AAA": {"close": 10.0, "last_price": 10.0},
                "DDD": {"close": 10.0, "last_price": 10.0},
            },
        },
        shares_by_symbol={"AAA": 1000.0},
        policy_config_override=policy_config,
    )

    effects = _as_dict(diag.get("effects"))
    turnover = _as_dict(effects.get("turnover_estimated"))
    aaa_signal = _as_dict(out.get("AAA"))
    aaa_target = aaa_signal.get("target_position")
    assert aaa_target is not None
    assert _as_float(aaa_target) == 0.0
    assert str(aaa_signal.get("policy_scope") or "") != "global"
    assert str(aaa_signal.get("override_reason") or "") == ""
    assert _as_list(effects.get("carry_forward_without_exit_signal_symbols")) == []
    assert _as_float(turnover.get("sell_forced")) >= 0.39


def test_trading_policy_reserve_release_must_not_raise_formal_target_exposure() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        f"AAA{i}": {"target_position": 0.1, "policy_entry_score": 0.95}
        for i in range(12)
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 1.0,
                "max_daily_turnover_sell": 1.0,
                "entry_delta_score": 0.0,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.0,
            "min_cash_buffer_ratio": 0.1,
            "deployment_fraction": 1.0,
            "max_daily_turnover_buy_cap": 1.0,
            "max_gross_exposure_by_risk": {"low": 0.9},
            "reserve_release_extra_gross_exposure_by_risk": {"low": 0.05},
            "reserve_release_min_score": 0.9,
            "reserve_release_min_buy_signals": 3,
        },
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={"position_cap_4_state_read": {"bucket_4_state": "strong", "used_for_behavior": True}},
        portfolio={"cash": 100000.0, "total_value": 100000.0, "positions": {}},
        shares_by_symbol={},
        policy_config_override=policy_config,
    )

    total_target = sum(_as_float(_as_dict(row).get("target_position")) for row in out.values())
    budgets = _as_dict(diag.get("budgets"))
    reserve_release = _as_dict(budgets.get("reserve_release"))

    assert reserve_release.get("status") == "diagnostic_only"
    assert reserve_release.get("reason") == "formal_behavior_retired"
    assert reserve_release.get("used_for_behavior") is False
    assert reserve_release.get("no_behavior_change") is True
    assert _as_float(reserve_release.get("extra_gross_exposure_candidate")) > 0.0
    assert _as_float(budgets.get("target_gross_exposure_after_policy_cash")) == 0.9
    assert 0.89 <= total_target <= 0.9000001


def test_trading_policy_gross_exposure_cap_must_not_pick_symbols_by_score() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    class _WideCfg:
        max_position_size = 0.9
        target_gross_exposure = 0.5

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_WideCfg(),
        signals={
            "AAA": {"target_position": 0.3, "policy_entry_score": 0.95},
            "BBB": {"target_position": 0.3, "policy_entry_score": 0.20},
        },
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={
            "position_cap_4_state_read": {
                "bucket_4_state": "normal",
                "used_for_behavior": True,
            }
        },
        portfolio={"cash": 100000.0, "total_value": 100000.0, "positions": {}},
        shares_by_symbol={},
        policy_config_override={
            "schema_version": 1,
            "policy_version": "test_policy",
            "turnover_definition": "daily_turnover = trade_value / nav",
            "risk_level_defaults": {
                "low": {
                    "target_cash_ratio": 0.0,
                    "max_daily_turnover_buy": 1.0,
                    "max_daily_turnover_sell": 1.0,
                    "entry_delta_score": 0.0,
                }
            },
            "idle_cash_deployment": {
                "enabled": False,
                "min_cash_ratio_above_target": 0.0,
                "deployment_fraction": 1.0,
                "max_daily_turnover_buy_cap": 1.0,
                "min_cash_buffer_ratio": 0.0,
                "max_daily_turnover_buy_cap_by_risk": {"low": 1.0},
                "max_gross_exposure_by_risk": {"low": 1.0},
            },
        },
    )

    strategy = _as_dict(_as_dict(diag.get("budgets")).get("gross_exposure_cap_strategy"))
    aaa_signal = _as_dict(out.get("AAA"))
    bbb_signal = _as_dict(out.get("BBB"))
    assert strategy.get("mode") == "proportional_buy_delta_compress"
    assert abs(_as_float(aaa_signal.get("target_position")) - 0.25) < 1e-9
    assert abs(_as_float(bbb_signal.get("target_position")) - 0.25) < 1e-9
    assert str(aaa_signal.get("override_reason") or "") == "trading_policy_target_gross_exposure_cap"
    assert str(bbb_signal.get("override_reason") or "") == "trading_policy_target_gross_exposure_cap"


def test_trading_policy_entry_threshold_must_not_zero_new_buys_in_formal_behavior() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        "AAA": {"target_position": 0.1, "policy_entry_score": 0.80},
        "BBB": {"target_position": 0.1, "policy_entry_score": 0.01},
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "medium": {
                "target_cash_ratio": 0.2,
                "max_daily_turnover_buy": 1.0,
                "max_daily_turnover_sell": 1.0,
                "entry_delta_score": 0.07,
            }
        },
        "take_profit_ladder": [],
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "medium"},
        portfolio={"cash": 100000.0, "total_value": 100000.0, "positions": {}},
        shares_by_symbol={},
        policy_config_override=policy_config,
    )

    threshold_diag = _as_dict(_as_dict(diag.get("thresholds")).get("entry_threshold_behavior"))
    aaa_signal = _as_dict(out.get("AAA"))
    bbb_signal = _as_dict(out.get("BBB"))

    assert _as_float(aaa_signal.get("target_position")) > 0.0
    assert _as_float(bbb_signal.get("target_position")) > 0.0
    assert threshold_diag.get("status") == "diagnostic_only"
    assert threshold_diag.get("reason") == "formal_behavior_retired"
    assert threshold_diag.get("used_for_behavior") is False
    assert threshold_diag.get("no_behavior_change") is True
    assert threshold_diag.get("candidate_reject_symbols") == ["BBB"]


def test_trading_policy_take_profit_ladder_must_not_reduce_held_winners_in_formal_behavior() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    class _WideCfg:
        max_position_size = 0.9
        target_gross_exposure = 1.0

    signals = {"AAA": {"target_position": 0.6, "policy_entry_score": 0.9}}
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.1,
                "max_daily_turnover_buy": 1.0,
                "max_daily_turnover_sell": 1.0,
                "entry_delta_score": 0.0,
            }
        },
        "take_profit_ladder": [{"profit_pct": 0.15, "sell_fraction": 0.3333333333}],
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_WideCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "low"},
        portfolio={
            "cash": 10000.0,
            "total_value": 100000.0,
            "positions": {"AAA": 0.6},
            "market_data": {"AAA": {"close": 12.0, "last_price": 12.0}},
        },
        shares_by_symbol={"AAA": 1000.0},
        cost_price_by_symbol={"AAA": 10.0},
        policy_config_override=policy_config,
    )

    take_profit_diag = _as_dict(_as_dict(diag.get("thresholds")).get("take_profit_ladder_behavior"))
    aaa_signal = _as_dict(out.get("AAA"))
    assert abs(_as_float(aaa_signal.get("target_position")) - 0.6) < 1e-9
    assert take_profit_diag.get("status") == "diagnostic_only"
    assert take_profit_diag.get("reason") == "formal_behavior_retired"
    assert take_profit_diag.get("used_for_behavior") is False
    assert take_profit_diag.get("no_behavior_change") is True
    assert take_profit_diag.get("candidate_reduce_symbols") == ["AAA"]


def test_trading_policy_carry_forward_must_not_crowd_out_explicit_new_raw_target_under_tight_gross_cap() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    class _TightCfg:
        max_position_size = 0.9
        target_gross_exposure = 0.3

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_TightCfg(),
        signals={"DDD": {"target_position": 0.3, "policy_entry_score": 0.95}},
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={
            "position_cap_4_state_read": {
                "bucket_4_state": "normal",
                "used_for_behavior": True,
            }
        },
        portfolio={
            "cash": 60000.0,
            "total_value": 100000.0,
            "positions": {"AAA": 0.4},
            "market_data": {
                "AAA": {"close": 10.0, "last_price": 10.0},
                "DDD": {"close": 10.0, "last_price": 10.0},
            },
        },
        shares_by_symbol={"AAA": 1000.0},
        cost_price_by_symbol={"AAA": 10.0, "DDD": 10.0},
        policy_config_override={
            "schema_version": 1,
            "policy_version": "test_policy",
            "turnover_definition": "daily_turnover = trade_value / nav",
            "risk_level_defaults": {
                "low": {
                    "target_cash_ratio": 0.0,
                    "max_daily_turnover_buy": 1.0,
                    "max_daily_turnover_sell": 1.0,
                    "entry_delta_score": 0.0,
                }
            },
            "take_profit_ladder": [],
            "idle_cash_deployment": {
                "enabled": False,
                "min_cash_ratio_above_target": 0.0,
                "deployment_fraction": 1.0,
                "max_daily_turnover_buy_cap": 1.0,
                "min_cash_buffer_ratio": 0.0,
                "max_daily_turnover_buy_cap_by_risk": {"low": 1.0},
                "max_gross_exposure_by_risk": {"low": 1.0},
            },
        },
    )

    strategy = _as_dict(_as_dict(diag.get("budgets")).get("gross_exposure_cap_strategy"))
    ddd_signal = _as_dict(out.get("DDD"))
    aaa_signal = _as_dict(out.get("AAA"))
    assert strategy.get("mode") == "explicit_targets_first_drop_soft_carry_forward"
    assert abs(_as_float(ddd_signal.get("target_position")) - 0.3) < 1e-9
    assert abs(_as_float(aaa_signal.get("target_position")) - 0.0) < 1e-9


def test_position_sizing_successor_target_must_not_replace_formal_baseline_target() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    class _WideCfg:
        max_position_size = 0.2
        target_gross_exposure = 1.0

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-05-08",
        cfg=cast("_PositionSizingConfigLike", _WideCfg()),
        signals={
            "AAA": {
                "target_position": 0.10,
                "local_intended_target_position_before_position_sizing": 0.10,
                "team_score": 1.0,
                "learning_intent_independent_producer_shadow_sample": {
                    "status": "independent_producer_shadow_sample_not_released",
                    "contract_id": "learning_intent_independent_producer_shadow_v1",
                    "candidate_sample_complete": True,
                    "candidate_outputs": {
                        "local_intended_target_position_before_position_sizing": 0.15,
                        "local_urgency_before_rebalance_scheduler": 0.80,
                        "local_action_intent_before_h3_team_gate_orders": "increase",
                    },
                },
            }
        },
        vol_evidence=None,
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    row = _as_dict(_as_dict(diag.get("per_symbol")).get("AAA"))
    successor_behavior = _as_dict(row.get("learning_intent_successor_target_behavior"))
    formal_boundary = _as_dict(diag.get("formal_boundary"))
    aaa_signal = _as_dict(out.get("AAA"))

    assert abs(_as_float(aaa_signal.get("target_position")) - 0.10) < 1e-9
    assert formal_boundary.get("target_owner_effective") == "upstream_target_position"
    assert formal_boundary.get("behavior_scope_effective") == "cap_shrink_fail_closed_only"
    assert formal_boundary.get("candidate_behavior_allowed") is False
    assert formal_boundary.get("candidate_behavior_scope") == "formal_mainline_blocked"
    assert successor_behavior.get("status") == "diagnostic_only"
    assert successor_behavior.get("reason") == "formal_behavior_retired"
    assert successor_behavior.get("used_for_behavior") is False
    assert successor_behavior.get("no_behavior_change") is True
    assert row.get("formal_target_owner_effective") == "upstream_target_position"
    assert "candidate_target_raise_retired_formal_behavior" in _as_list(row.get("reasons"))


def test_position_sizing_bayes_kelly_must_not_amplify_formal_baseline_target() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    calibration = {
        "inputs": {"bucket_edges": [0.0, 1.0], "window_end_latest": "2026-05-08", "max_age_days": 21},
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
        "governed": {"window_end_latest": "2026-05-08", "posteriors": {"trend": {"60": {"edge": {"lcb": 0.06}}}}},
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    cfg = _DummyCfg()
    cfg.position_sizing_candidate_behavior_allowed_override = True

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-05-08",
        cfg=cfg,
        signals={
            "AAA": {
                "target_position": 0.10,
                "policy_entry_score": 0.9,
                "confidence": 0.9,
                "trader_weights": {"trend": 1.0},
            }
        },
        vol_evidence={"status": "success", "annualized_volatility_by_symbol": {"AAA": 0.3}},
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    row = _as_dict(_as_dict(diag.get("per_symbol")).get("AAA"))
    formal_boundary = _as_dict(diag.get("formal_boundary"))
    aaa_signal = _as_dict(out.get("AAA"))
    assert abs(_as_float(aaa_signal.get("target_position")) - 0.10) < 1e-9
    assert formal_boundary.get("target_owner_effective") == "upstream_target_position"
    assert formal_boundary.get("posterior_scale_up_retired") is True
    assert abs(_as_float(row.get("posterior_scale")) - 1.05) < 1e-9
    assert "boost_by_high_posterior_candidate_retired" in _as_list(row.get("reasons"))


def test_position_sizing_bayes_candidate_mode_must_not_enter_formal_mainline_without_override() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    calibration = {
        "inputs": {"bucket_edges": [0.0, 1.0], "window_end_latest": "2026-05-08", "max_age_days": 21},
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
        "governed": {"window_end_latest": "2026-05-08", "posteriors": {"trend": {"60": {"edge": {"lcb": 0.06}}}}},
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals={
            "AAA": {
                "target_position": 0.10,
                "policy_entry_score": 0.9,
                "confidence": 0.9,
                "trader_weights": {"trend": 1.0},
            }
        },
        vol_evidence={"status": "success", "annualized_volatility_by_symbol": {"AAA": 0.3}},
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    formal_boundary = _as_dict(diag.get("formal_boundary"))
    bayes_gate = _as_dict(diag.get("bayes_gate"))
    aaa_signal = _as_dict(out.get("AAA"))
    assert str(diag.get("mode_effective") or "") == "bayes_kelly"
    assert str(diag.get("status") or "") == "blocked"
    assert "candidate_mode_blocked_formal_mainline_no_synthetic_result" in str(diag.get("reason") or "")
    assert abs(_as_float(aaa_signal.get("target_position")) - 0.10) < 1e-9
    assert formal_boundary.get("candidate_behavior_allowed") is False
    assert formal_boundary.get("candidate_mode_blocked") is True
    assert formal_boundary.get("candidate_mode_requested") == "bayes_kelly"
    assert formal_boundary.get("candidate_mode_blocked_output_policy") == "return_original_signals"
    assert bayes_gate.get("status") == "blocked_formal_mainline_candidate"
    assert bayes_gate.get("selected_mode") == "bayes_kelly"


def test_position_sizing_market_regime_4state_candidate_must_not_enter_formal_mainline_without_override(
    tmp_path, monkeypatch
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    def _write_index_daily(path, closes: list[float], *, start_day: str = "2026-01-01") -> None:
        from datetime import date, timedelta

        path.parent.mkdir(parents=True, exist_ok=True)
        lines = ["symbol,date,close,open,high,low,pre_close,change,pct_chg,volume,amount"]
        cur = date.fromisoformat(start_day)
        for i, close in enumerate(closes, start=1):
            d = cur + timedelta(days=i - 1)
            close_value = float(close) * 30.0
            lines.append(
                f"399006.SZ,{d.isoformat()},{close_value:.4f},{close_value:.4f},{close_value:.4f},"
                f"{close_value:.4f},{close_value:.4f},0,0,1,1"
            )
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    _write_index_daily(tmp_path / "399006.SZ_daily.csv", [100 + i for i in range(70)])

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-12",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals={
            "AAA": {
                "target_position": 0.12,
                "local_intended_target_position_before_position_sizing": 0.12,
            }
        },
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_4state_candidate_v1",
        apply_mode_requested="enforce",
    )

    formal_boundary = _as_dict(diag.get("formal_boundary"))
    row = _as_dict(_as_dict(diag.get("per_symbol")).get("AAA"))
    aaa_signal = _as_dict(out.get("AAA"))
    assert diag.get("mode_effective") == "market_regime_position_overlay_4state_candidate_v1"
    assert diag.get("status") == "blocked"
    assert (
        "candidate_mode_blocked_formal_mainline_no_synthetic_result"
        in str(diag.get("reason") or "")
    )
    assert formal_boundary.get("candidate_behavior_allowed") is False
    assert formal_boundary.get("candidate_mode_requested") == "market_regime_position_overlay_4state_candidate_v1"
    assert formal_boundary.get("candidate_mode_blocked") is True
    assert formal_boundary.get("candidate_mode_blocked_output_policy") == "return_original_signals"
    assert abs(_as_float(aaa_signal.get("target_position")) - 0.12) < 1e-9
    assert row == {}


def test_rebalance_scheduler_successor_candidate_must_not_enter_formal_mainline_without_override() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        apply_rebalance_scheduler,
    )

    signals = {
        "AAA": {
            "target_position": 0.16,
            "local_intended_target_position_before_position_sizing": 0.16,
            "local_urgency_before_rebalance_scheduler": 0.8,
            "policy_entry_score": 0.1,
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "release_allowed_now": False,
                "used_for_behavior": False,
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.16,
                    "local_urgency_before_rebalance_scheduler": 0.64,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }

    out, diag = apply_rebalance_scheduler(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=0.5,
    )

    row = _as_dict(_as_dict(diag.get("per_symbol")).get("AAA"))
    assert diag.get("mode_requested") == "learning_intent_successor_v1"
    assert diag.get("mode_effective") == "learning_intent_successor_v1"
    assert diag.get("apply_mode_effective") == "shadow"
    assert diag.get("status") == "blocked"
    assert (
        "candidate_mode_blocked_formal_mainline_no_synthetic_result"
        in str(diag.get("reason") or "")
    )
    assert diag.get("candidate_behavior_allowed") is False
    assert diag.get("candidate_mode_blocked") is True
    assert diag.get("candidate_mode_blocked_output_policy") == "return_original_signals"
    assert row == {}
    assert out == signals
