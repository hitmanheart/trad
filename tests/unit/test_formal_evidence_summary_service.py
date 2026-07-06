"""
文件路径：tests/unit/test_formal_evidence_summary_service.py
文件名：test_formal_evidence_summary_service.py
文件职责：保护 formal_evidence_summary 的最小申请摘要契约，避免 Step C / H2 读板回退成靠人脑拼接判断。
"""

from __future__ import annotations

from typing import get_type_hints

import pytest

from tests.unit.test_formal_evidence_summary_service_helpers import (
    h2_apply_request_kwargs,
    h2_gate_summary_kwargs,
    h3_stage_completion_kwargs,
)
from tests.unit.test_formal_evidence_summary_service_layer_tests import *  # noqa: F403
from tests.unit.test_formal_evidence_summary_service_overview_tail_tests import *  # noqa: F403
from zservices.preflight import formal_evidence_summary_step_c_contracts as step_c_contracts
from zservices.preflight.formal_evidence_summary_core_compacts import (
    _build_offline_eval_compact,
    _build_promotion_evidence_compact_row,
    _build_stock_selection_quality_compact,
    _build_style_fit_shadow_compact,
    _extract_delta_summary,
    _extract_metrics_compact,
    _extract_trader_final_score,
    _is_number,
)
from zservices.preflight.formal_evidence_summary_profit import (
    _build_profit_path_compact,
    _build_profitability_gate_compact,
    _build_profitability_soft_gate_readout_fields,
    _extract_dominant_loss_layers,
    _extract_profit_loss_layer_summary,
)
from zservices.preflight.formal_evidence_summary_service import (
    build_held_action_h3_stage_completion_summary,
    build_held_action_same_direction_assist_apply_request_summary,
    build_held_action_same_direction_assist_gate_summary,
    build_responsibility_layer_1_completion_summary,
    build_responsibility_layer_2_completion_summary,
    build_responsibility_layer_3_completion_summary,
    build_responsibility_layer_5_completion_summary,
    build_rl_step_c_next_apply_candidate_summary,
)
from zservices.preflight.formal_evidence_summary_step_c import _build_step_c_system_gate_snapshot


def test_step_c_field_responsibility_usage_contract_is_typed() -> None:
    hints = get_type_hints(step_c_contracts)
    usage = step_c_contracts._RL_STEP_C_FIELD_RESPONSIBILITY_USAGE

    assert "_StepCFieldResponsibilityUsage" in str(hints["_RL_STEP_C_FIELD_RESPONSIBILITY_USAGE"])
    assert set(usage) == {"selection_scores_raw", "effective_scores", "ranked_symbols"}
    for row in usage.values():
        assert set(row) == {
            "responsibility_layers",
            "served_capabilities",
            "retention_reasons",
            "deletion_policy",
            "human_read",
        }


def test_step_c_system_gate_snapshot_contract_is_typed() -> None:
    hints = get_type_hints(_build_step_c_system_gate_snapshot)

    snapshot = _build_step_c_system_gate_snapshot(
        {
            "offline_eval_status": "ready",
            "promotion_evidence_status": "ready",
            "profit_path_status": "watch",
            "rl_closure_readiness_status": "blocked",
            "formal_mainline_change_allowed": False,
            "rl_feedback_policy": "frozen",
            "dominant_loss_layers": ["team_gate_loss", ""],
            "profitability_gate_core_horizons": ["60d"],
            "rl_closure_current_evidence": {"profitability_gate_status": "fail"},
            "rl_closure_must_hold_before_reward_project": ["reward_frozen", ""],
        },
        include_policy_details=True,
        include_profitability_core_horizons=True,
        include_rl_closure_details=True,
    )

    assert hints["return"].__name__ == "StepCSystemGateSnapshot"
    assert snapshot["offline_eval_status"] == "ready"
    assert snapshot["dominant_loss_layers"] == ["team_gate_loss"]
    assert snapshot["profitability_gate_core_horizons"] == ["60d"]
    assert snapshot["rl_closure_current_evidence"] == {"profitability_gate_status": "fail"}
    assert snapshot["rl_closure_must_hold_before_reward_project"] == ["reward_frozen"]


def test_profit_summary_compact_contracts_are_typed() -> None:
    gate_hints = get_type_hints(_build_profitability_gate_compact)
    loss_hints = get_type_hints(_extract_profit_loss_layer_summary)
    compact_hints = get_type_hints(_build_profit_path_compact)
    soft_gate_hints = get_type_hints(_build_profitability_soft_gate_readout_fields)
    profit_path = {
        "generated_at": "2026-04-18T10:00:00Z",
        "scene_type": "latest_formal",
        "window_end": "2026-04-18",
        "summary": {
            "headline": "profit path ready",
            "loss_layer_status": "ready",
        },
        "aggregate": {"team_gate_loss": {"status": "ready"}},
        "results": {
            "loss_layer_summary": {
                "dominant_loss_layers": ["team_gate_loss", "", None],
                "aggregate": {"team_gate_loss": {"status": "ready"}},
                "extra_debug": "ignored_by_contract",
            }
        },
    }

    gate = _build_profitability_gate_compact(
        {
            "status": "fail",
            "reason": "watch",
            "decision_level": "advisory",
            "by_horizon": {"60d": {}},
            "config": {"min_weeks": 4},
        }
    )
    loss_summary = _extract_profit_loss_layer_summary(profit_path)
    compact = _build_profit_path_compact(profit_path)
    soft_gate = _build_profitability_soft_gate_readout_fields(
        profitability_gate={"status": "fail", "decision_level": "advisory"},
        promotion_rec={"decision": "propose_pause_and_investigate", "reason": "profitability_gate_failed"},
    )

    assert gate_hints["return"].__name__ == "ProfitabilityGateCompact"
    assert loss_hints["return"].__name__ == "ProfitLossLayerSummary"
    assert compact_hints["return"].__args__[0].__name__ == "ProfitPathCompact"
    assert soft_gate_hints["return"].__name__ == "ProfitabilitySoftGateReadoutFields"
    assert gate["core_horizons"] == ["60d"]
    assert loss_summary == {
        "dominant_loss_layers": ["team_gate_loss"],
        "aggregate": {"team_gate_loss": {"status": "ready"}},
    }
    assert _extract_dominant_loss_layers(profit_path, loss_summary) == ["team_gate_loss"]
    assert compact is not None
    assert compact["dominant_loss_layers"] == ["team_gate_loss"]
    assert soft_gate["legacy_profitability_pause_softened"] is True


