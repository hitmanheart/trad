"""
文件路径：tests/unit/share/utils/test_lgbm_ranker_label_family.py
文件名：test_lgbm_ranker_label_family.py
文件职责：验证 LGBMRanker 第一版 trader 标签族的默认绑定和核心打分语义不漂移。
"""

from __future__ import annotations

from share.utils.stock_selection_supervised_features import (
    build_ranker_label_from_multi_horizon_outcomes,
    build_ranker_label_from_window,
    get_default_lgbm_ranker_label_spec,
    is_multi_horizon_ranker_label_family,
    requires_experimental_multi_horizon_label_gate,
    resolve_ranker_label_lookahead_trading_days,
    resolve_ranker_label_maturity_horizon_days,
)


def test_default_lgbm_ranker_label_spec_binds_traders_to_distinct_families() -> None:
    stable = get_default_lgbm_ranker_label_spec(trader_type="stable", horizon_days=12)
    trend = get_default_lgbm_ranker_label_spec(trader_type="trend", horizon_days=10)
    opportunistic = get_default_lgbm_ranker_label_spec(trader_type="opportunistic", horizon_days=5)
    explorer = get_default_lgbm_ranker_label_spec(trader_type="explorer", horizon_days=5)

    assert stable["label_family"] == "quality_guard_v2"
    assert trend["label_family"] == "trend_retention_v2"
    assert opportunistic["label_family"] == "asymmetric_offense_v2"
    assert explorer["label_family"] == "explorer_repair_horizon_confirmation_v1"
    assert str(stable["label_version"]) == "label_v7_industry_neutral_quality_guard_v2_h12"


def test_multi_horizon_label_maturity_uses_the_longest_consumed_outcome() -> None:
    assert resolve_ranker_label_maturity_horizon_days(
        label_family="explorer_repair_horizon_confirmation_v1",
        fallback_horizon_days=5,
    ) == 60
    assert resolve_ranker_label_maturity_horizon_days(
        label_family="explorer_repair_max20_confirmation_v1",
        fallback_horizon_days=5,
    ) == 20
    assert resolve_ranker_label_maturity_horizon_days(
        label_family="trend_retention_v2",
        fallback_horizon_days=10,
    ) == 10


def test_label_lookahead_includes_t1_and_effective_multi_horizon_family() -> None:
    assert resolve_ranker_label_lookahead_trading_days(
        trader_type="opportunistic",
        horizon_days=5,
    ) == 6
    assert resolve_ranker_label_lookahead_trading_days(
        trader_type="explorer",
        horizon_days=5,
    ) == 61
    assert resolve_ranker_label_lookahead_trading_days(
        trader_type="explorer",
        horizon_days=5,
        label_spec_overrides={"label_family": "explorer_repair_max20_confirmation_v1"},
    ) == 21


def test_explorer_max20_label_does_not_consume_60d_outcomes() -> None:
    common_returns = {"5d": 0.01, "10d": 0.03, "20d": 0.06}
    common_drawdowns = {"10d": 0.04, "20d": 0.07}
    without_60d = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_max20_confirmation_v1",
        future_returns_by_horizon=common_returns,
        future_max_drawdowns_by_horizon=common_drawdowns,
    )
    with_adverse_60d = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_max20_confirmation_v1",
        future_returns_by_horizon={**common_returns, "60d": -0.80},
        future_max_drawdowns_by_horizon={**common_drawdowns, "60d": 0.95},
    )

    assert without_60d is not None
    assert with_adverse_60d == without_60d
    assert requires_experimental_multi_horizon_label_gate(
        "explorer_repair_max20_confirmation_v1"
    ) is True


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


