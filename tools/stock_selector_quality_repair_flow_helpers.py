# 文件路径：tools/stock_selector_quality_repair_flow_helpers.py
# 文件名：stock_selector_quality_repair_flow_helpers.py
# 文件职责：承接 run_stock_selector_quality_repair 中 paired-control、acceptance、intervention 与报告组装的大体量流程 helper，缩小主脚本编排面。

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = [
    '_read_manifest_future_diag_by_trader',
    '_extract_final_score_row',
    '_weighted_top10_from_quality_payload',
    '_load_quality_payload_from_record',
    '_delta_materiality',
    '_resolve_paired_control_target_traders',
    '_collect_failed_target_models',
    '_find_paired_control_record',
    '_build_report_adopt_readiness_delta_row',
    '_build_report_adopt_readiness_money_blockers',
    '_collect_report_adopt_readiness_row_blockers',
    '_analyze_report_adopt_readiness_blockers',
    '_resolve_report_adopt_readiness_context',
    '_build_report_adopt_readiness_artifact_incomplete_result',
    '_build_report_adopt_readiness_precheck_result',
    '_find_report_adopt_readiness_baseline_record',
    '_build_report_adopt_readiness_missing_baseline_result',
    '_build_report_adopt_readiness_result',
    '_build_report_adopt_readiness_by_trader',
    '_build_report_adopt_readiness_pair_delta_result',
    '_build_report_adopt_readiness',
    '_paired_control_candidate_requires_baseline',
    '_build_paired_control_baseline_guard_details',
    '_build_paired_control_baseline_guard',
    '_build_paired_control_baseline_guard_failure_result',
    '_build_pool_gate_status',
    '_build_selector_acceptance_protocol',
    '_build_selector_acceptance_weighted_money_layer',
    '_build_selector_acceptance_weighted_total_score',
    '_build_selector_acceptance_drawdown_tiebreak',
    '_build_selector_acceptance_trader_row',
    '_build_selector_acceptance_compact_score_row',
    '_build_selector_acceptance_final_score_layer',
    '_resolve_selector_acceptance_summary_status',
    '_build_selector_acceptance_summary_line',
    '_collect_selector_acceptance_trader_rows',
    '_build_selector_acceptance_summary',
    '_build_selector_acceptance_policy_layers',
    '_build_training_failed_acceptance_summary',
    '_collect_weak_traders',
    '_collect_group_candidates',
    '_find_reusable_training_snapshot',
    '_collect_group_candidates_from_training_snapshot',
    '_initial_selector_intervention_state',
    '_append_selector_intervention_reasons',
    '_join_report_row_names',
    '_append_selector_intervention_next_actions',
    '_build_intervention_summary',
    '_resolve_report_quality_evidence_paths',
    '_resolve_manifest_quality_evidence_paths',
    '_refresh_training_manifest_snapshot',
    '_reuse_existing_training_snapshot_only',
    '_run_lgbm_retrain',
    '_adopt_manifest',
    '_merge_paired_control_metadata',
    '_resolve_training_manifest_snapshot_step',
    '_load_selector_quality_repair_payloads',
    '_select_effective_group_candidates',
    '_resolve_retrain_label_domain_experiment_codes',
    '_build_selector_quality_repair_context',
    '_resolve_selector_quality_repair_retrain_context',
    '_run_selector_quality_repair_execution',
    '_run_selector_quality_repair_retrain_step',
    '_run_selector_quality_repair_adopt_step',
    '_build_selector_report_label_domain_input_fields',
    '_build_selector_quality_repair_report_path_fields',
    '_build_selector_quality_repair_report_retrain_fields',
    '_build_selector_quality_repair_report_inputs',
    '_resolve_selector_quality_repair_retrain_context_parts',
    '_apply_adopt_headline_to_acceptance_summary',
    '_build_selector_quality_repair_decision',
    '_build_selector_quality_repair_report_analysis_fields',
    '_build_selector_quality_repair_report_decision_context',
    '_resolve_selector_quality_repair_acceptance_evidence_paths',
    '_selector_retrain_failed_without_fresh_quality',
    '_build_selector_quality_repair_acceptance_summary_payload',
    '_build_selector_quality_repair_adopt_section',
    '_build_selector_quality_repair_report_payload',
    '_build_selector_quality_repair_report_delivery_fields',
    '_build_selector_quality_repair_report_core_fields',
    '_persist_selector_quality_repair_report',
    '_build_selector_quality_repair_report',
]

_MAIN_MODULE: object | None = None


def _proxy_main_callable(name: str):
    def _call(*args, **kwargs):
        if _MAIN_MODULE is None:
            raise RuntimeError(f"selector_quality_repair helper main module not configured: {name}")
        return getattr(_MAIN_MODULE, name)(*args, **kwargs)

    return _call


def configure_main_module(main_module: object) -> None:
    global _MAIN_MODULE
    _MAIN_MODULE = main_module
    for name in [
        'DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS',
    'PAIRED_CONTROL_BASELINE_ROLE',
    'PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES',
    'PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES',
    'SCHEMA_VERSION',
    'SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD',
    'SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD',
    '_TRADER_CORE_HORIZONS',
    '_TRADER_LAYER_WEIGHTS',
    '_TRADER_WINDOW_WEIGHTS',
    '_build_effective_paired_control_scope_spec',
    '_build_experiment_accounting',
    '_build_priority_repair_plan',
    '_build_reference_classification',
    '_build_top20_future_diag_summary',
    '_extract_topk_payload_by_horizon',
    '_new_lgbm_job_id',
    '_normalize_alignment_mode',
    '_normalize_trader_key',
    '_pick_horizon_payload',
    '_prune_paired_control_history',
    '_resolve_existing_report_path',
    '_resolve_feature_scope_experiment',
    '_resolve_feature_set_experiment',
    '_resolve_latest_manifest_path',
    '_resolve_paths',
    '_resolve_research_trader_label_domain_experiment',
    '_resolve_shared_label_domain_experiment',
    '_resolve_trader_label_domain_experiment',
    '_safe_float_or_none',
    '_safe_read_json',
    '_safe_write_json',
    '_train_lgbm_ranker_models_from_ssot_daily_snapshots',
    '_update_recent_success_index',
    '_update_stock_selector_factor_matrix',
    '_utc_now_iso',
    '_weighted_metric_from_map',
    'build_stock_selection_quality_snapshot_from_training_manifest',
        'build_trader_quality_manifest_summary',
        'get_stock_selector_config_registry',
        'persist_stock_selection_quality_snapshot',
    ]:
        if hasattr(main_module, name):
            globals()[name] = getattr(main_module, name)
    for name in [
        '_run_lgbm_retrain',
        '_adopt_manifest',
        '_refresh_training_manifest_snapshot',
        '_update_stock_selector_factor_matrix',
    ]:
        if hasattr(main_module, name):
            globals()[name] = _proxy_main_callable(name)


def _read_manifest_future_diag_by_trader(
    runtime_dir: Path,
    manifest_path: Path | None,
) -> dict[str, dict[str, Any]]:
    manifest = manifest_path if isinstance(manifest_path, Path) else _resolve_latest_manifest_path(runtime_dir)
    if not isinstance(manifest, Path) or not manifest.exists():
        return {}
    payload = _safe_read_json(manifest)
    if not isinstance(payload, dict):
        return {}
    raw = payload.get("future_return_diagnostics_by_trader")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for trader_type, node in raw.items():
        if not isinstance(node, dict):
            continue
        val_node = node.get("val") if isinstance(node.get("val"), dict) else {}
        out[_normalize_trader_key(str(trader_type))] = dict(val_node)
    return out


def _extract_final_score_row(final_score_layer: dict[str, Any] | None, trader_type: str) -> dict[str, Any]:
    layer = final_score_layer if isinstance(final_score_layer, dict) else {}
    for item in list(layer.get("by_trader") or []):
        if not isinstance(item, dict):
            continue
        if _normalize_trader_key(str(item.get("trader_type") or "")) != _normalize_trader_key(trader_type):
            continue
        return dict(item)
    return {}


def _weighted_top10_from_quality_payload(payload: dict[str, Any] | None, trader_type: str) -> dict[str, Any]:
    by_trader = payload.get("by_trader") if isinstance(payload, dict) and isinstance(payload.get("by_trader"), dict) else {}
    trader_payload = by_trader.get(_normalize_trader_key(trader_type)) if isinstance(by_trader, dict) else {}
    trader_payload = trader_payload if isinstance(trader_payload, dict) else {}
    top10_by_horizon: dict[str, float] = {}
    for horizon in ("5d", "10d", "20d", "60d"):
        _rank_payload, topk_payload, _decile_payload = _extract_topk_payload_by_horizon(trader_payload, horizon)
        avg_return = _safe_float_or_none(topk_payload.get("avg_return"))
        if avg_return is not None:
            top10_by_horizon[horizon] = float(avg_return)
    weights = dict(_TRADER_WINDOW_WEIGHTS.get(_normalize_trader_key(trader_type)) or _TRADER_WINDOW_WEIGHTS["stable"])
    return {
        "weighted_top10_avg_return": _weighted_metric_from_map(top10_by_horizon, weights),
        "top10_avg_return_by_horizon": top10_by_horizon,
    }


def _load_quality_payload_from_record(record: dict[str, Any]) -> dict[str, Any]:
    quality_path = str(record.get("stock_selection_quality_history_path") or "").strip()
    if not quality_path:
        return {}
    resolved = Path(quality_path)
    if not resolved.exists():
        return {}
    payload = _safe_read_json(resolved)
    return payload if isinstance(payload, dict) else {}


def _delta_materiality(delta: float | None, threshold: float) -> str:
    if delta is None:
        return "missing"
    if delta <= -float(threshold):
        return "material_negative"
    if delta >= float(threshold):
        return "material_positive"
    return "noise_band"


def _resolve_paired_control_target_traders(pair_plan: dict[str, Any]) -> list[str]:
    target_traders = [
        _normalize_trader_key(str(item))
        for item in list(pair_plan.get("target_traders") or [])
        if str(item or "").strip()
    ]
    if target_traders:
        return target_traders
    single_target = str(pair_plan.get("target_trader") or "").strip()
    if single_target:
        return [_normalize_trader_key(single_target)]
    role = str(pair_plan.get("paired_control_role") or "").strip()
    if role in PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES or role in PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES:
        effective_scope_ids = (
            pair_plan.get("effective_scope_ids_by_trader")
            if isinstance(pair_plan.get("effective_scope_ids_by_trader"), dict)
            else {}
        )
        return [
            _normalize_trader_key(str(trader_type))
            for trader_type in effective_scope_ids.keys()
            if str(trader_type or "").strip()
        ]
    return []


def _collect_failed_target_models(
    *,
    retrain_node: dict[str, Any],
    target_traders: list[str],
) -> list[dict[str, str]]:
    failed_models = [
        {
            "trader_type": _normalize_trader_key(str(item.get("trader_type") or "")),
            "error": str(item.get("error") or retrain_node.get("error") or "partial_failure"),
        }
        for item in list(retrain_node.get("models") or [])
        if isinstance(item, dict)
        and not bool(item.get("success"))
        and str(item.get("trader_type") or "").strip()
    ]
    target_trader_set = set(target_traders)
    failed_target_models = [
        item for item in failed_models if not target_trader_set or item["trader_type"] in target_trader_set
    ]
    if failed_target_models:
        return failed_target_models
    if not bool(retrain_node.get("success")) and str(retrain_node.get("error") or "").strip():
        return [
            {
                "trader_type": "/".join(target_traders) if target_traders else "unknown",
                "error": str(retrain_node.get("error") or "").strip(),
            }
        ]
    return []


def _find_paired_control_record(
    experiment_rows: list[dict[str, Any]],
    *,
    pair_id: str,
    pair_role: str,
) -> dict[str, Any] | None:
    return next(
        (
            item
            for item in experiment_rows
            if isinstance(item, dict)
            and str(item.get("paired_control_run_id") or "").strip() == pair_id
            and str(item.get("paired_control_role") or "").strip() == pair_role
        ),
        None,
    )


def _build_report_adopt_readiness_delta_row(
    *,
    trader_type: str,
    baseline_quality: dict[str, Any],
    effective_quality_payload: dict[str, Any] | None,
    baseline_final_layer: dict[str, Any],
    candidate_final_layer: dict[str, Any],
) -> dict[str, Any]:
    baseline_top10 = _safe_float_or_none(
        _weighted_top10_from_quality_payload(baseline_quality, trader_type).get("weighted_top10_avg_return")
    )
    candidate_top10 = _safe_float_or_none(
        _weighted_top10_from_quality_payload(effective_quality_payload, trader_type).get("weighted_top10_avg_return")
    )
    baseline_total = _safe_float_or_none(
        _extract_final_score_row(baseline_final_layer, trader_type).get("weighted_total_score")
    )
    candidate_total = _safe_float_or_none(
        _extract_final_score_row(candidate_final_layer, trader_type).get("weighted_total_score")
    )
    delta_top10 = None if baseline_top10 is None or candidate_top10 is None else float(candidate_top10 - baseline_top10)
    delta_total = None if baseline_total is None or candidate_total is None else float(candidate_total - baseline_total)
    return {
        "trader_type": trader_type,
        "baseline_weighted_top10_avg_return": baseline_top10,
        "candidate_weighted_top10_avg_return": candidate_top10,
        "delta_weighted_top10_avg_return": delta_top10,
        "baseline_weighted_total_score": baseline_total,
        "candidate_weighted_total_score": candidate_total,
        "delta_weighted_total_score": delta_total,
        "top10_delta_materiality": _delta_materiality(
            delta_top10,
            SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD,
        ),
        "total_score_delta_materiality": _delta_materiality(
            delta_total,
            SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD,
        ),
    }


