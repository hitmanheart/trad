"""
文件路径：tests/unit/zinfra/persistence/test_structures_market_value_contract.py
文件名：test_structures_market_value_contract.py
文件职责：覆盖 legacy Portfolio.update_market_value 的 Mapping/object 价格边界，防止回退到开放类型。
"""

from __future__ import annotations

from collections.abc import Mapping
from queue import Queue
from typing import get_type_hints

import pandas as pd

from zinfra.persistence.structures import MarketData, Portfolio


def _portfolio() -> Portfolio:
    market_data = MarketData(pd.DataFrame({"000001.SZ": [1.0]}, index=pd.to_datetime(["2026-01-01"])))
    portfolio = Portfolio(
        market_data=market_data,
        event_queue=Queue(),
        initial_capital=1000.0,
        commission=0.0,
        slippage=0.0,
        strategy_tag="unit",
    )
    portfolio.positions = {"000001.SZ": 2.0}
    return portfolio


def test_update_market_value_annotation_does_not_regress() -> None:
    hints = get_type_hints(Portfolio.update_market_value)
    assert hints["market_data"] == Mapping[str, object]


def test_update_market_value_accepts_snapshot_mapping() -> None:
    portfolio = _portfolio()

    portfolio.update_market_value({"000001.SZ": {"close": 3.0}})

    assert portfolio.holdings_value == 6.0


def test_update_market_value_skips_non_numeric_prices() -> None:
    portfolio = _portfolio()

    portfolio.update_market_value({"000001.SZ": {"close": "bad"}})
    assert portfolio.holdings_value == 0.0

    portfolio.update_market_value({"000001.SZ": 4.0}, from_snapshot=False)
    assert portfolio.holdings_value == 8.0
