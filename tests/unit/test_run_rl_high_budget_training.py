import argparse
import ast
import io
import json
import os
import signal
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import tools.show_rl_training_batch_summary as show_batch_summary_mod
import tools.write_rl_training_handoff as write_handoff_mod
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools import rl_manual_compat_runtime_helpers as manual_runtime_helpers
from tools.rl_evaluation_p1_facts import build_market_stage_fit_facts

if TYPE_CHECKING:
    import tools.run_rl_manual_compat_training as high_budget_tool_mod
    from tools.run_rl_manual_compat_training import (
        _build_acceptance_summary,
        _build_continue_overrides_from_continue_source_snapshot,
        _build_continue_overrides_from_trader_reports,
        _build_continue_source_preflight_payload,
        _build_continue_source_snapshot,
        _build_high_budget_batch_finished_event_detail,
        _build_high_budget_child_progress_update,
        _build_high_budget_final_execution_summary,
        _build_high_budget_finish_receipt_payload,
        _build_high_budget_inner_training_command,
        _build_high_budget_pass_completed_event_detail,
        _build_high_budget_pass_failure_exit_kwargs,
        _build_high_budget_pass_failure_report,
        _build_high_budget_pass_report_entry,
        _build_high_budget_pass_schedule,
        _build_high_budget_pass_started_event_detail,
        _build_high_budget_preflight_block_exit_kwargs_from_args,
        _build_high_budget_preflight_block_report,
        _build_high_budget_preflight_block_report_from_args,
        _build_high_budget_preflight_passed_event_detail,
        _build_high_budget_profile_from_args,
        _build_high_budget_report_profile_from_args,
        _build_high_budget_runtime_exception_event_detail,
        _build_high_budget_runtime_exception_receipt_payload,
        _build_high_budget_schedule,
        _build_high_budget_screening_schedule,
        _build_high_budget_start_receipt_payload,
        _build_high_budget_success_report,
        _build_high_budget_terminal_summary_payload,
        _build_high_budget_termination_event_detail,
        _build_high_budget_termination_receipt_payload,
        _build_index_daily_preflight,
        _build_initial_paired_same_pool_diagnostic_summary,
        _build_initial_screening_summary,
        _build_paired_same_pool_diagnostic_availability,
        _build_paired_same_pool_diagnostic_command,
        _build_paired_same_pool_diagnostic_run_update,
        _build_parser,
        _build_pass_search_signature,
        _build_pass_trader_reports,
        _build_per_trader_min_profile_summary,
        _build_progress_payload,
        _build_registry_write_gate_summary_line,
        _build_same_pool_paired_diagnostic_schedule,
        _build_screening_completion_summary_update,
        _build_screening_profile_from_args,
        _build_screening_run_summary_update,
        _build_screening_schedule_command,
        _build_search_reuse_diagnostics,
        _build_trader_report,
        _build_training_vs_live_metric_summary,
        _collect_local_index_daily_coverage,
        _collect_market_env_cache_targets,
        _estimate_high_budget_eta_from_child_task,
        _extract_child_batch_payload,
        _extract_turnover_cost_ratio,
        _load_monthly_return_summary_for_trader,
        _merge_best_trader_reports,
        _normalize_traders,
        _parse_batch_stdout,
        _persist_and_print_screening_failure,
        _run_schedule_command_once,
        _select_screening_candidates_from_batch,
        _split_csv,
        _summarize_paired_same_pool_diagnostic_batch,
    )
else:
    import tools.run_rl_high_budget_training as high_budget_tool_mod
    from tools.run_rl_high_budget_training import (
        _build_acceptance_summary,
        _build_continue_overrides_from_continue_source_snapshot,
        _build_continue_overrides_from_trader_reports,
        _build_continue_source_preflight_payload,
        _build_continue_source_snapshot,
        _build_high_budget_batch_finished_event_detail,
        _build_high_budget_child_progress_update,
        _build_high_budget_final_execution_summary,
        _build_high_budget_finish_receipt_payload,
        _build_high_budget_inner_training_command,
        _build_high_budget_pass_completed_event_detail,
        _build_high_budget_pass_failure_exit_kwargs,
        _build_high_budget_pass_failure_report,
        _build_high_budget_pass_report_entry,
        _build_high_budget_pass_schedule,
        _build_high_budget_pass_started_event_detail,
        _build_high_budget_preflight_block_exit_kwargs_from_args,
        _build_high_budget_preflight_block_report,
        _build_high_budget_preflight_block_report_from_args,
        _build_high_budget_preflight_passed_event_detail,
        _build_high_budget_profile_from_args,
        _build_high_budget_report_profile_from_args,
        _build_high_budget_runtime_exception_event_detail,
        _build_high_budget_runtime_exception_receipt_payload,
        _build_high_budget_schedule,
        _build_high_budget_screening_schedule,
        _build_high_budget_start_receipt_payload,
        _build_high_budget_success_report,
        _build_high_budget_terminal_summary_payload,
        _build_high_budget_termination_event_detail,
        _build_high_budget_termination_receipt_payload,
        _build_index_daily_preflight,
        _build_initial_paired_same_pool_diagnostic_summary,
        _build_initial_screening_summary,
        _build_paired_same_pool_diagnostic_availability,
        _build_paired_same_pool_diagnostic_command,
        _build_paired_same_pool_diagnostic_run_update,
        _build_parser,
        _build_pass_search_signature,
        _build_pass_trader_reports,
        _build_per_trader_min_profile_summary,
        _build_progress_payload,
        _build_registry_write_gate_summary_line,
        _build_same_pool_paired_diagnostic_schedule,
        _build_screening_completion_summary_update,
        _build_screening_profile_from_args,
        _build_screening_run_summary_update,
        _build_screening_schedule_command,
        _build_search_reuse_diagnostics,
        _build_trader_report,
        _build_training_vs_live_metric_summary,
        _collect_local_index_daily_coverage,
        _collect_market_env_cache_targets,
        _estimate_high_budget_eta_from_child_task,
        _extract_child_batch_payload,
        _extract_turnover_cost_ratio,
        _load_monthly_return_summary_for_trader,
        _merge_best_trader_reports,
        _normalize_traders,
        _parse_batch_stdout,
        _persist_and_print_screening_failure,
        _run_schedule_command_once,
        _select_screening_candidates_from_batch,
        _split_csv,
        _summarize_paired_same_pool_diagnostic_batch,
    )
from tools.show_rl_training_batch_summary import (
    _build_fundamental_runtime_summary as build_batch_fundamental_runtime_summary,
    _build_market_env_summary as build_batch_market_env_summary,
    _build_new_standard_precheck_summary as build_batch_new_standard_precheck_summary,
    _build_registry_write_gate_summary as build_batch_registry_write_gate_summary,
    _build_reward_candidate_pack_summary as build_batch_reward_candidate_pack_summary,
    _build_reward_knob_audit_summary as build_batch_reward_knob_audit_summary,
    _build_role_behavior_summary as build_batch_role_behavior_summary,
    _build_sector_env_summary as build_batch_sector_env_summary,
)


def test_consume_subprocess_text_stream_drains_all_text() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    sink: list[str] = []
    thread = manual_tool._consume_subprocess_text_stream(io.StringIO("line1\nline2\n"), sink)
    thread.join(timeout=1.0)

    assert "".join(sink) == "line1\nline2\n"


def _require_object_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


from tools.write_rl_training_handoff import (
    _build_fundamental_runtime_summary as build_handoff_fundamental_runtime_summary,
    _build_market_env_summary as build_handoff_market_env_summary,
    _build_new_standard_precheck_summary as build_handoff_new_standard_precheck_summary,
    _build_registry_write_gate_summary as build_handoff_registry_write_gate_summary,
    _build_reward_candidate_pack_summary as build_handoff_reward_candidate_pack_summary,
    _build_reward_knob_audit_summary as build_handoff_reward_knob_audit_summary,
    _build_role_behavior_summary as build_handoff_role_behavior_summary,
    _build_sector_env_summary as build_handoff_sector_env_summary,
)


def test_run_rl_manual_compat_training_cli_top_level_functions_stay_allowlisted() -> None:
    path = Path("tools/run_rl_manual_compat_training.py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions = [
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    ]

    assert functions == [
        "_consume_subprocess_text_stream",
        "_publish_high_budget_progress_update",
        "_finalize_stale_high_budget_progress",
        "_build_manual_trader_report_runtime",
        "_build_manual_paired_same_pool_diagnostic_runtime",
        "_build_manual_high_budget_screening_stage_runtime",
        "_summarize_paired_same_pool_diagnostic_batch",
        "_build_paired_same_pool_diagnostic_run_update",
        "_build_pass_trader_reports",
        "_build_trader_report",
        "_build_high_budget_inner_training_command",
        "_run_high_budget_screening_stage",
        "main",
    ]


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
    assert defaults.formal_repeat_runs == 1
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


def test_build_screening_completion_summary_update_uses_runtime_helper_and_preserves_fields() -> None:
    assert _build_screening_completion_summary_update is manual_runtime_helpers._build_screening_completion_summary_update

    out = _build_screening_completion_summary_update(
        screening_selection={
            "selected_traders": ["stable", "trend"],
            "missing_traders": ["explorer"],
            "by_trader": {
                "stable": {"status": "selected"},
                "trend": {"status": "selected"},
                "explorer": {"status": "missing"},
            },
        }
    )

    assert out == {
        "status": "completed",
        "selected_traders": ["stable", "trend"],
        "missing_traders": ["explorer"],
        "by_trader": {
            "stable": {"status": "selected"},
            "trend": {"status": "selected"},
            "explorer": {"status": "missing"},
        },
        "selected_count": 2,
    }


def test_build_screening_run_summary_update_uses_runtime_helper_and_preserves_fields() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_screening_run_summary_update is manual_runtime_helpers._build_screening_run_summary_update
    assert _build_screening_run_summary_update is manual_runtime_helpers._build_screening_run_summary_update

    out = manual_tool._build_screening_run_summary_update(
        screening_run={
            "command": ["python", "tools/run_rl_training_from_schedule.py"],
            "batch_result_path": "runtime_data/tmp/batch.json",
            "batch_obj": {"batch_id": "batch_1", "status": "success"},
        }
    )

    assert out == {
        "command": ["python", "tools/run_rl_training_from_schedule.py"],
        "inner_batch_result_path": "runtime_data/tmp/batch.json",
        "inner_batch_id": "batch_1",
    }
    assert manual_tool._build_screening_run_summary_update(screening_run={}) == {
        "command": [],
        "inner_batch_result_path": "",
        "inner_batch_id": "",
    }


def test_build_paired_same_pool_diagnostic_availability_uses_runtime_helper_and_preserves_summary_update() -> None:
    assert (
        _build_paired_same_pool_diagnostic_availability
        is manual_runtime_helpers._build_paired_same_pool_diagnostic_availability
    )

    out = _build_paired_same_pool_diagnostic_availability(
        trader_reports={
            "trend": {"run_id": "run_trend"},
            "stable": {"run_id": "run_stable"},
            "explorer": {"run_id": ""},
        },
        continue_source_snapshot={},
        traders=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["available_compare_run_ids"] == {
        "stable": "run_stable",
        "trend": "run_trend",
    }
    assert out["diagnostic_traders"] == ["stable", "trend"]
    assert out["summary_update"] == {
        "available_traders": ["stable", "trend"],
        "missing_traders": ["opportunistic", "explorer"],
    }


def test_build_paired_same_pool_diagnostic_availability_falls_back_to_continue_source_snapshot() -> None:
    out = _build_paired_same_pool_diagnostic_availability(
        trader_reports={
            "explorer": {"run_id": ""},
        },
        continue_source_snapshot={
            "explorer": {
                "compatible": True,
                "artifact_id": "trader_rl_explorer_2026-06-17_rl_explorer_20260619_094003_130",
                "manifest_path": "/app/runtime_data/training_runs/rl_explorer_20260619_094003_130/manifest.json",
                "source": "registry",
            }
        },
        traders=["explorer", "stable"],
    )

    assert out["available_compare_run_ids"] == {
        "explorer": "rl_explorer_20260619_094003_130",
    }
    assert out["diagnostic_traders"] == ["explorer"]
    assert out["summary_update"] == {
        "available_traders": ["explorer"],
        "missing_traders": ["stable"],
    }


def test_paired_same_pool_diagnostic_summary_wrapper_preserves_legacy_manifest_patch(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    original_runtime_loader = manual_runtime_helpers._load_manifest_metadata
    monkeypatch.setattr(
        manual_tool,
        "_load_manifest_metadata",
        lambda path: {
            "selection_reuse_summary_line": f"reuse={path}",
            "compare_baseline_source": "selection_reuse_control",
            "registry_write_gate": {"allowed": False, "reason": "diagnostic_only"},
        },
    )
    batch_obj = {
        "status": "success",
        "results_by_trader_type": {
            "stable": {
                "status": "done",
                "result": {
                    "run_id": "diag_run_stable",
                    "artifact_id": "diag_artifact_stable",
                    "manifest_path": "diag_manifest.json",
                    "promotion_decision": {
                        "challenger_compare_score": 0.12,
                        "challenger_compare_summary": {
                            "quality_gate_passed": True,
                            "evidence_gate_passed": True,
                            "profitability_after_fee": 0.03,
                            "profitability_mean": 0.04,
                            "max_drawdown_mean": -0.08,
                        },
                    },
                },
            }
        },
    }

    out = _summarize_paired_same_pool_diagnostic_batch(
        traders=["stable", "trend"],
        batch_obj=batch_obj,
        compare_baseline_run_ids_by_trader={"stable": "main_run_stable"},
        reuse_selection_run_ids_by_trader={"stable": "main_run_stable"},
    )

    assert out["status"] == "completed"
    assert out["completed_traders"] == ["stable"]
    assert out["missing_traders"] == ["trend"]
    assert out["by_trader"]["stable"]["selection_reuse_summary_line"] == "reuse=diag_manifest.json"
    assert out["by_trader"]["stable"]["registry_write_allowed"] is False
    assert out["by_trader"]["stable"]["registry_write_reason"] == "diagnostic_only"
    assert manual_runtime_helpers._load_manifest_metadata is original_runtime_loader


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


def test_build_high_budget_inner_training_command_uses_regression_for_non_formalized_reward_candidate() -> None:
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
    command = _build_high_budget_inner_training_command(
        args=args,
        derived_schedule={
            "trend": {
                "optimization_lane": "reward_candidate",
                "optimization_pack_id": "trend_reward_candidate_unapproved_v1",
            },
            "explorer": {
                "optimization_lane": "reward_candidate",
                "optimization_pack_id": "explorer_reward_candidate_unapproved_v1",
            },
        },
        generated_schedule_path=Path("runtime_data/tmp/demo.json"),
        traders=["trend", "explorer"],
        seed=42,
    )
    assert command[3] == "regression"


def test_build_high_budget_inner_training_command_keeps_formal_for_formalized_reward_candidate() -> None:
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
    command = _build_high_budget_inner_training_command(
        args=args,
        derived_schedule={
            "stable": {
                "optimization_lane": "reward_candidate",
                "optimization_pack_id": "stable_reward_regression_v2",
            },
            "opportunistic": {
                "optimization_lane": "reward_candidate",
                "optimization_pack_id": "opportunistic_reward_regression_v2a1",
            },
        },
        generated_schedule_path=Path("runtime_data/tmp/demo.json"),
        traders=["stable", "opportunistic"],
        seed=42,
    )
    assert command[3] == "formal"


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


def test_run_paired_same_pool_diagnostic_stage_can_keep_continue_source_when_explicitly_allowed() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    captured: dict[str, object] = {}

    def fake_write_json(_path: Path, payload: dict) -> None:
        captured["written_payload"] = payload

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
            "disable_incumbent_continue": False,
        },
    )()

    out = manual_runtime_helpers._run_paired_same_pool_diagnostic_stage_with_runtime(
        args=args,
        bid="bid2",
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
    assert out["start_source"] == "original_continue_source"
    written_payload = _require_object_dict(captured["written_payload"])
    stable_payload = _require_object_dict(written_payload["stable"])
    assert stable_payload["disable_incumbent_continue"] is False
    assert stable_payload["force_continue_artifact_id"] == "artifact_s"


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


def test_reward_candidate_pack_summary_reads_formalized_pack_as_formal_default() -> None:
    meta: dict[str, object] = {
        "reward_candidate_pack_summary": {
            "status": "formalized_default_pack",
            "pack_id": "trend_reward_regression_v1_1",
            "summary_line": (
                "reward_candidate 已批准并并入正式默认训练入口 pack=trend_reward_regression_v1_1；"
                "当前应回到统一 formal/challenger 证据链，重点看 promotion gate 与多窗口真钱表现。"
            ),
        }
    }

    batch_text = build_batch_reward_candidate_pack_summary(meta)
    handoff_text = build_handoff_reward_candidate_pack_summary(meta)

    assert "status=formalized_default_pack" in batch_text
    assert "trend_reward_regression_v1_1" in batch_text
    assert "已批准并并入正式默认训练入口" in handoff_text


def test_build_same_pool_paired_diagnostic_schedule_disables_registry_write() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "shadow_reset_enabled": True,
            "eval_episodes": 6,
        }
    }

    out = _build_same_pool_paired_diagnostic_schedule(
        base_schedule=base,
        traders=["stable"],
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        stage1_timesteps=70000,
        stage2_timesteps=28000,
        eval_episodes=4,
        disable_incumbent_continue=False,
        continue_overrides_by_trader={
            "stable": {
                "force_continue_artifact_id": "artifact_s",
                "force_continue_manifest_path": "/tmp/stable.json",
                "force_continue_source": "registry",
            }
        },
    )

    assert (
        _build_same_pool_paired_diagnostic_schedule
        is manual_runtime_helpers._build_same_pool_paired_diagnostic_schedule
    )
    assert out["stable"]["formal_repeat_runs"] == 1
    assert out["stable"]["registry_write_enabled"] is False
    assert out["stable"]["shadow_reset_enabled"] is False
    assert out["stable"]["force_continue_artifact_id"] == "artifact_s"
    assert out["stable"]["compare_baseline_source"] == "selection_reuse_control"
    assert out["__schedule_meta__"]["diagnostic_only"] is True
    assert out["__schedule_meta__"]["diagnostic_kind"] == "same_pool_paired_control"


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


