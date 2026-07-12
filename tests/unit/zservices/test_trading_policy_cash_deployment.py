"""
文件路径：tests/unit/zservices/test_trading_policy_cash_deployment.py
文件名：test_trading_policy_cash_deployment.py
文件职责：验证 TradingPolicy 在现金显著闲置时只放宽买入预算留痕，
不得借此改写正式 target owner、挑票或抬高单票正式 target。
"""

from __future__ import annotations


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _target_position(row: object) -> float:
    return _require_float(_require_json_dict(row).get("target_position") or 0)


class _DummyCfg:
    max_position_size = 0.1
    target_gross_exposure = 1.0


def test_trading_policy_idle_cash_deployment_raises_buy_cap_without_exceeding_limit() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        f"AAA{i}": {"target_position": 0.1, "policy_entry_score": 1.0}
        for i in range(8)
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "medium": {
                "target_cash_ratio": 0.1,
                "max_daily_turnover_buy": 0.21,
                "max_daily_turnover_sell": 0.28,
                "entry_delta_score": 0.04,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.15,
            "deployment_fraction": 0.5,
            "max_daily_turnover_buy_cap": 0.5,
        },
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

    total_target = sum(_target_position(row) for row in out.values())
    effects = _require_json_dict(diag["effects"])
    deployment = _require_json_dict(effects["cash_deployment"])
    turnover = _require_json_dict(effects["turnover_estimated"])
    assert deployment["status"] == "applied"
    assert abs(_require_float(deployment["base_max_daily_turnover_buy"]) - 0.21) < 1e-9
    assert abs(_require_float(deployment["effective_max_daily_turnover_buy"]) - 0.5) < 1e-9
    assert abs(_require_float(turnover["buy_cap_effective"]) - 0.5) < 1e-9
    assert 0.79 <= total_target <= 0.8000001


def test_trading_policy_idle_cash_deployment_supports_tuned_low_risk_cap() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        f"AAA{i}": {"target_position": 0.1, "policy_entry_score": 1.0}
        for i in range(10)
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 0.28,
                "max_daily_turnover_sell": 0.35,
                "entry_delta_score": 0.02,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.1,
            "deployment_fraction": 0.7,
            "max_daily_turnover_buy_cap": 0.6,
            "max_daily_turnover_buy_cap_by_risk": {"low": 0.6},
            "min_cash_buffer_ratio": 0.1,
            "max_gross_exposure_by_risk": {"low": 0.9},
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

    total_target = sum(_target_position(row) for row in out.values())
    effects = _require_json_dict(diag["effects"])
    deployment = _require_json_dict(effects["cash_deployment"])
    turnover = _require_json_dict(effects["turnover_estimated"])
    budgets = _require_json_dict(diag["budgets"])
    assert deployment["status"] == "applied"
    assert abs(_require_float(deployment["base_max_daily_turnover_buy"]) - 0.28) < 1e-9
    assert abs(_require_float(deployment["effective_max_daily_turnover_buy"]) - 0.6) < 1e-9
    assert abs(_require_float(turnover["buy_cap_effective"]) - 0.6) < 1e-9
    assert abs(_require_float(budgets["target_gross_exposure_after_policy_cash"]) - 0.9) < 1e-9
    assert 0.89 <= total_target <= 0.9000001


