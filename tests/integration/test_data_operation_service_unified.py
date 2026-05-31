from __future__ import annotations

from typing import Any, cast
from unittest.mock import patch

import pytest


class _FakeDownloadFacade:
    """Test stub to avoid network/external dependencies in the formal pytest runtime."""

    def download_stock_data(self, *args: object, **kwargs: Any) -> dict[str, object]:
        _ = args
        dry_run = bool(kwargs.get("dry_run", False))
        return {
            "status": "completed",
            "dry_run": dry_run,
            "use_full_market": True,
            "data_type": "stock",
            "total_gaps": 0,
        }

    def download_fund_data(self, *args: object, **kwargs: Any) -> dict[str, object]:
        _ = args
        dry_run = bool(kwargs.get("dry_run", False))
        return {
            "status": "completed",
            "dry_run": dry_run,
            "use_full_market": True,
            "data_type": "fund",
            "total_gaps": 0,
        }

    def download_index_data(self, *args: object, **kwargs: Any) -> dict[str, object]:
        _ = args
        dry_run = bool(kwargs.get("dry_run", False))
        return {
            "status": "completed",
            "dry_run": dry_run,
            "use_full_market": True,
            "data_type": "index",
            "total_gaps": 0,
        }


def test_unified_download_dry_run_returns_expected_keys() -> None:
    # 依赖容器内已就绪，若最低环境缺失则跳过
    pytest.importorskip("pymongo")
    pytest.importorskip("redis")

    from zservices.data.data_operation_service import DataOperationService

    service = cast(Any, DataOperationService)()
    with patch(
        "zservices.data.download_facade.DataDownloadFacade", return_value=_FakeDownloadFacade()
    ):
        result = service.trigger_unified_download(dry_run=True)

    assert isinstance(result, dict)
    # 统一入口返回关键字段（dry-run 返回分析结果）
    for key in ("success", "trace_id", "stock_analysis", "fund_analysis", "index_analysis"):
        assert key in result

    assert result.get("dry_run") is True
    assert result.get("action") == "gap_based_download"
    assert isinstance(result.get("stock_analysis"), dict)
    assert isinstance(result.get("fund_analysis"), dict)
    assert isinstance(result.get("index_analysis"), dict)


def test_unified_download_execute_gap_only_fields_present() -> None:
    # 依赖容器内已就绪，若最低环境缺失则跳过
    pytest.importorskip("pymongo")
    pytest.importorskip("redis")

    from zservices.data.data_operation_service import DataOperationService

    service = cast(Any, DataOperationService)()
    with patch(
        "zservices.data.download_facade.DataDownloadFacade", return_value=_FakeDownloadFacade()
    ):
        result = service.trigger_unified_download(dry_run=False)

    assert isinstance(result, dict)
    # dry-run 必须包含下载结果
    for key in ("success", "trace_id", "stock_result", "fund_result", "index_result"):
        assert key in result

    assert result.get("dry_run") is False
    assert result.get("action") == "gap_based_download"

    # 三类数据的返回结果应包含统一字段（由 UnifiedDataDownloader 统一注入）
    stock_result = result.get("stock_result")  # 修复F821: 未定义的名称stock
    fund = result.get("fund_result")
    index = result.get("index_result")
    for item, dtype in ((stock_result, "stock"), (fund, "fund"), (index, "index")):
        assert isinstance(item, dict)
        assert item.get("dry_run") is False
        assert item.get("use_full_market") is True
        assert item.get("data_type") == dtype
