"""Handler-level UniverseResolver contract tests with deterministic stock data."""

from __future__ import annotations

from unittest.mock import patch

import pandas as pd

from zservices.trading.universe_resolver import AssetInfo, AssetType, UniverseResolver


class _StockPoolManager:
    def __init__(self, frame: pd.DataFrame) -> None:
        self._frame = frame

    def get_all_stocks_full(self) -> pd.DataFrame:
        return self._frame


def _build_resolver(frame: pd.DataFrame) -> UniverseResolver:
    with patch.object(UniverseResolver, "_init_stock_pool_manager", lambda self: None):
        resolver = UniverseResolver()
    resolver.stock_pool_manager = _StockPoolManager(frame)
    return resolver


def _stock_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "code": ["000001.SZ", "600000.SH"],
            "name": ["Ping An Bank", "Shanghai Pudong Development Bank"],
            "list_date": ["19910403", "19991110"],
            "delist_date": ["", ""],
            "board": ["Main Board", "Main Board"],
            "industry": ["Banking", "Banking"],
        }
    )


def test_universe_resolver_returns_stock_assets_from_stock_pool() -> None:
    resolver = _build_resolver(_stock_frame())

    stocks = resolver.get_all_stocks()

    assert [stock.symbol for stock in stocks] == ["000001.SZ", "600000.SH"]
    assert all(stock.asset_type is AssetType.STOCK for stock in stocks)
    assert [stock.exchange for stock in stocks] == ["SZSE", "SSE"]
    assert stocks[0].list_date == "1991-04-03"
    assert stocks[0].metadata == {"board": "Main Board", "industry": "Banking"}


def test_universe_resolver_lookup_and_exchange_aliases_are_stable() -> None:
    resolver = _build_resolver(_stock_frame())

    stock = resolver.get_stock_by_symbol("000001.SZ")
    sz_stocks = resolver.get_stocks_by_exchange("SZ")
    sh_stocks = resolver.get_stocks_by_exchange("SH")

    assert isinstance(stock, AssetInfo)
    assert stock.symbol == "000001.SZ"
    assert [item.symbol for item in sz_stocks] == ["000001.SZ"]
    assert [item.symbol for item in sh_stocks] == ["600000.SH"]
    assert resolver.get_stock_by_symbol("INVALID_SYMBOL") is None
    assert resolver.get_stocks_by_exchange("NONEXISTENT") == []


def test_universe_resolver_empty_exchange_keeps_all_stocks_contract() -> None:
    resolver = _build_resolver(_stock_frame())

    assert [stock.symbol for stock in resolver.get_stocks_by_exchange("")] == [
        "000001.SZ",
        "600000.SH",
    ]
