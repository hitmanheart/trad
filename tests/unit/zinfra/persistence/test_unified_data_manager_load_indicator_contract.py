"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_load_indicator_contract.py
文件名：test_unified_data_manager_load_indicator_contract.py
文件职责：验证 UnifiedDataManager 加载与指标 mixin 的 object 契约收窄不改变公开辅助入口。
"""

from __future__ import annotations

import inspect
from unittest.mock import Mock

import pandas as pd

from zinfra.persistence.unified_data_manager_indicators_mixin import (
    UnifiedDataManagerIndicatorsMixin,
)
from zinfra.persistence.unified_data_manager_load_stock_mixin import (
    UnifiedDataManagerLoadStockMixin,
)


class _LoadHarness(UnifiedDataManagerLoadStockMixin):
    """股票加载 mixin 测试桩。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> pd.DataFrame | None:
        self.calls.append(
            {
                "symbol": symbol,
                "start_date": start_date,
                "end_date": end_date,
                "kwargs": kwargs,
            }
        )
        return pd.DataFrame({"close": [1.0]})


class _IndicatorHarness(UnifiedDataManagerIndicatorsMixin):
    """指标 mixin 测试桩。"""

    def __init__(self) -> None:
        self.logger = Mock()


def test_load_and_indicator_methods_expose_object_kwargs_contract() -> None:
    assert inspect.signature(
        UnifiedDataManagerLoadStockMixin.load_equity_market_data
    ).parameters["kwargs"].annotation is object
    assert inspect.signature(
        UnifiedDataManagerIndicatorsMixin.add_technical_indicators
    ).parameters["kwargs"].annotation is object


def test_load_equity_market_data_keeps_snapshot_delegation() -> None:
    harness = _LoadHarness()

    out = harness.load_equity_market_data(
        as_of_date="2026-06-15",
        universe=["AAA", "BBB"],
        source={"kind": "object-payload"},
    )

    assert set(out) == {"AAA", "BBB"}
    assert [call["symbol"] for call in harness.calls] == ["AAA", "BBB"]
    assert all(call["start_date"] == "2026-06-15" for call in harness.calls)
    assert all(call["end_date"] == "2026-06-15" for call in harness.calls)
    assert harness.calls[0]["kwargs"] == {"source": {"kind": "object-payload"}}


def test_add_technical_indicators_keeps_empty_data_fast_path() -> None:
    harness = _IndicatorHarness()
    data = pd.DataFrame()

    out = harness.add_technical_indicators(data, marker={"open": True})

    assert out is data
