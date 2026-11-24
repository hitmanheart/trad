"""
文件路径：tests/unit/tools/test_run_ai_data_health_check.py
文件名：test_run_ai_data_health_check.py
文件职责：锁定 AI 数据健康检查的模式、并发 deferred 与边界行为。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

import tools.run_ai_data_health_check as health


def test_run_defers_when_health_check_lock_is_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "try_acquire_process_lock", lambda *, path: None)

    result = health.run(mode="daily", end_day="2026-08-28", max_repair_days=5, dry_run=False)

    assert result["status"] == "deferred"
    assert result["reason"] == "health_check_already_running"
    assert result["end_day"] == "20260828"


def test_run_rejects_invalid_mode() -> None:
    with pytest.raises(ValueError, match="invalid_mode"):
        health.run(mode="monthly", end_day="2026-08-28", max_repair_days=5, dry_run=True)


def test_shutdown_health_check_services_stops_process_local_retry_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class FakeManager:
        def stop_auto_retry(self) -> None:
            calls.append("stopped")

    class FakeFactory:
        def get_existing_stock_pool_manager(self) -> FakeManager:
            return FakeManager()

    monkeypatch.setattr(
        "trad_data.stock_pool_factory.get_stock_pool_manager_factory",
        lambda: FakeFactory(),
    )

    health._shutdown_health_check_services()

    assert calls == ["stopped"]


def test_margin_coverage_issues_reads_per_day_exchange_status() -> None:
    audit = {
        "datasets": [
            {
                "key": "margin_detail_snapshot",
                "trailing_coverage_status": {
                    "20260827": "complete",
                    "20260828": "partial",
                },
            }
        ]
    }

    assert health._margin_coverage_issues(audit) == ["20260828"]


def test_margin_coverage_issues_does_not_return_days_after_audit_cutoff() -> None:
    audit = {
        "datasets": [
            {
                "key": "margin_detail_snapshot",
                "trailing_coverage_status": {
                    "20260828": "partial",
                    "20260831": "partial",
                },
            }
        ]
    }

    assert health._margin_coverage_issues(audit, end_day="20260830") == ["20260828"]


def test_margin_coverage_issues_can_defer_unpublished_current_day() -> None:
    audit = {
        "datasets": [
            {
                "key": "margin_detail_snapshot",
                "trailing_coverage_status": {
                    "20260907": "complete",
                    "20260908": "partial",
                },
            }
        ]
    }

    assert health._margin_coverage_issues(
        audit,
        end_day="20260908",
        exclude_days={"20260908"},
    ) == []


def test_deferred_margin_days_is_mode_independent() -> None:
    assert health._deferred_margin_days(
        resolved_end_day="20260922",
        current_local_day="20260922",
    ) == {"20260922"}


def test_deferred_margin_days_does_not_report_nontrading_current_day() -> None:
    class FakeCalendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            assert (start_date, end_date) == ("2026-09-25", "2026-09-25")
            return []

    class FakeService:
        calendar = FakeCalendar()

    assert health._deferred_margin_days(
        resolved_end_day="20260925",
        current_local_day="20260925",
        service=FakeService(),
    ) == set()
    assert health._deferred_margin_days(
        resolved_end_day="20260925",
        current_local_day="20260926",
        service=FakeService(),
    ) == set()


def test_deferred_margin_days_waits_for_previous_session_publish_window() -> None:
    class FakeCalendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            if end_date == "2026-09-22":
                return ["2026-09-22"]
            assert (start_date, end_date) == ("2026-09-22", "2026-10-02")
            return ["2026-09-22", "2026-09-23"]

    class FakeService:
        calendar = FakeCalendar()

    assert health._deferred_margin_days(
        resolved_end_day="20260922",
        current_local_day="20260923",
        service=FakeService(),
        now_utc=datetime(2026, 9, 22, 21, 0, tzinfo=timezone.utc),
    ) == {"20260922"}

    assert health._deferred_margin_days(
        resolved_end_day="20260922",
        current_local_day="20260923",
        service=FakeService(),
        now_utc=datetime(2026, 9, 23, 1, 0, tzinfo=timezone.utc),
    ) == set()


def test_latest_calendar_day_uses_previous_session_before_evening_publish_window(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    calendar.parent.mkdir(parents=True)
    calendar.write_text("2026-08-28,1\n2026-08-31,1\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    early = health._latest_calendar_day(now=datetime(2026, 8, 31, 2, 0).astimezone())
    evening = health._latest_calendar_day(now=datetime(2026, 8, 31, 20, 30).astimezone())

    assert early == "20260828"
    assert evening == "20260831"


def test_margin_coverage_issues_uses_legacy_latest_fields() -> None:
    audit = {
        "datasets": [
            {
                "key": "margin_detail_snapshot",
                "missing_latest_expected_open_day": True,
                "latest_expected_open_day": "20260828",
            }
        ]
    }

    assert health._margin_coverage_issues(audit) == ["20260828"]


def test_submit_margin_repairs_uses_scheduler_inbox_and_iso_date(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    submitted: list[dict[str, object]] = []

    from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths

    isolated_paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.TaskRequestPaths.default",
        classmethod(lambda cls: isolated_paths),
    )

    def fake_submit(**kwargs: object) -> dict[str, object]:
        submitted.append(dict(kwargs))
        return {"payload_hash": "hash"}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        fake_submit,
    )
    monkeypatch.setattr(
        health,
        "_resolve_health_request_id",
        lambda base_request_id: (base_request_id, "available"),
    )

    result = health._submit_margin_repairs(mode="daily", days=["20260828"])

    assert result["status"] == "submitted"
    assert submitted[0]["request_id"] == "ai-data-health-daily-margin-20260828-force"
    payload = submitted[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["date"] == "2026-08-28"
    assert payload["extra_metadata"]["force_download"] is True


def test_submit_margin_repairs_defers_until_existing_margin_publish_window(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    submitted: list[dict[str, object]] = []

    from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths

    class FakeCalendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            assert start_date == "2026-09-18"
            assert end_date == "2026-09-28"
            return ["2026-09-18", "2026-09-21"]

    class FakeService:
        calendar = FakeCalendar()

    isolated_paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.TaskRequestPaths.default",
        classmethod(lambda cls: isolated_paths),
    )

    def fake_submit(**kwargs: object) -> dict[str, object]:
        submitted.append(dict(kwargs))
        return {"payload_hash": "hash"}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        fake_submit,
    )
    monkeypatch.setattr(health, "_health_request_already_terminal", lambda request_id: False)

    result = health._submit_margin_repairs(
        mode="weekly",
        days=["20260918"],
        service=FakeService(),
        now_utc=datetime(2026, 9, 18, 19, 0, tzinfo=timezone.utc),
    )

    assert result["status"] == "submitted"
    assert submitted[0]["not_before"] == "2026-09-21T00:45:00Z"


def test_margin_repair_runs_immediately_after_publish_window() -> None:
    class FakeCalendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            return ["2026-09-18", "2026-09-21"]

    class FakeService:
        calendar = FakeCalendar()

    assert health._margin_repair_not_before(
        service=FakeService(),
        day="20260918",
        now_utc=datetime(2026, 9, 21, 1, 0, tzinfo=timezone.utc),
    ) is None


def test_margin_repair_does_not_guess_natural_day_when_calendar_is_unavailable() -> None:
    class EmptyCalendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            _ = (start_date, end_date)
            return []

    class FakeService:
        calendar = EmptyCalendar()

    with pytest.raises(
        ValueError,
        match="margin_publish_window_unavailable:trading_calendar",
    ):
        health._margin_repair_not_before(
            service=FakeService(),
            day="20260918",
            now_utc=datetime(2026, 9, 18, 19, 0, tzinfo=timezone.utc),
        )


def test_submit_margin_repairs_skips_same_day_pending_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths

    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    paths.inbox_dir.mkdir(parents=True)
    (paths.inbox_dir / "scheduler-retry.json").write_text(
        '{"request_type":"data_download","payload":{"download_mode":"daily",'
        '"data_types":["margin"],"extra_metadata":{"date":"2026-08-28"}}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.TaskRequestPaths.default",
        classmethod(lambda cls: paths),
    )

    def unexpected_submit(**kwargs: object) -> dict[str, object]:
        raise AssertionError(f"unexpected duplicate request: {kwargs}")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        unexpected_submit,
    )

    result = health._submit_margin_repairs(mode="daily", days=["20260828"])

    assert result["status"] == "already_pending"
    assert result["requests"] == [
        {"request_id": "scheduler-retry", "status": "already_pending", "day": "20260828"}
    ]


def test_fina_indicator_repair_period_only_returns_due_quarter() -> None:
    assert health._fina_indicator_repair_period(
        {"period_based": {"fina_indicator": {"status": "partial", "expected_period": "20260331"}}}
    ) == "20260331"
    assert health._fina_indicator_repair_period(
        {"period_based": {"fina_indicator": {"status": "ready", "expected_period": "20260331"}}}
    ) is None


def test_health_request_terminal_guard_reads_receipt(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths

    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    paths.receipts_dir.mkdir(parents=True)
    (paths.receipts_dir / "health-id.json").write_text(
        '{"status":"skipped","request_id":"health-id"}\n', encoding="utf-8"
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.TaskRequestPaths.default",
        classmethod(lambda cls: paths),
    )

    assert health._health_request_already_terminal("health-id") is True
    assert health._health_request_already_terminal("other-id") is False


def test_health_request_accepted_receipt_is_not_terminal(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths

    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    paths.receipts_dir.mkdir(parents=True)
    (paths.receipts_dir / "health-id.json").write_text(
        '{"status":"accepted","request_id":"health-id","created_task_ids":["task-1"]}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.TaskRequestPaths.default",
        classmethod(lambda cls: paths),
    )

    assert health._health_request_already_terminal("health-id") is False


def test_health_request_failure_advances_to_bounded_retry2(monkeypatch: pytest.MonkeyPatch) -> None:
    statuses = {
        "health-id": {"terminal": True, "tasks": [{"status": "failed"}]},
    }
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.get_task_request_execution_status",
        lambda *, request_id, paths: statuses.get(request_id),
    )

    request_id, status = health._resolve_health_request_id("health-id")

    assert request_id == "health-id-retry2"
    assert status == "available"


def test_health_request_stops_after_retry3_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    statuses = {
        request_id: {"terminal": True, "tasks": [{"status": "failed"}]}
        for request_id in ("health-id", "health-id-retry2", "health-id-retry3")
    }
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.get_task_request_execution_status",
        lambda *, request_id, paths: statuses.get(request_id),
    )

    request_id, status = health._resolve_health_request_id("health-id")

    assert request_id is None
    assert status == "retry_limit_reached"


@pytest.mark.parametrize("non_retryable", [True, False])
def test_quarterly_health_repair_respects_scheduler_retryability(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, non_retryable: bool
) -> None:
    from zservices.jobs.data_update_scheduler import task_request_inbox as inbox

    monkeypatch.chdir(tmp_path)
    paths = inbox.TaskRequestPaths(base_dir=tmp_path / "requests")
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    paths.receipts_dir.mkdir(parents=True)
    monkeypatch.setattr(inbox.TaskRequestPaths, "default", classmethod(lambda cls: paths))
    monkeypatch.setattr(inbox, "_resolve_task_history_dir", lambda: history_dir)
    base_id = "ai-data-health-weekly-fina-indicator-20260930-repair"
    (paths.receipts_dir / f"{base_id}.json").write_text(
        json.dumps({"request_id": base_id, "status": "accepted", "created_task_ids": ["quarterly-task"]}),
        encoding="utf-8",
    )
    quarterly_result: dict[str, object] = {"status": "failed"}
    if non_retryable:
        quarterly_result["retryable"] = False
    history_path = history_dir / "quarterly-task.json"
    history_path.write_text(
        json.dumps({"status": "failed", "metadata": {"quarterly_repair": quarterly_result}}),
        encoding="utf-8",
    )
    original_history = history_path.read_bytes()

    result = health._submit_fina_indicator_repair(mode="weekly", period="20260930")

    retry_path = paths.inbox_dir / f"{base_id}-retry2.json"
    if non_retryable:
        assert result["status"] == "already_terminal"
        assert not retry_path.exists()
    else:
        assert result["status"] == "submitted"
        assert result["request_id"] == f"{base_id}-retry2"
        assert retry_path.is_file()
    assert history_path.read_bytes() == original_history


def test_fina_indicator_repair_uses_bounded_retry_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    submitted: list[dict[str, object]] = []
    monkeypatch.setattr(
        health,
        "_resolve_health_request_id",
        lambda base_request_id: (f"{base_request_id}-retry2", "available"),
    )
    def _submit_stub(**kwargs: object) -> dict[str, str]:
        submitted.append(kwargs)
        return {"payload_hash": "hash"}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        _submit_stub,
    )

    result = health._submit_fina_indicator_repair(mode="weekly", period="20260630")

    assert result["status"] == "submitted"
    assert result["request_id"] == (
        "ai-data-health-weekly-fina-indicator-20260630-repair-retry2"
    )
    payload = submitted[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["extra_metadata"]["health_request_attempt"] == 2


@pytest.mark.parametrize(
    ("missing", "expected_status", "expected_exit_code"),
    [
        (None, "failed", 2),
        (2, "partial", 0),
        (0, "success", 0),
    ],
)
def test_health_command_reports_required_repair_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    missing: int | None,
    expected_status: str,
    expected_exit_code: int,
) -> None:
    from types import SimpleNamespace

    receipt = tmp_path / "data_health_last.json"
    monkeypatch.setattr(health, "RECEIPT_PATH", receipt)
    monkeypatch.setattr(health, "try_acquire_process_lock", lambda *, path: SimpleNamespace(release=lambda: None))
    monkeypatch.setattr("bootstrap_app_services.register_di_lifecycle_services", lambda _container: None)
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {"status": "success", "summary": {"missing_required_total": missing, "missing_required_tail5_total": missing}},
    )
    monkeypatch.setattr(
        "zservices.data.data_download_web_service.get_web_service",
        lambda: SimpleNamespace(),
    )
    monkeypatch.setattr(health, "_active_download_status", lambda service: {"has_active_download": False})
    monkeypatch.setattr(health, "_deferred_margin_days", lambda **kwargs: set())
    monkeypatch.setattr(health, "_shutdown_health_check_services", lambda: None)
    monkeypatch.setattr(sys, "argv", ["run_ai_data_health_check.py", "--end-day", "20261120"])

    monkeypatch.setattr(
        health,
        "_submit_required_snapshot_repair",
        lambda *, allow_initial=True, **_: {"status": "submitted" if allow_initial else "not_needed"},
    )

    exit_code = health.main()
    stdout = json.loads(capsys.readouterr().out)
    saved = json.loads(receipt.read_text(encoding="utf-8"))

    assert saved == stdout
    assert saved["repair"]["status"] == {None: "failed", 0: "not_needed", 2: "submitted"}[missing]
    assert (saved["status"], exit_code) == (expected_status, expected_exit_code)


@pytest.mark.parametrize(
    ("active_states", "reason"),
    [
        ([False, True], "formal_download_active"),
        ([False, None], "formal_download_status_unavailable"),
        ([None], "formal_download_status_unavailable"),
    ],
)
def test_health_defers_direct_repair_without_current_idle_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    active_states: list[bool | None],
    reason: str,
) -> None:
    from types import SimpleNamespace

    calls: list[str] = []
    states = iter(active_states)

    def active_status(service: object) -> dict[str, object]:
        calls.append("active_status")
        return {"has_active_download": next(states)}

    def audit(**kwargs: object) -> dict[str, object]:
        calls.append("audit")
        return {"status": "success"}

    def unexpected_repair(**kwargs: object) -> dict[str, object]:
        pytest.fail("direct repair requires current idle evidence")

    monkeypatch.setattr(health, "RECEIPT_PATH", tmp_path / "data_health_last.json")
    monkeypatch.setattr(health, "try_acquire_process_lock", lambda *, path: SimpleNamespace(release=lambda: None))
    monkeypatch.setattr("bootstrap_app_services.register_di_lifecycle_services", lambda _container: None)
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    monkeypatch.setattr(
        "zservices.data.data_download_web_service.get_web_service",
        lambda: SimpleNamespace(repair_recent_required_open_day_snapshot_gaps=unexpected_repair),
    )
    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report", audit
    )
    monkeypatch.setattr(health, "_active_download_status", active_status)
    monkeypatch.setattr(health, "_deferred_margin_days", lambda **kwargs: set())
    monkeypatch.setattr(health, "_shutdown_health_check_services", lambda: None)

    result = health.run(mode="daily", end_day="20261120", max_repair_days=3, dry_run=False)

    assert result["status"] == "deferred"
    assert result["repair"] == {"status": "deferred", "reason": reason}
    assert calls == ["active_status", "audit"] + ["active_status"] * (len(active_states) - 1)


def test_dry_run_does_not_write_operational_audit_or_receipt(monkeypatch: pytest.MonkeyPatch) -> None:
    audit_calls: list[bool] = []
    receipt_calls: list[object] = []

    class FakeDownloadService:
        def get_active_data_download_runtime_status(self) -> dict[str, object]:
            return {"status": "idle", "has_active_download": False}

    class FakeLock:
        def release(self) -> None:
            return None

    def fake_audit(**kwargs: object) -> dict[str, object]:
        audit_calls.append(bool(kwargs.get("write")))
        return {"summary": {}, "period_based": {}, "registered_data_types": {}, "datasets": []}

    monkeypatch.setattr(health, "_write_json", lambda path, payload: receipt_calls.append(payload))
    monkeypatch.setattr("zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report", fake_audit)
    monkeypatch.setattr(
        "zservices.data.data_download_web_service.get_web_service",
        lambda: FakeDownloadService(),
    )
    monkeypatch.setattr("bootstrap_app_services.register_di_lifecycle_services", lambda _container: None)
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    monkeypatch.setattr(health, "try_acquire_process_lock", lambda *, path: FakeLock())

    result = health.run(mode="daily", end_day="2026-08-28", max_repair_days=5, dry_run=True)

    assert result["status"] == "audited"
    assert audit_calls == [False]
    assert receipt_calls == []


@pytest.mark.parametrize("mode", ["daily", "weekly"])
def test_dry_run_real_audit_has_no_operational_side_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("dry-run must not initialize or mutate operational services")

    monkeypatch.setattr("zservices.data.data_download_web_service.get_web_service", forbidden)
    monkeypatch.setattr("bootstrap_app_services.register_di_lifecycle_services", forbidden)
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", forbidden)
    monkeypatch.setattr(health, "try_acquire_process_lock", forbidden)
    monkeypatch.setattr(health, "_shutdown_health_check_services", forbidden)
    monkeypatch.setattr(health, "_write_json", forbidden)
    monkeypatch.setattr(health, "_deferred_margin_days", forbidden)
    monkeypatch.setattr(health, "_submit_margin_repairs", forbidden)
    monkeypatch.setattr(health, "_submit_fina_indicator_repair", forbidden)
    calendar = tmp_path / "trad_data/unified/trading_calendar.csv"
    calendar.parent.mkdir(parents=True)
    calendar.write_text("cal_date,is_open\n20260828,1\n", encoding="utf-8")
    receipt = tmp_path / health.RECEIPT_PATH
    receipt.parent.mkdir(parents=True)
    receipt.write_text('{"status":"previous"}', encoding="utf-8")
    before = {str(path.relative_to(tmp_path)): path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    monkeypatch.chdir(tmp_path)

    result = health.run(mode=mode, end_day="2026-08-28", max_repair_days=5, dry_run=True)

    assert result["status"] == "audited"
    assert result["active_download_before"] == {"status": "not_checked_dry_run", "has_active_download": None}
    optional = result["optional_repairs"]
    assert isinstance(optional, dict)
    assert optional["reason"] == "dry_run_coverage_only_publication_window_not_checked"
    assert optional["requests"] == []
    after = {str(path.relative_to(tmp_path)): path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    assert after == before


def test_submit_fina_indicator_repair_uses_single_period_scheduler_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    submitted: list[dict[str, object]] = []

    def fake_submit(**kwargs: object) -> dict[str, object]:
        submitted.append(dict(kwargs))
        return {"payload_hash": "hash"}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
        fake_submit,
    )
    monkeypatch.setattr(
        health,
        "_resolve_health_request_id",
        lambda base_request_id: (base_request_id, "available"),
    )

    result = health._submit_fina_indicator_repair(mode="weekly", period="20260331")

    assert result["status"] == "submitted"
    assert result["request_id"] == "ai-data-health-weekly-fina-indicator-20260331-repair"
    payload = submitted[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["download_mode"] == "quarterly_repair"
    assert payload["period"] == "20260331"
    assert payload["data_types"] == ["fina_indicator"]
