"""
文件路径：tests/unit/zservices/data/test_market_data_loader_type_boundaries.py
文件名：test_market_data_loader_type_boundaries.py
主要功能/职责：验证 scheduler market snapshot helper 的 typed data manager 边界。
"""

from __future__ import annotations

import pandas as pd
import pytest

from zservices.data.market_data_loader import load_equity_market_snapshot


class _FakeDataManager:
    def get_stock_data(
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
        with_indicators: bool,
    ) -> pd.DataFrame:
        assert start_date == end_date == "2026-07-07"
        assert with_indicators is False
        return pd.DataFrame([{"close": 10.0, "volume": 100, "source_symbol": symbol}])


def test_load_equity_market_snapshot_returns_symbol_rows() -> None:
    out = load_equity_market_snapshot(
        as_of_date="2026-07-07",
        universe=["000001.SZ", "600000.SH"],
        data_manager=_FakeDataManager(),
    )

    assert list(out["symbol"]) == ["000001.SZ", "600000.SH"]
    assert list(out["close"]) == [10.0, 10.0]


def test_load_equity_market_snapshot_requires_universe() -> None:
    with pytest.raises(ValueError, match="universe is required"):
        load_equity_market_snapshot(
            as_of_date="2026-07-07",
            universe=[],
            data_manager=_FakeDataManager(),
        )
