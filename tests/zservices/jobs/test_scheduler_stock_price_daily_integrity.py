from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from share.tasks.task_scheduler import TaskContext
from share.types import DataType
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
        retry_original_data_types: list[DataType] | None = None,
        check_cancelled=None,
    ) -> dict[str, Any]:
        if check_cancelled is not None:
            check_cancelled()
        self._calls.append(
            {
                "date": str(date),
                "force": bool(force),
                "post_process_symbol": bool(post_process_symbol),
                "data_types": data_types,
                **({"retry_original_data_types": retry_original_data_types} if retry_original_data_types else {}),
            }
        )
        return {"date": str(date), "status": "completed", "results": [{"status": "success"}]}

    def repair_recent_required_open_day_snapshot_gaps(self, **_kwargs: object) -> dict[str, object]:
        return {"status": "success", "missing_required_end_day_keys": []}


class _StubStatusManager:
    def __init__(self, mapping: dict[str, dict[str, Any]]) -> None:
        self._mapping = mapping

    def get_today_status(self, date: str) -> dict[str, Any]:
        # Return {} for unknown dates to simulate "no record".
        return dict(self._mapping.get(str(date), {}))


class _Handlers(DataUpdateSchedulerHandlersMixin):
    pass


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _task_context(task: DataUpdateTask) -> TaskContext:
    return TaskContext(task_id=task.task_id, metadata={"trace_id": task.task_id})


@pytest.fixture(autouse=True)
def _stub_post_stock_price_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **kwargs: {"status": "ready", "success": True},
    )
    # The snapshot hook has its own coverage. Stub dispatch here so its background
    # thread cannot write snapshot state or receipts into the shared checkout.
    monkeypatch.setattr(
        _Handlers,
        "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update",
        lambda self, *, task, today: {},
    )
    monkeypatch.setattr(
        _Handlers,
        "_refresh_trad_data_asset_index_after_stock_price_update",
        lambda self, task, today: task.metadata.update(
            {"trad_data_asset_index_refresh": {"status": "ok", "upserted_count": 0}}
        ),
        raising=False,
    )


def _make_task(*, mode: str, date: str) -> DataUpdateTask:
    return DataUpdateTask(
        task_id="t1",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={"download_mode": mode, "date": date},
    )


@pytest.mark.parametrize("failed", [False, True])
@pytest.mark.parametrize("force", [False, True])
def test_standalone_cyq_request_uses_real_service_without_daily_side_effects(
    monkeypatch: pytest.MonkeyPatch, failed: bool, force: bool,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as handlers_mod
    from zservices.data.data_download_web_service import DataDownloadWebService

    calls: list[dict[str, object]] = []
    converted: list[str] = []
    attempts: list[dict[str, object]] = []

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("standalone request invoked unrelated daily work")

    def snapshot(**kwargs: object) -> SimpleNamespace:
        calls.append(dict(kwargs))
        return SimpleNamespace(
            status=SimpleNamespace(value="failed" if failed else "completed"),
            error_message="provider unavailable" if failed else None,
            metadata={"record_count": 0},
        )

    def convert(data_type: DataType, *, trade_date: str, check_cancelled: Callable[[], None]) -> None:
        assert data_type == DataType.CYQ_PERF
        check_cancelled()
        converted.append(trade_date)

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    monkeypatch.setattr(svc, "calendar", _StubCalendar({"2026-08-25"}), raising=False)
    monkeypatch.setattr(svc, "status_manager", SimpleNamespace(
        start_daily_update=forbidden,
        record_download_attempt=lambda **kwargs: attempts.append(kwargs),
        update_daily_progress=forbidden,
        complete_daily_update=forbidden,
    ), raising=False)
    monkeypatch.setattr(svc, "facade", SimpleNamespace(service=SimpleNamespace(core=SimpleNamespace(
        download_date_snapshot=snapshot, convert_date_snapshot_to_symbol_store=convert,
    ))), raising=False)
    monkeypatch.setattr(svc, "_load_base_stock_pool_symbols", lambda: ["000498.SZ", "000538.SZ"])
    for name in (
        "_bootstrap_cyq_history_for_new_pool_symbols",
        "_run_unified_metadata_recent_consistency_check",
        "_refresh_trad_data_asset_index_for_trade_date",
    ):
        monkeypatch.setattr(svc, name, forbidden)
    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        forbidden,
    )
    for name in (
        "_run_auto_weekly_redownload_if_needed", "_run_previous_day_retry_if_needed",
        "_run_daily_snapshot_repairs", "_refresh_quarterly_snapshot_best_effort",
        "_refresh_stock_behavior_after_stock_price_update",
        "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update",
        "_refresh_trad_data_asset_index_after_stock_price_update",
    ):
        monkeypatch.setattr(_Handlers, name, forbidden)
    monkeypatch.setattr(handlers_mod, "_get_data_download_web_service", lambda: svc)
    task = _make_task(mode="daily", date="20260825")
    task.metadata.update({
        "request_id": "isolated_cyq", "data_types": ["cyq_perf"], "force_download": force,
    })
    for _ in range(2):
        if failed:
            with pytest.raises(RuntimeError, match="daily_data_collection_incomplete"):
                _Handlers()._handle_stock_price_update(task, _task_context(task))
        else:
            _Handlers()._handle_stock_price_update(task, _task_context(task))
    assert calls == [{
        "data_type": DataType.CYQ_PERF, "trade_date": "20260825", "force": force,
        "expected_symbols": ["000498.SZ", "000538.SZ"],
        "check_cancelled": task.check_timeout,
    }] * 2
    assert converted == ([] if failed else ["20260825"] * 2)
    assert [(row["date"], row["data_type"], row["status"]) for row in attempts] == [
        ("2026-08-25", DataType.CYQ_PERF, "failed" if failed else "success"),
    ] * 2
    for section in ("stock_daily_snapshot_gap_repair", "required_open_day_snapshot_gap_repair", "quarterly_refresh"):
        assert task.metadata[section] == {"status": "skipped", "reason": "standalone_targeted_request"}


