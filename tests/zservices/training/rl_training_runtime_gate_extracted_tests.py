"""
文件路径：tests/zservices/training/rl_training_runtime_gate_extracted_tests.py
文件名：rl_training_runtime_gate_extracted_tests.py
文件职责：承接 RL training runtime 中首批 training release gate / model gate 合同测试，降低主测试文件体积。
"""

from __future__ import annotations

import pytest

# ruff: noqa: F403,F405
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
)
from tests.zservices.rl_training_runtime_test_support import *
from tests.zservices.training import test_rl_training_runtime as main_tests
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS
from zservices.training.rl_training_runtime_promotion import _resolve_model_gate_profile

_apply_training_model_gate = main_tests._apply_training_model_gate
_apply_training_release_gate = main_tests._apply_training_release_gate
_build_model_gate_metric_breakdown = main_tests._build_model_gate_metric_breakdown
_evaluate_promotion_decision = main_tests._evaluate_promotion_decision


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def _policy_raw_compare(
    *,
    account_seed_content_digest: str = "paired-account-v1",
    selector_snapshot_content_digest: str = "selector-v1",
) -> dict[str, object]:
    return {
        "status": "ready",
        "winner": "challenger",
        "promotion_metric_scope": "post_training_oos",
        "evaluation_target_source": "policy_raw_seat_local",
        "incumbent_artifact_id": "incumbent-artifact",
        "compare_window_start": "2026-06-11",
        "compare_window_end": "2026-07-16",
        "account_seed_content_digest": account_seed_content_digest,
        "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "selector_snapshot_content_digest": selector_snapshot_content_digest,
        "rolling_research_account_evidence": {
            "status": "ok",
            "semantics_version": "account_epoch_events_continuous_t1_v1",
            "effective_execution_day_count": 25,
            "continuity_contract_digest": "continuous-account-contract-v1",
        },
    }


def _relative_consensus_summary(*, total_return: float, rolling20: float, max_drawdown: float) -> dict[str, object]:
    return {
        "trader_type": "trend",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "effective_25d_evidence_status": "ok",
        "effective_25d_evidence": {"plan_coverage_ratio": 1.0},
        "profitability_after_fee": total_return,
        "recent_profitability_after_fee": total_return,
        "rolling_20d_profitability_after_fee_p50": rolling20,
        "max_drawdown_mean": max_drawdown,
        "risk_adjusted_return_mean": -0.5,
        "win_rate_mean": 0.45,
        "turnover_cost_ratio": 0.001,
        "policy_raw_compare": _policy_raw_compare(),
        "formal_reference_eval": {
            "status": "executed",
            "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
            "account_snapshot_root": "",
        },
        "diagnostics_state": {"window_start": "2026-06-11", "window_end": "2026-07-16"},
    }


def _relative_consensus_context(
    *,
    prior_seed: int = 101,
    current_seed: int = 102,
    account_snapshot_root: str = "/tmp/paired-account",
    account_seed_content_digest: str = "paired-account-v1",
) -> dict[str, object]:
    prior = _relative_consensus_summary(total_return=-0.04, rolling20=-0.03, max_drawdown=-0.10)
    prior["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "account_snapshot_root": account_snapshot_root,
        "account_seed_content_digest": account_seed_content_digest,
        "selector_snapshot_content_digest": "selector-v1",
    }
    return {
        "prior": {
            "provenance": "batch_policy_raw_repeat_result_v2",
            "run_id": "prior-run",
            "artifact_id": "prior-artifact",
            "identity": {
                "trader_type": "trend",
                "as_of_date": "2026-07-16",
                "seed": prior_seed,
                "repeat_group_id": "batch:trend:formal",
                "repeat_index": 1,
                "repeat_total": 2,
                "candidate_snapshot_path": "runtime_data/candidate_history/2026-07-16_candidate_symbols_by_trader.json",
                "candidate_snapshot_as_of_date": "2026-07-16",
                "incumbent_artifact_id": "incumbent-artifact",
            },
            "challenger_compare_summary": prior,
            "policy_raw_compare": _policy_raw_compare(
                account_seed_content_digest=account_seed_content_digest,
            ),
            "promotion_decision": {
                "incumbent_compare_summary": _relative_consensus_summary(
                    total_return=-0.05,
                    rolling20=-0.05,
                    max_drawdown=-0.09,
                ),
                "model_gate_metric_breakdown": {
                    "hard_failures": [],
                    "max_drawdown_gate": {"passed": True},
                },
            },
        },
        "current": {
            "trader_type": "trend",
            "schedule_mode": "formal",
            "as_of_date": "2026-07-16",
            "seed": current_seed,
            "repeat_group_id": "batch:trend:formal",
            "repeat_index": 2,
            "repeat_total": 2,
            "candidate_snapshot_path": "runtime_data/candidate_history/2026-07-16_candidate_symbols_by_trader.json",
            "candidate_snapshot_as_of_date": "2026-07-16",
            "incumbent_artifact_id": "incumbent-artifact",
        },
    }


