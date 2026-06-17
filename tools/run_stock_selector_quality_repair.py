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
import os
import re
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)
from tools import stock_selector_quality_repair_flow_helpers as _selector_quality_repair_flow_helpers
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
SUPPORTED_ALIGNMENT_MODES = {"formal-current", "historical-baseline", "research-compare"}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_path_segment(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return "__empty__"
    sanitized = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._")
    if not sanitized:
        sanitized = "__empty__"
    suffix = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    return f"{sanitized[:48]}__{suffix}"


def _paired_control_shared_dataset_cache_root() -> Path:
    override_root = str(os.getenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", "") or "").strip()
    if override_root:
        return Path(override_root).expanduser()
    return Path("/tmp/selector_quality_repair/shared_dataset_build_cache")


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_json_text_or_path(text: str) -> dict[str, Any] | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    candidate = Path(raw)
    if candidate.exists():
        return _safe_read_json(candidate)
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def _split_csv(text: str, *, default: tuple[str, ...] = DEFAULT_TRADERS) -> list[str]:
    items = [str(item).strip().lower() for item in str(text or "").split(",") if str(item).strip()]
    return items or list(default)


def _normalize_alignment_mode(raw: str | None) -> str:
    text = str(raw or "formal-current").strip().lower()
    return text if text in SUPPORTED_ALIGNMENT_MODES else "formal-current"


def _build_experiment_accounting_domain_note(
    *,
    has_label_domain_delta: bool,
    has_factor_domain_delta: bool,
    label_experiment_kind: str,
) -> tuple[str, str]:
    if has_label_domain_delta and has_factor_domain_delta:
        return "mixed_domain", "本轮同时改了老师信号与因子输入，结论只能看方向，不应用来单点归因。"
    if has_label_domain_delta:
        if label_experiment_kind == "research_only_trader_label_domain":
            return "label_domain", "本轮主要在改研究态老师信号定义，只能回答下一标签假设是否值得继续，不得直接当正式 adopt 依据。"
        return "label_domain", "本轮主要在改老师信号定义，适合回答标签是否把真钱收益教偏。"
    if has_factor_domain_delta:
        return "factor_domain", "本轮主要在改因子输入，适合回答哪些因子在拖后腿或帮助赚钱。"
    return "baseline_or_replay", "本轮没有显式改老师或因子，更多是基线重放或证据刷新。"


def _build_feature_scope_hypothesis_by_trader(
    *,
    raw_by_trader: dict[str, Any],
    effective_by_trader: dict[str, Any],
    effective_scope_delta_traders: list[str],
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for trader_type in effective_scope_delta_traders:
        raw_node = dict(raw_by_trader.get(str(trader_type)) or {})
        effective_node = dict(effective_by_trader.get(str(trader_type)) or {})
        out[str(trader_type)] = {
            "scope_id": str(effective_node.get("scope_id") or raw_node.get("scope_id") or "").strip(),
            "fit_reason": str(raw_node.get("fit_reason") or "").strip(),
            "expected_money_improvement": str(raw_node.get("expected_money_improvement") or "").strip(),
            "risk_guardrail": str(raw_node.get("risk_guardrail") or "").strip(),
        }
    return out


def _build_experiment_accounting_change_items(
    *,
    label_experiment_code: str,
    label_experiment_kind: str,
    label_note: str,
    label_overrides: dict[str, Any],
    sample_half_life: Any,
    feature_groups: list[str],
    feature_names: list[str],
    effective_by_trader: dict[str, Any],
    effective_scope_delta_traders: list[str],
    feature_scope_experiment_code: str,
    feature_scope_experiment_note: str,
    feature_set_experiment_code: str,
    feature_set_version: str,
    feature_set_experiment_note: str,
) -> list[dict[str, Any]]:
    change_items: list[dict[str, Any]] = []
    if label_experiment_code:
        change_items.append(
            {
                "change_kind": label_experiment_kind or "label_domain_experiment",
                "change_code": label_experiment_code,
                "change_note": label_note,
                "changed_traders": sorted(label_overrides.keys()),
            }
        )
    elif label_overrides or sample_half_life is not None:
        change_items.append(
            {
                "change_kind": "manual_label_domain_adjustment",
                "change_code": "manual_label_domain_adjustment",
                "change_note": "手工覆盖 label_family / industry_neutral_label / sample_time_decay_half_life_days",
                "changed_traders": sorted(label_overrides.keys()),
            }
        )
    if feature_groups or feature_names:
        change_items.append(
            {
                "change_kind": "global_factor_adjustment",
                "change_code": "global_factor_adjustment",
                "change_note": "全局排除部分因子组或单因子",
                "excluded_feature_groups": list(feature_groups),
                "excluded_features": list(feature_names),
            }
        )
    if effective_scope_delta_traders:
        change_items.append(
            {
                "change_kind": "per_trader_scope_adjustment",
                "change_code": "per_trader_scope_adjustment",
                "change_note": "按 trader 区分输入范围",
                "changed_traders": list(effective_scope_delta_traders),
                "scope_ids_by_trader": {
                    str(trader_type): str((effective_by_trader.get(str(trader_type)) or {}).get("scope_id") or "")
                    for trader_type in effective_scope_delta_traders
                },
            }
        )
    if feature_scope_experiment_code:
        change_items.append(
            {
                "change_kind": "feature_scope_experiment_preset",
                "change_code": feature_scope_experiment_code,
                "change_note": feature_scope_experiment_note,
            }
        )
    if feature_set_version:
        change_items.append(
            {
                "change_kind": "candidate_feature_set_experiment",
                "change_code": feature_set_experiment_code or "manual_feature_set_version",
                "feature_set_version": feature_set_version,
                "change_note": feature_set_experiment_note,
            }
        )
    return change_items


def _build_experiment_accounting(
    *,
    resolved_label_domain: dict[str, Any],
    resolved_feature_scope_experiment: dict[str, Any],
    resolved_feature_set_experiment: dict[str, Any],
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    merged_feature_scope_spec: dict[str, Any] | None,
    effective_feature_scope_spec: dict[str, Any] | None,
) -> dict[str, Any]:
    label_domain_payload = dict(resolved_label_domain or {})
    label_experiment_code = str(label_domain_payload.get("experiment_code") or "").strip()
    label_experiment_kind = str(label_domain_payload.get("experiment_kind") or "").strip()
    label_note = str(label_domain_payload.get("experiment_note") or "").strip()
    label_overrides = dict(label_domain_payload.get("label_spec_overrides_by_trader") or {})
    sample_half_life = label_domain_payload.get("sample_time_decay_half_life_days")
    feature_scope_experiment_payload = dict(resolved_feature_scope_experiment or {})
    feature_scope_experiment_code = str(feature_scope_experiment_payload.get("experiment_code") or "").strip()
    feature_scope_experiment_note = str(feature_scope_experiment_payload.get("experiment_note") or "").strip()
    feature_set_payload = dict(resolved_feature_set_experiment or {})
    feature_set_experiment_code = str(feature_set_payload.get("experiment_code") or "").strip()
    feature_set_version = str(feature_set_payload.get("feature_set_version") or "").strip()
    feature_set_experiment_note = str(feature_set_payload.get("experiment_note") or "").strip()

    feature_groups = [str(x) for x in list(retrain_exclude_feature_groups or []) if str(x).strip()]
    feature_names = [str(x) for x in list(retrain_exclude_features or []) if str(x).strip()]

    raw_scope_spec = dict(merged_feature_scope_spec or {})
    effective_scope = dict(effective_feature_scope_spec or {})
    raw_by_trader = raw_scope_spec.get("by_trader") if isinstance(raw_scope_spec.get("by_trader"), dict) else {}
    effective_by_trader = effective_scope.get("by_trader") if isinstance(effective_scope.get("by_trader"), dict) else {}

    raw_scope_delta_traders = sorted(
        str(trader_type)
        for trader_type, node in dict(raw_by_trader).items()
        if isinstance(node, dict) and _scope_node_has_delta(node)
    )
    effective_scope_delta_traders = sorted(
        str(trader_type)
        for trader_type, node in dict(effective_by_trader).items()
        if isinstance(node, dict) and _scope_node_has_delta(node)
    )
    feature_scope_hypothesis_by_trader = _build_feature_scope_hypothesis_by_trader(
        raw_by_trader=dict(raw_by_trader),
        effective_by_trader=dict(effective_by_trader),
        effective_scope_delta_traders=list(effective_scope_delta_traders),
    )

    change_items = _build_experiment_accounting_change_items(
        label_experiment_code=label_experiment_code,
        label_experiment_kind=label_experiment_kind,
        label_note=label_note,
        label_overrides=label_overrides,
        sample_half_life=sample_half_life,
        feature_groups=list(feature_groups),
        feature_names=list(feature_names),
        effective_by_trader=dict(effective_by_trader),
        effective_scope_delta_traders=list(effective_scope_delta_traders),
        feature_scope_experiment_code=feature_scope_experiment_code,
        feature_scope_experiment_note=feature_scope_experiment_note,
        feature_set_experiment_code=feature_set_experiment_code,
        feature_set_version=feature_set_version,
        feature_set_experiment_note=feature_set_experiment_note,
    )

    has_label_domain_delta = bool(label_experiment_code or label_overrides or sample_half_life is not None)
    has_factor_domain_delta = bool(feature_groups or feature_names or effective_scope_delta_traders or feature_set_version)
    experiment_domain, accounting_note = _build_experiment_accounting_domain_note(
        has_label_domain_delta=has_label_domain_delta,
        has_factor_domain_delta=has_factor_domain_delta,
        label_experiment_kind=label_experiment_kind,
    )

    return {
        "experiment_domain": experiment_domain,
        "has_label_domain_delta": bool(has_label_domain_delta),
        "has_factor_domain_delta": bool(has_factor_domain_delta),
        "label_domain_experiment": label_experiment_code,
        "label_domain_experiment_kind": label_experiment_kind,
        "shared_label_domain_experiment": label_experiment_code if label_experiment_kind == "shared_label_domain" else "",
        "trader_label_domain_experiment": label_experiment_code if label_experiment_kind == "per_trader_label_domain" else "",
        "research_only_label_domain_experiment": (
            label_experiment_code if label_experiment_kind == "research_only_trader_label_domain" else ""
        ),
        "evidence_strength": "research_only" if label_experiment_kind == "research_only_trader_label_domain" else "",
        "feature_scope_experiment": feature_scope_experiment_code,
        "feature_set_experiment": feature_set_experiment_code,
        "feature_set_version": feature_set_version,
        "feature_set_experiment_note": feature_set_experiment_note,
        "sample_time_decay_half_life_days": int(sample_half_life) if sample_half_life is not None else None,
        "label_override_traders": sorted(label_overrides.keys()),
        "feature_delta_summary": {
            "excluded_feature_groups": list(feature_groups),
            "excluded_features": list(feature_names),
            "raw_scope_delta_traders": list(raw_scope_delta_traders),
            "effective_scope_delta_traders": list(effective_scope_delta_traders),
        },
        "feature_scope_hypothesis_by_trader": feature_scope_hypothesis_by_trader,
        "change_items": change_items,
        "accounting_note": accounting_note,
    }


def _effective_scope_ids_by_trader(
    *,
    traders: list[str],
    scope_by_trader: dict[str, Any],
) -> dict[str, str]:
    return {
        str(trader_type): str(
            _normalize_scope_node(scope_by_trader.get(str(trader_type), {})).get("scope_id")
            or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
        )
        for trader_type in traders
    }


def _build_paired_control_scope_audit(
    *,
    enabled: bool,
    run_id: str,
    role: str,
    target_trader: str,
    target_traders: list[str],
    scope_by_trader: dict[str, Any],
    normalized_traders: list[str],
    ignored_override_traders: list[str],
) -> dict[str, Any]:
    return {
        "enabled": bool(enabled),
        "paired_control_run_id": str(run_id),
        "paired_control_role": str(role),
        "target_trader": str(target_trader),
        "target_traders": list(target_traders),
        "effective_scope_ids_by_trader": _effective_scope_ids_by_trader(
            traders=normalized_traders,
            scope_by_trader=scope_by_trader,
        ),
        "ignored_override_traders": list(ignored_override_traders),
        "warning": (
            "baseline_shared 会忽略所有 by_trader 定制项；"
            "factor delta 角色只允许目标 trader 保留输入范围差异；"
            "label delta 角色会强制所有 trader 继续使用 shared scope，只保留目标 trader 的标签差异。"
            if enabled and ignored_override_traders
            else ""
        ),
    }


def _build_shared_scope_by_trader(trader_types: list[str]) -> dict[str, dict[str, Any]]:
    return {str(trader_type): _build_shared_scope_node() for trader_type in trader_types}


def _ignored_non_target_scope_overrides(
    *,
    raw_by_trader: dict[str, dict[str, Any]],
    target_traders: list[str],
) -> list[str]:
    target_set = set(target_traders)
    return sorted(trader_type for trader_type in raw_by_trader.keys() if str(trader_type) not in target_set)


def _validate_paired_control_target_traders(
    *,
    role: str,
    target_traders: list[str],
    normalized_traders: list[str],
) -> None:
    if not target_traders:
        raise ValueError(f"paired_control_label_targets_missing:{role}")
    missing_targets = [trader for trader in target_traders if trader not in normalized_traders]
    if missing_targets:
        raise ValueError(f"paired_control_target_not_in_trader_types:{','.join(missing_targets)}")


def _resolve_paired_control_effective_scope_by_trader(
    *,
    role: str,
    target_traders: list[str],
    target_trader: str,
    normalized_traders: list[str],
    raw_by_trader: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    if (
        role == PAIRED_CONTROL_BASELINE_ROLE
        or role in PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES
        or role in PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES
    ):
        return _build_shared_scope_by_trader(normalized_traders), sorted(raw_by_trader.keys())

    if role in PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS or role in PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS:
        _validate_paired_control_target_traders(
            role=role,
            target_traders=target_traders,
            normalized_traders=normalized_traders,
        )
        return _build_shared_scope_by_trader(normalized_traders), _ignored_non_target_scope_overrides(
            raw_by_trader=raw_by_trader,
            target_traders=target_traders,
        )

    if role not in PAIRED_CONTROL_DELTA_ROLE_TARGETS:
        raise ValueError(f"unsupported_paired_control_role:{role}")
    if target_trader not in normalized_traders:
        raise ValueError(f"paired_control_target_not_in_trader_types:{target_trader}")
    target_node = _normalize_scope_node(raw_by_trader.get(target_trader))
    if not _scope_node_has_delta(target_node):
        raise ValueError(f"paired_control_role_requires_target_delta:{target_trader}")

    effective_by_trader = _build_shared_scope_by_trader(normalized_traders)
    effective_by_trader[target_trader] = target_node
    return effective_by_trader, _ignored_non_target_scope_overrides(
        raw_by_trader=raw_by_trader,
        target_traders=[target_trader],
    )


def _build_effective_paired_control_scope_spec(
    *,
    trader_types: list[str],
    feature_scope_spec_by_trader: dict[str, Any] | None,
    paired_control_run_id: str,
    paired_control_role: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    normalized_traders = _normalize_trader_types(trader_types)
    payload = dict(feature_scope_spec_by_trader or {})
    raw_by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    raw_by_trader = {
        str(trader_type).strip().lower(): dict(node)
        for trader_type, node in raw_by_trader.items()
        if str(trader_type).strip() and isinstance(node, dict)
    }
    scope_evidence_run_ids = _normalize_scope_items(payload.get("scope_evidence_run_ids"))
    provided_note = str(payload.get("scope_decision_note") or "").strip()
    run_id = str(paired_control_run_id or payload.get("paired_control_run_id") or "").strip()
    role = str(paired_control_role or payload.get("paired_control_role") or "").strip()
    target_traders = _paired_control_target_traders_for_role(role)
    target_trader = str(target_traders[0] if len(target_traders) == 1 else "").strip()

    if not role:
        merged = _merge_paired_control_metadata(
            feature_scope_spec_by_trader=payload,
            paired_control_run_id=run_id,
            paired_control_role=role,
        )
        return merged, _build_paired_control_scope_audit(
            enabled=False,
            run_id=run_id,
            role=role,
            target_trader="",
            target_traders=[],
            scope_by_trader=raw_by_trader,
            normalized_traders=normalized_traders,
            ignored_override_traders=[],
        )

    effective_by_trader, ignored_override_traders = _resolve_paired_control_effective_scope_by_trader(
        role=role,
        target_traders=target_traders,
        target_trader=target_trader,
        normalized_traders=normalized_traders,
        raw_by_trader=raw_by_trader,
    )

    decision_note = provided_note or (
        f"paired_control:{role}; target={','.join(target_traders) if target_traders else 'none'}; "
        "non_target_traders_forced_to_shared_scope_for_fair_compare"
    )
    effective_spec = {
        "by_trader": effective_by_trader,
        "scope_evidence_run_ids": scope_evidence_run_ids,
        "scope_decision_note": decision_note,
        "paired_control_run_id": run_id,
        "paired_control_role": role,
    }
    return effective_spec, _build_paired_control_scope_audit(
        enabled=True,
        run_id=run_id,
        role=role,
        target_trader=target_trader,
        target_traders=list(target_traders),
        scope_by_trader=effective_by_trader,
        normalized_traders=normalized_traders,
        ignored_override_traders=ignored_override_traders,
    )


def _extract_paired_control_identity(report: dict[str, Any] | None) -> tuple[str, str]:
    payload = report if isinstance(report, dict) else {}
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    retrain_result = payload.get("retrain_result") if isinstance(payload.get("retrain_result"), dict) else {}
    run_id = str(retrain_result.get("paired_control_run_id") or inputs.get("retrain_paired_control_run_id") or "").strip()
    role = str(retrain_result.get("paired_control_role") or inputs.get("retrain_paired_control_role") or "").strip()
    return run_id, role


def _collect_report_frozen_snapshot_paths(report: dict[str, Any] | None) -> list[str]:
    payload = report if isinstance(report, dict) else {}
    refresh_result = payload.get("refresh_training_manifest_snapshot_result") if isinstance(payload.get("refresh_training_manifest_snapshot_result"), dict) else {}
    retrain_result = payload.get("retrain_result") if isinstance(payload.get("retrain_result"), dict) else {}
    candidates = [
        str(refresh_result.get("stock_selection_quality_history_path") or "").strip(),
        str(retrain_result.get("stock_selection_quality_frozen_snapshot_path") or "").strip(),
        str(retrain_result.get("stock_selection_quality_history_path") or "").strip(),
    ]
    seen: set[str] = set()
    out: list[str] = []
    for item in candidates:
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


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


def _build_shared_dataset_cache_dir_candidates(
    *,
    shared_dataset_cache_root: Path,
    pruned_run_ids: list[str],
    kept_run_id_set: set[str],
) -> list[Path]:
    out: list[Path] = []
    for run_id in sorted({str(item).strip() for item in pruned_run_ids if str(item).strip()}):
        if run_id in kept_run_id_set:
            continue
        out.append(shared_dataset_cache_root / _safe_path_segment(run_id))
    return out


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


def _resolve_paths(runtime_dir: Path) -> dict[str, Path]:
    return {
        "quality": runtime_dir / "stock_selection_quality_last.json",
        "weekly_rollup": runtime_dir / "stock_selection_quality_weekly_rollup_last.json",
        "factor_governance": runtime_dir / "stock_selection_factor_governance_last.json",
        "promotion_evidence": runtime_dir / "promotion_evidence_last.json",
        "rootcause": runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        "repair_last": runtime_dir / "stock_selector_quality_repair_last.json",
        "repair_history": runtime_dir / "stock_selector_quality_repair_history",
        "recent_success_index": runtime_dir / "stock_selector_quality_repair_recent_success_last.json",
        "factor_matrix": runtime_dir / "stock_selector_factor_matrix.json",
    }


def _resolve_latest_manifest_path(runtime_dir: Path) -> Path | None:
    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    if not manifest_dir.exists():
        return None
    candidates = sorted(manifest_dir.glob("*_lgbm_ranker_manifest__*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


def _build_recent_success_index_entry(report: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = report if isinstance(report, dict) else {}
    retrain_result = payload.get("retrain_result") if isinstance(payload.get("retrain_result"), dict) else {}
    if not bool(retrain_result.get("success")):
        return None
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    experiment_accounting = payload.get("experiment_accounting") if isinstance(payload.get("experiment_accounting"), dict) else {}
    feature_delta_summary = (
        experiment_accounting.get("feature_delta_summary")
        if isinstance(experiment_accounting.get("feature_delta_summary"), dict)
        else {}
    )
    return {
        "run_id": str(payload.get("run_id") or "").strip(),
        "generated_at": str(payload.get("generated_at") or "").strip(),
        "as_of_date": str(inputs.get("as_of_date") or "").strip(),
        "trader_types": list(inputs.get("trader_types") or []),
        "experiment_domain": str(experiment_accounting.get("experiment_domain") or "").strip(),
        "label_domain_experiment": str(experiment_accounting.get("label_domain_experiment") or "").strip(),
        "label_domain_experiment_kind": str(experiment_accounting.get("label_domain_experiment_kind") or "").strip(),
        "shared_label_domain_experiment": str(experiment_accounting.get("shared_label_domain_experiment") or "").strip(),
        "trader_label_domain_experiment": str(experiment_accounting.get("trader_label_domain_experiment") or "").strip(),
        "feature_scope_experiment": str(experiment_accounting.get("feature_scope_experiment") or "").strip(),
        "excluded_feature_groups": list(feature_delta_summary.get("excluded_feature_groups") or []),
        "excluded_features": list(feature_delta_summary.get("excluded_features") or []),
        "effective_scope_delta_traders": list(feature_delta_summary.get("effective_scope_delta_traders") or []),
        "paired_control_run_id": str(retrain_result.get("paired_control_run_id") or inputs.get("retrain_paired_control_run_id") or "").strip(),
        "paired_control_role": str(retrain_result.get("paired_control_role") or inputs.get("retrain_paired_control_role") or "").strip(),
        "manifest_path": str(retrain_result.get("manifest_path") or "").strip(),
        "training_profile_id": str(retrain_result.get("training_profile_id") or "").strip(),
        "stock_selection_quality_history_path": str(retrain_result.get("stock_selection_quality_history_path") or "").strip(),
    }


def _update_recent_success_index(
    *,
    repair_history_dir: Path,
    output_path: Path,
    keep_count: int = 3,
) -> dict[str, Any]:
    history_rows: list[tuple[str, float, dict[str, Any]]] = []
    for path in repair_history_dir.glob("*.json"):
        payload = _safe_read_json(path)
        if not isinstance(payload, dict):
            continue
        generated_at = str(payload.get("generated_at") or "").strip()
        try:
            mtime = float(path.stat().st_mtime)
        except OSError:
            mtime = 0.0
        history_rows.append((generated_at, mtime, payload))

    rows: list[dict[str, Any]] = []
    seen_run_ids: set[str] = set()
    for _generated_at, _mtime, payload in sorted(history_rows, key=lambda item: (item[0], item[1]), reverse=True):
        entry = _build_recent_success_index_entry(payload)
        if not isinstance(entry, dict):
            continue
        run_id = str(entry.get("run_id") or "").strip()
        if run_id and run_id in seen_run_ids:
            continue
        if run_id:
            seen_run_ids.add(run_id)
        rows.append(entry)
        if len(rows) >= int(keep_count):
            break
    out = {
        "generated_at": _utc_now_iso(),
        "keep_count": int(keep_count),
        "rows": rows,
    }
    _safe_write_json(output_path, out)
    return out


def _resolve_existing_report_path(*, runtime_dir: Path, raw_path: str) -> Path | None:
    raw = str(raw_path or "").strip()
    if not raw:
        return None
    path = Path(raw)
    candidates = [path]
    if not path.is_absolute():
        candidates.append(runtime_dir / raw)
        candidates.append(runtime_dir.parent / raw)
    for candidate in candidates:
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return None


def _priority_repair_record_targets_trader(record: dict[str, Any], trader_type: str) -> bool:
    return trader_type in [str(item).strip() for item in list(record.get("target_traders") or [])]


def _resolve_priority_repair_current_production(
    *,
    runtime_dir: Path,
    factor_matrix_payload: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    current_prod = (
        factor_matrix_payload.get("current_production")
        if isinstance(factor_matrix_payload, dict) and isinstance(factor_matrix_payload.get("current_production"), dict)
        else {}
    )
    current_scopes = (
        current_prod.get("feature_scope_by_trader")
        if isinstance(current_prod.get("feature_scope_by_trader"), dict)
        else {}
    )
    current_label_versions = (
        current_prod.get("label_version_by_trader")
        if isinstance(current_prod.get("label_version_by_trader"), dict)
        else {}
    )
    if current_label_versions:
        return current_scopes, current_label_versions
    registry_payload = _safe_read_json(runtime_dir / "stock_selector_registry__global.json")
    registry_current = (
        registry_payload.get("current")
        if isinstance(registry_payload, dict) and isinstance(registry_payload.get("current"), dict)
        else {}
    )
    registry_metadata = (
        registry_current.get("metadata")
        if isinstance(registry_current.get("metadata"), dict)
        else {}
    )
    current_label_versions = (
        registry_metadata.get("label_version_by_trader")
        if isinstance(registry_metadata.get("label_version_by_trader"), dict)
        else {}
    )
    if not current_scopes:
        current_scopes = (
            registry_metadata.get("feature_scope_by_trader")
            if isinstance(registry_metadata.get("feature_scope_by_trader"), dict)
            else {}
        )
    return current_scopes, current_label_versions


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
) -> dict[str, Any]:
    return {
        "trader_type": trader_type,
        "priority_tier": str(priority_row.get("priority_tier") or ""),
        "recommendation_status": recommendation_status,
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


def _priority_repair_trader_summary(rows: list[dict[str, Any]]) -> str:
    return "/".join(
        str(item.get("trader_type") or "")
        for item in rows
        if str(item.get("trader_type") or "")
    )


def _collect_priority_repair_summary_groups(
    recommendations: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    return {
        "ready": [item for item in recommendations if item.get("recommendation_status") == "ready_to_run"],
        "redesign": [
            item
            for item in recommendations
            if item.get("recommendation_status") == "pending_review_negative_do_not_adopt"
        ],
        "pending_review": [item for item in recommendations if item.get("recommendation_status") == "pending_review"],
        "positive_review": [
            item
            for item in recommendations
            if item.get("recommendation_status") == "pending_review_positive_needs_adopt_review"
        ],
        "production_candidate": [
            item
            for item in recommendations
            if item.get("recommendation_status") == "positive_ready_for_production_candidate"
        ],
        "weak_observe": [
            item
            for item in recommendations
            if item.get("recommendation_status") == "label_domain_evidence_weak_observe"
        ],
        "insufficient": [
            item
            for item in recommendations
            if item.get("recommendation_status") == "old_pending_evidence_insufficient"
        ],
        "old_scope_insufficient": [
            item
            for item in recommendations
            if item.get("old_scope_evidence_status") == "old_pending_evidence_insufficient"
        ],
        "active": [
            item
            for item in recommendations
            if item.get("recommendation_status") == "already_active_in_production"
        ],
    }


def _append_priority_repair_summary_part(
    summary_parts: list[str],
    *,
    label: str,
    rows: list[dict[str, Any]],
) -> None:
    if rows:
        summary_parts.append(f"{label}={_priority_repair_trader_summary(rows)}")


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


def _build_priority_repair_summary_line(recommendations: list[dict[str, Any]]) -> str:
    summary_groups = _collect_priority_repair_summary_groups(recommendations)
    summary_parts: list[str] = []

    summary_entries = [
        ("建议先跑", summary_groups["ready"]),
        ("旧方案为负需新设计", summary_groups["redesign"]),
        (
            "标签新方案待复核",
            [
                item
                for item in summary_groups["redesign"]
                if str(item.get("alternative_label_domain_experiment") or "").strip()
            ],
        ),
        (
            "研究标签新方案待复核",
            [
                item
                for item in summary_groups["redesign"]
                if str(item.get("research_label_domain_experiment") or "").strip()
            ],
        ),
        ("正向待adopt复核", summary_groups["positive_review"]),
        ("正向可进生产候选", summary_groups["production_candidate"]),
        ("弱证据观察", summary_groups["weak_observe"]),
    ]
    if summary_groups["insufficient"]:
        summary_entries.append(("旧证据不足", summary_groups["insufficient"]))
    elif summary_groups["old_scope_insufficient"]:
        summary_entries.append(("旧scope证据不足", summary_groups["old_scope_insufficient"]))
    summary_entries.extend(
        [
            ("待复核", summary_groups["pending_review"]),
            ("已进生产", summary_groups["active"]),
        ]
    )
    for label, rows in summary_entries:
        _append_priority_repair_summary_part(summary_parts, label=label, rows=rows)
    return "；".join(summary_parts) if summary_parts else "缺少 rootcause priority 或 factor matrix，暂时无法生成正式下一轮修复计划。"


def _load_priority_repair_record_quality_payload(*, runtime_dir: Path, record: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(record.get("stock_selection_quality_history_path") or "").strip()
    resolved = _resolve_existing_report_path(runtime_dir=runtime_dir, raw_path=raw_path)
    return _safe_read_json(resolved) if isinstance(resolved, Path) else {}


def _priority_repair_delta_status(delta: float | None) -> str:
    if delta is None:
        return "missing"
    if delta < 0.0:
        return "negative"
    if delta > 0.0:
        return "positive"
    return "flat"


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
        "baseline_by_horizon": dict(baseline_score.get("top10_avg_return_by_horizon") or {}),
        "candidate_by_horizon": dict(candidate_score.get("top10_avg_return_by_horizon") or {}),
    }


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


def _load_report_manifest_for_factor_matrix(*, runtime_dir: Path, report: dict[str, Any]) -> tuple[dict[str, Any], str]:
    adopt_result = report.get("adopt_result") if isinstance(report.get("adopt_result"), dict) else {}
    retrain_result = report.get("retrain_result") if isinstance(report.get("retrain_result"), dict) else {}
    inputs = report.get("inputs") if isinstance(report.get("inputs"), dict) else {}
    raw_candidates = [
        str(adopt_result.get("manifest_path") or ""),
        str(retrain_result.get("manifest_path") or ""),
        str(inputs.get("manifest_path") or ""),
    ]
    for raw_path in raw_candidates:
        resolved = _resolve_existing_report_path(runtime_dir=runtime_dir, raw_path=raw_path)
        if resolved is None:
            continue
        payload = _safe_read_json(resolved)
        if isinstance(payload, dict):
            return payload, str(raw_path or resolved.as_posix())
    return {}, ""


def _extract_scope_details_by_trader(
    *,
    manifest_payload: dict[str, Any],
    current_metadata: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    scope_by_trader = {}
    raw_scope_by_trader = manifest_payload.get("feature_scope_by_trader")
    if isinstance(raw_scope_by_trader, dict):
        scope_by_trader.update({str(key): str(value or "") for key, value in raw_scope_by_trader.items()})
    raw_current_scope_by_trader = current_metadata.get("feature_scope_by_trader")
    if isinstance(raw_current_scope_by_trader, dict):
        for trader_type, scope_id in raw_current_scope_by_trader.items():
            scope_by_trader.setdefault(str(trader_type), str(scope_id or ""))

    signature_by_trader = {}
    raw_signature_by_trader = manifest_payload.get("feature_scope_signature_by_trader")
    if isinstance(raw_signature_by_trader, dict):
        signature_by_trader.update({str(key): str(value or "") for key, value in raw_signature_by_trader.items()})
    raw_current_signature_by_trader = current_metadata.get("feature_scope_signature_by_trader")
    if isinstance(raw_current_signature_by_trader, dict):
        for trader_type, signature in raw_current_signature_by_trader.items():
            signature_by_trader.setdefault(str(trader_type), str(signature or ""))

    raw_details_by_trader = manifest_payload.get("feature_scope_details_by_trader")
    details_by_trader = raw_details_by_trader if isinstance(raw_details_by_trader, dict) else {}
    out: dict[str, dict[str, Any]] = {}
    for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        trader_key = str(trader_type)
        details = details_by_trader.get(trader_key) if isinstance(details_by_trader.get(trader_key), dict) else {}
        scope_id = str(details.get("scope_id") or scope_by_trader.get(trader_key) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        signature = str(
            details.get("feature_scope_signature")
            or signature_by_trader.get(trader_key)
            or scope_id
        )
        excluded_features = [
            str(item)
            for item in list(details.get("resolved_excluded_feature_names") or details.get("excluded_features") or [])
            if str(item).strip()
        ]
        excluded_feature_groups = [
            str(item)
            for item in list(details.get("excluded_feature_groups") or [])
            if str(item).strip()
        ]
        out[trader_key] = {
            "scope_id": scope_id,
            "scope_type": "shared_scope" if scope_id == STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID else "per_trader_scope",
            "feature_scope_signature": signature,
            "excluded_features": excluded_features,
            "excluded_feature_groups": excluded_feature_groups,
            "feature_count": len(list(details.get("feature_cols") or [])) if isinstance(details.get("feature_cols"), list) else None,
        }
    return out


def _factor_matrix_record_has_factor_or_label_delta(
    *,
    experiment_accounting: dict[str, Any],
    feature_delta_summary: dict[str, Any],
) -> bool:
    return any(
        [
            bool(str(experiment_accounting.get("feature_scope_experiment") or "").strip()),
            bool(str(experiment_accounting.get("feature_set_experiment") or "").strip()),
            bool(str(experiment_accounting.get("feature_set_version") or "").strip()),
            bool(str(experiment_accounting.get("label_domain_experiment") or "").strip()),
            bool(str(experiment_accounting.get("shared_label_domain_experiment") or "").strip()),
            bool(list(feature_delta_summary.get("effective_scope_delta_traders") or [])),
            bool(list(feature_delta_summary.get("excluded_features") or [])),
            bool(list(feature_delta_summary.get("excluded_feature_groups") or [])),
        ]
    )


def _resolve_factor_matrix_record_status(
    *,
    adopt_result: dict[str, Any],
    retrain_result: dict[str, Any],
    has_factor_or_label_delta: bool,
    label_domain_experiment_kind: str,
) -> str:
    if bool(adopt_result.get("success")):
        return "adopted"
    if (
        bool(retrain_result.get("success"))
        and has_factor_or_label_delta
        and label_domain_experiment_kind == "research_only_trader_label_domain"
    ):
        return "research_only_tested_pending_review"
    if bool(retrain_result.get("success")) and has_factor_or_label_delta:
        return "tested_success_pending_review"
    if bool(retrain_result.get("success")):
        return "retrained_reference"
    if retrain_result:
        return "training_failed"
    return "facts_only_reference"


def _extract_factor_matrix_paired_control_identity(
    *,
    inputs: dict[str, Any],
    retrain_result: dict[str, Any],
) -> tuple[str, str]:
    run_id = str(
        retrain_result.get("paired_control_run_id")
        or inputs.get("retrain_paired_control_run_id")
        or ""
    ).strip()
    role = str(
        retrain_result.get("paired_control_role")
        or inputs.get("retrain_paired_control_role")
        or ""
    ).strip()
    return run_id, role


def _build_factor_matrix_final_score_snapshot(final_score_layer: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": str(final_score_layer.get("status") or ""),
        "overall_mean_score": final_score_layer.get("overall_mean_score"),
        "ranking": list(final_score_layer.get("ranking") or []),
        "by_trader": list(final_score_layer.get("by_trader") or []),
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


def _extract_matrix_trader_final_score(record: dict[str, Any], trader_type: str) -> dict[str, Any]:
    final_score_layer = record.get("final_score_layer") if isinstance(record.get("final_score_layer"), dict) else {}
    for row in list(final_score_layer.get("by_trader") or []):
        if isinstance(row, dict) and str(row.get("trader_type") or "") == str(trader_type):
            return row
    return {}


def _matrix_pair_record_map(records: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in records:
        pair_id = str(row.get("paired_control_run_id") or "").strip()
        role = str(row.get("paired_control_role") or "").strip()
        if pair_id and role:
            out[(pair_id, role)] = row
    return out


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


def _initialize_factor_matrix_header(*, matrix: dict[str, Any], generated_at: str) -> None:
    matrix.setdefault("schema_version", FACTOR_MATRIX_SCHEMA_VERSION)
    matrix["schema_version"] = FACTOR_MATRIX_SCHEMA_VERSION
    matrix["updated_at"] = generated_at
    matrix["file_role"] = "independent_lgbm_factor_design_matrix"
    matrix["human_readable_contract"] = "docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md"
    matrix.setdefault("negative_factors_by_trader", {})
    matrix.setdefault("rejected_experiments", [])
    matrix.setdefault("pending_review_experiments", [])


def _build_factor_matrix_update_result(
    *,
    matrix_path: Path,
    matrix: dict[str, Any],
    record: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": FACTOR_MATRIX_SCHEMA_VERSION,
        "path": matrix_path.as_posix(),
        "record_status": str(record.get("record_status") or ""),
        "experiment_record_count": len(list(matrix.get("experiment_records") or [])),
        "current_production_version_id": str((matrix.get("current_production") or {}).get("version_id") or ""),
    }


def _collect_factor_matrix_update_context(
    *,
    matrix_path: Path,
    runtime_dir: Path,
    report: dict[str, Any],
) -> dict[str, Any]:
    existing = _safe_read_json(matrix_path)
    matrix = existing if isinstance(existing, dict) else {}
    manifest_payload, manifest_path = _load_report_manifest_for_factor_matrix(runtime_dir=runtime_dir, report=report)
    adopt_result = report.get("adopt_result") if isinstance(report.get("adopt_result"), dict) else {}
    current = adopt_result.get("current") if isinstance(adopt_result.get("current"), dict) else {}
    current_metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
    return {
        "matrix": matrix,
        "manifest_payload": manifest_payload,
        "manifest_path": manifest_path,
        "adopt_result": adopt_result,
        "current": current,
        "current_metadata": current_metadata,
        "scope_details_by_trader": _extract_scope_details_by_trader(
            manifest_payload=manifest_payload,
            current_metadata=current_metadata,
        ),
        "generated_at": _utc_now_iso(),
    }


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


def _pick_horizon_payload(trader_payload: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]:
    rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
    topk_map = trader_payload.get("topk_quality_by_horizon") if isinstance(trader_payload.get("topk_quality_by_horizon"), dict) else {}
    decile_map = trader_payload.get("decile_spread_by_horizon") if isinstance(trader_payload.get("decile_spread_by_horizon"), dict) else {}
    for horizon in ("20d", "10d", "5d", "60d"):
        rank_payload = rank_map.get(horizon) if isinstance(rank_map.get(horizon), dict) else {}
        if int(rank_payload.get("sample_days") or 0) > 0:
            return (
                str(horizon),
                rank_payload,
                topk_map.get(horizon) if isinstance(topk_map.get(horizon), dict) else {},
                decile_map.get(horizon) if isinstance(decile_map.get(horizon), dict) else {},
            )
    return "", {}, {}, {}


def _safe_float_or_none(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_topk_payload_by_horizon(
    trader_payload: dict[str, Any],
    horizon: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
    topk_map = trader_payload.get("topk_quality_by_horizon") if isinstance(trader_payload.get("topk_quality_by_horizon"), dict) else {}
    decile_map = trader_payload.get("decile_spread_by_horizon") if isinstance(trader_payload.get("decile_spread_by_horizon"), dict) else {}
    return (
        rank_map.get(horizon) if isinstance(rank_map.get(horizon), dict) else {},
        topk_map.get(horizon) if isinstance(topk_map.get(horizon), dict) else {},
        decile_map.get(horizon) if isinstance(decile_map.get(horizon), dict) else {},
    )


_TRADER_WINDOW_WEIGHTS: dict[str, dict[str, float]] = {
    "stable": {"5d": 0.05, "10d": 0.15, "20d": 0.40, "60d": 0.40},
    "trend": {"5d": 0.10, "10d": 0.25, "20d": 0.40, "60d": 0.25},
    "opportunistic": {"5d": 0.40, "10d": 0.35, "20d": 0.20, "60d": 0.05},
    "explorer": {"5d": 0.25, "10d": 0.35, "20d": 0.30, "60d": 0.10},
}

_TRADER_LAYER_WEIGHTS: dict[str, dict[str, float]] = {
    "stable": {"top10": 0.25, "top20": 0.35, "pool": 0.40},
    "trend": {"top10": 0.30, "top20": 0.35, "pool": 0.35},
    "opportunistic": {"top10": 0.45, "top20": 0.35, "pool": 0.20},
    "explorer": {"top10": 0.30, "top20": 0.40, "pool": 0.30},
}

_TRADER_CORE_HORIZONS: dict[str, list[str]] = {
    "stable": ["20d", "60d"],
    "trend": ["10d", "20d", "60d"],
    "opportunistic": ["5d", "10d"],
    "explorer": ["10d", "20d"],
}


def _normalize_trader_key(trader_type: str) -> str:
    return str(trader_type or "").strip().lower()


def _weighted_metric_from_map(
    metric_map: dict[str, Any],
    weights: dict[str, float],
) -> float | None:
    weighted_sum = 0.0
    weight_sum = 0.0
    for horizon, weight in dict(weights or {}).items():
        value = _safe_float_or_none(metric_map.get(str(horizon)))
        if value is None:
            continue
        weighted_sum += float(value) * float(weight)
        weight_sum += float(weight)
    if weight_sum <= 0.0:
        return None
    return float(weighted_sum / weight_sum)


def _build_top20_future_diag_summary(
    diag_by_horizon: dict[str, Any] | None,
    weights: dict[str, float],
) -> dict[str, Any]:
    payload = diag_by_horizon if isinstance(diag_by_horizon, dict) else {}
    by_horizon: dict[str, Any] = {}
    metric_map: dict[str, float] = {}
    for horizon in ("5d", "10d", "20d", "60d"):
        node = payload.get(horizon) if isinstance(payload.get(horizon), dict) else {}
        value = _safe_float_or_none(node.get("future_excess_return_vs_equal_weight_mean"))
        by_horizon[horizon] = {
            "future_excess_return_vs_equal_weight_mean": value,
            "future_return_mean": _safe_float_or_none(node.get("future_return_mean")),
            "future_return_count": int(node.get("future_return_count") or 0),
            "valid_group_count": int(node.get("valid_group_count") or 0),
        }
        if value is not None:
            metric_map[horizon] = float(value)
    weighted_score = _weighted_metric_from_map(metric_map, weights)
    status = (
        "positive_or_flat"
        if weighted_score is not None and weighted_score >= 0.0
        else ("negative" if weighted_score is not None else "missing")
    )
    return {
        "selection_policy": str(payload.get("selection_policy") or "pred_top20pct_vs_equal_weight_group_mean"),
        "selection_ratio": _safe_float_or_none(payload.get("selection_ratio")),
        "weighted_excess_return_score": weighted_score,
        "status": status,
        "by_horizon": by_horizon,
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