def _build_report_adopt_readiness_money_blockers(
    *,
    trader_type: str,
    delta_top10: float | None,
    total_delta: float | None,
    total_score_delta_materiality: str,
) -> list[dict[str, str]]:
    blockers: list[dict[str, str]] = []
    if delta_top10 is None:
        blockers.append(
            {
                "reason": f"{trader_type}_missing_target_money_delta",
                "headline": f"{trader_type} 缺少可复核真钱前排 delta",
            }
        )
    elif delta_top10 <= 0.0:
        blockers.append(
            {
                "reason": f"{trader_type}_top10_not_improved",
                "headline": f"{trader_type} 前排真钱层未改善(delta_top10={float(delta_top10):+.4f})",
            }
        )
    if total_score_delta_materiality == "material_negative":
        blockers.append(
            {
                "reason": f"{trader_type}_total_score_material_negative",
                "headline": f"{trader_type} 综合总分恶化(delta_total={float(total_delta or 0.0):+.4f})",
            }
        )
    return blockers


def _collect_report_adopt_readiness_row_blockers(row: dict[str, Any]) -> tuple[list[str], list[str]]:
    trader_type = str(row.get("trader_type") or "")
    delta_top10 = _safe_float_or_none(row.get("delta_weighted_top10_avg_return"))
    total_delta = _safe_float_or_none(row.get("delta_weighted_total_score"))
    blockers = _build_report_adopt_readiness_money_blockers(
        trader_type=trader_type,
        delta_top10=delta_top10,
        total_delta=total_delta,
        total_score_delta_materiality=str(row.get("total_score_delta_materiality") or ""),
    )
    return [item["reason"] for item in blockers], [item["headline"] for item in blockers]


def _analyze_report_adopt_readiness_blockers(by_trader: list[dict[str, Any]]) -> tuple[list[str], str]:
    blocked_reasons: list[str] = []
    headline_parts: list[str] = []
    for row in by_trader:
        row_reasons, row_headline_parts = _collect_report_adopt_readiness_row_blockers(row)
        blocked_reasons.extend(row_reasons)
        headline_parts.extend(row_headline_parts)
    return blocked_reasons, "当前不能 adopt：" + "；".join(headline_parts)


def _resolve_report_adopt_readiness_context(
    *,
    retrain_result: dict[str, Any] | None,
    paired_control_plan: dict[str, Any] | None,
) -> tuple[dict[str, Any], str, str, list[str]]:
    retrain_node = retrain_result if isinstance(retrain_result, dict) else {}
    pair_plan = paired_control_plan if isinstance(paired_control_plan, dict) else {}
    pair_id = str(retrain_node.get("paired_control_run_id") or pair_plan.get("paired_control_run_id") or "").strip()
    role = str(retrain_node.get("paired_control_role") or pair_plan.get("paired_control_role") or "").strip()
    target_traders = _resolve_paired_control_target_traders(pair_plan)
    return retrain_node, pair_id, role, target_traders


def _build_report_adopt_readiness_artifact_incomplete_result(
    *,
    pair_id: str,
    role: str,
    target_traders: list[str],
    failed_target_models: list[dict[str, Any]],
) -> dict[str, Any]:
    error_summary = "/".join(
        sorted(
            {
                str(item.get("error") or "")
                for item in failed_target_models
                if str(item.get("error") or "")
            }
        )
    )
    trader_summary = "/".join(str(item.get("trader_type") or "") for item in failed_target_models)
    return _build_report_adopt_readiness_result(
        status="blocked_artifact_incomplete",
        headline=f"当前不能 adopt：{trader_summary} 产物不完整（{error_summary}）",
        pair_id=pair_id,
        role=role,
        target_traders=target_traders,
        reasons=[
            "target_trader_artifact_incomplete",
            "must_rerun_target_candidate_only",
        ],
        by_trader=failed_target_models,
    )


def _build_report_adopt_readiness_precheck_result(
    *,
    retrain_node: dict[str, Any],
    pair_id: str,
    role: str,
    target_traders: list[str],
) -> dict[str, Any] | None:
    failed_target_models = _collect_failed_target_models(
        retrain_node=retrain_node,
        target_traders=target_traders,
    )
    if failed_target_models:
        return _build_report_adopt_readiness_artifact_incomplete_result(
            pair_id=pair_id,
            role=role,
            target_traders=target_traders,
            failed_target_models=failed_target_models,
        )
    if not pair_id or not role or not target_traders:
        return _build_report_adopt_readiness_result(
            status="not_paired_control_candidate",
            headline="当前报告不是待 paired control adopt 的候选，不生成首页 adopt 判断。",
            pair_id=pair_id,
            role=role,
            target_traders=target_traders,
            reasons=[],
            by_trader=[],
        )
    return None


def _find_report_adopt_readiness_baseline_record(
    *,
    factor_matrix_payload: dict[str, Any] | None,
    pair_id: str,
) -> dict[str, Any] | None:
    experiment_rows = [
        dict(item)
        for item in (
            factor_matrix_payload.get("experiment_records")
            if isinstance(factor_matrix_payload, dict) and isinstance(factor_matrix_payload.get("experiment_records"), list)
            else []
        )
        if isinstance(item, dict)
    ]
    baseline_record = _find_paired_control_record(
        experiment_rows,
        pair_id=pair_id,
        pair_role=PAIRED_CONTROL_BASELINE_ROLE,
    )
    return baseline_record if isinstance(baseline_record, dict) else None


def _build_report_adopt_readiness_missing_baseline_result(
    *,
    pair_id: str,
    role: str,
    target_traders: list[str],
) -> dict[str, Any]:
    return _build_report_adopt_readiness_result(
        status="missing_baseline_pair",
        headline=f"当前不能 adopt：paired control 缺少 baseline（{pair_id}）",
        pair_id=pair_id,
        role=role,
        target_traders=target_traders,
        reasons=["missing_baseline_shared_record"],
        by_trader=[],
    )


def _build_report_adopt_readiness_result(
    *,
    status: str,
    headline: str,
    pair_id: str,
    role: str,
    target_traders: list[str],
    reasons: list[str],
    by_trader: list[dict[str, Any]],
    baseline_run_id: str = "",
) -> dict[str, Any]:
    out = {
        "status": str(status),
        "headline": str(headline),
        "paired_control_run_id": str(pair_id),
        "paired_control_role": str(role),
        "target_traders": list(target_traders),
        "reasons": list(reasons),
        "by_trader": list(by_trader),
    }
    if str(baseline_run_id).strip():
        out["baseline_run_id"] = str(baseline_run_id)
    return out


def _build_report_adopt_readiness_by_trader(
    *,
    target_traders: list[str],
    baseline_record: dict[str, Any],
    effective_quality_payload: dict[str, Any] | None,
    acceptance_summary: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], str]:
    baseline_quality = _load_quality_payload_from_record(baseline_record)
    baseline_final_layer = (
        baseline_record.get("final_score_layer")
        if isinstance(baseline_record.get("final_score_layer"), dict)
        else {}
    )
    candidate_final_layer = (
        acceptance_summary.get("final_score_layer")
        if isinstance(acceptance_summary, dict) and isinstance(acceptance_summary.get("final_score_layer"), dict)
        else {}
    )
    by_trader = [
        _build_report_adopt_readiness_delta_row(
            trader_type=trader_type,
            baseline_quality=baseline_quality,
            effective_quality_payload=effective_quality_payload,
            baseline_final_layer=baseline_final_layer,
            candidate_final_layer=candidate_final_layer,
        )
        for trader_type in target_traders
    ]
    baseline_run_id = str(baseline_record.get("run_id") or "")
    return by_trader, baseline_run_id


def _build_report_adopt_readiness_pair_delta_result(
    *,
    pair_id: str,
    role: str,
    target_traders: list[str],
    baseline_run_id: str,
    by_trader: list[dict[str, Any]],
) -> dict[str, Any]:
    blocked_reasons, blocked_headline = _analyze_report_adopt_readiness_blockers(by_trader)
    if blocked_reasons:
        return _build_report_adopt_readiness_result(
            status="observe_or_blocked_by_pair_delta",
            headline=blocked_headline,
            pair_id=pair_id,
            role=role,
            target_traders=target_traders,
            reasons=blocked_reasons,
            baseline_run_id=baseline_run_id,
            by_trader=by_trader,
        )
    return _build_report_adopt_readiness_result(
        status="manual_adopt_candidate",
        headline="当前满足人工显式 adopt 前置证据，可进入生产候选。",
        pair_id=pair_id,
        role=role,
        target_traders=target_traders,
        reasons=[],
        baseline_run_id=baseline_run_id,
        by_trader=by_trader,
    )


def _build_report_adopt_readiness(
    *,
    factor_matrix_payload: dict[str, Any] | None,
    effective_quality_payload: dict[str, Any] | None,
    acceptance_summary: dict[str, Any] | None,
    retrain_result: dict[str, Any] | None,
    paired_control_plan: dict[str, Any] | None,
) -> dict[str, Any]:
    retrain_node, pair_id, role, target_traders = _resolve_report_adopt_readiness_context(
        retrain_result=retrain_result,
        paired_control_plan=paired_control_plan,
    )
    precheck_result = _build_report_adopt_readiness_precheck_result(
        retrain_node=retrain_node,
        pair_id=pair_id,
        role=role,
        target_traders=target_traders,
    )
    if precheck_result is not None:
        return precheck_result
    baseline_record = _find_report_adopt_readiness_baseline_record(
        factor_matrix_payload=factor_matrix_payload,
        pair_id=pair_id,
    )
    if baseline_record is None:
        return _build_report_adopt_readiness_missing_baseline_result(
            pair_id=pair_id,
            role=role,
            target_traders=target_traders,
        )
    by_trader, baseline_run_id = _build_report_adopt_readiness_by_trader(
        target_traders=target_traders,
        baseline_record=baseline_record,
        effective_quality_payload=effective_quality_payload,
        acceptance_summary=acceptance_summary,
    )
    return _build_report_adopt_readiness_pair_delta_result(
        pair_id=pair_id,
        role=role,
        target_traders=target_traders,
        baseline_run_id=baseline_run_id,
        by_trader=by_trader,
    )


def _paired_control_candidate_requires_baseline(*, pair_id: str, role: str) -> bool:
    normalized_role = str(role or "").strip()
    return bool(str(pair_id or "").strip() and normalized_role and normalized_role != PAIRED_CONTROL_BASELINE_ROLE)


def _build_paired_control_baseline_guard_details(
    *,
    runtime_dir: Path,
    baseline_record: dict[str, Any] | None,
) -> dict[str, Any]:
    blockers: list[str] = []
    baseline_run_id = ""
    baseline_manifest_path = ""
    baseline_quality_path = ""
    if not isinstance(baseline_record, dict):
        blockers.append("missing_baseline_shared_record")
    else:
        baseline_run_id = str(baseline_record.get("run_id") or "").strip()
        baseline_manifest_path = str(baseline_record.get("manifest_path") or "").strip()
        baseline_quality_path = str(baseline_record.get("stock_selection_quality_history_path") or "").strip()
        if str(baseline_record.get("record_status") or "").strip() == "training_failed":
            blockers.append("baseline_training_failed")
        if not baseline_manifest_path or _resolve_existing_report_path(
            runtime_dir=runtime_dir,
            raw_path=baseline_manifest_path,
        ) is None:
            blockers.append("baseline_manifest_missing")
        if not baseline_quality_path or _resolve_existing_report_path(
            runtime_dir=runtime_dir,
            raw_path=baseline_quality_path,
        ) is None:
            blockers.append("baseline_quality_snapshot_missing")
        final_score_layer = (
            baseline_record.get("final_score_layer")
            if isinstance(baseline_record.get("final_score_layer"), dict)
            else {}
        )
        if not list(final_score_layer.get("ranking") or []):
            blockers.append("baseline_final_score_missing")

    return {
        "blockers": blockers,
        "baseline_run_id": baseline_run_id,
        "baseline_manifest_path": baseline_manifest_path,
        "baseline_quality_path": baseline_quality_path,
    }


def _build_paired_control_baseline_guard(
    *,
    runtime_dir: Path,
    factor_matrix_payload: dict[str, Any] | None,
    paired_control_plan: dict[str, Any] | None,
) -> dict[str, Any]:
    pair_plan = paired_control_plan if isinstance(paired_control_plan, dict) else {}
    pair_id = str(pair_plan.get("paired_control_run_id") or "").strip()
    role = str(pair_plan.get("paired_control_role") or "").strip()
    target_traders = _resolve_paired_control_target_traders(pair_plan)
    if not _paired_control_candidate_requires_baseline(pair_id=pair_id, role=role):
        return {
            "enabled": False,
            "allowed": True,
            "paired_control_run_id": pair_id,
            "paired_control_role": role,
            "target_traders": target_traders,
            "reason": "not_paired_control_candidate",
            "blockers": [],
        }

    baseline_record = _find_report_adopt_readiness_baseline_record(
        factor_matrix_payload=factor_matrix_payload,
        pair_id=pair_id,
    )
    baseline_guard_details = _build_paired_control_baseline_guard_details(
        runtime_dir=runtime_dir,
        baseline_record=baseline_record,
    )
    blockers = list(baseline_guard_details["blockers"])
    baseline_run_id = str(baseline_guard_details["baseline_run_id"])
    baseline_manifest_path = str(baseline_guard_details["baseline_manifest_path"])
    baseline_quality_path = str(baseline_guard_details["baseline_quality_path"])

    return {
        "enabled": True,
        "allowed": not blockers,
        "paired_control_run_id": pair_id,
        "paired_control_role": role,
        "target_traders": target_traders,
        "baseline_run_id": baseline_run_id,
        "baseline_manifest_path": baseline_manifest_path,
        "baseline_quality_path": baseline_quality_path,
        "reason": "baseline_ready" if not blockers else "baseline_incomplete",
        "blockers": blockers,
    }


def _build_paired_control_baseline_guard_failure_result(
    *,
    guard: dict[str, Any],
) -> dict[str, Any]:
    return {
        "success": False,
        "error": "paired_control_baseline_guard_failed",
        "paired_control_run_id": str(guard.get("paired_control_run_id") or ""),
        "paired_control_role": str(guard.get("paired_control_role") or ""),
        "paired_control_baseline_guard": dict(guard),
    }