def test_model_gate_allows_two_seed_formal_relative_consensus_when_absolute_score_is_low() -> None:
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    challenger["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "account_snapshot_root": "/tmp/current-run-copy",
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
    }
    incumbent = _relative_consensus_summary(total_return=-0.05, rolling20=-0.05, max_drawdown=-0.09)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context={
            **_relative_consensus_context(),
            "confirmation_required": True,
            "promotion_final": True,
        },
    )

    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "policy_raw_cross_seed_consensus_passed"
    consensus = ((decision.get("model_gate_metric_breakdown") or {}).get("relative_cross_seed_consensus") or {})
    assert list(consensus.get("reasons") or []) == []
    assert bool(consensus.get("passed")) is True


def test_model_gate_ignores_formal_overlap_and_failures_when_policy_raw_consensus_passes() -> None:
    challenger = _relative_consensus_summary(total_return=0.011, rolling20=0.007, max_drawdown=-0.002)
    incumbent = _relative_consensus_summary(total_return=0.004, rolling20=0.001, max_drawdown=-0.005)
    overlap_fairness = {
        "temporal_oos_status": "research_current_overlap",
        "can_be_used_for_replace_decision": False,
    }
    challenger.update({"status": "degraded", "quality_gate_passed": False, "evidence_gate_passed": False})
    challenger["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
        "fairness_window_qualification": overlap_fairness,
    }
    context = _relative_consensus_context()
    prior = _require_mapping(context["prior"])
    prior_summary = _require_mapping(prior["challenger_compare_summary"])
    prior_summary.update(
        {
            "status": "degraded",
            "quality_gate_passed": False,
            "evidence_gate_passed": False,
            "profitability_after_fee": 0.005,
            "recent_profitability_after_fee": 0.005,
            "rolling_20d_profitability_after_fee_p50": 0.003,
        }
    )
    prior_summary["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
        "fairness_window_qualification": overlap_fairness,
    }
    prior_decision = _require_mapping(prior["promotion_decision"])
    prior_decision.pop("incumbent_compare_summary")
    prior_decision["model_gate_metric_breakdown"] = {
        "hard_failures": [
            "challenger_compare_summary_not_ready",
            "challenger_quality_gate_failed",
            "challenger_evidence_gate_failed",
        ],
        "max_drawdown_gate": {"passed": True},
    }
    prior["challenger_compare_summary"] = prior_summary
    prior["promotion_decision"] = prior_decision
    context["prior"] = prior
    context.update({"confirmation_required": True, "promotion_final": True})

    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "challenger_compare_summary_not_ready"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="research_only",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=context,
    )

    assert bool(decision.get("promoted")) is True
    consensus = _require_mapping(
        _require_mapping(decision["model_gate_metric_breakdown"])["relative_cross_seed_consensus"]
    )
    assert list(consensus.get("reasons") or []) == []
    assert bool(consensus.get("passed")) is True
    assert str(consensus.get("reason") or "") == "policy_raw_cross_seed_consensus_passed"
    assert consensus.get("formal_profitability_authority") is False


def test_model_gate_does_not_let_cross_seed_consensus_bypass_drawdown_safety_failure() -> None:
    challenger = _relative_consensus_summary(total_return=0.12, rolling20=0.10, max_drawdown=-0.30)
    incumbent = _relative_consensus_summary(total_return=0.04, rolling20=0.03, max_drawdown=-0.05)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="formal_challenger",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context={
            **_relative_consensus_context(),
            "confirmation_required": True,
            "promotion_final": True,
        },
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "max_drawdown_compensation_requirements_not_met"
    breakdown = _require_mapping(decision["model_gate_metric_breakdown"])
    assert bool(breakdown.get("cross_seed_safety_passed")) is False
    assert "max_drawdown_compensation_requirements_not_met" in list(
        breakdown.get("cross_seed_safety_failures") or []
    )


def test_model_gate_blocks_first_formal_repeat_even_when_its_single_seed_score_is_strong() -> None:
    challenger = _relative_consensus_summary(total_return=0.24, rolling20=0.21, max_drawdown=-0.08)
    incumbent = _relative_consensus_summary(total_return=0.02, rolling20=0.01, max_drawdown=-0.10)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "promote", "promoted": True, "reason": "challenger_outperforms_incumbent"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": False,
            "current": {
                "trader_type": "trend",
                "schedule_mode": "formal",
                "repeat_index": 1,
                "incumbent_artifact_id": "incumbent-artifact",
            },
        },
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "policy_raw_repeat_cross_seed_consensus_required"


def test_model_gate_rejects_relative_consensus_when_paired_account_snapshot_differs() -> None:
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    challenger["policy_raw_compare"] = _policy_raw_compare(
        account_seed_content_digest="different-account-v2",
    )
    incumbent = _relative_consensus_summary(total_return=-0.05, rolling20=-0.05, max_drawdown=-0.09)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=_relative_consensus_context(),
    )

    consensus = ((decision.get("model_gate_metric_breakdown") or {}).get("relative_cross_seed_consensus") or {})
    assert "policy_raw_cross_seed_account_seed_content_digest_mismatch" in list(
        consensus.get("reasons") or []
    )


