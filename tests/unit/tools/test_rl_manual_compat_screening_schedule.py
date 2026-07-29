"""
文件路径：tests/unit/tools/test_rl_manual_compat_screening_schedule.py
文件名：test_rl_manual_compat_screening_schedule.py
文件职责：验证手工 RL 训练的 screening、schedule 与 command 组装。
"""

import argparse
import io
import json
import sys
from pathlib import Path

import tools.run_rl_manual_compat_training as high_budget_tool_mod
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools import rl_manual_compat_runtime_helpers as manual_runtime_helpers
from tools.run_rl_manual_compat_training import (
    _build_high_budget_inner_training_command,
    _build_high_budget_pass_failure_exit_kwargs,
    _build_high_budget_pass_schedule,
    _build_high_budget_preflight_block_exit_kwargs_from_args,
    _build_high_budget_schedule,
    _build_high_budget_screening_schedule,
    _build_index_daily_preflight,
    _build_initial_paired_same_pool_diagnostic_summary,
    _build_initial_screening_summary,
    _build_paired_same_pool_diagnostic_command,
    _build_paired_same_pool_diagnostic_run_update,
    _build_parser,
    _build_screening_profile_from_args,
    _build_screening_schedule_command,
    _collect_local_index_daily_coverage,
    _collect_market_env_cache_targets,
    _extract_child_batch_payload,
    _extract_turnover_cost_ratio,
    _normalize_traders,
    _parse_batch_stdout,
    _persist_and_print_screening_failure,
    _run_schedule_command_once,
    _split_csv,
)


def _require_object_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def json_dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def json_load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_consume_subprocess_text_stream_drains_all_text() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    sink: list[str] = []
    thread = manual_tool._consume_subprocess_text_stream(io.StringIO("line1\nline2\n"), sink)
    thread.join(timeout=1.0)

    assert "".join(sink) == "line1\nline2\n"


def test_high_budget_cli_trader_parsing_uses_runtime_helper() -> None:
    assert _split_csv(" stable,trend,stable,, explorer ") == ["stable", "trend", "explorer"]
    assert _normalize_traders("") == ["stable", "trend", "opportunistic", "explorer"]
    assert _split_csv is manual_runtime_helpers._split_csv
    assert _normalize_traders is manual_runtime_helpers._normalize_default_traders


def test_high_budget_build_parser_uses_runtime_helper_and_preserves_core_defaults() -> None:
    assert _build_parser is manual_runtime_helpers._build_parser

    defaults = _build_parser().parse_args([])
    assert defaults.trader_types == "stable,trend,opportunistic,explorer"
    assert defaults.device == "cpu"
    assert defaults.base_schedule_path == "config/training_schedule.json"
    assert defaults.formal_repeat_runs == 2
    assert defaults.stage1_timesteps == 1000000
    assert defaults.stage2_timesteps == 400000
    assert defaults.eval_episodes == 20
    assert defaults.disable_shadow_reset is True
    assert defaults.disable_incumbent_continue is True
    assert defaults.dry_run is False

    parsed = _build_parser().parse_args(
        [
            "--trader-types",
            "stable,trend",
            "--enable-shadow-reset",
            "--allow-incumbent-continue",
            "--screening-formal-repeat-runs",
            "2",
            "--screening-stage1-timesteps",
            "100",
            "--screening-stage2-timesteps",
            "50",
            "--screening-eval-episodes",
            "6",
            "--paired-same-pool-diagnostic",
            "--dry-run",
        ]
    )
    assert parsed.trader_types == "stable,trend"
    assert parsed.disable_shadow_reset is False
    assert parsed.disable_incumbent_continue is False
    assert parsed.screening_formal_repeat_runs == 2
    assert parsed.screening_stage1_timesteps == 100
    assert parsed.screening_stage2_timesteps == 50
    assert parsed.screening_eval_episodes == 6
    assert parsed.paired_same_pool_diagnostic is True
    assert parsed.dry_run is True


def test_high_budget_initial_summaries_use_runtime_helpers() -> None:
    screening = _build_initial_screening_summary(
        screening_requested=True,
        screening_enabled=True,
        screening_profile={
            "selection_policy": "fee_first_v1",
            "selection_policy_summary_line": "fee first",
        },
        dry_run=False,
        traders=("stable", "trend"),
    )
    paired = _build_initial_paired_same_pool_diagnostic_summary(requested=True, dry_run=True)

    assert _build_initial_screening_summary is manual_runtime_helpers._build_initial_screening_summary
    assert (
        _build_initial_paired_same_pool_diagnostic_summary
        is manual_runtime_helpers._build_initial_paired_same_pool_diagnostic_summary
    )
    assert screening["status"] == "pending"
    assert screening["missing_traders"] == ["stable", "trend"]
    assert screening["selected_traders"] == []
    assert paired["status"] == "dry_run_planned"
    assert paired["same_pool_result_is_diagnostic_only"] is True


def test_paired_same_pool_diagnostic_manifest_loader_wrappers_use_runtime_helpers(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    calls: list[tuple[str, object]] = []

    def fake_summary(*args, load_manifest_metadata_func, **kwargs):
        calls.append(("summary", load_manifest_metadata_func))
        return {"status": "summary_called", "args": list(args), "kwargs": dict(kwargs)}

    def fake_update(*args, load_manifest_metadata_func, **kwargs):
        calls.append(("update", load_manifest_metadata_func))
        return {"status": "update_called", "args": list(args), "kwargs": dict(kwargs)}

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_summarize_paired_same_pool_diagnostic_batch_with_manifest_loader",
        fake_summary,
    )
    monkeypatch.setattr(
        manual_runtime_helpers,
        "_build_paired_same_pool_diagnostic_run_update_with_manifest_loader",
        fake_update,
    )

    summary = manual_tool._summarize_paired_same_pool_diagnostic_batch(traders=["stable"])
    update = manual_tool._build_paired_same_pool_diagnostic_run_update(diagnostic_run={})

    assert summary["status"] == "summary_called"
    assert update["status"] == "update_called"
    assert calls == [
        ("summary", manual_tool._load_manifest_metadata),
        ("update", manual_tool._load_manifest_metadata),
    ]


def test_paired_same_pool_diagnostic_run_update_wrapper_preserves_failure_statuses() -> None:
    original_runtime_loader = manual_runtime_helpers._load_manifest_metadata
    failed = _build_paired_same_pool_diagnostic_run_update(
        diagnostic_run={
            "command": ["python", "tools/run_rl_training_from_schedule.py"],
            "returncode": 2,
            "stdout": "out",
            "stderr": "err",
            "batch_obj": {},
            "batch_result_path": "runtime_data/tmp/diag_failed.json",
        },
        diagnostic_traders=["stable"],
        compare_baseline_run_ids_by_trader={},
        reuse_selection_run_ids_by_trader={},
    )
    blocked = _build_paired_same_pool_diagnostic_run_update(
        diagnostic_run={
            "command": ["python", "tools/run_rl_training_from_schedule.py"],
            "returncode": 0,
            "batch_obj": {"status": "blocked", "batch_id": "diag_batch_001", "reason": "preflight"},
            "batch_result_path": "runtime_data/tmp/diag_blocked.json",
        },
        diagnostic_traders=["stable"],
        compare_baseline_run_ids_by_trader={},
        reuse_selection_run_ids_by_trader={},
    )

    assert failed["status"] == "failed"
    assert failed["execution"] == {"returncode": 2, "stdout": "out", "stderr": "err"}
    assert blocked["status"] == "blocked"
    assert manual_runtime_helpers._load_manifest_metadata is original_runtime_loader
    assert blocked["inner_batch"] == {"status": "blocked", "batch_id": "diag_batch_001", "reason": "preflight"}


