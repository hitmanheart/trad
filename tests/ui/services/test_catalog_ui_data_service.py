"""Tests for ui.services.catalog_ui_data_service module."""

from __future__ import annotations

from unittest.mock import patch

from zui.services import catalog_ui_data_service as service_module
from zui.services.catalog_ui_data_service import CatalogUIDataService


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