def test_daily_stock_price_skips_non_trading_day(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    svc = _StubWebService(calendar=_StubCalendar(trading_days=set()), calls=calls)

    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)

    # status manager won't be used on non-trading day, but patch anyway for safety
    import zservices.data.download_status_manager as status_mod

    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-18")  # weekend (non-trading in stub)
    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert calls == []
    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("skipped") is True
    assert dc.get("reason") == "non_trading_day"
    assert dc.get("success") is True


def test_daily_stock_price_normalizes_compact_date_before_calendar_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    cal = _StubCalendar(trading_days={"2026-01-19"})
    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    import zservices.data.download_status_manager as status_mod

    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    task = _make_task(mode="daily", date="20260119")

    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert calls and calls[0]["date"] == "2026-01-19"
    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("date") == "2026-01-19"
    assert dc.get("skipped") is False


def test_incomplete_margin_exchange_failure_is_retryable() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import (
        _find_retryable_margin_failure,
    )

    result = {
        "results": [
            {
                "data_type": DataType.MARGIN.value,
                "status": "failed",
                "error": "incomplete exchange coverage for trade_date snapshot",
            }
        ]
    }

    failure = _find_retryable_margin_failure(result)

    assert failure is not None


@pytest.mark.parametrize(
    "error",
    [
        "permission denied for margin_detail",
        "provider API rate limit",
        "disk write failed",
    ],
)
def test_non_supplier_lag_margin_failure_remains_blocking(error: str) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import (
        _blocking_failed_rows,
    )

    rows = [
        {
            "data_type": DataType.MARGIN.value,
            "status": "failed",
            "error": error,
        }
    ]

    blocking = _blocking_failed_rows(
        rows,
        non_blocking_values={DataType.MARGIN.value},
    )

    assert blocking == rows


def test_daily_stock_price_retries_prev_trading_day_when_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    cal = _StubCalendar(trading_days={"2026-01-19", "2026-01-20"})
    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)

    import zservices.data.download_status_manager as status_mod

    monkeypatch.setattr(
        status_mod,
        "DownloadStatusManager",
        lambda: _StubStatusManager({"2026-01-19": {"failed_types": 1}}),
    )
    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {
            "status": "success",
            "summary": {
                "latest_expected_open_day": str(kwargs.get("end_day") or ""),
                "missing_required_latest_expected_total": 1,
                "datasets_missing_latest_expected": ["stock_daily_snapshot"],
            },
        },
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-20")
    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert [c["date"] for c in calls] == ["2026-01-19", "2026-01-20"]
    assert calls[0]["force"] is True
    assert calls[1]["force"] is False

    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("skipped") is False
    prev = _require_mapping(dc.get("prev_trading_day_retry"))
    assert prev.get("attempted") is True
    assert prev.get("date") == "2026-01-19"
    assert prev.get("previous_failed") is True


def test_daily_stock_price_retries_prev_running_day_without_failed_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    cal = _StubCalendar(trading_days={"2026-01-19", "2026-01-20"})
    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)

    import zservices.data.download_status_manager as status_mod

    monkeypatch.setattr(
        status_mod,
        "DownloadStatusManager",
        lambda: _StubStatusManager(
            {"2026-01-19": {"status": "running", "failed_types": 0}}
        ),
    )
    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {
            "status": "success",
            "summary": {
                "latest_expected_open_day": str(kwargs.get("end_day") or ""),
                "missing_required_latest_expected_total": 1,
                "datasets_missing_latest_expected": ["stock_daily_snapshot"],
            },
        },
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-20")
    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert [call["date"] for call in calls] == ["2026-01-19", "2026-01-20"]
    prev = _require_mapping(_require_mapping(task.metadata["data_collection"])["prev_trading_day_retry"])
    assert prev.get("attempted") is True
    assert prev.get("previous_failed") is True