def test_core_compact_row_contracts_are_typed() -> None:
    metrics_hints = get_type_hints(_extract_metrics_compact)
    delta_hints = get_type_hints(_extract_delta_summary)
    final_score_hints = get_type_hints(_extract_trader_final_score)
    row_hints = get_type_hints(_build_promotion_evidence_compact_row)

    metrics = _extract_metrics_compact(
        {
            "metrics": {
                "success": True,
                "total_return": 0.12,
                "sharpe_ratio": 1.3,
                "ignored_text": "not_numeric",
            }
        }
    )
    delta = _extract_delta_summary(
        left={"metrics": {"total_return": 0.12, "sharpe_ratio": 1.3}},
        right={"metrics": {"total_return": 0.08, "sharpe_ratio": 1.1}},
    )
    final_score = _extract_trader_final_score(
        {
            "final_score_layer": {
                "by_trader": [
                    {
                        "trader_type": "stable",
                        "weighted_total_score": 0.72,
                        "weighted_status": "ready",
                    }
                ]
            }
        },
        "stable",
    )
    row = _build_promotion_evidence_compact_row(
        {
            "trader_type": "stable",
            "horizon_used": 60,
            "cand_ret": 0.03,
            "eq_ret": 0.02,
            "gov_ret": 0.04,
            "bad_bool": True,
        }
    )

    assert metrics_hints["return"].__name__ == "MetricsCompact"
    assert delta_hints["return"].__name__ == "DeltaSummary"
    assert final_score_hints["return"].__name__ == "TraderFinalScoreCompact"
    assert row_hints["return"].__name__ == "PromotionEvidenceCompactRow"
    assert _is_number(1.0) is True
    assert _is_number(True) is False
    assert metrics["total_return"] == 0.12
    assert "ignored_text" not in metrics
    assert delta["delta_total_return"] == pytest.approx(0.04)
    assert final_score["weighted_status"] == "ready"
    assert row["gov_ret"] == 0.04
    assert "bad_bool" not in row


def test_core_compact_top_level_contracts_are_typed() -> None:
    offline_hints = get_type_hints(_build_offline_eval_compact)
    stock_hints = get_type_hints(_build_stock_selection_quality_compact)
    style_fit_hints = get_type_hints(_build_style_fit_shadow_compact)

    offline = _build_offline_eval_compact(
        {
            "window_end": "2026-05-31",
            "generated_at": "2026-06-01T00:00:00Z",
            "results": {
                "stable_60": {
                    "trader_type": "stable",
                    "horizon": 60,
                    "window_start": "2026-04-01",
                    "window_end": "2026-05-31",
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.08}}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.10}},
                }
            },
        }
    )
    stock = _build_stock_selection_quality_compact(
        {
            "quality_run_id": "q1",
            "by_trader": {"stable": {"rank_ic_by_horizon": {"5d": {"rank_ic_mean": 0.11}}}},
        }
    )
    style_fit = _build_style_fit_shadow_compact(
        {
            "summary": {"available_trader_count": 1, "style_fit_source_mode": "shadow"},
            "per_trader": {"stable": {"status": "fit", "style_fit_score_0_1": 0.8}},
        }
    )

    assert offline_hints["return"].__args__[0].__name__ == "OfflineEvalCompact"
    assert stock_hints["return"].__args__[0].__name__ == "StockSelectionQualityCompact"
    assert style_fit_hints["return"].__args__[0].__name__ == "StyleFitShadowCompact"
    assert offline is not None
    assert offline["by_trader"]["stable"]["candidate_vs_equal_weight"]["delta_total_return"] == pytest.approx(0.04)
    assert stock is not None
    assert stock["by_trader"]["stable"]["5d"] == 0.11
    assert style_fit is not None
    assert style_fit["by_trader"]["stable"]["style_fit_score_0_1"] == 0.8


def test_build_rl_step_c_next_apply_candidate_summary_prefers_lightest_field_first() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "capability_gate_status": "passed",
                "capability_migration_ready": True,
                "formal_behavior_gate_status": "blocked",
                "formal_behavior_apply_allowed": False,
                "formal_behavior_blockers": ["rl_closure_readiness_not_ready"],
                "zero_behavior_gate_status": "passed",
                "zero_behavior_apply_allowed": True,
                "zero_behavior_blockers": [],
                "zero_behavior_scope": "formal_signals_orders_positions_unchanged",
                "money_gate_status": "passed",
                "money_gate_blockers": [],
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": False,
                "blocking_reason": "rl_closure_readiness_not_ready",
            },
            "effective_scores": {
                "field": "effective_scores",
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": False,
                "ready_for_formal_deletion": False,
                "blocking_reason": "rl_closure_readiness_not_ready",
            },
        }
    )

    assert out is not None
    assert out["field"] == "selection_scores_raw"
    assert out["apply_path"] == "readonly_or_zero_behavior"
    assert out["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert out["path_read"] == "zero_behavior_cleanup_runtime_input_removed_trace_preserved"
    assert "rl_mainline_released" in out["must_not_read_as"]
    assert out["request_status"] == "zero_behavior_ready_for_apply"
    assert out["path_blockers"] == []
    for retired_key in (
        "capability_migration_ready",
        "zero_behavior_apply_allowed",
        "formal_behavior_apply_allowed",
        "money_gate_status",
    ):
        assert retired_key not in out
    assert out["why_this_next"] == "lightest_candidate_first"
    assert out["next_action"] == "apply_zero_behavior_serving_cleanup"
    assert out["same_window_evidence_preparation"]["status"] == "not_needed_for_zero_behavior_apply"
    assert "serving 瘦身" in out["same_window_evidence_preparation"]["summary"]
    assert out["same_window_evidence_preparation"]["open_blockers"] == []
    assert "offline_eval_not_worse" in out["same_window_evidence_preparation"]["required_checks"]
    assert "rl_closure_readiness_allows_formal_mainline_change" in out["same_window_evidence_preparation"]["required_checks"]


def test_build_rl_step_c_next_apply_candidate_summary_keeps_heavy_field_shadow_only_after_first_cleanup() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "ready_for_zero_behavior_cleanup",
                "system_review_status": "passed_zero_behavior",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "effective_scores": {
                "field": "effective_scores",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "blocked_by_contract_sequence",
                "path_blockers": ["effective_scores_requires_explicit_contract_after_selection_scores_raw"],
                "capability_gate_status": "passed",
                "capability_migration_ready": True,
                "formal_behavior_gate_status": "blocked",
                "formal_behavior_blockers": ["rl_closure_readiness_not_ready"],
                "zero_behavior_gate_status": "passed",
                "zero_behavior_apply_allowed": True,
                "zero_behavior_blockers": [],
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": False,
                "blocking_reason": "effective_scores_requires_explicit_contract_after_selection_scores_raw",
            },
        }
    )

    assert out is not None
    assert out["field"] == "effective_scores"
    assert out["path_read"] == "readonly_or_zero_behavior:blocked_by_contract_sequence"
    assert out["request_status"] == "blocked_by_contract_sequence"
    assert out["next_action"] == "keep_heavy_field_shadow_only_until_contract_updates"
    assert out["path_blockers"] == ["effective_scores_requires_explicit_contract_after_selection_scores_raw"]
    assert out["ready_fields"] == ["selection_scores_raw"]
    assert out["ready_for_formal_deletion"] is False


