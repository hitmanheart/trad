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
import re
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)


SCHEMA_VERSION = "stock_selector_quality_repair_v1"
DEFAULT_TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS = 12
PAIRED_CONTROL_BASELINE_ROLE = "baseline_shared"
PAIRED_CONTROL_DELTA_ROLE_TARGETS: dict[str, str] = {
    "stable_only_delta": "stable",
    "trend_only_delta": "trend",
    "opportunistic_only_delta": "opportunistic",
    "explorer_only_delta": "explorer",
}
PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS: dict[str, str] = {
    "stable_label_only_delta": "stable",
    "trend_label_only_delta": "trend",
    "opportunistic_label_only_delta": "opportunistic",
    "explorer_label_only_delta": "explorer",
}
PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS: dict[str, tuple[str, ...]] = {
    "stable_opportunistic_label_delta": ("stable", "opportunistic"),
}
SHARED_LABEL_DOMAIN_EXPERIMENT_PRESETS: dict[str, dict[str, Any]] = {
    "l1_raw_return_all": {
        "paired_control_role": "shared_label_raw_return_delta",
        "label_spec_overrides_by_trader": {
            str(trader_type): {"label_family": "raw_return_v1"} for trader_type in DEFAULT_TRADERS
        },
        "sample_time_decay_half_life_days": 84,
        "experiment_note": "L1: shared baseline label family -> raw_return_v1",
    },
    "l2_industry_neutral_off_all": {
        "paired_control_role": "shared_industry_neutral_off_delta",
        "label_spec_overrides_by_trader": {
            str(trader_type): {"industry_neutral_label": False} for trader_type in DEFAULT_TRADERS
        },
        "sample_time_decay_half_life_days": 84,
        "experiment_note": "L2: shared baseline industry_neutral_label -> false",
    },
    "l3_time_decay_half_life_42": {
        "paired_control_role": "shared_time_decay_half_life_42_delta",
        "label_spec_overrides_by_trader": {},
        "sample_time_decay_half_life_days": 42,
        "experiment_note": "L3: shared baseline sample_time_decay_half_life_days -> 42",
    },
    "l4_raw_return_plus_no_industry_neutral": {
        "paired_control_role": "shared_raw_return_no_industry_neutral_delta",
        "label_spec_overrides_by_trader": {
            str(trader_type): {
                "label_family": "raw_return_v1",
                "industry_neutral_label": False,
            }
            for trader_type in DEFAULT_TRADERS
        },
        "sample_time_decay_half_life_days": 84,
        "experiment_note": "L4: shared baseline raw_return_v1 + industry_neutral_label false",
    },
}
PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES: set[str] = {
    str(item.get("paired_control_role") or "").strip()
    for item in SHARED_LABEL_DOMAIN_EXPERIMENT_PRESETS.values()
    if str(item.get("paired_control_role") or "").strip()
}


def _paired_control_supported_roles() -> set[str]:
    return {
        PAIRED_CONTROL_BASELINE_ROLE,
        *PAIRED_CONTROL_DELTA_ROLE_TARGETS.keys(),
        *PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS.keys(),
        *PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS.keys(),
        *PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES,
    }


def _paired_control_target_traders_for_role(role: str) -> list[str]:
    normalized_role = str(role or "").strip()
    single_target = str(
        PAIRED_CONTROL_DELTA_ROLE_TARGETS.get(normalized_role)
        or PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS.get(normalized_role)
        or ""
    ).strip()
    if single_target:
        return [single_target]
    multi_targets = PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS.get(normalized_role) or ()
    out: list[str] = []
    for trader_type in multi_targets:
        trader = str(trader_type or "").strip()
        if trader:
            out.append(trader)
    return out


def _paired_control_target_trader_for_role(role: str) -> str:
    targets = _paired_control_target_traders_for_role(role)
    return str(targets[0] if len(targets) == 1 else "").strip()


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


def _paired_control_shared_dataset_cache_root(runtime_dir: Path) -> Path:
    return runtime_dir / "tmp" / "selector_quality_repair" / "shared_dataset_build_cache"


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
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
    except Exception:
        return None


def _split_csv(text: str, *, default: tuple[str, ...] = DEFAULT_TRADERS) -> list[str]:
    items = [str(item).strip().lower() for item in str(text or "").split(",") if str(item).strip()]
    return items or list(default)


def _normalize_trader_types(trader_types: list[str] | tuple[str, ...] | None) -> list[str]:
    ordered = [str(item).strip().lower() for item in list(trader_types or []) if str(item).strip()]
    seen: set[str] = set()
    out: list[str] = []
    for trader_type in ordered:
        if trader_type in seen:
            continue
        seen.add(trader_type)
        out.append(trader_type)
    return out or list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)


