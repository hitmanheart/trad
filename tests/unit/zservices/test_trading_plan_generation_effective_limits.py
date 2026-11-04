from __future__ import annotations

import pytest

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    compute_effective_generation_config_for_day,
)
from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_effective_limits import (
    risk_blocks_all_order_building,
    risk_trade_permissions,
)


@pytest.mark.parametrize(
    ("risk_hard_limits", "expected_permissions", "expected_blocks_all_orders"),
    [
        pytest.param(
            None,
            {"allow_new_buy": True, "allow_reduce_sell": True, "allow_hold": True, "permission_mode": "normal"},
            False,
            id="missing_limits_defaults_to_normal",
        ),
        pytest.param(
            {"status": "ok"},
            {"allow_new_buy": True, "allow_reduce_sell": True, "allow_hold": True, "permission_mode": "normal"},
            False,
            id="risk_ok_allows_normal_trading",
        ),
        pytest.param(
            {"status": "risk_capped"},
            {"allow_new_buy": True, "allow_reduce_sell": True, "allow_hold": True, "permission_mode": "capped_reentry"},
            False,
            id="risk_capped_allows_bounded_reentry",
        ),
        pytest.param(
            {"status": "risk_blocked"},
            {"allow_new_buy": False, "allow_reduce_sell": True, "allow_hold": True, "permission_mode": "sell_only"},
            False,
            id="risk_blocked_is_sell_only",
        ),
        pytest.param(
            {"status": "unknown"},
            {"allow_new_buy": False, "allow_reduce_sell": False, "allow_hold": False, "permission_mode": "halted"},
            True,
            id="unknown_risk_halts_order_building",
        ),
    ],
)
def test_risk_hard_limit_permission_decision_table(
    risk_hard_limits: dict[str, object] | None,
    expected_permissions: dict[str, object],
    expected_blocks_all_orders: bool,
) -> None:
    """风险硬限制必须明确映射为可买、可减仓、可持有和停摆边界。"""
    assert risk_trade_permissions(risk_hard_limits) == expected_permissions
    assert risk_blocks_all_order_building(risk_hard_limits) is expected_blocks_all_orders


def test_effective_generation_config_uses_ssot_when_policy_override_missing() -> None:
    cfg = TradingPlanGenerationConfig(
        max_position_size=0.10,
        target_gross_exposure=1.0,
        exposure_cap=0.90,
        max_orders_per_trader=3,
        max_orders_per_trader_cap=15,
    )

    # No override: should still compute limits using SSOT policy config (or deterministic fallback).
    cfg_out, diag = compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date="2025-01-02",
        market_env_evidence={"status": "success", "risk_level": "low"},
        market_env_cap_factor=1.0,
        policy_config_override=None,
        policy_config_override_source=None,
    )

    assert isinstance(diag, dict)
    assert str(diag.get("status") or "") in {"success", "partial_error"}

    derived = diag.get("derived")
    assert isinstance(derived, dict)
    assert derived.get("policy_source") == "ssot"

    # Even if policy parsing partially fails, we should still have a bounded exposure.
    assert 0.0 <= float(cfg_out.target_gross_exposure) <= 1.0
    # Orders should never go down below base when target exposure is positive.
    assert int(cfg_out.max_orders_per_trader) >= int(cfg.max_orders_per_trader)


def test_frozen_ssot_snapshot_keeps_ssot_source_and_effective_limits() -> None:
    from zservices.trading.trading_policy_service import load_policy_config_snapshot

    cfg = TradingPlanGenerationConfig(
        max_position_size=0.10,
        target_gross_exposure=1.0,
        exposure_cap=0.90,
        max_orders_per_trader=3,
        max_orders_per_trader_cap=15,
    )
    policy_config, provenance = load_policy_config_snapshot()
    source = str(provenance.get("source") or "")
    ordinary_cfg, ordinary_diag = compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date="2025-01-02",
        market_env_evidence={"status": "success", "risk_level": "low"},
        market_env_cap_factor=1.0,
        policy_config_override=None,
        policy_config_override_source=None,
    )
    frozen_cfg, frozen_diag = compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date="2025-01-02",
        market_env_evidence={"status": "success", "risk_level": "low"},
        market_env_cap_factor=1.0,
        policy_config_override=policy_config,
        policy_config_override_source=source,
    )

    assert frozen_cfg.target_gross_exposure == ordinary_cfg.target_gross_exposure
    assert frozen_cfg.max_orders_per_trader == ordinary_cfg.max_orders_per_trader
    assert frozen_diag["inputs"]["policy_source"] == "ssot"
    assert frozen_diag["inputs"]["policy_override_source"] == ""
    assert frozen_diag["derived"]["policy_version"] == ordinary_diag["derived"]["policy_version"]


