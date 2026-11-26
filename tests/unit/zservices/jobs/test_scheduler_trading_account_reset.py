"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_account_reset.py
文件名：test_scheduler_trading_account_reset.py
文件职责：回归保护 TRADING_ACCOUNT_RESET 调度入口的首批正式计划导出日期语义。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest

from zservices.accounting.account_snapshot_service import (
    AccountSnapshotService,
    clear_configured_account_snapshot_service_for_tests,
    configure_account_snapshot_service,
)
from zservices.jobs.data_update_scheduler.scheduler_trading_account_reset import (
    _TradingAccountResetScheduler,
    execute_trading_account_reset,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


@pytest.fixture(autouse=True)
def _configure_account_snapshot_provider() -> object:
    configure_account_snapshot_service(AccountSnapshotService)
    yield
    clear_configured_account_snapshot_service_for_tests()


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _write_selection_snapshot(path: Path, *, as_of_date: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "as_of_date": as_of_date,
                "snapshot_schema_version": "v2",
                "stock_selection_by_trader": {
                    "stable": {"selected_symbols": ["600000.SH"], "scores": [0.1]},
                    "trend": {"selected_symbols": ["300750.SZ"], "scores": [0.2]},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


class _Scheduler:
    def __init__(self, *, allow_export: bool) -> None:
        self.logger = logging.getLogger("test_scheduler_trading_account_reset")
        self.export_tasks: list[DataUpdateTask] = []
        self.allow_export = bool(allow_export)
        self.running_tasks: dict[str, DataUpdateTask] = {}

    def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool:
        if not self.allow_export:
            raise AssertionError("initial export should wait for a snapshot on or after reset_at")
        self.export_tasks.append(task)
        return True

    def execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool:
        return self._execute_trader_plan_export(task, trace_id)


def test_reset_is_blocked_while_another_scheduler_task_is_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.accounting.trading_account_reset_service as reset_service

    monkeypatch.chdir(tmp_path)
    called = False

    def _unexpected_reset(**kwargs: object) -> dict[str, object]:
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr(reset_service, "execute_trading_account_reset", _unexpected_reset)
    scheduler = _Scheduler(allow_export=False)
    other = DataUpdateTask(task_id="other_running", task_type=DataUpdateTaskType.STOCK_SELECTION)
    scheduler.running_tasks[other.task_id] = other
    task = DataUpdateTask(
        task_id="reset_blocked",
        task_type=DataUpdateTaskType.TRADING_ACCOUNT_RESET,
        metadata={"reset_at": "2026-06-10", "initial_capital": 200000.0},
    )

    ok = execute_trading_account_reset(cast(_TradingAccountResetScheduler, scheduler), task, "trace-blocked")

    assert ok is False
    assert called is False
    assert task.error_message == "trading_account_reset_blocked_by_other_running_tasks:other_running"


def test_reset_rejects_invalid_initial_capital_before_reset_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.accounting.trading_account_reset_service as reset_service

    monkeypatch.chdir(tmp_path)
    calls: list[dict[str, object]] = []

    def _unexpected_reset(**kwargs: object) -> dict[str, object]:
        calls.append(kwargs)
        raise AssertionError("invalid metadata must fail before account reset")

    monkeypatch.setattr(reset_service, "execute_trading_account_reset", _unexpected_reset)
    task = DataUpdateTask(
        task_id="reset_invalid_initial_capital",
        task_type=DataUpdateTaskType.TRADING_ACCOUNT_RESET,
        metadata={
            "reset_at": "2026-06-10",
            "initial_capital": [200000.0],
            "reason": "unit_test",
            "request_id": "req-reset-invalid-capital",
        },
    )

    ok = execute_trading_account_reset(
        cast(_TradingAccountResetScheduler, _Scheduler(allow_export=False)),
        task,
        "trace-reset-invalid-capital",
    )

    assert ok is False
    assert calls == []
    assert "initial_capital must be int, float, or str" in str(task.error_message or "")


def test_reset_waits_when_latest_stock_selection_snapshot_is_before_reset_at(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_selection_snapshot(
        Path("runtime_data/stock_selection_history/2026-06-09_stock_selection_by_trader.json"),
        as_of_date="2026-06-09",
    )

    task = DataUpdateTask(
        task_id="reset_waits_for_real_snapshot",
        task_type=DataUpdateTaskType.TRADING_ACCOUNT_RESET,
        metadata={
            "reset_at": "2026-06-10",
            "initial_capital": 200000.0,
            "reason": "unit_test",
            "request_id": "req-reset-wait",
        },
    )

    ok = execute_trading_account_reset(
        cast(_TradingAccountResetScheduler, _Scheduler(allow_export=False)),
        task,
        "trace-reset-wait",
    )

    assert ok is True
    initial_export = _mapping_or_empty(task.metadata.get("trading_account_reset_initial_export"))
    assert initial_export.get("status") == "waiting_for_stock_selection_snapshot"
    assert initial_export.get("reason") == "latest_stock_selection_snapshot_before_reset_at"
    assert initial_export.get("reset_at") == "2026-06-10"
    assert initial_export.get("latest_snapshot_as_of_date") == "2026-06-09"
    assert (Path("runtime_data") / "accounting" / "account_epoch.json").exists()


def test_reset_initial_export_uses_real_snapshot_date_without_account_seed_injection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot_path = Path("runtime_data/stock_selection_history/2026-06-10_stock_selection_by_trader.json")
    _write_selection_snapshot(snapshot_path, as_of_date="2026-06-10")
    old_plan = Path("reports/trader_plans/2026-06-10/trading_plan_final.json")
    old_plan.parent.mkdir(parents=True)
    old_plan.write_text('{"account_epoch_id":"previous"}', encoding="utf-8")

    scheduler = _Scheduler(allow_export=True)
    record_export = scheduler.execute_trader_plan_export

    def check_archive_before_export(task: DataUpdateTask, trace_id: str) -> bool:
        assert not old_plan.exists()
        archived = list(Path("runtime_data/reset_archives").glob(f"*/{old_plan.as_posix()}"))
        assert len(archived) == 1
        assert json.loads(archived[0].read_text(encoding="utf-8")) == {"account_epoch_id": "previous"}
        return record_export(task, trace_id)

    monkeypatch.setattr(scheduler, "execute_trader_plan_export", check_archive_before_export)
    task = DataUpdateTask(
        task_id="reset_exports_when_snapshot_ready",
        task_type=DataUpdateTaskType.TRADING_ACCOUNT_RESET,
        metadata={
            "reset_at": "2026-06-10",
            "initial_capital": 200000.0,
            "reason": "unit_test",
            "request_id": "req-reset-export",
        },
    )

    ok = execute_trading_account_reset(cast(_TradingAccountResetScheduler, scheduler), task, "trace-reset-export")

    assert ok is True
    assert len(scheduler.export_tasks) == 1
    export_metadata: dict[str, Any] = scheduler.export_tasks[0].metadata
    assert export_metadata["as_of_date"] == "2026-06-10"
    assert "account_epoch_reset_at" not in export_metadata
    assert "account_config" not in export_metadata
    assert "account_config_source" not in export_metadata
    assert export_metadata["stock_selection_snapshot_paths"] == {
        "runtime_history": snapshot_path.as_posix(),
    }
    initial_export = _mapping_or_empty(task.metadata.get("trading_account_reset_initial_export"))
    assert initial_export.get("status") == "ok"
