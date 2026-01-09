from __future__ import annotations

import pandas as pd


def _make_ohlcv(*, days: int = 80) -> pd.DataFrame:
    idx = pd.date_range(start="2025-01-01", periods=int(days), freq="D")
    # Deterministic uptrend with mild volume expansion.
    close = pd.Series(range(1, len(idx) + 1), index=idx, dtype="float64")
    df = pd.DataFrame(
        {
            "open": close,
            "high": close + 0.1,
            "low": close - 0.1,
            "close": close,
            "volume": 1_000_000.0,
        }
    )
    return df


def test_explorer_trader_can_instantiate_and_is_deterministic() -> None:
    from strategies.ai_traders.trader_explorer import ExplorerTrader

    trader = ExplorerTrader({"position_size": 0.12})
    df = _make_ohlcv(days=100)

    a = trader.generate_signals(df)
    b = trader.generate_signals(df)

    assert a == b
    assert a.get("action") in {"buy", "hold"}
    assert float(a.get("position") or 0.0) >= 0.0
    assert 0.0 <= float(a.get("confidence") or 0.0) <= 1.0