def test_model_gate_rejects_relative_consensus_when_repeat_seed_is_not_independent() -> None:
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    challenger["formal_reference_eval"] = {
        "status": "executed",
        "account_snapshot_root": "/tmp/paired-account",
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
    }
    incumbent = _relative_consensus_summary(total_return=-0.05, rolling20=-0.05, max_drawdown=-0.09)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=_relative_consensus_context(prior_seed=101, current_seed=101),
    )

    assert bool(decision.get("promoted")) is False
    consensus = ((decision.get("model_gate_metric_breakdown") or {}).get("relative_cross_seed_consensus") or {})
    assert "repeat_seed_not_independent" in list(consensus.get("reasons") or [])


def test_apply_training_release_gate_keeps_normal_formal_training_unchanged() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={"decision": "promote", "promoted": True, "reason": "challenger_outperforms_incumbent"},
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.22,
            "recent_profitability_after_fee": 0.06,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 1.10,
            "win_rate_mean": 0.60,
            "turnover_cost_ratio": 0.001,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.36,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 1.10,
                    "win_rate_mean": 0.60,
                    "turnover_cost_ratio": 0.001,
                },
                "window_60d": {"profitability_after_fee": 0.24},
            },
            "offline_eval_window_average_return_20d": 0.36,
        },
        incumbent_candidate=None,
        compare_cfg={},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert str(decision.get("decision") or "") == "promote_initial_incumbent"
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert "legacy_release_gate" not in decision
    assert "legacy_compare_promoted" not in decision


def test_apply_training_release_gate_blocks_formal_candidate_when_score_delta_too_small() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.10,
            "recent_profitability_after_fee": 0.031,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.40,
            "win_rate_mean": 0.55,
            "turnover_cost_ratio": 0.0020,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.08},
                "window_20d": {
                    "profitability_after_fee": 0.10,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.40,
                    "win_rate_mean": 0.55,
                    "turnover_cost_ratio": 0.0020,
                },
                "window_60d": {"profitability_after_fee": 0.11},
            },
            "offline_eval_window_average_return_20d": 0.10,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.09,
                "recent_profitability_after_fee": 0.030,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.40,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0020,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.09,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.40,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0020,
                    },
                    "window_60d": {"profitability_after_fee": 0.10},
                },
                "offline_eval_window_average_return_20d": 0.09,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "model_gate_score_below_threshold"
    assert "legacy_release_gate" not in decision
    assert "legacy_compare_promoted" not in decision


def test_apply_training_release_gate_uses_stable_profile_when_trader_type_stable() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.586445697226296,
            "recent_profitability_after_fee": 0.000490739065638443,
            "max_drawdown_mean": -0.19304086405140825,
            "risk_adjusted_return_mean": 1.4756630918751708,
            "win_rate_mean": 0.5055080062230904,
            "turnover_cost_ratio": 0.0008561848685877058,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.44},
                "window_20d": {
                    "profitability_after_fee": 0.52,
                    "max_drawdown_mean": -0.18,
                    "risk_adjusted_return_mean": 1.48,
                    "win_rate_mean": 0.51,
                    "turnover_cost_ratio": 0.00086,
                },
                "window_60d": {"profitability_after_fee": 0.57},
            },
            "offline_eval_window_average_return_20d": 0.52,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.4656606243258759,
                "recent_profitability_after_fee": 0.13280192720791417,
                "max_drawdown_mean": -0.20176346248829718,
                "risk_adjusted_return_mean": 1.231583464788364,
                "win_rate_mean": 0.4903798271534806,
                "turnover_cost_ratio": 0.0008598829526767394,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.34},
                    "window_20d": {
                        "profitability_after_fee": 0.41,
                        "max_drawdown_mean": -0.19,
                        "risk_adjusted_return_mean": 1.23,
                        "win_rate_mean": 0.49,
                        "turnover_cost_ratio": 0.00086,
                    },
                    "window_60d": {"profitability_after_fee": 0.47},
                },
                "offline_eval_window_average_return_20d": 0.41,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert "legacy_release_gate" not in decision


def test_resolve_model_gate_profile_distinguishes_all_four_traders() -> None:
    expected = {
        "stable": "stable_model_gate_v1",
        "trend": "trend_model_gate_v1",
        "opportunistic": "opportunistic_model_gate_v1",
        "explorer": "explorer_model_gate_v1",
    }

    for trader_type, profile_id in expected.items():
        profile = _resolve_model_gate_profile(
            challenger_summary={"trader_type": trader_type},
            release_gate_version="rl_model_gate_v1",
        )
        assert str(profile.get("profile_id") or "") == profile_id
        assert str(profile.get("trader_type") or "") == trader_type
        assert str(profile.get("version") or "") == "rl_model_gate_v1"


