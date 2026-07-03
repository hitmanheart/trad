"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_loader_contract.py
文件名：test_unified_data_manager_loader_contract.py
文件职责：验证 UnifiedDataManager 兼容 loader 的返回契约和委托行为。
"""

from __future__ import annotations

import inspect
from typing import Protocol, cast

import pandas as pd

from zinfra.persistence.unified_data_manager import (
    FundDataLoader,
    IndexDataLoader,
    StockDataLoader,
    UnifiedDataManager,
    get_unified_data_manager,
)


class _DataLoaderStub:
    """股票/指数兼容 loader 测试用底层加载器。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object | None]]] = []

    def load_stock_data(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, object | None]:
        payload: dict[str, object | None] = {
            "symbol": symbol,
            "start_date": start_date,
            "end_date": end_date,
        }
        self.calls.append(("stock", payload))
        return payload

    def load_index_data(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, object | None]:
        payload: dict[str, object | None] = {
            "symbol": symbol,
            "start_date": start_date,
            "end_date": end_date,
        }
        self.calls.append(("index", payload))
        return payload


class _FundManagerStub:
    """资金兼容 loader 测试用底层管理器。"""

    def get_fund_data(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, pd.DataFrame]:
        _ = symbol
        _ = start_date
        _ = end_date
        return {
            "empty": pd.DataFrame(),
            "active": pd.DataFrame({"value": [1.0]}),
        }


class _FundDataManagerSurface(Protocol):
    def get_fund_data(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, pd.DataFrame]: ...


def test_compat_loaders_expose_explicit_return_contract() -> None:
    assert inspect.signature(StockDataLoader).parameters["data_loader"].annotation is object
    assert inspect.signature(IndexDataLoader).parameters["data_loader"].annotation is object
    assert inspect.signature(get_unified_data_manager).parameters["data_loader"].annotation == (
        object | None
    )
    assert inspect.signature(StockDataLoader.load_data).return_annotation is object
    assert inspect.signature(IndexDataLoader.load_data).return_annotation is object
    assert inspect.signature(FundDataLoader.load_data).return_annotation is pd.DataFrame


def test_stock_and_index_loaders_keep_delegating_arguments() -> None:
    data_loader = _DataLoaderStub()

    stock = StockDataLoader(data_loader).load_data("000001.SZ", "2026-01-01", "2026-01-02")
    index = IndexDataLoader(data_loader).load_data("000300.SH", "2026-01-03", "2026-01-04")

    assert stock == {"symbol": "000001.SZ", "start_date": "2026-01-01", "end_date": "2026-01-02"}
    assert index == {"symbol": "000300.SH", "start_date": "2026-01-03", "end_date": "2026-01-04"}
    assert data_loader.calls == [("stock", stock), ("index", index)]


def test_fund_loader_returns_first_non_empty_dataframe() -> None:
    manager = cast(UnifiedDataManager, cast(_FundDataManagerSurface, _FundManagerStub()))
    out = FundDataLoader(manager).load_data("000001.SZ")

    assert isinstance(out, pd.DataFrame)
    assert out["value"].tolist() == [1.0]
