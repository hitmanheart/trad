"""Regression: StableTrader must not fabricate OHLCV via random/mock paths.

Guarantee:
- `prepare_data()` requires an injected loader; it must not generate random data.
"""

from __future__ import annotations

import pytest


def test_stable_trader_prepare_data_requires_loader() -> None:
    from strategies.ai_traders.trader_stable import StableTrader

    trader = StableTrader({"enable_news_policy_features": False})
    with pytest.raises(ValueError):
        trader.prepare_data(
            stock_code="000001.SZ",
            start_date="2020-01-01",
            end_date="2020-06-30",
        )