def test_resolve_model_gate_profile_defaults_to_v2_for_formal_lane_versions() -> None:
    expected = {
        "stable": ("stable_model_gate_v2", 0.5, "band_20d", "band_10d", "band_5d"),
        "trend": ("trend_model_gate_v2", 0.5, "band_5d", "band_10d", "band_20d"),
        "opportunistic": ("opportunistic_model_gate_v2", 0.75, "band_10d", "band_5d", "band_20d"),
        "explorer": ("explorer_model_gate_v2", 0.5, "band_20d", "band_10d", "band_60d"),
    }

    for trader_type, (profile_id, score_delta_min, primary_key, secondary_key, tertiary_key) in expected.items():
        profile = _require_mapping(
            _resolve_model_gate_profile(
                challenger_summary={"trader_type": trader_type},
                release_gate_version="unified_champion_replace_gate_v1",
            )
        )
        assert str(profile.get("profile_id") or "") == profile_id
        assert str(profile.get("trader_type") or "") == trader_type
        assert str(profile.get("version") or "") == "rl_model_gate_v2"
        window_keys = _require_mapping(profile["window_metric_keys"])
        assert window_keys.get("primary") == primary_key
        assert window_keys.get("secondary") == secondary_key
        assert window_keys.get("tertiary") == tertiary_key
        score_weights = _require_mapping(profile["score_weights"])
        assert score_weights["primary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert score_weights["secondary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert score_weights["tertiary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert _require_float(score_weights["long_horizon_profitability_after_fee"]) > 0.0
        assert _require_float(score_weights["recent_horizon_profitability_after_fee"]) > 0.0
        assert bool(profile.get("style_windows_advisory_only")) is True
        thresholds = _require_mapping(profile["thresholds"])
        assert thresholds["score_delta_min"] == pytest.approx(score_delta_min)


def test_apply_training_release_gate_promoted_uses_model_gate_not_legacy_release_gate() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "opportunistic",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.102,
            "recent_profitability_after_fee": 0.115,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.72,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0015,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.14},
                "window_10d": {
                    "profitability_after_fee": 0.15,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.72,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0015,
                },
                "window_20d": {"profitability_after_fee": 0.13},
            },
            "offline_eval_window_average_return_20d": 0.13,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "opportunistic",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.10,
                "recent_profitability_after_fee": 0.10,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.68,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0015,
                "trader_window_eval_summaries": {
                    "window_5d": {"profitability_after_fee": 0.10},
                    "window_10d": {
                        "profitability_after_fee": 0.10,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.68,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0015,
                    },
                    "window_20d": {"profitability_after_fee": 0.10},
                },
                "offline_eval_window_average_return_20d": 0.10,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is True
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("decision") or "") == "promote"
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    assert "legacy_release_gate" not in decision
    assert str(decision.get("model_gate_profile_id") or "") == "opportunistic_model_gate_v1"
    assert str(decision.get("business_advisory_level") or "") == "none"


def test_apply_training_release_gate_strips_legacy_release_gate_fields_from_upstream_decision() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
            "legacy_compare_promoted": True,
            "legacy_compare_reason": "legacy_compare_only",
            "legacy_release_gate": {"passed": True},
            "release_gate_passed": True,
            "release_gate_hard_passed": True,
            "release_gate_decision_reason": "unified_release_gate_passed",
            "release_gate_total_score": 88.0,
            "release_gate_score_delta": 6.0,
            "release_gate_metric_breakdown": {"thresholds": {"challenger_total_score_min": 60.0}},
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.18,
            "recent_profitability_after_fee": 0.04,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.95,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.12},
                "window_20d": {
                    "profitability_after_fee": 0.18,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.95,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.22},
            },
            "offline_eval_window_average_return_20d": 0.18,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.14,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.11,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0011,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.10},
                    "window_20d": {
                        "profitability_after_fee": 0.14,
                        "max_drawdown_mean": -0.11,
                        "risk_adjusted_return_mean": 0.80,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0011,
                    },
                    "window_60d": {"profitability_after_fee": 0.16},
                },
                "offline_eval_window_average_return_20d": 0.14,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    for legacy_key in (
        "legacy_compare_promoted",
        "legacy_compare_reason",
        "legacy_release_gate",
        "release_gate_passed",
        "release_gate_hard_passed",
        "release_gate_decision_reason",
        "release_gate_total_score",
        "release_gate_score_delta",
        "release_gate_metric_breakdown",
    ):
        assert legacy_key not in decision
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"


def test_apply_training_release_gate_v1_keeps_recent_profitability_as_advisory() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.32,
            "recent_profitability_after_fee": -0.12,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.85,
            "win_rate_mean": 0.56,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.24,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.85,
                    "win_rate_mean": 0.56,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.28},
            },
            "offline_eval_window_average_return_20d": 0.24,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "recent_profitability_after_fee": 0.02,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.09},
                    "window_20d": {
                        "profitability_after_fee": 0.18,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.80,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.20},
                },
                "offline_eval_window_average_return_20d": 0.18,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("business_advisory_level") or "") == "severe"
    assert "recent_window_headwind" in list(decision.get("business_advisory_reasons") or [])
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "recent_profitability_after_fee_delta_below_negative_floor" not in list(model_breakdown.get("hard_failures") or [])
    recent_metrics = ((decision.get("business_advisory_metrics") or {}).get("recent_window_metrics") or {})
    assert float(recent_metrics.get("recent_profitability_after_fee_delta") or 0.0) < -0.10