def _build_pool_gate_status(
    *,
    trader_type: str,
    profitability_gate: dict[str, Any] | None,
) -> dict[str, Any]:
    gate = profitability_gate if isinstance(profitability_gate, dict) else {}
    gate_status = str(gate.get("status") or "missing")
    gate_reason = str(gate.get("reason") or "").strip()
    core_horizons = [str(x) for x in (_TRADER_CORE_HORIZONS.get(_normalize_trader_key(trader_type)) or ["20d", "60d"])]
    by_horizon = gate.get("by_horizon") if isinstance(gate.get("by_horizon"), dict) else {}
    core_values: list[float] = []
    core_missing: list[str] = []
    for horizon in core_horizons:
        digits = "".join(ch for ch in str(horizon) if ch.isdigit())
        try:
            node = by_horizon.get(int(digits)) if digits else None
        except (TypeError, ValueError, KeyError, AttributeError):
            node = None
        weeks = node.get("weeks") if isinstance(node, dict) else []
        valid = [
            _safe_float_or_none(item.get("mean_cand_minus_eq_ret"))
            for item in weeks
            if isinstance(item, dict) and item.get("mean_cand_minus_eq_ret") is not None
        ]
        valid = [float(x) for x in valid if x is not None]
        if not valid:
            core_missing.append(str(horizon))
            continue
        core_values.append(float(sum(valid) / len(valid)))
    core_mean = float(sum(core_values) / len(core_values)) if core_values else None
    if gate_status == "fail" and any(float(x) < -0.02 for x in core_values):
        status = "redline_fail"
    elif gate_status == "fail" or (core_mean is not None and core_mean < 0.0):
        status = "soft_penalty"
    elif gate_status in {"pass", "ok"}:
        status = "healthy_or_improving"
    else:
        status = "review_required"
    return {
        "status": status,
        "gate_status": gate_status,
        "gate_reason": gate_reason,
        "core_horizons": core_horizons,
        "core_mean_cand_minus_eq_ret": core_mean,
        "missing_core_horizons": core_missing,
    }


def _build_selector_acceptance_protocol() -> dict[str, Any]:
    return {
        "version": "selector_money_first_v2",
        "summary_line": "先看按 trader 风格加权的 5d/10d/20d/60d 真钱层，再看前排整体宽口径；per-trader 因子已验证改善时可小步纳入对应 trader，profitability_gate 只做整体健康提示。",
        "window_weights_by_trader": dict(_TRADER_WINDOW_WEIGHTS),
        "layer_weights_by_trader": dict(_TRADER_LAYER_WEIGHTS),
        "core_horizons_by_trader": dict(_TRADER_CORE_HORIZONS),
        "priority_order": [
            {
                "rank": 1,
                "layer": "weighted_money_first",
                "fields": ["topk_quality_by_horizon.5d/10d/20d/60d.avg_return", "window_weights_by_trader.*"],
                "note": "先看按 trader 风格加权后的 Top10 真钱收益；短周期 trader 不再被统一 20d/60d 主裁判误伤。",
            },
            {
                "rank": 2,
                "layer": "top20_breadth",
                "fields": ["future_return_diagnostics_by_trader.*.pred_top20pct_vs_equal_weight_group_mean"],
                "note": "再看前排整体是否稳定优于组内等权，避免只靠 1~2 只运气股好看。",
            },
            {
                "rank": 3,
                "layer": "pool_health",
                "fields": ["promotion_evidence_last.profitability_gate.status", "promotion_evidence_last.profitability_gate.by_horizon", "mean_cand_minus_eq_ret"],
                "note": "整体股票池不再要求永远全面转正；profitability_gate 不再一票否决已验证的 per-trader 个性因子，只用于提示整体股票池是否仍需继续修。",
            },
            {
                "rank": 4,
                "layer": "drawdown_tiebreak",
                "fields": ["topk_quality_by_horizon.*.avg_max_drawdown", "topk_quality_by_horizon.*.worst_max_drawdown"],
                "note": "回撤只做低权重 tie-break（并列时再看），避免为了小回撤牺牲真钱主目标。",
            },
            {
                "rank": 5,
                "layer": "ranking_explain_only",
                "fields": ["rank_ic_by_horizon.*.rank_ic_mean", "rank_ic_by_horizon.*.ic_ir", "decile_spread_by_horizon.*.spread"],
                "note": "rank_ic / decile_spread 只做解释，不得先于真钱层决定 adopt。",
            },
        ],
    }


def _build_selector_acceptance_weighted_money_layer(
    *,
    trader_payload: dict[str, Any],
    window_weights: dict[str, float],
) -> tuple[dict[str, float], dict[str, Any], float | None]:
    top10_by_horizon: dict[str, float] = {}
    ranking_explain: dict[str, Any] = {}
    for horizon in ("5d", "10d", "20d", "60d"):
        rank_payload, topk_payload, decile_payload = _extract_topk_payload_by_horizon(trader_payload, horizon)
        top10_val = _safe_float_or_none(topk_payload.get("avg_return"))
        if top10_val is not None:
            top10_by_horizon[horizon] = float(top10_val)
        ranking_explain[horizon] = {
            "rank_ic_mean": _safe_float_or_none(rank_payload.get("rank_ic_mean")),
            "decile_spread": _safe_float_or_none(decile_payload.get("spread")),
        }
    weighted_top10 = _weighted_metric_from_map(top10_by_horizon, window_weights)
    return top10_by_horizon, ranking_explain, weighted_top10


def _build_selector_acceptance_weighted_total_score(
    *,
    weighted_top10: float | None,
    top20_summary: dict[str, Any],
    pool_gate: dict[str, Any],
    layer_weights: dict[str, float],
) -> float | None:
    layer_score_parts: list[float] = []
    if weighted_top10 is not None:
        layer_score_parts.append(float(weighted_top10) * float(layer_weights.get("top10", 0.0)))
    top20_score = _safe_float_or_none(top20_summary.get("weighted_excess_return_score"))
    if top20_score is not None:
        layer_score_parts.append(float(top20_score) * float(layer_weights.get("top20", 0.0)))
    pool_score = _safe_float_or_none(pool_gate.get("core_mean_cand_minus_eq_ret"))
    if pool_score is not None:
        layer_score_parts.append(float(pool_score) * float(layer_weights.get("pool", 0.0)))
    return float(sum(layer_score_parts)) if layer_score_parts else None


def _build_selector_acceptance_drawdown_tiebreak(trader_payload: dict[str, Any]) -> dict[str, Any]:
    topk_quality = trader_payload.get("topk_quality_by_horizon")
    topk_quality = topk_quality if isinstance(topk_quality, dict) else {}
    topk_20d = topk_quality.get("20d") if isinstance(topk_quality.get("20d"), dict) else {}
    topk_60d = topk_quality.get("60d") if isinstance(topk_quality.get("60d"), dict) else {}
    avg_mdd = _safe_float_or_none(topk_20d.get("avg_max_drawdown"))
    worst_mdd = _safe_float_or_none(topk_60d.get("worst_max_drawdown"))
    return {
        "avg_max_drawdown": avg_mdd,
        "worst_max_drawdown": worst_mdd,
        "status": "available" if avg_mdd is not None or worst_mdd is not None else "missing",
    }


def _build_selector_acceptance_trader_row(
    *,
    trader_type: str,
    trader_payload: dict[str, Any],
    future_diag_by_trader: dict[str, Any],
    profitability_gate: dict[str, Any] | None,
) -> dict[str, Any]:
    trader_key = _normalize_trader_key(str(trader_type))
    window_weights = dict(_TRADER_WINDOW_WEIGHTS.get(trader_key) or _TRADER_WINDOW_WEIGHTS["stable"])
    layer_weights = dict(_TRADER_LAYER_WEIGHTS.get(trader_key) or _TRADER_LAYER_WEIGHTS["stable"])
    top10_by_horizon, ranking_explain, weighted_top10 = _build_selector_acceptance_weighted_money_layer(
        trader_payload=trader_payload,
        window_weights=window_weights,
    )
    top20_summary = _build_top20_future_diag_summary(
        diag_by_horizon=future_diag_by_trader.get(trader_key),
        weights=window_weights,
    )
    pool_gate = _build_pool_gate_status(trader_type=trader_key, profitability_gate=profitability_gate)
    weighted_total_score = _build_selector_acceptance_weighted_total_score(
        weighted_top10=weighted_top10,
        top20_summary=top20_summary,
        pool_gate=pool_gate,
        layer_weights=layer_weights,
    )
    return {
        "trader_type": str(trader_key),
        "window_weights": dict(window_weights),
        "layer_weights": dict(layer_weights),
        "weighted_money_layer": {
            "weighted_top10_avg_return": weighted_top10,
            "top10_avg_return_by_horizon": dict(top10_by_horizon),
            "status": (
                "improving_or_flat"
                if weighted_top10 is not None and weighted_top10 >= 0.0
                else ("negative" if weighted_top10 is not None else "missing")
            ),
        },
        "breadth_layer": dict(top20_summary),
        "pool_health_layer": dict(pool_gate),
        "weighted_total_score": weighted_total_score,
        "drawdown_tiebreak": _build_selector_acceptance_drawdown_tiebreak(trader_payload),
        "ranking_explain_only": dict(ranking_explain),
    }


def _build_selector_acceptance_compact_score_row(row: dict[str, Any]) -> dict[str, Any]:
    trader_type = str(row.get("trader_type") or "").strip()
    weighted_money_layer = row.get("weighted_money_layer") if isinstance(row.get("weighted_money_layer"), dict) else {}
    breadth_layer = row.get("breadth_layer") if isinstance(row.get("breadth_layer"), dict) else {}
    pool_health_layer = row.get("pool_health_layer") if isinstance(row.get("pool_health_layer"), dict) else {}
    return {
        "trader_type": trader_type,
        "weighted_total_score": _safe_float_or_none(row.get("weighted_total_score")),
        "weighted_top10_avg_return": _safe_float_or_none(weighted_money_layer.get("weighted_top10_avg_return")),
        "weighted_status": str(weighted_money_layer.get("status") or ""),
        "breadth_status": str(breadth_layer.get("status") or ""),
        "pool_status": str(pool_health_layer.get("status") or ""),
    }


def _build_selector_acceptance_final_score_layer(
    *,
    status: str,
    trader_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    scored_rows: list[dict[str, Any]] = []
    missing_score_rows: list[dict[str, Any]] = []
    for row in trader_rows:
        if not isinstance(row, dict):
            continue
        compact_row = _build_selector_acceptance_compact_score_row(row)
        if compact_row["weighted_total_score"] is None:
            missing_score_rows.append(compact_row)
        else:
            scored_rows.append(compact_row)
    scored_rows.sort(key=lambda item: float(item.get("weighted_total_score") or 0.0), reverse=True)
    final_score_rows: list[dict[str, Any]] = []
    for rank, row in enumerate(scored_rows, start=1):
        row_out = dict(row)
        row_out["rank"] = int(rank)
        final_score_rows.append(row_out)
    for row in missing_score_rows:
        row_out = dict(row)
        row_out["rank"] = None
        final_score_rows.append(row_out)
    overall_mean_score = (
        float(sum(float(row.get("weighted_total_score") or 0.0) for row in scored_rows) / len(scored_rows))
        if scored_rows
        else None
    )
    best_trader = dict(scored_rows[0]) if scored_rows else {}
    worst_trader = dict(scored_rows[-1]) if scored_rows else {}
    ranking = [str(row.get("trader_type") or "") for row in scored_rows if str(row.get("trader_type") or "").strip()]
    final_score_parts: list[str] = []
    if scored_rows:
        final_score_parts.append(
            f"综合总分最高={str(best_trader.get('trader_type') or '')}({float(best_trader.get('weighted_total_score') or 0.0):+.4f})"
        )
        final_score_parts.append(
            f"最低={str(worst_trader.get('trader_type') or '')}({float(worst_trader.get('weighted_total_score') or 0.0):+.4f})"
        )
        if overall_mean_score is not None:
            final_score_parts.append(f"4类 trader 均分={float(overall_mean_score):+.4f}")
    else:
        final_score_parts.append("当前缺少可计算的综合总分")
    summary_line = "｜".join(final_score_parts)
    return {
        "status": status,
        "summary_line": summary_line,
        "overall_mean_score": overall_mean_score,
        "best_trader": best_trader,
        "worst_trader": worst_trader,
        "ranking": ranking,
        "by_trader": final_score_rows,
    }


def _resolve_selector_acceptance_summary_status(
    *,
    any_redline: bool,
    any_soft_penalty: bool,
    gate_status: str,
) -> str:
    if any_redline:
        return "weighted_money_redline_blocked"
    if any_soft_penalty:
        return "weighted_money_soft_penalty"
    if gate_status in {"pass", "ok"}:
        return "weighted_money_ready"
    return "weighted_money_review"


def _build_selector_acceptance_summary_line(
    *,
    any_redline: bool,
    any_soft_penalty: bool,
    gate_status: str,
    gate_reason: str,
    any_drawdown_available: bool,
) -> str:
    summary_parts = []
    if any_redline:
        summary_parts.append("目标 trader 加权真钱层或整体股票池触发红线失败，禁止 adopt")
    elif any_soft_penalty:
        summary_parts.append("整体股票池仅轻微偏弱，当前只允许继续观察，不直接 adopt")
    if gate_status:
        summary_parts.append(f"profitability_gate={gate_status}")
    if gate_reason:
        summary_parts.append(gate_reason)
    if not any_drawdown_available:
        summary_parts.append("当前 quality 快照缺少回撤字段，回撤层暂只能留空")
    return "｜".join(summary_parts) if summary_parts else "当前无可用 selector 验收摘要。"


def _collect_selector_acceptance_trader_rows(
    *,
    by_trader: dict[str, Any],
    future_diag_by_trader: dict[str, Any],
    profitability_gate: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], bool, bool, bool]:
    trader_rows: list[dict[str, Any]] = []
    any_redline = False
    any_soft_penalty = False
    any_drawdown_available = False
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        trader_row = _build_selector_acceptance_trader_row(
            trader_type=str(trader_type),
            trader_payload=trader_payload,
            future_diag_by_trader=future_diag_by_trader,
            profitability_gate=profitability_gate,
        )
        drawdown_tiebreak = (
            trader_row.get("drawdown_tiebreak") if isinstance(trader_row.get("drawdown_tiebreak"), dict) else {}
        )
        pool_gate = trader_row.get("pool_health_layer") if isinstance(trader_row.get("pool_health_layer"), dict) else {}
        avg_mdd = _safe_float_or_none(drawdown_tiebreak.get("avg_max_drawdown"))
        worst_mdd = _safe_float_or_none(drawdown_tiebreak.get("worst_max_drawdown"))
        if avg_mdd is not None or worst_mdd is not None:
            any_drawdown_available = True
        if str(pool_gate.get("status") or "") == "redline_fail":
            any_redline = True
        elif str(pool_gate.get("status") or "") == "soft_penalty":
            any_soft_penalty = True
        trader_rows.append(trader_row)
    return trader_rows, any_redline, any_soft_penalty, any_drawdown_available


