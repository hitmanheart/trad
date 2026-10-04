"""
文件路径：tests/unit/zservices/test_scheduler_rl_training_repeat.py
文件名：test_scheduler_rl_training_repeat.py
文件职责：保护 scheduler 的 RL 训练重复轮执行契约，确保正式调度也遵守 training_schedule 的 repeat 配置，而不是只在手工 runner 生效。
"""

from __future__ import annotations

import pytest

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
)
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
            # Seed 1 is intentionally not a final evidence gate: scheduler
            # must still reuse its fixed selection identity for seed 2.
            "evidence_gate": {"passed": False},
            "promotion_decision": {
                "decision": "keep_incumbent",
                "incumbent_artifact_id": "incumbent_stable",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "promotion_metric_scope": "post_training_oos",
                    "incumbent_artifact_id": "incumbent_stable",
                    "compare_window_start": "2026-07-15",
                    "compare_window_end": "2026-08-18",
                    "account_seed_content_digest": "account-seed-sched-v1",
                    "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                    "selector_snapshot_content_digest": "selector-snapshot-sched-v1",
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract-v1",
                    },
                },
            },
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job",
        _fake_run,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_schedule.build_relative_cross_seed_prior",
        lambda **kwargs: {"provenance": "batch_policy_raw_repeat_result_v2"},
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
    assert calls[0].get("registry_write_enabled") is False
    assert calls[1].get("relative_cross_seed_prior") == {
        "provenance": "batch_policy_raw_repeat_result_v2"
    }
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


def test_scheduler_skips_seed2_when_seed1_policy_raw_does_not_win(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    def _fake_run(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_opportunistic_seed1",
            "artifact_id": "artifact_opportunistic_seed1",
            "manifest_path": "runtime_data/training_runs/seed1/manifest.json",
            "promotion_decision": {
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "incumbent",
                    "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                }
            },
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job",
        _fake_run,
    )
    task = DataUpdateTask(
        metadata={
            "trader_type": "opportunistic",
            "schedule_mode": "formal",
            "formal_repeat_runs": 2,
            "formal_repeat_selection_mode": "same_pool",
            "seed": 11,
        },
        task_id="task_repeat_seed1_loses",
        task_type=DataUpdateTaskType.RL_TRAINING,
        error_message="",
    )

    ok = _DummyScheduler()._execute_rl_training_task(task, "trace-seed1-loses")

    assert ok is True
    assert len(calls) == 1
    repeats = task.metadata.get("rl_training_repeats")
    assert isinstance(repeats, list)
    assert len(repeats) == 2
    skipped = repeats[1]
    assert isinstance(skipped, dict)
    assert skipped["status"] == "skipped"
    assert skipped["skip_reason"] == "primary_paired_policy_raw_compare_not_passed"


def test_scheduler_rl_training_task_skips_when_batch_runner_owns_trader_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_rl_training as rl_scheduler,
    )

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(rl_scheduler, "try_acquire_process_lock", lambda **_: None)
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job",
        lambda **kwargs: calls.append(dict(kwargs)),
    )

    task = DataUpdateTask(
        metadata={"trader_type": "stable", "schedule_mode": "formal"},
        task_id="task_duplicate_owner",
        task_type=DataUpdateTaskType.RL_TRAINING,
        error_message="",
    )

    ok = _DummyScheduler()._execute_rl_training_task(task, "trace-duplicate-owner")

    assert ok is True
    assert calls == []
    handling = task.metadata["rl_training_handling"]
    assert isinstance(handling, dict)
    assert handling["decision"] == "skipped_duplicate_active_owner"
    assert handling["lock_path"] == "runtime_data/tmp/locks/rl_training_batch__stable.lock"


def test_scheduler_rl_training_task_fails_closed_for_unknown_formal_trader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job",
        lambda **kwargs: calls.append(dict(kwargs)),
    )

    task = DataUpdateTask(
        metadata={"trader_type": "legacy_aggressive", "schedule_mode": "formal"},
        task_id="task_unknown_trader",
        task_type=DataUpdateTaskType.RL_TRAINING,
        error_message="",
    )

    ok = _DummyScheduler()._execute_rl_training_task(task, "trace-unknown-trader")

    assert ok is False
    assert calls == []
    assert task.error_message == "unsupported_formal_trader_type:legacy_aggressive"
    handling = task.metadata["rl_training_handling"]
    assert isinstance(handling, dict)
    assert handling["decision"] == "blocked"
    assert handling["reason"] == "unsupported_formal_trader_type"
