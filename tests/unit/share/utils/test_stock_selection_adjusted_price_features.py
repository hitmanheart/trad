"""
文件路径：tests/unit/share/utils/test_stock_selection_adjusted_price_features.py
文件名：test_stock_selection_adjusted_price_features.py
文件职责：验证候选 selector 的同日复权双视图与 15 项股性纯函数，不接入现役 v11.1。
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
import pytest

from share.utils.stock_selection_feature_builders import (
    ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS,
    STOCK_SELECTION_ADJUSTED_PRICE_STOCK_BEHAVIOR_FEATURE_NAMES,
    build_stock_selection_adjusted_price_stock_behavior_features,
    build_stock_selection_adjusted_price_stock_behavior_features_from_arrays,
    build_stock_selection_exact_adjusted_price_view,
    build_stock_selection_features_v2,
)
from zservices.data.stock_behavior_runtime import _compute_symbol_behavior
from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
    _build_adjusted_structure_intent_row,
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

    array_candidate = build_stock_selection_adjusted_price_stock_behavior_features_from_arrays(
        open_values=adjusted["open"].to_numpy(dtype=float),
        high_values=adjusted["high"].to_numpy(dtype=float),
        low_values=adjusted["low"].to_numpy(dtype=float),
        close_values=adjusted["close"].to_numpy(dtype=float),
        volume_values=adjusted["volume"].to_numpy(dtype=float),
        amount_values=adjusted["amount"].to_numpy(dtype=float),
        market_return_20d=market_return_20d,
    )
    assert array_candidate == pytest.approx(candidate)


@pytest.mark.parametrize("seed", [3, 17, 41, 89])
def test_adjusted_array_core_matches_runtime_on_varied_windows(seed: int) -> None:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2026-01-05", periods=ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS)
    daily_returns = rng.normal(loc=0.001, scale=0.025, size=len(dates))
    close = 100.0 * np.cumprod(1.0 + np.clip(daily_returns, -0.08, 0.08))
    open_values = close * (1.0 + rng.normal(0.0, 0.006, size=len(dates)))
    high = np.maximum(open_values, close) * (1.0 + rng.uniform(0.002, 0.025, size=len(dates)))
    low = np.minimum(open_values, close) * (1.0 - rng.uniform(0.002, 0.025, size=len(dates)))
    volume = rng.uniform(800.0, 2_500.0, size=len(dates))
    amount = close * volume
    market_return_20d = float(rng.normal(0.0, 0.03))
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "symbol": ["TEST"] * len(dates),
            "open": open_values,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": amount,
        }
    )

    candidate = build_stock_selection_adjusted_price_stock_behavior_features_from_arrays(
        open_values=open_values,
        high_values=high,
        low_values=low,
        close_values=close,
        volume_values=volume,
        amount_values=amount,
        market_return_20d=market_return_20d,
    )
    runtime = _compute_symbol_behavior(
        frame,
        target_ts=dates[-1],
        market_return_20d_by_date={dates[-1]: market_return_20d},
    )

    assert candidate is not None
    assert runtime["ready_flag"] == 1
    for feature_name in STOCK_SELECTION_ADJUSTED_PRICE_STOCK_BEHAVIOR_FEATURE_NAMES:
        assert candidate[feature_name] == pytest.approx(
            cast(float, runtime[feature_name]),
            rel=1e-10,
            abs=1e-12,
        )


def test_adjusted_array_core_preserves_nonzero_skew_at_tiny_variance() -> None:
    dates = pd.bdate_range("2026-01-05", periods=ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS)
    tiny_returns = np.resize(
        np.asarray([-2.0e-13, -1.0e-13, 0.5e-13, 3.0e-13], dtype=float),
        len(dates),
    )
    close = 100.0 * np.cumprod(1.0 + tiny_returns)
    open_values = close.copy()
    high = close * 1.001
    low = close * 0.999
    volume = np.linspace(1_000.0, 1_100.0, len(dates))
    amount = close * volume
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "symbol": ["TEST"] * len(dates),
            "open": open_values,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": amount,
        }
    )

    candidate = build_stock_selection_adjusted_price_stock_behavior_features_from_arrays(
        open_values=open_values,
        high_values=high,
        low_values=low,
        close_values=close,
        volume_values=volume,
        amount_values=amount,
        market_return_20d=0.0,
    )
    runtime = _compute_symbol_behavior(
        frame,
        target_ts=dates[-1],
        market_return_20d_by_date={dates[-1]: 0.0},
    )

    assert candidate is not None
    assert abs(candidate["return_skew_20d"]) > 0.0
    assert candidate["return_skew_20d"] == pytest.approx(
        cast(float, runtime["return_skew_20d"]),
        rel=1e-10,
        abs=1e-12,
    )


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

    frame = _state_to_price_frame(state, symbol="TEST")
    assert len(frame) == ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS
    assert set(frame["symbol"]) == {"TEST"}
    assert frame.iloc[-1]["trade_date"] == "2026-01-61"
    assert frame.iloc[-1]["volume"] == pytest.approx(1060.0)
    assert frame.iloc[-1]["amount"] == pytest.approx(100_060.0)
    assert state.current_price_factor == 2.0


def test_adjusted_structure_features_keep_symbol_contract_and_are_finite() -> None:
    state = _new_symbol_state(lookahead_days=12)
    dates = pd.bdate_range("2026-01-05", periods=ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS)
    for index, trade_date in enumerate(dates):
        close = 100.0 + index * 0.2
        _record_price_feature_state(
            st=state,
            as_of_date=trade_date.strftime("%Y-%m-%d"),
            price_factor=1.0,
            open_price=close * 0.998,
            high_price=close * 1.012,
            low_price=close * 0.988,
            close_price=close,
            raw_volume=1_000.0 + index * 5.0,
            raw_amount=close * (1_000.0 + index * 5.0),
        )

    frame = _state_to_price_frame(state, symbol="TEST")
    structure = _build_adjusted_structure_intent_row(frame=frame)
    scores = cast(dict[str, float], structure["structure_scores"])

    assert np.isfinite(scores["pullback_quality"])
    assert np.isfinite(scores["distribution_risk_score"])


def test_adjusted_daily_auxiliary_context_skips_raw_stock_behavior_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers as helpers

    class _ForbiddenStockBehaviorProvider:
        def _load_day(self, _as_of_yyyymmdd: str) -> pd.DataFrame:
            raise AssertionError("adjusted scan must not load raw stock behavior")

    monkeypatch.setattr(helpers, "load_suspend_snapshot", lambda _date: pd.DataFrame())
    monkeypatch.setattr(helpers, "load_stk_limit_snapshot", lambda _date: pd.DataFrame())
    monkeypatch.setattr(
        helpers,
        "filter_universe_tradable_as_of_snapshot",
        lambda **kwargs: (list(kwargs["universe"]), {}),
    )
    result = helpers._load_daily_auxiliary_context(
        df_day=pd.DataFrame(
            {
                "symbol": ["TEST"],
                "open": [10.0],
                "high": [10.2],
                "low": [9.8],
                "close": [10.1],
                "volume": [1_000.0],
            }
        ),
        as_of_date="2026-08-21",
        as_of_yyyymmdd="20260821",
        want_v3=False,
        want_v4=False,
        want_v5=False,
        want_v6=False,
        want_v7=False,
        want_v8=False,
        want_v9=False,
        want_v10_1=False,
        want_v10_2a=False,
        want_v10_2b=False,
        want_v11=False,
        want_v11_1=True,
        fundamental_dir=tmp_path,
        margin_dir=tmp_path,
        fund_flow_dir=tmp_path,
        fina_provider=None,
        sector_provider=None,
        stock_behavior_provider=_ForbiddenStockBehaviorProvider(),
        sector_summary_frame=pd.DataFrame(),
        use_adjusted_price=True,
    )

    assert result["stock_behavior_map"] == {}