def test_build_invalid_screening_profile_report_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_invalid_screening_profile_report is (
        manual_runtime_helpers._build_invalid_screening_profile_report
    )

    out = manual_tool._build_invalid_screening_profile_report(
        screening_profile={
            "requested": True,
            "enabled": False,
            "formal_repeat_runs": 1,
        }
    )

    assert out["status"] == "blocked"
    assert out["facts_only"] is True
    assert out["tool"] == "run_rl_manual_compat_training"
    assert out["reason"] == "invalid_screening_profile"
    assert "--screening-formal-repeat-runs(>=2)" in out["message"]
    assert out["screening"] == {
        "requested": True,
        "enabled": False,
        "formal_repeat_runs": 1,
    }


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


def test_build_initial_high_budget_progress_context_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_initial_high_budget_progress_context is (
        manual_runtime_helpers._build_initial_high_budget_progress_context
    )

    out = manual_tool._build_initial_high_budget_progress_context(
        traders=["stable", "trend"],
        sequential_passes=3,
    )

    assert out == {
        "total_units": 6,
        "progress_state": {
            "completed_units": 0,
            "completed_traders": [],
            "active_traders": [],
            "current_pass_index": None,
            "last_completed_trader": "",
            "last_event": "initialized",
            "last_event_detail": {},
        },
    }
    assert manual_tool._build_initial_high_budget_progress_context(
        traders=[],
        sequential_passes=0,
    )["total_units"] == 1


def test_build_continue_source_preflight_payload_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_continue_source_preflight_payload is (
        manual_runtime_helpers._build_continue_source_preflight_payload
    )
    assert _build_continue_source_preflight_payload is manual_runtime_helpers._build_continue_source_preflight_payload

    out = _build_continue_source_preflight_payload(
        required=True,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        blocked_continue_traders=["explorer"],
        continue_source_snapshot={"stable": {"source": "registry"}},
    )

    assert out == {
        "required": True,
        "requested_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "blocked_traders": ["explorer"],
        "traders": {"stable": {"source": "registry"}},
    }


def test_build_high_budget_start_receipt_payload_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_high_budget_start_receipt_payload is (
        manual_runtime_helpers._build_high_budget_start_receipt_payload
    )
    assert _build_high_budget_start_receipt_payload is manual_runtime_helpers._build_high_budget_start_receipt_payload

    out = manual_tool._build_high_budget_start_receipt_payload(
        batch_id="batch_1",
        traders=["stable", "trend"],
        generated_schedule_path=Path("runtime_data/tmp/generated.json"),
        base_schedule_path=Path("config/training_schedule.json"),
        command=["python", "tools/run_rl_training_from_schedule.py"],
        preflight={"status": "passed"},
        market_env_preflight={"ready": True},
        plan_input_consistency_preflight={"ready": True},
        selector_quality_quickcheck={"status": "passed"},
        screening_summary={"enabled": False},
        paired_same_pool_diagnostic_summary={"enabled": False},
        profile={"formal_repeat_runs": 3},
        require_continue_source=True,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        blocked_continue_traders=["explorer"],
        continue_source_snapshot={"stable": {"source": "registry"}},
    )

    assert out == {
        "batch_id": "batch_1",
        "trader_types": ["stable", "trend"],
        "generated_schedule_path": "runtime_data/tmp/generated.json",
        "base_schedule_path": "config/training_schedule.json",
        "command": ["python", "tools/run_rl_training_from_schedule.py"],
        "preflight": {"status": "passed"},
        "market_env_daily_facts_preflight": {"ready": True},
        "plan_input_consistency_preflight": {"ready": True},
        "stock_selection_quality_quickcheck": {"status": "passed"},
        "screening": {"enabled": False},
        "paired_same_pool_diagnostic": {"enabled": False},
        "profile": {"formal_repeat_runs": 3},
        "continue_source_preflight": {
            "required": True,
            "requested_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "blocked_traders": ["explorer"],
            "traders": {"stable": {"source": "registry"}},
        },
    }


def test_build_high_budget_pass_event_details_use_runtime_helpers_and_preserve_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_high_budget_batch_finished_event_detail is (
        manual_runtime_helpers._build_high_budget_batch_finished_event_detail
    )
    assert manual_tool._build_high_budget_termination_event_detail is (
        manual_runtime_helpers._build_high_budget_termination_event_detail
    )
    assert manual_tool._build_high_budget_runtime_exception_event_detail is (
        manual_runtime_helpers._build_high_budget_runtime_exception_event_detail
    )
    assert manual_tool._build_high_budget_preflight_passed_event_detail is (
        manual_runtime_helpers._build_high_budget_preflight_passed_event_detail
    )
    assert manual_tool._build_high_budget_pass_started_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_started_event_detail
    )
    assert manual_tool._build_high_budget_pass_completed_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_completed_event_detail
    )
    assert _build_high_budget_pass_started_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_started_event_detail
    )
    assert _build_high_budget_pass_completed_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_completed_event_detail
    )

    batch_finished = _build_high_budget_batch_finished_event_detail(
        report={"acceptance_summary": {"status": "accepted", "completed_traders": ["stable"]}}
    )
    termination = _build_high_budget_termination_event_detail(message="received_SIGTERM")
    runtime_exception = _build_high_budget_runtime_exception_event_detail(exc=ValueError("bad input"))
    preflight_passed = _build_high_budget_preflight_passed_event_detail(
        generated_schedule_path=Path("runtime_data/tmp/pass1.json"),
        total_units=8,
    )
    started = _build_high_budget_pass_started_event_detail(
        pass_index=2,
        pass_seed=49,
        generated_schedule_path=Path("runtime_data/tmp/pass2.json"),
        continue_overrides={
            "trend": {"force_continue_artifact_id": "artifact_t"},
            "stable": {"force_continue_artifact_id": "artifact_s"},
        },
    )
    completed = _build_high_budget_pass_completed_event_detail(
        pass_index=2,
        pass_seed=49,
        non_continue_traders=["explorer"],
        pass_report={"execution": {"wall_seconds": 12.5}},
    )

    assert batch_finished == {
        "acceptance_summary": {"status": "accepted", "completed_traders": ["stable"]},
    }
    assert _build_high_budget_batch_finished_event_detail(report={}) == {"acceptance_summary": {}}
    assert termination == {"message": "received_SIGTERM"}
    assert _build_high_budget_termination_event_detail(message="") == {"message": "terminated"}
    assert runtime_exception == {
        "error_type": "ValueError",
        "error_message": "bad input",
    }
    assert preflight_passed == {
        "generated_schedule_path": "runtime_data/tmp/pass1.json",
        "total_units": 8,
    }
    assert started == {
        "pass_index": 2,
        "pass_seed": 49,
        "generated_schedule_path": "runtime_data/tmp/pass2.json",
        "continue_override_traders": ["stable", "trend"],
        "continue_override_source": "best_so_far_pass",
        "continue_override_artifacts": {
            "stable": "artifact_s",
            "trend": "artifact_t",
        },
    }
    assert completed == {
        "pass_index": 2,
        "all_self_bootstrap_continue": False,
        "non_continue_traders": ["explorer"],
        "pass_seed": 49,
        "pass_wall_seconds": 12.5,
    }
    assert _build_high_budget_pass_completed_event_detail(
        pass_index=3,
        pass_seed=56,
        non_continue_traders=[],
        pass_report={},
    )["all_self_bootstrap_continue"] is True


def test_build_high_budget_signal_interrupt_message_preserves_signal_names() -> None:
    assert manual_runtime_helpers._build_high_budget_signal_interrupt_message(
        signum=int(signal.SIGTERM),
        signal_name_exceptions=(ValueError,),
    ) == "received_SIGTERM"
    assert manual_runtime_helpers._build_high_budget_signal_interrupt_message(
        signum=-999,
        signal_name_exceptions=(ValueError,),
    ) == "received_signal_-999"


def test_high_budget_signal_handler_raises_interrupt_message() -> None:
    handler = manual_runtime_helpers._build_high_budget_signal_interrupt_handler(
        signal_name_exceptions=(ValueError,),
    )

    try:
        handler(int(signal.SIGTERM), None)
    except KeyboardInterrupt as exc:
        assert str(exc) == "received_SIGTERM"
    else:
        raise AssertionError("expected KeyboardInterrupt")


def test_high_budget_signal_install_and_restore_preserves_previous_handlers() -> None:
    class FakeSignalModule:
        SIGINT = "SIGINT"
        SIGTERM = "SIGTERM"

        def __init__(self) -> None:
            self.handlers: dict[str, object] = {"SIGINT": "old_int", "SIGTERM": "old_term"}
            self.events: list[tuple[str, object]] = []

        def getsignal(self, signum: str) -> object:
            return self.handlers[signum]

        def signal(self, signum: str, handler: object) -> None:
            self.events.append((signum, handler))
            self.handlers[signum] = handler

    fake_signal = FakeSignalModule()

    previous = manual_runtime_helpers._install_high_budget_signal_handlers(
        signal_module=fake_signal,
        signal_handler="new_handler",
        signal_exceptions=(RuntimeError,),
    )
    manual_runtime_helpers._restore_high_budget_signal_handlers(
        signal_module=fake_signal,
        previous_signal_handlers=previous,
        signal_exceptions=(RuntimeError,),
    )

    assert previous == [("SIGINT", "old_int"), ("SIGTERM", "old_term")]
    assert fake_signal.events == [
        ("SIGINT", "new_handler"),
        ("SIGTERM", "new_handler"),
        ("SIGTERM", "old_term"),
        ("SIGINT", "old_int"),
    ]
    assert fake_signal.handlers == {"SIGINT": "old_int", "SIGTERM": "old_term"}


def test_build_high_budget_finish_receipt_payload_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_high_budget_finish_receipt_payload is (
        manual_runtime_helpers._build_high_budget_finish_receipt_payload
    )
    assert _build_high_budget_finish_receipt_payload is manual_runtime_helpers._build_high_budget_finish_receipt_payload

    out = manual_tool._build_high_budget_finish_receipt_payload(
        batch_id="batch_1",
        report_path=Path("runtime_data/tmp/report.json"),
        generated_schedule_path=Path("runtime_data/tmp/generated.json"),
        inner_batches=[{"inner_batch_result_path": "runtime_data/tmp/inner.json"}],
        acceptance_summary={"status": "accepted"},
    )

    assert out == {
        "batch_id": "batch_1",
        "report_path": "runtime_data/tmp/report.json",
        "generated_schedule_path": "runtime_data/tmp/generated.json",
        "inner_batch_result_path": "runtime_data/tmp/inner.json",
        "acceptance_summary": {"status": "accepted"},
    }
    assert manual_tool._build_high_budget_finish_receipt_payload(
        batch_id="batch_2",
        report_path=Path("runtime_data/tmp/report.json"),
        generated_schedule_path=Path("runtime_data/tmp/generated.json"),
        inner_batches=[
            {"inner_batch_result_path": "runtime_data/tmp/inner_a.json"},
            {"inner_batch_result_path": "runtime_data/tmp/inner_b.json"},
        ],
        acceptance_summary={},
    )["inner_batch_result_path"] == ""


def test_build_high_budget_exception_receipt_payloads_use_runtime_helper_and_preserve_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_high_budget_termination_receipt_payload is (
        manual_runtime_helpers._build_high_budget_termination_receipt_payload
    )
    assert manual_tool._build_high_budget_runtime_exception_receipt_payload is (
        manual_runtime_helpers._build_high_budget_runtime_exception_receipt_payload
    )
    assert (
        _build_high_budget_termination_receipt_payload
        is manual_runtime_helpers._build_high_budget_termination_receipt_payload
    )
    assert (
        _build_high_budget_runtime_exception_receipt_payload
        is manual_runtime_helpers._build_high_budget_runtime_exception_receipt_payload
    )

    terminated = manual_tool._build_high_budget_termination_receipt_payload(
        batch_id="batch_1",
        message="received_SIGTERM",
    )
    failed = manual_tool._build_high_budget_runtime_exception_receipt_payload(
        batch_id="batch_2",
        exc=RuntimeError("boom"),
    )

    assert terminated == {
        "batch_id": "batch_1",
        "reason": "terminated_by_signal_or_keyboard_interrupt",
        "message": "received_SIGTERM",
    }
    assert failed == {
        "batch_id": "batch_2",
        "reason": "runtime_exception",
        "error_type": "RuntimeError",
        "error_message": "boom",
    }


def test_build_high_budget_terminal_summary_payload_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_high_budget_terminal_summary_payload is (
        manual_runtime_helpers._build_high_budget_terminal_summary_payload
    )
    assert _build_high_budget_terminal_summary_payload is manual_runtime_helpers._build_high_budget_terminal_summary_payload

    assert manual_tool._build_high_budget_terminal_summary_payload(
        status="success",
        batch_id="batch_1",
        report_path="runtime_data/tmp/report.json",
    ) == {
        "status": "success",
        "batch_id": "batch_1",
        "report_path": "runtime_data/tmp/report.json",
    }
    assert manual_tool._build_high_budget_terminal_summary_payload(
        status="terminated",
        batch_id="batch_2",
        reason="terminated_by_signal_or_keyboard_interrupt",
    ) == {
        "status": "terminated",
        "batch_id": "batch_2",
        "reason": "terminated_by_signal_or_keyboard_interrupt",
    }
    assert manual_tool._build_high_budget_terminal_summary_payload(
        status="failed",
        reason="screening_batch_command_failed",
        report_path="runtime_data/tmp/report.json",
    ) == {
        "status": "failed",
        "reason": "screening_batch_command_failed",
        "report_path": "runtime_data/tmp/report.json",
    }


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


