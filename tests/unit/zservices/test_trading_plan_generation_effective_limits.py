from __future__ import annotations

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    _compute_effective_generation_config_for_day,
)


def test_effective_generation_config_uses_ssot_when_policy_override_missing() -> None:
    cfg = TradingPlanGenerationConfig(
        max_position_size=0.10,
        target_gross_exposure=1.0,
        exposure_cap=0.90,
        max_orders_per_trader=3,
        max_orders_per_trader_cap=15,
    )

    # No override: should still compute limits using SSOT policy config (or deterministic fallback).
    cfg_out, diag = _compute_effective_generation_config_for_day(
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


def test_low_confidence_market_env_does_not_reduce_effective_generation_limits() -> None:
    from zservices.trading.trading_plan_generation_service import _suggest_cap_factor_from_market_env_evidence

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

    cap_factor = _suggest_cap_factor_from_market_env_evidence(low_conf_market_env)
    cfg_out, diag = _compute_effective_generation_config_for_day(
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
    gate = ((diag.get("derived") or {}).get("market_env_behavior_gate") or {})
    assert gate == {} or gate.get("allowed") is False
