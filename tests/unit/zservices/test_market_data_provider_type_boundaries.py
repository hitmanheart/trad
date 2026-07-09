"""
文件路径：tests/unit/zservices/test_market_data_provider_type_boundaries.py
文件名：test_market_data_provider_type_boundaries.py
文件职责：验证 MarketDataProviderImpl 的 symbol/readiness readout 类型边界。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import cast, get_type_hints

import pandas as pd

from zinfra.persistence.market_data_provider import MarketDataProvider
from zservices.adapters.market_data_provider_impl import (
    JsonNestedDict,
    MarketDataProviderImpl,
    MarketDataRequest,
    MarketDataResponse,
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


def test_market_data_request_response_metadata_accepts_readonly_mapping() -> None:
    class _Provider:
        def get_all_data(self, symbols: list[str], start_date: str, end_date: str) -> pd.DataFrame:
            _ = symbols, start_date, end_date
            return pd.DataFrame({"close": [1.0]})

    request_hints = get_type_hints(MarketDataRequest)
    response_hints = get_type_hints(MarketDataResponse)
    provider = MarketDataProviderImpl(market_data_provider=cast(MarketDataProvider, _Provider()))
    metadata = MappingProxyType({"trace_id": "unit-trace"})
    request = MarketDataRequest(
        symbols=["000001.SZ"],
        start_date="2026-01-01",
        end_date="2026-01-02",
        metadata=metadata,
    )

    response = provider.get_data(request)

    assert request_hints["metadata"] == Mapping[str, object]
    assert response_hints["metadata"] == Mapping[str, object]
    assert response.metadata == metadata
    assert response.total_records == 1