def test_apply_training_release_gate_v2_keeps_recent_profitability_as_advisory_only() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.34,
            "recent_profitability_after_fee": -0.12,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 1.10,
            "win_rate_mean": 0.60,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.36,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 1.10,
                    "win_rate_mean": 0.60,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.24},
            },
            "offline_eval_window_average_return_20d": 0.36,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "recent_profitability_after_fee": 0.02,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.09},
                    "window_20d": {
                        "profitability_after_fee": 0.18,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.80,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.14},
                },
                "offline_eval_window_average_return_20d": 0.18,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("model_gate_version") or "") == "rl_model_gate_v2"
    assert str(decision.get("model_gate_profile_id") or "") == "stable_model_gate_v2"
    assert str(decision.get("business_advisory_level") or "") == "severe"
    assert "recent_window_headwind" in list(decision.get("business_advisory_reasons") or [])
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "recent_profitability_after_fee_delta_below_negative_floor" not in list(model_breakdown.get("hard_failures") or [])
    recent_metrics = ((decision.get("business_advisory_metrics") or {}).get("recent_window_metrics") or {})
    assert float(recent_metrics.get("recent_profitability_after_fee_delta") or 0.0) < -0.10


def test_apply_training_release_gate_v2_keeps_win_rate_and_turnover_as_diagnostics_when_profit_is_worth_it() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.48,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 1.40,
            "win_rate_mean": 0.54,
            "turnover_cost_ratio": 0.0055,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 1.40,
                    "win_rate_mean": 0.54,
                    "turnover_cost_ratio": 0.0055,
                },
                "window_60d": {"profitability_after_fee": 0.34},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.05,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.95,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.16,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.95,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "win_rate_delta_below_floor" not in list(model_breakdown.get("hard_failures") or [])
    assert "turnover_cost_degraded_too_much" not in list(model_breakdown.get("hard_failures") or [])
    diagnostic_flags = list(model_breakdown.get("diagnostic_flags") or [])
    assert "win_rate_delta_below_floor" in diagnostic_flags
    assert "turnover_cost_degraded_too_much" in diagnostic_flags


def test_apply_training_release_gate_v2_blocks_negative_profitability_after_fee_delta() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.18,
            "recent_profitability_after_fee": 0.05,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.85,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0012,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.14},
                "window_20d": {
                    "profitability_after_fee": 0.22,
                    "max_drawdown_mean": -0.09,
                    "risk_adjusted_return_mean": 0.85,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0012,
                    "window_days": 20,
                },
                "window_60d": {"profitability_after_fee": 0.25},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.24,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.72,
                "win_rate_mean": 0.54,
                "turnover_cost_ratio": 0.0012,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.08,
                        "risk_adjusted_return_mean": 0.72,
                        "win_rate_mean": 0.54,
                        "turnover_cost_ratio": 0.0012,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is False
    hard_failures = list(((decision.get("model_gate_metric_breakdown") or {}).get("hard_failures")) or [])
    assert "profitability_after_fee_delta_negative" in hard_failures
    assert str(decision.get("model_gate_reason") or "") == "profitability_after_fee_delta_negative"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "fixed_window_profitability_after_fee_20d_delta_negative" not in list(model_breakdown.get("hard_failures") or [])
    interpret = model_breakdown.get("interpretability_metrics") or {}
    assert "fixed_window_profitability_after_fee_20d" not in interpret
    assert "legacy_compat_metrics" not in model_breakdown
    assert "avg_monthly_return_20d" not in interpret
    assert "eval_profitability_after_fee_20d_equivalent" not in interpret


def test_apply_training_release_gate_v2_drops_fixed_window_profitability_after_fee_20d_legacy_metrics() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "rolling_20d_profitability_after_fee_p50": 0.10,
            "profitability_after_fee": 0.30,
            "recent_profitability_after_fee": 0.05,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.85,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0012,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.14},
                "window_20d": {
                    "profitability_after_fee": 0.08,
                    "max_drawdown_mean": -0.09,
                    "risk_adjusted_return_mean": 0.85,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0012,
                    "window_days": 20,
                },
                "window_60d": {"profitability_after_fee": 0.25},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "rolling_20d_profitability_after_fee_p50": 0.08,
                "profitability_after_fee": 0.24,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.72,
                "win_rate_mean": 0.54,
                "turnover_cost_ratio": 0.0012,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.08,
                        "risk_adjusted_return_mean": 0.72,
                        "win_rate_mean": 0.54,
                        "turnover_cost_ratio": 0.0012,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "fixed_window_profitability_after_fee_20d_delta_negative" not in list(model_breakdown.get("hard_failures") or [])
    assert "fixed_window_profitability_after_fee_20d" not in (model_breakdown.get("deltas") or {})
    assert "legacy_compat_metrics" not in model_breakdown


