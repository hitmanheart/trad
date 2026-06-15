"""
文件路径：tests/unit/zinfra/persistence/test_enhanced_data_manager_impl_object_contract.py
文件名：test_enhanced_data_manager_impl_object_contract.py
文件职责：验证 EnhancedDataManagerImpl 对齐 IDataManager 的开放 object 契约。
"""

from __future__ import annotations

import inspect
from datetime import datetime
from typing import get_type_hints

from zinfra.persistence.enhanced_data_manager_impl import EnhancedDataManagerImpl


class _EnhancedManagerStub:
    """EnhancedDataManagerImpl 测试用最小底层管理器。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def load_stock_data(
        self,
        *,
        symbol: str,
        start_date: str,
        end_date: str,
        with_indicators: bool = False,
    ) -> dict[str, object]:
        call = {
            "symbol": symbol,
            "start_date": start_date,
            "end_date": end_date,
            "with_indicators": with_indicators,
        }
        self.calls.append(call)
        return call


def test_enhanced_data_manager_open_methods_follow_object_contract() -> None:
    init_hints = get_type_hints(EnhancedDataManagerImpl.__init__)
    stock_hints = get_type_hints(EnhancedDataManagerImpl.get_stock_data)
    validation_hints = get_type_hints(EnhancedDataManagerImpl.get_validation_service)
    store_hints = get_type_hints(EnhancedDataManagerImpl.store_data)
    store_backend_hints = get_type_hints(EnhancedDataManagerImpl._store_to_backend)

    assert init_hints["validation_provider"] == object | None
    assert init_hints["config_manager"] == object | None
    assert init_hints["kwargs"] is object
    assert stock_hints["kwargs"] is object
    assert stock_hints["return"] == object | None
    assert validation_hints["return"] == object | None
    assert store_hints["kwargs"] is object
    assert store_backend_hints["kwargs"] is object


def test_enhanced_data_manager_get_stock_data_keeps_forwarding_behavior() -> None:
    enhanced_manager = _EnhancedManagerStub()
    manager = EnhancedDataManagerImpl(enhanced_manager=enhanced_manager)  # type: ignore[arg-type]

    out = manager.get_stock_data(
        symbol="000001.SZ",
        start_date=datetime(2026, 1, 1),
        end_date=datetime(2026, 1, 2),
        with_indicators=True,
    )

    assert out == {
        "symbol": "000001.SZ",
        "start_date": "2026-01-01",
        "end_date": "2026-01-02",
        "with_indicators": True,
    }
    assert enhanced_manager.calls == [out]
