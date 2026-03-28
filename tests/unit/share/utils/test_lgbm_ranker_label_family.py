"""
文件路径：tests/unit/share/utils/test_lgbm_ranker_label_family.py
文件名：test_lgbm_ranker_label_family.py
文件职责：验证 LGBMRanker 第一版 trader 标签族的默认绑定和核心打分语义不漂移。
"""

from __future__ import annotations

from share.utils.stock_selection_supervised_features import (
    build_ranker_label_from_window,
    get_default_lgbm_ranker_label_spec,
)


def test_default_lgbm_ranker_label_spec_binds_traders_to_distinct_families() -> None:
    stable = get_default_lgbm_ranker_label_spec(trader_type="stable", horizon_days=12)
    trend = get_default_lgbm_ranker_label_spec(trader_type="trend", horizon_days=10)
    opportunistic = get_default_lgbm_ranker_label_spec(trader_type="opportunistic", horizon_days=5)
    explorer = get_default_lgbm_ranker_label_spec(trader_type="explorer", horizon_days=5)

    assert stable["label_family"] == "quality_guard_v2"
    assert trend["label_family"] == "trend_retention_v2"
    assert opportunistic["label_family"] == "asymmetric_offense_v2"
    assert explorer["label_family"] == "structural_repair_v1"
    assert str(stable["label_version"]) == "label_v7_industry_neutral_quality_guard_v2_h12"


def test_quality_guard_penalizes_same_return_with_higher_drawdown() -> None:
    y_low_dd = build_ranker_label_from_window(
        label_family="quality_guard_v2",
        open_entry=100.0,
        open_exit=110.0,
        highs=[102.0, 111.0],
        lows=[98.0, 99.0],
        commission=0.0,
        slippage=0.0,
    )
    y_high_dd = build_ranker_label_from_window(
        label_family="quality_guard_v2",
        open_entry=100.0,
        open_exit=110.0,
        highs=[102.0, 111.0],
        lows=[90.0, 91.0],
        commission=0.0,
        slippage=0.0,
    )
    assert y_low_dd is not None and y_high_dd is not None
    assert float(y_low_dd) > float(y_high_dd)


def test_trend_retention_penalizes_breakout_then_giveback() -> None:
    y_retained = build_ranker_label_from_window(
        label_family="trend_retention_v2",
        open_entry=100.0,
        open_exit=110.0,
        highs=[111.0, 112.0],
        lows=[95.0, 96.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.07,
    )
    y_giveback = build_ranker_label_from_window(
        label_family="trend_retention_v2",
        open_entry=100.0,
        open_exit=110.0,
        highs=[125.0, 126.0],
        lows=[95.0, 96.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.07,
    )
    assert y_retained is not None and y_giveback is not None
    assert float(y_retained) > float(y_giveback)


def test_conviction_offense_rewards_big_terminal_winner() -> None:
    y_small = build_ranker_label_from_window(
        label_family="asymmetric_offense_v2",
        open_entry=100.0,
        open_exit=103.0,
        highs=[106.0, 107.0],
        lows=[95.0, 96.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.10,
    )
    y_big = build_ranker_label_from_window(
        label_family="asymmetric_offense_v2",
        open_entry=100.0,
        open_exit=112.0,
        highs=[114.0, 116.0],
        lows=[95.0, 96.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.10,
    )
    assert y_small is not None and y_big is not None
    assert float(y_big) > float(y_small)


def test_structural_repair_keeps_tail_risk_floor() -> None:
    y_ok = build_ranker_label_from_window(
        label_family="structural_repair_v1",
        open_entry=100.0,
        open_exit=108.0,
        highs=[112.0, 114.0],
        lows=[95.0, 96.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.12,
    )
    y_bad = build_ranker_label_from_window(
        label_family="structural_repair_v1",
        open_entry=100.0,
        open_exit=108.0,
        highs=[112.0, 114.0],
        lows=[82.0, 83.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.12,
    )
    assert y_ok is not None and y_bad is not None
    assert float(y_ok) > float(y_bad)


def test_structural_repair_penalizes_big_giveback_after_repair() -> None:
    y_retained = build_ranker_label_from_window(
        label_family="structural_repair_v1",
        open_entry=100.0,
        open_exit=108.0,
        highs=[109.0, 110.0],
        lows=[95.0, 96.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.12,
    )
    y_giveback = build_ranker_label_from_window(
        label_family="structural_repair_v1",
        open_entry=100.0,
        open_exit=108.0,
        highs=[123.0, 124.0],
        lows=[95.0, 96.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.12,
    )
    assert y_retained is not None and y_giveback is not None
    assert float(y_retained) > float(y_giveback)


def test_quality_guard_v2_penalizes_terminal_losses_more_than_small_wins() -> None:
    y_small_win = build_ranker_label_from_window(
        label_family="quality_guard_v2",
        open_entry=100.0,
        open_exit=103.0,
        highs=[104.0, 105.0],
        lows=[98.0, 99.0],
        commission=0.0,
        slippage=0.0,
    )
    y_terminal_loss = build_ranker_label_from_window(
        label_family="quality_guard_v2",
        open_entry=100.0,
        open_exit=96.0,
        highs=[101.0, 102.0],
        lows=[94.0, 95.0],
        commission=0.0,
        slippage=0.0,
    )
    assert y_small_win is not None and y_terminal_loss is not None
    assert float(y_small_win) > float(y_terminal_loss)