def test_build_screening_profile_from_args_uses_runtime_helper() -> None:
    args = argparse.Namespace(
        screening_formal_repeat_runs=2,
        screening_stage1_timesteps=100,
        screening_stage2_timesteps=50,
        screening_eval_episodes=6,
    )

    requested, enabled, profile = _build_screening_profile_from_args(args)

    assert _build_screening_profile_from_args is manual_runtime_helpers._build_screening_profile_from_args
    assert requested is True
    assert enabled is True
    assert profile["selection_policy"] == "fee_first_v1"
    assert profile["formal_repeat_runs"] == 2

    args.screening_stage2_timesteps = 0
    requested, enabled, profile = _build_screening_profile_from_args(args)

    assert requested is True
    assert enabled is False
    assert profile["stage2_timesteps"] == 0

    args.screening_formal_repeat_runs = 0
    args.screening_stage1_timesteps = 0
    args.screening_eval_episodes = 0
    requested, enabled, _profile = _build_screening_profile_from_args(args)

    assert requested is False
    assert enabled is False


def test_high_budget_preflight_helpers_use_runtime_helpers(tmp_path: Path) -> None:
    dataset_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dataset_dir.mkdir(parents=True)
    (dataset_dir / "20260318_index_daily.csv").write_text("x\n", encoding="utf-8")

    coverage = _collect_local_index_daily_coverage(dataset_dir=dataset_dir)
    preflight = _build_index_daily_preflight(coverage=coverage, as_of_date="2026-03-19")
    cache_targets = _collect_market_env_cache_targets(
        schedule={"stable": {"market_env_index_symbol": "000300.SH", "market_env_lookback_days": 150}},
        traders=["stable"],
    )

    assert _collect_local_index_daily_coverage is manual_runtime_helpers._collect_local_index_daily_coverage
    assert _build_index_daily_preflight is manual_runtime_helpers._build_index_daily_preflight
    assert _collect_market_env_cache_targets is manual_runtime_helpers._collect_market_env_cache_targets
    assert coverage["latest_trade_date"] == "20260318"
    assert preflight["status"] == "ready"
    assert cache_targets == {"index_symbols": ["000300.SH"], "lookback_days": 150}


def test_build_high_budget_schedule_applies_budget_overrides() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "cold_start_stage1_timesteps": 80000,
            "cold_start_stage2_timesteps": 32000,
            "shadow_reset_stage1_timesteps": 70000,
            "shadow_reset_stage2_timesteps": 28000,
            "eval_episodes": 6,
            "observation_schema_version": "d1_observation_v2",
        },
        "trend": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "eval_episodes": 6,
            "observation_schema_version": "d1_observation_v2",
        },
    }

    out = _build_high_budget_schedule(
        base_schedule=base,
        traders=["stable"],
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        formal_repeat_runs=1,
        stage1_timesteps=200000,
        stage2_timesteps=80000,
        eval_episodes=8,
        disable_shadow_reset=True,
        disable_incumbent_continue=True,
        base_seed=42,
        pass_index=2,
        pass_seed_stride=1000,
        request_purpose="stable_same_day_current_formal_baseline_evidence",
    )

    assert _build_high_budget_schedule is manual_runtime_helpers._build_high_budget_schedule
    assert out["stable"]["formal_repeat_runs"] == 1
    assert out["stable"]["stage1_timesteps"] == 200000
    assert out["stable"]["stage2_timesteps"] == 80000
    assert out["stable"]["cold_start_stage1_timesteps"] == 200000
    assert out["stable"]["cold_start_stage2_timesteps"] == 80000
    assert out["stable"]["shadow_reset_stage1_timesteps"] == 200000
    assert out["stable"]["shadow_reset_stage2_timesteps"] == 80000
    assert out["stable"]["eval_episodes"] == 8
    assert out["stable"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert out["stable"]["shadow_reset_enabled"] is False
    assert out["stable"]["disable_incumbent_continue"] is True
    assert out["stable"]["request_purpose"] == "stable_same_day_current_formal_baseline_evidence"
    assert out["trend"]["stage1_timesteps"] == 50000
    assert out["__manual_compat_training__"]["selected_traders"] == ["stable"]
    assert out["__manual_compat_training__"]["pass_index"] == 2
    assert out["__manual_compat_training__"]["pass_seed"] == 1042
    assert out["__manual_compat_training__"]["request_purpose"] == "stable_same_day_current_formal_baseline_evidence"
    assert "__high_budget_training__" not in out


def test_build_high_budget_pass_schedule_uses_runtime_helper_and_writes_schedule(tmp_path: Path) -> None:
    args = type(
        "Args",
        (),
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "formal_repeat_runs": 1,
            "stage1_timesteps": 200000,
            "stage2_timesteps": 80000,
            "eval_episodes": 8,
            "disable_shadow_reset": True,
            "disable_incumbent_continue": True,
            "base_seed": 42,
            "pass_seed_stride": 1000,
            "paired_same_pool_diagnostic": True,
        },
    )()
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "eval_episodes": 6,
        }
    }

    schedule_path, schedule = _build_high_budget_pass_schedule(
        args=args,
        report_root=tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training",
        bid="batch123",
        base_schedule=base,
        traders=["stable"],
        pass_index=2,
        continue_overrides={
            "stable": {
                "force_continue_artifact_id": "artifact_s",
                "force_continue_manifest_path": "manifest_s.json",
                "force_continue_source": "best_so_far_pass",
                "force_continue_signature": "sig_s",
            }
        },
    )

    assert _build_high_budget_pass_schedule is manual_runtime_helpers._build_high_budget_pass_schedule
    assert schedule_path == (
        tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training" / "generated_schedules" / "batch123__pass2.json"
    )
    assert json.loads(schedule_path.read_text(encoding="utf-8")) == schedule
    assert schedule["stable"]["stage1_timesteps"] == 200000
    assert schedule["stable"]["force_continue_artifact_id"] == "artifact_s"
    assert schedule["stable"]["force_continue_manifest_path"] == "manifest_s.json"
    assert schedule["stable"]["request_purpose"] == "stable_same_day_current_formal_baseline_evidence"
    assert schedule["__manual_compat_training__"]["pass_index"] == 2
    assert schedule["__manual_compat_training__"]["pass_seed"] == 1042
    assert schedule["__manual_compat_training__"]["continue_override_traders"] == ["stable"]
    assert schedule["__manual_compat_training__"]["request_purpose"] == "stable_same_day_current_formal_baseline_evidence"
    assert "__high_budget_training__" not in schedule


def test_build_high_budget_screening_schedule_uses_runtime_helper_and_writes_schedule(tmp_path: Path) -> None:
    args = type(
        "Args",
        (),
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "screening_formal_repeat_runs": 2,
            "screening_stage1_timesteps": 100,
            "screening_stage2_timesteps": 50,
            "screening_eval_episodes": 6,
            "disable_shadow_reset": True,
            "disable_incumbent_continue": True,
            "base_seed": 42,
        },
    )()
    base = {
        "stable": {
            "formal_repeat_runs": 1,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "eval_episodes": 6,
        }
    }

    schedule_path, schedule = _build_high_budget_screening_schedule(
        args=args,
        report_root=tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training",
        bid="batch123",
        base_schedule=base,
        traders=["stable"],
    )

    assert _build_high_budget_screening_schedule is manual_runtime_helpers._build_high_budget_screening_schedule
    assert schedule_path == (
        tmp_path
        / "runtime_data"
        / "tmp"
        / "rl_manual_compat_training"
        / "generated_schedules"
        / "batch123__screening.json"
    )
    assert json.loads(schedule_path.read_text(encoding="utf-8")) == schedule
    assert schedule["stable"]["formal_repeat_runs"] == 2
    assert schedule["stable"]["stage1_timesteps"] == 100
    assert schedule["stable"]["stage2_timesteps"] == 50
    assert schedule["stable"]["eval_episodes"] == 6
    assert schedule["stable"]["shadow_reset_enabled"] is False
    assert schedule["__manual_compat_training__"]["pass_index"] == 1
    assert schedule["__manual_compat_training__"]["pass_seed"] == 42
    assert schedule["__manual_compat_training__"]["pass_seed_stride"] == 0
    assert "__high_budget_training__" not in schedule


