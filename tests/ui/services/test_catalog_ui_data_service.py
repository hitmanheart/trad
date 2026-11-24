"""Tests for ui.services.catalog_ui_data_service module."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from zinfra.persistence.catalog_service import CatalogService
from zservices.adapters.catalog_service_impl import CatalogServiceImpl
from zui.services import catalog_ui_data_service as service_module
from zui.services.catalog_ui_data_service import CatalogUIDataService


def test_catalog_refresh_displays_summary_and_time_range_from_real_adapter(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    source = data_dir / "sample.txt"
    source.write_bytes(b"sample")
    backend = CatalogService(cache_dir=tmp_path / "cache")
    service = CatalogUIDataService(CatalogServiceImpl(backend), enable_cache=False)

    with patch.object(service_module, "_resolve_data_dir", return_value=str(data_dir)):
        assert service.get_catalog_data() == {
            "catalog": {"status": "no_snapshot", "data_dir": str(data_dir)},
            "time_range": {},
        }
        model = service.get_catalog_data(force_refresh=True)

    assert model["catalog"]["status"] == "active"
    summary = model["catalog"]["snapshot_summary"]
    assert summary["total_entries"] == 1
    assert summary["total_size"] == 6
    mtime = datetime.fromtimestamp(source.stat().st_mtime).isoformat()
    assert model["time_range"] == {"earliest_mtime": mtime, "latest_mtime": mtime}


def test_get_catalog_data_logs_error_and_returns_empty_dict_on_build_failure() -> None:
    service = CatalogUIDataService(catalog_service=object())
    error = RuntimeError("build failed")

    with (
        patch.object(service, "_build_catalog_model", side_effect=error),
        patch.object(service_module.logger, "error") as mock_error,
    ):
        out = service.get_catalog_data(force_refresh=True)

    assert out == {}
    mock_error.assert_called_once_with("构建 Catalog UI 数据模型失败: %s", error)
