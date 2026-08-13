"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_snapshot_priority.py
文件名：test_scheduler_trader_plan_export_snapshot_priority.py
文件职责：
- 回归保护：当 TRADER_PLAN_EXPORT 已显式传入 stock_selection_snapshot_paths 时，
  不得再回退到 completed_tasks/workflow 推断旧选股上下文。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from tests.unit.zservices.trader_plan_export_test_helpers import build_trader_plan_export_task
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotService,
    clear_configured_account_snapshot_service_for_tests,
    configure_account_snapshot_service,
)
from zservices.jobs.data_update_scheduler.context_utils import CompletedTaskLike
from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
    _LoggerLike,
    _SchedulerConfigLike,
    execute_trader_plan_export,
)
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


@pytest.fixture(autouse=True)
def _configure_account_snapshot_provider() -> object:
    configure_account_snapshot_service(AccountSnapshotService)
    yield
    clear_configured_account_snapshot_service_for_tests()


class _Logger:
    def info(self, msg: str, *args: object, **kwargs: object) -> object:
        del msg, args, kwargs
        return None

    def warning(self, msg: str, *args: object, **kwargs: object) -> object:
        del msg, args, kwargs
        return None

    def error(self, msg: str, *args: object, **kwargs: object) -> object:
        del msg, args, kwargs
        return None


class _SchedulerConfig:
    def __init__(self) -> None:
        self.history_dir = "runtime_data/history"


class _CompletedTask:
    task_type: object
    metadata: dict[str, object]

    def __init__(self) -> None:
        self.task_type = DataUpdateTaskType.STOCK_SELECTION
        self.metadata = {
            "workflow_id": "wf-legacy",
            "as_of_date_effective": "2026-04-30",
        }


class _Scheduler:
    logger: _LoggerLike
    config: _SchedulerConfigLike

    def __init__(self) -> None:
        self.logger = _Logger()
        self.completed_tasks: Mapping[str, CompletedTaskLike] = {
            "legacy_stock_selection": _CompletedTask()
        }
        self.config = _SchedulerConfig()
        self.market_env_judge: object | None = None

    def _execute_signal_generation(self, task: object, trace_id: str) -> object:
        del task, trace_id
        raise AssertionError("should_not_execute_signal_generation")


def test_execute_trader_plan_export_prefers_explicit_snapshot_paths_over_completed_tasks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "snapshot_priority_20260508",
                "reset_at": "2026-05-08",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    snapshot_path = tmp_path / "runtime_data" / "stock_selection_history" / "2026-05-08_stock_selection_by_trader.json"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-05-08",
                "stock_selector_version_id": "selector_new_v103",
                "stock_selection_by_trader": {
                    "stable": ["600000.SH"],
                    "trend": ["300750.SZ"],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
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
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._persist_trader_plan_summary_snapshot",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._write_summary_csv",
        lambda **kwargs: "reports/trader_plans/2026-05-08/summary.csv",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._infer_unique_workflow_id_for_as_of_date",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should_not_infer_workflow")),
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._extract_stock_selection_from_completed_tasks",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should_not_extract_completed_tasks")),
    )

    captured: dict[str, object] = {}

    def _fake_collect_plan_files(**kwargs: Any) -> list[str]:
        captured.update(kwargs)
        plan_dir = tmp_path / "reports" / "trader_plans" / "2026-05-08"
        plan_dir.mkdir(parents=True, exist_ok=True)
        plan_path = plan_dir / "trading_plan_default.json"
        plan_path.write_text(
            json.dumps(
                {
                    "plan_metadata": {"trader_type": "default"},
                    "trading_plan": {"status": "no_signals", "orders": [], "total_value": 0.0},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return [str(plan_path)]

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        _fake_collect_plan_files,
    )

    task = build_trader_plan_export_task(
        task_id="plan_snapshot_priority",
        as_of_date="2026-05-08",
        plan_output_root="reports/trader_plans",
        accounting_health_gate_enabled=False,
        extra_metadata={
            "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path).replace("\\", "/")},
        },
    )

    ok = execute_trader_plan_export(_Scheduler(), task, "trace-snapshot-priority")

    assert ok is True
    assert captured["stock_selection_snapshot_paths"] == {
        "runtime_history": str(snapshot_path).replace("\\", "/")
    }
    assert task.metadata["stock_selection_snapshot_paths_source"] == "task_metadata"
    assert task.metadata["workflow_id_source"] == "skipped_due_to_explicit_snapshot_paths"
    assert task.metadata["as_of_date"] == "2026-05-08"
