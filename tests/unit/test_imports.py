"""测试导入功能的pytest测试"""

import pytest

#!/usr/bin/env python3
"""测试导入问题的脚本"""


def test_core_exceptions_import():
    """测试core.exceptions导入"""
    from core.exceptions import ServiceRegistrationError

    assert ServiceRegistrationError is not None


def test_stock_basic_info_service_import():
    """测试StockBasicInfoService导入"""
    from core.services.stock_basic_info_service import StockBasicInfoService

    assert StockBasicInfoService is not None


def test_unified_mapper_import():
    """测试UnifiedMapper导入"""
    from core.mapping.unified_mapper import UnifiedMapper

    assert UnifiedMapper is not None


def test_base_data_loader_import():
    """测试BaseDataLoader导入"""
    from core.base.base_data_loader import BaseDataLoader

    assert BaseDataLoader is not None


def test_audit_import():
    """测试audit模块导入"""
    from core.audit import audit_logger, generate_trace_id

    assert audit_logger is not None
    assert generate_trace_id is not None


def test_catalog_refresh_service_import():
    """测试目录刷新服务导入 - 已迁移至infra.persistence"""
    try:
        from infra.persistence.catalog_refresh_service import RefreshCycleType

        assert RefreshCycleType is not None
    except ImportError as e:
        pytest.fail(f"无法导入 RefreshCycleType: {e}")


def test_catalog_service_import():
    """测试CatalogService导入"""
    from infra.persistence.catalog_service import CatalogService

    assert CatalogService is not None


def test_background_service_manager_import():
    """测试BackgroundServiceManager导入"""
    from core.services.background_service_manager import BackgroundServiceManager

    assert BackgroundServiceManager is not None


def test_data_service_coordinator_import():
    """测试数据服务协调器导入 - 已迁移至infra.persistence"""
    try:
        # 数据服务协调器已迁移，使用新的统一数据管理器
        from core.unified_data_manager import UnifiedDataManager

        assert UnifiedDataManager is not None
    except ImportError as e:
        pytest.fail(f"无法导入 UnifiedDataManager: {e}")


def test_signal_converter_import():
    """测试SignalConverter导入"""
    from core.signal_to_order import SignalConverter

    assert SignalConverter is not None
