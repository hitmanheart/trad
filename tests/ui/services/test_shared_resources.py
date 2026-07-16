#!/usr/bin/env python3
# mypy: ignore-errors
"""Tests for ui.services.shared_resources caching factories."""

import importlib
from pathlib import Path

import pytest

from share.interfaces import ICatalogService


class _CountingFactory:
    """Helper factory that counts instantiations."""

    instances = 0

    def __init__(self, *args, **kwargs):
        type(self).instances += 1
        self.args = args
        self.kwargs = kwargs


@pytest.fixture
def shared_resources_module(monkeypatch):
    """Import shared_resources through the real UI package with light class-level stubs."""

    class DummyContainer:
        def __init__(self):
            self._registry: dict[str, object] = {}

        def get(self, key: str):
            if key in self._registry:
                return self._registry[key]
            raise KeyError(key)

        def try_resolve(self, key: str):
            return self._registry.get(key)

        def register_factory(self, key: str, factory, *, scope, allow_override=False):
            del scope, allow_override
            self._registry[key] = factory(self)

        def resolve(self, key: str):
            return self.get(key)

    container = DummyContainer()

    # Stub dependencies that shared_resources imports lazily.
    class DummyConfigManager(_CountingFactory):
        def __init__(self):
            super().__init__()
            self._config = {"data_dir": "/tmp/data"}

        def get_config(self):
            return self._config

    class DummyCatalogService(_CountingFactory):
        pass

    class DummyGapService(_CountingFactory):
        pass

    class DummyCatalogUIService(_CountingFactory):
        def __init__(self, catalog_service, gap_service=None):
            super().__init__(catalog_service, gap_service)
            self.catalog_service = catalog_service
            self.gap_service = gap_service

    class DummyCatalogDisplay(_CountingFactory):
        pass

    class DummyServiceOrchestrator(_CountingFactory):
        pass

    class DummyStatusChecker(_CountingFactory):
        pass

    class DummyUnifiedDataDownloadService(_CountingFactory):
        pass

    class DummyRefreshManager:
        instances = 0

        def __init__(self):
            type(self).instances += 1

    def fake_get_unified_refresh_manager():
        return DummyRefreshManager()

    module = importlib.import_module("zui.services.shared_resources")
    for name in (
        "get_unified_config_manager",
        "get_catalog_service",
        "get_gap_analysis_service",
        "get_catalog_ui_service",
        "get_catalog_display",
        "get_service_orchestrator",
        "get_data_status_checker_service",
        "get_unified_data_downloader",
        "get_refresh_manager",
    ):
        clear = getattr(getattr(module, name), "clear", None)
        if callable(clear):
            clear()

    import config.unified_config_v2 as cfg_v2_module
    import zinfra.web_performance as perf_module
    import zinfra.web_performance.di_lifecycle as lifecycle_module
    import zservices.data.download_facade as download_facade_module
    import zservices.data.gap_analysis_service as gap_module
    import zservices.governance.service_orchestrator as service_orchestrator_module
    import zservices.monitoring.data_status_checker as status_checker_module
    import zui.components.catalog_data_status_display as catalog_display_module
    import zui.services.catalog_ui_data_service as catalog_ui_module

    monkeypatch.setattr(module, "get_di_container", lambda: container)
    monkeypatch.setattr(cfg_v2_module, "_unified_config_manager", DummyConfigManager())
    catalog_service = DummyCatalogService()
    gap_service = DummyGapService()
    download_service = DummyUnifiedDataDownloadService()
    container._registry[ICatalogService] = catalog_service
    monkeypatch.setattr(gap_module, "get_gap_analysis_service", lambda: gap_service)
    monkeypatch.setattr(catalog_ui_module, "CatalogUIDataService", DummyCatalogUIService)
    monkeypatch.setattr(catalog_display_module, "CatalogDataStatusDisplay", DummyCatalogDisplay)
    monkeypatch.setattr(service_orchestrator_module, "ServiceOrchestrator", DummyServiceOrchestrator)
    monkeypatch.setattr(status_checker_module, "DataStatusChecker", DummyStatusChecker)
    monkeypatch.setattr(
        download_facade_module,
        "get_unified_data_download_service",
        lambda: download_service,
    )
    monkeypatch.setattr(perf_module, "get_unified_refresh_manager", fake_get_unified_refresh_manager)
    lifecycle_module.configure_web_performance_container(lambda: container)

    stubs = {
        "config": DummyConfigManager,
        "catalog_service": DummyCatalogService,
        "gap_service": DummyGapService,
        "catalog_ui_service": DummyCatalogUIService,
        "catalog_display": DummyCatalogDisplay,
        "service_orchestrator": DummyServiceOrchestrator,
        "status_checker": DummyStatusChecker,
        "download_service": DummyUnifiedDataDownloadService,
        "refresh_manager_cls": DummyRefreshManager,
    }

    try:
        yield module, stubs
    finally:
        lifecycle_module.clear_configured_web_performance_container_for_tests()


def test_get_unified_config_manager_is_cached(shared_resources_module):
    module, stubs = shared_resources_module

    cfg_one = module.get_unified_config_manager()
    cfg_two = module.get_unified_config_manager()

    assert cfg_one is cfg_two
    assert stubs["config"].instances == 1
    assert cfg_one.get_config()["data_dir"] == "/tmp/data"


def test_catalog_ui_service_uses_shared_dependencies(shared_resources_module):
    module, stubs = shared_resources_module

    service_one = module.get_catalog_ui_service()
    service_two = module.get_catalog_ui_service()

    assert service_one is service_two
    assert stubs["catalog_ui_service"].instances == 1

    catalog_service = module.get_catalog_service()
    gap_service = module.get_gap_analysis_service()

    assert service_one.catalog_service is catalog_service
    # 当前 UI 语义：CatalogUIDataService 不强依赖 GapAnalysisService（避免引入重依赖链路）。
    _ = gap_service
    assert service_one.gap_service is None


def test_refresh_manager_delegates_once(shared_resources_module):
    module, stubs = shared_resources_module

    manager_one = module.get_refresh_manager()
    manager_two = module.get_refresh_manager()

    assert manager_one is manager_two
    assert isinstance(manager_one, stubs["refresh_manager_cls"])
    assert stubs["refresh_manager_cls"].instances == 1


def test_refresh_manager_uses_direct_refresh_lifecycle_not_uninitialized_web_manager() -> None:
    source = Path("zui/services/shared_resources.py").read_text(encoding="utf-8")

    assert "get_web_performance_manager" not in source
    assert "get_unified_refresh_manager" in source
    assert "get_or_register_container_singleton" in source


def test_unified_data_downloader_reuses_config(shared_resources_module):
    module, stubs = shared_resources_module

    service_one = module.get_unified_data_downloader()
    service_two = module.get_unified_data_downloader()

    assert service_one is service_two
    assert stubs["download_service"].instances == 1
