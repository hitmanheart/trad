#!/usr/bin/env python3
"""Runtime import-surface and retired-architecture regression tests."""

import importlib
from importlib.util import find_spec

import pytest

PUBLIC_IMPORT_SURFACE = (
    ("zinfra.di.exceptions", "DependencyResolutionError"),
    ("zservices.services.stock_basic_info_service", "StockBasicInfoService"),
    ("zcore.mapping.unified_mapper", "UnifiedMapper"),
    ("zcore.mapping", "DataFieldMapper"),
    ("trad_data.sources.tushare.unified_mapper", "TushareUnifiedMapper"),
    ("share.exceptions", "InsufficientPositionError"),
    ("zinfra.base", "BaseDataLoader"),
    ("zinfra.base.audit", "audit_logger"),
    ("zinfra.base.audit", "generate_trace_id"),
    ("zinfra.persistence.catalog_refresh_service", "RefreshMode"),
    ("zinfra.persistence.catalog_service", "CatalogService"),
    ("zservices.services.background_service_manager", "BackgroundServiceManager"),
    ("zinfra.persistence.data_loader_impl", "DataLoaderImpl"),
    ("zcore.signal_to_order", "SignalConverter"),
)


@pytest.mark.parametrize(("module_name", "attribute_name"), PUBLIC_IMPORT_SURFACE)
def test_public_import_surface_is_loadable(
    module_name: str, attribute_name: str
) -> None:
    """Supported import paths must load without optional dependency side effects."""
    module = importlib.import_module(module_name)
    getattr(module, attribute_name)


def test_retired_duplicate_mapping_and_di_surfaces_stay_deleted() -> None:
    """零消费者残留文件删除后不得回流。"""
    from pathlib import Path

    assert not Path("trad_data/data_mapper.py").exists()
    assert not Path("zinfra/di/service_container.py").exists()
    assert not Path("zinfra/di/audit_container.py").exists()
    assert find_spec("zinfra.di.service_factory") is None
    assert find_spec("zinfra.di.service_locator") is None
    assert find_spec("share.di") is None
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
