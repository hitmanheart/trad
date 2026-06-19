#!/usr/bin/env python3
"""
文件路径：tools/run_stock_selector_quality_repair.py
文件名：run_stock_selector_quality_repair.py
文件职责：
- 复用现有 `promotion_evidence / stock_selection_quality / factor_governance / lgbm_training_runtime / registry adopt`；
- 生成统一的选股修复编排报告，回答“现在是否该人工介入修 selector，以及下一步该补诊断 / 重训 / adopt 哪一步”；
- 可选串起 `发现弱 -> 定位弱组 -> 重训 selector -> adopt 新版本` 的最小闭环。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)
from tools import stock_selector_quality_repair_flow_helpers as _selector_quality_repair_flow_helpers, stock_selector_quality_repair_priority_plan_helpers as _selector_priority_plan_helpers
from tools.stock_selector_quality_repair_presets import (  # noqa: F401
    _TRADER_FEATURE_SCOPE_PRIORITY_PRESETS,
    _TRADER_LABEL_DOMAIN_PRIORITY_PRESETS,
    _TRADER_RESEARCH_LABEL_DOMAIN_PRIORITY_PRESETS,
    DEFAULT_TRADERS,
    FEATURE_SCOPE_EXPERIMENT_PRESETS,
    FEATURE_SET_EXPERIMENT_PRESETS,
    PAIRED_CONTROL_BASELINE_ROLE,
    PAIRED_CONTROL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES,
    PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES,
    RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS,
    TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS,
    _build_reference_classification,
    _build_shared_scope_node,
    _normalize_feature_scope_spec_by_trader,
    _normalize_scope_items,
    _normalize_scope_node,
    _normalize_trader_types,
    _paired_control_supported_roles,
    _paired_control_target_traders_for_role,
    _resolve_feature_scope_experiment,
    _resolve_feature_set_experiment,
    _resolve_research_trader_label_domain_experiment,
    _resolve_shared_label_domain_experiment,
    _resolve_trader_label_domain_experiment,
    _scope_node_has_delta,
)

SCHEMA_VERSION = "stock_selector_quality_repair_v1"
FACTOR_MATRIX_SCHEMA_VERSION = "stock_selector_factor_matrix_v1"
DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS = 6
SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD = 0.002
SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD = 0.001

_priority_repair_record_targets_trader = _selector_priority_plan_helpers._priority_repair_record_targets_trader
_resolve_priority_repair_current_production = (
    _selector_priority_plan_helpers._resolve_priority_repair_current_production
)
_collect_priority_repair_pending_matches = _selector_priority_plan_helpers._collect_priority_repair_pending_matches
_dedupe_priority_repair_review_records = _selector_priority_plan_helpers._dedupe_priority_repair_review_records
_resolve_priority_repair_recommendation_status = (
    _selector_priority_plan_helpers._resolve_priority_repair_recommendation_status
)
_build_priority_repair_command = _selector_priority_plan_helpers._build_priority_repair_command
_resolve_priority_repair_next_action = _selector_priority_plan_helpers._resolve_priority_repair_next_action
_resolve_priority_repair_latest_scope_summary = (
    _selector_priority_plan_helpers._resolve_priority_repair_latest_scope_summary
)
_analyze_priority_repair_review_state = _selector_priority_plan_helpers._analyze_priority_repair_review_state
_build_priority_repair_followup_fields = _selector_priority_plan_helpers._build_priority_repair_followup_fields
_build_priority_repair_label_followup_fields = (
    _selector_priority_plan_helpers._build_priority_repair_label_followup_fields
)
_build_priority_repair_production_candidate_fields = (
    _selector_priority_plan_helpers._build_priority_repair_production_candidate_fields
)
_collect_priority_repair_run_ids = _selector_priority_plan_helpers._collect_priority_repair_run_ids
_priority_repair_old_scope_evidence_reason = _selector_priority_plan_helpers._priority_repair_old_scope_evidence_reason
_build_priority_repair_recommendation_row = _selector_priority_plan_helpers._build_priority_repair_recommendation_row
_priority_repair_should_focus_row = _selector_priority_plan_helpers._priority_repair_should_focus_row
_priority_repair_recommendation_is_actionable = (
    _selector_priority_plan_helpers._priority_repair_recommendation_is_actionable
)
_resolve_priority_repair_plan_status = _selector_priority_plan_helpers._resolve_priority_repair_plan_status
_safe_float_or_none = _selector_priority_plan_helpers._safe_float_or_none
_priority_repair_delta_status = _selector_priority_plan_helpers._priority_repair_delta_status
_build_priority_repair_label_context = _selector_priority_plan_helpers._build_priority_repair_label_context
_load_priority_repair_record_quality_payload = (
    _selector_priority_plan_helpers._load_priority_repair_record_quality_payload
)
_build_priority_repair_paired_delta_summary = (
    _selector_priority_plan_helpers._build_priority_repair_paired_delta_summary
)
_build_priority_repair_review_context = _selector_priority_plan_helpers._build_priority_repair_review_context


def _prune_unreferenced_frozen_snapshots(
    *,
    runtime_dir: Path,
    pruned_snapshot_candidates: set[str],
    referenced_snapshot_paths: set[str],
) -> list[str]:
    quality_history_root = runtime_dir / "stock_selection_quality_history"
    try:
        quality_history_root_resolved = quality_history_root.resolve(strict=False)
    except OSError:
        return []
    pruned_snapshot_paths: list[str] = []
    for raw_path in sorted(pruned_snapshot_candidates):
        if not raw_path or raw_path in referenced_snapshot_paths:
            continue
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = runtime_dir.parent / raw_path
        try:
            resolved = candidate.resolve(strict=False)
        except OSError:
            continue
        if quality_history_root_resolved not in resolved.parents:
            continue
        if not resolved.exists():
            continue
        try:
            resolved.unlink()
            pruned_snapshot_paths.append(resolved.as_posix())
        except OSError:
            continue
    return pruned_snapshot_paths


def _prune_shared_dataset_cache_dirs_for_runs(
    *,
    pruned_run_ids: list[str],
    kept_run_id_set: set[str],
) -> list[str]:
    shared_dataset_cache_root = _paired_control_shared_dataset_cache_root()
    try:
        shared_dataset_cache_root_resolved = shared_dataset_cache_root.resolve(strict=False)
    except OSError:
        return []
    pruned_shared_dataset_cache_dirs: list[str] = []
    for candidate in _build_shared_dataset_cache_dir_candidates(
        shared_dataset_cache_root=shared_dataset_cache_root,
        pruned_run_ids=pruned_run_ids,
        kept_run_id_set=kept_run_id_set,
    ):
        try:
            resolved = candidate.resolve(strict=False)
        except OSError:
            continue
        if (
            shared_dataset_cache_root_resolved != resolved
            and shared_dataset_cache_root_resolved not in resolved.parents
        ):
            continue
        if not resolved.exists():
            continue
        try:
            shutil.rmtree(resolved)
            pruned_shared_dataset_cache_dirs.append(resolved.as_posix())
        except OSError:
            continue
    return pruned_shared_dataset_cache_dirs


def _prune_paired_control_history(
    *,
    runtime_dir: Path,
    repair_history_dir: Path,
    current_report: dict[str, Any],
    keep_run_count: int,
) -> dict[str, Any]:
    if int(keep_run_count or 0) <= 0 or not repair_history_dir.exists():
        return {
            "enabled": False,
            "keep_run_count": int(keep_run_count or 0),
            "pruned_history_files": [],
            "pruned_frozen_snapshot_paths": [],
            "pruned_shared_dataset_cache_dirs": [],
            "kept_paired_control_run_ids": [],
        }

    history_rows: list[tuple[Path, dict[str, Any], str, str]] = []
    for path in sorted(repair_history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        payload = _safe_read_json(path)
        if not isinstance(payload, dict):
            continue
        run_id, role = _extract_paired_control_identity(payload)
        history_rows.append((path, payload, run_id, role))

    supported_roles = _paired_control_supported_roles()
    kept_run_ids: list[str] = []
    kept_run_id_set: set[str] = set()
    kept_reports: list[dict[str, Any]] = [dict(current_report or {})]
    pruned_history_paths: list[str] = []
    pruned_snapshot_candidates: set[str] = set()
    pruned_run_ids: list[str] = []

    for path, payload, run_id, role in history_rows:
        is_formal_paired = bool(run_id and role in supported_roles)
        if not is_formal_paired:
            kept_reports.append(payload)
            continue
        if run_id in kept_run_id_set or len(kept_run_id_set) < int(keep_run_count):
            kept_run_id_set.add(run_id)
            if run_id not in kept_run_ids:
                kept_run_ids.append(run_id)
            kept_reports.append(payload)
            continue
        pruned_history_paths.append(path.as_posix())
        if run_id:
            pruned_run_ids.append(run_id)
        pruned_snapshot_candidates.update(_collect_report_frozen_snapshot_paths(payload))
        try:
            path.unlink()
        except FileNotFoundError:
            continue

    referenced_snapshot_paths = {
        str(item).strip()
        for report in kept_reports
        for item in _collect_report_frozen_snapshot_paths(report)
        if str(item).strip()
    }
    pruned_snapshot_paths = _prune_unreferenced_frozen_snapshots(
        runtime_dir=runtime_dir,
        pruned_snapshot_candidates=pruned_snapshot_candidates,
        referenced_snapshot_paths=referenced_snapshot_paths,
    )
    pruned_shared_dataset_cache_dirs = _prune_shared_dataset_cache_dirs_for_runs(
        pruned_run_ids=pruned_run_ids,
        kept_run_id_set=kept_run_id_set,
    )
    return {
        "enabled": True,
        "keep_run_count": int(keep_run_count),
        "pruned_history_files": pruned_history_paths,
        "pruned_frozen_snapshot_paths": pruned_snapshot_paths,
        "pruned_shared_dataset_cache_dirs": pruned_shared_dataset_cache_dirs,
        "kept_paired_control_run_ids": kept_run_ids[: int(keep_run_count)],
    }


def _resolve_priority_repair_status_from_context(
    *,
    target_scope_id: str,
    current_scope_id: str,
    label_context: dict[str, Any],
    review_context: dict[str, Any],
) -> tuple[str, str, list[dict[str, Any]]]:
    matching_pending = list(review_context.get("matching_pending") or [])
    matching_label_domain_pending = list(review_context.get("matching_label_domain_pending") or [])
    latest_scope_summary = dict(review_context.get("latest_scope_summary") or {})
    review_state = dict(review_context.get("review_state") or {})
    old_scope_evidence_insufficient = bool(review_state.get("old_scope_evidence_insufficient"))
    weak_or_noise_label_pending = list(review_state.get("weak_or_noise_label_pending") or [])
    research_positive_pending = list(review_state.get("research_positive_pending") or [])
    production_candidate_pending = list(review_state.get("production_candidate_pending") or [])
    positive_pending = list(review_state.get("positive_pending") or [])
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
    research_label_preset = dict(RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(research_label_preset_code) or {})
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
    )
    focus_trader = trader_type if _priority_repair_should_focus_row(recommendation_status) else None
    return recommendation, focus_trader


def _build_priority_repair_plan(
    *,
    runtime_dir: Path,
    as_of_date: str,
    rootcause_payload: dict[str, Any] | None,
    factor_matrix_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    quality_section = (
        rootcause_payload.get("quality_section")
        if isinstance(rootcause_payload, dict) and isinstance(rootcause_payload.get("quality_section"), dict)
        else {}
    )
    priority_payload = (
        quality_section.get("upstream_selection_repair_priority")
        if isinstance(quality_section.get("upstream_selection_repair_priority"), dict)
        else {}
    )
    priority_rows = priority_payload.get("priority_rows") if isinstance(priority_payload.get("priority_rows"), list) else []
    current_scopes, current_label_versions = _resolve_priority_repair_current_production(
        runtime_dir=runtime_dir,
        factor_matrix_payload=factor_matrix_payload,
    )
    pending_rows = (
        factor_matrix_payload.get("pending_review_experiments")
        if isinstance(factor_matrix_payload, dict) and isinstance(factor_matrix_payload.get("pending_review_experiments"), list)
        else []
    )
    raw_experiment_rows = (
        factor_matrix_payload.get("experiment_records")
        if isinstance(factor_matrix_payload, dict) and isinstance(factor_matrix_payload.get("experiment_records"), list)
        else []
    )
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


def _build_factor_matrix_experiment_record(
    *,
    report: dict[str, Any],
    manifest_payload: dict[str, Any],
    manifest_path: str,
) -> dict[str, Any]:
    inputs = report.get("inputs") if isinstance(report.get("inputs"), dict) else {}
    retrain_result = report.get("retrain_result") if isinstance(report.get("retrain_result"), dict) else {}
    adopt_result = report.get("adopt_result") if isinstance(report.get("adopt_result"), dict) else {}
    experiment_accounting = report.get("experiment_accounting") if isinstance(report.get("experiment_accounting"), dict) else {}
    feature_delta_summary = (
        experiment_accounting.get("feature_delta_summary")
        if isinstance(experiment_accounting.get("feature_delta_summary"), dict)
        else {}
    )
    paired_control_plan = report.get("paired_control_plan") if isinstance(report.get("paired_control_plan"), dict) else {}
    acceptance_summary = report.get("acceptance_summary") if isinstance(report.get("acceptance_summary"), dict) else {}
    final_score_layer = (
        acceptance_summary.get("final_score_layer")
        if isinstance(acceptance_summary.get("final_score_layer"), dict)
        else {}
    )
    has_factor_or_label_delta = _factor_matrix_record_has_factor_or_label_delta(
        experiment_accounting=experiment_accounting,
        feature_delta_summary=feature_delta_summary,
    )
    label_domain_experiment_kind = str(experiment_accounting.get("label_domain_experiment_kind") or "").strip()
    record_status = _resolve_factor_matrix_record_status(
        adopt_result=adopt_result,
        retrain_result=retrain_result,
        has_factor_or_label_delta=has_factor_or_label_delta,
        label_domain_experiment_kind=label_domain_experiment_kind,
    )
    paired_control_run_id, paired_control_role = _extract_factor_matrix_paired_control_identity(
        inputs=inputs,
        retrain_result=retrain_result,
    )
    dedupe_seed = "|".join(
        [
            str(report.get("run_id") or ""),
            paired_control_run_id,
            paired_control_role,
            str(manifest_path or retrain_result.get("manifest_path") or ""),
            str(adopt_result.get("version_id_after") or ""),
        ]
    )
    return {
        "dedupe_key": hashlib.sha1(dedupe_seed.encode("utf-8")).hexdigest(),
        "run_id": str(report.get("run_id") or ""),
        "generated_at": str(report.get("generated_at") or ""),
        "as_of_date": str(inputs.get("as_of_date") or ""),
        "record_status": record_status,
        "experiment_domain": str(experiment_accounting.get("experiment_domain") or ""),
        "evidence_strength": str(experiment_accounting.get("evidence_strength") or ""),
        "reference_kind": str((report.get("reference_classification") or {}).get("reference_kind") or ""),
        "can_support_formal_adopt": bool((report.get("reference_classification") or {}).get("can_support_formal_adopt")),
        "label_domain_experiment": str(experiment_accounting.get("label_domain_experiment") or ""),
        "label_domain_experiment_kind": str(experiment_accounting.get("label_domain_experiment_kind") or ""),
        "feature_scope_experiment": str(experiment_accounting.get("feature_scope_experiment") or ""),
        "shared_label_domain_experiment": str(experiment_accounting.get("shared_label_domain_experiment") or ""),
        "trader_label_domain_experiment": str(experiment_accounting.get("trader_label_domain_experiment") or ""),
        "research_only_label_domain_experiment": str(experiment_accounting.get("research_only_label_domain_experiment") or ""),
        "paired_control_run_id": paired_control_run_id,
        "paired_control_role": paired_control_role,
        "target_traders": list(paired_control_plan.get("target_traders") or []),
        "effective_scope_delta_traders": list(feature_delta_summary.get("effective_scope_delta_traders") or []),
        "excluded_feature_groups": list(feature_delta_summary.get("excluded_feature_groups") or []),
        "excluded_features": list(feature_delta_summary.get("excluded_features") or []),
        "change_items": list(experiment_accounting.get("change_items") or []),
        "manifest_path": str(manifest_path or retrain_result.get("manifest_path") or ""),
        "stock_selection_quality_history_path": str(
            retrain_result.get("stock_selection_quality_history_path")
            or manifest_payload.get("stock_selection_quality_history_path")
            or report.get("stock_selection_quality_history_path")
            or ""
        ),
        "training_profile_id": str(
            retrain_result.get("training_profile_id")
            or manifest_payload.get("training_profile_id")
            or ""
        ),
        "production_version_id_after": str(adopt_result.get("version_id_after") or ""),
        "acceptance_status": str(acceptance_summary.get("status") or ""),
        "final_score_layer": _build_factor_matrix_final_score_snapshot(final_score_layer),
    }


def _apply_factor_matrix_current_production(
    *,
    matrix: dict[str, Any],
    adopt_result: dict[str, Any],
    current: dict[str, Any],
    current_metadata: dict[str, Any],
    manifest_path: str,
    scope_details_by_trader: dict[str, dict[str, Any]],
    generated_at: str,
) -> None:
    matrix["current_production"] = {
        "updated_at": str(current.get("updated_at") or generated_at),
        "version_id": str(current.get("version_id") or adopt_result.get("version_id_after") or ""),
        "registry_path": "runtime_data/stock_selector_registry__global.json",
        "manifest_path": str(current_metadata.get("manifest_path") or manifest_path),
        "feature_scope_by_trader": dict(current_metadata.get("feature_scope_by_trader") or {}),
        "feature_scope_signature_by_trader": dict(current_metadata.get("feature_scope_signature_by_trader") or {}),
        "label_version_by_trader": dict(current_metadata.get("label_version_by_trader") or {}),
        "shared_selector_base": dict(current_metadata.get("shared_selector_base") or {}),
        "per_trader_overrides": dict(current_metadata.get("per_trader_overrides") or {}),
        "selector_model_matrix_by_trader": dict(current_metadata.get("selector_model_matrix_by_trader") or {}),
        "scope_evidence_run_ids": list(current_metadata.get("scope_evidence_run_ids") or []),
        "scope_decision_note": str(current_metadata.get("scope_decision_note") or ""),
        "note": str(current_metadata.get("note") or ""),
    }
    active_scopes_by_trader: dict[str, dict[str, Any]] = {}
    per_trader_scopes: dict[str, list[dict[str, Any]]] = {}
    shared_scopes: dict[str, dict[str, Any]] = {}
    for trader_type, scope_details in scope_details_by_trader.items():
        active_row = {
            **scope_details,
            "status": "active",
            "production_version_id": str(current.get("version_id") or adopt_result.get("version_id_after") or ""),
            "manifest_path": str(current_metadata.get("manifest_path") or manifest_path),
            "scope_evidence_run_ids": list(current_metadata.get("scope_evidence_run_ids") or []),
            "scope_decision_note": str(current_metadata.get("scope_decision_note") or ""),
        }
        active_scopes_by_trader[str(trader_type)] = active_row
        if active_row["scope_type"] == "shared_scope":
            shared_scopes.setdefault(
                str(active_row["scope_id"]),
                {
                    "scope_id": str(active_row["scope_id"]),
                    "status": "active",
                    "traders": [],
                },
            )
            shared_scopes[str(active_row["scope_id"])]["traders"].append(str(trader_type))
        else:
            per_trader_scopes.setdefault(str(trader_type), [])
            existing_rows = [
                row
                for row in per_trader_scopes[str(trader_type)]
                if str(row.get("scope_id") or "") != str(active_row["scope_id"])
            ]
            existing_rows.append(active_row)
            per_trader_scopes[str(trader_type)] = existing_rows
    matrix["active_scopes_by_trader"] = active_scopes_by_trader
    matrix["shared_scopes"] = list(shared_scopes.values())
    matrix["per_trader_scopes"] = per_trader_scopes


def _apply_factor_matrix_experiment_record(
    *,
    matrix: dict[str, Any],
    report: dict[str, Any],
    manifest_payload: dict[str, Any],
    manifest_path: str,
) -> dict[str, Any]:
    record = _build_factor_matrix_experiment_record(
        report=report,
        manifest_payload=manifest_payload,
        manifest_path=manifest_path,
    )
    records = [
        row
        for row in list(matrix.get("experiment_records") or [])
        if isinstance(row, dict) and str(row.get("dedupe_key") or "") != str(record.get("dedupe_key") or "")
    ]
    records.append(record)
    matrix["experiment_records"] = sorted(
        records,
        key=lambda item: str(item.get("generated_at") or ""),
        reverse=True,
    )
    _refresh_factor_matrix_experiment_buckets(matrix)
    return record


def _matrix_record_matches_current_production(
    *,
    record: dict[str, Any],
    current_production: dict[str, Any],
) -> bool:
    targets = [str(item) for item in list(record.get("target_traders") or []) if str(item or "").strip()]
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


def _matrix_review_record(
    *,
    record: dict[str, Any],
    records_by_pair_role: dict[tuple[str, str], dict[str, Any]],
    current_production: dict[str, Any],
) -> dict[str, Any]:
    review = dict(record)
    targets = [str(item) for item in list(record.get("target_traders") or []) if str(item or "").strip()]
    pair_id = str(record.get("paired_control_run_id") or "").strip()
    if _matrix_record_matches_current_production(record=record, current_production=current_production):
        review["record_status"] = "adopted_in_current_production"
        review["factor_matrix_review_status"] = "adopted_in_current_production"
        review["adoption_recommendation"] = "already_adopted_in_current_production"
        return review
    if not pair_id or not targets:
        review["record_status"] = "old_pending_evidence_insufficient"
        review["factor_matrix_review_status"] = "old_pending_evidence_insufficient"
        review["adoption_recommendation"] = "do_not_adopt_until_complete_pair_exists"
        return review
    baseline = records_by_pair_role.get((pair_id, "baseline_shared"), {})
    trader_type = targets[0]
    candidate_score = _extract_matrix_trader_final_score(record, trader_type)
    baseline_score = _extract_matrix_trader_final_score(baseline, trader_type) if isinstance(baseline, dict) else {}
    candidate_top10 = _safe_float_or_none(candidate_score.get("weighted_top10_avg_return"))
    baseline_top10 = _safe_float_or_none(baseline_score.get("weighted_top10_avg_return"))
    candidate_total = _safe_float_or_none(candidate_score.get("weighted_total_score"))
    baseline_total = _safe_float_or_none(baseline_score.get("weighted_total_score"))
    top10_delta = None if candidate_top10 is None or baseline_top10 is None else candidate_top10 - baseline_top10
    total_delta = None if candidate_total is None or baseline_total is None else candidate_total - baseline_total
    top10_materiality = _delta_materiality(top10_delta, SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD)
    total_materiality = _delta_materiality(total_delta, SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD)
    review.update(
        {
            "factor_matrix_review_status": "",
            "adoption_recommendation": "",
            "baseline_run_id": str(baseline.get("run_id") or "") if isinstance(baseline, dict) else "",
            "delta_weighted_top10_avg_return": top10_delta,
            "delta_weighted_total_score": total_delta,
            "top10_delta_materiality": top10_materiality,
            "total_score_delta_materiality": total_materiality,
        }
    )
    if top10_materiality == "missing" or total_materiality == "missing":
        review["record_status"] = "old_pending_evidence_insufficient"
        review["factor_matrix_review_status"] = "old_pending_evidence_insufficient"
        review["adoption_recommendation"] = "do_not_adopt_until_complete_pair_exists"
    elif top10_materiality == "material_negative":
        review["record_status"] = "tested_rejected_do_not_adopt"
        review["factor_matrix_review_status"] = "do_not_adopt"
        review["adoption_recommendation"] = "do_not_adopt"
    elif top10_materiality == "material_positive" and total_materiality != "material_negative":
        review["factor_matrix_review_status"] = "positive_pending_review"
        review["adoption_recommendation"] = "manual_review_required_before_adopt"
    else:
        review["record_status"] = "label_domain_evidence_weak_observe"
        review["factor_matrix_review_status"] = "label_domain_evidence_weak_observe"
        review["adoption_recommendation"] = "design_next_hypothesis_or_keep_observing"
    return review


def _refresh_factor_matrix_experiment_buckets(matrix: dict[str, Any]) -> None:
    records = [row for row in list(matrix.get("experiment_records") or []) if isinstance(row, dict)]
    records_by_pair_role = _matrix_pair_record_map(records)
    current_production = (
        matrix.get("current_production") if isinstance(matrix.get("current_production"), dict) else {}
    )
    pending_rows: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []
    for row in records:
        status = str(row.get("record_status") or "")
        if status not in {"tested_success_pending_review", "research_only_tested_pending_review"}:
            continue
        reviewed = _matrix_review_record(
            record=row,
            records_by_pair_role=records_by_pair_role,
            current_production=current_production,
        )
        review_status = str(reviewed.get("factor_matrix_review_status") or "")
        if review_status == "positive_pending_review":
            pending_rows.append(reviewed)
        elif review_status != "adopted_in_current_production":
            rejected_rows.append(reviewed)
    matrix["pending_review_experiments"] = sorted(
        pending_rows,
        key=lambda item: str(item.get("generated_at") or ""),
        reverse=True,
    )
    matrix["rejected_experiments"] = sorted(
        rejected_rows,
        key=lambda item: str(item.get("generated_at") or ""),
        reverse=True,
    )


def _sync_factor_matrix_current_production_from_registry(
    *,
    matrix: dict[str, Any],
    runtime_dir: Path,
    generated_at: str,
) -> None:
    registry_payload = _safe_read_json(runtime_dir / "stock_selector_registry__global.json")
    if not isinstance(registry_payload, dict):
        return
    current = registry_payload.get("current") if isinstance(registry_payload.get("current"), dict) else {}
    current_metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
    if not current or not current_metadata:
        return
    manifest_path = str(current_metadata.get("manifest_path") or "").strip()
    manifest_payload = _safe_read_json(Path(manifest_path)) if manifest_path else {}
    if not isinstance(manifest_payload, dict):
        manifest_payload = {}
    _apply_factor_matrix_current_production(
        matrix=matrix,
        adopt_result={"success": True, "current": current, "version_id_after": str(current.get("version_id") or "")},
        current=current,
        current_metadata=current_metadata,
        manifest_path=manifest_path,
        scope_details_by_trader=_extract_scope_details_by_trader(
            manifest_payload=manifest_payload,
            current_metadata=current_metadata,
        ),
        generated_at=generated_at,
    )


def _apply_factor_matrix_current_production_when_adopted(
    *,
    matrix: dict[str, Any],
    context: dict[str, Any],
) -> None:
    adopt_result = context["adopt_result"]
    if not bool(adopt_result.get("success")):
        return
    _apply_factor_matrix_current_production(
        matrix=matrix,
        adopt_result=adopt_result,
        current=context["current"],
        current_metadata=context["current_metadata"],
        manifest_path=context["manifest_path"],
        scope_details_by_trader=context["scope_details_by_trader"],
        generated_at=context["generated_at"],
    )


def _update_stock_selector_factor_matrix(
    *,
    matrix_path: Path,
    runtime_dir: Path,
    report: dict[str, Any],
) -> dict[str, Any]:
    context = _collect_factor_matrix_update_context(
        matrix_path=matrix_path,
        runtime_dir=runtime_dir,
        report=report,
    )
    matrix = context["matrix"]

    _initialize_factor_matrix_header(matrix=matrix, generated_at=context["generated_at"])
    _apply_factor_matrix_current_production_when_adopted(matrix=matrix, context=context)

    record = _apply_factor_matrix_experiment_record(
        matrix=matrix,
        report=report,
        manifest_payload=context["manifest_payload"],
        manifest_path=context["manifest_path"],
    )
    _safe_write_json(matrix_path, matrix)
    return _build_factor_matrix_update_result(matrix_path=matrix_path, matrix=matrix, record=record)


def _collect_factor_matrix_rebuild_history_rows(
    repair_history_dir: Path,
) -> list[tuple[str, str, dict[str, Any]]]:
    history_rows: list[tuple[str, str, dict[str, Any]]] = []
    for path in sorted(repair_history_dir.glob("*.json")):
        payload = _safe_read_json(path)
        if not isinstance(payload, dict):
            continue
        run_id = str(payload.get("run_id") or "").strip()
        if not run_id:
            continue
        generated_at = str(payload.get("generated_at") or path.name)
        history_rows.append((generated_at, path.as_posix(), payload))
    return history_rows


def _rebuild_stock_selector_factor_matrix_from_history(
    *,
    matrix_path: Path,
    runtime_dir: Path,
    repair_history_dir: Path,
) -> dict[str, Any]:
    history_rows = _collect_factor_matrix_rebuild_history_rows(repair_history_dir)

    if not history_rows:
        return {
            "schema_version": FACTOR_MATRIX_SCHEMA_VERSION,
            "path": matrix_path.as_posix(),
            "status": "no_history",
            "history_reports_scanned": 0,
            "experiment_record_count": 0,
        }

    staging_path = matrix_path.with_name(f"{matrix_path.name}.rebuild_tmp")
    if staging_path.exists():
        staging_path.unlink()

    update_result: dict[str, Any] = {}
    for _generated_at, _path, report in sorted(history_rows, key=lambda item: (item[0], item[1])):
        update_result = _update_stock_selector_factor_matrix(
            matrix_path=staging_path,
            runtime_dir=runtime_dir,
            report=report,
        )

    staging_payload = _safe_read_json(staging_path)
    if not isinstance(staging_payload, dict):
        return {
            "schema_version": FACTOR_MATRIX_SCHEMA_VERSION,
            "path": matrix_path.as_posix(),
            "status": "failed",
            "history_reports_scanned": len(history_rows),
            "experiment_record_count": 0,
            "error": "staging_matrix_missing_or_invalid",
        }

    _sync_factor_matrix_current_production_from_registry(
        matrix=staging_payload,
        runtime_dir=runtime_dir,
        generated_at=_utc_now_iso(),
    )
    _refresh_factor_matrix_experiment_buckets(staging_payload)
    matrix_path.parent.mkdir(parents=True, exist_ok=True)
    _safe_write_json(staging_path, staging_payload)
    staging_path.replace(matrix_path)
    return {
        "schema_version": FACTOR_MATRIX_SCHEMA_VERSION,
        "path": matrix_path.as_posix(),
        "status": "rebuilt",
        "history_reports_scanned": int(len(history_rows)),
        "experiment_record_count": len(list(staging_payload.get("experiment_records") or [])),
        "pending_review_count": len(list(staging_payload.get("pending_review_experiments") or [])),
        "current_production_version_id": str((staging_payload.get("current_production") or {}).get("version_id") or ""),
        "last_update_result": update_result,
    }


globals().update({name: getattr(_selector_quality_repair_flow_helpers, name) for name in _selector_quality_repair_flow_helpers.__all__})
_selector_quality_repair_flow_helpers.configure_main_module(sys.modules[__name__])

def _run_selector_quality_repair_guarded_execution(
    *,
    runtime_dir: Path,
    model_dir: Path,
    manifest_path: Path | None,
    as_of_date: str,
    trader_types: list[str],
    run_retrain: bool,
    auto_adopt: bool,
    env_tag: str,
    note: str,
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    retrain_new_feature_coverage_gate_mode: str,
    retrain_max_date_yyyymmdd: str,
    retrain_context: dict[str, Any],
    report_context: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    paired_control_baseline_guard = _build_paired_control_baseline_guard(
        runtime_dir=runtime_dir,
        factor_matrix_payload=report_context["factor_matrix_payload"],
        paired_control_plan=dict(retrain_context.get("paired_control_plan") or {}),
    )
    if bool(run_retrain or auto_adopt) and not bool(paired_control_baseline_guard.get("allowed")):
        retrain_result = (
            _build_paired_control_baseline_guard_failure_result(guard=paired_control_baseline_guard)
            if bool(run_retrain)
            else None
        )
        adopt_result = (
            _build_paired_control_baseline_guard_failure_result(guard=paired_control_baseline_guard)
            if bool(auto_adopt)
            else None
        )
        return retrain_result, adopt_result
    return _run_selector_quality_repair_execution(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        manifest_path=manifest_path,
        as_of_date=str(as_of_date),
        trader_types=list(trader_types),
        run_retrain=bool(run_retrain),
        auto_adopt=bool(auto_adopt),
        env_tag=str(env_tag or "global"),
        note=str(note or "selector_quality_repair"),
        retrain_exclude_feature_groups=retrain_exclude_feature_groups,
        retrain_exclude_features=retrain_exclude_features,
        retrain_new_feature_coverage_gate_mode=str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        retrain_max_date_yyyymmdd=str(retrain_max_date_yyyymmdd or ""),
        retrain_context=retrain_context,
    )


def run_stock_selector_quality_repair(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
    refresh_training_manifest_snapshot: bool,
    manifest_path: Path | None,
    run_retrain: bool,
    auto_adopt: bool,
    env_tag: str,
    note: str,
    write: bool,
    retrain_exclude_feature_groups: list[str] | None = None,
    retrain_exclude_features: list[str] | None = None,
    retrain_feature_scope_spec_by_trader: dict[str, Any] | None = None,
    retrain_feature_scope_experiment: str = "",
    retrain_feature_set_experiment: str = "",
    retrain_feature_set_version: str = "",
    retrain_label_spec_overrides_by_trader: dict[str, Any] | None = None,
    retrain_shared_label_domain_experiment: str = "",
    retrain_trader_label_domain_experiment: str = "",
    retrain_research_trader_label_domain_experiment: str = "",
    retrain_sample_time_decay_half_life_days: int | None = None,
    retrain_paired_control_run_id: str = "",
    retrain_paired_control_role: str = "",
    retrain_new_feature_coverage_gate_mode: str = "repair_soft_drop",
    retrain_max_date_yyyymmdd: str = "",
    paired_control_history_keep_runs: int = DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS,
    alignment_mode: str = "formal-current",
    request_source: str = "cli",
) -> dict[str, Any]:
    paths = _resolve_paths(runtime_dir)
    normalized_alignment_mode = _normalize_alignment_mode(alignment_mode)
    normalized_request_source = str(request_source or "cli").strip() or "cli"
    run_id = f"selector_quality_repair__{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    refresh_result = _resolve_training_manifest_snapshot_step(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        trader_types=list(trader_types),
        refresh_training_manifest_snapshot=bool(refresh_training_manifest_snapshot),
        job_id=run_id,
    )
    report_context = _build_selector_quality_repair_context(
        paths=paths,
        refresh_result=refresh_result if isinstance(refresh_result, dict) else None,
    )
    retrain_context = _resolve_selector_quality_repair_retrain_context(
        trader_types=list(trader_types),
        auto_adopt=bool(auto_adopt),
        retrain_feature_scope_spec_by_trader=retrain_feature_scope_spec_by_trader,
        retrain_feature_scope_experiment=str(retrain_feature_scope_experiment or ""),
        retrain_feature_set_experiment=str(retrain_feature_set_experiment or ""),
        retrain_feature_set_version=str(retrain_feature_set_version or ""),
        retrain_label_spec_overrides_by_trader=retrain_label_spec_overrides_by_trader,
        retrain_shared_label_domain_experiment=str(retrain_shared_label_domain_experiment or ""),
        retrain_trader_label_domain_experiment=str(retrain_trader_label_domain_experiment or ""),
        retrain_research_trader_label_domain_experiment=str(retrain_research_trader_label_domain_experiment or ""),
        retrain_sample_time_decay_half_life_days=retrain_sample_time_decay_half_life_days,
        retrain_paired_control_run_id=str(retrain_paired_control_run_id or ""),
        retrain_paired_control_role=str(retrain_paired_control_role or ""),
    )
    retrain_result, adopt_result = _run_selector_quality_repair_guarded_execution(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        manifest_path=manifest_path,
        as_of_date=str(as_of_date),
        trader_types=list(trader_types),
        run_retrain=bool(run_retrain),
        auto_adopt=bool(auto_adopt),
        env_tag=str(env_tag or "global"),
        note=str(note or "selector_quality_repair"),
        retrain_exclude_feature_groups=retrain_exclude_feature_groups,
        retrain_exclude_features=retrain_exclude_features,
        retrain_new_feature_coverage_gate_mode=str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        retrain_max_date_yyyymmdd=str(retrain_max_date_yyyymmdd or ""),
        retrain_context=retrain_context,
        report_context=report_context,
    )
    report = _build_selector_quality_repair_report(
        run_id=run_id,
        as_of_date=str(as_of_date),
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        trader_types=list(trader_types),
        paths=paths,
        manifest_path=manifest_path,
        run_retrain=bool(run_retrain),
        auto_adopt=bool(auto_adopt),
        retrain_exclude_feature_groups=retrain_exclude_feature_groups,
        retrain_exclude_features=retrain_exclude_features,
        retrain_new_feature_coverage_gate_mode=str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        retrain_max_date_yyyymmdd=str(retrain_max_date_yyyymmdd or ""),
        paired_control_history_keep_runs=int(paired_control_history_keep_runs),
        retrain_paired_control_run_id=str(retrain_paired_control_run_id or ""),
        retrain_context=retrain_context,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        adopt_result=adopt_result,
        quality_payload=report_context["quality_payload"],
        weekly_rollup_payload=report_context["weekly_rollup_payload"],
        factor_governance_payload=report_context["factor_governance_payload"],
        rootcause_payload=report_context["rootcause_payload"],
        factor_matrix_payload=report_context["factor_matrix_payload"],
        weak_traders=report_context["weak_traders"],
        global_group_candidates=report_context["global_group_candidates"],
        training_group_candidates=report_context["training_group_candidates"],
        group_candidates=report_context["group_candidates"],
        profitability_gate=report_context["profitability_gate"],
    )
    report["alignment_mode"] = normalized_alignment_mode
    report["request_source"] = normalized_request_source
    inputs = report.get("inputs") if isinstance(report.get("inputs"), dict) else {}
    inputs["alignment_mode"] = normalized_alignment_mode
    inputs["request_source"] = normalized_request_source
    report["inputs"] = inputs
    return _persist_selector_quality_repair_report(
        report=report,
        write=bool(write),
        paths=paths,
        runtime_dir=runtime_dir,
        as_of_date=str(as_of_date),
        paired_control_history_keep_runs=int(paired_control_history_keep_runs),
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行选股质量修复编排入口。")
    parser.add_argument("--runtime-dir", default="", help="可选：runtime_data 根目录")
    parser.add_argument("--model-dir", default="", help="可选：models 根目录")
    parser.add_argument("--as-of-date", default="", help="可选：重训日期（YYYY-MM-DD）")
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer", help="逗号分隔 trader 列表")
    parser.add_argument(
        "--alignment-mode",
        default="formal-current",
        choices=["formal-current", "historical-baseline", "research-compare"],
        help="默认按当前正式系统口径评估 selector 修复；只有历史归因时才允许 historical-baseline",
    )
    parser.add_argument("--request-source", default="cli", help="请求来源标签（如 cli/ui/manual_review）")
    parser.add_argument("--refresh-training-manifest-snapshot", action="store_true", help="先补跑 training_manifest 质量快照")
    parser.add_argument("--manifest-path", default="", help="可选：指定 manifest 文件")
    parser.add_argument("--run-retrain", action="store_true", help="基于当前主链重训 selector")
    parser.add_argument("--auto-adopt", action="store_true", help="在重训成功后 adopt 新 manifest")
    parser.add_argument("--env-tag", default="global", help="adopt 使用的 env_tag")
    parser.add_argument("--note", default="selector_quality_repair", help="adopt 备注")
    parser.add_argument("--retrain-exclude-feature-groups", default="", help="可选：重训时排除的 source_provider 组名，逗号分隔")
    parser.add_argument("--retrain-exclude-features", default="", help="可选：重训时排除的 feature_name，逗号分隔")
    parser.add_argument(
        "--retrain-feature-scope-by-trader-json",
        default="",
        help=(
            "可选：按 trader 区分输入范围的 JSON 文本或 JSON 文件路径；"
            "建议含 by_trader/scope_evidence_run_ids/scope_decision_note，"
            "目标 trader 还可补 fit_reason/expected_money_improvement/risk_guardrail"
        ),
    )
    parser.add_argument(
        "--retrain-feature-scope-experiment",
        default="",
        help="可选：per-trader scope 正式实验预设，支持 fscope_s / fscope_t / fscope_o / fscope_e",
    )
    parser.add_argument(
        "--retrain-feature-set-experiment",
        default="",
        help=(
            "可选：候选特征集配对实验预设，当前支持 "
            + " / ".join(sorted(FEATURE_SET_EXPERIMENT_PRESETS.keys()))
        ),
    )
    parser.add_argument(
        "--retrain-feature-set-version",
        default="",
        help="可选：手工指定候选 feature_set_version；仅用于 paired-control compare，不改正式默认。",
    )
    parser.add_argument(
        "--retrain-label-spec-overrides-by-trader-json",
        default="",
        help="可选：按 trader 覆盖 label_family / industry_neutral_label / label_epsilon / tail_risk_threshold 的 JSON 文本或 JSON 文件路径",
    )
    parser.add_argument(
        "--retrain-shared-label-domain-experiment",
        default="",
        help="可选：共享基线标签域配对实验预设，支持 l1_raw_return_all / l2_industry_neutral_off_all / l3_time_decay_half_life_42 / l4_raw_return_plus_no_industry_neutral",
    )
    parser.add_argument(
        "--retrain-trader-label-domain-experiment",
        default="",
        help=(
            "可选：单 trader 标签域配对实验预设，支持 label_o_tail_guard_007 / "
            "label_e_repair_tail_guard_008 / selector_explorer_repair_confirmation_v1 / "
            "selector_explorer_repair_horizon_confirmation_v1 / "
            "selector_opportunistic_executable_quality_breakout_v1 / "
            "selector_opportunistic_front_row_drawdown_guard_v1 / "
            "selector_opportunistic_style_horizon_weighting_v1 / "
            "selector_stable_compounding_quality_floor_v1 / "
            "selector_stable_drawdown_aware_compounding_quality_v2 / "
            "selector_stable_short_mid_confirmation_floor_v1 / "
            "selector_stable_high_certainty_trade_quality_v1 / "
            "selector_stable_positive_rate_return_floor_v1 / "
            "selector_stable_return_first_compounding_v1 / "
            "selector_stable_mid_short_return_confirmation_v1 / "
            "selector_stable_profit_capture_no_cap_v1"
        ),
    )
    parser.add_argument(
        "--retrain-research-trader-label-domain-experiment",
        default="",
        help=(
            "可选：研究态单 trader 标签域实验预设，当前支持 selector_opportunistic_style_horizon_weighting_v1；"
            "只允许研究 compare，不允许正式 auto-adopt。"
        ),
    )
    parser.add_argument(
        "--retrain-sample-time-decay-half-life-days",
        type=int,
        default=0,
        help="可选：重训时覆盖样本时间衰减半衰期；0 表示沿用默认值",
    )
    parser.add_argument(
        "--retrain-new-feature-coverage-gate-mode",
        default="repair_soft_drop",
        help="重训新增特征覆盖率门模式：repair_soft_drop=实验链路自动剔除空覆盖因子；strict=沿用正式硬门",
    )
    parser.add_argument(
        "--retrain-max-date-yyyymmdd",
        default="",
        help="可选：冻结重训比较窗口的最大交易日（YYYYMMDD）；只重跑 candidate 时用它保持和旧 baseline 同一考题。",
    )
    parser.add_argument("--retrain-paired-control-run-id", default="", help="可选：公平配对实验组ID，如 pair_20260414_scope_stable_v1")
    parser.add_argument(
        "--retrain-paired-control-role",
        default="",
        help=(
            "可选：公平配对实验角色，如 baseline_shared / stable_only_delta / trend_only_delta / "
            "opportunistic_only_delta / explorer_only_delta"
        ),
    )
    parser.add_argument(
        "--paired-control-history-keep-runs",
        type=int,
        default=DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS,
        help="公平配对实验历史默认保留最近多少组 run_id；超出的旧 repair history 与其独占冻结快照将自动清理",
    )
    parser.add_argument(
        "--rebuild-factor-matrix-from-history",
        action="store_true",
        help="只从 stock_selector_quality_repair_history 重建独立因子矩阵；不重训、不 adopt",
    )
    parser.add_argument("--history-only", action="store_true", help="只打印结果，不落盘 last/history")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    from config.path_manager import get_path_manager

    pm = get_path_manager()
    runtime_dir = Path(str(args.runtime_dir or "").strip() or str(pm.get_runtime_dir()))
    model_dir = Path(str(args.model_dir or "").strip() or str(pm.get_model_dir()))
    as_of_date = str(args.as_of_date or "").strip() or date.today().isoformat()
    manifest_path = Path(str(args.manifest_path).strip()) if str(args.manifest_path or "").strip() else None
    if bool(args.rebuild_factor_matrix_from_history):
        report = _rebuild_stock_selector_factor_matrix_from_history(
            matrix_path=runtime_dir / "stock_selector_factor_matrix.json",
            runtime_dir=runtime_dir,
            repair_history_dir=runtime_dir / "stock_selector_quality_repair_history",
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    report = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=as_of_date,
        trader_types=_split_csv(args.trader_types),
        refresh_training_manifest_snapshot=bool(args.refresh_training_manifest_snapshot),
        manifest_path=manifest_path,
        run_retrain=bool(args.run_retrain),
        auto_adopt=bool(args.auto_adopt),
        env_tag=str(args.env_tag or "global"),
        note=str(args.note or "selector_quality_repair"),
        write=(not bool(args.history_only)),
        retrain_exclude_feature_groups=_split_csv(args.retrain_exclude_feature_groups, default=()),
        retrain_exclude_features=_split_csv(args.retrain_exclude_features, default=()),
        retrain_feature_scope_spec_by_trader=_load_json_text_or_path(args.retrain_feature_scope_by_trader_json),
        retrain_feature_scope_experiment=str(args.retrain_feature_scope_experiment or ""),
        retrain_feature_set_experiment=str(args.retrain_feature_set_experiment or ""),
        retrain_feature_set_version=str(args.retrain_feature_set_version or ""),
        retrain_label_spec_overrides_by_trader=_load_json_text_or_path(args.retrain_label_spec_overrides_by_trader_json),
        retrain_shared_label_domain_experiment=str(args.retrain_shared_label_domain_experiment or ""),
        retrain_trader_label_domain_experiment=str(args.retrain_trader_label_domain_experiment or ""),
        retrain_research_trader_label_domain_experiment=str(
            args.retrain_research_trader_label_domain_experiment or ""
        ),
        retrain_sample_time_decay_half_life_days=(
            int(args.retrain_sample_time_decay_half_life_days)
            if int(args.retrain_sample_time_decay_half_life_days or 0) > 0
            else None
        ),
        retrain_paired_control_run_id=str(args.retrain_paired_control_run_id or ""),
        retrain_paired_control_role=str(args.retrain_paired_control_role or ""),
        retrain_new_feature_coverage_gate_mode=str(args.retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        retrain_max_date_yyyymmdd=str(args.retrain_max_date_yyyymmdd or ""),
        paired_control_history_keep_runs=int(args.paired_control_history_keep_runs or DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS),
        alignment_mode=str(args.alignment_mode or "formal-current"),
        request_source=str(args.request_source or "cli"),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
