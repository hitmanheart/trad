"""
文件路径：tests/unit/zservices/test_scheduler_rl_training_repeat.py
文件名：test_scheduler_rl_training_repeat.py
文件职责：保护 scheduler 的 RL 训练重复轮执行契约，确保正式调度也遵守 training_schedule 的 repeat 配置，而不是只在手工 runner 生效。
"""

from __future__ import annotations

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


class _DummyScheduler(DataUpdateSchedulerTrainingMixin):
    market_env_judge: object | None = None

    def _should_skip_training_failure(self, *, error_message: str) -> tuple[bool, str]:
        return False, ""

    def _emit_training_skipped_alert(self, **kwargs: object) -> None:
        raise AssertionError("unexpected skip alert")


def test_scheduler_rl_training_task_respects_repeat_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []

    def _fake_run(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, object] | None = None,
        market_env_judge: object | None = None,
    ) -> dict[str, object]:
        payload = dict(extra_metadata or {})
        payload["market_env_judge"] = market_env_judge
        calls.append(payload)
        idx = len(calls)
        return {
            "success": True,
            "run_id": f"rl_stable_sched_{idx}",
            "artifact_id": f"artifact_sched_{idx}",
            "manifest_path": f"runtime_data/training_runs/sched_{idx}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job",
        _fake_run,
    )

    task = DataUpdateTask(
        metadata={
            "trader_type": "stable",
            "window_days": 180,
            "schedule_mode": "formal",
            "formal_repeat_runs": 2,
            "formal_repeat_selection_mode": "same_pool",
            "repeat_seed_stride": 2,
            "seed": 7,
        },
        task_id="task_repeat_1",
        task_type=DataUpdateTaskType.RL_TRAINING,
        error_message="",
    )

    scheduler = _DummyScheduler()
    market_env_judge = object()
    scheduler.market_env_judge = market_env_judge
    ok = scheduler._execute_rl_training_task(task, "trace-repeat-1")

    assert ok is True
    seeds = [seed if isinstance(seed := item.get("seed"), int) else 0 for item in calls]
    assert seeds == [7, 9]
    assert str(calls[0].get("repeat_selection_mode") or "") == "new_pool"
    assert str(calls[1].get("repeat_selection_mode") or "") == "same_pool"
    assert str(calls[1].get("selection_reuse_run_id") or "") == "rl_stable_sched_1"
    assert "force_continue_artifact_id" not in calls[1]
    assert "force_continue_manifest_path" not in calls[1]
    assert "force_continue_source" not in calls[1]
    assert calls[0].get("market_env_judge") is market_env_judge
    assert calls[1].get("market_env_judge") is market_env_judge
    repeats = task.metadata.get("rl_training_repeats")
    assert isinstance(repeats, list)
    assert len(repeats) == 2
    repeat_summary = task.metadata.get("rl_training_repeat_summary")
    assert isinstance(repeat_summary, dict)
    assert int(repeat_summary.get("repeat_runs_planned") or 0) == 2
    assert int(repeat_summary.get("repeat_runs_completed") or 0) == 2
    assert str(repeat_summary.get("latest_repeat_selection_mode") or "") == "same_pool"
    assert int(repeat_summary.get("best_repeat_index") or 0) >= 1
    rl_training = task.metadata.get("rl_training")
    assert isinstance(rl_training, dict)
    assert str(rl_training.get("run_id") or "") == "rl_stable_sched_1"
