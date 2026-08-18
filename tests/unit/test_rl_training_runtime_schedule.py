import json
from pathlib import Path

import pytest

from zservices.training.rl_training_runtime_schedule import (
    build_continue_overrides_from_candidate_reports,
    build_relative_cross_seed_prior,
    build_repeat_candidate_report_from_training_result,
    build_repeat_search_reuse_diagnostics,
    build_repeat_search_signature,
    build_repeat_selection_reuse_overrides_from_candidate_reports,
    build_training_repeat_plan,
    merge_best_repeat_candidate_reports,
    resolve_canonical_repeat_result,
    resolve_training_repeat_selection_mode,
    summarize_training_repeat_results,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(row) for row in value]


def test_formal_repeat_plan_defers_seed1_registry_write_until_seed2_consensus() -> None:
    plan = build_training_repeat_plan(
        trader_type="opportunistic",
        mode="formal",
        base_seed=7,
        metadata={
            "formal_repeat_runs": 2,
            "formal_repeat_selection_mode": "same_pool",
        },
        repeat_group_id="batch:opportunistic:formal",
    )

    first = _require_object(plan[0]["extra_metadata"])
    second = _require_object(plan[1]["extra_metadata"])
    assert first["registry_write_enabled"] is False
    assert first["formal_repeat_confirmation_required"] is True
    assert first["formal_repeat_promotion_final"] is False
    assert second["formal_repeat_confirmation_required"] is True
    assert second["formal_repeat_promotion_final"] is True
    assert second["registry_write_enabled"] is True


def test_single_formal_repeat_cannot_write_incumbent_registry() -> None:
    plan = build_training_repeat_plan(
        trader_type="stable",
        mode="formal",
        base_seed=7,
        metadata={"formal_repeat_runs": 1},
        repeat_group_id="batch:stable:formal",
    )

    metadata = _require_object(plan[0]["extra_metadata"])
    assert metadata["registry_write_enabled"] is False
    assert metadata["registry_write_disabled_reason"] == "formal_requires_cross_seed_confirmation"


def test_formal_repeat_plan_rejects_third_seed() -> None:
    with pytest.raises(ValueError, match="formal_repeat_runs_must_be_one_or_two"):
        build_training_repeat_plan(
            trader_type="trend",
            mode="formal",
            base_seed=7,
            metadata={"formal_repeat_runs": 3},
            repeat_group_id="batch:trend:formal",
        )


def test_relative_cross_seed_prior_preserves_repeat_total(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "trader_type": "trend",
                    "as_of_date": "2026-08-14",
                    "seed": 7,
                    "repeat_group_id": "batch:trend:formal",
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "candidate_snapshot_path": "runtime_data/candidate_history/2026-08-14.json",
                    "candidate_snapshot_as_of_date": "2026-08-14",
                }
            }
        ),
        encoding="utf-8",
    )

    prior = build_relative_cross_seed_prior(
        result={
            "run_id": "prior-run",
            "artifact_id": "prior-artifact",
            "trader_type": "trend",
            "manifest_path": str(manifest_path),
            "promotion_decision": {
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {"status": "ready", "winner": "challenger"},
            },
        },
        manifest=json.loads(manifest_path.read_text(encoding="utf-8")),
    )

    identity = _require_object(prior["identity"])
    assert identity["repeat_total"] == 2


def test_repeat_summary_counts_only_registry_committed_promotion() -> None:
    summary = summarize_training_repeat_results(
        repeat_plan=[{"repeat_index": 2}],
        repeat_results=[
            {
                "repeat_index": 2,
                "result": {
                    "success": True,
                    "registry_write_applied": False,
                    "promotion_decision": {"decision": "promote"},
                },
            }
        ],
    )

    assert summary["successful_runs"] == 1
    assert summary["promoted_runs"] == 0


def test_diagnostic_formal_repeat_plan_never_enables_registry_write() -> None:
    plan = build_training_repeat_plan(
        trader_type="opportunistic",
        mode="formal",
        base_seed=7,
        metadata={
            "formal_repeat_runs": 2,
            "training_release_lane": "research_only",
            "diagnostic_only": True,
            "research_only": True,
        },
        repeat_group_id="batch:opportunistic:formal",
    )

    first = _require_object(plan[0]["extra_metadata"])
    second = _require_object(plan[1]["extra_metadata"])
    assert first["registry_write_enabled"] is False
    assert second["registry_write_enabled"] is False
    assert second["registry_write_disabled_reason"] == (
        "diagnostic_or_research_schedule_forbids_registry_write"
    )


