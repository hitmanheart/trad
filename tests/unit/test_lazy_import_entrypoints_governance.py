# 文件路径：tests/unit/test_lazy_import_entrypoints_governance.py
# 文件名：test_lazy_import_entrypoints_governance.py
# 文件职责：保护低风险延迟导入入口治理后的失败语义与轻量导出行为。

from types import ModuleType, SimpleNamespace
from typing import Any

import pytest


def test_zcore_utils_exports_version_helpers() -> None:
    from zcore import utils

    assert isinstance(utils.get_current_timestamp(), str)
    assert isinstance(utils.get_git_commit_hash(), str)


def test_download_entry_streamlit_callable_resolves_live_module() -> None:
    from zui.components import download_entry

    button_fn = download_entry._get_streamlit_callable("button")

    assert callable(button_fn)
    assert download_entry._get_streamlit_callable("__missing_streamlit_callable__") is None


def test_zui_refresh_manager_resolver_prefers_unified_getter() -> None:
    from zui import utils

    module = ModuleType("fake_refresh_module")
    module_any: Any = module
    module_any.get_unified_refresh_manager = lambda: "unified"
    module_any.get_refresh_manager = lambda: "legacy"

    getter = utils._resolve_refresh_manager_getter(module)

    assert getter() == "unified"


def test_web_performance_package_import_keeps_lazy_entrypoints() -> None:
    import sys

    sys.modules.pop("zinfra.web_performance", None)
    sys.modules.pop("zinfra.web_performance.core_engine.web_performance_manager", None)

    import zinfra.web_performance as web_performance

    assert callable(web_performance.get_web_performance_manager)
    assert "zinfra.web_performance.core_engine.web_performance_manager" not in sys.modules


def test_zservices_data_lazy_loader_keeps_clear_known_entrypoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.data as data_pkg

    class DummyUnifiedDataDownloadService:
        pass

    def fake_import_module(module_name: str, package: str) -> SimpleNamespace:
        assert module_name == ".unified_download_service"
        assert package == "zservices.data"
        return SimpleNamespace(UnifiedDataDownloadService=DummyUnifiedDataDownloadService)

    monkeypatch.setattr(data_pkg, "import_module", fake_import_module)

    assert data_pkg.__getattr__("UnifiedDataDownloadService") is DummyUnifiedDataDownloadService
    with pytest.raises(AttributeError):
        data_pkg.__getattr__("MissingService")


def test_zservices_jobs_lazy_loader_keeps_clear_known_entrypoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs as jobs_pkg

    class DummyDataUpdateScheduler:
        pass

    def fake_import_module(module_name: str, package: str) -> SimpleNamespace:
        assert module_name == ".data_update_scheduler"
        assert package == "zservices.jobs"
        return SimpleNamespace(DataUpdateScheduler=DummyDataUpdateScheduler)

    monkeypatch.setattr(jobs_pkg, "import_module", fake_import_module)

    assert jobs_pkg.__getattr__("DataUpdateScheduler") is DummyDataUpdateScheduler
    with pytest.raises(AttributeError):
        jobs_pkg.__getattr__("MissingScheduler")
