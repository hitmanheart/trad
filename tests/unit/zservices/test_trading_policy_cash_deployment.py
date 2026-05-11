"""
文件路径：tests/unit/zservices/test_trading_policy_cash_deployment.py
文件名：test_trading_policy_cash_deployment.py
文件职责：验证 TradingPolicy 在现金显著闲置时有界提高买入预算，避免长期过低仓位。
"""

from __future__ import annotations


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

    total_target = sum(float(row.get("target_position") or 0.0) for row in out.values())
    deployment = diag["effects"]["cash_deployment"]
    turnover = diag["effects"]["turnover_estimated"]
    assert deployment["status"] == "applied"
    assert abs(float(deployment["base_max_daily_turnover_buy"]) - 0.21) < 1e-9
    assert abs(float(deployment["effective_max_daily_turnover_buy"]) - 0.5) < 1e-9
    assert abs(float(turnover["buy_cap_effective"]) - 0.5) < 1e-9
    assert 0.49 <= total_target <= 0.5000001