def test_trading_policy_idle_cash_deployment_requires_cash_facts() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        f"AAA{i}": {"target_position": 0.1, "policy_entry_score": 1.0}
        for i in range(8)
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "medium": {
                "target_cash_ratio": 0.1,
                "max_daily_turnover_buy": 0.21,
                "max_daily_turnover_sell": 0.28,
                "entry_delta_score": 0.04,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.15,
            "deployment_fraction": 0.5,
            "max_daily_turnover_buy_cap": 0.5,
        },
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "medium"},
        portfolio={"positions": {}},
        shares_by_symbol={},
        policy_config_override=policy_config,
    )

    effects = _require_json_dict(diag["effects"])
    deployment = _require_json_dict(effects["cash_deployment"])
    turnover = _require_json_dict(effects["turnover_estimated"])
    assert out
    assert deployment["status"] == "skipped"
    assert deployment["reason"] == "cash_gap_below_threshold"
    assert deployment["cash_ratio_source"] == "portfolio_cash_missing_no_idle_cash_deployment"
    assert abs(_require_float(deployment["effective_max_daily_turnover_buy"]) - 0.21) < 1e-9
    assert abs(_require_float(turnover["buy_cap_effective"]) - 0.21) < 1e-9


def test_trading_policy_idle_cash_deployment_only_relaxes_buy_budget_without_picking_or_raising_symbols() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    class _WideCfg:
        max_position_size = 0.9
        target_gross_exposure = 1.0

    signals = {
        "AAA": {"target_position": 0.2, "policy_entry_score": 0.95},
        "BBB": {"target_position": 0.2, "policy_entry_score": 0.60},
        "CCC": {"target_position": 0.2, "policy_entry_score": 0.30},
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 0.2,
                "max_daily_turnover_sell": 1.0,
                "entry_delta_score": 0.0,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.0,
            "deployment_fraction": 0.2,
            "max_daily_turnover_buy_cap": 0.4,
            "max_daily_turnover_buy_cap_by_risk": {"low": 0.4},
            "min_cash_buffer_ratio": 0.0,
            "max_gross_exposure_by_risk": {"low": 1.0},
        },
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_WideCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={"position_cap_4_state_read": {"bucket_4_state": "normal", "used_for_behavior": True}},
        portfolio={
            "cash": 100000.0,
            "total_value": 100000.0,
            "positions": {},
            "market_data": {
                "AAA": {"close": 10.0, "last_price": 10.0},
                "BBB": {"close": 10.0, "last_price": 10.0},
                "CCC": {"close": 10.0, "last_price": 10.0},
            },
        },
        shares_by_symbol={},
        policy_config_override=policy_config,
    )

    effects = _require_json_dict(diag["effects"])
    deployment = _require_json_dict(effects["cash_deployment"])
    turnover = _require_json_dict(effects["turnover_estimated"])
    assert deployment["status"] == "applied"
    assert deployment["reason"] == "idle_cash_deployment_applied"
    assert abs(_require_float(deployment["base_max_daily_turnover_buy"]) - 0.2) < 1e-9
    assert abs(_require_float(deployment["effective_max_daily_turnover_buy"]) - 0.4) < 1e-9
    assert abs(_require_float(turnover["buy_cap_effective"]) - 0.4) < 1e-9
    assert set(out.keys()) == {"AAA", "BBB", "CCC"}
    assert abs(sum(_target_position(out[sym]) for sym in out) - 0.6) < 1e-9
    budgets = _require_json_dict(diag.get("budgets"))
    boundary = _require_json_dict(budgets.get("turnover_buy_budget_behavior_boundary"))
    assert boundary.get("status") == "diagnostic_only"
    assert boundary.get("used_for_behavior") is False
    for sym in ("AAA", "BBB", "CCC"):
        target = _target_position(out.get(sym))
        assert abs(target - 0.2) < 1e-9
        assert str(_require_json_dict(out.get(sym)).get("override_reason") or "") == ""


def test_trading_policy_idle_cash_deployment_keeps_minimum_cash_buffer() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        f"AAA{i}": {"target_position": 0.1, "policy_entry_score": 1.0}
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

    total_target = sum(_target_position(row) for row in out.values())
    budgets = _require_json_dict(diag["budgets"])
    assert abs(_require_float(budgets["target_cash_ratio_effective"]) - 0.1) < 1e-9
    assert abs(_require_float(budgets["target_gross_exposure_after_policy_cash"]) - 0.9) < 1e-9
    assert 0.89 <= total_target <= 0.9000001


