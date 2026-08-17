"""
文件路径：tests/unit/test_scheduler_training_schedule_tasks.py
文件名：test_scheduler_training_schedule_tasks.py
文件职责：验证 training_schedule 创建正式 RL 训练任务时，会显式写入 formal 模式与 observation 版本字段，避免正式链路口径漂移。
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    get_formal_rl_observation_schema_version,
)
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.scheduler_core_mixin import DataUpdateSchedulerCoreMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Scheduler(DataUpdateSchedulerCoreMixin):
    def __init__(self) -> None:
        self.created: list[dict[str, object]] = []
        self.queued: list[DataUpdateTask] = []
        self.pending_workflow_tasks: dict[str, DataUpdateTask] = {}
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.task_queues: dict[TaskPriority, list[DataUpdateTask]] = {}
        self.lock = threading.Lock()
        self.config = DataUpdateSchedulerConfig(schedule_config={})

    def create_task(self, task_type, *, priority, metadata=None, **kwargs):
        self.created.append(
            {
                "task_type": task_type,
                "priority": priority,
                "metadata": dict(metadata or {}),
            }
        )
        return "task-1"

    def _queue_task(self, task: DataUpdateTask) -> None:
        self.queued.append(task)


def test_create_training_schedule_tasks_sets_formal_observation_schema_version(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "enabled": True,
                    "frequency": "daily",
                    "window_days": 80,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    scheduler._create_training_schedule_tasks()

    assert len(scheduler.created) == 1
    created = scheduler.created[0]
    assert created["task_type"] == DataUpdateTaskType.RL_TRAINING
    assert created["priority"] == TaskPriority.NORMAL

    meta = created["metadata"]
    assert isinstance(meta, dict)
    assert meta["trader_type"] == "stable"
    assert meta["schedule_source"] == "training_schedule.json"
    assert meta["schedule_mode"] == "formal"
    assert meta["training_chain_owner"] == "scheduler_rl_training_leaf"
    assert meta["training_chain_source"] == "scheduler_training_schedule_factory"
    assert meta["observation_schema_version"] == get_formal_rl_observation_schema_version(
        "stable"
    )
    assert meta["training_schedule_trigger_source"] == "training_schedule_runner"
    assert "observation_profile" not in meta


def test_create_training_schedule_tasks_uses_trader_aware_formal_observation_schema(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "opportunistic": {
                    "enabled": True,
                    "frequency": "daily",
                    "window_days": 80,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    scheduler._create_training_schedule_tasks()

    assert len(scheduler.created) == 1
    meta = scheduler.created[0]["metadata"]
    assert isinstance(meta, dict)
    assert meta["trader_type"] == "opportunistic"
    assert meta["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE


def test_create_training_schedule_tasks_promotes_legacy_observation_profile_to_schema_version(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "enabled": True,
                    "frequency": "daily",
                    "window_days": 80,
                    "observation_profile": "d1_observation_v1",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    scheduler._create_training_schedule_tasks()

    assert len(scheduler.created) == 1
    meta = scheduler.created[0]["metadata"]
    assert isinstance(meta, dict)
    assert meta["observation_schema_version"] == "d1_observation_v1"
    assert meta["observation_profile"] == "d1_observation_v1"


def test_create_training_schedule_tasks_supports_as_of_and_base_metadata(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "enabled": True,
                    "frequency": "weekly",
                    "day_of_week": "SUN",
                    "window_days": 730,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    created = scheduler._create_training_schedule_tasks(
        as_of_date="2026-03-22",
        trigger_source="weekly_env_training_workflow",
        base_metadata={"workflow_id": "wf-1", "training_chain_source": "weekly_env_training_workflow"},
    )

    assert created == 1
    meta = scheduler.created[0]["metadata"]
    assert isinstance(meta, dict)
    assert meta["as_of_date"] == "2026-03-22"
    assert meta["schedule_date"] == "2026-03-22"
    assert meta["training_schedule_trigger_source"] == "weekly_env_training_workflow"
    assert meta["workflow_id"] == "wf-1"
    assert meta["training_chain_source"] == "weekly_env_training_workflow"


def test_create_training_schedule_tasks_respects_weekly_day_of_week(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "enabled": True,
                    "frequency": "weekly",
                    "day_of_week": "SUN",
                    "window_days": 730,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    created = scheduler._create_training_schedule_tasks(as_of_date="2026-03-23")

    assert created == 0
    assert scheduler.created == []


def test_create_training_schedule_tasks_carries_training_parameters_to_metadata(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "enabled": True,
                    "frequency": "daily",
                    "day_of_week": "SUN",
                    "window_days": 730,
                    "formal_repeat_runs": 2,
                    "smoke_repeat_runs": 1,
                    "repeat_seed_stride": 3,
                    "algo_overrides": {"ent_coef": 0.0035},
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    created = scheduler._create_training_schedule_tasks(as_of_date="2026-03-23")

    assert created == 1
    meta = scheduler.created[0]["metadata"]
    assert isinstance(meta, dict)
    assert meta["window_days"] == 730
    assert meta["formal_repeat_runs"] == 2
    assert meta["smoke_repeat_runs"] == 1
    assert meta["repeat_seed_stride"] == 3
    assert meta["algo_overrides"] == {"ent_coef": 0.0035}
    assert "frequency" not in meta
    assert "day_of_week" not in meta


def test_create_training_schedule_tasks_rejects_retired_reward_shaping_config(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "enabled": True,
                    "frequency": "daily",
                    "reward_shaping_config": {"enabled": False},
                }
            }
        ),
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    assert scheduler._create_training_schedule_tasks(as_of_date="2026-03-23") == 0
    assert scheduler.created == []


def test_create_training_schedule_tasks_rejects_retired_reward_pack(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "trend": {
                    "enabled": True,
                    "frequency": "daily",
                    "optimization_lane": "reward_candidate",
                    "optimization_pack_id": "trend_cross_sectional_excess_reward_candidate_v1",
                }
            }
        ),
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    assert scheduler._create_training_schedule_tasks(as_of_date="2026-03-23") == 0
    assert scheduler.created == []


def test_create_training_schedule_tasks_skips_retired_moe_selector(tmp_path, monkeypatch) -> None:
    assert not hasattr(DataUpdateTaskType, "MOE_TRAINING")
    assert not hasattr(DataUpdateTaskType, "MOE_CANARY_GOVERNANCE")

    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "MoESelector": {
                    "enabled": True,
                    "frequency": "daily",
                    "window_days": 80,
                },
                "stable": {
                    "enabled": True,
                    "frequency": "daily",
                    "window_days": 80,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    scheduler = _Scheduler()
    created = scheduler._create_training_schedule_tasks()

    assert created == 1
    assert len(scheduler.created) == 1
    only = scheduler.created[0]
    assert only["task_type"] == DataUpdateTaskType.RL_TRAINING
    meta = only["metadata"]
    assert isinstance(meta, dict)
    assert meta["trader_type"] == "stable"


def test_create_weekly_env_training_workflow_is_serialized() -> None:
    scheduler = _Scheduler()
    scheduler._create_weekly_env_training_workflow()

    assert len(scheduler.queued) == 1
    root_task = scheduler.queued[0]
    assert root_task.task_type == DataUpdateTaskType.MARKET_ENV_TRAINING
    assert str(root_task.metadata.get("model_scope") or "") == "market"

    pending = scheduler.pending_workflow_tasks
    assert len(pending) == 1
    task_types = {str(task.task_type) for task in pending.values()}
    assert str(DataUpdateTaskType.MARKET_ENV_TRAINING) in task_types
    assert str(DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER) not in task_types

    sector_task = next(task for task in pending.values() if str(task.metadata.get("model_scope") or "") == "sector")
    assert sector_task.depends_on == [root_task.task_id]
    assert sector_task.dependent_tasks == []


def test_create_weekly_lgbm_training_workflow_is_serialized() -> None:
    scheduler = _Scheduler()
    scheduler._create_weekly_lgbm_training_workflow()

    assert len(scheduler.queued) == 1
    root_task = scheduler.queued[0]
    assert root_task.task_type == DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE
    assert str(root_task.metadata.get("schedule_job_id") or "") == "stock_selection_lgbm_weekly_workflow"

    pending = scheduler.pending_workflow_tasks
    assert len(pending) == 1
    lgbm_task = next(iter(pending.values()))
    assert lgbm_task.task_type == DataUpdateTaskType.LGBM_WEEKLY_TRAINING
    assert lgbm_task.depends_on == [root_task.task_id]
    assert str(lgbm_task.metadata.get("training_chain_source") or "") == "stock_selection_lgbm_weekly_workflow"
    assert lgbm_task.metadata.get("estimated_duration_minutes") == 1440
    assert lgbm_task.metadata.get("task_timeout_seconds") == 86400


def test_create_weekly_lgbm_training_workflow_passes_completed_oos_receipt() -> None:
    scheduler = _Scheduler()
    evidence_path = "runtime_data/stock_selector_prequential_oos/completed/prequential_oos_evidence.json"

    workflow_id = scheduler._create_weekly_lgbm_training_workflow(
        workflow_id="weekly_lgbm_post_oos_deployment_test",
        lgbm_training_metadata={"prequential_oos_evidence_path": evidence_path},
    )

    assert workflow_id == "weekly_lgbm_post_oos_deployment_test"
    lgbm_task = next(iter(scheduler.pending_workflow_tasks.values()))
    assert lgbm_task.metadata.get("prequential_oos_evidence_path") == evidence_path


def test_create_weekly_lgbm_training_workflow_reuses_active_workflow() -> None:
    scheduler = _Scheduler()
    active = DataUpdateTask(
        task_id="existing_lgbm_training",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "workflow_id": "weekly_lgbm_training_manual_existing",
            "schedule_job_id": "stock_selection_lgbm_weekly_workflow",
        },
    )
    scheduler.running_tasks[active.task_id] = active

    workflow_id = scheduler._create_weekly_lgbm_training_workflow()

    assert workflow_id == "weekly_lgbm_training_manual_existing"
    assert scheduler.queued == []
    assert scheduler.pending_workflow_tasks == {}


def test_create_scheduled_task_retired_periodic_scratch_challenger_is_ignored(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_core_mixin.is_daily_scheduler_enabled",
        lambda: True,
    )

    scheduler = _Scheduler()
    scheduler._create_scheduled_task("periodic_scratch_challenger")

    assert scheduler.created == []
