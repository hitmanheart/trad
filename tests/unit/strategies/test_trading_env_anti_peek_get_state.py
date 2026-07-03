from __future__ import annotations

import numpy as np
import pandas as pd

from share.contracts.market_env_contracts import D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
from strategies.ai_traders.trader_stable_observation import (
    D1_CYQ_FEATURE_NAMES,
    D1_MARKET_ENV_PROBE_FEATURE_NAMES,
    TECHNICAL_FEATURE_NAMES,
    build_symbol_market_observation_view,
    resolve_d1_sector_feature_names,
)


def _make_ohlcv_df(n: int = 240) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=int(n), freq="D")
    base = np.linspace(100.0, 120.0, int(n), dtype=float)
    df = pd.DataFrame(
        {
            "open": base,
            "high": base * 1.01,
            "low": base * 0.99,
            "close": base * 1.001,
            "volume": np.full(int(n), 1_000_000.0, dtype=float),
        },
        index=idx,
    )
    df.index.name = "date"
    return df


def _with_technical_extension_features(data: pd.DataFrame) -> pd.DataFrame:
    frame = data.copy()
    volume = pd.to_numeric(frame["volume"], errors="coerce")
    volume_ma10 = volume.rolling(window=10, min_periods=2).mean()
    frame["volume_ratio_10d"] = (volume / volume_ma10.replace(0.0, np.nan)).astype(float)
    close = pd.to_numeric(frame["close"], errors="coerce")
    market_ret_20d = pd.to_numeric(
        frame.get("market_index_ret_20d", pd.Series(0.0, index=frame.index)),
        errors="coerce",
    )
    frame["relative_strength_20d"] = (close.pct_change(20) - market_ret_20d).astype(float)
    return frame


def _coerce_numeric_feature_frame(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
) -> pd.DataFrame:
    frame = data.copy()
    for col in cols:
        if col not in frame.columns:
            frame[col] = float("nan")
    return frame[list(cols)].replace([np.inf, -np.inf], np.nan).astype(float)


def _manual_window_state(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
    *,
    current_step: int,
    window_size: int,
) -> np.ndarray:
    row_idx = int(current_step) + int(window_size) - 1
    frame = _coerce_numeric_feature_frame(data, cols)
    rolling_mean = frame.rolling(window=int(window_size), min_periods=1).mean()
    rolling_std = frame.rolling(window=int(window_size), min_periods=1).std(ddof=0)
    normalized = (frame - rolling_mean) / (rolling_std + 1e-6)
    idx = max(0, min(int(row_idx), int(len(normalized.index)) - 1))
    row = np.asarray(normalized.iloc[idx], dtype=float)
    return np.nan_to_num(row, nan=0.0, posinf=0.0, neginf=0.0)


def _manual_raw_state(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
    *,
    current_step: int,
    window_size: int,
) -> np.ndarray:
    row_idx = int(current_step) + int(window_size) - 1
    frame = _coerce_numeric_feature_frame(data, cols).fillna(0.0)
    idx = max(0, min(int(row_idx), int(len(frame.index)) - 1))
    row = np.asarray(frame.iloc[idx], dtype=float)
    return np.nan_to_num(row, nan=0.0, posinf=0.0, neginf=0.0)


def _column_pos(data: pd.DataFrame, column: str) -> int:
    pos = data.columns.get_loc(column)
    if not isinstance(pos, int):
        raise AssertionError(f"Expected single column position for {column}")
    return pos


def test_symbol_market_observation_view_is_not_affected_by_future_data_window_mode() -> None:
    """Anti-peek（防偷窥，人话：不能偷看未来数据作弊）。"""

    df1 = _make_ohlcv_df(n=260)
    df2 = df1.copy(deep=True)

    window_size = 30
    current_step = 60
    future_start = int(current_step + window_size + 5)

    # Drastically change only the future tail outside the active observation window.
    df2.iloc[future_start:, _column_pos(df2, "close")] = df2["close"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, _column_pos(df2, "open")] = df2["open"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, _column_pos(df2, "high")] = df2["high"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, _column_pos(df2, "low")] = df2["low"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, _column_pos(df2, "volume")] = df2["volume"].iloc[future_start:] * 0.1

    view1 = build_symbol_market_observation_view(
        data=df1,
        current_step=current_step,
        window_size=window_size,
        state_standardization_mode="window",
    )
    view2 = build_symbol_market_observation_view(
        data=df2,
        current_step=current_step,
        window_size=window_size,
        state_standardization_mode="window",
    )

    s1 = np.asarray(view1["market_state"], dtype=float)
    s2 = np.asarray(view2["market_state"], dtype=float)
    assert view1["feature_names"] == view2["feature_names"]
    assert view1["row_idx"] == view2["row_idx"] == current_step + window_size - 1
    assert s1.shape == s2.shape
    assert np.allclose(s1, s2, atol=1e-10, rtol=0.0)