def test_daily_stock_price_skips_prev_retry_when_raw_snapshot_complete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    cal = _StubCalendar(trading_days={"2026-01-19", "2026-01-20"})
    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)

    import zservices.data.download_status_manager as status_mod

    monkeypatch.setattr(
        status_mod,
        "DownloadStatusManager",
        lambda: _StubStatusManager({"2026-01-19": {"failed_types": 1}}),
    )
    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {
            "status": "success",
            "summary": {
                "latest_expected_open_day": "20260119",
                "missing_required_latest_expected_total": 0,
                "datasets_missing_latest_expected": [],
            },
        },
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-20")
    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert [c["date"] for c in calls] == ["2026-01-20"]
    assert calls[0]["force"] is False

    dc = _require_mapping(task.metadata.get("data_collection"))
    prev = _require_mapping(dc.get("prev_trading_day_retry"))
    assert prev.get("attempted") is False
    assert prev.get("date") == "2026-01-19"
    assert prev.get("previous_failed") is False
    assert prev.get("previous_failed_status_overridden_by_raw_coverage") is True
    raw_snapshot_coverage = _require_mapping(prev.get("raw_snapshot_coverage"))
    assert raw_snapshot_coverage.get("complete") is True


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

    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)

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
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {
            "status": "success",
            "summary": {
                "latest_expected_open_day": str(kwargs.get("end_day") or ""),
                "missing_required_latest_expected_total": 1,
                "datasets_missing_latest_expected": ["stock_daily_snapshot"],
            },
        },
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    task = _make_task(mode="daily", date="2026-01-20")
    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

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

    dc = _require_mapping(task.metadata.get("data_collection"))
    auto = _require_mapping(dc.get("auto_weekly_redownload"))
    assert auto.get("attempted") is True
    assert auto.get("reason") == "two_consecutive_incomplete_trading_days"
    prev = _require_mapping(dc.get("prev_trading_day_retry"))
    assert prev.get("skipped") is True


@pytest.mark.parametrize("auto_weekly", [False, True])
def test_daily_history_download_stops_at_scheduler_timeout(
    monkeypatch: pytest.MonkeyPatch, auto_weekly: bool,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as handlers_mod

    today = "2026-01-20"
    previous = "2026-01-19"
    second_previous = "2026-01-16"
    task = _make_task(mode="daily", date=today)
    reason = "scheduler_task_timeout:budget_exhausted"
    started: list[str] = []
    completed: list[str] = []
    previous_state = {"failed_types": 1}
    second_previous_state = {"failed_types": 1} if auto_weekly else {"status": "completed"}

    class _TimeoutWebService(_StubWebService):
        def download_single_day(
            self,
            *,
            date: str,
            data_types: list[Any] | None = None,
            force: bool = False,
            post_process_symbol: bool = True,
            check_cancelled: Callable[[], None] | None = None,
        ) -> dict[str, Any]:
            started.append(date)
            if len(started) == 1:
                task.error_message = reason
                task.metadata["scheduler_timeout"] = {"timed_out": True}
            if check_cancelled is not None:
                check_cancelled()
            completed.append(date)
            return {"status": "completed", "results": [{"status": "success"}]}

    svc = _TimeoutWebService(
        calendar=_StubCalendar({second_previous, previous, today}),
        calls=[],
    )
    monkeypatch.setattr(handlers_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(
        "zservices.data.download_status_manager.DownloadStatusManager",
        lambda: _StubStatusManager({previous: previous_state, second_previous: second_previous_state}),
    )
    monkeypatch.setattr(_Handlers, "_required_raw_snapshot_complete", lambda self, day: (False, {}))

    with pytest.raises(TimeoutError, match=reason):
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert started == [second_previous if auto_weekly else previous]
    assert completed == []
    assert task.error_message == reason


def test_weekly_redownload_preserves_explicit_data_type_subset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True)
    calls: list[dict[str, Any]] = []
    recent_days = {(date.today() - timedelta(days=offset)).isoformat() for offset in range(5)}
    svc = _StubWebService(calendar=_StubCalendar(recent_days), calls=calls)

    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    task = _make_task(mode="weekly_redownload", date=date.today().isoformat())
    task.metadata["data_types"] = [DataType.MARGIN.value]

    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert len(calls) == 5
    assert all(call["data_types"] == [DataType.MARGIN] for call in calls)
    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("success") is True
    assert dc.get("success_days") == 5


def test_weekly_redownload_partial_failure_fails_after_recording_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True)
    calls: list[dict[str, Any]] = []
    recent_days = sorted(
        (date.today() - timedelta(days=offset)).isoformat() for offset in range(5)
    )
    failed_day = recent_days[2]

    class _PartiallyFailingWebService(_StubWebService):
        def download_single_day(
            self,
            *,
            date: str,
            data_types: list[Any] | None = None,
            force: bool = False,
            post_process_symbol: bool = True,
            check_cancelled=None,
        ) -> dict[str, Any]:
            result = super().download_single_day(
                date=date,
                data_types=data_types,
                force=force,
                post_process_symbol=post_process_symbol,
                check_cancelled=check_cancelled,
            )
            if date == failed_day:
                result["results"] = [{"status": "failed"}]
            return result

    svc = _PartiallyFailingWebService(
        calendar=_StubCalendar(set(recent_days)),
        calls=calls,
    )
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    task = _make_task(mode="weekly_redownload", date=date.today().isoformat())
    task.metadata["data_types"] = [DataType.MARGIN.value]

    with pytest.raises(RuntimeError, match=f"weekly_redownload_incomplete.*{failed_day}"):
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("success") is False
    assert dc.get("success_days") == 4
    assert dc.get("total_days") == 5


