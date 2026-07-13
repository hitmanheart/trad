import json
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS,
)
from tools.rl_training_schedule_audit_helpers import _latest_snapshot_trade_date_ymd_from_receipts
from tools.run_rl_training_from_schedule import (
    _apply_style_divergence_manifest_metadata,
    _build_active_task_payload_from_parallel_event,
    _build_behavior_profile_from_style_metrics,
    _build_behavior_profile_summary_line,
    _build_compare_score_weight_audit,
    _build_curriculum_window_design_preflight,
    _build_parallel_child_command,
    _build_prewarm_trader_symbol_inputs,
    _build_research_action_space_override_block,
    _build_reward_candidate_pack_summary,
    _build_stock_selection_quality_quickcheck,
    _build_style_divergence_report,
    _build_trader_plan_context,
    _build_training_preflight_summary,
    _build_training_schedule_profile_audit,
    _extract_child_batch_payload,
    _parse_batch_stdout,
    _prewarm_ohlcv_cache_for_batch,
    _role_contract_fields_for_trader,
    _trigger_training_post_eval_cloud_review_for_batch,
)


def _as_str_object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _patch_scheduled_training_job(monkeypatch, mod: object, fake_job: object) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.setattr(mod, "run_scheduled_trader_rl_training_job", fake_job)
    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", fake_job)


def _build_args(**overrides: object) -> Namespace:
    payload = {
        "device": "cpu",
        "seed": 42,
        "reuse_selection_from_run_id": "",
        "compare_baseline_run_id": "",
        "force_disable_fundamental": False,
        "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "observation_schema_version": "",
        "research_action_space_family": "",
        "allow_diagnostic_schedule": False,
        "smoke_eval_episodes": 1,
        "smoke_stage1_timesteps": 512,
        "smoke_stage2_timesteps": 256,
        "smoke_invalid_action_penalty": None,
        "trader_types": "stable,trend",
        "max_parallel_traders": 2,
        "max_broad_symbols": None,
        "max_fine_symbols": None,
    }
    payload.update(overrides)
    return Namespace(**payload)


def test_build_parallel_child_command_forces_single_trader_inner_run() -> None:
    args = _build_args(compare_baseline_run_id="stable=run_a")

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-03-22",
        mode="formal",
    )

    assert "--inner-child-run" in out
    assert "--max-parallel-traders" in out
    idx = out.index("--max-parallel-traders")
    assert out[idx + 1] == "1"
    assert "--compare-baseline-run-id" in out


def test_build_parallel_child_command_propagates_allow_diagnostic_schedule() -> None:
    args = _build_args(allow_diagnostic_schedule=True)

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diag_schedule.json"),
        as_of_date="2026-03-22",
        mode="formal",
    )

    assert "--allow-diagnostic-schedule" in out


def test_build_parallel_child_command_propagates_new_standard_precheck() -> None:
    args = _build_args()
    args.new_standard_precheck = True

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-03-22",
        mode="smoke",
    )

    assert "--new-standard-precheck" in out


def test_build_parallel_child_command_propagates_explicit_pool_limits() -> None:
    args = _build_args(max_broad_symbols=24, max_fine_symbols=48)

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-07-10",
        mode="formal",
    )

    assert out[out.index("--max-broad-symbols") + 1] == "24"
    assert out[out.index("--max-fine-symbols") + 1] == "48"


def test_build_parallel_child_command_propagates_research_action_space_family() -> None:
    args = _build_args(research_action_space_family="bucketed_target_position")

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diagnostic_schedule.json"),
        as_of_date="2026-07-10",
        mode="smoke",
    )

    assert out[out.index("--research-action-space-family") + 1] == "bucketed_target_position"


def test_research_action_space_override_allows_explicit_formal_research() -> None:
    out = _build_research_action_space_override_block(
        args=_build_args(mode="formal", research_action_space_family="bucketed_target_position"),
        sched={"__schedule_meta__": {}},
    )

    assert out is None


def test_research_action_space_override_allows_diagnostic_formal_schedule() -> None:
    out = _build_research_action_space_override_block(
        args=_build_args(mode="formal", research_action_space_family="bucketed_target_position"),
        sched={"__schedule_meta__": {"diagnostic_only": True}},
    )

    assert out is None


def test_build_trader_plan_context_smoke_clamps_to_small_budgets() -> None:
    args = _build_args()
    cfg = {
        "window_days": 730,
        "stage1_timesteps": 1_000_000,
        "stage2_timesteps": 400_000,
        "cold_start_stage1_timesteps": 1_000_000,
        "cold_start_stage2_timesteps": 400_000,
        "disable_incumbent_continue": True,
    }

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch123",
        as_of_date="2026-05-27",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["stage1_timesteps"] == 512
    assert meta["stage2_timesteps"] == 256
    assert planned["meta"]["stage1_timesteps"] == 512
    assert planned["meta"]["stage2_timesteps"] == 256


def test_build_trader_plan_context_records_explicit_formal_pool_limits() -> None:
    args = _build_args(max_broad_symbols=24, max_fine_symbols=48)
    cfg = {"max_broad_symbols": 240, "max_fine_symbols": 360}

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_pool_override",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["max_broad_symbols"] == 24
    assert meta["max_fine_symbols"] == 48
    assert meta["max_broad_symbols_source"] == "cli_explicit_override"
    assert planned["meta"]["max_fine_symbols_source"] == "cli_explicit_override"


def test_build_trader_plan_context_records_research_action_space_override() -> None:
    args = _build_args(research_action_space_family="bucketed_target_position")
    cfg = {"action_space_family": "continuous_target_position"}

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch_bucketed_research",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["action_space_family"] == "bucketed_target_position"
    assert meta["action_space_family_source"] == "cli_research_override"
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert planned["meta"]["action_space_family_source"] == "cli_research_override"


def test_build_reward_candidate_pack_summary_marks_formalized_pack_as_formal_default() -> None:
    out = _build_reward_candidate_pack_summary(
        manifest_meta={
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "stable_reward_regression_v2",
            "compare_baseline_run_id": "rl_stable_baseline_001",
        },
        trader_type="stable",
    )

    assert out is not None
    assert out["status"] == "formalized_default_pack"
    assert out["pack_id"] == "stable_reward_regression_v2"
    assert "已批准并并入正式默认训练入口" in str(out["summary_line"])


def test_build_active_task_payload_from_parallel_event_marks_remaining_wave_traders_active() -> None:
    out = _build_active_task_payload_from_parallel_event(
        event={
            "event": "trader_completed",
            "wave_index": 1,
            "wave_traders": ["stable", "trend"],
            "completed_traders": ["stable"],
            "remaining_traders": ["trend", "opportunistic"],
            "trader": "stable",
            "returncode": 0,
            "effective_max_parallel_traders": 2,
        },
        total_traders=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["completed_units"] == 1
    assert out["active_traders"] == ["trend"]
    assert out["last_event"] == "trader_completed"
    assert out["effective_max_parallel_traders"] == 2


def test_parse_batch_stdout_ignores_leading_logs_and_extracts_result_json() -> None:
    raw = "\n".join(
        [
            "2026-04-12 00:00:00 - trainer - INFO - start child",
            '{"status": "success", "batch_id": "batch_x", "result_path": "runtime_data/tmp/rl_training_batch/batch_x.json"}',
        ]
    )

    out = _parse_batch_stdout(raw)

    assert out["status"] == "success"
    assert out["batch_id"] == "batch_x"
    assert out["result_path"] == "runtime_data/tmp/rl_training_batch/batch_x.json"


def test_extract_child_batch_payload_prefers_result_path_when_stdout_has_logs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "batch_x.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps({"batch_id": "batch_x", "results_by_trader_type": {"stable": {"status": "done"}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    raw = "\n".join(
        [
            "2026-04-12 00:00:00 - trainer - INFO - start child",
            json.dumps({"status": "success", "batch_id": "batch_x", "result_path": result_path.as_posix()}, ensure_ascii=False),
        ]
    )

    batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": raw})

    assert batch_result_path == result_path
    assert batch_obj["batch_id"] == "batch_x"
    assert batch_obj["results_by_trader_type"]["stable"]["status"] == "done"


def test_build_trader_plan_context_builds_two_formal_repeats() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 2,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch123",
        as_of_date="2026-03-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert planned["trader_type"] == "stable"
    assert len(repeat_plan) == 2
    assert repeat_plan[0]["seed"] == 42
    assert repeat_plan[1]["seed"] == 43
    assert repeat_plan[0]["repeat_selection_mode"] == "new_pool"
    assert repeat_plan[1]["repeat_selection_mode"] == "same_pool"


