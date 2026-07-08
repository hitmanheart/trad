"""
文件路径：tests/unit/zservices/data/test_unified_symbol_service_type_boundaries.py
文件名：test_unified_symbol_service_type_boundaries.py
文件职责：验证 UnifiedSymbolService 状态/健康返回与 ST 过滤类型边界。
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pandas as pd

from zservices.data.unified_symbol_service import UnifiedSymbolService


def test_name_compat_entry_and_status_payload_shape() -> None:
    service = UnifiedSymbolService(name="symbol-service-test")

    with (
        patch.object(service, "get_stock_symbols") as mock_stock,
        patch.object(service, "get_index_symbols") as mock_index,
    ):
        mock_stock.return_value = Mock(total_count=2, source="stock-source")
        mock_index.return_value = Mock(total_count=1, source="index-source")
        status = service.get_service_status()

    assert service.name == "symbol-service-test"
    assert status["service_name"] == "UnifiedSymbolService"
    assert status["initialized"] is True
    assert status["stock_count"] == 2
    assert status["index_count"] == 1


def test_health_check_payload_shape_for_healthy_and_unhealthy_paths() -> None:
    service = UnifiedSymbolService(auto_initialize=False)

    with patch("zservices.data.unified_symbol_service.get_stock_pool_manager_factory") as mock_factory:
        mock_factory.return_value.get_stock_pool_manager.return_value = object()
        healthy = service.health_check()

    with patch("zservices.data.unified_symbol_service.get_stock_pool_manager_factory") as mock_factory:
        mock_factory.side_effect = RuntimeError("factory down")
        unhealthy = service.health_check()

    assert healthy == {"status": "healthy", "service_name": "UnifiedSymbolService"}
    assert unhealthy["status"] == "unhealthy"
    assert unhealthy["service_name"] == "UnifiedSymbolService"
    assert unhealthy["error"] == "factory down"


def test_injected_stock_pool_factory_avoids_global_factory_lookup() -> None:
    stock_pool = pd.DataFrame({"ts_code": ["000001.SZ"], "name": ["平安银行"]})
    stock_pool_manager = Mock()
    stock_pool_manager.get_stock_pool.return_value = stock_pool
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager

    service = UnifiedSymbolService(stock_pool_factory=stock_pool_factory)

    with patch("zservices.data.unified_symbol_service.get_stock_pool_manager_factory") as global_getter:
        result = service.get_stock_symbols()

    assert result.symbols == ["000001.SZ"]
    stock_pool_factory.get_stock_pool_manager.assert_called_once_with(None)
    global_getter.assert_not_called()


def test_st_filter_uses_dataframe_contract() -> None:
    service = UnifiedSymbolService(auto_initialize=False)
    stock_pool = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "name": ["平安银行", "*ST示例", "ST示例"],
        }
    )

    filtered = service._filter_st_stocks(["000001.SZ", "000002.SZ", "000003.SZ"], stock_pool)

    assert filtered == ["000001.SZ"]
