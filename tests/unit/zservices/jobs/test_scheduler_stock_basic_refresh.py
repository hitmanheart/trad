"""
文件路径：tests/unit/zservices/jobs/test_scheduler_stock_basic_refresh.py
文件名：test_scheduler_stock_basic_refresh.py
文件职责：验证 stock_basic_refresh 不会掩盖任一 global_versioned 下载失败。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import (
    DataUpdateSchedulerHandlersMixin,
)


class _Core:
    def __init__(self, stock_status: str, namechange_status: str) -> None:
        self.stock_status = stock_status
        self.namechange_status = namechange_status

    def download_global_versioned(self, data_type, *, force: bool):  # noqa: ANN001, ARG002
        status = self.stock_status if data_type.value == "stock_basic" else self.namechange_status
        return SimpleNamespace(
            status=SimpleNamespace(value=status),
            error_message="provider unavailable" if status != "completed" else None,
            metadata={},
            duration_seconds=0.1,
        )


def _run(monkeypatch: pytest.MonkeyPatch, core: _Core) -> SimpleNamespace:
    import zservices.data.core.unified_download_core as core_module

    monkeypatch.setattr(core_module, "UnifiedDataDownloadCore", lambda **kwargs: core)
    monkeypatch.setattr(
        "zservices.data.gap_analysis_service.get_gap_analysis_service",
        lambda: object(),
    )
    task = SimpleNamespace(task_id="stock-basic-test", metadata={}, error_message=None)
    DataUpdateSchedulerHandlersMixin()._handle_stock_basic_refresh(
        task,
        SimpleNamespace(metadata={}),
    )
    return task


def test_stock_basic_refresh_fails_when_namechange_download_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError, match="stock_namechange=failed"):
        _run(monkeypatch, _Core("completed", "failed"))


def test_stock_basic_refresh_succeeds_when_both_downloads_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    task = _run(monkeypatch, _Core("completed", "completed"))
    assert task.error_message is None
    assert task.metadata["stock_basic_refresh"]["status"] == "completed"
    assert task.metadata["stock_basic_refresh"]["namechange_status"] == "completed"
