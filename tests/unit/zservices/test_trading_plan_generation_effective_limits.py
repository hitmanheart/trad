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
