#!/usr/bin/env python3
"""Import functionality tests."""

import pytest


def test_core_exceptions_import() -> None:
    """Test core.exceptions import."""
    from zinfra.di.exceptions import DependencyResolutionError

    assert DependencyResolutionError is not None


def test_stock_basic_info_service_import() -> None:
    """Test StockBasicInfoService import."""
    from zservices.services.stock_basic_info_service import StockBasicInfoService

    assert StockBasicInfoService is not None


def test_unified_mapper_import() -> None:
    """Test UnifiedMapper import."""
    from zcore.mapping.unified_mapper import UnifiedMapper

    assert UnifiedMapper is not None


def test_data_field_mapper_import_without_threshold_side_effects() -> None:
    """轻量字段映射导入不应因为阈值缩放可选依赖而失败。"""
    from zcore.mapping import DataFieldMapper

    assert DataFieldMapper is not None


def test_tushare_unified_mapper_import() -> None:
    """Tushare 最小字段映射器应有单一共享入口。"""
    from trad_data.sources.tushare.unified_mapper import TushareUnifiedMapper

    assert TushareUnifiedMapper is not None


def test_retired_duplicate_mapping_and_di_surfaces_stay_deleted() -> None:
    """零消费者残留文件删除后不得回流。"""
    from pathlib import Path

    assert not Path("trad_data/data_mapper.py").exists()
    assert not Path("zinfra/di/service_container.py").exists()
    assert not Path("zinfra/di/audit_container.py").exists()
    assert not Path("zinfra/adapters/service_factory_adapter.py").exists()
    assert not Path("zinfra/adapters/logger_adapter.py").exists()
    assert not Path("zinfra/adapters/audit_service_adapter.py").exists()
    assert not Path("share/governance/service_factory.py").exists()
    assert not Path("zcore/rules/governance/service_factory.py").exists()
    assert not Path("zcore/rules/governance/health_monitor.py").exists()
    assert not Path("zcore/rules/governance/tribe_manager.py").exists()
    assert not Path("zcore/rules/governance/evolution_monitor.py").exists()
    assert not Path("zapi/adapters/evolution_data_adapter.py").exists()
    assert not Path("zinfra/persistence/unified_data_validation_service_impl.py").exists()
    assert not Path("zinfra/interfaces/i_data_manager.py").exists()
    assert not Path("zinfra/persistence/enhanced_data_manager_impl.py").exists()
    assert not Path("share/contracts/grammar_types.py").exists()
    assert not Path("zservices/governance/service_base.py").exists()

    import trad_data

    assert not hasattr(trad_data, "BaseDataInterface")


def test_zinfra_external_implementations_package_stays_flat() -> None:
    import zinfra.external.implementations as external_impl

    assert not hasattr(external_impl, "YamlConfigManager")
    assert not hasattr(external_impl, "CsvDataManager")
    assert not hasattr(external_impl, "ServiceGovernanceFactory")


def test_share_and_zcore_governance_packages_stay_flat() -> None:
    import share.governance as share_governance
    import zcore.rules.governance as zcore_governance

    assert not hasattr(share_governance, "ServiceGovernanceFactory")
    assert not hasattr(share_governance, "ServiceGovernanceBase")
    assert not hasattr(share_governance, "ServiceRegistry")
    assert not hasattr(share_governance, "get_global_factory")
    assert not hasattr(share_governance, "reset_global_factory")
    assert not hasattr(zcore_governance, "ServiceGovernanceFactory")
    assert not hasattr(zcore_governance, "ServiceGovernanceBase")
    assert not hasattr(zcore_governance, "ServiceHealthStatus")


def test_zinfra_base_import() -> None:
    """Test zinfra.base module import."""
    try:
        from share.exceptions import InsufficientPositionError
        from zinfra.base import BaseDataLoader

        assert BaseDataLoader is not None
        assert InsufficientPositionError is not None
    except ImportError as e:
        pytest.fail(f"Failed to import zinfra.base module: {e}")


def test_audit_import() -> None:
    """Test audit module import."""
    from zinfra.base.audit import audit_logger, generate_trace_id

    assert audit_logger is not None
    assert generate_trace_id is not None


def test_catalog_refresh_service_import() -> None:
    """Test catalog refresh service import - migrated to infra.persistence."""
    try:
        from zinfra.persistence.catalog_refresh_service import RefreshMode

        assert RefreshMode is not None
    except ImportError as e:
        pytest.fail(f"Failed to import RefreshMode: {e}")


def test_catalog_service_import() -> None:
    """Test CatalogService import."""
    from zinfra.persistence.catalog_service import CatalogService

    assert CatalogService is not None


def test_background_service_manager_import() -> None:
    """Test BackgroundServiceManager import."""
    from zservices.services.background_service_manager import BackgroundServiceManager

    assert BackgroundServiceManager is not None


def test_data_loader_import() -> None:
    """DataLoaderImpl remains the concrete compatibility loader."""
    try:
        from zinfra.persistence.data_loader_impl import DataLoaderImpl

        assert DataLoaderImpl is not None
    except ImportError as e:
        pytest.fail(f"Failed to import data loader: {e}")


def test_signal_converter_import() -> None:
    """Test SignalConverter import."""
    from zcore.signal_to_order import SignalConverter

    assert SignalConverter is not None