def test_build_trader_plan_context_single_repeat_with_explicit_reuse_marks_same_pool() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 365,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_samepool",
        as_of_date="2026-06-16",
        reuse_selection_map={"trend": "rl_trend_baseline_001"},
        compare_baseline_map={"trend": "rl_trend_baseline_001"},
    )

    assert str(meta.get("selection_reuse_run_id") or "") == "rl_trend_baseline_001"
    assert str(meta.get("compare_baseline_run_id") or "") == "rl_trend_baseline_001"
    assert planned["repeat_plan"][0]["repeat_selection_mode"] == "same_pool"
    assert repeat_plan[0]["repeat_selection_mode"] == "same_pool"


def test_build_trader_plan_context_marks_selection_artifact_path_as_reuse() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    selection_path = (
        "/app/runtime_data/experiments/optuna/study/trial_runtime/trial_000/"
        "training_runs/rl_trend_trial/selection_symbols.json"
    )
    cfg = {
        "window_days": 365,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
        "selection_artifact_path": selection_path,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_selection_artifact",
        as_of_date="2026-07-03",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["selection_reuse_required"] is True
    assert meta["selection_artifact_path"] == selection_path
    assert "选股池=复用" in str(meta["selection_reuse_summary_line"])
    assert selection_path in str(meta["selection_reuse_summary_line"])
    assert planned["meta"]["selection_reuse_required"] is True
    assert planned["repeat_plan"][0]["repeat_selection_mode"] == "same_pool"
    assert repeat_plan[0]["repeat_selection_mode"] == "same_pool"


def test_build_trader_plan_context_current_formal_baseline_align_forces_scratch_confirm_and_baseline_manifest(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    baseline_manifest = (
        tmp_path
        / "runtime_data"
        / "training_runs"
        / "rl_explorer_20260620_085646_8276"
        / "manifest.json"
    )
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_explorer_20260620_085646_8276",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 365,
        "formal_repeat_runs": 2,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
        "disable_incumbent_continue": False,
        "request_source": "goal_current_formal_baseline_align",
        "request_purpose": "explorer_same_day_current_formal_baseline_evidence",
    }

    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="explorer",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_explorer_confirm",
        as_of_date="2026-06-20",
        reuse_selection_map={},
        compare_baseline_map={"explorer": "rl_explorer_20260620_085646_8276"},
    )

    assert meta["disable_incumbent_continue"] is True
    assert meta["compare_baseline_run_id"] == "rl_explorer_20260620_085646_8276"
    assert (
        meta["compare_baseline_manifest_path"]
        == "/app/runtime_data/training_runs/rl_explorer_20260620_085646_8276/manifest.json"
    )
    assert meta["compare_baseline_as_of_date"] == "2026-06-20"


def test_compare_baseline_current_window_preflight_blocks_stale_baseline(tmp_path, monkeypatch) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    baseline_manifest = tmp_path / "runtime_data" / "training_runs" / "rl_stable_old_001" / "manifest.json"
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_old_001",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = mod._build_compare_baseline_current_window_preflight(
        compare_baseline_map={"stable": "rl_stable_old_001"},
        traders=["stable"],
        as_of_date="2026-06-22",
        diagnostic_only=False,
    )

    assert out is not None
    assert out["reason"] == "compare_baseline_as_of_date_mismatch_preflight"
    assert out["current_as_of_date"] == "2026-06-22"
    assert out["mismatches"][0]["compare_baseline_as_of_date"] == "2026-06-20"


def test_resolve_compare_baseline_manifest_metadata_reads_optuna_trial_run_id(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    baseline_manifest = (
        tmp_path
        / "runtime_data"
        / "experiments"
        / "optuna"
        / "study_a"
        / "trial_runtime"
        / "trial_000"
        / "training_runs"
        / "rl_trend_trial"
        / "manifest.json"
    )
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_trend_trial",
                "as_of_date": "2026-07-03",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    manifest_path, as_of_date = mod._resolve_compare_baseline_manifest_metadata_from_run_id(
        "rl_trend_trial"
    )

    assert (
        manifest_path
        == "/app/runtime_data/experiments/optuna/study_a/trial_runtime/trial_000/training_runs/rl_trend_trial/manifest.json"
    )
    assert as_of_date == "2026-07-03"


def test_build_training_preflight_or_blocked_short_circuits_on_stale_compare_baseline(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    baseline_manifest = tmp_path / "runtime_data" / "training_runs" / "rl_stable_old_001" / "manifest.json"
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_old_001",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=_build_args(),
        sched={},
        sched_path=Path("config/training_schedule.json"),
        traders=["stable"],
        batch_id="batch_preflight_guard",
        as_of_date="2026-06-22",
        reuse_selection_map={},
        compare_baseline_map={"stable": "rl_stable_old_001"},
    )

    assert blocked is not None
    assert blocked["reason"] == "compare_baseline_as_of_date_mismatch_preflight"
    assert training_preflight["status"] == "blocked"
    assert training_preflight["summary"]["market_env_status"] == "blocked_compare_baseline_preflight"


def test_build_training_preflight_or_blocked_blocks_invalid_curriculum_window_design(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"status": "ready", "ready": True, "effective_source": "cache"},
    )
    monkeypatch.setattr(
        mod,
        "_ensure_latest_trading_plan_input_consistency",
        lambda **kwargs: {
            "status": "ready",
            "latest_plan_window_end": "2026-06-22",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "refresh_status": "not_needed",
            "blocked": False,
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_build_stock_selection_quality_quickcheck",
        lambda trader_types: {
            "status": "ready",
            "recommended_action": "continue",
            "stop_training_recommended": False,
            "severe_traders": [],
            "warning_traders": [],
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )

    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=_build_args(dry_run=False, mode="formal", inner_child_run=False),
        sched={
            "stable": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 25,
                "window_size": 30,
            }
        },
        sched_path=Path("config/training_schedule.json"),
        traders=["stable"],
        batch_id="batch_curriculum_guard",
        as_of_date="2026-06-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert blocked is not None
    assert blocked["reason"] == "curriculum_window_design_invalid"
    assert training_preflight["curriculum_window_design"]["status"] == "blocked"
    assert training_preflight["summary"]["curriculum_window_design_status"] == "blocked"


def test_build_trader_plan_context_cli_schema_overrides_schedule_profile() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch123",
        as_of_date="2026-05-07",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert meta["observation_profile"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert planned["meta"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert repeat_plan[0]["extra_metadata"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS


def test_build_trader_plan_context_marks_new_standard_precheck() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    args.new_standard_precheck = True
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="explorer",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch_precheck_001",
        as_of_date="2026-03-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["new_standard_precheck"] is True
    assert "不作为正式赚钱结论" in str(meta.get("new_standard_precheck_summary_line") or "")
    assert meta["new_standard_precheck_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck"
    assert planned["meta"]["new_standard_precheck"] is True


def test_build_trader_plan_context_keeps_reward_candidate_pack_metadata() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v1",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="opportunistic",
        cfg=cfg,
        args=args,
        mode="regression",
        batch_id="batch_reward_card_1",
        as_of_date="2026-05-23",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["optimization_lane"] == "reward_candidate"
    assert meta["optimization_pack_id"] == "opportunistic_reward_regression_v1"
    assert planned["meta"]["optimization_pack_id"] == "opportunistic_reward_regression_v1"
    assert repeat_plan[0]["extra_metadata"]["optimization_pack_id"] == "opportunistic_reward_regression_v1"


def test_build_trader_plan_context_keeps_reward_candidate_pack_metadata_v2a() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v2a",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="opportunistic",
        cfg=cfg,
        args=args,
        mode="regression",
        batch_id="batch_reward_card_2a",
        as_of_date="2026-05-23",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["optimization_lane"] == "reward_candidate"
    assert meta["optimization_pack_id"] == "opportunistic_reward_regression_v2a"
    assert planned["meta"]["optimization_pack_id"] == "opportunistic_reward_regression_v2a"
    assert repeat_plan[0]["extra_metadata"]["optimization_pack_id"] == "opportunistic_reward_regression_v2a"


def test_trigger_training_post_eval_cloud_review_for_batch_uses_batch_signature(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def _fake_cloud_review_auto_if_source_fresh(**kwargs):
        captured.update(kwargs)
        return {"status": "ok", "review_scene": "training_post_eval"}

    monkeypatch.setattr(
        "zservices.review.cloud_review_auto_service.run_cloud_review_auto_if_source_fresh",
        _fake_cloud_review_auto_if_source_fresh,
    )

    out = _trigger_training_post_eval_cloud_review_for_batch(
        as_of_date="2026-04-12",
        batch_results={
            "batch_id": "batch_xyz",
            "result_path": "runtime_data/tmp/rl_training_batch/batch_xyz.json",
            "results_by_trader_type": {
                "stable": {"status": "done"},
                "trend": {"status": "planned"},
                "explorer": {"status": "done"},
            },
        },
        trigger_source="unit_test",
    )

    assert out == {
        "generated": True,
        "status": "ok",
        "review_scene": "training_post_eval",
        "completed_traders": ["explorer", "stable"],
    }
    assert captured["review_scene"] == "training_post_eval"
    assert captured["producer_task_type"] == "training_post_eval"
    assert captured["source_signature"] == "2026-04-12|batch_xyz|explorer,stable"
    assert captured["source_meta"] == {
        "batch_id": "batch_xyz",
        "result_path": "runtime_data/tmp/rl_training_batch/batch_xyz.json",
        "completed_traders": ["explorer", "stable"],
        "trigger_source": "unit_test",
    }


def test_build_training_preflight_summary_uses_market_env_status_ready_when_ready_flag_absent() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {
                "status": "ready",
                "calendar_gap_days_vs_as_of_date": 1,
            },
            "market_env_cache_targets": {
                "index_symbols": ["000001.SH"],
                "lookback_days": 120,
            },
            "market_env_daily_facts": {
                "status": "ready",
                "success": True,
                "source": "existing_cache",
            },
        }
    )

    assert out["index_daily_status"] == "ready"
    assert out["market_env_ready"] is True
    assert out["market_env_status"] == "ready"
    assert out["market_env_effective_source"] == "existing_cache"


def test_build_training_preflight_summary_includes_ohlcv_prewarm_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "ohlcv_prewarm": {
                "status": "ready",
                "requested_symbols": 120,
                "loaded_symbols": 118,
                "wall_seconds": 3.25,
            },
        }
    )

    assert out["ohlcv_prewarm_status"] == "ready"
    assert out["ohlcv_prewarm_requested_symbols"] == 120
    assert out["ohlcv_prewarm_loaded_symbols"] == 118
    assert out["ohlcv_prewarm_wall_seconds"] == 3.25


def test_build_training_preflight_summary_includes_plan_input_consistency_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "plan_input_consistency": {
                "status": "ready",
                "latest_plan_window_end": "2026-03-22",
                "stale_plan_inputs": False,
                "refresh_status": "refreshed_ok",
                "stale_traders": [],
            },
        }
    )

    assert out["plan_input_consistency_status"] == "ready"
    assert out["plan_input_consistency_window_end"] == "2026-03-22"
    assert out["plan_input_consistency_stale"] is False
    assert out["plan_input_consistency_refresh_status"] == "refreshed_ok"
    assert out["plan_input_consistency_stale_trader_count"] == 0