def test_front_row_drawdown_guard_penalizes_same_return_with_deeper_drawdown() -> None:
    y_controlled = build_ranker_label_from_window(
        label_family="front_row_drawdown_guard_v1",
        open_entry=100.0,
        open_exit=108.0,
        highs=[106.0, 110.0],
        lows=[97.0, 98.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.08,
    )
    y_deep_drawdown = build_ranker_label_from_window(
        label_family="front_row_drawdown_guard_v1",
        open_entry=100.0,
        open_exit=108.0,
        highs=[106.0, 110.0],
        lows=[84.0, 86.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.08,
    )
    assert y_controlled is not None and y_deep_drawdown is not None
    assert float(y_controlled) > float(y_deep_drawdown)


def test_front_row_drawdown_guard_penalizes_terminal_loss_more_than_asymmetric_offense() -> None:
    guarded = build_ranker_label_from_window(
        label_family="front_row_drawdown_guard_v1",
        open_entry=100.0,
        open_exit=94.0,
        highs=[107.0, 109.0],
        lows=[88.0, 90.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.08,
    )
    old_offense = build_ranker_label_from_window(
        label_family="asymmetric_offense_v2",
        open_entry=100.0,
        open_exit=94.0,
        highs=[107.0, 109.0],
        lows=[88.0, 90.0],
        commission=0.0,
        slippage=0.0,
        tail_risk_threshold=0.08,
    )
    assert guarded is not None and old_offense is not None
    assert float(guarded) < float(old_offense)


def test_multi_horizon_opportunistic_label_requires_all_weighted_returns() -> None:
    out = build_ranker_label_from_multi_horizon_outcomes(
        label_family="opportunistic_style_horizon_weighting_v1",
        future_returns_by_horizon={"5d": 0.06, "10d": 0.08, "20d": -0.02},
        future_max_drawdowns_by_horizon={"20d": 0.10, "60d": 0.12},
    )
    assert out is None


def test_multi_horizon_opportunistic_label_rewards_balanced_short_term_upside() -> None:
    balanced = build_ranker_label_from_multi_horizon_outcomes(
        label_family="opportunistic_style_horizon_weighting_v1",
        future_returns_by_horizon={"5d": 0.06, "10d": 0.08, "20d": 0.03, "60d": 0.01},
        future_max_drawdowns_by_horizon={"20d": 0.09, "60d": 0.12},
    )
    brittle = build_ranker_label_from_multi_horizon_outcomes(
        label_family="opportunistic_style_horizon_weighting_v1",
        future_returns_by_horizon={"5d": 0.07, "10d": 0.09, "20d": -0.10, "60d": -0.18},
        future_max_drawdowns_by_horizon={"20d": 0.20, "60d": 0.28},
    )
    assert balanced is not None and brittle is not None
    assert float(balanced) > float(brittle)


def test_multi_horizon_opportunistic_label_hard_risk_guard_overrides_short_term_pop() -> None:
    guarded = build_ranker_label_from_multi_horizon_outcomes(
        label_family="opportunistic_style_horizon_weighting_v1",
        future_returns_by_horizon={"5d": 0.18, "10d": 0.20, "20d": -0.18, "60d": -0.28},
        future_max_drawdowns_by_horizon={"20d": 0.31, "60d": 0.42},
    )
    controlled = build_ranker_label_from_multi_horizon_outcomes(
        label_family="opportunistic_style_horizon_weighting_v1",
        future_returns_by_horizon={"5d": 0.10, "10d": 0.12, "20d": 0.02, "60d": -0.01},
        future_max_drawdowns_by_horizon={"20d": 0.14, "60d": 0.20},
    )
    assert guarded is not None and controlled is not None
    assert float(controlled) > float(guarded)


def test_multi_horizon_opportunistic_label_penalizes_deeper_long_horizon_drawdown() -> None:
    shallow = build_ranker_label_from_multi_horizon_outcomes(
        label_family="opportunistic_style_horizon_weighting_v1",
        future_returns_by_horizon={"5d": 0.05, "10d": 0.07, "20d": 0.01, "60d": -0.02},
        future_max_drawdowns_by_horizon={"20d": 0.10, "60d": 0.16},
    )
    deep = build_ranker_label_from_multi_horizon_outcomes(
        label_family="opportunistic_style_horizon_weighting_v1",
        future_returns_by_horizon={"5d": 0.05, "10d": 0.07, "20d": 0.01, "60d": -0.02},
        future_max_drawdowns_by_horizon={"20d": 0.24, "60d": 0.34},
    )
    assert shallow is not None and deep is not None
    assert float(shallow) > float(deep)


def test_multi_horizon_stable_label_rewards_compounding_consistency_over_short_spike() -> None:
    consistent = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_consistency_v1",
        future_returns_by_horizon={"5d": 0.02, "10d": 0.04, "20d": 0.08, "60d": 0.14},
        future_max_drawdowns_by_horizon={"20d": 0.08, "60d": 0.12},
    )
    brittle = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_consistency_v1",
        future_returns_by_horizon={"5d": 0.09, "10d": 0.10, "20d": -0.02, "60d": -0.04},
        future_max_drawdowns_by_horizon={"20d": 0.16, "60d": 0.22},
    )
    assert consistent is not None and brittle is not None
    assert float(consistent) > float(brittle)


def test_multi_horizon_stable_label_hard_risk_guard_blocks_deep_drawdown_path() -> None:
    guarded = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_consistency_v1",
        future_returns_by_horizon={"5d": 0.03, "10d": 0.05, "20d": -0.10, "60d": -0.16},
        future_max_drawdowns_by_horizon={"20d": 0.24, "60d": 0.31},
    )
    controlled = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_consistency_v1",
        future_returns_by_horizon={"5d": 0.02, "10d": 0.04, "20d": 0.06, "60d": 0.10},
        future_max_drawdowns_by_horizon={"20d": 0.09, "60d": 0.14},
    )
    assert guarded is not None and controlled is not None
    assert float(controlled) > float(guarded)