def test_build_rl_step_c_next_apply_candidate_summary_exposes_bounded_transfer_review() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "ready_for_zero_behavior_cleanup",
                "system_review_status": "passed_zero_behavior",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "effective_scores": {
                "field": "effective_scores",
                "apply_path": "bounded_responsibility_transfer",
                "apply_path_status": "ready_for_bounded_transfer_review",
                "path_blockers": [],
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": False,
                "formal_behavior_apply_allowed": False,
                "blocking_reason": "formal_behavior_blocked_but_bounded_transfer_review_allowed",
                "bounded_transfer_review": {
                    "owner_module": "StockSelector effective scoring + RL post-processing diagnostics",
                    "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
                    "replacement_source": "effective_scores_rank_based",
                    "replacement_policy": "rank_based_effective_score_v1",
                    "behavior_delta_scope": {
                        "allowed_changes": [
                            "confidence",
                            "raw_strength",
                            "effective_selection_score",
                        ],
                        "forbidden_changes": [
                            "target_position",
                            "action_hint",
                            "projection",
                            "seat_action_mode",
                            "orders",
                            "positions",
                            "reward",
                            "observation",
                            "action_space",
                            "rl_training_label",
                        ],
                    },
                    "rollback_plan": "restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only",
                    "system_evidence_status": "review_ready_but_formal_behavior_blocked",
                    "formal_deletion_allowed": False,
                },
            },
        }
    )

    assert out is not None
    assert out["field"] == "effective_scores"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["apply_path_status"] == "ready_for_bounded_transfer_review"
    assert out["path_read"] == "bounded_transfer_manual_review_not_deletion"
    assert "formal_deletion_allowed" in out["must_not_read_as"]
    assert out["request_status"] == "bounded_transfer_ready_for_review"
    assert out["next_action"] == "review_bounded_responsibility_transfer"
    assert out["manual_decision_required"] is True
    assert out["path_blockers"] == []
    assert out["bounded_transfer_review"]["replacement_policy"] == "rank_based_effective_score_v1"
    assert out["bounded_transfer_review"]["formal_deletion_allowed"] is False
    assert out["bounded_transfer_review"]["behavior_delta_scope"]["allowed_changes"] == (
        "confidence raw_strength effective_selection_score".split()
    )
    assert "orders" in out["bounded_transfer_review"]["behavior_delta_scope"]["forbidden_changes"]
    assert "不得解读为可删除正式 RL serving 输入" in out["same_window_evidence_preparation"]["summary"]


def test_build_rl_step_c_next_apply_candidate_summary_marks_ranked_symbols_readonly_blocked() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "ready_for_zero_behavior_cleanup",
                "system_review_status": "passed_zero_behavior",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "effective_scores": {
                "field": "effective_scores",
                "apply_path": "bounded_responsibility_transfer",
                "apply_path_status": "ready_for_bounded_transfer_review",
                "system_review_status": "passed",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "ranked_symbols": {
                "field": "ranked_symbols",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "blocked_by_contract_sequence",
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": False,
                "ready_for_formal_deletion": False,
                "blocking_reason": "ranked_symbols_readonly_shadow_only",
            },
        }
    )

    assert out is not None
    assert out["field"] == "ranked_symbols"
    assert out["path_read"] == "readonly_shadow_blocked_no_deletion_no_transfer"
    assert "candidate_order_can_be_removed" in out["must_not_read_as"]
    assert out["ready_for_formal_deletion"] is False
    assert out["request_status"] == "blocked_by_contract_sequence"


