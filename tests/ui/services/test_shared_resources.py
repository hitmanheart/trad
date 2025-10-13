"""Tests for ui.services.shared_resources caching factories."""

import importlib
import sys
import types
from unittest.mock import Mock

import pytest


class _CountingFactory:
    """Helper factory that counts instantiations."""

    instances = 0

    def __init__(self, *args, **kwargs):
        type(self).instances += 1
        self.args = args
        self.kwargs = kwargs


@pytest.fixture
def shared_resources_module(monkeypatch):
    """Import shared_resources with lightweight stubs in place."""

    # Provide a minimal cache_resource decorator that actually caches results.
    def cache_resource(*decorator_args, **decorator_kwargs):
        def decorator(func):
            cache: dict[tuple, object] = {}

            def wrapper(*args, **kwargs):
                key = (args, tuple(sorted(kwargs.items())))
                if key not in cache:
                    cache[key] = func(*args, **kwargs)
                return cache[key]

            return wrapper

        return decorator

    stub_streamlit = types.SimpleNamespace(cache_resource=cache_resource)
    monkeypatch.setitem(sys.modules, "streamlit", stub_streamlit)

    # Stub dependencies that shared_resources imports lazily.
    class DummyConfigManager(_CountingFactory):
        def __init__(self):
            super().__init__()
            self._config = {"data_dir": "/tmp/data"}

        def get_config(self):
            return self._config

    cfg_module = types.ModuleType("config.unified_config")
    cfg_module.UnifiedConfigManager = DummyConfigManager
    monkeypatch.setitem(sys.modules, "config.unified_config", cfg_module)

    class DummyCatalogService(_CountingFactory):
        pass

    catalog_module = types.ModuleType("infra.persistence.catalog_service")
    catalog_module.CatalogService = DummyCatalogService
    monkeypatch.setitem(sys.modules, "infra.persistence.catalog_service", catalog_module)

    class DummyGapService(_CountingFactory):
        pass

    gap_module = types.ModuleType("zservices.data.gap_analysis_service")
    gap_module.GapAnalysisService = _CountingFactory
    monkeypatch.setitem(sys.modules, "zservices.data.gap_analysis_service", gap_module)

    class DummyCatalogUIService(_CountingFactory):
        def __init__(self, catalog_service, gap_service):
            super().__init__(catalog_service, gap_service)
            self.catalog_service = catalog_service
            self.gap_service = gap_service

    catalog_ui_module = types.ModuleType("zui.services.catalog_ui_data_service")
    catalog_ui_module.CatalogUIDataService = Mock()
    monkeypatch.setitem(sys.modules, "zui.services.catalog_ui_data_service", catalog_ui_module)

    class DummyCatalogDisplay(_CountingFactory):
        pass

    catalog_display_module = types.ModuleType("zui.components.catalog_data_status_display")
    catalog_display_module.CatalogDataStatusDisplay = Mock()
    monkeypatch.setitem(
        sys.modules, "zui.components.catalog_data_status_display", catalog_display_module,
    )

    class DummyServiceOrchestrator(_CountingFactory):
        pass

    service_orchestrator_module = types.ModuleType("zservices.governance.service_orchestrator")
    service_orchestrator_module.ServiceOrchestrator = DummyServiceOrchestrator
    monkeypatch.setitem(sys.modules, "zservices.governance.service_orchestrator", service_orchestrator_module)

    class DummyStatusChecker(_CountingFactory):
        pass

    status_checker_module = types.ModuleType("zui.utils.data_status_checker")
    status_checker_module.DataStatusChecker = Mock()
    monkeypatch.setitem(sys.modules, "zui.utils.data_status_checker", status_checker_module)

    class DummyAdapter(_CountingFactory):
        pass

    adapter_module = types.ModuleType("services.data_download_adapter")
    adapter_module.DataDownloadAdapter = DummyAdapter
    monkeypatch.setitem(sys.modules, "services.data_download_adapter", adapter_module)

    class DummyDownloader(_CountingFactory):
        def __init__(self, *, config_manager):
            super().__init__(config_manager=config_manager)
            self.config_manager = config_manager

    downloader_module = types.ModuleType("services.unified_data_downloader")
    downloader_module.UnifiedDataDownloader = DummyDownloader
    monkeypatch.setitem(sys.modules, "services.unified_data_downloader", downloader_module)

    class DummyRefreshManager:
        instances = 0

        def __init__(self):
            type(self).instances += 1

    def fake_get_unified_refresh_manager():
        return DummyRefreshManager()

    refresh_module = types.ModuleType("zinfra.web_performance.smart_refresh_engine.unified_refresh_manager")
    refresh_module.get_unified_refresh_manager = fake_get_unified_refresh_manager
    monkeypatch.setitem(sys.modules, "zinfra.web_performance.smart_refresh_engine.unified_refresh_manager", refresh_module)

    # Ensure a clean import each time the fixture is used.
    sys.modules.pop("zui.services.shared_resources", None)
    module = importlib.import_module("zui.services.shared_resources")

    stubs = {
        "config": DummyConfigManager,
        "catalog_service": DummyCatalogService,
        "gap_service": DummyGapService,
        "catalog_ui_service": DummyCatalogUIService,
        "catalog_display": DummyCatalogDisplay,
        "service_orchestrator": DummyServiceOrchestrator,
        "status_checker": DummyStatusChecker,
        "adapter": DummyAdapter,
        "downloader": DummyDownloader,
        "refresh_manager_cls": DummyRefreshManager,
    }

    return module, stubs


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
    assert service_one.gap_service is gap_service


def test_refresh_manager_delegates_once(shared_resources_module):
    module, stubs = shared_resources_module

    manager_one = module.get_refresh_manager()
    manager_two = module.get_refresh_manager()

    assert manager_one is manager_two
    assert isinstance(manager_one, stubs["refresh_manager_cls"])
    assert stubs["refresh_manager_cls"].instances == 1


def test_unified_data_downloader_reuses_config(shared_resources_module):
    module, stubs = shared_resources_module

    downloader_one = module.get_unified_data_downloader()
    downloader_two = module.get_unified_data_downloader()

    assert downloader_one is downloader_two
    assert stubs["downloader"].instances == 1

    config_manager = module.get_unified_config_manager()
    assert downloader_one.config_manager is config_manager