def test_build_training_preflight_summary_includes_selector_quality_quickcheck_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "stock_selection_quality_quickcheck": {
                "status": "warning",
                "recommended_action": "manual_review_before_extra_budget",
                "stop_training_recommended": False,
                "severe_traders": ["stable"],
                "warning_traders": ["opportunistic"],
                "summary_line": "selector 快检提示 stable 持续偏弱",
            },
        }
    )

    assert out["selector_quality_quickcheck_status"] == "warning"
    assert out["selector_quality_quickcheck_recommended_action"] == "manual_review_before_extra_budget"
    assert out["selector_quality_quickcheck_stop_training_recommended"] is False
    assert out["selector_quality_quickcheck_severe_trader_count"] == 1
    assert out["selector_quality_quickcheck_warning_trader_count"] == 1
    assert "stable" in out["selector_quality_quickcheck_summary_line"]


def test_build_training_preflight_summary_includes_curriculum_window_design_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "curriculum_window_design": {
                "status": "attention",
                "blocked_traders": [],
                "warning_traders": ["stable"],
                "summary_line": "stable current window 被 min_rows_required 放大",
            },
        }
    )

    assert out["curriculum_window_design_status"] == "attention"
    assert out["curriculum_window_design_blocked_trader_count"] == 0
    assert out["curriculum_window_design_warning_trader_count"] == 1
    assert "stable" in out["curriculum_window_design_summary_line"]


def test_build_training_preflight_summary_includes_compare_baseline_advisory_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "compare_baseline_advisory": {
                "status": "warning",
                "reason": "implicit_registry_compare_baseline_as_of_date_mismatch",
                "traders": [{"trader_type": "explorer"}],
                "summary_line": "旧 registry baseline 只算训练内对照，不算当前公平基线",
            },
        }
    )

    assert out["compare_baseline_advisory_status"] == "warning"
    assert out["compare_baseline_advisory_reason"] == "implicit_registry_compare_baseline_as_of_date_mismatch"
    assert out["compare_baseline_advisory_trader_count"] == 1
    assert "当前公平基线" in out["compare_baseline_advisory_summary_line"]


def test_build_training_preflight_or_blocked_warns_when_registry_baseline_is_stale_but_implicit(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-06-24T00:00:00Z",
                "incumbents": {
                    "explorer": {
                        "artifact_id": "trader_rl_explorer_old",
                        "trader_type": "explorer",
                        "as_of_date": "2026-06-17",
                        "manifest_path": "/app/runtime_data/training_runs/rl_explorer_old/manifest.json",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"status": "ready", "ready": True, "effective_source": "cache"},
    )
    monkeypatch.setattr(
        mod,
        "_ensure_latest_trading_plan_input_consistency",
        lambda **kwargs: {
            "status": "ready",
            "latest_plan_window_end": "2026-06-22",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "refresh_status": "not_needed",
            "blocked": False,
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_build_stock_selection_quality_quickcheck",
        lambda trader_types: {
            "status": "ready",
            "recommended_action": "continue",
            "stop_training_recommended": False,
            "severe_traders": [],
            "warning_traders": [],
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )

    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=_build_args(dry_run=False, mode="formal", inner_child_run=False, trader_types="explorer"),
        sched={"explorer": {"window_days": 80, "recent_adaptation_window_days": 30, "current_market_window_days": 30}},
        sched_path=Path("config/training_schedule.json"),
        traders=["explorer"],
        batch_id="batch_registry_advisory",
        as_of_date="2026-06-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert blocked is None
    advisory = dict(training_preflight.get("compare_baseline_advisory") or {})
    assert advisory["status"] == "warning"
    assert advisory["reason"] == "implicit_registry_compare_baseline_as_of_date_mismatch"
    assert advisory["traders"][0]["compare_baseline_as_of_date"] == "2026-06-17"
    assert "25d formal-current" in str(advisory["summary_line"])
    summary = dict(training_preflight.get("summary") or {})
    assert summary["compare_baseline_advisory_status"] == "warning"
    assert summary["compare_baseline_advisory_trader_count"] == 1


def test_build_curriculum_window_design_preflight_blocks_tiny_recent_window() -> None:
    out = _build_curriculum_window_design_preflight(
        sched={
            "stable": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 25,
                "window_size": 30,
            }
        },
        traders=["stable"],
    )

    assert out["status"] == "blocked"
    assert out["blocked"] is True
    assert out["blocked_traders"] == ["stable"]
    stable = out["by_trader"]["stable"]
    assert stable["status"] == "blocked"
    assert any("configured_recent_window_30d_not_larger_than_window_size_30d" == item for item in stable["blocking_reasons"])


def test_build_curriculum_window_design_preflight_warns_when_reward_horizon_exceeds_effective_window() -> None:
    out = _build_curriculum_window_design_preflight(
        sched={
            "explorer": {
                "window_days": 80,
                "recent_adaptation_window_days": 45,
                "current_market_window_days": 45,
                "window_size": 30,
                "min_rows_required": 32,
                "reward_shaping_config": {
                    "multi_horizon_return_weights": {"h20": 0.5, "h60": 0.2},
                },
            }
        },
        traders=["explorer"],
    )

    assert out["status"] == "attention"
    assert out["blocked"] is False
    assert out["warning_traders"] == ["explorer"]
    explorer = out["by_trader"]["explorer"]
    assert explorer["effective_recent_steps"] == 15
    assert any("reward_horizon_60d_exceeds_effective_recent_window_45d" == item for item in explorer["warning_reasons"])


def test_build_curriculum_window_design_preflight_accepts_aligned_current_schedule_window() -> None:
    out = _build_curriculum_window_design_preflight(
        sched={
            "stable": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 30,
                "window_size": 20,
                "min_rows_required": 30,
                "reward_shaping_config": {
                    "multi_horizon_return_weights": {"h5": 0.1, "h10": 0.25, "h20": 0.5, "h60": 0.0},
                },
            }
        },
        traders=["stable"],
    )

    assert out["status"] == "ready"
    stable = out["by_trader"]["stable"]
    assert stable["effective_current_market_window_days"] == 30
    assert stable["effective_current_steps"] == 10
    assert stable["blocking_reasons"] == []
    assert stable["warning_reasons"] == []


def test_build_stock_selection_quality_quickcheck_recommends_pause_when_two_traders_are_persistently_negative(tmp_path: Path) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "lane_order": ["real_weekly", "replay_weekly"],
                "window_summaries": [
                    {
                        "lane": "real_weekly",
                        "trader_type": "stable",
                        "horizon": "20d",
                        "weeks_requested": 4,
                        "weeks_used": 2,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.03,
                        "worst_topk_max_loss": -0.4,
                        "total_sample_days": 100,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "stable",
                        "horizon": "20d",
                        "weeks_requested": 12,
                        "weeks_used": 2,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.02,
                        "worst_topk_max_loss": -0.5,
                        "total_sample_days": 160,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "opportunistic",
                        "horizon": "20d",
                        "weeks_requested": 4,
                        "weeks_used": 2,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.01,
                        "worst_topk_max_loss": -0.35,
                        "total_sample_days": 90,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "opportunistic",
                        "horizon": "20d",
                        "weeks_requested": 12,
                        "weeks_used": 2,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.015,
                        "worst_topk_max_loss": -0.45,
                        "total_sample_days": 140,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "trend",
                        "horizon": "20d",
                        "weeks_requested": 4,
                        "weeks_used": 2,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": 0.02,
                        "worst_topk_max_loss": -0.3,
                        "total_sample_days": 100,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "trend",
                        "horizon": "20d",
                        "weeks_requested": 12,
                        "weeks_used": 2,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": 0.01,
                        "worst_topk_max_loss": -0.28,
                        "total_sample_days": 150,
                    },
                ],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["stable", "trend", "opportunistic"],
        weekly_rollup_path=weekly_rollup,
    )

    assert out["status"] == "pause_recommended"
    assert out["stop_training_recommended"] is True
    assert out["recommended_action"] == "pause_high_budget_and_repair_selector"
    assert out["severe_traders"] == ["stable", "opportunistic"]
    assert out["by_trader"]["trend"]["status"] == "pass"


