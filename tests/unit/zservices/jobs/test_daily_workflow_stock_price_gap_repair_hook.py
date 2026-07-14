"""
文件路径：tests/unit/zservices/jobs/test_daily_workflow_stock_price_gap_repair_hook.py
文件名：test_daily_workflow_stock_price_gap_repair_hook.py
文件职责：验证 daily_workflow 的 STOCK_PRICE(data_collection) handler 会触发近期 stock_daily 快照缺口检测/补齐，并把事实诊断写入 task.metadata。
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from share.tasks.task_scheduler import TaskContext


@pytest.fixture(autouse=True)
def _stub_post_stock_price_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **kwargs: {"status": "ready", "success": True},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin.DataUpdateSchedulerHandlersMixin._refresh_trad_data_asset_index_after_stock_price_update",
        lambda self, task, today: task.metadata.update(
            {"trad_data_asset_index_refresh": {"status": "ok", "upserted_count": 0}}
        ),
    )


@dataclass
class _DummyStatus:
    value: str


@dataclass
class _DummyDownloadResult:
    status: _DummyStatus
    error_message: str | None = None
    metadata: dict | None = None


class _DummyCalendar:
    def __init__(self, days: list[str]):
        self._days = list(days)

    def is_trading_day(self, day: str) -> bool:
        return day in set(self._days)

    def get_trading_dates(self, start: str, end: str):  # noqa: ARG002 - stub
        return list(self._days)


class _DummyCore:
    def download_period_snapshot(self, *, data_type, period: str, force: bool):  # noqa: ARG002 - stub
        return _DummyDownloadResult(status=_DummyStatus("success"))


class _DummyService:
    def __init__(self):
        self.core = _DummyCore()


class _DummyFacade:
    def __init__(self):
        self.service = _DummyService()


class _DummyWebSvc:
    def __init__(self):
        self.calendar = _DummyCalendar(["2026-02-11", "2026-02-12", "2026-02-13"])
        self.facade = _DummyFacade()
        self.calls: list[tuple[str, dict]] = []

    def download_single_day(self, *, date: str, data_types, force: bool, post_process_symbol: bool):  # noqa: ARG002 - stub
        self.calls.append(("download_single_day", {"date": date, "force": bool(force)}))
        return {
            "date": date,
            "status": "completed",
            "results": [{"data_type": "stock", "status": "success"}],
        }

    def repair_recent_stock_daily_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_trading_days: int,
        max_repair_days: int,
        force: bool,
        trace_id: str | None,
        write_alerts: bool,
    ):
        self.calls.append(
            (
                "repair_recent_stock_daily_snapshot_gaps",
                {
                    "end_date": end_date,
                    "lookback_trading_days": int(lookback_trading_days),
                    "max_repair_days": int(max_repair_days),
                    "force": bool(force),
                    "trace_id": trace_id,
                    "write_alerts": bool(write_alerts),
                },
            )
        )
        # Facts-only diag (shape compatible with the real implementation).
        return {
            "status": "success",
            "end_date": end_date,
            "lookback_trading_days": int(lookback_trading_days),
            "max_repair_days": int(max_repair_days),
            "missing_before": [],
            "repaired_days": [],
            "still_missing_after": [],
            "facts_only": True,
        }

    def repair_recent_required_open_day_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_years: float,
        max_repair_days: int,
        force: bool,
        trace_id: str | None,
        write_alerts: bool,
    ):
        self.calls.append(
            (
                "repair_recent_required_open_day_snapshot_gaps",
                {
                    "end_date": end_date,
                    "lookback_years": float(lookback_years),
                    "max_repair_days": int(max_repair_days),
                    "force": bool(force),
                    "trace_id": trace_id,
                    "write_alerts": bool(write_alerts),
                },
            )
        )
        return {
            "status": "success",
            "end_date": end_date,
            "end_day": str(end_date).replace("-", "")[:8],
            "lookback_years": float(lookback_years),
            "max_repair_days": int(max_repair_days),
            "missing_required_end_day_keys": [],
            "facts_only": True,
        }


class _DummyStatusMgr:
    def get_today_status(self, day: str):  # noqa: ARG002 - stub
        return {"failed_types": 0}


def test_stock_price_handler_records_gap_repair_diagnostics(monkeypatch: pytest.MonkeyPatch):
    # Patch the explicit scheduler provider rather than a concrete constructor.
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
        lambda **kwargs: {"status": "ready"},
    )

    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
    from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

    task = DataUpdateTask(
        task_id="t",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        metadata={"download_mode": "daily", "date": "2026-02-13"},
    )
    context = TaskContext(task_id=task.task_id, metadata={"trace_id": "t_gap_repair_hook"})
    DataUpdateSchedulerHandlersMixin()._handle_stock_price_update(task, context)

    stock_daily_snapshot_gap_repair = task.metadata.get("stock_daily_snapshot_gap_repair")
    assert isinstance(stock_daily_snapshot_gap_repair, dict)
    assert stock_daily_snapshot_gap_repair.get("status") in {"success", "partial", "detected", "skipped"}
    required_open_day_snapshot_gap_repair = task.metadata.get("required_open_day_snapshot_gap_repair")
    assert isinstance(required_open_day_snapshot_gap_repair, dict)
    assert required_open_day_snapshot_gap_repair.get("status") in {"success", "partial", "skipped"}


def test_stock_price_handler_detect_only_when_disabled(monkeypatch: pytest.MonkeyPatch):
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
        lambda **kwargs: {"status": "ready"},
    )

    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
    from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

    task = DataUpdateTask(
        task_id="t2",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        metadata={
            "download_mode": "daily",
            "date": "2026-02-13",
            "auto_repair_stock_daily_enabled": False,
            "auto_repair_required_open_day_enabled": False,
        },
    )
    context = TaskContext(task_id=task.task_id, metadata={"trace_id": "t_gap_repair_hook"})
    DataUpdateSchedulerHandlersMixin()._handle_stock_price_update(task, context)

    d = task.metadata.get("stock_daily_snapshot_gap_repair")
    assert isinstance(d, dict)
    max_repair_days = d.get("max_repair_days")
    assert isinstance(max_repair_days, int)
    assert max_repair_days == 0
    d2 = task.metadata.get("required_open_day_snapshot_gap_repair")
    assert isinstance(d2, dict)
    required_open_day_max_repair_days = d2.get("max_repair_days")
    assert isinstance(required_open_day_max_repair_days, int)
    assert required_open_day_max_repair_days == 0