@pytest.mark.parametrize("raw_data_types", [[], [""], "margin"])
def test_weekly_redownload_rejects_invalid_explicit_data_types_before_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raw_data_types: object,
) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[dict[str, Any]] = []
    svc = _StubWebService(calendar=_StubCalendar(set()), calls=calls)
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    task = _make_task(mode="weekly_redownload", date=date.today().isoformat())
    task.metadata["data_types"] = raw_data_types

    with pytest.raises(ValueError, match="data_types"):
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert calls == []


@pytest.mark.parametrize("mode", ["", "unknown", "daily_typo"])
def test_stock_price_handler_rejects_unknown_download_mode_before_service_resolution(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    service_resolved = False

    def _unexpected_service_resolution() -> object:
        nonlocal service_resolved
        service_resolved = True
        raise AssertionError("download service must not be resolved for an invalid mode")

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", _unexpected_service_resolution)
    task = _make_task(mode=mode, date=date.today().isoformat())

    with pytest.raises(ValueError, match="unsupported scheduler download_mode"):
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert service_resolved is False


@pytest.fixture
def margin_retry_clock(monkeypatch: pytest.MonkeyPatch) -> datetime:
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    before_publish = datetime(2026, 11, 25, 9, 30, tzinfo=timezone.utc)

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return before_publish.astimezone(tz) if tz is not None else before_publish.replace(tzinfo=None)

    monkeypatch.setattr(web_mod, "datetime", FixedDatetime)
    return before_publish


@pytest.mark.parametrize("additional_failure", [None, "adj_factor", "ths_daily"])
def test_daily_stock_price_margin_retry_is_independent_of_other_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    additional_failure: str | None,
    margin_retry_clock: datetime,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True, exist_ok=True)

    calls: list[dict[str, Any]] = []
    today = margin_retry_clock.date().isoformat()
    next_day = (margin_retry_clock.date() + timedelta(days=1)).isoformat()
    cal = _StubCalendar(trading_days={today, next_day})

    class _MarginOnlyFailWebService(_StubWebService):
        def download_single_day(
            self,
            *,
            date: str,
            data_types: list[Any] | None = None,
            force: bool = False,
            post_process_symbol: bool = True,
            check_cancelled=None,
        ) -> dict[str, Any]:
            if check_cancelled is not None:
                check_cancelled()
            self._calls.append(
                {
                    "date": str(date),
                    "force": bool(force),
                    "post_process_symbol": bool(post_process_symbol),
                    "data_types": data_types,
                }
            )
            return {
                "date": str(date),
                "status": "completed",
                "results": [
                    {
                        "data_type": "margin",
                        "status": "failed",
                        "error": "empty provider result",
                    }
                ] + (
                    [{"data_type": additional_failure, "status": "failed", "error": "provider failed"}]
                    if additional_failure is not None else []
                ),
            }

    svc = _MarginOnlyFailWebService(calendar=cal, calls=calls)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    submitted: list[dict[str, Any]] = []

    def _submit_margin_retry_request(**kwargs: Any) -> dict[str, str]:
        submitted.append(dict(kwargs))
        return {"request_id": "req_margin_retry_1"}

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        _submit_margin_retry_request,
    )
    monkeypatch.setattr(
        _Handlers,
        "_refresh_stock_behavior_after_stock_price_update",
        lambda self, task, today: None,
        raising=False,
    )
    monkeypatch.setattr(
        _Handlers,
        "_sync_trad_data_snapshot_after_stock_price_update",
        lambda self, task, today: None,
        raising=False,
    )

    task = _make_task(mode="daily", date=today)
    if additional_failure is None:
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))
    else:
        with pytest.raises(RuntimeError, match="daily_data_collection_incomplete"):
            _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert [c["date"] for c in calls] == [today]
    assert submitted and submitted[0]["payload"]["data_types"] == [DataType.MARGIN.value]
    assert submitted[0]["request_id"] == f"margin-retry-{today.replace('-', '')}-attempt-1"
    extra_metadata = submitted[0]["payload"]["extra_metadata"]
    assert extra_metadata["date"] == today
    assert extra_metadata["margin_retry_attempt"] == 1

    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("success") is (additional_failure is None)
    assert dc.get("blocking_failed_types") == ([] if additional_failure is None else [additional_failure])
    delayed = _require_mapping(dc.get("margin_delayed_retry"))
    assert delayed.get("scheduled") is True
    assert delayed.get("next_attempt") == 1
    assert delayed.get("schedule_strategy") == "next_trading_day_publish_window"
    assert delayed.get("schedule_timezone") == "Asia/Shanghai"
    assert str(delayed.get("not_before") or "").startswith(f"{next_day}T00:45:00Z")


