"""
文件路径：tests/unit/zservices/data/test_unified_download_service_extension_types.py
文件名：test_unified_download_service_extension_types.py
文件职责：验证 UnifiedDataDownloadService 可选扩展注册表和委托 API 的类型边界。
"""

from __future__ import annotations

from unittest.mock import Mock

import pytest

from share.types import DataType
from zservices.data.core.download_types import DownloadStatus
from zservices.data.unified_download_service import UnifiedDataDownloadService


def _build_service(
    *,
    enable_task_management: bool = False,
    enable_progress_tracking: bool = False,
    enable_async: bool = False,
) -> UnifiedDataDownloadService:
    return UnifiedDataDownloadService(
        gap_analysis_service=Mock(),
        enable_task_management=enable_task_management,
        enable_progress_tracking=enable_progress_tracking,
        enable_async=enable_async,
    )


def test_task_management_and_progress_extensions_delegate_to_typed_extensions() -> None:
    service = _build_service(
        enable_task_management=True,
        enable_progress_tracking=True,
    )

    task_id = service.create_task(
        task_type="download",
        data_type=DataType.STOCK.value,
        symbols=["000001.SZ"],
        source="unit",
    )
    status = service.start_task(task_id)
    task = service.get_task_status(task_id)
    tracker = service.track_progress("task-progress", total_items=3)
    progress = service.get_progress("task-progress")
    statistics = service.get_statistics("task-progress")

    assert status == DownloadStatus.RUNNING
    assert task is not None
    assert task.metadata == {"source": "unit"}
    assert service.list_tasks() == [task]
    assert tracker.task_id == "task-progress"
    assert progress is not None
    assert progress.total_items == 3
    assert statistics is not None


@pytest.mark.asyncio
async def test_async_extension_empty_symbol_request_stays_inside_facade_boundary() -> None:
    service = _build_service(enable_async=True)

    result = await service.async_download(
        data_type=DataType.STOCK,
        symbols=[],
        max_concurrent=1,
        batch_size=2,
        source="unit",
    )

    assert result.status == DownloadStatus.COMPLETED
    assert result.total_symbols == 0
    assert result.completed_symbols == 0
    assert result.failed_symbols == []


def test_missing_extension_raises_clear_runtime_error() -> None:
    service = _build_service()

    with pytest.raises(RuntimeError, match="Extension 'task_management' not enabled"):
        service.get_task_status("missing")


def test_extension_introspection_remains_string_based_public_api() -> None:
    service = _build_service(
        enable_task_management=True,
        enable_progress_tracking=True,
    )

    assert service.has_extension("task_management")
    assert service.has_extension("progress_tracking")
    assert sorted(service.list_extensions()) == ["progress_tracking", "task_management"]
