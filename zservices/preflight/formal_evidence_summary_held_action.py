"""
文件路径：zservices/preflight/formal_evidence_summary_held_action.py
文件名：formal_evidence_summary_held_action.py
文件职责：压缩 held-action 事实、质量影子和 formal candidate 证据，供正式读板复用。
"""

from __future__ import annotations

from collections.abc import Mapping

from zservices.preflight.formal_evidence_summary_core_compacts import (
    _as_dict,
    _as_list,
    _build_compact_by_trader,
    _is_number,
)

JsonDict = dict[str, object]


def _json_int_or_raise(value: object, default: int = 0) -> int:
    candidate = value or default
    if not isinstance(candidate, (str, bytes, bytearray, int, float)):
        raise TypeError(f"expected JSON scalar for int conversion, got {type(candidate).__name__}")
    return int(candidate)


def _build_held_action_score_compact_row(item: Mapping[str, object]) -> JsonDict:
    return {
        "status": str(item.get("status") or ""),
        "held_action_count": _json_int_or_raise(item.get("held_action_count")),
        "score_0_1_mean": item.get("score_0_1_mean")
        if _is_number(item.get("score_0_1_mean"))
        else None,
        "action_hint_counts": item.get("action_hint_counts")
        if isinstance(item.get("action_hint_counts"), dict)
        else {},
    }


def _build_held_action_score_compact(raw: object) -> JsonDict | None:
    if not isinstance(raw, dict):
        return None
    summary = _as_dict(raw.get("summary"))
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "rl_visibility": str(raw.get("rl_visibility") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": _json_int_or_raise(summary.get("available_trader_count")),
        "held_action_count": _json_int_or_raise(summary.get("held_action_count")),
        "by_trader": _build_compact_by_trader(
            raw.get("per_trader"),
            _build_held_action_score_compact_row,
        ),
    }


def _build_held_action_formal_candidate_compact_row(item: Mapping[str, object]) -> JsonDict:
    return {
        "held_action_count": _json_int_or_raise(item.get("held_action_count")),
        "supervised_action_count": _json_int_or_raise(item.get("supervised_action_count")),
        "same_direction_count": _json_int_or_raise(item.get("same_direction_count")),
        "formal_candidate_allowed_count": _json_int_or_raise(
            item.get("formal_candidate_allowed_count")
        ),
        "rule_fallback_count": _json_int_or_raise(item.get("rule_fallback_count")),
        "model_readiness_counts": item.get("model_readiness_counts")
        if isinstance(item.get("model_readiness_counts"), dict)
        else {},
    }


def _build_held_action_formal_candidate_example_rows(
    raw: Mapping[str, object],
) -> list[JsonDict]:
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
                "same_direction_with_formal_plan": bool(
                    item.get("same_direction_with_formal_plan")
                ),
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
    readiness = _build_compact_by_trader(
        raw.get("same_direction_assist_readiness_by_trader"),
        lambda item: {
            "model_readiness": str(item.get("model_readiness") or ""),
            "same_direction_rate": item.get("same_direction_rate")
            if _is_number(item.get("same_direction_rate"))
            else None,
            "formal_candidate_allowed_rate": item.get("formal_candidate_allowed_rate")
            if _is_number(item.get("formal_candidate_allowed_rate"))
            else None,
            "supervised_action_rate": item.get("supervised_action_rate")
            if _is_number(item.get("supervised_action_rate"))
            else None,
        },
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "status": str(raw.get("status") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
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
            "formal_candidate_allowed_count": _json_int_or_raise(
                totals.get("formal_candidate_allowed_count")
            ),
            "rule_fallback_count": _json_int_or_raise(totals.get("rule_fallback_count")),
        },
        "by_trader": _build_compact_by_trader(
            raw.get("by_trader"),
            _build_held_action_formal_candidate_compact_row,
        ),
        "same_direction_assist_readiness_by_trader": readiness,
        "examples": _build_held_action_formal_candidate_example_rows(raw),
    }


SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_json_int_or_raise",
    "_build_held_action_score_compact_row",
    "_build_held_action_score_compact",
    "_build_held_action_formal_candidate_compact_row",
    "_build_held_action_formal_candidate_example_rows",
    "_build_held_action_formal_candidate_evidence_compact",
)
