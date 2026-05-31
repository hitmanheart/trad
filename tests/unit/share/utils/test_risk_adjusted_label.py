"""
文件路径：tests/unit/share/utils/test_risk_adjusted_label.py
文件名：test_risk_adjusted_label.py
文件职责：验证风险调整标签（open->open / drawdown-aware）的业务语义不漂移。
"""

from __future__ import annotations

import pandas as pd

from share.utils.stock_selection_supervised_features import (
    build_open_to_open_return_label,
    build_risk_adjusted_open_to_open_return_label,
)


def _mk_df(*, opens: list[float], highs: list[float] | None = None, lows: list[float] | None = None) -> pd.DataFrame:
    idx = pd.date_range("2025-01-01", periods=len(opens), freq="D")
    # normalise_ohlcv_df 目前要求 close 列存在（facts-only 约束）；这里用 open 近似填充 close。
    df = pd.DataFrame({"open": opens, "close": opens}, index=idx)
    if highs is not None:
        df["high"] = highs
    if lows is not None:
        df["low"] = lows
    # close/volume are irrelevant for open->open labels; keep minimal.
    return df


def _mk_business_day_df(*, opens: list[float]) -> pd.DataFrame:
    idx = pd.bdate_range("2025-01-06", periods=len(opens))
    return pd.DataFrame({"open": opens, "close": opens}, index=idx)


def test_stable_uptrend() -> None:
    # return=3%, max_dd=0.5% => label=6.0
    df = _mk_df(opens=[100.0, 100.0, 103.0], highs=[100.0, 103.0, 103.0], lows=[100.0, 102.485, 102.485])
    y = build_risk_adjusted_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-01",
        entry_delay_days=1,
        horizon_days=1,
        commission=0.0,
        slippage=0.0,
        epsilon=0.005,
    )
    assert y is not None
    assert abs(float(y) - 6.0) < 1e-6


def test_volatile_uptrend() -> None:
    # return=10%, max_dd=8% => label=1.25
    df = _mk_df(opens=[100.0, 100.0, 110.0], highs=[100.0, 110.0, 110.0], lows=[100.0, 101.2, 101.2])
    y = build_risk_adjusted_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-01",
        entry_delay_days=1,
        horizon_days=1,
        commission=0.0,
        slippage=0.0,
        epsilon=0.005,
    )
    assert y is not None
    assert abs(float(y) - 1.25) < 1e-6


def test_downtrend() -> None:
    df = _mk_df(opens=[100.0, 100.0, 95.0], highs=[100.0, 100.0, 100.0], lows=[100.0, 95.0, 95.0])
    y = build_risk_adjusted_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-01",
        entry_delay_days=1,
        horizon_days=1,
        commission=0.0,
        slippage=0.0,
        epsilon=0.005,
    )
    assert y is not None
    assert float(y) < 0.0


def test_zero_drawdown_uses_epsilon() -> None:
    # drawdown=0 => denom=epsilon
    df = _mk_df(opens=[100.0, 100.0, 101.0], highs=[100.0, 101.0, 101.0], lows=[100.0, 101.0, 101.0])
    y = build_risk_adjusted_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-01",
        entry_delay_days=1,
        horizon_days=1,
        commission=0.0,
        slippage=0.0,
        epsilon=0.005,
    )
    assert y is not None
    # return=1% => 0.01/0.005 = 2
    assert abs(float(y) - 2.0) < 1e-6


def test_missing_high_low_falls_back_to_raw_return() -> None:
    df = _mk_df(opens=[100.0, 100.0, 103.0])
    y_raw = build_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-01",
        entry_delay_days=1,
        horizon_days=1,
        commission=0.0,
        slippage=0.0,
    )
    y = build_risk_adjusted_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-01",
        entry_delay_days=1,
        horizon_days=1,
        commission=0.0,
        slippage=0.0,
        epsilon=0.005,
    )
    assert y_raw is not None
    assert y is not None
    assert abs(float(y) - float(y_raw)) < 1e-9


def test_horizon_20_uses_correct_window() -> None:
    opens = [100.0] + [100.0] * 20 + [110.0]  # pos_entry=1, pos_exit=21
    highs = [110.0] * len(opens)
    lows = [110.0] * len(opens)  # dd=0
    df = _mk_df(opens=opens, highs=highs, lows=lows)
    y = build_risk_adjusted_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-01",
        entry_delay_days=1,
        horizon_days=20,  # pos_entry=1, pos_exit=21 => open_exit=110
        commission=0.0,
        slippage=0.0,
        epsilon=0.005,
    )
    assert y is not None
    # return = 10% => 0.1 / 0.005 = 20
    assert abs(float(y) - 20.0) < 1e-6


def test_open_to_open_label_non_trade_day_uses_last_available_trade_day() -> None:
    df = _mk_business_day_df(opens=[100.0, 101.0, 102.0, 103.0, 104.0, 110.0, 111.0, 112.0, 113.0])

    friday = build_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-10",
        entry_delay_days=1,
        horizon_days=2,
        commission=0.0,
        slippage=0.0,
    )
    weekend = build_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-11",
        entry_delay_days=1,
        horizon_days=2,
        commission=0.0,
        slippage=0.0,
    )
    monday = build_open_to_open_return_label(
        ohlcv_df=df,
        as_of_date="2025-01-13",
        entry_delay_days=1,
        horizon_days=2,
        commission=0.0,
        slippage=0.0,
    )

    assert friday is not None
    assert weekend is not None
    assert monday is not None
    assert weekend == friday
    assert weekend != monday