def test_build_prewarm_trader_symbol_inputs_calls_candidate_pool_with_keywords(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def _fake_load_candidate_pool(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = dict(kwargs)
        return ["000001.SZ", "000002.SZ"]

    out = _build_prewarm_trader_symbol_inputs(
        meta={
            "candidate_snapshot_path": "runtime_data/tmp/candidate_symbols_by_trader.json",
            "runtime_dir": str(tmp_path / "runtime"),
            "data_root": str(tmp_path / "raw"),
            "window_days": 365,
            "window_size": 30,
            "max_broad_symbols": 20,
            "max_fine_symbols": 48,
        },
        trader="stable",
        args_seed=42,
        default_symbol_dir=tmp_path / "raw",
        raw_root=tmp_path / "raw",
        stock_pool_symbols=[],
        runtime_dir_default=tmp_path / "runtime_default",
        resolve_observation_profile=lambda meta: {"requested_switches": {"enable_cyq_features": True}},
        resolve_symbol_daily_dir=lambda raw_or_symbol_dir: raw_or_symbol_dir,
        load_universe_symbols_from_local_daily_dir=lambda path: ["000001.SZ", "000002.SZ", "000003.SZ"],
        load_candidate_pool=_fake_load_candidate_pool,
        restrict_symbols_to_formal_universe=lambda *, symbols, allowed_symbols, label: (list(symbols), {}),
        filter_symbols_for_local_d1_features=lambda *, symbols, raw_root, enable_cyq_features, label: (
            list(symbols),
            {},
        ),
    )

    assert captured["args"] == ()
    assert captured["kwargs"] == {
        "runtime_dir": tmp_path / "runtime",
        "trader_type": "stable",
        "explicit_path": "runtime_data/tmp/candidate_symbols_by_trader.json",
    }
    assert out["candidate_symbols"] == ["000001.SZ", "000002.SZ"]


def test_build_prewarm_trader_symbol_inputs_supports_keyword_only_pool_filters(tmp_path: Path) -> None:
    def _keyword_only_restrict(*, symbols, allowed_symbols, label):
        keep = [sym for sym in symbols if sym in set(allowed_symbols)]
        return keep, {"label": label, "output_count": len(keep)}

    def _keyword_only_filter(*, symbols, raw_root, enable_cyq_features, label):
        return list(symbols), {
            "label": label,
            "raw_root": str(raw_root),
            "enable_cyq_features": bool(enable_cyq_features),
        }

    out = _build_prewarm_trader_symbol_inputs(
        meta={
            "runtime_dir": str(tmp_path / "runtime"),
            "data_root": str(tmp_path / "raw"),
        },
        trader="stable",
        args_seed=42,
        default_symbol_dir=tmp_path / "raw",
        raw_root=tmp_path / "raw",
        stock_pool_symbols=["000001.SZ", "000003.SZ"],
        runtime_dir_default=tmp_path / "runtime_default",
        resolve_observation_profile=lambda meta: {"requested_switches": {"enable_cyq_features": True}},
        resolve_symbol_daily_dir=lambda raw_or_symbol_dir: raw_or_symbol_dir,
        load_universe_symbols_from_local_daily_dir=lambda path: ["000001.SZ", "000002.SZ", "000003.SZ"],
        load_candidate_pool=lambda **kwargs: ["000001.SZ", "000002.SZ"],
        restrict_symbols_to_formal_universe=_keyword_only_restrict,
        filter_symbols_for_local_d1_features=_keyword_only_filter,
    )

    assert out["universe_symbols"] == ["000001.SZ", "000003.SZ"]
    assert out["candidate_symbols"] == ["000001.SZ"]


def test_prewarm_ohlcv_cache_for_batch_skips_when_prepared_cache_on_slow_fs(monkeypatch) -> None:
    monkeypatch.setattr(
        "tools.run_rl_training_from_schedule._is_rl_training_prepared_cache_on_slow_filesystem",
        lambda: (True, "9p"),
    )

    out = _prewarm_ohlcv_cache_for_batch(
        sched={},
        traders=["stable"],
        args=Namespace(seed=42),
        batch_id="batch_slowfs",
        as_of_date="2026-04-11",
        mode="formal",
        reuse_selection_map={},
        compare_baseline_map={},
        dry_run=False,
        inner_child_run=False,
    )

    assert out["status"] == "skipped"
    assert out["reason"] == "prepared_cache_on_slow_fs:9p"
    assert out["requested_symbols"] == 0
    assert out["loaded_symbols"] == 0
    assert "慢文件系统" in str(out.get("note") or "")


def test_ensure_latest_trading_plan_input_consistency_refreshes_nonformal_plan_root(monkeypatch, tmp_path) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    plan_root = tmp_path / "training_plan_refresh"
    plan_dir = plan_root / "2026-03-22"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_default.json").write_text(
        json.dumps(
            {
                "plan_inputs": {
                    "default": {
                        "candidate_pool": {
                            "stock_selection_snapshot_paths": {
                                "runtime_history": "runtime_data/stock_selection_history/2026-03-22_stock_selection_by_trader.json"
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (plan_dir / "trading_plan_stable.json").write_text(
        json.dumps(
            {
                "plan_inputs": {
                    "default": {"candidate_pool": {"count": 1}},
                    "stable": {"candidate_pool": {"count": 1}},
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    snapshot_calls = {"count": 0}
    generate_calls = {"count": 0}

    def _fake_snapshot(**kwargs):
        snapshot_calls["count"] += 1
        if snapshot_calls["count"] == 1:
            return {
                "status": "stale",
                "stale_plan_inputs": True,
                "stale_traders": ["default", "stable"],
                "by_trader": {
                    "default": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": []},
                    "stable": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": []},
                },
            }
        return {
            "status": "ok",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "by_trader": {
                "default": {"status": "ok", "missing_metadata_keys": [], "mismatch_fields": []},
                "stable": {"status": "ok", "missing_metadata_keys": [], "mismatch_fields": []},
            },
        }

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_latest_plan_window_end",
        lambda **kwargs: "2026-03-22",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        _fake_snapshot,
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.backfill_missing_trader_plans",
        lambda **kwargs: SimpleNamespace(
            considered_days=1,
            days_with_missing_snapshot=0,
            missing_files_total=0,
            missing_files_by_trader={},
            files_written=0,
            errors=0,
        ),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.generate_trading_plan_for_date",
        lambda **kwargs: generate_calls.__setitem__("count", generate_calls["count"] + 1),
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=True,
        plan_root=plan_root,
    )

    assert out["status"] == "ready"
    assert out["refresh_attempted"] is True
    assert out["refresh_status"] == "refreshed_ok"
    assert out["stale_plan_inputs"] is False
    assert generate_calls["count"] >= 1


def test_ensure_latest_trading_plan_input_consistency_blocks_formal_plan_refresh(monkeypatch, tmp_path) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-03-22"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_default.json").write_text(
        json.dumps({"plan_inputs": {"default": {"candidate_pool": {"count": 1}}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    generate_calls = {"count": 0}
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_latest_plan_window_end",
        lambda **kwargs: "2026-03-22",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        lambda **kwargs: {
            "status": "stale",
            "stale_plan_inputs": True,
            "stale_traders": ["default"],
            "by_trader": {
                "default": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": []},
            },
        },
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.generate_trading_plan_for_date",
        lambda **kwargs: generate_calls.__setitem__("count", generate_calls["count"] + 1),
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=True,
    )

    assert out["status"] == "blocked"
    assert out["refresh_attempted"] is True
    assert out["refresh_status"] == "blocked_formal_plan_refresh"
    assert out["reason"] == "formal_plan_refresh_requires_scheduler_export"
    assert out["stale_plan_inputs"] is True
    assert generate_calls["count"] == 0


def test_ensure_latest_trading_plan_input_consistency_blocks_when_refresh_still_stale(monkeypatch, tmp_path) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-03-22"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_default.json").write_text(
        json.dumps({"plan_inputs": {"default": {"candidate_pool": {"count": 1}}}}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_latest_plan_window_end",
        lambda **kwargs: "2026-03-22",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        lambda **kwargs: {
            "status": "stale",
            "stale_plan_inputs": True,
            "stale_traders": ["default"],
            "by_trader": {
                "default": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": ["plan_metadata.market_env.model_version"]},
            },
        },
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.backfill_missing_trader_plans",
        lambda **kwargs: SimpleNamespace(
            considered_days=1,
            days_with_missing_snapshot=0,
            missing_files_total=0,
            missing_files_by_trader={},
            files_written=0,
            errors=0,
        ),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.generate_trading_plan_for_date",
        lambda **kwargs: None,
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=True,
    )

    assert out["status"] == "blocked"
    assert out["blocked"] is True
    assert out["refresh_attempted"] is True
    assert out["stale_plan_inputs"] is True


def test_ensure_latest_trading_plan_input_consistency_uses_plan_not_newer_than_training_as_of_date(
    monkeypatch, tmp_path
) -> None:
    from datetime import date

    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    observed_window_days: list[date] = []
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._list_plan_days",
        lambda _plan_root: [date(2026, 3, 22), date(2026, 3, 23)],
    )

    def _build_snapshot(
        *, window_end_day: date, **_kwargs: object
    ) -> dict[str, object]:
        observed_window_days.append(window_end_day)
        return {
            "status": "ok",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "by_trader": {},
        }

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        _build_snapshot,
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=False,
        as_of_date="2026-03-22",
    )

    assert out["status"] == "ready"
    assert out["latest_plan_window_end"] == "2026-03-22"
    assert observed_window_days == [date(2026, 3, 22)]


def test_main_parallel_parent_publishes_live_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":730,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":50000,"stage2_timesteps":20000},'
            '"trend":{"window_days":730,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":50000,"stage2_timesteps":20000}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {
            "ready": True,
            "status": "ready",
            "effective_source": "cache_hit",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )

    def _fake_run_trader_batches(**kwargs):
        callback = kwargs.get("progress_callback")
        assert callback is not None
        callback(
            {
                "event": "wave_started",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": [],
                "remaining_traders": ["stable", "trend"],
                "effective_max_parallel_traders": 2,
            }
        )
        callback(
            {
                "event": "trader_completed",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": ["stable"],
                "remaining_traders": ["trend"],
                "trader": "stable",
                "returncode": 0,
                "wall_seconds": 1.0,
                "effective_max_parallel_traders": 2,
            }
        )
        return {
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"traders": ["stable", "trend"]}],
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {"returncode": 0, "wall_seconds": 1.0, "command": ["python"]},
                "trend": {"returncode": 0, "wall_seconds": 1.0, "command": ["python"]},
            },
        }

    monkeypatch.setattr(mod, "run_trader_batches", _fake_run_trader_batches)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "2",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert len(upserts) >= 3
    payload = _as_str_object_dict(upserts[0].get("payload"))
    assert payload["last_event"] == "batch_started"
    assert payload["progress_pct"] == 0.0
    assert payload["eta_seconds"] is None
    assert payload["targets"] == ["stable", "trend"]
    detail = _as_str_object_dict(payload.get("last_event_detail"))
    summary = _as_str_object_dict(detail.get("training_preflight_summary"))
    assert summary["index_daily_status"] == "ready"
    assert summary["market_env_ready"] is True
    assert summary["market_env_effective_source"] == "cache_hit"
    assert summary["ohlcv_prewarm_status"] == "ready"
    assert summary["ohlcv_prewarm_requested_symbols"] == 240
    assert summary["ohlcv_prewarm_loaded_symbols"] == 235
    wave_started_payload = _as_str_object_dict(upserts[1].get("payload"))
    assert wave_started_payload["last_event"] == "wave_started"
    assert wave_started_payload["active_traders"] == ["stable", "trend"]
    assert wave_started_payload["effective_max_parallel_traders"] == 2
    trader_completed_payload = _as_str_object_dict(upserts[2].get("payload"))
    assert trader_completed_payload["last_event"] == "trader_completed"
    assert trader_completed_payload["completed_units"] == 1
    assert trader_completed_payload["active_traders"] == ["trend"]
    assert len(removes) == 1


def test_main_parallel_child_failure_marks_batch_failed(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":730,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"trend":{"window_days":730,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )

    child_batch_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "child_stable.json"
    child_batch_path.parent.mkdir(parents=True, exist_ok=True)
    child_batch_path.write_text(
        json.dumps(
            {
                "batch_id": "child_stable",
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "result": {"run_id": "rl_stable_child"},
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_run_trader_batches(**kwargs):
        callback = kwargs.get("progress_callback")
        assert callback is not None
        callback(
            {
                "event": "trader_completed",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": ["stable"],
                "remaining_traders": ["trend"],
                "trader": "stable",
                "returncode": 0,
                "wall_seconds": 1.0,
                "effective_max_parallel_traders": 2,
            }
        )
        return {
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"traders": ["stable", "trend"]}],
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "wall_seconds": 1.0,
                    "command": ["python"],
                    "stdout": json.dumps(
                        {
                            "status": "success",
                            "batch_id": "child_stable",
                            "result_path": child_batch_path.as_posix(),
                        },
                        ensure_ascii=False,
                    ),
                },
                "trend": {
                    "returncode": 7,
                    "wall_seconds": 2.0,
                    "command": ["python"],
                    "stderr": "training child failed",
                },
            },
        }

    monkeypatch.setattr(mod, "run_trader_batches", _fake_run_trader_batches)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "2",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_training_batch").glob("*.json"))
    parent_batches = [
        path for path in batch_files if json.loads(path.read_text(encoding="utf-8")).get("batch_id") != "child_stable"
    ]
    assert len(parent_batches) == 1
    payload = json.loads(parent_batches[0].read_text(encoding="utf-8"))
    assert payload["status"] == "failed"
    assert payload["reason"] == "child_batch_failed"
    assert "cloud_review_training_post_eval" not in payload
    assert payload["results_by_trader_type"]["stable"]["status"] == "done"
    assert payload["results_by_trader_type"]["trend"]["status"] == "planned"

    child_batches = payload["execution"]["child_batches"]
    assert child_batches[0]["trader"] == "stable"
    assert child_batches[0]["child_batch_id"] == "child_stable"
    assert child_batches[1]["trader"] == "trend"
    assert child_batches[1]["returncode"] == 7
    assert child_batches[1]["stderr"] == "training child failed"

    last_payload = json.loads(
        (tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json").read_text(encoding="utf-8")
    )
    assert last_payload["batch_id"] == payload["batch_id"]
    assert last_payload["status"] == "failed"
    assert last_payload["reason"] == "child_batch_failed"
    assert last_payload["_pointer_kind"] == "latest_pointer"
    assert last_payload["_pointer_scope"] == "rl_training_batch"
    assert last_payload["_pointer_target_id"] == payload["batch_id"]
    assert last_payload["_pointer_target_path"].endswith(".json")


def test_main_serial_parent_publishes_live_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": f"rl_{kwargs['trader_type']}_test_1",
            "manifest_path": f"runtime_data/training_runs/rl_{kwargs['trader_type']}_test_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    events = [_as_str_object_dict(item.get("payload")) for item in upserts]
    event_names = [str(item.get("last_event") or "") for item in events]
    assert event_names == [
        "batch_started",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
    ]
    batch_started_payload = events[0]
    assert batch_started_payload["last_event"] == "batch_started"
    stable_started_payload = events[1]
    assert stable_started_payload["last_event"] == "trader_started"
    assert stable_started_payload["active_traders"] == ["stable"]
    assert stable_started_payload["completed_units"] == 0
    stable_repeat_started_payload = events[2]
    assert stable_repeat_started_payload["last_event"] == "repeat_started"
    stable_completed_payload = events[4]
    assert stable_completed_payload["last_event"] == "trader_completed"
    assert stable_completed_payload["active_traders"] == ["trend"]
    assert stable_completed_payload["completed_units"] == 1
    trend_completed_payload = events[8]
    assert trend_completed_payload["last_event"] == "trader_completed"
    assert trend_completed_payload["active_traders"] == []
    assert trend_completed_payload["completed_units"] == 2
    assert len(removes) == 1


def test_run_serial_trader_training_batches_defaults_repeat_window_to_80_when_repeat_meta_missing_window(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "artifact_id": f"artifact_for_{(kwargs.get('result') or {}).get('run_id') or ''}",
            "manifest_path": str((kwargs.get("result") or {}).get("manifest_path") or ""),
            "selection_artifact_path": "runtime_data/selection/reused_pool.json",
            "selection_reuse_run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
        },
    )
    monkeypatch.setattr(
        helpers,
        "merge_best_repeat_candidate_reports",
        lambda **kwargs: dict(kwargs.get("candidate_reports") or {}),
    )
    monkeypatch.setattr(helpers, "_build_repeat_result_entry", lambda **kwargs: {"result": "ok", **kwargs})
    monkeypatch.setattr(helpers, "_summarize_training_repeat_results", lambda **kwargs: {"summary": "ok", **kwargs})

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                }
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    assert len(call_log) == 1
    assert call_log[0]["window_days"] == 80


def test_run_serial_trader_training_batches_uses_best_repeat_as_canonical_result(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    run_ids = ["rl_stable_repeat_1", "rl_stable_repeat_2"]

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        run_id = run_ids.pop(0)
        return {
            "success": True,
            "run_id": run_id,
            "trader_type": "stable",
            "artifact_id": f"artifact_for_{run_id}",
            "manifest_path": f"runtime_data/training_runs/{run_id}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "artifact_id": f"artifact_for_{(kwargs.get('result') or {}).get('run_id') or ''}",
            "manifest_path": str((kwargs.get("result") or {}).get("manifest_path") or ""),
            "selection_artifact_path": "runtime_data/selection/reused_pool.json",
            "selection_reuse_run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
        },
    )
    monkeypatch.setattr(
        helpers,
        "merge_best_repeat_candidate_reports",
        lambda **kwargs: dict(kwargs.get("candidate_reports") or {}),
    )
    monkeypatch.setattr(
        helpers,
        "_build_repeat_result_entry",
        lambda **kwargs: {
            "repeat_index": int((kwargs.get("repeat_item") or {}).get("repeat_index") or 0),
            "repeat_selection_mode": str((kwargs.get("repeat_item") or {}).get("repeat_selection_mode") or ""),
            "result": dict(kwargs.get("result") or {}),
        },
    )
    monkeypatch.setattr(
        helpers,
        "_summarize_training_repeat_results",
        lambda **kwargs: {
            "best_repeat_run_id": "rl_stable_repeat_2",
            "repeat_runs_planned": len(kwargs.get("repeat_plan") or []),
            "repeat_runs_completed": len(kwargs.get("repeat_results") or []),
        },
    )

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                },
                {
                    "repeat_index": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {"repeat_index": 2},
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    results_by_trader_type = _as_str_object_dict(results.get("results_by_trader_type"))
    node = _as_str_object_dict(results_by_trader_type.get("stable"))
    result = _as_str_object_dict(node.get("result"))
    assert str(result.get("run_id") or "") == "rl_stable_repeat_2"


def test_run_serial_trader_training_batches_skips_same_pool_repeat_without_reuse_source(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "trader_type": "stable",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "metrics": {
                "compare": {
                    "challenger_summary": {
                        "quality_gate_passed": False,
                        "evidence_gate_passed": True,
                    }
                }
            },
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": "rl_stable_repeat_1",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "quality_gate_passed": False,
            "evidence_gate_passed": True,
        },
    )
    monkeypatch.setattr(helpers, "merge_best_repeat_candidate_reports", lambda **kwargs: {})

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                },
                {
                    "repeat_index": 2,
                    "repeat_total": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {"repeat_index": 2},
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    results_by_trader_type = _as_str_object_dict(results.get("results_by_trader_type"))
    node = _as_str_object_dict(results_by_trader_type.get("stable"))
    repeat_results = node.get("repeat_results")
    repeat_summary = _as_str_object_dict(node.get("repeat_summary"))

    assert len(call_log) == 1
    assert node.get("status") == "done"
    assert isinstance(repeat_results, list)
    assert len(repeat_results) == 2
    skipped = _as_str_object_dict(repeat_results[1])
    skipped_result = _as_str_object_dict(skipped.get("result"))
    assert skipped.get("status") == "skipped"
    assert skipped.get("skip_reason") == "same_pool_reuse_source_missing"
    assert skipped_result.get("status") == "skipped"
    assert repeat_summary.get("repeat_runs_planned") == 2
    assert repeat_summary.get("repeat_runs_completed") == 2


def test_resolve_batch_input_context_merges_schedule_compare_baseline_map(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    captured: dict[str, object] = {}

    def _fake_build_training_preflight_or_blocked(**kwargs):
        captured["compare_baseline_map"] = dict(kwargs.get("compare_baseline_map") or {})
        return {"status": "ready"}, None

    monkeypatch.setattr(helpers, "_latest_snapshot_trade_date_ymd_from_receipts", lambda **kwargs: "")
    monkeypatch.setattr(helpers, "_ymd_to_iso", lambda ymd: None)
    monkeypatch.setattr(helpers, "_parse_reuse_selection_mapping", lambda raw, traders: {})
    monkeypatch.setattr(helpers, "_parse_run_id_mapping", lambda raw, traders, arg_name: {})
    monkeypatch.setattr(helpers, "_build_training_preflight_or_blocked", _fake_build_training_preflight_or_blocked)

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date="2026-06-26"),
        sched={
            "trend": {
                "compare_baseline_run_id": "rl_trend_20260630_143434_44086",
            }
        },
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_schedule_baseline",
    )

    assert out["compare_baseline_map"] == {"trend": "rl_trend_20260630_143434_44086"}
    assert captured["compare_baseline_map"] == {"trend": "rl_trend_20260630_143434_44086"}


def test_resolve_batch_input_context_uses_latest_stock_selection_when_receipt_missing(
    monkeypatch,
    tmp_path,
) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-07-01_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    (snapshot_root / "2026-07-02_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    captured: dict[str, object] = {}

    def _fake_build_training_preflight_or_blocked(**kwargs):
        captured["as_of_date"] = str(kwargs.get("as_of_date") or "")
        return {"status": "ready"}, None

    monkeypatch.setattr(helpers, "_latest_snapshot_trade_date_ymd_from_receipts", lambda **kwargs: "")
    monkeypatch.setattr(helpers, "_ymd_to_iso", lambda ymd: None)
    monkeypatch.setattr(helpers, "_parse_reuse_selection_mapping", lambda raw, traders: {})
    monkeypatch.setattr(helpers, "_parse_run_id_mapping", lambda raw, traders, arg_name: {})
    monkeypatch.setattr(helpers, "_build_training_preflight_or_blocked", _fake_build_training_preflight_or_blocked)

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date=""),
        sched={"trend": {}},
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_stock_selection_date",
    )

    assert out["as_of_date"] == "2026-07-02"
    assert out["auto_stock_selection_as_of_date"] == "2026-07-02"
    assert captured["as_of_date"] == "2026-07-02"


def test_latest_snapshot_trade_date_ignores_unit_test_receipt(tmp_path) -> None:
    receipts_dir = tmp_path / "runtime_data" / "tmp" / "run_receipts"
    receipts_dir.mkdir(parents=True)
    actual_receipt = receipts_dir / "20260710T010000Z__trad_data_unified_snapshot_refresh__x__finish__actual.json"
    actual_receipt.write_text(
        json.dumps({"payload": {"latest_stock_daily_ymd": "20260710", "refresh_reason": "scheduled_refresh"}}),
        encoding="utf-8",
    )
    test_receipt = receipts_dir / "20260712T010000Z__trad_data_unified_snapshot_refresh__x__finish__test.json"
    test_receipt.write_text(
        json.dumps(
            {
                "payload": {
                    "latest_stock_daily_ymd": "20260323",
                    "refresh_reason": "unit_test_refresh",
                    "source": "/tmp/pytest-of-root/test_snapshot",
                }
            }
        ),
        encoding="utf-8",
    )

    assert _latest_snapshot_trade_date_ymd_from_receipts(receipts_dir=receipts_dir) == "20260710"


def test_main_serial_parent_publishes_repeat_level_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        trader_type = str(kwargs["trader_type"])
        repeat_index = int((kwargs.get("extra_metadata") or {}).get("repeat_index") or len(call_log))
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_repeat_{repeat_index}",
            "manifest_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    _patch_scheduled_training_job(monkeypatch, mod, _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    events = [_as_str_object_dict(item.get("payload")) for item in upserts]
    event_names = [str(item.get("last_event") or "") for item in events]
    assert event_names == [
        "batch_started",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
    ]
    first_repeat_started = events[2]
    assert first_repeat_started["active_traders"] == ["stable"]
    first_repeat_detail = _as_str_object_dict(first_repeat_started.get("last_event_detail"))
    assert first_repeat_detail["repeat_index"] == 1
    assert first_repeat_detail["repeat_total"] == 2
    assert first_repeat_detail["completed_repeats"] == 0
    assert first_repeat_detail["remaining_repeats"] == 1
    second_repeat_completed = events[5]
    second_repeat_completed_detail = _as_str_object_dict(second_repeat_completed.get("last_event_detail"))
    assert second_repeat_completed_detail["repeat_index"] == 2
    assert second_repeat_completed_detail["completed_repeats"] == 2
    assert second_repeat_completed_detail["remaining_repeats"] == 0
    trader_completed_payload = events[6]
    assert trader_completed_payload["completed_units"] == 1
    assert trader_completed_payload["active_traders"] == []
    assert len(removes) == 1


def test_main_current_formal_baseline_align_repeat_stays_same_pool_but_does_not_continue_model(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"formal_repeat_selection_mode":"same_pool","stage1_timesteps":1000,"stage2_timesteps":500,'
            '"request_source":"goal_current_formal_baseline_align",'
            '"request_purpose":"explorer_same_day_current_formal_baseline_evidence"}}\n'
        ),
        encoding="utf-8",
    )
    baseline_manifest = (
        tmp_path
        / "runtime_data"
        / "training_runs"
        / "rl_explorer_20260620_085646_8276"
        / "manifest.json"
    )
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_explorer_20260620_085646_8276",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "upsert_active_training_task", lambda **kwargs: dict(kwargs.get("payload") or {}))
    monkeypatch.setattr(mod, "remove_active_training_task", lambda **kwargs: None)
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        repeat_meta = _as_str_object_dict(kwargs.get("extra_metadata"))
        repeat_index = int(repeat_meta.get("repeat_index") or len(call_log))
        trader_type = str(kwargs["trader_type"])
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_repeat_{repeat_index}",
            "artifact_id": f"artifact_{repeat_index}",
            "manifest_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/manifest.json",
            "selection_artifact_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/selection_symbols.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    _patch_scheduled_training_job(monkeypatch, mod, _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-06-20",
            "--reuse-selection-from-run-id",
            "rl_explorer_20260620_085646_8276",
            "--compare-baseline-run-id",
            "rl_explorer_20260620_085646_8276",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert len(call_log) == 2
    first_meta = _as_str_object_dict(call_log[0].get("extra_metadata"))
    second_meta = _as_str_object_dict(call_log[1].get("extra_metadata"))
    assert bool(first_meta.get("disable_incumbent_continue")) is True
    assert bool(second_meta.get("disable_incumbent_continue")) is True
    assert str(first_meta.get("selection_reuse_run_id") or "") == "rl_explorer_20260620_085646_8276"
    assert str(second_meta.get("selection_reuse_run_id") or "") == "rl_explorer_20260620_085646_8276"
    assert "force_continue_artifact_id" not in second_meta
    assert "force_continue_manifest_path" not in second_meta
    assert "force_continue_source" not in second_meta


def test_main_inner_child_run_does_not_publish_active_task(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert upserts == []
    assert removes == []


def test_main_inner_child_run_writes_finished_at_utc(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert payload["status"] == "finished"
    assert isinstance(payload.get("finished_at_utc"), str)
    assert payload["finished_at_utc"].endswith("Z")


def test_main_inner_child_run_does_not_overwrite_batch_last(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_text('{"batch_id":"outer_parent","status":"running"}\n', encoding="utf-8")

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert last_payload["batch_id"] == "outer_parent"
    assert last_payload["status"] == "running"


def test_main_diagnostic_schedule_does_not_overwrite_last_pointers(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool_paired_control"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_diag_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_diag_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_formal_evidence_batch_does_not_overwrite_last_pointers(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"request_source":"goal_current_formal_baseline_align",'
            '"request_purpose":"explorer_same_day_current_formal_baseline_evidence"}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_explorer_formal_evidence_finished",
            "manifest_path": "runtime_data/training_runs/rl_explorer_formal_evidence_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_manual_compat_child_batch_without_request_purpose_does_not_overwrite_last_pointers(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"__manual_compat_training__":{"enabled":true,"selected_traders":["explorer"],'
            '"formal_repeat_runs":1,"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"eval_episodes":5,"base_seed":42,"pass_index":1,"pass_seed":42,'
            '"pass_seed_stride":1000,"disable_shadow_reset":true,"disable_incumbent_continue":true}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_explorer_manual_compat_child_finished",
            "manifest_path": "runtime_data/training_runs/rl_explorer_manual_compat_child_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_inner_child_run_records_training_preflight(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"market_env_index_symbol":"399006.SZ",'
            '"market_env_lookback_days":160}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 4,
            "oldest_trade_date": "20260318",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "reason": "inner_child_run",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_preflight",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_preflight/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    training_preflight = dict(payload.get("training_preflight") or {})
    assert training_preflight["facts_only"] is True
    assert training_preflight["index_daily"]["status"] == "ready"
    assert training_preflight["market_env_daily_facts"]["status"] == "skipped"
    assert training_preflight["market_env_cache_targets"]["index_symbols"] == ["399006.SZ"]
    assert training_preflight["market_env_cache_targets"]["lookback_days"] == 160
    assert training_preflight["plan_input_consistency"]["status"] == "skipped"
    assert training_preflight["plan_input_consistency"]["refresh_status"] == "skipped_inner_child_run"
    assert training_preflight["stock_selection_quality_quickcheck"]["status"] == "skipped"
    assert training_preflight["ohlcv_prewarm"]["status"] == "skipped"
    summary = dict(training_preflight.get("summary") or {})
    assert summary["market_env_ready"] is False
    assert summary["market_env_effective_source"] == "inner_child_run"
    assert summary["plan_input_consistency_status"] == "skipped"
    assert summary["plan_input_consistency_refresh_status"] == "skipped_inner_child_run"
    assert summary["selector_quality_quickcheck_status"] == "skipped"
    assert summary["selector_quality_quickcheck_severe_trader_count"] == 0
    assert summary["ohlcv_prewarm_status"] == "skipped"


def test_main_blocks_tmp_diagnostic_schedule_without_allow_flag(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "diagnostic_schedule_requires_allow_flag" in out


def test_main_allows_tmp_diagnostic_schedule_with_allow_flag(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_blocks_regular_schedule_when_shadow_reset_enabled(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"shadow_reset_enabled":true}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "trend",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "shadow_reset_requires_explicit_diagnostic_tool" in out


def test_main_allows_shadow_reset_only_for_explicit_diagnostic_schedule(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "shadow_diag.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"shadow_reset_diagnostic",'
            '"shadow_reset_diagnostic_allowed":true},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"shadow_reset_enabled":true}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/shadow_diag.json",
            "--trader-types",
            "trend",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_blocks_schedule_when_formal_observation_schema_mismatches(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"observation_schema_version":"d1_observation_v9_sector13"}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "formal_observation_schema_mismatch" in out
    assert "stable=d1_observation_v9_sector13" in out
    assert f"formal_default={RL_OBSERVATION_SCHEMA_VERSION_FORMAL}" in out


def test_build_style_divergence_report_includes_topn_candidate_overlap(tmp_path) -> None:
    def _write_manifest(run_id: str, fine_symbols: list[str]) -> str:
        run_dir = tmp_path / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        selection_path = run_dir / "selection_symbols.json"
        selection_path.write_text(
            json.dumps({"fine_symbols": fine_symbols}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps({"metadata": {"selection_artifact_path": selection_path.as_posix()}}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return manifest_path.as_posix()

    manifest_a = _write_manifest("run_a", [f"A{i:03d}" for i in range(1, 81)])
    manifest_b = _write_manifest("run_b", [f"A{i:03d}" for i in range(1, 21)] + [f"B{i:03d}" for i in range(21, 81)])
    report = _build_style_divergence_report(
        batch_id="batch_topn",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": manifest_a,
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.5, "buy": 0.3, "sell": 0.2}}}},
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": manifest_b,
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.4, "buy": 0.3, "sell": 0.3}}}},
                },
            },
        },
    )

    pair = report["pairwise"][0]
    assert pair["trader_a"] == "explorer" or pair["trader_a"] == "trend"
    assert "fine_top20_jaccard" in pair
    assert pair["fine_top20_jaccard"] == 1.0
    assert 0.0 < float(pair["fine_top50_jaccard"]) < 1.0
    assert "fine_top20_jaccard" in report["summary"]