def test_low_confidence_market_env_does_not_reduce_effective_generation_limits() -> None:
    from zservices.trading.trading_plan_generation_service import suggest_cap_factor_from_market_env_evidence

    cfg = TradingPlanGenerationConfig(
        max_position_size=0.10,
        target_gross_exposure=1.0,
        exposure_cap=0.90,
        max_orders_per_trader=3,
        max_orders_per_trader_cap=15,
    )
    low_conf_market_env = {
        "status": "success",
        "risk_level": "high",
        "confidence": 0.20,
        "probability_distribution": {
            "high_volatility": 0.24,
            "low_volatility": 0.23,
            "trend_up": 0.18,
            "trend_down": 0.19,
            "neutral": 0.16,
        },
    }

    cap_factor = suggest_cap_factor_from_market_env_evidence(low_conf_market_env)
    cfg_out, diag = compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date="2025-01-02",
        market_env_evidence=low_conf_market_env,
        market_env_cap_factor=cap_factor,
        policy_config_override={
            "policy_version": "ut",
            "risk_level_defaults": {
                "medium": {
                    "target_cash_ratio": 0.0,
                    "max_daily_turnover_buy": 1.0,
                    "max_daily_turnover_sell": 1.0,
                    "entry_delta_score": 0.0,
                },
                "high": {
                    "target_cash_ratio": 0.9,
                    "max_daily_turnover_buy": 0.1,
                    "max_daily_turnover_sell": 1.0,
                    "entry_delta_score": 0.5,
                },
            },
        },
        policy_config_override_source="ut",
    )

    assert float(cap_factor) == 1.0
    assert float(cfg_out.target_gross_exposure) == float(cfg.exposure_cap)
    derived = diag.get("derived")
    assert isinstance(derived, dict)
    gate = derived.get("market_env_behavior_gate")
    assert isinstance(gate, dict)
    assert gate == {} or gate.get("allowed") is False


def test_generation_limits_override_can_freeze_max_orders_at_base_for_research() -> None:
    cfg = TradingPlanGenerationConfig(
        max_position_size=0.10,
        target_gross_exposure=1.0,
        exposure_cap=0.90,
        max_orders_per_trader=2,
        max_orders_per_trader_cap=15,
    )

    cfg_out, diag = compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date="2025-01-02",
        market_env_evidence={"status": "success", "risk_level": "low"},
        market_env_cap_factor=1.0,
        policy_config_override={
            "policy_version": "research_true_cap2_v1",
            "risk_level_defaults": {
                "low": {
                    "target_cash_ratio": 0.0,
                    "max_daily_turnover_buy": 1.0,
                    "max_daily_turnover_sell": 1.0,
                    "entry_delta_score": 0.0,
                }
            },
            "generation_limits_override": {
                "freeze_max_orders_at_base": True,
            },
        },
        policy_config_override_source="ut_research_true_cap2",
    )

    derived = diag.get("derived")
    assert isinstance(derived, dict)
    assert int(derived.get("required_orders_to_fill_budget") or 0) > int(cfg.max_orders_per_trader)
    assert int(derived.get("max_orders_per_trader_effective") or 0) == 2
    assert int(cfg_out.max_orders_per_trader) == 2
    override_diag = derived.get("generation_limits_override")
    assert isinstance(override_diag, dict)
    assert override_diag.get("freeze_max_orders_at_base") is True