def test_daily_stock_price_default_daily_excludes_index_minute_30m(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True, exist_ok=True)

    calls: list[dict[str, Any]] = []
    cal = _StubCalendar(trading_days={"2026-04-08"})

    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        _Handlers,
        "_refresh_stock_behavior_after_stock_price_update",
        lambda self, task, today: None,
        raising=False,
    )
    monkeypatch.setattr(
        _Handlers,
        "_sync_trad_data_snapshot_after_stock_price_update",
        lambda self, task, today: None,
        raising=False,
    )

    task = _make_task(mode="daily", date="2026-04-08")
    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("success") is True
    assert calls
    requested = calls[0].get("data_types")
    assert isinstance(requested, list)
    assert DataType.INDEX_MINUTE_30M not in requested
    assert dc.get("non_blocking_failed_types") == []


@pytest.mark.parametrize(
    ("failed_type", "targeted", "blocking"),
    [
        (DataType.ADJ_FACTOR, False, True),
        (DataType.DRAGON_TIGER_LIST, False, False),
        (DataType.DRAGON_TIGER_LIST, True, True),
    ],
)
def test_daily_stock_price_only_waives_optional_snapshot_failure_for_full_daily(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failed_type: DataType,
    targeted: bool,
    blocking: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True, exist_ok=True)

    calls: list[dict[str, Any]] = []
    cal = _StubCalendar(trading_days={"2026-04-08"})

    class _SnapshotFailWebService(_StubWebService):
        def download_single_day(
            self,
            *,
            date: str,
            data_types: list[Any] | None = None,
            force: bool = False,
            post_process_symbol: bool = True,
            check_cancelled=None,
        ) -> dict[str, Any]:
            if check_cancelled is not None:
                check_cancelled()
            self._calls.append(
                {
                    "date": str(date),
                    "force": bool(force),
                    "post_process_symbol": bool(post_process_symbol),
                    "data_types": data_types,
                }
            )
            return {
                "date": str(date),
                "status": "failed",
                "results": [
                    {
                        "data_type": failed_type.value,
                        "status": "failed",
                        "error": "provider failed",
                    }
                ],
            }

    svc = _SnapshotFailWebService(calendar=cal, calls=calls)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))

    task = _make_task(mode="daily", date="2026-04-08")
    if targeted:
        task.metadata["data_types"] = [failed_type.value]
    if blocking:
        with pytest.raises(RuntimeError, match="daily_data_collection_incomplete"):
            _Handlers()._handle_stock_price_update(task, context=_task_context(task))
    else:
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("success") is (not blocking)
    assert dc.get("non_blocking_failed_types") == ([] if blocking else [failed_type.value])
    assert dc.get("blocking_failed_types") == ([failed_type.value] if blocking else [])


@pytest.mark.parametrize("additional_failure", [None, "adj_factor"])
@pytest.mark.parametrize(
    ("margin_error", "retry_reason"),
    [("empty provider result", "empty_provider_result_followup"),
     ("margin_snapshot_trade_date_mismatch:20261123", "margin_snapshot_trade_date_mismatch_followup")],
)
def test_targeted_margin_retry_uses_selected_types_and_schedules_second_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    additional_failure: str | None,
    margin_error: str,
    retry_reason: str,
    margin_retry_clock: datetime,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True, exist_ok=True)

    calls: list[dict[str, Any]] = []
    today = margin_retry_clock.date().isoformat()
    next_day = (margin_retry_clock.date() + timedelta(days=1)).isoformat()
    cal = _StubCalendar(trading_days={today, next_day})

    class _MarginRetryWebService(_StubWebService):
        def download_single_day(
            self,
            *,
            date: str,
            data_types: list[Any] | None = None,
            force: bool = False,
            post_process_symbol: bool = True,
            post_process_daily: bool = True,
            check_cancelled=None,
        ) -> dict[str, Any]:
            if check_cancelled is not None:
                check_cancelled()
            self._calls.append(
                {
                    "date": str(date),
                    "force": bool(force),
                    "post_process_symbol": bool(post_process_symbol),
                    "data_types": data_types,
                }
            )
            return {
                "date": str(date),
                "status": "completed",
                "results": [
                    {
                        "data_type": "margin",
                        "status": "failed",
                        "error": margin_error,
                    }
                ],
            }

    svc = _MarginRetryWebService(calendar=cal, calls=calls)
    if additional_failure is not None:
        original_download = svc.download_single_day

        def _mixed_download(**kwargs: Any) -> dict[str, Any]:
            result = original_download(**kwargs)
            result["results"].append(
                {"data_type": additional_failure, "status": "failed", "error": "provider failed"}
            )
            return result

        monkeypatch.setattr(svc, "download_single_day", _mixed_download)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    submitted: list[dict[str, Any]] = []

    def _submit_margin_retry_request(**kwargs: Any) -> dict[str, str]:
        submitted.append(dict(kwargs))
        return {"request_id": "req_margin_retry_2"}

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        _submit_margin_retry_request,
    )

    task = DataUpdateTask(
        task_id="t_margin_retry",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={
            "download_mode": "daily",
            "date": today,
            "data_types": [DataType.MARGIN.value] + ([additional_failure] if additional_failure else []),
            "margin_retry_attempt": 1,
            "request_id": f"margin-retry-{today.replace('-', '')}-attempt-1",
        },
    )
    if additional_failure is None:
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))
    else:
        with pytest.raises(RuntimeError, match="daily_data_collection_incomplete"):
            _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert len(calls) == 1
    assert calls[0]["data_types"] == (
        [DataType.MARGIN] + ([DataType.ADJ_FACTOR] if additional_failure else [])
    )
    assert submitted and submitted[0]["payload"]["extra_metadata"]["margin_retry_attempt"] == 2
    assert submitted[0]["payload"]["extra_metadata"]["margin_retry_reason"] == retry_reason
    assert submitted[0]["request_id"] == f"margin-retry-{today.replace('-', '')}-attempt-2"

    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("targeted_daily_retry") is True
    assert dc.get("success") is False
    assert dc.get("blocking_failed_types") == ["margin"] + ([additional_failure] if additional_failure else [])
    delayed = _require_mapping(dc.get("margin_delayed_retry"))
    assert delayed.get("scheduled") is True
    assert delayed.get("next_attempt") == 2
    assert delayed.get("schedule_strategy") == "publish_window_followup"
    assert delayed.get("schedule_timezone") == "Asia/Shanghai"
    assert str(delayed.get("not_before") or "").startswith(f"{next_day}T01:45:00Z")


