"""
File path: tools/stock_selector_quality_repair_report_input_helpers.py
File name: stock_selector_quality_repair_report_input_helpers.py
File responsibility: Build selector-quality-repair report input fields from already-resolved values.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, SupportsIndex, SupportsInt, cast


def _int_or_none(value: object) -> int | None:
    if value is None:
        return None
    return int(cast(str | bytes | bytearray | SupportsIndex | SupportsInt, value))


def _build_selector_report_label_domain_input_fields(
    *,
    resolved_label_domain: dict[str, Any],
) -> dict[str, Any]:
    label_experiment = str(resolved_label_domain.get("experiment_code") or "")
    label_kind = str(resolved_label_domain.get("experiment_kind") or "")
    label_note = str(resolved_label_domain.get("experiment_note") or "")
    return {
        "retrain_label_spec_overrides_by_trader": dict(
            resolved_label_domain.get("label_spec_overrides_by_trader") or {}
        ),
        "retrain_label_domain_experiment": label_experiment,
        "retrain_label_domain_experiment_kind": label_kind,
        "retrain_shared_label_domain_experiment": (
            label_experiment if label_kind == "shared_label_domain" else ""
        ),
        "retrain_trader_label_domain_experiment": (
            label_experiment if label_kind == "per_trader_label_domain" else ""
        ),
        "retrain_research_trader_label_domain_experiment": (
            label_experiment if label_kind == "research_only_trader_label_domain" else ""
        ),
        "retrain_label_domain_experiment_note": label_note,
        "retrain_shared_label_domain_experiment_note": (
            label_note if label_kind == "shared_label_domain" else ""
        ),
        "retrain_trader_label_domain_experiment_note": (
            label_note if label_kind == "per_trader_label_domain" else ""
        ),
        "retrain_research_trader_label_domain_experiment_note": (
            label_note if label_kind == "research_only_trader_label_domain" else ""
        ),
        "retrain_allow_experimental_research_label_families": bool(
            resolved_label_domain.get("allow_experimental_research_label_families", False)
        ),
        "retrain_sample_time_decay_half_life_days": _int_or_none(
            resolved_label_domain.get("sample_time_decay_half_life_days")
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
        "retrain_feature_scope_experiment": str(
            resolved_feature_scope_experiment.get("experiment_code") or ""
        ),
        "retrain_feature_scope_experiment_note": str(
            resolved_feature_scope_experiment.get("experiment_note") or ""
        ),
        "retrain_feature_set_experiment": str(
            resolved_feature_set_experiment.get("experiment_code") or ""
        ),
        "retrain_feature_set_version": str(
            resolved_feature_set_experiment.get("feature_set_version") or ""
        ),
        "retrain_feature_set_experiment_note": str(
            resolved_feature_set_experiment.get("experiment_note") or ""
        ),
        "retrain_effective_feature_scope_spec_by_trader": dict(
            effective_feature_scope_spec or {}
        ),
        **_build_selector_report_label_domain_input_fields(
            resolved_label_domain=resolved_label_domain
        ),
        "retrain_paired_control_run_id": str(retrain_paired_control_run_id or ""),
        "retrain_paired_control_role": str(
            retrain_context_parts["resolved_paired_control_role"]
        ),
        "retrain_new_feature_coverage_gate_mode": str(
            retrain_new_feature_coverage_gate_mode or "repair_soft_drop"
        ),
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
        "merged_feature_scope_spec": dict(
            retrain_context.get("merged_feature_scope_spec") or {}
        ),
        "effective_feature_scope_spec": dict(
            retrain_context.get("effective_feature_scope_spec") or {}
        ),
        "resolved_paired_control_role": str(
            retrain_context.get("resolved_paired_control_role") or ""
        ),
        "paired_control_plan": dict(retrain_context.get("paired_control_plan") or {}),
    }


def _apply_adopt_headline_to_acceptance_summary(
    acceptance_summary: dict[str, Any], *, adopt_headline: str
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
    adopt_readiness: dict[str, Any] | None = None,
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
        "should_adopt_new_version": bool(
            isinstance(adopt_readiness, dict)
            and str(adopt_readiness.get("status") or "") == "manual_adopt_candidate"
        ),
    }
