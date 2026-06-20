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

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from tools import stock_selector_quality_repair_flow_helpers as _selector_quality_repair_flow_helpers, stock_selector_quality_repair_priority_plan_helpers as _selector_priority_plan_helpers
from tools.stock_selector_quality_repair_presets import (  # noqa: F401
    _TRADER_LABEL_DOMAIN_PRIORITY_PRESETS,
    _TRADER_RESEARCH_LABEL_DOMAIN_PRIORITY_PRESETS,
    DEFAULT_TRADERS,
    FEATURE_SET_EXPERIMENT_PRESETS,
    PAIRED_CONTROL_BASELINE_ROLE,
    PAIRED_CONTROL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES,
    PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES,
    _build_reference_classification,
    _build_shared_scope_node,
    _normalize_scope_items,
    _normalize_scope_node,
    _normalize_trader_types,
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
_resolve_priority_repair_status_from_context = (
    _selector_priority_plan_helpers._resolve_priority_repair_status_from_context
)
_build_priority_repair_followup_command_context = (
    _selector_priority_plan_helpers._build_priority_repair_followup_command_context
)
_resolve_priority_repair_recommendation_context = (
    _selector_priority_plan_helpers._resolve_priority_repair_recommendation_context
)
_build_priority_repair_recommendation_from_priority_row = (
    _selector_priority_plan_helpers._build_priority_repair_recommendation_from_priority_row
)
_build_priority_repair_plan = _selector_priority_plan_helpers._build_priority_repair_plan
_build_factor_matrix_experiment_record = _selector_quality_repair_flow_helpers._build_factor_matrix_experiment_record
_apply_factor_matrix_current_production = (
    _selector_quality_repair_flow_helpers._apply_factor_matrix_current_production
)
_apply_factor_matrix_current_production_when_adopted = (
    _selector_quality_repair_flow_helpers._apply_factor_matrix_current_production_when_adopted
)
_apply_factor_matrix_experiment_record = (
    _selector_quality_repair_flow_helpers._apply_factor_matrix_experiment_record
)
_refresh_factor_matrix_experiment_buckets = (
    _selector_quality_repair_flow_helpers._refresh_factor_matrix_experiment_buckets
)
_sync_factor_matrix_current_production_from_registry = (
    _selector_quality_repair_flow_helpers._sync_factor_matrix_current_production_from_registry
)
_matrix_record_matches_current_production = (
    _selector_quality_repair_flow_helpers._matrix_record_matches_current_production
)
_matrix_review_record = _selector_quality_repair_flow_helpers._matrix_review_record
_collect_factor_matrix_rebuild_history_rows = (
    _selector_quality_repair_flow_helpers._collect_factor_matrix_rebuild_history_rows
)
_build_factor_matrix_rebuild_no_history_result = (
    _selector_quality_repair_flow_helpers._build_factor_matrix_rebuild_no_history_result
)
_build_factor_matrix_rebuild_failed_result = (
    _selector_quality_repair_flow_helpers._build_factor_matrix_rebuild_failed_result
)
_build_factor_matrix_rebuild_success_result = (
    _selector_quality_repair_flow_helpers._build_factor_matrix_rebuild_success_result
)
_prune_unreferenced_frozen_snapshots = _selector_quality_repair_flow_helpers._prune_unreferenced_frozen_snapshots
_prune_shared_dataset_cache_dirs_for_runs = (
    _selector_quality_repair_flow_helpers._prune_shared_dataset_cache_dirs_for_runs
)
_prune_paired_control_history = _selector_quality_repair_flow_helpers._prune_paired_control_history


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


def _rebuild_stock_selector_factor_matrix_from_history(
    *,
    matrix_path: Path,
    runtime_dir: Path,
    repair_history_dir: Path,
) -> dict[str, Any]:
    history_rows = _collect_factor_matrix_rebuild_history_rows(repair_history_dir)

    if not history_rows:
        return _build_factor_matrix_rebuild_no_history_result(matrix_path=matrix_path)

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
        return _build_factor_matrix_rebuild_failed_result(
            matrix_path=matrix_path,
            history_rows=history_rows,
        )

    _sync_factor_matrix_current_production_from_registry(
        matrix=staging_payload,
        runtime_dir=runtime_dir,
        generated_at=_utc_now_iso(),
    )
    _refresh_factor_matrix_experiment_buckets(staging_payload)
    matrix_path.parent.mkdir(parents=True, exist_ok=True)
    _safe_write_json(staging_path, staging_payload)
    staging_path.replace(matrix_path)
    return _build_factor_matrix_rebuild_success_result(
        matrix_path=matrix_path,
        history_rows=history_rows,
        staging_payload=staging_payload,
        update_result=update_result,
    )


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
    report = _apply_selector_quality_repair_request_context(
        report=report,
        alignment_mode=str(alignment_mode or "formal-current"),
        request_source=normalized_request_source,
    )
    return _persist_selector_quality_repair_report(
        report=report,
        write=bool(write),
        paths=paths,
        runtime_dir=runtime_dir,
        as_of_date=str(as_of_date),
        paired_control_history_keep_runs=int(paired_control_history_keep_runs),
    )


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
        **_build_selector_repair_cli_kwargs(
            args=args,
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date=as_of_date,
            manifest_path=manifest_path,
            default_paired_control_history_keep_runs=DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS,
        )
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