def test_multi_horizon_stable_quality_floor_rewards_real_compounding_edge_over_low_beta_flat_path() -> None:
    compounding = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_quality_floor_v1",
        future_returns_by_horizon={"5d": 0.01, "10d": 0.03, "20d": 0.07, "60d": 0.13},
        future_max_drawdowns_by_horizon={"20d": 0.08, "60d": 0.13},
    )
    flat = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_quality_floor_v1",
        future_returns_by_horizon={"5d": 0.01, "10d": 0.02, "20d": 0.01, "60d": 0.03},
        future_max_drawdowns_by_horizon={"20d": 0.04, "60d": 0.07},
    )
    assert compounding is not None and flat is not None
    assert float(compounding) > float(flat)


def test_multi_horizon_stable_quality_floor_positive_return_floor_blocks_smooth_but_weak_path() -> None:
    guarded = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_quality_floor_v1",
        future_returns_by_horizon={"5d": 0.02, "10d": 0.02, "20d": 0.00, "60d": 0.04},
        future_max_drawdowns_by_horizon={"20d": 0.05, "60d": 0.08},
    )
    qualified = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_compounding_quality_floor_v1",
        future_returns_by_horizon={"5d": 0.01, "10d": 0.03, "20d": 0.05, "60d": 0.10},
        future_max_drawdowns_by_horizon={"20d": 0.08, "60d": 0.12},
    )
    assert guarded is not None and qualified is not None
    assert float(qualified) > float(guarded)


def test_multi_horizon_stable_short_mid_confirmation_floor_blocks_weak_near_term_path() -> None:
    confirmed = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_short_mid_confirmation_floor_v1",
        future_returns_by_horizon={"5d": 0.01, "10d": 0.03, "20d": 0.06, "60d": 0.12},
        future_max_drawdowns_by_horizon={"10d": 0.05, "20d": 0.09, "60d": 0.13},
    )
    weak_short_mid = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_short_mid_confirmation_floor_v1",
        future_returns_by_horizon={"5d": -0.04, "10d": -0.05, "20d": -0.01, "60d": 0.20},
        future_max_drawdowns_by_horizon={"10d": 0.04, "20d": 0.07, "60d": 0.10},
    )
    assert confirmed is not None and weak_short_mid is not None
    assert float(confirmed) > float(weak_short_mid)


def test_multi_horizon_stable_short_mid_confirmation_floor_is_formal_label_family() -> None:
    assert is_multi_horizon_ranker_label_family("stable_short_mid_confirmation_floor_v1") is True
    assert requires_experimental_multi_horizon_label_gate("stable_short_mid_confirmation_floor_v1") is False


def test_multi_horizon_stable_high_certainty_caps_large_winner_and_prefers_low_loss_tail() -> None:
    steady = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_high_certainty_trade_quality_v1",
        future_returns_by_horizon={"5d": 0.012, "10d": 0.025, "20d": 0.040, "60d": 0.060},
        future_max_drawdowns_by_horizon={"5d": 0.02, "10d": 0.04, "20d": 0.06, "60d": 0.10},
    )
    volatile_big_winner = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_high_certainty_trade_quality_v1",
        future_returns_by_horizon={"5d": 0.080, "10d": 0.120, "20d": 0.180, "60d": 0.300},
        future_max_drawdowns_by_horizon={"5d": 0.08, "10d": 0.12, "20d": 0.18, "60d": 0.26},
    )
    weak_loss_tail = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_high_certainty_trade_quality_v1",
        future_returns_by_horizon={"5d": -0.015, "10d": -0.020, "20d": -0.030, "60d": 0.100},
        future_max_drawdowns_by_horizon={"5d": 0.03, "10d": 0.05, "20d": 0.08, "60d": 0.12},
    )
    assert steady is not None and volatile_big_winner is not None and weak_loss_tail is not None
    assert float(steady) > float(volatile_big_winner)
    assert float(steady) > float(weak_loss_tail)