def test_build_high_budget_inner_training_command_wrapper_preserves_legacy_regression_patch(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    args = type(
        "Args",
        (),
        {
            "device": "cpu",
            "as_of_date": "",
            "observation_schema_version": "",
            "max_parallel_traders": 4,
            "dry_run": False,
        },
    )()
    original_runtime_selector = manual_runtime_helpers._selected_reward_candidate_traders_requiring_regression
    monkeypatch.setattr(
        manual_tool,
        "_selected_reward_candidate_traders_requiring_regression",
        lambda *, sched, traders: True,
    )

    command = _build_high_budget_inner_training_command(
        args=args,
        derived_schedule={"stable": {"optimization_lane": "formal"}},
        generated_schedule_path=Path("runtime_data/tmp/demo.json"),
        traders=["stable"],
        seed=42,
    )

    assert command[3] == "regression"
    assert manual_runtime_helpers._selected_reward_candidate_traders_requiring_regression is original_runtime_selector


def test_build_high_budget_inner_training_command_uses_runtime_helper_hook_wrapper(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    captured: dict[str, object] = {}

    def fake_command_builder(*, args, derived_schedule, generated_schedule_path, traders, seed, command_hooks):
        captured["args"] = args
        captured["derived_schedule"] = derived_schedule
        captured["generated_schedule_path"] = generated_schedule_path
        captured["traders"] = traders
        captured["seed"] = seed
        captured["command_hooks"] = dict(command_hooks)
        return ["python", "tools/run_rl_training_from_schedule.py"]

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_build_high_budget_inner_training_command_with_hooks",
        fake_command_builder,
    )
    args = type(
        "Args",
        (),
        {
            "device": "cpu",
            "as_of_date": "",
            "observation_schema_version": "",
            "max_parallel_traders": 4,
            "dry_run": False,
        },
    )()

    command = manual_tool._build_high_budget_inner_training_command(
        args=args,
        derived_schedule={"stable": {"optimization_lane": "formal"}},
        generated_schedule_path=Path("runtime_data/tmp/demo.json"),
        traders=["stable"],
        seed=42,
    )

    assert command == ["python", "tools/run_rl_training_from_schedule.py"]
    assert captured["args"] is args
    assert captured["traders"] == ["stable"]
    assert captured["seed"] == 42
    hooks = _require_object_dict(captured["command_hooks"])
    assert hooks["_selected_reward_candidate_traders_requiring_regression"] is (
        manual_tool._selected_reward_candidate_traders_requiring_regression
    )
    assert hooks["_ensure_allow_diagnostic_schedule_flag"] is manual_tool._ensure_allow_diagnostic_schedule_flag


def test_build_high_budget_inner_training_command_hooks_preserve_manual_hook_refs() -> None:
    def fake_selected_reward_candidate_traders_requiring_regression() -> None:
        return None

    def fake_ensure_allow_diagnostic_schedule_flag() -> None:
        return None

    hooks = manual_runtime_helpers._build_high_budget_inner_training_command_hooks(
        selected_reward_candidate_traders_requiring_regression_func=(
            fake_selected_reward_candidate_traders_requiring_regression
        ),
        ensure_allow_diagnostic_schedule_flag_func=fake_ensure_allow_diagnostic_schedule_flag,
    )

    assert hooks == {
        "_selected_reward_candidate_traders_requiring_regression": (
            fake_selected_reward_candidate_traders_requiring_regression
        ),
        "_ensure_allow_diagnostic_schedule_flag": fake_ensure_allow_diagnostic_schedule_flag,
    }


def test_run_high_budget_screening_stage_uses_runtime_helper_wrapper(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    captured: dict[str, object] = {}

    def fake_screening_stage(**kwargs):
        captured.update(kwargs)
        return {"status": "completed"}, {"stable": {"seed": 1}}, None

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_run_high_budget_screening_stage_with_runtime",
        fake_screening_stage,
    )
    args = type(
        "Args",
        (),
        {
            "dry_run": False,
            "device": "cpu",
            "base_seed": 42,
            "max_parallel_traders": 1,
            "as_of_date": "2026-03-22",
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        },
    )()

    summary, overrides, exit_code = manual_tool._run_high_budget_screening_stage(
        args=args,
        bid="bid1",
        base_schedule={"stable": {}},
        base_schedule_path=Path("config/training_schedule.json"),
        generated_schedule_path=Path("runtime_data/tmp/pass1.json"),
        traders=["stable"],
        screening_requested=True,
        screening_enabled=True,
        screening_profile={"selection_policy": "fee_first_v1"},
        preflight={"status": "ready"},
        market_env_preflight={"status": "ready"},
        plan_input_consistency_preflight={"status": "ready"},
        selector_quality_quickcheck={"status": "ok"},
    )

    assert summary == {"status": "completed"}
    assert overrides == {"stable": {"seed": 1}}
    assert exit_code is None
    assert captured["args"] is args
    runtime = _require_object_dict(captured["screening_stage_runtime"])
    assert runtime["_build_initial_screening_summary"] is manual_tool._build_initial_screening_summary
    assert runtime["_build_high_budget_screening_schedule"] is manual_tool._build_high_budget_screening_schedule
    assert runtime["_run_screening_schedule_once"] is manual_tool._run_screening_schedule_once
    assert runtime["_build_screening_failure_report"] is manual_tool._build_screening_failure_report
    assert runtime["_persist_and_print_screening_failure"] is manual_tool._persist_and_print_screening_failure
    assert runtime["_select_screening_candidates_from_batch"] is manual_tool._select_screening_candidates_from_batch


def test_build_high_budget_screening_stage_runtime_preserves_manual_runtime_hooks(tmp_path: Path) -> None:
    def fake_build_initial_screening_summary() -> None:
        return None

    def fake_build_high_budget_screening_schedule() -> None:
        return None

    def fake_run_screening_schedule_once() -> None:
        return None

    def fake_build_screening_run_summary_update() -> None:
        return None

    def fake_build_screening_failure_report() -> None:
        return None

    def fake_persist_and_print_screening_failure() -> None:
        return None

    def fake_select_screening_candidates_from_batch() -> None:
        return None

    def fake_build_continue_overrides_from_trader_reports() -> None:
        return None

    def fake_build_screening_completion_summary_update() -> None:
        return None

    runtime = manual_runtime_helpers._build_high_budget_screening_stage_runtime(
        build_initial_screening_summary_func=fake_build_initial_screening_summary,
        build_high_budget_screening_schedule_func=fake_build_high_budget_screening_schedule,
        report_root=tmp_path,
        run_screening_schedule_once_func=fake_run_screening_schedule_once,
        build_screening_run_summary_update_func=fake_build_screening_run_summary_update,
        build_screening_failure_report_func=fake_build_screening_failure_report,
        persist_and_print_screening_failure_func=fake_persist_and_print_screening_failure,
        select_screening_candidates_from_batch_func=fake_select_screening_candidates_from_batch,
        build_continue_overrides_from_trader_reports_func=fake_build_continue_overrides_from_trader_reports,
        build_screening_completion_summary_update_func=fake_build_screening_completion_summary_update,
    )

    assert runtime == {
        "_build_initial_screening_summary": fake_build_initial_screening_summary,
        "_build_high_budget_screening_schedule": fake_build_high_budget_screening_schedule,
        "_REPORT_ROOT": tmp_path,
        "_run_screening_schedule_once": fake_run_screening_schedule_once,
        "_build_screening_run_summary_update": fake_build_screening_run_summary_update,
        "_build_screening_failure_report": fake_build_screening_failure_report,
        "_persist_and_print_screening_failure": fake_persist_and_print_screening_failure,
        "_select_screening_candidates_from_batch": fake_select_screening_candidates_from_batch,
        "_build_continue_overrides_from_trader_reports": fake_build_continue_overrides_from_trader_reports,
        "_build_screening_completion_summary_update": fake_build_screening_completion_summary_update,
    }


def test_build_manual_high_budget_screening_stage_runtime_preserves_manual_hooks() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    runtime = manual_tool._build_manual_high_budget_screening_stage_runtime()

    assert runtime["_build_initial_screening_summary"] is manual_tool._build_initial_screening_summary
    assert runtime["_build_high_budget_screening_schedule"] is manual_tool._build_high_budget_screening_schedule
    assert runtime["_REPORT_ROOT"] == manual_tool._REPORT_ROOT
    assert runtime["_run_screening_schedule_once"] is manual_tool._run_screening_schedule_once
    assert runtime["_build_screening_run_summary_update"] is manual_tool._build_screening_run_summary_update
    assert runtime["_build_screening_failure_report"] is manual_tool._build_screening_failure_report
    assert runtime["_persist_and_print_screening_failure"] is manual_tool._persist_and_print_screening_failure
    assert runtime["_select_screening_candidates_from_batch"] is manual_tool._select_screening_candidates_from_batch
    assert runtime["_build_continue_overrides_from_trader_reports"] is (
        manual_tool._build_continue_overrides_from_trader_reports
    )
    assert runtime["_build_screening_completion_summary_update"] is (
        manual_tool._build_screening_completion_summary_update
    )


def test_paired_same_pool_diagnostic_stage_runtime_helper_preserves_legacy_patch_surface(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    captured: dict[str, object] = {}

    def fake_write_json(path, payload):
        captured["written_path"] = path
        captured["written_payload"] = dict(payload)

    def fake_run_diag(**kwargs):
        captured["diagnostic_run_kwargs"] = dict(kwargs)
        return {"returncode": 0, "batch_obj": {"status": "success"}}

    args = type(
        "Args",
        (),
        {
            "paired_same_pool_diagnostic": True,
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "stage1_timesteps": 100,
            "stage2_timesteps": 50,
            "eval_episodes": 6,
            "dry_run": False,
            "device": "cpu",
            "base_seed": 42,
            "max_parallel_traders": 1,
            "as_of_date": "2026-03-22",
            "disable_incumbent_continue": True,
        },
    )()

    out = manual_runtime_helpers._run_paired_same_pool_diagnostic_stage_with_runtime(
        args=args,
        bid="bid1",
        base_schedule={"stable": {}},
        traders=["stable"],
        trader_reports={"stable": {"run_id": "formal_run_stable"}},
        initial_continue_overrides={},
        continue_source_snapshot={
            "stable": {
                "compatible": True,
                "artifact_id": "artifact_s",
                "manifest_path": "manifest_s.json",
                "source": "incumbent_registry",
            }
        },
        paired_same_pool_diagnostic_summary={"requested": True, "status": "pending"},
        paired_same_pool_runtime={
            "_build_paired_same_pool_diagnostic_availability": (
                manual_tool._build_paired_same_pool_diagnostic_availability
            ),
            "_build_continue_overrides_from_continue_source_snapshot": (
                manual_tool._build_continue_overrides_from_continue_source_snapshot
            ),
            "_build_same_pool_paired_diagnostic_schedule": manual_tool._build_same_pool_paired_diagnostic_schedule,
            "_GENERATED_SCHEDULE_DIR": Path("runtime_data/tmp/rl_manual_compat_training/generated_schedules"),
            "_write_json": fake_write_json,
            "_run_paired_same_pool_diagnostic_once": fake_run_diag,
            "_build_paired_same_pool_diagnostic_run_update": lambda **kwargs: {
                "status": "completed",
                "diagnostic_traders": list(kwargs["diagnostic_traders"]),
            },
        },
    )

    assert out["status"] == "completed"
    assert out["available_traders"] == ["stable"]
    assert out["diagnostic_traders"] == ["stable"]
    assert out["generated_schedule_path"].endswith("bid1__paired_same_pool.json")
    assert out["start_source"] == "selection_reuse_only_no_continue"
    diagnostic_run_kwargs = _require_object_dict(captured["diagnostic_run_kwargs"])
    written_payload = _require_object_dict(captured["written_payload"])
    stable_payload = _require_object_dict(written_payload["stable"])
    schedule_meta = _require_object_dict(written_payload["__schedule_meta__"])
    assert diagnostic_run_kwargs["reuse_selection_run_ids_by_trader"] == {
        "stable": "formal_run_stable"
    }
    assert diagnostic_run_kwargs["compare_baseline_run_ids_by_trader"] == {
        "stable": "formal_run_stable"
    }
    assert stable_payload["request_purpose"] == "same_pool_paired_control"
    assert stable_payload["compare_baseline_source"] == "selection_reuse_control"
    assert stable_payload["registry_write_enabled"] is False
    assert stable_payload["disable_incumbent_continue"] is True
    assert "force_continue_artifact_id" not in stable_payload
    assert schedule_meta["diagnostic_only"] is True
    assert manual_tool._build_paired_same_pool_diagnostic_availability is (
        manual_runtime_helpers._build_paired_same_pool_diagnostic_availability
    )


def test_build_paired_same_pool_diagnostic_runtime_preserves_manual_runtime_hooks(
    tmp_path: Path,
) -> None:
    def fake_build_paired_same_pool_diagnostic_availability() -> None:
        return None

    def fake_build_continue_overrides_from_continue_source_snapshot() -> None:
        return None

    def fake_build_same_pool_paired_diagnostic_schedule() -> None:
        return None

    def fake_write_json() -> None:
        return None

    def fake_run_paired_same_pool_diagnostic_once() -> None:
        return None

    def fake_build_paired_same_pool_diagnostic_run_update() -> None:
        return None

    runtime = manual_runtime_helpers._build_paired_same_pool_diagnostic_runtime(
        build_paired_same_pool_diagnostic_availability_func=(
            fake_build_paired_same_pool_diagnostic_availability
        ),
        build_continue_overrides_from_continue_source_snapshot_func=(
            fake_build_continue_overrides_from_continue_source_snapshot
        ),
        build_same_pool_paired_diagnostic_schedule_func=fake_build_same_pool_paired_diagnostic_schedule,
        generated_schedule_dir=tmp_path,
        write_json_func=fake_write_json,
        run_paired_same_pool_diagnostic_once_func=fake_run_paired_same_pool_diagnostic_once,
        build_paired_same_pool_diagnostic_run_update_func=fake_build_paired_same_pool_diagnostic_run_update,
    )

    assert runtime == {
        "_build_paired_same_pool_diagnostic_availability": (
            fake_build_paired_same_pool_diagnostic_availability
        ),
        "_build_continue_overrides_from_continue_source_snapshot": (
            fake_build_continue_overrides_from_continue_source_snapshot
        ),
        "_build_same_pool_paired_diagnostic_schedule": fake_build_same_pool_paired_diagnostic_schedule,
        "_GENERATED_SCHEDULE_DIR": tmp_path,
        "_write_json": fake_write_json,
        "_run_paired_same_pool_diagnostic_once": fake_run_paired_same_pool_diagnostic_once,
        "_build_paired_same_pool_diagnostic_run_update": fake_build_paired_same_pool_diagnostic_run_update,
    }


def test_build_manual_paired_same_pool_diagnostic_runtime_preserves_manual_hooks() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    runtime = manual_tool._build_manual_paired_same_pool_diagnostic_runtime()

    assert runtime["_build_paired_same_pool_diagnostic_availability"] is (
        manual_tool._build_paired_same_pool_diagnostic_availability
    )
    assert runtime["_build_continue_overrides_from_continue_source_snapshot"] is (
        manual_tool._build_continue_overrides_from_continue_source_snapshot
    )
    assert runtime["_build_same_pool_paired_diagnostic_schedule"] is (
        manual_tool._build_same_pool_paired_diagnostic_schedule
    )
    assert runtime["_GENERATED_SCHEDULE_DIR"] == manual_tool._GENERATED_SCHEDULE_DIR
    assert runtime["_write_json"] is manual_tool._write_json
    assert runtime["_run_paired_same_pool_diagnostic_once"] is manual_tool._run_paired_same_pool_diagnostic_once
    assert runtime["_build_paired_same_pool_diagnostic_run_update"] is (
        manual_tool._build_paired_same_pool_diagnostic_run_update
    )


def test_terminate_high_budget_active_process_handles_timeout_kill() -> None:
    class FakeProc:
        def __init__(self) -> None:
            self.events: list[tuple[str, float | None]] = []
            self.wait_calls = 0

        def poll(self):
            return None

        def terminate(self) -> None:
            self.events.append(("terminate", None))

        def wait(self, timeout=None) -> None:
            self.wait_calls += 1
            self.events.append(("wait", timeout))
            if self.wait_calls == 1:
                raise manual_runtime_helpers.subprocess.TimeoutExpired(cmd="fake", timeout=timeout)

        def kill(self) -> None:
            self.events.append(("kill", None))

    proc = FakeProc()

    manual_runtime_helpers._terminate_high_budget_active_process(
        proc=proc,
        process_exceptions=(RuntimeError,),
    )

    assert proc.events == [
        ("terminate", None),
        ("wait", 10.0),
        ("kill", None),
        ("wait", 5.0),
    ]


def test_find_matching_active_formal_batch_task_uses_runtime_helper(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._find_matching_active_formal_batch_task is manual_runtime_helpers._find_matching_active_formal_batch_task
    monkeypatch.setattr(
        manual_runtime_helpers,
        "list_active_training_tasks",
        lambda: [
            {
                "task_id": "old",
                "job_key": "rl_formal_training",
                "status": "running",
                "schedule_path": "/tmp/schedule.json",
                "started_at_utc": "2026-01-01T00:00:00+00:00",
            },
            {
                "task_id": "new",
                "job_key": "rl_formal_training",
                "status": "running",
                "schedule_path": "/tmp/schedule.json",
                "started_at_utc": "2026-01-02T00:00:00+00:00",
            },
            {
                "task_id": "other",
                "job_key": "rl_formal_training",
                "status": "running",
                "schedule_path": "/tmp/other.json",
                "started_at_utc": "2026-01-03T00:00:00+00:00",
            },
            {
                "task_id": "done",
                "job_key": "rl_formal_training",
                "status": "success",
                "schedule_path": "/tmp/schedule.json",
                "started_at_utc": "2026-01-04T00:00:00+00:00",
            },
        ],
    )

    out = manual_tool._find_matching_active_formal_batch_task(schedule_path="/tmp/schedule.json")

    assert out["task_id"] == "new"
    assert manual_tool._find_matching_active_formal_batch_task(schedule_path="/tmp/missing.json") == {}
    assert manual_tool._find_matching_active_formal_batch_task(schedule_path="") == {}


def test_build_paired_same_pool_diagnostic_command_uses_runtime_helper_and_preserves_flags() -> None:
    command = _build_paired_same_pool_diagnostic_command(
        device="cpu",
        generated_schedule_path=Path("runtime_data/tmp/diag.json"),
        traders=["stable", "trend"],
        seed=123,
        max_parallel_traders=2,
        as_of_date="2026-03-19",
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        reuse_selection_run_ids_by_trader={"trend": "reuse_t", "stable": "reuse_s", "explorer": ""},
        compare_baseline_run_ids_by_trader={"trend": "base_t", "stable": "base_s"},
        dry_run=True,
    )

    assert (
        _build_paired_same_pool_diagnostic_command
        is manual_runtime_helpers._build_paired_same_pool_diagnostic_command
    )
    assert command == [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        "cpu",
        "--schedule-path",
        "runtime_data/tmp/diag.json",
        "--trader-types",
        "stable,trend",
        "--seed",
        "123",
        "--max-parallel-traders",
        "2",
        "--allow-diagnostic-schedule",
        "--as-of-date",
        "2026-03-19",
        "--observation-schema-version",
        RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "--reuse-selection-from-run-id",
        "stable=reuse_s,trend=reuse_t",
        "--compare-baseline-run-id",
        "stable=base_s,trend=base_t",
        "--dry-run",
    ]


def test_build_screening_schedule_command_uses_runtime_helper_and_preserves_flags() -> None:
    command = _build_screening_schedule_command(
        device="cpu",
        generated_schedule_path=Path("runtime_data/tmp/screening.json"),
        traders=["stable", "trend"],
        seed=321,
        max_parallel_traders=2,
        as_of_date="2026-03-20",
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        dry_run=True,
    )

    assert _build_screening_schedule_command is manual_runtime_helpers._build_screening_schedule_command
    assert command == [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        "cpu",
        "--schedule-path",
        "runtime_data/tmp/screening.json",
        "--trader-types",
        "stable,trend",
        "--seed",
        "321",
        "--max-parallel-traders",
        "2",
        "--as-of-date",
        "2026-03-20",
        "--observation-schema-version",
        RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "--allow-diagnostic-schedule",
        "--dry-run",
    ]


def test_exit_invalid_screening_profile_writes_manual_latest_only_and_prints_payload(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    monkeypatch.chdir(tmp_path)
    report = {
        "status": "blocked",
        "reason": "invalid_screening_profile",
        "screening": {"requested": True, "enabled": False},
    }

    assert manual_runtime_helpers._exit_invalid_screening_profile(report=report) == 2

    manual_last = tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training_last.json"
    high_budget_last = tmp_path / "runtime_data" / "tmp" / "rl_high_budget_training_last.json"
    assert json.loads(manual_last.read_text(encoding="utf-8")) == report
    assert not high_budget_last.exists()
    assert '"reason": "invalid_screening_profile"' in capsys.readouterr().out


def test_persist_and_print_screening_failure_uses_runtime_helper_and_preserves_outputs(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    report_root = tmp_path / "reports"
    manual_last = tmp_path / "manual_last.json"
    monkeypatch.setattr(manual_runtime_helpers, "_REPORT_ROOT", report_root)
    monkeypatch.setattr(manual_runtime_helpers, "_MANUAL_COMPAT_REPORT_LAST_PATH", manual_last)

    assert manual_tool._persist_and_print_screening_failure is (
        manual_runtime_helpers._persist_and_print_screening_failure
    )
    assert _persist_and_print_screening_failure is manual_runtime_helpers._persist_and_print_screening_failure

    report = {"status": "failed", "reason": "screening_batch_command_failed", "batch_id": "bid_1"}
    report_path = manual_tool._persist_and_print_screening_failure(
        bid="bid_1",
        report=report,
        status="failed",
        reason="screening_batch_command_failed",
    )

    printed = json.loads(capsys.readouterr().out)
    assert report_path == report_root / "bid_1.json"
    assert json.loads(report_path.read_text(encoding="utf-8")) == report
    assert json.loads(manual_last.read_text(encoding="utf-8")) == report
    assert printed == {
        "status": "failed",
        "reason": "screening_batch_command_failed",
        "report_path": report_path.as_posix(),
    }


def test_build_schedule_subprocess_run_result_uses_runtime_helper_and_preserves_payload(tmp_path: Path) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_schedule_subprocess_run_result is (
        manual_runtime_helpers._build_schedule_subprocess_run_result
    )

    batch_result_path = tmp_path / "batch_result.json"
    out = manual_tool._build_schedule_subprocess_run_result(
        command=["python", "tools/run_rl_training_from_schedule.py"],
        returncode=2,
        stdout="child stdout",
        stderr="child stderr",
        batch_obj={"status": "failed"},
        batch_result_path=batch_result_path,
    )

    assert out == {
        "command": ["python", "tools/run_rl_training_from_schedule.py"],
        "returncode": 2,
        "stdout": "child stdout",
        "stderr": "child stderr",
        "batch_obj": {"status": "failed"},
        "batch_result_path": batch_result_path.as_posix(),
    }

    missing_path = manual_tool._build_schedule_subprocess_run_result(
        command=[],
        returncode=0,
        stdout="",
        stderr="",
        batch_obj={},
        batch_result_path=None,
    )
    assert missing_path["batch_result_path"] == ""


def test_run_schedule_command_once_uses_runtime_helper_and_preserves_payload(tmp_path: Path) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    class FakeProc:
        returncode = 0
        stdout = '{"status":"success"}'
        stderr = ""

    calls: list[tuple[list[str], bool, bool]] = []

    def fake_run(command: list[str], *, capture_output: bool, text: bool) -> FakeProc:
        calls.append((list(command), bool(capture_output), bool(text)))
        return FakeProc()

    batch_result_path = tmp_path / "batch_result.json"

    def fake_extract(child_node: dict[str, str]) -> tuple[dict[str, str], Path]:
        assert child_node == {"stdout": '{"status":"success"}'}
        return {"status": "success", "batch_id": "batch_1"}, batch_result_path

    assert manual_tool._run_schedule_command_once is manual_runtime_helpers._run_schedule_command_once
    assert _run_schedule_command_once is manual_runtime_helpers._run_schedule_command_once

    out = manual_tool._run_schedule_command_once(
        command=["python", "tools/run_rl_training_from_schedule.py"],
        run_command=fake_run,
        extract_child_batch_payload=fake_extract,
    )

    assert calls == [(["python", "tools/run_rl_training_from_schedule.py"], True, True)]
    assert out == {
        "command": ["python", "tools/run_rl_training_from_schedule.py"],
        "returncode": 0,
        "stdout": '{"status":"success"}',
        "stderr": "",
        "batch_obj": {"status": "success", "batch_id": "batch_1"},
        "batch_result_path": batch_result_path.as_posix(),
    }


def test_run_screening_schedule_once_uses_runtime_helper_and_preserves_command(tmp_path: Path) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    class FakeProc:
        returncode = 0
        stdout = '{"batch_id":"screening_batch"}'
        stderr = ""

    calls: list[list[str]] = []

    def fake_run(command: list[str], *, capture_output: bool, text: bool) -> FakeProc:
        assert capture_output is True
        assert text is True
        calls.append(list(command))
        return FakeProc()

    batch_result_path = tmp_path / "screening_batch.json"

    def fake_extract(child_node: dict[str, str]) -> tuple[dict[str, str], Path]:
        assert child_node == {"stdout": '{"batch_id":"screening_batch"}'}
        return {"status": "success", "batch_id": "screening_batch"}, batch_result_path

    assert manual_tool._run_screening_schedule_once is manual_runtime_helpers._run_screening_schedule_once
    out = manual_tool._run_screening_schedule_once(
        device="cpu",
        generated_schedule_path=tmp_path / "screening_schedule.json",
        traders=["stable", "trend"],
        seed=42,
        max_parallel_traders=2,
        as_of_date="2026-06-20",
        observation_schema_version="d1_observation_v10",
        dry_run=True,
        run_command=fake_run,
        extract_child_batch_payload=fake_extract,
    )

    assert calls == [
        [
            "python",
            "tools/run_rl_training_from_schedule.py",
            "--mode",
            "formal",
            "--device",
            "cpu",
            "--schedule-path",
            (tmp_path / "screening_schedule.json").as_posix(),
            "--trader-types",
            "stable,trend",
            "--seed",
            "42",
            "--max-parallel-traders",
            "2",
            "--as-of-date",
            "2026-06-20",
            "--observation-schema-version",
            "d1_observation_v10",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ]
    ]
    assert out["batch_obj"] == {"status": "success", "batch_id": "screening_batch"}
    assert out["batch_result_path"] == batch_result_path.as_posix()


def test_run_paired_same_pool_diagnostic_once_uses_runtime_helper_and_preserves_command(tmp_path: Path) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    class FakeProc:
        returncode = 0
        stdout = '{"batch_id":"diag_batch"}'
        stderr = ""

    calls: list[list[str]] = []

    def fake_run(command: list[str], *, capture_output: bool, text: bool) -> FakeProc:
        assert capture_output is True
        assert text is True
        calls.append(list(command))
        return FakeProc()

    batch_result_path = tmp_path / "diag_batch.json"

    def fake_extract(child_node: dict[str, str]) -> tuple[dict[str, str], Path]:
        assert child_node == {"stdout": '{"batch_id":"diag_batch"}'}
        return {"status": "success", "batch_id": "diag_batch"}, batch_result_path

    assert manual_tool._run_paired_same_pool_diagnostic_once is (
        manual_runtime_helpers._run_paired_same_pool_diagnostic_once
    )
    out = manual_tool._run_paired_same_pool_diagnostic_once(
        device="cpu",
        generated_schedule_path=tmp_path / "diag_schedule.json",
        traders=["stable", "trend"],
        seed=43,
        max_parallel_traders=1,
        as_of_date="2026-06-20",
        observation_schema_version="d1_observation_v10",
        reuse_selection_run_ids_by_trader={"stable": "reuse_s"},
        compare_baseline_run_ids_by_trader={"trend": "base_t"},
        dry_run=False,
        run_command=fake_run,
        extract_child_batch_payload=fake_extract,
    )

    assert calls == [
        [
            "python",
            "tools/run_rl_training_from_schedule.py",
            "--mode",
            "formal",
            "--device",
            "cpu",
            "--schedule-path",
            (tmp_path / "diag_schedule.json").as_posix(),
            "--trader-types",
            "stable,trend",
            "--seed",
            "43",
            "--max-parallel-traders",
            "1",
            "--allow-diagnostic-schedule",
            "--as-of-date",
            "2026-06-20",
            "--observation-schema-version",
            "d1_observation_v10",
            "--reuse-selection-from-run-id",
            "stable=reuse_s",
            "--compare-baseline-run-id",
            "trend=base_t",
        ]
    ]
    assert out["batch_obj"] == {"status": "success", "batch_id": "diag_batch"}
    assert out["batch_result_path"] == batch_result_path.as_posix()


def test_main_blocks_invalid_screening_profile(monkeypatch, tmp_path: Path, capsys) -> None:
    mod = high_budget_tool_mod

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_rl_high_budget_training.py",
            "--screening-formal-repeat-runs",
            "2",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert '"reason": "invalid_screening_profile"' in out


def test_main_screening_selected_artifact_is_injected_into_pass1_schedule(monkeypatch, tmp_path: Path) -> None:
    mod = high_budget_tool_mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "training_schedule.json").write_text(
        json_dumps(
            {
                "stable": {
                    "formal_repeat_runs": 1,
                    "repeat_seed_stride": 1,
                    "formal_repeat_selection_mode": "same_pool",
                    "stage1_timesteps": 1000,
                    "stage2_timesteps": 500,
                    "eval_episodes": 2,
                }
            }
        ),
        encoding="utf-8",
    )

    manifest_a = tmp_path / "screen_a_manifest.json"
    manifest_b = tmp_path / "screen_b_manifest.json"
    manifest_main = tmp_path / "main_manifest.json"
    for path in (manifest_a, manifest_b, manifest_main):
        path.write_text(
            f'{{"metadata":{{"model_compatibility_signature":{{"observation_schema_version":"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"}}}}}}\n',
            encoding="utf-8",
        )

    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260318",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache"},
    )
    monkeypatch.setattr(
        mod,
        "_ensure_latest_trading_plan_input_consistency",
        lambda **kwargs: {
            "facts_only": True,
            "status": "ready",
            "latest_plan_window_end": "2026-03-22",
            "stale_plan_inputs": False,
            "refresh_status": "refreshed_ok",
            "blocked": False,
        },
    )
    monkeypatch.setattr(
        mod,
        "_build_stock_selection_quality_quickcheck",
        lambda **kwargs: {
            "status": "ok",
            "stop_training_recommended": False,
            "recommended_action": "continue_training",
            "severe_traders": [],
            "warning_traders": [],
            "summary_line": "",
        },
    )
    monkeypatch.setattr(mod, "_load_registry_snapshot", lambda: {})
    monkeypatch.setattr(mod, "_load_bootstrap_registry_snapshot", lambda: {})
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "build_rl_evaluation_p1_facts", lambda **kwargs: {})
    monkeypatch.setattr(mod, "_find_matching_active_formal_batch_task", lambda **kwargs: None)

    screening_batch_obj = {
        "status": "success",
        "batch_id": "screen_batch_001",
        "results_by_trader_type": {
            "stable": {
                "repeat_results": [
                    {
                        "repeat_index": 1,
                        "repeat_total": 2,
                        "seed": 42,
                        "repeat_selection_mode": "new_pool",
                        "result": {
                            "trader_type": "stable",
                            "run_id": "screen_run_a",
                            "artifact_id": "screen_artifact_a",
                            "manifest_path": str(manifest_a),
                            "promotion_decision": {"challenger_compare_score": 0.41},
                            "metrics": {
                                "compare": {
                                    "challenger_summary": {
                                        "quality_gate_passed": True,
                                        "evidence_gate_passed": True,
                                        "profitability_after_fee": 0.010,
                                        "profitability_mean": 0.020,
                                        "max_drawdown_mean": -0.120,
                                    }
                                }
                            },
                        },
                    },
                    {
                        "repeat_index": 2,
                        "repeat_total": 2,
                        "seed": 43,
                        "repeat_selection_mode": "same_pool",
                        "result": {
                            "trader_type": "stable",
                            "run_id": "screen_run_b",
                            "artifact_id": "screen_artifact_b",
                            "manifest_path": str(manifest_b),
                            "promotion_decision": {"challenger_compare_score": 0.350},
                            "metrics": {
                                "compare": {
                                    "challenger_summary": {
                                        "quality_gate_passed": True,
                                        "evidence_gate_passed": True,
                                        "profitability_after_fee": 0.018,
                                        "profitability_mean": 0.019,
                                        "max_drawdown_mean": -0.130,
                                    }
                                }
                            },
                        },
                    },
                ]
            }
        },
    }
    monkeypatch.setattr(
        mod,
        "_run_screening_schedule_once",
        lambda **kwargs: {
            "command": ["python", "tools/run_rl_training_from_schedule.py"],
            "returncode": 0,
            "stdout": "",
            "stderr": "",
            "batch_obj": screening_batch_obj,
            "batch_result_path": "runtime_data/tmp/screening_batch.json",
        },
    )

    main_batch_obj = {
        "status": "success",
        "batch_id": "main_batch_001",
        "execution": {
            "requested_max_parallel_traders": 1,
            "effective_max_parallel_traders": 1,
            "serial_fallback": True,
            "wave_count": 1,
            "waves": [],
            "wall_seconds": 1.0,
            "preflight_before": [],
            "preflight_after": [],
            "clean_after": True,
        },
        "results_by_trader_type": {
            "stable": {
                "status": "done",
                "result": {
                    "success": True,
                    "trader_type": "stable",
                    "run_id": "main_run_stable",
                    "artifact_id": "main_artifact_stable",
                    "manifest_path": str(manifest_main),
                    "training_mode": "self_bootstrap_continue",
                    "promotion_decision": {
                        "decision": "keep",
                        "challenger_compare_score": 0.02,
                        "challenger_compare_summary": {
                            "quality_gate_passed": True,
                            "evidence_gate_passed": True,
                            "profitability_after_fee": 0.012,
                            "profitability_mean": 0.018,
                            "max_drawdown_mean": -0.11,
                        },
                    },
                    "metrics": {
                        "eval": {
                            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.012},
                            "avg_episode_reward": 1.0,
                        },
                        "quality_gate": {"passed": True},
                    },
                    "evidence_gate": {"passed": True},
                },
            }
        },
    }
    monkeypatch.setattr(mod, "_extract_child_batch_payload", lambda child_node: (main_batch_obj, tmp_path / "main_batch_result.json"))

    class _FakeProc:
        def __init__(self) -> None:
            self.returncode = 0

        def poll(self):
            return 0

        def communicate(self):
            return ("{}", "")

    monkeypatch.setattr(mod.subprocess, "Popen", lambda *args, **kwargs: _FakeProc())

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_rl_high_budget_training.py",
            "--base-schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--as-of-date",
            "2026-03-22",
            "--observation-schema-version",
            RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "--screening-formal-repeat-runs",
            "2",
            "--screening-stage1-timesteps",
            "300",
                "--screening-stage2-timesteps",
                "120",
                "--screening-eval-episodes",
                "2",
            ],
        )

    assert mod.main() == 0

    pass1_schedule = next((tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training" / "generated_schedules").glob("*__pass1.json"))
    schedule_obj = json_load(pass1_schedule)
    assert schedule_obj["stable"]["force_continue_artifact_id"] == "screen_artifact_b"
    assert schedule_obj["stable"]["force_continue_manifest_path"] == str(manifest_b)

    report_path = tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training_last.json"
    report_obj = json_load(report_path)
    assert report_obj["screening"]["status"] == "completed"
    assert report_obj["screening"]["by_trader"]["stable"]["run_id"] == "screen_run_b"


def test_high_budget_index_daily_preflight_reads_dated_snapshots(tmp_path: Path) -> None:
    dataset_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dataset_dir.mkdir(parents=True)
    (dataset_dir / "20260313_index_daily.csv").write_text("x\n", encoding="utf-8")
    (dataset_dir / "20260318_index_daily.csv").write_text("x\n", encoding="utf-8")

    coverage = _collect_local_index_daily_coverage(dataset_dir=dataset_dir)
    preflight = _build_index_daily_preflight(coverage=coverage, as_of_date="2026-03-19")

    assert coverage["snapshot_file_count"] == 2
    assert coverage["latest_trade_date"] == "20260318"
    assert preflight["status"] == "ready"
    assert preflight["calendar_gap_days_vs_as_of_date"] == 1


def test_collect_market_env_cache_targets_reads_schedule_nodes() -> None:
    schedule = {
        "stable": {"market_env_index_symbol": "000001.SH", "market_env_lookback_days": 120},
        "trend": {"market_env_index_symbol": "000300.SH", "market_env_lookback_days": 150},
    }

    out = _collect_market_env_cache_targets(schedule=schedule, traders=["stable", "trend"])

    assert out["index_symbols"] == ["000001.SH", "000300.SH"]
    assert out["lookback_days"] == 150


def test_extract_turnover_cost_ratio_falls_back_to_cost_diagnostics() -> None:
    evalm = {
        "cost_diagnostics": {
            "estimated_fees_ratio_of_notional": {
                "realistic_with_min_commission": 0.00123,
            }
        }
    }

    assert _extract_turnover_cost_ratio is manual_runtime_helpers._extract_turnover_cost_ratio
    assert _extract_turnover_cost_ratio(evalm) == 0.00123


def test_extract_child_batch_payload_tolerates_mixed_stdout(tmp_path: Path) -> None:
    result_path = tmp_path / "batch.json"
    result_path.write_text(
        '{"status":"finished","batch_id":"b1","results_by_trader_type":{"stable":{"status":"done"}}}\n',
        encoding="utf-8",
    )
    stdout = "\n".join(
        [
            "2026-04-11 00:00:00 - some.logger - INFO - noise",
            '{"status":"success","result_path":"' + result_path.as_posix() + '"}',
            "/usr/local/lib/python3.11/site-packages/requests/__init__.py:113: RequestsDependencyWarning",
        ]
    )

    batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": stdout})

    assert _parse_batch_stdout is manual_runtime_helpers._parse_batch_stdout
    assert _extract_child_batch_payload is manual_runtime_helpers._extract_child_batch_payload
    assert batch_result_path == result_path
    assert batch_obj["batch_id"] == "b1"
    assert batch_obj["results_by_trader_type"]["stable"]["status"] == "done"


def test_build_high_budget_pass_failure_exit_kwargs_preserves_payload(tmp_path: Path) -> None:
    assert (
        _build_high_budget_pass_failure_exit_kwargs
        is manual_runtime_helpers._build_high_budget_pass_failure_exit_kwargs
    )

    def fake_update_progress(**kwargs):
        return kwargs

    out = _build_high_budget_pass_failure_exit_kwargs(
        status="failed",
        bid="bid_1",
        reason="child_failed",
        pass_index=3,
        traders=["stable", "trend"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        preflight={"status": "ok"},
        market_env_preflight={"ready": True},
        plan_input_consistency_preflight={"status": "ready"},
        pass_reports=[{"pass_index": 1}],
        receipt_id="receipt_1",
        update_progress=fake_update_progress,
        last_event="batch_command_failed",
        last_event_detail={"returncode": 2},
        exit_code=2,
        execution={"returncode": 2},
        receipt_payload_extra={"non_continue_traders": ["trend"]},
        emit_receipt=True,
        emit_summary=True,
    )

    assert out["bid"] == "bid_1"
    assert out["report"]["reason"] == "child_failed"
    assert out["report"]["execution"] == {"returncode": 2}
    assert out["pass_index"] == 3
    assert out["reason"] == "child_failed"
    assert out["status"] == "failed"
    assert out["generated_schedule_path"] == tmp_path / "generated.json"
    assert out["receipt_id"] == "receipt_1"
    assert out["update_progress"] is fake_update_progress
    assert out["last_event"] == "batch_command_failed"
    assert out["last_event_detail"] == {"returncode": 2}
    assert out["exit_code"] == 2
    assert out["receipt_payload_extra"] == {"non_continue_traders": ["trend"]}
    assert out["emit_receipt"] is True
    assert out["emit_summary"] is True


def test_build_high_budget_exit_control_fields_keep_shared_contract(tmp_path: Path) -> None:
    generated_schedule_path = tmp_path / "generated.json"

    out = manual_runtime_helpers._build_high_budget_exit_control_fields(
        generated_schedule_path=generated_schedule_path,
        receipt_id="receipt_1",
        last_event="blocked",
        last_event_detail={"reason": "preflight_blocked"},
        exit_code=2,
        receipt_payload_extra={"preflight": {"status": "blocked"}},
        emit_receipt=True,
        emit_summary=True,
    )

    assert out == {
        "generated_schedule_path": generated_schedule_path,
        "receipt_id": "receipt_1",
        "last_event": "blocked",
        "last_event_detail": {"reason": "preflight_blocked"},
        "exit_code": 2,
        "receipt_payload_extra": {"preflight": {"status": "blocked"}},
        "emit_receipt": True,
        "emit_summary": True,
    }


def test_build_high_budget_preflight_block_exit_kwargs_from_args_preserves_payload(tmp_path: Path) -> None:
    assert (
        _build_high_budget_preflight_block_exit_kwargs_from_args
        is manual_runtime_helpers._build_high_budget_preflight_block_exit_kwargs_from_args
    )
    args = argparse.Namespace(
        dry_run=True,
        observation_schema_version="obs_v1",
        formal_repeat_runs=2,
        stage1_timesteps=100,
        stage2_timesteps=50,
        eval_episodes=3,
        base_seed=42,
        pass_seed_stride=7,
        max_parallel_traders=2,
        sequential_passes=3,
        disable_shadow_reset=False,
        disable_incumbent_continue=True,
        require_continue_source=True,
        screening_formal_repeat_runs=1,
        screening_stage1_timesteps=10,
        screening_stage2_timesteps=5,
        screening_eval_episodes=1,
        paired_same_pool_diagnostic=False,
    )

    out = _build_high_budget_preflight_block_exit_kwargs_from_args(
        bid="bid_blocked",
        reason="preflight_blocked",
        traders=["stable", "explorer"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        preflight={"status": "blocked"},
        market_env_preflight={"ready": False},
        plan_input_consistency_preflight={"status": "blocked"},
        selector_quality_quickcheck={"status": "pause_recommended"},
        args=args,
        receipt_id="receipt_1",
        last_event="blocked",
        last_event_detail={"reason": "preflight_blocked"},
        started_at_utc="2026-06-20T01:02:03Z",
        current_pass_index=1,
        message="blocked message",
        extra_fields={"extra": {"ok": True}},
        receipt_payload_extra={"preflight": {"status": "blocked"}},
        emit_receipt=True,
        emit_summary=True,
    )

    assert out["bid"] == "bid_blocked"
    assert out["report"]["reason"] == "preflight_blocked"
    assert out["report"]["message"] == "blocked message"
    assert out["report"]["extra"] == {"ok": True}
    assert out["receipt_id"] == "receipt_1"
    assert out["generated_schedule_path"] == tmp_path / "generated.json"
    assert out["reason"] == "preflight_blocked"
    assert out["last_event"] == "blocked"
    assert out["last_event_detail"] == {"reason": "preflight_blocked"}
    assert out["started_at_utc"] == "2026-06-20T01:02:03Z"
    assert out["current_pass_index"] == 1
    assert out["total_units"] == 6
    assert out["receipt_payload_extra"] == {"preflight": {"status": "blocked"}}
    assert out["emit_receipt"] is True
    assert out["emit_summary"] is True
    assert out["exit_code"] == 2


def test_main_blocks_high_budget_when_selector_quality_pause_recommended(monkeypatch, tmp_path: Path, capsys) -> None:
    mod = high_budget_tool_mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "training_schedule.json").write_text(
        json_dumps(
            {
                "stable": {"formal_repeat_runs": 1, "stage1_timesteps": 1000, "stage2_timesteps": 500},
                "trend": {"formal_repeat_runs": 1, "stage1_timesteps": 1000, "stage2_timesteps": 500},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260318",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache"},
    )
    monkeypatch.setattr(
        mod,
        "_ensure_latest_trading_plan_input_consistency",
        lambda **kwargs: {
            "facts_only": True,
            "status": "ready",
            "latest_plan_window_end": "2026-03-22",
            "stale_plan_inputs": False,
            "refresh_status": "refreshed_ok",
            "blocked": False,
        },
    )
    monkeypatch.setattr(
        mod,
        "_build_stock_selection_quality_quickcheck",
        lambda **kwargs: {
            "status": "pause_recommended",
            "stop_training_recommended": True,
            "recommended_action": "pause_high_budget_and_repair_selector",
            "severe_traders": ["stable", "opportunistic"],
            "warning_traders": [],
            "summary_line": "selector 快检提示 2 个 trader 最近 4/12 周持续偏弱",
        },
    )
    monkeypatch.setattr(mod, "_load_registry_snapshot", lambda: {})
    monkeypatch.setattr(mod, "_load_bootstrap_registry_snapshot", lambda: {})
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_rl_high_budget_training.py",
            "--base-schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert '"reason": "selector_quality_pause_recommended"' in out

    report_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training").glob("*.json"))
    assert len(report_files) == 1
    report = Path(report_files[0]).read_text(encoding="utf-8")
    assert '"reason": "selector_quality_pause_recommended"' in report
    assert '"override_hint": "--allow-selector-quality-risk"' in report