def test_build_continue_source_snapshot_reads_registry_and_bootstrap() -> None:
    import tools.rl_manual_compat_registry_helpers as registry_helpers
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_continue_source_snapshot is registry_helpers._build_continue_source_snapshot

    registry = {
        "incumbents": {
            "stable": {
                "artifact_id": "stable_a",
                "manifest_path": "/tmp/stable.json",
                "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            }
        }
    }
    bootstrap = {
        "incumbents": {
            "opportunistic": {
                "artifact_id": "opp_b",
                "manifest_path": "/tmp/opp.json",
                "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            }
        }
    }

    out = _build_continue_source_snapshot(
        registry=registry,
        bootstrap_registry=bootstrap,
        traders=["stable", "opportunistic", "trend"],
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    )

    assert out["stable"]["compatible"] is True
    assert out["stable"]["source"] == "registry"
    assert out["opportunistic"]["compatible"] is True
    assert out["opportunistic"]["source"] == "bootstrap_registry"
    assert out["trend"]["compatible"] is False


def test_build_continue_overrides_from_continue_source_snapshot_uses_registry_helper() -> None:
    import tools.rl_manual_compat_registry_helpers as registry_helpers
    import tools.run_rl_manual_compat_training as manual_tool

    assert (
        manual_tool._build_continue_overrides_from_continue_source_snapshot
        is registry_helpers._build_continue_overrides_from_continue_source_snapshot
    )

    snapshot = {
        "stable": {
            "compatible": True,
            "artifact_id": "artifact_stable",
            "manifest_path": "/tmp/stable.json",
            "source": "registry",
            "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        },
        "trend": {
            "compatible": False,
            "artifact_id": "artifact_trend",
            "manifest_path": "/tmp/trend.json",
            "source": "registry",
            "signature": {},
        },
        "explorer": {
            "compatible": True,
            "artifact_id": "artifact_explorer",
            "manifest_path": "",
            "source": "bootstrap_registry",
            "signature": {},
        },
    }

    out = _build_continue_overrides_from_continue_source_snapshot(
        continue_source_snapshot=snapshot,
        traders=["stable", "trend", "explorer"],
    )

    assert out == {
        "stable": {
            "force_continue_artifact_id": "artifact_stable",
            "force_continue_manifest_path": "/tmp/stable.json",
            "force_continue_source": "registry",
            "force_continue_signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        }
    }
    assert _build_continue_overrides_from_continue_source_snapshot(
        continue_source_snapshot=snapshot,
        traders=["trend"],
    ) == {}


def test_build_continue_overrides_from_trader_reports_reads_manifest_signature(tmp_path: Path) -> None:
    import tools.rl_manual_compat_registry_helpers as registry_helpers
    import tools.run_rl_manual_compat_training as manual_tool

    assert (
        manual_tool._build_continue_overrides_from_trader_reports
        is registry_helpers._build_continue_overrides_from_trader_reports
    )

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        f'{{"metadata":{{"model_compatibility_signature":{{"observation_schema_version":"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"}}}}}}\n',
        encoding="utf-8",
    )

    out = _build_continue_overrides_from_trader_reports(
        trader_reports={
            "stable": {
                "artifact_id": "artifact_stable_1",
                "manifest_path": str(manifest_path),
            }
        }
    )

    assert out["stable"]["force_continue_artifact_id"] == "artifact_stable_1"
    assert out["stable"]["force_continue_source"] == "high_budget_previous_pass"
    assert out["stable"]["force_continue_signature"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL


def test_build_continue_overrides_from_trader_reports_preserves_best_so_far_source(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        f'{{"metadata":{{"model_compatibility_signature":{{"observation_schema_version":"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"}}}}}}\n',
        encoding="utf-8",
    )

    out = _build_continue_overrides_from_trader_reports(
        trader_reports={
            "stable": {
                "artifact_id": "artifact_stable_best",
                "manifest_path": str(manifest_path),
                "continue_source_label": "high_budget_best_so_far",
            }
        }
    )

    assert out["stable"]["force_continue_source"] == "high_budget_best_so_far"


def test_merge_best_trader_reports_prefers_higher_compare_score() -> None:
    assert _merge_best_trader_reports is manual_runtime_helpers._merge_best_trader_reports

    current = {
        "opportunistic": {
            "artifact_id": "a1",
            "manifest_path": "/tmp/a1.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.31,
            "metrics": {
                "profitability_after_fee": 0.08,
                "profitability_mean": 0.10,
                "max_drawdown_mean": -0.14,
            },
        }
    }
    candidate = {
        "opportunistic": {
            "artifact_id": "a2",
            "manifest_path": "/tmp/a2.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.37,
            "metrics": {
                "profitability_after_fee": 0.085,
                "profitability_mean": 0.11,
                "max_drawdown_mean": -0.135,
            },
        }
    }

    merged = _merge_best_trader_reports(current_best=current, candidate_reports=candidate)

    assert merged["opportunistic"]["artifact_id"] == "a2"
    assert merged["opportunistic"]["continue_source_label"] == "high_budget_best_so_far"


def test_merge_best_trader_reports_preserves_full_formal_report_fields() -> None:
    current = {
        "stable": {
            "status": "done",
            "run_id": "old_run",
            "artifact_id": "artifact_old",
            "manifest_path": "/tmp/old_manifest.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "promoted": False,
            "promotion_reason": "old_reason",
            "decision": "keep_incumbent",
            "compare_score": 0.21,
            "registry_write_gate_allowed": False,
            "registry_write_gate_reason": "promotion_decision_not_promoted",
            "metrics": {"profitability_after_fee": 0.011},
            "evaluation_p1": {"summary_line": "old"},
        }
    }
    candidate = {
        "stable": {
            "status": "done",
            "run_id": "new_run",
            "artifact_id": "artifact_new",
            "manifest_path": "/tmp/new_manifest.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "promoted": False,
            "promotion_reason": "max_drawdown_compensation_requirements_not_met",
            "decision": "keep_incumbent",
            "compare_score": 0.35,
            "registry_write_gate_allowed": False,
            "registry_write_gate_reason": "promotion_decision_not_promoted",
            "metrics": {"profitability_after_fee": 0.017},
            "evaluation_p1": {"summary_line": "new"},
        }
    }

    merged = _merge_best_trader_reports(current_best=current, candidate_reports=candidate)

    assert merged["stable"]["run_id"] == "new_run"
    assert merged["stable"]["artifact_id"] == "artifact_new"
    assert merged["stable"]["promotion_reason"] == "max_drawdown_compensation_requirements_not_met"
    assert merged["stable"]["registry_write_gate_reason"] == "promotion_decision_not_promoted"
    assert merged["stable"]["metrics"]["profitability_after_fee"] == 0.017
    assert merged["stable"]["evaluation_p1"]["summary_line"] == "new"
    assert merged["stable"]["continue_source_label"] == "high_budget_best_so_far"


def test_select_screening_candidates_prefers_profitability_after_fee() -> None:
    import tools.rl_manual_compat_runtime_helpers as manual_runtime_helpers
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._rank_screening_candidate_report is manual_runtime_helpers._rank_screening_candidate_report
    assert (
        manual_tool._select_screening_candidates_from_batch
        is manual_runtime_helpers._select_screening_candidates_from_batch
    )

    batch_obj = {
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
                            "manifest_path": "/tmp/screen_a.json",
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
                            "manifest_path": "/tmp/screen_b.json",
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
        }
    }

    out = _select_screening_candidates_from_batch(traders=["stable"], batch_obj=batch_obj)

    assert out["selection_policy"] == "fee_first_v1"
    assert out["selected_traders"] == ["stable"]
    assert out["by_trader"]["stable"]["run_id"] == "screen_run_b"
    assert out["by_trader"]["stable"]["seed"] == 43


def test_build_trader_report_omits_legacy_release_gate_fields_from_current_summary(
    monkeypatch, tmp_path: Path
) -> None:
    mod = high_budget_tool_mod

    assert mod._extract_profitability_after_fee is manual_runtime_helpers._extract_profitability_after_fee

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "training_mode": "formal",
                    "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        mod,
        "_load_monthly_return_summary_for_trader",
        lambda **kwargs: {
            "offline_eval_window_average_return_20d": 0.12,
            "profitable_month_ratio_20d": 0.75,
        },
    )
    monkeypatch.setattr(mod, "build_rl_evaluation_p1_facts", lambda **kwargs: {"status": "patched"})

    out = _build_trader_report(
        trader="stable",
        batch_node={
            "status": "done",
            "repeat_summary": {
                "primary_repeat_index": 1,
                "primary_run_id": "run_stable",
                "primary_repeat_selection_mode": "same_pool",
                "latest_repeat_index": 2,
                "latest_run_id": "run_stable_latest",
                "latest_repeat_selection_mode": "same_pool",
                "best_repeat_index": 2,
                "best_repeat_run_id": "run_stable_best",
                "best_repeat_net5": 0.023456,
            },
            "result": {
                "run_id": "run_stable",
                "artifact_id": "artifact_stable",
                "manifest_path": str(manifest_path),
                "promotion_decision": {
                    "promoted": True,
                    "reason": "model_gate_passed",
                    "decision": "promote",
                    "model_gate_passed": True,
                    "model_gate_reason": "model_gate_passed",
                    "challenger_compare_score": 77.5,
                    "compare_score_delta": 6.2,
                    "legacy_compare_promoted": False,
                    "legacy_compare_reason": "legacy_compare_only",
                    "release_gate_passed": False,
                    "release_gate_hard_passed": False,
                    "release_gate_decision_reason": "legacy_gate_failed",
                    "release_gate_total_score": 59.0,
                    "release_gate_score_delta": -2.0,
                    "challenger_compare_summary": {
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                    },
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "eval": {
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": 0.01
                        }
                    },
                },
                "evidence_gate": {"passed": True},
            },
        },
        registry_before={},
        registry_after={},
        bootstrap_registry_before={},
        bootstrap_registry_after={},
    )

    assert out["model_gate_passed"] is True
    assert out["model_gate_reason"] == "model_gate_passed"
    assert out["model_gate_score"] == 77.5
    assert out["model_gate_score_delta"] == 6.2
    assert out["compare_score"] == 77.5
    assert out["repeat_primary_index"] == 1
    assert out["repeat_primary_run_id"] == "run_stable"
    assert out["repeat_latest_index"] == 2
    assert out["repeat_latest_run_id"] == "run_stable_latest"
    assert out["repeat_best_index"] == 2
    assert out["repeat_best_run_id"] == "run_stable_best"
    assert out["repeat_best_net5"] == 0.023456
    assert out["repeat_digest"] == "primary#1/same_pool latest#2/same_pool best#2/net5=0.023456"
    assert "legacy_compare_promoted" not in out
    assert "legacy_compare_reason" not in out
    assert "release_gate_passed" not in out
    assert "release_gate_total_score" not in out
    assert "legacy_release_gate" not in out
    assert out["monthly_return_summary"]["offline_eval_window_average_return_20d"] == 0.12
    assert out["metrics"]["profitable_month_ratio_20d"] == 0.75
    assert out["evaluation_p1"] == {"status": "patched"}


def test_build_trader_report_metrics_keeps_eval_and_monthly_contract() -> None:
    out = manual_runtime_helpers._build_trader_report_metrics(
        eval_metrics={
            "profitability_mean": 0.11,
            "positive_day_rate_mean": 0.62,
            "trade_win_rate_mean": 0.58,
            "risk_adjusted_return_mean": 0.21,
            "max_drawdown_mean": -0.08,
            "turnover_cost_ratio": 0.012,
            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.09},
        },
        monthly_summary={
            "offline_eval_window_average_return_20d": 0.13,
            "profitable_month_ratio_20d": 0.7,
        },
    )

    assert out == {
        "profitability_mean": 0.11,
        "positive_day_rate_mean": 0.62,
        "trade_win_rate_mean": 0.58,
        "risk_adjusted_return_mean": 0.21,
        "max_drawdown_mean": -0.08,
        "turnover_cost_ratio": 0.012,
        "profitability_after_fee": 0.09,
        "offline_eval_window_average_return_20d": 0.13,
        "profitable_month_ratio_20d": 0.7,
    }


def test_build_trader_report_omits_legacy_release_gate_when_new_payload_has_no_legacy_fields(
    monkeypatch, tmp_path: Path
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "training_mode": "formal",
                    "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        manual_runtime_helpers,
        "_load_monthly_return_summary_for_trader",
        lambda **kwargs: {
            "offline_eval_window_average_return_20d": 0.08,
            "profitable_month_ratio_20d": 0.60,
        },
    )
    monkeypatch.setattr(manual_runtime_helpers, "build_rl_evaluation_p1_facts", lambda **kwargs: {"status": "fresh"})

    out = manual_runtime_helpers._build_trader_report(
        trader="stable",
        batch_node={
            "status": "done",
            "result": {
                "run_id": "run_stable",
                "artifact_id": "artifact_stable",
                "manifest_path": str(manifest_path),
                "promotion_decision": {
                    "promoted": True,
                    "reason": "model_gate_passed",
                    "decision": "promote",
                    "model_gate_passed": True,
                    "model_gate_reason": "model_gate_passed",
                    "challenger_compare_score": 88.0,
                    "compare_score_delta": 4.0,
                    "challenger_compare_summary": {
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                    },
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "eval": {
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": 0.02
                        }
                    },
                },
                "evidence_gate": {"passed": True},
            },
        },
        registry_before={},
        registry_after={},
        bootstrap_registry_before={},
        bootstrap_registry_after={},
    )

    assert out["model_gate_passed"] is True
    assert "legacy_release_gate" not in out


