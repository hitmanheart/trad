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
