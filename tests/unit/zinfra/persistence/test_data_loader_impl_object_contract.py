"""
文件路径：tests/unit/zinfra/persistence/test_data_loader_impl_object_contract.py
文件名：test_data_loader_impl_object_contract.py
文件职责：验证 DataLoaderImpl 对齐 IDataManager 的开放 object 数据契约与缓存运行时协议。
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from datetime import datetime
from typing import Protocol, cast, get_type_hints

import pandas as pd

from zinfra.persistence import data_loader_impl
from zinfra.persistence.data_loader_impl import DataLoaderImpl, JsonDict


class _MarketDataSource:
    """DataLoaderImpl 测试用最小市场数据源。"""

    def get_market_data(
        self,
        symbol: str,
        *,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> list[dict[str, object]]:
        return [
            {
                "symbol": symbol,
                "start": start_date,
                "end": end_date,
                "close": 1.0,
            },
        ]


class _DataLoaderWithMarketDataSource(Protocol):
    _data_source: _MarketDataSource


class _CacheManager:
    def clear(self, pattern: str | None = None) -> int:
        _ = pattern
        return 1

    def get_stats(self) -> Mapping[str, object]:
        return {"hits": 2}


def test_data_loader_impl_open_data_methods_follow_object_contract() -> None:
    init_sig = inspect.signature(DataLoaderImpl)
    assert init_sig.parameters["cache_manager"].annotation == data_loader_impl._CacheManagerRuntime | None
    assert init_sig.parameters["validation_provider"].annotation == object | None
    assert init_sig.parameters["config_manager"].annotation == object | None

    for method_name in ("get_stock_data", "get_index_data", "get_financial_data"):
        sig = inspect.signature(getattr(DataLoaderImpl, method_name))
        assert sig.parameters["kwargs"].annotation is object
        assert sig.return_annotation == object | None

    assert inspect.signature(DataLoaderImpl.validate_data).parameters["data"].annotation is object
    assert inspect.signature(DataLoaderImpl.get_validation_service).return_annotation == object | None
    assert inspect.signature(DataLoaderImpl.load_stock_data).return_annotation == object | None


def test_data_loader_impl_readout_annotations_do_not_regress() -> None:
    cache_runtime_hints = get_type_hints(data_loader_impl._CacheManagerRuntime.get_stats)
    assert cache_runtime_hints["return"] == Mapping[str, object]
    assert get_type_hints(DataLoaderImpl.get_cache_stats)["return"] == JsonDict
    assert get_type_hints(DataLoaderImpl.get_multiple_stocks_data)["return"] == JsonDict
    assert get_type_hints(DataLoaderImpl.health_check)["return"] == JsonDict

    loader = DataLoaderImpl(cache_manager=_CacheManager())
    assert loader.get_cache_stats() == {"hits": 2}
    assert loader.health_check()["has_cache_manager"] is True


def test_data_loader_impl_validation_service_returns_injected_provider() -> None:
    validation_provider = object()
    loader = DataLoaderImpl(validation_provider=validation_provider)

    assert loader.get_validation_service() is validation_provider


def test_data_loader_impl_load_stock_data_keeps_dataframe_wrapper_behavior() -> None:
    loader = DataLoaderImpl()
    cast(_DataLoaderWithMarketDataSource, loader)._data_source = _MarketDataSource()

    out = loader.load_stock_data(
        "000001.SZ",
        datetime(2026, 1, 1),
        datetime(2026, 1, 2),
    )

    assert isinstance(out, pd.DataFrame)
    assert out.loc[0, "symbol"] == "000001.SZ"