@pytest.mark.parametrize(
    (
        "kwargs",
        "expected_request_status",
        "expected_formal_apply_candidate_allowed",
        "expected_manual_decision_required",
        "expected_auto_apply_enabled",
        "expected_blocking_reason",
        "expected_next_action",
        "headline_fragments",
        "expected_gate_status",
    ),
    [
        (
            h2_apply_request_kwargs(
                assist_current_stage="h1_formal_candidate",
                eligible_traders=["stable", "explorer"],
                blocked_traders=["trend", "opportunistic"],
                gate_status="passed",
                gate_reason="",
                gate_formal_apply_candidate_allowed=True,
                compare_formal_apply_candidate_allowed=True,
                compare_blocking_reason="",
                compare_soft_warnings=["not_all_traders_h2_candidate"],
            ),
            "auto_apply_active",
            True,
            False,
            True,
            "",
            "keep_same_direction_assist_auto_enabled",
            ["自动进入正式同方向辅助层"],
            "passed",
        ),
        (
            h2_apply_request_kwargs(
                assist_current_stage="h1_formal_candidate",
                eligible_traders=["stable"],
                blocked_traders=["trend", "opportunistic", "explorer"],
                gate_status="blocked_pending_system_review",
                gate_reason="promotion_recommendation_blocked",
                gate_formal_apply_candidate_allowed=False,
                compare_formal_apply_candidate_allowed=True,
                compare_blocking_reason="",
                compare_soft_warnings=[],
            ),
            "blocked",
            False,
            False,
            False,
            "promotion_recommendation_blocked",
            "keep_formal_candidate_readonly_disable_apply_candidate",
            ["当前未自动进入正式同方向辅助层", "compare 通过只代表证据来源可用"],
            "blocked_pending_system_review",
        ),
    ],
)
def test_build_h2_apply_request_summary_cases(
    kwargs: dict[str, object],
    expected_request_status: str,
    expected_formal_apply_candidate_allowed: bool,
    expected_manual_decision_required: bool,
    expected_auto_apply_enabled: bool,
    expected_blocking_reason: str,
    expected_next_action: str,
    headline_fragments: list[str],
    expected_gate_status: str,
) -> None:
    out = build_held_action_same_direction_assist_apply_request_summary(
        **kwargs,
    )

    assert out is not None
    assert out["request_status"] == expected_request_status
    assert out["formal_apply_candidate_allowed"] is expected_formal_apply_candidate_allowed
    assert out["manual_decision_required"] is expected_manual_decision_required
    assert out["auto_apply_enabled"] is expected_auto_apply_enabled
    assert out["blocking_reason"] == expected_blocking_reason
    assert out["next_action"] == expected_next_action
    assert out["gate_status"] == expected_gate_status
    for fragment in headline_fragments:
        assert fragment in out["headline"]


@pytest.mark.parametrize(
    (
        "kwargs",
        "expected_compare_system_review_status",
        "expected_system_warnings",
        "expected_formal_capital_action_allowed",
        "expected_readonly_diagnostics_allowed",
        "extra_assertion_mode",
    ),
    [
        (
            h2_gate_summary_kwargs(
                eligible_traders=["stable", "explorer"],
                blocked_traders=["trend", "opportunistic"],
            ),
            "passed",
            [],
            True,
            True,
            "base",
        ),
        (
            h2_gate_summary_kwargs(
                eligible_traders=["stable"],
                blocked_traders=[],
                promotion_evidence={
                    "recommendation": {
                        "decision": "propose_keep_default",
                        "reason": "test_fixture",
                        "warnings": ["profitability_gate_advisory:watch"],
                        "formal_capital_action_allowed": True,
                        "readonly_diagnostics_allowed": True,
                    },
                    "profitability_gate": {
                        "status": "fail",
                        "reason": "candidate_worse_than_equal_weight: horizons=[60]",
                        "decision_level": "advisory",
                        "attribution_status": "insufficient_exposure",
                        "advisory_level": "watch",
                        "release_mode_guidance": "observe_or_shadow_until_exposure_is_attributable",
                        "blocks_formal_capital_action": False,
                        "blocks_readonly_diagnostics": False,
                    },
                },
            ),
            "passed",
            ["profitability_gate_advisory:watch"],
            True,
            True,
            "profitability_advisory",
        ),
        (
            h2_gate_summary_kwargs(
                eligible_traders=["stable"],
                blocked_traders=[],
                promotion_evidence={
                    "recommendation": {
                        "decision": "propose_pause_and_investigate",
                        "reason": "paper_trading_feedback_insufficient_days",
                    },
                    "profitability_gate": {"status": "pass"},
                    "execution_sanity": {"status": "pass"},
                },
                profit_path={
                    "results": {
                        "loss_layer_summary": {
                            "dominant_loss_layers": ["upstream_selection_loss"],
                            "aggregate": {
                                "upstream_selection_loss": {
                                    "status": "ready",
                                    "loss_signal": "selection_weaker_than_equal_weight",
                                    "metric_key": "team_minus_equal_weight_total_return",
                                    "metric_value": -0.012541,
                                    "headline": "team 相对等权 total_return 差值=-0.012541；说明当前票池整体仍在吃利润。",
                                }
                            },
                        }
                    }
                },
                compare={
                    "system_review_status": "blocked",
                    "formal_apply_candidate_allowed": False,
                    "blocking_reason": "promotion_recommendation_blocked",
                    "candidate_compare": {
                        "structural_contract_ok": True,
                        "mainline_semantics_ok": True,
                        "attribution_explained": True,
                        "new_execution_failures": False,
                        "new_drawdown_regression": False,
                        "new_turnover_cost_regression": False,
                    },
                },
            ),
            "blocked",
            ["promotion_recommendation_advisory", "profit_path_has_dominant_loss_layers"],
            True,
            True,
            "profit_path_advisory",
        ),
    ],
)
def test_build_h2_gate_summary_cases(
    kwargs: dict[str, object],
    expected_compare_system_review_status: str,
    expected_system_warnings: list[str],
    expected_formal_capital_action_allowed: bool,
    expected_readonly_diagnostics_allowed: bool,
    extra_assertion_mode: str,
) -> None:
    out = build_held_action_same_direction_assist_gate_summary(
        **kwargs,
    )

    assert out["status"] == "passed"
    assert out["reason"] == ""
    assert out["formal_apply_candidate_allowed"] is True
    assert out["compare_system_review_status"] == expected_compare_system_review_status
    assert out["formal_capital_action_allowed"] is expected_formal_capital_action_allowed
    assert out["readonly_diagnostics_allowed"] is expected_readonly_diagnostics_allowed
    assert "same_direction_assist_compare_not_run" not in out["system_blockers"]
    for warning in expected_system_warnings:
        assert warning in out["system_warnings"]

    if extra_assertion_mode == "base":
        assert "same_direction_assist_compare_not_passed" not in out["system_blockers"]
    elif extra_assertion_mode == "profitability_advisory":
        assert "profitability_gate_failed" not in out["system_blockers"]
        assert "profitability_gate_capital_block" not in out["system_capital_action_blockers"]
        soft_gate = out["soft_gate_readout"]
        assert soft_gate["scope"] == "h2_same_direction_assist_profitability_advisory_only"
        assert soft_gate["profitability_gate_decision_level"] == "advisory"
        assert soft_gate["profitability_gate_advisory_level"] == "watch"
        assert soft_gate["release_mode_guidance"] == "observe_or_shadow_until_exposure_is_attributable"
        assert soft_gate["blocks_layer_2_current_phase_readonly_completion"] is False
        assert soft_gate["blocks_h2_readonly_assist_evidence"] is False
        assert soft_gate["blocks_h2_auto_apply_by_itself"] is False
        assert "promotion_recommendation_blocked" in soft_gate["must_not_read_as"]
        assert soft_gate["next_required_action"] == (
            "keep_h2_readonly_assist_evidence_continue_gate_review"
        )
    elif extra_assertion_mode == "profit_path_advisory":
        assert "same_direction_assist_compare_not_passed" not in out["system_blockers"]
        assert "promotion_recommendation_blocked" not in out["system_blockers"]
        assert "profit_path_has_dominant_loss_layers" not in out["system_blockers"]
        assert out["blocking_attribution"]["scope"] == "readonly_h2_apply_candidate_diagnostics_only"
        assert "layer_2_current_phase_readonly_completion" in out["blocking_attribution"]["does_not_block"]
        assert out["blocking_attribution"]["next_focus"] == ["upstream_selection_loss"]
        upstream_loss = out["blocking_attribution"]["loss_layer_attribution"]["upstream_selection_loss"]
        assert upstream_loss["metric_key"] == "team_minus_equal_weight_total_return"
        assert upstream_loss["metric_value"] == -0.012541
        assert upstream_loss["loss_signal"] == "selection_weaker_than_equal_weight"