def test_build_repeat_candidate_report_from_training_result_reads_compare_fields() -> None:
    result = {
        "artifact_id": "artifact_1",
        "manifest_path": "/tmp/manifest_1.json",
        "promotion_decision": {
            "challenger_compare_score": 0.42,
        },
        "metrics": {
            "compare": {
                "challenger_summary": {
                    "quality_gate_passed": True,
                    "evidence_gate_passed": True,
                    "profitability_mean": 0.12,
                    "profitability_after_fee": 0.09,
                    "max_drawdown_mean": -0.08,
                }
            }
        },
    }

    out = build_repeat_candidate_report_from_training_result(trader_type="stable", result=result)

    assert out["artifact_id"] == "artifact_1"
    assert out["manifest_path"] == "/tmp/manifest_1.json"
    assert out["quality_gate_passed"] is True
    assert out["evidence_gate_passed"] is True
    assert out["compare_score"] == 0.42
    assert _require_object(out["metrics"])["profitability_after_fee"] == 0.09


def test_build_repeat_candidate_report_uses_top_level_evidence_gate() -> None:
    result = {
        "artifact_id": "artifact_1",
        "manifest_path": "/tmp/manifest_1.json",
        "evidence_gate": {"passed": True},
        "metrics": {
            "compare": {
                "challenger_summary": {
                    "quality_gate_passed": True,
                }
            }
        },
    }

    out = build_repeat_candidate_report_from_training_result(trader_type="stable", result=result)

    assert out["quality_gate_passed"] is True
    assert out["evidence_gate_passed"] is True