def _normalize_scope_items(values: Any) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in list(values or []):
        item = str(raw or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _normalize_scope_node(raw_node: dict[str, Any] | None) -> dict[str, Any]:
    payload = dict(raw_node or {})
    scope_id = str(payload.get("scope_id") or "").strip()
    out: dict[str, Any] = {}
    if scope_id:
        out["scope_id"] = scope_id
    if "excluded_feature_groups" in payload:
        out["excluded_feature_groups"] = _normalize_scope_items(payload.get("excluded_feature_groups"))
    if "excluded_features" in payload:
        out["excluded_features"] = _normalize_scope_items(payload.get("excluded_features"))
    for field in ("fit_reason", "expected_money_improvement", "risk_guardrail"):
        value = str(payload.get(field) or "").strip()
        if value:
            out[field] = value
    return out


def _normalize_label_spec_overrides_by_trader(payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    raw = dict(payload or {})
    by_trader = raw.get("by_trader") if isinstance(raw.get("by_trader"), dict) else raw
    out: dict[str, dict[str, Any]] = {}
    for trader_type, node in dict(by_trader or {}).items():
        trader_key = str(trader_type or "").strip().lower()
        if not trader_key or not isinstance(node, dict):
            continue
        normalized: dict[str, Any] = {}
        label_family = str(node.get("label_family") or "").strip()
        if label_family:
            normalized["label_family"] = label_family
        if "industry_neutral_label" in node:
            normalized["industry_neutral_label"] = bool(node.get("industry_neutral_label"))
        if "label_epsilon" in node:
            try:
                normalized["label_epsilon"] = float(node.get("label_epsilon"))
            except Exception:
                pass
        if "tail_risk_threshold" in node:
            try:
                normalized["tail_risk_threshold"] = float(node.get("tail_risk_threshold"))
            except Exception:
                pass
        if normalized:
            out[trader_key] = normalized
    return out


def _merge_label_spec_overrides(
    base: dict[str, dict[str, Any]] | None,
    overlay: dict[str, dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    out = {str(k): dict(v) for k, v in dict(base or {}).items()}
    for trader_type, node in dict(overlay or {}).items():
        trader_key = str(trader_type or "").strip().lower()
        if not trader_key:
            continue
        merged = dict(out.get(trader_key) or {})
        merged.update(dict(node or {}))
        out[trader_key] = merged
    return out


def _resolve_shared_label_domain_experiment(
    *,
    experiment_code: str,
    trader_types: list[str],
    manual_label_spec_overrides_by_trader: dict[str, Any] | None,
    manual_sample_time_decay_half_life_days: int | None,
    manual_paired_control_role: str,
) -> dict[str, Any]:
    code = str(experiment_code or "").strip().lower()
    normalized_traders = _normalize_trader_types(trader_types)
    manual_overrides = _normalize_label_spec_overrides_by_trader(manual_label_spec_overrides_by_trader)
    manual_half_life = int(manual_sample_time_decay_half_life_days) if int(manual_sample_time_decay_half_life_days or 0) > 0 else None
    if not code:
        return {
            "experiment_code": "",
            "label_spec_overrides_by_trader": manual_overrides,
            "sample_time_decay_half_life_days": manual_half_life,
            "paired_control_role": str(manual_paired_control_role or "").strip(),
            "experiment_note": "",
        }
    preset = dict(SHARED_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(code) or {})
    if not preset:
        raise ValueError(f"unsupported_shared_label_domain_experiment:{code}")
    preset_overrides = _normalize_label_spec_overrides_by_trader(preset.get("label_spec_overrides_by_trader"))
    filtered_preset_overrides = {
        str(trader_type): dict(preset_overrides.get(str(trader_type), {}))
        for trader_type in normalized_traders
        if dict(preset_overrides.get(str(trader_type), {}))
    }
    merged_overrides = _merge_label_spec_overrides(filtered_preset_overrides, manual_overrides)
    return {
        "experiment_code": code,
        "label_spec_overrides_by_trader": merged_overrides,
        "sample_time_decay_half_life_days": (
            manual_half_life
            if manual_half_life is not None
            else int(preset.get("sample_time_decay_half_life_days") or 0) or None
        ),
        "paired_control_role": str(manual_paired_control_role or preset.get("paired_control_role") or "").strip(),
        "experiment_note": str(preset.get("experiment_note") or "").strip(),
    }


def _build_shared_scope_node() -> dict[str, Any]:
    return {
        "scope_id": str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID),
        "excluded_feature_groups": [],
        "excluded_features": [],
    }


def _scope_node_has_delta(scope_node: dict[str, Any] | None) -> bool:
    payload = dict(scope_node or {})
    scope_id = str(payload.get("scope_id") or "").strip()
    if scope_id and scope_id != str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID):
        return True
    if list(payload.get("excluded_feature_groups") or []):
        return True
    return bool(list(payload.get("excluded_features") or []))


def _build_reference_classification(
    *,
    paired_control_run_id: str,
    paired_control_role: str,
    effective_feature_scope_spec: dict[str, Any],
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
) -> dict[str, Any]:
    role = str(paired_control_role or "").strip()
    run_id = str(paired_control_run_id or "").strip()
    by_trader = (effective_feature_scope_spec or {}).get("by_trader") if isinstance(effective_feature_scope_spec, dict) else {}
    by_trader = by_trader if isinstance(by_trader, dict) else {}
    has_scope_delta = any(
        _scope_node_has_delta(node)
        for node in list(by_trader.values())
        if isinstance(node, dict)
    )
    has_global_delta = bool(list(retrain_exclude_feature_groups or []) or list(retrain_exclude_features or []))
    supported_roles = _paired_control_supported_roles()
    if run_id and (
        role in supported_roles
    ):
        return {
            "reference_kind": "paired_control_formal_reference",
            "can_support_formal_adopt": True,
            "reason": "公平配对模板已显式留痕，可进入正式对照结论链。",
        }
    if has_scope_delta or has_global_delta:
        return {
            "reference_kind": "legacy_non_paired_reference",
            "can_support_formal_adopt": False,
            "reason": "这类实验仍可保留为方向线索，但不应直接当作正式 adopt 依据。",
        }
    return {
        "reference_kind": "facts_only_reference",
        "can_support_formal_adopt": False,
        "reason": "当前输出更偏事实汇总，不构成正式对照结论。",
    }


def _build_experiment_accounting(
    *,
    resolved_label_domain: dict[str, Any],
    retrain_exclude_feature_groups: list[str] | None,
    retrain_exclude_features: list[str] | None,
    merged_feature_scope_spec: dict[str, Any] | None,
    effective_feature_scope_spec: dict[str, Any] | None,
) -> dict[str, Any]:
    label_domain_payload = dict(resolved_label_domain or {})
    label_experiment_code = str(label_domain_payload.get("experiment_code") or "").strip()
    label_note = str(label_domain_payload.get("experiment_note") or "").strip()
    label_overrides = dict(label_domain_payload.get("label_spec_overrides_by_trader") or {})
    sample_half_life = label_domain_payload.get("sample_time_decay_half_life_days")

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
    feature_scope_hypothesis_by_trader: dict[str, dict[str, Any]] = {}
    for trader_type in effective_scope_delta_traders:
        raw_node = dict(raw_by_trader.get(str(trader_type)) or {})
        effective_node = dict(effective_by_trader.get(str(trader_type)) or {})
        feature_scope_hypothesis_by_trader[str(trader_type)] = {
            "scope_id": str(effective_node.get("scope_id") or raw_node.get("scope_id") or "").strip(),
            "fit_reason": str(raw_node.get("fit_reason") or "").strip(),
            "expected_money_improvement": str(raw_node.get("expected_money_improvement") or "").strip(),
            "risk_guardrail": str(raw_node.get("risk_guardrail") or "").strip(),
        }

    change_items: list[dict[str, Any]] = []
    if label_experiment_code:
        change_items.append(
            {
                "change_kind": "shared_label_domain_experiment",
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

    has_label_domain_delta = bool(label_experiment_code or label_overrides or sample_half_life is not None)
    has_factor_domain_delta = bool(feature_groups or feature_names or effective_scope_delta_traders)
    if has_label_domain_delta and has_factor_domain_delta:
        experiment_domain = "mixed_domain"
        accounting_note = "本轮同时改了老师信号与因子输入，结论只能看方向，不应用来单点归因。"
    elif has_label_domain_delta:
        experiment_domain = "label_domain"
        accounting_note = "本轮主要在改老师信号定义，适合回答标签是否把真钱收益教偏。"
    elif has_factor_domain_delta:
        experiment_domain = "factor_domain"
        accounting_note = "本轮主要在改因子输入，适合回答哪些因子在拖后腿或帮助赚钱。"
    else:
        experiment_domain = "baseline_or_replay"
        accounting_note = "本轮没有显式改老师或因子，更多是基线重放或证据刷新。"

    return {
        "experiment_domain": experiment_domain,
        "has_label_domain_delta": bool(has_label_domain_delta),
        "has_factor_domain_delta": bool(has_factor_domain_delta),
        "shared_label_domain_experiment": label_experiment_code,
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
    effective_by_trader: dict[str, dict[str, Any]] = {}
    ignored_override_traders: list[str] = []

    if not role:
        merged = _merge_paired_control_metadata(
            feature_scope_spec_by_trader=payload,
            paired_control_run_id=run_id,
            paired_control_role=role,
        )
        return merged, {
            "enabled": False,
            "paired_control_run_id": run_id,
            "paired_control_role": role,
            "target_trader": "",
            "target_traders": [],
            "effective_scope_ids_by_trader": {
                str(trader_type): str(
                    (
                        _normalize_scope_node(raw_by_trader.get(str(trader_type), {})).get("scope_id")
                        or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                    )
                )
                for trader_type in normalized_traders
            },
            "ignored_override_traders": [],
            "warning": "",
        }

    if role == PAIRED_CONTROL_BASELINE_ROLE or role in PAIRED_CONTROL_SHARED_DOMAIN_DELTA_ROLES:
        effective_by_trader = {str(trader_type): _build_shared_scope_node() for trader_type in normalized_traders}
        ignored_override_traders = sorted(raw_by_trader.keys())
    else:
        if role in PAIRED_CONTROL_LABEL_DELTA_ROLE_TARGETS or role in PAIRED_CONTROL_MULTI_LABEL_DELTA_ROLE_TARGETS:
            if not target_traders:
                raise ValueError(f"paired_control_label_targets_missing:{role}")
            missing_targets = [trader for trader in target_traders if trader not in normalized_traders]
            if missing_targets:
                raise ValueError(f"paired_control_target_not_in_trader_types:{','.join(missing_targets)}")
            effective_by_trader = {str(trader_type): _build_shared_scope_node() for trader_type in normalized_traders}
            ignored_override_traders = sorted(
                trader_type for trader_type in raw_by_trader.keys() if str(trader_type) not in set(target_traders)
            )
        else:
            if role not in PAIRED_CONTROL_DELTA_ROLE_TARGETS:
                raise ValueError(f"unsupported_paired_control_role:{role}")
            if target_trader not in normalized_traders:
                raise ValueError(f"paired_control_target_not_in_trader_types:{target_trader}")
            target_node = _normalize_scope_node(raw_by_trader.get(target_trader))
            if not _scope_node_has_delta(target_node):
                raise ValueError(f"paired_control_role_requires_target_delta:{target_trader}")
            for trader_type in normalized_traders:
                effective_by_trader[str(trader_type)] = _build_shared_scope_node()
            effective_by_trader[target_trader] = target_node
            ignored_override_traders = sorted(
                trader_type for trader_type in raw_by_trader.keys() if str(trader_type) != str(target_trader)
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
    return effective_spec, {
        "enabled": True,
        "paired_control_run_id": run_id,
        "paired_control_role": role,
        "target_trader": target_trader,
        "target_traders": list(target_traders),
        "effective_scope_ids_by_trader": {
            str(trader_type): str(
                (
                    _normalize_scope_node(effective_by_trader.get(str(trader_type), {})).get("scope_id")
                    or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                )
            )
            for trader_type in normalized_traders
        },
        "ignored_override_traders": ignored_override_traders,
        "warning": (
            "baseline_shared 会忽略所有 by_trader 定制项；"
            "factor delta 角色只允许目标 trader 保留输入范围差异；"
            "label delta 角色会强制所有 trader 继续使用 shared scope，只保留目标 trader 的标签差异。"
            if ignored_override_traders
            else ""
        ),
    }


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
    quality_history_root = runtime_dir / "stock_selection_quality_history"
    pruned_snapshot_paths: list[str] = []
    for raw_path in sorted(pruned_snapshot_candidates):
        if not raw_path or raw_path in referenced_snapshot_paths:
            continue
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = runtime_dir.parent / raw_path
        try:
            resolved = candidate.resolve(strict=False)
            root = quality_history_root.resolve(strict=False)
        except Exception:
            continue
        if root not in resolved.parents:
            continue
        if not resolved.exists():
            continue
        try:
            resolved.unlink()
            pruned_snapshot_paths.append(resolved.as_posix())
        except OSError:
            continue
    shared_dataset_cache_root = _paired_control_shared_dataset_cache_root(runtime_dir)
    pruned_shared_dataset_cache_dirs: list[str] = []
    for run_id in sorted({str(item).strip() for item in pruned_run_ids if str(item).strip()}):
        if run_id in kept_run_id_set:
            continue
        candidate = shared_dataset_cache_root / _safe_path_segment(run_id)
        try:
            resolved = candidate.resolve(strict=False)
            root = shared_dataset_cache_root.resolve(strict=False)
        except Exception:
            continue
        if root != resolved and root not in resolved.parents:
            continue
        if not resolved.exists():
            continue
        try:
            shutil.rmtree(resolved)
            pruned_shared_dataset_cache_dirs.append(resolved.as_posix())
        except OSError:
            continue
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
        "repair_last": runtime_dir / "stock_selector_quality_repair_last.json",
        "repair_history": runtime_dir / "stock_selector_quality_repair_history",
        "recent_success_index": runtime_dir / "stock_selector_quality_repair_recent_success_last.json",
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
    return {
        "run_id": str(payload.get("run_id") or "").strip(),
        "generated_at": str(payload.get("generated_at") or "").strip(),
        "as_of_date": str(inputs.get("as_of_date") or "").strip(),
        "trader_types": list(inputs.get("trader_types") or []),
        "experiment_domain": str(experiment_accounting.get("experiment_domain") or "").strip(),
        "shared_label_domain_experiment": str(experiment_accounting.get("shared_label_domain_experiment") or "").strip(),
        "excluded_feature_groups": list(((experiment_accounting.get("feature_delta_summary") or {}).get("excluded_feature_groups") or [])),
        "excluded_features": list(((experiment_accounting.get("feature_delta_summary") or {}).get("excluded_features") or [])),
        "effective_scope_delta_traders": list(
            ((experiment_accounting.get("feature_delta_summary") or {}).get("effective_scope_delta_traders") or [])
        ),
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
        except Exception:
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
    except Exception:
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


def _build_selector_acceptance_protocol() -> dict[str, Any]:
    return {
        "version": "selector_money_first_v1",
        "summary_line": "先看20d/60d真钱，再看profitability_gate，再看回撤低权重，最后才看排序解释。",
        "priority_order": [
            {
                "rank": 1,
                "layer": "money_first",
                "fields": ["topk_quality_by_horizon.20d.avg_return", "topk_quality_by_horizon.60d.avg_return"],
                "note": "先看 20d/60d 的 Top10 真钱收益，不能先看 rank_ic 漂亮就 adopt。",
            },
            {
                "rank": 2,
                "layer": "profitability_gate",
                "fields": ["promotion_evidence_last.profitability_gate.status", "promotion_evidence_last.profitability_gate.reason"],
                "note": "再看是否仍输给等权或已接近通过正式赚钱门禁。",
            },
            {
                "rank": 3,
                "layer": "drawdown_tiebreak",
                "fields": ["topk_quality_by_horizon.*.avg_max_drawdown", "topk_quality_by_horizon.*.worst_max_drawdown"],
                "note": "回撤只做低权重 tie-break（并列时再看），避免为了小回撤牺牲真钱主目标。",
            },
            {
                "rank": 4,
                "layer": "ranking_explain_only",
                "fields": ["rank_ic_by_horizon.*.rank_ic_mean", "rank_ic_by_horizon.*.ic_ir", "decile_spread_by_horizon.*.spread"],
                "note": "rank_ic / decile_spread 只做解释，不得先于真钱层决定 adopt。",
            },
        ],
    }


def _build_selector_acceptance_summary(
    *,
    quality_payload: dict[str, Any] | None,
    profitability_gate: dict[str, Any] | None,
) -> dict[str, Any]:
    payload = quality_payload if isinstance(quality_payload, dict) else {}
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    trader_rows: list[dict[str, Any]] = []
    any_negative_money = False
    any_drawdown_available = False
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        rank20, topk20, decile20 = _extract_topk_payload_by_horizon(trader_payload, "20d")
        rank60, topk60, decile60 = _extract_topk_payload_by_horizon(trader_payload, "60d")
        avg20 = _safe_float_or_none(topk20.get("avg_return"))
        avg60 = _safe_float_or_none(topk60.get("avg_return"))
        avg_mdd = _safe_float_or_none(
            topk20.get("avg_max_drawdown")
            if topk20.get("avg_max_drawdown") is not None
            else topk60.get("avg_max_drawdown")
        )
        worst_mdd = _safe_float_or_none(
            topk20.get("worst_max_drawdown")
            if topk20.get("worst_max_drawdown") is not None
            else topk60.get("worst_max_drawdown")
        )
        if avg_mdd is not None or worst_mdd is not None:
            any_drawdown_available = True
        if (avg20 is not None and avg20 < 0.0) or (avg60 is not None and avg60 < 0.0):
            any_negative_money = True
        trader_rows.append(
            {
                "trader_type": str(trader_type),
                "money_layer": {
                    "top10_avg_return_20d": avg20,
                    "top10_avg_return_60d": avg60,
                    "status": (
                        "negative"
                        if (avg20 is not None and avg20 < 0.0) or (avg60 is not None and avg60 < 0.0)
                        else "non_negative_or_missing"
                    ),
                },
                "drawdown_tiebreak": {
                    "avg_max_drawdown": avg_mdd,
                    "worst_max_drawdown": worst_mdd,
                    "status": "available" if avg_mdd is not None or worst_mdd is not None else "missing",
                },
                "ranking_explain_only": {
                    "rank_ic_mean_20d": _safe_float_or_none(rank20.get("rank_ic_mean")),
                    "rank_ic_mean_60d": _safe_float_or_none(rank60.get("rank_ic_mean")),
                    "decile_spread_20d": _safe_float_or_none(decile20.get("spread")),
                    "decile_spread_60d": _safe_float_or_none(decile60.get("spread")),
                },
            }
        )
    gate = profitability_gate if isinstance(profitability_gate, dict) else {}
    gate_status = str(gate.get("status") or "missing")
    gate_reason = str(gate.get("reason") or "").strip()
    if gate_status == "fail" or any_negative_money:
        status = "money_first_blocked"
    elif gate_status in {"pass", "ok"}:
        status = "money_first_passed"
    else:
        status = "money_first_review"
    summary_parts = []
    if any_negative_money:
        summary_parts.append("20d/60d 真钱层仍有负值，禁止仅凭排序指标 adopt")
    if gate_status:
        summary_parts.append(f"profitability_gate={gate_status}")
    if gate_reason:
        summary_parts.append(gate_reason)
    if not any_drawdown_available:
        summary_parts.append("当前 quality 快照缺少回撤字段，回撤层暂只能留空")
    return {
        "status": status,
        "summary_line": "｜".join(summary_parts) if summary_parts else "当前无可用 selector 验收摘要。",
        "money_first_layer": {
            "status": "negative_present" if any_negative_money else "non_negative_or_missing",
            "by_trader": trader_rows,
        },
        "profitability_gate_layer": {
            "status": gate_status,
            "reason": gate_reason,
        },
        "drawdown_tiebreak_layer": {
            "status": "available" if any_drawdown_available else "missing",
        },
        "ranking_explain_only_layer": {
            "status": "explain_only",
            "note": "排序指标只做解释，不得先于真钱层决定 adopt。",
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
    elif weak_trader_rows or risk_groups or data_groups:
        severity = "warning"
        status = "watch"
        title = "当前选股质量已经出现偏弱迹象，建议尽快补做 selector 诊断。"

    if weak_trader_rows:
        trader_names = "、".join(str(item.get("trader_type") or "") for item in weak_trader_rows[:4])
        reasons.append(f"这些 trader 最近排序和 TopK 收益同时偏弱：{trader_names}。")
    elif watch_trader_rows:
        trader_names = "、".join(str(item.get("trader_type") or "") for item in watch_trader_rows[:4])
        reasons.append(f"这些 trader 已进入观察态：{trader_names}。")

    if risk_groups:
        group_names = "、".join(str(item.get("group_name") or "") for item in risk_groups[:4])
        reasons.append(f"因子治理只读层把这些组标成 `degrade_watch`（人话：更像拖后腿候选）：{group_names}。")
    if data_groups:
        group_names = "、".join(str(item.get("group_name") or "") for item in data_groups[:4])
        reasons.append(f"这些组更像“数据还不够完整”，应先补样本后再判断：{group_names}。")
    if isinstance(refresh_result, dict) and bool(refresh_result.get("success")):
        mode = str(refresh_result.get("mode") or "")
        if mode == "reuse_existing_training_snapshot":
            reasons.append("已复用现成训练域全特征快照，可直接据此定位弱组，不必每次重跑大诊断。")
        else:
            reasons.append("已补跑训练域全特征诊断，可直接据此定位弱组，不必凭感觉改 selector。")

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
) -> dict[str, Any]:
    from zservices.training.lgbm_training_runtime import _new_job_id, _train_lgbm_ranker_models_from_ssot_daily_snapshots

    job_id = f"selector_quality_repair__{_new_job_id()}"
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
        sample_time_decay_half_life_days=(
            int(sample_time_decay_half_life_days)
            if int(sample_time_decay_half_life_days or 0) > 0
            else 84
        ),
    )
    return {
        "success": bool(out.get("success")),
        "error": str(out.get("error") or ""),
        "job_id": job_id,
        "manifest_path": str(out.get("manifest_path") or ""),
        "training_profile_id": str(out.get("training_profile_id") or ""),
        "training_parameter_snapshot": dict(out.get("training_parameter_snapshot") or {}),
        "feature_scope_by_trader": dict(out.get("feature_scope_by_trader") or {}),
        "feature_scope_signature_by_trader": dict(out.get("feature_scope_signature_by_trader") or {}),
        "feature_scope_details_by_trader": dict(out.get("feature_scope_details_by_trader") or {}),
        "paired_control_run_id": str(out.get("paired_control_run_id") or ""),
        "paired_control_role": str(out.get("paired_control_role") or ""),
        "shared_dataset_build_reuse": dict(out.get("shared_dataset_build_reuse") or {}),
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


def _adopt_manifest(*, manifest_path: Path, env_tag: str, note: str) -> dict[str, Any]:
    from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    registry = get_stock_selector_config_registry(bootstrap=True)
    current = registry.adopt_lgbm_ranker_manifest(
        env_tag=str(env_tag or "global"),
        manifest=manifest,
        manifest_path=manifest_path.as_posix(),
        note=(str(note or "").strip() or "selector_quality_repair"),
    )
    return {
        "success": True,
        "manifest_path": manifest_path.as_posix(),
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
    retrain_label_spec_overrides_by_trader: dict[str, Any] | None = None,
    retrain_shared_label_domain_experiment: str = "",
    retrain_sample_time_decay_half_life_days: int | None = None,
    retrain_paired_control_run_id: str = "",
    retrain_paired_control_role: str = "",
    retrain_new_feature_coverage_gate_mode: str = "repair_soft_drop",
    paired_control_history_keep_runs: int = DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS,
) -> dict[str, Any]:
    paths = _resolve_paths(runtime_dir)
    run_id = f"selector_quality_repair__{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    refresh_result: dict[str, Any] | None = None
    retrain_result: dict[str, Any] | None = None
    adopt_result: dict[str, Any] | None = None

    if bool(refresh_training_manifest_snapshot):
        try:
            refresh_result = _refresh_training_manifest_snapshot(
                runtime_dir=runtime_dir,
                manifest_path=manifest_path,
                trader_types=list(trader_types),
                job_id=run_id,
            )
        except Exception as exc:
            refresh_result = {"success": False, "error": str(exc)}
    else:
        refresh_result = _reuse_existing_training_snapshot_only(
            runtime_dir=runtime_dir,
            manifest_path=manifest_path,
            trader_types=list(trader_types),
        )

    quality_payload = _safe_read_json(paths["quality"])
    weekly_rollup_payload = _safe_read_json(paths["weekly_rollup"])
    factor_governance_payload = _safe_read_json(paths["factor_governance"])
    promotion_evidence_payload = _safe_read_json(paths["promotion_evidence"])

    weak_traders = _collect_weak_traders(quality_payload)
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
    profitability_gate = (
        promotion_evidence_payload.get("profitability_gate")
        if isinstance(promotion_evidence_payload, dict) and isinstance(promotion_evidence_payload.get("profitability_gate"), dict)
        else {}
    )
    resolved_label_domain = _resolve_shared_label_domain_experiment(
        experiment_code=str(retrain_shared_label_domain_experiment or ""),
        trader_types=list(trader_types),
        manual_label_spec_overrides_by_trader=dict(retrain_label_spec_overrides_by_trader or {}),
        manual_sample_time_decay_half_life_days=retrain_sample_time_decay_half_life_days,
        manual_paired_control_role=str(retrain_paired_control_role or ""),
    )
    resolved_paired_control_role = str(resolved_label_domain.get("paired_control_role") or retrain_paired_control_role or "").strip()
    merged_feature_scope_spec = _merge_paired_control_metadata(
        feature_scope_spec_by_trader=dict(retrain_feature_scope_spec_by_trader or {}),
        paired_control_run_id=str(retrain_paired_control_run_id or ""),
        paired_control_role=resolved_paired_control_role,
    )
    effective_feature_scope_spec, paired_control_plan = _build_effective_paired_control_scope_spec(
        trader_types=list(trader_types),
        feature_scope_spec_by_trader=dict(merged_feature_scope_spec or {}),
        paired_control_run_id=str(retrain_paired_control_run_id or ""),
        paired_control_role=resolved_paired_control_role,
    )

    if bool(run_retrain):
        retrain_result = _run_lgbm_retrain(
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
        )

    if bool(auto_adopt):
        manifest_for_adopt = Path(str((retrain_result or {}).get("manifest_path") or "")) if retrain_result else manifest_path
        if manifest_for_adopt is None or not str(manifest_for_adopt).strip():
            raise ValueError("auto_adopt_requires_run_retrain_or_manifest_path")
        adopt_result = _adopt_manifest(
            manifest_path=Path(str(manifest_for_adopt)),
            env_tag=str(env_tag or "global"),
            note=str(note or "selector_quality_repair"),
        )

    intervention_summary = _build_intervention_summary(
        profitability_gate=profitability_gate,
        weak_traders=weak_traders,
        group_candidates=group_candidates,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        adopt_result=adopt_result,
    )
    decision = {
        "status": str(intervention_summary.get("status") or "unknown"),
        "manual_review_required": bool(intervention_summary.get("manual_review_required")),
        "should_refresh_training_manifest_snapshot": not bool(isinstance(refresh_result, dict) and refresh_result.get("success")),
        "should_retrain_selector": bool(
            str((profitability_gate or {}).get("status") or "") == "fail"
            or any(str(item.get("status") or "") == "weak" for item in weak_traders)
        ),
        "should_adopt_new_version": bool(str(intervention_summary.get("status") or "") == "retrained_pending_adopt"),
    }
    reference_classification = _build_reference_classification(
        paired_control_run_id=str(retrain_paired_control_run_id or ""),
        paired_control_role=str(resolved_paired_control_role or ""),
        effective_feature_scope_spec=dict(effective_feature_scope_spec or {}),
        retrain_exclude_feature_groups=list(retrain_exclude_feature_groups or []),
        retrain_exclude_features=list(retrain_exclude_features or []),
    )
    experiment_accounting = _build_experiment_accounting(
        resolved_label_domain=dict(resolved_label_domain or {}),
        retrain_exclude_feature_groups=list(retrain_exclude_feature_groups or []),
        retrain_exclude_features=list(retrain_exclude_features or []),
        merged_feature_scope_spec=dict(merged_feature_scope_spec or {}),
        effective_feature_scope_spec=dict(effective_feature_scope_spec or {}),
    )
    quality_evidence_paths = _resolve_report_quality_evidence_paths(
        refresh_result=refresh_result,
        retrain_result=retrain_result,
    )
    effective_quality_payload = _safe_read_json(Path(str(quality_evidence_paths.get("stock_selection_quality_frozen_snapshot_path") or "").strip()))
    if not isinstance(effective_quality_payload, dict):
        effective_quality_payload = quality_payload if isinstance(quality_payload, dict) else {}
    acceptance_protocol = _build_selector_acceptance_protocol()
    acceptance_summary = _build_selector_acceptance_summary(
        quality_payload=effective_quality_payload,
        profitability_gate=profitability_gate,
    )

    report = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "generated_at": _utc_now_iso(),
        "facts_only": not bool(run_retrain or auto_adopt),
        "status": str(intervention_summary.get("status") or "unknown"),
        "inputs": {
            "runtime_dir": runtime_dir.as_posix(),
            "model_dir": model_dir.as_posix(),
            "as_of_date": str(as_of_date),
            "trader_types": list(trader_types),
            "quality_path": paths["quality"].as_posix(),
            "weekly_rollup_path": paths["weekly_rollup"].as_posix(),
            "factor_governance_path": paths["factor_governance"].as_posix(),
            "promotion_evidence_path": paths["promotion_evidence"].as_posix(),
            "manifest_path": manifest_path.as_posix() if isinstance(manifest_path, Path) else "",
            "retrain_exclude_feature_groups": list(retrain_exclude_feature_groups or []),
            "retrain_exclude_features": list(retrain_exclude_features or []),
            "retrain_feature_scope_spec_by_trader": dict(merged_feature_scope_spec or {}),
            "retrain_effective_feature_scope_spec_by_trader": dict(effective_feature_scope_spec or {}),
            "retrain_label_spec_overrides_by_trader": dict(resolved_label_domain.get("label_spec_overrides_by_trader") or {}),
            "retrain_shared_label_domain_experiment": str(resolved_label_domain.get("experiment_code") or ""),
            "retrain_shared_label_domain_experiment_note": str(resolved_label_domain.get("experiment_note") or ""),
            "retrain_sample_time_decay_half_life_days": (
                int(resolved_label_domain.get("sample_time_decay_half_life_days"))
                if resolved_label_domain.get("sample_time_decay_half_life_days") is not None
                else None
            ),
            "retrain_paired_control_run_id": str(retrain_paired_control_run_id or ""),
            "retrain_paired_control_role": str(resolved_paired_control_role or ""),
            "retrain_new_feature_coverage_gate_mode": str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
            "paired_control_history_keep_runs": int(paired_control_history_keep_runs),
        },
        "decision": decision,
        "reference_classification": reference_classification,
        "experiment_accounting": experiment_accounting,
        "paired_control_plan": paired_control_plan,
        "acceptance_protocol": acceptance_protocol,
        "acceptance_summary": acceptance_summary,
        **quality_evidence_paths,
        "profitability_gate": profitability_gate,
        "weekly_rollup_status": str((weekly_rollup_payload or {}).get("status") or "missing"),
        "factor_governance_status": str((factor_governance_payload or {}).get("status") or "missing"),
        "weak_traders": weak_traders,
        "global_group_candidates": global_group_candidates,
        "training_group_candidates": training_group_candidates,
        "group_candidates": group_candidates,
        "intervention_summary": intervention_summary,
        "refresh_training_manifest_snapshot_result": refresh_result,
        "retrain_result": retrain_result,
        "adopt_result": adopt_result,
    }

    if bool(write):
        _safe_write_json(paths["repair_last"], report)
        hist_name = f"{str(as_of_date or 'unknown')}__{run_id}.json"
        _safe_write_json(paths["repair_history"] / hist_name, report)
        report["paired_control_retention"] = _prune_paired_control_history(
            runtime_dir=runtime_dir,
            repair_history_dir=paths["repair_history"],
            current_report=report,
            keep_run_count=int(paired_control_history_keep_runs),
        )
        _safe_write_json(paths["repair_last"], report)
        _safe_write_json(paths["repair_history"] / hist_name, report)
        report["recent_success_index"] = _update_recent_success_index(
            repair_history_dir=paths["repair_history"],
            output_path=paths["recent_success_index"],
            keep_count=3,
        )
        _safe_write_json(paths["repair_last"], report)
        _safe_write_json(paths["repair_history"] / hist_name, report)
    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行选股质量修复编排入口。")
    parser.add_argument("--runtime-dir", default="", help="可选：runtime_data 根目录")
    parser.add_argument("--model-dir", default="", help="可选：models 根目录")
    parser.add_argument("--as-of-date", default="", help="可选：重训日期（YYYY-MM-DD）")
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer", help="逗号分隔 trader 列表")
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
        retrain_label_spec_overrides_by_trader=_load_json_text_or_path(args.retrain_label_spec_overrides_by_trader_json),
        retrain_shared_label_domain_experiment=str(args.retrain_shared_label_domain_experiment or ""),
        retrain_sample_time_decay_half_life_days=(
            int(args.retrain_sample_time_decay_half_life_days)
            if int(args.retrain_sample_time_decay_half_life_days or 0) > 0
            else None
        ),
        retrain_paired_control_run_id=str(args.retrain_paired_control_run_id or ""),
        retrain_paired_control_role=str(args.retrain_paired_control_role or ""),
        retrain_new_feature_coverage_gate_mode=str(args.retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        paired_control_history_keep_runs=int(args.paired_control_history_keep_runs or DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