def test_build_responsibility_layer_2_completion_freezes_h3_and_marks_current_phase_done() -> None:
    out = build_responsibility_layer_2_completion_summary(
        style_fit_shadow_report={
            "evidence_mode": "supervised",
            "available_trader_count": 4,
        },
        held_action_score_report={
            "evidence_mode": "supervised_shadow",
            "formal_use_allowed": False,
            "available_trader_count": 4,
        },
        held_action_formal_candidate_evidence={
            "evidence_mode": "formal_candidate",
            "same_direction_assist_stage": "h1_formal_candidate",
            "h2_candidate_by_trader": {"stable": True, "explorer": True},
        },
        held_action_same_direction_assist_gate={
            "status": "blocked_pending_system_review",
            "reason": "promotion_recommendation_blocked",
        },
        held_action_same_direction_assist_apply_request={
            "request_status": "blocked",
            "next_stage": "h2_same_direction_assist",
            "auto_apply_enabled": False,
            "blocking_reason": "promotion_recommendation_blocked",
        },
    )

    assert out["status"] == "complete_h0_to_h2_readonly_assist_h3_frozen"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["h2_auto_apply_enabled"] is False
    assert out["h2_request_status"] == "blocked"
    assert out["h3_independent_override_allowed"] is False
    h2_coverage = out["h2_trader_coverage_summary"]
    assert h2_coverage["status"] == "partial_h2_candidate_trace"
    assert h2_coverage["candidate_traders"] == "stable explorer".split()
    assert h2_coverage["missing_candidate_traders"] == "trend opportunistic".split()
    assert h2_coverage["by_trader"]["stable"]["used_for_behavior"] is False
    h2_effect = out["h2_same_direction_assist_effect_summary"]
    assert h2_effect["used_for_behavior"] is False
    assert h2_effect["can_change_orders_or_positions"] is False
    assert out["h3_main_decision_path"]["status"] == "separate_h3_owner_or_guarded_apply_path"
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_ready_h2_assist_only_h3_frozen"
    assert "held_action_same_direction_assist" in {
        row["field"] for row in io_audit["h2_assist_evidence_fields"]
    }
    assert "held_keep/held_reduce/held_exit/held_add" in {
        row["field"] for row in io_audit["rl_outputs_to_keep_for_held_mainline"]
    }
    held_boundary = io_audit["held_mainline_io_boundary_review"]
    assert held_boundary["status"] == "h2_assist_only_rl_held_mainline_outputs_retained"
    assert "held_action_same_direction_assist" in held_boundary["h2_evidence_only_fields"]
    assert "held_exit" in held_boundary["rl_mainline_outputs_retained_now"]
    assert held_boundary["field_rename_or_stop_output_allowed_now"] is False
    assert held_boundary["h3_handoff_relation"]["h3_role"] == (
        "held_main_decision_owner_handoff_and_guarded_apply"
    )
    assert "held_keep_reduce_exit_add_can_be_removed_from_rl_outputs_now" in held_boundary["must_not_read_as"]
    assert "change_target_position" in io_audit["currently_forbidden_changes"]
    assert "h3_independent_override" in io_audit["h3_frozen_fields_or_behaviors"]
    assert "h2_assist_replaces_rl_held_mainline" in io_audit["must_not_read_as"]
    assert "no_order_change" in out["risk_bounds"]
    assert out["blockers"] == []