def test_build_pass_trader_reports_uses_runtime_helper_and_preserves_legacy_patch_paths(
    monkeypatch,
    tmp_path: Path,
) -> None:
    mod = high_budget_tool_mod

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json_dumps({"metadata": {"training_mode": "formal"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "_load_monthly_return_summary_for_trader", lambda **kwargs: {})
    monkeypatch.setattr(mod, "build_rl_evaluation_p1_facts", lambda **kwargs: {})

    batch_obj = {
        "batch_id": "batch_direct",
        "execution": {"wave_count": 1},
        "results_by_trader_type": {
            "stable": {
                "status": "done",
                "result": {
                    "run_id": "stable_direct",
                    "manifest_path": str(manifest_path),
                    "promotion_decision": {},
                    "metrics": {"eval": {}},
                },
            }
        },
    }
    direct_reports, direct_inner = _build_pass_trader_reports(
        traders=["stable"],
        batch_obj=batch_obj,
        batch_result_path=tmp_path / "direct_batch.json",
        command=["python", "direct.py"],
        returncode=0,
        registry_before={},
        registry_after={},
        bootstrap_registry_before={},
        bootstrap_registry_after={},
    )

    assert direct_reports["stable"]["run_id"] == "stable_direct"
    assert direct_inner == [
        {
            "traders": ["stable"],
            "inner_batch_id": "batch_direct",
            "inner_batch_result_path": (tmp_path / "direct_batch.json").as_posix(),
            "returncode": 0,
            "command": ["python", "direct.py"],
            "execution": {"wave_count": 1},
        }
    ]

    patched_batch = {
        "batch_id": "batch_from_child",
        "results_by_trader_type": {
            "stable": {
                "status": "done",
                "result": {
                    "run_id": "stable_child",
                    "manifest_path": str(manifest_path),
                    "promotion_decision": {},
                    "metrics": {"eval": {}},
                },
            }
        },
    }
    monkeypatch.setattr(
        mod,
        "_extract_child_batch_payload",
        lambda child_node: (patched_batch, tmp_path / "child_batch.json"),
    )

    child_reports, child_inner = _build_pass_trader_reports(
        traders=["stable"],
        execution={
            "results_by_trader": {
                "stable": {
                    "returncode": 3,
                    "wall_seconds": 4.5,
                    "command": ["python", "child.py"],
                    "stdout": "ignored by patched extractor",
                }
            }
        },
        registry_before={},
        registry_after={},
        bootstrap_registry_before={},
        bootstrap_registry_after={},
    )

    assert mod._build_pass_trader_reports is not manual_runtime_helpers._build_pass_trader_reports
    assert child_reports["stable"]["run_id"] == "stable_child"
    assert child_inner == [
        {
            "trader": "stable",
            "inner_batch_id": "batch_from_child",
            "inner_batch_result_path": (tmp_path / "child_batch.json").as_posix(),
            "returncode": 3,
            "wall_seconds": 4.5,
            "command": ["python", "child.py"],
        }
    ]


def test_trader_report_wrappers_use_runtime_helper_specialized_wrappers(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    calls: list[tuple[str, dict[str, object]]] = []

    def fake_trader_report(*args, trader_report_runtime, **kwargs):
        calls.append(("trader", dict(trader_report_runtime)))
        return {"status": "trader_called", "args": list(args), "kwargs": dict(kwargs)}

    def fake_pass_reports(*args, trader_report_runtime, **kwargs):
        calls.append(("pass", dict(trader_report_runtime)))
        return {"stable": {"status": "pass_called", "kwargs": dict(kwargs)}}, []

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_build_trader_report_with_runtime",
        fake_trader_report,
    )
    monkeypatch.setattr(
        manual_runtime_helpers,
        "_build_pass_trader_reports_with_runtime",
        fake_pass_reports,
    )

    trader_report = manual_tool._build_trader_report(trader="stable")
    pass_reports, inner_batches = manual_tool._build_pass_trader_reports(traders=["stable"])

    assert trader_report["status"] == "trader_called"
    assert pass_reports["stable"]["status"] == "pass_called"
    assert inner_batches == []
    assert calls[0][0] == "trader"
    assert calls[1][0] == "pass"
    for _, runtime in calls:
        assert runtime["_extract_child_batch_payload"] is manual_tool._extract_child_batch_payload
        assert runtime["_load_manifest_metadata"] is manual_tool._load_manifest_metadata
        assert runtime["_load_monthly_return_summary_for_trader"] is manual_tool._load_monthly_return_summary_for_trader
        assert runtime["build_rl_evaluation_p1_facts"] is manual_tool.build_rl_evaluation_p1_facts
        assert runtime["_extract_registry_incumbent_artifact_id"] is manual_tool._extract_registry_incumbent_artifact_id
        assert runtime["_extract_bootstrap_incumbent_artifact_id"] is manual_tool._extract_bootstrap_incumbent_artifact_id


def test_build_manual_trader_report_runtime_preserves_manual_hooks() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    runtime = manual_tool._build_manual_trader_report_runtime()

    assert runtime["_extract_child_batch_payload"] is manual_tool._extract_child_batch_payload
    assert runtime["_load_manifest_metadata"] is manual_tool._load_manifest_metadata
    assert runtime["_load_monthly_return_summary_for_trader"] is manual_tool._load_monthly_return_summary_for_trader
    assert runtime["build_rl_evaluation_p1_facts"] is manual_tool.build_rl_evaluation_p1_facts
    assert runtime["_extract_registry_incumbent_artifact_id"] is manual_tool._extract_registry_incumbent_artifact_id
    assert runtime["_extract_bootstrap_incumbent_artifact_id"] is manual_tool._extract_bootstrap_incumbent_artifact_id


def test_build_trader_report_runtime_preserves_manual_runtime_hooks() -> None:
    def fake_extract_child_batch_payload() -> None:
        return None

    def fake_load_manifest_metadata() -> None:
        return None

    def fake_load_monthly_return_summary_for_trader() -> None:
        return None

    def fake_build_rl_evaluation_p1_facts() -> None:
        return None

    def fake_extract_registry_incumbent_artifact_id() -> None:
        return None

    def fake_extract_bootstrap_incumbent_artifact_id() -> None:
        return None

    runtime = manual_runtime_helpers._build_trader_report_runtime(
        extract_child_batch_payload_func=fake_extract_child_batch_payload,
        load_manifest_metadata_func=fake_load_manifest_metadata,
        load_monthly_return_summary_for_trader_func=fake_load_monthly_return_summary_for_trader,
        build_rl_evaluation_p1_facts_func=fake_build_rl_evaluation_p1_facts,
        extract_registry_incumbent_artifact_id_func=fake_extract_registry_incumbent_artifact_id,
        extract_bootstrap_incumbent_artifact_id_func=fake_extract_bootstrap_incumbent_artifact_id,
    )

    assert runtime == {
        "_extract_child_batch_payload": fake_extract_child_batch_payload,
        "_load_manifest_metadata": fake_load_manifest_metadata,
        "_load_monthly_return_summary_for_trader": fake_load_monthly_return_summary_for_trader,
        "build_rl_evaluation_p1_facts": fake_build_rl_evaluation_p1_facts,
        "_extract_registry_incumbent_artifact_id": fake_extract_registry_incumbent_artifact_id,
        "_extract_bootstrap_incumbent_artifact_id": fake_extract_bootstrap_incumbent_artifact_id,
    }


def test_build_per_trader_min_profile_summary_surfaces_differing_fields() -> None:
    assert _build_per_trader_min_profile_summary is manual_runtime_helpers._build_per_trader_min_profile_summary

    summary, audit = _build_per_trader_min_profile_summary(
        sched={
            "stable": {
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "turnover_penalty_coef": 0.0005,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "fine_selection_priority_ratio": 0.45,
                "algo_overrides": {"ent_coef": 0.004},
            },
            "trend": {
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "turnover_penalty_coef": 0.00035,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "fine_selection_priority_ratio": 0.35,
                "algo_overrides": {"ent_coef": 0.012},
            },
        },
        traders=["stable", "trend"],
        base_seed=42,
        pass_seed_stride=1000,
    )

    assert summary["status"] == "ready"
    assert summary["seed_policy"]["mode"] == "shared_batch_seed_v1"
    assert summary["seed_policy"]["per_trader_independent_seed_enabled"] is False
    assert "ent_coef" in summary["differing_fields"]
    assert "turnover_penalty_coef" in summary["differing_fields"]
    assert "formal_repeat_selection_mode" in summary["shared_fields"]
    assert summary["by_trader"]["stable"]["ent_coef"] == 0.004
    assert summary["by_trader"]["trend"]["fine_selection_priority_ratio"] == 0.35
    assert audit["configured_trader_count"] == 2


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


def test_main_report_includes_per_trader_min_profile_and_trader_profile(monkeypatch, tmp_path: Path) -> None:
    mod = high_budget_tool_mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "training_schedule.json").write_text(
        json_dumps(
            {
                "stable": {
                    "formal_repeat_runs": 2,
                    "repeat_seed_stride": 1,
                    "formal_repeat_selection_mode": "same_pool",
                    "stage1_timesteps": 1000,
                    "stage2_timesteps": 500,
                    "eval_episodes": 2,
                    "turnover_penalty_coef": 0.0005,
                    "holding_count_penalty_coef": 0.006,
                    "risk_pressure_reward_scale": 0.25,
                    "fine_selection_priority_ratio": 0.45,
                    "algo_overrides": {"ent_coef": 0.004},
                },
                "trend": {
                    "formal_repeat_runs": 2,
                    "repeat_seed_stride": 1,
                    "formal_repeat_selection_mode": "same_pool",
                    "stage1_timesteps": 1000,
                    "stage2_timesteps": 500,
                    "eval_episodes": 2,
                    "turnover_penalty_coef": 0.00035,
                    "holding_count_penalty_coef": 0.006,
                    "risk_pressure_reward_scale": 0.25,
                    "fine_selection_priority_ratio": 0.35,
                    "algo_overrides": {"ent_coef": 0.012},
                },
            }
        ),
        encoding="utf-8",
    )

    manifest_stable = tmp_path / "stable_manifest.json"
    manifest_trend = tmp_path / "trend_manifest.json"
    manifest_stable.write_text(
        json_dumps(
            {
                "metadata": {
                    "model_compatibility_signature": {
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL
                    },
                    "training_schedule_profile": {
                        "ent_coef": 0.004,
                        "turnover_penalty_coef": 0.0005,
                        "holding_count_penalty_coef": 0.006,
                        "risk_pressure_reward_scale": 0.25,
                        "formal_repeat_runs": 2,
                        "formal_repeat_selection_mode": "same_pool",
                        "repeat_seed_stride": 1,
                        "fine_selection_priority_ratio": 0.45,
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    manifest_trend.write_text(
        json_dumps(
            {
                "metadata": {
                    "model_compatibility_signature": {
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL
                    },
                    "training_schedule_profile": {
                        "ent_coef": 0.012,
                        "turnover_penalty_coef": 0.00035,
                        "holding_count_penalty_coef": 0.006,
                        "risk_pressure_reward_scale": 0.25,
                        "formal_repeat_runs": 2,
                        "formal_repeat_selection_mode": "same_pool",
                        "repeat_seed_stride": 1,
                        "fine_selection_priority_ratio": 0.35,
                    },
                }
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

    main_batch_obj = {
        "status": "success",
        "batch_id": "main_batch_002",
        "execution": {
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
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
                    "run_id": "run_stable",
                    "artifact_id": "artifact_stable",
                    "manifest_path": str(manifest_stable),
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
                        },
                        "quality_gate": {"passed": True},
                    },
                    "evidence_gate": {"passed": True},
                },
            },
            "trend": {
                "status": "done",
                "result": {
                    "success": True,
                    "trader_type": "trend",
                    "run_id": "run_trend",
                    "artifact_id": "artifact_trend",
                    "manifest_path": str(manifest_trend),
                    "training_mode": "self_bootstrap_continue",
                    "promotion_decision": {
                        "decision": "keep",
                        "challenger_compare_score": 0.03,
                        "challenger_compare_summary": {
                            "quality_gate_passed": True,
                            "evidence_gate_passed": True,
                            "profitability_after_fee": 0.013,
                            "profitability_mean": 0.019,
                            "max_drawdown_mean": -0.10,
                        },
                    },
                    "metrics": {
                        "eval": {
                            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.013},
                        },
                        "quality_gate": {"passed": True},
                    },
                    "evidence_gate": {"passed": True},
                },
            },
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
            "stable,trend",
            "--as-of-date",
            "2026-03-22",
            "--observation-schema-version",
            RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        ],
    )

    assert mod.main() == 0

    report_obj = json_load(tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training_last.json")
    assert report_obj["per_trader_min_profile"]["seed_policy"]["mode"] == "shared_batch_seed_v1"
    assert "ent_coef" in report_obj["per_trader_min_profile"]["differing_fields"]
    assert "fine_selection_priority_ratio" in report_obj["per_trader_min_profile"]["differing_fields"]
    assert report_obj["training_schedule_profile_audit"]["configured_trader_count"] == 2
    assert report_obj["traders"]["stable"]["training_schedule_profile"]["ent_coef"] == 0.004
    assert report_obj["traders"]["trend"]["training_schedule_profile"]["fine_selection_priority_ratio"] == 0.35


def test_main_paired_same_pool_diagnostic_writes_diagnostic_summary(monkeypatch, tmp_path: Path) -> None:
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

    manifest_main = tmp_path / "main_manifest.json"
    manifest_diag = tmp_path / "diag_manifest.json"
    for path in (manifest_main, manifest_diag):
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
        mod,
        "_run_paired_same_pool_diagnostic_once",
        lambda **kwargs: {
            "command": ["python", "tools/run_rl_training_from_schedule.py", "--allow-diagnostic-schedule"],
            "returncode": 0,
            "stdout": "",
            "stderr": "",
            "batch_obj": {
                "status": "success",
                "batch_id": "diag_batch_001",
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "result": {
                            "run_id": "diag_run_stable",
                            "artifact_id": "diag_artifact_stable",
                            "manifest_path": str(manifest_diag),
                            "promotion_decision": {
                                "challenger_compare_score": -0.01,
                                "challenger_compare_summary": {
                                    "quality_gate_passed": True,
                                    "evidence_gate_passed": True,
                                    "profitability_after_fee": 0.011,
                                    "profitability_mean": 0.017,
                                    "max_drawdown_mean": -0.10,
                                },
                            },
                        },
                    }
                },
            },
            "batch_result_path": "runtime_data/tmp/diag_batch.json",
        },
    )
    monkeypatch.setattr(
        mod,
        "_load_manifest_metadata",
        lambda path: {
            "selection_reuse_summary_line": "选股池=复用 run_id=main_run_stable",
            "compare_baseline_source": "selection_reuse_control",
            "registry_write_gate": {"allowed": False, "reason": "registry_write_disabled"},
        }
        if str(path) == str(manifest_diag)
        else {
            "model_compatibility_signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL}
        },
    )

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
            "--paired-same-pool-diagnostic",
        ],
    )

    assert mod.main() == 0

    report_path = tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training_last.json"
    report_obj = json_load(report_path)
    diag = report_obj["paired_same_pool_diagnostic"]
    assert diag["status"] == "completed"
    assert diag["formal_result_is_official"] is True
    assert diag["same_pool_result_is_diagnostic_only"] is True
    assert diag["by_trader"]["stable"]["compare_baseline_run_id"] == "main_run_stable"
    assert diag["by_trader"]["stable"]["selection_reuse_run_id"] == "main_run_stable"
    assert diag["by_trader"]["stable"]["registry_write_allowed"] is False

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


def test_build_progress_payload_reports_pct_and_eta() -> None:
    out = _build_progress_payload(
        batch_id="b1",
        status="running",
        traders=["stable", "trend"],
        sequential_passes=3,
        started_at_utc="2026-03-20T00:00:00Z",
        current_pass_index=2,
        completed_units=4,
        total_units=6,
        active_traders=["stable"],
        completed_traders=["stable", "trend"],
        last_completed_trader="trend",
        last_event="trader_completed",
        last_event_detail={"wave_index": 1},
        elapsed_seconds=120.0,
        estimated_remaining_seconds=60.0,
        max_parallel_traders=2,
        disable_shadow_reset=True,
        require_continue_source=True,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        report_path="runtime_data/tmp/rl_manual_compat_training_last.json",
    )

    assert out["batch_id"] == "b1"
    assert out["progress_pct"] == 66.67
    assert out["eta_seconds"] == 60.0
    assert out["current_pass_index"] == 2
    assert out["active_traders"] == ["stable"]


def test_resolve_progress_units_clamps_bounds_and_pct() -> None:
    assert manual_runtime_helpers._resolve_progress_units(completed_units=-2, total_units=0) == (0, 1, 0.0)
    assert manual_runtime_helpers._resolve_progress_units(completed_units=8, total_units=6) == (6, 6, 100.0)
    assert manual_runtime_helpers._resolve_progress_units(completed_units=1, total_units=3) == (1, 3, 33.33)


def test_high_budget_progress_wrappers_use_runtime_helper_active_task_wrappers(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    calls: list[tuple[str, dict[str, object]]] = []

    def fake_publish(*args, active_task_runtime, **kwargs):
        calls.append(("publish", dict(active_task_runtime)))
        return {"status": "publish_called", "args": list(args), "kwargs": dict(kwargs)}

    def fake_finalize(*args, active_task_runtime, **kwargs):
        calls.append(("finalize", dict(active_task_runtime)))
        return {"status": "finalize_called", "args": list(args), "kwargs": dict(kwargs)}

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_publish_high_budget_progress_update_with_active_task_runtime",
        fake_publish,
    )
    monkeypatch.setattr(
        manual_runtime_helpers,
        "_finalize_stale_high_budget_progress_with_active_task_runtime",
        fake_finalize,
    )

    published = manual_tool._publish_high_budget_progress_update(bid="b1")
    finalized = manual_tool._finalize_stale_high_budget_progress(bid="b1")
    runtime = manual_runtime_helpers._build_high_budget_active_task_runtime(
        remove_active_training_task_func=manual_tool.remove_active_training_task,
        upsert_active_training_task_func=manual_tool.upsert_active_training_task,
    )

    assert published["status"] == "publish_called"
    assert finalized["status"] == "finalize_called"
    assert runtime == {
        "remove_active_training_task": manual_tool.remove_active_training_task,
        "upsert_active_training_task": manual_tool.upsert_active_training_task,
    }
    assert calls == [
        (
            "publish",
            runtime,
        ),
        (
            "finalize",
            runtime,
        ),
    ]


def test_high_budget_active_task_hook_wrappers_build_runtime_and_preserve_payload(monkeypatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    def fake_remove_active_training_task() -> None:
        return None

    def fake_upsert_active_training_task() -> None:
        return None

    def fake_publish(*args, active_task_runtime, **kwargs):
        calls.append(("publish", dict(active_task_runtime)))
        return {"status": "publish_called", "args": list(args), "kwargs": dict(kwargs)}

    def fake_finalize(*args, active_task_runtime, **kwargs):
        calls.append(("finalize", dict(active_task_runtime)))
        return {"status": "finalize_called", "args": list(args), "kwargs": dict(kwargs)}

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_publish_high_budget_progress_update_with_active_task_runtime",
        fake_publish,
    )
    monkeypatch.setattr(
        manual_runtime_helpers,
        "_finalize_stale_high_budget_progress_with_active_task_runtime",
        fake_finalize,
    )

    published = manual_runtime_helpers._publish_high_budget_progress_update_with_active_task_hooks(
        "arg1",
        bid="b1",
        remove_active_training_task_func=fake_remove_active_training_task,
        upsert_active_training_task_func=fake_upsert_active_training_task,
    )
    finalized = manual_runtime_helpers._finalize_stale_high_budget_progress_with_active_task_hooks(
        "arg2",
        bid="b2",
        remove_active_training_task_func=fake_remove_active_training_task,
        upsert_active_training_task_func=fake_upsert_active_training_task,
    )

    runtime = {
        "remove_active_training_task": fake_remove_active_training_task,
        "upsert_active_training_task": fake_upsert_active_training_task,
    }
    assert published == {"status": "publish_called", "args": ["arg1"], "kwargs": {"bid": "b1"}}
    assert finalized == {"status": "finalize_called", "args": ["arg2"], "kwargs": {"bid": "b2"}}
    assert calls == [("publish", runtime), ("finalize", runtime)]