def _build_selector_acceptance_summary(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    quality_payload: dict[str, Any] | None,
    profitability_gate: dict[str, Any] | None,
) -> dict[str, Any]:
    payload = quality_payload if isinstance(quality_payload, dict) else {}
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    future_diag_by_trader = _read_manifest_future_diag_by_trader(runtime_dir, manifest_path)
    trader_rows, any_redline, any_soft_penalty, any_drawdown_available = (
        _collect_selector_acceptance_trader_rows(
            by_trader=by_trader,
            future_diag_by_trader=future_diag_by_trader,
            profitability_gate=profitability_gate,
        )
    )
    gate = profitability_gate if isinstance(profitability_gate, dict) else {}
    gate_status = str(gate.get("status") or "missing")
    gate_reason = str(gate.get("reason") or "").strip()
    status = _resolve_selector_acceptance_summary_status(
        any_redline=any_redline,
        any_soft_penalty=any_soft_penalty,
        gate_status=gate_status,
    )
    summary_line = _build_selector_acceptance_summary_line(
        any_redline=any_redline,
        any_soft_penalty=any_soft_penalty,
        gate_status=gate_status,
        gate_reason=gate_reason,
        any_drawdown_available=any_drawdown_available,
    )
    policy_layers = _build_selector_acceptance_policy_layers(
        any_redline=any_redline,
        any_soft_penalty=any_soft_penalty,
        any_drawdown_available=any_drawdown_available,
    )
    final_score_layer = _build_selector_acceptance_final_score_layer(status=status, trader_rows=trader_rows)
    return {
        "status": status,
        "summary_line": summary_line,
        "weighted_money_layer": {
            "status": policy_layers["money_status"],
            "by_trader": trader_rows,
        },
        "final_score_layer": final_score_layer,
        "profitability_gate_layer": {
            "status": gate_status,
            "reason": gate_reason,
        },
        "pool_health_layer": policy_layers["pool_health_layer"],
        "factor_adoption_policy_layer": policy_layers["factor_adoption_policy_layer"],
        "drawdown_tiebreak_layer": policy_layers["drawdown_tiebreak_layer"],
        "ranking_explain_only_layer": policy_layers["ranking_explain_only_layer"],
    }


def _build_selector_acceptance_policy_layers(
    *,
    any_redline: bool,
    any_soft_penalty: bool,
    any_drawdown_available: bool,
) -> dict[str, Any]:
    money_status = (
        "redline_fail_present"
        if any_redline
        else ("soft_penalty_present" if any_soft_penalty else "healthy_or_review")
    )
    return {
        "money_status": money_status,
        "pool_health_layer": {
            "status": money_status,
            "policy_note": "整体股票池不再要求永远全面转正；profitability_gate 只做整体健康提示，不再一票否决已验证的 per-trader 个性因子。",
        },
        "factor_adoption_policy_layer": {
            "status": "per_trader_adopt_allowed_with_evidence",
            "policy_note": "因子实验按 4 个 trader 分别判断：全部受益进入 shared_scope；1~3 个 trader 受益则进入对应 trader 个性 scope；负面 trader 禁止共享。",
            "profitability_gate_policy": "global_health_hint_not_per_trader_hard_block",
        },
        "drawdown_tiebreak_layer": {
            "status": "available" if any_drawdown_available else "missing",
        },
        "ranking_explain_only_layer": {
            "status": "explain_only",
            "note": "排序指标只做解释，不得先于真钱层决定 adopt。",
        },
    }


def _build_training_failed_acceptance_summary(
    *,
    retrain_result: dict[str, Any] | None,
) -> dict[str, Any]:
    retrain_node = dict(retrain_result or {}) if isinstance(retrain_result, dict) else {}
    error_code = str(retrain_node.get("error") or "training_failed").strip() or "training_failed"
    summary_line = f"本轮 selector 重训失败，暂无新的质量证据；error={error_code}"
    return {
        "status": "training_failed_no_fresh_quality",
        "summary_line": summary_line,
        "weighted_money_layer": {
            "status": "missing_due_to_training_failure",
            "by_trader": [],
        },
        "final_score_layer": {
            "status": "missing_due_to_training_failure",
            "summary_line": summary_line,
            "overall_mean_score": None,
            "best_trader": {},
            "worst_trader": {},
            "ranking": [],
            "by_trader": [],
        },
        "profitability_gate_layer": {
            "status": "training_failed",
            "reason": error_code,
        },
        "pool_health_layer": {
            "status": "training_failed",
            "policy_note": "本轮训练没有形成新质量快照，不能把旧快照误读为本轮成绩。",
        },
        "drawdown_tiebreak_layer": {
            "status": "missing_due_to_training_failure",
        },
        "ranking_explain_only_layer": {
            "status": "missing_due_to_training_failure",
            "note": "本轮训练失败后不再回退旧 quality 快照生成伪本轮解释。",
        },
    }


