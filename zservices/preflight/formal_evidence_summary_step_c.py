"""
文件路径：zservices/preflight/formal_evidence_summary_step_c.py
文件名：formal_evidence_summary_step_c.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 step_c 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypedDict

from zservices.preflight.formal_evidence_summary_core_compacts import (
    _extract_trader_final_score,
    _score_delta,
)
from zservices.preflight.formal_evidence_summary_rl_migration import (
    _clean_string_list,
    _next_required_action_for_selector_pair_review as _next_required_action_for_selector_pair_review,
    _zero_behavior_cleanup_allowed,
    _zero_behavior_cleanup_blockers,
)
from zservices.preflight.formal_evidence_summary_step_c_contracts import (
    _RL_STEP_C_FIELD_RESPONSIBILITY_USAGE,
    _RL_STEP_C_NEXT_APPLY_REASON_BY_FIELD,
    _RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS,
    _RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES,
    _SELECTOR_REPAIR_NEXT_HYPOTHESIS_TEMPLATES,
    FORMAL_SELECTOR_PRODUCTION_CANDIDATE_LABEL_DOMAIN_EXPERIMENTS,
    SELECTOR_PAIR_REVIEW_MATERIALITY_POLICY,
    SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD,
    SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD,
)
from zservices.preflight.formal_evidence_summary_utils import (
    RL_STEP_C_SYSTEM_REVIEW_FIELDS as _RL_STEP_C_SYSTEM_REVIEW_FIELDS,
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_int_legacy(value: object) -> int:
    if not value:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, str, bytes, bytearray)):
        return int(value)
    return 0


class StepCSystemGateSnapshot(TypedDict, total=False):
    offline_eval_status: str
    promotion_evidence_status: str
    profit_path_status: str
    rl_closure_readiness_status: str
    formal_mainline_change_allowed: bool
    profitability_gate_reason: str
    posterior_reason: str
    posterior_windows_used: int
    posterior_traders_ready_count: int
    rl_feedback_policy: str
    rl_closure_reason: str
    promotion_decision: str
    dominant_loss_layers: list[str]
    profitability_gate_core_horizons: list[str]
    rl_closure_current_evidence: dict[str, object]
    rl_closure_must_hold_before_reward_project: list[str]


def _build_rl_step_c_system_reviews_from_raw(raw_by_field: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    raw_reviews = raw_by_field if isinstance(raw_by_field, dict) else {}
    reviews: dict[str, dict[str, Any]] = {}
    for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS:
        compact = _build_rl_step_c_system_review_compact(raw_reviews.get(field))
        if isinstance(compact, dict):
            reviews[field] = compact
    return reviews


def _selector_pair_delta_materiality(delta: float | None, threshold: float) -> str:
    if delta is None:
        return "missing"
    if delta <= -threshold:
        return "material_negative"
    if delta >= threshold:
        return "material_positive"
    return "noise_band"


def _selector_record_matches_current_production(
    *,
    record: dict[str, Any],
    current_production: dict[str, Any],
) -> bool:
    targets = [
        str(item)
        for item in (record.get("target_traders") or [])
        if str(item or "").strip()
    ]
    if not targets:
        return False
    label_by_trader = _as_dict(current_production.get("label_version_by_trader"))
    scope_by_trader = _as_dict(current_production.get("feature_scope_by_trader"))
    label_code = str(
        record.get("trader_label_domain_experiment")
        or record.get("label_domain_experiment")
        or record.get("research_only_label_domain_experiment")
        or ""
    ).strip()
    label_code_variants = {label_code, label_code.removeprefix("selector_")} if label_code else set()
    if label_code_variants and all(
        any(variant and variant in str(label_by_trader.get(trader) or "") for variant in label_code_variants)
        for trader in targets
    ):
        return True
    scope_ids_by_trader: dict[str, str] = {}
    for item in list(record.get("change_items") or []):
        if not isinstance(item, dict) or not isinstance(item.get("scope_ids_by_trader"), dict):
            continue
        for trader, scope_id in item["scope_ids_by_trader"].items():
            scope_ids_by_trader[str(trader)] = str(scope_id)
    if scope_ids_by_trader and all(
        str(scope_by_trader.get(trader) or "") == str(scope_ids_by_trader.get(trader) or "")
        for trader in targets
    ):
        return True
    return False


def _selector_pair_review_materiality_thresholds() -> dict[str, float]:
    return {
        "weighted_top10_avg_return": SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD,
        "weighted_total_score": SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD,
    }


def _build_selector_pair_not_run_review(trader_type: str) -> dict[str, Any]:
    return {
        "trader_type": trader_type,
        "review_status": "not_run",
        "adoption_recommendation": "run_paired_selector_repair_before_adopt",
        "pair_review_materiality_policy": SELECTOR_PAIR_REVIEW_MATERIALITY_POLICY,
        "top10_delta_materiality": "missing",
        "total_score_delta_materiality": "missing",
        "materiality_thresholds": _selector_pair_review_materiality_thresholds(),
        "paired_control_run_id": "",
        "candidate_run_id": "",
        "baseline_run_id": "",
    }


def _build_selector_pair_adopted_review(
    *,
    trader_type: str,
    candidate: dict[str, Any],
    candidate_score: Mapping[str, object],
    pair_id: str,
) -> dict[str, Any]:
    return {
        "trader_type": trader_type,
        "review_status": "adopted_in_current_production",
        "adoption_recommendation": "already_adopted_in_current_production",
        "pair_review_materiality_policy": SELECTOR_PAIR_REVIEW_MATERIALITY_POLICY,
        "top10_delta_materiality": "already_adopted",
        "total_score_delta_materiality": "already_adopted",
        "materiality_thresholds": _selector_pair_review_materiality_thresholds(),
        "experiment_domain": str(candidate.get("experiment_domain") or ""),
        "label_domain_experiment": str(candidate.get("label_domain_experiment") or ""),
        "trader_label_domain_experiment": str(candidate.get("trader_label_domain_experiment") or ""),
        "feature_scope_experiment": str(candidate.get("feature_scope_experiment") or ""),
        "paired_control_run_id": pair_id,
        "candidate_role": str(candidate.get("paired_control_role") or ""),
        "candidate_run_id": str(candidate.get("run_id") or ""),
        "baseline_run_id": "",
        "candidate_record_status": str(candidate.get("record_status") or ""),
        "baseline_record_status": "",
        "candidate_reference_kind": str(candidate.get("reference_kind") or ""),
        "candidate_can_support_formal_adopt": bool(candidate.get("can_support_formal_adopt")),
        "candidate_research_only_label_domain_experiment": str(
            candidate.get("research_only_label_domain_experiment") or ""
        ),
        "candidate_weighted_top10_avg_return": candidate_score.get("weighted_top10_avg_return"),
        "baseline_weighted_top10_avg_return": None,
        "delta_weighted_top10_avg_return": None,
        "candidate_weighted_total_score": candidate_score.get("weighted_total_score"),
        "baseline_weighted_total_score": None,
        "delta_weighted_total_score": None,
        "candidate_quality_history_path": str(candidate.get("stock_selection_quality_history_path") or ""),
        "baseline_quality_history_path": "",
    }


def _selector_pair_review_decision(
    *,
    candidate: dict[str, Any],
    baseline_score: Mapping[str, object],
    top10_materiality: str,
    total_materiality: str,
) -> tuple[str, str]:
    if not baseline_score:
        return "missing_baseline", "do_not_adopt_until_baseline_pair_exists"
    if (
        top10_materiality == "material_positive"
        and total_materiality != "material_negative"
        and str(candidate.get("record_status") or "") == "research_only_tested_pending_review"
        and not bool(candidate.get("can_support_formal_adopt"))
    ):
        candidate_experiment = str(
            candidate.get("research_only_label_domain_experiment")
            or candidate.get("label_domain_experiment")
            or candidate.get("trader_label_domain_experiment")
            or ""
        ).strip()
        if candidate_experiment in FORMAL_SELECTOR_PRODUCTION_CANDIDATE_LABEL_DOMAIN_EXPERIMENTS:
            return "positive_ready_for_production_candidate", "manual_adopt_positive_manifest_to_production"
        return "positive_observe_until_formal_preset_exists", "observe_positive_until_formal_preset_exists"
    if top10_materiality == "material_negative":
        return "negative", "do_not_adopt"
    if top10_materiality == "material_positive" and total_materiality != "material_negative":
        return "positive_pending_review", "manual_review_required_before_adopt"
    if total_materiality == "material_negative":
        return "mixed_or_weak", "manual_review_required_before_adopt"
    return "neutral_or_noise", "design_next_hypothesis_or_keep_observing"


def _build_selector_pair_review_row(
    *,
    trader_type: str,
    candidate: dict[str, Any],
    baseline: dict[str, Any],
    candidate_score: Mapping[str, object],
    baseline_score: Mapping[str, object],
    pair_id: str,
) -> dict[str, Any]:
    top10_delta = _score_delta(candidate_score, baseline_score, "weighted_top10_avg_return")
    total_delta = _score_delta(candidate_score, baseline_score, "weighted_total_score")
    top10_materiality = _selector_pair_delta_materiality(
        top10_delta,
        SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD,
    )
    total_materiality = _selector_pair_delta_materiality(
        total_delta,
        SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD,
    )
    review_status, adoption = _selector_pair_review_decision(
        candidate=candidate,
        baseline_score=baseline_score,
        top10_materiality=top10_materiality,
        total_materiality=total_materiality,
    )
    return {
        "trader_type": trader_type,
        "review_status": review_status,
        "adoption_recommendation": adoption,
        "pair_review_materiality_policy": SELECTOR_PAIR_REVIEW_MATERIALITY_POLICY,
        "top10_delta_materiality": top10_materiality,
        "total_score_delta_materiality": total_materiality,
        "materiality_thresholds": _selector_pair_review_materiality_thresholds(),
        "experiment_domain": str(candidate.get("experiment_domain") or ""),
        "label_domain_experiment": str(candidate.get("label_domain_experiment") or ""),
        "trader_label_domain_experiment": str(candidate.get("trader_label_domain_experiment") or ""),
        "feature_scope_experiment": str(candidate.get("feature_scope_experiment") or ""),
        "paired_control_run_id": pair_id,
        "candidate_role": str(candidate.get("paired_control_role") or ""),
        "candidate_run_id": str(candidate.get("run_id") or ""),
        "baseline_run_id": str(baseline.get("run_id") or "") if isinstance(baseline, dict) else "",
        "candidate_record_status": str(candidate.get("record_status") or ""),
        "baseline_record_status": str(baseline.get("record_status") or "") if isinstance(baseline, dict) else "",
        "candidate_reference_kind": str(candidate.get("reference_kind") or ""),
        "candidate_can_support_formal_adopt": bool(candidate.get("can_support_formal_adopt")),
        "candidate_research_only_label_domain_experiment": str(
            candidate.get("research_only_label_domain_experiment") or ""
        ),
        "candidate_weighted_top10_avg_return": candidate_score.get("weighted_top10_avg_return"),
        "baseline_weighted_top10_avg_return": baseline_score.get("weighted_top10_avg_return"),
        "delta_weighted_top10_avg_return": top10_delta,
        "candidate_weighted_total_score": candidate_score.get("weighted_total_score"),
        "baseline_weighted_total_score": baseline_score.get("weighted_total_score"),
        "delta_weighted_total_score": total_delta,
        "candidate_quality_history_path": str(candidate.get("stock_selection_quality_history_path") or ""),
        "baseline_quality_history_path": (
            str(baseline.get("stock_selection_quality_history_path") or "")
            if isinstance(baseline, dict)
            else ""
        ),
    }


def _build_selector_repair_pair_reviews(
    *,
    stock_selector_factor_matrix: dict[str, Any] | None,
    selected_repair_traders: list[str],
) -> list[dict[str, Any]]:
    matrix = stock_selector_factor_matrix if isinstance(stock_selector_factor_matrix, dict) else {}
    records = matrix.get("experiment_records") if isinstance(matrix.get("experiment_records"), list) else []
    current_production = _as_dict(matrix.get("current_production"))
    if not records or not selected_repair_traders:
        return []

    records_by_pair_role: dict[tuple[str, str], dict[str, Any]] = {}
    candidate_records: list[dict[str, Any]] = []
    selected_set = {str(item) for item in selected_repair_traders if str(item or "").strip()}
    for record in records:
        if not isinstance(record, dict):
            continue
        pair_id = str(record.get("paired_control_run_id") or "")
        role = str(record.get("paired_control_role") or "")
        if pair_id and role:
            records_by_pair_role[(pair_id, role)] = record
        targets = [
            str(item)
            for item in (record.get("target_traders") or [])
            if str(item or "").strip()
        ]
        if not targets or not selected_set.intersection(targets):
            continue
        if role == "baseline_shared":
            continue
        candidate_records.append(record)

    latest_by_trader: dict[str, dict[str, Any]] = {}
    for record in sorted(
        candidate_records,
        key=lambda item: str(item.get("generated_at") or ""),
        reverse=True,
    ):
        targets = [
            str(item)
            for item in (record.get("target_traders") or [])
            if str(item or "").strip()
        ]
        for trader_type in targets:
            if trader_type not in selected_set or trader_type in latest_by_trader:
                continue
            latest_by_trader[trader_type] = record

    reviews: list[dict[str, Any]] = []
    for trader_type in selected_repair_traders:
        trader_type = str(trader_type or "")
        if not trader_type:
            continue
        candidate = latest_by_trader.get(trader_type)
        if not isinstance(candidate, dict):
            reviews.append(_build_selector_pair_not_run_review(trader_type))
            continue
        pair_id = str(candidate.get("paired_control_run_id") or "")
        candidate_score = _extract_trader_final_score(candidate, trader_type)
        if _selector_record_matches_current_production(
            record=candidate,
            current_production=current_production,
        ):
            reviews.append(
                _build_selector_pair_adopted_review(
                    trader_type=trader_type,
                    candidate=candidate,
                    candidate_score=candidate_score,
                    pair_id=pair_id,
                )
            )
            continue
        baseline = records_by_pair_role.get((pair_id, "baseline_shared"), {})
        baseline_score = _extract_trader_final_score(baseline, trader_type) if isinstance(baseline, dict) else {}
        reviews.append(
            _build_selector_pair_review_row(
                trader_type=trader_type,
                candidate=candidate,
                baseline=baseline if isinstance(baseline, dict) else {},
                candidate_score=candidate_score,
                baseline_score=baseline_score,
                pair_id=pair_id,
            )
        )
    return reviews


def _build_selector_repair_production_candidates(
    *,
    pair_reviews: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in pair_reviews:
        if not isinstance(row, dict):
            continue
        if str(row.get("adoption_recommendation") or "") != "manual_adopt_positive_manifest_to_production":
            continue
        out.append(
            {
                "trader_type": str(row.get("trader_type") or ""),
                "hypothesis_id": str(
                    row.get("candidate_research_only_label_domain_experiment")
                    or row.get("label_domain_experiment")
                    or row.get("trader_label_domain_experiment")
                    or ""
                ),
                "source_run_id": str(row.get("candidate_run_id") or ""),
                "paired_control_run_id": str(row.get("paired_control_run_id") or ""),
                "candidate_record_status": str(row.get("candidate_record_status") or ""),
                "candidate_reference_kind": str(row.get("candidate_reference_kind") or ""),
                "candidate_can_support_formal_adopt": bool(row.get("candidate_can_support_formal_adopt")),
                "delta_weighted_top10_avg_return": row.get("delta_weighted_top10_avg_return"),
                "delta_weighted_total_score": row.get("delta_weighted_total_score"),
                "top10_delta_materiality": str(row.get("top10_delta_materiality") or ""),
                "total_score_delta_materiality": str(row.get("total_score_delta_materiality") or ""),
                "next_required_action": "manual_adopt_positive_manifest_to_production",
                "production_candidate_reason": "research_only paired control 已材料性正向，且正式 preset 已补齐；允许进入人工显式 adopt",
                "adopt_blockers": [
                    "manual_adopt_not_executed_yet",
                    "rollback_manifest_must_remain_available",
                ],
            }
        )
    return out


def _build_selector_repair_next_hypotheses(
    *,
    selected_repair_traders: list[str],
    rejected_pair_reviews: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rejected_traders = {
        str(row.get("trader_type") or "")
        for row in rejected_pair_reviews
        if isinstance(row, dict) and str(row.get("trader_type") or "")
    }
    out: list[dict[str, Any]] = []
    for trader_type in selected_repair_traders:
        trader_type = str(trader_type or "")
        if not trader_type or trader_type not in rejected_traders:
            continue
        template = _SELECTOR_REPAIR_NEXT_HYPOTHESIS_TEMPLATES.get(trader_type)
        if not isinstance(template, dict):
            continue
        out.append(
            {
                "trader_type": trader_type,
                "hypothesis_id": str(template.get("hypothesis_id") or ""),
                "target_failure": str(template.get("target_failure") or ""),
                "intended_behavior": str(template.get("intended_behavior") or ""),
                "proposed_change_kind": str(template.get("proposed_change_kind") or ""),
                "business_reason": str(template.get("business_reason") or ""),
                "proposed_label_contract": (
                    dict(template.get("proposed_label_contract") or {})
                    if isinstance(template.get("proposed_label_contract"), dict)
                    else {}
                ),
                "implementation_prerequisites": [
                    str(item)
                    for item in (template.get("implementation_prerequisites") or [])
                    if str(item or "").strip()
                ],
                "paired_control_batch_candidates": [
                    dict(item)
                    for item in (template.get("paired_control_batch_candidates") or [])
                    if isinstance(item, dict)
                ],
                "research_only_precheck": (
                    dict(template.get("research_only_precheck") or {})
                    if isinstance(template.get("research_only_precheck"), dict)
                    else {}
                ),
                "formal_preset_precheck": (
                    dict(template.get("formal_preset_precheck") or {})
                    if isinstance(template.get("formal_preset_precheck"), dict)
                    else {}
                ),
                "acceptance_checks": [
                    str(item)
                    for item in (template.get("acceptance_checks") or [])
                    if str(item or "").strip()
                ],
                "stop_conditions": [
                    str(item)
                    for item in (template.get("stop_conditions") or [])
                    if str(item or "").strip()
                ],
                "forbidden_repeats": [
                    str(item)
                    for item in (template.get("forbidden_repeats") or [])
                    if str(item or "").strip()
                ],
                "implementation_status": str(
                    template.get("implementation_status") or "implemented_preset_pending_paired_control"
                ),
                "formal_selector_registry_change_allowed": bool(
                    template.get("formal_selector_registry_change_allowed", False)
                ),
                "training_run_allowed_without_contract_update": bool(
                    template.get("training_run_allowed_without_contract_update", False)
                ),
                "paired_control_training_allowed": bool(
                    template.get("paired_control_training_allowed", True)
                ),
                "research_execution_entry_ready": bool(
                    template.get("research_execution_entry_ready", False)
                ),
            }
        )
    return out


def _build_step_c_system_gate_snapshot(
    system_review_gate: Mapping[str, object],
    *,
    include_policy_details: bool,
    include_profitability_core_horizons: bool,
    include_rl_closure_details: bool,
) -> StepCSystemGateSnapshot:
    snapshot: StepCSystemGateSnapshot = {
        "offline_eval_status": str(system_review_gate.get("offline_eval_status") or ""),
        "promotion_evidence_status": str(system_review_gate.get("promotion_evidence_status") or ""),
        "profit_path_status": str(system_review_gate.get("profit_path_status") or ""),
        "rl_closure_readiness_status": str(system_review_gate.get("rl_closure_readiness_status") or ""),
        "formal_mainline_change_allowed": bool(system_review_gate.get("formal_mainline_change_allowed")),
        "profitability_gate_reason": str(system_review_gate.get("profitability_gate_reason") or ""),
        "posterior_reason": str(system_review_gate.get("posterior_reason") or ""),
        "posterior_windows_used": _as_int_legacy(system_review_gate.get("posterior_windows_used")),
        "posterior_traders_ready_count": _as_int_legacy(system_review_gate.get("posterior_traders_ready_count")),
    }
    if include_policy_details:
        snapshot["rl_feedback_policy"] = str(system_review_gate.get("rl_feedback_policy") or "")
        snapshot["rl_closure_reason"] = str(system_review_gate.get("rl_closure_reason") or "")
        snapshot["promotion_decision"] = str(system_review_gate.get("promotion_decision") or "")
        snapshot["dominant_loss_layers"] = _clean_string_list(system_review_gate.get("dominant_loss_layers"))
    if include_profitability_core_horizons:
        snapshot["profitability_gate_core_horizons"] = _clean_string_list(
            system_review_gate.get("profitability_gate_core_horizons")
        )
    if include_rl_closure_details:
        current_evidence = system_review_gate.get("rl_closure_current_evidence")
        snapshot["rl_closure_current_evidence"] = (
            {str(key): value for key, value in current_evidence.items()}
            if isinstance(current_evidence, dict)
            else {}
        )
        snapshot["rl_closure_must_hold_before_reward_project"] = _clean_string_list(
            system_review_gate.get("rl_closure_must_hold_before_reward_project")
        )
    return snapshot


def _select_rl_step_c_next_apply_candidate(
    reviews: dict[str, Any],
) -> tuple[str, dict[str, Any], list[str], list[str], list[str]] | None:
    selected_field = ""
    selected_review: dict[str, Any] | None = None
    reviewed_fields: list[str] = []
    ready_fields: list[str] = []
    capability_ready_fields: list[str] = []
    for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS:
        row = reviews.get(field)
        if not isinstance(row, dict):
            continue
        reviewed_fields.append(field)
        row_apply_path_status = str(row.get("apply_path_status") or "")
        if bool(row.get("capability_migration_ready", row.get("ready_for_deletion_discussion"))) or row_apply_path_status in {
            "ready_for_zero_behavior_cleanup",
            "ready_for_bounded_transfer_review",
            "ready_for_capital_behavior_review",
        }:
            capability_ready_fields.append(field)
        if bool(row.get("ready_for_formal_deletion")) or row_apply_path_status == "ready_for_capital_behavior_review":
            ready_fields.append(field)
            continue
        if selected_review is None:
            selected_field = field
            selected_review = row
    if selected_review is None:
        if not reviewed_fields:
            return None
        selected_field = reviewed_fields[-1]
        selected_review = _as_dict(reviews.get(selected_field))
    return selected_field, selected_review, reviewed_fields, ready_fields, capability_ready_fields


def _infer_rl_step_c_apply_path(
    selected_review: dict[str, Any],
    *,
    zero_behavior_apply_allowed: bool,
    formal_behavior_apply_allowed: bool,
    ready_for_formal_deletion: bool,
    capability_migration_ready: bool,
) -> str:
    apply_path = str(selected_review.get("apply_path") or "")
    if apply_path:
        return apply_path
    if zero_behavior_apply_allowed:
        return "readonly_or_zero_behavior"
    if formal_behavior_apply_allowed or ready_for_formal_deletion:
        return "capital_behavior_change"
    if capability_migration_ready:
        return "bounded_responsibility_transfer"
    return "readonly_or_zero_behavior"


def _build_rl_step_c_path_blockers(
    *,
    apply_path: str,
    selected_review: dict[str, Any],
    hard_blockers: list[str],
    formal_behavior_blockers: list[str],
    money_gate_blockers: list[str],
    zero_behavior_blockers: list[str],
    compare_failures: list[str],
) -> list[str]:
    path_blockers = [
        str(item or "") for item in (selected_review.get("path_blockers") or []) if str(item or "").strip()
    ]
    if str(selected_review.get("apply_path_status") or "") == "ready_for_bounded_transfer_review":
        return path_blockers
    if path_blockers:
        return path_blockers
    if apply_path == "readonly_or_zero_behavior":
        return zero_behavior_blockers or compare_failures
    if apply_path == "bounded_responsibility_transfer":
        return formal_behavior_blockers or hard_blockers or money_gate_blockers
    if apply_path == "capital_behavior_change":
        return money_gate_blockers or formal_behavior_blockers or hard_blockers
    return path_blockers


def _infer_rl_step_c_apply_path_status(
    selected_review: dict[str, Any],
    *,
    apply_path: str,
    zero_behavior_apply_allowed: bool,
    formal_behavior_apply_allowed: bool,
    path_blockers: list[str],
    system_review_status: str,
) -> str:
    apply_path_status = str(selected_review.get("apply_path_status") or "")
    if apply_path_status:
        return apply_path_status
    if apply_path == "readonly_or_zero_behavior" and zero_behavior_apply_allowed:
        return "ready_for_zero_behavior_cleanup"
    if apply_path == "readonly_or_zero_behavior" and path_blockers:
        return "blocked_by_local_compare"
    if apply_path == "bounded_responsibility_transfer" and not path_blockers:
        return "ready_for_bounded_transfer_review"
    if apply_path == "bounded_responsibility_transfer":
        return "blocked_by_system_evidence"
    if apply_path == "capital_behavior_change" and formal_behavior_apply_allowed:
        return "ready_for_capital_behavior_review"
    if apply_path == "capital_behavior_change":
        return "blocked_by_money_gate"
    if system_review_status == "pending":
        return "pending"
    return system_review_status or "missing"


def _build_rl_step_c_same_window_evidence_preparation(
    *,
    ready_for_formal_deletion: bool,
    apply_path_status: str,
    zero_behavior_apply_allowed: bool,
    capability_migration_ready: bool,
    apply_path: str,
    local_shadow: dict[str, Any],
    system_review_gate: dict[str, Any],
    formal_behavior_blockers: list[str],
    hard_blockers: list[str],
    money_gate_blockers: list[str],
    capability_blockers: list[str],
    compare_failures: list[str],
) -> dict[str, Any]:
    if ready_for_formal_deletion or apply_path_status == "ready_for_capital_behavior_review":
        return {
            "status": "not_needed",
            "summary": "当前字段已到对应路径准入阶段；继续按 apply_path 判断，不得把准入摘要误读成 RL 主线放权。",
            "required_sources": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES),
            "required_checks": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS),
            "open_blockers": [],
            "local_shadow_ready": True,
            "system_gate_snapshot": _build_step_c_system_gate_snapshot(
                system_review_gate,
                include_policy_details=True,
                include_profitability_core_horizons=True,
                include_rl_closure_details=True,
            ),
        }
    if zero_behavior_apply_allowed or apply_path_status == "ready_for_zero_behavior_cleanup":
        return {
            "status": "not_needed_for_zero_behavior_apply",
            "summary": "零行为影响已放行；本次只允许做不改变正式交易结果的 serving 瘦身，Money Gate 不再作为阻断。",
            "required_sources": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES),
            "required_checks": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS),
            "open_blockers": [],
            "money_gate_blockers": money_gate_blockers,
            "local_shadow_ready": True,
            "system_gate_snapshot": _build_step_c_system_gate_snapshot(
                system_review_gate,
                include_policy_details=True,
                include_profitability_core_horizons=True,
                include_rl_closure_details=False,
            ),
        }
    if capability_migration_ready or apply_path == "bounded_responsibility_transfer":
        return {
            "status": "required",
            "summary": "有界职责迁移评审已可读；下一步只做人工评审或补正式行为证据，不得解读为可删除正式 RL serving 输入。",
            "required_sources": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES),
            "required_checks": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS),
            "open_blockers": formal_behavior_blockers or hard_blockers,
            "money_gate_blockers": money_gate_blockers,
            "local_shadow_ready": bool(
                str(local_shadow.get("status") or "") == "ready"
                and int(local_shadow.get("traders_total") or 0) > 0
                and int(local_shadow.get("local_shadow_passed_count") or 0) == int(local_shadow.get("traders_with_summary") or 0)
                and int(local_shadow.get("unexpected_difference_symbol_count_total") or 0) == 0
            ),
            "system_gate_snapshot": _build_step_c_system_gate_snapshot(
                system_review_gate,
                include_policy_details=True,
                include_profitability_core_horizons=True,
                include_rl_closure_details=True,
            ),
        }
    if compare_failures:
        return {
            "status": "blocked_by_compare_failures",
            "summary": "当前连局部 shadow 对照都没完全站稳，先修 compare_failures，再谈同窗口系统级证据。",
            "required_sources": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES),
            "required_checks": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS),
            "open_blockers": capability_blockers or compare_failures,
            "money_gate_blockers": money_gate_blockers,
            "local_shadow_ready": False,
            "system_gate_snapshot": _build_step_c_system_gate_snapshot(
                system_review_gate,
                include_policy_details=False,
                include_profitability_core_horizons=False,
                include_rl_closure_details=False,
            ),
        }
    return {
        "status": "pending_review",
        "summary": "当前还没进入同窗口系统级证据准备阶段，先完成现有 Step C 复核卡所需的基础复核。",
        "required_sources": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES),
        "required_checks": list(_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS),
        "open_blockers": capability_blockers or formal_behavior_blockers or compare_failures,
        "money_gate_blockers": money_gate_blockers,
        "local_shadow_ready": False,
        "system_gate_snapshot": _build_step_c_system_gate_snapshot(
            system_review_gate,
            include_policy_details=False,
            include_profitability_core_horizons=False,
            include_rl_closure_details=False,
        ),
    }


def _build_rl_step_c_path_read(
    *,
    field: str,
    apply_path: str,
    apply_path_status: str,
) -> dict[str, Any]:
    if field == "selection_scores_raw" and apply_path_status == "ready_for_zero_behavior_cleanup":
        return {
            "path_read": "zero_behavior_cleanup_runtime_input_removed_trace_preserved",
            "path_human_read": "selection_scores_raw 只允许零行为 runtime 入参瘦身，正式 signal 留痕保留",
            "must_not_read_as": [
                "rl_mainline_released",
                "formal_behavior_change_allowed",
                "all_rl_burden_reduction_completed",
            ],
        }
    if field == "effective_scores" and apply_path_status == "ready_for_bounded_transfer_review":
        return {
            "path_read": "bounded_transfer_manual_review_not_deletion",
            "path_human_read": "effective_scores 只允许人工评审强弱解释供货方，不允许删除正式 RL serving 输入",
            "must_not_read_as": [
                "formal_deletion_allowed",
                "orders_or_positions_change_allowed",
                "rl_mainline_released",
            ],
        }
    if field == "ranked_symbols":
        return {
            "path_read": "readonly_shadow_blocked_no_deletion_no_transfer",
            "path_human_read": "ranked_symbols 仍是只读 shadow 阻断，不允许删除、不允许迁移、不允许改正式行为",
            "must_not_read_as": [
                "candidate_order_can_be_removed",
                "bounded_transfer_review_allowed",
                "formal_behavior_change_allowed",
            ],
        }
    return {
        "path_read": f"{apply_path}:{apply_path_status}",
        "path_human_read": "按 apply_path 与 apply_path_status 继续复核，不得越过正式行为红线",
        "must_not_read_as": [
            "rl_mainline_released",
            "formal_behavior_change_allowed",
        ],
    }


def build_rl_step_c_next_apply_candidate_summary(
    reviews_by_field: dict[str, Any] | None,
) -> dict[str, Any] | None:
    reviews = reviews_by_field if isinstance(reviews_by_field, dict) else {}
    selection = _select_rl_step_c_next_apply_candidate(reviews)
    if selection is None:
        return None
    selected_field, selected_review, reviewed_fields, ready_fields, capability_ready_fields = selection

    system_review_status = str(selected_review.get("system_review_status") or "")
    ready_for_deletion_discussion = bool(selected_review.get("ready_for_deletion_discussion"))
    ready_for_formal_deletion = bool(selected_review.get("ready_for_formal_deletion"))
    capability_migration_ready = bool(
        selected_review.get("capability_migration_ready", ready_for_deletion_discussion)
    )
    formal_behavior_apply_allowed = bool(
        selected_review.get("formal_behavior_apply_allowed", ready_for_formal_deletion)
    )
    zero_behavior_cleanup_allowed = _zero_behavior_cleanup_allowed(selected_review)
    capability_scope = str(selected_review.get("capability_scope") or "")
    replacement_owner_module = str(selected_review.get("replacement_owner_module") or "")
    field_weight = str(selected_review.get("field_weight") or "")
    apply_path = _infer_rl_step_c_apply_path(
        selected_review,
        zero_behavior_apply_allowed=zero_behavior_cleanup_allowed,
        formal_behavior_apply_allowed=formal_behavior_apply_allowed,
        ready_for_formal_deletion=ready_for_formal_deletion,
        capability_migration_ready=capability_migration_ready,
    )
    apply_path_status = str(selected_review.get("apply_path_status") or "")
    if apply_path_status == "ready_for_zero_behavior_cleanup":
        request_status = "zero_behavior_ready_for_apply"
        next_action = "apply_zero_behavior_serving_cleanup"
    elif apply_path_status == "ready_for_bounded_transfer_review":
        request_status = "bounded_transfer_ready_for_review"
        next_action = "review_bounded_responsibility_transfer"
    elif apply_path_status == "ready_for_capital_behavior_review":
        request_status = "ready_for_manual_deletion_request"
        next_action = "manual_review_formal_deletion_candidate"
    elif apply_path_status == "blocked_by_contract_sequence":
        request_status = "blocked_by_contract_sequence"
        next_action = "keep_heavy_field_shadow_only_until_contract_updates"
    elif apply_path_status.startswith("blocked"):
        request_status = "blocked"
        next_action = "fix_apply_path_blockers"
    elif formal_behavior_apply_allowed or system_review_status == "passed":
        request_status = "ready_for_manual_deletion_request"
        next_action = "manual_review_formal_deletion_candidate"
    elif zero_behavior_cleanup_allowed:
        request_status = "zero_behavior_ready_for_apply"
        next_action = "apply_zero_behavior_serving_cleanup"
    elif capability_migration_ready and not formal_behavior_apply_allowed:
        request_status = "capability_ready_waiting_formal_behavior_gate"
        next_action = "keep_capability_migration_ready_wait_formal_behavior_gate"
    elif system_review_status == "blocked":
        request_status = "blocked"
        next_action = "fix_system_review_blockers_before_formal_deletion"
    elif system_review_status == "failed":
        request_status = "failed"
        next_action = "fix_compare_failures_before_formal_deletion"
    elif system_review_status == "pending":
        request_status = "pending"
        next_action = "complete_pending_evidence_before_formal_deletion"
    else:
        request_status = "missing"
        next_action = "inspect_step_c_system_review_first"

    local_shadow = _as_dict(selected_review.get("local_shadow"))
    bounded_transfer_review = _as_dict(selected_review.get("bounded_transfer_review"))
    system_review_gate = _as_dict(selected_review.get("system_review_gate"))
    hard_blockers = [str(item or "") for item in (selected_review.get("hard_blockers") or []) if str(item or "").strip()]
    formal_behavior_blockers = [
        str(item or "")
        for item in (selected_review.get("formal_behavior_blockers") or hard_blockers)
        if str(item or "").strip()
    ]
    money_gate_blockers = [
        str(item or "") for item in (selected_review.get("money_gate_blockers") or []) if str(item or "").strip()
    ]
    zero_behavior_blockers = _zero_behavior_cleanup_blockers(selected_review)
    capability_blockers = [
        str(item or "") for item in (selected_review.get("capability_blockers") or []) if str(item or "").strip()
    ]
    compare_failures = [
        str(item or "") for item in (selected_review.get("compare_failures") or []) if str(item or "").strip()
    ]
    path_blockers = _build_rl_step_c_path_blockers(
        apply_path=apply_path,
        selected_review=selected_review,
        hard_blockers=hard_blockers,
        formal_behavior_blockers=formal_behavior_blockers,
        money_gate_blockers=money_gate_blockers,
        zero_behavior_blockers=zero_behavior_blockers,
        compare_failures=compare_failures,
    )
    apply_path_status = _infer_rl_step_c_apply_path_status(
        selected_review,
        apply_path=apply_path,
        zero_behavior_apply_allowed=zero_behavior_cleanup_allowed,
        formal_behavior_apply_allowed=formal_behavior_apply_allowed,
        path_blockers=path_blockers,
        system_review_status=system_review_status,
    )
    same_window_evidence_preparation = _build_rl_step_c_same_window_evidence_preparation(
        ready_for_formal_deletion=ready_for_formal_deletion,
        apply_path_status=apply_path_status,
        zero_behavior_apply_allowed=zero_behavior_cleanup_allowed,
        capability_migration_ready=capability_migration_ready,
        apply_path=apply_path,
        local_shadow=local_shadow,
        system_review_gate=system_review_gate,
        formal_behavior_blockers=formal_behavior_blockers,
        hard_blockers=hard_blockers,
        money_gate_blockers=money_gate_blockers,
        capability_blockers=capability_blockers,
        compare_failures=compare_failures,
    )
    field_name = str(selected_review.get("field") or selected_field)
    path_read = _build_rl_step_c_path_read(
        field=field_name,
        apply_path=apply_path,
        apply_path_status=apply_path_status,
    )

    return {
        "apply_path": apply_path,
        "apply_path_status": apply_path_status,
        "request_status": request_status,
        "field": field_name,
        **path_read,
        "capability_scope": capability_scope,
        "replacement_owner_module": replacement_owner_module,
        "field_weight": field_weight,
        "path_blockers": path_blockers,
        "system_review_status": system_review_status,
        "ready_for_deletion_discussion": ready_for_deletion_discussion,
        "ready_for_formal_deletion": ready_for_formal_deletion,
        "blocking_reason": str(selected_review.get("blocking_reason") or ""),
        "manual_decision_required": bool(
            apply_path_status
            in {
                "ready_for_zero_behavior_cleanup",
                "ready_for_bounded_transfer_review",
                "ready_for_capital_behavior_review",
            }
            or system_review_status == "passed"
        ),
        "why_this_next": str(
            _RL_STEP_C_NEXT_APPLY_REASON_BY_FIELD.get(selected_field) or "follow_contract_order"
        ),
        "next_action": next_action,
        "bounded_transfer_review": dict(bounded_transfer_review),
        "same_window_evidence_preparation": same_window_evidence_preparation,
        "candidate_order": list(_RL_STEP_C_SYSTEM_REVIEW_FIELDS),
        "reviewed_fields": reviewed_fields,
        "ready_fields": ready_fields,
        "capability_ready_fields": capability_ready_fields,
        "headline": (
            f"Step C 下一条路径复核固定先看 {field_name}；"
            f"path_read={path_read['path_read']}；"
            f"apply_path={apply_path}；"
            f"apply_path_status={apply_path_status}。"
        ),
    }


def build_upstream_selection_repair_priority_summary(rootcause: dict[str, Any] | None) -> dict[str, Any]:
    rootcause_dict = _as_dict(rootcause)
    quality_section = _as_dict(rootcause_dict.get("quality_section"))
    priority = _as_dict(quality_section.get("upstream_selection_repair_priority"))
    if priority:
        raw_rows = priority.get("priority_rows")
        rows = raw_rows if isinstance(raw_rows, list) else []
        return {
            "status": str(priority.get("status") or "ready"),
            "summary_line": str(priority.get("summary_line") or ""),
            "priority_rule": str(priority.get("priority_rule") or ""),
            "priority_rows": [
                {
                    "trader_type": str(row.get("trader_type") or ""),
                    "priority_tier": str(row.get("priority_tier") or ""),
                    "blocking_horizons": list(row.get("blocking_horizons") or []),
                    "tail_negative_signal_count": int(row.get("tail_negative_signal_count") or 0),
                    "tail_negative_weeks": int(row.get("tail_negative_weeks") or 0),
                    "avg_tail_cand_minus_eq_ret": row.get("avg_tail_cand_minus_eq_ret"),
                    "weighted_top10_avg_return": row.get("weighted_top10_avg_return"),
                    "weighted_rank_ic_mean": row.get("weighted_rank_ic_mean"),
                    "money_first_status": str(row.get("money_first_status") or ""),
                    "reason": str(row.get("reason") or ""),
                    "next_focus": str(row.get("next_focus") or ""),
                    "best_regime_hint": (
                        dict(row.get("best_regime_hint") or {})
                        if isinstance(row.get("best_regime_hint"), dict)
                        else {}
                    ),
                }
                for row in rows[:4]
                if isinstance(row, dict)
            ],
        }
    return {
        "status": "missing",
        "summary_line": "缺少 upstream selection repair priority。",
        "priority_rule": "",
        "priority_rows": [],
    }


def _build_selector_capability_top_weaknesses(
    *,
    priority_rows: list[Any],
    per_trader: dict[str, Any],
) -> list[dict[str, Any]]:
    top_weaknesses: list[dict[str, Any]] = []
    for row in priority_rows[:2]:
        if not isinstance(row, dict):
            continue
        trader_type = str(row.get("trader_type") or "")
        if not trader_type:
            continue
        weighted_return = row.get("weighted_top10_avg_return")
        money_first_status = str(row.get("money_first_status") or "")
        weakness_type = (
            "selector_money_first_negative"
            if money_first_status == "negative"
            else "promotion_tail_priority"
        )
        top_weaknesses.append(
            {
                "trader_type": trader_type,
                "priority_tier": str(row.get("priority_tier") or ""),
                "weakness_type": weakness_type,
                "blocking_horizons": list(row.get("blocking_horizons") or []),
                "tail_negative_weeks": int(row.get("tail_negative_weeks") or 0),
                "weighted_top10_avg_return": weighted_return,
                "weighted_rank_ic_mean": row.get("weighted_rank_ic_mean"),
                "money_first_status": money_first_status,
                "style_fit_bucket": (
                    str((per_trader.get(trader_type) or {}).get("style_fit_bucket") or "")
                    if isinstance(per_trader.get(trader_type), dict)
                    else ""
                ),
                "reason": str(row.get("reason") or ""),
                "next_focus": str(row.get("next_focus") or ""),
            }
        )
    return top_weaknesses


def _resolve_selector_pair_review_next_step(
    *,
    ready: bool,
    selected_repair_traders: list[str],
    pair_reviews: list[dict[str, Any]],
    production_candidates: list[dict[str, Any]],
    negative_pair_reviews: list[dict[str, Any]],
    adopted_pair_reviews: list[dict[str, Any]],
) -> tuple[str, str]:
    has_pair_review = bool(pair_reviews)
    if production_candidates and negative_pair_reviews:
        return "manual_adopt_positive_candidates_and_record_negative_pairs", "mixed_positive_candidate_and_negative"
    if production_candidates:
        return "manual_adopt_positive_manifest_to_production", "positive_ready_for_production_candidate"
    if negative_pair_reviews and len(negative_pair_reviews) >= len(selected_repair_traders):
        return "design_next_selector_repair_hypothesis_for_negative_pairs", "latest_selected_pairs_negative"
    if negative_pair_reviews:
        return "do_not_adopt_negative_pairs_and_continue_remaining_selector_repair_pairs", "negative_pair_evidence_present"
    if adopted_pair_reviews and len(adopted_pair_reviews) >= len(selected_repair_traders):
        return "monitor_current_selector_production_effect", "selected_pairs_already_in_current_production"
    if adopted_pair_reviews:
        return "monitor_adopted_pairs_and_continue_remaining_selector_repair_pairs", "adopted_pair_evidence_present"
    if has_pair_review:
        return "review_selector_repair_pair_evidence_before_any_adopt", "pair_evidence_present_pending_review"
    recommended_next_action = (
        "run_existing_selector_quality_repair_pair_for_selected_repair_traders"
        if ready
        else "complete_existing_layer_1_evidence_first"
    )
    return recommended_next_action, "no_selected_pair_review_yet"


def _build_step_c_field_matrix_for_overview(
    rl_step_c_system_reviews: dict[str, Any] | None,
) -> dict[str, Any]:
    reviews = rl_step_c_system_reviews if isinstance(rl_step_c_system_reviews, dict) else {}
    by_field: dict[str, dict[str, Any]] = {}
    for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS:
        row = _as_dict(reviews.get(field))
        responsibility_usage = _RL_STEP_C_FIELD_RESPONSIBILITY_USAGE[field]
        apply_path_status = str(row.get("apply_path_status") or "missing")
        if field == "ranked_symbols" and isinstance(row.get("ranked_symbols_blocking_review"), dict):
            ranked_symbols_blocking_review = _as_dict(row.get("ranked_symbols_blocking_review"))
            field_status = str(
                ranked_symbols_blocking_review.get("status")
                or "formal_owner_handoff_applied_keep_field_for_trace"
            )
            action_allowed = "formal_owner_handoff_applied_no_deletion"
        elif field == "effective_scores" and apply_path_status == "ready_for_bounded_transfer_review":
            field_status = "bounded_strength_supplier_formal_wiring_landed_not_deletion"
            action_allowed = "formal_strength_wiring_only_not_deletion"
        elif apply_path_status == "ready_for_bounded_transfer_review":
            field_status = "bounded_transfer_review_ready_not_deletion"
            action_allowed = "manual_review_only"
        elif field == "selection_scores_raw" and apply_path_status == "ready_for_zero_behavior_cleanup":
            field_status = "zero_behavior_cleanup_applied"
            action_allowed = "runtime_input_removed_output_trace_preserved"
        elif apply_path_status == "ready_for_zero_behavior_cleanup":
            field_status = "zero_behavior_cleanup_ready"
            action_allowed = "zero_behavior_cleanup_only"
        elif apply_path_status == "missing":
            field_status = "missing_system_review"
            action_allowed = "inspect_system_review_first"
        else:
            field_status = "blocked_or_pending"
            action_allowed = "keep_shadow_only"
        by_field[field] = {
            "field_status": field_status,
            "action_allowed": action_allowed,
            "apply_path": str(row.get("apply_path") or ""),
            "apply_path_status": apply_path_status,
            "system_review_status": str(row.get("system_review_status") or ""),
            "ready_for_formal_deletion": bool(row.get("ready_for_formal_deletion")),
            "formal_behavior_apply_allowed": bool(row.get("formal_behavior_apply_allowed")),
            "blocking_reason": str(row.get("blocking_reason") or ""),
            "path_blockers": _clean_string_list(row.get("path_blockers") or []),
            "responsibility_layers": list(responsibility_usage["responsibility_layers"]),
            "served_capabilities": list(responsibility_usage["served_capabilities"]),
            "retention_reasons": list(responsibility_usage["retention_reasons"]),
            "deletion_policy": str(responsibility_usage["deletion_policy"]),
            "field_reuse_human_read": str(responsibility_usage["human_read"]),
            "runtime_cleanup_contract": (
                "trader_rl_serving_adapter_drops_runtime_selection_scores_raw_preserves_signal_selection_score_raw"
                if field == "selection_scores_raw" and apply_path_status == "ready_for_zero_behavior_cleanup"
                else ""
            ),
        }
    final_status_summary = {
        "selection_scores_raw": {
            "final_read": "runtime_input_removed_output_trace_preserved",
            "human_read": "selection_scores_raw 已完成零行为 runtime 入参清理，正式 signal 留痕保留",
            "must_not_read_as": [
                "rl_mainline_released",
                "formal_behavior_change_allowed",
                "all_rl_burden_reduction_completed",
            ],
        },
        "effective_scores": {
            "final_read": "bounded_strength_supplier_formal_wiring_landed_not_deletion",
            "human_read": (
                "effective_scores_rank_based 已完成最小强弱解释字段 wiring；"
                "effective_scores 正式输入仍不可删除，订单仓位仍不可改"
            ),
            "must_not_read_as": [
                "formal_deletion_allowed",
                "orders_or_positions_change_allowed",
                "rl_mainline_released",
            ],
        },
        "ranked_symbols": {
            "final_read": "explicit_candidate_order_owner_handoff_guarded_not_deletion",
            "human_read": "ranked_symbols 只是在显式开关下完成候选顺序 owner handoff；字段仍保留给留痕和剩余消费者，不可删除、不可改真钱行为",
            "must_not_read_as": [
                "candidate_order_can_be_removed",
                "ranked_symbols_field_can_be_deleted",
                "formal_behavior_change_allowed",
            ],
        },
    }
    next_readonly_review_plan = {
        "status": "ranked_symbols_owner_handoff_applied_continue_remaining_consumer_cleanup",
        "scope": "step_c_remaining_rl_input_reduction_evidence_only",
        "current_landed_reduction": (
            "selection_scores_raw_runtime_input_removed_output_trace_preserved;"
            "effective_scores_rank_based_strength_wiring_landed"
        ),
        "ordered_next_fields": [
            "ranked_symbols",
        ],
        "by_field": {
            "effective_scores": {
                "current_read": str(by_field.get("effective_scores", {}).get("field_status") or ""),
                "next_allowed_action": "keep_formal_deletion_blocked_validate_plan_level_delta_only",
                "review_source": "rl_step_c_effective_scores_system_review_last.bounded_transfer_review",
                "success_condition": (
                    "formal_wiring_landed_and_allowed_changes_stay_within_"
                    "confidence_raw_strength_effective_selection_score"
                ),
                "still_forbidden": [
                    "delete_effective_scores_runtime_input",
                    "change_orders_or_positions",
                    "change_reward_observation_action_space_or_rl_training_label",
                    "claim_rl_mainline_released",
                ],
            },
            "ranked_symbols": {
                "current_read": str(by_field.get("ranked_symbols", {}).get("field_status") or ""),
                "next_allowed_action": "remaining_consumer_cleanup_before_field_deletion",
                "review_source": "rl_step_c_ranked_symbols_system_review_last.ranked_symbols_blocking_review",
                "success_condition": (
                    "formal_owner_handoff_applied_and_remaining_consumers_stop_reading_shadow_only_status"
                ),
                "still_forbidden": [
                    "delete_ranked_symbols_runtime_input",
                    "empty_candidate_pool",
                    "rewrite_orders_or_positions_from_candidate_order_handoff",
                    "change_orders_positions_reward_observation_action_space_or_rl_training_label",
                ],
            },
        },
        "formal_behavior_change_allowed": False,
        "ready_for_formal_deletion_allowed_now": False,
        "must_not_read_as": [
            "effective_scores_deletion_allowed",
            "ranked_symbols_deletion_allowed",
            "rl_mainline_released",
            "orders_or_positions_change_allowed",
        ],
        "headline": (
            "Step C 已完成 ranked_symbols 候选顺序 owner handoff；"
            "当前下一步是清理剩余消费者旧读法，仍不得删除字段或改变正式行为。"
        ),
    }
    ranked_symbols_review = _as_dict(reviews.get("ranked_symbols"))
    ranked_symbols_blocking_review = _as_dict(ranked_symbols_review.get("ranked_symbols_blocking_review"))
    ranked_symbols_precondition_recheck = _as_dict(
        ranked_symbols_blocking_review.get("readonly_precondition_recheck")
    )
    effective_scores_closure_for_ranked_symbols = _as_dict(
        ranked_symbols_precondition_recheck.get("effective_scores_review_closure")
    )
    readonly_acceptance_sources = {
        "effective_scores_manual_review_closure_readout": {
            "status": str(effective_scores_closure_for_ranked_symbols.get("status") or ""),
            "manual_review_acknowledged": bool(
                effective_scores_closure_for_ranked_symbols.get("manual_review_acknowledged")
            ),
            "required_ack_meaning": str(
                effective_scores_closure_for_ranked_symbols.get("required_ack_meaning") or ""
            ),
            "source": "ranked_symbols_blocking_review.readonly_precondition_recheck.effective_scores_review_closure",
            "deletion_allowed_after_closure": False,
            "formal_behavior_apply_allowed_after_closure": False,
        },
        "ranked_symbols_owner_handoff_precondition_recheck": {
            "status": str(ranked_symbols_precondition_recheck.get("status") or ""),
            "effective_scores_closure_visible": bool(
                ranked_symbols_precondition_recheck.get("effective_scores_closure_visible")
            ),
            "precondition_recheck_result": str(
                ranked_symbols_precondition_recheck.get("precondition_recheck_result") or ""
            ),
            "ranked_symbols_status_after_recheck": str(
                ranked_symbols_precondition_recheck.get("ranked_symbols_status_after_recheck") or ""
            ),
            "deletion_allowed_after_precondition_recheck": False,
            "bounded_transfer_review_allowed_after_precondition_recheck": True,
            "formal_behavior_apply_allowed_after_precondition_recheck": False,
        },
    }
    current_phase_freeze_confirmation = {
        "status": "closed_current_phase_keep_effective_scores_and_ranked_symbols_frozen",
        "effective_scores": {
            "field_status": str(by_field.get("effective_scores", {}).get("field_status") or ""),
            "freeze_decision": "keep_original_field_no_formal_deletion",
            "reason": "rank_based_strength_wiring_landed_but_effective_scores_still_has_formal_consumers_and_rollback_value",
            "deletion_allowed": False,
            "formal_behavior_apply_allowed": False,
        },
        "ranked_symbols": {
            "field_status": str(by_field.get("ranked_symbols", {}).get("field_status") or ""),
            "freeze_decision": "owner_handoff_applied_keep_field_for_trace",
            "reason": "candidate_order_owner_handoff_applied_but_remaining_consumers_still_need_trace_field",
            "deletion_allowed": False,
            "bounded_transfer_allowed": True,
            "formal_behavior_apply_allowed": False,
        },
        "current_phase_closure_decision": "stop_expanding_step_c_field_work_keep_existing_overview_only",
        "next_allowed_action": "no_new_step_c_readboard_no_field_deletion_no_formal_behavior_change",
        "must_not_read_as": [
            "effective_scores_can_be_deleted",
            "ranked_symbols_field_can_be_deleted",
            "rl_mainline_burden_reduction_done",
            "orders_or_positions_can_change",
            "reward_observation_action_space_serving_or_training_label_can_change",
        ],
    }
    return {
        "status": "embedded_in_existing_five_layer_overview",
        "new_readboard_added": False,
        "new_latest_or_history_added": False,
        "source": "rl_step_c_system_reviews",
        "field_reuse_policy": {
            "status": "existing_table_augmented_no_new_readboard",
            "rule": "responsibility_handoff_does_not_imply_field_deletion",
            "human_read": "一个字段可同时服务正式行为、只读诊断、审计留痕和回退；职责被接走后，只有删除条件也满足时才讨论删字段。",
            "deletion_requires": [
                "ready_for_formal_deletion_true",
                "formal_behavior_apply_allowed_scope_explicit",
                "no_formal_consumer_still_needs_trace_or_fallback",
                "orders_positions_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
            ],
        },
        "by_field": by_field,
        "final_status_summary": final_status_summary,
        "next_readonly_review_plan": next_readonly_review_plan,
        "readonly_acceptance_sources": readonly_acceptance_sources,
        "current_phase_freeze_confirmation": current_phase_freeze_confirmation,
        "misread_guardrails": [
            "selection_scores_raw_cleanup_is_not_rl_mainline_release",
            "effective_scores_review_is_not_formal_deletion",
            "ranked_symbols_owner_handoff_is_not_field_deletion",
        ],
        "read_order_hint": [
            "selection_scores_raw",
            "effective_scores",
            "ranked_symbols",
        ],
        "headline": (
            "Step C 三字段状态已合并进五层职责迁移总览："
            "selection_scores_raw 看零行为清理，effective_scores 看有界评审，ranked_symbols 看 owner handoff 与字段保留。"
        ),
    }


def _build_rl_step_c_system_review_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    local_shadow = _as_dict(raw.get("local_shadow"))
    replacement_source_shadow = _as_dict(raw.get("replacement_source_shadow"))
    bounded_transfer_review = _as_dict(raw.get("bounded_transfer_review"))
    ranked_symbols_blocking_review = _as_dict(raw.get("ranked_symbols_blocking_review"))
    system_review_gate = _as_dict(raw.get("system_review_gate"))
    evidence_refs = _as_dict(raw.get("evidence_refs"))
    artifacts = _as_dict(raw.get("artifacts"))
    apply_path = str(raw.get("apply_path") or "")
    if not apply_path:
        if _zero_behavior_cleanup_allowed(raw):
            apply_path = "readonly_or_zero_behavior"
        elif bool(raw.get("formal_behavior_apply_allowed", raw.get("ready_for_formal_deletion"))):
            apply_path = "capital_behavior_change"
        elif bool(raw.get("capability_migration_ready", raw.get("ready_for_deletion_discussion"))):
            apply_path = "bounded_responsibility_transfer"
        else:
            apply_path = "readonly_or_zero_behavior"
    path_blockers = [str(item) for item in (raw.get("path_blockers") or []) if str(item or "").strip()]
    if not path_blockers:
        if apply_path == "readonly_or_zero_behavior":
            path_blockers = _zero_behavior_cleanup_blockers(raw)
        else:
            path_blockers = [
                str(item)
                for item in (
                    raw.get("formal_behavior_blockers")
                    or raw.get("money_gate_blockers")
                    or raw.get("compare_failures")
                    or []
                )
                if str(item or "").strip()
            ]
    apply_path_status = str(raw.get("apply_path_status") or "")
    if not apply_path_status:
        if apply_path == "readonly_or_zero_behavior" and _zero_behavior_cleanup_allowed(raw):
            apply_path_status = "ready_for_zero_behavior_cleanup"
        elif apply_path == "bounded_responsibility_transfer":
            apply_path_status = "blocked_by_system_evidence" if path_blockers else "ready_for_bounded_transfer_review"
        elif apply_path == "capital_behavior_change":
            apply_path_status = (
                "ready_for_capital_behavior_review"
                if bool(raw.get("formal_behavior_apply_allowed", raw.get("ready_for_formal_deletion")))
                else "blocked_by_money_gate"
            )
        else:
            apply_path_status = str(raw.get("system_review_status") or "pending")
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "field": str(raw.get("field") or ""),
        "status": str(raw.get("status") or ""),
        "apply_path": apply_path,
        "apply_path_status": apply_path_status,
        "path_blockers": path_blockers,
        "capability_scope": str(raw.get("capability_scope") or ""),
        "replacement_owner_module": str(raw.get("replacement_owner_module") or ""),
        "field_weight": str(raw.get("field_weight") or ""),
        "system_review_status": str(raw.get("system_review_status") or ""),
        "zero_behavior_cleanup_allowed": _zero_behavior_cleanup_allowed(raw),
        "zero_behavior_cleanup_blockers": _zero_behavior_cleanup_blockers(raw),
        "formal_behavior_apply_allowed": bool(raw.get("formal_behavior_apply_allowed")),
        "formal_behavior_blockers": [
            str(item) for item in (raw.get("formal_behavior_blockers") or []) if str(item or "").strip()
        ],
        "ready_for_deletion_discussion": bool(raw.get("ready_for_deletion_discussion")),
        "ready_for_formal_deletion": bool(raw.get("ready_for_formal_deletion")),
        "blocking_reason": str(raw.get("blocking_reason") or ""),
        "blocking_scope": str(raw.get("blocking_scope") or ""),
        "headline": str(raw.get("headline") or ""),
        "rollback_plan": str(raw.get("rollback_plan") or ""),
        "bounded_transfer_review": dict(bounded_transfer_review),
        "ranked_symbols_blocking_review": dict(ranked_symbols_blocking_review),
        "hard_blockers": [str(item) for item in (raw.get("hard_blockers") or []) if str(item or "").strip()],
        "compare_failures": [
            str(item) for item in (raw.get("compare_failures") or []) if str(item or "").strip()
        ],
        "soft_warnings": [str(item) for item in (raw.get("soft_warnings") or []) if str(item or "").strip()],
        "local_shadow": {
            "status": str(local_shadow.get("status") or ""),
            "field_under_test": str(local_shadow.get("field_under_test") or ""),
            "shadow_lane": str(local_shadow.get("shadow_lane") or ""),
            "traders_total": int(local_shadow.get("traders_total") or 0),
            "traders_with_summary": int(local_shadow.get("traders_with_summary") or 0),
            "local_shadow_passed_count": int(local_shadow.get("local_shadow_passed_count") or 0),
            "unexpected_difference_symbol_count_total": int(
                local_shadow.get("unexpected_difference_symbol_count_total") or 0
            ),
            "summary_line": str(local_shadow.get("summary_line") or ""),
        },
        "replacement_source_shadow": {
            "status": str(replacement_source_shadow.get("status") or ""),
            "field_under_test": str(replacement_source_shadow.get("field_under_test") or ""),
            "shadow_lane": str(replacement_source_shadow.get("shadow_lane") or ""),
            "effective_scores_replacement_policy": str(
                replacement_source_shadow.get("effective_scores_replacement_policy") or ""
            ),
            "replacement_source_ready": bool(replacement_source_shadow.get("replacement_source_ready")),
            "traders_with_summary": int(replacement_source_shadow.get("traders_with_summary") or 0),
            "local_shadow_passed_count": int(replacement_source_shadow.get("local_shadow_passed_count") or 0),
            "unexpected_difference_symbol_count_total": int(
                replacement_source_shadow.get("unexpected_difference_symbol_count_total") or 0
            ),
            "summary_line": str(replacement_source_shadow.get("summary_line") or ""),
        },
        "system_review_gate": {
            "rl_closure_readiness_status": str(system_review_gate.get("rl_closure_readiness_status") or ""),
            "formal_mainline_change_allowed": bool(system_review_gate.get("formal_mainline_change_allowed")),
            "rl_closure_reason": str(system_review_gate.get("rl_closure_reason") or ""),
            "rl_feedback_policy": str(system_review_gate.get("rl_feedback_policy") or ""),
            "offline_eval_status": str(system_review_gate.get("offline_eval_status") or ""),
            "promotion_evidence_status": str(system_review_gate.get("promotion_evidence_status") or ""),
            "profit_path_status": str(system_review_gate.get("profit_path_status") or ""),
            "promotion_decision": str(system_review_gate.get("promotion_decision") or ""),
            "dominant_loss_layers": [
                str(item) for item in (system_review_gate.get("dominant_loss_layers") or []) if str(item or "").strip()
            ],
            "profitability_gate_reason": str(system_review_gate.get("profitability_gate_reason") or ""),
            "profitability_gate_core_horizons": [
                str(item or "") for item in (system_review_gate.get("profitability_gate_core_horizons") or []) if str(item or "")
            ],
            "posterior_reason": str(system_review_gate.get("posterior_reason") or ""),
            "posterior_windows_used": int(system_review_gate.get("posterior_windows_used") or 0),
            "posterior_traders_ready_count": int(system_review_gate.get("posterior_traders_ready_count") or 0),
        },
        "evidence_refs": {str(key): str(value or "") for key, value in evidence_refs.items()},
        "artifacts": {
            "last_path": str(artifacts.get("last_path") or ""),
            "history_dir": str(artifacts.get("history_dir") or ""),
        },
    }


def _add_rl_step_c_formal_summary_fields(
    summary: dict[str, Any],
    *,
    rl_step_c_system_reviews: dict[str, dict[str, Any]],
) -> None:
    for field, compact in rl_step_c_system_reviews.items():
        summary[f"rl_step_c_{field}_system_review"] = compact
    summary["rl_step_c_next_apply_candidate"] = build_rl_step_c_next_apply_candidate_summary(
        rl_step_c_system_reviews
    )





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "FORMAL_SELECTOR_PRODUCTION_CANDIDATE_LABEL_DOMAIN_EXPERIMENTS",
    "SELECTOR_PAIR_REVIEW_MATERIALITY_POLICY",
    "SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD",
    "SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD",
    "_RL_STEP_C_FIELD_RESPONSIBILITY_USAGE",
    "_RL_STEP_C_NEXT_APPLY_REASON_BY_FIELD",
    "_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS",
    "_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES",
    "_SELECTOR_REPAIR_NEXT_HYPOTHESIS_TEMPLATES",
    "_as_dict",
    "_as_int_legacy",
    "_build_rl_step_c_system_reviews_from_raw",
    "_selector_pair_delta_materiality",
    "_selector_record_matches_current_production",
    "_selector_pair_review_materiality_thresholds",
    "_build_selector_pair_not_run_review",
    "_build_selector_pair_adopted_review",
    "_selector_pair_review_decision",
    "_build_selector_pair_review_row",
    "_build_selector_repair_pair_reviews",
    "_build_selector_repair_production_candidates",
    "_build_selector_repair_next_hypotheses",
    "_build_step_c_system_gate_snapshot",
    "_select_rl_step_c_next_apply_candidate",
    "_infer_rl_step_c_apply_path",
    "_build_rl_step_c_path_blockers",
    "_infer_rl_step_c_apply_path_status",
    "_build_rl_step_c_same_window_evidence_preparation",
    "_build_rl_step_c_path_read",
    "build_rl_step_c_next_apply_candidate_summary",
    "build_upstream_selection_repair_priority_summary",
    "_build_selector_capability_top_weaknesses",
    "_resolve_selector_pair_review_next_step",
    "_next_required_action_for_selector_pair_review",
    "_build_step_c_field_matrix_for_overview",
    "_build_rl_step_c_system_review_compact",
    "_add_rl_step_c_formal_summary_fields",
)