def test_build_repeat_candidate_report_from_training_result_rehydrates_manifest_compare_fields(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "run_manifest",
                "trader_type": "stable",
                "stages": {"artifact": {"artifact_id": "artifact_manifest"}},
                "metrics": {
                    "evidence_gate": {"passed": True},
                },
                "metadata": {
                    "compare_summary": {
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                        "profitability_mean": 0.14,
                        "profitability_after_fee": 0.11,
                        "max_drawdown_mean": -0.07,
                    },
                    "promotion_decision": {
                        "challenger_compare_score": 0.51,
                        "decision": "promote",
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = build_repeat_candidate_report_from_training_result(
        trader_type="stable",
        result={
            "manifest_path": str(manifest_path),
            "success": False,
            "error": "stale_error",
        },
    )

    assert out["run_id"] == "run_manifest"
    assert out["artifact_id"] == "artifact_manifest"
    assert out["quality_gate_passed"] is True
    assert out["evidence_gate_passed"] is True
    assert out["compare_score"] == 0.51
    assert _require_object(out["metrics"])["profitability_after_fee"] == 0.11


def test_merge_best_repeat_candidate_reports_prefers_higher_score() -> None:
    current = {
        "stable": {
            "artifact_id": "artifact_old",
            "manifest_path": "/tmp/old.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.31,
            "metrics": {"profitability_after_fee": 0.05, "profitability_mean": 0.08, "max_drawdown_mean": -0.10},
        }
    }
    candidate = {
        "stable": {
            "artifact_id": "artifact_new",
            "manifest_path": "/tmp/new.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.47,
            "metrics": {"profitability_after_fee": 0.07, "profitability_mean": 0.10, "max_drawdown_mean": -0.09},
        }
    }

    merged = merge_best_repeat_candidate_reports(current_best=current, candidate_reports=candidate)

    assert merged["stable"]["artifact_id"] == "artifact_new"
    assert merged["stable"]["continue_source_label"] == "repeat_best_so_far"


def test_merge_best_repeat_candidate_reports_ignores_failed_candidate() -> None:
    current = {
        "trend": {
            "artifact_id": "artifact_good",
            "manifest_path": "/tmp/good.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.12,
            "metrics": {"profitability_after_fee": 0.03, "profitability_mean": 0.04, "max_drawdown_mean": -0.08},
        }
    }
    candidate = {
        "trend": {
            "artifact_id": "artifact_failed",
            "manifest_path": "/tmp/failed.json",
            "quality_gate_passed": False,
            "evidence_gate_passed": True,
            "compare_score": 0.99,
            "metrics": {"profitability_after_fee": 0.20, "profitability_mean": 0.21, "max_drawdown_mean": -0.04},
        }
    }

    merged = merge_best_repeat_candidate_reports(current_best=current, candidate_reports=candidate)

    assert merged["trend"]["artifact_id"] == "artifact_good"


def test_build_continue_overrides_from_candidate_reports_reads_artifact_and_manifest() -> None:
    overrides = build_continue_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "artifact_id": "artifact_trend",
                "manifest_path": "/tmp/trend.json",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "continue_source_label": "formal_repeat_best_so_far",
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides["trend"]["force_continue_artifact_id"] == "artifact_trend"
    assert overrides["trend"]["force_continue_manifest_path"] == "/tmp/trend.json"
    assert overrides["trend"]["force_continue_source"] == "formal_repeat_best_so_far"
    assert overrides["trend"]["repeat_selection_mode"] == "same_pool"
    assert overrides["trend"]["selection_reuse_run_id"] == "rl_trend_repeat_1"
    assert overrides["trend"]["selection_reuse_required"] is True


def test_build_continue_overrides_from_candidate_reports_requires_quality_and_evidence_gates() -> None:
    overrides = build_continue_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "artifact_id": "artifact_trend",
                "manifest_path": "/tmp/trend.json",
                "quality_gate_passed": False,
                "evidence_gate_passed": True,
                "continue_source_label": "formal_repeat_best_so_far",
            },
            "stable": {
                "run_id": "rl_stable_repeat_1",
                "artifact_id": "artifact_stable",
                "manifest_path": "/tmp/stable.json",
                "quality_gate_passed": True,
                "evidence_gate_passed": False,
                "continue_source_label": "formal_repeat_best_so_far",
            },
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides == {}


def test_build_repeat_selection_reuse_overrides_keeps_pool_but_never_model_weights() -> None:
    overrides = build_repeat_selection_reuse_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "artifact_id": "challenger_artifact_must_not_propagate",
                "manifest_path": "/tmp/challenger.json",
                "selection_artifact_path": "/tmp/fixed_selection.json",
                "selection_reuse_run_id": "rl_selection_source",
                "quality_gate_passed": False,
                "evidence_gate_passed": False,
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides["trend"]["selection_artifact_path"] == "/tmp/fixed_selection.json"
    assert overrides["trend"]["selection_reuse_run_id"] == "rl_selection_source"
    assert overrides["trend"]["selection_reuse_required"] is True
    assert "force_continue_artifact_id" not in overrides["trend"]
    assert "force_continue_manifest_path" not in overrides["trend"]
    assert "force_continue_source" not in overrides["trend"]


def test_build_repeat_selection_reuse_overrides_uses_first_repeat_as_lineage_when_missing() -> None:
    overrides = build_repeat_selection_reuse_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "selection_artifact_path": "/tmp/fixed_selection.json",
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides["trend"]["selection_artifact_path"] == "/tmp/fixed_selection.json"
    assert overrides["trend"]["selection_reuse_run_id"] == "rl_trend_repeat_1"


def test_build_repeat_search_reuse_diagnostics_flags_duplicate_signature() -> None:
    signature = build_repeat_search_signature(
        repeat_seed=42,
        continue_overrides={
            "explorer": {
                "force_continue_artifact_id": "artifact_a",
                "selection_reuse_run_id": "rl_explorer_repeat_1",
            }
        },
        repeat_selection_mode="same_pool",
    )
    out = build_repeat_search_reuse_diagnostics(
        repeat_reports=[
            {"repeat_index": 1, "seed": 42, "search_signature": signature},
            {"repeat_index": 2, "seed": 42, "search_signature": signature},
        ]
    )

    assert out["status"] == "warning"
    assert out["duplicate_signature_count"] == 1
    duplicate_signatures = _require_object_rows(out["duplicate_signatures"])
    assert duplicate_signatures[0]["first_seen_repeat_index"] == 1
    assert duplicate_signatures[0]["repeated_repeat_index"] == 2


def test_build_repeat_search_signature_tracks_selection_mode_and_reuse_run_id() -> None:
    out = build_repeat_search_signature(
        repeat_seed=43,
        continue_overrides={
            "stable": {
                "force_continue_artifact_id": "artifact_stable",
                "selection_reuse_run_id": "rl_stable_repeat_1",
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert out["repeat_seed"] == 43
    assert out["repeat_selection_mode"] == "same_pool"
    assert out["selection_reuse_run_ids"] == {"stable": "rl_stable_repeat_1"}


def test_resolve_training_repeat_selection_mode_marks_single_repeat_same_pool_when_reuse_is_explicit() -> None:
    out = resolve_training_repeat_selection_mode(
        metadata={
            "formal_repeat_selection_mode": "same_pool",
            "selection_reuse_run_id": "rl_trend_baseline_001",
        },
        mode="formal",
        repeat_index=1,
    )

    assert out == "same_pool"


def test_resolve_canonical_repeat_result_prefers_best_repeat_run_id() -> None:
    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"},
            "repeat_summary": {"best_repeat_run_id": "run_best"},
            "repeat_results": [
                {"repeat_index": 1, "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"}},
                {"repeat_index": 2, "result": {"run_id": "run_best", "manifest_path": "/tmp/best.json"}},
            ],
        }
    )

    assert out["run_id"] == "run_best"
    assert out["manifest_path"] == "/tmp/best.json"


def test_resolve_canonical_repeat_result_prefers_atomic_cross_seed_final() -> None:
    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_seed_1"},
            "repeat_summary": {"best_repeat_run_id": "run_seed_1"},
            "repeat_results": [
                {
                    "repeat_index": 1,
                    "result": {
                        "run_id": "run_seed_1",
                        "promotion_decision": {
                            "cross_seed_confirmation_required": True,
                            "cross_seed_promotion_final": False,
                        },
                    },
                },
                {
                    "repeat_index": 2,
                    "result": {
                        "run_id": "run_seed_2",
                        "promotion_decision": {
                            "decision": "keep_incumbent",
                            "reason": "policy_raw_challenger_not_winner",
                            "cross_seed_confirmation_required": True,
                            "cross_seed_promotion_final": True,
                        },
                    },
                },
            ],
        }
    )

    assert out["run_id"] == "run_seed_2"
    assert out["promotion_decision"]["reason"] == "policy_raw_challenger_not_winner"