@pytest.mark.parametrize(
    (
        "checklist_closed",
        "expected_status",
        "expected_step5_status",
        "expected_handoff_status",
        "expected_handoff_owner",
        "expected_handoff_applied",
    ),
    [
        (
            False,
            "complete_readonly_h3_research_scaffold_formal_override_frozen",
            "frozen_pending_h3_compare_and_capital_behavior_gate",
            "not_applied",
            "rl_or_existing_adapter_held_mainline",
            False,
        ),
        (
            True,
            "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen",
            "passed_formal_apply_still_frozen",
            "applied_no_behavior_delta",
            "h3_independent_override",
            True,
        ),
    ],
)
def test_build_held_action_h3_stage_completion_cases(
    checklist_closed: bool,
    expected_status: str,
    expected_step5_status: str,
    expected_handoff_status: str,
    expected_handoff_owner: str,
    expected_handoff_applied: bool,
) -> None:
    out = build_held_action_h3_stage_completion_summary(
        **h3_stage_completion_kwargs(checklist_closed=checklist_closed),
    )

    assert out["status"] == expected_status
    assert out["apply_path"] == "capital_behavior_change"
    assert out["step_statuses"]["step1_layer2_completion_kept"] == "passed"
    assert out["step_statuses"]["step2_h3_readiness_card"] == "passed"
    assert out["step_statuses"]["step3_team_gate_held_shadow"] == "passed"
    assert out["step_statuses"]["step4_rl_feedback_guard"] == "passed"
    assert out["step_statuses"]["step5_responsibility_handoff_checklist"] == expected_step5_status
    assert out["global_h3_enable_allowed"] is False
    assert out["formal_apply_allowed"] is False
    assert out["responsibility_handoff_admission_review"]["status"] == (
        "ready_for_responsibility_handoff_contract_review_not_formal_apply"
    )
    assert out["responsibility_handoff_admission_review"]["formal_apply_precheck_minimal_checklist"][
        "formal_apply_allowed_after_checklist"
    ] is False
    assert out["team_gate_formal_weight_allowed"] is False
    assert out["rl_mainline_feedback_allowed"] is False
    assert out["h3_formal_owner_handoff"]["status"] == expected_handoff_status
    assert out["h3_formal_owner_handoff"]["held_main_decision_owner"] == expected_handoff_owner
    assert out["held_main_decision_owner_handoff_applied"] is expected_handoff_applied
    assert out["blockers"] == []
    assert "h3_compare_required_before_any_formal_request" in out["risk_bounds"]
    owner_handoff = out["h3_formal_owner_handoff"]
    assert owner_handoff["behavior_changed"] is False
    assert owner_handoff["formal_behavior_delta_allowed"] is False
    if checklist_closed:
        assert out["h3_responsibility_handoff_checklist_closed"] is True
        assert owner_handoff["manual_recovery_policy"] == "user_manual_project_backup_restore"
        guarded_release = out["h3_guarded_behavior_release"]
        assert guarded_release["status"] == "released_ssot_default_guarded_all_held_signals_mode"
        assert guarded_release["release_mode"] == "ssot_default_guarded_all_held_signals"
        assert guarded_release["allowed_traders"] == "stable trend opportunistic explorer".split()
        assert "held_reduce" in guarded_release["eligible_action_family"]
        assert "target_position" in guarded_release["allowed_behavior_delta_fields_when_released"]
        assert "training_label" in guarded_release["still_forbidden_surfaces"]


def test_build_responsibility_layer_1_completion_keeps_money_claim_strict() -> None:
    out = build_responsibility_layer_1_completion_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "execution_mode": "training_runtime",
            "trader_count": 4,
            "by_trader": {"stable": {}, "trend": {}, "opportunistic": {}, "explorer": {}},
        },
        style_fit_shadow_report={
            "evidence_mode": "shadow",
            "formal_use_allowed": False,
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_model_load_status": "ok",
            "style_fit_shadow_loaded_trader_count": 4,
            "available_trader_count": 4,
            "fit_trader_count": 1,
            "mismatch_trader_count": 2,
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=explorer/opportunistic/trend/stable",
            "priority_rows": [
                {"trader_type": "explorer", "priority_tier": "high"},
                {"trader_type": "opportunistic", "priority_tier": "high"},
            ],
        },
    )

    assert out["responsibility_layer"] == "layer_1_selector_upstream_candidate_quality"
    assert out["status"] == "complete_readonly_selector_responsibility_strict_money_split"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["selector_responsibility_review_ready"] is True
    assert out["formal_selector_model_change_allowed"] is False
    assert out["formal_selector_registry_change_allowed"] is False
    assert out["formal_selector_money_improvement_confirmed"] is False
    assert out["priority_traders"] == "explorer opportunistic".split()
    assert out["blockers"] == []
    assert "selector_pair_evidence_required_before_money_claim" in out["risk_bounds"]
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_ready_no_additional_deletion"
    assert "upstream_candidate_quality_review" in io_audit["transferred_responsibilities"]
    assert {
        row["field"] for row in io_audit["rl_inputs_to_review_before_next_reduction"]
    } == {"selection_scores_raw", "effective_scores", "ranked_symbols"}
    assert {
        row["field"] for row in io_audit["rl_outputs_to_review_before_next_reduction"]
    } == {"confidence", "raw_strength", "effective_selection_score", "target_position"}
    closure = io_audit["field_closure_review"]
    assert closure["status"] == "layer_1_no_additional_runtime_input_removal_now"
    assert "selection_scores_raw_removed_from_rl_runtime_input_signal_trace_preserved" in closure["already_landed"]
    assert closure["candidate_inputs_for_removal"] == []
    assert closure["still_retained"][0]["field"] == "effective_scores"
    assert closure["still_retained"][0]["deletion_allowed"] is False
    assert closure["formal_behavior_change_allowed"] is False
    assert "ranked_symbols_can_be_deleted_after_selection_scores_raw_cleanup" in closure["must_not_read_as"]
    assert "selector_strength_can_change_target_position" in io_audit["must_not_read_as"]


