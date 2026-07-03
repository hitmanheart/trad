"""
文件路径：tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py
文件名：test_scheduler_snapshot_sync_hooks.py
文件职责：验证数据调度器会在启动时做快照补偿，并在日更成功后触发快照就绪服务。
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from share.tasks.task_scheduler import TaskContext
from zservices.jobs.data_update_scheduler.scheduler_core_mixin import DataUpdateSchedulerCoreMixin
from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _CoreScheduler(DataUpdateSchedulerCoreMixin):
    def _init_executor(self, max_workers: int):  # noqa: ARG002
        class _Exec:
            def submit(self, *args, **kwargs):  # noqa: ARG002
                return None

        return _Exec()

    def __getattr__(self, name: str):
        if name.startswith("_execute_") or name.startswith("_handle_"):
            return lambda *args, **kwargs: True  # noqa: ARG005
        raise AttributeError(name)


def test_scheduler_initialize_runs_snapshot_reconcile(monkeypatch) -> None:
    called: list[dict[str, str | None]] = []

    def _ensure_snapshot_ready(**kwargs) -> dict[str, str]:
        called.append(dict(kwargs))
        return {"status": "ready"}

    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        _ensure_snapshot_ready,
    )

    class _Bg:
        def add_job(self, *args, **kwargs):  # noqa: ARG002
            return None

        def start(self):
            return None

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_core_mixin.BackgroundScheduler",
        lambda *args, **kwargs: _Bg(),
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_core_mixin.threading.Thread",
        lambda target, daemon: type("_T", (), {"start": lambda self: None})(),
    )

    scheduler = _CoreScheduler()
    scheduler.initialize()

    assert called
    assert called[0]["refresh_reason"] == "scheduler_startup_reconcile"
    assert called[0]["required_end_date"] is None


@dataclass
class _DummyStatus:
    value: str


@dataclass
class _DummyDownloadResult:
    status: _DummyStatus
    error_message: str | None = None
    metadata: dict | None = None


class _DummyCalendar:
    def is_trading_day(self, day: str) -> bool:
        return str(day) == "2026-03-23"

    def get_trading_dates(self, start: str, end: str):  # noqa: ARG002
        return ["2026-03-20", "2026-03-21", "2026-03-23"]


class _DummyCore:
    def download_period_snapshot(self, *, data_type, period: str, force: bool):  # noqa: ARG002
        return _DummyDownloadResult(status=_DummyStatus("success"))


class _DummyService:
    def __init__(self):
        self.core = _DummyCore()


class _DummyFacade:
    def __init__(self):
        self.service = _DummyService()


class _DummyWebSvc:
    def __init__(self):
        self.calendar = _DummyCalendar()
        self.facade = _DummyFacade()

    def download_single_day(self, *, date: str, data_types, force: bool, post_process_symbol: bool):  # noqa: ARG002
        return {"date": date, "status": "completed", "results": [{"status": "success"}]}

    def repair_recent_stock_daily_snapshot_gaps(self, **kwargs):  # noqa: ARG002
        return {"status": "success", "still_missing_after": []}

    def repair_recent_required_open_day_snapshot_gaps(self, **kwargs):  # noqa: ARG002
        return {"status": "success", "missing_required_end_day_keys": []}

    def refresh_trading_calendar(self, *, years_past: float, months_future: int):  # noqa: ARG002
        return {
            "status": "success",
            "row_count": 1234,
            "version_date": "2026-03-25",
            "time_range": "2021-03-25~2026-05-25",
            "file_path": "trad_data/unified/trading_calendar.csv",
            "source": "tushare.trade_cal",
        }


class _DummyStatusMgr:
    def get_today_status(self, day: str):  # noqa: ARG002
        return {"failed_types": 0}


def _task_context() -> TaskContext:
    return TaskContext(task_id="snapshot_hook_test", metadata={"trace_id": "snapshot_hook_test"})


def test_stock_price_handler_syncs_snapshot_after_success(monkeypatch) -> None:
    called: list[dict[str, str]] = []
    index_called: list[dict[str, str]] = []

    def _ensure_snapshot_ready(**kwargs) -> dict[str, str]:
        called.append(dict(kwargs))
        return {"status": "ready_after_refresh"}

    def _refresh_asset_index(self, task, today: str) -> None:  # noqa: ANN001, ARG001
        index_called.append({"today": today})
        task.metadata.update({"trad_data_asset_index_refresh": {"status": "ok", "upserted_count": 2}})

    monkeypatch.setattr("zservices.data.data_download_web_service.DataDownloadWebService", _DummyWebSvc)
    monkeypatch.setattr(
        "zservices.data.download_status_manager.DownloadStatusManager",
        _DummyStatusMgr,
        raising=False,
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        _ensure_snapshot_ready,
    )
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **kwargs: {"status": "ready", "success": True},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin.threading.Thread",
        lambda target, daemon: type("_T", (), {"start": lambda self: target()})(),
    )
    monkeypatch.setattr(
        DataUpdateSchedulerHandlersMixin,
        "_refresh_trad_data_asset_index_after_stock_price_update",
        _refresh_asset_index,
    )

    task = DataUpdateTask(
        task_id="snapshot_sync_task",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={"download_mode": "daily", "date": "2026-03-23"},
    )
    DataUpdateSchedulerHandlersMixin()._handle_stock_price_update(task, _task_context())

    assert called
    assert called[0]["refresh_reason"] == "post_stock_price_update"
    assert called[0]["required_end_date"] == "2026-03-23"
    assert str((task.metadata.get("trad_data_snapshot_sync") or {}).get("status") or "") == "ready_after_refresh"
    assert (task.metadata.get("trad_data_snapshot_sync") or {}).get("non_blocking_for_downstream") is True
    assert index_called == [{"today": "2026-03-23"}]
    assert (task.metadata.get("trad_data_asset_index_refresh") or {}).get("upserted_count") == 2


def test_stock_price_asset_index_refresh_is_best_effort(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.data.trad_data_asset_index.index_service.get_trad_data_asset_index_collection",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("mongo_down")),
    )
    task = DataUpdateTask(
        task_id="asset_index_refresh_task",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    out = DataUpdateSchedulerHandlersMixin()._refresh_trad_data_asset_index_after_stock_price_update(
        task=task,
        today="2026-03-23",
    )

    assert out["status"] == "skipped"
    assert out["upserted_count"] == 0
    assert "mongo_down" in out["error"]
    assert (task.metadata.get("trad_data_asset_index_refresh") or {}).get("status") == "skipped"


def test_stock_price_handler_snapshot_stale_is_non_blocking_after_core_success(monkeypatch) -> None:
    monkeypatch.setattr("zservices.data.data_download_web_service.DataDownloadWebService", _DummyWebSvc)
    monkeypatch.setattr(
        "zservices.data.download_status_manager.DownloadStatusManager",
        _DummyStatusMgr,
        raising=False,
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "stale_after_refresh"},
    )
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **kwargs: {"status": "ready", "success": True},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin.threading.Thread",
        lambda target, daemon: type("_T", (), {"start": lambda self: target()})(),
    )

    task = DataUpdateTask(
        task_id="snapshot_sync_task_fail",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={"download_mode": "daily", "date": "2026-03-23"},
    )

    DataUpdateSchedulerHandlersMixin()._handle_stock_price_update(task, _task_context())
    sync_meta = task.metadata.get("trad_data_snapshot_sync") or {}
    assert str(sync_meta.get("status") or "") == "stale_after_refresh"
    assert sync_meta.get("non_blocking_for_downstream") is True
    dispatch_meta = task.metadata.get("trad_data_snapshot_sync_dispatch") or {}
    assert dispatch_meta.get("status") == "scheduled"


def test_trading_calendar_handler_syncs_snapshot_after_success(monkeypatch) -> None:
    called: list[dict[str, str | None]] = []

    def _ensure_snapshot_ready(**kwargs) -> dict[str, str]:
        called.append(dict(kwargs))
        return {"status": "ready_after_refresh"}

    monkeypatch.setattr("zservices.data.data_download_web_service.DataDownloadWebService", _DummyWebSvc)
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        _ensure_snapshot_ready,
    )

    task = DataUpdateTask(
        task_id="calendar_sync_task",
        task_type=DataUpdateTaskType.TRADING_CALENDAR,
        priority=TaskPriority.NORMAL,
        metadata={},
    )
    DataUpdateSchedulerHandlersMixin()._handle_trading_calendar_update(task, _task_context())

    assert called
    assert called[0]["refresh_reason"] == "post_trading_calendar_update"
    assert called[0]["required_end_date"] is None
    assert str((task.metadata.get("trad_data_snapshot_sync") or {}).get("status") or "") == "ready_after_refresh"


def test_trading_calendar_handler_fails_when_snapshot_still_stale(monkeypatch) -> None:
    monkeypatch.setattr("zservices.data.data_download_web_service.DataDownloadWebService", _DummyWebSvc)
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "stale_after_refresh"},
    )

    task = DataUpdateTask(
        task_id="calendar_sync_task_fail",
        task_type=DataUpdateTaskType.TRADING_CALENDAR,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    with pytest.raises(RuntimeError, match="trad_data snapshot not ready after trading calendar update"):
        DataUpdateSchedulerHandlersMixin()._handle_trading_calendar_update(task, _task_context())