def _collect_weak_traders(quality_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    payload = quality_payload if isinstance(quality_payload, dict) else {}
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    out: list[dict[str, Any]] = []
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        horizon, rank_payload, topk_payload, decile_payload = _pick_horizon_payload(trader_payload)
        if not horizon:
            continue
        rank_ic_mean = float(rank_payload.get("rank_ic_mean") or 0.0)
        ic_ir = float(rank_payload.get("ic_ir") or 0.0)
        topk_avg_return = float(topk_payload.get("avg_return") or 0.0)
        decile_spread = float(decile_payload.get("spread") or 0.0)
        negative_signals: list[str] = []
        if rank_ic_mean < 0.0:
            negative_signals.append("rank_ic_mean<0")
        if ic_ir < 0.0:
            negative_signals.append("ic_ir<0")
        if topk_avg_return < 0.0:
            negative_signals.append("topk_avg_return<0")
        if decile_spread < 0.0:
            negative_signals.append("decile_spread<0")
        status = "weak" if len(negative_signals) >= 2 else ("watch" if negative_signals else "ok")
        out.append(
            {
                "trader_type": str(trader_type),
                "horizon": horizon,
                "status": status,
                "sample_days": int(rank_payload.get("sample_days") or 0),
                "rank_ic_mean": rank_ic_mean,
                "ic_ir": ic_ir,
                "topk_avg_return": topk_avg_return,
                "decile_spread": decile_spread,
                "negative_signals": negative_signals,
            }
        )
    order = {"weak": 0, "watch": 1, "ok": 2}
    out.sort(key=lambda item: (order.get(str(item.get("status") or "ok"), 9), str(item.get("trader_type") or "")))
    return out


def _collect_group_candidates(factor_governance_payload: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    payload = factor_governance_payload if isinstance(factor_governance_payload, dict) else {}
    groups = [dict(item) for item in (payload.get("group_rollups") or []) if isinstance(item, dict)]

    def _pick(code: str, *, reverse: bool) -> list[dict[str, Any]]:
        matched = [item for item in groups if str(item.get("readonly_governance_code") or "") == code]
        matched.sort(key=lambda item: float(item.get("avg_rank_ic_mean") or 0.0), reverse=reverse)
        return [
            {
                "group_name": str(item.get("group_name") or ""),
                "readonly_governance_code": str(item.get("readonly_governance_code") or ""),
                "avg_rank_ic_mean": float(item.get("avg_rank_ic_mean") or 0.0),
                "avg_ic_ir": float(item.get("avg_ic_ir") or 0.0),
                "latest_as_of_date": str(item.get("latest_as_of_date") or ""),
                "detail_row_count": int(item.get("detail_row_count") or 0),
            }
            for item in matched[:5]
        ]

    return {
        "risk_groups": _pick("degrade_watch", reverse=False),
        "data_attention_groups": _pick("data_readiness_attention", reverse=True),
        "keep_observe_groups": _pick("keep_observe", reverse=True),
    }


def _find_reusable_training_snapshot(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
) -> tuple[Path | None, dict[str, Any] | None]:
    history_dir = runtime_dir / "stock_selection_quality_history"
    if not history_dir.exists():
        return None, None
    manifest = manifest_path if isinstance(manifest_path, Path) else _resolve_latest_manifest_path(runtime_dir)
    manifest_name = str(manifest.name) if isinstance(manifest, Path) else ""
    manifest_as_of_date = str(manifest.name[:10]) if isinstance(manifest, Path) else ""
    candidates = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    ranked: list[tuple[tuple[int, int, int, float], Path, dict[str, Any]]] = []
    for path in candidates:
        payload = _safe_read_json(path)
        if not isinstance(payload, dict):
            continue
        source = str(payload.get("source") or "")
        if source not in {"training_manifest_full_features", "ssot_cross_section_ranker_groups"}:
            continue
        by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
        has_feature_groups = any(
            isinstance(trader_payload, dict)
            and any(
                isinstance(group_payload, dict) and bool(group_payload)
                for group_payload in list((trader_payload.get("feature_group_ic_by_horizon") or {}).values())
            )
            for trader_payload in by_trader.values()
        )
        if not has_feature_groups:
            continue
        meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        source_manifest_name = str(meta.get("source_manifest_name") or "")
        group_names: set[str] = set()
        non_ungrouped_names: set[str] = set()
        for trader_payload in by_trader.values():
            if not isinstance(trader_payload, dict):
                continue
            feature_group_map = (
                trader_payload.get("feature_group_ic_by_horizon")
                if isinstance(trader_payload.get("feature_group_ic_by_horizon"), dict)
                else {}
            )
            for group_payload in feature_group_map.values():
                if not isinstance(group_payload, dict):
                    continue
                for group_name in group_payload.keys():
                    text = str(group_name or "").strip()
                    if not text:
                        continue
                    group_names.add(text)
                    if text != "ungrouped":
                        non_ungrouped_names.add(text)
        manifest_match = int(bool(manifest_name and source_manifest_name == manifest_name))
        as_of_match = int(bool(manifest_as_of_date and str(payload.get("as_of_date") or "") == manifest_as_of_date))
        ranked.append(
            (
                (
                    manifest_match,
                    int(len(non_ungrouped_names)),
                    int(len(group_names)),
                    float(path.stat().st_mtime),
                ),
                path,
                payload,
            )
        )
        if not manifest_match and not as_of_match:
            continue
    if not ranked:
        return None, None
    ranked.sort(key=lambda item: item[0], reverse=True)
    best = ranked[0]
    return best[1], best[2]


def _collect_group_candidates_from_training_snapshot(
    training_snapshot_payload: dict[str, Any] | None,
    *,
    trader_types: list[str],
) -> dict[str, list[dict[str, Any]]]:
    payload = training_snapshot_payload if isinstance(training_snapshot_payload, dict) else {}
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    trader_filter = {str(item).strip().lower() for item in list(trader_types or []) if str(item).strip()}
    bucket: dict[str, dict[str, Any]] = {}
    for trader_type, trader_payload in by_trader.items():
        trader_key = str(trader_type or "").strip().lower()
        if trader_filter and trader_key not in trader_filter:
            continue
        if not isinstance(trader_payload, dict):
            continue
        feature_group_map = (
            trader_payload.get("feature_group_ic_by_horizon")
            if isinstance(trader_payload.get("feature_group_ic_by_horizon"), dict)
            else {}
        )
        for horizon_key, group_payload in feature_group_map.items():
            if not isinstance(group_payload, dict):
                continue
            for group_name, summary in group_payload.items():
                if not isinstance(summary, dict):
                    continue
                ent = bucket.setdefault(
                    str(group_name),
                    {
                        "group_name": str(group_name),
                        "readonly_governance_code": "training_snapshot_watch",
                        "avg_rank_ic_mean_values": [],
                        "avg_ic_ir_values": [],
                        "observed_pairs": [],
                    },
                )
                ent["avg_rank_ic_mean_values"].append(float(summary.get("rank_ic_mean") or 0.0))
                ent["avg_ic_ir_values"].append(float(summary.get("ic_ir") or 0.0))
                ent["observed_pairs"].append(f"{trader_key}:{str(horizon_key)}")

    risk_groups: list[dict[str, Any]] = []
    keep_groups: list[dict[str, Any]] = []
    for item in bucket.values():
        rank_values = list(item.get("avg_rank_ic_mean_values") or [])
        icir_values = list(item.get("avg_ic_ir_values") or [])
        avg_rank_ic_mean = float(sum(rank_values) / len(rank_values)) if rank_values else 0.0
        avg_ic_ir = float(sum(icir_values) / len(icir_values)) if icir_values else 0.0
        row = {
            "group_name": str(item.get("group_name") or ""),
            "readonly_governance_code": "training_snapshot_risk" if avg_rank_ic_mean < 0.0 and avg_ic_ir < 0.0 else "training_snapshot_keep",
            "avg_rank_ic_mean": avg_rank_ic_mean,
            "avg_ic_ir": avg_ic_ir,
            "detail_row_count": int(len(rank_values)),
            "observed_pairs": list(item.get("observed_pairs") or []),
        }
        if avg_rank_ic_mean < -0.02 and avg_ic_ir < 0.0:
            risk_groups.append(row)
        elif avg_rank_ic_mean > 0.02 and avg_ic_ir > 0.0:
            keep_groups.append(row)

    risk_groups.sort(key=lambda item: (float(item.get("avg_rank_ic_mean") or 0.0), float(item.get("avg_ic_ir") or 0.0)))
    keep_groups.sort(key=lambda item: (float(item.get("avg_rank_ic_mean") or 0.0), float(item.get("avg_ic_ir") or 0.0)), reverse=True)
    return {
        "risk_groups": risk_groups[:5],
        "data_attention_groups": [],
        "keep_observe_groups": keep_groups[:5],
    }


def _initial_selector_intervention_state(
    *,
    gate_status: str,
    has_weak_or_risk: bool,
    retrain_result: dict[str, Any] | None,
    adopt_result: dict[str, Any] | None,
) -> tuple[str, str, str, list[str], list[str]]:
    severity = "success"
    status = "healthy"
    title = "当前没有看到必须立刻人工介入的 selector 风险。"
    reasons: list[str] = []
    next_actions: list[str] = []
    if isinstance(adopt_result, dict) and bool(adopt_result.get("success")):
        severity = "success"
        status = "adopted"
        title = "新 selector 已 adopt，下一步重点看真钱证据是否跟着改善。"
        next_actions.extend(
            [
                "继续观察 `promotion_evidence_last.json::profitability_gate` 是否回升。",
                "继续观察 `stock_selection_quality_last.json` 的 20d / 60d 排序质量是否同步改善。",
            ]
        )
    elif isinstance(retrain_result, dict) and bool(retrain_result.get("success")):
        severity = "warning"
        status = "retrained_pending_adopt"
        title = "新 selector 已重训完成，但还需要看结果并决定是否 adopt。"
        reasons.append("已经拿到新 manifest，下一步应先看新旧质量证据，再决定是否采用。")
        next_actions.extend(
            [
                "检查新 manifest 的 `stock_selection_quality_snapshot_path` 与按 trader 质量摘要。",
                "若新证据改善，再执行 adopt；不要因为训练成功就直接默认切换。",
            ]
        )
    elif gate_status == "fail":
        severity = "error"
        status = "review_required"
        title = "现在建议人工介入修 selector，不建议继续把 RL 训练当主修法。"
        reasons.append("正式赚钱门禁显示候选组合相对等权偏弱，说明上游题库本身已经拖累真钱结果。")
    elif has_weak_or_risk:
        severity = "warning"
        status = "watch"
        title = "当前选股质量已经出现偏弱迹象，建议尽快补做 selector 诊断。"
    return severity, status, title, reasons, next_actions


def _append_selector_intervention_reasons(
    *,
    reasons: list[str],
    weak_trader_rows: list[dict[str, Any]],
    watch_trader_rows: list[dict[str, Any]],
    risk_groups: list[dict[str, Any]],
    data_groups: list[dict[str, Any]],
    refresh_result: dict[str, Any] | None,
) -> None:

    if weak_trader_rows:
        reasons.append(f"这些 trader 最近排序和 TopK 收益同时偏弱：{_join_report_row_names(weak_trader_rows, 'trader_type')}。")
    elif watch_trader_rows:
        reasons.append(f"这些 trader 已进入观察态：{_join_report_row_names(watch_trader_rows, 'trader_type')}。")

    if risk_groups:
        reasons.append(
            f"因子治理只读层把这些组标成 `degrade_watch`（人话：更像拖后腿候选）："
            f"{_join_report_row_names(risk_groups, 'group_name')}。"
        )
    if data_groups:
        reasons.append(f"这些组更像“数据还不够完整”，应先补样本后再判断：{_join_report_row_names(data_groups, 'group_name')}。")
    if isinstance(refresh_result, dict) and bool(refresh_result.get("success")):
        mode = str(refresh_result.get("mode") or "")
        if mode == "reuse_existing_training_snapshot":
            reasons.append("已复用现成训练域全特征快照，可直接据此定位弱组，不必每次重跑大诊断。")
        else:
            reasons.append("已补跑训练域全特征诊断，可直接据此定位弱组，不必凭感觉改 selector。")


def _join_report_row_names(rows: list[dict[str, Any]], field: str, *, limit: int = 4) -> str:
    return "、".join(str(item.get(field) or "") for item in rows[:limit])


def _append_selector_intervention_next_actions(
    *,
    next_actions: list[str],
    status: str,
    refresh_result: dict[str, Any] | None,
) -> None:
    if status in {"review_required", "watch"}:
        if not (isinstance(refresh_result, dict) and bool(refresh_result.get("success"))):
            next_actions.append("先补跑 `--refresh-training-manifest-snapshot`，把“弱在哪组”定位清楚。")
        next_actions.extend(
            [
                "优先排查 `degrade_watch` 组，再决定做降级、收口或退出默认启用候选。",
                "确认修法后，复用现有 `lgbm_training_runtime` 重训 selector。",
                "只有当新 selector 证据改善时，才 adopt 新版本并恢复 RL 正常节奏。",
            ]
        )
    if not next_actions:
        next_actions.append("保持自动监控，只有当门禁转弱或弱组持续放大时再人工介入。")


def _build_intervention_summary(
    *,
    profitability_gate: dict[str, Any] | None,
    weak_traders: list[dict[str, Any]],
    group_candidates: dict[str, list[dict[str, Any]]],
    refresh_result: dict[str, Any] | None,
    retrain_result: dict[str, Any] | None,
    adopt_result: dict[str, Any] | None,
) -> dict[str, Any]:
    gate = profitability_gate if isinstance(profitability_gate, dict) else {}
    gate_status = str(gate.get("status") or "missing")
    weak_trader_rows = [item for item in weak_traders if str(item.get("status") or "") == "weak"]
    watch_trader_rows = [item for item in weak_traders if str(item.get("status") or "") == "watch"]
    risk_groups = list((group_candidates or {}).get("risk_groups") or [])
    data_groups = list((group_candidates or {}).get("data_attention_groups") or [])
    severity, status, title, reasons, next_actions = _initial_selector_intervention_state(
        gate_status=gate_status,
        has_weak_or_risk=bool(weak_trader_rows or risk_groups or data_groups),
        retrain_result=retrain_result,
        adopt_result=adopt_result,
    )
    _append_selector_intervention_reasons(
        reasons=reasons,
        weak_trader_rows=weak_trader_rows,
        watch_trader_rows=watch_trader_rows,
        risk_groups=risk_groups,
        data_groups=data_groups,
        refresh_result=refresh_result,
    )
    _append_selector_intervention_next_actions(
        next_actions=next_actions,
        status=status,
        refresh_result=refresh_result,
    )
    return {
        "status": status,
        "severity": severity,
        "title": title,
        "summary": " ".join(reasons[:2]) if reasons else title,
        "reasons": reasons,
        "next_actions": next_actions,
        "manual_review_required": bool(status in {"review_required", "retrained_pending_adopt"}),
    }


def _resolve_report_quality_evidence_paths(
    *,
    refresh_result: dict[str, Any] | None,
    retrain_result: dict[str, Any] | None,
) -> dict[str, str]:
    refresh_node = dict(refresh_result or {}) if isinstance(refresh_result, dict) else {}
    retrain_node = dict(retrain_result or {}) if isinstance(retrain_result, dict) else {}
    snapshot_path = str(
        retrain_node.get("stock_selection_quality_snapshot_path")
        or refresh_node.get("stock_selection_quality_snapshot_path")
        or ""
    ).strip()
    history_path = str(
        retrain_node.get("stock_selection_quality_history_path")
        or refresh_node.get("stock_selection_quality_history_path")
        or ""
    ).strip()
    frozen_path = str(
        retrain_node.get("stock_selection_quality_frozen_snapshot_path")
        or retrain_node.get("stock_selection_quality_history_path")
        or refresh_node.get("stock_selection_quality_history_path")
        or refresh_node.get("stock_selection_quality_snapshot_path")
        or ""
    ).strip()
    return {
        "stock_selection_quality_snapshot_path": snapshot_path,
        "stock_selection_quality_frozen_snapshot_path": frozen_path,
        "stock_selection_quality_history_path": history_path,
    }


def _resolve_manifest_quality_evidence_paths(manifest_path: Path | None) -> dict[str, str]:
    if not isinstance(manifest_path, Path) or not str(manifest_path).strip():
        return {
            "stock_selection_quality_snapshot_path": "",
            "stock_selection_quality_frozen_snapshot_path": "",
            "stock_selection_quality_history_path": "",
        }
    manifest = _safe_read_json(manifest_path)
    payload = manifest if isinstance(manifest, dict) else {}
    history_path = str(payload.get("stock_selection_quality_history_path") or "").strip()
    frozen_path = str(
        payload.get("stock_selection_quality_frozen_snapshot_path")
        or payload.get("stock_selection_quality_history_path")
        or ""
    ).strip()
    snapshot_path = str(payload.get("stock_selection_quality_snapshot_path") or "").strip()
    return {
        "stock_selection_quality_snapshot_path": snapshot_path,
        "stock_selection_quality_frozen_snapshot_path": frozen_path,
        "stock_selection_quality_history_path": history_path,
    }


def _refresh_training_manifest_snapshot(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    trader_types: list[str],
    job_id: str,
) -> dict[str, Any]:
    from zservices.training.stock_selection_quality_service import (
        build_stock_selection_quality_snapshot_from_training_manifest,
        build_trader_quality_manifest_summary,
        persist_stock_selection_quality_snapshot,
    )

    reusable_path, reusable_payload = _find_reusable_training_snapshot(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
    )
    if isinstance(reusable_path, Path) and isinstance(reusable_payload, dict):
        return {
            "success": True,
            "mode": "reuse_existing_training_snapshot",
            "source_manifest_path": str((manifest_path or _resolve_latest_manifest_path(runtime_dir) or Path("")).as_posix()),
            "stock_selection_quality_snapshot_path": str(reusable_path.as_posix()),
            "stock_selection_quality_history_path": str(reusable_path.as_posix()),
            "summary_by_trader": {
                str(trader_key): build_trader_quality_manifest_summary(
                    reusable_payload,
                    trader_type=str(trader_key),
                    source_path=str(reusable_path.as_posix()),
                )
                for trader_key in sorted((reusable_payload.get("by_trader") or {}).keys())
            },
            "training_group_candidates": _collect_group_candidates_from_training_snapshot(
                reusable_payload,
                trader_types=list(trader_types),
            ),
        }

    snapshot = build_stock_selection_quality_snapshot_from_training_manifest(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        trader_types=list(trader_types),
        quality_run_id=f"selector_quality_repair__{job_id}",
    )
    artifact_paths = persist_stock_selection_quality_snapshot(runtime_dir=runtime_dir, snapshot=snapshot, update_last=False)
    payload = snapshot.to_dict()
    summary_by_trader = {
        str(trader_key): build_trader_quality_manifest_summary(
            payload,
            trader_type=str(trader_key),
            source_path=str(artifact_paths.get("history_path") or ""),
        )
        for trader_key in sorted((payload.get("by_trader") or {}).keys())
    }
    return {
        "success": True,
        "mode": "recomputed_history_only_training_snapshot",
        "source_manifest_path": str(manifest_path.as_posix()) if isinstance(manifest_path, Path) else "",
        "stock_selection_quality_snapshot_path": str(artifact_paths.get("history_path") or ""),
        "stock_selection_quality_history_path": str(artifact_paths.get("history_path") or ""),
        "summary_by_trader": summary_by_trader,
        "training_group_candidates": _collect_group_candidates_from_training_snapshot(
            payload,
            trader_types=list(trader_types),
        ),
    }


def _reuse_existing_training_snapshot_only(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    trader_types: list[str],
) -> dict[str, Any] | None:
    from zservices.training.stock_selection_quality_service import build_trader_quality_manifest_summary

    reusable_path, reusable_payload = _find_reusable_training_snapshot(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
    )
    if not (isinstance(reusable_path, Path) and isinstance(reusable_payload, dict)):
        return None
    return {
        "success": True,
        "mode": "reuse_existing_training_snapshot",
        "source_manifest_path": str((manifest_path or _resolve_latest_manifest_path(runtime_dir) or Path("")).as_posix()),
        "stock_selection_quality_snapshot_path": str(reusable_path.as_posix()),
        "stock_selection_quality_history_path": str(reusable_path.as_posix()),
        "summary_by_trader": {
            str(trader_key): build_trader_quality_manifest_summary(
                reusable_payload,
                trader_type=str(trader_key),
                source_path=str(reusable_path.as_posix()),
            )
            for trader_key in sorted((reusable_payload.get("by_trader") or {}).keys())
        },
        "training_group_candidates": _collect_group_candidates_from_training_snapshot(
            reusable_payload,
            trader_types=list(trader_types),
        ),
    }


def _run_lgbm_retrain(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
    excluded_feature_groups: list[str] | None = None,
    excluded_features: list[str] | None = None,
    feature_scope_spec_by_trader: dict[str, Any] | None = None,
    new_feature_coverage_gate_mode: str = "repair_soft_drop",
    label_spec_overrides_by_trader: dict[str, Any] | None = None,
    sample_time_decay_half_life_days: int | None = None,
    allow_experimental_research_label_families: bool = False,
    feature_set_version: str = "",
    max_date_yyyymmdd_override: str | None = None,
) -> dict[str, Any]:
    from zservices.training.lgbm_training_runtime import (
        _new_lgbm_job_id,
        _train_lgbm_ranker_models_from_ssot_daily_snapshots,
    )

    job_id = f"selector_quality_repair__{_new_lgbm_job_id()}"
    out = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=str(as_of_date),
        job_id=job_id,
        trader_types=list(trader_types),
        excluded_feature_groups=list(excluded_feature_groups or []),
        excluded_features=list(excluded_features or []),
        feature_scope_spec_by_trader=dict(feature_scope_spec_by_trader or {}),
        new_feature_coverage_gate_mode=str(new_feature_coverage_gate_mode or "repair_soft_drop"),
        label_spec_overrides_by_trader=dict(label_spec_overrides_by_trader or {}),
        allow_experimental_research_label_families=bool(allow_experimental_research_label_families),
        max_date_yyyymmdd_override=(str(max_date_yyyymmdd_override or "").strip() or None),
        sample_time_decay_half_life_days=(
            int(sample_time_decay_half_life_days)
            if int(sample_time_decay_half_life_days or 0) > 0
            else 84
        ),
        feature_set_version_override=(str(feature_set_version or "").strip() or None),
    )
    return {
        "success": bool(out.get("success")),
        "error": str(out.get("error") or ""),
        "job_id": job_id,
        "manifest_path": str(out.get("manifest_path") or ""),
        "feature_set_version": str(out.get("feature_set_version") or ""),
        "feature_cols": list(out.get("feature_cols") or []),
        "training_profile_id": str(out.get("training_profile_id") or ""),
        "training_parameter_snapshot": dict(out.get("training_parameter_snapshot") or {}),
        "allow_experimental_research_label_families": bool(
            out.get("allow_experimental_research_label_families", allow_experimental_research_label_families)
        ),
        "feature_scope_by_trader": dict(out.get("feature_scope_by_trader") or {}),
        "feature_scope_signature_by_trader": dict(out.get("feature_scope_signature_by_trader") or {}),
        "feature_scope_details_by_trader": dict(out.get("feature_scope_details_by_trader") or {}),
        "paired_control_run_id": str(out.get("paired_control_run_id") or ""),
        "paired_control_role": str(out.get("paired_control_role") or ""),
        "shared_dataset_build_reuse": dict(out.get("shared_dataset_build_reuse") or {}),
        "stock_behavior_preflight": dict(out.get("stock_behavior_preflight") or {}),
        "stock_selection_quality_snapshot_path": str(out.get("stock_selection_quality_snapshot_path") or ""),
        "stock_selection_quality_frozen_snapshot_path": str(out.get("stock_selection_quality_frozen_snapshot_path") or ""),
        "stock_selection_quality_history_path": str(out.get("stock_selection_quality_history_path") or ""),
        "stock_selection_quality_summary_by_trader": dict(out.get("stock_selection_quality_summary_by_trader") or {}),
        "label_distribution_by_trader": dict(out.get("label_distribution_by_trader") or {}),
        "market_state_slice_diagnostics_by_trader": dict(out.get("market_state_slice_diagnostics_by_trader") or {}),
        "models": [
            {
                "trader_type": str(item.get("trader_type") or ""),
                "success": bool(item.get("success")),
                "model_path": str(item.get("model_path") or ""),
                "label_version": str(item.get("label_version") or ""),
            }
            for item in list(out.get("models") or [])
            if isinstance(item, dict)
        ],
    }


def _adopt_manifest(
    *,
    manifest_path: Path,
    env_tag: str,
    note: str,
    target_trader_types: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    registry = get_stock_selector_config_registry(bootstrap=True)
    current = registry.adopt_lgbm_ranker_manifest(
        env_tag=str(env_tag or "global"),
        manifest=manifest,
        manifest_path=manifest_path.as_posix(),
        note=(str(note or "").strip() or "selector_quality_repair"),
        target_trader_types=list(target_trader_types or []),
    )
    return {
        "success": True,
        "manifest_path": manifest_path.as_posix(),
        "target_trader_types": list(target_trader_types or []),
        "version_id_after": str(current.get("version_id") or ""),
        "current": current,
    }


def _merge_paired_control_metadata(
    *,
    feature_scope_spec_by_trader: dict[str, Any] | None,
    paired_control_run_id: str,
    paired_control_role: str,
) -> dict[str, Any]:
    payload = dict(feature_scope_spec_by_trader or {})
    if str(paired_control_run_id or "").strip():
        payload["paired_control_run_id"] = str(paired_control_run_id).strip()
    if str(paired_control_role or "").strip():
        payload["paired_control_role"] = str(paired_control_role).strip()
    return payload


def _resolve_training_manifest_snapshot_step(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    trader_types: list[str],
    refresh_training_manifest_snapshot: bool,
    job_id: str,
) -> dict[str, Any] | None:
    if bool(refresh_training_manifest_snapshot):
        try:
            return _refresh_training_manifest_snapshot(
                runtime_dir=runtime_dir,
                manifest_path=manifest_path,
                trader_types=list(trader_types),
                job_id=job_id,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            return {"success": False, "error": str(exc)}
    return _reuse_existing_training_snapshot_only(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        trader_types=list(trader_types),
    )


def _load_selector_quality_repair_payloads(paths: dict[str, Path]) -> dict[str, Any]:
    return {
        "quality_payload": _safe_read_json(paths["quality"]),
        "weekly_rollup_payload": _safe_read_json(paths["weekly_rollup"]),
        "factor_governance_payload": _safe_read_json(paths["factor_governance"]),
        "promotion_evidence_payload": _safe_read_json(paths["promotion_evidence"]),
        "rootcause_payload": _safe_read_json(paths["rootcause"]),
        "factor_matrix_payload": _safe_read_json(paths["factor_matrix"]),
    }


def _select_effective_group_candidates(
    *,
    refresh_result: dict[str, Any] | None,
    factor_governance_payload: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    global_group_candidates = _collect_group_candidates(factor_governance_payload)
    training_group_candidates = (
        dict((refresh_result or {}).get("training_group_candidates") or {})
        if isinstance(refresh_result, dict)
        else {}
    )
    group_candidates = (
        training_group_candidates
        if list(training_group_candidates.get("risk_groups") or []) or list(training_group_candidates.get("keep_observe_groups") or [])
        else global_group_candidates
    )
    return global_group_candidates, training_group_candidates, group_candidates


def _resolve_retrain_label_domain_experiment_codes(
    *,
    feature_scope_experiment: str,
    shared_label_domain_experiment: str,
    trader_label_domain_experiment: str,
    research_trader_label_domain_experiment: str,
) -> tuple[str, str, str]:
    shared_label_domain, trader_label_domain, research_trader_label_domain = (
        str(shared_label_domain_experiment or "").strip(),
        str(trader_label_domain_experiment or "").strip(),
        str(research_trader_label_domain_experiment or "").strip(),
    )
    if sum(1 for item in (shared_label_domain, trader_label_domain, research_trader_label_domain) if item) > 1:
        raise ValueError("shared_label_domain_experiment_conflicts_with_trader_label_domain_experiment")
    if str(feature_scope_experiment or "").strip() and (
        shared_label_domain
        or trader_label_domain
        or research_trader_label_domain
    ):
        raise ValueError("feature_scope_experiment_conflicts_with_label_domain_experiment")
    return shared_label_domain, trader_label_domain, research_trader_label_domain


def _build_selector_quality_repair_context(
    *,
    paths: dict[str, Path],
    refresh_result: dict[str, Any] | None,
) -> dict[str, Any]:
    payloads = _load_selector_quality_repair_payloads(paths)
    quality_payload = payloads["quality_payload"]
    factor_governance_payload = payloads["factor_governance_payload"]
    promotion_evidence_payload = payloads["promotion_evidence_payload"]
    profitability_gate = (
        dict(promotion_evidence_payload.get("profitability_gate") or {})
        if isinstance(promotion_evidence_payload, dict)
        and isinstance(promotion_evidence_payload.get("profitability_gate"), dict)
        else {}
    )
    global_group_candidates, training_group_candidates, group_candidates = _select_effective_group_candidates(
        refresh_result=refresh_result if isinstance(refresh_result, dict) else None,
        factor_governance_payload=factor_governance_payload if isinstance(factor_governance_payload, dict) else None,
    )
    return {
        **payloads,
        "weak_traders": _collect_weak_traders(quality_payload),
        "global_group_candidates": global_group_candidates,
        "training_group_candidates": training_group_candidates,
        "group_candidates": group_candidates,
        "profitability_gate": profitability_gate,
    }


def _resolve_selector_quality_repair_retrain_context(
    *,
    trader_types: list[str],
    auto_adopt: bool,
    retrain_feature_scope_spec_by_trader: dict[str, Any] | None,
    retrain_feature_scope_experiment: str,
    retrain_feature_set_experiment: str,
    retrain_feature_set_version: str,
    retrain_label_spec_overrides_by_trader: dict[str, Any] | None,
    retrain_shared_label_domain_experiment: str,
    retrain_trader_label_domain_experiment: str,
    retrain_research_trader_label_domain_experiment: str,
    retrain_sample_time_decay_half_life_days: int | None,
    retrain_paired_control_run_id: str,
    retrain_paired_control_role: str,
) -> dict[str, Any]:
    resolved_shared_label_domain = _resolve_shared_label_domain_experiment(
        experiment_code=str(retrain_shared_label_domain_experiment or ""),
        trader_types=list(trader_types),
        manual_label_spec_overrides_by_trader=dict(retrain_label_spec_overrides_by_trader or {}),
        manual_sample_time_decay_half_life_days=retrain_sample_time_decay_half_life_days,
        manual_paired_control_role=str(retrain_paired_control_role or ""),
    )
    resolved_trader_label_domain = _resolve_trader_label_domain_experiment(
        experiment_code=str(retrain_trader_label_domain_experiment or ""),
        trader_types=list(trader_types),
        manual_label_spec_overrides_by_trader=dict(retrain_label_spec_overrides_by_trader or {}),
        manual_sample_time_decay_half_life_days=retrain_sample_time_decay_half_life_days,
        manual_paired_control_role=str(retrain_paired_control_role or ""),
    )
    resolved_research_trader_label_domain = _resolve_research_trader_label_domain_experiment(
        experiment_code=str(retrain_research_trader_label_domain_experiment or ""),
        trader_types=list(trader_types),
        manual_label_spec_overrides_by_trader=dict(retrain_label_spec_overrides_by_trader or {}),
        manual_sample_time_decay_half_life_days=retrain_sample_time_decay_half_life_days,
        manual_paired_control_role=str(retrain_paired_control_role or ""),
    )
    shared_label_domain, trader_label_domain, research_trader_label_domain = (
        _resolve_retrain_label_domain_experiment_codes(
            feature_scope_experiment=str(retrain_feature_scope_experiment or ""),
            shared_label_domain_experiment=str(retrain_shared_label_domain_experiment or ""),
            trader_label_domain_experiment=str(retrain_trader_label_domain_experiment or ""),
            research_trader_label_domain_experiment=str(retrain_research_trader_label_domain_experiment or ""),
        )
    )
    resolved_feature_set_experiment = _resolve_feature_set_experiment(
        experiment_code=str(retrain_feature_set_experiment or ""),
        manual_feature_set_version=str(retrain_feature_set_version or ""),
    )
    if str(resolved_feature_set_experiment.get("feature_set_version") or "").strip() and (
        str(retrain_feature_scope_experiment or "").strip()
        or shared_label_domain
        or trader_label_domain
        or research_trader_label_domain
    ):
        raise ValueError("feature_set_experiment_conflicts_with_feature_scope_or_label_experiment")
    resolved_label_domain = (
        resolved_research_trader_label_domain
        if research_trader_label_domain
        else resolved_trader_label_domain
        if trader_label_domain
        else resolved_shared_label_domain
    )
    resolved_feature_scope_experiment = _resolve_feature_scope_experiment(
        experiment_code=str(retrain_feature_scope_experiment or ""),
        trader_types=list(trader_types),
        manual_feature_scope_spec_by_trader=dict(retrain_feature_scope_spec_by_trader or {}),
        manual_paired_control_role=str(retrain_paired_control_role or ""),
    )
    resolved_paired_control_role = str(
        resolved_label_domain.get("paired_control_role")
        or resolved_feature_set_experiment.get("paired_control_role")
        or resolved_feature_scope_experiment.get("paired_control_role")
        or retrain_paired_control_role
        or ""
    ).strip()
    if bool(auto_adopt) and str(resolved_label_domain.get("experiment_kind") or "") == "research_only_trader_label_domain":
        raise ValueError("research_only_label_domain_experiment_cannot_auto_adopt")
    merged_feature_scope_spec = _merge_paired_control_metadata(
        feature_scope_spec_by_trader=dict(resolved_feature_scope_experiment.get("feature_scope_spec_by_trader") or {}),
        paired_control_run_id=str(retrain_paired_control_run_id or ""),
        paired_control_role=resolved_paired_control_role,
    )
    effective_feature_scope_spec, paired_control_plan = _build_effective_paired_control_scope_spec(
        trader_types=list(trader_types),
        feature_scope_spec_by_trader=dict(merged_feature_scope_spec or {}),
        paired_control_run_id=str(retrain_paired_control_run_id or ""),
        paired_control_role=resolved_paired_control_role,
    )
    return {
        "resolved_label_domain": resolved_label_domain,
        "resolved_feature_set_experiment": resolved_feature_set_experiment,
        "resolved_feature_scope_experiment": resolved_feature_scope_experiment,
        "resolved_paired_control_role": resolved_paired_control_role,
        "merged_feature_scope_spec": merged_feature_scope_spec,
        "effective_feature_scope_spec": effective_feature_scope_spec,
        "paired_control_plan": paired_control_plan,
    }


def _run_selector_quality_repair_execution(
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
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    resolved_label_domain = dict(retrain_context.get("resolved_label_domain") or {})
    resolved_feature_set_experiment = dict(retrain_context.get("resolved_feature_set_experiment") or {})
    effective_feature_scope_spec = dict(retrain_context.get("effective_feature_scope_spec") or {})
    paired_control_plan = (
        dict(retrain_context.get("paired_control_plan") or {})
        if isinstance(retrain_context.get("paired_control_plan"), dict)
        else {}
    )
    retrain_result = _run_selector_quality_repair_retrain_step(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=str(as_of_date),
        trader_types=list(trader_types),
        run_retrain=bool(run_retrain),
        retrain_exclude_feature_groups=retrain_exclude_feature_groups,
        retrain_exclude_features=retrain_exclude_features,
        retrain_new_feature_coverage_gate_mode=str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        retrain_max_date_yyyymmdd=str(retrain_max_date_yyyymmdd or ""),
        resolved_label_domain=resolved_label_domain,
        resolved_feature_set_experiment=resolved_feature_set_experiment,
        effective_feature_scope_spec=effective_feature_scope_spec,
    )
    adopt_result = _run_selector_quality_repair_adopt_step(
        manifest_path=manifest_path,
        retrain_result=retrain_result,
        auto_adopt=bool(auto_adopt),
        env_tag=str(env_tag or "global"),
        note=str(note or "selector_quality_repair"),
        target_trader_types=_resolve_paired_control_target_traders(paired_control_plan),
    )
    return retrain_result, adopt_result


def _run_selector_quality_repair_retrain_step(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
    run_retrain: bool,
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    retrain_new_feature_coverage_gate_mode: str,
    retrain_max_date_yyyymmdd: str,
    resolved_label_domain: dict[str, Any],
    resolved_feature_set_experiment: dict[str, Any],
    effective_feature_scope_spec: dict[str, Any],
) -> dict[str, Any] | None:
    if not bool(run_retrain):
        return None
    return _run_lgbm_retrain(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=str(as_of_date),
        trader_types=list(trader_types),
        excluded_feature_groups=list(retrain_exclude_feature_groups or []),
        excluded_features=list(retrain_exclude_features or []),
        feature_scope_spec_by_trader=dict(effective_feature_scope_spec or {}),
        new_feature_coverage_gate_mode=str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        label_spec_overrides_by_trader=dict(resolved_label_domain.get("label_spec_overrides_by_trader") or {}),
        sample_time_decay_half_life_days=resolved_label_domain.get("sample_time_decay_half_life_days"),
        allow_experimental_research_label_families=bool(
            resolved_label_domain.get("allow_experimental_research_label_families", False)
        ),
        feature_set_version=str((resolved_feature_set_experiment or {}).get("feature_set_version") or "").strip(),
        max_date_yyyymmdd_override=str(retrain_max_date_yyyymmdd or "").strip(),
    )


def _run_selector_quality_repair_adopt_step(
    *,
    manifest_path: Path | None,
    retrain_result: dict[str, Any] | None,
    auto_adopt: bool,
    env_tag: str,
    note: str,
    target_trader_types: list[str] | None = None,
) -> dict[str, Any] | None:
    if not bool(auto_adopt):
        return None
    manifest_for_adopt = Path(str((retrain_result or {}).get("manifest_path") or "")) if retrain_result else manifest_path
    if manifest_for_adopt is None or not str(manifest_for_adopt).strip():
        raise ValueError("auto_adopt_requires_run_retrain_or_manifest_path")
    return _adopt_manifest(
        manifest_path=Path(str(manifest_for_adopt)),
        env_tag=str(env_tag or "global"),
        note=str(note or "selector_quality_repair"),
        target_trader_types=list(target_trader_types or []),
    )


def _build_selector_report_label_domain_input_fields(
    *,
    resolved_label_domain: dict[str, Any],
) -> dict[str, Any]:
    label_experiment = str(resolved_label_domain.get("experiment_code") or "")
    label_kind = str(resolved_label_domain.get("experiment_kind") or "")
    label_note = str(resolved_label_domain.get("experiment_note") or "")
    return {
        "retrain_label_spec_overrides_by_trader": dict(resolved_label_domain.get("label_spec_overrides_by_trader") or {}),
        "retrain_label_domain_experiment": label_experiment,
        "retrain_label_domain_experiment_kind": label_kind,
        "retrain_shared_label_domain_experiment": label_experiment if label_kind == "shared_label_domain" else "",
        "retrain_trader_label_domain_experiment": label_experiment if label_kind == "per_trader_label_domain" else "",
        "retrain_research_trader_label_domain_experiment": (
            label_experiment if label_kind == "research_only_trader_label_domain" else ""
        ),
        "retrain_label_domain_experiment_note": label_note,
        "retrain_shared_label_domain_experiment_note": label_note if label_kind == "shared_label_domain" else "",
        "retrain_trader_label_domain_experiment_note": label_note if label_kind == "per_trader_label_domain" else "",
        "retrain_research_trader_label_domain_experiment_note": (
            label_note if label_kind == "research_only_trader_label_domain" else ""
        ),
        "retrain_allow_experimental_research_label_families": bool(
            resolved_label_domain.get("allow_experimental_research_label_families", False)
        ),
        "retrain_sample_time_decay_half_life_days": (
            int(resolved_label_domain.get("sample_time_decay_half_life_days"))
            if resolved_label_domain.get("sample_time_decay_half_life_days") is not None
            else None
        ),
    }


def _build_selector_quality_repair_report_path_fields(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
    paths: dict[str, Path],
    manifest_path: Path | None,
) -> dict[str, Any]:
    return {
        "runtime_dir": runtime_dir.as_posix(),
        "model_dir": model_dir.as_posix(),
        "as_of_date": str(as_of_date),
        "trader_types": list(trader_types),
        "quality_path": paths["quality"].as_posix(),
        "weekly_rollup_path": paths["weekly_rollup"].as_posix(),
        "factor_governance_path": paths["factor_governance"].as_posix(),
        "promotion_evidence_path": paths["promotion_evidence"].as_posix(),
        "manifest_path": manifest_path.as_posix() if isinstance(manifest_path, Path) else "",
    }


def _build_selector_quality_repair_report_retrain_fields(
    *,
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    retrain_context_parts: dict[str, Any],
    retrain_new_feature_coverage_gate_mode: str,
    retrain_max_date_yyyymmdd: str,
    paired_control_history_keep_runs: int,
    retrain_paired_control_run_id: str,
) -> dict[str, Any]:
    resolved_label_domain = retrain_context_parts["resolved_label_domain"]
    resolved_feature_set_experiment = retrain_context_parts["resolved_feature_set_experiment"]
    resolved_feature_scope_experiment = retrain_context_parts["resolved_feature_scope_experiment"]
    merged_feature_scope_spec = retrain_context_parts["merged_feature_scope_spec"]
    effective_feature_scope_spec = retrain_context_parts["effective_feature_scope_spec"]
    return {
        "retrain_exclude_feature_groups": list(retrain_exclude_feature_groups or []),
        "retrain_exclude_features": list(retrain_exclude_features or []),
        "retrain_feature_scope_spec_by_trader": dict(merged_feature_scope_spec or {}),
        "retrain_feature_scope_experiment": str(resolved_feature_scope_experiment.get("experiment_code") or ""),
        "retrain_feature_scope_experiment_note": str(resolved_feature_scope_experiment.get("experiment_note") or ""),
        "retrain_feature_set_experiment": str(resolved_feature_set_experiment.get("experiment_code") or ""),
        "retrain_feature_set_version": str(resolved_feature_set_experiment.get("feature_set_version") or ""),
        "retrain_feature_set_experiment_note": str(resolved_feature_set_experiment.get("experiment_note") or ""),
        "retrain_effective_feature_scope_spec_by_trader": dict(effective_feature_scope_spec or {}),
        **_build_selector_report_label_domain_input_fields(resolved_label_domain=resolved_label_domain),
        "retrain_paired_control_run_id": str(retrain_paired_control_run_id or ""),
        "retrain_paired_control_role": str(retrain_context_parts["resolved_paired_control_role"]),
        "retrain_new_feature_coverage_gate_mode": str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        "retrain_max_date_yyyymmdd": str(retrain_max_date_yyyymmdd or ""),
        "paired_control_history_keep_runs": int(paired_control_history_keep_runs),
    }


def _build_selector_quality_repair_report_inputs(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
    paths: dict[str, Path],
    manifest_path: Path | None,
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    retrain_new_feature_coverage_gate_mode: str,
    retrain_max_date_yyyymmdd: str,
    paired_control_history_keep_runs: int,
    retrain_paired_control_run_id: str,
    retrain_context_parts: dict[str, Any],
) -> dict[str, Any]:
    return {
        **_build_selector_quality_repair_report_path_fields(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date=as_of_date,
            trader_types=trader_types,
            paths=paths,
            manifest_path=manifest_path,
        ),
        **_build_selector_quality_repair_report_retrain_fields(
            retrain_exclude_feature_groups=retrain_exclude_feature_groups,
            retrain_exclude_features=retrain_exclude_features,
            retrain_context_parts=retrain_context_parts,
            retrain_new_feature_coverage_gate_mode=retrain_new_feature_coverage_gate_mode,
            retrain_max_date_yyyymmdd=retrain_max_date_yyyymmdd,
            paired_control_history_keep_runs=paired_control_history_keep_runs,
            retrain_paired_control_run_id=retrain_paired_control_run_id,
        ),
    }


def _resolve_selector_quality_repair_retrain_context_parts(
    retrain_context: dict[str, Any],
) -> dict[str, Any]:
    return {
        "resolved_label_domain": dict(retrain_context.get("resolved_label_domain") or {}),
        "resolved_feature_set_experiment": dict(
            retrain_context.get("resolved_feature_set_experiment") or {}
        ),
        "resolved_feature_scope_experiment": dict(
            retrain_context.get("resolved_feature_scope_experiment") or {}
        ),
        "merged_feature_scope_spec": dict(retrain_context.get("merged_feature_scope_spec") or {}),
        "effective_feature_scope_spec": dict(retrain_context.get("effective_feature_scope_spec") or {}),
        "resolved_paired_control_role": str(retrain_context.get("resolved_paired_control_role") or ""),
        "paired_control_plan": dict(retrain_context.get("paired_control_plan") or {}),
    }


def _apply_adopt_headline_to_acceptance_summary(
    acceptance_summary: dict[str, Any],
    *,
    adopt_headline: str,
) -> dict[str, Any]:
    if not str(adopt_headline or "").strip():
        return acceptance_summary
    out = dict(acceptance_summary)
    raw_summary_line = str(out.get("summary_line") or "").strip()
    out["summary_line"] = (
        f"{adopt_headline}｜{raw_summary_line}"
        if raw_summary_line and raw_summary_line != adopt_headline
        else str(adopt_headline)
    )
    return out


def _build_selector_quality_repair_decision(
    *,
    intervention_summary: dict[str, Any],
    refresh_result: dict[str, Any],
    profitability_gate: dict[str, Any] | None,
    weak_traders: list[dict[str, Any]],
) -> dict[str, Any]:
    intervention_status = str(intervention_summary.get("status") or "unknown")
    return {
        "status": intervention_status,
        "manual_review_required": bool(intervention_summary.get("manual_review_required")),
        "should_refresh_training_manifest_snapshot": not bool(
            isinstance(refresh_result, dict) and refresh_result.get("success")
        ),
        "should_retrain_selector": bool(
            str((profitability_gate or {}).get("status") or "") == "fail"
            or any(str(item.get("status") or "") == "weak" for item in weak_traders)
        ),
        "should_adopt_new_version": bool(intervention_status == "retrained_pending_adopt"),
    }


def _build_selector_quality_repair_report_analysis_fields(
    *,
    runtime_dir: Path,
    as_of_date: str,
    retrain_paired_control_run_id: str,
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    retrain_context_parts: dict[str, Any],
    rootcause_payload: dict[str, Any] | None,
    factor_matrix_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    resolved_label_domain = retrain_context_parts["resolved_label_domain"]
    resolved_feature_set_experiment = retrain_context_parts["resolved_feature_set_experiment"]
    resolved_feature_scope_experiment = retrain_context_parts["resolved_feature_scope_experiment"]
    resolved_paired_control_role = str(retrain_context_parts["resolved_paired_control_role"])
    merged_feature_scope_spec = retrain_context_parts["merged_feature_scope_spec"]
    effective_feature_scope_spec = retrain_context_parts["effective_feature_scope_spec"]
    return {
        "reference_classification": _build_reference_classification(
            paired_control_run_id=str(retrain_paired_control_run_id or ""),
            paired_control_role=str(resolved_paired_control_role or ""),
            effective_feature_scope_spec=dict(effective_feature_scope_spec or {}),
            retrain_exclude_feature_groups=list(retrain_exclude_feature_groups or []),
            retrain_exclude_features=list(retrain_exclude_features or []),
            label_domain_experiment_kind=str(resolved_label_domain.get("experiment_kind") or ""),
        ),
        "experiment_accounting": _build_experiment_accounting(
            resolved_label_domain=dict(resolved_label_domain or {}),
            resolved_feature_scope_experiment=dict(resolved_feature_scope_experiment or {}),
            resolved_feature_set_experiment=dict(resolved_feature_set_experiment or {}),
            retrain_exclude_feature_groups=list(retrain_exclude_feature_groups or []),
            retrain_exclude_features=list(retrain_exclude_features or []),
            merged_feature_scope_spec=dict(merged_feature_scope_spec or {}),
            effective_feature_scope_spec=dict(effective_feature_scope_spec or {}),
        ),
        "priority_repair_plan": _build_priority_repair_plan(
            runtime_dir=runtime_dir,
            as_of_date=str(as_of_date),
            rootcause_payload=rootcause_payload,
            factor_matrix_payload=factor_matrix_payload,
        ),
    }


def _build_selector_quality_repair_report_decision_context(
    *,
    runtime_dir: Path,
    as_of_date: str,
    retrain_paired_control_run_id: str,
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    retrain_context_parts: dict[str, Any],
    refresh_result: dict[str, Any],
    retrain_result: dict[str, Any] | None,
    adopt_result: dict[str, Any] | None,
    rootcause_payload: dict[str, Any] | None,
    factor_matrix_payload: dict[str, Any] | None,
    profitability_gate: dict[str, Any] | None,
    weak_traders: list[dict[str, Any]],
    group_candidates: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    intervention_summary = _build_intervention_summary(
        profitability_gate=profitability_gate,
        weak_traders=weak_traders,
        group_candidates=group_candidates,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        adopt_result=adopt_result,
    )
    return {
        "paired_control_plan": dict(retrain_context_parts["paired_control_plan"]),
        "intervention_summary": intervention_summary,
        "decision": _build_selector_quality_repair_decision(
            intervention_summary=intervention_summary,
            refresh_result=refresh_result,
            profitability_gate=profitability_gate,
            weak_traders=weak_traders,
        ),
        **_build_selector_quality_repair_report_analysis_fields(
            runtime_dir=runtime_dir,
            as_of_date=as_of_date,
            retrain_paired_control_run_id=retrain_paired_control_run_id,
            retrain_exclude_feature_groups=retrain_exclude_feature_groups,
            retrain_exclude_features=retrain_exclude_features,
            retrain_context_parts=retrain_context_parts,
            rootcause_payload=rootcause_payload,
            factor_matrix_payload=factor_matrix_payload,
        ),
    }


def _resolve_selector_quality_repair_acceptance_evidence_paths(
    *,
    manifest_path: Path | None,
    refresh_result: dict[str, Any],
    retrain_result: dict[str, Any],
    run_retrain: bool,
) -> dict[str, str]:
    quality_evidence_paths = _resolve_report_quality_evidence_paths(
        refresh_result=refresh_result,
        retrain_result=retrain_result,
    )
    if bool(run_retrain):
        return quality_evidence_paths
    manifest_quality_paths = _resolve_manifest_quality_evidence_paths(manifest_path)
    if str(manifest_quality_paths.get("stock_selection_quality_history_path") or "").strip():
        return manifest_quality_paths
    return quality_evidence_paths


def _selector_retrain_failed_without_fresh_quality(
    *,
    retrain_result: dict[str, Any],
    run_retrain: bool,
) -> bool:
    retrain_quality_paths = _resolve_report_quality_evidence_paths(
        refresh_result=None,
        retrain_result=retrain_result,
    )
    retrain_has_fresh_quality_snapshot = bool(
        str(retrain_quality_paths.get("stock_selection_quality_snapshot_path") or "").strip()
        or str(retrain_quality_paths.get("stock_selection_quality_frozen_snapshot_path") or "").strip()
        or str(retrain_quality_paths.get("stock_selection_quality_history_path") or "").strip()
    )
    return bool(
        bool(run_retrain)
        and isinstance(retrain_result, dict)
        and not bool(retrain_result.get("success"))
        and not retrain_has_fresh_quality_snapshot
    )


def _build_selector_quality_repair_acceptance_summary_payload(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    quality_payload: dict[str, Any] | None,
    profitability_gate: dict[str, Any] | None,
    run_retrain: bool,
    refresh_result: dict[str, Any],
    retrain_result: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    quality_evidence_paths = _resolve_selector_quality_repair_acceptance_evidence_paths(
        manifest_path=manifest_path,
        refresh_result=refresh_result,
        retrain_result=retrain_result or {},
        run_retrain=bool(run_retrain),
    )
    effective_quality_payload = _safe_read_json(
        Path(str(quality_evidence_paths.get("stock_selection_quality_frozen_snapshot_path") or "").strip())
    )
    if _selector_retrain_failed_without_fresh_quality(
        retrain_result=retrain_result or {},
        run_retrain=bool(run_retrain),
    ):
        acceptance_summary = _build_training_failed_acceptance_summary(retrain_result=retrain_result or {})
        effective_quality_payload = {}
    else:
        if not isinstance(effective_quality_payload, dict):
            effective_quality_payload = quality_payload if isinstance(quality_payload, dict) else {}
        acceptance_summary = _build_selector_acceptance_summary(
            runtime_dir=runtime_dir,
            manifest_path=manifest_path,
            quality_payload=effective_quality_payload,
            profitability_gate=profitability_gate,
        )
    return quality_evidence_paths, {
        "effective_quality_payload": effective_quality_payload,
        "acceptance_summary": acceptance_summary,
    }


def _build_selector_quality_repair_adopt_section(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    refresh_result: dict[str, Any],
    retrain_result: dict[str, Any] | None,
    quality_payload: dict[str, Any] | None,
    profitability_gate: dict[str, Any] | None,
    run_retrain: bool,
    factor_matrix_payload: dict[str, Any] | None,
    paired_control_plan: dict[str, Any],
) -> dict[str, Any]:
    quality_evidence_paths, acceptance_payload = _build_selector_quality_repair_acceptance_summary_payload(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        quality_payload=quality_payload,
        profitability_gate=profitability_gate,
        run_retrain=run_retrain,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
    )
    effective_quality_payload = dict(acceptance_payload["effective_quality_payload"] or {})
    acceptance_summary = dict(acceptance_payload["acceptance_summary"] or {})
    adopt_readiness = _build_report_adopt_readiness(
        factor_matrix_payload=factor_matrix_payload,
        effective_quality_payload=effective_quality_payload,
        acceptance_summary=acceptance_summary,
        retrain_result=retrain_result,
        paired_control_plan=paired_control_plan,
    )
    return {
        "quality_evidence_paths": quality_evidence_paths,
        "adopt_readiness": adopt_readiness,
        "acceptance_summary": _apply_adopt_headline_to_acceptance_summary(
            dict(acceptance_summary),
            adopt_headline=str(adopt_readiness.get("headline") or "").strip(),
        ),
    }


def _build_selector_quality_repair_report_payload(
    *,
    run_id: str,
    run_retrain: bool,
    auto_adopt: bool,
    report_inputs: dict[str, Any],
    decision_context: dict[str, Any],
    adopt_section: dict[str, Any],
    profitability_gate: dict[str, Any] | None,
    weekly_rollup_payload: dict[str, Any] | None,
    factor_governance_payload: dict[str, Any] | None,
    weak_traders: list[dict[str, Any]],
    global_group_candidates: dict[str, list[dict[str, Any]]],
    training_group_candidates: dict[str, list[dict[str, Any]]],
    group_candidates: dict[str, list[dict[str, Any]]],
    refresh_result: dict[str, Any],
    retrain_result: dict[str, Any] | None,
    adopt_result: dict[str, Any] | None,
) -> dict[str, Any]:
    core_fields = _build_selector_quality_repair_report_core_fields(
        run_id=run_id,
        run_retrain=bool(run_retrain),
        auto_adopt=bool(auto_adopt),
        report_inputs=report_inputs,
        decision_context=decision_context,
        adopt_section=adopt_section,
        profitability_gate=profitability_gate,
        weekly_rollup_payload=weekly_rollup_payload,
        factor_governance_payload=factor_governance_payload,
    )
    return {
        **core_fields,
        **_build_selector_quality_repair_report_delivery_fields(
            weak_traders=weak_traders,
            global_group_candidates=global_group_candidates,
            training_group_candidates=training_group_candidates,
            group_candidates=group_candidates,
            decision_context=decision_context,
            refresh_result=refresh_result,
            retrain_result=retrain_result,
            adopt_result=adopt_result,
        ),
    }


def _build_selector_quality_repair_report_delivery_fields(
    *,
    weak_traders: list[dict[str, Any]],
    global_group_candidates: dict[str, list[dict[str, Any]]],
    training_group_candidates: dict[str, list[dict[str, Any]]],
    group_candidates: dict[str, list[dict[str, Any]]],
    decision_context: dict[str, Any],
    refresh_result: dict[str, Any],
    retrain_result: dict[str, Any] | None,
    adopt_result: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "weak_traders": weak_traders,
        "global_group_candidates": global_group_candidates,
        "training_group_candidates": training_group_candidates,
        "group_candidates": group_candidates,
        "intervention_summary": decision_context["intervention_summary"],
        "refresh_training_manifest_snapshot_result": refresh_result,
        "retrain_result": retrain_result,
        "adopt_result": adopt_result,
    }


def _build_selector_quality_repair_report_core_fields(
    *,
    run_id: str,
    run_retrain: bool,
    auto_adopt: bool,
    report_inputs: dict[str, Any],
    decision_context: dict[str, Any],
    adopt_section: dict[str, Any],
    profitability_gate: dict[str, Any] | None,
    weekly_rollup_payload: dict[str, Any] | None,
    factor_governance_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "generated_at": _utc_now_iso(),
        "facts_only": not bool(run_retrain or auto_adopt),
        "status": str(decision_context["intervention_summary"].get("status") or "unknown"),
        "inputs": report_inputs,
        "decision": decision_context["decision"],
        "reference_classification": decision_context["reference_classification"],
        "experiment_accounting": decision_context["experiment_accounting"],
        "priority_repair_plan": decision_context["priority_repair_plan"],
        "paired_control_plan": decision_context["paired_control_plan"],
        "acceptance_protocol": _build_selector_acceptance_protocol(),
        "adopt_readiness": adopt_section["adopt_readiness"],
        "acceptance_summary": adopt_section["acceptance_summary"],
        **dict(adopt_section["quality_evidence_paths"]),
        "profitability_gate": profitability_gate,
        "weekly_rollup_status": str((weekly_rollup_payload or {}).get("status") or "missing"),
        "factor_governance_status": str((factor_governance_payload or {}).get("status") or "missing"),
    }


def _persist_selector_quality_repair_report(
    *,
    report: dict[str, Any],
    write: bool,
    paths: dict[str, Path],
    runtime_dir: Path,
    as_of_date: str,
    paired_control_history_keep_runs: int,
) -> dict[str, Any]:
    if not bool(write):
        return report
    hist_name = f"{str(as_of_date or 'unknown')}__{str(report.get('run_id') or 'unknown')}.json"
    report["paired_control_retention"] = _prune_paired_control_history(
        runtime_dir=runtime_dir,
        repair_history_dir=paths["repair_history"],
        current_report=report,
        keep_run_count=int(paired_control_history_keep_runs),
    )
    report["recent_success_index"] = _update_recent_success_index(
        repair_history_dir=paths["repair_history"],
        output_path=paths["recent_success_index"],
        keep_count=3,
    )
    report["factor_matrix_update"] = _update_stock_selector_factor_matrix(
        matrix_path=paths["factor_matrix"],
        runtime_dir=runtime_dir,
        report=report,
    )
    report["factor_matrix_path"] = paths["factor_matrix"].as_posix()
    _safe_write_json(paths["repair_last"], report)
    _safe_write_json(paths["repair_history"] / hist_name, report)
    return report


def _build_selector_quality_repair_report(
    *,
    run_id: str,
    as_of_date: str,
    runtime_dir: Path,
    model_dir: Path,
    trader_types: list[str],
    paths: dict[str, Path],
    manifest_path: Path | None,
    run_retrain: bool,
    auto_adopt: bool,
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    retrain_new_feature_coverage_gate_mode: str,
    retrain_max_date_yyyymmdd: str,
    paired_control_history_keep_runs: int,
    retrain_paired_control_run_id: str,
    retrain_context: dict[str, Any],
    refresh_result: dict[str, Any],
    retrain_result: dict[str, Any] | None,
    adopt_result: dict[str, Any] | None,
    quality_payload: dict[str, Any] | None,
    weekly_rollup_payload: dict[str, Any] | None,
    factor_governance_payload: dict[str, Any] | None,
    rootcause_payload: dict[str, Any] | None,
    factor_matrix_payload: dict[str, Any] | None,
    weak_traders: list[dict[str, Any]],
    global_group_candidates: dict[str, list[dict[str, Any]]],
    training_group_candidates: dict[str, list[dict[str, Any]]],
    group_candidates: dict[str, list[dict[str, Any]]],
    profitability_gate: dict[str, Any] | None,
) -> dict[str, Any]:
    retrain_context_parts = _resolve_selector_quality_repair_retrain_context_parts(retrain_context)
    decision_context = _build_selector_quality_repair_report_decision_context(
        runtime_dir=runtime_dir,
        as_of_date=str(as_of_date),
        retrain_paired_control_run_id=str(retrain_paired_control_run_id or ""),
        retrain_exclude_feature_groups=retrain_exclude_feature_groups,
        retrain_exclude_features=retrain_exclude_features,
        retrain_context_parts=retrain_context_parts,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        adopt_result=adopt_result,
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=factor_matrix_payload,
        profitability_gate=profitability_gate,
        weak_traders=weak_traders,
        group_candidates=group_candidates,
    )
    adopt_section = _build_selector_quality_repair_adopt_section(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        quality_payload=quality_payload,
        profitability_gate=profitability_gate,
        run_retrain=bool(run_retrain),
        factor_matrix_payload=factor_matrix_payload,
        paired_control_plan=decision_context["paired_control_plan"],
    )
    report_inputs = _build_selector_quality_repair_report_inputs(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=str(as_of_date),
        trader_types=list(trader_types),
        paths=paths,
        manifest_path=manifest_path,
        retrain_exclude_feature_groups=retrain_exclude_feature_groups,
        retrain_exclude_features=retrain_exclude_features,
        retrain_new_feature_coverage_gate_mode=str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        retrain_max_date_yyyymmdd=str(retrain_max_date_yyyymmdd or ""),
        paired_control_history_keep_runs=int(paired_control_history_keep_runs),
        retrain_paired_control_run_id=str(retrain_paired_control_run_id or ""),
        retrain_context_parts=retrain_context_parts,
    )
    return _build_selector_quality_repair_report_payload(
        run_id=run_id,
        run_retrain=bool(run_retrain),
        auto_adopt=bool(auto_adopt),
        report_inputs=report_inputs,
        decision_context=decision_context,
        adopt_section=adopt_section,
        profitability_gate=profitability_gate,
        weekly_rollup_payload=weekly_rollup_payload,
        factor_governance_payload=factor_governance_payload,
        weak_traders=weak_traders,
        global_group_candidates=global_group_candidates,
        training_group_candidates=training_group_candidates,
        group_candidates=group_candidates,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        adopt_result=adopt_result,
    )


