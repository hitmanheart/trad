"""
File path: tests/tools/test_replay_model_gate_v3.py
File name: test_replay_model_gate_v3.py
File purpose: Verify replay_model_gate_v3 reuses manifest trader_type when older compare summaries omit it.
"""

from __future__ import annotations

from pathlib import Path

from tests.fixtures.common import write_json_test_file
from tools.replay_model_gate_v3 import (
    _build_incumbent_candidate,
    _build_relative_cross_seed_context,
    replay_manifest,
)


def test_build_incumbent_candidate_prefers_paired_formal_sidecar(tmp_path: Path) -> None:
    manifest_path = tmp_path / "run" / "manifest.json"
    sidecar_path = manifest_path.parent / "formal_reference_eval" / "formal_reference_eval_result.json"
    write_json_test_file(manifest_path, {})
    write_json_test_file(
        sidecar_path,
        {
            "incumbent_compare_candidate": {
                "artifact_id": "formal-incumbent",
                "summary": {"rolling_20d_profitability_after_fee_p50": 0.001},
            }
        },
    )

    candidate = _build_incumbent_candidate(
        {"incumbent_candidate": {"artifact_id": "training-side", "summary": {"marker": "stale"}}},
        {},
        manifest_path=manifest_path,
    )

    assert candidate == {
        "artifact_id": "formal-incumbent",
        "summary": {"rolling_20d_profitability_after_fee_p50": 0.001},
    }


def test_build_relative_cross_seed_context_restores_manifest_repeat_identity() -> None:
    context = _build_relative_cross_seed_context(
        metadata={
            "trader_type": "stable",
            "schedule_mode": "formal",
            "as_of_date": "2026-07-30",
            "seed": 15403,
            "repeat_group_id": "batch:stable:formal",
            "repeat_index": 2,
            "candidate_snapshot_path": "runtime_data/candidates.json",
            "candidate_snapshot_as_of_date": "2026-07-30",
            "formal_repeat_confirmation_required": True,
            "formal_repeat_promotion_final": True,
            "relative_cross_seed_prior": {"provenance": "batch_formal_repeat_result_v1"},
        },
        promotion_decision={"incumbent_artifact_id": "stable-incumbent"},
        trader_type="stable",
    )

    assert context["confirmation_required"] is True
    assert context["promotion_final"] is True
    assert context["prior"] == {"provenance": "batch_formal_repeat_result_v1"}
    assert context["current"] == {
        "trader_type": "stable",
        "schedule_mode": "formal",
        "as_of_date": "2026-07-30",
        "seed": 15403,
        "repeat_group_id": "batch:stable:formal",
        "repeat_index": 2,
        "candidate_snapshot_path": "runtime_data/candidates.json",
        "candidate_snapshot_as_of_date": "2026-07-30",
        "incumbent_artifact_id": "stable-incumbent",
    }


def test_replay_manifest_falls_back_to_manifest_trader_type_for_gate_profile(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest = {
        "run_id": "demo_run",
        "trader_type": "stable",
        "metadata": {
            "compare_config_effective": {
                "max_drawdown_degrade_tolerance": 0.03,
                "turnover_cost_degrade_tolerance": 0.003,
            },
            "optimization_context": {
                "training_release_lane": "periodic_scratch_challenger",
                "scratch_challenger_cycle_id": "demo_cycle",
            },
        },
        "metrics": {
            "compare": {
                "promotion_decision": {
                    "decision": "keep_incumbent",
                    "promoted": False,
                    "reason": "legacy_keep",
                    "challenger_artifact_id": "artifact_new",
                    "incumbent_artifact_id": "artifact_old",
                    "challenger_compare_summary": {
                        "status": "ready",
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                        "profitability_after_fee": 0.12,
                        "recent_profitability_after_fee": 0.06,
                        "max_drawdown_mean": -0.11,
                        "risk_adjusted_return_mean": 0.82,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0015,
                        "trader_window_eval_summaries": {
                            "window_20d": {
                                "profitability_after_fee": 0.12,
                                "max_drawdown_mean": -0.11,
                                "risk_adjusted_return_mean": 0.82,
                                "win_rate_mean": 0.58,
                                "turnover_cost_ratio": 0.0015,
                            },
                            "window_10d": {
                                "profitability_after_fee": 0.09,
                                "max_drawdown_mean": -0.10,
                                "risk_adjusted_return_mean": 0.75,
                                "win_rate_mean": 0.56,
                                "turnover_cost_ratio": 0.0014,
                            },
                            "window_60d": {
                                "profitability_after_fee": 0.15,
                                "max_drawdown_mean": -0.12,
                                "risk_adjusted_return_mean": 0.88,
                                "win_rate_mean": 0.60,
                                "turnover_cost_ratio": 0.0016,
                            },
                        },
                    },
                    "incumbent_compare_summary": {
                        "trader_type": "stable",
                        "status": "ready",
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                        "profitability_after_fee": 0.08,
                        "recent_profitability_after_fee": 0.05,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.74,
                        "win_rate_mean": 0.56,
                        "turnover_cost_ratio": 0.0014,
                        "trader_window_eval_summaries": {
                            "window_20d": {
                                "profitability_after_fee": 0.08,
                                "max_drawdown_mean": -0.10,
                                "risk_adjusted_return_mean": 0.74,
                                "win_rate_mean": 0.56,
                                "turnover_cost_ratio": 0.0014,
                            },
                            "window_10d": {
                                "profitability_after_fee": 0.07,
                                "max_drawdown_mean": -0.09,
                                "risk_adjusted_return_mean": 0.70,
                                "win_rate_mean": 0.55,
                                "turnover_cost_ratio": 0.0013,
                            },
                            "window_60d": {
                                "profitability_after_fee": 0.10,
                                "max_drawdown_mean": -0.11,
                                "risk_adjusted_return_mean": 0.79,
                                "win_rate_mean": 0.57,
                                "turnover_cost_ratio": 0.0015,
                            },
                        },
                    },
                    "challenger_compare_score": 72.0,
                    "incumbent_compare_score": 68.0,
                    "compare_score_formula": {},
                    "rollback_ready": True,
                    "release_gate_mode": "unified_champion_replace_gate_v1",
                    "model_gate_version": "rl_model_gate_v2",
                    "model_gate_passed": False,
                }
            }
        },
    }
    write_json_test_file(manifest_path, manifest)

    row = replay_manifest(manifest_path)

    assert row["trader_type"] == "stable"
    assert row["release_gate_version"] == "rl_model_gate_v2"
    assert row["new"]["model_gate_profile_id"] == "stable_model_gate_v2"
    thresholds = row["new_model_gate_breakdown"]["thresholds"]
    assert thresholds["score_delta_min"] == 0.5
