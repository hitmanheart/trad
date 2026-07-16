# 文件路径：tools/stock_selector_quality_repair_priority_plan_helpers.py
# 文件名：stock_selector_quality_repair_priority_plan_helpers.py
# 文件职责：承接 selector repair priority plan 的只读状态判定与 recommendation row 组装 helper。

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)
from tools.stock_selector_quality_repair_flow_helpers import (
    _build_priority_repair_summary_line,
    _delta_materiality,
    _extract_final_score_row,
    _normalize_trader_key,
    _resolve_existing_report_path,
    _weighted_top10_from_quality_payload,
)
from tools.stock_selector_quality_repair_presets import (
    _TRADER_FEATURE_SCOPE_PRIORITY_PRESETS,
    _TRADER_LABEL_DOMAIN_PRIORITY_PRESETS,
    _TRADER_RESEARCH_LABEL_DOMAIN_PRIORITY_PRESETS,
    FEATURE_SCOPE_EXPERIMENT_PRESETS,
    PAIRED_CONTROL_BASELINE_ROLE,
    RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS,
    TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS,
    _normalize_feature_scope_spec_by_trader,
)

SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD = 0.002
SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD = 0.001


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _priority_repair_record_targets_trader(record: dict[str, Any], trader_type: str) -> bool:
    return trader_type in [str(item).strip() for item in list(record.get("target_traders") or [])]