def test_margin_retry_does_not_guess_natural_day_when_calendar_has_no_next_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True, exist_ok=True)

    calls: list[dict[str, Any]] = []
    today = date.today().isoformat()
    cal = _StubCalendar(trading_days={today})

    class _MarginRetryWebService(_StubWebService):
        def download_single_day(
            self,
            *,
            date: str,
            data_types: list[Any] | None = None,
            force: bool = False,
            post_process_symbol: bool = True,
            check_cancelled=None,
        ) -> dict[str, Any]:
            if check_cancelled is not None:
                check_cancelled()
            self._calls.append(
                {
                    "date": str(date),
                    "force": bool(force),
                    "post_process_symbol": bool(post_process_symbol),
                    "data_types": data_types,
                }
            )
            return {
                "date": str(date),
                "status": "completed",
                "results": [
                    {
                        "data_type": "margin",
                        "status": "failed",
                        "error": "empty provider result",
                    }
                ],
            }

    svc = _MarginRetryWebService(calendar=cal, calls=calls)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    submitted: list[dict[str, Any]] = []
    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        lambda **kwargs: submitted.append(dict(kwargs)),
    )

    task = DataUpdateTask(
        task_id="t_margin_retry_calendar_unavailable",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={
            "download_mode": "daily",
            "date": today,
            "data_types": [DataType.MARGIN.value],
            "margin_retry_attempt": 1,
        },
    )
    with pytest.raises(RuntimeError, match="daily_data_collection_incomplete"):
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert len(calls) == 1
    assert submitted == []
    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("success") is False
    delayed = _require_mapping(dc.get("margin_delayed_retry"))
    assert delayed.get("scheduled") is False
    assert delayed.get("reason") == "trading_calendar_unavailable"
    assert delayed.get("schedule_strategy") == "trading_calendar_unavailable"


def test_margin_retry_duplicate_request_is_reported_as_already_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    today = date.today().isoformat()
    next_day = (date.today() + timedelta(days=1)).isoformat()
    svc = _StubWebService(calendar=_StubCalendar(trading_days={today, next_day}), calls=[])

    def _already_submitted(**kwargs: Any) -> dict[str, str]:
        assert kwargs["request_id"] == f"margin-retry-{today.replace('-', '')}-attempt-1"
        raise FileExistsError("request already exists")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        _already_submitted,
    )
    result = _Handlers()._schedule_margin_retry_request(
        task=_make_task(mode="daily", date=today),
        svc=svc,
        trade_date=today,
        next_attempt=1,
        reason="empty_provider_result_initial",
        trace_id="trace-1",
    )

    assert result["scheduled"] is True
    assert result["status"] == "already_pending"
    assert result["request_id"] == f"margin-retry-{today.replace('-', '')}-attempt-1"


