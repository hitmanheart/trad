"""测试导入功能的pytest测试"""

import pytest

#!/usr/bin/env python3
"""测试导入问题的脚�?""


def test_core_exceptions_import():
    """测试core.exceptions导入"""
    from zinfra.di.exceptions import DependencyResolutionError

    assert DependencyResolutionError is not None


def test_stock_basic_info_service_import():
    """测试StockBasicInfoService导入"""
    from zservices.services.stock_basic_info_service import StockBasicInfoService

    assert StockBasicInfoService is not None


def test_unified_mapper_import():
    """测试UnifiedMapper导入"""
    from zcore.mapping.unified_mapper import UnifiedMapper

    assert UnifiedMapper is not None


def test_zinfra_base_import():
    """测试zinfra.base模块导入"""
    try:
        from zcore.domain.kernel.exceptions import InsufficientPositionError
        from zinfra.base import BaseDataLoader

        assert BaseDataLoader is not None
        assert InsufficientPositionError is not None
    except ImportError as e:
        pytest.fail(f"无法导入zinfra.base模块: {e}")


def test_audit_import():
    """测试audit模块导入"""
    from zinfra.base.audit import audit_logger, generate_trace_id

    assert audit_logger is not None
    assert generate_trace_id is not None


def test_catalog_refresh_service_import():
    """测试目录刷新服务导入 - 已迁移至infra.persistence"""
    try:
        from zinfra.persistence.catalog_refresh_service import RefreshMode

        assert RefreshMode is not None
    except ImportError as e:
        pytest.fail(f"无法导入 RefreshMode: {e}")


def test_catalog_service_import():
    """测试CatalogService导入"""
    from zinfra.persistence.catalog_service import CatalogService

    assert CatalogService is not None


def test_background_service_manager_import():
    """测试BackgroundServiceManager导入"""
    from zservices.services.background_service_manager import BackgroundServiceManager

    assert BackgroundServiceManager is not None


def test_data_service_coordinator_import():
    """测试数据服务协调器导�?- 数据服务协调器已迁移"""
    try:
        from zinfra.persistence.data_loader_impl import DataLoaderImpl
        from zinfra.persistence.enhanced_data_manager_impl import EnhancedDataManagerImpl

        assert DataLoaderImpl is not None
        assert EnhancedDataManagerImpl is not None
    except ImportError as e:
        pytest.fail(f"无法导入数据服务协调�? {e}")


def test_signal_converter_import():
    """测试SignalConverter导入"""
    from zcore.signal_to_order import SignalConverter

    assert SignalConverter is not None
