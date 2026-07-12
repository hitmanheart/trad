"""
文件路径：tests/unit/zservices/market_env/test_validation_report_market_breadth.py
文件名：test_validation_report_market_breadth.py
文件职责：验证 MarketEnv 验证报告只读消费 market_breadth_daily，不把它升级成模型或 RL 输入。
"""

from __future__ import annotations

from zservices.market_env.validation_report_service import _build_market_breadth_confirmation


def test_market_breadth_confirmation_is_readonly_warning() -> None:
    out = _build_market_breadth_confirmation(
        market_breadth={
            "status": "ready",
            "as_of_date": "2026-04-30",
            "source_trade_date": "2026-04-30",
            "breadth": 0.527,
            "health_state": "neutral",
            "no_behavior_change": True,
            "market_state_crosscheck": {
                "status": "ready",
                "signal": "YELLOW",
                "risk_note": "two_sources_agree_one_source_diverges",
                "index_direction": "up",
                "sector_direction": "up",
                "stock_direction": "flat",
                "no_behavior_change": True,
            },
        },
        source_path="runtime_data/market_breadth_daily_last.json",
    )

    assert out["crosscheck_signal"] == "YELLOW"
    assert out["market_env_direction_confirmed"] is False
    assert out["market_env_direction_warning"] is True
    assert out["usage_boundary"] == "market_env_validation_readonly_confirmation_only"
    must_not_read_as = out["must_not_read_as"]
    assert isinstance(must_not_read_as, list)
    assert "rl_observation_input" in must_not_read_as