def test_publish_high_budget_progress_update_from_context_forwards_runtime_fields() -> None:
    args = argparse.Namespace(
        sequential_passes=2,
        max_parallel_traders=3,
        disable_shadow_reset=True,
        require_continue_source=False,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    )
    progress_state = {
        "completed_units": 1,
        "completed_traders": ["stable"],
        "active_traders": [],
        "current_pass_index": 1,
    }
    calls: list[dict[str, object]] = []

    def fake_publish(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "ok", "bid": kwargs["bid"]}

    out = manual_runtime_helpers._publish_high_budget_progress_update_from_context(
        publish_progress_update=fake_publish,
        progress_context={
            "bid": "bid123",
            "traders": ["stable", "trend"],
            "args": args,
            "progress_state": progress_state,
            "run_started_at": manual_runtime_helpers._utc_now(),
            "run_started_at_utc": "2026-06-20T00:00:00Z",
            "total_units": 4,
        },
        status="running",
        current_pass_index=2,
        active_traders=["trend"],
        last_event="pass_started",
        last_event_detail={"pass_index": 2},
        completed_units_override=2,
        eta_seconds_override=60.0,
        effective_max_parallel_traders_override=2,
        report_path="runtime_data/tmp/report.json",
    )

    assert out == {"status": "ok", "bid": "bid123"}
    assert calls[0]["bid"] == "bid123"
    assert calls[0]["traders"] == ["stable", "trend"]
    assert calls[0]["args"] is args
    assert calls[0]["progress_state"] is progress_state
    assert calls[0]["current_pass_index"] == 2
    assert calls[0]["active_traders"] == ["trend"]
    assert calls[0]["last_event_detail"] == {"pass_index": 2}
    assert calls[0]["completed_units_override"] == 2
    assert calls[0]["eta_seconds_override"] == 60.0
    assert calls[0]["effective_max_parallel_traders_override"] == 2
    assert calls[0]["report_path"] == "runtime_data/tmp/report.json"


def test_build_high_budget_progress_updater_forwards_context_and_call_fields() -> None:
    args = argparse.Namespace(
        sequential_passes=2,
        max_parallel_traders=3,
        disable_shadow_reset=False,
        require_continue_source=True,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    )
    progress_state = {
        "completed_units": 0,
        "completed_traders": [],
        "active_traders": [],
        "current_pass_index": None,
    }
    calls: list[dict[str, object]] = []

    def fake_publish(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "ok", "last_event": kwargs["last_event"]}

    updater = manual_runtime_helpers._build_high_budget_progress_updater(
        publish_progress_update=fake_publish,
        progress_context={
            "bid": "b2",
            "traders": ["stable", "trend"],
            "args": args,
            "progress_state": progress_state,
            "run_started_at": "started",
            "run_started_at_utc": "2026-01-01T00:00:00Z",
            "total_units": 4,
        },
    )

    out = updater(
        status="running",
        current_pass_index=1,
        active_traders=["stable"],
        last_event="pass_started",
        last_event_detail={"pass_index": 1},
        completed_units_override=1,
        report_path="runtime_data/tmp/report.json",
    )

    assert out == {"status": "ok", "last_event": "pass_started"}
    assert calls[0]["bid"] == "b2"
    assert calls[0]["traders"] == ["stable", "trend"]
    assert calls[0]["args"] is args
    assert calls[0]["progress_state"] is progress_state
    assert calls[0]["current_pass_index"] == 1
    assert calls[0]["active_traders"] == ["stable"]
    assert calls[0]["last_event_detail"] == {"pass_index": 1}
    assert calls[0]["completed_units_override"] == 1
    assert calls[0]["report_path"] == "runtime_data/tmp/report.json"


def test_build_high_budget_progress_update_context_preserves_mutable_state() -> None:
    args = argparse.Namespace(sequential_passes=2)
    progress_state = {"completed_units": 0, "completed_traders": []}
    run_started_at = manual_runtime_helpers._utc_now()

    out = manual_runtime_helpers._build_high_budget_progress_update_context(
        bid="bid123",
        traders=["stable", "trend"],
        args=args,
        progress_state=progress_state,
        run_started_at=run_started_at,
        run_started_at_utc="2026-06-20T00:00:00Z",
        total_units=4,
    )

    assert out["bid"] == "bid123"
    assert out["traders"] == ["stable", "trend"]
    assert out["args"] is args
    assert out["progress_state"] is progress_state
    assert out["run_started_at"] is run_started_at
    assert out["run_started_at_utc"] == "2026-06-20T00:00:00Z"
    assert out["total_units"] == 4


def test_finalize_stale_high_budget_progress_writes_terminal_status(monkeypatch, tmp_path: Path) -> None:
    mod = high_budget_tool_mod

    monkeypatch.chdir(tmp_path)
    args = type(
        "Args",
        (),
        {
            "sequential_passes": 1,
            "max_parallel_traders": 4,
            "disable_shadow_reset": True,
            "require_continue_source": False,
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        },
    )()
    removed: list[tuple[str, str]] = []
    upserted: list[tuple[str, str]] = []
    original_runtime_remove = manual_runtime_helpers.remove_active_training_task
    original_runtime_upsert = manual_runtime_helpers.upsert_active_training_task
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        lambda **kwargs: removed.append((str(kwargs.get("job_key") or ""), str(kwargs.get("task_id") or ""))),
    )
    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        lambda **kwargs: upserted.append((str(kwargs.get("job_key") or ""), str(kwargs.get("task_id") or ""))),
    )
    run_started_at = mod._utc_now()

    out = mod._finalize_stale_high_budget_progress(
        bid="bid123",
        traders=["stable", "trend"],
        args=args,
        progress_state={
            "completed_units": 1,
            "completed_traders": ["stable"],
            "active_traders": ["trend"],
            "current_pass_index": 1,
            "last_completed_trader": "stable",
            "last_event": "pass_started",
            "last_event_detail": {"pass_index": 1},
        },
        run_started_at=run_started_at,
        run_started_at_utc="2026-05-27T00:00:00Z",
        total_units=2,
        status="terminated",
        last_event="termination_requested",
        reason="terminated_by_signal_or_keyboard_interrupt",
        last_event_detail={"message": "received_SIGTERM"},
    )

    progress_obj = json.loads((tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training_progress_last.json").read_text(encoding="utf-8"))
    assert out["status"] == "terminated"
    assert progress_obj["status"] == "terminated"
    assert progress_obj["reason"] == "terminated_by_signal_or_keyboard_interrupt"
    assert progress_obj["finished_at_utc"]
    assert progress_obj["active_traders"] == []
    assert progress_obj["last_event"] == "termination_requested"
    assert upserted == [("rl_manual_compat_training", "bid123")]
    assert removed == [("rl_manual_compat_training", "bid123")]
    assert manual_runtime_helpers.remove_active_training_task is original_runtime_remove
    assert manual_runtime_helpers.upsert_active_training_task is original_runtime_upsert


def test_estimate_high_budget_eta_from_child_task_adds_future_pass_units() -> None:
    out = _estimate_high_budget_eta_from_child_task(
        child_task={
            "completed_units": 1,
            "eta_seconds": 120.0,
        },
        completed_before_pass=0,
        traders_per_pass=2,
        total_units=4,
    )

    assert _estimate_high_budget_eta_from_child_task is manual_runtime_helpers._estimate_high_budget_eta_from_child_task
    assert out == 360.0


def test_build_high_budget_child_progress_update_uses_runtime_helper() -> None:
    out = _build_high_budget_child_progress_update(
        child_task={
            "task_id": "child_1",
            "completed_units": 1,
            "eta_seconds": 120.0,
            "active_traders": ["stable"],
            "last_event": "trader_finished",
            "last_event_detail": {"trader": "stable"},
            "effective_max_parallel_traders": 2,
        },
        pass_index=2,
        completed_before_pass=2,
        traders_per_pass=2,
        total_units=6,
        fallback_max_parallel_traders=4,
    )

    assert _build_high_budget_child_progress_update is manual_runtime_helpers._build_high_budget_child_progress_update
    assert out["active_traders"] == ["stable"]
    assert out["completed_units_override"] == 3
    assert out["eta_seconds_override"] == 360.0
    assert out["effective_max_parallel_traders_override"] == 2
    assert out["last_event_detail"]["pass_index"] == 2
    assert out["last_event_detail"]["child_batch_id"] == "child_1"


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


def test_build_registry_write_gate_summary_line_reports_compare_not_ready() -> None:
    out = _build_registry_write_gate_summary_line(
        registry_write_gate={
            "allowed": False,
            "reason": "compare_summary_not_ready",
            "compare_summary_status": "degraded",
        },
        promotion_reason="challenger_compare_summary_not_ready",
    )

    assert "正式上岗门禁=阻断" in str(out or "")
    assert "训练对比摘要未就绪" in str(out or "")


def test_build_registry_write_gate_summary_line_reports_stale_baseline_window() -> None:
    out = _build_registry_write_gate_summary_line(
        registry_write_gate={
            "allowed": False,
            "reason": "compare_baseline_as_of_date_mismatch",
            "compare_baseline_as_of_date": "2026-06-05",
            "current_as_of_date": "2026-06-16",
        },
        promotion_reason="model_gate_passed",
    )

    assert "正式上岗门禁=阻断" in str(out or "")
    assert "冠军对照窗口不是当前交易日" in str(out or "")
    assert "baseline=2026-06-05" in str(out or "")
    assert "current=2026-06-16" in str(out or "")


def test_build_registry_write_gate_summary_line_reports_missing_baseline_window() -> None:
    out = _build_registry_write_gate_summary_line(
        registry_write_gate={
            "allowed": False,
            "reason": "compare_baseline_as_of_date_missing",
            "current_as_of_date": "2026-06-16",
        },
        promotion_reason="model_gate_passed",
    )

    assert "正式上岗门禁=阻断" in str(out or "")
    assert "冠军对照窗口日期缺失" in str(out or "")
    assert "current=2026-06-16" in str(out or "")


def test_build_training_vs_live_metric_summary_marks_fee_priority_and_live_proxy() -> None:
    out = _build_training_vs_live_metric_summary(
        trader_reports={
            "stable": {
                "metrics": {
                    "profitability_mean": 0.12,
                    "profitability_after_fee": 0.07,
                },
                "monthly_return_summary": {
                    "offline_eval_window_average_return_20d": 0.05,
                    "profitable_month_ratio_20d": 0.66,
                    "sample_months_20d": 6,
                },
            }
        },
        plan_input_consistency={
            "status": "ready",
            "latest_plan_window_end": "2026-03-22",
            "stale_plan_inputs": False,
            "refresh_status": "refreshed_ok",
        },
    )

    assert out["training_entrypoint"] == "tools/run_rl_training_from_schedule.py"
    assert out["high_budget_shell_reuses_training_entrypoint"] is True
    assert out["best_so_far_selection_basis"] == "compare_score"
    assert out["compare_score_profitability_priority"] == "profitability_after_fee"
    assert out["formal_release_decision_basis"] == "model_gate"
    assert out["latest_plan_input_consistency"] == {
        "status": "ready",
        "window_end": "2026-03-22",
        "stale_plan_inputs": False,
        "refresh_status": "refreshed_ok",
    }
    stable = out["by_trader"]["stable"]
    assert stable["training_profitability_mean"] == 0.12
    assert stable["training_profitability_after_fee"] == 0.07
    assert stable["live_offline_eval_window_average_return_20d"] == 0.05
    assert stable["live_profitable_month_ratio_20d"] == 0.66
    assert _build_training_vs_live_metric_summary is manual_runtime_helpers._build_training_vs_live_metric_summary


def test_high_budget_report_profile_and_acceptance_summary_use_runtime_helpers() -> None:
    args = type(
        "Args",
        (),
        {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 1000,
            "stage2_timesteps": 500,
            "eval_episodes": 4,
            "base_seed": 42,
            "pass_seed_stride": 100,
            "max_parallel_traders": 2,
            "sequential_passes": 3,
            "disable_shadow_reset": True,
            "disable_incumbent_continue": False,
            "require_continue_source": True,
            "screening_formal_repeat_runs": 1,
            "screening_stage1_timesteps": 300,
            "screening_stage2_timesteps": 200,
            "screening_eval_episodes": 2,
            "paired_same_pool_diagnostic": True,
        },
    )()

    profile = _build_high_budget_report_profile_from_args(args)
    acceptance = _build_acceptance_summary(
        trader_reports={
            "stable": {
                "status": "done",
                "quality_gate_passed": True,
                "promoted": False,
                "bootstrap_incumbent_recorded": True,
                "registry_write_gate_allowed": False,
                "metrics": {"turnover_cost_ratio": "0.03"},
            },
            "trend": {
                "status": "failed",
                "metrics": {"turnover_cost_ratio": ""},
            },
        },
        registry_after={"incumbents": {"stable": {}}},
    )

    assert profile["formal_repeat_runs"] == 2
    assert profile["sequential_passes"] == 3
    assert profile["screening_formal_repeat_runs"] == 1
    assert profile["paired_same_pool_diagnostic"] is True
    assert acceptance["completed_traders"] == ["stable"]
    assert acceptance["quality_gate_passed_traders"] == ["stable"]
    assert acceptance["registry_gate_blocked_traders"] == ["stable"]
    assert acceptance["registry_present_after_run"] is True
    assert acceptance["turnover_cost_ratio_mean"] == 0.03
    assert _build_acceptance_summary is manual_runtime_helpers._build_acceptance_summary
    assert _build_high_budget_profile_from_args is manual_runtime_helpers._build_high_budget_profile_from_args
    assert _build_high_budget_report_profile_from_args is manual_runtime_helpers._build_high_budget_report_profile_from_args


def test_build_batch_registry_write_gate_summary_reports_block_reason() -> None:
    out = build_batch_registry_write_gate_summary(
        {
            "registry_write_gate": {
                "allowed": False,
                "reason": "compare_summary_not_ready",
                "compare_summary_status": "degraded",
            }
        }
    )

    assert str(out) == "registry_gate=block(compare=degraded,reason=训练对比摘要未就绪)"


def test_build_handoff_registry_write_gate_summary_reports_block_reason() -> None:
    out = build_handoff_registry_write_gate_summary(
        {
            "registry_write_gate": {
                "allowed": False,
                "reason": "compare_summary_not_ready",
                "compare_summary_status": "degraded",
            }
        }
    )

    assert "正式上岗门禁=阻断" in str(out)
    assert "训练对比摘要未就绪" in str(out)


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


def test_build_role_behavior_summary_reads_manifest_style_readout() -> None:
    meta: dict[str, object] = {
        "role_contract_version": "explorer_repair_v1",
        "role_identity": "修复探索：优先寻找结构修复与反转确认，不复制 trend，也不回到宽池乱探索",
        "role_source": "tools.run_rl_training_from_schedule::_ROLE_CONTRACT_FIELDS",
        "role_profit_style_summary_line": "赚结构修复确认的钱｜禁宽撒网乱试和追远端趋势｜节奏=等修复确认再做",
        "research_divergence_gate": {
            "status": "restricted_independent_alpha_claim",
            "can_claim_independent_alpha_leg": False,
        },
        "style_divergence_report": {
            "own_metrics": {
                "behavior_profile_summary_line": "均衡出手｜耐心持有｜轻仓试探｜止损快降风险｜顺风持平推进"
            }
        },
    }

    batch_summary = build_batch_role_behavior_summary(meta)
    handoff_summary = build_handoff_role_behavior_summary(meta)

    assert "explorer_repair_v1" in batch_summary
    assert "source=tools.run_rl_training_from_schedule::_ROLE_CONTRACT_FIELDS" in batch_summary
    assert "style_card=赚结构修复确认的钱" in batch_summary
    assert "gate=限制独立腿宣称" in batch_summary
    assert "行为" not in batch_summary  # helper 输出保持纯内容，避免读板脚本再重复包词
    assert handoff_summary[0] == "explorer_repair_v1"
    assert "修复探索" in handoff_summary[1]
    assert "赚结构修复确认的钱" in handoff_summary[2]
    assert handoff_summary[3] == "tools.run_rl_training_from_schedule::_ROLE_CONTRACT_FIELDS"
    assert "研究门禁=限制独立腿宣称" in handoff_summary[4]
    assert "轻仓试探" in handoff_summary[4]


def test_build_reward_knob_audit_summary_reads_manifest_snapshot() -> None:
    meta: dict[str, object] = {
        "reward_knob_influence_audit": {
            "status": "ready",
            "summary_line": "anchor=|profitability_mean| turnover~0.120x invalid~0.030x holding_last~0.010x risk_last~0.005x ent=0.0040",
        }
    }

    batch_summary = build_batch_reward_knob_audit_summary(meta)
    handoff_summary = build_handoff_reward_knob_audit_summary(meta)

    assert "reward_audit=ready" in batch_summary
    assert "turnover~0.120x" in batch_summary
    assert handoff_summary.startswith("status=ready｜")
    assert "risk_last~0.005x" in handoff_summary


def test_build_new_standard_precheck_summary_reads_manifest_snapshot() -> None:
    meta = {
        "new_standard_precheck": True,
        "new_standard_precheck_summary_line": "新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论",
        "new_standard_precheck_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck",
    }

    batch_summary = build_batch_new_standard_precheck_summary(meta)
    handoff_summary = build_handoff_new_standard_precheck_summary(meta)

    assert "new_standard_precheck=on" in batch_summary
    assert "不作为正式赚钱结论" in batch_summary
    assert "source=docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck" in batch_summary
    assert handoff_summary.startswith("status=on｜")
    assert "不作为正式赚钱结论" in handoff_summary


def test_build_market_stage_fit_facts_reports_headwind_when_current_window_negative() -> None:
    out = build_market_stage_fit_facts(
        baseline_delta={"equal_weight": {"total_return_delta": -0.02}},
        multi_window_consistency={"status": "stable"},
        cross_seed_consistency={"status": "unstable"},
    )

    assert out["stage_label"] == "长期有效但当前阶段承压"
    assert out["cross_seed_state"] == "unstable"
    assert "跨seed=unstable" in out["summary_line"]


def test_show_rl_training_batch_summary_prints_cross_seed_and_stage_fit(monkeypatch, tmp_path: Path, capsys) -> None:
    manifest_path = tmp_path / "stable_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "optimization_summary_line": "优化类型=基线续训｜优化包=baseline__stable__2026-03-17",
                    "selection_reuse_summary_line": "选股池=复用",
                    "role_contract_version": "stable_income_v1",
                    "role_identity": "稳健质量持有",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚稳健质量持有的钱｜禁高频乱切和大回撤硬扛｜节奏=慢出手耐心拿",
                    "registry_write_gate": {
                        "allowed": False,
                        "reason": "compare_summary_not_ready",
                        "compare_summary_status": "degraded",
                    },
                    "research_divergence_gate": {
                        "status": "restricted_independent_alpha_claim",
                    },
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "低换手｜耐心持有｜回撤先收缩"
                        }
                    },
                    "reward_knob_influence_audit": {
                        "status": "ready",
                        "summary_line": "anchor=|profitability_mean| turnover~0.120x invalid~0.030x holding_last~0.010x risk_last~0.005x ent=0.0040",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_p4_summary_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "repeat_summary": {
                            "primary_repeat_index": 1,
                            "primary_run_id": "rl_stable_seed42",
                            "primary_repeat_selection_mode": "same_pool",
                            "latest_repeat_index": 2,
                            "latest_run_id": "rl_stable_seed43",
                            "latest_repeat_selection_mode": "same_pool",
                            "best_repeat_index": 2,
                            "best_repeat_run_id": "rl_stable_seed43",
                            "best_repeat_net5": 0.034567,
                        },
                        "result": {
                            "run_id": "rl_stable_seed42",
                            "manifest_path": str(manifest_path),
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.12,
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.09,
                                        "realistic_with_min_commission": 0.07,
                                    },
                                }
                            },
                        },
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        show_batch_summary_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "baseline_delta": {"summary_line": "当前20日跑赢等权 +3.00pct"},
            "multi_window_consistency": {"summary_line": "最近3窗 2 窗跑赢等权"},
            "cross_seed_consistency": {"summary_line": "跨seed稳定｜sample_runs=2"},
            "market_stage_fit": {"summary_line": "当前阶段顺风｜跨seed=stable"},
        },
    )
    monkeypatch.setattr(show_batch_summary_mod, "_load_monthly_return_summary_for_trader", lambda **kwargs: {})
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "evalp1.stable " in out
    assert "cross_seed=跨seed稳定｜sample_runs=2" in out
    assert "stage_fit=当前阶段顺风｜跨seed=stable" in out
    assert "behavior.stable role=stable_income_v1" in out
    assert "role_note=稳健质量持有" in out
    assert "style_card=赚稳健质量持有的钱" in out
    assert "source=docs/architecture/RL_TRAINING_GOVERNANCE.md" in out
    assert "gate=限制独立腿宣称" in out
    assert "behavior=低换手｜耐心持有｜回撤先收缩" in out
    assert "context.stable opt=优化类型=基线续训｜优化包=baseline__stable__2026-03-17" in out
    assert "selection=选股池=复用" in out
    assert "registry=registry_gate=block(compare=degraded,reason=训练对比摘要未就绪)" in out
    assert "reward.stable reward_audit=ready" in out
    assert "turnover~0.120x" in out


