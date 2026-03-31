"""路径：tests/unit/strategies/test_legacy_rl_fundamental_defaults.py
文件：test_legacy_rl_fundamental_defaults.py
职责：保护 `StableTrader` 历史自训练路径默认不再误导为正式 RL 主链基本面默认开启。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.ai_traders.trader_stable import StableTrader


def _build_ohlcv(rows: int = 80) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=rows, freq="D")
    base = np.linspace(10.0, 20.0, rows)
    return pd.DataFrame(
        {
            "open": base,
            "high": base + 0.3,
            "low": base - 0.3,
            "close": base + 0.1,
            "volume": np.linspace(1000.0, 2000.0, rows),
        },
        index=idx,
    )


def test_stable_trader_legacy_create_environment_default_disable_fundamental() -> None:
    trader = StableTrader(config={})
    env = trader.create_environment(_build_ohlcv())

    assert bool(env.enable_fundamental) is False