def test_build_responsibility_layer_3_completion_splits_readonly_review_from_strict_enforce() -> None:
    out = build_responsibility_layer_3_completion_summary(
        position_sizing_posterior={
            "generated_at": "2026-04-21T04:39:37+00:00",
            "window_end_latest": "2026-04-17",
            "ready_for_governed_enforce": False,
            "reason": "too_few_windows_per_trader",
            "windows_used": 14,
            "traders_ready_count": 4,
            "trader_credibility_summary": {
                "status": "ready",
                "min_windows_per_trader": 12,
                "by_trader": {"stable": {"ready_horizons": 2}},
            },
            "regime_conditional_credibility": {
                "status": "missing_regime_labels",
                "regime_count": 0,
                "policy": "readonly_reference_only",
            },
            "rebalance_evidence_thresholds": {
                "status": "readonly_diagnostic",
                "threshold_source": "edge_lcb_positive_v0",
                "policy": "只读诊断，不直接触发换仓",
            },
        },
    )

    assert out["responsibility_layer"] == "layer_3_posterior_position_confidence"
    assert out["status"] == "complete_readonly_posterior_confidence_strict_enforce_split"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["posterior_step_c_review_ready"] is True
    assert out["formal_position_sizing_enforce_allowed"] is False
    assert out["ready_for_governed_enforce"] is False
    assert out["enforce_reason"] == "too_few_windows_per_trader"
    assert out["blockers"] == []
    assert "regime_conditional_credibility_status=missing_regime_labels" in out["soft_warnings"]
    assert "ready_for_governed_enforce_remains_strict" in out["risk_bounds"]
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_required_after_responsibility_handoff"
    assert "posterior_scale" in io_audit["transferred_responsibilities"]
    assert {
        row["field"] for row in io_audit["rl_inputs_to_review_before_next_reduction"]
    } == {"effective_scores", "ranked_symbols", "selection_scores_raw"}
    assert {
        row["field"] for row in io_audit["rl_outputs_to_review_before_next_reduction"]
    } == {
        "local_intended_target_position_before_position_sizing",
        "target_position",
        "posterior_scale",
        "posterior_shrink",
        "capital_scale_hint",
    }
    guard = io_audit["posterior_feedback_guard_review"]
    assert guard["status"] == "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    assert "posterior_scale" in guard["downstream_only_fields"]
    assert guard["rl_inputs_removed_by_layer_3"] == []
    assert "portfolio_context.seat_state_snapshot" in guard["rl_inputs_retained_after_review"]
    assert "capital_scale_hint" in guard["forbidden_feedback_to_rl"]
    assert guard["candidate_inputs_for_removal"] == []
    assert guard["formal_behavior_change_allowed"] is False
    assert "posterior_outputs_can_feedback_to_rl" in io_audit["must_not_read_as"]

