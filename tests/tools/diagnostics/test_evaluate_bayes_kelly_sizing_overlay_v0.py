"""
文件路径：tests/tools/diagnostics/test_evaluate_bayes_kelly_sizing_overlay_v0.py
文件名：test_evaluate_bayes_kelly_sizing_overlay_v0.py
文件职责：回归保护 Bayes/Kelly sizing overlay v0 只读仓位缩放分类，不让它退化成 Trader/RL 动作源。
"""

from tools.diagnostics.evaluate_bayes_kelly_sizing_overlay_v0 import _classify_overlay


def test_sizing_overlay_v0_scales_up_clean_high_score_boost() -> None:
    decision, target, reasons = _classify_overlay(
        target_a=0.05,
        target_b=0.08,
        score=0.92,
        exposure_b=0.70,
        breadth=0.62,
        breadth_bucket="strong",
        flags=[],
    )

    assert decision == "scale_up"
    assert target == 0.08
    assert reasons == ["boost_conditions_met"]


def test_sizing_overlay_v0_keeps_or_caps_overheated_boost() -> None:
    decision, target, reasons = _classify_overlay(
        target_a=0.05,
        target_b=0.08,
        score=0.92,
        exposure_b=0.70,
        breadth=0.62,
        breadth_bucket="strong",
        flags=["short_term_overheat"],
    )

    assert decision == "keep_or_cap"
    assert target == 0.05
    assert "short_term_overheat" in reasons


def test_sizing_overlay_v0_scales_down_on_trend_break() -> None:
    decision, target, reasons = _classify_overlay(
        target_a=0.08,
        target_b=0.08,
        score=0.91,
        exposure_b=0.55,
        breadth=0.50,
        breadth_bucket="neutral",
        flags=["deep_drawdown_or_trend_broken"],
    )

    assert decision == "scale_down"
    assert target == 0.064
    assert "deep_drawdown_or_trend_broken" in reasons


def test_sizing_overlay_v0_marks_watch_only_without_changing_action() -> None:
    decision, target, reasons = _classify_overlay(
        target_a=0.08,
        target_b=0.08,
        score=0.91,
        exposure_b=0.55,
        breadth=0.50,
        breadth_bucket="neutral",
        flags=["take_profit_watch_rebound"],
    )

    assert decision == "watch_only"
    assert target == 0.08
    assert "take_profit_watch_rebound" in reasons


def test_sizing_overlay_v0_applies_cash_cap_in_weak_market() -> None:
    decision, target, reasons = _classify_overlay(
        target_a=0.08,
        target_b=0.08,
        score=0.91,
        exposure_b=0.55,
        breadth=0.20,
        breadth_bucket="weak",
        flags=["high_volatility"],
    )

    assert decision == "cash_cap"
    assert target == 0.0
    assert "breadth_risk_off" in reasons
