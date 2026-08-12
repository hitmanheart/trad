"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_cloud_review.py
文件名：test_scheduler_trader_plan_export_cloud_review.py
文件职责：验证 TRADER_PLAN_EXPORT 在 paper_trading 窗口成熟后会尝试自动触发云端只读归因，但不改变计划导出主语义。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from tests.unit.zservices.trader_plan_export_test_helpers import build_trader_plan_export_task
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotService,
    clear_configured_account_snapshot_service_for_tests,
    configure_account_snapshot_service,
)
from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import execute_trader_plan_export
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask

if TYPE_CHECKING:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import _SchedulerLike


@pytest.fixture(autouse=True)
def _configure_account_snapshot_provider() -> object:
    configure_account_snapshot_service(AccountSnapshotService)
    yield
    clear_configured_account_snapshot_service_for_tests()


class _Scheduler:
    def __init__(self) -> None:
        self.logger = logging.getLogger("test_scheduler_trader_plan_export_cloud_review")
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.config = SimpleNamespace(history_dir="runtime_data/history")

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        _ = task, trace_id
        return True


def _scheduler_like(scheduler: _Scheduler) -> _SchedulerLike:
    return cast("_SchedulerLike", scheduler)


def test_execute_trader_plan_export_triggers_paper_trading_window_cloud_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    (runtime_root / "paper_trading_last.json").write_text(
        json.dumps({"window_end": "2026-03-31", "status": "ok"}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
    )
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service.execute_formal_plan_for_date",
        lambda **kwargs: {
            "status": "skipped",
            "reason": "isolated_cloud_review_test",
            "execution_date": kwargs.get("execution_date"),
        },
    )
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda self, as_of_date: {"source": "test", "equity": 100000.0},
    )
    monkeypatch.setattr(
        "zservices.preflight.paper_trading_feedback_service.generate_paper_trading_feedback_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        lambda **kwargs: [],
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._persist_trader_plan_summary_snapshot",
        lambda *args, **kwargs: None,
    )

    captured: dict[str, object] = {}

    def _fake_cloud_review(**kwargs: Any) -> dict[str, str]:
        captured.update(kwargs)
        return {"status": "ok", "review_scene": "paper_trading_window"}

    monkeypatch.setattr(
        "zservices.review.cloud_review_auto_service.run_cloud_review_auto_if_source_fresh",
        _fake_cloud_review,
    )

    task = build_trader_plan_export_task(
        task_id="plan_1",
        as_of_date="2026-03-31",
        accounting_health_gate_enabled=False,
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-plan-1")

    assert ok is False
    assert captured["as_of_date"] == "2026-03-31"
    assert captured["review_scene"] == "paper_trading_window"
    assert captured["producer_task_type"] == "paper_trading_window"
    assert captured["source_signature"] == "2026-03-31|ok"
    assert captured["source_meta"] == {
        "window_end": "2026-03-31",
        "status": "ok",
        "trigger_source": "scheduler_trader_plan_export",
        "paper_trading_last_path": "runtime_data/paper_trading_last.json",
    }
    assert task.metadata["cloud_review_paper_trading_window"] == {
        "generated": True,
        "status": "ok",
        "review_scene": "paper_trading_window",
    }
    assert task.error_message is not None