def test_build_responsibility_layer_5_completion_keeps_rl_retention_boundary_readonly() -> None:
    out = build_responsibility_layer_5_completion_summary(
        rl_closure_readiness={
            "status": "not_ready",
            "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
            "formal_mainline_change_allowed": False,
            "step_c_review_ready": True,
            "rl_feedback_policy": "readonly_shadow_only",
        },
    )

    assert out["responsibility_layer"] == "layer_5_rl_retained_local_action_and_held_adjustment"
    assert out["status"] == "complete_rl_retention_boundary_readonly"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["rl_retention_boundary_review_ready"] is True
    assert out["formal_rl_mainline_change_allowed"] is False
    assert "local_intended_target_position_before_position_sizing" in out["retained_responsibilities"]
    assert "held_exit" in out["retained_responsibilities"]
    assert "final_team_gate_decision" in out["forbidden_feedback_to_rl"]
    output_contract = out["rl_output_default_responsibility_contract"]
    assert output_contract["status"] == "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion"
    assert "local_intended_target_position_before_position_sizing" in output_contract["retained_rl_outputs"]
    assert "trader_intended_target_position" in output_contract["legacy_learning_intent_unsupported_fields"]
    assert output_contract["long_term_retained_outputs"] == output_contract["retained_rl_outputs"]
    retained_review = output_contract["retained_rl_output_boundary_review"]
    assert retained_review["status"] == "current_phase_local_learning_intent_primary_legacy_readout_unsupported"
    assert retained_review["current_degradable_outputs"] == []
    assert "held_add" in retained_review["held_action_family_keep_as_rl_mainline_now"]
    assert "h2_is_same_direction_assist_only" in retained_review["held_action_family_reason"]
    assert "h3_or_current_behavior_source_has_formal_held_main_decision_contract" in retained_review["future_downgrade_only_after"]
    h3_policy = retained_review["h3_future_handoff_readiness_policy"]
    assert h3_policy["status"] == "designed_not_applied"
    assert h3_policy["money_gate_role"] == (
        "advisory_for_responsibility_handoff;hard_only_for_unbounded_capital_release_or_clear_new_damage"
    )
    assert "owner_module_and_scope_explicit_for_held_keep_reduce_exit_add" in h3_policy["responsibility_gate"]
    card_fields = h3_policy["minimal_responsibility_handoff_card_fields"]
    assert "owner_module" in card_fields["identity"]
    assert "covered_actions" in card_fields["responsibility_scope"]
    assert "latest_path" in card_fields["contracts_and_consumers"]
    assert "allowed_behavior_delta_fields" in card_fields["behavior_delta_boundary"]
    assert "forbidden_feedback_to_rl" in card_fields["rl_io_boundary"]
    assert "rollback_or_disable_path" in card_fields["safety_and_recovery"]
    assert "must_not_block_responsibility_handoff_without_attributable_damage" in card_fields["money_gate_readout"]
    assert "each_responsibility_migration_must_be_more_profitable" in h3_policy["must_not_require"]
    assert "single_window_profit_fail_blocks_role_handoff" in h3_policy["must_not_require"]
    assert "missing_owner_or_scope" in h3_policy["hard_stop_only_if"]
    assert h3_policy["formal_apply_allowed_now"] is False
    assert "downgrade_local_urgency_before_rebalance_scheduler" in retained_review["forbidden_now"]
    assert "held_reasoning_snapshot" in retained_review["current_degradable_explanation_only"]
    held_boundary = retained_review["held_mainline_io_boundary_review"]
    assert held_boundary["status"] == "rl_retains_held_mainline_until_h3_or_current_behavior_source_formal_handoff"
    assert held_boundary["consumer_audit_status"] == "formal_consumers_found_keep_fields_until_h3_handoff_plan"
    assert "held_add" in held_boundary["current_rl_owned_held_action_family"]
    assert "target_position" in held_boundary["compat_signal_fields_not_final_decision"]
    assert "held_action_same_direction_assist" in held_boundary["already_downgraded_explanation_fields"]
    consumer_audit = held_boundary["consumer_audit"]
    assert consumer_audit["status"] == "completed_minimal_static_audit_keep_fields"
    assert "trading_plan_generation_service_order_builder" in consumer_audit["field_groups"]["target_position"]["formal_consumers"]
    assert "held_action_shadow_training_service" in consumer_audit["field_groups"]["action_hint"]["formal_consumers"]
    assert "team_seat_budget_and_evidence_snapshots" in consumer_audit["field_groups"]["seat_action_mode"]["formal_consumers"]
    assert consumer_audit["field_groups"]["held_action_family"]["current_decision"] == (
        "keep_rl_output_until_h3_or_current_behavior_source_contract_signed_out"
    )
    assert consumer_audit["field_rename_or_deletion_allowed_now"] is False
    assert held_boundary["current_output_stop_or_rename_allowed"] is False
    assert "held_action_family_can_stop_rl_output_now" in held_boundary["must_not_read_as"]
    assert output_contract["future_degradable_outputs"] == []
    assert {
        item["field"] for item in output_contract["downgraded_outputs_fields_retained"]
    } == {
        "selection_scores_raw",
        "confidence",
        "raw_strength",
        "effective_selection_score",
    }
    assert "ranked_symbols" in output_contract["not_degradable_now_outputs"]
    assert output_contract["downgrade_policy"] == (
        "responsibility_can_move_before_field_deletion;formal_behavior_change_requires_separate_signout"
    )
    strength_downgrade = output_contract["strength_explanation_downgrade_review"]
    assert strength_downgrade["status"] == "default_strength_explanation_responsibility_downgraded_fields_retained"
    assert strength_downgrade["scope"] == "confidence_raw_strength_effective_selection_score_only"
    assert strength_downgrade["handoff_owner"] == "effective_scores_rank_based_strength_supplier"
    assert "confidence" in strength_downgrade["allowed_changes"]
    assert "target_position" in strength_downgrade["forbidden_changes"]
    assert "effective_scores_deletion" in strength_downgrade["forbidden_changes"]
    assert strength_downgrade["field_deletion_allowed"] is False
    assert strength_downgrade["formal_behavior_change_allowed"] is False
    assert "team_behavior_confidence" in strength_downgrade["consumer_boundary"]["must_keep_behavior_backing_fields"]
    gap = output_contract["remaining_rl_burden_gap_summary"]
    assert gap["status"] == "partial_reduction_landed_mainline_burden_reduction_not_complete"
    assert "selection_scores_raw_runtime_input_removed_signal_trace_preserved" in gap["landed_reductions"]
    assert "effective_scores_rank_based_strength_wiring_landed_not_deletion" in gap["landed_reductions"]
    assert gap["future_degradable_candidates"] == []
    assert "confidence" in gap["downgraded_responsibilities_fields_retained"]
    assert "local_intended_target_position_before_position_sizing" in gap["long_term_retained_responsibilities"]
    assert "ranked_symbols" in gap["frozen_or_not_degradable_now"]
    assert gap["rl_mainline_burden_reduction_complete"] is False
    assert "rl_mainline_burden_reduction_done" in gap["must_not_read_as"]
    assert "target_position" in output_contract["stable_signal_outputs_keep_for_now"]
    assert "orders" in output_contract["downstream_owned_outputs_not_rl_default"]
    assert output_contract["current_allowed_reduction"] == "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
    serving_review = output_contract["serving_default_inputs_review"]
    assert serving_review["status"] == "current_phase_input_slimming_audited_no_serving_default_change"
    assert serving_review["already_slimmed_runtime_inputs"][0]["field"] == "selection_scores_raw"
    assert serving_review["already_slimmed_runtime_inputs"][1]["field"] == "portfolio_context"
    assert serving_review["already_slimmed_runtime_inputs"][1]["allowed_runtime_keys"] == "seat_state_snapshot".split()
    assert "policy_entry_final_target_or_scheduled_target_fields" in (
        serving_review["already_slimmed_runtime_inputs"][1]["blocked_feedback"]
    )
    assert "reward_observation_action_space_training_label_or_serving_default_inputs" in (
        serving_review["already_slimmed_runtime_inputs"][1]["blocked_feedback"]
    )
    assert serving_review["candidate_inputs_for_removal"] == []
    assert serving_review["formal_serving_default_change_allowed"] is False
    assert serving_review["orders_positions_or_target_position_change_allowed"] is False
    ws2_serving = serving_review["ws2_layered_review"]
    assert ws2_serving["status"] == "completed_no_serving_mainline_change"
    assert ws2_serving["model_change"] is False
    assert ws2_serving["training_change"] is False
    assert ws2_serving["latest_history_manifest_change"] is False
    assert ws2_serving["runtime_inputs_removed_now"] == []
    assert "selection_scores_raw" in ws2_serving["runtime_inputs_already_slimmed"]
    assert "effective_scores" in ws2_serving["runtime_inputs_keep_for_compat_or_fallback"]
    assert ws2_serving["observation_contract_decision"] == (
        "keep_current_observation_schema_no_feedback_from_downstream_decisions"
    )
    assert ws2_serving["training_label_decision"] == (
        "keep_current_training_label_contract_no_team_gate_or_posterior_or_h3_feedback"
    )
    assert ws2_serving["reward_decision"] == "not_reviewed_keep_frozen_until_ws6"
    assert ws2_serving["action_space_decision"] == "not_reviewed_keep_frozen_until_ws6"
    assert ws2_serving["formal_serving_mainline_change_allowed"] is False
    assert "effective_scores_can_be_deleted" in serving_review["must_not_read_as"]
    assert output_contract["downgraded_outputs_fields_retained"][1]["current_status"] == (
        "default_strength_explanation_responsibility_downgraded_keep_field"
    )
    assert output_contract["output_reduction_allowed"] is False
    assert output_contract["default_responsibility_expansion_allowed"] is False
    assert "target_position_or_action_hint_can_change" in output_contract["must_not_read_as"]
    assert "no_reward_change" in out["risk_bounds"]
    assert out["blockers"] == []
