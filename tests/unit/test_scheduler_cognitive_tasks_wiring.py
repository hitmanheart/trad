"""
文件路径：tests/unit/test_scheduler_cognitive_tasks_wiring.py
文件名：test_scheduler_cognitive_tasks_wiring.py
文件职责：验证认知层任务已接入调度器 handler、task_defs 和 daily workflow DAG。
"""

from __future__ import annotations

from typing import Any, cast

from share.types.business.data_types import DataUpdateTaskType
from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import _TASK_TYPE_PARAMS


def test_cognitive_tasks_registered_in_task_defs_and_handlers() -> None:
    scheduler = DataUpdateScheduler()
    handlers = scheduler._build_task_handlers()

    for task_type in (
        DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY,
        DataUpdateTaskType.TRADING_PLAN_BRIEFING,
        DataUpdateTaskType.REVIEW_CASE_PACK,
    ):
        assert task_type in _TASK_TYPE_PARAMS
        assert task_type in handlers


def test_daily_workflow_contains_p0_and_p1_sidecar_tasks() -> None:
    scheduler = DataUpdateScheduler()
    scheduler_any = cast(Any, scheduler)
    scheduler_any._create_daily_workflow(
        as_of_date="2099-12-31",
        workflow_id="daily_workflow_20991231_cognitive_test",
        force=True,
    )

    pending = cast(dict[str, DataUpdateTask], scheduler_any.pending_workflow_tasks)
    assert any(task_id.endswith("_market_env_regime_similarity") for task_id in pending)
    assert any(task_id.endswith("_trading_plan_briefing") for task_id in pending)

    regime_task = next(task for task_id, task in pending.items() if task_id.endswith("_market_env_regime_similarity"))
    brief_task = next(task for task_id, task in pending.items() if task_id.endswith("_trading_plan_briefing"))
    assert regime_task.task_type == DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY
    assert brief_task.task_type == DataUpdateTaskType.TRADING_PLAN_BRIEFING
    assert any(dep.endswith("_market_env_daily_facts") for dep in regime_task.depends_on)
    assert any(dep.endswith("_trader_plan_export") for dep in brief_task.depends_on)