@pytest.mark.parametrize(
    ("targeted", "task_date", "quarterly_overrides", "expected_calls"),
    [
        (True, "2026-04-08", {}, 0),
        (True, "20260408", {"error": ""}, 0),
        (False, "2026-04-08", {}, 1),
        (True, "2026-04-08", None, 1),
        (True, "2026-04-08", {"status": "failed"}, 1),
        (True, "2026-04-08", {"error": "provider unavailable"}, 1),
        (True, "2026-04-08", {"period": "20251231"}, 1),
        (True, "2026-04-08", {"data_type": "stock"}, 1),
        (True, "2026-04-07", {}, 1),
        (True, None, {}, 1),
    ],
    ids=[
        "completed-same-day",
        "compact-date-empty-error",
        "ordinary-daily",
        "first-attempt",
        "failed",
        "completed-with-error",
        "old-period",
        "wrong-data-type",
        "different-day",
        "missing-date",
    ],
)
def test_quarterly_refresh_reuses_only_completed_same_task_retry(
    targeted: bool,
    task_date: str | None,
    quarterly_overrides: dict[str, object] | None,
    expected_calls: int,
) -> None:
    calls: list[dict[str, object]] = []

    def download_period_snapshot(**kwargs: object) -> SimpleNamespace:
        calls.append(kwargs)
        return SimpleNamespace(status=SimpleNamespace(value="completed"), error_message=None)

    svc = SimpleNamespace(
        facade=SimpleNamespace(
            service=SimpleNamespace(core=SimpleNamespace(download_period_snapshot=download_period_snapshot))
        ),
    )
    task = DataUpdateTask(task_id="quarterly_retry", task_type=DataUpdateTaskType.STOCK_PRICE)
    if task_date is not None:
        task.metadata["date"] = task_date
    previous: dict[str, object] = {
        "data_type": "fina_indicator",
        "period": "20260331",
        "status": "completed",
        "error": None,
        "source_marker": "original-completion",
    }
    if quarterly_overrides is not None:
        previous.update(quarterly_overrides)
        task.metadata["quarterly_refresh"] = dict(previous)
    existing = task.metadata.get("quarterly_refresh")

    _Handlers()._refresh_quarterly_snapshot_best_effort(
        task=task,
        svc=svc,
        today="2026-04-08",
        targeted_daily_retry=targeted,
        selected_daily_type_values={DataType.CYQ_PERF.value},
    )

    assert len(calls) == expected_calls
    if expected_calls == 0:
        assert task.metadata["quarterly_refresh"] is existing
        assert task.metadata["quarterly_refresh"] == previous
    else:
        assert calls == [{"data_type": DataType.FINA_INDICATOR, "period": "20260331", "force": False}]


@pytest.mark.parametrize(
    "origin",
    ["workflow", "full_request_retry", "old_full_request_retry", "old_retry_matching_new_default", "legacy"],
)
def test_targeted_non_margin_retry_runs_required_post_processing(
    monkeypatch: pytest.MonkeyPatch,
    origin: str,
) -> None:
    calls: list[dict[str, Any]] = []
    today = "2026-04-08"
    svc = _StubWebService(calendar=_StubCalendar(trading_days={today}), calls=calls)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))

    repair_calls: list[set[str]] = []
    behavior_calls: list[str] = []
    index_calls: list[str] = []
    monkeypatch.setattr(
        _Handlers,
        "_run_daily_snapshot_repairs",
        lambda self, **kwargs: repair_calls.append(set(kwargs["selected_daily_type_values"]))
        or True,
        raising=False,
    )
    quarterly_calls: list[dict[str, object]] = []

    def download_period_snapshot(**kwargs: object) -> SimpleNamespace:
        quarterly_calls.append(kwargs)
        return SimpleNamespace(status=SimpleNamespace(value="completed"), error_message=None)

    monkeypatch.setattr(
        svc,
        "facade",
        SimpleNamespace(service=SimpleNamespace(core=SimpleNamespace(download_period_snapshot=download_period_snapshot))),
        raising=False,
    )
    monkeypatch.setattr(
        _Handlers,
        "_refresh_stock_behavior_after_stock_price_update",
        lambda self, task, today: behavior_calls.append(str(today)),
        raising=False,
    )
    monkeypatch.setattr(
        _Handlers,
        "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update",
        lambda self, task, today: None,
        raising=False,
    )
    monkeypatch.setattr(
        _Handlers,
        "_refresh_trad_data_asset_index_after_stock_price_update",
        lambda self, task, today: index_calls.append(str(today)),
        raising=False,
    )

    task = DataUpdateTask(
        task_id="t_targeted_cyq",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={
            "request_id": "daily_request",
            "download_mode": "daily",
            "date": today,
            "data_types": [DataType.CYQ_PERF.value],
        },
    )
    expected_retry_types = {DataType.CYQ_PERF.value}
    if origin == "workflow":
        task.metadata["workflow_id"] = "daily_workflow_20260408"
    elif origin == "old_retry_matching_new_default":
        from config.data_download_config import DAILY_UPDATE_DATA_TYPES
        from zservices.jobs.data_update_scheduler.runner import _prepare_reliable_daily_retry_scope

        failed_types = [data_type.value for data_type in DAILY_UPDATE_DATA_TYPES]
        original_types = [*failed_types, DataType.STOCK_TECHNICAL.value]
        task.error_message = "daily_data_collection_incomplete: date=2026-04-08"
        task.metadata["data_types"] = original_types
        task.metadata["data_collection"] = {
            "success": False,
            "selected_data_types": original_types,
            "blocking_failed_types": failed_types,
        }
        assert _prepare_reliable_daily_retry_scope(task) == failed_types
        expected_retry_types = set(failed_types)
    elif origin in {"full_request_retry", "old_full_request_retry"}:
        from config.data_download_config import DAILY_UPDATE_DATA_TYPES

        original_types = [data_type.value for data_type in DAILY_UPDATE_DATA_TYPES]
        if origin == "old_full_request_retry":
            original_types.insert(2, DataType.STOCK_TECHNICAL.value)
        task.metadata["data_collection"] = {"retry_original_data_types": original_types}
    else:
        task.metadata.pop("request_id")
    for _ in range(2):
        context = _task_context(task)
        _Handlers()._handle_stock_price_update(task, context=context)
        post_success = context.metadata.get("stock_price_post_success")
        assert callable(post_success)
        post_success()
        if _ == 0:
            original_quarterly_result = dict(_require_mapping(task.metadata.get("quarterly_refresh")))

    assert quarterly_calls == [{"data_type": DataType.FINA_INDICATOR, "period": "20260331", "force": False}]
    assert task.metadata["quarterly_refresh"] == original_quarterly_result
    assert len(calls) == 2
    assert repair_calls == [expected_retry_types] * 2
    expected_original_types = task.metadata.get("data_collection", {}).get("retry_original_data_types")
    if expected_original_types:
        assert all(call["retry_original_data_types"] == [DataType(kind) for kind in expected_original_types] for call in calls)
    else:
        assert all("retry_original_data_types" not in call for call in calls)
    assert behavior_calls == [today, today]
    assert index_calls == [today, today]
    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("targeted_daily_retry") is True
    assert _require_mapping(dc.get("prev_trading_day_retry")).get("reason") == "targeted_daily_retry"
    assert dc.get("success") is True


