"""
文件路径：tests/unit/tools/test_rl_manual_compat_registry_candidates.py
文件名：test_rl_manual_compat_registry_candidates.py
文件职责：验证手工 RL 训练的 registry、续训来源与候选选择。
"""




import json
from pathlib import Path

import tools.run_rl_manual_compat_training as high_budget_tool_mod
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools import rl_manual_compat_runtime_helpers as manual_runtime_helpers
from tools.run_rl_manual_compat_training import (
    _build_continue_overrides_from_continue_source_snapshot,
    _build_continue_overrides_from_trader_reports,
    _build_continue_source_preflight_payload,
    _build_continue_source_snapshot,
    _build_high_budget_inner_training_command,
    _build_paired_same_pool_diagnostic_availability,
    _build_pass_search_signature,
    _build_pass_trader_reports,
    _build_same_pool_paired_diagnostic_schedule,
    _build_search_reuse_diagnostics,
    _build_trader_report,
    _load_monthly_return_summary_for_trader,
    _merge_best_trader_reports,
    _select_screening_candidates_from_batch,
)
from tools.show_rl_training_batch_summary import _build_reward_candidate_pack_summary as build_batch_reward_candidate_pack_summary
from tools.write_rl_training_handoff import _build_reward_candidate_pack_summary as build_handoff_reward_candidate_pack_summary


def _require_object_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def json_dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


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
                "optimization_pack_id": "stable_short_horizon_capture_candidate_v1",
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


def test_reward_candidate_pack_summary_reads_formalized_pack_as_formal_default() -> None:
    meta: dict[str, object] = {
        "reward_candidate_pack_summary": {
            "status": "formalized_default_pack",
            "pack_id": "trend_cross_sectional_excess_reward_candidate_v1",
            "summary_line": (
                "reward_candidate 已批准并并入正式默认训练入口 pack=trend_cross_sectional_excess_reward_candidate_v1；"
                "当前应回到统一 formal/challenger 证据链，重点看 promotion gate 与多窗口真钱表现。"
            ),
        }
    }

    batch_text = build_batch_reward_candidate_pack_summary(meta)
    handoff_text = build_handoff_reward_candidate_pack_summary(meta)

    assert "status=formalized_default_pack" in batch_text
    assert "trend_cross_sectional_excess_reward_candidate_v1" in batch_text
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


def test_build_trader_report_does_not_attribute_later_repeat_registry_write_to_primary(
    monkeypatch, tmp_path: Path
) -> None:
    manifest_path = tmp_path / "primary_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "training_mode": "formal",
                    "registry_write_gate": {
                        "allowed": False,
                        "reason": "promotion_decision_not_promoted",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(manual_runtime_helpers, "_load_monthly_return_summary_for_trader", lambda **kwargs: {})
    monkeypatch.setattr(manual_runtime_helpers, "build_rl_evaluation_p1_facts", lambda **kwargs: {})

    out = manual_runtime_helpers._build_trader_report(
        trader="explorer",
        batch_node={
            "status": "done",
            "result": {
                "run_id": "primary_run",
                "artifact_id": "primary_artifact",
                "manifest_path": str(manifest_path),
                "promotion_decision": {
                    "promoted": False,
                    "reason": "model_gate_score_below_threshold",
                    "decision": "keep_incumbent",
                    "challenger_compare_summary": {},
                },
                "metrics": {},
            },
        },
        registry_before={"incumbents": {"explorer": {"artifact_id": "old_artifact"}}},
        registry_after={"incumbents": {"explorer": {"artifact_id": "later_repeat_artifact"}}},
        bootstrap_registry_before={},
        bootstrap_registry_after={},
    )

    assert out["registry_updated"] is False
    assert out["batch_registry_updated"] is True
    assert out["batch_registry_update_artifact_id"] == "later_repeat_artifact"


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
