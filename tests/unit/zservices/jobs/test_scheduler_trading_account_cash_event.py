"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_account_cash_event.py
文件名：test_scheduler_trading_account_cash_event.py
文件职责：验证 scheduler 对人工出入金事件的单写与重试幂等语义。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from zservices.accounting.account_ledger import AccountLedger
from zservices.jobs.data_update_scheduler.scheduler_trading_account_cash_event import (
    execute_trading_account_cash_event,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _cash_task(*, request_id: str, event_type: str = "deposit", amount: float = 100.0) -> DataUpdateTask:
    return DataUpdateTask(
        task_id=f"cash_task_{request_id}",
        task_type=DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT,
        priority=TaskPriority.HIGH,
        metadata={
            "request_id": request_id,
            "request_source": "ui:trading_plan",
            "event_type": event_type,
            "amount": amount,
            "event_time": "2026-07-15T00:00:00+08:00",
            "timezone": "Asia/Shanghai",
        },
    )


@pytest.fixture(autouse=True)
def _freeze_cash_event_business_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trading_account_cash_event._current_business_day",
        lambda: date(2026, 7, 15),
    )


def test_cash_event_task_appends_once_when_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda _self, *, as_of_date: {"as_of_date": as_of_date, "available_cash": 200000.0},
    )
    task = _cash_task(request_id="req-cash-1")

    assert execute_trading_account_cash_event(task, "trace-1") is True
    assert execute_trading_account_cash_event(task, "trace-2") is True

    events = AccountLedger().load_events()
    assert [event["event_id"] for event in events] == ["manual_cash:req-cash-1"]
    assert events[0]["type"] == "deposit"
    assert events[0]["payload"] == {
        "amount": 100.0,
        "source_request_id": "req-cash-1",
        "request_source": "ui:trading_plan",
    }


def test_cash_event_task_is_not_completed_when_snapshot_materialization_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda _self, *, as_of_date: (
            {"as_of_date": as_of_date, "available_cash": 200000.0}
            if not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()
            else None
        ),
    )
    task = _cash_task(request_id="req-cash-pending")

    assert execute_trading_account_cash_event(task, "trace-pending") is False
    assert task.error_message == "trading_account_cash_event_snapshot_materialize_failed"
    assert task.metadata["trading_account_cash_event"]["status"] == "pending_snapshot"
    assert len(AccountLedger().load_events()) == 1


def test_cash_event_pending_snapshot_retry_materializes_without_duplicate_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    outcomes: list[dict[str, object] | None] = [
        {"as_of_date": "2026-07-15", "available_cash": 200000.0},
        None,
        {"as_of_date": "2026-07-15", "available_cash": 200100.0},
    ]
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda _self, *, as_of_date: outcomes.pop(0),
    )
    task = _cash_task(request_id="req-cash-pending-retry")

    assert execute_trading_account_cash_event(task, "trace-pending") is False
    assert task.metadata["trading_account_cash_event"]["status"] == "pending_snapshot"
    assert execute_trading_account_cash_event(task, "trace-retry") is True

    events = AccountLedger().load_events()
    assert [event["event_id"] for event in events] == ["manual_cash:req-cash-pending-retry"]
    assert task.metadata["trading_account_cash_event"]["status"] == "recorded"


def test_cash_event_task_marks_pending_when_snapshot_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda _self, *, as_of_date: (
            (_ for _ in ()).throw(RuntimeError("disk interrupted"))
            if (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()
            else {"as_of_date": as_of_date, "available_cash": 200000.0}
        ),
    )
    task = _cash_task(request_id="req-cash-runtime-error")

    assert execute_trading_account_cash_event(task, "trace-pending") is False
    assert task.error_message == "trading_account_cash_event_snapshot_materialize_failed"
    assert task.metadata["trading_account_cash_event"]["status"] == "pending_snapshot"
    assert len(AccountLedger().load_events()) == 1


def test_cash_event_task_rejects_future_business_date_before_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    task = _cash_task(request_id="req-cash-future")
    task.metadata["event_time"] = "2099-01-01T00:00:00+08:00"

    assert execute_trading_account_cash_event(task, "trace-future") is False
    assert task.error_message == "trading_account_cash_event_must_use_current_business_date"
    assert not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()


def test_cash_event_task_rejects_invalid_event_type(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    task = _cash_task(request_id="req-cash-invalid", event_type="fill")

    assert execute_trading_account_cash_event(task, "trace-invalid") is False
    assert task.error_message == "trading_account_cash_event_type_invalid"
    assert not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()


def test_cash_event_task_rejects_historical_business_date_before_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    task = _cash_task(request_id="req-cash-old")
    task.metadata["event_time"] = "2026-07-14T23:59:59+08:00"

    assert execute_trading_account_cash_event(task, "trace-old") is False
    assert task.error_message == "trading_account_cash_event_must_use_current_business_date"
    assert not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()


def test_cash_event_task_rejects_withdraw_above_available_cash_before_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda _self, *, as_of_date: {"as_of_date": as_of_date, "available_cash": 50.0},
    )
    task = _cash_task(request_id="req-cash-overdraw", event_type="withdraw", amount=100.0)

    assert execute_trading_account_cash_event(task, "trace-overdraw") is False
    assert task.error_message == "trading_account_cash_event_withdraw_exceeds_available_cash"
    assert not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()


def test_cash_event_task_rejects_unavailable_account_before_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda _self, *, as_of_date: None,
    )
    task = _cash_task(request_id="req-cash-no-account")

    assert execute_trading_account_cash_event(task, "trace-no-account") is False
    assert task.error_message == "trading_account_cash_event_account_unavailable"
    assert not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()
