#!/usr/bin/env python3
# mypy: ignore-errors
"""Tests for ui.services.shared_resources caching factories."""

import importlib
import importlib.util
import sys
import types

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

    class DummyContainer:
        def __init__(self):
            self._registry: dict[str, object] = {}

        def get(self, key: str):
            if key in self._registry:
                return self._registry[key]
            raise KeyError(key)

    container = DummyContainer()

    di_module = types.ModuleType("zinfra.di")
    di_module.get_container = lambda: container
    monkeypatch.setitem(sys.modules, "zinfra.di", di_module)

    # Stub dependencies that shared_resources imports lazily.
    class DummyConfigManager(_CountingFactory):
        def __init__(self):
            super().__init__()
            self._config = {"data_dir": "/tmp/data"}

        def get_config(self):
            return self._config

    cfg_v2_module = types.ModuleType("config.unified_config_v2")
    cfg_v2_module._unified_config_manager = DummyConfigManager()
    monkeypatch.setitem(sys.modules, "config.unified_config_v2", cfg_v2_module)

    class DummyCatalogService(_CountingFactory):
        pass

    catalog_module = types.ModuleType("zinfra.persistence.catalog_service")
    catalog_module.CatalogService = DummyCatalogService
    monkeypatch.setitem(sys.modules, "zinfra.persistence.catalog_service", catalog_module)

    class DummyGapService(_CountingFactory):
        pass

    gap_module = types.ModuleType("zservices.data.gap_analysis_service")
    gap_module.GapAnalysisService = DummyGapService
    monkeypatch.setitem(sys.modules, "zservices.data.gap_analysis_service", gap_module)

    class DummyCatalogUIService(_CountingFactory):
        def __init__(self, catalog_service, gap_service=None):
            super().__init__(catalog_service, gap_service)
            self.catalog_service = catalog_service
            self.gap_service = gap_service

    catalog_ui_module = types.ModuleType("zui.services.catalog_ui_data_service")
    catalog_ui_module.CatalogUIDataService = DummyCatalogUIService
    monkeypatch.setitem(sys.modules, "zui.services.catalog_ui_data_service", catalog_ui_module)

    class DummyCatalogDisplay(_CountingFactory):
        pass

    catalog_display_module = types.ModuleType("zui.components.catalog_data_status_display")
    catalog_display_module.CatalogDataStatusDisplay = DummyCatalogDisplay
    monkeypatch.setitem(
        sys.modules,
        "zui.components.catalog_data_status_display",
        catalog_display_module,
    )

    class DummyServiceOrchestrator(_CountingFactory):
        pass

    service_orchestrator_module = types.ModuleType("zservices.governance.service_orchestrator")
    service_orchestrator_module.ServiceOrchestrator = DummyServiceOrchestrator
    monkeypatch.setitem(
        sys.modules, "zservices.governance.service_orchestrator", service_orchestrator_module
    )

    class DummyStatusChecker(_CountingFactory):
        pass

    status_checker_module = types.ModuleType(
        "zservices.monitoring.data_status_checker",
    )
    status_checker_module.DataStatusChecker = DummyStatusChecker
    monkeypatch.setitem(
        sys.modules,
        "zservices.monitoring.data_status_checker",
        status_checker_module,
    )

    class DummyUnifiedDataDownloadService(_CountingFactory):
        pass

    download_service_module = types.ModuleType("zservices.data.unified_download_service")
    download_service_module.UnifiedDataDownloadService = DummyUnifiedDataDownloadService
    monkeypatch.setitem(
        sys.modules, "zservices.data.unified_download_service", download_service_module
    )

    class DummyRefreshManager:
        instances = 0

        def __init__(self):
            type(self).instances += 1

    def fake_get_unified_refresh_manager():
        return DummyRefreshManager()

    perf_module = types.ModuleType("zinfra.web_performance")
    perf_module.get_web_performance_manager = lambda: types.SimpleNamespace(
        refresh_manager=fake_get_unified_refresh_manager()
    )
    monkeypatch.setitem(sys.modules, "zinfra.web_performance", perf_module)

    # Ensure a clean import each time the fixture is used.
    sys.modules.pop("zui.services.shared_resources", None)

    # Avoid importing the heavy zui package __init__ (which pulls Streamlit cache_data, etc.).
    # Load the target module directly from its file path.
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    shared_resources_path = repo_root / "zui" / "services" / "shared_resources.py"

    zui_pkg = types.ModuleType("zui")
    zui_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "zui", zui_pkg)

    zui_services_pkg = types.ModuleType("zui.services")
    zui_services_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "zui.services", zui_services_pkg)

    spec = importlib.util.spec_from_file_location(
        "zui.services.shared_resources",
        shared_resources_path,
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["zui.services.shared_resources"] = module
    spec.loader.exec_module(module)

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


def test_unified_data_downloader_reuses_config(shared_resources_module):
    module, stubs = shared_resources_module

    service_one = module.get_unified_data_downloader()
    service_two = module.get_unified_data_downloader()

    assert service_one is service_two
    assert stubs["download_service"].instances == 1