def test_build_model_gate_metric_breakdown_v2_uses_after_fee_as_primary_profitability_anchor() -> None:
    breakdown, challenger_total, incumbent_total, gate_profile = _build_model_gate_metric_breakdown(
        challenger_summary={
            "trader_type": "trend",
            "profitability_after_fee": 0.028,
            "recent_profitability_after_fee": 0.10,
            "max_drawdown_mean": -0.12,
            "risk_adjusted_return_mean": 1.00,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.52},
                "window_10d": {"profitability_after_fee": 0.62},
                "window_20d": {"profitability_after_fee": 0.74},
                "window_60d": {"profitability_after_fee": 0.80},
            },
        },
        incumbent_summary={
            "trader_type": "trend",
            "profitability_after_fee": 0.020,
            "recent_profitability_after_fee": 0.09,
            "max_drawdown_mean": -0.12,
            "risk_adjusted_return_mean": 0.95,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.44},
                "window_10d": {"profitability_after_fee": 0.48},
                "window_20d": {"profitability_after_fee": 0.55},
                "window_60d": {"profitability_after_fee": 0.60},
            },
        },
        release_gate_version="unified_champion_replace_gate_v1",
    )

    primary_score = breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = breakdown.get("secondary_window_profitability_after_fee_score") or {}
    tertiary_score = breakdown.get("tertiary_window_profitability_after_fee_score") or {}
    long_score = breakdown.get("long_horizon_profitability_after_fee_score") or {}
    recent_score = breakdown.get("recent_horizon_profitability_after_fee_score") or {}
    assert gate_profile["profile_id"] == "trend_model_gate_v2"
    assert primary_score["score_range"] == {"min": -0.2, "max": 0.75}
    assert secondary_score["score_range"] == {"min": -0.2, "max": 0.65}
    assert tertiary_score["score_range"] == {"min": -0.2, "max": 0.85}
    assert primary_score["window_key"] == "band_5d"
    assert secondary_score["window_key"] == "band_10d"
    assert tertiary_score["window_key"] == "band_20d"
    assert float(primary_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert float(secondary_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert float(tertiary_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert str(long_score.get("challenger_source") or "") == "profitability_after_fee"
    assert str(recent_score.get("challenger_source") or "") == "recent_profitability_after_fee"
    assert float(recent_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert float(long_score["challenger_score"]) > float(long_score["incumbent_score"])
    assert float(recent_score["challenger_score"]) == pytest.approx(0.0)
    assert float(recent_score["incumbent_score"]) == pytest.approx(0.0)
    assert float(challenger_total) > float(incumbent_total)


def test_apply_training_release_gate_v2_allows_compensation_band_when_profit_offsets_drawdown() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "max_drawdown_degraded_too_much",
            "decision_reasons": ["max_drawdown_degraded_too_much"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.48,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.15,
            "risk_adjusted_return_mean": 1.30,
            "win_rate_mean": 0.62,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.15,
                    "risk_adjusted_return_mean": 1.30,
                    "win_rate_mean": 0.62,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.34},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.05,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.95,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.16,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.95,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    max_drawdown_gate = model_breakdown.get("max_drawdown_gate") or {}
    assert bool(max_drawdown_gate.get("in_compensation_band")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True
    assert float(max_drawdown_gate.get("degradation") or 0.0) == pytest.approx(0.05)
    observed = max_drawdown_gate.get("observed") or {}
    requirements = max_drawdown_gate.get("requirements") or {}
    assert float(observed.get("profit_per_drawdown") or 0.0) == pytest.approx(4.0)
    assert float(requirements.get("required_profit_per_drawdown") or 0.0) == pytest.approx(2.5)


def test_evaluate_promotion_decision_uses_same_drawdown_compensation_rule_as_model_gate() -> None:
    decision = _evaluate_promotion_decision(
        challenger_artifact_id="artifact_new",
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.48,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.15,
            "risk_adjusted_return_mean": 1.30,
            "win_rate_mean": 0.62,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.15,
                    "risk_adjusted_return_mean": 1.30,
                    "win_rate_mean": 0.62,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.34},
            },
            "offline_eval_window_average_return_20d": 0.28,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.05,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.95,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.16,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.95,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
                "offline_eval_window_average_return_20d": 0.16,
            },
        },
        compare_cfg={
            "weights": {
                "profitability": 1.0,
                "risk_adjusted_return": 0.0,
                "max_drawdown": 0.0,
                "win_rate": 0.0,
                "trade_win_rate": 0.0,
                "turnover_cost": 0.0,
            },
            "min_improvement_threshold": 0.0,
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    max_drawdown_gate = model_breakdown.get("max_drawdown_gate") or {}
    assert bool(max_drawdown_gate.get("passed")) is True
    assert bool(max_drawdown_gate.get("in_compensation_band")) is True
    assert float((max_drawdown_gate.get("observed") or {}).get("profit_per_drawdown") or 0.0) == pytest.approx(4.0)


def test_apply_training_release_gate_v2_blocks_when_profit_per_drawdown_not_worth_it_for_explorer() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "max_drawdown_degraded_too_much",
            "decision_reasons": ["max_drawdown_degraded_too_much"],
        },
        challenger_summary={
            "trader_type": "explorer",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.38,
            "recent_profitability_after_fee": 0.04,
            "max_drawdown_mean": -0.18,
            "risk_adjusted_return_mean": 0.62,
            "win_rate_mean": 0.56,
            "turnover_cost_ratio": 0.0015,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.10},
                "window_20d": {
                    "profitability_after_fee": 0.15,
                    "max_drawdown_mean": -0.13,
                    "risk_adjusted_return_mean": 0.62,
                    "win_rate_mean": 0.56,
                    "turnover_cost_ratio": 0.0015,
                },
                "window_60d": {"profitability_after_fee": 0.17},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "explorer",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.26,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.60,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0015,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.11,
                        "max_drawdown_mean": -0.09,
                        "risk_adjusted_return_mean": 0.60,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0015,
                    },
                    "window_60d": {"profitability_after_fee": 0.12},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("model_gate_reason") or "") == "model_gate_score_below_threshold"
    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    assert bool(max_drawdown_gate.get("in_compensation_band")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True
    assert bool(max_drawdown_gate.get("passed")) is True


def test_apply_training_release_gate_v2_trend_drawdown_compensation_can_pass_even_when_score_gate_blocks() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "release_gate_score_below_threshold",
            "decision_reasons": ["release_gate_score_below_threshold"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.46,
            "recent_profitability_after_fee": 0.07,
            "max_drawdown_mean": -0.15,
            "risk_adjusted_return_mean": 0.92,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0014,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.20},
                "window_20d": {
                    "profitability_after_fee": 0.24,
                    "max_drawdown_mean": -0.14,
                    "risk_adjusted_return_mean": 0.92,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0014,
                },
                "window_60d": {"profitability_after_fee": 0.30},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.04,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.70,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0014,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.07},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.09,
                        "risk_adjusted_return_mean": 0.70,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0014,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    assert bool(max_drawdown_gate.get("passed")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True


def test_apply_training_release_gate_v2_no_longer_hard_blocks_when_hard_cap_exceeded_but_value_is_worth_it() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "max_drawdown_degraded_too_much",
            "decision_reasons": ["max_drawdown_degraded_too_much"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.52,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.18,
            "risk_adjusted_return_mean": 0.96,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0014,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.22},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.17,
                    "risk_adjusted_return_mean": 0.96,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0014,
                },
                "window_60d": {"profitability_after_fee": 0.38},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "recent_profitability_after_fee": 0.04,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.70,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0014,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.07},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.07,
                        "risk_adjusted_return_mean": 0.70,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0014,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    observed = max_drawdown_gate.get("observed") or {}
    assert bool(max_drawdown_gate.get("hard_cap_exceeded")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True
    assert bool(max_drawdown_gate.get("passed")) is True
    assert str(decision.get("model_gate_reason") or "") != "max_drawdown_degraded_too_much"
    assert float(max_drawdown_gate.get("degradation") or 0.0) == pytest.approx(0.09)
    assert float(observed.get("profit_per_drawdown") or 0.0) == pytest.approx(2.4444444444)


def test_apply_training_release_gate_uses_stable_primary_window_from_trader_window_summaries() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.20,
            "recent_profitability_after_fee": 0.01,
            "max_drawdown_mean": -0.22,
            "risk_adjusted_return_mean": 0.40,
            "win_rate_mean": 0.45,
            "turnover_cost_ratio": 0.0040,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.16},
                "window_20d": {
                    "profitability_after_fee": 0.18,
                    "max_drawdown_mean": -0.09,
                    "risk_adjusted_return_mean": 1.20,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.14},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.19,
                "recent_profitability_after_fee": 0.08,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 1.10,
                "win_rate_mean": 0.56,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.09},
                    "window_20d": {
                        "profitability_after_fee": 0.10,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 1.10,
                        "win_rate_mean": 0.56,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.08},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is True
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    primary_score = model_breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = model_breakdown.get("secondary_window_profitability_after_fee_score") or {}
    max_drawdown_score = model_breakdown.get("max_drawdown_score") or {}
    rar_score = model_breakdown.get("sharpe_or_risk_adjusted_return_score") or {}
    win_rate_score = model_breakdown.get("win_rate_score") or {}
    gate_profile = model_breakdown.get("gate_profile") or {}
    deltas = model_breakdown.get("deltas") or {}
    assert primary_score.get("window_key") == "band_5d"
    assert secondary_score.get("window_key") == "band_10d"
    assert max_drawdown_score.get("challenger_source") == "band_5d.max_drawdown_mean"
    assert float(max_drawdown_score.get("challenger_value") or 0.0) == pytest.approx(-0.09)
    assert rar_score.get("challenger_source") == "band_5d.risk_adjusted_return_mean"
    assert win_rate_score.get("challenger_source") == "band_5d.win_rate_mean"
    assert gate_profile.get("window_metric_keys", {}).get("primary") == "band_5d"
    assert float(deltas.get("primary_window_profitability_after_fee") or 0.0) == pytest.approx(0.07)
    assert float(deltas.get("max_drawdown_mean") or 0.0) == pytest.approx(0.01)