def test_show_rl_training_batch_summary_prints_reward_candidate_context(monkeypatch, tmp_path: Path, capsys) -> None:
    manifest_path = tmp_path / "trend_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "optimization_summary_line": "优化类型=奖励候选｜优化包=trend_reward_candidate_v1｜对照基线=rl_trend_baseline_001",
                    "selection_reuse_summary_line": "选股池=复用",
                    "role_contract_version": "trend_follow_v1",
                    "role_identity": "趋势跟随",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚趋势延续的钱｜禁逆势抢反弹和过早卖飞｜节奏=顺势拿住失效快撤",
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "顺势加仓｜弱势快撤"
                        }
                    },
                    "role_observation_fit_audit": {
                        "status": "fit",
                        "summary_line": "当前输入已基本覆盖趋势延续腿；近期更应先修止损果断性而不是 observation。",
                    },
                    "reward_candidate_pack_summary": {
                        "status": "preset_registered",
                        "pack_id": "trend_reward_candidate_v1",
                        "summary_line": "目标=趋势腿止损更果断｜当前是 reward 候选研究，不是正式默认值",
                    },
                    "execution_friction_summary": {
                        "status": "friction_visible",
                        "summary_line": "执行摩擦可见：blocked=2｜partial_fill_mean=1.00",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_p5_reward_candidate_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["trend"],
                "results_by_trader_type": {
                    "trend": {
                        "result": {
                            "run_id": "rl_trend_seed42",
                            "manifest_path": str(manifest_path),
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.05,
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.03,
                                        "realistic_with_min_commission": 0.01,
                                    },
                                }
                            },
                        },
                        "repeat_summary": {},
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        show_batch_summary_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "baseline_delta": {"summary_line": "当前20日跑赢等权 +1.00pct"},
            "multi_window_consistency": {"summary_line": "最近3窗 1 窗跑赢等权"},
            "cross_seed_consistency": {"summary_line": "跨seed证据不足"},
            "market_stage_fit": {"summary_line": "当前阶段承压｜跨seed=insufficient_runs"},
        },
    )
    monkeypatch.setattr(show_batch_summary_mod, "_load_monthly_return_summary_for_trader", lambda **kwargs: {})
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "context.trend opt=优化类型=奖励候选｜优化包=trend_reward_candidate_v1｜对照基线=rl_trend_baseline_001" in out
    assert "behavior.trend role=trend_follow_v1" in out
    assert "role_note=趋势跟随" in out
    assert "style_card=赚趋势延续的钱" in out
    assert "research.trend obs_fit=fit 当前输入已基本覆盖趋势延续腿" in out
    assert "reward_pack=trend_reward_candidate_v1 status=preset_registered" in out
    assert "exec=friction_visible 执行摩擦可见：blocked=2" in out


def test_show_rl_training_batch_summary_prints_new_standard_precheck_context(monkeypatch, tmp_path: Path, capsys) -> None:
    manifest_path = tmp_path / "explorer_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "optimization_summary_line": "优化类型=基线续训｜优化包=baseline__explorer__2026-03-22",
                    "selection_reuse_summary_line": "选股池=独立采样",
                    "role_contract_version": "explorer_repair_v1",
                    "role_identity": "修复探索型",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚结构修复确认的钱｜禁宽撒网乱试和追远端趋势｜节奏=等修复确认再做",
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "修复确认后出手｜假修复快放弃"
                        }
                    },
                    "role_observation_fit_audit": {
                        "status": "fit_with_limits",
                        "summary_line": "当前输入可支撑结构修复确认腿；若要更强错杀修复语义，后续仍需 observation 候选。",
                    },
                    "new_standard_precheck": True,
                    "new_standard_precheck_summary_line": "新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论",
                    "new_standard_precheck_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck",
                    "execution_friction_summary": {
                        "status": "friction_visible",
                        "summary_line": "执行摩擦可见：blocked=1｜partial_fill_mean=0.50",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_new_standard_precheck_001",
                "mode": "smoke",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "result": {
                            "run_id": "rl_explorer_smoke_precheck",
                            "manifest_path": str(manifest_path),
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.01,
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.008,
                                        "realistic_with_min_commission": 0.005,
                                    },
                                }
                            },
                        },
                        "repeat_summary": {},
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        show_batch_summary_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "baseline_delta": {"summary_line": "当前20日跑赢等权 +0.50pct"},
            "multi_window_consistency": {"summary_line": "最近3窗 1 窗跑赢等权"},
            "cross_seed_consistency": {"summary_line": "缺少 training_runs 历史，暂时无法判断跨 seed 稳定性。"},
            "market_stage_fit": {"summary_line": "当前阶段待更多样本确认｜跨seed=insufficient_runs"},
        },
    )
    monkeypatch.setattr(show_batch_summary_mod, "_load_monthly_return_summary_for_trader", lambda **kwargs: {})
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "research.explorer obs_fit=fit_with_limits" in out
    assert "new_standard_precheck=on" in out
    assert "不作为正式赚钱结论" in out


