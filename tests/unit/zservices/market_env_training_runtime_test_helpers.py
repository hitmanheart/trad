"""
文件路径：tests/unit/zservices/market_env_training_runtime_test_helpers.py
文件名：market_env_training_runtime_test_helpers.py
文件职责：提供 MarketEnv 测试共用的概率、指数行情和交易日历样本。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_MARKET_ENV_PROBABILITY_JSON = (
    '{"high_volatility":0.05,"low_volatility":0.15,'
    '"trend_up":0.65,"trend_down":0.05,"neutral":0.10}'
)


def market_env_probability_json() -> str:
    return _MARKET_ENV_PROBABILITY_JSON


def install_market_env_test_calendar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: str, end: str, *,
    closed_days: tuple[str, ...] = (),
) -> pd.DatetimeIndex:
    """Supply one isolated calendar to the facts fixture and real validator."""
    from zservices.market_env import daily_facts_runtime as facts

    dates = pd.date_range(start, end, name="trade_date")
    open_mask = (dates.dayofweek < 5) & ~dates.isin(pd.to_datetime(list(closed_days)))
    path = tmp_path / "market_env_test_calendar.csv"
    pd.DataFrame({"cal_date": dates.strftime("%Y%m%d"), "is_open": open_mask.astype(int)}).to_csv(
        path, index=False,
    )
    monkeypatch.setattr(facts, "TRADING_CALENDAR_PATH", path)
    return dates[open_mask]


def write_market_env_index_daily_sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write deterministic OHLCV with rising, falling and varying volatility periods."""
    dates = install_market_env_test_calendar(tmp_path, monkeypatch, "2025-01-01", "2026-07-31")
    rng = np.random.default_rng(20261119)
    phase = np.arange(len(dates)) / 18.0
    returns = 0.006 * np.sin(phase) + rng.normal(size=len(dates)) * (0.007 + 0.005 * np.cos(phase))
    close = 3000.0 * np.exp(np.cumsum(returns))
    open_price = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.002, size=len(dates)))
    path = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "open": open_price,
            "high": np.maximum(open_price, close) * 1.005,
            "low": np.minimum(open_price, close) * 0.995,
            "close": close,
            "volume": rng.integers(10_000_000, 80_000_000, size=len(dates)),
        }
    ).to_csv(path, index=False)
    return path