def test_apply_training_release_gate_keeps_opportunistic_primary_window_lag_as_score_signal_not_hard_failure() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "opportunistic",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.25,
            "recent_profitability_after_fee": 0.12,
            "max_drawdown_mean": -0.09,
            "risk_adjusted_return_mean": 0.90,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0015,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.10},
                "window_10d": {"profitability_after_fee": 0.04},
                "window_20d": {"profitability_after_fee": 0.08},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "opportunistic",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.18,
                "recent_profitability_after_fee": 0.09,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.56,
                "turnover_cost_ratio": 0.0015,
                "trader_window_eval_summaries": {
                    "window_5d": {"profitability_after_fee": 0.07},
                    "window_10d": {"profitability_after_fee": 0.06},
                    "window_20d": {"profitability_after_fee": 0.07},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    primary_score = model_breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = model_breakdown.get("secondary_window_profitability_after_fee_score") or {}
    deltas = model_breakdown.get("deltas") or {}
    hard_failures = list(model_breakdown.get("hard_failures") or [])
    assert primary_score.get("window_key") == "band_10d"
    assert secondary_score.get("window_key") == "band_5d"
    assert float(deltas.get("primary_window_profitability_after_fee") or 0.0) == pytest.approx(-0.02)
    assert "primary_window_profitability_after_fee_delta_negative" not in hard_failures
    assert "fixed_window_profitability_after_fee_20d_delta_negative" not in hard_failures


def test_apply_training_release_gate_blocks_incumbent_without_weighted_window_summaries() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.20,
            "rolling_20d_profitability_after_fee_p50": 0.16,
            "recent_profitability_after_fee": 0.05,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.88,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0012,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.11},
                "window_10d": {"profitability_after_fee": 0.12},
                "window_20d": {
                    "profitability_after_fee": 0.16,
                    "max_drawdown_mean": -0.08,
                    "risk_adjusted_return_mean": 0.88,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0012,
                },
                "window_60d": {"profitability_after_fee": 0.18},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "rolling_20d_profitability_after_fee_p50": 0.12,
                "recent_profitability_after_fee": 0.04,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.70,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0014,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is False
    assert str(decision.get("model_gate_reason") or "") == "incumbent_primary_window_profitability_missing"
    hard_failures = list(((decision.get("model_gate_metric_breakdown") or {}).get("hard_failures")) or [])
    diagnostic_flags = list(((decision.get("model_gate_metric_breakdown") or {}).get("diagnostic_flags")) or [])
    assert "incumbent_fixed_window_profitability_after_fee_20d_missing" not in hard_failures
    assert "incumbent_primary_window_profitability_missing" in hard_failures
    assert "incumbent_secondary_window_profitability_missing" in hard_failures
    assert "incumbent_tertiary_window_profitability_missing" in hard_failures
    assert "incumbent_primary_window_profitability_missing" not in diagnostic_flags
    assert "incumbent_secondary_window_profitability_missing" not in diagnostic_flags
    assert "incumbent_tertiary_window_profitability_missing" not in diagnostic_flags
    assert "max_drawdown_gate_skipped_due_to_missing_primary_window_metrics" in diagnostic_flags
    deltas = (decision.get("model_gate_metric_breakdown") or {}).get("deltas") or {}
    assert deltas.get("primary_window_profitability_after_fee") is None