def test_resolve_canonical_repeat_result_falls_back_to_result_when_best_missing() -> None:
    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"},
            "repeat_summary": {"best_repeat_run_id": "run_missing"},
            "repeat_results": [
                {"repeat_index": 1, "result": {"run_id": "run_other", "manifest_path": "/tmp/other.json"}},
            ],
        }
    )

    assert out["run_id"] == "run_primary"
    assert out["manifest_path"] == "/tmp/primary.json"


def test_resolve_canonical_repeat_result_rehydrates_best_repeat_from_manifest(tmp_path: Path) -> None:
    best_manifest_path = tmp_path / "best_manifest.json"
    best_manifest_path.write_text(
        json.dumps(
            {
                "run_id": "run_best",
                "trader_type": "trend",
                "stages": {"artifact": {"artifact_id": "artifact_best"}},
                "metrics": {
                    "evidence_gate": {"passed": True},
                },
                "metadata": {
                    "registry_write_applied": False,
                    "registry_write_skip_reason": "policy_raw_challenger_not_winner",
                    "compare_summary": {
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                        "profitability_after_fee": 0.13,
                    },
                    "promotion_decision": {
                        "decision": "promote",
                        "challenger_compare_score": 0.63,
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"},
            "repeat_summary": {"best_repeat_run_id": "run_best"},
            "repeat_results": [
                {
                    "repeat_index": 1,
                    "result": {
                        "run_id": "run_best",
                        "manifest_path": str(best_manifest_path),
                        "success": False,
                        "error": "stale_error",
                    },
                }
            ],
        }
    )

    assert out["run_id"] == "run_best"
    assert out["artifact_id"] == "artifact_best"
    assert _require_object(out["promotion_decision"])["decision"] == "promote"
    assert _require_object(out["evidence_gate"])["passed"] is True
    assert out["registry_write_applied"] is False
    assert out["registry_write_skip_reason"] == "policy_raw_challenger_not_winner"
