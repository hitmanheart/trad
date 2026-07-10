"""
文件路径：zservices/preflight/formal_evidence_summary_held_action.py
文件名：formal_evidence_summary_held_action.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 held_action 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping

from zservices.preflight.formal_evidence_summary_core_compacts import (
    _as_dict,
    _as_list,
    _build_compact_by_trader,
    _is_number,
)
from zservices.preflight.formal_evidence_summary_profit import (
    _build_profitability_soft_gate_readout_fields,
    _extract_dominant_loss_layers,
    _extract_profit_loss_layer_summary,
)

JsonDict = dict[str, object]


def _json_int_or_raise(value: object, default: int = 0) -> int:
    candidate = value or default
    if not isinstance(candidate, (str, bytes, bytearray, int, float)):
        raise TypeError(f"expected JSON scalar for int conversion, got {type(candidate).__name__}")
    return int(candidate)


def _build_responsibility_layer_2_completion_summary(
    *,
    style_fit_shadow_report: Mapping[str, object] | None,
    held_action_score_report: Mapping[str, object] | None,
    held_action_formal_candidate_evidence: Mapping[str, object] | None,
    held_action_same_direction_assist_gate: Mapping[str, object] | None,
    held_action_same_direction_assist_apply_request: Mapping[str, object] | None,
) -> JsonDict:
    from zservices.preflight.formal_evidence_summary_layers import (
        build_responsibility_layer_2_completion_summary,
    )

    return build_responsibility_layer_2_completion_summary(
        style_fit_shadow_report=style_fit_shadow_report,
        held_action_score_report=held_action_score_report,
        held_action_formal_candidate_evidence=held_action_formal_candidate_evidence,
        held_action_same_direction_assist_gate=held_action_same_direction_assist_gate,
        held_action_same_direction_assist_apply_request=held_action_same_direction_assist_apply_request,
    )


def _build_held_action_score_compact_row(item: Mapping[str, object]) -> JsonDict:
    return {
        "status": str(item.get("status") or ""),
        "held_action_count": _json_int_or_raise(item.get("held_action_count")),
        "score_0_1_mean": item.get("score_0_1_mean") if _is_number(item.get("score_0_1_mean")) else None,
        "action_hint_counts": item.get("action_hint_counts") if isinstance(item.get("action_hint_counts"), dict) else {},
    }


def _build_held_action_score_compact(raw: object) -> JsonDict | None:
    if not isinstance(raw, dict):
        return None
    summary = _as_dict(raw.get("summary"))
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
        "available_trader_count": _json_int_or_raise(summary.get("available_trader_count")),
        "held_action_count": _json_int_or_raise(summary.get("held_action_count")),
        "by_trader": compact_by_trader,
    }


def _build_held_action_formal_candidate_compact_row(item: Mapping[str, object]) -> JsonDict:
    return {
        "held_action_count": _json_int_or_raise(item.get("held_action_count")),
        "supervised_action_count": _json_int_or_raise(item.get("supervised_action_count")),
        "same_direction_count": _json_int_or_raise(item.get("same_direction_count")),
        "formal_candidate_allowed_count": _json_int_or_raise(item.get("formal_candidate_allowed_count")),
        "rule_fallback_count": _json_int_or_raise(item.get("rule_fallback_count")),
        "model_readiness_counts": item.get("model_readiness_counts")
        if isinstance(item.get("model_readiness_counts"), dict)
        else {},
    }


def _build_held_action_readiness_compact_row(item: Mapping[str, object]) -> JsonDict:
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


def _build_held_action_formal_candidate_example_rows(raw: Mapping[str, object]) -> list[JsonDict]:
    examples: list[JsonDict] = []
    for item in _as_list(raw.get("examples")):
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
                "score_source_semantics": str(item.get("score_source_semantics") or ""),
                "score_source_human_read": str(item.get("score_source_human_read") or ""),
                "model_readiness": str(item.get("model_readiness") or ""),
            }
        )
        if len(examples) >= 3:
            break
    return examples


def _build_held_action_formal_candidate_evidence_compact(raw: object) -> JsonDict | None:
    if not isinstance(raw, dict):
        return None
    summary = _as_dict(raw.get("summary"))
    totals = _as_dict(raw.get("totals"))
    compact_by_trader = _build_compact_by_trader(
        raw.get("by_trader"),
        _build_held_action_formal_candidate_compact_row,
    )
    compact_readiness_by_trader = _build_compact_by_trader(
        raw.get("same_direction_assist_readiness_by_trader"),
        _build_held_action_readiness_compact_row,
    )
    h2_readiness_summary = _as_dict(raw.get("h2_readiness_summary"))
    same_direction_assist_stage_by_trader = _as_dict(raw.get("same_direction_assist_stage_by_trader"))
    h2_candidate_by_trader = _as_dict(raw.get("h2_candidate_by_trader"))
    formal_disabled_with_reason_by_trader = _as_dict(raw.get("formal_disabled_with_reason_by_trader"))
    eligible_traders = _as_list(h2_readiness_summary.get("eligible_traders"))
    blocked_traders = _as_list(h2_readiness_summary.get("blocked_traders"))
    reason_by_trader = _as_dict(h2_readiness_summary.get("reason_by_trader"))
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
            "dates_scanned": _json_int_or_raise(totals.get("dates_scanned")),
            "dates_with_held_actions": _json_int_or_raise(totals.get("dates_with_held_actions")),
            "held_action_count": _json_int_or_raise(totals.get("held_action_count")),
            "supervised_action_count": _json_int_or_raise(totals.get("supervised_action_count")),
            "same_direction_count": _json_int_or_raise(totals.get("same_direction_count")),
            "formal_candidate_allowed_count": _json_int_or_raise(totals.get("formal_candidate_allowed_count")),
            "rule_fallback_count": _json_int_or_raise(totals.get("rule_fallback_count")),
        },
        "by_trader": compact_by_trader,
        "same_direction_assist_stage_by_trader": {
            str(key): str(value or "")
            for key, value in same_direction_assist_stage_by_trader.items()
        },
        "h2_candidate_by_trader": {
            str(key): bool(value)
            for key, value in h2_candidate_by_trader.items()
        },
        "formal_disabled_with_reason_by_trader": {
            str(key): str(value or "")
            for key, value in formal_disabled_with_reason_by_trader.items()
        },
        "h2_readiness_summary": {
            "current_stage": str(h2_readiness_summary.get("current_stage") or ""),
            "next_stage": str(h2_readiness_summary.get("next_stage") or ""),
            "uniform_contract_required": bool(h2_readiness_summary.get("uniform_contract_required")),
            "apply_mode": str(h2_readiness_summary.get("apply_mode") or ""),
            "eligible_trader_count": _json_int_or_raise(h2_readiness_summary.get("eligible_trader_count")),
            "eligible_traders": [
                str(item or "") for item in eligible_traders if str(item or "")
            ],
            "blocked_traders": [
                str(item or "") for item in blocked_traders if str(item or "")
            ],
            "reason_by_trader": {
                str(key): str(value or "")
                for key, value in reason_by_trader.items()
            },
        },
        "same_direction_assist_readiness_by_trader": compact_readiness_by_trader,
        "examples": _build_held_action_formal_candidate_example_rows(raw),
    }


def build_held_action_same_direction_assist_apply_candidate_compare_summary(raw: object) -> JsonDict | None:
    if not isinstance(raw, dict):
        return None
    evidence_refs = _as_dict(raw.get("evidence_refs"))
    candidate_compare = _as_dict(raw.get("candidate_compare"))
    artifacts = _as_dict(raw.get("artifacts"))
    soft_gate_readout = _as_dict(raw.get("soft_gate_readout"))
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "status": str(raw.get("status") or ""),
        "field": str(raw.get("field") or ""),
        "system_review_status": str(raw.get("system_review_status") or ""),
        "formal_apply_candidate_allowed": bool(raw.get("formal_apply_candidate_allowed")),
        "blocking_reason": str(raw.get("blocking_reason") or ""),
        "headline": str(raw.get("headline") or ""),
        "rollback_plan": str(raw.get("rollback_plan") or ""),
        "hard_blockers": [str(item or "") for item in _as_list(raw.get("hard_blockers")) if str(item or "")],
        "compare_failures": [str(item or "") for item in _as_list(raw.get("compare_failures")) if str(item or "")],
        "pending_reasons": [str(item or "") for item in _as_list(raw.get("pending_reasons")) if str(item or "")],
        "soft_warnings": [str(item or "") for item in _as_list(raw.get("soft_warnings")) if str(item or "")],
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
                str(item or "") for item in _as_list(soft_gate_readout.get("must_not_read_as")) if str(item or "")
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
                for item in _as_list(candidate_compare.get("new_dominant_loss_layers"))
                if str(item or "")
            ],
            "warning_flags": [
                str(item or "") for item in _as_list(candidate_compare.get("warning_flags")) if str(item or "")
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


def _held_action_compare_blocked_by_advisory_only(compare: Mapping[str, object]) -> bool:
    compare_status = str(compare.get("system_review_status") or "")
    compare_candidate = _as_dict(compare.get("candidate_compare"))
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


def build_held_action_same_direction_assist_apply_request_summary(
    *,
    held_action_same_direction_assist: Mapping[str, object] | None,
    held_action_same_direction_assist_gate: Mapping[str, object] | None,
    held_action_same_direction_assist_apply_candidate_compare: Mapping[str, object] | None,
) -> JsonDict | None:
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


def build_held_action_h3_stage_completion_summary(
    *,
    responsibility_layer_2_completion: Mapping[str, object] | None,
    held_action_h3_independent_override_readiness: Mapping[str, object] | None,
    held_quality_for_team_gate_shadow: Mapping[str, object] | None,
) -> JsonDict:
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
    h3_responsibility_handoff_admission = _as_dict(
        h3_readiness.get("responsibility_handoff_admission_review")
    )
    h3_precheck = _as_dict(
        h3_responsibility_handoff_admission.get("formal_apply_precheck_minimal_checklist")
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
            for item in _as_list(h3_readiness.get("global_blockers"))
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


def build_held_action_same_direction_assist_gate_summary(
    *,
    held_action_formal_candidate_evidence: Mapping[str, object] | None,
    offline_eval: Mapping[str, object] | None,
    promotion_evidence: Mapping[str, object] | None,
    profit_path: Mapping[str, object] | None,
    held_action_same_direction_assist_apply_candidate_compare: Mapping[str, object] | None = None,
) -> JsonDict:
    held = held_action_formal_candidate_evidence if isinstance(held_action_formal_candidate_evidence, dict) else {}
    offline = offline_eval if isinstance(offline_eval, dict) else {}
    promotion = promotion_evidence if isinstance(promotion_evidence, dict) else {}
    profit = profit_path if isinstance(profit_path, dict) else {}
    compare = (
        held_action_same_direction_assist_apply_candidate_compare
        if isinstance(held_action_same_direction_assist_apply_candidate_compare, dict)
        else {}
    )

    h2_readiness_summary = _as_dict(held.get("h2_readiness_summary"))
    by_trader = _as_dict(held.get("by_trader"))
    eligible_trader_values = _as_list(h2_readiness_summary.get("eligible_traders")) or _as_list(held.get("eligible_traders"))
    eligible_traders = [str(item or "") for item in eligible_trader_values if str(item or "")]
    if not eligible_traders and by_trader:
        eligible_traders = [
            str(trader)
            for trader, item in by_trader.items()
            if isinstance(item, dict) and bool(item.get("h2_candidate"))
        ]
    blocked_trader_values = _as_list(h2_readiness_summary.get("blocked_traders")) or _as_list(held.get("blocked_traders"))
    blocked_traders = [str(item or "") for item in blocked_trader_values if str(item or "")]
    if not blocked_traders and by_trader:
        blocked_traders = [
            str(trader)
            for trader, item in by_trader.items()
            if isinstance(item, dict) and not bool(item.get("h2_candidate"))
        ]
    promotion_rec = _as_dict(promotion.get("recommendation"))
    profitability_gate = _as_dict(promotion.get("profitability_gate"))
    execution_sanity = _as_dict(promotion.get("execution_sanity"))
    promotion_blockers = [str(item or "") for item in _as_list(promotion_rec.get("blockers")) if str(item or "")]
    profit_loss_layer_summary = _extract_profit_loss_layer_summary(profit)
    dominant_loss_layers = _extract_dominant_loss_layers(profit, profit_loss_layer_summary)
    profit_aggregate = _as_dict(profit.get("aggregate"))
    loss_layer_aggregate = _as_dict(profit_loss_layer_summary.get("aggregate"))
    attribution_source = profit_aggregate or loss_layer_aggregate
    loss_layer_attribution: dict[str, JsonDict] = {}
    for layer in dominant_loss_layers:
        layer_payload = _as_dict(attribution_source.get(layer))
        loss_layer_attribution[layer] = {
            "status": str(layer_payload.get("status") or ""),
            "loss_signal": str(layer_payload.get("loss_signal") or ""),
            "metric_key": str(layer_payload.get("metric_key") or ""),
            "metric_value": layer_payload.get("metric_value"),
            "headline": str(layer_payload.get("headline") or ""),
        }

    structural_ready = bool(eligible_traders)
    offline_by_trader = _as_dict(offline.get("by_trader"))
    offline_results = _as_dict(offline.get("results"))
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


def _add_held_action_formal_summary_fields(summary: dict[str, object]) -> None:
    summary["held_action_same_direction_assist_gate"] = build_held_action_same_direction_assist_gate_summary(
        held_action_formal_candidate_evidence=_as_dict(summary.get("held_action_formal_candidate_evidence")),
        offline_eval=_as_dict(summary.get("offline_eval")),
        promotion_evidence=_as_dict(summary.get("promotion_evidence")),
        profit_path=_as_dict(summary.get("profit_path")),
        held_action_same_direction_assist_apply_candidate_compare=_as_dict(
            summary.get("held_action_same_direction_assist_apply_candidate_compare")
        ),
    )
    summary["held_action_same_direction_assist_apply_request"] = build_held_action_same_direction_assist_apply_request_summary(
        held_action_same_direction_assist=_as_dict(summary.get("held_action_formal_candidate_evidence")),
        held_action_same_direction_assist_gate=_as_dict(summary.get("held_action_same_direction_assist_gate")),
        held_action_same_direction_assist_apply_candidate_compare=_as_dict(
            summary.get("held_action_same_direction_assist_apply_candidate_compare")
        ),
    )
    summary["responsibility_layer_2_completion"] = _build_responsibility_layer_2_completion_summary(
        style_fit_shadow_report=_as_dict(summary.get("style_fit_shadow_report")),
        held_action_score_report=_as_dict(summary.get("held_action_score_report")),
        held_action_formal_candidate_evidence=_as_dict(summary.get("held_action_formal_candidate_evidence")),
        held_action_same_direction_assist_gate=_as_dict(summary.get("held_action_same_direction_assist_gate")),
        held_action_same_direction_assist_apply_request=_as_dict(summary.get("held_action_same_direction_assist_apply_request")),
    )
    summary["held_action_h3_stage_completion"] = build_held_action_h3_stage_completion_summary(
        responsibility_layer_2_completion=_as_dict(summary.get("responsibility_layer_2_completion")),
        held_action_h3_independent_override_readiness=_as_dict(summary.get("held_action_h3_independent_override_readiness")),
        held_quality_for_team_gate_shadow=_as_dict(summary.get("held_quality_for_team_gate_shadow")),
    )





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_json_int_or_raise",
    "_build_held_action_score_compact_row",
    "_build_responsibility_layer_2_completion_summary",
    "_build_held_action_score_compact",
    "_build_held_action_formal_candidate_compact_row",
    "_build_held_action_readiness_compact_row",
    "_build_held_action_formal_candidate_example_rows",
    "_build_held_action_formal_candidate_evidence_compact",
    "build_held_action_same_direction_assist_apply_candidate_compare_summary",
    "_held_action_compare_blocked_by_advisory_only",
    "build_held_action_same_direction_assist_apply_request_summary",
    "build_held_action_h3_stage_completion_summary",
    "build_held_action_same_direction_assist_gate_summary",
    "_add_held_action_formal_summary_fields",
)
