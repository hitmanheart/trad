"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_load_indicator_contract.py
文件名：test_unified_data_manager_load_indicator_contract.py
文件职责：验证 UnifiedDataManager 加载与指标 mixin 的 object 契约收窄不改变公开辅助入口。
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from unittest.mock import Mock

import pandas as pd

from share.interfaces import IIndicatorCalculator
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
        frequency: str = "daily",
        source: str | None = None,
        with_indicators: bool = False,
        indicator_configs: object = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs: object,
    ) -> pd.DataFrame | None:
        self.calls.append(
            {
                "symbol": symbol,
                "start_date": start_date,
                "end_date": end_date,
                "frequency": frequency,
                "source": source,
                "with_indicators": with_indicators,
                "indicator_configs": indicator_configs,
                "use_cache": use_cache,
                "force_refresh": force_refresh,
                "kwargs": kwargs,
            }
        )
        return pd.DataFrame({"close": [1.0]})


class _IndicatorHarness(UnifiedDataManagerIndicatorsMixin):
    """指标 mixin 测试桩。"""

    def __init__(self) -> None:
        self.logger = Mock()

    def _get_indicator_calculator(self) -> IIndicatorCalculator | None:
        return None


class _FakeIndicatorContainer:
    """测试用最小 DI 容器。"""

    def __init__(
        self,
        calculator: object | None = None,
        *,
        type_lookup_error: bool = False,
    ) -> None:
        self.calculator = calculator
        self.type_lookup_error = type_lookup_error
        self.lookups: list[object] = []

    def try_resolve(self, key: object) -> object | None:
        self.lookups.append(key)
        if key is IIndicatorCalculator:
            if self.type_lookup_error:
                raise RuntimeError("type calculator factory failed")
            return self.calculator
        return None


class _FakeIndicatorCalculator:
    def calculate_indicators(self, data: pd.DataFrame, configs: object) -> pd.DataFrame:
        _ = configs
        return data.assign(type_key_indicator=True)


def test_load_and_indicator_methods_expose_object_kwargs_contract() -> None:
    assert inspect.signature(
        UnifiedDataManagerLoadStockMixin.load_equity_market_data
    ).parameters["kwargs"].annotation is object
    assert (
        inspect.signature(UnifiedDataManagerLoadStockMixin.load_stock_data)
        .parameters["indicator_configs"]
        .annotation
        == list[Mapping[str, object]] | None
    )
    assert (
        inspect.signature(UnifiedDataManagerLoadStockMixin.load_stock_pool_data)
        .parameters["indicator_configs"]
        .annotation
        == list[Mapping[str, object]] | None
    )
    assert inspect.signature(
        UnifiedDataManagerIndicatorsMixin.add_technical_indicators
    ).parameters["kwargs"].annotation is object
    assert inspect.signature(
        UnifiedDataManagerIndicatorsMixin.get_data_info
    ).return_annotation == dict[str, object]
    assert (
        inspect.signature(UnifiedDataManagerIndicatorsMixin.add_technical_indicators)
        .parameters["indicator_configs"]
        .annotation
        == dict[str, object] | None
    )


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
    assert harness.calls[0]["with_indicators"] is False
    assert harness.calls[0]["indicator_configs"] is None
    assert harness.calls[0]["source"] == {"kind": "object-payload"}
    assert harness.calls[0]["kwargs"] == {}


def test_add_technical_indicators_keeps_empty_data_fast_path() -> None:
    harness = _IndicatorHarness()
    data = pd.DataFrame()

    out = harness.add_technical_indicators(data, marker={"open": True})

    assert out is data


def test_add_technical_indicators_prefers_type_key(monkeypatch) -> None:
    harness = _IndicatorHarness()
    data = pd.DataFrame({"close": [1.0, 2.0]})
    container = _FakeIndicatorContainer(
        calculator=_FakeIndicatorCalculator(),
    )
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: container)

    out = harness.add_technical_indicators(data)

    assert out["type_key_indicator"].tolist() == [True, True]
    assert "legacy_string_indicator" not in out
    assert container.lookups == [IIndicatorCalculator]


def test_add_technical_indicators_returns_data_without_type_key(monkeypatch) -> None:
    harness = _IndicatorHarness()
    data = pd.DataFrame({"close": [1.0, 2.0]})
    container = _FakeIndicatorContainer()
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: container)

    out = harness.add_technical_indicators(data)

    assert out is data
    assert container.lookups == [IIndicatorCalculator]


def test_add_technical_indicators_returns_data_after_type_error(monkeypatch) -> None:
    harness = _IndicatorHarness()
    data = pd.DataFrame({"close": [1.0, 2.0]})
    container = _FakeIndicatorContainer(
        type_lookup_error=True,
    )
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: container)

    out = harness.add_technical_indicators(data)

    assert out is data
    assert container.lookups == [IIndicatorCalculator]
