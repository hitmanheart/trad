# 文件路径：tools/stock_selector_quality_repair_paired_scope_helpers.py
# 文件名：stock_selector_quality_repair_paired_scope_helpers.py
# 文件职责：承接 selector quality repair paired-control effective scope 与 metadata 合并的纯内存 helper。

from __future__ import annotations

from typing import Any

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
from tools.stock_selector_quality_repair_presets import (
    PAIRED_CONTROL_BASELINE_ROLE,
    PAIRED_CONTROL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES,
    PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS,
    PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES,
    _build_shared_scope_node,
    _normalize_scope_items,
    _normalize_scope_node,
    _normalize_trader_types,
    _paired_control_target_traders_for_role,
    _scope_node_has_delta,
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
    refresh_result = (
        payload.get("refresh_training_manifest_snapshot_result")
        if isinstance(payload.get("refresh_training_manifest_snapshot_result"), dict)
        else {}
    )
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
