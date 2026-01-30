"""
文件路径：tests/unit/test_trading_plan_page_market_env_display.py
文件名：test_trading_plan_page_market_env_display.py
主要功能/职责：验证 TradingPlanPage 对 diagnostics.market_env 的展示转换：
- neutral/震荡不是“缺数据”
- 概率分布字段能透传（用于 UI 解释，而不是交易逻辑）
"""

from __future__ import annotations

from zui.pages.trading_plan_page import _market_env_display_from_diagnostics


def test_market_env_display_neutral_is_not_missing_and_keeps_probabilities() -> None:
    diagnostics = {
        "market_env": {
            "status": "success",
            "environment": "neutral",
            "volatility_state": "medium",
            "trend_direction": "sideways",
            "confidence": 0.33,
            "risk_level": "medium",
            "index_symbol": "000001.SH",
            "input_rows": 120,
            "probability_distribution": {"neutral": 0.33, "trend_up": 0.25, "trend_down": 0.2},
        }
    }
    out = _market_env_display_from_diagnostics(diagnostics)
    assert out.get("status") == "success"
    assert out.get("environment") == "震荡（无明显趋势）"
    prob = out.get("probability_distribution")
    assert isinstance(prob, dict)
    assert prob.get("neutral") == 0.33


def test_market_env_display_missing_is_unknown() -> None:
    diagnostics = {"market_env": {"status": "failed", "reason": "index_data_missing"}}
    out = _market_env_display_from_diagnostics(diagnostics)
    assert out.get("status") == "failed"
    assert out.get("environment") == "未知"