def test_build_style_divergence_report_sets_critical_alert_when_overlap_too_high() -> None:
    report = _build_style_divergence_report(
        batch_id="batch_alert",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_trend_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.40, "buy": 0.40, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_explorer_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.41, "buy": 0.39, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
        },
    )

    assert report["summary"]["divergence_alert_level"] == "critical"
    reasons = report["summary"]["divergence_alert_reasons"]
    assert isinstance(reasons, list)
    assert any("avg_symbols_traded_overlap_high" in str(x) for x in reasons)
    assert report["summary"]["research_gate_status"] == "restricted_independent_alpha_claim"
    assert report["summary"]["can_claim_independent_alpha_leg"] is False
    assert "不得宣称新增独立赚钱腿" in str(report["summary"]["research_gate_summary_line"])


def test_build_style_divergence_report_marks_single_trader_batch_as_insufficient() -> None:
    report = _build_style_divergence_report(
        batch_id="batch_single_trader",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_explorer_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.30, "buy": 0.50, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
        },
    )

    assert report["pairwise"] == []
    assert report["summary"]["divergence_alert_level"] == "insufficient"
    assert report["summary"]["research_gate_status"] == "insufficient_sample"
    assert report["summary"]["can_claim_independent_alpha_leg"] is False
    reasons = report["summary"]["divergence_alert_reasons"]
    assert isinstance(reasons, list)
    assert "insufficient_trader_sample:1" in reasons