def test_trading_policy_idle_cash_deployment_releases_buffer_for_high_quality_low_risk_signals() -> None:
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

    total_target = sum(_target_position(row) for row in out.values())
    budgets = _require_json_dict(diag["budgets"])
    reserve_release = _require_json_dict(budgets["reserve_release"])
    assert reserve_release["status"] == "diagnostic_only"
    assert reserve_release["reason"] == "formal_behavior_retired"
    assert reserve_release["used_for_behavior"] is False
    assert reserve_release["no_behavior_change"] is True
    assert abs(_require_float(reserve_release["extra_gross_exposure_candidate"]) - 0.05) < 1e-9
    assert abs(_require_float(reserve_release["extra_gross_exposure_applied"]) - 0.0) < 1e-9
    assert abs(_require_float(budgets["target_cash_ratio_effective"]) - 0.1) < 1e-9
    assert abs(_require_float(budgets["target_gross_exposure_after_policy_cash"]) - 0.9) < 1e-9
    assert 0.89 <= total_target <= 0.9000001


def test_trading_policy_exposure_score_curve_is_diagnostics_only_in_formal_path() -> None:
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

    total_target = sum(_target_position(row) for row in out.values())
    budgets = _require_json_dict(diag["budgets"])
    curve = _require_json_dict(budgets["exposure_entry_score_curve"])
    reserve_release = _require_json_dict(budgets["reserve_release"])
    assert reserve_release["status"] == "skipped"
    assert curve["status"] == "diagnostic_only"
    assert curve["reason"] == "formal_behavior_retired"
    assert curve["used_for_behavior"] is False
    assert curve["no_behavior_change"] is True
    assert _require_float(curve["blocked_buy_delta"]) > 0.0
    assert 0.89 <= total_target <= 0.9000001


def test_trading_policy_idle_cash_deployment_downgrades_high_risk_buy_cap() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    signals = {
        f"AAA{i}": {"target_position": 0.1, "policy_entry_score": 1.0}
        for i in range(8)
    }
    policy_config = {
        "schema_version": 1,
        "policy_version": "test_policy",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "high": {
                "target_cash_ratio": 0.25,
                "max_daily_turnover_buy": 0.14,
                "max_daily_turnover_sell": 0.21,
                "entry_delta_score": 0.07,
            }
        },
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.0,
            "min_cash_buffer_ratio": 0.1,
            "deployment_fraction": 1.0,
            "max_daily_turnover_buy_cap": 0.5,
            "max_daily_turnover_buy_cap_by_risk": {"high": 0.2},
            "max_gross_exposure_by_risk": {"high": 0.5},
        },
    }

    out, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_DummyCfg(),
        signals=signals,
        market_env_evidence={"risk_level": "high"},
        market_regime_evidence={
            "position_cap_4_state_read": {"bucket_4_state": "extreme_risk", "used_for_behavior": True}
        },
        portfolio={"cash": 100000.0, "total_value": 100000.0, "positions": {}},
        shares_by_symbol={},
        policy_config_override=policy_config,
    )

    total_target = sum(_target_position(row) for row in out.values())
    effects = _require_json_dict(diag["effects"])
    deployment = _require_json_dict(effects["cash_deployment"])
    turnover = _require_json_dict(effects["turnover_estimated"])
    budgets = _require_json_dict(diag["budgets"])
    assert deployment["status"] == "applied"
    assert abs(_require_float(deployment["max_daily_turnover_buy_cap"]) - 0.2) < 1e-9
    assert abs(_require_float(turnover["buy_cap_effective"]) - 0.2) < 1e-9
    assert abs(_require_float(budgets["max_gross_exposure_cap_by_risk"]) - 0.5) < 1e-9
    assert abs(_require_float(budgets["target_gross_exposure_after_policy_cash"]) - 0.5) < 1e-9
    assert 0.49 <= total_target <= 0.5000001
