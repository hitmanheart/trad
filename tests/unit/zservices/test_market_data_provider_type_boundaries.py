"""
文件路径：tests/unit/zservices/test_market_data_provider_type_boundaries.py
文件名：test_market_data_provider_type_boundaries.py
文件职责：验证 MarketDataProviderImpl 的 symbol/readiness readout 类型边界。
"""

from __future__ import annotations

from typing import cast

from zinfra.persistence.market_data_provider import MarketDataProvider
from zservices.adapters.market_data_provider_impl import (
    JsonNestedDict,
    MarketDataProviderImpl,
    MarketType,
)


def test_market_data_provider_empty_readouts_are_json_nested_dicts() -> None:
    provider = MarketDataProviderImpl(market_data_provider=cast(MarketDataProvider, object()))

    symbol_info: JsonNestedDict = provider.get_symbol_info(["000001.SZ"])
    availability: JsonNestedDict = provider.check_data_availability(
        ["000001.SZ"],
        "2026-01-01",
        "2026-01-31",
        MarketType.STOCK,
    )

    assert symbol_info == {}
    assert availability == {}
