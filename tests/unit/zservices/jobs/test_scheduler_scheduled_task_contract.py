"""
文件路径：tests/unit/zservices/jobs/test_scheduler_scheduled_task_contract.py
文件名：test_scheduler_scheduled_task_contract.py
文件职责：验证 `_create_scheduled_task()` 通过统一 `create_task` 入口创建 cron 任务时，
默认 task type 参数会真实进入 metadata，且 cron 专属 metadata 不会丢失。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.task_defs import TaskPriority


def test_weekly_governance_review_is_not_in_default_cron_schedule() -> None:
    from zservices.jobs.data_update_scheduler.defaults import DEFAULT_SCHEDULE_CONFIG

    assert "weekly_governance_review" not in DEFAULT_SCHEDULE_CONFIG


def test_automatic_rl_training_jobs_are_not_in_default_cron_schedule() -> None:
    from zservices.jobs.data_update_scheduler.defaults import DEFAULT_SCHEDULE_CONFIG

    assert "training_schedule_runner" not in DEFAULT_SCHEDULE_CONFIG
    assert "periodic_scratch_challenger" not in DEFAULT_SCHEDULE_CONFIG


def test_fair25d_baseline_refresh_is_in_default_cron_schedule() -> None:
    from zservices.jobs.data_update_scheduler.defaults import DEFAULT_SCHEDULE_CONFIG

    assert DEFAULT_SCHEDULE_CONFIG["trading_plan_fair25d_baseline_refresh"] == "5 3 * * tue-sat"


def test_create_scheduled_task_keeps_default_metadata_for_plain_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("daily_basic_update")

    queue = cast(Any, scheduler).task_queues[TaskPriority.NORMAL]
    assert len(queue) == 1
    task = queue[0]
    assert task.metadata["data_type"] == "stock"
    assert task.metadata["use_full_market"] is True
    assert task.metadata["description"] == "更新基本面数据"


def test_create_scheduled_task_keeps_default_and_custom_metadata_for_special_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("weekly_governance_review")

    queue = cast(Any, scheduler).task_queues[TaskPriority.NORMAL]
    assert len(queue) == 1
    task = queue[0]
    assert task.metadata["data_type"] == "governance"
    assert task.metadata["use_full_market"] is False
    assert task.metadata["description"] == "周评审一键治理产物生成（facts-only, monitoring-only）"
    assert task.metadata["schedule_job_id"] == "weekly_governance_review"


def test_create_scheduled_task_monthly_macro_snapshot_uses_global_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("monthly_macro_snapshot_update")

    queue = cast(Any, scheduler).task_queues[TaskPriority.NORMAL]
    assert len(queue) == 1
    task = queue[0]
    assert task.task_type.value == "stock_price"
    assert task.metadata["download_mode"] == "global_snapshot"
    assert task.metadata["data_types"] == ["macro"]
    assert task.metadata["schedule_job_id"] == "monthly_macro_snapshot_update"


def test_create_scheduled_task_fair25d_baseline_refresh_uses_offline_eval_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    monkeypatch.chdir(tmp_path)
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("trading_plan_fair25d_baseline_refresh")

    queue = cast(Any, scheduler).task_queues[TaskPriority.NORMAL]
    assert not queue
    job_paths = list((tmp_path / "runtime_data" / "research_runner" / "jobs").glob("*.json"))
    assert len(job_paths) == 1
    job = json.loads(job_paths[0].read_text(encoding="utf-8"))
    task = cast(dict[str, object], job["task"])
    metadata = cast(dict[str, object], task["metadata"])
    assert task["task_type"] == "trading_plan_offline_eval"
    assert metadata["schedule_job_id"] == "trading_plan_fair25d_baseline_refresh"
    assert metadata["horizons"] == [25]
    assert metadata["research_initial_cash"] == 200000.0
    assert metadata["task_timeout_seconds"] == 7200
    assert metadata["execution_lane"] == "research_iofast"
    assert metadata["preferred_container"] == "scheduler_iofast"


def test_create_scheduled_task_distribution_t_track_pre_open_adjustment_enqueues_formal_active_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    class _FakeDate(core_mixin.date):
        @classmethod
        def today(cls) -> _FakeDate:
            return cls(2026, 1, 19)

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    monkeypatch.setattr(core_mixin, "date", _FakeDate)
    monkeypatch.chdir(tmp_path)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-01-19"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")

    snapshot_path = (
        tmp_path
        / "runtime_data"
        / "stock_selection_history"
        / "2026-01-19_stock_selection_by_trader.json"
    )
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text("{}", encoding="utf-8")

    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("distribution_t_track_pre_open_adjustment")

    queue = cast(Any, scheduler).task_queues[TaskPriority.LOW]
    assert len(queue) == 1
    task = queue[0]
    assert task.task_type.value == "trader_plan_export"
    assert task.metadata["schedule_job_id"] == "distribution_t_track_pre_open_adjustment"
    assert task.metadata["as_of_date"] == "2026-01-19"
    assert task.metadata["distribution_t_track_adjustment_enabled"] is True
    assert task.metadata["distribution_t_track_usage_boundary"] == "formal_active"
    assert task.metadata["distribution_t_track_formal_active_auto_signoff_approved"] is True
    assert task.metadata["plan_generation"]["mode"] == "read_only"
    assert task.metadata["distribution_t_track_refresh_trading_plan_brief"] is False
    assert task.metadata["distribution_t_track_refresh_daily_signals"] is False
    assert task.metadata["stock_selection_snapshot_paths"]["runtime_history"].endswith(
        "2026-01-19_stock_selection_by_trader.json"
    )


def test_create_scheduled_task_distribution_t_track_pre_open_adjustment_skips_when_current_formal_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    class _FakeDate(core_mixin.date):
        @classmethod
        def today(cls) -> _FakeDate:
            return cls(2026, 1, 19)

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    monkeypatch.setattr(core_mixin, "date", _FakeDate)
    monkeypatch.chdir(tmp_path)

    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("distribution_t_track_pre_open_adjustment")

    queue = cast(Any, scheduler).task_queues[TaskPriority.LOW]
    assert len(queue) == 0


def test_create_scheduled_task_distribution_t_track_pre_open_adjustment_skips_when_only_baseline_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    class _FakeDate(core_mixin.date):
        @classmethod
        def today(cls) -> _FakeDate:
            return cls(2026, 1, 19)

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    monkeypatch.setattr(core_mixin, "date", _FakeDate)
    monkeypatch.chdir(tmp_path)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-01-19"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_baseline.json").write_text("{}", encoding="utf-8")

    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("distribution_t_track_pre_open_adjustment")

    queue = cast(Any, scheduler).task_queues[TaskPriority.LOW]
    assert len(queue) == 0
