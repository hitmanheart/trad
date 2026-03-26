"""
文件路径：tests/unit/zservices/test_scheduler_rl_training_repeat.py
文件名：test_scheduler_rl_training_repeat.py
文件职责：保护 scheduler 的 RL 训练重复轮执行契约，确保正式调度也遵守 training_schedule 的 repeat 配置，而不是只在手工 runner 生效。
"""

from __future__ import annotations

from types import SimpleNamespace


def test_scheduler_rl_training_task_respects_repeat_plan(monkeypatch) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_rl_training as mod,
    )

    calls: list[dict[str, object]] = []

    def _fake_run(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, object] | None = None,
    ) -> dict[str, object]:
        payload = dict(extra_metadata or {})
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

    class _DummyScheduler:
        def _should_skip_training_failure(self, error_message: str):
            return False, ""

        def _emit_training_skipped_alert(self, **kwargs):
            raise AssertionError("unexpected skip alert")

    task = SimpleNamespace(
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
        error_message="",
    )

    ok = mod._execute_rl_training_task(_DummyScheduler(), task, "trace-repeat-1")

    assert ok is True
    assert [int(item.get("seed") or 0) for item in calls] == [7, 9]
    assert str(calls[0].get("repeat_selection_mode") or "") == "new_pool"
    assert str(calls[1].get("repeat_selection_mode") or "") == "same_pool"
    assert str(calls[1].get("selection_reuse_run_id") or "") == "rl_stable_sched_1"
    assert len(task.metadata.get("rl_training_repeats") or []) == 2
    repeat_summary = (
        task.metadata.get("rl_training_repeat_summary")
        if isinstance(task.metadata.get("rl_training_repeat_summary"), dict)
        else {}
    )
    assert int(repeat_summary.get("repeat_runs_planned") or 0) == 2
    assert int(repeat_summary.get("repeat_runs_completed") or 0) == 2
    assert str(repeat_summary.get("latest_repeat_selection_mode") or "") == "same_pool"
    assert int(repeat_summary.get("best_repeat_index") or 0) >= 1
    assert str((task.metadata.get("rl_training") or {}).get("run_id") or "") == "rl_stable_sched_1"
