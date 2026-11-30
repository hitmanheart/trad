"""
文件路径：tests/unit/zservices/test_scheduler_rl_training_repeat.py
文件名：test_scheduler_rl_training_repeat.py
文件职责：保护 scheduler 的 RL 训练重复轮执行契约，确保正式调度也遵守 training_schedule 的 repeat 配置，而不是只在手工 runner 生效。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
    get_formal_rl_observation_schema_version,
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


@pytest.mark.parametrize("case", ["formal", "regression", "smoke", "diagnostic", "candidate_schema", "research_flag", "research_lane"])
def test_leaf_produces_effective_release_identity_before_training(
    monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zservices.training.rl_training_runtime_promotion import _evaluate_registry_write_gate

    formal_schema = get_formal_rl_observation_schema_version("stable")
    metadata: dict[str, object] = {
        "trader_type": "stable", "as_of_date": "2026-10-19",
        "schedule_mode": "smoke" if case == "smoke" else "regression" if case == "regression" else "formal",
        "formal_repeat_runs": 1, "smoke_repeat_runs": 1,
        "observation_schema_version": formal_schema,
    }
    if case == "diagnostic":
        metadata["diagnostic_only"] = True
    elif case == "candidate_schema":
        metadata["observation_schema_version"] = RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    elif case == "research_flag":
        metadata["research_only"] = True
    elif case == "research_lane":
        metadata["training_release_lane"] = "research_only"
    observed: list[dict[str, object]] = []

    def capture(**kwargs: object) -> dict[str, object]:
        effective = kwargs.get("extra_metadata")
        assert isinstance(effective, dict)
        observed.append(dict(effective))
        return {"success": True, "run_id": "no_learning"}

    monkeypatch.setattr("zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job", capture)
    task = DataUpdateTask(task_id="release_identity", task_type=DataUpdateTaskType.RL_TRAINING, metadata=metadata)
    assert _DummyScheduler()._execute_rl_training_task(task, "release") is True
    assert len(observed) == 1
    effective = observed[0]
    assert effective["observation_profile"] == effective["observation_schema_version"]
    assert effective["training_release_lane"] == ("formal_challenger" if case in {"formal", "regression"} else "research_only")
    assert effective["registry_write_enabled"] is False
    if case != "candidate_schema" and case != "smoke":
        assert effective["formal_observation_contract_required"] is True
    if case in {"formal", "regression"}:
        gate = _evaluate_registry_write_gate(
            promotion_decision={"promoted": True}, challenger_summary={"status": "ready"},
            runtime_metadata=effective,
        )
        assert gate["allowed"] is False
        assert gate["reason"] == "formal_challenger_policy_raw_qualification_missing"
    else:
        assert effective["disable_incumbent_continue"] is True
        assert effective["research_only"] is True
        assert Path(str(effective["runtime_dir"])).as_posix().startswith("runtime_data/research/rl_training_batches/")
    if case == "candidate_schema":
        assert effective["observation_schema_release_guard"] == "non_formal_schema_research_only"


@pytest.mark.parametrize("explicit_root", [False, True])
def test_leaf_research_release_identity_survives_serialized_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, explicit_root: bool,
) -> None:
    observed: list[dict[str, object]] = []

    def capture_failure(**kwargs: object) -> dict[str, object]:
        effective = kwargs.get("extra_metadata")
        assert isinstance(effective, dict)
        observed.append(dict(effective))
        return {"success": False, "error": "no_learning_probe"}

    monkeypatch.setattr("zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job", capture_failure)
    isolated_root = tmp_path / "runtime_data/research/rl_training_batches/user_choice/stable"
    metadata: dict[str, object] = {
        "trader_type": "stable", "as_of_date": "2026-10-19", "schedule_mode": "formal",
        "formal_repeat_runs": 1, "training_release_lane": "research_only",
    }
    if explicit_root:
        metadata["runtime_dir"] = str(isolated_root)
    task = DataUpdateTask(task_id="stable_research_retry", task_type=DataUpdateTaskType.RL_TRAINING, metadata=metadata)
    assert _DummyScheduler()._execute_rl_training_task(task, "first") is False
    task = DataUpdateTask(task_id=task.task_id, task_type=task.task_type, metadata=json.loads(json.dumps(task.metadata)))
    assert _DummyScheduler()._execute_rl_training_task(task, "retry") is False
    assert len(observed) == 2
    for key in ("runtime_dir", "training_release_lane", "registry_write_enabled", "disable_incumbent_continue"):
        assert observed[0][key] == observed[1][key]
    assert observed[1]["training_release_lane"] == "research_only"
    if explicit_root:
        assert Path(str(observed[1]["runtime_dir"])) == isolated_root


@pytest.mark.parametrize("case", ["normal", "missing", "old_date", "explicit"])
def test_leaf_smoke_keeps_dated_candidate_after_runtime_isolation(
    monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zservices.training import rl_training_runtime as runtime

    candidate = Path("runtime_data/candidate_history/2026-10-19_candidate_symbols_by_trader.json")
    candidate.parent.mkdir(parents=True)
    if case == "explicit":
        candidate = Path("runtime_data/research/frozen/explicit_candidate.json")
        candidate.parent.mkdir(parents=True)
    if case != "missing":
        candidate.write_text(json.dumps({
            "request": {"as_of_date": "2026-10-16" if case == "old_date" else "2026-10-19"},
            "candidate_symbols_by_trader": {"stable": ["000001.SZ"]},
        }), encoding="utf-8")
    # A newer latest snapshot must not supply input for the dated smoke.
    Path("runtime_data/candidate_symbols_by_trader.json").write_text(json.dumps({
        "request": {"as_of_date": "2099-01-01"},
        "candidate_symbols_by_trader": {"stable": ["999999.SZ"]},
    }), encoding="utf-8")
    metadata: dict[str, object] = {
        "trader_type": "stable", "as_of_date": "2026-10-19", "schedule_mode": "smoke",
        "smoke_repeat_runs": 1,
    }
    explicit_binding = {"status": "ready", "source": "explicit_research_input",
                        "candidate_snapshot_path": candidate.as_posix(), "expected_as_of_date": "2026-10-19"}
    if case == "explicit":
        metadata["candidate_snapshot_path"] = candidate.as_posix()
        metadata["research_candidate_snapshot_binding"] = explicit_binding
    feature_calls: list[bool] = []

    class ReachedFeatures(Exception):
        pass

    def stop_at_features(**kwargs: object) -> None:
        feature_calls.append(True)
        raise ReachedFeatures

    monkeypatch.setattr(runtime, "_metadata_initialize_fundamental_runtime", stop_at_features)
    task = DataUpdateTask(task_id="smoke_dated_input", task_type=DataUpdateTaskType.RL_TRAINING, metadata=metadata)
    if case in {"normal", "explicit"}:
        with pytest.raises(ReachedFeatures):
            _DummyScheduler()._execute_rl_training_task(task, "smoke_candidate")
        assert feature_calls == [True]
        assert task.metadata["candidate_snapshot_path"] == candidate.as_posix()
    else:
        assert _DummyScheduler()._execute_rl_training_task(task, "smoke_candidate") is False
        assert feature_calls == []
        expected_reason = "research_candidate_snapshot_not_ready" if case == "missing" else "candidate_snapshot_as_of_date_mismatch"
        assert expected_reason in task.error_message
    assert str(task.metadata["runtime_dir"]).startswith("runtime_data/research/rl_training_batches/")
    if case == "explicit":
        assert task.metadata["research_candidate_snapshot_binding"] == explicit_binding


@pytest.fixture(autouse=True)
def _isolate_training_baseline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    registry = tmp_path / "runtime_data/trader_rl_incumbent_registry.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"incumbents": {
        seat: {"artifact_id": f"{seat}_original"}
        for seat in ("stable", "trend", "opportunistic", "explorer")
    }}), encoding="utf-8")


@pytest.mark.parametrize("changed_seat", ["stable", "trend"])
def test_formal_second_seed_rechecks_target_before_feature_preparation(
    monkeypatch: pytest.MonkeyPatch, changed_seat: str,
) -> None:
    from zservices.training import rl_training_runtime as runtime

    registry = Path("runtime_data/trader_rl_incumbent_registry.json")
    frozen = registry.with_name("frozen_registry.json")
    frozen.write_bytes(registry.read_bytes())
    registry_data = json.loads(frozen.read_bytes())
    registry_data["incumbents"][changed_seat]["artifact_id"] = "replacement"
    registry.write_text(json.dumps(registry_data), encoding="utf-8")
    frozen_bytes = frozen.read_bytes()
    registry_bytes = registry.read_bytes()

    class ReachedFeaturePreparation(Exception):
        pass

    def stop_before_feature_preparation(**kwargs: object) -> None:
        raise ReachedFeaturePreparation

    monkeypatch.setattr(runtime, "_build_formal_candidate_snapshot_alignment", lambda **kwargs: {"status": "ready"})
    monkeypatch.setattr(runtime, "validate_explicit_formal_reference_selector_snapshot", lambda **kwargs: None)
    monkeypatch.setattr(runtime, "_metadata_initialize_fundamental_runtime", stop_before_feature_preparation)

    def run_second_seed() -> dict[str, object]:
        return runtime.run_scheduled_trader_rl_training_job(
            trader_type="trend",
            as_of_date="2026-11-27",
            extra_metadata={
                "runtime_dir": str(registry.parent),
                "schedule_mode": "formal",
                "observation_profile": get_formal_rl_observation_schema_version("trend"),
                "training_release_lane": "formal_challenger",
                "formal_repeat_confirmation_required": True,
                "repeat_index": 2,
                "relative_cross_seed_prior": {"identity": {"incumbent_artifact_id": "trend_original"}},
                "frozen_incumbent_registry_path": str(frozen),
            },
        )

    if changed_seat == "trend":
        result = run_second_seed()
        assert result["success"] is False
        assert result["error"] == "formal_repeat_frozen_incumbent_changed"
    else:
        with pytest.raises(ReachedFeaturePreparation):
            run_second_seed()
    assert frozen.read_bytes() == frozen_bytes
    assert registry.read_bytes() == registry_bytes


def test_scheduler_rl_training_task_respects_repeat_plan(monkeypatch: pytest.MonkeyPatch) -> None:

    from zservices.sector.sector_feature_provider import resolve_rl_sector_calibration_binding

    calibration_file = Path("runtime_data/sector_env_model_last.json")
    calibration_file.parent.mkdir(parents=True, exist_ok=True)
    calibration_file.write_text('{"calibration":{"heat_strength_high":0.23,"heat_strength_low":-0.19}}', encoding="utf-8")
    thresholds: list[float] = []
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
        thresholds.append(resolve_rl_sector_calibration_binding({})["heat_strength_high"])
        calibration_file.write_text('{"calibration":{"heat_strength_high":0.31,"heat_strength_low":-0.29}}', encoding="utf-8")
        calls.append(payload)
        idx = len(calls)
        # A concurrent publisher must not change this task's seed2 baseline.
        Path("runtime_data/trader_rl_incumbent_registry.json").write_text(
            json.dumps({"incumbents": {"stable": {"artifact_id": "new_current"}}}), encoding="utf-8",
        )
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
    # This test isolates scheduling; real OOS qualification has separate tests.
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_schedule.primary_policy_raw_repeat_preliminary_passed",
        lambda **kwargs: True,
    )

    task = DataUpdateTask(
        metadata={
            "trader_type": "stable",
            "window_days": 180,
            "as_of_date": "2026-10-19",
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
    assert thresholds == [0.23, 0.23]
    assert resolve_rl_sector_calibration_binding({})["heat_strength_high"] == 0.31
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
    frozen_path = Path(str(calls[0]["frozen_incumbent_registry_path"]))
    assert calls[1]["frozen_incumbent_registry_path"] == frozen_path.as_posix()
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    assert frozen["incumbents"]["stable"]["artifact_id"] == "stable_original"
    assert task.metadata["frozen_incumbent_registry_path"] == frozen_path.as_posix()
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
            "as_of_date": "2026-10-19",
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


@pytest.mark.parametrize("mode", ["formal", "regression"])
@pytest.mark.parametrize("retry_state", ["same_task", "reloaded_task", "missing", "malformed", "empty", "live_registry", "wrong_batch"])
def test_scheduler_formal_retry_never_rebinds_live_incumbent(
    monkeypatch: pytest.MonkeyPatch, retry_state: str, mode: str,
) -> None:
    calls: list[dict[str, object]] = []

    def run(**kwargs: object) -> dict[str, object]:
        metadata = kwargs.get("extra_metadata")
        assert isinstance(metadata, dict)
        calls.append(dict(metadata))
        return {"success": True, "run_id": "seed1", "promotion_decision": {}}

    monkeypatch.setattr("zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job", run)
    task = DataUpdateTask(task_id="retry_baseline", task_type=DataUpdateTaskType.RL_TRAINING,
                          metadata={"trader_type": "stable", "schedule_mode": mode, "as_of_date": "2026-10-19", "formal_repeat_runs": 2})
    scheduler = _DummyScheduler()
    assert scheduler._execute_rl_training_task(task, "first") is True
    frozen_path = Path(str(task.metadata["frozen_incumbent_registry_path"]))
    original = frozen_path.read_bytes()
    Path("runtime_data/trader_rl_incumbent_registry.json").write_text(
        json.dumps({"incumbents": {"stable": {"artifact_id": "later_champion"}}}), encoding="utf-8",
    )
    if retry_state == "reloaded_task":
        task = DataUpdateTask(task_id=task.task_id, task_type=task.task_type,
                              metadata={"trader_type": "stable", "schedule_mode": mode, "as_of_date": "2026-10-19", "formal_repeat_runs": 2})
    elif retry_state == "missing":
        frozen_path.unlink()
    elif retry_state == "malformed":
        frozen_path.write_text("{", encoding="utf-8")
    elif retry_state == "empty":
        frozen_path.write_text('{"incumbents": {}}', encoding="utf-8")
    elif retry_state == "live_registry":
        task.metadata["frozen_incumbent_registry_path"] = "runtime_data/trader_rl_incumbent_registry.json"
    elif retry_state == "wrong_batch":
        task.metadata["frozen_incumbent_registry_batch_id"] = "other_batch"
    ok = scheduler._execute_rl_training_task(task, "retry")
    if retry_state not in {"same_task", "reloaded_task"}:
        assert ok is False
        assert len(calls) == 1
        if retry_state == "missing":
            assert not frozen_path.exists()
        elif retry_state in {"malformed", "empty"}:
            assert frozen_path.read_bytes() != original
        else:
            assert frozen_path.read_bytes() == original
    else:
        assert ok is True
        assert len(calls) == 2
        assert calls[-1]["frozen_incumbent_registry_path"] == frozen_path.as_posix()
        assert frozen_path.read_bytes() == original


@pytest.mark.parametrize("mode", ["smoke", "formal"])
def test_scheduler_single_run_does_not_create_confirmation_snapshot(
    monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    calls: list[object] = []

    def run(**kwargs: object) -> dict[str, object]:
        calls.append(kwargs.get("extra_metadata"))
        return {"success": True, "run_id": "single"}

    monkeypatch.setattr("zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job", run)
    task = DataUpdateTask(task_id="single", task_type=DataUpdateTaskType.RL_TRAINING,
                          metadata={"trader_type": "stable", "schedule_mode": mode,
                                    "as_of_date": "2026-10-19",
                                    "formal_repeat_runs": 1, "smoke_repeat_runs": 1})
    assert _DummyScheduler()._execute_rl_training_task(task, "single") is True
    assert len(calls) == 1
    assert "frozen_incumbent_registry_path" not in task.metadata
    assert ("formal_candidate_snapshot_binding" in task.metadata) is (mode == "formal")
    assert not Path("runtime_data/tmp/rl_training_batch").exists()


@pytest.mark.parametrize("case", ["normal", "missing", "empty", "malformed", "missing_version", "old_date", "selector_drift"])
def test_factory_leaf_candidate_binding_reaches_real_alignment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_workflow_factory import SchedulerWorkflowFactory
    from zservices.training.rl_training_runtime import (
        _build_formal_candidate_snapshot_alignment,
        run_scheduled_trader_rl_training_job,
    )

    # Actual files and registry adapter; neither alignment nor binding is mocked.
    model_paths = {}
    for seat in ("stable", "trend", "opportunistic", "explorer"):
        model = tmp_path / f"{seat}.pkl"
        model.write_bytes(seat.encode())
        model_paths[seat] = str(model)
    manifest = tmp_path / "selector_manifest.json"
    manifest.write_text("{}", encoding="utf-8")

    class Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            return {"version_id": "selector-v1", "config": {"lgbm_ranker_model_paths": model_paths},
                    "metadata": {"manifest_path": str(manifest)}}

    monkeypatch.setattr("zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry", lambda **_: Registry())
    monkeypatch.setattr("zservices.trading.candidate_generation_config.index_service.load_effective_candidate_generation_config_readonly",
                        lambda *args, **kwargs: ({"limit": 10}, "cg-v1"))
    payload = {"request": {"as_of_date": "2026-10-16" if case == "old_date" else "2026-10-19",
                           "stock_selector_version_id": "selector-old" if case == "selector_drift" else "selector-v1"},
               "candidate_generation_version_id": "cg-v1", "candidate_symbols_by_trader": {"stable": ["000001.SZ"]}}
    path = Path("runtime_data/candidate_history/2026-10-19_candidate_symbols_by_trader.json")
    path.parent.mkdir(parents=True)
    if case == "missing_version":
        payload["request"].pop("stock_selector_version_id")
    if case != "missing":
        path.write_text("" if case == "empty" else "{" if case == "malformed" else json.dumps(payload), encoding="utf-8")
    # Mutable latest must never stand in for this canonical date.
    Path("runtime_data/candidate_symbols_by_trader.json").write_text(json.dumps({"request": {"as_of_date": "2099-01-01"}}), encoding="utf-8")
    Path("config").mkdir()
    Path("config/training_schedule.json").write_text(json.dumps({"stable": {
        "enabled": True, "frequency": "daily", "formal_repeat_runs": 1,
    }}), encoding="utf-8")
    tasks = []

    class Host:
        def create_task(self, task_type: DataUpdateTaskType, *, metadata: dict[str, object], **kwargs: object) -> DataUpdateTask:
            task = DataUpdateTask(task_id="factory_candidate", task_type=task_type, metadata=metadata)
            tasks.append(task)
            return task

    assert SchedulerWorkflowFactory(host=Host()).create_training_schedule_tasks(as_of_date="2026-10-19") == 1
    observed = []

    def forbid_features(**kwargs: object) -> None:
        pytest.fail("invalid candidate reached feature preparation")

    monkeypatch.setattr("zservices.training.rl_training_runtime._metadata_initialize_fundamental_runtime", forbid_features)

    def preflight_only(**kwargs: object) -> dict[str, object]:
        metadata = kwargs["extra_metadata"]
        assert isinstance(metadata, dict)
        alignment = _build_formal_candidate_snapshot_alignment(meta=metadata, runtime_dir=Path("runtime_data"), as_of_date=str(metadata["as_of_date"]))
        observed.append(alignment)
        if case != "normal":
            # Invoke the real runtime rejection, before feature loading/learning.
            result = run_scheduled_trader_rl_training_job(**kwargs)
            assert str(result["error"]).startswith("candidate_snapshot_alignment_blocked:")
            return result
        return {"success": alignment["status"] == "ready", "run_id": "no_learning", "error": alignment.get("reason")}

    monkeypatch.setattr("zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job", preflight_only)
    assert _DummyScheduler()._execute_rl_training_task(tasks[0], "factory") is (case == "normal")
    assert len(observed) == 1
    assert observed[0]["candidate_snapshot_path"] == path.as_posix()
    assert observed[0]["status"] == ("ready" if case == "normal" else "blocked")
    assert tasks[0].metadata["formal_candidate_snapshot_binding"]["status"] == "required"


@pytest.mark.parametrize("change", ["file", "date", "path", "version", "missing_then_added"])
def test_leaf_retry_preserves_original_candidate_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    runtime = tmp_path / "runtime_data"
    history = runtime / "stock_selection_history"
    history.mkdir()
    (history / "2026-10-19_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    candidate = runtime / "candidate_history/2026-10-19_candidate_symbols_by_trader.json"
    candidate.parent.mkdir()
    candidate.write_text(json.dumps({"stock_selector_version_id": "v1"} if change != "missing_then_added" else {}), encoding="utf-8")
    # Default canonical path is relative to the same project root.
    task = DataUpdateTask(task_id="candidate_retry", task_type=DataUpdateTaskType.RL_TRAINING,
                          metadata={"runtime_dir": str(runtime), "trader_type": "stable", "formal_repeat_runs": 1})
    calls = []

    def fail_before_learning(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs["extra_metadata"]))
        return {"success": False, "error": "preflight_only"}

    monkeypatch.setattr("zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job", fail_before_learning)
    assert _DummyScheduler()._execute_rl_training_task(task, "first") is False
    binding = dict(task.metadata["formal_candidate_snapshot_binding"])
    (history / "2026-10-20_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    candidate.write_text('{"stock_selector_version_id": "v2"}', encoding="utf-8")
    if change == "date":
        task.metadata["as_of_date"] = "2026-10-20"
    elif change == "path":
        task.metadata["candidate_snapshot_path"] = "runtime_data/other.json"
    elif change == "version":
        task.metadata["expected_candidate_stock_selector_version_id"] = "v2"
    # Exercise the serialized/reloaded task rather than only a live object.
    task = DataUpdateTask(task_id=task.task_id, task_type=task.task_type, metadata=json.loads(json.dumps(task.metadata)))
    assert _DummyScheduler()._execute_rl_training_task(task, "retry") is False
    assert task.metadata["formal_candidate_snapshot_binding"] == binding
    if change in {"date", "path", "version"}:
        assert len(calls) == 1
        assert "formal_candidate_binding_" in task.error_message
    else:
        assert len(calls) == 2
        assert calls[-1]["as_of_date"] == "2026-10-19"
        assert calls[-1].get("expected_candidate_stock_selector_version_id", "") == ("" if change == "missing_then_added" else "v1")


def test_leaf_retains_explicit_readonly_selector_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    binding = {"status": "required", "source": "explicit_readonly_current_selector_snapshot",
               "candidate_snapshot_path": "runtime_data/research/frozen/candidate.json",
               "expected_as_of_date": "2026-10-19", "expected_stock_selector_version_id": "frozen-v1",
               "source_snapshot_root": "runtime_data/research/frozen"}
    observed = []

    def no_learning(**kwargs: object) -> dict[str, object]:
        observed.append(kwargs["extra_metadata"])
        return {"success": True, "run_id": "explicit_no_learning"}

    monkeypatch.setattr("zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job", no_learning)
    task = DataUpdateTask(task_id="explicit", task_type=DataUpdateTaskType.RL_TRAINING, metadata={
        "trader_type": "stable", "as_of_date": "2026-10-19", "formal_repeat_runs": 1,
        "formal_candidate_snapshot_binding": binding,
    })
    assert _DummyScheduler()._execute_rl_training_task(task, "explicit") is True
    assert observed[0]["formal_candidate_snapshot_binding"] == binding
    assert observed[0]["expected_candidate_stock_selector_version_id"] == "frozen-v1"


@pytest.mark.parametrize("case", ["valid", "missing_root", "missing_day", "old_date", "version", "model_path", "missing_field", "short_calendar", "no_preroll", "read_failure", "canonical", "smoke", "direct_default", "direct_regression"])
def test_leaf_explicit_selector_preflight_precedes_features(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zservices.training import rl_training_runtime as runtime, rl_training_runtime_eval_flow_helpers as helpers

    days = [f"2026-07-{day:02d}" for day in range(1, 26)]
    replay_days = ["2026-06-30", *days]
    monkeypatch.setattr(helpers, "_resolve_formal_reference_trading_days", lambda **_: days[:-1] if case == "short_calendar" else days)
    monkeypatch.setattr(helpers, "_resolve_formal_reference_replay_trading_days", lambda **_: [] if case == "no_preroll" else replay_days)
    root = tmp_path / "frozen"
    root.mkdir()
    model = "/app/models/stable.pkl"
    for day in replay_days:
        if case == "missing_day" and day == days[4]:
            continue
        (root / f"{day}_stock_selection_by_trader.json").write_text(json.dumps({
            "as_of_date": "2000-01-01" if case == "old_date" and day == days[4] else day,
            "stock_selector_version_id": "v2" if case == "version" else "v1",
            "stock_selection_by_trader": {"stable": {"diagnostics": {"model_path": "/other.pkl" if case == "model_path" else model}}},
        }), encoding="utf-8")
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps({"stock_selection_by_trader": {"stable": {"diagnostics": {"model_path": model}}}}), encoding="utf-8")
    if case == "version":
        # Legacy snapshots without seat paths use the aggregate version check.
        candidate.write_text("{}", encoding="utf-8")
    binding = {"status": "required", "source": "explicit_readonly_current_selector_snapshot",
               "candidate_snapshot_path": str(candidate), "expected_as_of_date": days[-1],
               "expected_stock_selector_version_id": "v1",
               "source_snapshot_root": str(root / "missing" if case == "missing_root" else root)}
    if case == "missing_field":
        binding.pop("source_snapshot_root")
    if case == "canonical":
        binding["source"] = "candidate_history_canonical_by_as_of_date"
        binding.pop("source_snapshot_root")
    if case == "read_failure":
        def read_failure(**kwargs: object) -> dict[str, object]:
            raise OSError("isolated_read_failure")
        monkeypatch.setattr(helpers, "_resolve_formal_reference_current_selector_snapshot_root", read_failure)
    # Candidate alignment is independently covered above. Isolate the subsequent
    # real root resolver and stop at the first feature entry, never learning.
    monkeypatch.setattr(runtime, "_build_formal_candidate_snapshot_alignment", lambda **_: {"status": "ready"})

    class ReachedFeatures(Exception):
        pass

    feature_calls = []

    def stop_at_features(**kwargs: object) -> None:
        feature_calls.append(True)
        raise ReachedFeatures

    monkeypatch.setattr(runtime, "_metadata_initialize_fundamental_runtime", stop_at_features)
    task = DataUpdateTask(task_id="explicit_preflight", task_type=DataUpdateTaskType.RL_TRAINING, metadata={
        "trader_type": "stable", "as_of_date": days[-1], "formal_repeat_runs": 1, "smoke_repeat_runs": 1,
        "schedule_mode": "smoke" if case == "smoke" else "formal",
        "formal_candidate_snapshot_binding": binding,
    })
    if case in {"direct_default", "direct_regression"}:
        binding.pop("source_snapshot_root")
        task.metadata.pop("schedule_mode")
        if case == "direct_regression":
            task.metadata["mode"] = "regression"
        result = runtime.run_scheduled_trader_rl_training_job(trader_type="stable", extra_metadata=task.metadata)
        assert result["success"] is False
        assert result["error"] == "formal_current_selector_snapshot_binding_incomplete"
        assert feature_calls == []
        return
    if case in {"valid", "canonical", "smoke"}:
        with pytest.raises(ReachedFeatures):
            _DummyScheduler()._execute_rl_training_task(task, "preflight")
        assert feature_calls == [True]
    else:
        for attempt in range(2):
            assert _DummyScheduler()._execute_rl_training_task(task, f"preflight_{attempt}") is False
            assert feature_calls == []
        assert task.error_message


def test_policy_raw_oos_handler_reuses_existing_cli_without_training(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from types import SimpleNamespace

    from share.types import TaskStatus
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_rl_training as rl_training_module,
    )

    monkeypatch.chdir(tmp_path)
    run_dir = Path("runtime_data/training_runs/run1")
    request_path = run_dir / "policy_raw_compare/oos_recheck_20261030_test/policy_raw_compare_request.json"
    result_path = request_path.parent / "policy_raw_compare_result.json"
    request_payload = {
        "run_id": "run1", "evaluation_end_date": "2026-10-30", "trader_type": "trend",
    }
    request_path.parent.mkdir(parents=True)
    request_path.write_text(json.dumps(request_payload), encoding="utf-8")
    request_digest = hashlib.sha256(
        json.dumps(request_payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    ).hexdigest()
    result_path.write_text(
        json.dumps({
            "status": "ready",
            "record_type": "research_only_policy_raw_compare_result",
            "request_sha256": request_digest,
        }), encoding="utf-8",
    )

    command_calls: list[list[str]] = []

    def run(command: list[str], **_: object) -> SimpleNamespace:
        command_calls.append(command)
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "status": "ready",
                "request_path": request_path.as_posix(),
                "result_path": result_path.as_posix(),
            }),
        )

    monkeypatch.setattr(rl_training_module.subprocess, "run", run)
    task = DataUpdateTask(
        task_id="oos-job",
        task_type=DataUpdateTaskType.RL_POLICY_RAW_OOS_RECHECK,
        metadata={
            "training_run_id": "run1",
            "run_dir": run_dir.as_posix(),
            "evaluation_end_date": "2026-10-30",
            "trader_type": "trend",
            "research_only": True,
            "no_promotion": True,
            "registry_write_enabled": False,
        },
    )

    assert rl_training_module._execute_rl_policy_raw_oos_recheck(
        SimpleNamespace(), task, "trace-oos",
    ) is True
    assert len(command_calls) == 1
    command = command_calls[0]
    assert Path(command[1]) == Path(__file__).resolve().parents[3] / "tools" / "run_rl_training_from_schedule.py"
    assert "--execute-oos-recheck" in command
    assert "--mode" not in command
    assert task.metadata["policy_raw_oos_recheck"]["result_path"].endswith(
        "policy_raw_compare_result.json"
    )
    assert task.status != TaskStatus.FAILED


@pytest.mark.parametrize("cli_status", ["blocked", "failed"])
def test_policy_raw_oos_handler_marks_cli_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cli_status: str,
) -> None:
    from types import SimpleNamespace

    from share.types import TaskStatus
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_rl_training as rl_training_module,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        rl_training_module.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=2,
            stdout=json.dumps({"status": cli_status, "reason": "window_not_mature"}),
        ),
    )
    task = DataUpdateTask(
        task_id="oos-failed",
        task_type=DataUpdateTaskType.RL_POLICY_RAW_OOS_RECHECK,
        metadata={
            "training_run_id": "run1",
            "run_dir": "runtime_data/training_runs/run1",
            "evaluation_end_date": "2026-10-30",
            "research_only": True,
            "no_promotion": True,
            "registry_write_enabled": False,
        },
    )

    assert rl_training_module._execute_rl_policy_raw_oos_recheck(
        object(), task, "trace-oos-failed",
    ) is False
    assert task.status == TaskStatus.FAILED
    assert task.error_message is not None


def test_policy_raw_oos_handler_rejects_ready_result_outside_run_scope(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from types import SimpleNamespace

    from share.types import TaskStatus
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_rl_training as rl_training_module,
    )

    monkeypatch.chdir(tmp_path)
    outside_request = tmp_path / "outside_request.json"
    outside_result = tmp_path / "outside_result.json"
    outside_request.write_text(json.dumps({"run_id": "run1"}), encoding="utf-8")
    outside_result.write_text(json.dumps({"status": "ready"}), encoding="utf-8")
    monkeypatch.setattr(
        rl_training_module.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "status": "ready",
                "request_path": str(outside_request),
                "result_path": str(outside_result),
            }),
        ),
    )
    task = DataUpdateTask(
        task_id="oos-invalid-result",
        task_type=DataUpdateTaskType.RL_POLICY_RAW_OOS_RECHECK,
        metadata={
            "training_run_id": "run1",
            "run_dir": "runtime_data/training_runs/run1",
            "evaluation_end_date": "2026-10-30",
            "research_only": True,
            "no_promotion": True,
            "registry_write_enabled": False,
        },
    )

    assert rl_training_module._execute_rl_policy_raw_oos_recheck(
        object(), task, "trace-oos-invalid-result",
    ) is False
    assert task.status == TaskStatus.FAILED
    assert task.error_message == "policy_raw_oos_recheck_ready:policy_raw_oos_result_identity_invalid"