def test_quarterly_repair_conflict_is_not_automatically_retried() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import (
        DataUpdateSchedulerHandlersMixin,
    )

    task = DataUpdateTask(
        task_id="t_quarterly_conflict",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={"period": "20260930"},
        max_retries=5,
    )
    result = SimpleNamespace(
        status=SimpleNamespace(value="failed"),
        error_message="fina_indicator_conflicting_disclosure_identity",
        metadata={"response_conflicting_identity_count": 34},
    )
    svc = SimpleNamespace(
        facade=SimpleNamespace(
            service=SimpleNamespace(core=SimpleNamespace(repair_period_snapshot=lambda **_: result))
        )
    )

    with pytest.raises(RuntimeError, match="fina_indicator_conflicting_disclosure_identity"):
        DataUpdateSchedulerHandlersMixin()._handle_quarterly_repair_mode(
            task=task,
            svc=svc,
            mode="quarterly_repair",
        )

    repair = _require_mapping(task.metadata.get("quarterly_repair"))
    assert task.max_retries == 0
    assert repair["retryable"] is False
    assert repair["retry_blocked_reason"] == "deterministic_provider_response_conflict"


def test_targeted_margin_repair_can_force_replace_partial_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "trad_data" / "unified" / "raw").mkdir(parents=True, exist_ok=True)

    calls: list[dict[str, Any]] = []
    today = "2026-04-08"
    cal = _StubCalendar(trading_days={today})
    svc = _StubWebService(calendar=cal, calls=calls)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        _Handlers,
        "_refresh_stock_behavior_after_stock_price_update",
        lambda self, task, today: None,
        raising=False,
    )
    monkeypatch.setattr(
        _Handlers,
        "_sync_trad_data_snapshot_after_stock_price_update",
        lambda self, task, today: None,
        raising=False,
    )

    task = DataUpdateTask(
        task_id="t_margin_force",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.NORMAL,
        metadata={
            "download_mode": "daily",
            "date": today,
            "data_types": [DataType.MARGIN.value],
            "force_download": True,
        },
    )
    _Handlers()._handle_stock_price_update(task, context=_task_context(task))

    assert calls and calls[0]["force"] is True
    dc = _require_mapping(task.metadata.get("data_collection"))
    assert dc.get("force_download") is True


def test_daily_stock_price_rejects_read_only_write_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "trad_data" / "unified" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    calls: list[dict[str, Any]] = []
    svc = _StubWebService(calendar=_StubCalendar({"2026-04-08"}), calls=calls)

    import zservices.data.download_status_manager as status_mod
    import zservices.jobs.data_update_scheduler.scheduler_handlers_mixin as web_mod

    monkeypatch.setattr(web_mod, "_get_data_download_web_service", lambda: svc)
    monkeypatch.setattr(status_mod, "DownloadStatusManager", lambda: _StubStatusManager({}))
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin.os.access",
        lambda path, mode: False,
    )

    task = _make_task(mode="daily", date="2026-04-08")
    with pytest.raises(RuntimeError, match="writable_scheduler_container"):
        _Handlers()._handle_stock_price_update(task, context=_task_context(task))
    assert calls == []