def test_apply_training_release_gate_v2_treats_secondary_and_tertiary_windows_as_auxiliary_only() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.58,
            "rolling_20d_profitability_after_fee_p50": 0.12,
            "recent_profitability_after_fee": 0.06,
            "max_drawdown_mean": -0.08,
            "risk_adjusted_return_mean": 1.12,
            "win_rate_mean": 0.61,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_5d": {
                    "profitability_after_fee": 0.60,
                    "rolling_20d_profitability_after_fee_p50": 0.12,
                    "max_drawdown_mean": -0.08,
                    "risk_adjusted_return_mean": 1.12,
                    "win_rate_mean": 0.61,
                    "turnover_cost_ratio": 0.0010,
                },
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.36,
                "rolling_20d_profitability_after_fee_p50": 0.08,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.82,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0012,
                "trader_window_eval_summaries": {
                    "window_5d": {
                        "profitability_after_fee": 0.36,
                        "rolling_20d_profitability_after_fee_p50": 0.08,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.82,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0012,
                    },
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    hard_failures = list(model_breakdown.get("hard_failures") or [])
    diagnostic_flags = list(model_breakdown.get("diagnostic_flags") or [])
    primary_score = model_breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = model_breakdown.get("secondary_window_profitability_after_fee_score") or {}
    tertiary_score = model_breakdown.get("tertiary_window_profitability_after_fee_score") or {}
    assert bool(decision.get("model_gate_passed")) is True
    assert float(primary_score.get("max_score") or 0.0) == pytest.approx(0.0)
    assert float(secondary_score.get("max_score") or 0.0) == pytest.approx(0.0)
    assert float(tertiary_score.get("max_score") or 0.0) == pytest.approx(0.0)
    assert "challenger_primary_window_profitability_missing" not in hard_failures
    assert "challenger_secondary_window_profitability_missing" not in hard_failures
    assert "challenger_tertiary_window_profitability_missing" not in hard_failures
    assert "challenger_primary_window_profitability_missing" in diagnostic_flags
    assert "challenger_secondary_window_profitability_missing" in diagnostic_flags
    assert "challenger_tertiary_window_profitability_missing" not in diagnostic_flags
