"""
Path: tests/zservices/training/rl_training_runtime_env_test_helpers.py
File: rl_training_runtime_env_test_helpers.py
Role: shared market-frame and SeatPortfolioEnv builders for RL runtime env tests
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from zservices.training.rl_training_runtime import _SeatPortfolioEnv


def build_env_market_frame(
    *,
    close: Sequence[float] | np.ndarray,
    open_: Sequence[float] | np.ndarray | None = None,
    symbol: str = "000001.SZ",
    start: str = "2025-01-01",
    high_offset: float = 0.0,
    low_offset: float = 0.0,
    macd: Sequence[float] | np.ndarray | None = None,
) -> pd.DataFrame:
    close_array = np.asarray(close, dtype=float)
    open_array = np.asarray(open_, dtype=float) if open_ is not None else close_array
    if len(open_array) != len(close_array):
        raise ValueError("open_close_length_mismatch")
    dates = pd.date_range(start, periods=len(close_array), freq="D")
    zeros = np.zeros(len(close_array), dtype=float)
    return pd.DataFrame(
        {
            "symbol": [symbol] * len(dates),
            "date": dates,
            "open": open_array,
            "high": close_array + float(high_offset),
            "low": close_array - float(low_offset),
            "close": close_array,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close_array,
            "ma10": close_array,
            "ma20": close_array,
            "ma60": close_array,
            "macd": np.asarray(macd, dtype=float) if macd is not None else zeros,
            "macdsignal": zeros,
            "macdhist": zeros,
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close_array + float(high_offset),
            "middleband": close_array,
            "lowerband": close_array - float(low_offset),
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )


def build_single_symbol_env(
    df: pd.DataFrame,
    *,
    symbol: str = "000001.SZ",
    trader_id: str = "stable_rl_trainer",
    seed: int = 42,
    seat_symbol_count: int = 1,
    **kwargs: Any,
) -> _SeatPortfolioEnv:
    base_kwargs: dict[str, Any] = {
        "symbol_to_df": {symbol: df},
        "window_size": 20,
        "initial_balance": 10_000.0,
        "trader_id": trader_id,
        "seed": seed,
        "seat_symbol_count": seat_symbol_count,
        "disable_dynamic_risk_scaling": True,
        "enable_fundamental": False,
        "enable_sector_features": False,
        "enable_cyq_features": False,
    }
    base_kwargs.update(kwargs)
    return _SeatPortfolioEnv(**base_kwargs)