def test_symbol_market_observation_view_keeps_window_feature_semantics() -> None:
    """窗口特征加速不能改变 observation 语义。"""

    df = _with_technical_extension_features(_make_ohlcv_df(n=260))
    df["sector_pct_change"] = np.linspace(-0.03, 0.05, len(df), dtype=float)
    df["sector_turnover_rate"] = np.linspace(1.0, 3.0, len(df), dtype=float)
    df["sector_count"] = np.full(len(df), 2.0, dtype=float)
    df["industry_net_amount"] = np.linspace(1_000.0, 2_000.0, len(df), dtype=float)
    df["industry_net_amount_rate"] = np.linspace(-0.01, 0.02, len(df), dtype=float)
    df["concept_net_amount"] = np.linspace(500.0, 800.0, len(df), dtype=float)
    df["concept_net_amount_rate"] = np.linspace(-0.02, 0.01, len(df), dtype=float)
    df["cyq_winner_rate"] = np.linspace(0.2, 0.8, len(df), dtype=float)
    df["cyq_cost_50pct"] = np.linspace(95.0, 105.0, len(df), dtype=float)
    df["cyq_cost_band_width"] = np.linspace(3.0, 6.0, len(df), dtype=float)
    df["cyq_price_to_cost50"] = np.linspace(-0.1, 0.1, len(df), dtype=float)
    for idx, col in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES):
        df[col] = np.linspace(0.05 + idx * 0.01, 0.2 + idx * 0.01, len(df), dtype=float)

    current_step = 40
    window_size = 30
    view = build_symbol_market_observation_view(
        data=df,
        current_step=current_step,
        window_size=window_size,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        state_standardization_mode="window",
    )
    expected = np.concatenate(
        [
            _manual_window_state(
                df,
                TECHNICAL_FEATURE_NAMES,
                current_step=current_step,
                window_size=window_size,
            ),
            _manual_window_state(
                df,
                resolve_d1_sector_feature_names(),
                current_step=current_step,
                window_size=window_size,
            ),
            _manual_window_state(
                df,
                D1_CYQ_FEATURE_NAMES,
                current_step=current_step,
                window_size=window_size,
            ),
            _manual_raw_state(
                df,
                D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
                current_step=current_step,
                window_size=window_size,
            ),
        ]
    )
    expected = np.nan_to_num(expected, nan=0.0, posinf=0.0, neginf=0.0)

    actual = np.asarray(view["market_state"], dtype=float)
    assert len(view["feature_names"]) == len(actual)
    assert actual.shape == expected.shape
    assert np.allclose(actual, expected, atol=1e-8, rtol=0.0)


def test_symbol_market_observation_view_keeps_market_env_probe_semantics() -> None:
    """market12 probe 加速不能改 observation 语义。"""

    df = _with_technical_extension_features(_make_ohlcv_df(n=260))
    for idx, col in enumerate(D1_MARKET_ENV_PROBE_FEATURE_NAMES):
        df[col] = np.linspace(-0.2 + idx * 0.1, 0.3 + idx * 0.1, len(df), dtype=float)

    current_step = 35
    window_size = 30
    view = build_symbol_market_observation_view(
        data=df,
        current_step=current_step,
        window_size=window_size,
        enable_market_env_probe_features=True,
        state_standardization_mode="window",
    )

    expected = np.concatenate(
        [
            _manual_window_state(
                df,
                TECHNICAL_FEATURE_NAMES,
                current_step=current_step,
                window_size=window_size,
            ),
            _manual_raw_state(
                df,
                D1_MARKET_ENV_PROBE_FEATURE_NAMES,
                current_step=current_step,
                window_size=window_size,
            ),
        ]
    )
    expected = np.nan_to_num(expected, nan=0.0, posinf=0.0, neginf=0.0)

    actual = np.asarray(view["market_state"], dtype=float)
    assert len(view["feature_names"]) == len(actual)
    assert actual.shape == expected.shape
    assert np.allclose(actual, expected, atol=1e-8, rtol=0.0)
