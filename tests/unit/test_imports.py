#!/usr/bin/env python3
"""Import functionality tests."""

import pytest


def test_core_exceptions_import():
    """Test core.exceptions import."""
    from zinfra.di.exceptions import DependencyResolutionError

    assert DependencyResolutionError is not None


def test_stock_basic_info_service_import():
    """Test StockBasicInfoService import."""
    from zservices.services.stock_basic_info_service import StockBasicInfoService

    assert StockBasicInfoService is not None


def test_unified_mapper_import():
    """Test UnifiedMapper import."""
    from zcore.mapping.unified_mapper import UnifiedMapper

    assert UnifiedMapper is not None


def test_zinfra_base_import():
    """Test zinfra.base module import."""
    try:
        from share.exceptions import InsufficientPositionError
        from zinfra.base import BaseDataLoader

        assert BaseDataLoader is not None
        assert InsufficientPositionError is not None
    except ImportError as e:
        pytest.fail(f"Failed to import zinfra.base module: {e}")


def test_audit_import():
    """Test audit module import."""
    from zinfra.base.audit import audit_logger, generate_trace_id

    assert audit_logger is not None
    assert generate_trace_id is not None


def test_catalog_refresh_service_import():
    """Test catalog refresh service import - migrated to infra.persistence."""
    try:
        from zinfra.persistence.catalog_refresh_service import RefreshMode

        assert RefreshMode is not None
    except ImportError as e:
        pytest.fail(f"Failed to import RefreshMode: {e}")


def test_catalog_service_import():
    """Test CatalogService import."""
    from zinfra.persistence.catalog_service import CatalogService

    assert CatalogService is not None


def test_background_service_manager_import():
    """Test BackgroundServiceManager import."""
    from zservices.services.background_service_manager import BackgroundServiceManager

    assert BackgroundServiceManager is not None


def test_data_service_coordinator_import():
    """Test data service coordinator import - data service coordinator migrated."""
    try:
        from zinfra.persistence.data_loader_impl import DataLoaderImpl
        from zinfra.persistence.enhanced_data_manager_impl import EnhancedDataManagerImpl

        assert DataLoaderImpl is not None
        assert EnhancedDataManagerImpl is not None
    except ImportError as e:
        pytest.fail(f"Failed to import data service coordinator: {e}")


def test_signal_converter_import():
    """Test SignalConverter import."""
    from zcore.signal_to_order import SignalConverter

    assert SignalConverter is not None


def test_moe_expert_models_factory_import() -> None:
    """Guard against `config` import collision (e.g., cv2 injecting config.py)."""
    import strategies.moe.expert_models_factory as _factory  # noqa: F401
