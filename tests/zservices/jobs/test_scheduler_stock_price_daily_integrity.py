from __future__ import annotations

from typing import Any

import pytest

from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import (
    DataUpdateSchedulerHandlersMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _StubCalendar:
    def __init__(self, trading_days: set[str]) -> None:
        self._days = set(trading_days)

    def is_trading_day(self, check_date: str) -> bool:
        return str(check_date) in self._days

    def get_trading_dates(
        self,
        start_date: str,
        end_date: str,
        source: object | None = None,  # signature compatibility
        force_refresh: bool = False,  # signature compatibility
    ) -> list[str]:
        _ = (source, force_refresh)
        s = str(start_date)
        e = str(end_date)
        return sorted([d for d in self._days if s <= d <= e])


class _StubWebService:
    def __init__(self, *, calendar: _StubCalendar, calls: list[dict[str, Any]]) -> None:
        self.calendar = calendar
        self._calls = calls

    def download_single_day(
        self,
        *,
        date: str,
        data_types: list[Any] | None = None,
        force: bool = False,
        post_process_symbol: bool = True,
    ) -> dict[str, Any]:
        self._calls.append(
            {
                "date": str(date),
                "force": bool(force),
                "post_process_symbol": bool(post_process_symbol),
                "data_types": data_types,
            }
        )
        return {"date": str(date), "status": "completed", "results": [{"status": "success"}]}


class _StubStatusManager:
    def __init__(self, mapping: dict[str, dict[str, Any]]) -> None:
        self._mapping = mapping

    def get_today_status(self, date: str) -> dict[str, Any]:
        # Return {} for unknown dates to simulate "no record".
        return dict(self._mapping.get(str(date), {}))


class _Handlers(DataUpdateSchedulerHandlersMixin):
    pass


def _make_task(*, mode: str, date: str) -> DataUpdateTask:
    return DataUpdateTask(
        task_id="t1",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={"download_mode": mode, "date": date},
    )


def test_daily_stock_price_skips_non_trading_day(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    svc = _StubWebService(calendar=_StubCalendar(trading_days=set()), calls=calls)

    import zservices.data.data_download_web_service as web_mod

    monkeypatch.setattr(web_mod, "DataDownloadWebService", lambda: svc)

    # status manager won't be used on non-trading day, but patch anyway for safety
    import zservices.data.download_status_manager as status_mod

    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-18")  # weekend (non-trading in stub)
    _Handlers()._handle_stock_price_update(task, context=None)

    assert calls == []
    dc = task.metadata.get("data_collection") or {}
    assert dc.get("skipped") is True
    assert dc.get("reason") == "non_trading_day"
    assert dc.get("success") is True


def test_daily_stock_price_retries_prev_trading_day_when_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    cal = _StubCalendar(trading_days={"2026-01-19", "2026-01-20"})
    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.data.data_download_web_service as web_mod

    monkeypatch.setattr(web_mod, "DataDownloadWebService", lambda: svc)

    import zservices.data.download_status_manager as status_mod

    monkeypatch.setattr(
        status_mod,
        "DownloadStatusManager",
        lambda: _StubStatusManager({"2026-01-19": {"failed_types": 1}}),
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-20")
    _Handlers()._handle_stock_price_update(task, context=None)

    assert [c["date"] for c in calls] == ["2026-01-19", "2026-01-20"]
    assert calls[0]["force"] is True
    assert calls[1]["force"] is False

    dc = task.metadata.get("data_collection") or {}
    assert dc.get("skipped") is False
    prev = dc.get("prev_trading_day_retry") or {}
    assert prev.get("attempted") is True
    assert prev.get("date") == "2026-01-19"
    assert prev.get("previous_failed") is True


def test_daily_stock_price_auto_weekly_redownload_after_two_consecutive_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    # 5 previous trading days + today
    cal = _StubCalendar(
        trading_days={
            "2026-01-13",
            "2026-01-14",
            "2026-01-15",
            "2026-01-16",
            "2026-01-19",
            "2026-01-20",
        }
    )
    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.data.data_download_web_service as web_mod

    monkeypatch.setattr(web_mod, "DataDownloadWebService", lambda: svc)

    import zservices.data.download_status_manager as status_mod

    # Two consecutive previous trading days (prev=2026-01-19, prev2=2026-01-16) have failures.
    monkeypatch.setattr(
        status_mod,
        "DownloadStatusManager",
        lambda: _StubStatusManager(
            {
                "2026-01-19": {"failed_types": 1},
                "2026-01-16": {"failed_types": 1},
            }
        ),
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-20")
    _Handlers()._handle_stock_price_update(task, context=None)

    assert [c["date"] for c in calls] == [
        "2026-01-13",
        "2026-01-14",
        "2026-01-15",
        "2026-01-16",
        "2026-01-19",
        "2026-01-20",
    ]
    assert all(c["force"] is True for c in calls[:-1])
    assert calls[-1]["force"] is False

    dc = task.metadata.get("data_collection") or {}
    auto = dc.get("auto_weekly_redownload") or {}
    assert auto.get("attempted") is True
    assert auto.get("reason") == "two_consecutive_incomplete_trading_days"
    prev = dc.get("prev_trading_day_retry") or {}
    assert prev.get("skipped") is True