def test_write_rl_training_handoff_prints_stage_fit_table(monkeypatch, tmp_path: Path, capsys) -> None:
    manifest_path = tmp_path / "stable_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "role_contract_version": "stable_income_v1",
                    "role_identity": "稳健质量持有",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚稳健质量持有的钱｜禁高频乱切和大回撤硬扛｜节奏=慢出手耐心拿",
                    "registry_write_gate": {
                        "allowed": False,
                        "reason": "compare_summary_not_ready",
                        "compare_summary_status": "degraded",
                    },
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "低换手｜耐心持有｜回撤先收缩"
                        }
                    },
                    "observation_builder_id": "obs_builder_v9",
                    "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    "feature_set_id": "d1_observation_v9__tech23__fund0__sector13__cyq4__portfolio5",
                    "latest_complete_trade_date": "2026-03-21",
                    "observation_preflight": {
                        "latest_date_based_complete_trade_date": "2026-03-22",
                        "latest_complete_trade_date_resolution_status": "exact_date_based_with_suspend_exemption",
                        "cyq_suspend_exempt_symbol_count": 2,
                        "cyq_suspend_exempt_symbols_sample": ["000001.SZ", "000002.SZ"],
                    },
                    "reward_knob_influence_audit": {
                        "status": "ready",
                        "summary_line": "anchor=|profitability_mean| turnover~0.120x invalid~0.030x holding_last~0.010x risk_last~0.005x ent=0.0040",
                    },
                    "role_observation_fit_audit": {
                        "status": "fit",
                        "summary_line": "当前输入已覆盖稳健质量持有腿的主要维度；更大的短板不在 observation。",
                    },
                    "new_standard_precheck": True,
                    "new_standard_precheck_summary_line": "新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论",
                    "new_standard_precheck_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck",
                    "execution_friction_summary": {
                        "status": "friction_visible",
                        "summary_line": "执行摩擦可见：blocked=1｜partial_fill_mean=0.50｜top_reasons=buy:insufficient_cash=1",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    out_dir = tmp_path / "handoff"
    latest_batch_pointer = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    latest_batch_pointer.parent.mkdir(parents=True, exist_ok=True)
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_p4_handoff_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "repeat_summary": {
                            "primary_repeat_index": 1,
                            "primary_run_id": "rl_stable_seed42",
                            "primary_repeat_selection_mode": "same_pool",
                            "latest_repeat_index": 2,
                            "latest_run_id": "rl_stable_seed43",
                            "latest_repeat_selection_mode": "same_pool",
                            "best_repeat_index": 2,
                            "best_repeat_run_id": "rl_stable_seed43",
                            "best_repeat_net5": 0.034567,
                        },
                        "result": {
                            "run_id": "rl_stable_seed42",
                            "manifest_path": str(manifest_path),
                            "evidence_gate": {"passed": True},
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.12,
                                    "risk_adjusted_return_mean": 0.55,
                                    "max_drawdown_mean": -0.08,
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.09,
                                        "realistic_with_min_commission": 0.07,
                                    },
                                    "cost_diagnostics": {
                                        "estimated_fees_ratio_of_notional": {
                                            "rate_only_min0": 0.0012,
                                            "realistic_with_min_commission": 0.0023,
                                        },
                                        "env_cost_proxy": {
                                            "turnover_penalty_coef": 0.15,
                                            "invalid_action_penalty": 0.30,
                                            "slippage_model": "none",
                                        },
                                    },
                                }
                            },
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    latest_batch_pointer.write_text(
        json_dumps(
            {
                "batch_id": "batch_p4_handoff_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        write_handoff_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "market_stage_fit": {"summary_line": "当前阶段顺风｜跨seed=stable"},
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "write_rl_training_handoff.py",
            "--batch",
            str(batch_path),
            "--out-dir",
            str(out_dir),
        ],
    )

    assert write_handoff_mod.main() == 0
    payload = capsys.readouterr().out
    assert '"status": "ok"' in payload

    handoff_text = (out_dir / "rl_training_handoff_last.md").read_text(encoding="utf-8")
    assert "该 handoff 与 `rl_training_batch_last` 一致，可视为当前 formal 主线 latest 读板" in handoff_text
    assert "| trader | evidence_gate | eval_schema | epm_n | profitability_mean | sharpe_like | mdd_mean | hold/buy/sell | executed_buy/sell | fee_ratio(min0/min5) | env_cost_proxy(turnover/invalid/slippage) | formal_registry_gate | repeat_digest | run_id | manifest |" in handoff_text
    assert "正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary=degraded" in handoff_text
    assert "`primary#1/same_pool latest#2/same_pool best#2/net5=0.034567`" in handoff_text
    assert "0.150000/0.300000/none" in handoff_text
    assert "| trader | observation_builder_id | observation_summary |" in handoff_text
    assert "`obs_builder_v9`" in handoff_text
    assert f"输入配方={RL_OBSERVATION_SCHEMA_VERSION_FORMAL}（d1_observation_v9 / 板块13 / 筹码4 / 仓位5）｜齐日=2026-03-21" in handoff_text
    assert "日期快照齐日=2026-03-22；筹码对齐后回退到=2026-03-21" in handoff_text
    assert "停牌豁免=2只（样本=000001.SZ,000002.SZ）" in handoff_text
    assert "## 奖惩旋钮影响快照（近似）" in handoff_text
    assert "status=ready｜anchor=|profitability_mean| turnover~0.120x" in handoff_text
    assert "## Observation 适配审计（当前输入够不够支撑该 trader）" in handoff_text
    assert "当前输入已覆盖稳健质量持有腿的主要维度" in handoff_text
    assert "## 新统一标准预检（是否只是小烟雾预检，不是正式赚钱结论）" in handoff_text
    assert "status=on｜新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论" in handoff_text
    assert "## 执行摩擦摘要（训练动作为什么落地会被打折）" in handoff_text
    assert "执行摩擦可见：blocked=1｜partial_fill_mean=0.50" in handoff_text
    assert "| trader | role_contract | role_identity | style_card | role_source | behavior_profile |" in handoff_text
    assert "| stable | stable_income_v1 | 稳健质量持有 | 赚稳健质量持有的钱｜禁高频乱切和大回撤硬扛｜节奏=慢出手耐心拿 | docs/architecture/RL_TRAINING_GOVERNANCE.md | 低换手｜耐心持有｜回撤先收缩 |" in handoff_text
    assert "| trader | behavior_profile | stage_fit |" in handoff_text
    assert "| stable | 低换手｜耐心持有｜回撤先收缩 | 当前阶段顺风｜跨seed=stable |" in handoff_text


def test_write_rl_training_handoff_auto_mode_formal_prefers_mainline_over_same_pool_diagnostic(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    out_dir = tmp_path / "handoff"
    latest_batch_pointer = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_dir.mkdir(parents=True, exist_ok=True)

    older_mainline = batch_dir / "42d727b375c4.json"
    newer_evidence = batch_dir / "88f02c0b8e99.json"
    newer_diag = batch_dir / "b1e5c03570cf.json"
    older_mainline.write_text(
        json_dumps(
            {
                "batch_id": "42d727b375c4",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-17",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "planned": {
                            "meta": {
                                "request_purpose": "periodic_scratch_challenger",
                            }
                        },
                        "result": {
                            "run_id": "mainline_run",
                            "manifest_path": str(tmp_path / "mainline_manifest.json"),
                            "evidence_gate": {"passed": True},
                            "metrics": {"eval": {}},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    newer_diag.write_text(
        json_dumps(
            {
                "batch_id": "b1e5c03570cf",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-20",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "planned": {
                            "meta": {
                                "request_purpose": "same_pool_paired_control",
                            }
                        },
                        "result": {
                            "run_id": "diag_run",
                            "manifest_path": str(tmp_path / "diag_manifest.json"),
                            "evidence_gate": {"passed": True},
                            "metrics": {"eval": {}},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    newer_evidence.write_text(
        json_dumps(
            {
                "batch_id": "88f02c0b8e99",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-20",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "planned": {
                            "meta": {
                                "request_purpose": "explorer_same_day_current_formal_baseline_evidence",
                            }
                        },
                        "result": {
                            "run_id": "evidence_run",
                            "manifest_path": str(tmp_path / "evidence_manifest.json"),
                            "evidence_gate": {"passed": True},
                            "metrics": {"eval": {}},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    mainline_manifest = tmp_path / "mainline_manifest.json"
    mainline_manifest.write_text(json_dumps({"metadata": {}}), encoding="utf-8")
    diag_manifest = tmp_path / "diag_manifest.json"
    diag_manifest.write_text(json_dumps({"metadata": {}}), encoding="utf-8")
    evidence_manifest = tmp_path / "evidence_manifest.json"
    evidence_manifest.write_text(json_dumps({"metadata": {}}), encoding="utf-8")

    older_mtime = older_mainline.stat().st_mtime
    newer_mtime = older_mtime + 60
    evidence_mtime = older_mtime + 30
    os.utime(newer_evidence, (evidence_mtime, evidence_mtime))
    os.utime(newer_diag, (newer_mtime, newer_mtime))
    latest_batch_pointer.write_text(
        json_dumps(
            {
                "batch_id": "42d727b375c4",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-17",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        write_handoff_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {"market_stage_fit": {"summary_line": "-"}},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "write_rl_training_handoff.py",
            "--auto-mode",
            "formal",
            "--out-dir",
            str(out_dir),
        ],
    )

    assert write_handoff_mod.main() == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["batch_id"] == "42d727b375c4"
    handoff_text = (out_dir / "rl_training_handoff_last.md").read_text(encoding="utf-8")
    assert "- batch_id：`42d727b375c4`" in handoff_text
    assert "该 handoff 与 `rl_training_batch_last` 一致，可视为当前 formal 主线 latest 读板" in handoff_text


def test_load_monthly_return_summary_for_trader_uses_latest_window_end_file(tmp_path: Path) -> None:
    history_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    history_dir.mkdir(parents=True)
    older = {
        "generated_at": "2026-03-14T00:00:00+00:00",
        "window_end": "2026-03-13",
        "results": {
            "stable__20": {
                "window_end": "2026-03-13",
                "candidate": {"metrics": {"total_return": 0.10}},
            }
        },
    }
    newer = {
        "generated_at": "2026-03-15T00:00:00+00:00",
        "window_end": "2026-03-13",
        "results": {
            "stable__20": {
                "window_end": "2026-03-13",
                "candidate": {"metrics": {"total_return": 0.20}},
            }
        },
    }
    second_month = {
        "generated_at": "2026-04-15T00:00:00+00:00",
        "window_end": "2026-04-11",
        "results": {
            "stable__20": {
                "window_end": "2026-04-11",
                "candidate": {"metrics": {"total_return": -0.10}},
            }
        },
    }
    (history_dir / "2026-03-13_old.json").write_text(json_dumps(older), encoding="utf-8")
    (history_dir / "2026-03-13_new.json").write_text(json_dumps(newer), encoding="utf-8")
    (history_dir / "2026-04-11.json").write_text(json_dumps(second_month), encoding="utf-8")

    assert _load_monthly_return_summary_for_trader is manual_runtime_helpers._load_monthly_return_summary_for_trader
    out = _load_monthly_return_summary_for_trader(trader="stable", history_dir=history_dir)

    assert out["offline_eval_window_average_return_20d"] == 0.05
    assert out["profitable_month_ratio_20d"] == 0.5
    assert out["sample_months_20d"] == 2


def test_registry_manifest_metadata_helpers_use_registry_helper_and_preserve_payload(tmp_path: Path) -> None:
    import tools.rl_manual_compat_registry_helpers as registry_helpers
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._load_manifest_metadata is registry_helpers._load_manifest_metadata
    assert manual_tool._extract_registry_incumbent_artifact_id is (
        registry_helpers._extract_registry_incumbent_artifact_id
    )
    assert manual_tool._extract_bootstrap_incumbent_artifact_id is (
        registry_helpers._extract_bootstrap_incumbent_artifact_id
    )

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json_dumps({"metadata": {"model_compatibility_signature": {"schema": "v9"}}}),
        encoding="utf-8",
    )
    registry = {
        "incumbents": {
            "stable": {
                "artifact_id": "artifact_stable",
                "manifest_path": manifest_path.as_posix(),
            }
        }
    }

    assert manual_tool._load_manifest_metadata(manifest_path.as_posix()) == {
        "model_compatibility_signature": {"schema": "v9"}
    }
    assert manual_tool._load_manifest_metadata("") == {}
    assert manual_tool._extract_registry_incumbent_artifact_id(registry, "stable") == "artifact_stable"
    assert manual_tool._extract_bootstrap_incumbent_artifact_id(registry, "missing") == ""


def test_build_search_reuse_diagnostics_flags_duplicate_signature() -> None:
    assert _build_search_reuse_diagnostics is manual_runtime_helpers._build_search_reuse_diagnostics

    out = _build_search_reuse_diagnostics(
        pass_reports=[
            {
                "pass_index": 1,
                "pass_seed": 42,
                "search_signature": {
                    "pass_seed": 42,
                    "continue_override_artifacts": {"explorer": "artifact_a"},
                    "signature_key": '{"continue_override_artifacts": {"explorer": "artifact_a"}, "pass_seed": 42}',
                },
            },
            {
                "pass_index": 2,
                "pass_seed": 42,
                "search_signature": {
                    "pass_seed": 42,
                    "continue_override_artifacts": {"explorer": "artifact_a"},
                    "signature_key": '{"continue_override_artifacts": {"explorer": "artifact_a"}, "pass_seed": 42}',
                },
            },
        ]
    )

    assert out["status"] == "warning"
    assert out["duplicate_signature_count"] == 1
    assert out["duplicate_signatures"][0]["first_seen_pass_index"] == 1
    assert out["duplicate_signatures"][0]["repeated_pass_index"] == 2


def test_build_pass_search_signature_uses_runtime_helper_and_preserves_payload() -> None:
    assert _build_pass_search_signature is manual_runtime_helpers._build_pass_search_signature

    out = _build_pass_search_signature(
        pass_seed=43,
        continue_overrides={
            "explorer": {"force_continue_artifact_id": "artifact_e"},
            "stable": {},
        },
    )

    assert out["pass_seed"] == 43
    assert out["continue_override_artifacts"] == {"explorer": "artifact_e"}
    assert '"repeat_seed": 43' in out["signature_key"]
    assert "artifact_e" in out["signature_key"]


def test_build_high_budget_pass_report_entry_uses_runtime_helper_and_preserves_payload(tmp_path: Path) -> None:
    assert _build_high_budget_pass_report_entry is manual_runtime_helpers._build_high_budget_pass_report_entry

    out = _build_high_budget_pass_report_entry(
        pass_index=2,
        pass_seed=44,
        continue_overrides={"stable": {"force_continue_artifact_id": "artifact_s"}},
        generated_schedule_path=tmp_path / "schedule.json",
        batch_obj={
            "execution": {
                "requested_max_parallel_traders": 3,
                "effective_max_parallel_traders": 2,
                "serial_fallback": True,
                "wave_count": 4,
                "waves": [{"wave": 1}],
                "wall_seconds": 12.5,
                "preflight_before": ["a"],
                "preflight_after": ["b"],
                "clean_after": True,
            }
        },
        inner_batches=[{"batch_id": "inner"}],
        trader_reports={"stable": {"status": "success"}},
        non_continue_traders=["trend"],
        max_parallel_traders=5,
    )

    assert out["pass_index"] == 2
    assert out["pass_seed"] == 44
    assert out["search_signature"]["continue_override_artifacts"] == {"stable": "artifact_s"}
    assert out["generated_schedule_path"].endswith("schedule.json")
    assert out["execution"]["requested_max_parallel_traders"] == 3
    assert out["execution"]["effective_max_parallel_traders"] == 2
    assert out["execution"]["wall_seconds"] == 12.5
    assert out["inner_batches"] == [{"batch_id": "inner"}]
    assert out["traders"] == {"stable": {"status": "success"}}
    assert out["all_self_bootstrap_continue"] is False
    assert out["non_continue_traders"] == ["trend"]


def test_build_high_budget_final_execution_summary_uses_runtime_helper_and_sums_wall_seconds() -> None:
    assert (
        _build_high_budget_final_execution_summary
        is manual_runtime_helpers._build_high_budget_final_execution_summary
    )

    out = _build_high_budget_final_execution_summary(
        final_execution={
            "requested_max_parallel_traders": 4,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 3,
            "waves": [{"wave": 1}],
            "preflight_before": ["before"],
            "preflight_after": ["after"],
            "clean_after": True,
        },
        pass_reports=[
            {"execution": {"wall_seconds": 1.5}},
            {"execution": {"wall_seconds": 2.25}},
        ],
    )

    assert out == {
        "requested_max_parallel_traders": 4,
        "effective_max_parallel_traders": 2,
        "serial_fallback": False,
        "wave_count": 3,
        "waves": [{"wave": 1}],
        "wall_seconds": 3.75,
        "preflight_before": ["before"],
        "preflight_after": ["after"],
        "clean_after": True,
    }


def test_build_high_budget_pass_failure_report_uses_runtime_helper_and_preserves_payload(tmp_path: Path) -> None:
    assert _build_high_budget_pass_failure_report is manual_runtime_helpers._build_high_budget_pass_failure_report

    out = _build_high_budget_pass_failure_report(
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
        execution={"returncode": 1},
        inner_batch_result_path=tmp_path / "inner.json",
        inner_batch={"status": "failed"},
    )

    assert out["status"] == "failed"
    assert out["facts_only"] is True
    assert out["batch_id"] == "bid_1"
    assert out["reason"] == "child_failed"
    assert out["failed_pass_index"] == 3
    assert out["trader_types"] == ["stable", "trend"]
    assert out["base_schedule_path"].endswith("base.json")
    assert out["generated_schedule_path"].endswith("generated.json")
    assert out["preflight"] == {"status": "ok"}
    assert out["market_env_daily_facts_preflight"] == {"ready": True}
    assert out["plan_input_consistency_preflight"] == {"status": "ready"}
    assert out["passes"] == [{"pass_index": 1}]
    assert out["execution"] == {"returncode": 1}
    assert out["inner_batch_result_path"].endswith("inner.json")
    assert out["inner_batch"] == {"status": "failed"}


def test_build_high_budget_report_base_fields_keep_shared_contract(tmp_path: Path) -> None:
    out = manual_runtime_helpers._build_high_budget_report_base_fields(
        status="blocked",
        bid="bid_1",
        reason="preflight_blocked",
        traders=["stable", "trend"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        preflight={"status": "blocked"},
        market_env_preflight={"ready": False},
        plan_input_consistency_preflight={"status": "blocked"},
    )

    assert out["status"] == "blocked"
    assert out["facts_only"] is True
    assert out["batch_id"] == "bid_1"
    assert out["tool"] == "run_rl_manual_compat_training"
    assert out["reason"] == "preflight_blocked"
    assert out["trader_types"] == ["stable", "trend"]
    assert out["base_schedule_path"].endswith("base.json")
    assert out["generated_schedule_path"].endswith("generated.json")
    assert out["preflight"] == {"status": "blocked"}
    assert out["market_env_daily_facts_preflight"] == {"ready": False}
    assert out["plan_input_consistency_preflight"] == {"status": "blocked"}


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


def test_build_high_budget_preflight_block_report_uses_runtime_helper_and_preserves_payload(tmp_path: Path) -> None:
    assert (
        _build_high_budget_preflight_block_report
        is manual_runtime_helpers._build_high_budget_preflight_block_report
    )

    out = _build_high_budget_preflight_block_report(
        bid="bid_blocked",
        reason="preflight_blocked",
        traders=["explorer"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        preflight={"status": "blocked"},
        market_env_preflight={"ready": False},
        plan_input_consistency_preflight={"status": "blocked"},
        selector_quality_quickcheck={"status": "pause_recommended"},
        profile={"formal_repeat_runs": 2},
        message="blocked message",
        extra_fields={"extra": {"ok": True}},
    )

    assert out["status"] == "blocked"
    assert out["facts_only"] is True
    assert out["batch_id"] == "bid_blocked"
    assert out["reason"] == "preflight_blocked"
    assert out["trader_types"] == ["explorer"]
    assert out["base_schedule_path"].endswith("base.json")
    assert out["generated_schedule_path"].endswith("generated.json")
    assert out["preflight"] == {"status": "blocked"}
    assert out["market_env_daily_facts_preflight"] == {"ready": False}
    assert out["plan_input_consistency_preflight"] == {"status": "blocked"}
    assert out["stock_selection_quality_quickcheck"] == {"status": "pause_recommended"}
    assert out["profile"] == {"formal_repeat_runs": 2}
    assert out["message"] == "blocked message"
    assert out["extra"] == {"ok": True}


def test_build_high_budget_preflight_block_report_from_args_uses_runtime_helper(tmp_path: Path) -> None:
    assert (
        _build_high_budget_preflight_block_report_from_args
        is manual_runtime_helpers._build_high_budget_preflight_block_report_from_args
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
        sequential_passes=2,
        disable_shadow_reset=False,
        disable_incumbent_continue=True,
        require_continue_source=True,
        screening_formal_repeat_runs=1,
        screening_stage1_timesteps=10,
        screening_stage2_timesteps=5,
        screening_eval_episodes=1,
        paired_same_pool_diagnostic=False,
    )

    out = _build_high_budget_preflight_block_report_from_args(
        bid="bid_blocked",
        reason="preflight_blocked",
        traders=["explorer"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        preflight={"status": "blocked"},
        market_env_preflight={"ready": False},
        plan_input_consistency_preflight={"status": "blocked"},
        selector_quality_quickcheck={"status": "pause_recommended"},
        args=args,
        message="blocked message",
        extra_fields={"extra": {"ok": True}},
    )

    assert out["status"] == "blocked"
    assert out["reason"] == "preflight_blocked"
    assert out["profile"]["formal_repeat_runs"] == 2
    assert out["profile"]["require_continue_source"] is True
    assert out["message"] == "blocked message"
    assert out["extra"] == {"ok": True}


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


def test_build_high_budget_success_report_uses_runtime_helper_and_preserves_payload(monkeypatch, tmp_path: Path) -> None:
    assert _build_high_budget_success_report is manual_runtime_helpers._build_high_budget_success_report
    monkeypatch.setattr(manual_runtime_helpers, "_utc_now_iso", lambda: "2026-06-20T03:14:00Z")

    args = argparse.Namespace(
        dry_run=False,
        observation_schema_version="obs_v1",
        formal_repeat_runs=2,
        stage1_timesteps=100,
        stage2_timesteps=50,
        eval_episodes=3,
        base_seed=42,
        pass_seed_stride=7,
        max_parallel_traders=2,
        sequential_passes=2,
        disable_shadow_reset=False,
        disable_incumbent_continue=True,
        require_continue_source=True,
        screening_formal_repeat_runs=2,
        screening_stage1_timesteps=10,
        screening_stage2_timesteps=5,
        screening_eval_episodes=1,
        paired_same_pool_diagnostic=True,
    )
    trader_reports = {
        "stable": {
            "status": "done",
            "quality_gate_passed": True,
            "promoted": True,
            "metrics": {"turnover_cost_ratio": 0.02, "profitability_after_fee": 0.03},
        }
    }
    pass_reports = [{"pass_index": 1, "pass_seed": 42, "execution": {"wall_seconds": 2.5}}]

    out = _build_high_budget_success_report(
        bid="bid_success",
        args=args,
        run_started_at_utc="2026-06-20T03:00:00Z",
        traders=["stable"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        pass_schedule_paths=["pass_1.json"],
        inner_batches=[{"inner_batch_id": "inner_1", "inner_batch_result_path": "inner.json"}],
        preflight={"status": "ok"},
        market_env_preflight={"ready": True},
        plan_input_consistency_preflight={"status": "ready", "latest_plan_window_end": "2026-06-19"},
        selector_quality_quickcheck={"status": "ok"},
        screening_summary={"enabled": True},
        paired_same_pool_diagnostic_summary={"requested": True},
        blocked_continue_traders=[],
        continue_source_snapshot={"stable": {"artifact_id": "artifact_s"}},
        final_execution={"requested_max_parallel_traders": 2, "effective_max_parallel_traders": 1},
        pass_reports=pass_reports,
        training_schedule_profile_audit={"status": "ok"},
        per_trader_min_profile={"stable": {"ok": True}},
        trader_reports=trader_reports,
        registry_after={"incumbents": {"stable": {"artifact_id": "artifact_s"}}},
        command=["python", "tools/run_rl_training_from_schedule.py"],
    )

    assert out["status"] == "success"
    assert out["facts_only"] is True
    assert out["finished_at_utc"] == "2026-06-20T03:14:00Z"
    assert out["base_schedule_path"].endswith("base.json")
    assert out["generated_schedule_paths"] == ["pass_1.json"]
    assert out["inner_batch_result_path"] == "inner.json"
    assert out["inner_batch_id"] == "inner_1"
    assert out["observation_schema_version_requested"] == "obs_v1"
    assert out["profile"]["formal_repeat_runs"] == 2
    assert out["profile"]["paired_same_pool_diagnostic"] is True
    assert out["continue_source_preflight"]["required"] is True
    assert out["continue_source_preflight"]["traders"] == {"stable": {"artifact_id": "artifact_s"}}
    assert out["execution"]["wall_seconds"] == 2.5
    assert out["search_reuse_diagnostics"]["status"] == "ok"
    assert out["training_vs_live_metric_summary"]["latest_plan_input_consistency"]["status"] == "ready"
    assert out["acceptance_summary"]["completed_traders"] == ["stable"]
    assert out["acceptance_summary"]["promoted_traders"] == ["stable"]
    assert out["traders"] is trader_reports
    assert out["command"] == ["python", "tools/run_rl_training_from_schedule.py"]


def test_build_high_budget_success_report_identity_keeps_inner_batch_pointer_contract(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(manual_runtime_helpers, "_utc_now_iso", lambda: "2026-06-20T04:00:00Z")

    single = manual_runtime_helpers._build_high_budget_success_report_identity(
        bid="bid_success",
        dry_run=False,
        run_started_at_utc="2026-06-20T03:00:00Z",
        traders=["stable"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        pass_schedule_paths=["pass_1.json"],
        inner_batches=[{"inner_batch_id": "inner_1", "inner_batch_result_path": "inner.json"}],
    )
    multi = manual_runtime_helpers._build_high_budget_success_report_identity(
        bid="bid_success",
        dry_run=True,
        run_started_at_utc="2026-06-20T03:00:00Z",
        traders=["stable", "trend"],
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        pass_schedule_paths=["pass_1.json", "pass_2.json"],
        inner_batches=[
            {"inner_batch_id": "inner_1", "inner_batch_result_path": "inner_1.json"},
            {"inner_batch_id": "inner_2", "inner_batch_result_path": "inner_2.json"},
        ],
    )

    assert single["status"] == "success"
    assert single["facts_only"] is True
    assert single["finished_at_utc"] == "2026-06-20T04:00:00Z"
    assert single["inner_batch_result_path"] == "inner.json"
    assert single["inner_batch_id"] == "inner_1"
    assert multi["dry_run"] is True
    assert multi["inner_batch_result_path"] == ""
    assert multi["inner_batch_id"] == ""
    assert multi["generated_schedule_paths"] == ["pass_1.json", "pass_2.json"]


def test_build_high_budget_success_report_preflight_sections_keeps_payload_contract() -> None:
    out = manual_runtime_helpers._build_high_budget_success_report_preflight_sections(
        preflight={"status": "ok"},
        market_env_preflight={"ready": True},
        plan_input_consistency_preflight={"status": "ready"},
        selector_quality_quickcheck={"status": "ok"},
        screening_summary={"enabled": True},
        paired_same_pool_diagnostic_summary={"requested": True},
    )

    assert out == {
        "preflight": {"status": "ok"},
        "market_env_daily_facts_preflight": {"ready": True},
        "plan_input_consistency_preflight": {"status": "ready"},
        "stock_selection_quality_quickcheck": {"status": "ok"},
        "screening": {"enabled": True},
        "paired_same_pool_diagnostic": {"requested": True},
    }


def test_build_high_budget_success_report_diagnostics_sections_keeps_payload_contract() -> None:
    trader_reports = {
        "stable": {
            "status": "done",
            "quality_gate_passed": True,
            "promoted": True,
            "metrics": {"turnover_cost_ratio": 0.02, "profitability_after_fee": 0.03},
        }
    }
    pass_reports = [{"pass_index": 1, "pass_seed": 42, "execution": {"wall_seconds": 2.5}}]

    out = manual_runtime_helpers._build_high_budget_success_report_diagnostics_sections(
        final_execution={"requested_max_parallel_traders": 2, "effective_max_parallel_traders": 1},
        pass_reports=pass_reports,
        training_schedule_profile_audit={"status": "ok"},
        per_trader_min_profile={"stable": {"ok": True}},
        trader_reports=trader_reports,
        plan_input_consistency_preflight={"status": "ready", "latest_plan_window_end": "2026-06-19"},
        registry_after={"incumbents": {"stable": {"artifact_id": "artifact_s"}}},
    )

    assert out["execution"]["wall_seconds"] == 2.5
    assert out["passes"] == pass_reports
    assert out["training_schedule_profile_audit"] == {"status": "ok"}
    assert out["per_trader_min_profile"] == {"stable": {"ok": True}}
    assert out["search_reuse_diagnostics"]["status"] == "ok"
    assert out["training_vs_live_metric_summary"]["latest_plan_input_consistency"]["status"] == "ready"
    assert out["acceptance_summary"]["completed_traders"] == ["stable"]
    assert out["acceptance_summary"]["promoted_traders"] == ["stable"]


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


def test_batch_env_summary_surfaces_ready_versions() -> None:
    meta = {
        "market_env_model_version_id": "market_env_v2",
        "market_env_daily_facts_trade_date_max": "2026-03-22",
        "market_env_feature_profile": "index_core_v2",
        "market_env_feature_count": 12,
        "market_env_features": {
            "enabled_effective": True,
            "preflight": {"ready": True},
        },
        "sector_env_calibration_ready": True,
        "sector_env_model_version_id": "sector_env_v3",
        "sector_env_calibration_source": "runtime_data/sector_env_model_last.json",
        "sector_features": {"enabled_effective": True},
    }

    market = build_batch_market_env_summary(meta)
    sector = build_batch_sector_env_summary(meta)

    assert "market=ready" in market
    assert "v=market_env_v2" in market
    assert "profile=index_core_v2/12" in market
    assert "sector=ready" in sector
    assert "v=sector_env_v3" in sector


def test_handoff_env_summary_surfaces_degraded_market_cache() -> None:
    meta = {
        "market_env_model_version_id": "market_env_v2",
        "market_env_feature_profile": "index_core_v2",
        "market_env_feature_count": 12,
        "market_env_features": {
            "enabled_effective": True,
            "preflight": {
                "ready": False,
                "status": "range_not_covered_end",
                "effective_source": "recomputed_runtime",
            },
        },
        "sector_features": {"enabled_effective": False},
    }

    market = build_handoff_market_env_summary(meta)
    sector = build_handoff_sector_env_summary(meta)

    assert "degraded" in market
    assert "src=recomputed_runtime" in market
    assert sector == "未启用"


def test_runtime_fundamental_summary_surfaces_optional_historical_boundary() -> None:
    meta: dict[str, object] = {
        "fundamental": {
            "enabled_requested": True,
            "enabled_effective": False,
            "mode": "legacy_runtime_auto_init_disabled",
            "compatibility_boundary": "historical_optional_only",
            "formal_mainline_dependency": "not_required",
            "analyzer_source": "historical_runtime_auto_init_disabled",
        }
    }

    batch_summary = build_batch_fundamental_runtime_summary(meta)
    handoff_summary = build_handoff_fundamental_runtime_summary(meta)

    assert "mode=legacy_runtime_auto_init_disabled" in batch_summary
    assert "boundary=historical_optional_only" in batch_summary
    assert "dep=not_required" in batch_summary
    assert "src=historical_runtime_auto_init_disabled" in batch_summary
    assert "req=1" in handoff_summary
    assert "eff=0" in handoff_summary
    assert "mode=legacy_runtime_auto_init_disabled" in handoff_summary


def json_dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def json_load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_show_rl_training_batch_summary_default_prefers_mainline_batch_over_evidence_latest(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    runtime_tmp = tmp_path / "runtime_data" / "tmp"
    batch_dir = runtime_tmp / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    (runtime_tmp / "rl_training_batch_last.json").write_text(
        json_dumps(
            {
                "status": "finished",
                "batch_id": "evidence-batch",
                "mode": "formal",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "status": "done",
                        "planned": {
                            "meta": {
                                "request_purpose": "explorer_same_day_current_formal_baseline_evidence",
                            }
                        },
                        "result": {"run_id": "evidence-run", "metrics": {"eval": {}}, "evidence_gate": {"passed": True}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (batch_dir / "mainline-batch.json").write_text(
        json_dumps(
            {
                "status": "finished",
                "batch_id": "mainline-batch",
                "mode": "formal",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "planned": {
                            "meta": {
                                "request_purpose": "periodic_scratch_challenger",
                            }
                        },
                        "result": {"run_id": "mainline-run", "metrics": {"eval": {}}, "evidence_gate": {"passed": True}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py"])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out
    assert "mainline-batch" in out
    assert "evidence-batch" not in out


def test_show_rl_training_batch_summary_prints_formal_current_fair25_from_sidecar(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    manifest_dir = runtime_dir / "training_runs" / "rl_trend_repeat1"
    sidecar_dir = manifest_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "manifest.json"
    manifest_path.write_text(json_dumps({"metadata": {}}), encoding="utf-8")

    sidecar_request_path = sidecar_dir / "formal_reference_eval_request.json"
    sidecar_request_path.write_text(
        json_dumps(
            {
                "trader_type": "trend",
                "as_of_date": "2026-06-26",
                "runtime_channel": "research_formal_reference_trend_repeat1",
            }
        ),
        encoding="utf-8",
    )

    replay_last_path = runtime_dir / "production_aligned_replay_last__research_formal_reference_trend_repeat1.json"
    replay_last_path.write_text(
        json_dumps(
            {
                "results": {
                    "offline_eval_replay": {
                        "items": [
                            {
                                "artifacts": {
                                    "history": "runtime_data/trading_plan_offline_eval_history/2026-06-26_trend_repeat1_trading_plan_offline_eval.json"
                                }
                            }
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    current_runtime_path = runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260626.json"
    current_runtime_path.write_text(
        json_dumps(
            {
                "report_last_path": "runtime_data/production_aligned_replay_last__research_current_incumbents_fair25d_20260626.json"
            }
        ),
        encoding="utf-8",
    )
    current_report_path = runtime_dir / "production_aligned_replay_last__research_current_incumbents_fair25d_20260626.json"
    current_report_path.write_text(
        json_dumps(
            {
                "results": {
                    "offline_eval_replay": {
                        "items": [
                            {
                                "artifacts": {
                                    "history": "runtime_data/trading_plan_offline_eval_history/2026-06-26_current_incumbents_trading_plan_offline_eval.json"
                                }
                            }
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    offline_eval_dir = runtime_dir / "trading_plan_offline_eval_history"
    offline_eval_dir.mkdir(parents=True, exist_ok=True)
    (offline_eval_dir / "2026-06-26_trend_repeat1_trading_plan_offline_eval.json").write_text(
        json_dumps(
            {
                "window_end": "2026-06-26",
                "results": {
                    "trend__25": {
                        "window_start": "2026-05-22",
                        "window_end": "2026-06-26",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {
                                "total_return": 0.13387788699999992,
                                "trade_count": 80,
                            },
                            "rolling_20d_profitability_after_fee_p50": 0.05992304373856161,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (offline_eval_dir / "2026-06-26_current_incumbents_trading_plan_offline_eval.json").write_text(
        json_dumps(
            {
                "window_end": "2026-06-26",
                "results": {
                    "trend__25": {
                        "window_start": "2026-05-22",
                        "window_end": "2026-06-26",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {
                                "total_return": 0.06666626299999989,
                                "trade_count": 75,
                            },
                            "rolling_20d_profitability_after_fee_p50": 0.10845495099999991,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_formal_current_sidecar",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-26",
                "trader_types": ["trend"],
                "results_by_trader_type": {
                    "trend": {
                        "result": {
                            "run_id": "rl_trend_repeat1",
                            "manifest_path": str(manifest_path),
                            "metrics": {"eval": {}},
                            "success": False,
                            "error": "stale_error",
                            "promotion_decision": {
                                "decision": "keep_incumbent",
                                "reason": "max_drawdown_compensation_requirements_not_met",
                            },
                        },
                        "repeat_summary": {},
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(show_batch_summary_mod, "build_rl_evaluation_p1_facts", lambda **kwargs: {})
    monkeypatch.setattr(show_batch_summary_mod, "_load_monthly_return_summary_for_trader", lambda **kwargs: {})
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "fair25.trend src=formal_reference_sidecar_recomputed" in out
    assert "window=2026-05-22->2026-06-26" in out
    assert "challenger25=0.133878" in out
    assert "incumbent25=0.066666" in out
    assert "challenger_p50=0.059923" in out
    assert "incumbent_p50=0.108455" in out
    assert "decision=keep_incumbent" in out
    assert "reason=max_drawdown_compensation_requirements_not_met" in out


def test_show_rl_training_batch_summary_prefers_live_running_run_id_over_stale_repeat_shell(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    progress_dir = runtime_dir / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    manifest_dir = runtime_dir / "training_runs" / "rl_trend_live_repeat2"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "run_id": "rl_trend_live_repeat2",
                "trader_type": "trend",
                "metadata": {
                    "trace_id": "manual_rl_batch_batch_running_repeat2",
                },
            }
        ),
        encoding="utf-8",
    )
    (progress_dir / "rl_trend_live_repeat2.json").write_text(
        json_dumps(
            {
                "status": "running",
                "run_id": "rl_trend_live_repeat2",
                "trader_type": "trend",
                "as_of_date": "2026-06-26",
                "manifest_path": str(manifest_path),
            }
        ),
        encoding="utf-8",
    )

    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_running_repeat2",
                "mode": "formal",
                "status": "running",
                "as_of_date": "2026-06-26",
                "trader_types": ["trend"],
                "results_by_trader_type": {
                    "trend": {
                        "result": {
                            "run_id": "rl_trend_repeat1_stale",
                            "metrics": {"eval": {}},
                            "success": False,
                            "error": "stale_error",
                        },
                        "repeat_summary": {
                            "repeat_runs_planned": 2,
                            "repeat_runs_completed": 1,
                        },
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(show_batch_summary_mod, "build_rl_evaluation_p1_facts", lambda **kwargs: {})
    monkeypatch.setattr(show_batch_summary_mod, "_load_monthly_return_summary_for_trader", lambda **kwargs: {})
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "rl_trend_live_repeat2" in out
    assert "rl_trend_repeat1_stale" not in out