def test_multi_horizon_stable_high_certainty_is_formal_label_family() -> None:
    assert is_multi_horizon_ranker_label_family("stable_high_certainty_trade_quality_v1") is True
    assert requires_experimental_multi_horizon_label_gate("stable_high_certainty_trade_quality_v1") is False


def test_multi_horizon_stable_positive_rate_return_floor_preserves_profit_floor() -> None:
    steady_positive = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_positive_rate_return_floor_v1",
        future_returns_by_horizon={"5d": 0.020, "10d": 0.040, "20d": 0.070, "60d": 0.090},
        future_max_drawdowns_by_horizon={"5d": 0.03, "10d": 0.05, "20d": 0.08, "60d": 0.13},
    )
    low_tail_but_losing = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_positive_rate_return_floor_v1",
        future_returns_by_horizon={"5d": -0.025, "10d": -0.020, "20d": -0.015, "60d": -0.020},
        future_max_drawdowns_by_horizon={"5d": 0.02, "10d": 0.03, "20d": 0.05, "60d": 0.08},
    )
    volatile_big_winner = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_positive_rate_return_floor_v1",
        future_returns_by_horizon={"5d": 0.120, "10d": 0.180, "20d": 0.260, "60d": 0.360},
        future_max_drawdowns_by_horizon={"5d": 0.10, "10d": 0.14, "20d": 0.20, "60d": 0.28},
    )
    assert steady_positive is not None and low_tail_but_losing is not None and volatile_big_winner is not None
    assert float(steady_positive) > float(low_tail_but_losing)
    assert float(steady_positive) > float(volatile_big_winner)


def test_multi_horizon_stable_positive_rate_return_floor_is_formal_label_family() -> None:
    assert is_multi_horizon_ranker_label_family("stable_positive_rate_return_floor_v1") is True
    assert requires_experimental_multi_horizon_label_gate("stable_positive_rate_return_floor_v1") is False


def test_multi_horizon_stable_return_first_compounding_rewards_real_profit_over_flat_safety() -> None:
    real_profit = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_return_first_compounding_v1",
        future_returns_by_horizon={"5d": 0.040, "10d": 0.080, "20d": 0.160, "60d": 0.250},
        future_max_drawdowns_by_horizon={"20d": 0.10, "60d": 0.16},
    )
    flat_safety = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_return_first_compounding_v1",
        future_returns_by_horizon={"5d": 0.005, "10d": 0.010, "20d": 0.015, "60d": 0.030},
        future_max_drawdowns_by_horizon={"20d": 0.03, "60d": 0.05},
    )
    clear_break = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_return_first_compounding_v1",
        future_returns_by_horizon={"5d": 0.060, "10d": 0.080, "20d": -0.040, "60d": 0.100},
        future_max_drawdowns_by_horizon={"20d": 0.16, "60d": 0.24},
    )
    assert real_profit is not None and flat_safety is not None and clear_break is not None
    assert float(real_profit) > float(flat_safety)
    assert float(real_profit) > float(clear_break)


def test_multi_horizon_stable_mid_short_return_confirmation_blocks_weak_10d_20d_path() -> None:
    confirmed = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_mid_short_return_confirmation_v1",
        future_returns_by_horizon={"5d": 0.015, "10d": 0.045, "20d": 0.080, "60d": 0.120},
        future_max_drawdowns_by_horizon={"10d": 0.04, "20d": 0.08, "60d": 0.13},
    )
    late_only = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_mid_short_return_confirmation_v1",
        future_returns_by_horizon={"5d": -0.010, "10d": -0.035, "20d": -0.030, "60d": 0.220},
        future_max_drawdowns_by_horizon={"10d": 0.06, "20d": 0.09, "60d": 0.14},
    )
    assert confirmed is not None and late_only is not None
    assert float(confirmed) > float(late_only)