def test_build_compare_score_weight_audit_groups_shared_weight_signatures() -> None:
    audit = _build_compare_score_weight_audit(
        sched={
            "stable": {"compare_score_weights": {"profitability": 0.45, "max_drawdown": 0.15}},
            "trend": {"compare_score_weights": {"profitability": 0.45, "max_drawdown": 0.15}},
            "explorer": {"compare_score_weights": {"profitability": 0.55, "max_drawdown": 0.10}},
        },
        traders=["stable", "trend", "explorer"],
    )

    assert audit["status"] == "shared_weights_detected"
    assert audit["configured_trader_count"] == 3
    assert audit["distinct_signature_count"] == 2
    assert audit["all_distinct"] is False
    identical_groups = audit["identical_groups"]
    assert len(identical_groups) == 1
    assert identical_groups[0]["traders"] == ["stable", "trend"]


def test_build_training_schedule_profile_audit_groups_shared_profiles() -> None:
    audit = _build_training_schedule_profile_audit(
        sched={
            "stable": {
                "turnover_penalty_coef": 0.0005,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.45,
                "algo_overrides": {"ent_coef": 0.004},
            },
            "trend": {
                "turnover_penalty_coef": 0.0005,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.45,
                "algo_overrides": {"ent_coef": 0.004},
            },
            "explorer": {
                "turnover_penalty_coef": 0.0001,
                "holding_count_penalty_coef": 0.004,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.2,
                "algo_overrides": {"ent_coef": 0.04},
            },
        },
        traders=["stable", "trend", "explorer"],
    )

    assert audit["status"] == "shared_profiles_detected"
    assert audit["configured_trader_count"] == 3
    assert audit["distinct_signature_count"] == 2
    assert audit["all_distinct"] is False
    assert "ent_coef" in audit["differing_fields"]
    assert "formal_repeat_runs" in audit["shared_fields"]
    assert audit["identical_groups"][0]["traders"] == ["stable", "trend"]
    assert audit["by_trader"]["explorer"]["profile"]["fine_selection_priority_ratio"] == 0.2


