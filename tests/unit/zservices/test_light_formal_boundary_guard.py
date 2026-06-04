"""
文件路径：tests/unit/zservices/test_light_formal_boundary_guard.py
文件名：test_light_formal_boundary_guard.py
文件职责：保护 fix-downstream-1 的 light formal 边界，防止已退役的账户级策略改写重新回流正式行为。
"""

from __future__ import annotations


class _DummyCfg:
    max_position_size = 0.1
    target_gross_exposure = 1.0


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

    total_target = sum(float(row.get("target_position") or 0.0) for row in out.values())
    curve = ((diag.get("budgets") or {}).get("exposure_entry_score_curve") or {})

    assert curve.get("status") == "diagnostic_only"
    assert curve.get("reason") == "formal_behavior_retired"
    assert curve.get("used_for_behavior") is False
    assert curve.get("no_behavior_change") is True
    assert float(curve.get("blocked_buy_delta") or 0.0) > 0.0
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

    turnover = ((diag.get("effects") or {}).get("turnover_estimated") or {})
    assert float(
        (out.get("AAA") or {}).get("target_position")
        if (out.get("AAA") or {}).get("target_position") is not None
        else 1.0
    ) == 0.0
    assert float((out.get("BBB") or {}).get("target_position") or 0.0) > 0.0
    assert float((out.get("DDD") or {}).get("target_position") or 0.0) > 0.0
    assert float(turnover.get("sell_forced") or 0.0) >= 0.39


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

    total_target = sum(float(row.get("target_position") or 0.0) for row in out.values())
    reserve_release = ((diag.get("budgets") or {}).get("reserve_release") or {})

    assert reserve_release.get("status") == "diagnostic_only"
    assert reserve_release.get("reason") == "formal_behavior_retired"
    assert reserve_release.get("used_for_behavior") is False
    assert reserve_release.get("no_behavior_change") is True
    assert float(reserve_release.get("extra_gross_exposure_candidate") or 0.0) > 0.0
    assert float((diag.get("budgets") or {}).get("target_gross_exposure_after_policy_cash") or 0.0) == 0.9
    assert 0.89 <= total_target <= 0.9000001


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

    threshold_diag = ((diag.get("thresholds") or {}).get("entry_threshold_behavior") or {})

    assert float((out.get("AAA") or {}).get("target_position") or 0.0) > 0.0
    assert float((out.get("BBB") or {}).get("target_position") or 0.0) > 0.0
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

    take_profit_diag = ((diag.get("thresholds") or {}).get("take_profit_ladder_behavior") or {})
    assert abs(float((out.get("AAA") or {}).get("target_position") or 0.0) - 0.6) < 1e-9
    assert take_profit_diag.get("status") == "diagnostic_only"
    assert take_profit_diag.get("reason") == "formal_behavior_retired"
    assert take_profit_diag.get("used_for_behavior") is False
    assert take_profit_diag.get("no_behavior_change") is True
    assert take_profit_diag.get("candidate_reduce_symbols") == ["AAA"]
