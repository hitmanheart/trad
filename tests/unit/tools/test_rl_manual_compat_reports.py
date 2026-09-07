"""
文件路径：tests/unit/tools/test_rl_manual_compat_reports.py
文件名：test_rl_manual_compat_reports.py
文件职责：验证手工 RL 训练的 report、receipt 与 handoff 输出契约。
"""

import argparse
import json
import sys
from pathlib import Path

import tools.run_rl_manual_compat_training as manual_tool_mod
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools import rl_manual_compat_runtime_helpers as manual_runtime_helpers
from tools.rl_evaluation_p1_facts import build_market_stage_fit_facts
from tools.rl_manual_compat_runtime_helpers import (
    _build_acceptance_summary,
    _build_high_budget_final_execution_summary,
    _build_high_budget_finish_receipt_payload,
    _build_high_budget_pass_failure_report,
    _build_high_budget_pass_report_entry,
    _build_high_budget_preflight_block_report,
    _build_high_budget_preflight_block_report_from_args,
    _build_high_budget_profile_from_args,
    _build_high_budget_report_profile_from_args,
    _build_high_budget_runtime_exception_receipt_payload,
    _build_high_budget_start_receipt_payload,
    _build_high_budget_success_report,
    _build_high_budget_terminal_exception_report,
    _build_high_budget_termination_receipt_payload,
    _build_paired_same_pool_diagnostic_availability,
    _build_per_trader_min_profile_summary,
    _build_screening_completion_summary_update,
    _build_screening_run_summary_update,
    _build_training_vs_live_metric_summary,
)
from tools.show_rl_training_batch_summary import (
    _build_new_standard_precheck_summary as build_batch_new_standard_precheck_summary,
    _build_reward_knob_audit_summary as build_batch_reward_knob_audit_summary,
    _build_role_behavior_summary as build_batch_role_behavior_summary,
    _load_optional_json,
)
from tools.write_rl_training_handoff import (
    _build_new_standard_precheck_summary as build_handoff_new_standard_precheck_summary,
    _build_reward_knob_audit_summary as build_handoff_reward_knob_audit_summary,
    _build_role_behavior_summary as build_handoff_role_behavior_summary,
    _load_optional_report,
)


def json_dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def json_load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_show_batch_optional_json_reuses_existing_path_resolution(tmp_path: Path) -> None:
    payload_path = tmp_path / "payload.json"
    payload_path.write_text(json_dumps({"status": "ok"}), encoding="utf-8")

    payload, resolved = _load_optional_json(str(payload_path))

    assert payload == {"status": "ok"}
    assert resolved == payload_path.as_posix()


def test_show_batch_optional_json_reports_invalid_existing_file(tmp_path: Path) -> None:
    payload_path = tmp_path / "invalid.json"
    payload_path.write_text("not-json", encoding="utf-8")

    payload, resolved = _load_optional_json(str(payload_path))

    assert payload == {}
    assert resolved == payload_path.as_posix()


def test_handoff_optional_report_reuses_existing_path_resolution(tmp_path: Path) -> None:
    payload_path = tmp_path / "report.json"
    payload_path.write_text(json_dumps({"status": "ok"}), encoding="utf-8")

    payload, resolved = _load_optional_report(str(payload_path))

    assert payload == {"status": "ok"}
    assert resolved == payload_path.as_posix()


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


def test_paired_same_pool_diagnostic_summary_wrapper_uses_manual_manifest_hook(monkeypatch) -> None:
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

    out = manual_tool._summarize_paired_same_pool_diagnostic_batch(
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


def test_main_report_includes_per_trader_min_profile_and_trader_profile(monkeypatch, tmp_path: Path) -> None:
    mod = manual_tool_mod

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
            "run_rl_manual_compat_training.py",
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
    mod = manual_tool_mod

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
            "run_rl_manual_compat_training.py",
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


def test_build_training_vs_live_metric_summary_keeps_training_and_plan_consistency() -> None:
    out = _build_training_vs_live_metric_summary(
        trader_reports={
            "stable": {
                "metrics": {
                    "profitability_mean": 0.12,
                    "profitability_after_fee": 0.07,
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
    assert not any(key.startswith("live_") for key in stable)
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


def test_build_high_budget_terminal_exception_report_is_durable_and_facts_only(tmp_path: Path) -> None:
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
        screening_formal_repeat_runs=1,
        screening_stage1_timesteps=10,
        screening_stage2_timesteps=5,
        screening_eval_episodes=1,
        paired_same_pool_diagnostic=False,
    )
    out = _build_high_budget_terminal_exception_report(
        status="failed",
        bid="bid_exception",
        reason="runtime_exception",
        message="boom",
        exception_type="RuntimeError",
        traders=["stable"],
        args=args,
        run_started_at_utc="2026-06-20T03:00:00Z",
        progress_state={"current_pass_index": 2, "completed_units": 1, "completed_traders": ["stable"]},
        total_units=2,
        base_schedule_path=tmp_path / "base.json",
        generated_schedule_path=tmp_path / "generated.json",
        preflight={"status": "ok"},
        market_env_preflight={"ready": True},
        plan_input_consistency_preflight={"status": "ready"},
        last_event="runtime_exception",
        last_event_detail={"error": "boom"},
    )
    assert out["status"] == "failed"
    assert out["facts_only"] is True
    assert out["mode"] == "manual_compat"
    assert out["dry_run"] is False
    assert out["started_at_utc"] == "2026-06-20T03:00:00Z"
    assert out["exception_type"] == "RuntimeError"
    assert out["progress"]["completed_units"] == 1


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
