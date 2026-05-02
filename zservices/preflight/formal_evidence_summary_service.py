"""
文件路径：zservices/preflight/formal_evidence_summary_service.py
文件名：formal_evidence_summary_service.py
文件职责：
- 统一提炼正式赚钱证据摘要，供 cloud_review / rl_attribution 等只读分析链复用；
- 只读复用 `trading_plan_offline_eval_last.json` 与 `promotion_evidence_last.json`，不复制大报告正文；
- 保证“正式赚钱证据摘要”口径集中维护，避免后续多处各写一份慢慢分家。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from zservices.governance.manual_review_item_ids import rl_step_c_bounded_transfer_item_id
from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_independent_override_readiness_summary,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)

DEFAULT_INPUT_ROOT = Path("runtime_data")
SELECTOR_PAIR_REVIEW_MATERIALITY_POLICY = "selector_repair_pair_materiality_v1"
SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD = 0.002
SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD = 0.001
FORMAL_SELECTOR_PRODUCTION_CANDIDATE_LABEL_DOMAIN_EXPERIMENTS: frozenset[str] = frozenset(
    {
        "selector_opportunistic_style_horizon_weighting_v1",
    }
)
_RL_STEP_C_SYSTEM_REVIEW_FIELDS: tuple[str, ...] = (
    "selection_scores_raw",
    "effective_scores",
    "ranked_symbols",
)
_RL_STEP_C_FIELD_RESPONSIBILITY_USAGE: dict[str, dict[str, Any]] = {
    "selection_scores_raw": {
        "responsibility_layers": [
            "layer_1_selector_candidate_quality_style_fit_repair_priority",
            "layer_5_rl_runtime_input_boundary",
        ],
        "served_capabilities": [
            "selector_score_trace",
            "rl_runtime_input_cleanup",
            "audit_and_rollback_trace",
        ],
        "retention_reasons": [
            "formal_signal_selection_score_raw_trace_preserved",
            "audit_and_comparison_need_original_score_trace",
            "runtime_input_cleanup_does_not_require_signal_trace_deletion",
        ],
        "deletion_policy": "runtime_input_removed_but_trace_field_retained_until_consumers_no_longer_need_audit",
        "human_read": "selection_scores_raw 可从 RL runtime 入参瘦身，但正式 signal 留痕仍服务审计和回退。",
    },
    "effective_scores": {
        "responsibility_layers": [
            "layer_1_strength_explanation_supplier",
            "layer_5_rl_serving_input_boundary",
        ],
        "served_capabilities": [
            "confidence_raw_strength_effective_selection_score_supply",
            "plan_signal_explanation",
            "fallback_to_original_effective_scores",
        ],
        "retention_reasons": [
            "effective_scores_rank_based_only_replaces_narrow_strength_explanation",
            "orders_positions_reward_observation_action_space_training_label_must_stay_unchanged",
            "original_effective_scores_remains_fallback_and_audit_source",
        ],
        "deletion_policy": "not_deletable_after_strength_wiring_ready_for_bounded_transfer_review_only",
        "human_read": "effective_scores 可让 rank-based 强弱解释接班一小段，但原字段仍是正式输入、回退和审计来源。",
    },
    "ranked_symbols": {
        "responsibility_layers": [
            "layer_1_candidate_order_context",
            "layer_5_rl_input_red_line",
        ],
        "served_capabilities": [
            "candidate_order_trace",
            "effective_scores_rank_based_derivation_context",
            "formal_candidate_order_successor_owner_handoff",
        ],
        "retention_reasons": [
            "candidate_order_owner_handoff_applied_but_field_trace_still_required",
            "remaining_step_c_brief_and_fallback_consumers_still_need_original_context",
            "field_deletion_not_released_until_remaining_consumers_are_cleaned",
        ],
        "deletion_policy": "formal_owner_handoff_applied_but_field_not_deletable_until_remaining_consumers_cleanup",
        "human_read": "ranked_symbols 候选顺序 owner 已可由 successor 接手；字段仍服务留痕、Step C/brief/fallback，当前不能删。",
    },
}
_RL_STEP_C_NEXT_APPLY_REASON_BY_FIELD: dict[str, str] = {
    "selection_scores_raw": "lightest_candidate_first",
    "effective_scores": "selection_scores_raw_reviewed_first",
    "ranked_symbols": "selection_and_effective_reviewed_first",
}
_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES: tuple[str, ...] = (
    "trading_plan_offline_eval_last",
    "promotion_evidence_last",
    "profit_path_diagnostics_last",
    "fix_jiaqiang_stage1_rootcause_last",
)
_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS: tuple[str, ...] = (
    "offline_eval_not_worse",
    "promotion_evidence_not_blocked",
    "profit_path_no_new_dominant_loss",
    "rl_closure_readiness_allows_formal_mainline_change",
)


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _extract_metrics_compact(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
    if not metrics:
        return {}
    success = bool(metrics.get("success"))
    out: dict[str, Any] = {"success": success}
    if not success:
        reason = str(metrics.get("reason") or raw.get("reason") or "").strip()
        if reason:
            out["reason"] = reason
        return out
    for key in (
        "total_return",
        "sharpe_ratio",
        "max_drawdown",
        "win_rate",
        "profit_factor",
        "trade_count",
        "volatility",
    ):
        value = metrics.get(key)
        if _is_number(value):
            out[key] = value
    return out


def _extract_delta_summary(*, left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    left_metrics = left.get("metrics") if isinstance(left.get("metrics"), dict) else {}
    right_metrics = right.get("metrics") if isinstance(right.get("metrics"), dict) else {}
    for key, name in (("total_return", "delta_total_return"), ("sharpe_ratio", "delta_sharpe_ratio")):
        left_value = left_metrics.get(key)
        right_value = right_metrics.get(key)
        if _is_number(left_value) and _is_number(right_value):
            out[name] = float(left_value) - float(right_value)
    return out


def _copy_numeric_fields(
    target: dict[str, Any],
    source: dict[str, Any],
    keys: tuple[str, ...],
    *,
    include_none: bool = False,
) -> None:
    for key in keys:
        value = source.get(key)
        if _is_number(value):
            target[key] = value
        elif include_none:
            target[key] = None


def _formal_evidence_paths(input_root: Path) -> dict[str, Path]:
    paths = {
        "trading_plan_offline_eval": input_root / "trading_plan_offline_eval_last.json",
        "promotion_evidence": input_root / "promotion_evidence_last.json",
        "stock_selection_quality": input_root / "stock_selection_quality_last.json",
        "stock_selector_factor_matrix": input_root / "stock_selector_factor_matrix.json",
        "style_fit_shadow_report": input_root / "tmp" / "style_fit_shadow_report_last.json",
        "held_action_score_report": input_root / "tmp" / "held_action_score_report_last.json",
        "held_action_formal_candidate_evidence": input_root
        / "tmp"
        / "held_action_formal_candidate_evidence_last.json",
        "held_action_same_direction_assist_apply_candidate_compare": input_root
        / "tmp"
        / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        "held_action_h3_independent_override_readiness": input_root
        / "tmp"
        / "held_action_h3_independent_override_readiness_last.json",
        "held_quality_for_team_gate_shadow": input_root
        / "tmp"
        / "held_quality_for_team_gate_shadow_last.json",
        "position_sizing_posterior": input_root / "position_sizing_posterior_last.json",
        "profit_path_diagnostics": input_root / "profit_path_diagnostics_last.json",
        "market_env_trader_weight_policy": input_root / "market_env_trader_weight_policy_last.json",
        "team_seat_budget": input_root / "team_seat_budget_last.json",
        "fix_jiaqiang_stage1_rootcause": input_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        "manual_review_ack": input_root / "manual_review_ack.json",
    }
    for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS:
        paths[f"rl_step_c_{field}_system_review"] = (
            input_root / "tmp" / f"rl_step_c_{field}_system_review_last.json"
        )
    return paths


def _load_formal_evidence_raw_inputs(paths: dict[str, Path]) -> dict[str, Any]:
    raw_inputs = {
        "offline_eval": _try_read_json(paths["trading_plan_offline_eval"]),
        "promotion": _try_read_json(paths["promotion_evidence"]),
        "stock_selection_quality": _try_read_json(paths["stock_selection_quality"]),
        "stock_selector_factor_matrix": _try_read_json(paths["stock_selector_factor_matrix"]),
        "style_fit_shadow": _try_read_json(paths["style_fit_shadow_report"]),
        "held_action_score": _try_read_json(paths["held_action_score_report"]),
        "held_action_formal_candidate_evidence": _try_read_json(paths["held_action_formal_candidate_evidence"]),
        "held_action_same_direction_assist_apply_candidate_compare": _try_read_json(
            paths["held_action_same_direction_assist_apply_candidate_compare"]
        ),
        "held_action_h3_independent_override_readiness": _try_read_json(
            paths["held_action_h3_independent_override_readiness"]
        ),
        "held_quality_for_team_gate_shadow": _try_read_json(paths["held_quality_for_team_gate_shadow"]),
        "position_sizing_posterior": _try_read_json(paths["position_sizing_posterior"]),
        "profit_path": _try_read_json(paths["profit_path_diagnostics"]),
        "market_env_trader_weight_policy": _try_read_json(paths["market_env_trader_weight_policy"]),
        "team_seat_budget": _try_read_json(paths["team_seat_budget"]),
        "rootcause": _try_read_json(paths["fix_jiaqiang_stage1_rootcause"]),
        "manual_review_ack": _try_read_json(paths["manual_review_ack"]),
    }
    raw_inputs["rl_step_c_system_reviews_by_field"] = {
        field: _try_read_json(paths[f"rl_step_c_{field}_system_review"])
        for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS
    }
    return raw_inputs


def _build_rl_step_c_system_reviews_from_raw(raw_by_field: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    raw_reviews = raw_by_field if isinstance(raw_by_field, dict) else {}
    reviews: dict[str, dict[str, Any]] = {}
    for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS:
        compact = _build_rl_step_c_system_review_compact(raw_reviews.get(field))
        if isinstance(compact, dict):
            reviews[field] = compact
    return reviews


def _extract_trader_final_score(record: dict[str, Any], trader_type: str) -> dict[str, Any]:
    final_score_layer = (
        record.get("final_score_layer")
        if isinstance(record.get("final_score_layer"), dict)
        else {}
    )
    rows = final_score_layer.get("by_trader") if isinstance(final_score_layer.get("by_trader"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("trader_type") or "") != trader_type:
            continue
        return {
            "weighted_total_score": row.get("weighted_total_score"),
            "weighted_top10_avg_return": row.get("weighted_top10_avg_return"),
            "weighted_status": str(row.get("weighted_status") or ""),
            "breadth_status": str(row.get("breadth_status") or ""),
            "pool_status": str(row.get("pool_status") or ""),
            "rank": row.get("rank"),
        }
    return {}


def _score_delta(candidate_score: dict[str, Any], baseline_score: dict[str, Any], key: str) -> float | None:
    candidate_value = candidate_score.get(key)
    baseline_value = baseline_score.get(key)
    if _is_number(candidate_value) and _is_number(baseline_value):
        return float(candidate_value) - float(baseline_value)
    return None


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
    label_by_trader = (
        current_production.get("label_version_by_trader")
        if isinstance(current_production.get("label_version_by_trader"), dict)
        else {}
    )
    scope_by_trader = (
        current_production.get("feature_scope_by_trader")
        if isinstance(current_production.get("feature_scope_by_trader"), dict)
        else {}
    )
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
    candidate_score: dict[str, Any],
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
    baseline_score: dict[str, Any],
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
    candidate_score: dict[str, Any],
    baseline_score: dict[str, Any],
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
    current_production = (
        matrix.get("current_production") if isinstance(matrix.get("current_production"), dict) else {}
    )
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


_SELECTOR_REPAIR_NEXT_HYPOTHESIS_TEMPLATES: dict[str, dict[str, Any]] = {
    "stable": {
        "hypothesis_id": "selector_stable_return_first_compounding_v1",
        "target_failure": "stable_s5_s6_risk_constraints_killed_front_row_profitability",
        "intended_behavior": (
            "prefer stable candidates with real 10d/20d/60d profit potential first, keep only wide loss and drawdown "
            "guards, and avoid repeating capped-return or over-penalized risk labels"
        ),
        "proposed_change_kind": "implemented_manual_batch_after_s5_s6_negative_paired_control",
        "business_reason": (
            "S5/S6 连续说明强收益封顶和强风险约束会把 stable 做成少亏但不赚钱；"
            "下一组必须先让真实收益重新站到主位，再用宽风险线守住明显破位。"
        ),
        "proposed_label_contract": {
            "contract_status": "formal_preset_trainable",
            "required_dataset_change": "",
            "return_horizon_weights": {"5d": 0.05, "10d": 0.20, "20d": 0.45, "60d": 0.30},
            "return_reward_caps": {},
            "drawdown_penalty_weights": {"20d": 0.18, "60d": 0.18},
            "terminal_loss_penalty_weights": {"20d": 0.12, "60d": 0.12},
            "hard_risk_guards": {
                "20d_return_floor": -0.03,
                "60d_return_floor": -0.06,
                "20d_max_drawdown_ceiling": 0.20,
                "60d_max_drawdown_ceiling": 0.28,
            },
            "paired_control_gate": {
                "top10_positive_rate_delta_floor_by_horizon": {"5d": -0.02, "10d": -0.01, "20d": -0.01, "60d": -0.02},
                "weighted_top10_avg_return_delta_floor": 0.002,
                "weighted_total_score_delta_floor": 0.001,
                "tail_loss_should_not_worsen": True,
            },
            "path_consistency_guards": [
                "candidate_top10_avg_return_must_improve_materially_or_stop",
                "candidate_new_top10_returns_must_not_be_negative_across_all_horizons",
                "tail_loss_improvement_cannot_compensate_for_losing_front_row_profitability",
            ],
        },
        "paired_control_batch_candidates": [
            {
                "hypothesis_id": "selector_stable_return_first_compounding_v1",
                "paired_control_run_id_hint": "pair_20260426_selector_stable_s7_return_first_compounding_v1",
                "focus": "收益优先复利，不封顶收益，宽风险线。",
            },
            {
                "hypothesis_id": "selector_stable_mid_short_return_confirmation_v1",
                "paired_control_run_id_hint": "pair_20260426_selector_stable_s8_mid_short_return_confirmation_v1",
                "focus": "10d/20d 确认优先，避免只靠 60d 后验。",
            },
            {
                "hypothesis_id": "selector_stable_profit_capture_no_cap_v1",
                "paired_control_run_id_hint": "pair_20260426_selector_stable_s9_profit_capture_no_cap_v1",
                "focus": "允许回撤可控的大赢家，不再把真实收益压平。",
            },
        ],
        "implementation_prerequisites": [
            "s5_negative_paired_control_recorded",
            "s6_negative_paired_control_recorded",
            "ledger_records_non_homogeneous_s7_s8_s9_design",
            "paired_control_required_before_any_adopt",
        ],
        "research_only_precheck": {"status": "not_started"},
        "formal_preset_precheck": {
            "status": "formal_preset_trainable_by_default",
            "evidence_strength": "s5_s6_negative_formal_paired_control",
            "headline": (
                "S5/S6 已完成 formal paired-control 且材料性负向；"
                "下一步只允许跑 S7/S8/S9 非同质化 paired-control，不能重复封顶收益或强压风险。"
            ),
            "dataset_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "dataset_semantics": (
                    "S7/S8/S9 不新增数据源，仍使用 5d/10d/20d/60d future return 与 drawdown；"
                    "变化点只在 stable 老师题权重和风险线。"
                ),
            },
            "training_precheck": {
                "status": "manual_preset_trainable",
                "required_allow_flag": "",
                "default_block_error": "",
                "training_semantics": (
                    "当前存在 S7/S8/S9 三个手动 stable preset；只允许 paired-control，不允许自动 adopt。"
                ),
            },
            "formal_apply_blockers": [
                "s5_paired_control_material_negative",
                "s6_paired_control_material_negative",
                "s7_s8_s9_paired_control_not_run",
                "manual_adopt_not_executed_yet",
                "rollback_manifest_must_remain_available",
            ],
            "next_required_evidence": [
                "at_least_one_s7_s8_s9_pair_has_positive_weighted_top10_avg_return_delta",
                "candidate_new_top10_symbol_diff_not_negative_across_5d_10d_20d_60d",
                "non_target_traders_unchanged_or_explicitly_reviewed",
            ],
        },
        "acceptance_checks": [
            "s7_s8_s9_each_use独立_paired_control_run_id",
            "stable_top10_avg_return_improves_materially",
            "stable_weighted_total_score_improves_materially",
            "stable_tail_loss_p10_shrinks_or_holds",
            "stable_positive_rate_not_materially_worse",
            "non_target_traders_unchanged_or_explicitly_reviewed",
        ],
        "stop_conditions": [
            "weighted_top10_avg_return_material_negative",
            "weighted_total_score_material_negative",
            "positive_rate_worse",
            "avg_loss_when_negative_worse",
            "tail_loss_p10_worse",
            "large_single_winner_drives_all_improvement_without_top10_breadth",
            "drawdown_materially_worse",
        ],
        "forbidden_repeats": [
            "fscope_s",
            "stable_minus_crash_tail_v2",
            "delete_crash_tail_ratio_20d_only",
            "selector_stable_compounding_consistency_v1",
            "selector_stable_drawdown_aware_compounding_quality_v2",
            "selector_stable_short_mid_confirmation_floor_v1",
            "selector_stable_high_certainty_trade_quality_v1",
            "selector_stable_positive_rate_return_floor_v1",
        ],
        "implementation_status": "implemented_manual_preset_pending_paired_control",
        "paired_control_training_allowed": True,
        "research_execution_entry_ready": True,
    },
    "explorer": {
        "hypothesis_id": "selector_explorer_repair_horizon_confirmation_v1",
        "target_failure": "explorer_top10_20d_60d_negative_after_fscope_and_tail_guard_failed",
        "intended_behavior": (
            "prefer_confirmed_repair_setup_with_10d_20d_60d_follow_through_after_drawdown; "
            "avoid_pure_5d_volatility_pop_overheat_and_falling_knife"
        ),
        "proposed_change_kind": "implemented_preset_label_domain_only",
        "business_reason": (
            "explorer 应更像修复确认腿，不能继续让短期 5d 反弹掩盖 20d/60d 失败修复；"
            "下一步要优先奖励中短周期连续修复，而不是纯高波动弹一下。"
        ),
        "proposed_label_contract": {
            "contract_status": "formal_preset_trainable",
            "required_dataset_change": "",
            "return_horizon_weights": {"5d": 0.10, "10d": 0.30, "20d": 0.35, "60d": 0.25},
            "drawdown_penalty_weights": {"20d": 0.55, "60d": 0.45},
            "terminal_loss_penalty_weights": {"20d": 0.60, "60d": 0.40},
            "hard_risk_guards": {
                "20d_return_floor": -0.04,
                "60d_return_floor": -0.08,
                "20d_max_drawdown_ceiling": 0.18,
                "60d_max_drawdown_ceiling": 0.28,
            },
            "front_row_pool_guards": [
                "candidate_new_top10_must_improve_20d_60d_follow_through_over_baseline",
                "candidate_new_top10_must_not_replace_repair_winners_with_short_pop_failures",
                "candidate_new_top10_drawdown_must_not_materially_worsen_on_20d_60d",
            ],
        },
        "implementation_prerequisites": [
            "formal_preset_exists",
            "multi_horizon_label_builder_exists",
            "unit_tests_for_weighted_multi_horizon_label_exist",
            "run_paired_control_before_any_adopt",
        ],
        "formal_preset_precheck": {
            "status": "formal_preset_trainable_by_default",
            "evidence_strength": "formal_preset",
            "headline": (
                "当前已允许正式训练入口识别 explorer 多周期修复确认标签；"
                "下一步应直接跑 paired control，看是否能把弱正向推进成材料性改善。"
            ),
            "dataset_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "dataset_semantics": (
                    "shared_scan 与 iter_groups 两条入口可构建该正式多周期 label；"
                    "不需要新增 research_only 开关。"
                ),
            },
            "training_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "training_semantics": (
                    "正式训练入口不会因该 label family 返回 research_only 阻断；"
                    "paired control 结果仍必须写入 manifest / factor matrix / repair history。"
                ),
            },
            "formal_apply_blockers": [
                "manual_adopt_not_executed_yet",
                "rollback_manifest_must_remain_available",
            ],
            "next_required_evidence": [
                "positive_or_materially_less_negative_paired_control_evidence",
                "new_top10_names_not_weaker_than_displaced_names_on_20d_60d",
                "explorer_pool_breadth_not_worse_than_current_confirmation_route",
            ],
        },
        "research_only_precheck": {"status": "retired_after_formal_preset"},
        "acceptance_checks": [
            "formal_preset_exists_before_training",
            "paired_control_required",
            "explorer_weighted_top10_avg_return_delta_positive_or_materially_less_negative",
            "explorer_weighted_total_score_not_worse",
            "20d_60d_tail_no_new_material_degradation",
            "candidate_new_top10_20d_60d_follow_through_not_weaker_than_displaced_names",
            "non_target_traders_unchanged_or_explicitly_reviewed",
        ],
        "stop_conditions": [
            "weighted_top10_avg_return_delta_negative",
            "weighted_total_score_material_negative",
            "20d_or_60d_tail_degrades_materially",
            "candidate_pool_collapses_into_stable_or_trend_style",
        ],
        "forbidden_repeats": [
            "fscope_e",
            "label_e_repair_tail_guard_008",
            "selector_explorer_repair_confirmation_v1",
            "delete_amplitude_mean_20d_only",
        ],
        "implementation_status": "formal_preset_ready",
        "paired_control_training_allowed": True,
        "research_execution_entry_ready": True,
    },
    "opportunistic": {
        "hypothesis_id": "selector_opportunistic_style_horizon_weighting_v1",
        "target_failure": (
            "opportunistic_top10_negative_and_front_row_drawdown_guard_v1_shifted_into_deeper_drawdown_smallcap_names"
        ),
        "intended_behavior": (
            "preserve_opportunistic_5d_10d_upside_using_trader_style_weighted_5d_10d_20d_60d_returns; "
            "avoid_smallcap_rotation_names_with_deep_20d_60d_drawdown_or_terminal_loss"
        ),
        "proposed_change_kind": "implemented_preset_label_domain_only",
        "business_reason": (
            "opportunistic 可以要短中期弹性，但前排应更贴近 trader 风格的 5d/10d/20d/60d 权重收益，"
            "不能继续把北交所/小票高波动深回撤轮动股交给 RL。"
        ),
        "proposed_label_contract": {
            "contract_status": "formal_preset_trainable",
            "required_dataset_change": "",
            "return_horizon_weights": {"5d": 0.30, "10d": 0.35, "20d": 0.25, "60d": 0.10},
            "drawdown_penalty_weights": {"20d": 0.45, "60d": 0.55},
            "terminal_loss_penalty_weights": {"20d": 0.40, "60d": 0.60},
            "hard_risk_guards": {
                "20d_return_floor": -0.12,
                "60d_return_floor": -0.20,
                "20d_max_drawdown_ceiling": 0.25,
                "60d_max_drawdown_ceiling": 0.35,
            },
            "front_row_pool_guards": [
                "candidate_new_top10_bj_or_low_liquidity_names_must_not_dominate",
                "candidate_new_top10_20d_60d_drawdown_not_worse_than_displaced_names",
                "candidate_new_top10_must_keep_5d_10d_upside_edge",
            ],
        },
        "implementation_prerequisites": [
            "formal_preset_exists",
            "multi_horizon_label_builder_exists",
            "unit_tests_for_weighted_multi_horizon_label_exist",
            "run_paired_control_if_existing_positive_research_pair_is_not_reused",
        ],
        "formal_preset_precheck": {
            "status": "formal_preset_trainable_by_default",
            "evidence_strength": "formal_preset",
            "headline": (
                "当前已允许正式训练入口识别 opportunistic 多周期标签；"
                "已有正向 paired control 可直接推进生产候选，未复用旧证据时才补跑 paired control。"
            ),
            "dataset_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "dataset_semantics": (
                    "shared_scan 与 iter_groups 两条入口可构建该正式多周期 label；"
                    "未列入 formal family 的其他多周期标签仍需研究开关。"
                ),
            },
            "training_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "training_semantics": (
                    "正式训练入口不再因该 label family 返回 research_only 阻断；"
                    "仍会在 manifest / factor matrix 中留痕 label family 与 paired control 来源。"
                ),
            },
            "formal_apply_blockers": [
                "manual_adopt_not_executed_yet",
                "rollback_manifest_must_remain_available",
            ],
            "next_required_evidence": [
                "positive_paired_control_evidence_or_new_formal_pair",
                "top10_new_names_not_worse_than_displaced_names_on_20d_60d",
                "opportunistic_5d_10d_upside_still_matches_style_weights",
            ],
        },
        "research_only_precheck": {"status": "retired_after_formal_preset"},
        "acceptance_checks": [
            "formal_preset_exists_before_training",
            "paired_control_required_unless_existing_positive_research_pair_is_reused_as_production_candidate",
            "opportunistic_weighted_top10_avg_return_not_materially_worse",
            "opportunistic_weighted_total_score_not_materially_worse",
            "candidate_new_top10_20d_60d_drawdown_not_worse_than_displaced_names",
            "5d_10d_upside_matches_opportunistic_style_weights",
            "smallcap_bj_rotation_not_dominate_new_top10",
            "non_target_traders_unchanged_or_explicitly_reviewed",
        ],
        "stop_conditions": [
            "weighted_top10_avg_return_material_negative",
            "weighted_total_score_material_negative",
            "20d_or_60d_drawdown_remains_materially_worse_than_baseline_displaced_names",
            "candidate_pool_collapses_into_smallcap_rotation_without_opportunistic_upside",
        ],
        "forbidden_repeats": [
            "fscope_o",
            "label_o_tail_guard_007",
            "selector_opportunistic_executable_quality_breakout_v1",
            "selector_opportunistic_front_row_drawdown_guard_v1",
            "delete_amplitude_mean_20d_only",
        ],
        "implementation_status": "formal_preset_ready",
        "paired_control_training_allowed": True,
        "research_execution_entry_ready": True,
    },
}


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


def _build_offline_eval_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    results = raw.get("results") if isinstance(raw.get("results"), dict) else {}
    if not results:
        return None
    grouped: dict[str, dict[int, dict[str, Any]]] = {}
    for item in results.values():
        if not isinstance(item, dict):
            continue
        trader_type = str(item.get("trader_type") or "").strip()
        horizon_raw = item.get("horizon")
        if not trader_type or not isinstance(horizon_raw, int):
            continue
        grouped.setdefault(trader_type, {})[int(horizon_raw)] = item
    if not grouped:
        return None
    preferred_horizons = (60, 20, 10, 5)
    by_trader: dict[str, Any] = {}
    for trader_type, horizon_map in sorted(grouped.items()):
        selected_horizon = next((item for item in preferred_horizons if item in horizon_map), max(horizon_map))
        row = horizon_map.get(selected_horizon) or {}
        baselines = row.get("baselines") if isinstance(row.get("baselines"), dict) else {}
        candidate = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
        equal_weight = baselines.get("equal_weight") if isinstance(baselines.get("equal_weight"), dict) else {}
        governed = row.get("candidate_governed") if isinstance(row.get("candidate_governed"), dict) else {}
        compact_row: dict[str, Any] = {
            "horizon_used": selected_horizon,
            "window_start": str(row.get("window_start") or ""),
            "window_end": str(row.get("window_end") or raw.get("window_end") or ""),
        }
        if _is_number(row.get("plan_coverage_ratio")):
            compact_row["plan_coverage_ratio"] = row.get("plan_coverage_ratio")
        candidate_compact = _extract_metrics_compact(candidate)
        equal_weight_compact = _extract_metrics_compact(equal_weight)
        governed_compact = _extract_metrics_compact(governed)
        if candidate_compact:
            compact_row["candidate"] = candidate_compact
        if equal_weight_compact:
            compact_row["equal_weight"] = equal_weight_compact
        if governed_compact:
            compact_row["governed"] = governed_compact
        delta_candidate_vs_eq = _extract_delta_summary(left=candidate, right=equal_weight)
        if delta_candidate_vs_eq:
            compact_row["candidate_vs_equal_weight"] = delta_candidate_vs_eq
        delta_governed_vs_candidate = _extract_delta_summary(left=governed, right=candidate)
        if delta_governed_vs_candidate:
            compact_row["governed_vs_candidate"] = delta_governed_vs_candidate
        by_trader[trader_type] = compact_row
    summary_line = raw.get("summary")
    return {
        "window_end": str(raw.get("window_end") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "results_total": len(results),
        "summary_line": str(summary_line or "") if isinstance(summary_line, str) else "",
        "by_trader": by_trader,
    }


def _build_execution_by_trader_compact(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for trader_type, item in raw.items():
        if not isinstance(item, dict):
            continue
        orders = item.get("orders") if isinstance(item.get("orders"), dict) else {}
        compact: dict[str, Any] = {
            "status": str(item.get("status") or ""),
            "reason": str(item.get("reason") or ""),
        }
        _copy_numeric_fields(
            compact,
            orders,
            ("total", "rejected", "cash_constrained_partial_fill", "rejected_ratio"),
        )
        top_categories = orders.get("top_rejection_reason_categories")
        if isinstance(top_categories, list):
            compact["top_rejection_reason_categories"] = [
                row for row in top_categories[:3] if isinstance(row, dict)
            ]
        out[str(trader_type)] = compact
    return out


def _build_promotion_evidence_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    compact_row: dict[str, Any] = {
        "trader_type": str(item.get("trader_type") or ""),
        "horizon_used": item.get("horizon_used"),
        "reason": str(item.get("reason") or ""),
    }
    _copy_numeric_fields(
        compact_row,
        item,
        (
            "cand_ret",
            "eq_ret",
            "gov_ret",
            "cand_minus_eq_ret",
            "gov_minus_cand_ret",
            "gov_minus_eq_ret",
            "cand_fitness",
            "eq_fitness",
            "gov_fitness",
        ),
    )
    return compact_row


def _build_profitability_gate_compact(profitability_gate: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": str(profitability_gate.get("status") or ""),
        "reason": str(profitability_gate.get("reason") or ""),
        "decision_level": str(profitability_gate.get("decision_level") or ""),
        "attribution_status": str(profitability_gate.get("attribution_status") or ""),
        "advisory_level": str(profitability_gate.get("advisory_level") or ""),
        "release_mode_guidance": str(profitability_gate.get("release_mode_guidance") or ""),
        "blocks_formal_capital_action": False,
        "blocks_readonly_diagnostics": bool(profitability_gate.get("blocks_readonly_diagnostics")),
        "core_horizons": sorted([str(key) for key in list(profitability_gate.get("by_horizon") or {})])
        if isinstance(profitability_gate.get("by_horizon"), dict)
        else [],
        "min_weeks": (
            int((profitability_gate.get("config") or {}).get("min_weeks") or 0)
            if isinstance(profitability_gate.get("config"), dict)
            else 0
        ),
    }


def _build_execution_sanity_compact(execution_sanity: dict[str, Any]) -> dict[str, Any]:
    execution_summary = execution_sanity.get("summary") if isinstance(execution_sanity.get("summary"), dict) else {}
    execution_by_trader = _build_execution_by_trader_compact(
        execution_sanity.get("by_trader") if isinstance(execution_sanity.get("by_trader"), dict) else {}
    )
    out: dict[str, Any] = {
        "status": str(execution_sanity.get("status") or ""),
        "by_trader": execution_by_trader,
    }
    _copy_numeric_fields(
        out,
        execution_summary,
        ("orders_total", "orders_rejected", "cash_constrained_partial_fill"),
        include_none=True,
    )
    out["top_rejection_reason_categories"] = (
        execution_summary.get("top_rejection_reason_categories")
        if isinstance(execution_summary.get("top_rejection_reason_categories"), list)
        else []
    )
    return out


def _build_promotion_evidence_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    recommendation = raw.get("recommendation") if isinstance(raw.get("recommendation"), dict) else {}
    profitability_gate = raw.get("profitability_gate") if isinstance(raw.get("profitability_gate"), dict) else {}
    execution_sanity = raw.get("execution_sanity") if isinstance(raw.get("execution_sanity"), dict) else {}
    rows = raw.get("rows") if isinstance(raw.get("rows"), list) else []
    compact_rows: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        compact_rows.append(_build_promotion_evidence_compact_row(item))
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    summary_compact: dict[str, Any] = {}
    _copy_numeric_fields(
        summary_compact,
        summary,
        ("traders_total", "traders_with_governed", "avg_gov_minus_cand_ret"),
        include_none=True,
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "recommendation": {
            "status": str(recommendation.get("status") or ""),
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [str(item) for item in (recommendation.get("blockers") or []) if str(item or "").strip()],
        },
        "profitability_gate": _build_profitability_gate_compact(profitability_gate),
        "execution_sanity": _build_execution_sanity_compact(execution_sanity),
        "summary": summary_compact,
        "by_trader": compact_rows,
    }


def _build_compact_by_trader(
    rows: Any,
    row_builder: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    if not isinstance(rows, dict):
        return {}
    compact_by_trader: dict[str, Any] = {}
    for trader_type, item in rows.items():
        if not isinstance(item, dict):
            continue
        compact_by_trader[str(trader_type)] = row_builder(item)
    return compact_by_trader


def _build_stock_selection_quality_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    compact_by_trader = _build_compact_by_trader(
        raw.get("by_trader"),
        _build_stock_selection_quality_compact_row,
    )
    return {
        "quality_run_id": str(raw.get("quality_run_id") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "window_end": str(raw.get("window_end") or ""),
        "feature_set_version": str(raw.get("feature_set_version") or ""),
        "label_family_version": str(raw.get("label_family_version") or ""),
        "training_profile_id": str(raw.get("training_profile_id") or ""),
        "execution_mode": str(raw.get("execution_mode") or ""),
        "source": str(raw.get("source") or ""),
        "trader_count": len(compact_by_trader),
        "by_trader": compact_by_trader,
    }


def _build_stock_selection_quality_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    rank_ic_by_horizon = item.get("rank_ic_by_horizon") if isinstance(item.get("rank_ic_by_horizon"), dict) else {}
    return {
        horizon: (
            (rank_ic_by_horizon.get(horizon) or {}).get("rank_ic_mean")
            if isinstance(rank_ic_by_horizon.get(horizon), dict)
            else None
        )
        for horizon in ("5d", "10d", "20d", "60d")
    }


def _build_style_fit_shadow_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": str(item.get("status") or ""),
        "style_fit_score_0_1": item.get("style_fit_score_0_1")
        if _is_number(item.get("style_fit_score_0_1"))
        else None,
        "style_fit_bucket": str(item.get("style_fit_bucket") or ""),
        "feature_scope_by_trader_ref": str(item.get("feature_scope_by_trader_ref") or ""),
        "role_contract_version": str(item.get("role_contract_version") or ""),
    }


def _build_style_fit_shadow_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    compact_by_trader = _build_compact_by_trader(
        raw.get("per_trader"),
        _build_style_fit_shadow_compact_row,
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "style_fit_source_mode": str(raw.get("style_fit_source_mode") or summary.get("style_fit_source_mode") or ""),
        "style_fit_shadow_status": str(raw.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_model_load_status": str(raw.get("style_fit_shadow_model_load_status") or ""),
        "style_fit_shadow_loaded_trader_count": int(raw.get("style_fit_shadow_loaded_trader_count") or 0),
        "stock_selector_version_id": str(raw.get("stock_selector_version_id") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "fit_trader_count": int(summary.get("fit_trader_count") or 0),
        "mismatch_trader_count": int(summary.get("mismatch_trader_count") or 0),
        "selector_version_id": str(summary.get("selector_version_id") or ""),
        "by_trader": compact_by_trader,
    }


def _build_held_action_score_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": str(item.get("status") or ""),
        "held_action_count": int(item.get("held_action_count") or 0),
        "score_0_1_mean": item.get("score_0_1_mean") if _is_number(item.get("score_0_1_mean")) else None,
        "action_hint_counts": item.get("action_hint_counts") if isinstance(item.get("action_hint_counts"), dict) else {},
    }


def _build_held_action_score_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    compact_by_trader = _build_compact_by_trader(
        raw.get("per_trader"),
        _build_held_action_score_compact_row,
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "rl_visibility": str(raw.get("rl_visibility") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "held_action_count": int(summary.get("held_action_count") or 0),
        "by_trader": compact_by_trader,
    }


def _build_held_action_formal_candidate_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "held_action_count": int(item.get("held_action_count") or 0),
        "supervised_action_count": int(item.get("supervised_action_count") or 0),
        "same_direction_count": int(item.get("same_direction_count") or 0),
        "formal_candidate_allowed_count": int(item.get("formal_candidate_allowed_count") or 0),
        "rule_fallback_count": int(item.get("rule_fallback_count") or 0),
        "model_readiness_counts": item.get("model_readiness_counts")
        if isinstance(item.get("model_readiness_counts"), dict)
        else {},
    }


def _build_held_action_readiness_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "same_direction_assist_stage": str(item.get("same_direction_assist_stage") or ""),
        "h2_candidate": bool(item.get("h2_candidate")),
        "formal_disabled_with_reason": str(item.get("formal_disabled_with_reason") or ""),
        "model_readiness": str(item.get("model_readiness") or ""),
        "same_direction_rate": item.get("same_direction_rate") if _is_number(item.get("same_direction_rate")) else None,
        "formal_candidate_allowed_rate": item.get("formal_candidate_allowed_rate")
        if _is_number(item.get("formal_candidate_allowed_rate"))
        else None,
        "supervised_action_rate": item.get("supervised_action_rate")
        if _is_number(item.get("supervised_action_rate"))
        else None,
    }


def _build_held_action_formal_candidate_example_rows(raw: dict[str, Any]) -> list[dict[str, Any]]:
    examples: list[dict[str, Any]] = []
    for item in raw.get("examples") if isinstance(raw.get("examples"), list) else []:
        if not isinstance(item, dict):
            continue
        examples.append(
            {
                "source_kind": str(item.get("source_kind") or ""),
                "as_of_date": str(item.get("as_of_date") or ""),
                "trader_type": str(item.get("trader_type") or ""),
                "symbol": str(item.get("symbol") or ""),
                "formal_plan_action_hint": str(item.get("formal_plan_action_hint") or ""),
                "model_action_hint": str(item.get("model_action_hint") or ""),
                "same_direction_with_formal_plan": bool(item.get("same_direction_with_formal_plan")),
                "formal_candidate_allowed": bool(item.get("formal_candidate_allowed")),
                "score_source": str(item.get("score_source") or ""),
                "model_readiness": str(item.get("model_readiness") or ""),
            }
        )
        if len(examples) >= 3:
            break
    return examples


def _build_held_action_formal_candidate_evidence_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    totals = raw.get("totals") if isinstance(raw.get("totals"), dict) else {}
    compact_by_trader = _build_compact_by_trader(
        raw.get("by_trader"),
        _build_held_action_formal_candidate_compact_row,
    )
    compact_readiness_by_trader = _build_compact_by_trader(
        raw.get("same_direction_assist_readiness_by_trader"),
        _build_held_action_readiness_compact_row,
    )
    h2_readiness_summary = raw.get("h2_readiness_summary") if isinstance(raw.get("h2_readiness_summary"), dict) else {}
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "status": str(raw.get("status") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "same_direction_assist_stage": str(raw.get("same_direction_assist_stage") or ""),
        "headline": str(summary.get("headline") or ""),
        "formal_candidate_allowed_rate": summary.get("formal_candidate_allowed_rate")
        if _is_number(summary.get("formal_candidate_allowed_rate"))
        else None,
        "same_direction_rate": summary.get("same_direction_rate")
        if _is_number(summary.get("same_direction_rate"))
        else None,
        "supervised_action_rate": summary.get("supervised_action_rate")
        if _is_number(summary.get("supervised_action_rate"))
        else None,
        "totals": {
            "dates_scanned": int(totals.get("dates_scanned") or 0),
            "dates_with_held_actions": int(totals.get("dates_with_held_actions") or 0),
            "held_action_count": int(totals.get("held_action_count") or 0),
            "supervised_action_count": int(totals.get("supervised_action_count") or 0),
            "same_direction_count": int(totals.get("same_direction_count") or 0),
            "formal_candidate_allowed_count": int(totals.get("formal_candidate_allowed_count") or 0),
            "rule_fallback_count": int(totals.get("rule_fallback_count") or 0),
        },
        "by_trader": compact_by_trader,
        "same_direction_assist_stage_by_trader": {
            str(key): str(value or "")
            for key, value in (raw.get("same_direction_assist_stage_by_trader") or {}).items()
        }
        if isinstance(raw.get("same_direction_assist_stage_by_trader"), dict)
        else {},
        "h2_candidate_by_trader": {
            str(key): bool(value)
            for key, value in (raw.get("h2_candidate_by_trader") or {}).items()
        }
        if isinstance(raw.get("h2_candidate_by_trader"), dict)
        else {},
        "formal_disabled_with_reason_by_trader": {
            str(key): str(value or "")
            for key, value in (raw.get("formal_disabled_with_reason_by_trader") or {}).items()
        }
        if isinstance(raw.get("formal_disabled_with_reason_by_trader"), dict)
        else {},
        "h2_readiness_summary": {
            "current_stage": str(h2_readiness_summary.get("current_stage") or ""),
            "next_stage": str(h2_readiness_summary.get("next_stage") or ""),
            "uniform_contract_required": bool(h2_readiness_summary.get("uniform_contract_required")),
            "apply_mode": str(h2_readiness_summary.get("apply_mode") or ""),
            "eligible_trader_count": int(h2_readiness_summary.get("eligible_trader_count") or 0),
            "eligible_traders": [
                str(item or "") for item in (h2_readiness_summary.get("eligible_traders") or []) if str(item or "")
            ],
            "blocked_traders": [
                str(item or "") for item in (h2_readiness_summary.get("blocked_traders") or []) if str(item or "")
            ],
            "reason_by_trader": {
                str(key): str(value or "")
                for key, value in (h2_readiness_summary.get("reason_by_trader") or {}).items()
            }
            if isinstance(h2_readiness_summary.get("reason_by_trader"), dict)
            else {},
        },
        "same_direction_assist_readiness_by_trader": compact_readiness_by_trader,
        "examples": _build_held_action_formal_candidate_example_rows(raw),
    }


def _build_position_sizing_posterior_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    diagnostics = raw.get("diagnostics") if isinstance(raw.get("diagnostics"), dict) else {}
    governed = raw.get("governed") if isinstance(raw.get("governed"), dict) else {}
    trader_credibility = (
        governed.get("trader_credibility_summary")
        if isinstance(governed.get("trader_credibility_summary"), dict)
        else {}
    )
    regime_credibility = (
        governed.get("regime_conditional_credibility")
        if isinstance(governed.get("regime_conditional_credibility"), dict)
        else {}
    )
    rebalance_thresholds = (
        governed.get("rebalance_evidence_thresholds")
        if isinstance(governed.get("rebalance_evidence_thresholds"), dict)
        else {}
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "window_end_latest": str(governed.get("window_end_latest") or ""),
        "ready_for_governed_enforce": bool(diagnostics.get("ready_for_governed_enforce")),
        "reason": str(diagnostics.get("reason") or ""),
        "evidence_mix": str(diagnostics.get("evidence_mix") or ""),
        "windows_used": int(diagnostics.get("windows_used") or 0),
        "traders_ready_count": int(diagnostics.get("traders_ready_count") or 0),
        "min_windows_per_trader": (
            int(trader_credibility.get("min_windows_per_trader") or 0)
            if isinstance(trader_credibility, dict)
            else 0
        ),
        "insufficient_windows_sample": [
            str(item or "")
            for item in ((governed.get("diagnostics") or {}).get("insufficient_windows") or [])[:8]
            if str(item or "")
        ]
        if isinstance(governed.get("diagnostics"), dict)
        else [],
        "trader_credibility_summary": trader_credibility,
        "regime_conditional_credibility": {
            "status": str(regime_credibility.get("status") or ""),
            "regime_count": len(regime_credibility.get("by_regime") or {})
            if isinstance(regime_credibility.get("by_regime"), dict)
            else 0,
            "policy": str(regime_credibility.get("policy") or ""),
        },
        "rebalance_evidence_thresholds": {
            "status": str(rebalance_thresholds.get("status") or ""),
            "threshold_source": str(rebalance_thresholds.get("threshold_source") or ""),
            "policy": str(rebalance_thresholds.get("policy") or ""),
        },
    }


def build_held_action_same_direction_assist_apply_candidate_compare_summary(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    evidence_refs = raw.get("evidence_refs") if isinstance(raw.get("evidence_refs"), dict) else {}
    candidate_compare = raw.get("candidate_compare") if isinstance(raw.get("candidate_compare"), dict) else {}
    artifacts = raw.get("artifacts") if isinstance(raw.get("artifacts"), dict) else {}
    soft_gate_readout = raw.get("soft_gate_readout") if isinstance(raw.get("soft_gate_readout"), dict) else {}
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "status": str(raw.get("status") or ""),
        "field": str(raw.get("field") or ""),
        "system_review_status": str(raw.get("system_review_status") or ""),
        "formal_apply_candidate_allowed": bool(raw.get("formal_apply_candidate_allowed")),
        "blocking_reason": str(raw.get("blocking_reason") or ""),
        "headline": str(raw.get("headline") or ""),
        "rollback_plan": str(raw.get("rollback_plan") or ""),
        "hard_blockers": [str(item or "") for item in (raw.get("hard_blockers") or []) if str(item or "")],
        "compare_failures": [str(item or "") for item in (raw.get("compare_failures") or []) if str(item or "")],
        "pending_reasons": [str(item or "") for item in (raw.get("pending_reasons") or []) if str(item or "")],
        "soft_warnings": [str(item or "") for item in (raw.get("soft_warnings") or []) if str(item or "")],
        "soft_gate_readout": {
            "scope": str(soft_gate_readout.get("scope") or ""),
            "promotion_pause_is_profitability_advisory": bool(
                soft_gate_readout.get("promotion_pause_is_profitability_advisory")
            ),
            "profitability_gate_decision_level": str(
                soft_gate_readout.get("profitability_gate_decision_level") or ""
            ),
            "profitability_gate_advisory_level": str(
                soft_gate_readout.get("profitability_gate_advisory_level") or ""
            ),
            "profitability_gate_release_mode_guidance": str(
                soft_gate_readout.get("profitability_gate_release_mode_guidance") or ""
            ),
            "blocks_h2_apply_candidate_by_itself": bool(
                soft_gate_readout.get("blocks_h2_apply_candidate_by_itself")
            ),
            "blocks_layer_2_current_phase_readonly_completion": bool(
                soft_gate_readout.get("blocks_layer_2_current_phase_readonly_completion")
            ),
            "must_not_read_as": [
                str(item or "") for item in (soft_gate_readout.get("must_not_read_as") or []) if str(item or "")
            ],
        },
        "candidate_compare": {
            "status": str(candidate_compare.get("status") or ""),
            "compare_scope": str(candidate_compare.get("compare_scope") or ""),
            "structural_contract_ok": bool(candidate_compare.get("structural_contract_ok")),
            "mainline_semantics_ok": bool(candidate_compare.get("mainline_semantics_ok")),
            "attribution_explained": bool(candidate_compare.get("attribution_explained")),
            "new_execution_failures": bool(candidate_compare.get("new_execution_failures")),
            "new_drawdown_regression": bool(candidate_compare.get("new_drawdown_regression")),
            "new_turnover_cost_regression": bool(candidate_compare.get("new_turnover_cost_regression")),
            "new_dominant_loss_layers": [
                str(item or "")
                for item in (candidate_compare.get("new_dominant_loss_layers") or [])
                if str(item or "")
            ],
            "warning_flags": [
                str(item or "") for item in (candidate_compare.get("warning_flags") or []) if str(item or "")
            ],
        },
        "evidence_refs": {
            str(key): str(value or "")
            for key, value in evidence_refs.items()
        },
        "artifacts": {
            "last_path": str(artifacts.get("last_path") or ""),
            "history_dir": str(artifacts.get("history_dir") or ""),
        },
    }


def _held_action_compare_blocked_by_advisory_only(compare: dict[str, Any]) -> bool:
    compare_status = str(compare.get("system_review_status") or "")
    compare_candidate = compare.get("candidate_compare") if isinstance(compare.get("candidate_compare"), dict) else {}
    return bool(
        compare_status in {"blocked", "failed"}
        and str(compare.get("blocking_reason") or "")
        in {
            "promotion_recommendation_blocked",
            "profit_path_has_dominant_loss_layers",
            "compare_new_dominant_loss_layers",
        }
        and bool(compare_candidate.get("structural_contract_ok"))
        and bool(compare_candidate.get("mainline_semantics_ok"))
        and bool(compare_candidate.get("attribution_explained"))
        and not bool(compare_candidate.get("new_execution_failures"))
        and not bool(compare_candidate.get("new_drawdown_regression"))
        and not bool(compare_candidate.get("new_turnover_cost_regression"))
    )


def _clean_string_list(values: Any) -> list[str]:
    return [str(item or "") for item in (values or []) if str(item or "")]


def _zero_behavior_cleanup_allowed(row: dict[str, Any]) -> bool:
    return bool(row.get("zero_behavior_cleanup_allowed", row.get("zero_behavior_apply_allowed", False)))


def _zero_behavior_cleanup_blockers(row: dict[str, Any]) -> list[str]:
    return _clean_string_list(row.get("zero_behavior_cleanup_blockers", row.get("zero_behavior_blockers")))


def _build_step_c_system_gate_snapshot(
    system_review_gate: dict[str, Any],
    *,
    include_policy_details: bool,
    include_profitability_core_horizons: bool,
    include_rl_closure_details: bool,
) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "offline_eval_status": str(system_review_gate.get("offline_eval_status") or ""),
        "promotion_evidence_status": str(system_review_gate.get("promotion_evidence_status") or ""),
        "profit_path_status": str(system_review_gate.get("profit_path_status") or ""),
        "rl_closure_readiness_status": str(system_review_gate.get("rl_closure_readiness_status") or ""),
        "formal_mainline_change_allowed": bool(system_review_gate.get("formal_mainline_change_allowed")),
        "profitability_gate_reason": str(system_review_gate.get("profitability_gate_reason") or ""),
        "posterior_reason": str(system_review_gate.get("posterior_reason") or ""),
        "posterior_windows_used": int(system_review_gate.get("posterior_windows_used") or 0),
        "posterior_traders_ready_count": int(system_review_gate.get("posterior_traders_ready_count") or 0),
    }
    if include_policy_details:
        snapshot.update(
            {
                "rl_feedback_policy": str(system_review_gate.get("rl_feedback_policy") or ""),
                "rl_closure_reason": str(system_review_gate.get("rl_closure_reason") or ""),
                "promotion_decision": str(system_review_gate.get("promotion_decision") or ""),
                "dominant_loss_layers": _clean_string_list(system_review_gate.get("dominant_loss_layers")),
            }
        )
    if include_profitability_core_horizons:
        snapshot["profitability_gate_core_horizons"] = _clean_string_list(
            system_review_gate.get("profitability_gate_core_horizons")
        )
    if include_rl_closure_details:
        current_evidence = system_review_gate.get("rl_closure_current_evidence")
        snapshot["rl_closure_current_evidence"] = dict(current_evidence) if isinstance(current_evidence, dict) else {}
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
        selected_review = reviews.get(selected_field) if isinstance(reviews.get(selected_field), dict) else {}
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

    local_shadow = selected_review.get("local_shadow") if isinstance(selected_review.get("local_shadow"), dict) else {}
    bounded_transfer_review = (
        selected_review.get("bounded_transfer_review")
        if isinstance(selected_review.get("bounded_transfer_review"), dict)
        else {}
    )
    system_review_gate = (
        selected_review.get("system_review_gate") if isinstance(selected_review.get("system_review_gate"), dict) else {}
    )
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


def build_held_action_same_direction_assist_apply_request_summary(
    *,
    held_action_same_direction_assist: dict[str, Any] | None,
    held_action_same_direction_assist_gate: dict[str, Any] | None,
    held_action_same_direction_assist_apply_candidate_compare: dict[str, Any] | None,
) -> dict[str, Any] | None:
    held = held_action_same_direction_assist if isinstance(held_action_same_direction_assist, dict) else {}
    gate = held_action_same_direction_assist_gate if isinstance(held_action_same_direction_assist_gate, dict) else {}
    compare = (
        held_action_same_direction_assist_apply_candidate_compare
        if isinstance(held_action_same_direction_assist_apply_candidate_compare, dict)
        else {}
    )
    current_stage = str(held.get("current_stage") or held.get("same_direction_assist_stage") or gate.get("current_stage") or "")
    next_stage = str(gate.get("next_stage") or "h2_same_direction_assist")
    compare_status = str(compare.get("system_review_status") or "")
    gate_status = str(gate.get("status") or "")
    formal_apply_candidate_allowed = bool(gate.get("formal_apply_candidate_allowed"))
    auto_apply_enabled = bool(formal_apply_candidate_allowed and gate_status == "passed")
    if auto_apply_enabled:
        request_status = "auto_apply_active"
        next_action = "keep_same_direction_assist_auto_enabled"
        blocking_reason = ""
    elif gate_status in {"blocked_by_structure", "blocked_pending_system_review", "capital_action_blocked"}:
        request_status = "blocked"
        next_action = "keep_formal_candidate_readonly_disable_apply_candidate"
        blocking_reason = str(gate.get("reason") or compare.get("blocking_reason") or "")
    elif gate_status in {"missing_system_evidence", "await_apply_candidate_compare"}:
        request_status = "pending"
        next_action = "wait_for_compare_or_missing_evidence"
        blocking_reason = str(gate.get("reason") or compare.get("blocking_reason") or "")
    elif compare_status == "blocked":
        request_status = "blocked"
        next_action = "keep_formal_candidate_readonly_disable_apply_candidate"
        blocking_reason = str(compare.get("blocking_reason") or gate.get("reason") or "")
    elif compare_status == "failed":
        request_status = "failed"
        next_action = "keep_formal_candidate_readonly_disable_apply_candidate"
        blocking_reason = str(compare.get("blocking_reason") or gate.get("reason") or "")
    elif compare_status == "pending":
        request_status = "pending"
        next_action = "wait_for_compare_or_missing_evidence"
        blocking_reason = str(compare.get("blocking_reason") or gate.get("reason") or "")
    else:
        request_status = "missing"
        next_action = "build_apply_candidate_compare_first"
        blocking_reason = str(compare.get("blocking_reason") or gate.get("reason") or "")
    if auto_apply_enabled:
        headline = (
            "H2 same_direction_assist 当前按客观门槛自动进入正式同方向辅助层："
            "满足条件就自动生效，但仍不会自动改正式持仓动作。"
        )
    elif request_status == "blocked":
        headline = (
            "H2 same_direction_assist 当前未自动进入正式同方向辅助层："
            f"总 gate={gate_status or 'missing'}；阻断={blocking_reason or 'unknown'}；"
            "compare 通过只代表证据来源可用，不能绕过总 gate。"
        )
    elif request_status == "pending":
        headline = (
            "H2 same_direction_assist 当前等待证据补齐："
            f"总 gate={gate_status or 'missing'}；compare={compare_status or 'missing'}；"
            "未满足前只保留 formal_candidate 只读状态。"
        )
    else:
        headline = (
            "H2 same_direction_assist 当前缺少正式申请摘要证据："
            "先补 gate 与 apply_candidate compare，再判断是否允许自动接线。"
        )
    return {
        "request_status": request_status,
        "current_stage": current_stage,
        "next_stage": next_stage,
        "formal_apply_candidate_allowed": formal_apply_candidate_allowed,
        "manual_decision_required": False,
        "auto_apply_enabled": auto_apply_enabled,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "eligible_traders": [
            str(item or "") for item in (gate.get("eligible_traders") or held.get("eligible_traders") or []) if str(item or "")
        ],
        "blocked_traders": [
            str(item or "") for item in (gate.get("blocked_traders") or held.get("blocked_traders") or []) if str(item or "")
        ],
        "compare_system_review_status": compare_status,
        "gate_status": gate_status,
        "blocking_reason": blocking_reason,
        "soft_warnings": [
            *[str(item or "") for item in (gate.get("system_warnings") or []) if str(item or "")],
            *[str(item or "") for item in (compare.get("soft_warnings") or []) if str(item or "")],
        ],
        "next_action": next_action,
        "headline": headline,
    }


def build_upstream_selection_repair_priority_summary(rootcause: dict[str, Any] | None) -> dict[str, Any]:
    quality_section = (
        rootcause.get("quality_section")
        if isinstance(rootcause, dict) and isinstance(rootcause.get("quality_section"), dict)
        else {}
    )
    priority = (
        quality_section.get("upstream_selection_repair_priority")
        if isinstance(quality_section.get("upstream_selection_repair_priority"), dict)
        else {}
    )
    if priority:
        rows = priority.get("priority_rows") if isinstance(priority.get("priority_rows"), list) else []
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


def build_responsibility_layer_1_completion_summary(
    *,
    stock_selection_quality: dict[str, Any] | None,
    style_fit_shadow_report: dict[str, Any] | None,
    upstream_selection_repair_priority: dict[str, Any] | None,
) -> dict[str, Any]:
    quality = stock_selection_quality if isinstance(stock_selection_quality, dict) else {}
    style_fit = style_fit_shadow_report if isinstance(style_fit_shadow_report, dict) else {}
    repair_priority = (
        upstream_selection_repair_priority
        if isinstance(upstream_selection_repair_priority, dict)
        else {}
    )
    style_summary = style_fit.get("summary") if isinstance(style_fit.get("summary"), dict) else {}

    quality_trader_count = int(quality.get("trader_count") or len(quality.get("by_trader") or {}))
    style_fit_available_count = int(
        style_fit.get("available_trader_count")
        or style_summary.get("available_trader_count")
        or 0
    )
    style_fit_loaded_count = int(style_fit.get("style_fit_shadow_loaded_trader_count") or 0)
    style_fit_source_mode = str(style_fit.get("style_fit_source_mode") or style_summary.get("style_fit_source_mode") or "")
    repair_priority_status = str(repair_priority.get("status") or "")
    priority_rows = repair_priority.get("priority_rows") if isinstance(repair_priority.get("priority_rows"), list) else []

    blockers: list[str] = []
    if not quality:
        blockers.append("stock_selection_quality_missing")
    if quality and quality_trader_count < 4:
        blockers.append("stock_selection_quality_not_4_trader")
    if not str(quality.get("feature_set_version") or ""):
        blockers.append("selector_feature_set_version_missing")
    if not style_fit:
        blockers.append("style_fit_shadow_report_missing")
    if style_fit and style_fit_source_mode != "supervised":
        blockers.append("style_fit_source_not_supervised")
    if style_fit and style_fit_available_count < 4:
        blockers.append("style_fit_not_4_trader")
    if style_fit and style_fit_loaded_count > 0 and style_fit_loaded_count < 4:
        blockers.append("style_fit_model_not_4_trader")
    if repair_priority_status != "ready":
        blockers.append("upstream_selection_repair_priority_not_ready")
    if repair_priority_status == "ready" and not priority_rows:
        blockers.append("upstream_selection_repair_priority_rows_missing")

    soft_warnings: list[str] = []
    if bool(style_fit.get("formal_use_allowed", False)):
        soft_warnings.append("style_fit_shadow_formal_use_allowed_unexpected")
    style_fit_mismatch_count = int(
        style_fit.get("mismatch_trader_count")
        or style_summary.get("mismatch_trader_count")
        or 0
    )
    if style_fit_mismatch_count > 0:
        soft_warnings.append(f"style_fit_mismatch_trader_count={style_fit_mismatch_count}")
    if quality and str(quality.get("execution_mode") or "") != "training_runtime":
        soft_warnings.append(f"stock_selection_quality_execution_mode={str(quality.get('execution_mode') or 'missing')}")

    selector_responsibility_review_ready = not blockers
    status = (
        "complete_readonly_selector_responsibility_strict_money_split"
        if selector_responsibility_review_ready
        else "in_progress"
    )
    rl_io_migration_audit = {
        "status": "field_level_review_ready_no_additional_deletion",
        "scope": "layer_1_selector_upstream_candidate_quality",
        "rule": "selector_handoff_does_not_imply_deleting_all_candidate_fields",
        "transferred_responsibilities": [
            "upstream_candidate_quality_review",
            "trader_style_fit_reference",
            "upstream_repair_priority_order",
        ],
        "rl_inputs_to_review_before_next_reduction": [
            {
                "field": "selection_scores_raw",
                "current_decision": "runtime_input_removed_signal_trace_preserved",
                "reason": "zero_behavior_cleanup_landed;formal_signal_audit_trace_still_kept",
            },
            {
                "field": "effective_scores",
                "current_decision": "keep_formal_input_not_deletion",
                "reason": "rank_based_strength_supplier_wiring_landed_but_original_field_has_consumers",
            },
            {
                "field": "ranked_symbols",
                "current_decision": "formal_owner_handoff_applied_keep_field_for_trace",
                "reason": "candidate_order_owner_handoff_applied_but_field_still_needed_by_trace_fallback_and_review_consumers",
            },
        ],
        "rl_outputs_to_review_before_next_reduction": [
            {
                "field": "confidence",
                "current_decision": "keep_with_rank_based_strength_wiring_guard",
                "reason": "selector_strength_explanation_can_feed_strength_fields_but_not_orders_or_positions",
            },
            {
                "field": "raw_strength",
                "current_decision": "keep_with_rank_based_strength_wiring_guard",
                "reason": "selector_strength_explanation_can_feed_strength_fields_but_not_orders_or_positions",
            },
            {
                "field": "effective_selection_score",
                "current_decision": "keep_rank_based_strength_trace_not_deletion",
                "reason": "serves_explanation_and_audit_after_strength_supplier_handoff",
            },
            {
                "field": "target_position",
                "current_decision": "keep_stable_signal_field_not_selector_output",
                "reason": "must_not_be_read_as_selector_or_rl_final_decision",
            },
        ],
        "field_closure_review": {
            "status": "layer_1_no_additional_runtime_input_removal_now",
            "already_landed": [
                "selection_scores_raw_removed_from_rl_runtime_input_signal_trace_preserved",
                "confidence_raw_strength_effective_selection_score_strength_responsibility_downgraded_fields_retained",
            ],
            "still_retained": [
                {
                    "field": "effective_scores",
                    "reason": "formal_rl_serving_input_and_fallback_after_rank_based_strength_wiring",
                    "deletion_allowed": False,
                },
                {
                    "field": "ranked_symbols",
                    "reason": "candidate_order_context_and_rank_based_derivation_context_still_blocked_readonly",
                    "deletion_allowed": False,
                },
            ],
            "candidate_inputs_for_removal": [],
            "next_before_any_additional_reduction": [
                "consumer_audit_for_effective_scores_and_ranked_symbols",
                "plan_level_no_delta_fixture_for_orders_positions_target_position_action_hint",
                "manual_signout_if_runtime_input_or_formal_behavior_changes",
            ],
            "formal_behavior_change_allowed": False,
            "must_not_read_as": [
                "effective_scores_can_be_deleted_after_strength_wiring",
                "ranked_symbols_can_be_deleted_after_selection_scores_raw_cleanup",
                "selector_handoff_unblocks_order_or_position_changes",
            ],
        },
        "must_not_read_as": [
            "effective_scores_can_be_deleted",
            "ranked_symbols_can_be_deleted",
            "selector_strength_can_change_target_position",
            "selector_handoff_means_rl_mainline_released",
        ],
    }
    return {
        "responsibility_layer": "layer_1_selector_upstream_candidate_quality",
        "owner_modules": [
            "strategies/stock_selector_lgbm_ranker.py",
            "zservices/training/stock_selection_quality_service.py",
            "zservices/preflight/style_fit_shadow_report_service.py",
            "tools/run_stock_selector_quality_repair.py",
        ],
        "completion_scope": "current_phase_readonly_selector_quality_style_fit_and_repair_priority",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "selector_responsibility_review_ready": selector_responsibility_review_ready,
        "formal_selector_model_change_allowed": False,
        "formal_selector_registry_change_allowed": False,
        "formal_selector_money_improvement_confirmed": False,
        "stock_selection_quality_ready": bool(quality) and quality_trader_count >= 4,
        "stock_selection_quality_trader_count": quality_trader_count,
        "feature_set_version": str(quality.get("feature_set_version") or ""),
        "label_family_version": str(quality.get("label_family_version") or ""),
        "training_profile_id": str(quality.get("training_profile_id") or ""),
        "style_fit_ready": bool(style_fit) and style_fit_source_mode == "supervised" and style_fit_available_count >= 4,
        "style_fit_source_mode": style_fit_source_mode,
        "style_fit_available_trader_count": style_fit_available_count,
        "style_fit_shadow_loaded_trader_count": style_fit_loaded_count,
        "style_fit_fit_trader_count": int(style_fit.get("fit_trader_count") or style_summary.get("fit_trader_count") or 0),
        "style_fit_mismatch_trader_count": style_fit_mismatch_count,
        "upstream_selection_repair_priority_status": repair_priority_status,
        "upstream_selection_repair_priority_summary": str(repair_priority.get("summary_line") or ""),
        "rl_io_migration_audit": rl_io_migration_audit,
        "priority_traders": [
            str(row.get("trader_type") or "") for row in priority_rows if isinstance(row, dict) and str(row.get("trader_type") or "")
        ],
        "behavior_delta_scope": (
            "readonly_selector_quality_style_fit_repair_priority_only;"
            "no_selector_training_or_registry_change"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_selector_model_change_allowed=false",
            "formal_selector_registry_change_allowed=false",
            "formal_selector_money_improvement_confirmed=false",
            "no_order_change",
            "no_target_position_change",
            "no_rl_training_label_feedback",
            "selector_pair_evidence_required_before_money_claim",
        ],
        "rollback_plan": "ignore_responsibility_layer_1_completion_card_keep_existing_selector_registry_and_quality_reports",
        "system_evidence_status": "not_blocking_readonly_completion"
        if selector_responsibility_review_ready
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "soft_warnings": soft_warnings,
        "headline": (
            "第 1 层当前阶段已完成：selector 已有 stock_selection_quality、监督式 style_fit 和上游修题优先级读板；正式模型/registry 改动与真钱改善结论仍需 pair 证据另行放行。"
            if selector_responsibility_review_ready
            else "第 1 层当前阶段尚未完成：先补齐 stock_selection_quality、监督式 style_fit 和上游修题优先级读板。"
        ),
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


def _next_required_action_for_selector_pair_review(
    *,
    adoption_recommendation: str,
) -> str:
    if adoption_recommendation == "already_adopted_in_current_production":
        return "monitor_current_production"
    if adoption_recommendation == "run_paired_selector_repair_before_adopt":
        return "run_or_reuse_paired_control_before_selector_adopt"
    if adoption_recommendation == "do_not_adopt":
        return "do_not_repeat_negative_route_design_next_hypothesis"
    if adoption_recommendation:
        return "manual_review_pair_evidence"
    return "pair_evidence_missing"


def _build_pair_evidence_by_selected_trader(
    *,
    selected_repair_traders: list[str],
    pair_reviews: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    pair_reviews_by_trader = {
        str(row.get("trader_type") or ""): row
        for row in pair_reviews
        if isinstance(row, dict) and str(row.get("trader_type") or "")
    }
    pair_evidence_by_selected_trader: list[dict[str, Any]] = []
    for trader_type in selected_repair_traders:
        review = pair_reviews_by_trader.get(trader_type, {})
        adoption_recommendation = str(
            review.get("adoption_recommendation") or "run_paired_selector_repair_before_adopt"
        )
        pair_evidence_by_selected_trader.append(
            {
                "trader_type": trader_type,
                "review_status": str(review.get("review_status") or "not_run"),
                "adoption_recommendation": adoption_recommendation,
                "paired_control_run_id": str(review.get("paired_control_run_id") or ""),
                "candidate_run_id": str(review.get("candidate_run_id") or ""),
                "candidate_weighted_top10_avg_return": review.get("candidate_weighted_top10_avg_return"),
                "candidate_weighted_total_score": review.get("candidate_weighted_total_score"),
                "next_required_action": _next_required_action_for_selector_pair_review(
                    adoption_recommendation=adoption_recommendation,
                ),
            }
        )
    return pair_evidence_by_selected_trader


def _resolve_paired_control_evidence_status(
    *,
    selected_repair_traders: list[str],
    pair_evidence_by_selected_trader: list[dict[str, Any]],
) -> str:
    selected_review_statuses = {
        str(item.get("adoption_recommendation") or "")
        for item in pair_evidence_by_selected_trader
        if str(item.get("adoption_recommendation") or "")
    }
    if not selected_repair_traders:
        return "missing_selected_repair_traders"
    if selected_review_statuses and all(
        item == "already_adopted_in_current_production" for item in selected_review_statuses
    ):
        return "all_selected_pairs_adopted_in_current_production"
    if "already_adopted_in_current_production" in selected_review_statuses:
        return "partial_selected_pair_evidence_present"
    if selected_review_statuses:
        return "selected_pairs_need_review_or_run"
    return "selected_pair_evidence_missing"


def build_responsibility_layer_1_capability_handoff_summary(
    *,
    stock_selection_quality: dict[str, Any] | None,
    style_fit_shadow_report: dict[str, Any] | None,
    upstream_selection_repair_priority: dict[str, Any] | None,
    responsibility_layer_1_completion: dict[str, Any] | None,
    stock_selector_factor_matrix: dict[str, Any] | None = None,
    rl_step_c_effective_scores_system_review: dict[str, Any] | None = None,
    manual_review_ack: dict[str, Any] | None = None,
) -> dict[str, Any]:
    quality = stock_selection_quality if isinstance(stock_selection_quality, dict) else {}
    style_fit = style_fit_shadow_report if isinstance(style_fit_shadow_report, dict) else {}
    repair_priority = (
        upstream_selection_repair_priority
        if isinstance(upstream_selection_repair_priority, dict)
        else {}
    )
    completion = responsibility_layer_1_completion if isinstance(responsibility_layer_1_completion, dict) else {}
    priority_rows = repair_priority.get("priority_rows") if isinstance(repair_priority.get("priority_rows"), list) else []
    per_trader = style_fit.get("per_trader") if isinstance(style_fit.get("per_trader"), dict) else {}
    mismatch_traders = [
        str(trader)
        for trader, row in per_trader.items()
        if isinstance(row, dict) and str(row.get("style_fit_bucket") or "") == "mismatch"
    ]
    if not mismatch_traders:
        mismatch_traders = [
            str(row.get("trader_type") or "")
            for row in priority_rows
            if isinstance(row, dict) and str(row.get("trader_type") or "")
        ][:0]

    top_weaknesses = _build_selector_capability_top_weaknesses(
        priority_rows=priority_rows,
        per_trader=per_trader,
    )

    blockers: list[str] = []
    if completion.get("status") != "complete_readonly_selector_responsibility_strict_money_split":
        blockers.append("responsibility_layer_1_completion_not_ready")
    if not quality:
        blockers.append("stock_selection_quality_missing")
    if not style_fit:
        blockers.append("style_fit_shadow_report_missing")
    if repair_priority.get("status") != "ready":
        blockers.append("upstream_selection_repair_priority_not_ready")
    if not top_weaknesses:
        blockers.append("top_selector_weaknesses_missing")

    ready = not blockers
    selected_repair_traders = [
        str(row.get("trader_type") or "") for row in top_weaknesses if str(row.get("trader_type") or "")
    ]
    pair_reviews = _build_selector_repair_pair_reviews(
        stock_selector_factor_matrix=stock_selector_factor_matrix,
        selected_repair_traders=selected_repair_traders,
    )
    production_candidates = _build_selector_repair_production_candidates(pair_reviews=pair_reviews)
    negative_pair_reviews = [
        row for row in pair_reviews if isinstance(row, dict) and row.get("adoption_recommendation") == "do_not_adopt"
    ]
    adopted_pair_reviews = [
        row
        for row in pair_reviews
        if isinstance(row, dict)
        and row.get("adoption_recommendation") == "already_adopted_in_current_production"
    ]
    next_hypotheses = _build_selector_repair_next_hypotheses(
        selected_repair_traders=selected_repair_traders,
        rejected_pair_reviews=negative_pair_reviews,
    )
    recommended_next_action, pair_review_status = _resolve_selector_pair_review_next_step(
        ready=ready,
        selected_repair_traders=selected_repair_traders,
        pair_reviews=pair_reviews,
        production_candidates=production_candidates,
        negative_pair_reviews=negative_pair_reviews,
        adopted_pair_reviews=adopted_pair_reviews,
    )
    pair_evidence_by_selected_trader = _build_pair_evidence_by_selected_trader(
        selected_repair_traders=selected_repair_traders,
        pair_reviews=pair_reviews,
    )
    paired_control_evidence_status = _resolve_paired_control_evidence_status(
        selected_repair_traders=selected_repair_traders,
        pair_evidence_by_selected_trader=pair_evidence_by_selected_trader,
    )
    responsibility_scope_validation = {
        "scope": "layer_1_selector_candidate_quality_style_fit_repair_priority",
        "status": "passed" if ready else "blocked",
        "responsibilities_in_scope": [
            "candidate_quality_review",
            "trader_style_matching_review",
            "next_trader_repair_priority_order",
        ],
        "evidence_in_scope": [
            "stock_selection_quality_ready",
            "supervised_style_fit_loaded",
            "upstream_selection_repair_priority_ready",
            "selected_repair_traders_present",
        ],
        "selected_repair_traders_covered": bool(selected_repair_traders),
        "selected_repair_traders": selected_repair_traders,
        "priority_handoff_claim": "selected_repair_priority_is_covered" if selected_repair_traders else "",
        "paired_control_evidence_status": paired_control_evidence_status,
        "pair_evidence_by_selected_trader": pair_evidence_by_selected_trader,
        "out_of_scope_hard_gates": [
            "final_portfolio_return",
            "downstream_position_sizing",
            "team_gate_formal_weight",
            "execution_constraint_loss",
            "formal_selector_registry_change",
        ],
        "does_not_claim": [
            "formal_selector_money_improvement",
            "formal_selector_registry_change_allowed",
            "rl_overall_burden_reduction_done",
        ],
        "headline": (
            "第 1 层只按 selector 职责验收：找票质量、风格分票和修题优先级已由现有读板接住；"
            "paired-control 只判断具体修法是否可 adopt，不否定修题优先级已接住。"
            if ready
            else "第 1 层 selector 职责范围证据未齐：先补 stock_selection_quality、style_fit 或修题优先级读板。"
        ),
    }
    effective_scores_review = (
        rl_step_c_effective_scores_system_review
        if isinstance(rl_step_c_effective_scores_system_review, dict)
        else {}
    )
    bounded_transfer_review = (
        effective_scores_review.get("bounded_transfer_review")
        if isinstance(effective_scores_review.get("bounded_transfer_review"), dict)
        else {}
    )
    behavior_delta_scope = (
        bounded_transfer_review.get("behavior_delta_scope")
        if isinstance(bounded_transfer_review.get("behavior_delta_scope"), dict)
        else {}
    )
    effective_scores_ready_for_review = bool(
        str(effective_scores_review.get("field") or "") == "effective_scores"
        and str(effective_scores_review.get("apply_path") or "") == "bounded_responsibility_transfer"
        and str(effective_scores_review.get("apply_path_status") or "") == "ready_for_bounded_transfer_review"
        and bool(bounded_transfer_review)
    )
    manual_review_item_id = (
        rl_step_c_bounded_transfer_item_id(effective_scores_review)
        if effective_scores_ready_for_review
        else ""
    )
    ack_payload = manual_review_ack if isinstance(manual_review_ack, dict) else {}
    ack_entries = ack_payload.get("ack") if isinstance(ack_payload.get("ack"), dict) else {}
    ack_entry = (
        ack_entries.get(manual_review_item_id)
        if manual_review_item_id and isinstance(ack_entries.get(manual_review_item_id), dict)
        else {}
    )
    manual_review_acknowledged = bool(
        manual_review_item_id
        and isinstance(ack_entries, dict)
        and manual_review_item_id in ack_entries
    )
    manual_review_status = (
        "closed_not_deletion"
        if manual_review_acknowledged
        else "pending_manual_review"
        if effective_scores_ready_for_review
        else "missing_review_card"
    )
    manual_review_closure_readout = {
        "status": manual_review_status,
        "manual_review_item_id": manual_review_item_id,
        "ack_state_source": "runtime_data/manual_review_ack.json",
        "acknowledged": bool(manual_review_acknowledged),
        "ack_at": str(ack_entry.get("ack_at") or ""),
        "ack_note_present": bool(str(ack_entry.get("note") or "").strip()),
        "required_ack_meaning": str(
            (
                bounded_transfer_review.get("manual_review_closure_contract")
                if isinstance(bounded_transfer_review.get("manual_review_closure_contract"), dict)
                else {}
            ).get("ack_meaning")
            or "effective_scores_bounded_transfer_review_closed_not_deletion"
        ),
        "closes_only": [
            "manual_review_pending_item",
            "strength_explanation_supplier_review_notice",
        ],
        "does_not_unlock": [
            "delete_effective_scores_runtime_input",
            "change_orders_or_positions",
            "change_reward_observation_action_space_or_rl_training_label",
            "enable_formal_rl_mainline_change",
        ],
        "next_allowed_work_after_ack": (
            "ranked_symbols_readonly_precondition_recheck_only"
            if manual_review_acknowledged
            else "manual_review_strength_explanation_supplier_only"
            if effective_scores_ready_for_review
            else "build_or_refresh_effective_scores_bounded_transfer_review"
        ),
        "formal_deletion_allowed_after_ack": False,
        "formal_behavior_apply_allowed_after_ack": False,
        "headline": (
            "effective_scores 人工评审 ack 已闭环：只关闭强弱解释供货方提醒，不允许删除字段或改变正式行为。"
            if manual_review_acknowledged
            else "effective_scores 人工评审待确认：ack 后也只关闭提醒，不允许删除字段或改变正式行为。"
            if effective_scores_ready_for_review
            else "effective_scores 人工评审卡缺失：先刷新有界职责迁移复核卡。"
        ),
    }
    strength_explanation_supplier_review = {
        "scope": "layer_1_selector_strength_explanation_supplier_readonly",
        "status": (
            "manual_review_closed_not_deletion"
            if manual_review_acknowledged
            else "ready_for_manual_review_not_deletion"
            if effective_scores_ready_for_review
            else "missing_effective_scores_bounded_transfer_review"
        ),
        "source_field": "effective_scores",
        "source_of_truth": str(
            bounded_transfer_review.get("source_of_truth")
            or "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
        ),
        "owner_module": str(bounded_transfer_review.get("owner_module") or ""),
        "replacement_source": str(bounded_transfer_review.get("replacement_source") or ""),
        "replacement_policy": str(bounded_transfer_review.get("replacement_policy") or ""),
        "allowed_changes": [
            str(item)
            for item in (behavior_delta_scope.get("allowed_changes") or [])
            if str(item).strip()
        ],
        "forbidden_changes": [
            str(item)
            for item in (behavior_delta_scope.get("forbidden_changes") or [])
            if str(item).strip()
        ],
        "ready_for_formal_deletion": bool(effective_scores_review.get("ready_for_formal_deletion")),
        "formal_behavior_apply_allowed": bool(effective_scores_review.get("formal_behavior_apply_allowed")),
        "manual_review_required": bool(bounded_transfer_review.get("manual_review_required")),
        "manual_review_item_id": manual_review_item_id,
        "manual_review_acknowledged": bool(manual_review_acknowledged),
        "manual_review_status": manual_review_status,
        "manual_review_closure_readout": manual_review_closure_readout,
        "ack_meaning": str(
            (
                bounded_transfer_review.get("manual_review_closure_contract")
                if isinstance(bounded_transfer_review.get("manual_review_closure_contract"), dict)
                else {}
            ).get("ack_meaning")
            or ""
        ),
        "does_not_claim": [
            "effective_scores_formal_deletion_allowed",
            "orders_or_positions_change_allowed",
            "rl_reward_observation_action_space_change_allowed",
            "formal_selector_registry_change_allowed",
            "rl_mainline_released",
        ],
        "next_required_action": (
            "ranked_symbols_readonly_precondition_recheck_only"
            if manual_review_acknowledged
            else "manual_review_strength_explanation_supplier_only"
            if effective_scores_ready_for_review
            else "build_or_refresh_effective_scores_bounded_transfer_review"
        ),
        "headline": (
            "第 1 层强弱解释供货候选已完成人工已读闭环：ack 只表示 effective_scores 强弱解释供货方评审已读，不允许删除 effective_scores 或改变正式行为。"
            if manual_review_acknowledged
            else "第 1 层强弱解释供货候选已可人工评审：rank_based_effective_score_v1 只允许接住 confidence/raw_strength/effective_selection_score 解释层，不允许删除 effective_scores 或改变正式行为。"
            if effective_scores_ready_for_review
            else "第 1 层强弱解释供货候选未齐：先刷新 effective_scores 的有界职责迁移复核卡。"
        ),
    }
    return {
        "responsibility_layer": "layer_1_selector_upstream_candidate_quality",
        "status": "ready_for_selector_repair_plan_readonly" if ready else "in_progress",
        "apply_path": "bounded_responsibility_transfer",
        "capability_scope": "selector_candidate_quality_style_fit_repair_priority",
        "responsibility_scope_validation": responsibility_scope_validation,
        "strength_explanation_supplier_review": strength_explanation_supplier_review,
        "script_added": False,
        "new_latest_or_history_added": False,
        "existing_evidence_sufficient_for_next_step": ready,
        "formal_selector_model_change_allowed": False,
        "formal_selector_registry_change_allowed": False,
        "formal_selector_money_claim_allowed": False,
        "source_of_truth": [
            "runtime_data/stock_selection_quality_last.json",
            "runtime_data/tmp/style_fit_shadow_report_last.json",
            "runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::quality_section.upstream_selection_repair_priority",
            "runtime_data/stock_selector_factor_matrix.json::experiment_records",
            "formal_evidence_summary.responsibility_layer_1_completion",
        ],
        "selected_repair_traders": selected_repair_traders,
        "top_weaknesses": top_weaknesses,
        "selector_repair_pair_review_status": pair_review_status,
        "tested_selector_repair_pair_reviews": pair_reviews,
        "rejected_selector_repair_hypotheses": negative_pair_reviews,
        "selector_repair_next_hypotheses": next_hypotheses,
        "selector_repair_production_candidates": production_candidates,
        "style_fit_mismatch_traders": mismatch_traders,
        "quality_run_id": str(quality.get("quality_run_id") or ""),
        "feature_set_version": str(quality.get("feature_set_version") or ""),
        "label_family_version": str(quality.get("label_family_version") or ""),
        "training_profile_id": str(quality.get("training_profile_id") or ""),
        "style_fit_source_mode": str(style_fit.get("style_fit_source_mode") or ""),
        "style_fit_shadow_loaded_trader_count": int(style_fit.get("style_fit_shadow_loaded_trader_count") or 0),
        "recommended_next_action": recommended_next_action,
        "rl_responsibility_transfer_progress": [
            "selector_owns_candidate_quality_review",
            "style_fit_owns_trader_style_matching_review",
            "upstream_repair_priority_owns_next_trader_repair_order",
        ],
        "behavior_delta_scope": (
            "readonly_selector_capability_handoff_plan_only;"
            "no_selector_training_registry_or_formal_trading_change"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "script_added=false",
            "new_latest_or_history_added=false",
            "formal_selector_model_change_allowed=false",
            "formal_selector_registry_change_allowed=false",
            "formal_selector_money_claim_allowed=false",
            "no_order_change",
            "no_target_position_change",
            "no_rl_reward_observation_serving_feedback",
        ],
        "rollback_plan": "ignore_responsibility_layer_1_capability_handoff_keep_existing_layer_1_completion_card",
        "system_evidence_status": "ready_for_readonly_selector_repair_plan" if ready else "missing_layer_1_capability_evidence",
        "blockers": blockers,
        "headline": (
            "第 1 层能力交接可继续推进：现有读板足够指出优先修题 trader，下一步用既有 selector 修题链做配对验证；当前不新增脚本、不改正式 registry。"
            if ready
            else "第 1 层能力交接暂不能推进：先补齐 selector 质量、监督式 style_fit 或上游修题优先级证据。"
        ),
    }


def build_responsibility_layer_2_completion_summary(
    *,
    style_fit_shadow_report: dict[str, Any] | None,
    held_action_score_report: dict[str, Any] | None,
    held_action_formal_candidate_evidence: dict[str, Any] | None,
    held_action_same_direction_assist_gate: dict[str, Any] | None,
    held_action_same_direction_assist_apply_request: dict[str, Any] | None,
) -> dict[str, Any]:
    style_fit = style_fit_shadow_report if isinstance(style_fit_shadow_report, dict) else {}
    held_shadow = held_action_score_report if isinstance(held_action_score_report, dict) else {}
    held_candidate = (
        held_action_formal_candidate_evidence
        if isinstance(held_action_formal_candidate_evidence, dict)
        else {}
    )
    h2_gate = (
        held_action_same_direction_assist_gate
        if isinstance(held_action_same_direction_assist_gate, dict)
        else {}
    )
    h2_request = (
        held_action_same_direction_assist_apply_request
        if isinstance(held_action_same_direction_assist_apply_request, dict)
        else {}
    )

    style_fit_ready = bool(style_fit)
    held_shadow_ready = bool(held_shadow) and not bool(held_shadow.get("formal_use_allowed")) and str(held_shadow.get("evidence_mode") or "") in {
        "diagnostic",
        "formal_candidate",
        "shadow",
        "supervised_shadow",
    }
    held_formal_candidate_ready = bool(held_candidate) and str(held_candidate.get("evidence_mode") or "") in {
        "formal_candidate",
        "supervised_formal_candidate",
    }
    h2_readboard_ready = bool(h2_gate) and bool(h2_request) and str(h2_request.get("next_stage") or "") == "h2_same_direction_assist"
    h3_frozen = True
    blockers: list[str] = []
    if not style_fit_ready:
        blockers.append("style_fit_readboard_missing")
    if not held_shadow_ready:
        blockers.append("held_action_score_shadow_missing")
    if not held_formal_candidate_ready:
        blockers.append("held_action_formal_candidate_missing")
    if not h2_readboard_ready:
        blockers.append("h2_same_direction_assist_readboard_missing")
    status = "complete_h0_to_h2_readonly_assist_h3_frozen" if not blockers and h3_frozen else "in_progress"
    h2_auto_apply_enabled = bool(h2_request.get("auto_apply_enabled"))
    h2_request_status = str(h2_request.get("request_status") or "")
    formal_traders = ["stable", "trend", "opportunistic", "explorer"]
    h2_candidate_by_trader = (
        held_candidate.get("h2_candidate_by_trader")
        if isinstance(held_candidate.get("h2_candidate_by_trader"), dict)
        else {}
    )
    h2_readiness_by_trader = (
        held_candidate.get("same_direction_assist_readiness_by_trader")
        if isinstance(held_candidate.get("same_direction_assist_readiness_by_trader"), dict)
        else {}
    )
    h2_candidate_traders: list[str] = []
    h2_missing_traders: list[str] = []
    h2_trader_rows: dict[str, Any] = {}
    for trader in formal_traders:
        readiness = h2_readiness_by_trader.get(trader) if isinstance(h2_readiness_by_trader.get(trader), dict) else {}
        stage = str(readiness.get("same_direction_assist_stage") or "")
        candidate = bool(h2_candidate_by_trader.get(trader)) or stage == "h2_candidate"
        if candidate:
            h2_candidate_traders.append(trader)
        else:
            h2_missing_traders.append(trader)
        h2_trader_rows[trader] = {
            "h2_candidate": candidate,
            "same_direction_assist_stage": stage,
            "used_for_behavior": False,
            "behavior_scope": "h2_auxiliary_evidence_only_no_order_or_target_delta",
        }
    h2_trader_coverage_summary = {
        "status": "all_formal_traders_have_h2_candidate_trace" if not h2_missing_traders else "partial_h2_candidate_trace",
        "formal_traders": formal_traders,
        "candidate_traders": h2_candidate_traders,
        "missing_candidate_traders": h2_missing_traders,
        "candidate_trader_count": len(h2_candidate_traders),
        "formal_trader_count": len(formal_traders),
        "by_trader": h2_trader_rows,
        "must_not_read_as": [
            "h2_owns_held_main_decision",
            "h2_can_override_h3_or_rl_mainline",
            "h2_can_change_orders_positions_or_target_position",
        ],
    }
    h2_same_direction_assist_effect_summary = {
        "status": "assist_path_visible_no_capital_behavior_delta",
        "assist_owner": "held_action_same_direction_assist",
        "assisted_owner": "h3_independent_override_or_existing_held_mainline",
        "used_for_behavior": False,
        "can_change_target_position": False,
        "can_change_orders_or_positions": False,
        "h2_gate_status": str(h2_gate.get("status") or ""),
        "h2_request_status": h2_request_status,
        "h2_blocking_reason": str(h2_request.get("blocking_reason") or h2_gate.get("reason") or ""),
        "human_read": (
            "H2 只说明正式 held 动作是否有同方向证据支持；"
            "真正接走 held 主裁决的是 H3，不是 H2。"
        ),
    }
    rl_io_migration_audit = {
        "status": "field_level_review_ready_h2_assist_only_h3_frozen",
        "scope": "layer_2_style_fit_held_action_score",
        "rule": "h2_same_direction_assist_does_not_replace_rl_held_main_decision",
        "transferred_responsibilities": [
            "style_fit_reference",
            "held_action_score_readonly_explanation",
            "h2_same_direction_assist_when_formal_mainline_already_has_same_direction_held_action",
        ],
        "h2_assist_evidence_fields": [
            {
                "field": "held_action_same_direction_assist",
                "current_decision": "keep_as_formal_assist_evidence_only",
                "reason": "h2_can_explain_or_confirm_same_direction_held_action_but_must_not_override_mainline",
            },
            {
                "field": "held_action_score",
                "current_decision": "keep_as_shadow_or_formal_candidate_score_evidence",
                "reason": "score_supports_h2_assist_readout_not_h3_independent_override",
            },
            {
                "field": "held_reasoning_snapshot",
                "current_decision": "keep_as_explanation_and_audit_trace",
                "reason": "downstream_review_needs_why_held_keep_reduce_exit_add_was_seen",
            },
        ],
        "rl_outputs_to_keep_for_held_mainline": [
            {
                "field": "local_intended_target_position_before_position_sizing",
                "current_decision": "keep_as_learning_intent_successor_local_held_intent",
                "reason": "h2_assist_does_not_own_base_held_target_or_exit_reduce_add_size",
            },
            {
                "field": "local_urgency_before_rebalance_scheduler",
                "current_decision": "keep_as_learning_intent_successor_local_action_intensity",
                "reason": "h2_assist_does_not_set_execution_urgency",
            },
            {
                "field": "action_hint",
                "current_decision": "keep_as_stable_signal_action_contract",
                "reason": "formal_consumers_still_depend_on_rl_mainline_action_shape",
            },
            {
                "field": "seat_action_mode",
                "current_decision": "keep_as_adapter_or_downstream_action_mode",
                "reason": "h2_may_read_held_mode_but_must_not_become_owner_of_held_main_decision",
            },
            {
                "field": "held_keep/held_reduce/held_exit/held_add",
                "current_decision": "compat_keep_after_h3_owner_handoff",
                "reason": "h2_same_direction_assist_does_not_own_held_main_decision;h3_owner_handoff_or_guarded_apply_owns_the_migration_path",
            },
        ],
        "currently_forbidden_changes": [
            "change_target_position",
            "change_orders",
            "change_positions",
            "change_formal_holding_decision",
            "enable_h3_independent_override",
            "change_team_gate_formal_weight",
            "feedback_held_action_score_to_rl_label",
            "change_reward_observation_action_space_serving_default_inputs_or_training_label",
        ],
        "h3_frozen_fields_or_behaviors": [
            "formal_holding_decision_override",
            "h3_independent_override",
            "team_gate_formal_weight",
            "rl_mainline_feedback",
        ],
        "held_mainline_io_boundary_review": {
            "status": "h2_assist_only_rl_held_mainline_outputs_retained",
            "h2_evidence_only_fields": [
                "held_action_same_direction_assist",
                "held_action_score",
                "held_reasoning_snapshot",
            ],
            "rl_mainline_outputs_retained_now": [
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
                "action_hint",
                "seat_action_mode",
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "future_h3_handoff_fields": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "future_h3_handoff_requires": [
                "formal_held_main_decision_owner_contract",
                "four_trader_shared_schema_and_consumers",
                "allowed_behavior_delta_scope_for_action_hint_seat_action_mode_target_position",
                "rl_inputs_outputs_removed_or_retained_written_before_apply",
                "no_reward_observation_action_space_serving_or_training_label_feedback",
            ],
            "field_rename_or_stop_output_allowed_now": False,
            "h3_handoff_relation": {
                "status": "h3_is_separate_held_main_decision_owner_path",
                "h2_role": "same_direction_assist_only",
                "h3_role": "held_main_decision_owner_handoff_and_guarded_apply",
                "why_keep_h2_auxiliary": (
                    "H2 用来解释和约束同方向 held 证据，避免把所有解释压力继续压回 RL；"
                    "它不替代 H3，也不直接改真钱订单。"
                ),
            },
            "must_not_read_as": [
                "h2_same_direction_assist_owns_held_main_decision",
                "held_action_score_can_replace_rl_action_hint",
                "held_keep_reduce_exit_add_can_be_removed_from_rl_outputs_now",
            ],
        },
        "next_allowed_action": "audit_consumers_before_downgrading_any_rl_held_input_or_output",
        "must_not_read_as": [
            "h2_assist_replaces_rl_held_mainline",
            "held_action_score_can_change_target_position",
            "h3_frozen_blocks_h2_same_direction_assist",
            "rl_held_outputs_can_be_deleted_now",
        ],
    }
    return {
        "responsibility_layer": "layer_2_style_fit_held_action_score",
        "owner_modules": [
            "style_fit",
            "zservices/preflight/held_action_score_report_service.py",
            "zservices/preflight/held_action_formal_candidate_evidence_service.py",
            "zservices/preflight/held_action_same_direction_assist_apply_candidate_compare_service.py",
        ],
        "completion_scope": "current_phase_h0_to_h2_readonly_or_same_direction_assist",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "style_fit_ready": style_fit_ready,
        "held_shadow_ready": held_shadow_ready,
        "held_formal_candidate_ready": held_formal_candidate_ready,
        "h2_readboard_ready": h2_readboard_ready,
        "h2_auto_apply_enabled": h2_auto_apply_enabled,
        "h2_request_status": h2_request_status,
        "h2_gate_status": str(h2_gate.get("status") or ""),
        "h2_blocking_reason": str(h2_request.get("blocking_reason") or h2_gate.get("reason") or ""),
        "h2_trader_coverage_summary": h2_trader_coverage_summary,
        "h2_same_direction_assist_effect_summary": h2_same_direction_assist_effect_summary,
        "h3_main_decision_path": {
            "status": "separate_h3_owner_or_guarded_apply_path",
            "h2_dependency": "h2_can_supply_auxiliary_same_direction_evidence_but_is_not_required_to_be_main_owner",
            "recommended_focus": "keep_h2_auxiliary_then_verify_h3_all_held_signals_guarded_apply",
        },
        "h3_independent_override_allowed": False,
        "h3_freeze_reason": "legacy_layer2_status_kept_for_compat;h3_release_state_is_reported_by_held_action_h3_stage_completion_and_h3_behavior_delta_release_candidate_review",
        "rl_io_migration_audit": rl_io_migration_audit,
        "behavior_delta_scope": (
            "style_fit_small_weight_sorting_and_held_same_direction_assist_only;"
            "no_target_position_or_order_override"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_holding_decision_override=false",
            "no_order_change",
            "no_target_position_change",
            "no_rl_training_label_feedback",
        ],
        "rollback_plan": "disable_h2_same_direction_assist_keep_h0_h1_readonly_evidence",
        "system_evidence_status": "not_blocking_readonly_completion"
        if status.startswith("complete_")
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "headline": (
            "第 2 层当前阶段已完成：style_fit 与 held_action_score 已形成 H0-H2 只读/同方向辅助闭环，H3 主裁决状态由独立 H3 摘要承接。"
            if status.startswith("complete_")
            else "第 2 层当前阶段尚未完成：先补齐 style_fit、held shadow、formal_candidate 与 H2 读板。"
        ),
    }


def build_held_action_h3_stage_completion_summary(
    *,
    responsibility_layer_2_completion: dict[str, Any] | None,
    held_action_h3_independent_override_readiness: dict[str, Any] | None,
    held_quality_for_team_gate_shadow: dict[str, Any] | None,
) -> dict[str, Any]:
    layer2 = responsibility_layer_2_completion if isinstance(responsibility_layer_2_completion, dict) else {}
    h3_readiness = (
        held_action_h3_independent_override_readiness
        if isinstance(held_action_h3_independent_override_readiness, dict)
        else {}
    )
    held_quality = (
        held_quality_for_team_gate_shadow
        if isinstance(held_quality_for_team_gate_shadow, dict)
        else {}
    )

    expected_policy = "forbid_direct_feedback_except_auxiliary_context_experiment"
    layer2_ready = str(layer2.get("status") or "") == "complete_h0_to_h2_readonly_assist_h3_frozen"
    readiness_card_ready = (
        str(h3_readiness.get("status") or "") == "blocked_h3_frozen"
        and str(h3_readiness.get("current_stage") or "") == "h3_research_readiness"
        and str(h3_readiness.get("all_trader_enable_policy") or "") == "all_or_none"
    )
    h3_formal_frozen = (
        not bool(h3_readiness.get("global_h3_enable_allowed"))
        and not bool(h3_readiness.get("formal_apply_allowed"))
        and not bool(h3_readiness.get("behavior_changed"))
        and not bool(h3_readiness.get("formal_holding_decision_override"))
    )
    feature_scope_ready = (
        int(h3_readiness.get("shared_feature_count") or 0) > 0
        and str(h3_readiness.get("feature_scope_mode") or "")
        == "shared_held_factors_plus_trader_specific_features"
    )
    team_gate_shadow_ready = (
        str(held_quality.get("current_stage") or "") == "h3_team_gate_held_shadow"
        and bool(held_quality.get("team_gate_shadow_allowed"))
        and not bool(held_quality.get("team_gate_formal_weight_allowed"))
        and not bool(held_quality.get("behavior_changed"))
        and not bool(held_quality.get("formal_holding_decision_override"))
    )
    rl_feedback_guard_ready = (
        str(h3_readiness.get("rl_feedback_policy") or "") == expected_policy
        and str(held_quality.get("rl_feedback_policy") or "") == expected_policy
        and not bool(h3_readiness.get("default_rl_feedback_allowed"))
        and not bool(held_quality.get("default_rl_feedback_allowed"))
    )
    h3_responsibility_handoff_admission = (
        h3_readiness.get("responsibility_handoff_admission_review")
        if isinstance(h3_readiness.get("responsibility_handoff_admission_review"), dict)
        else {}
    )
    h3_precheck = (
        h3_responsibility_handoff_admission.get("formal_apply_precheck_minimal_checklist")
        if isinstance(h3_responsibility_handoff_admission.get("formal_apply_precheck_minimal_checklist"), dict)
        else {}
    )
    h3_handoff_checklist_closed = bool(h3_precheck.get("all_required_items_closed"))

    blockers: list[str] = []
    if not layer2_ready:
        blockers.append("responsibility_layer_2_completion_not_ready")
    if not readiness_card_ready:
        blockers.append("h3_independent_override_readiness_card_not_ready")
    if not h3_formal_frozen:
        blockers.append("h3_formal_override_not_frozen")
    if not feature_scope_ready:
        blockers.append("h3_shared_plus_trader_specific_feature_scope_missing")
    if not team_gate_shadow_ready:
        blockers.append("held_quality_for_team_gate_shadow_not_ready")
    if not rl_feedback_guard_ready:
        blockers.append("held_action_rl_feedback_guard_not_ready")
    h3_owner_handoff_applied = bool(h3_handoff_checklist_closed and not blockers)
    h3_owner_handoff = {
        "status": "applied_no_behavior_delta" if h3_owner_handoff_applied else "not_applied",
        "stage": "h3_formal_owner_handoff",
        "mode": "no_behavior_delta_owner_handoff",
        "held_main_decision_owner": (
            "h3_independent_override" if h3_owner_handoff_applied else "rl_or_existing_adapter_held_mainline"
        ),
        "previous_owner": "rl_or_existing_adapter_held_mainline",
        "formal_behavior_delta_allowed": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "orders_positions_target_position_action_hint_change_allowed": False,
        "manual_recovery_policy": "user_manual_project_backup_restore",
        "source": "held_action_h3_independent_override_readiness.formal_apply_precheck_minimal_checklist",
        "must_not_read_as": [
            "orders_or_positions_can_change",
            "target_position_or_action_hint_can_change",
            "rl_reward_observation_action_space_training_label_can_change",
            "profit_improvement_proven",
        ],
    }
    h3_guarded_behavior_release = {
        "status": (
            "released_ssot_default_guarded_all_held_signals_mode"
            if h3_owner_handoff_applied
            else "not_released_by_h3_stage_completion_card"
        ),
        "release_mode": (
            "ssot_default_guarded_all_held_signals"
            if h3_owner_handoff_applied
            else ""
        ),
        "held_main_decision_owner": str(h3_owner_handoff.get("held_main_decision_owner") or ""),
        "allowed_traders": ["stable", "trend", "opportunistic", "explorer"] if h3_owner_handoff_applied else [],
        "eligible_action_family": ["held_keep", "held_reduce", "held_exit", "held_add"]
        if h3_owner_handoff_applied
        else [],
        "default_runtime_behavior": (
            "ssot_all_held_signals_guarded_auto_candidate_noop_when_missing"
            if h3_owner_handoff_applied
            else ""
        ),
        "allowed_behavior_delta_fields_when_released": [
            "seat_action_mode",
            "signal_action",
            "action_hint",
            "target_position",
            "target_pct",
            "projection",
        ]
        if h3_owner_handoff_applied
        else [],
        "still_forbidden_surfaces": [
            "reward",
            "observation",
            "action_space",
            "training_label",
            "serving_default_inputs",
        ],
        "profitability_rule": (
            "not_required_to_be_more_profitable_for_responsibility_release;"
            "hard_stop_only_for_clear_h3_attributable_new_damage"
        ),
        "must_not_read_as": [
            "unbounded_h3_capital_release",
            "non_held_h3_apply_allowed",
            "rl_training_surface_can_change",
        ],
    }

    status = (
        "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen"
        if not blockers and h3_handoff_checklist_closed
        else "complete_readonly_h3_research_scaffold_formal_override_frozen"
        if not blockers
        else "in_progress"
    )
    return {
        "current_stage": "h3_independent_override_research_scaffold",
        "status": status,
        "apply_path": "capital_behavior_change",
        "completion_scope": (
            "h3_responsibility_handoff_checklist_complete_formal_capital_apply_still_frozen"
            if h3_handoff_checklist_closed
            else "h3_steps_1_to_4_readonly_research_and_step5_strict_formal_request_frozen"
        ),
        "step_statuses": {
            "step1_layer2_completion_kept": "passed" if layer2_ready else "blocked",
            "step2_h3_readiness_card": "passed" if readiness_card_ready and feature_scope_ready else "blocked",
            "step3_team_gate_held_shadow": "passed" if team_gate_shadow_ready else "blocked",
            "step4_rl_feedback_guard": "passed" if rl_feedback_guard_ready else "blocked",
            "step5_responsibility_handoff_checklist": (
                "passed_formal_apply_still_frozen"
                if h3_handoff_checklist_closed
                else "frozen_pending_h3_compare_and_capital_behavior_gate"
            ),
        },
        "h3_responsibility_handoff_checklist_closed": bool(h3_handoff_checklist_closed),
        "h3_formal_owner_handoff": dict(h3_owner_handoff),
        "h3_guarded_behavior_release": dict(h3_guarded_behavior_release),
        "held_main_decision_owner": str(h3_owner_handoff.get("held_main_decision_owner") or ""),
        "held_main_decision_owner_handoff_applied": bool(h3_owner_handoff_applied),
        "formal_behavior_delta_allowed": False,
        "global_h3_enable_allowed": False,
        "formal_apply_allowed": False,
        "formal_holding_decision_override_allowed": False,
        "team_gate_formal_weight_allowed": False,
        "rl_mainline_feedback_allowed": False,
        "all_trader_enable_policy": str(h3_readiness.get("all_trader_enable_policy") or ""),
        "ready_trader_count": int(h3_readiness.get("ready_trader_count") or 0),
        "blocked_trader_count": int(h3_readiness.get("blocked_trader_count") or 0),
        "shared_feature_count": int(h3_readiness.get("shared_feature_count") or 0),
        "feature_scope_mode": str(h3_readiness.get("feature_scope_mode") or ""),
        "team_gate_shadow_status": str(held_quality.get("status") or ""),
        "team_gate_shadow_usable_trader_count": int(held_quality.get("usable_trader_count") or 0),
        "team_gate_shadow_blocked_trader_count": int(held_quality.get("blocked_trader_count") or 0),
        "formal_apply_blockers": [
            str(item)
            for item in (
                h3_readiness.get("global_blockers")
                if isinstance(h3_readiness.get("global_blockers"), list)
                else []
            )
            if str(item or "").strip()
        ],
        "responsibility_handoff_admission_review": dict(h3_responsibility_handoff_admission),
        "behavior_delta_scope": (
            "readonly_h3_research_readiness_and_team_gate_held_shadow_only;"
            "no_formal_held_override_no_team_gate_weight_change_no_rl_mainline_feedback"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "global_h3_enable_allowed=false",
            "formal_apply_allowed=false",
            "formal_holding_decision_override_allowed=false",
            "team_gate_formal_weight_allowed=false",
            "rl_mainline_feedback_allowed=false",
            "h3_compare_required_before_any_formal_request",
            "capital_behavior_gate_required_before_formal_override",
        ],
        "rollback_plan": "ignore_held_action_h3_stage_completion_keep_h0_h2_outputs_and_h3_readonly_artifacts",
        "system_evidence_status": (
            "not_blocking_readonly_h3_research_completion"
            if not blockers
            else "missing_h3_research_scaffold_evidence"
        ),
        "blockers": blockers,
        "headline": (
            "H3 当前阶段已完成只读研究脚手架：H2 完成卡保持、H3 readiness 与 Team Gate held shadow 已接入读板，RL 直接反馈继续禁止；正式 independent_override 仍冻结。"
            if not blockers
            else "H3 当前阶段尚未完成：先补齐 H2 完成卡、H3 readiness、Team Gate held shadow 与 RL 反馈护栏。"
        ),
    }


def build_responsibility_layer_3_completion_summary(
    *,
    position_sizing_posterior: dict[str, Any] | None,
) -> dict[str, Any]:
    posterior = position_sizing_posterior if isinstance(position_sizing_posterior, dict) else {}
    if posterior and "trader_credibility_summary" not in posterior:
        posterior = _build_position_sizing_posterior_compact(posterior) or {}
    trader_credibility = (
        posterior.get("trader_credibility_summary")
        if isinstance(posterior.get("trader_credibility_summary"), dict)
        else {}
    )
    regime_credibility = (
        posterior.get("regime_conditional_credibility")
        if isinstance(posterior.get("regime_conditional_credibility"), dict)
        else {}
    )
    rebalance_thresholds = (
        posterior.get("rebalance_evidence_thresholds")
        if isinstance(posterior.get("rebalance_evidence_thresholds"), dict)
        else {}
    )

    windows_used = int(posterior.get("windows_used") or 0)
    traders_ready_count = int(posterior.get("traders_ready_count") or 0)
    trader_credibility_status = str(trader_credibility.get("status") or "")
    regime_status = str(regime_credibility.get("status") or "")
    rebalance_status = str(rebalance_thresholds.get("status") or "")
    ready_for_governed_enforce = bool(posterior.get("ready_for_governed_enforce"))
    enforce_reason = str(posterior.get("reason") or "")

    blockers: list[str] = []
    if not posterior:
        blockers.append("position_sizing_posterior_missing")
    if windows_used <= 0:
        blockers.append("posterior_windows_missing")
    if traders_ready_count <= 0:
        blockers.append("posterior_trader_ready_missing")
    if trader_credibility_status != "ready":
        blockers.append("trader_credibility_summary_not_ready")
    if rebalance_status != "readonly_diagnostic":
        blockers.append("rebalance_evidence_thresholds_not_readonly")

    soft_warnings: list[str] = []
    if regime_status and regime_status != "ready":
        soft_warnings.append(f"regime_conditional_credibility_status={regime_status}")
    elif not regime_status:
        soft_warnings.append("regime_conditional_credibility_missing")

    posterior_step_c_review_ready = not blockers
    status = (
        "complete_readonly_posterior_confidence_strict_enforce_split"
        if posterior_step_c_review_ready
        else "in_progress"
    )
    rl_io_migration_audit = {
        "status": "field_level_review_required_after_responsibility_handoff",
        "scope": "layer_3_posterior_position_confidence",
        "rule": "responsibility_handoff_does_not_imply_immediate_field_deletion",
        "transferred_responsibilities": [
            "trader_credibility_summary",
            "position_confidence",
            "posterior_scale",
            "rebalance_evidence_thresholds",
        ],
        "rl_inputs_to_review_before_next_reduction": [
            {
                "field": "effective_scores",
                "current_decision": "keep_until_step_c_formal_deletion_ready",
                "reason": "still_used_by_strength_explanation_and_step_c_boundary;rank_based_supplier_landed_not_deletion",
            },
            {
                "field": "ranked_symbols",
                "current_decision": "keep_blocked_readonly_shadow_only",
                "reason": "candidate_order_input_still_has_formal_consumers_and_contract_block",
            },
            {
                "field": "selection_scores_raw",
                "current_decision": "runtime_input_removed_signal_trace_preserved",
                "reason": "zero_behavior_cleanup_landed_but_signal_audit_trace_still_kept",
            },
        ],
        "rl_outputs_to_review_before_next_reduction": [
            {
                "field": "trader_intended_target_position",
                "current_decision": "keep_as_rl_intent",
                "reason": "position_sizing_needs_base_trader_intent_before_posterior_scaling",
            },
            {
                "field": "target_position",
                "current_decision": "keep_stable_signal_output_for_now",
                "reason": "formal_order_and_position_consumers_still_depend_on_stable_signal_shape",
            },
            {
                "field": "posterior_scale",
                "current_decision": "owned_by_position_sizing_not_rl_output",
                "reason": "layer_3_output_may_change_position_sizing_but_must_not_feed_back_to_rl_training",
            },
            {
                "field": "posterior_shrink",
                "current_decision": "owned_by_position_sizing_not_rl_output",
                "reason": "layer_3_output_may_change_position_sizing_but_must_not_feed_back_to_rl_training",
            },
            {
                "field": "capital_scale_hint",
                "current_decision": "forbid_feedback_to_rl",
                "reason": "final_capital_scale_hint_is_downstream_decision_not_rl_learning_target",
            },
        ],
        "posterior_feedback_guard_review": {
            "status": "posterior_outputs_downstream_only_no_rl_runtime_input_reduction",
            "already_handed_off": [
                "trader_credibility_summary",
                "position_confidence",
                "posterior_scale",
                "rebalance_evidence_thresholds",
            ],
            "downstream_only_fields": [
                "posterior_scale",
                "posterior_shrink",
                "capital_scale_hint",
            ],
            "rl_inputs_removed_by_layer_3": [],
            "rl_inputs_retained_after_review": [
                "effective_scores",
                "ranked_symbols",
                "portfolio_context.seat_state_snapshot",
            ],
            "forbidden_feedback_to_rl": [
                "posterior_scale",
                "posterior_shrink",
                "capital_scale_hint",
                "ready_for_governed_enforce",
            ],
            "candidate_inputs_for_removal": [],
            "formal_behavior_change_allowed": False,
            "must_not_read_as": [
                "posterior_handoff_allows_rl_serving_input_deletion",
                "posterior_scale_can_become_rl_observation_or_training_label",
                "capital_scale_hint_can_feedback_to_rl",
            ],
        },
        "next_allowed_action": "audit_consumers_before_deleting_or_stopping_any_rl_input_output",
        "must_not_read_as": [
            "all_related_rl_inputs_can_be_removed",
            "all_related_rl_outputs_can_be_removed",
            "posterior_outputs_can_feedback_to_rl",
        ],
    }
    return {
        "responsibility_layer": "layer_3_posterior_position_confidence",
        "owner_modules": [
            "zservices/trading/score_return_calibration_service.py",
            "zservices/trading/position_sizing_posterior_service.py",
            "zservices/trading/position_sizing_mode_policy_service.py",
        ],
        "completion_scope": "current_phase_readonly_posterior_confidence_and_strict_enforce_split",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "posterior_step_c_review_ready": posterior_step_c_review_ready,
        "formal_position_sizing_enforce_allowed": ready_for_governed_enforce,
        "ready_for_governed_enforce": ready_for_governed_enforce,
        "enforce_reason": enforce_reason,
        "windows_used": windows_used,
        "traders_ready_count": traders_ready_count,
        "trader_credibility_status": trader_credibility_status,
        "regime_conditional_credibility_status": regime_status,
        "rebalance_evidence_thresholds_status": rebalance_status,
        "rl_io_migration_audit": rl_io_migration_audit,
        "behavior_delta_scope": (
            "readonly_trader_credibility_regime_credibility_rebalance_thresholds_only;"
            "formal_position_sizing_enforce_stays_strict"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_position_size_override=false",
            "no_order_change",
            "no_target_position_change",
            "no_team_gate_formal_weight_change",
            "no_rl_training_label_feedback",
            "ready_for_governed_enforce_remains_strict",
        ],
        "rollback_plan": "ignore_responsibility_layer_3_completion_card_keep_position_sizing_posterior_latest",
        "system_evidence_status": "not_blocking_readonly_completion"
        if posterior_step_c_review_ready
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "soft_warnings": soft_warnings,
        "headline": (
            "第 3 层当前阶段已完成：posterior 已承担 trader 可信度、regime 条件可信度和调仓阈值解释的只读职责；正式仓位 enforce 仍按 ready_for_governed_enforce 严格放行。"
            if posterior_step_c_review_ready
            else "第 3 层当前阶段尚未完成：先补齐 posterior 样本、trader 可信度摘要与只读调仓阈值。"
        ),
    }


def build_responsibility_layer_4_completion_summary(
    *,
    team_gate_context: dict[str, Any] | None,
) -> dict[str, Any]:
    team_gate = team_gate_context if isinstance(team_gate_context, dict) else {}
    policy_status = str(team_gate.get("policy_status") or "")
    seat_budget_status = str(team_gate.get("seat_budget_status") or "")
    seat_apply_mode = str(team_gate.get("seat_apply_mode_effective") or "")
    performance_evidence_status = str(team_gate.get("performance_evidence_status") or "")
    risk_hard_limits_status = str(team_gate.get("risk_hard_limits_status") or "")
    risk_hard_limits_permission_mode = str(team_gate.get("risk_hard_limits_permission_mode") or "")
    risk_hard_limits_global_risk_blocked = bool(team_gate.get("risk_hard_limits_global_risk_blocked"))
    risk_hard_limits_allow_new_buy = team_gate.get("risk_hard_limits_allow_new_buy")
    risk_hard_limits_readable = bool(team_gate.get("risk_hard_limits_readable"))
    policy_quality_status = str(team_gate.get("policy_quality_status") or "")
    policy_quality_source_type = str(team_gate.get("policy_quality_source_type") or "")
    policy_quality_window_end_latest = str(team_gate.get("policy_quality_window_end_latest") or "")
    policy_quality_window_count = int(team_gate.get("policy_quality_window_count") or 0)
    policy_quality_sample_count_total = int(team_gate.get("policy_quality_sample_count_total") or 0)
    policy_quality_sample_count_by_environment = (
        dict(team_gate.get("policy_quality_sample_count_by_environment"))
        if isinstance(team_gate.get("policy_quality_sample_count_by_environment"), dict)
        else {}
    )
    policy_quality_sample_count_by_trader = (
        dict(team_gate.get("policy_quality_sample_count_by_trader"))
        if isinstance(team_gate.get("policy_quality_sample_count_by_trader"), dict)
        else {}
    )
    policy_quality_min_sample_count_by_trader = int(
        team_gate.get("policy_quality_min_sample_count_by_trader") or 0
    )
    policy_quality_all_expected_traders_have_samples = bool(
        team_gate.get("policy_quality_all_expected_traders_have_samples")
    )
    policy_quality_producer_contract = str(team_gate.get("policy_quality_producer_contract") or "")
    policy_environment_count = int(team_gate.get("policy_environment_count") or 0)
    seat_count = int(team_gate.get("seat_count") or 0)
    active_seat_count = int(team_gate.get("active_seat_count") or 0)
    limited_seat_count = int(team_gate.get("limited_seat_count") or 0)
    frozen_seat_count = int(team_gate.get("frozen_seat_count") or 0)
    policy_trader_types = [
        str(item or "") for item in (team_gate.get("policy_trader_types") or []) if str(item or "")
    ]

    blockers: list[str] = []
    if not team_gate:
        blockers.append("team_gate_context_missing")
    if policy_status != "ok":
        blockers.append("market_env_trader_weight_policy_not_ok")
    if policy_environment_count <= 0:
        blockers.append("market_env_policy_environment_buckets_missing")
    if seat_budget_status not in {"success", "ok"}:
        blockers.append("team_seat_budget_not_ready")
    if seat_count <= 0:
        blockers.append("team_seat_budget_seats_missing")
    risk_hard_limits_readonly_usable = risk_hard_limits_status in {"ok", "pass", "success", "risk_capped"} or (
        risk_hard_limits_status == "unknown"
        and risk_hard_limits_readable
        and risk_hard_limits_permission_mode in {"normal", "capped_reentry", "capped_reentry_l1", "capped_reentry_l2"}
        and bool(risk_hard_limits_allow_new_buy)
        and not risk_hard_limits_global_risk_blocked
    )
    if risk_hard_limits_status and not risk_hard_limits_readonly_usable:
        blockers.append("risk_hard_limits_not_ok")

    soft_warnings: list[str] = []
    if seat_apply_mode != "preview":
        soft_warnings.append(f"seat_apply_mode_effective={seat_apply_mode or 'missing'}")
    if performance_evidence_status and performance_evidence_status != "ok":
        soft_warnings.append(f"performance_evidence_status={performance_evidence_status}")
    if risk_hard_limits_status == "risk_capped":
        soft_warnings.append("risk_hard_limits_status=risk_capped")
    if risk_hard_limits_status == "unknown" and risk_hard_limits_readonly_usable:
        soft_warnings.append(
            f"risk_hard_limits_status=unknown_permission_mode={risk_hard_limits_permission_mode}"
        )
    if frozen_seat_count > 0:
        soft_warnings.append(f"frozen_seat_count={frozen_seat_count}")
    if len(policy_trader_types) and len(policy_trader_types) < 4:
        soft_warnings.append(f"policy_trader_type_count={len(policy_trader_types)}")

    team_gate_coordination_review_ready = not blockers
    status = (
        "complete_readonly_team_coordination_strict_apply_split"
        if team_gate_coordination_review_ready
        else "in_progress"
    )
    rl_io_migration_audit = {
        "status": "field_level_review_ready_team_gate_downstream_only",
        "scope": "layer_4_team_gate_trader_weight_coordination",
        "rule": "team_gate_handoff_does_not_make_rl_responsible_for_final_team_decision",
        "transferred_responsibilities": [
            "market_env_trader_weight_policy",
            "team_seat_budget_coordination",
            "risk_hard_limits_coordination",
            "performance_evidence_status_readout",
            "team_gate_loss_attribution",
        ],
        "team_gate_downstream_coordination_fields": [
            {
                "field": "market_env_trader_weight_policy",
                "current_decision": "owned_by_team_gate_not_rl",
                "reason": "environment_level_trader_weighting_is_team_coordination_not_single_trader_intent",
            },
            {
                "field": "team_seat_budget",
                "current_decision": "owned_by_seat_budget_or_team_gate_not_rl",
                "reason": "seat_cash_limits_and_freeze_state_are_downstream_execution_constraints",
            },
            {
                "field": "risk_hard_limits",
                "current_decision": "owned_by_risk_or_team_gate_not_rl",
                "reason": "risk_caps_permission_mode_and_global_blocks_must_not_become_rl_training_targets",
            },
            {
                "field": "performance_evidence_status",
                "current_decision": "keep_as_team_gate_release_context_only",
                "reason": "profitability_or_performance_status_can_gate_team_apply_but_must_not_label_rl_actions",
            },
            {
                "field": "team_gate_loss_attribution",
                "current_decision": "keep_as_profit_path_diagnostic_only",
                "reason": "team_gate_loss_points_to_later_money_repair_not_current_rl_io_change",
            },
        ],
        "rl_outputs_to_keep_for_local_trader_intent": [
            {
                "field": "local_intended_target_position_before_position_sizing",
                "current_decision": "keep_as_learning_intent_successor_local_intent",
                "reason": "team_gate_consumes_or_coordinates_intent_but_does_not_own_base_trader_intent",
            },
            {
                "field": "local_urgency_before_rebalance_scheduler",
                "current_decision": "keep_as_learning_intent_successor_local_action_intensity",
                "reason": "team_gate_may_constrain_execution_but_must_not_relabel_rl_urgency",
            },
            {
                "field": "local_action_intent_before_h3_team_gate_orders",
                "current_decision": "keep_as_learning_intent_successor_local_action_intent",
                "reason": "final_team_fusion_does_not_replace_trader_local_action_reasoning",
            },
            {
                "field": "held_keep/held_reduce/held_exit/held_add",
                "current_decision": "keep_as_rl_local_held_action_family",
                "reason": "team_gate_can_coordinate_exposure_but_not_become_held_main_decision_owner",
            },
        ],
        "currently_forbidden_feedback_to_rl": [
            "formal_team_weight",
            "seat_budget_behavior",
            "risk_hard_limits",
            "final_team_gate_decision",
            "promotion_profitability_gate",
            "team_gate_loss",
            "orders",
            "positions",
            "reward",
            "observation",
            "action_space",
            "serving_default_inputs",
            "training_label",
        ],
        "currently_forbidden_changes": [
            "unbounded_formal_team_weight_change_without_fresh_policy",
            "change_seat_budget_behavior",
            "change_risk_hard_limits",
            "change_target_position",
            "change_orders",
            "change_positions",
            "feedback_team_gate_result_to_rl_label",
            "make_rl_responsible_for_team_gate_money_loss",
        ],
        "next_allowed_action": "audit_consumers_before_downgrading_rl_team_or_execution_related_inputs_outputs",
        "must_not_read_as": [
            "team_gate_loss_blocks_current_rl_handoff",
            "rl_should_learn_final_team_weight",
            "seat_or_risk_blocks_can_be_rl_training_labels",
            "team_gate_coordination_replaces_rl_local_intent",
            "unbounded_formal_team_weight_change_allowed",
        ],
        "ws4_formal_weight_and_seat_behavior_boundary_review": {
            "status": "released_default_market_env_weight_apply_with_fail_safe",
            "scope": "team_gate_market_env_weight_apply_and_seat_budget_behavior_boundary",
            "team_gate_coordination_owner": "team_gate",
            "formal_team_weight_change_allowed": True,
            "formal_seat_budget_behavior_change_allowed": False,
            "formal_risk_hard_limits_behavior_change_allowed": False,
            "downstream_coordination_only_fields": [
                "market_env_trader_weight_policy",
                "team_seat_budget",
                "risk_hard_limits",
                "performance_evidence_status",
                "team_gate_loss_attribution",
            ],
            "protected_rl_surfaces": [
                "reward",
                "observation",
                "action_space",
                "serving_default_inputs",
                "training_label",
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
            ],
            "protected_trading_surfaces": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
            ],
            "long_window_compare_required_before_unbounded_behavior_release": True,
            "formal_release_confirmation": {
                "status": "released_default_market_env_weight_apply_with_fail_safe",
                "pre_release_review_status": "default_apply_released_with_freshness_sample_clip_gates",
                "candidate_release_mode": "ssot_default_apply_with_freshness_sample_clip_gates",
                "release_preconditions_status": "default_apply_available_stale_or_missing_policy_noop",
                "existing_long_window_evidence_review": {
                    "status": "not_sufficient_for_formal_release",
                    "current_formal_final_summary_attached": False,
                    "temp_research_artifacts_found": True,
                    "temp_research_artifacts_release_basis": False,
                    "latest_formal_profit_path_team_gate_loss_status": "ready_watch_for_money_behavior",
                    "decision": "allow_default_apply_keep_unbounded_team_weight_seat_and_risk_behavior_frozen",
                },
                "release_decision": "allow_default_market_env_weight_apply_with_fail_safe",
                "user_confirmation_recorded": True,
                "confirmed_scope": "layer4_team_gate_default_market_env_weight_apply_only",
                "minimum_before_unbounded_release": [
                    "long_window_compare_reviewed_for_unbounded_weight_or_seat_behavior",
                    "bottom_safety_gates_passed_for_orders_positions_and_risk",
                    "seat_budget_and_risk_delta_scope_signed_out_if_requested",
                    "reward_observation_action_space_training_label_unchanged",
                    "manual_backup_restore_available",
                ],
                "allowed_default_release_work": [
                    "use_market_env_weight_policy_mode_apply_from_ssot_default",
                    "stale_or_missing_policy_noop",
                    "keep_existing_seat_budget_order_guards",
                    "confirm_reward_observation_action_space_training_label_unchanged",
                ],
                "still_not_allowed": [
                    "unbounded_formal_team_weight_change_without_freshness_sample_clip_gates",
                    "seat_budget_behavior_change",
                    "risk_hard_limits_behavior_change",
                    "orders_or_positions_change",
                    "team_gate_loss_feedback_to_rl",
                ],
                "default_safe_behavior": "apply_market_env_weight_policy_when_fresh_else_noop_keep_existing_seat_budget_order_guards",
                "does_not_release": [
                    "seat_budget_behavior_change",
                    "risk_hard_limits_behavior_change",
                    "unexplained_orders_or_positions_change",
                    "team_gate_loss_feedback_to_rl",
                    "rl_training_label_change",
                ],
            },
            "profitability_rule": (
                "advisory_for_responsibility_handoff;hard_only_for_unbounded_formal_team_weight_or_seat_behavior_release"
            ),
            "decision": "team_gate_default_weight_apply_released_with_fail_safe_keep_seat_and_risk_behavior_frozen",
            "next_allowed_action": "ws5_orders_positions_target_position_wider_release_scope_review",
            "must_not_read_as": [
                "unbounded_team_weight_change_without_freshness_sample_clip_gates",
                "seat_budget_behavior_can_change_now",
                "team_gate_loss_should_feedback_to_rl",
                "profit_must_improve_for_layer_4_responsibility_handoff",
            ],
        },
    }
    return {
        "responsibility_layer": "layer_4_team_gate_trader_weight_coordination",
        "owner_modules": [
            "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py",
            "zservices/trading/team_seat_budget_snapshot_service.py",
            "zservices/trading/team_gate_long_window_compare_service.py",
        ],
        "completion_scope": "current_phase_readonly_team_coordination_and_strict_apply_split",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "team_gate_coordination_review_ready": team_gate_coordination_review_ready,
        "formal_team_weight_change_allowed": True,
        "formal_seat_budget_behavior_change_allowed": False,
        "formal_team_gate_behavior_release_status": "released_default_market_env_weight_apply_with_fail_safe",
        "formal_team_gate_behavior_release_decision": (
            "allow_default_market_env_weight_apply_with_fail_safe"
        ),
        "policy_status": policy_status,
        "policy_quality_status": policy_quality_status,
        "policy_quality_source_type": policy_quality_source_type,
        "policy_quality_window_end_latest": policy_quality_window_end_latest,
        "policy_quality_window_count": policy_quality_window_count,
        "policy_quality_sample_count_total": policy_quality_sample_count_total,
        "policy_quality_sample_count_by_environment": policy_quality_sample_count_by_environment,
        "policy_quality_sample_count_by_trader": policy_quality_sample_count_by_trader,
        "policy_quality_min_sample_count_by_trader": policy_quality_min_sample_count_by_trader,
        "policy_quality_all_expected_traders_have_samples": policy_quality_all_expected_traders_have_samples,
        "policy_quality_producer_contract": policy_quality_producer_contract,
        "policy_environment_count": policy_environment_count,
        "policy_trader_types": policy_trader_types,
        "environment": str(team_gate.get("environment") or ""),
        "risk_level": str(team_gate.get("risk_level") or ""),
        "seat_budget_status": seat_budget_status,
        "seat_apply_mode_effective": seat_apply_mode,
        "seat_count": seat_count,
        "active_seat_count": active_seat_count,
        "limited_seat_count": limited_seat_count,
        "frozen_seat_count": frozen_seat_count,
        "performance_evidence_status": performance_evidence_status,
        "risk_hard_limits_status": risk_hard_limits_status,
        "risk_hard_limits_permission_mode": risk_hard_limits_permission_mode,
        "risk_hard_limits_global_risk_blocked": risk_hard_limits_global_risk_blocked,
        "risk_hard_limits_allow_new_buy": bool(risk_hard_limits_allow_new_buy),
        "risk_hard_limits_readable": risk_hard_limits_readable,
        "rl_io_migration_audit": rl_io_migration_audit,
        "behavior_delta_scope": (
            "default_market_env_weight_policy_apply_with_fail_safe;"
            "seat_budget_and_risk_behavior_change_stay_strict"
        ),
        "risk_bounds": [
            "market_env_weight_policy_mode_apply_when_fresh_else_noop",
            "formal_seat_budget_behavior_change_allowed=false",
            "no_order_change",
            "no_target_position_change",
            "no_unbounded_team_gate_formal_weight_change",
            "no_rl_training_label_feedback",
            "team_gate_long_window_compare_required_before_unbounded_apply",
        ],
        "rollback_plan": "ignore_responsibility_layer_4_completion_card_keep_existing_team_gate_and_seat_budget_outputs",
        "system_evidence_status": "not_blocking_readonly_completion"
        if team_gate_coordination_review_ready
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "soft_warnings": soft_warnings,
        "headline": (
            "第 4 层当前阶段已完成：Team Gate 已有市场环境权重策略、席位预算和风险边界职责；默认团队权重 apply 已按新鲜度、样本量和 clip 护栏发布，席位和风险硬线仍需另走严格证据。"
            if team_gate_coordination_review_ready
            else "第 4 层当前阶段尚未完成：先补齐市场环境权重策略、席位预算和风险边界读板。"
        ),
    }


def build_responsibility_layer_5_completion_summary(
    *,
    rl_closure_readiness: dict[str, Any] | None,
) -> dict[str, Any]:
    closure = rl_closure_readiness if isinstance(rl_closure_readiness, dict) else {}
    closure_status = str(closure.get("status") or "")
    closure_reason = str(closure.get("reason") or "")
    formal_rl_mainline_change_allowed = bool(closure.get("formal_mainline_change_allowed"))
    rl_feedback_policy = str(closure.get("rl_feedback_policy") or "")

    blockers: list[str] = []
    if not closure:
        blockers.append("rl_closure_readiness_missing")
    if not closure_status:
        blockers.append("rl_closure_status_missing")

    boundary_review_ready = not blockers
    status = "complete_rl_retention_boundary_readonly" if boundary_review_ready else "in_progress"
    local_learning_intent_outputs = [
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ]
    legacy_learning_intent_unsupported_fields = [
        "trader_intended_target_position",
        "urgency",
        "trader_local_action_intent",
    ]
    long_term_retained_outputs = [
        *local_learning_intent_outputs,
        "held_keep",
        "held_reduce",
        "held_exit",
        "held_add",
    ]
    retained_rl_output_boundary_review = {
        "status": "current_phase_local_learning_intent_primary_legacy_readout_unsupported",
        "scope": "local_learning_intent_fields_and_held_action_family",
        "must_keep_as_rl_local_intent_now": [
            {
                "field": "local_intended_target_position_before_position_sizing",
                "reason": "learning_intent_successor_primary_position_intent_before_position_sizing",
                "future_downgrade_allowed": False,
            },
            {
                "field": "local_urgency_before_rebalance_scheduler",
                "reason": "learning_intent_successor_primary_local_pacing_before_rebalance_scheduler",
                "future_downgrade_allowed": False,
            },
            {
                "field": "local_action_intent_before_h3_team_gate_orders",
                "reason": "learning_intent_successor_primary_action_intent_before_h3_team_gate_orders",
                "future_downgrade_allowed": False,
            },
        ],
        "legacy_learning_intent_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
        "legacy_learning_intent_fallback_policy": "legacy_fields_unsupported_for_formal_readouts_not_rl_behavior_owner",
        "held_action_family_keep_as_rl_mainline_now": [
            "held_keep",
            "held_reduce",
            "held_exit",
            "held_add",
        ],
        "held_action_family_reason": (
            "h2_is_same_direction_assist_only_and_h3_formal_override_is_frozen;"
            "therefore_held_main_action_family_stays_with_rl_or_existing_adapter_mainline"
        ),
        "future_downgrade_only_after": [
            "h3_or_successor_owner_has_formal_held_main_decision_contract",
            "allowed_behavior_delta_scope_explicitly_names_held_keep_reduce_exit_add",
            "orders_positions_target_position_and_action_hint_release_is_separately_signed_out",
            "rollback_uses_existing_backup_restore_or_disable_switch",
            "reward_observation_action_space_serving_default_inputs_and_training_label_boundaries_are_preserved_or_explicitly_recontracted",
        ],
        "h3_future_handoff_readiness_policy": {
            "status": "designed_not_applied",
            "minimal_responsibility_handoff_card_fields": {
                "identity": [
                    "owner_module",
                    "handoff_scope",
                    "apply_path",
                    "status",
                ],
                "responsibility_scope": [
                    "covered_actions",
                    "covered_traders",
                    "decision_owner_before",
                    "decision_owner_after_candidate",
                    "not_covered_actions",
                ],
                "contracts_and_consumers": [
                    "schema_version",
                    "latest_path",
                    "history_path",
                    "manifest_or_trace_id",
                    "formal_summary_consumer",
                    "brief_consumer",
                    "review_case_pack_consumer",
                ],
                "behavior_delta_boundary": [
                    "allowed_behavior_delta_fields",
                    "forbidden_behavior_delta_fields",
                    "conflict_case_policy",
                    "orders_positions_target_position_action_hint_scope",
                ],
                "rl_io_boundary": [
                    "rl_inputs_removed_or_retained",
                    "rl_outputs_removed_or_retained",
                    "forbidden_feedback_to_rl",
                    "reward_observation_action_space_training_label_policy",
                ],
                "safety_and_recovery": [
                    "rollback_or_disable_path",
                    "backup_restore_reference",
                    "isolation_compare_required_before_formal_apply",
                    "manual_signout_required_for_capital_behavior",
                ],
                "money_gate_readout": [
                    "advisory_status",
                    "clear_new_damage_check",
                    "must_not_block_responsibility_handoff_without_attributable_damage",
                ],
            },
            "responsibility_gate": [
                "owner_module_and_scope_explicit_for_held_keep_reduce_exit_add",
                "shared_schema_and_consumers_cover_stable_trend_opportunistic_explorer",
                "latest_history_manifest_or_readboard_entry_exists",
                "allowed_and_forbidden_behavior_delta_fields_are_explicit",
                "conflict_cases_are_explained_not_silently_overwritten",
                "rl_feedback_forbidden_for_final_h3_or_team_gate_decisions",
                "rollback_or_disable_path_uses_existing_backup_restore_or_switch",
            ],
            "money_gate_role": (
                "advisory_for_responsibility_handoff;hard_only_for_unbounded_capital_release_or_clear_new_damage"
            ),
            "must_not_require": [
                "each_responsibility_migration_must_be_more_profitable",
                "all_windows_must_improve",
                "single_window_profit_fail_blocks_role_handoff",
                "h3_profitability_score_replaces_responsibility_boundary_review",
            ],
            "hard_stop_only_if": [
                "missing_owner_or_scope",
                "missing_latest_history_manifest_or_consumer_contract",
                "unexplained_order_position_or_target_position_delta_outside_declared_scope",
                "cannot_disable_or_restore_previous_behavior",
                "clear_new_execution_cost_turnover_drawdown_or_loss_damage_attributable_to_h3",
                "rl_reward_observation_action_space_or_training_label_is_changed_without_recontracting",
            ],
            "release_path": "bounded_responsibility_transfer_before_any_capital_behavior_expansion",
            "formal_apply_allowed_now": False,
        },
        "current_degradable_outputs": [],
        "current_degradable_explanation_only": [
            "held_reasoning_snapshot",
            "held_action_same_direction_assist",
        ],
        "held_mainline_io_boundary_review": {
            "status": "rl_retains_held_mainline_until_h3_or_successor_formal_handoff",
            "consumer_audit_status": "formal_consumers_found_keep_fields_until_h3_handoff_plan",
            "current_rl_owned_intent_fields": [],
            "current_local_learning_intent_fields_primary": list(local_learning_intent_outputs),
            "legacy_learning_intent_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
            "current_rl_owned_held_action_family": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "compat_signal_fields_not_final_decision": [
                "target_position",
                "action_hint",
                "seat_action_mode",
            ],
            "already_downgraded_explanation_fields": [
                "held_reasoning_snapshot",
                "held_action_same_direction_assist",
            ],
            "consumer_audit": {
                "status": "completed_minimal_static_audit_keep_fields",
                "field_groups": {
                    "target_position": {
                        "current_role": "stable_signal_field_pre_sizing_or_post_sizing_compat",
                        "formal_consumers": [
                            "trading_plan_generation_service_order_builder",
                            "trading_plan_generation_service_position_sizing",
                            "trading_plan_generation_service_team_signals",
                            "offline_eval_and_plan_contract_tests",
                        ],
                        "current_decision": "keep_field_do_not_rename_or_delete",
                    },
                    "action_hint": {
                        "current_role": "stable_action_contract_for_signal_and_held_training_evidence",
                        "formal_consumers": [
                            "trader_rl_serving_signal_adapter",
                            "held_action_shadow_training_service",
                            "formal_evidence_step_c_stability_checks",
                        ],
                        "current_decision": "keep_field_do_not_reown_to_h2",
                    },
                    "seat_action_mode": {
                        "current_role": "adapter_or_downstream_held_mode_and_seat_budget_context",
                        "formal_consumers": [
                            "held_action_same_direction_assist_attachment",
                            "team_signals_owner_metadata_copy",
                            "team_seat_budget_and_evidence_snapshots",
                            "held_action_shadow_training_service",
                        ],
                        "current_decision": "keep_field_do_not_treat_as_rl_final_capital_decision",
                    },
                    "held_action_family": {
                        "fields": [
                            "held_keep",
                            "held_reduce",
                            "held_exit",
                            "held_add",
                        ],
                        "current_role": "rl_or_existing_adapter_mainline_held_action_family",
                        "formal_consumers": [
                            "held_action_h3_readiness_contract",
                            "project_contracts_and_formal_evidence_summary",
                            "held_add_experiment_and_compare_diagnostics",
                        ],
                        "current_decision": "keep_rl_output_until_h3_or_successor_contract_signed_out",
                    },
                },
                "next_before_any_field_change": [
                    "trace_each_formal_consumer_with_plan_level_fixture",
                    "declare_field_keep_rename_or_stop_output_policy",
                    "prove_orders_positions_target_position_action_hint_scope_is_explicit",
                    "manual_capital_behavior_signout_if_behavior_can_change",
                ],
                "formal_behavior_change_allowed": False,
                "field_rename_or_deletion_allowed_now": False,
            },
            "future_degradation_path": (
                "h3_or_successor_may_take_held_main_action_family_only_after_contract_consumer_audit_and_capital_behavior_signout"
            ),
            "current_output_stop_or_rename_allowed": False,
            "must_not_read_as": [
                "target_position_is_rl_final_capital_decision",
                "action_hint_or_seat_action_mode_can_be_reowned_by_h2_without_h3_contract",
                "held_action_family_can_stop_rl_output_now",
            ],
        },
        "forbidden_now": [
            "downgrade_urgency",
            "downgrade_trader_intended_target_position",
            "move_held_main_decision_to_h2",
            "enable_h3_formal_override",
            "let_team_gate_or_posterior_become_rl_action_label",
        ],
        "must_not_read_as": [
            "rl_retained_outputs_can_be_deleted",
            "held_main_decision_already_migrated",
            "urgency_can_be_replaced_by_downstream_policy_entry_score",
            "team_gate_final_decision_can_feedback_to_rl",
        ],
    }
    future_degradable_outputs: list[dict[str, Any]] = []
    downgraded_outputs_fields_retained = [
        {
            "field": "selection_scores_raw",
            "current_status": "runtime_input_removed_output_trace_preserved",
            "downgraded_responsibility": "rl_runtime_input_removed",
            "condition": "zero_behavior_cleanup_only",
        },
        {
            "field": "confidence",
            "current_status": "default_strength_explanation_responsibility_downgraded_keep_field",
            "downgraded_responsibility": "rank_based_supplier_provides_signal_explanation_confidence",
            "condition": "no_order_position_delta_and_effective_scores_not_deleted",
        },
        {
            "field": "raw_strength",
            "current_status": "default_strength_explanation_responsibility_downgraded_keep_field",
            "downgraded_responsibility": "rank_based_supplier_provides_signal_explanation_raw_strength",
            "condition": "no_reward_observation_action_space_serving_change",
        },
        {
            "field": "effective_selection_score",
            "current_status": "default_strength_explanation_responsibility_downgraded_keep_field",
            "downgraded_responsibility": "rank_based_supplier_provides_signal_explanation_effective_selection_score",
            "condition": "formal_behavior_apply_allowed_false_until_separate_signout",
        },
    ]
    not_degradable_now_outputs = [
        "effective_scores",
        "ranked_symbols",
        "target_position",
        "action_hint",
        "orders",
        "positions",
        "reward",
        "observation",
        "action_space",
        "serving_default_inputs",
        "training_label",
    ]
    serving_default_inputs_review = {
        "status": "current_phase_input_slimming_audited_no_serving_default_change",
        "already_slimmed_runtime_inputs": [
            {
                "field": "selection_scores_raw",
                "runtime_effect": "removed_before_predict_trader_rl_target_rows",
                "signal_trace": "preserved_as_selection_score_raw",
                "evidence": "rl_serving_summary.zero_behavior_cleaned_input_fields",
            },
            {
                "field": "portfolio_context",
                "runtime_effect": "sanitized_by_rl_portfolio_context_guard",
                "allowed_runtime_keys": ["seat_state_snapshot"],
                "blocked_feedback": [
                    "terminal_order_or_position_like_fields",
                    "team_gate_final_decision",
                    "posterior_final_capital_scale_hint",
                    "policy_entry_final_target_or_scheduled_target_fields",
                    "reward_observation_action_space_training_label_or_serving_default_inputs",
                ],
            },
        ],
        "still_retained_or_frozen_inputs": [
            {
                "field": "effective_scores",
                "reason": "original_strength_input_and_fallback_still_required_after_rank_based_strength_wiring",
                "deletion_allowed": False,
            },
            {
                "field": "ranked_symbols",
                "reason": "readonly_shadow_only_and_not_ready_for_bounded_transfer",
                "deletion_allowed": False,
            },
        ],
        "not_candidates_for_this_review": [
            "reward",
            "observation",
            "action_space",
            "training_label",
        ],
        "ws2_layered_review": {
            "status": "completed_no_serving_mainline_change",
            "scope": "serving_default_inputs_observation_training_label_review_without_reward_or_action_space_change",
            "model_change": False,
            "training_change": False,
            "latest_history_manifest_change": False,
            "producer": "existing_rl_training_and_serving_runtime",
            "formal_consumer": "trading_plan_generation_rl_serving_adapter",
            "runtime_inputs_removed_now": [],
            "runtime_inputs_already_slimmed": [
                "selection_scores_raw",
                "portfolio_context_guarded_to_allowed_runtime_keys",
            ],
            "runtime_inputs_keep_for_compat_or_fallback": [
                "effective_scores",
                "ranked_symbols",
            ],
            "observation_contract_decision": "keep_current_observation_schema_no_feedback_from_downstream_decisions",
            "training_label_decision": "keep_current_training_label_contract_no_team_gate_or_posterior_or_h3_feedback",
            "reward_decision": "not_reviewed_keep_frozen_until_ws6",
            "action_space_decision": "not_reviewed_keep_frozen_until_ws6",
            "failure_recovery": "keep_existing_serving_defaults_and_ignore_this_readout",
            "formal_serving_mainline_change_allowed": False,
            "next_allowed_action": "ws3_h3_held_behavior_delta_protected_field_diff",
            "must_not_read_as": [
                "serving_default_inputs_can_change",
                "observation_schema_can_change",
                "training_label_can_change",
                "reward_or_action_space_can_change",
                "downstream_final_decisions_can_feedback_to_rl",
            ],
        },
        "candidate_inputs_for_removal": [],
        "formal_serving_default_change_allowed": False,
        "orders_positions_or_target_position_change_allowed": False,
        "next_minimal_action": "keep_existing_runtime_guard_and_do_not_expand_serving_input_cleanup_without_field_consumer_audit",
        "must_not_read_as": [
            "serving_default_inputs_can_change",
            "effective_scores_can_be_deleted",
            "ranked_symbols_can_be_deleted_or_migrated",
            "rl_reward_observation_action_space_or_training_label_can_change",
        ],
    }
    remaining_rl_burden_gap_summary = {
        "status": "partial_reduction_landed_mainline_burden_reduction_not_complete",
        "already_handed_off_responsibilities": [
            {
                "layer": "layer_1_selector_upstream_candidate_quality",
                "responsibilities": [
                    "upstream_candidate_quality_review",
                    "trader_style_fit_reference",
                    "upstream_repair_priority_order",
                ],
                "rl_io_effect": "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
            },
            {
                "layer": "layer_2_style_fit_held_action_score",
                "responsibilities": [
                    "style_fit_reference",
                    "held_action_score_readonly_explanation",
                    "h2_same_direction_assist",
                ],
                "rl_io_effect": "h2_assist_evidence_only_rl_held_mainline_outputs_retained",
            },
            {
                "layer": "layer_3_posterior_position_confidence",
                "responsibilities": [
                    "trader_credibility_summary",
                    "position_confidence",
                    "posterior_scale",
                    "rebalance_evidence_thresholds",
                ],
                "rl_io_effect": "posterior_and_sizing_outputs_forbid_feedback_to_rl",
            },
            {
                "layer": "layer_4_team_gate_trader_weight_coordination",
                "responsibilities": [
                    "market_env_trader_weight_policy",
                    "team_seat_budget_coordination",
                    "risk_hard_limits_coordination",
                    "team_gate_loss_attribution",
                ],
                "rl_io_effect": "team_gate_downstream_decisions_forbid_feedback_to_rl",
            },
        ],
        "landed_reductions": [
            "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
            "effective_scores_rank_based_strength_wiring_landed_not_deletion",
            "confidence_raw_strength_effective_selection_score_default_responsibility_downgraded_fields_retained",
        ],
        "future_degradable_candidates": [],
        "downgraded_responsibilities_fields_retained": [
            "confidence",
            "raw_strength",
            "effective_selection_score",
        ],
        "long_term_retained_responsibilities": list(long_term_retained_outputs),
        "frozen_or_not_degradable_now": list(not_degradable_now_outputs),
        "next_minimal_review": (
            "reuse_existing_step_c_field_matrix_and_rl_output_default_responsibility_contract_no_new_readboard"
        ),
        "formal_behavior_change_allowed": False,
        "rl_mainline_burden_reduction_complete": False,
        "must_not_read_as": [
            "rl_mainline_burden_reduction_done",
            "effective_scores_or_ranked_symbols_can_be_deleted",
            "target_position_or_action_hint_can_change",
            "orders_or_positions_can_change",
            "reward_observation_action_space_serving_or_training_label_can_change",
        ],
    }
    strength_explanation_downgrade_review = {
        "status": "default_strength_explanation_responsibility_downgraded_fields_retained",
        "scope": "confidence_raw_strength_effective_selection_score_only",
        "handoff_owner": "effective_scores_rank_based_strength_supplier",
        "already_landed": [
            "rank_based_effective_score_v1_can_supply_confidence",
            "rank_based_effective_score_v1_can_supply_raw_strength",
            "rank_based_effective_score_v1_can_supply_effective_selection_score",
        ],
        "current_decision": (
            "rl_default_strength_explanation_responsibility_downgraded_to_rank_based_supplier;"
            "fields_remain_stable_signal_outputs"
        ),
        "consumer_boundary": {
            "allowed_to_use_rank_based_supplier": [
                "signal_explanation_confidence",
                "signal_explanation_raw_strength",
                "signal_explanation_effective_selection_score",
            ],
            "must_keep_behavior_backing_fields": [
                "team_behavior_confidence",
                "team_behavior_strength",
            ],
            "must_keep_original_field_or_fallback": [
                "effective_scores",
            ],
        },
        "allowed_changes": [
            "confidence",
            "raw_strength",
            "effective_selection_score",
        ],
        "forbidden_changes": [
            "target_position",
            "action_hint",
            "policy_entry_score",
            "signal_strength",
            "seat_action_mode",
            "orders",
            "positions",
            "reward",
            "observation",
            "action_space",
            "serving_default_inputs",
            "training_label",
            "ranked_symbols",
            "effective_scores_deletion",
        ],
        "next_minimal_action": "keep_monitoring_existing_overview_no_new_readboard",
        "formal_behavior_change_allowed": False,
        "field_deletion_allowed": False,
        "must_not_read_as": [
            "effective_scores_can_be_deleted",
            "ranked_symbols_can_be_changed",
            "rl_mainline_burden_reduction_done",
            "orders_or_positions_can_change",
            "money_behavior_release",
        ],
    }
    return {
        "responsibility_layer": "layer_5_rl_retained_local_action_and_held_adjustment",
        "owner_modules": [
            "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py",
            "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py",
            "strategies/ai_traders/trader_runtime_base.py",
            "zservices/training/rl_training_runtime.py",
        ],
        "completion_scope": "current_phase_rl_retention_boundary_readonly_no_mainline_change",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "rl_retention_boundary_review_ready": boundary_review_ready,
        "rl_closure_status": closure_status,
        "rl_closure_reason": closure_reason,
        "formal_rl_mainline_change_allowed": formal_rl_mainline_change_allowed,
        "step_c_review_ready": bool(closure.get("step_c_review_ready")),
        "rl_feedback_policy": rl_feedback_policy,
        "retained_responsibilities": list(long_term_retained_outputs),
        "transferred_or_external_responsibilities": [
            "upstream_candidate_selection",
            "trader_style_fit",
            "posterior_position_confidence",
            "team_gate_trader_weight_coordination",
            "promotion_and_profitability_final_decision",
            "execution_gate_final_decision",
        ],
        "forbidden_feedback_to_rl": [
            "final_upstream_candidate_decision",
            "final_team_gate_decision",
            "final_promotion_evidence_decision",
            "final_profitability_gate_decision",
            "final_capital_scale_hint",
            "final_execution_gate_decision",
            "h3_independent_override_final_decision",
        ],
        "rl_output_default_responsibility_contract": {
            "status": "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion",
            "retained_rl_outputs": list(long_term_retained_outputs),
            "long_term_retained_outputs": list(long_term_retained_outputs),
            "legacy_learning_intent_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
            "retained_rl_output_boundary_review": dict(retained_rl_output_boundary_review),
            "future_degradable_outputs": list(future_degradable_outputs),
            "downgraded_outputs_fields_retained": list(downgraded_outputs_fields_retained),
            "not_degradable_now_outputs": list(not_degradable_now_outputs),
            "serving_default_inputs_review": dict(serving_default_inputs_review),
            "remaining_rl_burden_gap_summary": dict(remaining_rl_burden_gap_summary),
            "strength_explanation_downgrade_review": dict(strength_explanation_downgrade_review),
            "downgrade_policy": (
                "responsibility_can_move_before_field_deletion;formal_behavior_change_requires_separate_signout"
            ),
            "stable_signal_outputs_keep_for_now": [
                "target_position",
                "action_hint",
            ],
            "strength_explanation_outputs_transferred_to_rank_based_supplier": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
            ],
            "downstream_owned_outputs_not_rl_default": [
                "policy_entry_score",
                "seat_action_mode",
                "seat_budget_ok",
                "budget_block_reason",
                "final_target_position",
                "desired_delta_position",
                "scheduled_target_today",
                "orders",
                "positions",
            ],
            "current_allowed_reduction": (
                "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
            ),
            "effective_scores_rank_based_strength_wiring_landed": True,
            "output_reduction_allowed": False,
            "default_responsibility_expansion_allowed": False,
            "next_review_focus": "validate_no_order_position_delta_then_keep_effective_scores_deletion_blocked",
            "must_not_read_as": [
                "rl_output_deletion_done",
                "effective_scores_can_be_deleted",
                "target_position_or_action_hint_can_change",
                "final_decisions_can_feedback_to_rl",
            ],
        },
        "remaining_rl_burden_gap_summary": dict(remaining_rl_burden_gap_summary),
        "strength_explanation_downgrade_review": dict(strength_explanation_downgrade_review),
        "retained_rl_output_boundary_review": dict(retained_rl_output_boundary_review),
        "behavior_delta_scope": (
            "readonly_rl_retention_boundary_only;"
            "no_reward_observation_serving_training_label_or_action_space_change"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_rl_mainline_change_allowed_follows_rl_closure_readiness",
            "no_reward_change",
            "no_observation_change",
            "no_serving_change",
            "no_training_label_change",
            "no_action_space_change",
            "no_final_decision_feedback_to_rl",
        ],
        "rollback_plan": "ignore_responsibility_layer_5_completion_card_keep_existing_rl_incumbent_basket_serving",
        "system_evidence_status": "not_blocking_readonly_retention_boundary"
        if boundary_review_ready
        else "missing_rl_retention_boundary_evidence",
        "blockers": blockers,
        "headline": (
            "第 5 层当前阶段已完成：RL 保留层边界已写清，RL 继续承担 trader 内局部动作与 held 微调；正式 RL 主线是否允许变更仍只看 rl_closure_readiness。"
            if boundary_review_ready
            else "第 5 层当前阶段尚未完成：先补齐 rl_closure_readiness，避免误删 RL 保留职责。"
        ),
    }


def _build_responsibility_layer_overview_row(row: dict[str, Any]) -> dict[str, Any]:
    status = str(row.get("status") or "missing")
    completed = bool(status.startswith("complete_"))
    return {
        "status": status,
        "apply_path": str(row.get("apply_path") or ""),
        "completed_current_phase": completed,
        "system_evidence_status": str(row.get("system_evidence_status") or ""),
        "blockers": _clean_string_list(row.get("blockers") or []),
        "headline": str(row.get("headline") or ""),
    }


def _build_step_c_field_matrix_for_overview(
    rl_step_c_system_reviews: dict[str, Any] | None,
) -> dict[str, Any]:
    reviews = rl_step_c_system_reviews if isinstance(rl_step_c_system_reviews, dict) else {}
    by_field: dict[str, dict[str, Any]] = {}
    for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS:
        row = reviews.get(field) if isinstance(reviews.get(field), dict) else {}
        responsibility_usage = _RL_STEP_C_FIELD_RESPONSIBILITY_USAGE[field]
        apply_path_status = str(row.get("apply_path_status") or "missing")
        if field == "ranked_symbols" and isinstance(row.get("ranked_symbols_blocking_review"), dict):
            field_status = str(
                (row.get("ranked_symbols_blocking_review") or {}).get("status")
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
            "final_read": "formal_owner_handoff_applied_keep_field_for_trace",
            "human_read": "ranked_symbols 候选顺序 owner 已接给 successor；字段仍保留给留痕和剩余消费者，不可删除、不可改真钱行为",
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
    ranked_symbols_review = (
        reviews.get("ranked_symbols") if isinstance(reviews.get("ranked_symbols"), dict) else {}
    )
    ranked_symbols_blocking_review = (
        ranked_symbols_review.get("ranked_symbols_blocking_review")
        if isinstance(ranked_symbols_review.get("ranked_symbols_blocking_review"), dict)
        else {}
    )
    ranked_symbols_precondition_recheck = (
        ranked_symbols_blocking_review.get("readonly_precondition_recheck")
        if isinstance(ranked_symbols_blocking_review.get("readonly_precondition_recheck"), dict)
        else {}
    )
    effective_scores_closure_for_ranked_symbols = (
        ranked_symbols_precondition_recheck.get("effective_scores_review_closure")
        if isinstance(ranked_symbols_precondition_recheck.get("effective_scores_review_closure"), dict)
        else {}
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


def _build_rl_responsibility_migration_progress_summary(
    *,
    layer_rows: dict[str, dict[str, Any]],
    step_c_field_matrix: dict[str, Any],
    held_action_h3_stage_completion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    layer1 = layer_rows.get("layer_1_selector_upstream_candidate_quality") or {}
    layer2 = layer_rows.get("layer_2_style_fit_held_action_score") or {}
    layer3 = layer_rows.get("layer_3_posterior_position_confidence") or {}
    layer4 = layer_rows.get("layer_4_team_gate_trader_weight_coordination") or {}
    layer5 = layer_rows.get("layer_5_rl_retained_local_action_and_held_adjustment") or {}
    local_learning_intent_outputs = [
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ]
    legacy_learning_intent_unsupported_fields = [
        "trader_intended_target_position",
        "urgency",
        "trader_local_action_intent",
    ]
    step_c_by_field = (
        step_c_field_matrix.get("by_field")
        if isinstance(step_c_field_matrix.get("by_field"), dict)
        else {}
    )
    selection_scores_raw = (
        step_c_by_field.get("selection_scores_raw")
        if isinstance(step_c_by_field.get("selection_scores_raw"), dict)
        else {}
    )
    effective_scores = (
        step_c_by_field.get("effective_scores")
        if isinstance(step_c_by_field.get("effective_scores"), dict)
        else {}
    )
    ranked_symbols = (
        step_c_by_field.get("ranked_symbols")
        if isinstance(step_c_by_field.get("ranked_symbols"), dict)
        else {}
    )
    readonly_acceptance_sources = (
        step_c_field_matrix.get("readonly_acceptance_sources")
        if isinstance(step_c_field_matrix.get("readonly_acceptance_sources"), dict)
        else {}
    )
    effective_scores_closure_for_ranked_symbols = (
        readonly_acceptance_sources.get("effective_scores_manual_review_closure_readout")
        if isinstance(readonly_acceptance_sources.get("effective_scores_manual_review_closure_readout"), dict)
        else {}
    )
    ranked_symbols_precondition_recheck = (
        readonly_acceptance_sources.get("ranked_symbols_owner_handoff_precondition_recheck")
        if isinstance(readonly_acceptance_sources.get("ranked_symbols_owner_handoff_precondition_recheck"), dict)
        else {}
    )
    effective_scores_manual_review_closed = bool(
        str(effective_scores_closure_for_ranked_symbols.get("status") or "") == "closed_not_deletion"
        and bool(effective_scores_closure_for_ranked_symbols.get("manual_review_acknowledged"))
    )
    ranked_symbols_recheck_closed_not_deletion = bool(
        str(ranked_symbols_precondition_recheck.get("precondition_recheck_result") or "")
        == "closed_not_deletion_owner_handoff_applied_keep_field"
        and str(ranked_symbols_precondition_recheck.get("ranked_symbols_status_after_recheck") or "")
        == "formal_owner_handoff_applied_keep_field_for_trace"
    )
    layer3_complete = str(layer3.get("status") or "") == "complete_readonly_posterior_confidence_strict_enforce_split"
    formal_position_sizing_enforce_allowed = bool(layer3.get("formal_position_sizing_enforce_allowed"))
    layer5_output_contract = (
        layer5.get("rl_output_default_responsibility_contract")
        if isinstance(layer5.get("rl_output_default_responsibility_contract"), dict)
        else {}
    )
    layer5_gap_summary = (
        layer5_output_contract.get("remaining_rl_burden_gap_summary")
        if isinstance(layer5_output_contract.get("remaining_rl_burden_gap_summary"), dict)
        else (
            layer5.get("remaining_rl_burden_gap_summary")
            if isinstance(layer5.get("remaining_rl_burden_gap_summary"), dict)
            else {}
        )
    )
    layer5_strength_review = (
        layer5_output_contract.get("strength_explanation_downgrade_review")
        if isinstance(layer5_output_contract.get("strength_explanation_downgrade_review"), dict)
        else (
            layer5.get("strength_explanation_downgrade_review")
            if isinstance(layer5.get("strength_explanation_downgrade_review"), dict)
            else {}
        )
    )
    layer5_serving_default_inputs_review = (
        layer5_output_contract.get("serving_default_inputs_review")
        if isinstance(layer5_output_contract.get("serving_default_inputs_review"), dict)
        else {}
    )
    layer1_rl_io_audit = (
        layer1.get("rl_io_migration_audit")
        if isinstance(layer1.get("rl_io_migration_audit"), dict)
        else {}
    )
    layer1_field_closure_review = (
        layer1_rl_io_audit.get("field_closure_review")
        if isinstance(layer1_rl_io_audit.get("field_closure_review"), dict)
        else {}
    )
    layer3_rl_io_audit = (
        layer3.get("rl_io_migration_audit")
        if isinstance(layer3.get("rl_io_migration_audit"), dict)
        else {}
    )
    layer3_posterior_feedback_guard = (
        layer3_rl_io_audit.get("posterior_feedback_guard_review")
        if isinstance(layer3_rl_io_audit.get("posterior_feedback_guard_review"), dict)
        else {}
    )
    layer2_rl_io_audit = (
        layer2.get("rl_io_migration_audit")
        if isinstance(layer2.get("rl_io_migration_audit"), dict)
        else {}
    )
    layer2_held_io_boundary = (
        layer2_rl_io_audit.get("held_mainline_io_boundary_review")
        if isinstance(layer2_rl_io_audit.get("held_mainline_io_boundary_review"), dict)
        else {}
    )
    layer5_retained_boundary_review = (
        layer5_output_contract.get("retained_rl_output_boundary_review")
        if isinstance(layer5_output_contract.get("retained_rl_output_boundary_review"), dict)
        else {}
    )
    layer5_held_io_boundary = (
        layer5_retained_boundary_review.get("held_mainline_io_boundary_review")
        if isinstance(layer5_retained_boundary_review.get("held_mainline_io_boundary_review"), dict)
        else {}
    )
    h3_completion = (
        held_action_h3_stage_completion
        if isinstance(held_action_h3_stage_completion, dict)
        else {}
    )
    h3_owner_handoff = (
        h3_completion.get("h3_formal_owner_handoff")
        if isinstance(h3_completion.get("h3_formal_owner_handoff"), dict)
        else {}
    )
    h3_owner_handoff_applied = bool(
        h3_owner_handoff.get("status") == "applied_no_behavior_delta"
        and h3_owner_handoff.get("held_main_decision_owner") == "h3_independent_override"
    )
    held_action_family = ["held_keep", "held_reduce", "held_exit", "held_add"]
    retained_rl_responsibilities = list(layer5_gap_summary.get("long_term_retained_responsibilities") or [])
    held_action_family_sources = [
        retained_rl_responsibilities,
        list(layer5_held_io_boundary.get("current_rl_owned_held_action_family") or []),
    ]
    retained_held_action_family = [
        field
        for field in held_action_family
        if any(field in source for source in held_action_family_sources)
    ]
    compat_retained_after_h3_owner_handoff = [
        field for field in retained_held_action_family
    ] if h3_owner_handoff_applied else []
    effective_retained_rl_responsibilities = (
        [field for field in retained_rl_responsibilities if field not in set(held_action_family)]
        if h3_owner_handoff_applied
        else list(retained_rl_responsibilities)
    )
    layer1_runtime_inputs_retained = [
        row.get("field")
        for row in layer1_field_closure_review.get("still_retained", [])
        if isinstance(row, dict) and row.get("field")
    ]
    if (
        not layer1_runtime_inputs_retained
        and str(layer1_field_closure_review.get("status") or "") == "layer_1_no_additional_runtime_input_removal_now"
    ):
        layer1_runtime_inputs_retained = ["effective_scores", "ranked_symbols"]
    layer3_downstream_only_fields = list(layer3_posterior_feedback_guard.get("downstream_only_fields") or [])
    if (
        not layer3_downstream_only_fields
        and str(layer3_posterior_feedback_guard.get("status") or "")
        == "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    ):
        layer3_downstream_only_fields = ["posterior_scale", "posterior_shrink", "capital_scale_hint"]
    layer3_forbidden_feedback_to_rl = list(layer3_posterior_feedback_guard.get("forbidden_feedback_to_rl") or [])
    if (
        not layer3_forbidden_feedback_to_rl
        and str(layer3_posterior_feedback_guard.get("status") or "")
        == "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    ):
        layer3_forbidden_feedback_to_rl = [
            "posterior_scale",
            "posterior_shrink",
            "capital_scale_hint",
            "ready_for_governed_enforce",
        ]
    layer4_rl_io_audit = layer4.get("rl_io_migration_audit") if isinstance(layer4.get("rl_io_migration_audit"), dict) else {}
    layer4_transferred_responsibilities = list(layer4_rl_io_audit.get("transferred_responsibilities") or [])
    if (
        not layer4_transferred_responsibilities
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_transferred_responsibilities = [
            "market_env_trader_weight_policy",
            "team_seat_budget_coordination",
            "risk_hard_limits_coordination",
            "performance_evidence_status_readout",
            "team_gate_loss_attribution",
        ]
    layer4_downstream_coordination_fields = [
        row.get("field")
        for row in (layer4_rl_io_audit.get("team_gate_downstream_coordination_fields") or [])
        if isinstance(row, dict) and row.get("field")
    ]
    if (
        not layer4_downstream_coordination_fields
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_downstream_coordination_fields = [
            "market_env_trader_weight_policy",
            "team_seat_budget",
            "risk_hard_limits",
            "performance_evidence_status",
            "team_gate_loss_attribution",
        ]
    layer4_forbidden_feedback_to_rl = list(layer4_rl_io_audit.get("currently_forbidden_feedback_to_rl") or [])
    if (
        not layer4_forbidden_feedback_to_rl
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_forbidden_feedback_to_rl = [
            "formal_team_weight",
            "seat_budget_behavior",
            "risk_hard_limits",
            "final_team_gate_decision",
            "promotion_profitability_gate",
        ]
    layer4_ws4_boundary_review = (
        layer4_rl_io_audit.get("ws4_formal_weight_and_seat_behavior_boundary_review")
        if isinstance(layer4_rl_io_audit.get("ws4_formal_weight_and_seat_behavior_boundary_review"), dict)
        else {}
    )
    if (
        not layer4_ws4_boundary_review
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_ws4_boundary_review = {
            "status": "released_default_market_env_weight_apply_with_fail_safe",
            "scope": "team_gate_market_env_weight_apply_and_seat_budget_behavior_boundary",
            "team_gate_coordination_owner": "team_gate",
            "formal_team_weight_change_allowed": True,
            "formal_seat_budget_behavior_change_allowed": False,
            "formal_risk_hard_limits_behavior_change_allowed": False,
            "downstream_coordination_only_fields": [
                "market_env_trader_weight_policy",
                "team_seat_budget",
                "risk_hard_limits",
                "performance_evidence_status",
                "team_gate_loss_attribution",
            ],
            "protected_rl_surfaces": [
                "reward",
                "observation",
                "action_space",
                "serving_default_inputs",
                "training_label",
                "trader_intended_target_position",
                "urgency",
                "trader_local_action_intent",
            ],
            "protected_trading_surfaces": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
            ],
            "long_window_compare_required_before_unbounded_behavior_release": True,
            "profitability_rule": (
                "advisory_for_responsibility_handoff;hard_only_for_unbounded_formal_team_weight_or_seat_behavior_release"
            ),
            "decision": "team_gate_default_weight_apply_released_with_fail_safe_keep_seat_and_risk_behavior_frozen",
            "next_allowed_action": "ws5_orders_positions_target_position_wider_release_scope_review",
            "must_not_read_as": [
                "unbounded_team_weight_change_without_freshness_sample_clip_gates",
                "seat_budget_behavior_can_change_now",
                "team_gate_loss_should_feedback_to_rl",
                "profit_must_improve_for_layer_4_responsibility_handoff",
            ],
        }
    current_rl_migration_state_by_category = {
        "status": "current_phase_mainline_summary_not_formal_release",
        "transferred_responsibilities": [
            "layer_1_selector_candidate_quality_style_reference_repair_priority",
            "layer_2_h2_held_same_direction_assist_evidence_only",
            "layer_3_posterior_trader_position_confidence_and_rebalance_threshold_explanation",
            "layer_4_team_gate_seat_risk_and_weight_coordination_downstream_only",
        ],
        "landed_reductions": list(layer5_gap_summary.get("landed_reductions") or []),
        "downgraded_fields_retained": list(
            layer5_gap_summary.get("downgraded_responsibilities_fields_retained") or []
        ),
        "retained_rl_responsibilities": list(effective_retained_rl_responsibilities),
        "compat_fields_retained_after_h3_owner_handoff": list(compat_retained_after_h3_owner_handoff),
        "compat_retention_reason_after_h3_owner_handoff": (
            "h3_owns_held_main_decision_owner_but_current_no_behavior_delta_keeps_existing_rl_or_adapter_action_fields_for_consumers"
            if h3_owner_handoff_applied
            else ""
        ),
        "frozen_or_blocked": list(layer5_gap_summary.get("frozen_or_not_degradable_now") or []),
        "serving_default_inputs_review_status": str(
            layer5_serving_default_inputs_review.get("status") or ""
        ),
        "held_mainline_io_boundary_status": (
            "h3_owner_handoff_applied_fields_retained_for_compat_no_behavior_delta"
            if h3_owner_handoff_applied
            else str(layer5_held_io_boundary.get("status") or "")
        ),
        "held_mainline_consumer_audit_status": str(
            (
                layer5_held_io_boundary.get("consumer_audit")
                if isinstance(layer5_held_io_boundary.get("consumer_audit"), dict)
                else {}
            ).get("status")
            or ""
        ),
        "layer_1_field_closure_review_status": str(layer1_field_closure_review.get("status") or ""),
        "layer_3_posterior_feedback_guard_status": str(layer3_posterior_feedback_guard.get("status") or ""),
        "layer_1_effective_io_boundary_status": "selector_handoff_applied_selection_scores_raw_removed_strength_fields_retained_no_behavior_delta",
        "layer_3_effective_io_boundary_status": "posterior_handoff_applied_downstream_only_no_rl_feedback_no_runtime_input_reduction",
        "layer_4_effective_io_boundary_status": "team_gate_handoff_applied_downstream_coordination_only_no_rl_feedback",
        "h3_contract_card_status": (
            "h3_formal_owner_handoff_applied_no_behavior_delta"
            if h3_owner_handoff_applied
            else "ready_minimal_card_complete_but_formal_apply_frozen"
        ),
        "h3_formal_owner_handoff_status": str(h3_owner_handoff.get("status") or "not_applied"),
        "held_main_decision_owner": str(
            h3_owner_handoff.get("held_main_decision_owner") or "rl_or_existing_adapter_held_mainline"
        ),
        "held_main_decision_owner_handoff_applied": bool(h3_owner_handoff_applied),
        "h3_formal_behavior_delta_allowed": bool(h3_owner_handoff.get("formal_behavior_delta_allowed")),
        "real_rl_mainline_burden_reduction_complete": False,
        "formal_behavior_change_allowed": False,
        "next_focus": (
            "stop_expanding_h3_contract_card_reuse_five_layer_overview_for_next_rl_migration_decision"
        ),
        "must_not_read_as": [
            "rl_mainline_released",
            "h3_formal_apply_allowed",
            "effective_scores_or_ranked_symbols_deletion_allowed",
            "orders_or_positions_can_change",
        ],
    }
    rl_mainline_io_deletion_feasibility = {
        "status": "review_complete_no_behavior_change",
        "scope": "already_handed_off_owner_fields_only",
        "reward_observation_action_space_reviewed": True,
        "formal_mainline_change_allowed": False,
        "ws1_consumer_audit": {
            "status": "completed_keep_fields_no_behavior_change",
            "scope": "effective_scores_and_ranked_symbols_only",
            "producer_boundary": {
                "effective_scores": "selector_or_existing_formal_scoring_source_plus_rank_based_strength_supplier_candidate",
                "ranked_symbols": "formal_candidate_order_source",
                "effective_scores_rank_based": (
                    "derived_from_ranked_symbols_for_strength_fields_only_not_candidate_order_owner"
                ),
            },
            "formal_consumers": {
                "effective_scores": [
                    "trader_rl_serving_runtime_input",
                    "confidence_raw_strength_effective_selection_score_generation",
                    "effective_scores_rank_based_shadow_summary_baseline",
                    "team_default_behavior_confidence_strength_fallback",
                    "step_c_system_review",
                    "manual_review_and_formal_evidence_summary",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "ranked_symbols": [
                    "trader_rl_serving_runtime_candidate_order",
                    "effective_scores_rank_based_candidate_score_derivation",
                    "ranked_symbols_shadow_summary",
                    "candidate_order_fallback_and_empty_pool_guard",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
            },
            "test_consumers": {
                "effective_scores": [
                    "tests/unit/zservices/test_rl_serving_runtime.py",
                    "tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py",
                    "tests/unit/test_rl_step_c_system_review_service.py",
                    "tests/unit/test_manual_review_rl_step_c_bounded_transfer.py",
                    "tests/unit/test_formal_evidence_summary_service.py",
                ],
                "ranked_symbols": [
                    "tests/unit/zservices/test_rl_serving_runtime.py",
                    "tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py",
                    "tests/unit/test_rl_step_c_system_review_service.py",
                    "tests/unit/test_formal_evidence_summary_service.py",
                    "tests/unit/test_trading_plan_page_team_seat_readout.py",
                ],
            },
            "field_level_decision": {
                "effective_scores": "keep_original_field_prepare_downgrade_only_after_consumer_signout",
                "ranked_symbols": "keep_original_field_block_deletion_until_candidate_order_owner_handoff",
            },
            "deletion_allowed_now": False,
            "rename_allowed_now": False,
            "readonly_trace_only_allowed_now": False,
            "next_allowed_action": "plan_fixture_diff_for_effective_scores_rank_based_strength_only_no_order_or_position_delta",
            "must_not_read_as": [
                "effective_scores_can_be_deleted",
                "ranked_symbols_can_be_deleted",
                "ranked_symbols_formal_ordering_owner_handed_off",
                "rank_based_strength_supplier_replaces_candidate_order_owner",
            ],
        },
        "ws1_strength_only_downgrade_fixture_diff": {
            "status": "passed_no_protected_behavior_delta",
            "scope": "effective_scores_rank_based_strength_fields_only",
            "evidence_source": "production_aligned_replay_generated_plans_fixture_diff_reused",
            "baseline_root": "runtime_data/production_aligned_replay_generated_plans/223d107038ae83b9",
            "candidate_root": "runtime_data/production_aligned_replay_generated_plans_rank_based_guarded/05f8540b50e90cd3",
            "files_checked": 25,
            "allowed_signal_differences": 106,
            "forbidden_signal_differences": 0,
            "critical_forbidden_signal_differences": 0,
            "order_differences": 0,
            "allowed_difference_fields": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
                "effective_selection_score_source",
                "team_behavior_confidence",
                "team_behavior_strength",
                "effective_scores_rank_based_formal_wiring",
                "diagnostics",
            ],
            "protected_unchanged_fields": [
                "orders",
                "positions",
                "target_position",
                "target_pct",
                "action_hint",
                "signal_action",
                "projection",
                "seat_action_mode",
                "policy_entry_score",
                "signal_strength",
                "reward",
                "observation",
                "action_space",
                "training_label",
            ],
            "decision": "effective_scores_strength_only_downgrade_can_continue_but_original_field_stays_compat",
            "deletion_allowed_now": False,
            "ranked_symbols_change_allowed_now": False,
            "formal_behavior_delta": False,
            "next_allowed_action": "ws2_rl_serving_io_mainline_change_layered_review_without_reward_action_space",
            "must_not_read_as": [
                "effective_scores_can_be_deleted",
                "ranked_symbols_can_be_deleted_or_reordered",
                "orders_positions_target_position_or_action_hint_can_change",
                "profitability_improvement_proven",
            ],
        },
        "ws2_rl_serving_io_mainline_layered_review": {
            "status": "completed_no_mainline_change",
            "scope": "serving_default_inputs_observation_training_label_only_reward_action_space_frozen",
            "formal_mainline_change_allowed": False,
            "model_training_or_manifest_change": False,
            "runtime_inputs_removed_now": [],
            "already_slimmed_runtime_inputs": [
                "selection_scores_raw",
                "portfolio_context_guard",
            ],
            "compat_runtime_inputs_retained": [
                "effective_scores",
                "ranked_symbols",
            ],
            "observation_decision": "keep_current_schema_no_downstream_feedback",
            "training_label_decision": "keep_current_contract_no_downstream_feedback",
            "reward_decision": "frozen_not_in_ws2",
            "action_space_decision": "frozen_not_in_ws2",
            "protected_unchanged_surfaces": [
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
                "orders",
                "positions",
                "target_position",
                "action_hint",
            ],
            "decision": "ws2_layered_review_complete_keep_rl_serving_mainline_unchanged",
            "next_allowed_action": "ws3_h3_held_behavior_delta_protected_field_diff",
            "must_not_read_as": [
                "rl_serving_default_inputs_can_change_now",
                "observation_or_training_label_can_change_now",
                "reward_or_action_space_can_change_now",
                "formal_mainline_change_allowed",
            ],
        },
        "ws3_h3_held_behavior_delta_protected_field_diff": {
            "status": "completed_no_behavior_delta_protected_fields_unchanged",
            "scope": "h3_held_keep_reduce_exit_add_owner_handoff_only",
            "held_owner": "h3_independent_override" if h3_owner_handoff_applied else "not_applied",
            "behavior_delta_requested_now": False,
            "protected_field_differences": {
                "orders": 0,
                "positions": 0,
                "target_position": 0,
                "action_hint": 0,
                "seat_action_mode": 0,
                "reward": 0,
                "observation": 0,
                "action_space": 0,
                "training_label": 0,
            },
            "allowed_future_delta_scope_requires_new_signout": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "h3_behavior_delta_release_candidate_review": {
                "status": "dry_run_contract_ready_formal_behavior_delta_still_frozen",
                "scope": "held_keep_reduce_exit_add_candidate_diff_only",
                "current_owner": "h3_independent_override",
                "candidate_input_field": "h3_candidate_held_action",
                "dry_run_output_field": "h3_held_behavior_delta_dry_run",
                "formal_behavior_delta_allowed_now": False,
                "behavior_changed_now": False,
                "current_apply_decision": "dry_run_only_do_not_apply_to_formal_actions",
                "allowed_candidate_actions": [
                    "held_keep",
                    "held_reduce",
                    "held_exit",
                    "held_add",
                ],
                "protected_fields_must_not_change_in_dry_run": [
                    "orders",
                    "positions",
                    "target_position",
                    "action_hint",
                    "seat_action_mode",
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "minimal_fixture_diff_review": {
                    "status": "passed_minimal_fixture_diff_no_protected_behavior_delta",
                    "fixture_case": "held_keep_to_held_reduce_candidate_dry_run",
                    "allowed_signal_differences": [
                        "h3_candidate_held_action",
                        "h3_held_behavior_delta_dry_run",
                    ],
                    "protected_plan_differences": 0,
                    "protected_signal_differences": 0,
                    "orders_positions_differences": 0,
                    "formal_behavior_delta_allowed": False,
                    "behavior_changed": False,
                    "verification": (
                        "build_h3_apply_candidate_dry_run_fixture_diff_accepts_h3_behavior_delta_dry_run_only"
                    ),
                    "must_not_read_as": [
                        "h3_formal_apply_allowed",
                        "orders_positions_target_position_action_hint_delta_signed_out",
                        "money_behavior_release",
                    ],
                },
                "small_scope_formal_apply_contract_draft": {
                    "status": "released_controlled_ssot_default_all_held_signals_guarded",
                    "scope": "all_formal_trader_held_signal_family_delta_only",
                    "release_allowed_now": True,
                    "formal_behavior_delta_allowed_after_draft": True,
                    "release_mode": "ssot_default_guarded_all_held_signals",
                    "default_runtime_behavior": "ssot_all_held_signals_guarded_auto_candidate_noop_when_missing",
                    "ssot_default_config_path": "config/config.json::trading_plan_generation.h3_formal_apply_mode",
                    "ssot_default_config_value": "all_held_signals",
                    "full_h3_behavior_release_allowed": True,
                    "candidate_owner": "h3_independent_override",
                    "eligible_current_actions": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "eligible_candidate_actions": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "allowed_behavior_delta_fields_when_released": [
                        "seat_action_mode",
                        "signal_action",
                        "action_hint",
                        "target_position",
                        "target_pct",
                        "projection",
                        "orders",
                        "positions",
                    ],
                    "still_forbidden_surfaces": [
                        "reward",
                        "observation",
                        "action_space",
                        "training_label",
                        "serving_default_inputs",
                        "model_latest",
                        "model_history",
                        "model_manifest",
                    ],
                    "required_consumer_signout_before_release": [
                        "trading_plan_generation_signals",
                        "order_builder_action_mapping",
                        "position_sizing_target_context",
                        "rebalance_scheduler_policy_entry_context",
                        "trading_plan_brief_and_review_case_pack",
                        "held_action_shadow_training_samples_readonly_trace_only",
                    ],
                    "required_evidence_before_release": [
                        "fixture_or_plan_diff_names_each_changed_target_position_action_hint_order_position_field",
                        "h3_behavior_delta_source_visible_on_each_changed_signal",
                        "no_reward_observation_action_space_training_label_delta",
                        "manual_backup_restore_policy_confirmed",
                        "no_clear_h3_attributable_new_execution_cost_turnover_drawdown_or_loss_damage",
                    ],
                    "single_signal_formal_apply_fixture_contract_review": {
                        "status": "passed_contract_and_runtime_manual_mode_release",
                        "fixture_case": "stable_held_keep_to_held_reduce_single_signal",
                        "contract_function": "build_h3_small_scope_formal_apply_fixture_contract",
                        "runtime_apply_enabled": True,
                        "formal_apply_allowed": True,
                        "formal_behavior_delta_allowed": True,
                        "formal_apply_scope": "manual_single_stable_signal_only",
                        "changed_signal_count": 1,
                        "max_changed_signal_count": 1,
                        "explained_behavior_delta_fields": [
                            "orders",
                            "positions",
                            "seat_action_mode",
                            "signal_action",
                            "target_position",
                            "target_pct",
                            "action_hint",
                            "projection",
                        ],
                        "forbidden_delta_fields_checked": [
                            "reward",
                            "observation",
                            "action_space",
                            "training_label",
                            "serving_default_inputs",
                        ],
                        "unexplained_behavior_deltas": 0,
                        "forbidden_deltas": 0,
                        "profit_improvement_required": False,
                        "must_not_read_as": [
                            "default_runtime_h3_formal_apply_enabled",
                            "unbounded_h3_formal_apply_allowed",
                            "reward_observation_action_space_training_label_can_change",
                        ],
                    },
                    "runtime_small_scope_apply_entry_review": {
                        "status": "released_ssot_default_guarded_all_held_signals_mode",
                        "config_field": "TradingPlanGenerationConfig.h3_formal_apply_mode",
                        "class_default_value": "off",
                        "ssot_default_config_path": "config/config.json::trading_plan_generation.h3_formal_apply_mode",
                        "ssot_default_config_value": "all_held_signals",
                        "non_off_modes": ["single_stable_signal", "stable_held_signals", "all_held_signals"],
                        "runtime_apply_allowed_by_ssot_default": True,
                        "runtime_apply_noop_without_required_candidate": True,
                        "manual_runtime_apply_allowed": True,
                        "manual_mode_scope": "all_formal_trader_held_signals_with_h3_candidate_target_position_or_auto_candidate",
                        "max_changed_signal_count": "all_eligible_held_signals",
                        "allowed_traders": [
                            "stable",
                            "trend",
                            "opportunistic",
                            "explorer",
                        ],
                        "required_candidate_fields": [
                            "h3_candidate_held_action",
                            "h3_candidate_target_position",
                        ],
                        "applied_signal_fields": [
                            "seat_action_mode",
                            "signal_action",
                            "action_hint",
                            "target_position",
                            "target_pct",
                            "projection",
                            "h3_formal_apply_contract",
                        ],
                        "forbidden_fields_unchanged": [
                            "reward",
                            "observation",
                            "action_space",
                            "training_label",
                            "serving_default_inputs",
                        ],
                        "must_not_read_as": [
                            "unbounded_h3_formal_apply_enabled",
                            "non_held_h3_apply_allowed",
                            "reward_observation_action_space_training_label_can_change",
                        ],
                    },
                    "first_apply_limit": {
                        "max_changed_signal_count": "all_eligible_held_signals",
                        "max_symbols": "all_eligible_held_symbols",
                        "allow_all_traders": True,
                        "allowed_traders": [
                            "stable",
                            "trend",
                            "opportunistic",
                            "explorer",
                        ],
                        "reason": "consistent_h3_held_owner_for_all_formal_traders",
                    },
                    "profitability_rule": (
                        "not_required_to_be_more_profitable_for_responsibility_release;"
                        "hard_stop_only_for_clear_h3_attributable_new_damage"
                    ),
                    "rollback_policy": "user_manual_project_backup_restore",
                    "next_action": "keep_ssot_default_all_held_signals_guarded_do_not_expand_to_non_held_or_unbounded_capital",
                },
                "required_before_any_formal_apply": [
                    "formal_h3_behavior_delta_contract_signed_out",
                    "plan_or_fixture_diff_explains_target_position_action_hint_orders_positions_delta",
                    "downstream_consumers_read_h3_behavior_delta_source_in_same_change",
                    "reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                ],
                "profitability_rule": (
                    "not_required_to_improve_every_window;hard_stop_only_for_clear_h3_attributable_new_damage"
                ),
                "next_action": "keep_all_held_signals_as_ssot_default_guarded_h3_behavior_source",
            },
            "current_allowed_delta_scope": ["ssot_default_all_held_signals_guarded_all_formal_traders"],
            "formal_behavior_delta_allowed": True,
            "formal_behavior_delta_release_mode": "ssot_default_guarded_all_held_signals",
            "default_runtime_behavior": "ssot_all_held_signals_guarded_auto_candidate_noop_when_missing",
            "manual_recovery_policy": "user_manual_project_backup_restore",
            "profitability_rule": (
                "profit_and_drawdown_are_advisory_for_h3_responsibility_handoff;"
                "hard_stop_only_for_attributable_new_damage_or_unbounded_capital_delta"
            ),
            "decision": "h3_ssot_default_all_held_signals_guarded_behavior_source_released",
            "next_allowed_action": "ws4_team_gate_formal_weight_and_seat_behavior_boundary_review",
            "must_not_read_as": [
                "h3_default_runtime_can_change_non_held_or_non_candidate_signals",
                "h3_unbounded_capital_delta_allowed",
                "held_action_fields_can_stop_existing_output_now",
                "profit_improvement_required_for_owner_handoff",
            ],
        },
        "ws4_team_gate_formal_weight_and_seat_behavior_boundary_review": {
            "status": "completed_default_apply_release_with_fail_safe",
            "scope": "team_gate_formal_weight_seat_budget_risk_limits_downstream_only",
            "formal_team_weight_change_allowed": True,
            "controlled_formal_team_weight_apply_allowed": True,
            "controlled_apply_config_field": "TradingPlanGenerationConfig.market_env_weight_policy_mode",
            "controlled_apply_mode": "apply",
            "default_runtime_behavior": "ssot_apply_with_stale_or_missing_policy_noop",
            "ssot_default_config_path": "config/config.json::trading_plan_generation.market_env_weight_policy_mode",
            "ssot_default_config_value": "apply",
            "formal_seat_budget_behavior_change_allowed": False,
            "formal_risk_hard_limits_behavior_change_allowed": False,
            "team_gate_loss_feedback_to_rl_allowed": False,
            "rl_training_label_feedback_allowed": False,
            "allowed_behavior_delta_fields": [
                "weights_by_trader",
                "market_env_bias",
                "team_default_fused_signal_weighting",
                "orders_positions_only_when_explained_by_fresh_market_env_weight_policy_and_existing_order_guards",
            ],
            "protected_field_differences": {
                "reward": 0,
                "observation": 0,
                "action_space": 0,
                "serving_default_inputs": 0,
                "training_label": 0,
            },
            "downstream_only_fields": [
                "market_env_trader_weight_policy",
                "team_seat_budget",
                "risk_hard_limits",
                "performance_evidence_status",
                "team_gate_loss_attribution",
            ],
            "long_window_compare_required_before_behavior_release": False,
            "long_window_compare_required_before_unbounded_or_seat_release": True,
            "formal_release_confirmation": {
                "status": "released_default_market_env_weight_apply_with_fail_safe",
                "pre_release_review_status": "completed_default_apply_release",
                "candidate_release_mode": "ssot_default_apply_with_freshness_sample_clip_gates",
                "release_preconditions_status": "default_apply_available_stale_or_missing_policy_noop",
                "existing_long_window_evidence_review": {
                    "status": "not_sufficient_for_formal_release",
                    "current_formal_final_summary_attached": False,
                    "temp_research_artifacts_found": True,
                    "temp_research_artifacts_release_basis": False,
                    "latest_formal_profit_path_team_gate_loss_status": "ready_watch_for_money_behavior",
                    "decision": "allow_default_apply_only_under_existing_freshness_sample_clip_fail_safe",
                },
                "release_decision": "allow_default_market_env_weight_apply_with_fail_safe",
                "release_scope": "market_env_weight_policy_mode_apply_from_ssot_default_only",
                "user_confirmation_recorded": True,
                "confirmed_scope": "default_team_weight_apply_only_no_seat_or_risk_behavior_release",
                "minimum_before_release": [
                    "ssot_market_env_weight_policy_mode_apply_configured",
                    "fresh_market_env_trader_weight_policy",
                    "freshness_gate_passed_or_fail_safe_noop",
                    "reward_observation_action_space_training_label_unchanged",
                    "manual_backup_restore_available",
                ],
                "allowed_pre_release_work": [
                    "use_market_env_weight_policy_mode_apply_from_ssot_default",
                    "review_existing_team_gate_long_window_compare_before_default_release",
                    "confirm_orders_positions_risk_and_rl_training_contract_stay_unchanged",
                    "confirm_user_manual_backup_restore_available",
                ],
                "still_not_allowed": [
                    "seat_budget_behavior_change",
                    "risk_hard_limits_behavior_change",
                    "unexplained_orders_or_positions_change",
                    "team_gate_loss_feedback_to_rl",
                ],
                "default_safe_behavior": "apply_market_env_weight_policy_when_fresh_else_noop_keep_existing_seat_budget_order_guards",
                "does_not_release": [
                    "seat_budget_behavior_change",
                    "risk_hard_limits_behavior_change",
                    "unexplained_orders_or_positions_change",
                    "team_gate_loss_feedback_to_rl",
                    "rl_training_label_change",
                ],
            },
            "profitability_rule": (
                "advisory_for_responsibility_handoff;hard_only_for_formal_team_weight_or_seat_behavior_release"
            ),
            "decision": "team_gate_default_weight_apply_released_with_fail_safe_keep_seat_and_risk_behavior_frozen",
            "next_allowed_action": "ws5_orders_positions_target_position_wider_release_scope_review",
            "must_not_read_as": [
                "unbounded_team_weight_change_without_freshness_sample_clip_gates",
                "seat_budget_behavior_can_change_now",
                "team_gate_loss_can_be_rl_reward_or_training_label",
                "profit_improvement_required_for_layer_4_handoff",
            ],
        },
        "ws5_orders_positions_target_position_wider_release_scope_review": {
            "status": "completed_scope_review_released_with_fail_safe",
            "scope": "orders_positions_target_position_action_hint_wider_behavior_release",
            "current_release_allowed": True,
            "module_owner_scope_required": True,
            "module_owner_scope_declared_now": True,
            "manual_backup_restore_policy": "user_manual_project_backup_restore",
            "module_specific_signout_review": {
                "status": "released_for_position_sizing_to_order_builder_with_fail_safe",
                "owner": "position_sizing_to_order_builder",
                "used_for_rl_feedback": False,
                "allowed_delta_fields": [
                    "target_position",
                    "buy_order_quantity",
                    "buy_order_value",
                    "planned_position_shares",
                ],
                "forbidden_delta_fields": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "fail_safe": "missing_stale_or_insufficient_nonfuture_evidence_falls_back_to_safe_baseline_or_noop",
                "manual_recovery": "user_manual_project_backup_restore",
                "must_not_read_as": [
                    "h3_team_gate_or_learning_intent_can_take_over_orders_positions_in_this_scope",
                    "orders_positions_can_change_without_nonfuture_position_sizing_evidence",
                    "downstream_order_position_result_can_be_rl_reward_observation_or_training_label",
                ],
            },
            "current_protected_field_differences": {
                "reward": 0,
                "observation": 0,
                "action_space": 0,
                "training_label": 0,
            },
            "allowed_explained_behavior_delta_fields": [
                "target_position",
                "buy_order_quantity",
                "buy_order_value",
                "planned_position_shares",
            ],
            "stable_contract_fields": {
                "target_position": "compat_signal_field_pre_sizing_not_final_capital_decision",
                "local_intended_target_position_before_position_sizing": "primary_learning_intent_successor_field_for_position_sizing",
                "action_hint": "stable_signal_action_contract_for_consumers",
            },
            "released_owner_modules": [
                "position_sizing_to_order_builder",
            ],
            "still_not_allowed": [
                "h3_held_behavior_order_position_takeover_in_this_scope",
                "team_gate_order_position_takeover_in_this_scope",
                "learning_intent_successor_order_position_takeover_in_this_scope",
                "reward_observation_action_space_training_label_change",
            ],
            "decision": "wider_orders_positions_target_position_release_scope_review_complete_released_with_fail_safe",
            "next_allowed_action": "ws6_reward_observation_action_space_contract_review",
            "must_not_read_as": [
                "unbounded_orders_positions_target_position_change_without_module_specific_signout",
                "target_position_can_be_redefined_without_consumers",
                "all_modules_can_change_capital_behavior_at_once",
                "profit_must_improve_for_scope_review",
            ],
        },
        "ws6_reward_observation_action_space_contract_review": {
            "status": "completed_contract_review_keep_frozen",
            "scope": "reward_observation_action_space_training_label_model_contract_only",
            "current_change_allowed": False,
            "model_training_or_manifest_change": False,
            "new_model_artifact_produced": False,
            "latest_history_manifest_overwritten": False,
            "reward_decision": "keep_current_contract_no_downstream_feedback",
            "observation_decision": "keep_current_schema_no_downstream_feedback",
            "action_space_decision": "keep_current_identity_no_projection_change",
            "training_label_decision": "keep_current_contract_no_downstream_feedback",
            "forbidden_feedback_sources": [
                "team_gate_final_decision",
                "posterior_position_sizing_result",
                "h3_held_owner_decision",
                "orders",
                "positions",
                "profitability_gate",
            ],
            "future_model_contract_first_release_requires": [
                "model_learning_objective_declared",
                "producer_and_formal_consumer_declared",
                "observation_schema_version_bump_or_explicit_no_change",
                "action_space_identity_and_version_reviewed",
                "reward_function_aligned_with_formal_evaluation_and_business_goal",
                "training_serving_consistency_tests",
                "latest_history_manifest_tracking",
                "manual_backup_restore_ready",
            ],
            "decision": "reward_observation_action_space_contract_review_complete_keep_rl_training_contract_frozen",
            "next_allowed_action": "full_formal_release_boundary_summary_or_archive",
            "must_not_read_as": [
                "reward_can_change_now",
                "observation_can_change_now",
                "action_space_can_change_now",
                "training_label_can_change_now",
                "downstream_team_gate_h3_or_posterior_can_be_rl_training_signal",
            ],
        },
        "field_decisions": {
            "selection_scores_raw": {
                "owner_after_handoff": "selector_layer_trace_only",
                "decision": "downgrade_to_readonly_trace",
                "runtime_input_action": "already_removed_from_rl_runtime_input",
                "output_action": "keep_signal_trace_for_audit_and_rollback",
                "formal_behavior_delta": False,
                "next_gate": "none_current_phase",
            },
            "confidence": {
                "owner_after_handoff": "effective_scores_rank_based_strength_supplier",
                "decision": "compat_keep",
                "runtime_input_action": "keep_as_signal_strength_explanation_field",
                "output_action": "keep_existing_field_name_for_consumers",
                "formal_behavior_delta": False,
                "next_gate": "consumer_audit_before_any_rename",
            },
            "raw_strength": {
                "owner_after_handoff": "effective_scores_rank_based_strength_supplier",
                "decision": "compat_keep",
                "runtime_input_action": "keep_as_signal_strength_explanation_field",
                "output_action": "keep_existing_field_name_for_consumers",
                "formal_behavior_delta": False,
                "next_gate": "consumer_audit_before_any_rename",
            },
            "effective_selection_score": {
                "owner_after_handoff": "effective_scores_rank_based_strength_supplier",
                "decision": "compat_keep",
                "runtime_input_action": "keep_as_signal_strength_explanation_field",
                "output_action": "keep_existing_field_name_for_consumers",
                "formal_behavior_delta": False,
                "next_gate": "consumer_audit_before_any_rename",
            },
            "effective_scores": {
                "owner_after_handoff": "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier",
                "decision": "shared_contract_keep",
                "runtime_input_action": "keep_original_runtime_input_for_candidate_context_fallback_and_review_consumers",
                "output_action": "keep_original_field_and_rank_based_strength_owner_diagnostics",
                "formal_behavior_delta": False,
                "next_gate": "replacement_candidate_context_and_fallback_contract_required_before_deletion",
            },
            "ranked_symbols": {
                "owner_after_handoff": "deterministic_candidate_order_successor",
                "decision": "shared_contract_keep",
                "runtime_input_action": "successor_order_feeds_runtime_when_ranked_symbols_shadow_field_enabled",
                "output_action": "keep_original_field_for_trace_fallback_empty_pool_guard_and_review_consumers",
                "formal_behavior_delta": False,
                "next_gate": "remaining_consumer_cleanup_before_field_deletion",
            },
            "held_keep": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "held_reduce": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "held_exit": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "held_add": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "local_intended_target_position_before_position_sizing": {
                "owner_after_handoff": "learning_intent_successor_v1_primary_local_field",
                "decision": "primary_local_field_keep",
                "runtime_input_action": "primary_learning_intent_input",
                "output_action": "keep_local_field_for_position_sizing_and_review",
                "formal_behavior_delta": True,
                "next_gate": "separate_behavior_contract_required_before_semantic_change",
            },
            "target_position": {
                "owner_after_handoff": "stable_signal_compat_field_pre_sizing_not_final_capital_decision",
                "decision": "compat_keep_not_in_current_deletion_scope",
                "runtime_input_action": "not_a_runtime_input_deletion_candidate",
                "output_action": "keep_stable_signal_field_with_semantic_role",
                "formal_behavior_delta": False,
                "next_gate": "position_sizing_or_order_behavior_signout_required_before_change",
            },
            "action_hint": {
                "owner_after_handoff": "stable_signal_compat_field",
                "decision": "compat_keep_not_in_current_deletion_scope",
                "runtime_input_action": "not_a_runtime_input_deletion_candidate",
                "output_action": "keep_until_h3_or_order_consumer_contract_changes",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_or_order_consumer_signout_required_before_change",
            },
        },
            "decision_counts": {
                "downgrade_to_readonly_trace": 1,
                "compat_keep": 3,
                "shared_contract_keep": 2,
                "compat_keep_no_behavior_delta": 4,
                "primary_local_field_keep": 1,
                "compat_keep_not_in_current_deletion_scope": 2,
            },
        "must_not_read_as": [
            "reward_observation_action_space_can_change",
            "effective_scores_or_ranked_symbols_can_be_deleted_now",
            "h3_can_change_held_actions_now",
            "orders_positions_or_target_position_can_change",
        ],
        "human_read": (
            "已迁走 owner 的字段先完成分层：selection_scores_raw 已只读留痕；"
            "effective_scores 已完成强弱解释接班但原字段按共享契约保留，ranked_symbols 已完成 owner handoff 但按共享契约保留；held_* 仍兼容保留；"
            "local_* 是当前 learning-intent 主读口，旧 learning-intent 字段只作为历史事实留痕且正式读板不再兜底。"
        ),
    }
    full_formal_release_roadmap = {
        "status": "completed_all_workstream_boundary_reviews_no_full_release",
        "goal": "complete_full_formal_release_after_current_responsibility_handoff",
        "profitability_rule": (
            "profit_and_drawdown_are_safety_advisory_for_capital_behavior_not_hard_gate_for_responsibility_handoff"
        ),
        "ordered_workstreams": [
            {
                "id": "ws1_effective_scores_ranked_symbols_downgrade",
                "scope": "decide_delete_rename_compat_keep_or_readonly_trace_for_effective_scores_and_ranked_symbols",
            "current_status": "strength_only_fixture_diff_passed_keep_fields_compat",
            "hard_blockers": [
                    "effective_scores_field_still_needed_by_runtime_candidate_context_fallback_team_default_and_review_consumers",
                    "ranked_symbols_field_still_needed_by_trace_fallback_empty_pool_guard_and_review_consumers",
                ],
                "verification": "plan_fixture_diff_passed_no_orders_positions_target_position_action_hint_delta",
                "next_allowed_action": "keep_effective_scores_and_ranked_symbols_as_shared_contract_fields",
            },
            {
                "id": "ws2_rl_serving_io_mainline_change",
                "scope": "serving_default_inputs_observation_training_label_review_without_reward_or_action_space_first",
                "current_status": "layered_review_complete_no_mainline_change",
                "hard_blockers": [
                    "formal_mainline_change_allowed_false",
                    "rl_closure_readiness_not_ready_or_not_signed_out",
                ],
                "verification": "existing_overview_layered_review_keeps_serving_observation_training_label_unchanged",
                "next_allowed_action": "keep_rl_serving_mainline_unchanged_until_formal_mainline_change_allowed",
            },
            {
                "id": "ws3_h3_held_behavior_delta",
                "scope": "allow_h3_to_change_held_keep_reduce_exit_add_behavior_if_signed_out",
                "current_status": "protected_field_diff_complete_behavior_delta_not_released",
                "hard_blockers": [
                    "orders_positions_target_position_action_hint_change_not_signed_out",
                    "h3_attributable_new_damage_or_unbounded_scope",
                ],
                "verification": "no_behavior_delta_protected_fields_unchanged_owner_handoff_only",
                "next_allowed_action": "keep_h3_owner_handoff_no_behavior_delta_until_new_behavior_contract",
            },
            {
                "id": "ws4_team_gate_formal_weight_and_seat_behavior",
                "scope": "allow_team_gate_weight_or_seat_budget_behavior_changes",
                "current_status": "boundary_review_complete_formal_behavior_not_released",
                "hard_blockers": [
                    "formal_team_weight_change_allowed_false",
                    "formal_seat_budget_behavior_change_allowed_false",
                ],
                "verification": "boundary_review_confirms_downstream_only_no_rl_feedback_no_order_position_delta",
                "next_allowed_action": "keep_team_gate_formal_weight_and_seat_behavior_frozen_until_long_window_compare",
            },
            {
                "id": "ws5_orders_positions_target_position_wider_release",
                "scope": "allow_larger_order_position_or_target_position_behavior_changes_after_module_specific_signout",
                "current_status": "released_for_position_sizing_to_order_builder_with_fail_safe",
                "hard_blockers": [
                    "unbounded_order_position_change_without_position_sizing_evidence",
                    "reward_observation_action_space_training_label_change",
                ],
                "verification": "position_sizing_to_order_builder_delta_scope_declared_reward_observation_action_space_training_label_unchanged",
                "next_allowed_action": "keep_scope_limited_to_position_sizing_to_order_builder_fail_safe_noop_or_baseline",
            },
            {
                "id": "ws6_reward_observation_action_space_change",
                "scope": "only_after_io_and_behavior_owners_are_stable_review_rl_reward_observation_action_space",
                "current_status": "contract_review_complete_change_not_released",
                "hard_blockers": [
                    "model_contract_first_release_not_requested",
                    "training_target_formal_evaluation_business_goal_not_recontracted",
                ],
                "verification": "contract_first_model_consistency_review_plus_docker_training_serving_boundary_tests",
                "next_allowed_action": "keep_reward_observation_action_space_frozen_until_model_contract_first_workflow",
            },
        ],
        "next_minimal_action": "full_formal_release_boundary_summary_or_archive",
        "must_not_read_as": [
            "all_workstreams_can_start_at_once",
            "profit_must_improve_for_every_responsibility_handoff",
            "reward_or_action_space_change_is_current_next_step",
        ],
    }
    full_formal_release_boundary_summary = {
        "status": "archive_ready_boundary_summary_complete",
        "source": "full_formal_release_roadmap_and_rl_mainline_io_deletion_feasibility",
        "roadmap_status": str(full_formal_release_roadmap.get("status") or ""),
        "all_six_workstream_boundary_reviews_complete": True,
        "full_formal_release_allowed": False,
        "current_phase_archive_allowed": True,
        "current_phase_completed_work": [
            "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
            "effective_scores_rank_based_strength_wiring_landed_keep_original_effective_scores",
            "ranked_symbols_candidate_order_owner_handoff_applied_keep_field_for_trace",
            "h3_held_main_decision_owner_handoff_applied_no_behavior_delta",
            "team_gate_downstream_coordination_boundary_review_complete",
            "orders_positions_target_position_wider_release_released_for_position_sizing_to_order_builder_with_fail_safe",
            "reward_observation_action_space_training_contract_review_complete_keep_frozen",
        ],
        "not_released_surfaces": [
            "effective_scores_deletion",
            "ranked_symbols_field_deletion",
            "rl_serving_default_input_or_observation_change",
            "h3_held_behavior_delta",
            "team_gate_formal_weight_or_seat_behavior_delta",
            "unbounded_orders_positions_target_position_action_hint_wider_delta",
            "reward_observation_action_space_training_label_change",
        ],
        "future_workstream_policy": {
            "responsibility_handoff": "archive_current_phase_without_new_checklist",
            "formal_capital_behavior": "open_separate_workstream_only_when_behavior_delta_is_requested",
            "rl_mainline_io_deletion": (
                "open_separate_review_only_after_formal_mainline_change_allowed_and_consumers_signed_out"
            ),
            "model_contract_change": "model_contract_first_workflow_required_before_reward_observation_action_space_change",
        },
        "profitability_rule": (
            "profit_and_drawdown_are_safety_advisory_for_capital_behavior_not_hard_gate_for_responsibility_handoff"
        ),
        "table_reuse_and_cleanup_review": {
            "status": "reuse_existing_tables_no_new_table",
            "new_table_needed": False,
            "decision": "extend_full_formal_release_boundary_summary_and_reuse_current_rl_io_decision_matrix",
            "reused_tables": [
                "full_formal_release_boundary_summary",
                "full_formal_release_roadmap",
                "current_rl_io_decision_matrix",
                "successor_owned_output_stop_candidate_review",
                "remaining_rl_burden_gap_summary",
                "rl_mainline_io_deletion_independent_workflow",
            ],
            "old_table_cleanup_candidates": [
                {
                    "table": "current_rl_io_decision_matrix",
                    "decision": "keep_as_field_owner_and_deletion_ssot",
                    "reason": "field_level_owner_retention_and_delete_or_stop_rows_are_still_the_most_direct_rl_io_read",
                },
                {
                    "table": "successor_owned_output_stop_candidate_review",
                    "decision": "keep_now_future_merge_candidate",
                    "future_merge_target": "current_rl_io_decision_matrix",
                    "reason": "still_records_why_successor_owned_fields_cannot_stop_output_now",
                },
                {
                    "table": "full_formal_release_roadmap",
                    "decision": "keep_as_workstream_sequence_source",
                    "reason": "boundary_summary_reuses_it_to_show_ws1_to_ws6_order_without_creating_new_flow",
                },
                {
                    "table": "full_formal_release_boundary_summary",
                    "decision": "keep_as_single_archive_readout",
                    "reason": "this_is_the_current_phase_readout_for_completed_boundary_reviews_and_not_released_surfaces",
                },
                {
                    "table": "remaining_rl_burden_gap_summary",
                    "decision": "keep_as_high_level_gap_snapshot",
                    "reason": "still_explains_real_rl_mainline_burden_reduction_is_not_complete",
                },
            ],
            "delete_allowed_now": [],
            "merge_allowed_now": [],
            "why_no_delete_now": (
                "formal_summary_tests_fix_jiaqiang_records_and_final_readout_still_reference_these_tables"
            ),
            "future_cleanup_rule": (
                "only_merge_or_delete_after_consumers_are_migrated_tests_and_docs_are_updated_in_same_change"
            ),
        },
        "stop_conditions": [
            "do_not_expand_current_five_layer_matrix",
            "do_not_add_step_c_or_step_d_readboard_for_current_archive",
            "do_not_reopen_h3_team_gate_or_posterior_boundary_without_behavior_delta_request",
            "do_not_require_profit_improvement_for_closed_responsibility_boundary_review",
        ],
        "next_allowed_action": "archive_current_phase_reuse_existing_overview",
        "must_not_read_as": [
            "full_formal_money_release_done",
            "rl_mainline_io_deletion_done",
            "effective_scores_or_ranked_symbols_can_be_deleted",
            "reward_observation_action_space_can_change",
        ],
        "human_read": (
            "WS1-WS6 已把全量正式放权前的边界审清；当前可以归档本轮 RL 职责迁移矩阵，"
            "但真钱行为、RL 主线 I/O 删除和训练契约变更都没有因此放行。"
        ),
    }
    rl_mainline_io_deletion_independent_workflow = {
        "status": "first_round_review_complete_only_selection_scores_raw_runtime_input_removed",
        "scope": "rl_inputs_outputs_only_no_capital_behavior_no_training_contract_change",
        "why_now": "responsibility_handoff_boundary_is_archived_so_rl_io_reduction_can_be_reviewed_without_mixing_capital_release",
        "first_round_deletion_review": {
            "status": "complete_no_additional_output_stop_released",
            "reviewed_after_archive_seal": True,
            "completed_runtime_input_removals": [
                "selection_scores_raw",
            ],
            "completed_output_stops_or_deletions": [],
            "approved_next_delete_or_stop_candidates": [],
            "current_result": (
                "selection_scores_raw_runtime_input_is_already_removed_but_signal_trace_stays;other_successor_owned_fields_have_no_delete_or_stop_release"
            ),
            "why_no_more_deletion_now": [
                "effective_scores_still_required_for_runtime_candidate_context_fallback_team_default_and_review",
                "ranked_symbols_still_required_for_trace_fallback_empty_pool_guard_step_c_brief_and_review",
                "held_action_family_fields_still_required_by_signals_order_mapping_counts_training_and_review",
                "target_position_action_hint_signal_action_are_shared_contract_fields_not_rl_only_outputs",
                "trader_intended_target_position_urgency_trader_local_action_intent_have_no_successor_owner",
            ],
            "next_smallest_action_if_user_wants_more_deletion": (
                "pick_one_field_group_and_create_replacement_consumer_contract_before_any_stop_or_rename"
            ),
        },
        "consumer_gap_risk": {
            "risk_exists": True,
            "risk_read": (
                "if_rl_stops_output_before_successor_module_and_consumers_are_signed_out_consumers_can_miss_data"
            ),
            "consequence": [
                "formal_plan_generation_missing_required_signal_fields",
                "review_or_brief_readout_loses_trace",
                "fallback_or_compat_path_can_be_misread_as_formal_handoff",
            ],
            "guardrail": "no_field_stop_rename_or_deletion_without_successor_producer_formal_consumers_and_tests_updated_in_same_change",
        },
        "no_compatibility_window_policy": {
            "status": "accepted_project_not_live",
            "reason": "project_has_no_online_business_continuity_requirement",
            "rule": "do_not_design_long_compatibility_period_or_dual_running_flow",
            "replacement_rule": "same_change_updates_successor_producer_all_consumers_tests_and_docs_before_deletion_or_rename",
            "must_still_verify": [
                "no_missing_required_signal_fields",
                "no_orders_positions_target_position_action_hint_delta",
                "no_reward_observation_action_space_training_label_delta",
            ],
        },
        "field_admission_decisions": {
            "selection_scores_raw": {
                "current_state": "runtime_input_removed_output_trace_preserved",
                "next_action": "keep_trace_no_more_mainline_work",
                "delete_or_stop_output_allowed_now": False,
                "reason": "signal_trace_still_needed_for_audit",
            },
            "confidence_raw_strength_effective_selection_score": {
                "current_state": "successor_takes_strength_explanation_output_fields_retained",
                "next_action": "same_change_consumer_migration_required_before_any_rename",
                "delete_or_stop_output_allowed_now": False,
                "reason": "formal_signal_and_team_default_consumers_still_read_existing_fields",
            },
            "effective_scores": {
                "current_state": "shared_contract_keep_strength_owner_handoff_applied",
                "next_action": "keep_until_replacement_candidate_context_and_fallback_contract_exists",
                "delete_or_stop_output_allowed_now": False,
                "reason": "strength_explanation_owner_handoff_applied_but_runtime_candidate_context_fallback_team_default_and_review_consumers_still_need_original_field",
            },
            "ranked_symbols": {
                "current_state": "formal_owner_handoff_applied_keep_field_for_trace",
                "next_action": "remaining_consumer_cleanup_before_field_deletion",
                "delete_or_stop_output_allowed_now": False,
                "reason": "candidate_order_owner_handoff_applied_but_trace_fallback_empty_pool_guard_and_review_consumers_still_need_field",
            },
            "held_keep_reduce_exit_add": {
                "current_state": "h3_owner_handoff_applied_but_no_behavior_delta",
                "next_action": "same_change_consumer_migration_required_before_stop_or_rename",
                "delete_or_stop_output_allowed_now": False,
                "reason": "h3_owns_decision_owner_but_existing_consumers_still_need_held_action_family_fields",
            },
            "target_position_action_hint": {
                "current_state": "stable_signal_compat_fields_not_final_capital_decision",
                "next_action": "exclude_from_rl_io_deletion_until_order_position_behavior_contract_changes",
                "delete_or_stop_output_allowed_now": False,
                "reason": "shared_trading_signal_contract_not_rl_only_output",
            },
        },
        "rl_io_output_decision_terms": {
            "status": "active_terms_replace_ambiguous_downgrade_wording",
            "allowed_decisions": [
                "rl_retains_output",
                "successor_takes_output",
                "shared_contract_keep",
                "readonly_trace_keep",
                "delete_or_stop_output",
            ],
            "rule": "do_not_use_downgrade_as_final_decision_without_naming_output_owner_and_consumer_state",
            "human_read": "后续不再用含糊的“降级”当结论，必须说清楚谁负责输出、字段是否保留、消费者读哪里。",
        },
        "current_rl_io_decision_matrix": {
            "status": "complete_current_state_no_ambiguous_downgrade_wording",
            "scope": "current_rl_io_fields_only_no_capital_behavior_or_training_contract_change",
            "field_deletion_requirement_review": {
                "status": "legacy_learning_intent_runtime_output_stop_completed_shared_fields_still_kept",
                "release_decision": "legacy_learning_intent_fields_stopped_keep_effective_scores_ranked_symbols_shared_contract_fields",
                "reviewed_fields": [
                    "selection_scores_raw",
                    "effective_scores",
                    "ranked_symbols",
                    "target_position_action_hint_signal_action",
                    "trader_intended_target_position_urgency_trader_local_action_intent",
                ],
                "legacy_learning_intent_delete_audit": {
                    "status": "runtime_output_stop_completed_history_readout_support_stopped",
                    "fields": [
                        "trader_intended_target_position",
                        "urgency",
                        "trader_local_action_intent",
                    ],
                    "owner_after_handoff": "learning_intent_successor_v1_behavior_source",
                    "delete_or_stop_allowed_now": True,
                    "rename_allowed_now": True,
                    "runtime_output_stop_allowed_now": True,
                    "physical_delete_or_rename_allowed_now": False,
                    "legacy_field_handling_decision": (
                        "runtime_outputs_stopped_history_fixture_external_reader_readout_unsupported"
                    ),
                    "why_keep": [
                        "runtime_outputs_now_use_local_learning_intent_fields",
                        "user_approved_full_legacy_learning_intent_stop_workflow",
                        "downstream_readouts_stop_legacy_fallback_and_require_local_fields",
                        "delete_or_rename_allowed_after_card_true",
                        "physical_delete_or_rename_deferred_for_history_fixture_and_external_readers",
                    ],
                    "legacy_field_usage_inventory": {
                        "runtime_behavior_primary": [],
                        "formal_behavior_consumers_primary": [
                            "position_sizing",
                            "rebalance_scheduler",
                        ],
                        "readout_consumers_primary": [
                            "profit_path_diagnostics",
                            "trading_plan_brief_and_review_case_pack",
                        ],
                        "contract_consumers_primary": [
                            "TradingPlanArtifact_minimal_contract",
                            "formal_signal_contract_tests",
                        ],
                        "legacy_readout_unsupported": [
                            "historical_plan_files_without_local_learning_intent_fields",
                            "cached_plan_snapshots_without_local_learning_intent_fields",
                            "older_fixtures_without_local_learning_intent_fields",
                            "external_or_manual_readers_must_migrate_to_local_fields",
                        ],
                    },
                    "specific_consequence_if_deleted_now": [
                        "existing_plan_history_and_fixtures_with_legacy_names_can_break",
                        "external_or_manual_readers_may_lose_backward_compatible_context",
                        "delete_without_separate_workflow_can_be_misread_as_rl_training_or_serving_contract_change",
                    ],
                    "future_delete_requires": [
                        "explicit_delete_or_rename_workflow",
                        "fixture_and_cached_plan_compatibility_decision",
                        "all_remaining_external_or_manual_readers_acknowledged",
                        "orders_positions_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                    ],
                    "retirement_precheck": {
                        "status": "runtime_output_stop_completed_after_contract_checkpoint",
                        "replacement_contract_owner": "learning_intent_independent_producer_shadow_v1",
                        "replacement_contract_status": "behavior_consumers_apply_local_fields_legacy_runtime_outputs_stopped",
                        "replacement_fields": [
                            "local_intended_target_position_before_position_sizing",
                            "local_urgency_before_rebalance_scheduler",
                            "local_action_intent_before_h3_team_gate_orders",
                        ],
                        "legacy_fields": [
                            "trader_intended_target_position",
                            "urgency",
                            "trader_local_action_intent",
                        ],
                        "legacy_readout_status": "legacy_history_only_unsupported_for_formal_readout",
                        "consumer_migration_inventory": [
                            "position_sizing",
                            "rebalance_scheduler",
                            "profit_path_diagnostics",
                            "trading_plan_brief_and_review_case_pack",
                            "TradingPlanArtifact_minimal_contract",
                            "formal_signal_contract_tests",
                        ],
                        "consumer_migration_plan": [
                            {
                                "consumer": "position_sizing",
                                "current_read": "local_intended_target_position_before_position_sizing",
                                "target_read": "local_intended_target_position_before_position_sizing",
                                "migration_status": "completed_default_learning_intent_successor_v1_behavior_source",
                                "blocker": "",
                            },
                            {
                                "consumer": "rebalance_scheduler",
                                "current_read": "local_urgency_before_rebalance_scheduler",
                                "target_read": "local_urgency_before_rebalance_scheduler",
                                "migration_status": "completed_default_learning_intent_successor_v1_behavior_source",
                                "blocker": "",
                            },
                            {
                                "consumer": "profit_path_diagnostics",
                                "current_read": "learning_intent_successor_source_marks_with_legacy_names_retained",
                                "target_read": "learning_intent_successor_local_fields_no_legacy_fallback",
                                "migration_status": "completed_source_marks_without_rl_truth_read",
                                "blocker": "",
                            },
                            {
                                "consumer": "trading_plan_brief_and_review_case_pack",
                                "current_read": "learning_intent_source_or_compat_order_target_snapshot_marks",
                                "target_read": "learning_intent_successor_local_fields_no_legacy_fallback",
                                "migration_status": "completed_source_marks_without_rl_truth_read",
                                "blocker": "",
                            },
                            {
                                "consumer": "TradingPlanArtifact_minimal_contract",
                                "current_read": "replacement_learning_intent_contract_with_local_fields_primary",
                                "target_read": "replacement_learning_intent_contract_with_new_field_names",
                                "migration_status": "completed_accepts_replacement_fields_legacy_runtime_outputs_stopped",
                                "blocker": "",
                            },
                            {
                                "consumer": "formal_signal_contract_tests",
                                "current_read": "replacement_field_presence_assertions_with_legacy_compat",
                                "target_read": "replacement_field_presence_assertions",
                                "migration_status": "completed_accepts_replacement_fields_legacy_runtime_outputs_stopped",
                                "blocker": "",
                            },
                        ],
                        "switch_order": [
                            {
                                "phase": "behavior_consumers_first",
                                "consumers": [
                                    "position_sizing",
                                    "rebalance_scheduler",
                                ],
                                "why_first": (
                                    "these_consumers_turn_legacy_intent_into_behavior_source_and_can_change_money_flow"
                                ),
                            },
                            {
                                "phase": "diagnostics_and_human_readouts_second",
                                "consumers": [
                                    "profit_path_diagnostics",
                                    "trading_plan_brief_and_review_case_pack",
                                ],
                                "why_second": (
                                    "these_consumers_explain_compare_and_review_and_should_follow_after_behavior_readers"
                                ),
                            },
                            {
                                "phase": "contract_and_tests_last",
                                "consumers": [
                                    "TradingPlanArtifact_minimal_contract",
                                    "formal_signal_contract_tests",
                                ],
                                "why_last": (
                                    "these_contract_and_test_readers_should_confirm_the_same_change_after_all_behavior_and_readout_updates"
                                ),
                            },
                        ],
                        "milestone_checkpoints": [
                            {
                                "checkpoint": "behavior_checkpoint",
                                "covers": [
                                    "position_sizing",
                                    "rebalance_scheduler",
                                ],
                                "pass_when": (
                                    "behavior_consumers_read_replacement_fields_and_legacy_fields_still_retained_for_remaining_consumers"
                                ),
                                "status": "completed",
                                "evidence": [
                                    "config.trading_plan_generation.position_sizing.mode_requested=learning_intent_successor_v1",
                                    "config.trading_plan_generation.rebalance_scheduler.mode_requested=learning_intent_successor_v1",
                                    "unit_tests_cover_successor_target_urgency_and_legacy_field_stop",
                                ],
                            },
                            {
                                "checkpoint": "readout_checkpoint",
                                "covers": [
                                    "profit_path_diagnostics",
                                    "trading_plan_brief_and_review_case_pack",
                                ],
                                "pass_when": (
                                    "diagnostics_and_brief_read_replacement_source_marks_without_treating_legacy_fields_as_rl_truth"
                                ),
                                "status": "completed",
                                "evidence": [
                                    "profit_path_diagnostics_prefers_learning_intent_successor_candidate_outputs",
                                    "brief_top_picks_uses_local_intent_fields_and_compat_order_target_snapshot_source",
                                    "trading_plan_page_and_system_tools_show_learning_intent_behavior_source",
                                ],
                            },
                            {
                                "checkpoint": "contract_checkpoint",
                                "covers": [
                                    "TradingPlanArtifact_minimal_contract",
                                    "formal_signal_contract_tests",
                                ],
                                "pass_when": (
                                    "contract_and_tests_read_replacement_fields_and_old_field_presence_is_no_longer_required_for_same_change"
                                ),
                                "status": "completed",
                                "evidence": [
                                    "TradingPlanArtifact_minimal_contract_accepts_local_intended_target_position_before_position_sizing",
                                    "TradingPlanArtifact_minimal_contract_accepts_local_urgency_before_rebalance_scheduler",
                                    "formal_signal_contract_tests_keep_legacy_compatibility_without_requiring_old_names_for_successor_path",
                                ],
                            },
                        ],
                        "milestone_acceptance_card": {
                            "status": "runtime_output_stop_passed_history_readout_support_stopped",
                            "behavior_checkpoint_pass": (
                                "position_sizing_and_rebalance_scheduler_read_replacement_fields_without_orders_positions_or_training_surface_delta"
                            ),
                            "behavior_checkpoint_status": "passed",
                            "readout_checkpoint_pass": (
                                "profit_path_and_brief_review_read_replacement_source_marks_without_treating_legacy_fields_as_rl_truth"
                            ),
                            "readout_checkpoint_status": "passed",
                            "contract_checkpoint_pass": (
                                "artifact_contract_and_signal_tests_accept_replacement_fields_after_legacy_runtime_outputs_stopped"
                            ),
                            "contract_checkpoint_status": "passed",
                            "delete_or_rename_allowed_after_card": True,
                        },
                        "completed_migration_scope": [
                            "position_sizing_reads_local_intended_target_position_before_position_sizing",
                            "rebalance_scheduler_reads_local_urgency_before_rebalance_scheduler",
                            "profit_path_diagnostics_reads_successor_source_marks_without_rl_truth",
                            "brief_and_review_read_source_marks_without_rl_truth",
                            "TradingPlanArtifact_minimal_contract_accepts_replacement_fields",
                            "formal_signal_contract_tests_accept_replacement_fields_without_legacy_runtime_outputs",
                            "orders_positions_reward_observation_action_space_training_label_unchanged",
                        ],
                        "remaining_same_change_required": [
                            "remaining_external_history_only_readers_keep_fallback_no_runtime_output_required",
                        ],
                        "current_safe_action": (
                            "use_local_learning_intent_fields_mark_legacy_readout_unsupported"
                        ),
                    },
                },
                "required_to_complete_fix_jiaqiang_1_current_phase": False,
                "completion_standard": (
                    "successor_owner_handoff_applied_or_named_and_original_fields_kept_as_shared_contract_until_consumers_are_migrated"
                ),
                "why_not_required": [
                    "effective_scores_still_supports_runtime_candidate_context_fallback_team_default_and_review_consumers",
                    "ranked_symbols_still_supports_trace_fallback_empty_pool_guard_step_c_brief_and_review_consumers",
                    "deleting_shared_contract_fields_now_would_create_missing_required_signal_context",
                ],
                "safe_current_decision": "keep_effective_scores_and_ranked_symbols_as_shared_contract_fields",
                "released_deletion_scope": [
                    "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
                ],
                "rejected_deletion_scope": [
                    "effective_scores",
                    "ranked_symbols",
                    "target_position_action_hint_signal_action",
                    ],
                "runtime_output_stop_completed_scope": [
                    ],
                "future_delete_requires": [
                    "replacement_candidate_context_contract_for_effective_scores",
                    "replacement_trace_fallback_contract_for_ranked_symbols",
                    "all_formal_consumers_tests_and_docs_migrated_same_change",
                    "no_orders_positions_target_position_action_hint_reward_observation_action_space_training_label_delta",
                ],
                "must_not_read_as": [
                    "field_deletion_block_means_responsibility_migration_failed",
                    "shared_contract_keep_means_rl_still_owns_strength_or_candidate_order",
                ],
            },
            "decision_terms": [
                "rl_retains_output",
                "successor_takes_output",
                "shared_contract_keep",
                "readonly_trace_keep",
                "delete_or_stop_output",
            ],
            "rows": [
                {
                    "field_group": "selection_scores_raw",
                    "decision": "readonly_trace_keep",
                    "owner_now": "signal_trace_audit",
                    "field_retention": "signal_trace_retained_runtime_input_removed",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "runtime_input_is_already_slimmed_but_signal_trace_still_supports_audit",
                },
                {
                    "field_group": "confidence_raw_strength_effective_selection_score",
                    "decision": "successor_takes_output",
                    "owner_now": "effective_scores_rank_based_strength_supplier",
                    "field_retention": "existing_signal_field_names_retained",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "successor_supplies_strength_explanation_but_formal_consumers_still_read_existing_fields",
                },
                {
                    "field_group": "effective_scores",
                    "decision": "shared_contract_keep",
                    "owner_now": "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier",
                    "field_retention": "formal_runtime_candidate_context_and_fallback_retained_strength_owner_handoff_applied",
                    "field_deletion_required_for_current_phase": False,
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "strength_explanation_responsibility_is_handed_off_but_original_field_still_supports_runtime_candidate_context_fallback_team_default_and_review_consumers",
                },
                {
                    "field_group": "ranked_symbols",
                    "decision": "shared_contract_keep",
                    "owner_now": "deterministic_candidate_order_successor",
                    "field_retention": "formal_candidate_order_context_retained_zero_behavior_owner_handoff",
                    "field_deletion_required_for_current_phase": False,
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "candidate_order_owner_handoff_is_applied_when_ranked_symbols_successor_entry_is_enabled_but_original_context_field_is_still_retained",
                },
                {
                    "field_group": "trader_intended_target_position_urgency_trader_local_action_intent",
                    "decision": "successor_takes_output",
                    "owner_now": "learning_intent_independent_producer_shadow_v1_behavior_source",
                    "field_retention": "local_learning_intent_fields_primary_legacy_runtime_outputs_stopped",
                    "deletion_audit_status": "runtime_output_stop_completed_history_readout_support_stopped",
                    "formal_consumers_primary_read": [
                        "position_sizing",
                        "rebalance_scheduler",
                        "profit_path_diagnostics",
                        "trading_plan_brief_and_review_case_pack",
                        "TradingPlanArtifact_minimal_contract",
                        "formal_signal_contract_tests",
                    ],
                    "future_delete_requires": [
                        "replacement_learning_intent_contract_with_new_field_names",
                        "all_formal_consumers_tests_and_docs_migrated_same_change",
                        "no_orders_positions_reward_observation_action_space_training_label_delta",
                    ],
                    "delete_or_stop_output_allowed": True,
                    "behavior_change_allowed": True,
                    "reason": "position_sizing_and_rebalance_scheduler_use_local_learning_intent_fields_while_legacy_readout_support_is_stopped",
                },
                {
                    "field_group": "target_position_action_hint_signal_action",
                    "decision": "shared_contract_keep",
                    "owner_now": "shared_trading_signal_contract",
                    "field_retention": "stable_signal_contract_retained_for_position_sizing_order_builder_training_and_review",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "fields_are_not_rl_private_outputs_and_position_sizing_order_builder_training_review_consumers_depend_on_them",
                },
                {
                    "field_group": "held_keep_reduce_exit_add",
                    "decision": "successor_takes_output",
                    "owner_now": "h3_independent_override",
                    "field_retention": "shared_contract_keep_no_behavior_delta",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "h3_owns_held_main_decision_but_existing_held_action_fields_remain_the_formal_contract",
                },
                {
                    "field_group": "orders_positions_reward_observation_action_space_training_label",
                    "decision": "shared_contract_keep",
                    "owner_now": "out_of_current_rl_io_deletion_release_scope",
                    "field_retention": "protected_contract_retained",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "capital_behavior_and_training_contract_changes_are_not_part_of_this_workflow",
                },
            ],
            "delete_or_stop_output_rows": [],
            "human_read": (
                "当前没有字段进入删除/停输；已接手职责的字段也要说明旧字段是否仍是正式契约，"
                "避免把“RL 不再负责”误读成“字段可以消失”。"
            ),
        },
        "mainline_io_reduction_closure": {
            "status": "closed_current_round_one_runtime_input_slimmed_no_output_stop_released",
            "already_landed_reductions": [
                "selection_scores_raw_removed_from_rl_runtime_input_signal_trace_preserved",
                "portfolio_context_guard_blocks_downstream_terminal_like_feedback",
                "owned_symbol_positions_live_state_keeps_position_basics_only",
                "effective_scores_rank_based_takes_strength_explanation_owner",
                "ranked_symbols_candidate_order_owner_handoff_zero_behavior_guarded",
                "h3_takes_held_main_decision_owner_no_behavior_delta",
            ],
            "current_delete_or_stop_release": {
                "completed_output_stops_or_deletions": [],
                "approved_next_delete_or_stop_candidates": [],
                "reason": "formal_consumers_and_successor_contracts_are_not_complete_for_any_additional_output_stop",
            },
            "stop_rechecking_field_groups_until_new_contract_is_requested": [
                "effective_scores",
                "ranked_symbols",
                "confidence_raw_strength_effective_selection_score",
                "target_position_action_hint_signal_action",
                "trader_intended_target_position_urgency_trader_local_action_intent",
                "held_keep_reduce_exit_add",
            ],
            "must_not_feed_back_to_rl": [
                "posterior_or_position_sizing_final_outputs",
                "team_gate_final_decisions",
                "orders",
                "positions",
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
            ],
            "next_valid_work": [
                "new_replacement_candidate_context_contract_for_effective_scores",
                "new_replacement_trace_fallback_contract_for_ranked_symbols",
                "module_specific_learning_intent_successor_contract_for_rl_local_intent",
                "separate_money_behavior_acceptance_if_user_wants_capital_release",
            ],
            "must_not_read_as": [
                "rl_mainline_io_deletion_done",
                "rl_outputs_can_stop_now",
                "profit_gate_blocked_responsibility_transfer",
                "h3_or_ranked_symbols_or_strength_owner_handoff_allows_field_deletion",
            ],
            "human_read": (
                "本轮已经让 RL 少吃一项输入，并把强弱解释、候选顺序、held 主裁决等职责 owner "
                "接出去；但输出侧没有字段获得删除或停输许可。后续除非先建立新接班契约并同轮迁移消费者，"
                "否则停止反复审同一批字段。"
            ),
        },
        "core_rl_retained_output_review": {
            "status": "successor_takes_behavior_source_local_fields_primary_legacy_readout_unsupported",
            "fields": list(local_learning_intent_outputs),
            "legacy_fields": list(legacy_learning_intent_unsupported_fields),
            "decision": "successor_takes_behavior_source_use_local_fields_stop_legacy_fallback",
            "reason": "learning_intent_successor_now_supplies_position_sizing_target_rebalance_urgency_and_local_action_intent_behavior_source",
            "successor_owner_available_now": True,
            "successor_owner": "learning_intent_independent_producer_shadow_v1",
            "owner_now": "learning_intent_successor_for_behavior_source_local_fields_primary",
            "legacy_field_policy": "history_fixture_external_reader_readout_unsupported_not_rl_behavior_owner",
            "learning_intent_successor_contract_review": {
                "status": "released_behavior_source_successor_local_fields_primary_legacy_readout_unsupported",
                "field_group": "trader_intended_target_position_urgency_trader_local_action_intent",
                "current_owner": "learning_intent_independent_producer_shadow_v1",
                "current_field_role": "local_learning_intent_before_downstream_final_decision",
                "primary_fields": list(local_learning_intent_outputs),
                "legacy_fields": list(legacy_learning_intent_unsupported_fields),
                "successor_contract_available_now": True,
                "candidate_successors_rejected_as_replacements": [
                    "position_sizing_final_target_position",
                    "policy_entry_score",
                    "h3_final_held_decision",
                    "team_gate_final_weight_or_seat_budget",
                    "orders_or_positions",
                ],
                "why_rejected": (
                    "downstream_final_decisions_are_execution_or_coordination_outputs_not_rl_local_learning_intent"
                ),
                "formal_consumers_requiring_local_fields": [
                    "position_sizing",
                    "rebalance_scheduler",
                    "policy_entry_context",
                    "held_action_evidence",
                    "learned_fields_team_summary",
                    "held_action_shadow_training_samples",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "legacy_field_consumers_readout_unsupported": [
                    "historical_plan_files_without_local_learning_intent_fields",
                    "cached_plan_snapshots_without_local_learning_intent_fields",
                    "older_fixtures_without_local_learning_intent_fields",
                    "external_or_manual_readers_must_migrate_to_local_fields",
                ],
                "delete_or_stop_allowed_now": False,
                "rename_allowed_now": False,
                "new_field_added": True,
                "why_no_new_field_now": (
                    "not_applicable_local_learning_intent_fields_are_current_primary_contract"
                ),
                "feasibility_pre_review": {
                    "status": "successor_contract_released_for_behavior_source",
                    "decision": "use_learning_intent_successor_for_position_sizing_and_rebalance_scheduler_behavior_source",
                    "candidate_contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                    "candidate_contract_status": "candidate_contract_not_released",
                    "recommended_minimal_candidate_owner": "rebalance_scheduler_intent_adapter_candidate_only",
                    "why_this_candidate_is_minimal": (
                        "rebalance_scheduler_now_consumes_local_urgency_and_legacy_readouts_are_unsupported"
                    ),
                    "not_valid_successors_now": [
                        "position_sizing_final_target_position",
                        "policy_entry_score",
                        "h3_final_held_decision",
                        "team_gate_final_weight_or_seat_budget",
                        "orders_or_positions",
                    ],
                    "minimum_contract_before_release": [
                        "producer_emits_pre_downstream_local_intent_fields",
                        "field_semantics_match_local_learning_intent_before_downstream_final_decisions",
                        "position_sizing_rebalance_scheduler_policy_entry_held_training_review_consumers_migrated_same_change",
                        "fixture_or_plan_diff_keeps_orders_positions_target_position_action_hint_unchanged_unless_separately_signed_out",
                        "reward_observation_action_space_training_label_unchanged",
                    ],
                    "consumer_migration_plan": {
                        "position_sizing": {
                            "release_required_read": "local_intended_target_position_before_position_sizing",
                            "must_not_read_from": [
                                "position_sizing_final_target_position",
                                "scheduled_target_today",
                                "orders_or_positions",
                            ],
                            "migration_action_before_release": "replace_raw_intent_source_only_keep_final_target_behavior_separately_signed_out",
                        },
                        "rebalance_scheduler": {
                            "release_required_read": "local_intended_target_position_and_local_urgency_before_scheduler",
                            "must_not_read_from": [
                                "scheduled_target_today",
                                "desired_delta_position",
                                "orders_or_positions",
                            ],
                            "migration_action_before_release": "replace_learning_intent_source_only_keep_scheduled_target_behavior_separately_signed_out",
                        },
                        "policy_entry_context": {
                            "release_required_read": "local_action_intent_before_policy_entry_context",
                            "must_not_read_from": [
                                "policy_entry_score",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "migration_action_before_release": "record_candidate_intent_context_without_using_policy_score_as_replacement",
                        },
                        "held_action_evidence": {
                            "release_required_read": "local_action_intent_before_h3_final_held_decision",
                            "must_not_read_from": [
                                "h3_final_held_decision",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "migration_action_before_release": "replace_held_context_source_only_keep_h3_final_decision_downstream",
                        },
                        "learned_fields_team_summary": {
                            "release_required_read": "counts_candidate_learning_intent_fields_without_changing_team_weights",
                            "must_not_read_from": [
                                "formal_team_weight",
                                "orders_or_positions",
                            ],
                            "migration_action_before_release": "update_readonly_counts_only_no_team_gate_weight_change",
                        },
                        "held_action_shadow_training_samples": {
                            "release_required_read": "candidate_learning_intent_fields_as_context_with_same_labels",
                            "must_not_read_from": [
                                "h3_final_held_decision",
                                "orders_or_positions",
                                "scheduled_target_today",
                            ],
                            "migration_action_before_release": (
                                "replace_context_source_only_reward_observation_action_space_training_label_unchanged"
                            ),
                        },
                        "trading_plan_brief_and_review_case_pack": {
                            "release_required_read": "local_intent_vs_downstream_final_decisions_for_review",
                            "must_not_read_from": [
                                "orders_or_positions",
                                "position_sizing_final_target_position",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "migration_action_before_release": "rename_review_source_only_keep_old_fields_until_all_formal_consumers_migrated",
                        },
                    },
                    "readonly_candidate_sample_precheck": {
                        "status": "formal_signal_and_diagnostics_readonly_trace_attached_not_released",
                        "builder": "build_rebalance_scheduler_intent_adapter_candidate_readonly_sample",
                        "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                        "formal_signal_trace_field": "learning_intent_successor_candidate_readonly_sample",
                        "diagnostics_trace_field": "learning_intent_successor_candidate_readonly_trace",
                        "readonly_consumers_attached": [
                            "position_sizing",
                            "rebalance_scheduler",
                            "held_action_shadow_training_samples",
                            "trading_plan_brief_and_review_case_pack",
                        ],
                        "readonly_consumer_attachment_closure": {
                            "status": "current_scope_readonly_consumers_attached_not_released",
                            "attached_consumer_count": 4,
                            "current_scope_complete": True,
                            "successor_released": False,
                            "old_rl_intent_fields_still_required": False,
                            "behavior_change_allowed": False,
                            "reward_observation_action_space_training_label_changed": False,
                            "next_action": "stop_expanding_readonly_consumers_then_review_named_successor_release_separately_if_requested",
                        },
                        "candidate_outputs": [
                            "local_intended_target_position_before_position_sizing",
                            "local_urgency_before_rebalance_scheduler",
                            "local_action_intent_before_h3_team_gate_orders",
                        ],
                        "allowed_source_fields": [
                            "local_intended_target_position_before_position_sizing",
                            "local_urgency_before_rebalance_scheduler",
                            "local_action_intent_before_h3_team_gate_orders",
                            "action_hint",
                        ],
                        "forbidden_sources": [
                            "position_sizing_final_target_position",
                            "policy_entry_score",
                            "h3_final_held_decision",
                            "team_gate_final_weight_or_seat_budget",
                            "orders_or_positions",
                            "scheduled_target_today",
                            "desired_delta_position",
                        ],
                        "release_allowed_now": False,
                        "safe_action_now": "use_local_learning_intent_fields_mark_legacy_readout_unsupported",
                    },
                    "named_successor_release_review": {
                        "status": "released_behavior_source_successor_local_fields_primary_legacy_fields_unsupported",
                        "named_candidate_owner": "learning_intent_independent_producer_shadow_v1",
                        "candidate_owner_type": "independent_producer_behavior_source_successor",
                        "independent_producer_gap_review": {
                            "status": "independent_producer_available_behavior_source_released",
                            "candidate_is_independent_producer": True,
                            "current_candidate_source": "pre_rl_prediction_context_without_current_rl_intent_fields",
                            "release_decision": "release_behavior_source_for_position_sizing_and_rebalance_scheduler_use_local_fields_stop_legacy_fallback",
                            "minimum_to_unblock": [],
                            "released_consumers": [
                                "position_sizing.learning_intent_successor_v1",
                                "rebalance_scheduler.learning_intent_successor_v1",
                                "reward_observation_action_space_training_label_unchanged",
                            ],
                        },
                        "minimal_independent_producer_source_plan": {
                            "status": "behavior_source_successor_released_for_position_sizing_and_rebalance_scheduler",
                            "recommended_source": "canonical_prediction_adapter_learning_fields_hook_v2_shadow_only",
                            "source_role": "pre_downstream_local_intent_producer_before_position_sizing_rebalance_h3_team_gate_orders",
                            "allowed_inputs": [
                                "training_manifest_path",
                                "training_run_id",
                                "technical_feature_snapshot",
                                "sector_feature_snapshot",
                                "portfolio_context_seat_state_snapshot_readonly",
                                "pre_rl_prediction_context",
                            ],
                            "forbidden_inputs": [
                                "trader_intended_target_position",
                                "urgency",
                                "trader_local_action_intent",
                                "position_sizing_final_target_position",
                                "policy_entry_score",
                                "scheduled_target_today",
                                "desired_delta_position",
                                "orders",
                                "positions",
                                "h3_final_held_decision",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "candidate_outputs": [
                                "local_intended_target_position_before_position_sizing",
                                "local_urgency_before_rebalance_scheduler",
                                "local_action_intent_before_h3_team_gate_orders",
                            ],
                            "first_consumer_scope": (
                                "diagnostics_only_position_sizing_rebalance_scheduler_training_policy_and_review_before_any_behavior_use"
                            ),
                            "shadow_sample_builder": "build_learning_intent_independent_producer_shadow_sample",
                            "readonly_consumers_attached": [
                                "position_sizing",
                                "rebalance_scheduler",
                                "held_action_shadow_training_samples",
                                "policy_entry_context_summary_only",
                                "learned_fields_team_summary_summary_only",
                                "trading_plan_brief_and_review_case_pack",
                            ],
                            "readonly_consumer_attachment_closure": {
                                "status": "shadow_diagnostics_successor_released_current_scope_behavior_not_released",
                                "attached_consumer_count": 6,
                                "current_scope_complete": True,
                                "summary_only_consumers": [
                                    "policy_entry_context_summary_only",
                                    "learned_fields_team_summary_summary_only",
                                    "trading_plan_brief_and_review_case_pack",
                                ],
                                "used_for_behavior": True,
                                "successor_released": True,
                                "release_scope": "behavior_source_for_position_sizing_and_rebalance_scheduler_old_field_names_retained",
                                "old_rl_intent_fields_still_required": False,
                                "reward_observation_action_space_training_label_changed": False,
                            },
                            "release_allowed_now": True,
                            "release_scope": "behavior_source_for_position_sizing_and_rebalance_scheduler_old_field_names_retained",
                        },
                        "shadow_zero_behavior_evaluation": {
                            "status": "superseded_by_explicit_behavior_source_release_unit_scope",
                            "consumers_checked": [
                                "position_sizing",
                                "rebalance_scheduler",
                                "held_action_shadow_training_samples",
                                "policy_entry_context_summary_only",
                                "learned_fields_team_summary_summary_only",
                                "trading_plan_brief_and_review_case_pack",
                            ],
                            "protected_behavior_fields": [
                                "target_position",
                                "orders",
                                "positions",
                                "reward",
                                "observation",
                                "action_space",
                                "training_label",
                            ],
                            "successor_release_decision_after_shadow": (
                                "release_behavior_source_for_position_sizing_and_rebalance_scheduler"
                            ),
                            "why_not_released": [],
                        },
                        "behavior_release_admission_review": {
                            "status": "behavior_source_release_allowed_and_unit_signed_out",
                            "producer_requirement_status": "met_by_learning_intent_independent_producer_shadow_v1",
                            "producer_source": "pre_rl_prediction_context_without_current_rl_intent_fields",
                            "behavior_source_can_switch_now": True,
                            "old_rl_intent_fields_still_formal_behavior_source": False,
                            "fixture_diff_status": "explicit_unit_diff_signed_out_position_sizing_and_rebalance_scheduler",
                            "diff_interpretation": (
                                "independent_shadow_candidate_can_differ_from_current_rl_intent_so_behavior_switch_requires_explicit_diff_signout"
                            ),
                            "remaining_blockers": [],
                            "must_stay_unchanged": [
                                "target_position",
                                "orders",
                                "positions",
                                "reward",
                                "observation",
                                "action_space",
                                "training_label",
                            ],
                            "must_not_read_from": [
                                "position_sizing_final_target_position",
                                "policy_entry_score",
                                "scheduled_target_today",
                                "desired_delta_position",
                                "orders",
                                "positions",
                                "h3_final_held_decision",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "release_decision": (
                                "switch_behavior_source_for_position_sizing_and_rebalance_scheduler_keep_legacy_field_names"
                            ),
                            "safe_next_action": (
                                "keep_legacy_fields_for_compatibility_do_not_delete_or_rename"
                            ),
                        },
                        "release_decision": "release_behavior_source_successor_keep_legacy_field_names",
                        "why_blocked": None,
                        "specific_blockers": [],
                        "minimum_release_requirements": [
                            "independent_or_upstream_non_rl_producer_for_local_intent_fields",
                            "position_sizing_rebalance_scheduler_policy_entry_held_training_review_consumers_migrated_same_change",
                            "orders_positions_target_position_action_hint_unchanged_unless_separately_signed_out",
                            "reward_observation_action_space_training_label_unchanged",
                        ],
                        "default_safe_behavior": "use_explicit_learning_intent_successor_modes_keep_legacy_fields",
                        "successor_released": True,
                        "successor_release_scope": "behavior_source_for_position_sizing_and_rebalance_scheduler_old_field_names_retained",
                        "old_rl_intent_fields_still_required": False,
                        "behavior_change_allowed": True,
                        "reward_observation_action_space_training_label_changed": False,
                        "next_action": "keep_old_field_names_until_all_legacy_consumers_are_removed",
                    },
                    "safe_action_now": "do_not_delete_or_rename;record_stop_condition_only",
                    "stop_re_review_condition": (
                        "no_more_deletion_review_until_a_named_successor_contract_and_same_change_consumer_migration_patch_is_requested"
                    ),
                },
                "required_before_any_output_stop_or_rename": [
                    "learning_intent_successor_owner_named",
                    "producer_outputs_rl_local_intent_replacement_before_downstream_final_decision",
                    "position_sizing_rebalance_scheduler_policy_entry_training_review_consumers_migrated_in_same_change",
                    "downstream_final_decisions_do_not_feedback_to_rl_reward_observation_action_space_training_label",
                    "orders_positions_target_position_action_hint_behavior_delta_unchanged_or_separately_signed_out",
                ],
                "next_action": "keep_legacy_field_names_no_delete_or_rename_after_behavior_source_release",
            },
            "delete_or_stop_output_allowed_now": False,
            "rename_allowed_now": False,
            "field_retention_decision": "successor_takes_behavior_source_legacy_runtime_outputs_stopped",
            "consumers_still_need": [
                "position_sizing",
                "rebalance_scheduler",
                "policy_entry_context",
                "held_action_evidence",
                "formal_signal_contract_tests",
                "learned_fields_team_summary",
                "held_action_shadow_training_samples",
                "trading_plan_brief_and_review_case_pack",
            ],
            "specific_consequence_if_stopped_now": [
                "position_sizing_loses_legacy_field_name_compatibility_before_all_consumers_migrate",
                "rebalance_scheduler_legacy_reviews_cannot_compare_successor_urgency_to_old_field_name",
                "held_add_reduce_exit_routing_loses_learning_layer_target_context_trace",
                "review_and_training_samples_cannot_separate_successor_local_intent_from_downstream_final_decision",
            ],
            "forbid_replacement_by": [
                "position_sizing_final_target_position",
                "policy_entry_score",
                "h3_final_held_decision",
                "team_gate_final_weight_or_seat_budget",
                "orders_or_positions",
            ],
            "must_not_read_as": [
                "position_sizing_final_target_can_replace_trader_intended_target_position",
                "policy_entry_score_can_replace_urgency",
                "h3_or_team_gate_final_decision_can_replace_trader_local_action_intent",
                "downstream_final_decision_can_feedback_to_rl",
            ],
            "next_action": "keep_legacy_field_names_after_successor_release_until_all_formal_consumers_migrate",
            "only_future_release_path": (
                "consumer_migration_contract_then_delete_or_rename_legacy_learning_intent_fields_in_same_change"
            ),
        },
        "held_action_family_output_decision_review": {
            "status": "successor_takes_output_fields_retained_no_behavior_delta",
            "fields": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "decision": "successor_takes_output",
            "owner_before": "rl_or_existing_adapter_held_mainline",
            "owner_after": "h3_independent_override",
            "field_retention_decision": "shared_contract_keep",
            "retained_signal_fields": [
                "seat_action_mode",
                "held_reasoning_snapshot",
                "held_action_family_output_decision",
                "held_action_family_field_retention",
                "held_action_family_consumer_source",
                "held_action_family_consumer_action",
            ],
            "consumer_source": "h3_held_main_decision",
            "behavior_change_allowed": False,
            "delete_or_stop_output_allowed_now": False,
            "rename_allowed_now": False,
            "reason": "h3_owner_handoff_is_no_behavior_delta_and_formal_consumers_still_need_stable_held_action_contract",
            "formal_consumers_still_read": [
                "trading_plan_generation_signals",
                "order_builder_action_mapping",
                "seat_action_mode_counts",
                "held_reasoning_snapshot_evidence",
                "held_action_shadow_training_samples",
                "trading_plan_brief_and_review_case_pack",
                "formal_evidence_summary_and_policy_tests",
            ],
            "specific_consequence_if_stopped_now": [
                "signals_lose_explicit_held_keep_reduce_exit_add_action_family",
                "order_builder_can_misread_hold_reduce_exit_add_context",
                "held_action_counts_and_reasoning_snapshots_break",
                "training_and_review_cases_cannot_separate_h3_owner_handoff_from_behavior_delta",
            ],
            "forbidden_now": [
                "stop_held_keep_reduce_exit_add_outputs",
                "rename_held_action_family_fields",
                "change_target_position_action_hint_orders_positions",
                "feed_h3_final_decision_back_to_rl_reward_observation_action_space_training_label",
            ],
            "must_not_read_as": [
                "held_action_family_can_stop_now",
                "controlled_manual_h3_single_signal_release_allows_field_stop_now",
                "orders_positions_change_allowed",
                "rl_reward_or_observation_change_allowed",
            ],
            "next_action": "keep_fields_until_h3_behavior_delta_and_all_consumers_are_signed_out",
            "only_future_release_path": (
                "release_h3_behavior_delta_or_new_held_contract_then_update_all_formal_consumers_tests_and_docs_in_same_change"
            ),
        },
        "target_position_action_hint_shared_signal_contract_review": {
            "status": "shared_signal_contract_signed_out_not_rl_only_output",
            "fields": [
                "target_position",
                "action_hint",
                "signal_action",
                "local_intended_target_position_before_position_sizing",
            ],
            "decision": "shared_contract_keep_not_delete_or_stop",
            "target_position_current_role": "compat_signal_field_pre_sizing_not_final_capital_decision",
            "local_intended_target_position_role": "primary_learning_intent_successor_field_for_position_sizing",
            "action_hint_current_role": "runtime_row_hint_for_signal_action_mapping_not_final_order_decision",
            "signal_action_current_role": "stable_signal_action_mapped_from_runtime_action_hint",
            "field_retention_decision": "shared_contract_keep",
            "delete_or_stop_output_allowed_now": False,
            "successor_supplied_local_fields": [
                "local_intended_target_position_before_position_sizing",
                "local_action_intent_before_downstream_sizing_or_order_builder",
            ],
            "rl_retained_responsibility": [],
            "not_rl_responsibility": [
                "local_intent_for_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "final_capital_decision",
                "orders",
                "positions",
                "position_sizing_enforce_result",
                "h3_behavior_delta",
                "team_gate_final_weight_or_seat_budget",
            ],
            "formal_consumers_still_read": [
                "position_sizing",
                "order_builder",
                "team_default_fusion",
                "trading_plan_generation_signals",
                "trading_plan_brief_and_review_case_pack",
                "held_action_shadow_training_samples",
                "offline_eval_and_plan_diff_tests",
            ],
            "specific_consequence_if_stopped_now": [
                "order_builder_loses_target_position_for_order_delta",
                "position_sizing_cannot_compare_rl_intent_to_final_target",
                "training_samples_and_review_cases_lose_formal_action_context",
                "signal_action_mapping_can_break_for_buy_sell_hold_readouts",
            ],
            "delete_or_rename_allowed_now": False,
            "behavior_change_allowed": False,
            "reason": "formal_order_builder_position_sizing_and_evidence_consumers_depend_on_stable_signal_contract",
            "forbid_feedback_to_rl": [
                "position_sizing_final_target_position",
                "h3_final_held_decision",
                "team_gate_final_weight",
                "orders_or_positions",
            ],
            "must_not_read_as": [
                "target_position_is_rl_final_money_decision",
                "action_hint_can_be_deleted_as_rl_private_field",
                "downstream_final_decision_can_feedback_to_rl",
                "orders_positions_change_allowed",
            ],
            "next_action": "keep_shared_contract_until_order_position_behavior_contract_changes",
            "only_future_release_path": (
                "module_specific_order_position_behavior_contract_then_update_all_formal_consumers_in_same_change"
            ),
        },
        "strength_explanation_field_owner_review": {
            "status": "successor_takes_output_fields_retained",
            "fields": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
            ],
            "owner_before": "rl_default_post_processing_strength_explanation",
            "owner_after": "effective_scores_rank_based_strength_supplier",
            "signal_owner_fields": [
                "strength_explanation_owner",
                "strength_explanation_owner_status",
                "strength_explanation_source",
            ],
            "old_field_names_retained": True,
            "rename_or_stop_output_allowed_now": False,
            "reason": "formal_signal_consumers_still_read_existing_strength_fields",
            "decision": "successor_takes_output",
            "replacement_consumer_contract": {
                "status": "released_owner_source_contract_old_fields_retained",
                "contract_scope": "confidence_raw_strength_effective_selection_score_strength_explanation_only",
                "successor_owner": "effective_scores_rank_based_strength_supplier",
                "consumer_read_order": [
                    "strength_explanation_owner",
                    "strength_explanation_owner_status",
                    "strength_explanation_source",
                    "effective_scores_strength_consumer_source",
                    "effective_scores_strength_consumer_status",
                    "confidence",
                    "raw_strength",
                    "effective_selection_score",
                ],
                "behavior_backing_fields": [
                    "team_behavior_confidence",
                    "team_behavior_strength",
                ],
                "old_fields_still_required_by": [
                    "formal_signal_contract",
                    "signal_generation_export",
                    "team_default_behavior_backing_fields",
                    "policy_entry_and_review_tests",
                    "held_action_shadow_training_samples",
                    "position_sizing_confidence_fallback",
                    "rebalance_scheduler_policy_entry_fallback",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "rename_or_stop_release_allowed_now": False,
                "delete_or_stop_output_allowed_now": False,
                "next_release_requirement": (
                    "define_replacement_strength_value_contract_before_renaming_or_stopping_old_fields"
                ),
            },
            "consumer_readiness_review": {
                "status": "owner_source_contract_ready_old_strength_values_still_required",
                "review_scope": "formal_strength_explanation_consumers_only",
                "owner_source_contract_read_ready": [
                    "trader_rl_serving_signal_rows",
                    "signal_generation_export",
                    "formal_signal_contract",
                    "formal_evidence_summary",
                    "held_action_shadow_training_samples",
                    "position_sizing_confidence_fallback",
                    "rebalance_scheduler_policy_entry_fallback",
                    "policy_review_tests",
                ],
                "training_trace_contract_readiness": {
                    "consumer": "held_action_shadow_training_samples",
                    "status": "owner_source_contract_read_ready_old_strength_values_required",
                    "producer": "held_action_score_report_service.action_row",
                    "training_summary_trace": (
                        "held_action_shadow_training_service.sample_stats.strength_explanation_contract_readiness"
                    ),
                    "readable_owner_source_fields": [
                        "strength_explanation_owner",
                        "strength_explanation_owner_status",
                        "strength_explanation_source",
                        "effective_scores_strength_consumer_source",
                        "effective_scores_strength_consumer_status",
                    ],
                    "old_strength_values_still_required": True,
                    "feature_cols_or_labels_changed": False,
                    "behavior_change_allowed": False,
                    "rename_or_stop_allowed_now": False,
                },
                "governance_readout_contract_ready": [
                    "trading_plan_brief",
                    "review_case_pack",
                ],
                "behavior_backing_read_ready": [
                    "team_default_behavior_confidence_strength_fallback",
                    "team_signals_rank_based_behavior_guard",
                ],
                "still_reads_old_strength_fields": [],
                "old_strength_value_consumers_requiring_retention": [
                    "position_sizing_confidence_fallback",
                    "rebalance_scheduler_policy_entry_fallback",
                    "held_action_shadow_training_samples",
                ],
                "old_strength_value_replacement_contract_review": {
                    "status": "review_complete_no_replacement_value_contract_ready_keep_old_fields",
                    "scope": "numeric_strength_values_not_owner_source_metadata",
                    "reviewed_old_value_fields": [
                        "confidence",
                        "raw_strength",
                        "effective_selection_score",
                    ],
                    "current_numeric_value_contract": (
                        "stable_signal_values_consumed_by_formal_signal_export_position_sizing_rebalance_training_and_review"
                    ),
                    "available_metadata_not_numeric_replacement": [
                        "strength_explanation_owner",
                        "strength_explanation_owner_status",
                        "strength_explanation_source",
                        "effective_scores_strength_consumer_source",
                        "effective_scores_strength_consumer_status",
                    ],
                    "not_general_replacements": [
                        {
                            "candidate": "team_behavior_confidence",
                            "reason": "team_default_behavior_backing_only_not_formal_strength_value_contract",
                        },
                        {
                            "candidate": "team_behavior_strength",
                            "reason": "team_default_behavior_backing_only_not_formal_strength_value_contract",
                        },
                        {
                            "candidate": "effective_scores",
                            "reason": "runtime_candidate_context_and_fallback_source_not_output_value_contract",
                        },
                    ],
                    "delete_or_rename_allowed_now": False,
                    "old_fields_retention_decision": "shared_stable_signal_value_keep",
                    "behavior_change_allowed": False,
                    "required_before_any_stop_or_rename": [
                        "replacement_numeric_strength_value_contract_exists",
                        "all_formal_consumers_read_replacement_numeric_values",
                        "position_sizing_rebalance_training_review_tests_updated_in_same_change",
                        "orders_positions_target_position_action_hint_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                    ],
                    "next_action": (
                        "stop_strength_value_deletion_attempt_until_replacement_numeric_contract_is_requested"
                    ),
                },
                "formal_signal_contract_readiness": {
                    "status": "owner_source_contract_accepted_old_strength_fields_required",
                    "contract_read": (
                        "formal_signal_accepts_strength_explanation_owner_source_fields_as_owner_metadata"
                    ),
                    "old_field_requirement": (
                        "confidence_raw_strength_effective_selection_score_remain_stable_signal_values"
                    ),
                    "rename_or_stop_allowed_now": False,
                },
                "stop_or_rename_blockers": [
                    "position_sizing_and_rebalance_fallbacks_still_need_legacy_strength_values",
                    "held_action_shadow_training_samples_still_need_legacy_strength_values",
                ],
                "consumer_migration_completion": "owner_source_contract_ready_old_strength_values_still_required",
                "next_smallest_action": (
                    "define_replacement_strength_value_contract_before_any_old_field_stop_or_rename"
                ),
            },
            "behavior_change_allowed": False,
            "protected_fields_unchanged": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
                "seat_action_mode",
                "policy_entry_score",
                "signal_strength",
                "reward",
                "observation",
                "action_space",
                "training_label",
            ],
            "must_not_read_as": [
                "effective_scores_can_be_deleted",
                "ranked_symbols_can_be_deleted",
                "confidence_raw_strength_effective_selection_score_can_stop_now",
                "money_behavior_release",
                "rl_reward_or_observation_change_allowed",
            ],
            "next_action": "keep_old_field_names_and_require_all_strength_consumers_to_read_owner_source_contract_before_any_stop_or_rename",
        },
        "consumer_signout_review": {
            "status": "effective_scores_and_ranked_symbols_shared_contract_keep_no_deletion",
            "effective_scores": {
                "successor_producer": "effective_scores_rank_based_for_strength_explanation_only",
                "decision": "shared_contract_keep_not_delete_or_stop",
                "replacement_candidate_context_review": {
                    "status": "review_complete_no_replacement_candidate_context_ready_keep_shared_contract",
                    "field": "effective_scores",
                    "scope": "runtime_candidate_context_and_fallback_not_strength_explanation",
                    "current_field_role": (
                        "shared_candidate_score_context_for_rl_runtime_fallback_team_default_step_c_and_review"
                    ),
                    "already_replaced_scope": [
                        "strength_explanation_supply_for_confidence_raw_strength_effective_selection_score",
                    ],
                    "not_replaced_scope": [
                        "rl_runtime_candidate_context",
                        "runtime_candidate_score_fallback",
                        "team_default_behavior_backing",
                        "step_c_original_field_explanation",
                        "trading_plan_brief_and_review_case_pack_trace",
                    ],
                    "candidate_replacement_available_now": False,
                    "delete_or_stop_allowed_now": False,
                    "new_field_added": False,
                    "why_no_new_field_now": (
                        "existing_summary_can_record_boundary;new_candidate_context_field_would_add_schema_and_consumer_migration_cost"
                    ),
                    "required_before_any_runtime_input_deletion": [
                        "replacement_candidate_context_contract_named",
                        "producer_outputs_replacement_candidate_context_in_formal_runtime",
                        "rl_runtime_reads_replacement_candidate_context_without_order_position_delta",
                        "fallback_team_default_step_c_brief_review_consumers_migrated_in_same_change",
                        "orders_positions_target_position_action_hint_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                    ],
                    "consumer_migration_plan": {
                        "trader_rl_serving_runtime_input": {
                            "current_read": "effective_scores",
                            "required_replacement_read": "replacement_candidate_context_scores",
                            "must_not_read_from": [
                                "effective_scores_rank_based_strength_fields_only",
                                "team_behavior_confidence",
                                "team_behavior_strength",
                            ],
                            "migration_action_before_deletion": (
                                "replace_candidate_context_input_only_keep_order_position_behavior_unchanged"
                            ),
                        },
                        "runtime_candidate_score_fallback": {
                            "current_read": "effective_scores",
                            "required_replacement_read": "replacement_candidate_context_scores_with_same_symbol_coverage",
                            "must_not_read_from": [
                                "confidence",
                                "raw_strength",
                                "effective_selection_score",
                            ],
                            "migration_action_before_deletion": "prove_fallback_symbol_coverage_before_stopping_old_field",
                        },
                        "team_default_behavior_backing": {
                            "current_read": "effective_scores_and_team_behavior_confidence_strength",
                            "required_replacement_read": (
                                "team_behavior_confidence_strength_for_behavior_backing_and_replacement_context_for_candidate_scores"
                            ),
                            "must_not_read_from": [
                                "rank_based_strength_explanation_only",
                                "formal_team_weight",
                            ],
                            "migration_action_before_deletion": (
                                "keep_team_behavior_backing_separate_from_candidate_context_replacement"
                            ),
                        },
                        "step_c_system_review": {
                            "current_read": "effective_scores_original_field_decision",
                            "required_replacement_read": (
                                "replacement_candidate_context_decision_plus_closed_not_deletion_history"
                            ),
                            "must_not_read_from": [
                                "strength_explanation_owner_metadata_only",
                            ],
                            "migration_action_before_deletion": (
                                "preserve_audit_history_while_switching_current_candidate_context_read"
                            ),
                        },
                        "trading_plan_brief_and_review_case_pack": {
                            "current_read": "effective_scores_trace_and_retirement_status",
                            "required_replacement_read": (
                                "replacement_candidate_context_trace_and_old_field_retirement_status"
                            ),
                            "must_not_read_from": [
                                "orders",
                                "positions",
                                "policy_entry_score",
                            ],
                            "migration_action_before_deletion": (
                                "update_review_trace_same_change_without_using_downstream_final_decisions"
                            ),
                        },
                    },
                    "next_action": "keep_effective_scores_shared_contract_no_more_deletion_review_until_replacement_candidate_context_is_requested",
                },
                "migrated_consumers": [
                    "team_default_behavior_confidence_strength_fallback",
                    "formal_signal_strength_explanation_fields",
                    "manual_review_and_formal_evidence_summary",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "formal_consumers_still_to_migrate": [
                    "none_for_strength_explanation_current_phase",
                ],
                "formal_consumers_requiring_field_retention": [
                    "trader_rl_serving_runtime_input",
                    "runtime_candidate_context_and_fallback",
                    "team_default_behavior_backing_fields",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "deletion_allowed_now": False,
                "stop_or_rename_allowed_now": False,
            },
            "held_action_family": {
                "successor_owner": "h3_independent_override_owner_handoff_no_behavior_delta",
                "formal_consumers_still_to_migrate": [
                    "trading_plan_generation_signals",
                    "held_mainline_io_boundary_review",
                    "formal_evidence_summary",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "stop_or_rename_allowed_now": False,
            },
            "ranked_symbols": {
                "successor_owner": "deterministic_candidate_order_successor",
                "replacement_trace_fallback_contract_review": {
                    "status": "review_complete_no_replacement_trace_fallback_contract_ready_keep_shared_contract",
                    "field": "ranked_symbols",
                    "current_owner": "deterministic_candidate_order_successor",
                    "current_field_role": "shared_candidate_order_trace_fallback_empty_pool_guard_step_c_brief_review",
                    "already_replaced_scope": [
                        "candidate_order_owner_for_explicit_ranked_symbols_entry",
                    ],
                    "not_replaced_scope": [
                        "trace_and_original_runtime_input_count",
                        "candidate_order_fallback_and_empty_pool_guard",
                        "step_c_system_review",
                        "trading_plan_brief_and_review_case_pack",
                    ],
                    "replacement_trace_fallback_contract_available_now": False,
                    "delete_or_stop_allowed_now": False,
                    "new_field_added": False,
                    "why_no_new_field_now": (
                        "existing_summary_can_record_boundary;new_trace_fallback_field_would_add_schema_and_consumer_migration_cost"
                    ),
                    "required_before_any_field_deletion": [
                        "replacement_trace_fallback_contract_named",
                        "producer_outputs_replacement_trace_fallback_context",
                        "fallback_empty_pool_guard_step_c_brief_review_consumers_migrated_in_same_change",
                        "orders_positions_target_position_action_hint_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                    ],
                    "consumer_migration_plan": {
                        "trader_rl_serving_runtime_input": {
                            "current_read": "ranked_symbols",
                            "required_replacement_read": "replacement_ranked_symbols_trace_context",
                            "must_not_read_from": [
                                "deterministic_candidate_order_successor_only",
                                "effective_scores",
                                "selection_scores_raw",
                            ],
                            "migration_action_before_deletion": (
                                "replace_trace_input_only_keep_candidate_order_behavior_unchanged_or_separately_signed_out"
                            ),
                        },
                        "candidate_order_fallback_and_empty_pool_guard": {
                            "current_read": "ranked_symbols",
                            "required_replacement_read": "replacement_ranked_symbols_fallback_context_with_empty_pool_guard",
                            "must_not_read_from": [
                                "shadow_ranked_symbols_sample",
                                "effective_scores_then_selection_scores_raw_then_symbol_preview_only",
                            ],
                            "migration_action_before_deletion": (
                                "prove_fallback_and_empty_pool_guard_coverage_before_stopping_old_field"
                            ),
                        },
                        "trace_and_original_runtime_input_count": {
                            "current_read": "ranked_symbols_original_runtime_input_symbol_count",
                            "required_replacement_read": (
                                "replacement_ranked_symbols_trace_count_and_original_input_audit"
                            ),
                            "must_not_read_from": [
                                "ranked_symbols_runtime_input_symbol_count_after_replacement_only",
                            ],
                            "migration_action_before_deletion": (
                                "preserve_original_input_count_audit_until_old_field_retirement_is_complete"
                            ),
                        },
                        "step_c_system_review": {
                            "current_read": "ranked_symbols_original_field_and_owner_handoff_decision",
                            "required_replacement_read": (
                                "replacement_ranked_symbols_trace_fallback_decision_plus_owner_handoff_history"
                            ),
                            "must_not_read_from": [
                                "candidate_order_owner_metadata_only",
                            ],
                            "migration_action_before_deletion": (
                                "preserve_step_c_audit_history_while_switching_current_trace_read"
                            ),
                        },
                        "trading_plan_brief_and_review_case_pack": {
                            "current_read": "ranked_symbols_trace_fallback_and_retirement_status",
                            "required_replacement_read": (
                                "replacement_ranked_symbols_trace_fallback_and_old_field_retirement_status"
                            ),
                            "must_not_read_from": [
                                "orders",
                                "positions",
                                "target_position",
                                "policy_entry_score",
                            ],
                            "migration_action_before_deletion": (
                                "update_review_trace_same_change_without_using_downstream_final_decisions"
                            ),
                        },
                    },
                    "next_action": "keep_ranked_symbols_shared_contract_no_more_deletion_review_until_replacement_trace_fallback_contract_is_requested",
                },
                "formal_consumers_still_to_migrate": [
                    "none_for_owner_handoff_current_phase",
                ],
                "formal_consumers_requiring_field_retention": [
                    "candidate_order_fallback_and_empty_pool_guard",
                    "trace_and_original_runtime_input_count",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "deletion_allowed_now": False,
                "stop_or_rename_allowed_now": False,
                "decision": "shared_contract_keep_not_delete_or_stop",
            },
        },
        "ranked_symbols_candidate_order_owner_review": {
            "status": "formal_owner_handoff_applied_zero_behavior_guarded",
            "current_owner": "deterministic_candidate_order_successor",
            "owner_before": "rl_serving_formal_runtime_input",
            "candidate_successor_owner": "deterministic_shadow_order_effective_scores_then_selection_scores_raw_then_symbol",
            "owner_handoff_allowed_now": True,
            "owner_handoff_applied": True,
            "runtime_input_deletion_allowed_now": False,
            "reason": "successor_candidate_order_can_feed_rl_runtime_under_explicit_ranked_symbols_entry_but_original_field_deletion_still_needs_consumer_cleanup",
            "blocks_effective_scores_runtime_input_deletion": False,
            "allowed_now": [
                "use_deterministic_candidate_order_as_formal_rl_runtime_candidate_order_under_explicit_ranked_symbols_entry",
                "keep_original_ranked_symbols_context_for_trace_and_consumers",
                "record_owner_boundary_in_formal_summary",
            ],
            "forbidden_now": [
                "delete_or_empty_ranked_symbols_runtime_input",
                "use_shadow_order_to_change_orders_positions_target_position_action_hint",
                "change_reward_observation_action_space_training_label",
            ],
            "next_action": "fixture_diff_then_consumer_cleanup_before_any_ranked_symbols_field_deletion",
        },
        "ranked_symbols_candidate_order_successor_contract_review": {
            "status": "formal_successor_contract_released_zero_behavior_guarded",
            "field": "ranked_symbols",
            "current_owner": "deterministic_candidate_order_successor",
            "owner_before": "rl_serving_formal_runtime_input",
            "candidate_successor_owner": "deterministic_shadow_order_effective_scores_then_selection_scores_raw_then_symbol",
            "candidate_successor_contract_status": "released_for_explicit_ranked_symbols_entry",
            "formal_owner_handoff_allowed_now": True,
            "formal_owner_handoff_applied_now": True,
            "runtime_input_deletion_allowed_now": False,
            "blocks_effective_scores_runtime_input_deletion": False,
            "why_not_profit_gate": (
                "candidate_order_handoff_is_released_by_contract_and_zero_behavior_guard_not_by_profit_requirement"
            ),
            "released_contract_items": [
                "successor_owner_named_as_formal_candidate_order_owner",
                "trader_rl_serving_runtime_reads_successor_candidate_order_when_explicit_ranked_symbols_entry_is_enabled",
                "original_ranked_symbols_input_count_is_retained_for_trace",
                "orders_positions_target_position_action_hint_must_remain_unchanged_for_zero_behavior_handoff",
            ],
            "remaining_before_field_deletion": [
                "plan_or_fixture_diff_must_show_no_missing_required_signals",
                "replacement_trace_and_fallback_contract_must_exist_before_field_deletion",
            ],
            "formal_consumers_requiring_field_retention_before_deletion": [
                "candidate_order_fallback_and_empty_pool_guard",
                "step_c_system_review",
                "trading_plan_brief_and_review_case_pack",
            ],
            "allowed_now": [
                "use_successor_candidate_order_for_rl_runtime_under_explicit_ranked_symbols_entry",
                "keep_ranked_symbols_field_for_trace_and_remaining_consumers",
                "run_fixture_diff_for_zero_behavior_confirmation",
            ],
            "forbidden_now": [
                "delete_or_empty_ranked_symbols_runtime_input",
                "use_candidate_order_handoff_to_change_orders_positions_target_position_action_hint",
                "change_reward_observation_action_space_training_label",
            ],
            "next_smallest_actual_handoff_step": "keep_shared_contract_field_no_more_owner_handoff_work",
            "stop_condition": (
                "do_not_expand_ranked_symbols_review_again_without_replacement_trace_contract_or_formal_behavior_delta_request"
            ),
            "human_read": (
                "ranked_symbols 候选顺序 owner 已能在显式入口下由 deterministic successor 接手；"
                "但字段本身还不能删除，仍要保留给留痕和剩余消费者。"
            ),
        },
        "same_change_consumer_migration_plan": {
            "status": "effective_scores_strength_consumer_read_applied_held_action_family_consumer_read_applied_no_delete_or_rename",
            "scope": "effective_scores_and_held_action_family_only",
            "effective_scores": {
                "migration_decision": "strength_consumer_read_migrated_no_runtime_input_deletion",
                "successor_read_source": "effective_scores_rank_based_strength_fields_only",
                "replacement_consumer_contract_status": "released_owner_source_contract_old_fields_retained",
                "replacement_consumer_contract_ref": (
                    "rl_mainline_io_deletion_independent_workflow.strength_explanation_field_owner_review.replacement_consumer_contract"
                ),
                "applied_consumer_fields": [
                    "effective_scores_strength_consumer_source",
                    "effective_scores_strength_consumer_status",
                    "effective_selection_score_source",
                    "strength_explanation_owner",
                    "strength_explanation_owner_status",
                    "strength_explanation_source",
                    "team_behavior_confidence",
                    "team_behavior_strength",
                ],
                "consumers_to_update_in_same_change": [
                    {
                        "consumer": "trader_rl_serving_runtime_input",
                        "current_read": "effective_scores",
                        "target_read": "keep_original_effective_scores_as_shared_candidate_context_until_replacement_context_contract_exists",
                        "delete_after_update": False,
                        "reason": "rank_based_source_covers_strength_explanation_not_full_runtime_candidate_context",
                    },
                    {
                        "consumer": "team_default_behavior_confidence_strength_fallback",
                        "current_read": "effective_scores",
                        "target_read": "team_behavior_confidence_team_behavior_strength_from_rank_based_wiring",
                        "delete_after_update": False,
                        "reason": "team_default_fallback_still_needs_explicit_strength_source",
                    },
                    {
                        "consumer": "step_c_system_review",
                        "current_read": "effective_scores",
                        "target_read": "effective_scores_rank_based_review_result_plus_closed_not_deletion_record",
                        "delete_after_update": False,
                        "reason": "historical_review_must_still_explain_original_field_decision",
                    },
                    {
                        "consumer": "formal_evidence_summary_and_brief_review_case_pack",
                        "current_read": "effective_scores",
                        "target_read": "strength_supplier_status_and_original_field_retirement_status",
                        "delete_after_update": False,
                        "reason": "human_readout_must_keep_why_original_field_was_not_deleted_until_actual_cutover",
                    },
                ],
                "current_blockers": [
                    "ranked_symbols_field_still_required_for_trace_and_remaining_consumers",
                    "step_c_system_review_still_explains_original_field_decision",
                ],
            },
            "held_action_family": {
                "migration_decision": "successor_takes_output_fields_retained_no_stop_or_rename",
                "successor_read_source": "held_main_decision_owner_h3_independent_override_and_h3_held_main_decision",
                "applied_consumer_fields": [
                    "held_action_family_output_decision",
                    "held_action_family_field_retention",
                    "held_action_family_consumer_source",
                    "held_action_family_consumer_action",
                ],
                "consumers_to_update_in_same_change": [
                    {
                        "consumer": "trading_plan_generation_signals",
                        "current_read": "seat_action_mode_or_held_action_family_fields",
                        "target_read": "held_action_family_consumer_action_from_h3_held_main_decision_with_existing_seat_action_mode_unchanged",
                        "stop_after_update": False,
                        "reason": "consumer_read_is_migrated_but_no_behavior_delta_keeps_plan_shape",
                    },
                    {
                        "consumer": "formal_evidence_summary",
                        "current_read": "held_keep_reduce_exit_add_compat_fields",
                        "target_read": "held_main_decision_owner_and_h3_owner_handoff_status",
                        "stop_after_update": False,
                        "reason": "summary_must_show_owner_handoff_without_claiming_behavior_release",
                    },
                    {
                        "consumer": "trading_plan_brief_and_review_case_pack",
                        "current_read": "seat_action_mode_counts_and_held_reasoning_snapshot",
                        "target_read": "h3_owner_status_plus_existing_held_action_counts",
                        "stop_after_update": False,
                        "reason": "brief_still_needs_action_counts_for_review",
                    },
                    {
                        "consumer": "trading_plan_generation_evidence_tests",
                        "current_read": "held_keep_reduce_exit_add_and_seat_action_mode_counts",
                        "target_read": "h3_owner_handoff_fields_plus_unchanged_seat_action_mode_counts",
                        "stop_after_update": False,
                        "reason": "tests_protect_no_behavior_delta_and_missing_field_risk",
                    },
                ],
                "current_blockers": [
                    "h3_behavior_delta_not_released",
                    "orders_positions_target_position_action_hint_must_stay_unchanged",
                    "stop_or_rename_not_requested_after_consumer_read_migration",
                ],
            },
            "same_change_execution_requirements": [
                "update_successor_producer_output_names_or_owner_fields",
                "update_all_consumers_in_same_patch",
                "update_tests_in_same_patch",
                "update_fix_jiaqiang_record_in_same_patch",
                "run_docker_summary_and_relevant_signal_tests",
            ],
                "deletion_or_rename_allowed_after_this_plan": False,
            "next_action": "keep_effective_scores_and_ranked_symbols_until_replacement_candidate_context_trace_and_fallback_contract_exists",
            "must_not_read_as": [
                "effective_scores_can_be_deleted_now",
                "held_action_family_can_stop_now",
                "ranked_symbols_can_be_deleted_now",
                "controlled_manual_h3_single_signal_release_allows_field_stop_now",
            ],
        },
        "successor_owned_output_stop_candidate_review": {
            "status": "review_complete_no_stop_candidate_released",
            "scope": "successor_owned_outputs_only",
            "reviewed_field_groups": [
                "effective_scores",
                "confidence_raw_strength_effective_selection_score",
                "ranked_symbols",
                "held_keep_reduce_exit_add",
            ],
            "result": "no_current_delete_or_stop_output_candidate",
            "strength_explanation_fields": {
                "decision": "successor_takes_output_but_keep_existing_fields",
                "owner_now": "effective_scores_rank_based_strength_supplier",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "formal_signal_contract",
                    "signal_generation_export",
                    "team_default_behavior_backing_fields",
                    "policy_entry_and_review_tests",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "signals_lose_strength_explanation_fields",
                    "export_and_review_readouts_lose_confidence_context",
                    "tests_or_downstream_policy_entry_expectations_break",
                ],
                "only_future_release_path": (
                    "introduce_replacement_consumer_contract_and_update_all_formal_consumers_in_same_change"
                ),
            },
            "effective_scores_field": {
                "decision": "strength_owner_handoff_applied_but_keep_existing_shared_contract_field",
                "owner_now": "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "trader_rl_serving_runtime_input",
                    "runtime_candidate_context_and_fallback",
                    "team_default_behavior_backing_fields",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "rl_runtime_loses_original_candidate_score_context",
                    "fallback_and_team_default_behavior_backing_fields_break",
                    "step_c_and_review_readouts_lose_original_field_retention_evidence",
                ],
                "only_future_release_path": (
                    "introduce_replacement_candidate_context_and_fallback_contract_then_update_all_formal_consumers_in_same_change"
                ),
            },
            "ranked_symbols_field": {
                "decision": "successor_takes_candidate_order_owner_but_keep_existing_field",
                "owner_now": "deterministic_candidate_order_successor",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "candidate_order_fallback_and_empty_pool_guard",
                    "trace_and_original_runtime_input_count",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "fallback_and_empty_pool_guard_lose_original_candidate_context",
                    "step_c_and_review_readouts_lose_field_retention_evidence",
                    "effective_scores_runtime_context_deletion_can_be_misread_as_released",
                ],
                "only_future_release_path": (
                    "introduce_replacement_trace_and_fallback_contract_then_update_all_formal_consumers_in_same_change"
                ),
            },
            "held_action_family_fields": {
                "decision": "successor_takes_output_but_keep_existing_held_contract",
                "owner_now": "h3_independent_override",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "trading_plan_generation_signals",
                    "order_builder_action_mapping",
                    "seat_action_mode_counts",
                    "held_reasoning_snapshot_evidence",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "held_action_counts_and_reasoning_snapshots_break",
                    "order_builder_can_misread_hold_reduce_exit_add_context",
                    "h3_owner_handoff_no_behavior_delta_can_be_misread_as_behavior_release",
                ],
                "only_future_release_path": (
                    "release_h3_behavior_delta_or_new_held_contract_then_update_all_formal_consumers_in_same_change"
                ),
            },
            "why_this_is_not_stalling": (
                "this_review_closes_the_successor_owned_stop_candidate_check_and_prevents_repeating_delete_questions"
            ),
            "next_action": "do_not_recheck_these_stop_candidates_until_replacement_consumer_contract_or_h3_behavior_delta_is_requested",
            "must_not_read_as": [
                "rl_responsibility_handoff_failed",
                "successor_owner_not_applied",
                "profit_gate_blocked_responsibility_transfer",
                "need_more_readboards_before_continuing_other_rl_migration_work",
            ],
        },
        "required_before_any_actual_deletion": [
            "successor_module_producer_declared",
            "all_formal_consumers_signed_out_or_migrated",
            "same_change_tests_and_docs_updated",
            "plan_or_fixture_diff_confirms_no_missing_required_fields",
            "orders_positions_target_position_action_hint_unchanged",
            "reward_observation_action_space_training_label_unchanged",
        ],
        "current_safe_action": "no_additional_field_deletion_pick_one_replacement_contract_if_continuing",
        "next_recommended_workstream": "choose_one_field_group_for_replacement_consumer_contract_before_any_stop_or_rename",
        "after_this_workstream": "formal_capital_behavior_release_workstream_can_start_only_after_io_gap_risk_is_closed_or_explicitly_accepted",
        "must_not_read_as": [
            "rl_outputs_can_stop_now",
            "effective_scores_can_be_deleted_now",
            "ranked_symbols_can_be_deleted_now",
            "h3_can_change_held_behavior_now",
            "orders_positions_can_change_now",
        ],
        "human_read": (
            "进入 RL 主线 I/O 删除独立工作流，但本轮只是准入和缺口防护；"
            "项目未上线，所以不设计长期兼容期；但也不能先让 RL 停止输出，再让消费者去猜新字段在哪里。"
        ),
    }
    return {
        "status": "ready_for_next_readonly_review",
        "summary_scope": "layers_1_2_3_4_5_progress_and_next_focus_only",
        "current_rl_migration_state_by_category": dict(current_rl_migration_state_by_category),
        "layer_1_selector_handoff": {
            "status": str(layer1.get("status") or ""),
            "claim": "selector_quality_and_strength_explanation_readonly_handoff",
            "formal_money_or_registry_change_allowed": False,
            "rl_io_audit_status": str(layer1_rl_io_audit.get("status") or ""),
            "field_closure_review": dict(layer1_field_closure_review),
            "effective_rl_io_boundary": {
                "status": "selector_handoff_applied_selection_scores_raw_removed_strength_fields_retained_no_behavior_delta",
                "transferred_responsibilities": list(layer1_rl_io_audit.get("transferred_responsibilities") or []),
                "runtime_inputs_removed": ["selection_scores_raw"],
                "runtime_inputs_retained": list(layer1_runtime_inputs_retained),
                "strength_fields_retained_for_compat": [
                    "confidence",
                    "raw_strength",
                    "effective_selection_score",
                ],
                "formal_behavior_change_allowed": bool(
                    layer1_field_closure_review.get("formal_behavior_change_allowed")
                ),
                "must_not_read_as": [
                    "effective_scores_can_be_deleted",
                    "ranked_symbols_can_be_deleted",
                    "selector_can_change_target_position_orders_or_positions",
                    "selector_output_can_be_rl_training_label",
                ],
            },
        },
        "layer_2_style_held_handoff": {
            "status": str(layer2.get("status") or ""),
            "claim": (
                "style_fit_h2_same_direction_assist_plus_h3_held_main_decision_owner_handoff_no_behavior_delta"
                if h3_owner_handoff_applied
                else "style_fit_and_h2_same_direction_assist_readonly_or_same_direction_only"
            ),
            "h2_auto_apply_enabled": bool(layer2.get("h2_auto_apply_enabled")),
            "h3_independent_override_allowed": bool(layer2.get("h3_independent_override_allowed")),
            "rl_io_audit_status": str(layer2_rl_io_audit.get("status") or ""),
            "held_mainline_io_boundary_status": (
                "h3_owner_handoff_applied_h2_assist_still_no_behavior_delta"
                if h3_owner_handoff_applied
                else str(layer2_held_io_boundary.get("status") or "")
            ),
            "h3_formal_owner_handoff": dict(h3_owner_handoff),
        },
        "layer_3_posterior_handoff": {
            "status": (
                "readonly_posterior_handoff_complete_enforce_split"
                if layer3_complete
                else "posterior_readonly_handoff_needs_evidence"
            ),
            "posterior_step_c_review_ready": bool(layer3.get("posterior_step_c_review_ready")),
            "formal_position_sizing_enforce_allowed": formal_position_sizing_enforce_allowed,
            "ready_for_governed_enforce": bool(layer3.get("ready_for_governed_enforce")),
            "posterior_feedback_guard_review": dict(layer3_posterior_feedback_guard),
            "effective_rl_io_boundary": {
                "status": "posterior_handoff_applied_downstream_only_no_rl_feedback_no_runtime_input_reduction",
                "already_handed_off": list(layer3_posterior_feedback_guard.get("already_handed_off") or []),
                "downstream_only_fields": list(layer3_downstream_only_fields),
                "rl_inputs_removed_by_layer_3": list(
                    layer3_posterior_feedback_guard.get("rl_inputs_removed_by_layer_3") or []
                ),
                "rl_inputs_retained_after_review": list(
                    layer3_posterior_feedback_guard.get("rl_inputs_retained_after_review") or []
                ),
                "forbidden_feedback_to_rl": list(layer3_forbidden_feedback_to_rl),
                "formal_position_sizing_enforce_allowed": formal_position_sizing_enforce_allowed,
                "ready_for_governed_enforce": bool(layer3.get("ready_for_governed_enforce")),
                "formal_behavior_change_allowed": bool(
                    layer3_posterior_feedback_guard.get("formal_behavior_change_allowed")
                ),
                "must_not_read_as": [
                    "posterior_outputs_can_become_rl_observation_reward_or_training_label",
                    "posterior_handoff_allows_rl_serving_input_deletion",
                    "ready_for_governed_enforce_means_unbounded_position_sizing_release",
                ],
            },
            "small_scope_order_position_pre_release_acceptance": {
                "status": "passed_unit_level_nonfuture_order_position_acceptance_not_full_money_release",
                "scope": "single_symbol_position_sizing_to_order_builder_path",
                "owner_module": "position_sizing",
                "consumer_module": "order_builder",
                "evidence_type": "unit_regression_with_nonfuture_policy_calibration_posterior",
                "verification_test": (
                    "tests/unit/zservices/test_trading_plan_order_builder.py::"
                    "test_order_builder_accepts_bayes_kelly_sized_signal_with_nonfuture_evidence"
                ),
                "nonfuture_evidence_required": True,
                "as_of_date": "2026-03-02",
                "expected_mode_effective": "bayes_kelly",
                "expected_apply_mode_effective": "enforce",
                "accepted_deltas": [
                    "target_position",
                    "buy_order_quantity",
                    "buy_order_value",
                    "planned_position_shares",
                ],
                "manual_execution_precheck": {
                    "status": "default_auto_position_sizing_release_ready_with_manual_backup",
                    "max_symbols": 1,
                    "auto_submit_orders": True,
                    "user_confirmation_recorded": True,
                    "confirmation_scope": "documented_single_symbol_layer3_position_sizing_delta_only",
                    "baseline_target_position": 0.20,
                    "bayes_kelly_target_position": 0.21,
                    "incremental_target_position_delta": 0.01,
                    "baseline_planned_shares": 2200.0,
                    "bayes_kelly_planned_shares": 2300.0,
                    "incremental_buy_quantity_delta": 100,
                    "incremental_buy_value_delta": 1000.0,
                    "required_human_confirmation_before_money_action": [
                        "confirm_symbol_scope_single_symbol",
                        "confirm_incremental_buy_value_delta_is_acceptable",
                        "confirm_manual_backup_restore_available",
                        "confirm_no_team_gate_h3_or_rl_training_contract_change",
                    ],
                    "human_read": (
                        "第 3 层单票默认口径已是 auto + governed_enforce；Bayes-Kelly 相比 baseline 多买 100 股、"
                        "约 1000 元名义金额的差异已说清楚，证据不足时会自动退回 fail-safe。"
                    ),
                },
                "protected_rl_surfaces_unchanged": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "release_allowed_by_this_acceptance": "default_auto_layer3_position_sizing_with_fail_safe",
                "small_scope_manual_confirmation_status": "default_auto_release_with_manual_backup_available",
                "does_not_release": [
                    "full_money_order_release",
                    "team_gate_weight_or_seat_behavior_change",
                    "h3_full_behavior_apply",
                    "rl_reward_observation_action_space_training_label_change",
                    "effective_scores_or_ranked_symbols_deletion",
                ],
                "manual_recovery_policy": "user_manual_project_backup_restore",
                "human_read": (
                    "第 3 层已经有小样本证明：非未来证据下 Bayes-Kelly 能把 target_position 调整传给真实订单构建器，"
                    "并让订单数量、金额和计划后持仓出现可解释差异；这只支持小范围人工放权，不是全量真钱发布。"
                ),
            },
            "claim": (
                "posterior_already_covers_trader_credibility_regime_credibility_rebalance_thresholds_readonly"
                if layer3_complete
                else "refresh_position_sizing_posterior_before_claiming_layer_3_readonly_handoff"
            ),
            "must_not_read_as": [
                "unbounded_position_sizing_release",
                "target_position_can_change_without_layer3_scope",
                "orders_or_positions_can_change_without_manual_authorization",
            ],
        },
        "layer_4_team_gate_handoff": {
            "status": str(layer4.get("status") or ""),
            "claim": "team_gate_seat_budget_and_risk_coordination_readonly_handoff",
            "formal_team_weight_change_allowed": bool(
                layer4.get(
                    "formal_team_weight_change_allowed",
                    layer4_ws4_boundary_review.get("formal_team_weight_change_allowed"),
                )
            ),
            "formal_seat_budget_behavior_change_allowed": bool(
                layer4.get("formal_seat_budget_behavior_change_allowed")
            ),
            "rl_io_audit_status": str(layer4_rl_io_audit.get("status") or ""),
            "effective_rl_io_boundary": {
                "status": "team_gate_handoff_applied_downstream_coordination_only_no_rl_feedback",
                "transferred_responsibilities": list(layer4_transferred_responsibilities),
                "downstream_coordination_fields": list(layer4_downstream_coordination_fields),
                "rl_outputs_retained_for_local_intent": [
                    row.get("field")
                    for row in (layer4_rl_io_audit.get("rl_outputs_to_keep_for_local_trader_intent") or [])
                    if isinstance(row, dict) and row.get("field")
                ],
                "forbidden_feedback_to_rl": list(layer4_forbidden_feedback_to_rl),
                "formal_team_weight_change_allowed": bool(
                    layer4.get(
                        "formal_team_weight_change_allowed",
                        layer4_ws4_boundary_review.get("formal_team_weight_change_allowed"),
                    )
                ),
                "formal_seat_budget_behavior_change_allowed": bool(
                    layer4.get("formal_seat_budget_behavior_change_allowed")
                ),
                "must_not_read_as": [
                    "rl_should_learn_final_team_weight",
                    "team_gate_loss_blocks_current_rl_handoff",
                    "seat_budget_or_risk_limits_can_be_rl_training_label",
                ],
                "ws4_formal_weight_and_seat_behavior_boundary_review": dict(layer4_ws4_boundary_review),
            },
            "must_not_read_as": [
                "rl_should_learn_final_team_weight",
                "team_gate_loss_blocks_current_rl_handoff",
                "seat_or_risk_blocks_can_be_rl_training_labels",
            ],
        },
        "layer_5_rl_retention_boundary": {
            "status": str(layer5.get("status") or ""),
            "formal_rl_mainline_change_allowed": bool(layer5.get("formal_rl_mainline_change_allowed")),
            "rl_feedback_policy": str(layer5.get("rl_feedback_policy") or ""),
            "current_allowed_reduction": (
                "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
            ),
            "remaining_gap_status": str(layer5_gap_summary.get("status") or ""),
            "strength_explanation_downgrade_status": str(layer5_strength_review.get("status") or ""),
            "serving_default_inputs_review": dict(layer5_serving_default_inputs_review),
            "held_mainline_io_boundary_review": dict(layer5_held_io_boundary),
            "h3_owner_handoff_effective_boundary": {
                "status": (
                    "h3_owner_handoff_applied_fields_retained_for_compat_no_behavior_delta"
                    if h3_owner_handoff_applied
                    else "not_applied"
                ),
                "held_main_decision_owner": str(
                    h3_owner_handoff.get("held_main_decision_owner") or "rl_or_existing_adapter_held_mainline"
                ),
                "compat_fields_retained": list(compat_retained_after_h3_owner_handoff),
                "formal_behavior_delta_allowed": bool(h3_owner_handoff.get("formal_behavior_delta_allowed")),
                "behavior_changed": bool(h3_owner_handoff.get("behavior_changed")),
                "manual_recovery_policy": str(h3_owner_handoff.get("manual_recovery_policy") or ""),
                "ws3_protected_field_diff": {
                    "status": "completed_no_behavior_delta_protected_fields_unchanged"
                    if h3_owner_handoff_applied
                    else "not_applied",
                    "behavior_delta_requested_now": False,
                    "protected_unchanged_fields": [
                        "orders",
                        "positions",
                        "target_position",
                        "action_hint",
                        "seat_action_mode",
                        "reward",
                        "observation",
                        "action_space",
                        "training_label",
                    ],
                    "allowed_future_delta_scope_requires_new_signout": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "current_field_stop_or_rename_allowed": False,
                    "formal_behavior_delta_allowed": False,
                    "must_not_read_as": [
                        "h3_can_change_protected_fields_now",
                        "held_outputs_can_be_removed_now",
                        "profit_improvement_required_for_owner_handoff",
                    ],
                },
            },
        },
        "step_c_reduction_state": {
            "selection_scores_raw": str(selection_scores_raw.get("field_status") or ""),
            "effective_scores": str(effective_scores.get("field_status") or ""),
            "ranked_symbols": str(ranked_symbols.get("field_status") or ""),
            "landed_reduction": (
                "selection_scores_raw_runtime_input_removed_output_trace_preserved;"
                "effective_scores_rank_based_strength_wiring_landed"
            ),
            "not_landed_reduction": [
                "effective_scores_formal_deletion",
                "ranked_symbols_formal_deletion_or_bounded_transfer",
            ],
        },
        "rl_mainline_io_deletion_feasibility": dict(rl_mainline_io_deletion_feasibility),
        "full_formal_release_roadmap": dict(full_formal_release_roadmap),
        "full_formal_release_boundary_summary": dict(full_formal_release_boundary_summary),
        "rl_mainline_io_deletion_independent_workflow": dict(rl_mainline_io_deletion_independent_workflow),
        "priority_1_to_3_closure": {
            "status": "complete_scoped_behavior_release_deletion_review_closed_training_contract_frozen",
            "priority_1_money_behavior": {
                "status": "complete_scoped_fail_safe_released",
                "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                "consumers": [
                    "position_sizing",
                    "rebalance_scheduler",
                ],
                "guardrails": [
                    "fail_safe_no_missing_or_stale_candidate",
                    "no_unbounded_orders_positions_target_position_release",
                    "manual_backup_restore_policy_retained",
                ],
            },
            "priority_2_field_deletion": {
                "status": "complete_legacy_learning_intent_runtime_stop_history_readout_unsupported",
                "shared_contract_fields_kept": [
                    "effective_scores",
                    "ranked_symbols",
                ],
                "runtime_outputs_stopped": [
                    "trader_intended_target_position",
                    "urgency",
                    "trader_local_action_intent",
                ],
                "legacy_readout_unsupported_fields": [
                    "trader_intended_target_position",
                    "urgency",
                    "trader_local_action_intent",
                ],
                "result": "legacy_learning_intent_runtime_outputs_stopped_physical_delete_or_rename_completed",
                "future_condition": "no_additional_shared_field_deletion_without_replacement_contract",
            },
            "priority_3_training_surface": {
                "status": "complete_review_closed_keep_frozen",
                "frozen_surfaces": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "future_condition": "model_contract_first_workflow_required_before_change",
            },
        },
        "final_acceptance_readout": {
            "status": "reuse_existing_overview_no_new_checklist",
            "single_read_entry": "responsibility_layers_completion_overview",
            "closure_decision_locked": True,
            "current_phase_acceptance": "responsibility_handoff_current_phase_complete",
            "archive_decision": "archive_current_phase_responsibility_handoff_complete",
            "archive_seal": {
                "status": "sealed_current_phase_responsibility_handoff_complete",
                "scope": "five_layer_responsibility_handoff_current_phase_only",
                "single_read_entry": "responsibility_layers_completion_overview",
                "stop_current_matrix_expansion": True,
                "new_table_added": False,
                "formal_capital_behavior_release": "not_released",
                "rl_mainline_io_deletion_release": "not_released",
                "next_workstream_rule": (
                    "only_open_separate_workstream_for_formal_capital_behavior_or_rl_mainline_io_deletion_when_requested"
                ),
                "must_not_reopen_for": [
                    "profit_must_improve_for_every_responsibility_handoff",
                    "new_step_c_readboard",
                    "new_step_d_evidence_pack",
                    "repeat_five_layer_matrix_expansion",
                ],
            },
            "stop_expanding_current_matrix": True,
            "formal_capital_behavior_release": "not_released",
            "rl_mainline_deletion_or_serving_change": "not_released",
            "next_workstream": "formal_capital_behavior_enhancement_separate_project",
            "step_c_freeze_confirmation_status": str(
                (
                    step_c_field_matrix.get("current_phase_freeze_confirmation")
                    if isinstance(step_c_field_matrix.get("current_phase_freeze_confirmation"), dict)
                    else {}
                ).get("status")
                or ""
            ),
            "real_rl_mainline_burden_reduction": (
                "complete_current_phase_scoped_successor_release_legacy_runtime_outputs_stopped"
            ),
            "landed_reduction": (
                "selection_scores_raw_runtime_input_removed_output_trace_preserved;"
                "effective_scores_rank_based_strength_wiring_landed"
            ),
            "still_frozen": [
                "effective_scores_runtime_input_deletion",
                "ranked_symbols_runtime_input_deletion_or_bounded_transfer",
                "orders_or_positions_change",
                "team_gate_unbounded_weight_or_seat_risk_change",
                "held_h3_independent_override",
                "reward_observation_action_space_serving_or_rl_training_label_change",
            ],
            "next_allowed_work": [
                "archive_current_phase_without_new_checklist",
                "separate_formal_capital_behavior_enhancement_if_requested",
                "separate_rl_mainline_io_deletion_review_only_if_formal_mainline_change_allowed",
                "rl_mainline_io_deletion_feasibility_layering_without_reward_or_action_space_change",
            ],
            "acceptance_evidence_status": {
                "effective_scores_manual_review_closure_readout": (
                    "closed_not_deletion_visible"
                    if effective_scores_manual_review_closed
                    else "pending_or_missing_keep_readonly"
                ),
                "ranked_symbols_owner_handoff_precondition_recheck": (
                    "closed_not_deletion_owner_handoff_applied_keep_field_visible"
                    if ranked_symbols_recheck_closed_not_deletion
                    else "pending_or_missing_keep_field"
                ),
                "all_recommended_readonly_work_visible": bool(
                    effective_scores_manual_review_closed and ranked_symbols_recheck_closed_not_deletion
                ),
                "formal_behavior_change_allowed_after_visibility": False,
                "deletion_allowed_after_visibility": False,
            },
            "priority_1_to_3_closure": {
                "status": "complete_scoped_behavior_release_deletion_review_closed_training_contract_frozen",
                "priority_1_money_behavior": {
                    "status": "complete_scoped_fail_safe_released",
                    "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                    "consumers": [
                        "position_sizing",
                        "rebalance_scheduler",
                    ],
                    "guardrails": [
                        "fail_safe_no_missing_or_stale_candidate",
                        "no_unbounded_orders_positions_target_position_release",
                        "manual_backup_restore_policy_retained",
                    ],
                },
                "priority_2_field_deletion": {
                    "status": "complete_legacy_learning_intent_runtime_stop_history_readout_unsupported",
                    "shared_contract_fields_kept": [
                        "effective_scores",
                        "ranked_symbols",
                    ],
                    "runtime_outputs_stopped": [
                        "trader_intended_target_position",
                        "urgency",
                        "trader_local_action_intent",
                    ],
                    "legacy_readout_unsupported_fields": [
                        "trader_intended_target_position",
                        "urgency",
                        "trader_local_action_intent",
                    ],
                    "result": "legacy_learning_intent_runtime_outputs_stopped_physical_delete_or_rename_completed",
                    "future_condition": "no_additional_shared_field_deletion_without_replacement_contract",
                },
                "priority_3_training_surface": {
                    "status": "complete_review_closed_keep_frozen",
                    "frozen_surfaces": [
                        "reward",
                        "observation",
                        "action_space",
                        "training_label",
                    ],
                    "future_condition": "model_contract_first_workflow_required_before_change",
                },
            },
            "final_closure_matrix": {
                "status": "complete_current_phase_archive_no_new_readboard",
                "scope": "fix_jiaqiang_1_rl_responsibility_migration_current_phase",
                "five_layer_matrix": {
                    "layer_1_selector": "complete_owner_handoff_keep_effective_scores_and_ranked_symbols_shared_contract",
                    "layer_2_h2_held_assist": "complete_h2_auxiliary_only_h3_owns_held_main_decision_no_behavior_delta",
                    "layer_3_position_sizing_bayes_kelly": "complete_default_auto_position_sizing_released_with_fail_safe",
                    "layer_4_team_gate": "complete_default_weight_apply_released_with_fail_safe_seat_and_risk_frozen",
                    "layer_5_rl_retained_boundary": "complete_learning_intent_successor_behavior_source_released_legacy_runtime_outputs_stopped",
                },
                "h1_h3_matrix": {
                    "h1_formal_candidate": "complete_readonly_or_formal_candidate_evidence",
                    "h2_same_direction_assist": "complete_auxiliary_same_direction_only_not_held_main_decision",
                    "h3_independent_override": "controlled_ssot_default_all_held_signals_guarded_all_formal_traders",
                },
                "step_a_to_3_matrix": {
                    "step_a_layer_boundary": "complete_owner_and_no_feedback_boundary_signed_out",
                    "step_b_layer_handoff": "complete_layers_1_to_5_current_phase_handoff_visible",
                    "step_c_rl_io_review": "complete_selection_scores_raw_runtime_input_removed_other_shared_fields_kept",
                    "step_3_capital_boundary": "complete_layer3_default_auto_position_sizing_with_fail_safe",
                },
                "stage_1_to_7_matrix": {
                    "stage_1_rootcause_and_boundary": "complete_reuse_existing_rootcause_and_five_layer_overview",
                    "stage_2_h1_h2_h3_held_path": "complete_h2_auxiliary_h3_controlled_ssot_default_all_held_signals_guarded",
                    "stage_3_position_sizing": "complete_bayes_kelly_default_auto_release_with_fail_safe",
                    "stage_4_team_gate": "complete_default_weight_apply_with_fail_safe_keep_seat_and_risk_behavior_frozen",
                    "stage_5_rl_io_deletion": "complete_no_more_deletion_selection_scores_raw_only_runtime_input_removed",
                    "stage_6_training_contract_guard": "complete_reward_observation_action_space_training_label_frozen",
                    "stage_7_archive": "complete_reuse_existing_overview_stop_expanding_current_matrix",
                },
                "must_complete_later_only_if_requested": [
                    "formal_team_weight_or_seat_behavior_release",
                    "h3_full_behavior_delta_release",
                    "effective_scores_or_ranked_symbols_field_deletion",
                    "legacy_learning_intent_field_deletion_after_behavior_source_release",
                    "full_money_order_or_position_release",
                    "reward_observation_action_space_training_label_change",
                ],
                "not_required_for_current_completion": [
                    "effective_scores_field_deletion",
                    "ranked_symbols_field_deletion",
                    "h2_becoming_held_main_decision_owner",
                    "team_gate_unbounded_weight_release_without_fail_safe",
                    "h3_full_behavior_release",
                    "bayes_kelly_full_money_auto_release",
                    "legacy_learning_intent_field_deletion",
                ],
                "default_safe_behavior": [
                    "no_auto_order_submit",
                    "h3_formal_apply_mode_ssot_default_all_held_signals_guarded_auto_candidate_noop_when_missing",
                    "team_gate_formal_behavior_frozen",
                    "shared_contract_fields_retained",
                    "rl_training_contract_frozen",
                    "manual_backup_restore_policy",
                ],
                "current_phase_archive_confirmation": {
                    "status": "archived_after_team_gate_and_learning_intent_reviews",
                    "team_gate_release_review": "default_market_env_weight_apply_released_with_fail_safe",
                    "learning_intent_successor_review": "behavior_source_successor_released_local_fields_primary",
                    "learning_intent_behavior_release_blocker": None,
                    "old_rl_intent_fields": "trader_intended_target_position_urgency_trader_local_action_intent_legacy_history_only_unsupported_for_formal_readout",
                    "behavior_release": "default_governed_behavior_source_for_position_sizing_and_rebalance_scheduler",
                    "new_readboard_added": False,
                    "next_change_requires_separate_request": True,
                },
                "next_action": "stop_current_mainline_expansion_archive_current_phase",
            },
            "post_handoff_backread_audit": {
                "status": "checked_no_downstream_final_result_backread_into_rl_intent",
                "scope": [
                    "h3",
                    "team_gate",
                    "position_sizing",
                    "rebalance_scheduler",
                ],
                "position_sizing": {
                    "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                    "reads_from": "learning_intent_independent_producer_shadow_sample.candidate_outputs.local_intended_target_position_before_position_sizing",
                    "keeps_legacy_fields_as": "compatibility_output_marks_learning_intent_behavior_source",
                    "does_not_read_from": [
                        "position_sizing_final_target_position",
                        "orders",
                        "positions",
                        "h3_final_held_decision",
                        "team_gate_final_weight",
                    ],
                },
                "rebalance_scheduler": {
                    "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                    "reads_from": "learning_intent_independent_producer_shadow_sample.candidate_outputs.local_urgency_before_rebalance_scheduler",
                    "keeps_legacy_fields_as": "compatibility_output_marks_local_urgency_source_learning_intent_successor_v1",
                    "does_not_read_from": [
                        "scheduled_target_today",
                        "desired_delta_position",
                        "orders",
                        "positions",
                        "team_gate_final_weight",
                    ],
                },
                "h3": {
                    "behavior_source": "h3_candidate_fields_or_learning_intent_successor_auto_candidate",
                    "reads_from": "h3_candidate_held_action/h3_candidate_target_position_or_learning_intent_successor_local_action_and_target",
                    "compat_target_fallback": "target_position_only_when_successor_action_exists_but_successor_target_missing",
                    "does_not_read_from": [
                        "trader_intended_target_position_as_raw_rl_truth",
                        "orders",
                        "positions",
                        "team_gate_final_weight",
                    ],
                },
                "team_gate": {
                    "behavior_source": "market_env_weight_policy_and_team_coordination_facts",
                    "reads_from": "offline_eval_weight_policy_and_team_gate_context",
                    "does_not_read_from": [
                        "trader_intended_target_position_as_weight_signal",
                        "urgency_as_weight_signal",
                        "orders_or_positions_as_rl_intent",
                    ],
                },
                "must_not_read_as": [
                    "downstream_final_target_can_replace_local_intent",
                    "team_gate_weight_can_become_rl_intent",
                    "h3_final_decision_can_become_rl_action_label",
                    "orders_positions_can_feedback_to_rl_reward_observation_action_space_training_label",
                ],
                "if_future_violation_found": (
                    "replace_the_consumer_read_with_learning_intent_successor_candidate_outputs_or_mark_noop;do_not_feed_downstream_final_results_to_rl"
                ),
            },
            "current_mainline_stop_conditions": [
                "do_not_add_new_checklist",
                "do_not_add_new_step_c_readboard",
                "do_not_pull_team_gate_money_efficiency_back_into_current_rl_migration_closure",
                "do_not_expand_current_mainline_after_readonly_acceptance_visible",
            ],
            "new_checklist_added": False,
            "new_readboard_added": False,
            "formal_behavior_change_allowed": False,
            "scoped_formal_behavior_release_allowed": True,
            "post_archive_focus_completion": {
                "status": "complete_three_focus_items_current_phase_no_new_readboard",
                "consistency_light_cleanup": {
                    "status": "complete_existing_doc_summary_test_readout_aligned",
                    "single_read_entry": "responsibility_layers_completion_overview",
                    "result": "current_phase_archive_readout_aligned_without_new_flow",
                },
                "h3_guarded_behavior_expansion": {
                    "status": "complete_guarded_all_held_signals_scope_no_unbounded_capital",
                    "allowed_action_family": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "apply_scope": "all_formal_traders_held_signals_with_fail_safe_noop_when_missing_candidate",
                    "formal_behavior_change_allowed": False,
                },
                "team_gate_seat_risk_boundary_evaluation": {
                    "status": "complete_evaluated_keep_seat_and_risk_hard_limits_frozen",
                    "market_env_weight_policy_mode": "apply_with_fail_safe",
                    "formal_seat_budget_behavior_change_allowed": False,
                    "formal_risk_hard_limits_behavior_change_allowed": False,
                    "result": "default_weight_apply_released_seat_budget_and_risk_hard_limits_not_released",
                },
                "next_action": "archive_current_phase_only_open_separate_workstream_if_user_requests_behavior_change",
                "must_not_read_as": [
                    "new_readboard_added",
                    "unbounded_money_behavior_released",
                    "seat_budget_or_risk_hard_limits_released",
                    "rl_training_surface_changed",
                ],
            },
            "process_simplification_review": {
                "decision": "reuse_existing_overview_no_new_flow",
                "complexity_reduction_status": "active",
                "current_flow_entry": "responsibility_layers_completion_overview",
                "allowed_next_action": (
                    "archive_current_phase_reuse_existing_overview"
                ),
                "next_minimal_action": (
                    "stop_current_matrix_expansion_and_only_open_separate_workstream_if_user_requests_behavior_change"
                ),
                "next_minimal_action_source": (
                    "responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary.final_acceptance_readout"
                ),
                "new_evidence_pack_allowed": False,
                "new_readboard_allowed": False,
                "new_checklist_allowed": False,
                "new_long_replay_required": False,
                "why": (
                    "existing_overview_already_answers_layer_apply_path_next_allowed_work_and_stop_conditions"
                ),
                "cut_now": [
                    "separate_step_d_flow_expansion",
                    "new_human_readout_material",
                    "new_formal_switch_policy",
                    "repeat_posterior_mainline_review",
                    "repeat_five_layer_matrix_readout_expansion",
                ],
            },
            "full_formal_release_boundary_summary_status": str(
                full_formal_release_boundary_summary.get("status") or ""
            ),
            "rl_mainline_io_deletion_independent_workflow_status": str(
                rl_mainline_io_deletion_independent_workflow.get("status") or ""
            ),
                "must_not_read_as": [
                "new_final_checklist_required",
                "rl_mainline_released",
                "all_rl_burden_reduction_completed",
                "formal_money_behavior_allowed",
            ],
            "human_read": (
                "只看现有五层总览即可验收：RL 五层职责承接当前阶段完成并可归档；"
                "当前五层总览只是只读收口，不表示真钱行为放权或 RL 主线删改放行。"
            ),
        },
        "remaining_rl_burden_gap_summary": dict(layer5_gap_summary),
        "strength_explanation_downgrade_review": dict(layer5_strength_review),
        "recommended_next_focus": (
            "archive_current_phase_reuse_existing_overview_only_open_separate_workstream_if_behavior_or_rl_mainline_change_requested"
            if layer3_complete
            else "refresh_position_sizing_posterior_readonly_evidence_before_next_step_c_review"
        ),
        "formal_behavior_change_allowed": False,
        "scoped_formal_behavior_release_allowed": True,
        "rl_overall_burden_reduction_done": True,
        "must_not_read_as": [
            "rl_mainline_released",
            "posterior_enforce_allowed",
            "effective_scores_or_ranked_symbols_deletion_allowed",
            "h3_or_team_gate_formal_apply_allowed",
        ],
        "headline": (
            "第 1/2/3/4/5 层职责承接与 WS1-WS6 边界审查已可读；当前矩阵可归档，优先级 1-3 已以 scoped fail-safe 放权、字段兼容保留和训练冻结收口。"
            if layer3_complete
            else "第 3 层 posterior 只读承接证据不足；先刷新 posterior 样本与可信度读板，再继续 Step C 后续复核。"
        ),
    }


def build_responsibility_layers_completion_overview(
    *,
    responsibility_layer_1_completion: dict[str, Any] | None,
    responsibility_layer_2_completion: dict[str, Any] | None,
    responsibility_layer_3_completion: dict[str, Any] | None,
    responsibility_layer_4_completion: dict[str, Any] | None,
    responsibility_layer_5_completion: dict[str, Any] | None,
    held_action_h3_stage_completion: dict[str, Any] | None,
    rl_step_c_system_reviews: dict[str, Any] | None = None,
) -> dict[str, Any]:
    layer_rows = {
        "layer_1_selector_upstream_candidate_quality": (
            responsibility_layer_1_completion if isinstance(responsibility_layer_1_completion, dict) else {}
        ),
        "layer_2_style_fit_held_action_score": (
            responsibility_layer_2_completion if isinstance(responsibility_layer_2_completion, dict) else {}
        ),
        "layer_3_posterior_position_confidence": (
            responsibility_layer_3_completion if isinstance(responsibility_layer_3_completion, dict) else {}
        ),
        "layer_4_team_gate_trader_weight_coordination": (
            responsibility_layer_4_completion if isinstance(responsibility_layer_4_completion, dict) else {}
        ),
        "layer_5_rl_retained_local_action_and_held_adjustment": (
            responsibility_layer_5_completion if isinstance(responsibility_layer_5_completion, dict) else {}
        ),
    }
    h3 = held_action_h3_stage_completion if isinstance(held_action_h3_stage_completion, dict) else {}
    by_layer: dict[str, Any] = {}
    completed_layers: list[str] = []
    incomplete_layers: list[str] = []
    for layer_key, row in layer_rows.items():
        overview_row = _build_responsibility_layer_overview_row(row)
        completed = bool(overview_row.get("completed_current_phase"))
        if completed:
            completed_layers.append(layer_key)
        else:
            incomplete_layers.append(layer_key)
        by_layer[layer_key] = overview_row

    h3_status = str(h3.get("status") or "missing")
    h3_formal_still_frozen = (
        not bool(h3.get("formal_apply_allowed"))
        and not bool(h3.get("global_h3_enable_allowed"))
        and not bool(h3.get("team_gate_formal_weight_allowed"))
        and not bool(h3.get("rl_mainline_feedback_allowed"))
    )
    h3_frozen = h3_status in {
        "complete_readonly_h3_research_scaffold_formal_override_frozen",
        "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen",
    } and h3_formal_still_frozen
    all_layers_completed = len(completed_layers) == 5
    status = "complete_all_five_layers_current_phase_readonly_overview" if all_layers_completed else "in_progress"
    current_phase_closure_status = (
        "complete_responsibility_handoff_current_phase" if all_layers_completed else "in_progress"
    )
    current_phase_closure_read = (
        "all_five_layers_responsibility_handoff_current_phase_complete_"
        "scoped_capital_behavior_released_rl_mainline_delete_training_frozen"
        if all_layers_completed
        else "not_all_layers_current_phase_complete"
    )
    layer5_row = layer_rows["layer_5_rl_retained_local_action_and_held_adjustment"]
    output_default_contract = (
        layer5_row.get("rl_output_default_responsibility_contract")
        if isinstance(layer5_row.get("rl_output_default_responsibility_contract"), dict)
        else {}
    )
    step_c_field_matrix = _build_step_c_field_matrix_for_overview(rl_step_c_system_reviews)
    return {
        "status": status,
        "current_phase_closure_status": current_phase_closure_status,
        "current_phase_closure_read": current_phase_closure_read,
        "rl_responsibility_migration_current_phase": (
            "complete_responsibility_handoff_current_phase" if all_layers_completed else "in_progress"
        ),
        "current_phase_archive_seal_status": (
            "sealed_current_phase_responsibility_handoff_complete"
            if all_layers_completed
            else "not_sealed"
        ),
        "current_phase_archive_single_read_entry": "responsibility_layers_completion_overview",
        "current_phase_archive_stop_expanding_matrix": bool(all_layers_completed),
        "formal_capital_behavior_release": "scoped_default_fail_safe_released_not_unbounded",
        "rl_mainline_deletion_or_serving_change": "closed_no_additional_delete_or_stop_release",
        "next_workstream": "archive_current_phase_only_open_new_contract_for_unbounded_release_field_delete_or_training_change",
        "handoff_first_burden_reduction_contract": {
            "status": "current_phase_scoped_burden_reduction_complete_not_field_deletion",
            "handoff_required_before_reduction": True,
            "sequence": [
                "non_rl_responsibility_handoff_first",
                "then_reduce_rl_input_output_or_default_responsibility",
                "scoped_money_behavior_uses_existing_fail_safe_evidence",
            ],
            "minimum_landed_reduction": (
                "selection_scores_raw_zero_behavior_runtime_input_cleanup_plus_"
                "effective_scores_rank_based_strength_wiring"
            ),
            "current_allowed_claim": (
                "selection_scores_raw_runtime_input_removed_signal_trace_preserved;"
                "effective_scores_rank_based_strength_wiring_landed_not_deletion;"
                "learning_intent_successor_behavior_source_released;"
                "h3_guarded_all_held_signals_owner_handoff;"
                "team_gate_default_weight_apply_fail_safe;"
                "position_sizing_default_auto_fail_safe"
            ),
            "scoped_formal_behavior_release_allowed": True,
            "formal_behavior_change_allowed": False,
            "must_not_read_as": [
                "field_deletion_done",
                "rl_overall_burden_reduction_done",
                "unbounded_formal_behavior_change_allowed",
                "money_weakness_blocks_readonly_handoff",
            ],
        },
        "post_handoff_rl_io_review_policy": {
            "status": "required_for_each_layer_after_responsibility_handoff",
            "rule": "each_migrated_responsibility_must_classify_related_rl_inputs_outputs",
            "required_decisions": [
                "keep_for_rl_retained_responsibility",
                "compat_keep_successor_supplied",
                "keep_for_formal_consumer_or_audit_or_rollback",
                "downgrade_to_readonly_trace",
                "remove_from_rl_runtime_input",
                "stop_rl_output_or_rename_intent_vs_final",
                "forbid_feedback_to_rl",
            ],
            "current_layer3_readout": (
                layer_rows["layer_3_posterior_position_confidence"].get("rl_io_migration_audit")
                if isinstance(
                    layer_rows["layer_3_posterior_position_confidence"].get("rl_io_migration_audit"),
                    dict,
                )
                else {}
            ),
            "applies_to_layers": [
                "layer_1_selector_upstream_candidate_quality",
                "layer_2_style_fit_held_action_score",
                "layer_3_posterior_position_confidence",
                "layer_4_team_gate_trader_weight_coordination",
                "layer_5_rl_retained_local_action_and_held_adjustment",
            ],
            "must_not_read_as": [
                "responsibility_handoff_means_delete_field_immediately",
                "unchanged_field_means_responsibility_not_migrated",
                "downstream_final_decision_can_feedback_to_rl",
            ],
        },
        "rl_output_default_responsibility_contract": dict(output_default_contract)
        if output_default_contract
        else {
            "status": "missing_layer_5_output_default_contract",
            "output_reduction_allowed": False,
            "default_responsibility_expansion_allowed": False,
            "must_not_read_as": [
                "rl_output_reduction_done",
                "target_position_or_action_hint_can_change",
                "final_decisions_can_feedback_to_rl",
            ],
        },
        "target_position_semantic_contract": {
            "status": "stable_signal_field_not_rl_final_decision",
            "field": "target_position",
            "signal_semantic_field": "target_position_semantic",
            "signal_role_field": "target_position_role",
            "expected_signal_role": "compat_signal_field_pre_sizing_not_final_capital_decision",
            "human_read": (
                "target_position 是正式 signal 的稳定仓位字段，可能承载 RL 原始意图和下游 sizing 调整后的结果；"
                "不得把它简单读成 RL 最终仓位裁决。"
            ),
            "rl_intent_field": "local_intended_target_position_before_position_sizing",
            "rl_intent_role_field": "local_intended_target_position_role",
            "expected_rl_intent_role": "primary_learning_intent_successor_field_for_position_sizing",
            "position_sizing_adjustment_fields": [
                "posterior_scale",
                "posterior_shrink",
                "final_target_position",
            ],
            "producer_boundary": [
                "rl_serving_may_seed_trader_intent",
                "position_sizing_may_adjust_target_position_within_authorized_scope",
                "order_builder_consumes_stable_signal_shape",
            ],
            "must_not_read_as": [
                "rl_final_capital_decision",
                "selector_output",
                "posterior_output_can_feedback_to_rl",
                "safe_to_delete_without_consumer_audit",
            ],
        },
        "apply_path": "bounded_responsibility_transfer",
        "script_added": False,
        "new_latest_or_history_added": False,
        "overview_scope": "readonly_summary_of_existing_layer_completion_cards",
        "layers_total": 5,
        "completed_layer_count": len(completed_layers),
        "incomplete_layer_count": len(incomplete_layers),
        "completed_layers": completed_layers,
        "incomplete_layers": incomplete_layers,
        "all_layers_current_phase_completed": all_layers_completed,
        "h3_stage_status": h3_status,
        "h3_formal_override_frozen": h3_frozen,
        "formal_behavior_change_allowed": False,
        "scoped_formal_behavior_release_allowed": True,
        "rl_overall_burden_reduction_claim_allowed": False,
        "rl_overall_burden_reduction_done": False,
        "by_layer": by_layer,
        "step_c_field_matrix": step_c_field_matrix,
        "priority_1_to_3_closure": {
            "status": "complete_scoped_behavior_release_deletion_review_closed_training_contract_frozen",
            "priority_1_money_behavior": {
                "status": "complete_scoped_fail_safe_released",
                "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                "consumers": [
                    "position_sizing",
                    "rebalance_scheduler",
                ],
                "guardrails": [
                    "fail_safe_no_missing_or_stale_candidate",
                    "no_unbounded_orders_positions_target_position_release",
                    "manual_backup_restore_policy_retained",
                ],
            },
            "priority_2_field_deletion": {
                "status": "complete_legacy_learning_intent_runtime_stop_history_readout_unsupported",
                "shared_contract_fields_kept": [
                    "effective_scores",
                    "ranked_symbols",
                ],
                "runtime_outputs_stopped": [
                    "trader_intended_target_position",
                    "urgency",
                    "trader_local_action_intent",
                ],
                "legacy_readout_unsupported_fields": [
                    "trader_intended_target_position",
                    "urgency",
                    "trader_local_action_intent",
                ],
                "result": "legacy_learning_intent_runtime_outputs_stopped_physical_delete_or_rename_completed",
                "future_condition": "no_additional_shared_field_deletion_without_replacement_contract",
            },
            "priority_3_training_surface": {
                "status": "complete_review_closed_keep_frozen",
                "frozen_surfaces": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "future_condition": "model_contract_first_workflow_required_before_change",
            },
        },
        "reward_duty_alignment_review": {
            "status": "completed_keep_current_reward_contract_frozen",
            "scope": "readonly_reward_observation_action_space_training_label_alignment_review",
            "current_change_allowed": False,
            "current_reward_scope": [
                "net_return_or_fee_adjusted_env_reward",
                "turnover_penalty",
                "invalid_action_penalty",
                "risk_pressure_reward_scale",
                "holding_count_penalty_when_configured",
            ],
            "migrated_responsibilities_must_not_be_rewarded_or_penalized_in_rl": [
                "selector_candidate_quality_or_style_fit",
                "h3_held_main_owner_decision",
                "position_sizing_final_target_or_order_size",
                "team_gate_final_weight_seat_budget_or_risk_hard_limit",
                "orders_or_positions_final_result",
            ],
            "protected_surfaces": [
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
            ],
            "existing_guardrail_contracts": [
                "get_held_action_rl_feedback_policy_contract",
                "validate_held_action_rl_feedback_request",
                "rl_serving_runtime_safe_context_drops_terminal_like_keys",
                "ws6_reward_observation_action_space_contract_review",
            ],
            "decision": "reward_matches_current_frozen_training_contract_no_downstream_feedback",
            "future_reward_change_requires": "model_contract_first_workflow",
            "must_not_read_as": [
                "reward_can_be_changed_now",
                "rl_should_learn_h3_or_team_gate_or_position_sizing_final_outputs",
                "downstream_profit_or_order_result_can_be_training_label",
                "training_contract_change_is_part_of_current_archive",
            ],
        },
        "rl_responsibility_migration_progress_summary": _build_rl_responsibility_migration_progress_summary(
            layer_rows=layer_rows,
            step_c_field_matrix=step_c_field_matrix,
            held_action_h3_stage_completion=h3,
        ),
        "read_first_order": [
            "responsibility_layers_completion_overview",
            "responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary",
            "responsibility_layers_completion_overview.step_c_field_matrix",
            "responsibility_layer_1_completion",
            "responsibility_layer_2_completion",
            "held_action_h3_stage_completion",
            "responsibility_layer_3_completion",
            "responsibility_layer_4_completion",
            "responsibility_layer_5_completion",
            "rl_closure_readiness",
            "rl_step_c_next_apply_candidate",
        ],
        "risk_bounds": [
            "readonly_overview_only",
            "no_new_script",
            "no_new_latest_or_history",
            "no_order_change",
            "no_target_position_change",
            "no_team_gate_formal_weight_change",
            "no_rl_reward_observation_serving_change",
            "not_a_claim_that_unbounded_rl_mainline_deletion_is_done",
        ],
        "blockers": [] if all_layers_completed else incomplete_layers,
        "headline": (
            "五层职责迁移当前阶段已有完整只读总览：第 1-5 层边界卡齐备，H3 正式独立覆盖仍冻结；这不是正式交易行为放行。"
            if all_layers_completed
            else "五层职责迁移总览尚未完成：先补齐缺失层的完成卡，再判断下一步 apply_path。"
        ),
    }


def _extract_profit_loss_layer_summary(profit_path: dict[str, Any]) -> dict[str, Any]:
    results = profit_path.get("results") if isinstance(profit_path.get("results"), dict) else {}
    summary = results.get("loss_layer_summary")
    return summary if isinstance(summary, dict) else {}


def _extract_dominant_loss_layers(
    profit_path: dict[str, Any],
    loss_layer_summary: dict[str, Any] | None = None,
) -> list[str]:
    summary = loss_layer_summary if isinstance(loss_layer_summary, dict) else _extract_profit_loss_layer_summary(profit_path)
    return [
        str(item or "")
        for item in (
            profit_path.get("dominant_loss_layers")
            or summary.get("dominant_loss_layers")
            or []
        )
        if str(item or "").strip()
    ]


def _build_profit_path_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    aggregate = raw.get("aggregate") if isinstance(raw.get("aggregate"), dict) else {}
    loss_layer_summary = _extract_profit_loss_layer_summary(raw)
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "scene_type": str(raw.get("scene_type") or ""),
        "window_end": str(raw.get("window_end") or ""),
        "headline": str(summary.get("headline") or ""),
        "loss_layer_status": str(summary.get("loss_layer_status") or ""),
        "aggregate": dict(aggregate),
        "dominant_loss_layers": _extract_dominant_loss_layers(raw, loss_layer_summary),
    }


def build_held_action_same_direction_assist_gate_summary(
    *,
    held_action_formal_candidate_evidence: dict[str, Any] | None,
    offline_eval: dict[str, Any] | None,
    promotion_evidence: dict[str, Any] | None,
    profit_path: dict[str, Any] | None,
    held_action_same_direction_assist_apply_candidate_compare: dict[str, Any] | None = None,
) -> dict[str, Any]:
    held = held_action_formal_candidate_evidence if isinstance(held_action_formal_candidate_evidence, dict) else {}
    offline = offline_eval if isinstance(offline_eval, dict) else {}
    promotion = promotion_evidence if isinstance(promotion_evidence, dict) else {}
    profit = profit_path if isinstance(profit_path, dict) else {}
    compare = (
        held_action_same_direction_assist_apply_candidate_compare
        if isinstance(held_action_same_direction_assist_apply_candidate_compare, dict)
        else {}
    )

    h2_readiness_summary = held.get("h2_readiness_summary") if isinstance(held.get("h2_readiness_summary"), dict) else {}
    by_trader = held.get("by_trader") if isinstance(held.get("by_trader"), dict) else {}
    eligible_traders = [str(item or "") for item in (h2_readiness_summary.get("eligible_traders") or held.get("eligible_traders") or []) if str(item or "")]
    if not eligible_traders and by_trader:
        eligible_traders = [
            str(trader)
            for trader, item in by_trader.items()
            if isinstance(item, dict) and bool(item.get("h2_candidate"))
        ]
    blocked_traders = [str(item or "") for item in (h2_readiness_summary.get("blocked_traders") or held.get("blocked_traders") or []) if str(item or "")]
    if not blocked_traders and by_trader:
        blocked_traders = [
            str(trader)
            for trader, item in by_trader.items()
            if isinstance(item, dict) and not bool(item.get("h2_candidate"))
        ]
    promotion_rec = promotion.get("recommendation") if isinstance(promotion.get("recommendation"), dict) else {}
    profitability_gate = promotion.get("profitability_gate") if isinstance(promotion.get("profitability_gate"), dict) else {}
    execution_sanity = promotion.get("execution_sanity") if isinstance(promotion.get("execution_sanity"), dict) else {}
    promotion_blockers = [str(item or "") for item in (promotion_rec.get("blockers") or []) if str(item or "")]
    profit_loss_layer_summary = _extract_profit_loss_layer_summary(profit)
    dominant_loss_layers = _extract_dominant_loss_layers(profit, profit_loss_layer_summary)
    profit_aggregate = profit.get("aggregate") if isinstance(profit.get("aggregate"), dict) else {}
    loss_layer_aggregate = (
        profit_loss_layer_summary.get("aggregate")
        if isinstance(profit_loss_layer_summary.get("aggregate"), dict)
        else {}
    )
    attribution_source = profit_aggregate or loss_layer_aggregate
    loss_layer_attribution: dict[str, Any] = {}
    for layer in dominant_loss_layers:
        layer_payload = attribution_source.get(layer) if isinstance(attribution_source.get(layer), dict) else {}
        loss_layer_attribution[layer] = {
            "status": str(layer_payload.get("status") or ""),
            "loss_signal": str(layer_payload.get("loss_signal") or ""),
            "metric_key": str(layer_payload.get("metric_key") or ""),
            "metric_value": layer_payload.get("metric_value"),
            "headline": str(layer_payload.get("headline") or ""),
        }

    structural_ready = bool(eligible_traders)
    offline_by_trader = offline.get("by_trader") if isinstance(offline.get("by_trader"), dict) else {}
    offline_results = offline.get("results") if isinstance(offline.get("results"), dict) else {}
    offline_ready = bool(offline_by_trader) or bool(offline_results)
    promotion_ready = bool(promotion)
    profit_ready = bool(profit)
    compare_status = str(compare.get("system_review_status") or "")
    compare_present = bool(compare_status)
    compare_soft_only_blocked = _held_action_compare_blocked_by_advisory_only(compare)
    compare_passed = bool(
        (bool(compare.get("formal_apply_candidate_allowed")) and compare_status == "passed")
        or compare_soft_only_blocked
    )
    profitability_soft_gate = _build_profitability_soft_gate_readout_fields(
        profitability_gate=profitability_gate,
        promotion_rec=promotion_rec,
    )
    profitability_decision_level = str(profitability_soft_gate["profitability_decision_level"])
    profitability_blocks_formal_capital_action = bool(
        profitability_soft_gate["profitability_blocks_formal_capital_action"]
    )
    profitability_soft_advisory = bool(profitability_soft_gate["profitability_soft_advisory"])
    legacy_profitability_pause_softened = bool(
        profitability_soft_gate["legacy_profitability_pause_softened"]
    )

    system_blockers: list[str] = []
    system_capital_action_blockers: list[str] = []
    system_warnings: list[str] = []
    if not structural_ready:
        system_blockers.append("no_h2_candidate_trader")
    if not offline_ready:
        system_blockers.append("offline_eval_missing")
    if not promotion_ready:
        system_blockers.append("promotion_evidence_missing")
    if not profit_ready:
        system_blockers.append("profit_path_diagnostics_missing")
    if legacy_profitability_pause_softened:
        system_warnings.append("legacy_profitability_gate_failed_softened")
    elif str(promotion_rec.get("decision") or "") == "propose_pause_and_investigate":
        system_warnings.append("promotion_recommendation_advisory")
    if str(profitability_gate.get("status") or "") == "fail":
        advisory_level = str(profitability_gate.get("advisory_level") or "warn")
        system_warnings.append(f"profitability_gate_advisory:{advisory_level}")
    if str(execution_sanity.get("status") or "") == "fail":
        system_blockers.append("execution_sanity_failed")
    if dominant_loss_layers:
        system_warnings.append("profit_path_has_dominant_loss_layers")
    if not compare_present:
        system_blockers.append("same_direction_assist_compare_not_run")
    elif not compare_passed:
        system_blockers.append("same_direction_assist_compare_not_passed")
    compare_pending_only = bool(
        len(system_blockers) == 1
        and system_blockers[0] == "same_direction_assist_compare_not_passed"
        and compare_status == "pending"
    )
    if not structural_ready:
        status = "blocked_by_structure"
        reason = "no_h2_candidate_trader"
    elif not offline_ready or not promotion_ready or not profit_ready:
        status = "missing_system_evidence"
        reason = "system_review_inputs_incomplete"
    elif system_blockers and not (
        len(system_blockers) == 1 and system_blockers[0] == "same_direction_assist_compare_not_run"
    ) and not compare_pending_only:
        status = "blocked_pending_system_review"
        reason = system_blockers[0]
    elif system_capital_action_blockers:
        status = "capital_action_blocked"
        reason = system_capital_action_blockers[0]
    elif compare_passed:
        status = "passed"
        reason = ""
    else:
        status = "await_apply_candidate_compare"
        reason = "same_direction_assist_compare_not_passed" if compare_pending_only else "same_direction_assist_compare_not_run"
    final_apply_candidate_allowed = bool(compare_passed and not system_blockers and not system_capital_action_blockers)

    return {
        "status": status,
        "reason": reason,
        "formal_apply_candidate_allowed": final_apply_candidate_allowed,
        "formal_capital_action_allowed": bool(not system_blockers and not system_capital_action_blockers),
        "readonly_diagnostics_allowed": True,
        "current_stage": str(held.get("same_direction_assist_stage") or held.get("current_stage") or ""),
        "next_stage": "h2_same_direction_assist",
        "headline": (
            "H2 结构门槛与 compare 审批卡已汇总；当前摘要只用于说明是否已具备正式同方向辅助接线条件，"
            "不会自动改正式持仓动作。"
        ),
        "eligible_traders": eligible_traders,
        "blocked_traders": blocked_traders,
        "system_blockers": system_blockers,
        "system_capital_action_blockers": system_capital_action_blockers,
        "system_warnings": system_warnings,
        "compare_system_review_status": compare_status,
        "structural_gate": {
            "status": "ready" if structural_ready else "blocked",
            "eligible_trader_count": int(len(eligible_traders)),
            "blocked_trader_count": int(len(blocked_traders)),
            "uniform_contract_required": bool(h2_readiness_summary.get("uniform_contract_required") or held.get("uniform_contract_required")),
            "apply_mode": str(h2_readiness_summary.get("apply_mode") or held.get("apply_mode") or ""),
        },
        "system_review_gate": {
            "status": "ready" if offline_ready and promotion_ready and profit_ready else "missing",
            "offline_eval_status": "ready" if offline_ready else "missing",
            "promotion_evidence_status": "ready" if promotion_ready else "missing",
            "profit_path_status": "ready" if profit_ready else "missing",
            "promotion_decision": str(promotion_rec.get("decision") or ""),
            "promotion_reason": str(promotion_rec.get("reason") or ""),
            "promotion_blockers": promotion_blockers,
            "profitability_gate_status": str(profitability_gate.get("status") or ""),
            "profitability_gate_decision_level": profitability_decision_level,
            "profitability_gate_attribution_status": str(profitability_gate.get("attribution_status") or ""),
            "profitability_gate_advisory_level": str(profitability_gate.get("advisory_level") or ""),
            "profitability_gate_release_mode_guidance": str(profitability_gate.get("release_mode_guidance") or ""),
            "profitability_blocks_formal_capital_action": bool(profitability_blocks_formal_capital_action),
            "execution_sanity_status": str(execution_sanity.get("status") or ""),
            "dominant_loss_layers": dominant_loss_layers,
        },
        "blocking_attribution": {
            "scope": "readonly_h2_apply_candidate_diagnostics_only",
            "applies_to": [
                "h2_auto_apply",
                "h3_independent_override",
                "formal_held_main_decision",
            ],
            "does_not_block": [
                "layer_2_current_phase_readonly_completion",
                "research_positive_record",
                "five_layer_current_phase_readonly_overview",
            ],
            "promotion_decision": str(promotion_rec.get("decision") or ""),
            "promotion_reason": str(promotion_rec.get("reason") or ""),
            "dominant_loss_layers": dominant_loss_layers,
            "loss_layer_attribution": loss_layer_attribution,
            "next_focus": [
                layer
                for layer in ["upstream_selection_loss", "team_gate_loss", "posterior_sizing_loss", "execution_constraint_loss"]
                if layer in dominant_loss_layers
            ],
            "headline": (
                "H2 当前不是 held 结构本身先失败，而是系统级赚钱链仍有主导损耗；"
                "该归因只用于排障与发布降级，不阻断 H2 同方向辅助接线。"
                if dominant_loss_layers
                else "H2 当前没有 profit_path 主导损耗归因；继续按 gate 状态判断是否可接线。"
            ),
        },
        "soft_gate_readout": {
            "scope": "h2_same_direction_assist_profitability_advisory_only",
            "profitability_gate_status": str(profitability_gate.get("status") or ""),
            "profitability_gate_reason": str(profitability_gate.get("reason") or ""),
            "profitability_gate_decision_level": profitability_decision_level,
            "profitability_gate_advisory_level": str(profitability_gate.get("advisory_level") or ""),
            "release_mode_guidance": str(profitability_gate.get("release_mode_guidance") or ""),
            "legacy_profitability_pause_softened": bool(legacy_profitability_pause_softened),
            "readonly_diagnostics_allowed": True,
            "blocks_layer_2_current_phase_readonly_completion": False,
            "blocks_h2_readonly_assist_evidence": False,
            "blocks_h2_auto_apply_by_itself": False,
            "blocks_h3_or_formal_held_override_by_itself": False,
            "must_not_read_as": [
                "promotion_recommendation_blocked",
                "h2_readonly_completion_failed",
                "formal_held_main_decision_allowed",
                "h3_independent_override_allowed",
            ],
            "next_required_action": (
                "keep_h2_readonly_assist_evidence_continue_gate_review"
                if profitability_soft_advisory or legacy_profitability_pause_softened
                else "no_profitability_soft_gate_active"
            ),
        },
        "apply_candidate_required_evidence": [
            "same_direction_assist_apply_candidate_compare",
            "offline_eval_not_worse",
            "promotion_advisory_reviewed",
            "profitability_gate_advisory_reviewed",
            "profit_path_dominant_loss_attribution_readonly",
        ],
    }


def _build_profitability_soft_gate_readout_fields(
    *,
    profitability_gate: dict[str, Any],
    promotion_rec: dict[str, Any],
) -> dict[str, Any]:
    profitability_decision_level = str(profitability_gate.get("decision_level") or "")
    profitability_soft_advisory = bool(
        str(profitability_gate.get("status") or "") == "fail"
        and profitability_decision_level == "advisory"
        and not bool(profitability_gate.get("blocks_formal_capital_action"))
    )
    legacy_profitability_pause_softened = bool(
        str(promotion_rec.get("decision") or "") == "propose_pause_and_investigate"
        and str(promotion_rec.get("reason") or "") == "profitability_gate_failed"
        and (
            profitability_soft_advisory
            or not bool(profitability_gate.get("blocks_formal_capital_action"))
        )
    )
    return {
        "profitability_decision_level": profitability_decision_level,
        "profitability_blocks_formal_capital_action": False,
        "profitability_soft_advisory": profitability_soft_advisory,
        "legacy_profitability_pause_softened": legacy_profitability_pause_softened,
    }


def _build_team_gate_context_compact(policy_raw: Any, seat_budget_raw: Any) -> dict[str, Any] | None:
    if not isinstance(policy_raw, dict) and not isinstance(seat_budget_raw, dict):
        return None
    policy = policy_raw if isinstance(policy_raw, dict) else {}
    seat_budget = seat_budget_raw if isinstance(seat_budget_raw, dict) else {}
    policy_quality = policy.get("quality") if isinstance(policy.get("quality"), dict) else {}
    latest_env = policy.get("market_env_latest") if isinstance(policy.get("market_env_latest"), dict) else {}
    by_environment = (
        (policy.get("policy") or {}).get("by_environment")
        if isinstance(policy.get("policy"), dict)
        else {}
    )
    seats = seat_budget.get("seats") if isinstance(seat_budget.get("seats"), dict) else {}
    performance_evidence = (
        seat_budget.get("performance_evidence")
        if isinstance(seat_budget.get("performance_evidence"), dict)
        else {}
    )
    evidence_sources = (
        seat_budget.get("evidence_source_summary")
        if isinstance(seat_budget.get("evidence_source_summary"), dict)
        else {}
    )
    risk_hard_limits_summary = (
        evidence_sources.get("risk_hard_limits")
        if isinstance(evidence_sources.get("risk_hard_limits"), dict)
        else {}
    )
    change_reasons = (
        seat_budget.get("change_reason_summary")
        if isinstance(seat_budget.get("change_reason_summary"), dict)
        else {}
    )
    return {
        "generated_at": str(policy.get("generated_at") or seat_budget.get("generated_at") or ""),
        "policy_status": str(policy.get("status") or ""),
        "window_end_latest": str(policy.get("window_end_latest") or ""),
        "policy_quality_status": str(policy_quality.get("status") or ""),
        "policy_quality_source_type": str(policy_quality.get("source_type") or ""),
        "policy_quality_window_end_latest": str(policy_quality.get("window_end_latest") or ""),
        "policy_quality_window_count": int(policy_quality.get("window_count") or 0),
        "policy_quality_sample_count_total": int(policy_quality.get("sample_count_total") or 0),
        "policy_quality_sample_count_by_environment": (
            dict(policy_quality.get("sample_count_by_environment"))
            if isinstance(policy_quality.get("sample_count_by_environment"), dict)
            else {}
        ),
        "policy_quality_sample_count_by_trader": (
            dict(policy_quality.get("sample_count_by_trader"))
            if isinstance(policy_quality.get("sample_count_by_trader"), dict)
            else {}
        ),
        "policy_quality_min_sample_count_by_trader": int(
            policy_quality.get("min_sample_count_by_trader") or 0
        ),
        "policy_quality_all_expected_traders_have_samples": bool(
            policy_quality.get("all_expected_traders_have_samples")
        ),
        "policy_quality_producer_contract": str(policy_quality.get("producer_contract") or ""),
        "environment": str(latest_env.get("environment") or ""),
        "risk_level": str(latest_env.get("risk_level") or ""),
        "model_version": str(latest_env.get("model_version") or ""),
        "policy_environment_count": len(by_environment) if isinstance(by_environment, dict) else 0,
        "policy_trader_types": [
            str(item or "") for item in ((policy.get("inputs") or {}).get("trader_types") or []) if str(item or "")
        ]
        if isinstance(policy.get("inputs"), dict)
        else [],
        "seat_budget_status": str(seat_budget.get("status") or ""),
        "seat_apply_mode_effective": str(seat_budget.get("apply_mode_effective") or ""),
        "seat_reason": str(seat_budget.get("reason") or ""),
        "seat_count": len(seats),
        "frozen_seat_count": int(change_reasons.get("frozen_seat_count") or 0),
        "limited_seat_count": int(change_reasons.get("limited_seat_count") or 0),
        "active_seat_count": int(change_reasons.get("active_seat_count") or 0),
        "performance_evidence_status": str(performance_evidence.get("status") or ""),
        "risk_hard_limits_status": str(risk_hard_limits_summary.get("status") or ""),
        "risk_hard_limits_permission_mode": str(risk_hard_limits_summary.get("permission_mode") or ""),
        "risk_hard_limits_global_risk_blocked": bool(risk_hard_limits_summary.get("global_risk_blocked")),
        "risk_hard_limits_allow_new_buy": bool(risk_hard_limits_summary.get("allow_new_buy")),
        "risk_hard_limits_readable": bool(risk_hard_limits_summary),
    }


def build_team_gate_context_summary(policy_raw: Any, seat_budget_raw: Any) -> dict[str, Any] | None:
    return _build_team_gate_context_compact(policy_raw, seat_budget_raw)


def _build_rl_closure_readiness_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    readiness = raw.get("rl_closure_readiness") if isinstance(raw.get("rl_closure_readiness"), dict) else {}
    if not readiness:
        return None
    current_evidence = readiness.get("current_evidence") if isinstance(readiness.get("current_evidence"), dict) else {}
    return {
        "status": str(readiness.get("status") or ""),
        "reason": str(readiness.get("reason") or ""),
        "formal_mainline_change_allowed": bool(readiness.get("formal_mainline_change_allowed", False)),
        "step_c_review_ready": bool(readiness.get("step_c_review_ready", False)),
        "rl_feedback_policy": str(readiness.get("rl_feedback_policy") or ""),
        "must_hold_before_reward_project": [
            str(item) for item in (readiness.get("must_hold_before_reward_project") or []) if str(item).strip()
        ],
        "current_evidence": {
            "profitability_gate_status": str(current_evidence.get("profitability_gate_status") or ""),
            "profitability_gate_reason": str(current_evidence.get("profitability_gate_reason") or ""),
            "profitability_gate_core_horizons": [
                str(item) for item in (current_evidence.get("profitability_gate_core_horizons") or []) if str(item).strip()
            ],
            "homogeneity_research_gate_status": str(current_evidence.get("homogeneity_research_gate_status") or ""),
            "posterior_ready_for_governed_enforce": bool(current_evidence.get("posterior_ready_for_governed_enforce")),
            "posterior_step_c_review_ready": bool(current_evidence.get("posterior_step_c_review_ready")),
            "posterior_step_c_review_reason": str(current_evidence.get("posterior_step_c_review_reason") or ""),
            "posterior_step_c_review_summary_line": str(current_evidence.get("posterior_step_c_review_summary_line") or ""),
            "posterior_reason": str(current_evidence.get("posterior_reason") or ""),
            "posterior_windows_used": int(current_evidence.get("posterior_windows_used") or 0),
            "posterior_traders_ready_count": int(current_evidence.get("posterior_traders_ready_count") or 0),
            "behavior_blockers": [
                str(item) for item in (current_evidence.get("behavior_blockers") or []) if str(item).strip()
            ],
        },
    }


def _build_rl_step_c_system_review_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    local_shadow = raw.get("local_shadow") if isinstance(raw.get("local_shadow"), dict) else {}
    replacement_source_shadow = (
        raw.get("replacement_source_shadow") if isinstance(raw.get("replacement_source_shadow"), dict) else {}
    )
    bounded_transfer_review = (
        raw.get("bounded_transfer_review") if isinstance(raw.get("bounded_transfer_review"), dict) else {}
    )
    ranked_symbols_blocking_review = (
        raw.get("ranked_symbols_blocking_review")
        if isinstance(raw.get("ranked_symbols_blocking_review"), dict)
        else {}
    )
    system_review_gate = raw.get("system_review_gate") if isinstance(raw.get("system_review_gate"), dict) else {}
    evidence_refs = raw.get("evidence_refs") if isinstance(raw.get("evidence_refs"), dict) else {}
    artifacts = raw.get("artifacts") if isinstance(raw.get("artifacts"), dict) else {}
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


def _build_formal_evidence_base_summary(
    *,
    raw_inputs: dict[str, Any],
    rl_step_c_system_reviews: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    return {
        "offline_eval": _build_offline_eval_compact(raw_inputs.get("offline_eval")),
        "promotion_evidence": _build_promotion_evidence_compact(raw_inputs.get("promotion")),
        "stock_selection_quality": _build_stock_selection_quality_compact(raw_inputs.get("stock_selection_quality")),
        "style_fit_shadow_report": _build_style_fit_shadow_compact(raw_inputs.get("style_fit_shadow")),
        "held_action_score_report": _build_held_action_score_compact(raw_inputs.get("held_action_score")),
        "held_action_formal_candidate_evidence": _build_held_action_formal_candidate_evidence_compact(
            raw_inputs.get("held_action_formal_candidate_evidence")
        ),
        "held_action_same_direction_assist_apply_candidate_compare": build_held_action_same_direction_assist_apply_candidate_compare_summary(
            raw_inputs.get("held_action_same_direction_assist_apply_candidate_compare")
        ),
        "held_action_h3_independent_override_readiness": build_h3_independent_override_readiness_summary(
            raw_inputs.get("held_action_h3_independent_override_readiness")
        ),
        "held_quality_for_team_gate_shadow": build_held_quality_for_team_gate_shadow_summary(
            raw_inputs.get("held_quality_for_team_gate_shadow")
        ),
        "position_sizing_posterior": _build_position_sizing_posterior_compact(raw_inputs.get("position_sizing_posterior")),
        "profit_path": _build_profit_path_compact(raw_inputs.get("profit_path")),
        "rl_closure_readiness": _build_rl_closure_readiness_compact(raw_inputs.get("rootcause")),
        "team_gate_context": _build_team_gate_context_compact(
            raw_inputs.get("market_env_trader_weight_policy"),
            raw_inputs.get("team_seat_budget"),
        ),
        "upstream_selection_repair_priority_summary": build_upstream_selection_repair_priority_summary(
            raw_inputs.get("rootcause")
        ),
        "rl_step_c_system_reviews": rl_step_c_system_reviews,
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


def _add_held_action_formal_summary_fields(summary: dict[str, Any]) -> None:
    summary["held_action_same_direction_assist_gate"] = build_held_action_same_direction_assist_gate_summary(
        held_action_formal_candidate_evidence=summary.get("held_action_formal_candidate_evidence"),
        offline_eval=summary.get("offline_eval"),
        promotion_evidence=summary.get("promotion_evidence"),
        profit_path=summary.get("profit_path"),
        held_action_same_direction_assist_apply_candidate_compare=summary.get(
            "held_action_same_direction_assist_apply_candidate_compare"
        ),
    )
    summary["held_action_same_direction_assist_apply_request"] = build_held_action_same_direction_assist_apply_request_summary(
        held_action_same_direction_assist=summary.get("held_action_formal_candidate_evidence"),
        held_action_same_direction_assist_gate=summary.get("held_action_same_direction_assist_gate"),
        held_action_same_direction_assist_apply_candidate_compare=summary.get(
            "held_action_same_direction_assist_apply_candidate_compare"
        ),
    )
    summary["responsibility_layer_2_completion"] = build_responsibility_layer_2_completion_summary(
        style_fit_shadow_report=summary.get("style_fit_shadow_report"),
        held_action_score_report=summary.get("held_action_score_report"),
        held_action_formal_candidate_evidence=summary.get("held_action_formal_candidate_evidence"),
        held_action_same_direction_assist_gate=summary.get("held_action_same_direction_assist_gate"),
        held_action_same_direction_assist_apply_request=summary.get("held_action_same_direction_assist_apply_request"),
    )
    summary["held_action_h3_stage_completion"] = build_held_action_h3_stage_completion_summary(
        responsibility_layer_2_completion=summary.get("responsibility_layer_2_completion"),
        held_action_h3_independent_override_readiness=summary.get("held_action_h3_independent_override_readiness"),
        held_quality_for_team_gate_shadow=summary.get("held_quality_for_team_gate_shadow"),
    )


def _add_responsibility_layer_formal_summary_fields(
    summary: dict[str, Any],
    *,
    raw_inputs: dict[str, Any],
) -> None:
    summary["responsibility_layer_1_completion"] = build_responsibility_layer_1_completion_summary(
        stock_selection_quality=summary.get("stock_selection_quality"),
        style_fit_shadow_report=summary.get("style_fit_shadow_report"),
        upstream_selection_repair_priority=summary.get("upstream_selection_repair_priority_summary"),
    )
    summary["responsibility_layer_1_capability_handoff"] = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality=summary.get("stock_selection_quality"),
        style_fit_shadow_report=summary.get("style_fit_shadow_report"),
        upstream_selection_repair_priority=summary.get("upstream_selection_repair_priority_summary"),
        responsibility_layer_1_completion=summary.get("responsibility_layer_1_completion"),
        stock_selector_factor_matrix=raw_inputs.get("stock_selector_factor_matrix"),
        rl_step_c_effective_scores_system_review=summary.get("rl_step_c_effective_scores_system_review"),
        manual_review_ack=raw_inputs.get("manual_review_ack"),
    )
    _add_held_action_formal_summary_fields(summary)
    summary["responsibility_layer_3_completion"] = build_responsibility_layer_3_completion_summary(
        position_sizing_posterior=summary.get("position_sizing_posterior"),
    )
    summary["responsibility_layer_4_completion"] = build_responsibility_layer_4_completion_summary(
        team_gate_context=summary.get("team_gate_context"),
    )
    summary["responsibility_layer_5_completion"] = build_responsibility_layer_5_completion_summary(
        rl_closure_readiness=summary.get("rl_closure_readiness"),
    )
    summary["responsibility_layers_completion_overview"] = build_responsibility_layers_completion_overview(
        responsibility_layer_1_completion=summary.get("responsibility_layer_1_completion"),
        responsibility_layer_2_completion=summary.get("responsibility_layer_2_completion"),
        responsibility_layer_3_completion=summary.get("responsibility_layer_3_completion"),
        responsibility_layer_4_completion=summary.get("responsibility_layer_4_completion"),
        responsibility_layer_5_completion=summary.get("responsibility_layer_5_completion"),
        held_action_h3_stage_completion=summary.get("held_action_h3_stage_completion"),
        rl_step_c_system_reviews=summary.get("rl_step_c_system_reviews"),
    )


def _build_formal_evidence_summary_payload(
    *,
    raw_inputs: dict[str, Any],
) -> dict[str, Any]:
    rl_step_c_system_reviews = _build_rl_step_c_system_reviews_from_raw(
        raw_inputs.get("rl_step_c_system_reviews_by_field")
    )
    summary = _build_formal_evidence_base_summary(
        raw_inputs=raw_inputs,
        rl_step_c_system_reviews=rl_step_c_system_reviews,
    )
    _add_rl_step_c_formal_summary_fields(summary, rl_step_c_system_reviews=rl_step_c_system_reviews)
    _add_responsibility_layer_formal_summary_fields(summary, raw_inputs=raw_inputs)
    return summary


def _filter_formal_evidence_summary_sections(summary: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in summary.items() if isinstance(value, dict)}


def _build_formal_evidence_path_status(paths: dict[str, Path]) -> dict[str, str | None]:
    return {
        key: path.as_posix() if path.exists() else None
        for key, path in paths.items()
    }


def _load_formal_evidence_summary_inputs(
    input_root: str | Path,
) -> tuple[dict[str, Path], dict[str, Any]]:
    input_root_path = Path(input_root)
    paths = _formal_evidence_paths(input_root_path)
    return paths, _load_formal_evidence_raw_inputs(paths)


def build_formal_evidence_summary(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
) -> tuple[dict[str, Any], dict[str, str | None]]:
    paths, raw_inputs = _load_formal_evidence_summary_inputs(input_root)
    summary = _build_formal_evidence_summary_payload(raw_inputs=raw_inputs)
    return (
        _filter_formal_evidence_summary_sections(summary),
        _build_formal_evidence_path_status(paths),
    )

__all__ = [
    "DEFAULT_INPUT_ROOT",
    "build_formal_evidence_summary",
    "build_held_action_same_direction_assist_gate_summary",
    "build_held_action_same_direction_assist_apply_candidate_compare_summary",
    "build_held_action_same_direction_assist_apply_request_summary",
    "build_h3_independent_override_readiness_summary",
    "build_held_quality_for_team_gate_shadow_summary",
    "build_held_action_h3_stage_completion_summary",
    "build_team_gate_context_summary",
    "build_upstream_selection_repair_priority_summary",
    "build_responsibility_layer_1_completion_summary",
    "build_responsibility_layer_1_capability_handoff_summary",
    "build_responsibility_layer_2_completion_summary",
    "build_responsibility_layer_3_completion_summary",
    "build_responsibility_layer_4_completion_summary",
    "build_responsibility_layer_5_completion_summary",
    "build_responsibility_layers_completion_overview",
    "build_rl_step_c_next_apply_candidate_summary",
]