def _collect_priority_repair_pending_matches(
    *,
    pending_rows: list[dict[str, Any]],
    trader_type: str,
    preset_code: str,
    research_label_preset_code: str,
    priority_label_preset_code: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    matching_pending = [
        item
        for item in pending_rows
        if isinstance(item, dict)
        and str(item.get("feature_scope_experiment") or "").strip() == preset_code
        and _priority_repair_record_targets_trader(item, trader_type)
    ]
    matching_research_label_pending = [
        item
        for item in pending_rows
        if isinstance(item, dict)
        and research_label_preset_code
        and str(
            item.get("research_only_label_domain_experiment")
            or item.get("label_domain_experiment")
            or ""
        ).strip()
        == research_label_preset_code
        and _priority_repair_record_targets_trader(item, trader_type)
    ]
    matching_label_domain_pending = [
        item
        for item in pending_rows
        if isinstance(item, dict)
        and priority_label_preset_code
        and str(
            item.get("trader_label_domain_experiment")
            or item.get("label_domain_experiment")
            or ""
        ).strip()
        == priority_label_preset_code
        and _priority_repair_record_targets_trader(item, trader_type)
    ]
    return matching_pending, matching_label_domain_pending, matching_research_label_pending


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_priority_repair_record_quality_payload(*, runtime_dir: Path, record: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(record.get("stock_selection_quality_history_path") or "").strip()
    resolved = _resolve_existing_report_path(runtime_dir=runtime_dir, raw_path=raw_path)
    payload = _safe_read_json(resolved) if isinstance(resolved, Path) else None
    return dict(payload or {})


def _build_priority_repair_plan(
    *,
    runtime_dir: Path,
    as_of_date: str,
    rootcause_payload: dict[str, Any] | None,
    factor_matrix_payload: dict[str, Any] | None,
    current_label_domain_experiment: str = "",
    current_adopt_readiness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    quality_section = _as_dict(_as_dict(rootcause_payload).get("quality_section"))
    priority_payload = _as_dict(quality_section.get("upstream_selection_repair_priority"))
    priority_rows = _as_list(priority_payload.get("priority_rows"))
    current_scopes, current_label_versions = _resolve_priority_repair_current_production(
        runtime_dir=runtime_dir,
        factor_matrix_payload=factor_matrix_payload,
    )
    factor_matrix = _as_dict(factor_matrix_payload)
    pending_rows = [item for item in _as_list(factor_matrix.get("pending_review_experiments")) if isinstance(item, dict)]
    raw_experiment_rows = _as_list(factor_matrix.get("experiment_records"))
    experiment_rows = [item for item in raw_experiment_rows if isinstance(item, dict)]
    recommendations: list[dict[str, Any]] = []
    focus_order: list[str] = []
    for row in priority_rows:
        if not isinstance(row, dict):
            continue
        recommendation, focus_trader = _build_priority_repair_recommendation_from_priority_row(
            runtime_dir=runtime_dir,
            as_of_date=as_of_date,
            priority_row=row,
            current_scopes=current_scopes,
            current_label_versions=current_label_versions,
            pending_rows=pending_rows,
            experiment_rows=experiment_rows,
            current_label_domain_experiment=current_label_domain_experiment,
            current_adopt_readiness=current_adopt_readiness,
        )
        if recommendation is None:
            continue
        recommendations.append(recommendation)
        if focus_trader:
            focus_order.append(focus_trader)
    return {
        "status": _resolve_priority_repair_plan_status(recommendations),
        "source": "fix_jiaqiang_stage1_rootcause + stock_selector_factor_matrix",
        "summary_line": _build_priority_repair_summary_line(recommendations),
        "focus_order": focus_order,
        "recommendations": recommendations,
    }


def _build_priority_repair_paired_delta_summary(
    *,
    runtime_dir: Path,
    candidate_record: dict[str, Any],
    trader_type: str,
    experiment_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    pair_id = str(candidate_record.get("paired_control_run_id") or "").strip()
    if not pair_id:
        return {"status": "missing", "reason": "missing_paired_control_run_id"}
    baseline_record = next(
        (
            item
            for item in experiment_rows
            if isinstance(item, dict)
            and str(item.get("paired_control_run_id") or "").strip() == pair_id
            and str(item.get("paired_control_role") or "").strip() == PAIRED_CONTROL_BASELINE_ROLE
        ),
        None,
    )
    if not isinstance(baseline_record, dict):
        return {"status": "missing", "reason": "missing_baseline_shared_record", "paired_control_run_id": pair_id}

    baseline_quality = _load_priority_repair_record_quality_payload(runtime_dir=runtime_dir, record=baseline_record)
    candidate_quality = _load_priority_repair_record_quality_payload(runtime_dir=runtime_dir, record=candidate_record)
    baseline_score = _weighted_top10_from_quality_payload(baseline_quality, trader_type)
    candidate_score = _weighted_top10_from_quality_payload(candidate_quality, trader_type)
    base_value = _safe_float_or_none(baseline_score.get("weighted_top10_avg_return"))
    cand_value = _safe_float_or_none(candidate_score.get("weighted_top10_avg_return"))
    baseline_final = _extract_final_score_row(
        baseline_record.get("final_score_layer") if isinstance(baseline_record.get("final_score_layer"), dict) else {},
        trader_type,
    )
    candidate_final = _extract_final_score_row(
        candidate_record.get("final_score_layer") if isinstance(candidate_record.get("final_score_layer"), dict) else {},
        trader_type,
    )
    baseline_total = _safe_float_or_none(baseline_final.get("weighted_total_score"))
    candidate_total = _safe_float_or_none(candidate_final.get("weighted_total_score"))
    delta = None if base_value is None or cand_value is None else float(cand_value - base_value)
    total_delta = None if baseline_total is None or candidate_total is None else float(candidate_total - baseline_total)

    return {
        "status": _priority_repair_delta_status(delta),
        "paired_control_run_id": pair_id,
        "baseline_run_id": str(baseline_record.get("run_id") or ""),
        "candidate_run_id": str(candidate_record.get("run_id") or ""),
        "candidate_generated_at": str(candidate_record.get("generated_at") or ""),
        "baseline_weighted_top10_avg_return": base_value,
        "candidate_weighted_top10_avg_return": cand_value,
        "delta_weighted_top10_avg_return": delta,
        "baseline_weighted_total_score": baseline_total,
        "candidate_weighted_total_score": candidate_total,
        "delta_weighted_total_score": total_delta,
        "top10_delta_materiality": _delta_materiality(delta, SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD),
        "total_score_delta_materiality": _delta_materiality(
            total_delta,
            SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD,
        ),
        "candidate_record_status": str(candidate_record.get("record_status") or ""),
        "candidate_reference_kind": str(candidate_record.get("reference_kind") or ""),
        "candidate_can_support_formal_adopt": bool(candidate_record.get("can_support_formal_adopt")),
        "candidate_feature_scope_experiment": str(candidate_record.get("feature_scope_experiment") or ""),
        "candidate_label_domain_experiment": str(candidate_record.get("label_domain_experiment") or ""),
        "candidate_trader_label_domain_experiment": str(candidate_record.get("trader_label_domain_experiment") or ""),
        "candidate_research_only_label_domain_experiment": str(
            candidate_record.get("research_only_label_domain_experiment") or ""
        ),
        "baseline_by_horizon": _as_dict(baseline_score.get("top10_avg_return_by_horizon")),
        "candidate_by_horizon": _as_dict(candidate_score.get("top10_avg_return_by_horizon")),
    }


def _build_priority_repair_review_context(
    *,
    trader_type: str,
    preset_code: str,
    research_label_preset_code: str,
    priority_label_preset_code: str,
    pending_rows: list[dict[str, Any]],
    experiment_rows: list[dict[str, Any]],
    runtime_dir: Path,
) -> dict[str, Any]:
    matching_pending, matching_label_domain_pending, matching_research_label_pending = (
        _collect_priority_repair_pending_matches(
            pending_rows=pending_rows,
            trader_type=trader_type,
            preset_code=preset_code,
            research_label_preset_code=research_label_preset_code,
            priority_label_preset_code=priority_label_preset_code,
        )
    )
    matching_history = [
        item
        for item in experiment_rows
        if isinstance(item, dict)
        and str(item.get("feature_scope_experiment") or "").strip() == preset_code
        and _priority_repair_record_targets_trader(item, trader_type)
    ]
    matching_review_records = _dedupe_priority_repair_review_records(
        matching_pending,
        matching_label_domain_pending,
        matching_research_label_pending,
    )
    paired_delta_summaries = [
        _build_priority_repair_paired_delta_summary(
            candidate_record=item,
            trader_type=trader_type,
            experiment_rows=experiment_rows,
            runtime_dir=runtime_dir,
        )
        for item in matching_review_records
    ]
    latest_scope_summary = _resolve_priority_repair_latest_scope_summary(
        paired_delta_summaries=paired_delta_summaries,
        preset_code=preset_code,
    )
    review_state = _analyze_priority_repair_review_state(
        paired_delta_summaries=paired_delta_summaries,
        matching_pending=matching_pending,
        priority_label_preset_code=priority_label_preset_code,
    )
    return {
        "matching_pending": matching_pending,
        "matching_label_domain_pending": matching_label_domain_pending,
        "matching_research_label_pending": matching_research_label_pending,
        "matching_history": matching_history,
        "matching_review_records": matching_review_records,
        "paired_delta_summaries": paired_delta_summaries,
        "latest_scope_summary": latest_scope_summary,
        "review_state": review_state,
    }


def _resolve_priority_repair_status_from_context(
    *,
    target_scope_id: str,
    current_scope_id: str,
    label_context: dict[str, Any],
    review_context: dict[str, Any],
) -> tuple[str, str, list[dict[str, Any]]]:
    matching_pending = [item for item in _as_list(review_context.get("matching_pending")) if isinstance(item, dict)]
    matching_label_domain_pending = [
        item for item in _as_list(review_context.get("matching_label_domain_pending")) if isinstance(item, dict)
    ]
    latest_scope_summary = _as_dict(review_context.get("latest_scope_summary"))
    review_state = _as_dict(review_context.get("review_state"))
    old_scope_evidence_insufficient = bool(review_state.get("old_scope_evidence_insufficient"))
    weak_or_noise_label_pending = [
        item for item in _as_list(review_state.get("weak_or_noise_label_pending")) if isinstance(item, dict)
    ]
    research_positive_pending = [
        item for item in _as_list(review_state.get("research_positive_pending")) if isinstance(item, dict)
    ]
    production_candidate_pending = [
        item for item in _as_list(review_state.get("production_candidate_pending")) if isinstance(item, dict)
    ]
    positive_pending = [item for item in _as_list(review_state.get("positive_pending")) if isinstance(item, dict)]
    recommendation_status = _resolve_priority_repair_recommendation_status(
        active_scope_match=bool(target_scope_id and current_scope_id == target_scope_id),
        active_label_match=bool(label_context.get("active_label_match")),
        latest_scope_summary=latest_scope_summary,
        production_candidate_pending=production_candidate_pending,
        research_positive_pending=research_positive_pending,
        weak_or_noise_label_pending=weak_or_noise_label_pending,
        positive_pending=positive_pending,
        old_scope_evidence_insufficient=old_scope_evidence_insufficient,
        matching_pending=matching_pending,
        matching_label_domain_pending=matching_label_domain_pending,
    )
    old_scope_evidence_status = (
        "old_pending_evidence_insufficient"
        if old_scope_evidence_insufficient and recommendation_status != "already_active_in_production"
        else "usable_or_not_applicable"
    )
    return recommendation_status, old_scope_evidence_status, production_candidate_pending


def _resolve_priority_repair_current_production(
    *,
    runtime_dir: Path,
    factor_matrix_payload: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    current_prod = _as_dict(_as_dict(factor_matrix_payload).get("current_production"))
    current_scopes = _as_dict(current_prod.get("feature_scope_by_trader"))
    current_label_versions = _as_dict(current_prod.get("label_version_by_trader"))
    if current_label_versions:
        return current_scopes, current_label_versions
    registry_payload = _safe_read_json(runtime_dir / "stock_selector_registry__global.json")
    registry_current = _as_dict(_as_dict(registry_payload).get("current"))
    registry_metadata = _as_dict(registry_current.get("metadata"))
    current_label_versions = _as_dict(registry_metadata.get("label_version_by_trader"))
    if not current_scopes:
        current_scopes = _as_dict(registry_metadata.get("feature_scope_by_trader"))
    return current_scopes, current_label_versions


def _dedupe_priority_repair_review_records(*record_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    matching_review_records: list[dict[str, Any]] = []
    seen_review_record_keys: set[str] = set()
    for item in [record for group in record_groups for record in group]:
        if not isinstance(item, dict):
            continue
        key = str(item.get("dedupe_key") or item.get("run_id") or id(item)).strip()
        if key in seen_review_record_keys:
            continue
        seen_review_record_keys.add(key)
        matching_review_records.append(item)
    return matching_review_records


def _priority_repair_delta_status(delta: float | None) -> str:
    if delta is None:
        return "missing"
    if delta < 0.0:
        return "negative"
    if delta > 0.0:
        return "positive"
    return "flat"


def _build_priority_repair_label_context(*, trader_type: str, current_label_versions: dict[str, str]) -> dict[str, Any]:
    research_label_preset_code = str(_TRADER_RESEARCH_LABEL_DOMAIN_PRIORITY_PRESETS.get(trader_type) or "").strip()
    priority_label_preset_code = str(_TRADER_LABEL_DOMAIN_PRIORITY_PRESETS.get(trader_type) or "").strip()
    priority_label_preset = dict(TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(priority_label_preset_code) or {})
    priority_label_overrides = dict(priority_label_preset.get("label_spec_overrides_by_trader") or {})
    priority_label_family = str((priority_label_overrides.get(trader_type) or {}).get("label_family") or "").strip()
    current_label_version = str(current_label_versions.get(trader_type) or "").strip()
    active_label_match = bool(
        priority_label_preset_code == "selector_opportunistic_style_horizon_weighting_v1"
        and priority_label_family
        and priority_label_family in current_label_version
    )
    return {
        "research_label_preset_code": research_label_preset_code,
        "priority_label_preset_code": priority_label_preset_code,
        "priority_label_family": priority_label_family,
        "current_label_version": current_label_version,
        "active_label_match": active_label_match,
    }


def _build_priority_repair_followup_command_context(
    *,
    as_of_date: str,
    trader_type: str,
    research_label_preset_code: str,
    recommendation_status: str,
    production_candidate_pending: list[dict[str, Any]],
) -> tuple[str, str, dict[str, Any], bool]:
    alternative_label_preset_code = str(_TRADER_LABEL_DOMAIN_PRIORITY_PRESETS.get(trader_type) or "").strip()
    alternative_label_preset = dict(TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(alternative_label_preset_code) or {})
    alternative_label_run_id, _alternative_label_command = _build_priority_repair_command(
        as_of_date=as_of_date,
        arg_name="retrain-trader-label-domain-experiment",
        experiment_code=alternative_label_preset_code,
    )
    research_label_preset = dict(
        RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(research_label_preset_code) or {}
    )
    research_label_run_id, _research_label_command = _build_priority_repair_command(
        as_of_date=as_of_date,
        arg_name="retrain-research-trader-label-domain-experiment",
        experiment_code=research_label_preset_code,
    )
    followup_fields = _build_priority_repair_followup_fields(
        recommendation_status=recommendation_status,
        alternative_label_preset_code=alternative_label_preset_code,
        alternative_label_preset=alternative_label_preset,
        alternative_label_run_id=alternative_label_run_id,
        research_label_preset_code=research_label_preset_code,
        research_label_preset=research_label_preset,
        research_label_run_id=research_label_run_id,
        production_candidate_pending=production_candidate_pending,
    )
    return alternative_label_preset_code, alternative_label_run_id, followup_fields, bool(alternative_label_preset_code)


def _resolve_priority_repair_recommendation_context(
    *,
    runtime_dir: Path,
    trader_type: str,
    preset_code: str,
    current_scopes: dict[str, str],
    current_label_versions: dict[str, str],
    pending_rows: list[dict[str, Any]],
    experiment_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    preset = dict(FEATURE_SCOPE_EXPERIMENT_PRESETS.get(preset_code) or {})
    preset_scope_spec = _normalize_feature_scope_spec_by_trader(preset.get("feature_scope_spec_by_trader"))
    trader_scope_spec = (
        (preset_scope_spec.get("by_trader") or {}).get(trader_type)
        if isinstance(preset_scope_spec.get("by_trader"), dict)
        else {}
    )
    target_scope_id = str((trader_scope_spec or {}).get("scope_id") or "").strip()
    current_scope_id = str(current_scopes.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID).strip()
    label_context = _build_priority_repair_label_context(
        trader_type=trader_type,
        current_label_versions=current_label_versions,
    )
    review_context = _build_priority_repair_review_context(
        trader_type=trader_type,
        preset_code=preset_code,
        research_label_preset_code=str(label_context.get("research_label_preset_code") or ""),
        priority_label_preset_code=str(label_context.get("priority_label_preset_code") or ""),
        pending_rows=pending_rows,
        experiment_rows=experiment_rows,
        runtime_dir=runtime_dir,
    )
    return {
        "preset": preset,
        "trader_scope_spec": trader_scope_spec,
        "target_scope_id": target_scope_id,
        "current_scope_id": current_scope_id,
        "label_context": label_context,
        "review_context": review_context,
    }


def _build_priority_repair_recommendation_from_priority_row(
    *,
    runtime_dir: Path,
    as_of_date: str,
    priority_row: dict[str, Any],
    current_scopes: dict[str, str],
    current_label_versions: dict[str, str],
    pending_rows: list[dict[str, Any]],
    experiment_rows: list[dict[str, Any]],
    current_label_domain_experiment: str = "",
    current_adopt_readiness: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    trader_type = _normalize_trader_key(str(priority_row.get("trader_type") or ""))
    if not trader_type:
        return None, None
    preset_code = str(_TRADER_FEATURE_SCOPE_PRIORITY_PRESETS.get(trader_type) or "").strip()
    if not preset_code:
        return None, None
    context = _resolve_priority_repair_recommendation_context(
        runtime_dir=runtime_dir,
        trader_type=trader_type,
        preset_code=preset_code,
        current_scopes=current_scopes,
        current_label_versions=current_label_versions,
        pending_rows=pending_rows,
        experiment_rows=experiment_rows,
    )
    preset = dict(context.get("preset") or {})
    trader_scope_spec = dict(context.get("trader_scope_spec") or {})
    target_scope_id = str(context.get("target_scope_id") or "")
    current_scope_id = str(context.get("current_scope_id") or "")
    label_context = dict(context.get("label_context") or {})
    current_label_version = str(label_context.get("current_label_version") or "")
    research_label_preset_code = str(label_context.get("research_label_preset_code") or "")
    priority_label_preset_code = str(label_context.get("priority_label_preset_code") or "")
    priority_label_family = str(label_context.get("priority_label_family") or "")
    review_context = dict(context.get("review_context") or {})
    matching_review_records = list(review_context.get("matching_review_records") or [])
    matching_history = list(review_context.get("matching_history") or [])
    paired_delta_summaries = list(review_context.get("paired_delta_summaries") or [])
    recommendation_status, old_scope_evidence_status, production_candidate_pending = (
        _resolve_priority_repair_status_from_context(
            target_scope_id=target_scope_id,
            current_scope_id=current_scope_id,
            label_context=label_context,
            review_context=review_context,
        )
    )
    current_pair_adopt_readiness_status = _resolve_current_label_pair_adopt_readiness_status(
        trader_type=trader_type,
        priority_label_preset_code=priority_label_preset_code,
        current_label_domain_experiment=current_label_domain_experiment,
        current_adopt_readiness=current_adopt_readiness,
    )
    if current_pair_adopt_readiness_status and current_pair_adopt_readiness_status != "manual_adopt_candidate":
        recommendation_status = "pending_review_negative_do_not_adopt"
    suggested_run_id, suggested_command = _build_priority_repair_command(
        as_of_date=as_of_date,
        arg_name="retrain-feature-scope-experiment",
        experiment_code=preset_code,
    )
    _, _, followup_fields, has_alternative_label_preset = _build_priority_repair_followup_command_context(
        as_of_date=as_of_date,
        trader_type=trader_type,
        research_label_preset_code=research_label_preset_code,
        recommendation_status=recommendation_status,
        production_candidate_pending=production_candidate_pending,
    )
    recommendation = _build_priority_repair_recommendation_row(
        trader_type=trader_type,
        priority_row=priority_row,
        recommendation_status=recommendation_status,
        preset_code=preset_code,
        preset=preset,
        current_scope_id=current_scope_id,
        target_scope_id=target_scope_id,
        current_label_version=current_label_version,
        priority_label_family=priority_label_family,
        trader_scope_spec=trader_scope_spec,
        matching_review_records=matching_review_records,
        old_scope_evidence_status=old_scope_evidence_status,
        matching_history=matching_history,
        paired_delta_summaries=paired_delta_summaries,
        suggested_run_id=suggested_run_id,
        suggested_command=suggested_command,
        followup_fields=followup_fields,
        has_alternative_label_preset=has_alternative_label_preset,
        current_pair_adopt_readiness_status=current_pair_adopt_readiness_status,
    )
    focus_trader = trader_type if _priority_repair_should_focus_row(recommendation_status) else None
    return recommendation, focus_trader


def _resolve_priority_repair_recommendation_status(
    *,
    active_scope_match: bool,
    active_label_match: bool,
    latest_scope_summary: dict[str, Any] | None,
    production_candidate_pending: list[dict[str, Any]],
    research_positive_pending: list[dict[str, Any]],
    weak_or_noise_label_pending: list[dict[str, Any]],
    positive_pending: list[dict[str, Any]],
    old_scope_evidence_insufficient: bool,
    matching_pending: list[dict[str, Any]],
    matching_label_domain_pending: list[dict[str, Any]],
) -> str:
    if active_scope_match or active_label_match:
        return "already_active_in_production"
    if isinstance(latest_scope_summary, dict) and str(latest_scope_summary.get("status") or "") == "negative":
        return "pending_review_negative_do_not_adopt"
    if production_candidate_pending:
        return "positive_ready_for_production_candidate"
    if research_positive_pending:
        return "positive_observe_until_formal_preset_exists"
    if weak_or_noise_label_pending:
        return "label_domain_evidence_weak_observe"
    if positive_pending:
        return "pending_review_positive_needs_adopt_review"
    if old_scope_evidence_insufficient:
        return "old_pending_evidence_insufficient"
    if matching_pending or matching_label_domain_pending:
        return "pending_review"
    return "ready_to_run"


def _resolve_current_label_pair_adopt_readiness_status(
    *,
    trader_type: str,
    priority_label_preset_code: str,
    current_label_domain_experiment: str,
    current_adopt_readiness: dict[str, Any] | None,
) -> str:
    if not priority_label_preset_code or priority_label_preset_code != str(current_label_domain_experiment or "").strip():
        return ""
    readiness = _as_dict(current_adopt_readiness)
    target_traders = {
        _normalize_trader_key(str(item))
        for item in _as_list(readiness.get("target_traders"))
        if _normalize_trader_key(str(item))
    }
    if trader_type not in target_traders:
        return ""
    return str(readiness.get("status") or "").strip()


def _build_priority_repair_command(
    *,
    as_of_date: str,
    arg_name: str,
    experiment_code: str,
) -> tuple[str, str]:
    if not experiment_code:
        return "", ""
    run_id = f"pair_{str(as_of_date).replace('-', '')}_{experiment_code}_priority_repair"
    command = (
        'docker compose exec -T app sh -lc "cd /app && '
        f'python tools/run_stock_selector_quality_repair.py --as-of-date {as_of_date} '
        f'--run-retrain --{arg_name} {experiment_code} '
        f'--retrain-paired-control-run-id {run_id}"'
    )
    return run_id, command


def _resolve_priority_repair_next_action(
    *,
    recommendation_status: str,
    has_alternative_label_preset: bool,
) -> str:
    if recommendation_status == "positive_ready_for_production_candidate":
        return "manual_adopt_positive_manifest_to_production"
    if recommendation_status == "positive_observe_until_formal_preset_exists":
        return "observe_positive_until_formal_preset_exists"
    if recommendation_status == "pending_review_positive_needs_adopt_review":
        return "adopt_review_before_registry_write"
    if recommendation_status == "pending_review_negative_do_not_adopt":
        return (
            "do_not_adopt_same_preset_review_alternative_label_hypothesis"
            if has_alternative_label_preset
            else "do_not_adopt_same_preset_design_new_hypothesis"
        )
    if recommendation_status == "ready_to_run":
        return "run_suggested_command"
    if recommendation_status == "label_domain_evidence_weak_observe":
        return "observe_weak_label_evidence_or_design_new_hypothesis"
    if recommendation_status == "old_pending_evidence_insufficient":
        return "mark_old_evidence_insufficient_do_not_rerun_same_scope_without_new_hypothesis"
    if recommendation_status == "already_active_in_production":
        return "no_action"
    return "review_pending_evidence"


def _resolve_priority_repair_latest_scope_summary(
    *,
    paired_delta_summaries: list[dict[str, Any]],
    preset_code: str,
) -> dict[str, Any] | None:
    latest_scope_summary: dict[str, Any] | None = None
    for item in sorted(
        [
            summary
            for summary in paired_delta_summaries
            if str(summary.get("candidate_feature_scope_experiment") or "").strip() == preset_code
        ],
        key=lambda summary: (
            str(summary.get("candidate_generated_at") or ""),
            str(summary.get("candidate_run_id") or ""),
        ),
        reverse=True,
    ):
        latest_scope_summary = item
        break
    return latest_scope_summary


def _analyze_priority_repair_review_state(
    *,
    paired_delta_summaries: list[dict[str, Any]],
    matching_pending: list[dict[str, Any]],
    priority_label_preset_code: str,
) -> dict[str, Any]:
    scope_pending_run_ids = {
        str(item.get("run_id") or "").strip()
        for item in matching_pending
        if isinstance(item, dict) and str(item.get("run_id") or "").strip()
    }
    old_scope_evidence_insufficient = bool(scope_pending_run_ids) and not any(
        str(item.get("status") or "") != "missing"
        for item in paired_delta_summaries
        if str(item.get("candidate_run_id") or "").strip() in scope_pending_run_ids
    )
    matching_priority_label_summaries = [
        item
        for item in paired_delta_summaries
        if priority_label_preset_code
        if str(
            item.get("candidate_trader_label_domain_experiment")
            or item.get("candidate_label_domain_experiment")
            or ""
        ).strip()
        == priority_label_preset_code
    ]
    weak_or_noise_label_pending = [
        item
        for item in matching_priority_label_summaries
        if str(item.get("status") or "") in {"positive", "flat"}
        and str(item.get("top10_delta_materiality") or "") != "material_positive"
        and str(item.get("total_score_delta_materiality") or "") != "material_negative"
    ]
    research_positive_pending = [
        item
        for item in paired_delta_summaries
        if str(item.get("status") or "") == "positive"
        and str(item.get("candidate_record_status") or "") == "research_only_tested_pending_review"
        and not bool(item.get("candidate_can_support_formal_adopt"))
        and str(item.get("top10_delta_materiality") or "") == "material_positive"
        and str(item.get("total_score_delta_materiality") or "") != "material_negative"
    ]
    production_candidate_pending = [
        item
        for item in research_positive_pending
        if str(
            item.get("candidate_research_only_label_domain_experiment")
            or item.get("candidate_label_domain_experiment")
            or ""
        ).strip()
        in TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS
    ]
    positive_pending = [
        item
        for item in paired_delta_summaries
        if str(item.get("status") or "") == "positive"
    ]
    return {
        "old_scope_evidence_insufficient": old_scope_evidence_insufficient,
        "weak_or_noise_label_pending": weak_or_noise_label_pending,
        "research_positive_pending": research_positive_pending,
        "production_candidate_pending": production_candidate_pending,
        "positive_pending": positive_pending,
    }


def _build_priority_repair_followup_fields(
    *,
    recommendation_status: str,
    alternative_label_preset_code: str,
    alternative_label_preset: dict[str, Any],
    alternative_label_run_id: str,
    research_label_preset_code: str,
    research_label_preset: dict[str, Any],
    research_label_run_id: str,
    production_candidate_pending: list[dict[str, Any]],
) -> dict[str, Any]:
    negative_scope_status = recommendation_status == "pending_review_negative_do_not_adopt"
    production_candidate_ready = recommendation_status == "positive_ready_for_production_candidate"
    return {
        **_build_priority_repair_label_followup_fields(
            enabled=negative_scope_status,
            alternative_label_preset_code=alternative_label_preset_code,
            alternative_label_preset=alternative_label_preset,
            alternative_label_run_id=alternative_label_run_id,
            research_label_preset_code=research_label_preset_code,
            research_label_preset=research_label_preset,
            research_label_run_id=research_label_run_id,
        ),
        **_build_priority_repair_production_candidate_fields(
            production_candidate_pending=production_candidate_pending,
            production_candidate_ready=production_candidate_ready,
        ),
    }


def _build_priority_repair_label_followup_fields(
    *,
    enabled: bool,
    alternative_label_preset_code: str,
    alternative_label_preset: dict[str, Any],
    alternative_label_run_id: str,
    research_label_preset_code: str,
    research_label_preset: dict[str, Any],
    research_label_run_id: str,
) -> dict[str, Any]:
    alternative_enabled = bool(enabled and alternative_label_preset_code)
    research_enabled = bool(enabled and research_label_preset_code)
    return {
        "alternative_label_domain_experiment": alternative_label_preset_code if alternative_enabled else "",
        "alternative_label_paired_control_role": (
            str(alternative_label_preset.get("paired_control_role") or "") if alternative_enabled else ""
        ),
        "alternative_label_experiment_note": (
            str(alternative_label_preset.get("experiment_note") or "") if alternative_enabled else ""
        ),
        "alternative_label_review_paired_control_run_id": (
            alternative_label_run_id if alternative_enabled else ""
        ),
        "alternative_label_review_required_reason": (
            "negative_scope_result_requires_new_label_hypothesis_review" if alternative_enabled else ""
        ),
        "research_label_domain_experiment": research_label_preset_code if research_enabled else "",
        "research_label_paired_control_role": (
            str(research_label_preset.get("paired_control_role") or "") if research_enabled else ""
        ),
        "research_label_evidence_strength": (
            str(research_label_preset.get("evidence_strength") or "") if research_enabled else ""
        ),
        "research_label_experiment_note": (
            str(research_label_preset.get("experiment_note") or "") if research_enabled else ""
        ),
        "research_label_review_paired_control_run_id": (
            research_label_run_id if research_enabled else ""
        ),
        "research_label_review_required_reason": (
            "negative_scope_result_requires_research_label_hypothesis_review" if research_enabled else ""
        ),
    }


def _build_priority_repair_production_candidate_fields(
    *,
    production_candidate_pending: list[dict[str, Any]],
    production_candidate_ready: bool,
) -> dict[str, Any]:
    first_production_candidate = production_candidate_pending[0] if production_candidate_pending else {}
    return {
        "production_candidate_run_ids": [
            str(item.get("candidate_run_id") or "")
            for item in production_candidate_pending
            if str(item.get("candidate_run_id") or "").strip()
        ],
        "production_candidate_label_domain_experiment": (
            str(
                first_production_candidate.get("candidate_research_only_label_domain_experiment")
                or first_production_candidate.get("candidate_label_domain_experiment")
                or ""
            )
            if production_candidate_pending
            else ""
        ),
        "production_candidate_reason": (
            "research-only paired control 已出现材料性正向结果，且正式 preset 已补齐；下一步可人工显式 adopt 到生产候选 manifest"
            if production_candidate_ready
            else ""
        ),
    }


def _collect_priority_repair_run_ids(records: list[dict[str, Any]]) -> list[str]:
    return [
        str(item.get("run_id") or "")
        for item in records
        if str(item.get("run_id") or "").strip()
    ]


def _priority_repair_old_scope_evidence_reason(old_scope_evidence_status: str) -> str:
    return (
        "旧 feature-scope pending 记录缺少可复核 baseline/final_score/quality delta，不能继续作为 adopt 或 rerun 决策依据"
        if old_scope_evidence_status == "old_pending_evidence_insufficient"
        else ""
    )


def _safe_float_or_none(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _build_priority_repair_recommendation_row(
    *,
    trader_type: str,
    priority_row: dict[str, Any],
    recommendation_status: str,
    preset_code: str,
    preset: dict[str, Any],
    current_scope_id: str,
    target_scope_id: str,
    current_label_version: str,
    priority_label_family: str,
    trader_scope_spec: dict[str, Any],
    matching_review_records: list[dict[str, Any]],
    old_scope_evidence_status: str,
    matching_history: list[dict[str, Any]],
    paired_delta_summaries: list[dict[str, Any]],
    suggested_run_id: str,
    suggested_command: str,
    followup_fields: dict[str, Any],
    has_alternative_label_preset: bool,
    current_pair_adopt_readiness_status: str,
) -> dict[str, Any]:
    return {
        "trader_type": trader_type,
        "priority_tier": str(priority_row.get("priority_tier") or ""),
        "recommendation_status": recommendation_status,
        "current_pair_adopt_readiness_status": current_pair_adopt_readiness_status,
        "feature_scope_experiment": preset_code,
        "paired_control_role": str(preset.get("paired_control_role") or ""),
        "current_scope_id": current_scope_id,
        "target_scope_id": target_scope_id,
        "current_label_version": current_label_version,
        "target_label_family": priority_label_family,
        "blocking_horizons": list(priority_row.get("blocking_horizons") or []),
        "weighted_top10_avg_return": _safe_float_or_none(priority_row.get("weighted_top10_avg_return")),
        "reason": str(priority_row.get("reason") or ""),
        "fit_reason": str((trader_scope_spec or {}).get("fit_reason") or ""),
        "expected_money_improvement": str((trader_scope_spec or {}).get("expected_money_improvement") or ""),
        "risk_guardrail": str((trader_scope_spec or {}).get("risk_guardrail") or ""),
        "pending_review_run_ids": _collect_priority_repair_run_ids(matching_review_records),
        "old_scope_evidence_status": old_scope_evidence_status,
        "old_scope_evidence_reason": _priority_repair_old_scope_evidence_reason(old_scope_evidence_status),
        "history_run_ids": _collect_priority_repair_run_ids(matching_history[:3]),
        "paired_target_delta_summaries": paired_delta_summaries,
        "suggested_paired_control_run_id": suggested_run_id,
        "suggested_command": suggested_command if recommendation_status == "ready_to_run" else "",
        **followup_fields,
        "next_action": _resolve_priority_repair_next_action(
            recommendation_status=recommendation_status,
            has_alternative_label_preset=has_alternative_label_preset,
        ),
    }


def _priority_repair_should_focus_row(recommendation_status: str) -> bool:
    return recommendation_status in {
        "ready_to_run",
        "pending_review_negative_do_not_adopt",
        "positive_ready_for_production_candidate",
    }


def _priority_repair_recommendation_is_actionable(recommendation: dict[str, Any]) -> bool:
    return bool(
        recommendation.get("recommendation_status") == "ready_to_run"
        or recommendation.get("recommendation_status") == "positive_ready_for_production_candidate"
    )


def _resolve_priority_repair_plan_status(recommendations: list[dict[str, Any]]) -> str:
    if not recommendations:
        return "missing"
    return "ready" if any(_priority_repair_recommendation_is_actionable(item) for item in recommendations) else "tracked"
