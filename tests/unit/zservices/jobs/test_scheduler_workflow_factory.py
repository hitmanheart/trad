"""
文件路径：tests/unit/zservices/jobs/test_scheduler_workflow_factory.py
文件名：test_scheduler_workflow_factory.py
文件职责：验证 SchedulerWorkflowFactory 在最小宿主上创建 daily/weekly workflow 时，关键 DAG 结构与兼容面保持不变。
"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler.scheduler_workflow_factory import SchedulerWorkflowFactory
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


class _Host:
    def __init__(self) -> None:
        self.config: object | None = None
        self.lock = threading.Lock()
        self.pending_workflow_tasks: dict[str, DataUpdateTask] = {}
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.task_queues: dict[TaskPriority, list[DataUpdateTask]] = {
            TaskPriority.EMERGENCY: [],
            TaskPriority.HIGH: [],
            TaskPriority.NORMAL: [],
            TaskPriority.LOW: [],
        }
        self.created: list[dict[str, object]] = []
        self.queued: list[DataUpdateTask] = []

    def _queue_task(self, task: DataUpdateTask) -> None:
        self.queued.append(task)
        self.task_queues[task.priority].append(task)

    def queue_task(self, task: DataUpdateTask) -> None:
        self._queue_task(task)

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        del kwargs
        self.created.append(
            {
                "task_type": task_type,
                "priority": priority,
                "metadata": dict(metadata or {}),
            }
        )
        return "task-created"


def test_workflow_factory_builds_daily_workflow_structure() -> None:
    host = _Host()
    factory = SchedulerWorkflowFactory(host=host)

    factory.create_daily_workflow()

    assert len(host.queued) == 1
    root_task = host.queued[0]
    assert root_task.task_type == DataUpdateTaskType.STOCK_PRICE
    assert root_task.metadata["step_name"] == "数据采集"
    assert root_task.metadata["data_types"] == [
        "stock",
        "stock_fundamental",
        "stock_technical",
        "share_capital",
        "fund_data",
        "enhanced_money_flow",
        "index_daily",
        "ths_daily",
        "moneyflow_ind_ths",
        "moneyflow_cnt_ths",
        "dragon_tiger_list",
        "institutional_flow",
        "stk_limit",
        "suspend",
        "adj_factor",
        "margin",
        "cyq_perf",
    ]

    pending = host.pending_workflow_tasks
    assert len(pending) == 8
    market_env_daily_facts = next(
        task for task in pending.values() if task.task_type == DataUpdateTaskType.MARKET_ENV_TRAINING
    )
    trader_plan = next(
        task for task in pending.values() if task.task_type == DataUpdateTaskType.TRADER_PLAN_EXPORT
    )
    d1d2 = next(
        task for task in pending.values() if task.task_type == DataUpdateTaskType.D1D2_EVIDENCE_CHECK
    )
    signal = next(
        task for task in pending.values() if task.task_type == DataUpdateTaskType.SIGNAL_GENERATION
    )
    assert trader_plan.depends_on
    assert d1d2.depends_on == [trader_plan.task_id]
    assert signal.depends_on == [d1d2.task_id]
    assert market_env_daily_facts.metadata["index_universe"] == [
        "000300.SH",
        "000905.SH",
        "000001.SH",
        "000852.SH",
    ]
    selection_task = next(
        task for task in pending.values() if task.task_type == DataUpdateTaskType.STOCK_SELECTION
    )
    max_candidates_by_trader = _json_object(selection_task.metadata, "max_candidates_by_trader")
    candidate_generation_buffer_multiplier_by_trader = _json_object(
        selection_task.metadata,
        "candidate_generation_buffer_multiplier_by_trader",
    )
    assert max_candidates_by_trader["explorer"] == 50
    explorer_multiplier = candidate_generation_buffer_multiplier_by_trader["explorer"]
    assert isinstance(explorer_multiplier, (int, float, str))
    assert float(explorer_multiplier) == 2.5


def test_workflow_factory_daily_workflow_uses_explicit_as_of_date() -> None:
    host = _Host()
    factory = SchedulerWorkflowFactory(host=host)

    workflow_id = factory.create_daily_workflow(
        as_of_date="2026-06-01",
        workflow_id="daily_workflow_20260601_manual_test",
    )

    assert workflow_id == "daily_workflow_20260601_manual_test"
    assert host.queued[0].metadata["date"] == "2026-06-01"
    for task in host.pending_workflow_tasks.values():
        if "as_of_date" in task.metadata:
            assert task.metadata["as_of_date"] == "2026-06-01"


def test_workflow_factory_daily_workflow_is_idempotent_by_business_date() -> None:
    host = _Host()
    factory = SchedulerWorkflowFactory(host=host)

    first = factory.create_daily_workflow(as_of_date="2026-06-01")
    second = factory.create_daily_workflow(as_of_date="2026-06-01")

    assert first == "daily_workflow_20260601"
    assert second == first
    assert len(host.queued) == 1
    assert len(host.pending_workflow_tasks) == 8


def test_workflow_factory_daily_workflow_force_allows_explicit_rerun() -> None:
    host = _Host()
    factory = SchedulerWorkflowFactory(host=host)

    first = factory.create_daily_workflow(as_of_date="2026-06-01")
    rerun = factory.create_daily_workflow(
        as_of_date="2026-06-01",
        workflow_id="daily_workflow_20260601_recovery",
        force=True,
    )

    assert first == "daily_workflow_20260601"
    assert rerun == "daily_workflow_20260601_recovery"
    assert len(host.queued) == 2
    assert len(host.pending_workflow_tasks) == 16


def test_workflow_factory_daily_workflow_reads_persisted_history(tmp_path: Path) -> None:
    host = _Host()
    host.config = type("Config", (), {"history_dir": str(tmp_path)})()
    history_path = tmp_path / "task-history.json"
    history_path.write_text(
        json.dumps(
            {
                "task_type": DataUpdateTaskType.TRADER_PLAN_EXPORT.value,
                "metadata": {
                    "workflow_id": "daily_workflow_20260601_manual_old",
                    "as_of_date": "2026-06-01",
                },
            }
        ),
        encoding="utf-8",
    )

    factory = SchedulerWorkflowFactory(host=host)
    assert factory.create_daily_workflow(as_of_date="2026-06-01") == (
        "daily_workflow_20260601_manual_old"
    )
    assert host.queued == []


def test_workflow_factory_builds_weekly_env_workflow_serial_chain() -> None:
    host = _Host()
    factory = SchedulerWorkflowFactory(host=host)

    factory.create_weekly_env_training_workflow()

    assert len(host.queued) == 1
    root_task = host.queued[0]
    assert root_task.task_type == DataUpdateTaskType.MARKET_ENV_TRAINING
    assert root_task.metadata["model_scope"] == "market"
    assert len(host.pending_workflow_tasks) == 1
    sector_task = next(
        task
        for task in host.pending_workflow_tasks.values()
        if str(task.metadata.get("model_scope") or "") == "sector"
    )
    assert sector_task.depends_on == [root_task.task_id]
    assert sector_task.dependent_tasks == []


def test_workflow_factory_trigger_dependent_tasks_checks_completion() -> None:
    host = _Host()
    factory = SchedulerWorkflowFactory(host=host)
    completed = DataUpdateTask(
        task_id="done-1",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.HIGH,
        status=TaskStatus.COMPLETED,
        dependent_tasks=["next-1"],
    )
    dependent = DataUpdateTask(
        task_id="next-1",
        task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
        priority=TaskPriority.NORMAL,
        depends_on=["done-1"],
    )
    host.pending_workflow_tasks[dependent.task_id] = dependent
    host.completed_tasks[completed.task_id] = completed

    factory.trigger_dependent_tasks(completed)

    assert factory.is_task_completed("done-1") is True
    assert factory.is_task_completed("missing-task") is False