def test_build_style_divergence_report_includes_training_schedule_profile_audit() -> None:
    schedule_audit = _build_training_schedule_profile_audit(
        sched={
            "stable": {
                "turnover_penalty_coef": 0.0005,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.45,
                "algo_overrides": {"ent_coef": 0.004},
            },
            "trend": {
                "turnover_penalty_coef": 0.00035,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.35,
                "algo_overrides": {"ent_coef": 0.012},
            },
        },
        traders=["stable", "trend"],
    )
    report = _build_style_divergence_report(
        batch_id="batch_profile_audit",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "stable": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_stable_x/manifest.json",
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.4, "buy": 0.4, "sell": 0.2}}}},
                },
            },
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_trend_x/manifest.json",
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.5, "buy": 0.3, "sell": 0.2}}}},
                },
            },
        },
        training_schedule_profile_audit=schedule_audit,
    )

    assert report["summary"]["training_schedule_profile_audit"]["configured_trader_count"] == 2
    assert report["by_trader"]["stable"]["training_schedule_profile"]["ent_coef"] == 0.004
    assert report["by_trader"]["trend"]["training_schedule_profile"]["fine_selection_priority_ratio"] == 0.35


def test_role_contract_fields_for_trader_returns_documented_identity() -> None:
    opp = _role_contract_fields_for_trader("opportunistic")
    assert opp["role_contract_version"] == "controlled_offensive_v2"
    assert "受控进攻型" in opp["role_identity"]
    assert "逆风更快收手" in opp["role_identity"]
    assert opp["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "高赔率机会窗口" in opp["role_profit_style_summary_line"]
    assert "轻仓乱试" in opp["role_profit_style_card"]["forbidden_pattern"]

    explorer = _role_contract_fields_for_trader("explorer")
    assert explorer["role_contract_version"] == "explorer_repair_v1"
    assert "修复探索型" in explorer["role_identity"]
    assert explorer["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "结构修复确认" in explorer["role_profit_style_summary_line"]


def test_apply_style_divergence_manifest_metadata_writes_role_contract_fields(tmp_path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {}}, ensure_ascii=False) + "\n", encoding="utf-8")
    homo_path = tmp_path / "homo.json"
    homo_path.write_text(json.dumps({"ok": True}, ensure_ascii=False) + "\n", encoding="utf-8")

    ok = _apply_style_divergence_manifest_metadata(
        manifest_path=manifest_path,
        trader_type="opportunistic",
        batch_id="batch_1",
        as_of_date="2026-03-23",
        mode="formal",
        homo_path=homo_path,
        own_metrics={"manifest_path": manifest_path.as_posix()},
        pairs=[{"a": "opportunistic", "b": "trend", "action_rates_cosine": 0.99}],
        research_gate={"status": "review_required", "can_claim_independent_alpha_leg": False},
        training_schedule_profile={"ent_coef": 0.015, "turnover_penalty_coef": 0.00018},
        result_node={
            "metrics": {
                "eval": {
                    "buy_execution_diagnostics": {
                        "buy_partial_fill_count_mean": 1.5,
                        "buy_lot_size_blocked_count_mean": 0.5,
                        "buy_fill_ratio_total_mean": 0.82,
                    },
                    "action_diagnostics": {
                        "trade_execution": {
                            "buy": {"blocked": 2, "block_reasons": {"insufficient_cash": 2}},
                            "sell": {"blocked": 1, "block_reasons": {"no_position": 1}},
                        }
                    },
                }
            }
        },
    )

    assert ok is True
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = payload["metadata"]
    assert meta["role_contract_version"] == "controlled_offensive_v2"
    assert "受控进攻型" in meta["role_identity"]
    assert meta["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "高赔率机会窗口" in meta["role_profit_style_summary_line"]
    assert "profit_source" in meta["role_profit_style_card"]
    assert meta["training_schedule_profile"]["ent_coef"] == 0.015
    assert meta["homogeneity_report"]["role_contract_version"] == "controlled_offensive_v2"
    assert meta["homogeneity_report"]["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "高赔率机会窗口" in meta["homogeneity_report"]["role_profit_style_summary_line"]
    assert meta["homogeneity_report"]["training_schedule_profile"]["turnover_penalty_coef"] == 0.00018
    assert meta["research_divergence_gate"]["status"] == "review_required"
    assert meta["style_divergence_report"]["research_gate"]["status"] == "review_required"
    assert meta["style_divergence_report"]["report_path"] == homo_path.as_posix()
    assert meta["role_observation_fit_audit"]["status"] == "fit_with_limits"
    assert "价格/量能机会腿" in meta["role_observation_fit_audit"]["summary_line"]
    assert meta["execution_friction_summary"]["blocked_total"] == 3
    assert meta["execution_friction_summary"]["buy_insufficient_cash_count"] == 2
    assert "执行摩擦可见" in meta["execution_friction_summary"]["summary_line"]


def test_behavior_profile_summary_line_describes_entry_holding_and_risk_modes() -> None:
    profile = _build_behavior_profile_from_style_metrics(
        {
            "action_rates": {"hold": 0.50, "buy": 0.45, "sell": 0.05},
            "avg_target_position_ratio": 0.18,
            "avg_target_position_delta_abs": 0.10,
            "upper_boundary_hit_rate": 0.40,
            "risk_response": {
                "stop_loss_de_risk_rate": 0.70,
                "take_profit_de_risk_rate": 0.10,
                "take_profit_adding_risk_rate": 0.20,
            },
        }
    )
    summary = _build_behavior_profile_summary_line(profile)

    assert profile["entry_mode"] == "主动进攻"
    assert profile["holding_mode"] == "耐心持有"
    assert profile["sizing_mode"] == "高仓位冲击"
    assert "主动进攻" in summary
    assert "止损快降风险" in summary