def test_multi_horizon_stable_profit_capture_no_cap_allows_controlled_big_winner() -> None:
    controlled_winner = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_profit_capture_no_cap_v1",
        future_returns_by_horizon={"5d": 0.070, "10d": 0.120, "20d": 0.220, "60d": 0.300},
        future_max_drawdowns_by_horizon={"5d": 0.06, "10d": 0.10, "20d": 0.16, "60d": 0.24},
    )
    small_steady = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_profit_capture_no_cap_v1",
        future_returns_by_horizon={"5d": 0.010, "10d": 0.025, "20d": 0.050, "60d": 0.080},
        future_max_drawdowns_by_horizon={"5d": 0.02, "10d": 0.04, "20d": 0.07, "60d": 0.11},
    )
    deep_drawdown = build_ranker_label_from_multi_horizon_outcomes(
        label_family="stable_profit_capture_no_cap_v1",
        future_returns_by_horizon={"5d": 0.070, "10d": 0.120, "20d": 0.220, "60d": 0.300},
        future_max_drawdowns_by_horizon={"5d": 0.16, "10d": 0.21, "20d": 0.30, "60d": 0.40},
    )
    assert controlled_winner is not None and small_steady is not None and deep_drawdown is not None
    assert float(controlled_winner) > float(small_steady)
    assert float(controlled_winner) > float(deep_drawdown)


def test_multi_horizon_stable_s7_s8_s9_are_formal_label_families() -> None:
    for family in (
        "stable_return_first_compounding_v1",
        "stable_mid_short_return_confirmation_v1",
        "stable_profit_capture_no_cap_v1",
    ):
        assert is_multi_horizon_ranker_label_family(family) is True
        assert requires_experimental_multi_horizon_label_gate(family) is False


def test_multi_horizon_explorer_repair_confirmation_penalizes_short_pop_without_follow_through() -> None:
    confirmed = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_horizon_confirmation_v1",
        future_returns_by_horizon={"5d": 0.03, "10d": 0.06, "20d": 0.08, "60d": 0.06},
        future_max_drawdowns_by_horizon={"20d": 0.12, "60d": 0.18},
    )
    fake_repair = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_horizon_confirmation_v1",
        future_returns_by_horizon={"5d": 0.14, "10d": 0.01, "20d": -0.09, "60d": -0.14},
        future_max_drawdowns_by_horizon={"20d": 0.23, "60d": 0.31},
    )
    assert confirmed is not None and fake_repair is not None
    assert float(confirmed) > float(fake_repair)


def test_multi_horizon_explorer_repair_confirmation_rewards_same_repair_with_better_tail_control() -> None:
    controlled = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_horizon_confirmation_v1",
        future_returns_by_horizon={"5d": 0.02, "10d": 0.05, "20d": 0.07, "60d": 0.04},
        future_max_drawdowns_by_horizon={"20d": 0.13, "60d": 0.20},
    )
    brittle = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_horizon_confirmation_v1",
        future_returns_by_horizon={"5d": 0.02, "10d": 0.05, "20d": 0.07, "60d": 0.04},
        future_max_drawdowns_by_horizon={"20d": 0.22, "60d": 0.33},
    )
    assert controlled is not None and brittle is not None
    assert float(controlled) > float(brittle)


def test_research_only_explorer_short_confirmation_prefers_earlier_follow_through() -> None:
    early_follow_through = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_short_confirmation_v1",
        future_returns_by_horizon={"5d": 0.090, "10d": 0.090, "20d": 0.080, "60d": 0.060},
        future_max_drawdowns_by_horizon={"10d": 0.05, "20d": 0.10, "60d": 0.16},
    )
    late_follow_through = build_ranker_label_from_multi_horizon_outcomes(
        label_family="explorer_repair_short_confirmation_v1",
        future_returns_by_horizon={"5d": -0.010, "10d": 0.090, "20d": 0.100, "60d": 0.060},
        future_max_drawdowns_by_horizon={"10d": 0.05, "20d": 0.10, "60d": 0.16},
    )

    assert early_follow_through is not None and late_follow_through is not None
    assert float(early_follow_through) > float(late_follow_through)
    assert requires_experimental_multi_horizon_label_gate("explorer_repair_short_confirmation_v1") is True
