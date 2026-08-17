"""
文件路径：tests/unit/share/utils/test_stock_selection_adjusted_price_features.py
文件名：test_stock_selection_adjusted_price_features.py
文件职责：验证候选 selector 的同日复权双视图与 15 项股性纯函数，不接入现役 v11.1。
"""

from __future__ import annotations

from typing import cast

import numpy as np
import pandas as pd
import pytest

from share.utils.stock_selection_feature_builders import (
    ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS,
    STOCK_SELECTION_ADJUSTED_PRICE_STOCK_BEHAVIOR_FEATURE_NAMES,
    build_stock_selection_adjusted_price_stock_behavior_features,
    build_stock_selection_exact_adjusted_price_view,
    build_stock_selection_features_v2,
)
from zservices.data.stock_behavior_runtime import _compute_symbol_behavior
from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
    _new_symbol_state,
    _record_price_feature_state,
    _state_to_price_frame,
)


def _make_split_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DatetimeIndex]:
    dates = pd.bdate_range("2026-01-05", periods=70)
    continuous_close = pd.Series(
        100.0 + np.arange(len(dates), dtype=float) * 0.15,
        index=dates,
    )
    split_index = 55
    factors = pd.Series(1.0, index=dates)
    factors.iloc[split_index:] = 2.0
    raw_close = continuous_close / factors
    volume = pd.Series(1000.0 + (np.arange(len(dates)) % 9) * 25.0, index=dates)
    ohlcv = pd.DataFrame(
        {
            "trade_date": dates.strftime("%Y%m%d"),
            "open": raw_close * 0.998,
            "high": raw_close * 1.012,
            "low": raw_close * 0.988,
            "close": raw_close,
            "volume": volume,
            "amount": raw_close * volume,
        }
    )
    adj_factor = pd.DataFrame(
        {
            "trade_date": dates.strftime("%Y-%m-%d"),
            "adj_factor": factors.to_numpy(),
        }
    )
    return ohlcv, adj_factor, dates


def _ready_adjusted_view() -> tuple[pd.DataFrame, dict[str, object], pd.DataFrame, pd.DatetimeIndex]:
    ohlcv, adj_factor, dates = _make_split_frames()
    adjusted, diagnostic = build_stock_selection_exact_adjusted_price_view(
        ohlcv_df=ohlcv,
        adj_factor_df=adj_factor,
        as_of_date=str(dates[-1].date()),
    )
    assert adjusted is not None
    assert diagnostic["status"] == "ready"
    return adjusted, diagnostic, ohlcv, dates


def test_exact_same_day_adjustment_removes_split_jump_and_preserves_raw_trading_fields() -> None:
    adjusted, diagnostic, ohlcv, dates = _ready_adjusted_view()

    assert len(adjusted) == ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS
    assert adjusted.index[-1] == dates[-1]
    assert float(ohlcv["close"].pct_change().min()) < -0.45
    assert float(adjusted["close"].pct_change().abs().max()) < 0.01

    raw_tail = ohlcv.tail(ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS).reset_index(drop=True)
    np.testing.assert_allclose(adjusted["volume"].to_numpy(), raw_tail["volume"].to_numpy())
    np.testing.assert_allclose(adjusted["amount"].to_numpy(), raw_tail["amount"].to_numpy())
    np.testing.assert_allclose(adjusted["raw_close"].to_numpy(), raw_tail["close"].to_numpy())
    assert diagnostic["as_of_factor"] == 2.0
    assert diagnostic["atr_to_raw_price_scale"] == 0.5


