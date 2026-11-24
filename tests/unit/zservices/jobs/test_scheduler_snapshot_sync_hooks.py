"""
文件路径：tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py
文件名：test_scheduler_snapshot_sync_hooks.py
文件职责：验证数据调度器在日更完成后自动刷新研究快照，启动和日历对账仍只做状态检查。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event, Thread

import pytest

from share.tasks.task_scheduler import TaskContext
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.jobs.data_update_scheduler import DataUpdateScheduler, runner
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.scheduler_core_mixin import DataUpdateSchedulerCoreMixin
from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


class _CoreScheduler(DataUpdateSchedulerCoreMixin):
    def _init_executor(self, max_workers: int) -> object:  # noqa: ARG002
        class _Exec:
            def submit(self, *args: object, **kwargs: object) -> None:  # noqa: ARG002
                return None

        return _Exec()

    def __getattr__(self, name: str) -> Callable[..., bool]:
        if name.startswith("_execute_") or name.startswith("_handle_"):
            def _handled(*args: object, **kwargs: object) -> bool:  # noqa: ARG001
                return True

            return _handled
        raise AttributeError(name)


def test_scheduler_initialize_runs_snapshot_reconcile(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[dict[str, object]] = []

    def _ensure_snapshot_ready(**kwargs: object) -> dict[str, str]:
        called.append(dict(kwargs))
        return {"status": "ready"}

    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        _ensure_snapshot_ready,
    )

    class _Bg:
        def add_job(self, *args: object, **kwargs: object) -> None:  # noqa: ARG002
            return None

        def start(self) -> None:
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
    assert called[0]["refresh_if_needed"] is False


@dataclass
class _DummyStatus:
    value: str


@dataclass
class _DummyDownloadResult:
    status: _DummyStatus
    error_message: str | None = None
    metadata: dict[str, object] | None = None


class _DummyCalendar:
    def is_trading_day(self, day: str) -> bool:
        return str(day) == "2026-03-23"

    def get_trading_dates(self, start: str, end: str) -> list[str]:  # noqa: ARG002
        return ["2026-03-20", "2026-03-21", "2026-03-23"]


class _DummyCore:
    def download_period_snapshot(self, *, data_type: object, period: str, force: bool) -> _DummyDownloadResult:  # noqa: ARG002
        return _DummyDownloadResult(status=_DummyStatus("success"))


class _DummyService:
    def __init__(self) -> None:
        self.core = _DummyCore()


class _DummyFacade:
    def __init__(self) -> None:
        self.service = _DummyService()


class _DummyWebSvc:
    def __init__(self) -> None:
        self.calendar = _DummyCalendar()
        self.facade = _DummyFacade()

    def download_single_day(
        self,
        *,
        date: str,
        data_types: object,
        force: bool,
        post_process_symbol: bool,
        check_cancelled: object = None,
    ) -> dict[str, object]:  # noqa: ARG002
        return {"date": date, "status": "completed", "results": [{"status": "success"}]}

    def repair_recent_stock_daily_snapshot_gaps(self, **kwargs: object) -> dict[str, object]:  # noqa: ARG002
        return {"status": "success", "still_missing_after": []}

    def repair_recent_required_open_day_snapshot_gaps(self, **kwargs: object) -> dict[str, object]:  # noqa: ARG002
        return {"status": "success", "missing_required_end_day_keys": []}

    def refresh_trading_calendar(self, *, years_past: float, months_future: int) -> dict[str, object]:  # noqa: ARG002
        return {
            "status": "success",
            "row_count": 1234,
            "version_date": "2026-03-25",
            "time_range": "2021-03-25~2026-05-25",
            "file_path": "trad_data/unified/trading_calendar.csv",
            "source": "tushare.trade_cal",
        }


class _DummyStatusMgr:
    def get_today_status(self, day: str) -> dict[str, int]:  # noqa: ARG002
        return {"failed_types": 0}


def _task_context() -> TaskContext:
    return TaskContext(task_id="snapshot_hook_test", metadata={"trace_id": "snapshot_hook_test"})


@pytest.mark.parametrize("slow_index", [False, True])
def test_stock_price_runner_syncs_snapshot_after_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, slow_index: bool,
) -> None:
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(tmp_path)))
    workflow = scheduler.create_daily_workflow(as_of_date="2026-03-23", workflow_id="daily_workflow_20260323")
    (task,) = runner.get_runnable_tasks(scheduler)
    task.status = scheduler.TaskStatus.RUNNING
    task.started_at = datetime.now()
    scheduler.running_tasks[task.task_id] = task
    history = tmp_path / f"{task.task_id}.json"
    called: list[dict[str, object]] = []
    index_called: list[dict[str, str]] = []

    def _ensure_snapshot_ready(**kwargs: object) -> dict[str, str]:
        assert json.loads(history.read_text(encoding="utf-8"))["status"] == "completed"
        called.append(dict(kwargs))
        return {"status": "ready_after_refresh"}

    def _refresh_asset_index(self: object, task: DataUpdateTask, today: str) -> None:  # noqa: ARG001
        if slow_index:
            task.started_at = datetime.now() - timedelta(seconds=3001)
            with scheduler.lock:
                assert runner.expire_timed_out_running_tasks(scheduler) == []
        index_called.append({"today": today})
        task.metadata.update({"trad_data_asset_index_refresh": {"status": "ok", "upserted_count": 2}})

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin._get_data_download_web_service",
        lambda: _DummyWebSvc(),
    )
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

    runner.execute_task(scheduler, task)

    assert called
    assert called[0]["refresh_reason"] == "post_stock_price_update"
    assert called[0]["required_end_date"] == "2026-03-23"
    assert called[0]["refresh_if_needed"] is True
    snapshot_sync = _mapping_or_empty(task.metadata.get("trad_data_snapshot_sync"))
    assert str(snapshot_sync.get("status") or "") == "ready_after_refresh"
    assert snapshot_sync.get("non_blocking_for_downstream") is True
    assert index_called == [{"today": "2026-03-23"}]
    asset_index_refresh = _mapping_or_empty(task.metadata.get("trad_data_asset_index_refresh"))
    assert asset_index_refresh.get("upserted_count") == 2
    assert json.loads(history.read_text(encoding="utf-8"))["status"] == "completed"
    facts_id = f"{workflow}_market_env_daily_facts"
    assert any(item.task_id == facts_id for queue in scheduler.task_queues.values() for item in queue)


def test_daily_completion_preserves_concurrent_snapshot_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Scheduler(_CoreScheduler, DataUpdateSchedulerHandlersMixin):
        pass

    scheduler = Scheduler(config=DataUpdateSchedulerConfig(history_dir=str(tmp_path)))
    daily_serialized = Event()
    release_daily_write = Event()
    receipt_ready = Event()
    receipt_committed = Event()
    write_text = AtomicFileWriter.write_text

    def sync(**_kwargs: object) -> dict[str, str]:
        if not daily_serialized.wait(5):
            raise RuntimeError("daily completion never reached history writer")
        receipt_ready.set()
        return {"status": "ready_after_refresh", "receipt_id": "matched-generation"}

    def interleave(path: str | Path, content: str, *, encoding: str, backup: bool) -> None:
        record = json.loads(content)
        has_receipt = "trad_data_snapshot_sync" in record["metadata"]
        if record["status"] == "completed" and not has_receipt:
            daily_serialized.set()
            if not release_daily_write.wait(5):
                raise RuntimeError("daily completion write was not released")
        write_text(path, content, encoding=encoding, backup=backup)
        if has_receipt:
            receipt_committed.set()

    def handle(task: DataUpdateTask, _context: TaskContext) -> None:
        scheduler._schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update(
            task=task, today="2026-11-20",
        )

    monkeypatch.setattr(AtomicFileWriter, "write_text", staticmethod(interleave))
    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready", sync)
    monkeypatch.setattr(runner, "run_data_update_task_preflight", lambda **_kwargs: None)
    monkeypatch.setattr(scheduler, "get_task_handler", lambda _task_type: handle)
    task = DataUpdateTask(
        task_id="daily-snapshot-receipt", task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
    )
    worker = Thread(target=runner.execute_task, args=(scheduler, task), daemon=True)
    worker.start()
    try:
        assert receipt_ready.wait(5)
        # Let the background persist overtake the daily persist if the writer allows it.
        receipt_committed.wait(1)
    finally:
        release_daily_write.set()
        worker.join(5)
    assert not worker.is_alive()
    assert receipt_committed.wait(5)
    persisted = json.loads((tmp_path / f"{task.task_id}.json").read_text(encoding="utf-8"))
    assert persisted["status"] == "completed"
    assert persisted["metadata"]["trad_data_snapshot_sync"]["receipt_id"] == "matched-generation"


def test_late_stock_behavior_result_does_not_dispatch_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(tmp_path)))
    workflow = scheduler.create_daily_workflow(as_of_date="2026-03-23", workflow_id="daily_workflow_20260323")
    (task,) = runner.get_runnable_tasks(scheduler)
    task.status = scheduler.TaskStatus.RUNNING
    task.started_at = datetime.now()
    scheduler.running_tasks[task.task_id] = task
    dispatched: list[object] = []

    def late_success(**_kwargs: object) -> dict[str, object]:
        task.started_at = datetime.now() - timedelta(seconds=3001)
        assert runner.expire_timed_out_running_tasks(scheduler) == [task]
        return {"status": "ready", "success": True}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin._get_data_download_web_service",
        _DummyWebSvc,
    )
    monkeypatch.setattr("zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready", late_success)
    monkeypatch.setattr(runner, "write_alert_fact", lambda **_kwargs: None)
    monkeypatch.setattr(
        scheduler, "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update",
        lambda **kwargs: dispatched.append(kwargs["today"]),
    )
    monkeypatch.setattr(scheduler, "_refresh_trad_data_asset_index_after_stock_price_update", lambda **_kwargs: None)

    runner.execute_task(scheduler, task)

    persisted = json.loads((tmp_path / f"{task.task_id}.json").read_text(encoding="utf-8"))
    assert persisted["status"] == "failed"
    assert persisted["metadata"]["scheduler_timeout"]["policy"] == "fail_closed_no_downstream"
    assert dispatched == []
    assert f"{workflow}_market_env_daily_facts" in scheduler.pending_workflow_tasks


def test_stock_price_asset_index_refresh_is_best_effort(monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert "mongo_down" in str(out.get("error") or "")
    asset_index_refresh = _mapping_or_empty(task.metadata.get("trad_data_asset_index_refresh"))
    assert asset_index_refresh.get("status") == "skipped"


def test_stock_price_runner_snapshot_stale_is_non_blocking_after_core_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin._get_data_download_web_service",
        lambda: _DummyWebSvc(),
    )
    monkeypatch.setattr(
        "zservices.data.download_status_manager.DownloadStatusManager",
        _DummyStatusMgr,
        raising=False,
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "stale_no_refresh"},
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

    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(tmp_path)))
    monkeypatch.setattr(scheduler, "_refresh_trad_data_asset_index_after_stock_price_update", lambda **_: {})
    runner.execute_task(scheduler, task)
    sync_meta = _mapping_or_empty(task.metadata.get("trad_data_snapshot_sync"))
    assert str(sync_meta.get("status") or "") == "stale_no_refresh"
    assert sync_meta.get("non_blocking_for_downstream") is True
    dispatch_meta = _mapping_or_empty(task.metadata.get("trad_data_snapshot_sync_dispatch"))
    assert dispatch_meta.get("status") == "scheduled"


def test_trading_calendar_handler_syncs_snapshot_after_success(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[dict[str, object]] = []

    def _ensure_snapshot_ready(**kwargs: object) -> dict[str, str]:
        called.append(dict(kwargs))
        return {"status": "ready_after_refresh"}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin._get_data_download_web_service",
        lambda: _DummyWebSvc(),
    )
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
    assert called[0]["refresh_if_needed"] is False
    snapshot_sync = _mapping_or_empty(task.metadata.get("trad_data_snapshot_sync"))
    assert str(snapshot_sync.get("status") or "") == "ready_after_refresh"


def test_trading_calendar_handler_does_not_block_when_snapshot_still_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin._get_data_download_web_service",
        lambda: _DummyWebSvc(),
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "stale_no_refresh"},
    )

    task = DataUpdateTask(
        task_id="calendar_sync_task_fail",
        task_type=DataUpdateTaskType.TRADING_CALENDAR,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    DataUpdateSchedulerHandlersMixin()._handle_trading_calendar_update(task, _task_context())
    sync_meta = _mapping_or_empty(task.metadata.get("trad_data_snapshot_sync"))
    assert str(sync_meta.get("status") or "") == "stale_no_refresh"
