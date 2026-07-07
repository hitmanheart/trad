"""
文件路径：zservices/preflight/formal_evidence_summary_payload.py
文件名：formal_evidence_summary_payload.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 payload 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict

from zservices.preflight.formal_evidence_summary_core_compacts import (
    _build_offline_eval_compact,
    _build_promotion_evidence_compact,
    _build_stock_selection_quality_compact,
    _build_style_fit_shadow_compact,
)
from zservices.preflight.formal_evidence_summary_held_action import (
    _build_held_action_formal_candidate_evidence_compact,
    _build_held_action_score_compact,
    build_held_action_same_direction_assist_apply_candidate_compare_summary,
)
from zservices.preflight.formal_evidence_summary_layers import (
    _add_responsibility_layer_formal_summary_fields,
)
from zservices.preflight.formal_evidence_summary_profit import _build_profit_path_compact
from zservices.preflight.formal_evidence_summary_step_c import (
    _add_rl_step_c_formal_summary_fields,
    _build_rl_step_c_system_reviews_from_raw,
    build_upstream_selection_repair_priority_summary,
)
from zservices.preflight.formal_evidence_summary_team_gate import (
    _build_position_sizing_posterior_compact,
    _build_team_gate_context_compact,
)
from zservices.preflight.formal_evidence_summary_utils import (
    _build_formal_evidence_path_status,
    _filter_formal_evidence_summary_sections,
    _load_formal_evidence_summary_inputs,
)
from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_independent_override_readiness_summary,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)

DEFAULT_INPUT_ROOT = Path("runtime_data")

JsonObject = dict[str, object]


class RlClosureCurrentEvidenceCompact(TypedDict):
    profitability_gate_status: str
    profitability_gate_reason: str
    profitability_gate_core_horizons: list[str]
    homogeneity_research_gate_status: str
    posterior_ready_for_governed_enforce: bool
    posterior_step_c_review_ready: bool
    posterior_step_c_review_reason: str
    posterior_step_c_review_summary_line: str
    posterior_reason: str
    posterior_windows_used: int
    posterior_traders_ready_count: int
    behavior_blockers: list[str]


class RlClosureReadinessCompact(TypedDict):
    status: str
    reason: str
    formal_mainline_change_allowed: bool
    step_c_review_ready: bool
    rl_feedback_policy: str
    must_hold_before_reward_project: list[str]
    current_evidence: RlClosureCurrentEvidenceCompact


def _as_dict(value: object) -> JsonObject:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _int_value(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _build_rl_closure_readiness_compact(raw: object) -> RlClosureReadinessCompact | None:
    if not isinstance(raw, dict):
        return None
    readiness = _as_dict(raw.get("rl_closure_readiness"))
    if not readiness:
        return None
    current_evidence = _as_dict(readiness.get("current_evidence"))
    out: RlClosureReadinessCompact = {
        "status": str(readiness.get("status") or ""),
        "reason": str(readiness.get("reason") or ""),
        "formal_mainline_change_allowed": bool(readiness.get("formal_mainline_change_allowed", False)),
        "step_c_review_ready": bool(readiness.get("step_c_review_ready", False)),
        "rl_feedback_policy": str(readiness.get("rl_feedback_policy") or ""),
        "must_hold_before_reward_project": [
            str(item) for item in _as_list(readiness.get("must_hold_before_reward_project")) if str(item).strip()
        ],
        "current_evidence": {
            "profitability_gate_status": str(current_evidence.get("profitability_gate_status") or ""),
            "profitability_gate_reason": str(current_evidence.get("profitability_gate_reason") or ""),
            "profitability_gate_core_horizons": [
                str(item) for item in _as_list(current_evidence.get("profitability_gate_core_horizons")) if str(item).strip()
            ],
            "homogeneity_research_gate_status": str(current_evidence.get("homogeneity_research_gate_status") or ""),
            "posterior_ready_for_governed_enforce": bool(current_evidence.get("posterior_ready_for_governed_enforce")),
            "posterior_step_c_review_ready": bool(current_evidence.get("posterior_step_c_review_ready")),
            "posterior_step_c_review_reason": str(current_evidence.get("posterior_step_c_review_reason") or ""),
            "posterior_step_c_review_summary_line": str(current_evidence.get("posterior_step_c_review_summary_line") or ""),
            "posterior_reason": str(current_evidence.get("posterior_reason") or ""),
            "posterior_windows_used": _int_value(current_evidence.get("posterior_windows_used")),
            "posterior_traders_ready_count": _int_value(current_evidence.get("posterior_traders_ready_count")),
            "behavior_blockers": [
                str(item) for item in _as_list(current_evidence.get("behavior_blockers")) if str(item).strip()
            ],
        },
    }
    return out


def _build_formal_evidence_base_summary(
    *,
    raw_inputs: Mapping[str, object],
    rl_step_c_system_reviews: Mapping[str, JsonObject],
) -> JsonObject:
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
            _as_dict(raw_inputs.get("held_action_h3_independent_override_readiness"))
        ),
        "held_quality_for_team_gate_shadow": build_held_quality_for_team_gate_shadow_summary(
            _as_dict(raw_inputs.get("held_quality_for_team_gate_shadow"))
        ),
        "position_sizing_posterior": _build_position_sizing_posterior_compact(raw_inputs.get("position_sizing_posterior")),
        "profit_path": _build_profit_path_compact(raw_inputs.get("profit_path")),
        "rl_closure_readiness": _build_rl_closure_readiness_compact(raw_inputs.get("rootcause")),
        "team_gate_context": _build_team_gate_context_compact(
            raw_inputs.get("market_env_trader_weight_policy"),
            raw_inputs.get("team_seat_budget"),
        ),
        "upstream_selection_repair_priority_summary": build_upstream_selection_repair_priority_summary(
            _as_dict(raw_inputs.get("rootcause"))
        ),
        "rl_step_c_system_reviews": rl_step_c_system_reviews,
    }


def _build_formal_evidence_summary_payload(
    *,
    raw_inputs: Mapping[str, object],
) -> JsonObject:
    rl_step_c_system_reviews = _build_rl_step_c_system_reviews_from_raw(
        _as_dict(raw_inputs.get("rl_step_c_system_reviews_by_field"))
    )
    summary = _build_formal_evidence_base_summary(
        raw_inputs=raw_inputs,
        rl_step_c_system_reviews=rl_step_c_system_reviews,
    )
    _add_rl_step_c_formal_summary_fields(summary, rl_step_c_system_reviews=rl_step_c_system_reviews)
    _add_responsibility_layer_formal_summary_fields(summary, raw_inputs=dict(raw_inputs))
    return summary


def build_formal_evidence_summary(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
) -> tuple[JsonObject, dict[str, str | None]]:
    paths, raw_inputs = _load_formal_evidence_summary_inputs(input_root)
    summary = _build_formal_evidence_summary_payload(raw_inputs=raw_inputs)
    return (
        _filter_formal_evidence_summary_sections(summary),
        _build_formal_evidence_path_status(paths),
    )


SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_as_dict",
    "_as_list",
    "_int_value",
    "_build_rl_closure_readiness_compact",
    "_build_formal_evidence_base_summary",
    "_build_formal_evidence_summary_payload",
    "build_formal_evidence_summary",
)