def test_adjusted_view_exposes_factor_needed_to_convert_adjusted_atr_to_current_raw_scale() -> None:
    adjusted, diagnostic, raw_ohlcv, _ = _ready_adjusted_view()
    previous_close = adjusted["close"].shift(1)
    true_range = pd.concat(
        [
            (adjusted["high"] - adjusted["low"]).abs(),
            (adjusted["high"] - previous_close).abs(),
            (adjusted["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    adjusted_atr = float(true_range.tail(20).mean())
    as_of_factor = cast(float, diagnostic["as_of_factor"])

    assert adjusted_atr / as_of_factor == pytest.approx(
        adjusted_atr * cast(float, diagnostic["atr_to_raw_price_scale"])
    )
    adjusted_atr_10 = float(true_range.tail(10).mean())
    raw_true_range_10 = pd.concat(
        [
            (raw_ohlcv["high"] - raw_ohlcv["low"]).abs(),
            (raw_ohlcv["high"] - raw_ohlcv["close"].shift(1)).abs(),
            (raw_ohlcv["low"] - raw_ohlcv["close"].shift(1)).abs(),
        ],
        axis=1,
    ).max(axis=1)
    assert adjusted_atr_10 / as_of_factor == pytest.approx(float(raw_true_range_10.tail(10).mean()))


@pytest.mark.parametrize(
    ("mutation", "expected_reason"),
    [
        ("missing", "missing_adj_factor_trade_dates"),
        ("duplicate", "duplicate_adj_factor_trade_dates"),
        ("zero", "invalid_adj_factor_values"),
        ("nan", "invalid_adj_factor_values"),
    ],
)
def test_exact_same_day_adjustment_fails_closed_for_required_factor_defects(
    mutation: str,
    expected_reason: str,
) -> None:
    ohlcv, adj_factor, dates = _make_split_frames()
    target_date = dates[-8].strftime("%Y-%m-%d")
    target_mask = adj_factor["trade_date"] == target_date
    if mutation == "missing":
        adj_factor = adj_factor.loc[~target_mask].copy()
    elif mutation == "duplicate":
        adj_factor = pd.concat([adj_factor, adj_factor.loc[target_mask]], ignore_index=True)
    elif mutation == "zero":
        adj_factor.loc[target_mask, "adj_factor"] = 0.0
    else:
        adj_factor.loc[target_mask, "adj_factor"] = np.nan

    adjusted, diagnostic = build_stock_selection_exact_adjusted_price_view(
        ohlcv_df=ohlcv,
        adj_factor_df=adj_factor,
        as_of_date=str(dates[-1].date()),
    )

    assert adjusted is None
    assert diagnostic["status"] == "failed"
    assert diagnostic["reason"] == expected_reason
    assert diagnostic["as_of_factor"] is None
    assert diagnostic["atr_to_raw_price_scale"] is None


def test_adjustment_ignores_factor_defects_older_than_required_61_row_window() -> None:
    ohlcv, adj_factor, dates = _make_split_frames()
    old_row = adj_factor.iloc[[0]].copy()
    old_row["adj_factor"] = 0.0
    adj_factor = pd.concat([adj_factor, old_row], ignore_index=True)

    adjusted, diagnostic = build_stock_selection_exact_adjusted_price_view(
        ohlcv_df=ohlcv,
        adj_factor_df=adj_factor,
        as_of_date=str(dates[-1].date()),
    )

    assert adjusted is not None
    assert diagnostic["status"] == "ready"


def test_candidate_stock_behavior_matches_runtime_formulas_and_has_no_split_crash() -> None:
    adjusted, _, _, dates = _ready_adjusted_view()
    market_return_20d = 0.03
    candidate = build_stock_selection_adjusted_price_stock_behavior_features(
        continuous_ohlcv_df=adjusted,
        market_return_20d=market_return_20d,
    )
    assert candidate is not None
    assert tuple(candidate) == STOCK_SELECTION_ADJUSTED_PRICE_STOCK_BEHAVIOR_FEATURE_NAMES
    assert candidate["crash_tail_ratio_20d"] == 0.0

    runtime_input = adjusted.reset_index()
    runtime_input["symbol"] = "TEST"
    target_ts = pd.Timestamp(dates[-1]).normalize()
    runtime = _compute_symbol_behavior(
        runtime_input,
        target_ts=target_ts,
        market_return_20d_by_date={target_ts: market_return_20d},
    )
    assert runtime["ready_flag"] == 1
    for feature_name in STOCK_SELECTION_ADJUSTED_PRICE_STOCK_BEHAVIOR_FEATURE_NAMES:
        assert candidate[feature_name] == pytest.approx(cast(float, runtime[feature_name]))


def test_candidate_stock_behavior_requires_explicit_finite_market_return() -> None:
    adjusted, _, _, _ = _ready_adjusted_view()

    assert (
        build_stock_selection_adjusted_price_stock_behavior_features(
            continuous_ohlcv_df=adjusted,
            market_return_20d=float("nan"),
        )
        is None
    )


def test_features_v2_preserves_raw_amount_when_prices_are_adjusted() -> None:
    dates = pd.date_range("2026-01-01", periods=61, freq="D")
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 200.0,
            "volume": 10.0,
            "amount": 1_000.0,
        }
    )

    features = build_stock_selection_features_v2(ohlcv_df=frame, as_of_date="2026-03-02")

    assert features is not None
    assert features["avg_amount_60d"] == pytest.approx(1_000.0)


def test_selector_state_keeps_formal_60d_aggregates_separate_from_candidate_61d_price_view() -> None:
    state = _new_symbol_state(lookahead_days=12)

    assert state.vol_hist.maxlen == 60
    assert state.amt_hist.maxlen == 60
    assert state.raw_volume_feature_hist.maxlen == ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS
    assert state.raw_amount_feature_hist.maxlen == ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS

    for index in range(ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS):
        _record_price_feature_state(
            st=state,
            as_of_date=f"2026-01-{index + 1:02d}",
            price_factor=2.0,
            open_price=100.0 + index,
            high_price=101.0 + index,
            low_price=99.0 + index,
            close_price=100.5 + index,
            raw_volume=1000.0 + index,
            raw_amount=100_000.0 + index,
        )

    frame = _state_to_price_frame(state)
    assert len(frame) == ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS
    assert frame.iloc[-1]["trade_date"] == "2026-01-61"
    assert frame.iloc[-1]["volume"] == pytest.approx(1060.0)
    assert frame.iloc[-1]["amount"] == pytest.approx(100_060.0)
    assert state.current_price_factor == 2.0
