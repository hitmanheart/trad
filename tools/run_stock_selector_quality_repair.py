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
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)

SCHEMA_VERSION = "stock_selector_quality_repair_v1"
FACTOR_MATRIX_SCHEMA_VERSION = "stock_selector_factor_matrix_v1"
DEFAULT_TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS = 6
SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD = 0.002
SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD = 0.001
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


def _build_feature_scope_experiment_preset(
    *,
    paired_control_role: str,
    trader_type: str,
    scope_id: str,
    excluded_features: list[str],
    fit_reason: str,
    expected_money_improvement: str,
    risk_guardrail: str,
    scope_evidence_run_ids: list[str],
    scope_decision_note: str,
    experiment_note: str,
) -> dict[str, Any]:
    return {
        "paired_control_role": paired_control_role,
        "feature_scope_spec_by_trader": {
            "by_trader": {
                str(trader_type): {
                    "scope_id": str(scope_id),
                    "excluded_features": list(excluded_features),
                    "fit_reason": str(fit_reason),
                    "expected_money_improvement": str(expected_money_improvement),
                    "risk_guardrail": str(risk_guardrail),
                }
            },
            "scope_evidence_run_ids": [str(item) for item in list(scope_evidence_run_ids)],
            "scope_decision_note": str(scope_decision_note),
        },
        "experiment_note": str(experiment_note),
    }


def _build_shared_label_domain_experiment_preset(
    *,
    paired_control_role: str,
    shared_overrides: dict[str, Any] | None,
    sample_time_decay_half_life_days: int,
    experiment_note: str,
) -> dict[str, Any]:
    normalized_overrides = dict(shared_overrides or {})
    return {
        "paired_control_role": str(paired_control_role),
        "label_spec_overrides_by_trader": {
            str(trader_type): dict(normalized_overrides) for trader_type in DEFAULT_TRADERS
        }
        if normalized_overrides
        else {},
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "experiment_note": str(experiment_note),
    }


def _build_trader_label_domain_experiment_preset(
    *,
    paired_control_role: str,
    trader_type: str,
    trader_overrides: dict[str, Any],
    sample_time_decay_half_life_days: int,
    experiment_note: str,
    allow_experimental_research_label_families: bool = False,
    evidence_strength: str = "",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "paired_control_role": str(paired_control_role),
        "label_spec_overrides_by_trader": {
            str(trader_type): dict(trader_overrides),
        },
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "experiment_note": str(experiment_note),
    }
    if allow_experimental_research_label_families:
        payload["allow_experimental_research_label_families"] = True
    if str(evidence_strength or "").strip():
        payload["evidence_strength"] = str(evidence_strength)
    return payload


FEATURE_SCOPE_EXPERIMENT_PRESETS: dict[str, dict[str, Any]] = {
    "fscope_s": _build_feature_scope_experiment_preset(
        paired_control_role="stable_only_delta",
        trader_type="stable",
        scope_id="stable_minus_crash_tail_v2",
        excluded_features=["crash_tail_ratio_20d"],
        fit_reason="stable 更想赚回撤更小、持有更稳的钱；已有单因子与正式配对证据都提示 crash_tail_ratio_20d 更像拖累 stable 的尾部下跌暴露。",
        expected_money_improvement="优先改善 stable 的 20d/60d top10 avg_return 与 mean_cand_minus_eq_ret，减少中长周期被尾部下跌型题目拖累。",
        risk_guardrail="不能把 stable 变成只会错过弹性票；如果只是排序端变好而 20d/60d 真钱没改善，禁止 adopt。",
        scope_evidence_run_ids=[
            "selector_quality_repair__moe_train_20260413_225238",
            "selector_quality_repair__moe_train_20260414_001206",
        ],
        scope_decision_note="FScope-S: stable 继续验证最小减尾部暴露；其余 trader 保持 shared baseline，回答 crash_tail 是否只对 stable 拖后腿。",
        experiment_note="FScope-S: stable_only_delta",
    ),
    "fscope_t": _build_feature_scope_experiment_preset(
        paired_control_role="trend_only_delta",
        trader_type="trend",
        scope_id="trend_minus_legacy_noise_keep_core_v1",
        excluded_features=[
            "gap_up_freq_20d",
            "long_upper_shadow_freq_20d",
            "long_lower_shadow_freq_20d",
            "turnover_spike_freq_20d",
            "return_skew_20d",
        ],
        fit_reason="trend 需要保留 amplitude_mean_20d、limit_up_like_freq_60d、trend_persistence_10d 这类趋势骨架因子，同时尽量少受短期跳空、长影线、换手尖峰、偏度噪声误导。",
        expected_money_improvement="优先改善 trend 的 20d/60d top10 avg_return，并减少假突破、追到噪声行情后回吐的情况。",
        risk_guardrail="不能误删趋势骨架因子；若 20d/60d 真钱结果没有改善，就把这轮只记为反证，不 adopt。",
        scope_evidence_run_ids=[
            "selector_quality_repair__moe_train_20260413_141729",
            "selector_quality_repair__moe_train_20260413_204716",
            "selector_quality_repair__moe_train_20260413_194043",
        ],
        scope_decision_note="FScope-T: trend 不再走 minus_crash_tail 旧方向，改为只去掉 5 个历史高噪声旧股性因子，保留趋势帮助因子，回答 trend 是否更适合 cleaner input。",
        experiment_note="FScope-T: trend_only_delta",
    ),
    "fscope_o": _build_feature_scope_experiment_preset(
        paired_control_role="opportunistic_only_delta",
        trader_type="opportunistic",
        scope_id="opportunistic_minus_amplitude_watch_v1",
        excluded_features=["amplitude_mean_20d"],
        fit_reason="opportunistic 更想做高确定性机会，不想被过强弹性和纯波动吸走注意力；已有证据显示 amplitude_mean_20d 对它更像可降权观察候选。",
        expected_money_improvement="优先改善 opportunistic 的 20d top10 avg_return 与 mean_cand_minus_eq_ret，同时观察 60d 是否至少不变差太多。",
        risk_guardrail="不能顺手把 limit_up_like_freq_60d 或 crash_tail_ratio_20d 一起删掉；若 60d 真钱明显更差，禁止 adopt。",
        scope_evidence_run_ids=["selector_quality_repair__moe_train_20260413_212922"],
        scope_decision_note="FScope-O: opportunistic 先做最小排除 amplitude 观察，回答减少纯波动暴露后，机会型题库是否更像高把握机会而不是高噪声弹性。",
        experiment_note="FScope-O: opportunistic_only_delta",
    ),
    "fscope_e": _build_feature_scope_experiment_preset(
        paired_control_role="explorer_only_delta",
        trader_type="explorer",
        scope_id="explorer_minus_amplitude_watch_v1",
        excluded_features=["amplitude_mean_20d"],
        fit_reason="explorer 当前正式定位是修复探索型，不是纯探索宽撒网；减少 amplitude_mean_20d 暴露，是在验证它是否能更少追逐纯波动、更多聚焦结构修复确认。",
        expected_money_improvement="优先改善 explorer 的 20d/60d top10 avg_return，并减少假修复、追涨后回落的题目占比。",
        risk_guardrail="不能把 explorer 带成纯趋势追涨腿，也不能误删 limit_up_like_freq_60d / crash_tail_ratio_20d 这类可能仍有修复识别价值的因子。",
        scope_evidence_run_ids=["selector_quality_repair__moe_train_20260413_212922"],
        scope_decision_note="FScope-E: explorer 先做最小排除 amplitude 观察，回答修复探索型 trader 是否需要更少纯弹性、更多修复确认。",
        experiment_note="FScope-E: explorer_only_delta",
    ),
}
_TRADER_FEATURE_SCOPE_PRIORITY_PRESETS: dict[str, str] = {
    "stable": "fscope_s",
    "trend": "fscope_t",
    "opportunistic": "fscope_o",
    "explorer": "fscope_e",
}
SHARED_LABEL_DOMAIN_EXPERIMENT_PRESETS: dict[str, dict[str, Any]] = {
    "l1_raw_return_all": _build_shared_label_domain_experiment_preset(
        paired_control_role="shared_label_raw_return_delta",
        shared_overrides={"label_family": "raw_return_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note="L1: shared baseline label family -> raw_return_v1",
    ),
    "l2_industry_neutral_off_all": _build_shared_label_domain_experiment_preset(
        paired_control_role="shared_industry_neutral_off_delta",
        shared_overrides={"industry_neutral_label": False},
        sample_time_decay_half_life_days=84,
        experiment_note="L2: shared baseline industry_neutral_label -> false",
    ),
    "l3_time_decay_half_life_42": _build_shared_label_domain_experiment_preset(
        paired_control_role="shared_time_decay_half_life_42_delta",
        shared_overrides=None,
        sample_time_decay_half_life_days=42,
        experiment_note="L3: shared baseline sample_time_decay_half_life_days -> 42",
    ),
    "l4_raw_return_plus_no_industry_neutral": _build_shared_label_domain_experiment_preset(
        paired_control_role="shared_raw_return_no_industry_neutral_delta",
        shared_overrides={
            "label_family": "raw_return_v1",
            "industry_neutral_label": False,
        },
        sample_time_decay_half_life_days=84,
        experiment_note="L4: shared baseline raw_return_v1 + industry_neutral_label false",
    ),
}
TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS: dict[str, dict[str, Any]] = {
    "label_o_tail_guard_007": _build_trader_label_domain_experiment_preset(
        paired_control_role="opportunistic_label_only_delta",
        trader_type="opportunistic",
        trader_overrides={
            "label_family": "asymmetric_offense_v2",
            "tail_risk_threshold": 0.07,
        },
        sample_time_decay_half_life_days=84,
        experiment_note="Label-O: opportunistic 保留股性弹性输入，但把尾部风险老师阈值从默认 0.10 收紧到 0.07，验证机会型是否少学高波动假机会。",
    ),
    "label_e_repair_tail_guard_008": _build_trader_label_domain_experiment_preset(
        paired_control_role="explorer_label_only_delta",
        trader_type="explorer",
        trader_overrides={
            "label_family": "structural_repair_v1",
            "tail_risk_threshold": 0.08,
        },
        sample_time_decay_half_life_days=84,
        experiment_note="Label-E: explorer 保留修复探索所需股性输入，但把尾部风险老师阈值从默认 0.12 收紧到 0.08，验证是否少学假修复和飞刀票。",
    ),
    "selector_explorer_repair_confirmation_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="explorer_label_only_delta",
        trader_type="explorer",
        trader_overrides={
            "label_family": "structural_repair_v1",
            "label_epsilon": 0.008,
            "tail_risk_threshold": 0.10,
        },
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-E: explorer 保留 structural_repair_v1，但把尾部阈值设为 0.10、"
            "label_epsilon 设为 0.008，验证修复确认是否比旧 0.08 过度收紧路线更少追飞刀且不丢掉可修复弹性。"
        ),
    ),
    "selector_explorer_repair_horizon_confirmation_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="explorer_label_only_delta",
        trader_type="explorer",
        trader_overrides={"label_family": "explorer_repair_horizon_confirmation_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-E2: explorer 改用 repair_horizon_confirmation 多周期标签，"
            "弱化纯 5d 弹一下的修复假象，要求 10d/20d/60d 更连续的修复跟随，"
            "并对 20d/60d 深回撤与终点失败修复做更强约束。"
        ),
    ),
    "selector_opportunistic_executable_quality_breakout_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="opportunistic_label_only_delta",
        trader_type="opportunistic",
        trader_overrides={
            "label_family": "asymmetric_offense_v2",
            "label_epsilon": 0.007,
            "tail_risk_threshold": 0.09,
        },
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-O: opportunistic 保留 asymmetric_offense_v2，但把尾部阈值设为 0.09、"
            "label_epsilon 设为 0.007，验证机会型候选是否更偏可执行高把握突破，而不是旧 0.07 路线压掉有效弹性。"
        ),
    ),
    "selector_opportunistic_front_row_drawdown_guard_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="opportunistic_label_only_delta",
        trader_type="opportunistic",
        trader_overrides={
            "label_family": "front_row_drawdown_guard_v1",
            "label_epsilon": 0.007,
            "tail_risk_threshold": 0.08,
        },
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-O2: opportunistic 改用 front_row_drawdown_guard_v1，"
            "保留机会型弹性，但更重惩罚前排深回撤、终点大亏和大涨后回吐，"
            "验证是否能避免上一轮把 20d/60d 更差股票推到 top10。"
        ),
    ),
    "selector_opportunistic_style_horizon_weighting_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="opportunistic_label_only_delta",
        trader_type="opportunistic",
        trader_overrides={"label_family": "opportunistic_style_horizon_weighting_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-O3: opportunistic 改用 style_horizon_weighting 多周期标签，"
            "把 5d/10d/20d/60d 风格权重收益、20d/60d 回撤惩罚和终点大亏约束接进正式 preset；"
            "已有 research-only paired control 强正向证据，可作为生产候选证据，但仍需人工显式 adopt。"
        ),
    ),
    "selector_stable_compounding_consistency_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_compounding_consistency_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S1: stable 改用 compounding_consistency 多周期标签，"
            "把 20d/60d 持续正收益、较浅回撤、终点不大亏与路径平滑度接进正式 preset；"
            "当前只完成 formal preset 设计稿，后续仍需 paired control 验证是否真的更贴近 stable 复利腿。"
        ),
    ),
    "selector_stable_compounding_quality_floor_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_compounding_quality_floor_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S2: stable 改用 compounding_quality_floor 多周期标签，"
            "先守住 20d/60d 中长复利收益地板，再用较浅回撤与路径平滑度加分；"
            "目标是避免把低波动但赚钱偏弱的票误推到 stable 前排。"
        ),
    ),
}
RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS: dict[str, dict[str, Any]] = {
    "selector_opportunistic_style_horizon_weighting_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="opportunistic_label_only_delta",
        trader_type="opportunistic",
        trader_overrides={"label_family": "opportunistic_style_horizon_weighting_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Research-Only Selector-Hyp-O3: opportunistic 改用 style_horizon_weighting 多周期标签，"
            "把 5d/10d/20d/60d 风格权重收益、20d/60d 回撤惩罚和终点大亏约束接进研究态 paired control；"
            "当前只允许研究，不允许正式 adopt 或 registry 变更。"
        ),
        allow_experimental_research_label_families=True,
        evidence_strength="research_only",
    ),
}
_TRADER_LABEL_DOMAIN_PRIORITY_PRESETS: dict[str, str] = {
    "stable": "selector_stable_compounding_quality_floor_v1",
    "opportunistic": "selector_opportunistic_style_horizon_weighting_v1",
    "explorer": "selector_explorer_repair_horizon_confirmation_v1",
}
_TRADER_RESEARCH_LABEL_DOMAIN_PRIORITY_PRESETS: dict[str, str] = {
    "opportunistic": "selector_opportunistic_style_horizon_weighting_v1",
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


def _normalize_feature_scope_spec_by_trader(payload: dict[str, Any] | None) -> dict[str, Any]:
    raw = dict(payload or {})
    by_trader = raw.get("by_trader") if isinstance(raw.get("by_trader"), dict) else {}
    normalized_by_trader: dict[str, dict[str, Any]] = {}
    for trader_type, node in dict(by_trader).items():
        trader_key = str(trader_type or "").strip().lower()
        if not trader_key:
            continue
        normalized_node = _normalize_scope_node(node if isinstance(node, dict) else {})
        if normalized_node:
            normalized_by_trader[trader_key] = normalized_node
    out: dict[str, Any] = {}
    if normalized_by_trader:
        out["by_trader"] = normalized_by_trader
    scope_evidence_run_ids = _normalize_scope_items(raw.get("scope_evidence_run_ids"))
    if scope_evidence_run_ids:
        out["scope_evidence_run_ids"] = scope_evidence_run_ids
    scope_decision_note = str(raw.get("scope_decision_note") or "").strip()
    if scope_decision_note:
        out["scope_decision_note"] = scope_decision_note
    paired_control_run_id = str(raw.get("paired_control_run_id") or "").strip()
    if paired_control_run_id:
        out["paired_control_run_id"] = paired_control_run_id
    paired_control_role = str(raw.get("paired_control_role") or "").strip()
    if paired_control_role:
        out["paired_control_role"] = paired_control_role
    return out


def _merge_feature_scope_specs(
    base: dict[str, Any] | None,
    overlay: dict[str, Any] | None,
) -> dict[str, Any]:
    base_norm = _normalize_feature_scope_spec_by_trader(base)
    overlay_norm = _normalize_feature_scope_spec_by_trader(overlay)
    merged_by_trader: dict[str, dict[str, Any]] = {
        str(trader_type): dict(node)
        for trader_type, node in dict(base_norm.get("by_trader") or {}).items()
        if isinstance(node, dict)
    }
    for trader_type, node in dict(overlay_norm.get("by_trader") or {}).items():
        merged_node = dict(merged_by_trader.get(str(trader_type)) or {})
        merged_node.update(dict(node or {}))
        merged_by_trader[str(trader_type)] = merged_node
    merged_scope_evidence_run_ids = _normalize_scope_items(
        list(base_norm.get("scope_evidence_run_ids") or []) + list(overlay_norm.get("scope_evidence_run_ids") or [])
    )
    out: dict[str, Any] = {}
    if merged_by_trader:
        out["by_trader"] = merged_by_trader
    if merged_scope_evidence_run_ids:
        out["scope_evidence_run_ids"] = merged_scope_evidence_run_ids
    scope_decision_note = str(overlay_norm.get("scope_decision_note") or base_norm.get("scope_decision_note") or "").strip()
    if scope_decision_note:
        out["scope_decision_note"] = scope_decision_note
    paired_control_run_id = str(overlay_norm.get("paired_control_run_id") or base_norm.get("paired_control_run_id") or "").strip()
    if paired_control_run_id:
        out["paired_control_run_id"] = paired_control_run_id
    paired_control_role = str(overlay_norm.get("paired_control_role") or base_norm.get("paired_control_role") or "").strip()
    if paired_control_role:
        out["paired_control_role"] = paired_control_role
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
            "experiment_kind": "",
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
        "experiment_kind": "shared_label_domain",
        "label_spec_overrides_by_trader": merged_overrides,
        "sample_time_decay_half_life_days": (
            manual_half_life
            if manual_half_life is not None
            else int(preset.get("sample_time_decay_half_life_days") or 0) or None
        ),
        "paired_control_role": str(manual_paired_control_role or preset.get("paired_control_role") or "").strip(),
        "experiment_note": str(preset.get("experiment_note") or "").strip(),
    }


def _resolve_trader_label_domain_experiment(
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
            "experiment_kind": "",
            "label_spec_overrides_by_trader": manual_overrides,
            "sample_time_decay_half_life_days": manual_half_life,
            "paired_control_role": str(manual_paired_control_role or "").strip(),
            "experiment_note": "",
        }
    preset = dict(TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(code) or {})
    if not preset:
        raise ValueError(f"unsupported_trader_label_domain_experiment:{code}")
    preset_overrides = _normalize_label_spec_overrides_by_trader(preset.get("label_spec_overrides_by_trader"))
    filtered_preset_overrides = {
        str(trader_type): dict(preset_overrides.get(str(trader_type), {}))
        for trader_type in normalized_traders
        if dict(preset_overrides.get(str(trader_type), {}))
    }
    if not filtered_preset_overrides:
        raise ValueError(f"trader_label_domain_experiment_target_not_in_trader_types:{code}")
    merged_overrides = _merge_label_spec_overrides(filtered_preset_overrides, manual_overrides)
    return {
        "experiment_code": code,
        "experiment_kind": "per_trader_label_domain",
        "label_spec_overrides_by_trader": merged_overrides,
        "sample_time_decay_half_life_days": (
            manual_half_life
            if manual_half_life is not None
            else int(preset.get("sample_time_decay_half_life_days") or 0) or None
        ),
        "paired_control_role": str(manual_paired_control_role or preset.get("paired_control_role") or "").strip(),
        "experiment_note": str(preset.get("experiment_note") or "").strip(),
    }


def _resolve_research_trader_label_domain_experiment(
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
            "experiment_kind": "",
            "label_spec_overrides_by_trader": manual_overrides,
            "sample_time_decay_half_life_days": manual_half_life,
            "paired_control_role": str(manual_paired_control_role or "").strip(),
            "allow_experimental_research_label_families": False,
            "evidence_strength": "",
            "experiment_note": "",
        }
    preset = dict(RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(code) or {})
    if not preset:
        raise ValueError(f"unsupported_research_trader_label_domain_experiment:{code}")
    preset_overrides = _normalize_label_spec_overrides_by_trader(preset.get("label_spec_overrides_by_trader"))
    filtered_preset_overrides = {
        str(trader_type): dict(preset_overrides.get(str(trader_type), {}))
        for trader_type in normalized_traders
        if dict(preset_overrides.get(str(trader_type), {}))
    }
    if not filtered_preset_overrides:
        raise ValueError(f"research_trader_label_domain_experiment_target_not_in_trader_types:{code}")
    merged_overrides = _merge_label_spec_overrides(filtered_preset_overrides, manual_overrides)
    return {
        "experiment_code": code,
        "experiment_kind": "research_only_trader_label_domain",
        "label_spec_overrides_by_trader": merged_overrides,
        "sample_time_decay_half_life_days": (
            manual_half_life
            if manual_half_life is not None
            else int(preset.get("sample_time_decay_half_life_days") or 0) or None
        ),
        "paired_control_role": str(manual_paired_control_role or preset.get("paired_control_role") or "").strip(),
        "allow_experimental_research_label_families": bool(
            preset.get("allow_experimental_research_label_families", False)
        ),
        "evidence_strength": str(preset.get("evidence_strength") or "research_only"),
        "experiment_note": str(preset.get("experiment_note") or "").strip(),
    }


def _resolve_feature_scope_experiment(
    *,
    experiment_code: str,
    trader_types: list[str],
    manual_feature_scope_spec_by_trader: dict[str, Any] | None,
    manual_paired_control_role: str,
) -> dict[str, Any]:
    code = str(experiment_code or "").strip().lower()
    normalized_traders = _normalize_trader_types(trader_types)
    manual_spec = _normalize_feature_scope_spec_by_trader(manual_feature_scope_spec_by_trader)
    if not code:
        return {
            "experiment_code": "",
            "feature_scope_spec_by_trader": manual_spec,
            "paired_control_role": str(manual_paired_control_role or "").strip(),
            "experiment_note": "",
        }
    preset = dict(FEATURE_SCOPE_EXPERIMENT_PRESETS.get(code) or {})
    if not preset:
        raise ValueError(f"unsupported_feature_scope_experiment:{code}")
    preset_spec = _normalize_feature_scope_spec_by_trader(preset.get("feature_scope_spec_by_trader"))
    filtered_preset_by_trader = {
        str(trader_type): dict((preset_spec.get("by_trader") or {}).get(str(trader_type)) or {})
        for trader_type in normalized_traders
        if dict((preset_spec.get("by_trader") or {}).get(str(trader_type)) or {})
    }
    filtered_preset_spec = {
        "by_trader": filtered_preset_by_trader,
        "scope_evidence_run_ids": list(preset_spec.get("scope_evidence_run_ids") or []),
        "scope_decision_note": str(preset_spec.get("scope_decision_note") or "").strip(),
    }
    merged_spec = _merge_feature_scope_specs(filtered_preset_spec, manual_spec)
    return {
        "experiment_code": code,
        "feature_scope_spec_by_trader": merged_spec,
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
    label_domain_experiment_kind: str = "",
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
    if run_id and role in supported_roles and str(label_domain_experiment_kind or "") == "research_only_trader_label_domain":
        return {
            "reference_kind": "paired_control_research_only_reference",
            "can_support_formal_adopt": False,
            "reason": "研究态公平配对已显式留痕，但当前只能支持研究结论，不能直接进入正式 adopt。",
        }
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
    resolved_feature_scope_experiment: dict[str, Any],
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

    has_label_domain_delta = bool(label_experiment_code or label_overrides or sample_half_life is not None)
    has_factor_domain_delta = bool(feature_groups or feature_names or effective_scope_delta_traders)
    if has_label_domain_delta and has_factor_domain_delta:
        experiment_domain = "mixed_domain"
        accounting_note = "本轮同时改了老师信号与因子输入，结论只能看方向，不应用来单点归因。"
    elif has_label_domain_delta:
        experiment_domain = "label_domain"
        accounting_note = (
            "本轮主要在改老师信号定义，适合回答标签是否把真钱收益教偏。"
            if label_experiment_kind != "research_only_trader_label_domain"
            else "本轮主要在改研究态老师信号定义，只能回答下一标签假设是否值得继续，不得直接当正式 adopt 依据。"
        )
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
        "label_domain_experiment": label_experiment_code,
        "label_domain_experiment_kind": label_experiment_kind,
        "shared_label_domain_experiment": label_experiment_code if label_experiment_kind == "shared_label_domain" else "",
        "trader_label_domain_experiment": label_experiment_code if label_experiment_kind == "per_trader_label_domain" else "",
        "research_only_label_domain_experiment": (
            label_experiment_code if label_experiment_kind == "research_only_trader_label_domain" else ""
        ),
        "evidence_strength": "research_only" if label_experiment_kind == "research_only_trader_label_domain" else "",
        "feature_scope_experiment": feature_scope_experiment_code,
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
                    
                        _normalize_scope_node(raw_by_trader.get(str(trader_type), {})).get("scope_id")
                        or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                    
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
                
                    _normalize_scope_node(effective_by_trader.get(str(trader_type), {})).get("scope_id")
                    or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                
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
        "excluded_feature_groups": list((experiment_accounting.get("feature_delta_summary") or {}).get("excluded_feature_groups") or []),
        "excluded_features": list((experiment_accounting.get("feature_delta_summary") or {}).get("excluded_features") or []),
        "effective_scope_delta_traders": list(
            (experiment_accounting.get("feature_delta_summary") or {}).get("effective_scope_delta_traders") or []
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
    has_fallback_label_preset: bool,
) -> str:
    if recommendation_status == "positive_ready_for_production_candidate":
        return "manual_adopt_positive_manifest_to_production"
    if recommendation_status == "positive_observe_until_formal_preset_exists":
        return "observe_positive_until_formal_preset_exists"
    if recommendation_status == "pending_review_positive_needs_adopt_review":
        return "adopt_review_before_registry_write"
    if recommendation_status == "pending_review_negative_do_not_adopt":
        return (
            "do_not_adopt_same_preset_run_fallback_label_domain_experiment"
            if has_fallback_label_preset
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
    fallback_label_preset_code: str,
    fallback_label_preset: dict[str, Any],
    fallback_label_run_id: str,
    fallback_label_command: str,
    research_label_preset_code: str,
    research_label_preset: dict[str, Any],
    research_label_run_id: str,
    research_label_command: str,
    production_candidate_pending: list[dict[str, Any]],
) -> dict[str, Any]:
    negative_scope_status = recommendation_status == "pending_review_negative_do_not_adopt"
    production_candidate_ready = recommendation_status == "positive_ready_for_production_candidate"
    first_production_candidate = production_candidate_pending[0] if production_candidate_pending else {}
    return {
        "fallback_label_domain_experiment": fallback_label_preset_code if negative_scope_status else "",
        "fallback_label_paired_control_role": (
            str(fallback_label_preset.get("paired_control_role") or "") if negative_scope_status else ""
        ),
        "fallback_label_experiment_note": (
            str(fallback_label_preset.get("experiment_note") or "") if negative_scope_status else ""
        ),
        "fallback_label_suggested_paired_control_run_id": (
            fallback_label_run_id if negative_scope_status else ""
        ),
        "fallback_label_suggested_command": fallback_label_command if negative_scope_status else "",
        "research_label_domain_experiment": research_label_preset_code if negative_scope_status else "",
        "research_label_paired_control_role": (
            str(research_label_preset.get("paired_control_role") or "") if negative_scope_status else ""
        ),
        "research_label_evidence_strength": (
            str(research_label_preset.get("evidence_strength") or "") if negative_scope_status else ""
        ),
        "research_label_experiment_note": (
            str(research_label_preset.get("experiment_note") or "") if negative_scope_status else ""
        ),
        "research_label_suggested_paired_control_run_id": (
            research_label_run_id if negative_scope_status else ""
        ),
        "research_label_suggested_command": research_label_command if negative_scope_status else "",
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
    has_fallback_label_preset: bool,
) -> dict[str, Any]:
    pending_review_run_ids = [
        str(item.get("run_id") or "")
        for item in matching_review_records
        if str(item.get("run_id") or "").strip()
    ]
    history_run_ids = [
        str(item.get("run_id") or "")
        for item in matching_history[:3]
        if str(item.get("run_id") or "").strip()
    ]
    old_scope_evidence_reason = (
        "旧 feature-scope pending 记录缺少可复核 baseline/final_score/quality delta，不能继续作为 adopt 或 rerun 决策依据"
        if old_scope_evidence_status == "old_pending_evidence_insufficient"
        else ""
    )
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
        "pending_review_run_ids": pending_review_run_ids,
        "old_scope_evidence_status": old_scope_evidence_status,
        "old_scope_evidence_reason": old_scope_evidence_reason,
        "history_run_ids": history_run_ids,
        "paired_target_delta_summaries": paired_delta_summaries,
        "suggested_paired_control_run_id": suggested_run_id,
        "suggested_command": suggested_command if recommendation_status == "ready_to_run" else "",
        **followup_fields,
        "next_action": _resolve_priority_repair_next_action(
            recommendation_status=recommendation_status,
            has_fallback_label_preset=has_fallback_label_preset,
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
        or str(recommendation.get("fallback_label_suggested_command") or "").strip()
        or recommendation.get("recommendation_status") == "positive_ready_for_production_candidate"
    )


def _resolve_priority_repair_plan_status(recommendations: list[dict[str, Any]]) -> str:
    if not recommendations:
        return "missing"
    return "ready" if any(_priority_repair_recommendation_is_actionable(item) for item in recommendations) else "tracked"


def _build_priority_repair_summary_line(recommendations: list[dict[str, Any]]) -> str:
    summary_groups = _collect_priority_repair_summary_groups(recommendations)
    summary_parts: list[str] = []

    _append_priority_repair_summary_part(
        summary_parts,
        label="建议先跑",
        rows=summary_groups["ready"],
    )
    if summary_groups["redesign"]:
        _append_priority_repair_summary_part(
            summary_parts,
            label="旧方案为负需新设计",
            rows=summary_groups["redesign"],
        )
        label_ready = [
            item
            for item in summary_groups["redesign"]
            if str(item.get("fallback_label_domain_experiment") or "").strip()
        ]
        _append_priority_repair_summary_part(
            summary_parts,
            label="标签新方案可跑",
            rows=label_ready,
        )
        research_ready = [
            item
            for item in summary_groups["redesign"]
            if str(item.get("research_label_domain_experiment") or "").strip()
        ]
        _append_priority_repair_summary_part(
            summary_parts,
            label="研究标签新方案可跑",
            rows=research_ready,
        )
    _append_priority_repair_summary_part(
        summary_parts,
        label="正向待adopt复核",
        rows=summary_groups["positive_review"],
    )
    _append_priority_repair_summary_part(
        summary_parts,
        label="正向可进生产候选",
        rows=summary_groups["production_candidate"],
    )
    _append_priority_repair_summary_part(
        summary_parts,
        label="弱证据观察",
        rows=summary_groups["weak_observe"],
    )
    if summary_groups["insufficient"]:
        _append_priority_repair_summary_part(
            summary_parts,
            label="旧证据不足",
            rows=summary_groups["insufficient"],
        )
    elif summary_groups["old_scope_insufficient"]:
        _append_priority_repair_summary_part(
            summary_parts,
            label="旧scope证据不足",
            rows=summary_groups["old_scope_insufficient"],
        )
    _append_priority_repair_summary_part(
        summary_parts,
        label="待复核",
        rows=summary_groups["pending_review"],
    )
    _append_priority_repair_summary_part(
        summary_parts,
        label="已进生产",
        rows=summary_groups["active"],
    )
    return "；".join(summary_parts) if summary_parts else "缺少 rootcause priority 或 factor matrix，暂时无法生成正式下一轮修复计划。"


def _build_priority_repair_plan(
    *,
    runtime_dir: Path,
    as_of_date: str,
    rootcause_payload: dict[str, Any] | None,
    factor_matrix_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    def _record_quality_payload(record: dict[str, Any]) -> dict[str, Any]:
        raw_path = str(record.get("stock_selection_quality_history_path") or "").strip()
        resolved = _resolve_existing_report_path(runtime_dir=runtime_dir, raw_path=raw_path)
        return _safe_read_json(resolved) if isinstance(resolved, Path) else {}

    def _weighted_top10_from_quality(payload: dict[str, Any], trader_type: str) -> dict[str, Any]:
        trader_payload = (
            (payload.get("by_trader") or {}).get(trader_type)
            if isinstance(payload.get("by_trader"), dict)
            else {}
        )
        topk = trader_payload.get("topk_quality_by_horizon") if isinstance(trader_payload, dict) and isinstance(trader_payload.get("topk_quality_by_horizon"), dict) else {}
        values: dict[str, float] = {}
        for horizon in ("5d", "10d", "20d", "60d"):
            node = topk.get(horizon) if isinstance(topk.get(horizon), dict) else {}
            value = _safe_float_or_none(node.get("avg_return"))
            if value is not None:
                values[horizon] = float(value)
        return {
            "weighted_top10_avg_return": _weighted_metric_from_map(
                values,
                dict(_TRADER_WINDOW_WEIGHTS.get(trader_type) or _TRADER_WINDOW_WEIGHTS["stable"]),
            ),
            "top10_avg_return_by_horizon": values,
        }

    def _paired_target_delta_summary(
        *,
        candidate_record: dict[str, Any],
        trader_type: str,
        experiment_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        def _extract_trader_final_score(record: dict[str, Any], trader_name: str) -> dict[str, Any]:
            layer = record.get("final_score_layer") if isinstance(record.get("final_score_layer"), dict) else {}
            rows = list(layer.get("by_trader") or [])
            for item in rows:
                if not isinstance(item, dict):
                    continue
                if str(item.get("trader_type") or "").strip() != trader_name:
                    continue
                return dict(item)
            return {}

        def _delta_materiality(delta: float | None, threshold: float) -> str:
            if delta is None:
                return "missing"
            if delta <= -float(threshold):
                return "material_negative"
            if delta >= float(threshold):
                return "material_positive"
            return "noise_band"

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
        baseline_quality = _record_quality_payload(baseline_record)
        candidate_quality = _record_quality_payload(candidate_record)
        baseline_score = _weighted_top10_from_quality(baseline_quality, trader_type)
        candidate_score = _weighted_top10_from_quality(candidate_quality, trader_type)
        base_value = _safe_float_or_none(baseline_score.get("weighted_top10_avg_return"))
        cand_value = _safe_float_or_none(candidate_score.get("weighted_top10_avg_return"))
        baseline_final = _extract_trader_final_score(baseline_record, trader_type)
        candidate_final = _extract_trader_final_score(candidate_record, trader_type)
        baseline_total = _safe_float_or_none(baseline_final.get("weighted_total_score"))
        candidate_total = _safe_float_or_none(candidate_final.get("weighted_total_score"))
        delta = None if base_value is None or cand_value is None else float(cand_value - base_value)
        total_delta = None if baseline_total is None or candidate_total is None else float(candidate_total - baseline_total)
        top10_materiality = _delta_materiality(delta, SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD)
        total_materiality = _delta_materiality(total_delta, SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD)
        status = "ready" if delta is not None else "missing"
        if delta is not None and delta < 0.0:
            status = "negative"
        elif delta is not None and delta > 0.0:
            status = "positive"
        elif delta == 0.0:
            status = "flat"
        return {
            "status": status,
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
            "top10_delta_materiality": top10_materiality,
            "total_score_delta_materiality": total_materiality,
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
    experiment_rows = (
        factor_matrix_payload.get("experiment_records")
        if isinstance(factor_matrix_payload, dict) and isinstance(factor_matrix_payload.get("experiment_records"), list)
        else []
    )
    recommendations: list[dict[str, Any]] = []
    focus_order: list[str] = []
    for row in priority_rows:
        if not isinstance(row, dict):
            continue
        trader_type = _normalize_trader_key(str(row.get("trader_type") or ""))
        if not trader_type:
            continue
        preset_code = str(_TRADER_FEATURE_SCOPE_PRIORITY_PRESETS.get(trader_type) or "").strip()
        if not preset_code:
            continue
        preset = dict(FEATURE_SCOPE_EXPERIMENT_PRESETS.get(preset_code) or {})
        preset_scope_spec = _normalize_feature_scope_spec_by_trader(preset.get("feature_scope_spec_by_trader"))
        trader_scope_spec = (
            (preset_scope_spec.get("by_trader") or {}).get(trader_type)
            if isinstance(preset_scope_spec.get("by_trader"), dict)
            else {}
        )
        target_scope_id = str((trader_scope_spec or {}).get("scope_id") or "").strip()
        current_scope_id = str(current_scopes.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID).strip()
        current_label_version = str(current_label_versions.get(trader_type) or "").strip()
        research_label_preset_code = str(_TRADER_RESEARCH_LABEL_DOMAIN_PRIORITY_PRESETS.get(trader_type) or "").strip()
        priority_label_preset_code = str(_TRADER_LABEL_DOMAIN_PRIORITY_PRESETS.get(trader_type) or "").strip()
        priority_label_preset = dict(TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(priority_label_preset_code) or {})
        priority_label_overrides = dict(priority_label_preset.get("label_spec_overrides_by_trader") or {})
        priority_label_family = str(
            (priority_label_overrides.get(trader_type) or {}).get("label_family") or ""
        ).strip()
        matching_pending, matching_label_domain_pending, matching_research_label_pending = _collect_priority_repair_pending_matches(
            pending_rows=pending_rows,
            trader_type=trader_type,
            preset_code=preset_code,
            research_label_preset_code=research_label_preset_code,
            priority_label_preset_code=priority_label_preset_code,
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
            _paired_target_delta_summary(
                candidate_record=item,
                trader_type=trader_type,
                experiment_rows=[row for row in experiment_rows if isinstance(row, dict)],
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
        old_scope_evidence_insufficient = bool(review_state.get("old_scope_evidence_insufficient"))
        weak_or_noise_label_pending = list(review_state.get("weak_or_noise_label_pending") or [])
        research_positive_pending = list(review_state.get("research_positive_pending") or [])
        production_candidate_pending = list(review_state.get("production_candidate_pending") or [])
        positive_pending = list(review_state.get("positive_pending") or [])
        active_scope_match = bool(target_scope_id and current_scope_id == target_scope_id)
        active_label_match = bool(
            priority_label_preset_code == "selector_opportunistic_style_horizon_weighting_v1"
            and priority_label_family
            and priority_label_family in current_label_version
        )
        recommendation_status = _resolve_priority_repair_recommendation_status(
            active_scope_match=active_scope_match,
            active_label_match=active_label_match,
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
        suggested_run_id, suggested_command = _build_priority_repair_command(
            as_of_date=as_of_date,
            arg_name="retrain-feature-scope-experiment",
            experiment_code=preset_code,
        )
        fallback_label_preset_code = str(_TRADER_LABEL_DOMAIN_PRIORITY_PRESETS.get(trader_type) or "").strip()
        fallback_label_preset = dict(TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(fallback_label_preset_code) or {})
        fallback_label_run_id, fallback_label_command = _build_priority_repair_command(
            as_of_date=as_of_date,
            arg_name="retrain-trader-label-domain-experiment",
            experiment_code=fallback_label_preset_code,
        )
        research_label_preset = dict(RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS.get(research_label_preset_code) or {})
        research_label_run_id, research_label_command = _build_priority_repair_command(
            as_of_date=as_of_date,
            arg_name="retrain-research-trader-label-domain-experiment",
            experiment_code=research_label_preset_code,
        )
        followup_fields = _build_priority_repair_followup_fields(
            recommendation_status=recommendation_status,
            fallback_label_preset_code=fallback_label_preset_code,
            fallback_label_preset=fallback_label_preset,
            fallback_label_run_id=fallback_label_run_id,
            fallback_label_command=fallback_label_command,
            research_label_preset_code=research_label_preset_code,
            research_label_preset=research_label_preset,
            research_label_run_id=research_label_run_id,
            research_label_command=research_label_command,
            production_candidate_pending=production_candidate_pending,
        )
        recommendations.append(
            _build_priority_repair_recommendation_row(
                trader_type=trader_type,
                priority_row=row,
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
                has_fallback_label_preset=bool(fallback_label_preset_code),
            )
        )
        if _priority_repair_should_focus_row(recommendation_status):
            focus_order.append(trader_type)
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
    has_factor_or_label_delta = any(
        [
            bool(str(experiment_accounting.get("feature_scope_experiment") or "").strip()),
            bool(str(experiment_accounting.get("label_domain_experiment") or "").strip()),
            bool(str(experiment_accounting.get("shared_label_domain_experiment") or "").strip()),
            bool(list(feature_delta_summary.get("effective_scope_delta_traders") or [])),
            bool(list(feature_delta_summary.get("excluded_features") or [])),
            bool(list(feature_delta_summary.get("excluded_feature_groups") or [])),
        ]
    )
    label_domain_experiment_kind = str(experiment_accounting.get("label_domain_experiment_kind") or "").strip()
    if bool(adopt_result.get("success")):
        record_status = "adopted"
    elif (
        isinstance(retrain_result, dict)
        and bool(retrain_result.get("success"))
        and has_factor_or_label_delta
        and label_domain_experiment_kind == "research_only_trader_label_domain"
    ):
        record_status = "research_only_tested_pending_review"
    elif isinstance(retrain_result, dict) and bool(retrain_result.get("success")) and has_factor_or_label_delta:
        record_status = "tested_success_pending_review"
    elif isinstance(retrain_result, dict) and bool(retrain_result.get("success")):
        record_status = "retrained_reference"
    elif isinstance(retrain_result, dict) and retrain_result:
        record_status = "training_failed"
    else:
        record_status = "facts_only_reference"

    paired_control_run_id = str(
        retrain_result.get("paired_control_run_id")
        or inputs.get("retrain_paired_control_run_id")
        or ""
    ).strip()
    paired_control_role = str(
        retrain_result.get("paired_control_role")
        or inputs.get("retrain_paired_control_role")
        or ""
    ).strip()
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
        "stock_selection_quality_history_path": str(retrain_result.get("stock_selection_quality_history_path") or report.get("stock_selection_quality_history_path") or ""),
        "training_profile_id": str(
            retrain_result.get("training_profile_id")
            or manifest_payload.get("training_profile_id")
            or ""
        ),
        "production_version_id_after": str(adopt_result.get("version_id_after") or ""),
        "acceptance_status": str(acceptance_summary.get("status") or ""),
        "final_score_layer": {
            "status": str(final_score_layer.get("status") or ""),
            "overall_mean_score": final_score_layer.get("overall_mean_score"),
            "ranking": list(final_score_layer.get("ranking") or []),
            "by_trader": list(final_score_layer.get("by_trader") or []),
        },
    }


def _update_stock_selector_factor_matrix(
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
    scope_details_by_trader = _extract_scope_details_by_trader(
        manifest_payload=manifest_payload,
        current_metadata=current_metadata,
    )
    generated_at = _utc_now_iso()

    matrix.setdefault("schema_version", FACTOR_MATRIX_SCHEMA_VERSION)
    matrix["schema_version"] = FACTOR_MATRIX_SCHEMA_VERSION
    matrix["updated_at"] = generated_at
    matrix["file_role"] = "independent_lgbm_factor_design_matrix"
    matrix["human_readable_contract"] = "docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md"

    if bool(adopt_result.get("success")):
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

    matrix.setdefault("negative_factors_by_trader", {})
    matrix.setdefault("rejected_experiments", [])
    matrix.setdefault("pending_review_experiments", [])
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
    if record.get("record_status") in {"tested_success_pending_review", "research_only_tested_pending_review"}:
        pending_rows = [
            row
            for row in list(matrix.get("pending_review_experiments") or [])
            if isinstance(row, dict) and str(row.get("dedupe_key") or "") != str(record.get("dedupe_key") or "")
        ]
        pending_rows.append(record)
        matrix["pending_review_experiments"] = sorted(
            pending_rows,
            key=lambda item: str(item.get("generated_at") or ""),
            reverse=True,
        )
    if record.get("record_status") == "adopted":
        matrix["pending_review_experiments"] = [
            row
            for row in list(matrix.get("pending_review_experiments") or [])
            if isinstance(row, dict)
            and not _matrix_manifest_path_matches(
                str(row.get("manifest_path") or ""),
                str(record.get("manifest_path") or ""),
            )
        ]
    _safe_write_json(matrix_path, matrix)
    return {
        "schema_version": FACTOR_MATRIX_SCHEMA_VERSION,
        "path": matrix_path.as_posix(),
        "record_status": str(record.get("record_status") or ""),
        "experiment_record_count": len(list(matrix.get("experiment_records") or [])),
        "current_production_version_id": str((matrix.get("current_production") or {}).get("version_id") or ""),
    }


def _matrix_manifest_path_matches(left: str, right: str) -> bool:
    left_raw = str(left or "").strip()
    right_raw = str(right or "").strip()
    if not left_raw or not right_raw:
        return False
    if left_raw == right_raw:
        return True
    left_path = Path(left_raw)
    right_path = Path(right_raw)
    if left_path.as_posix() == right_path.as_posix():
        return True
    return bool(left_path.name and left_path.name == right_path.name)


def _rebuild_stock_selector_factor_matrix_from_history(
    *,
    matrix_path: Path,
    runtime_dir: Path,
    repair_history_dir: Path,
) -> dict[str, Any]:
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

    matrix_path.parent.mkdir(parents=True, exist_ok=True)
    staging_path.replace(matrix_path)
    return {
        "schema_version": FACTOR_MATRIX_SCHEMA_VERSION,
        "path": matrix_path.as_posix(),
        "status": "rebuilt",
        "history_reports_scanned": len(history_rows),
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


def _analyze_report_adopt_readiness_blockers(by_trader: list[dict[str, Any]]) -> tuple[list[str], str]:
    blocked_reasons: list[str] = []
    headline_parts: list[str] = []
    for row in by_trader:
        trader_type = str(row.get("trader_type") or "")
        delta_top10 = _safe_float_or_none(row.get("delta_weighted_top10_avg_return"))
        total_delta = _safe_float_or_none(row.get("delta_weighted_total_score"))
        if delta_top10 is None:
            blocked_reasons.append(f"{trader_type}_missing_target_money_delta")
            headline_parts.append(f"{trader_type} 缺少可复核真钱前排 delta")
        elif delta_top10 <= 0.0:
            blocked_reasons.append(f"{trader_type}_top10_not_improved")
            headline_parts.append(f"{trader_type} 前排真钱层未改善(delta_top10={float(delta_top10):+.4f})")
        if str(row.get("total_score_delta_materiality") or "") == "material_negative":
            blocked_reasons.append(f"{trader_type}_total_score_material_negative")
            headline_parts.append(f"{trader_type} 综合总分恶化(delta_total={float(total_delta or 0.0):+.4f})")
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


def _build_report_adopt_readiness_not_candidate_result(
    *,
    pair_id: str,
    role: str,
    target_traders: list[str],
) -> dict[str, Any]:
    return _build_report_adopt_readiness_result(
        status="not_paired_control_candidate",
        headline="当前报告不是待 paired control adopt 的候选，不生成首页 adopt 判断。",
        pair_id=pair_id,
        role=role,
        target_traders=target_traders,
        reasons=[],
        by_trader=[],
    )


def _extract_report_adopt_readiness_experiment_rows(
    factor_matrix_payload: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    return [
        dict(item)
        for item in (
            factor_matrix_payload.get("experiment_records")
            if isinstance(factor_matrix_payload, dict) and isinstance(factor_matrix_payload.get("experiment_records"), list)
            else []
        )
        if isinstance(item, dict)
    ]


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
        return _build_report_adopt_readiness_not_candidate_result(
            pair_id=pair_id,
            role=role,
            target_traders=target_traders,
        )
    experiment_rows = _extract_report_adopt_readiness_experiment_rows(factor_matrix_payload)
    baseline_record = _find_paired_control_record(
        experiment_rows,
        pair_id=pair_id,
        pair_role=PAIRED_CONTROL_BASELINE_ROLE,
    )
    if not isinstance(baseline_record, dict):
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
        except Exception:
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
    trader_rows: list[dict[str, Any]] = []
    any_redline = False
    any_soft_penalty = False
    any_drawdown_available = False
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        trader_key = _normalize_trader_key(str(trader_type))
        window_weights = dict(_TRADER_WINDOW_WEIGHTS.get(trader_key) or _TRADER_WINDOW_WEIGHTS["stable"])
        layer_weights = dict(_TRADER_LAYER_WEIGHTS.get(trader_key) or _TRADER_LAYER_WEIGHTS["stable"])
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
        top20_summary = _build_top20_future_diag_summary(
            diag_by_horizon=future_diag_by_trader.get(trader_key),
            weights=window_weights,
        )
        pool_gate = _build_pool_gate_status(trader_type=trader_key, profitability_gate=profitability_gate)
        layer_score_parts: list[float] = []
        if weighted_top10 is not None:
            layer_score_parts.append(float(weighted_top10) * float(layer_weights.get("top10", 0.0)))
        top20_score = _safe_float_or_none(top20_summary.get("weighted_excess_return_score"))
        if top20_score is not None:
            layer_score_parts.append(float(top20_score) * float(layer_weights.get("top20", 0.0)))
        pool_score = _safe_float_or_none(pool_gate.get("core_mean_cand_minus_eq_ret"))
        if pool_score is not None:
            layer_score_parts.append(float(pool_score) * float(layer_weights.get("pool", 0.0)))
        weighted_total_score = float(sum(layer_score_parts)) if layer_score_parts else None
        avg_mdd = _safe_float_or_none(
            (trader_payload.get("topk_quality_by_horizon") or {}).get("20d", {}).get("avg_max_drawdown")
            if isinstance((trader_payload.get("topk_quality_by_horizon") or {}).get("20d"), dict)
            else None
        )
        worst_mdd = _safe_float_or_none(
            (trader_payload.get("topk_quality_by_horizon") or {}).get("60d", {}).get("worst_max_drawdown")
            if isinstance((trader_payload.get("topk_quality_by_horizon") or {}).get("60d"), dict)
            else None
        )
        if avg_mdd is not None or worst_mdd is not None:
            any_drawdown_available = True
        if str(pool_gate.get("status") or "") == "redline_fail":
            any_redline = True
        elif str(pool_gate.get("status") or "") == "soft_penalty":
            any_soft_penalty = True
        trader_rows.append(
            {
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
                "drawdown_tiebreak": {
                    "avg_max_drawdown": avg_mdd,
                    "worst_max_drawdown": worst_mdd,
                    "status": "available" if avg_mdd is not None or worst_mdd is not None else "missing",
                },
                "ranking_explain_only": dict(ranking_explain),
            }
        )
    gate = profitability_gate if isinstance(profitability_gate, dict) else {}
    gate_status = str(gate.get("status") or "missing")
    gate_reason = str(gate.get("reason") or "").strip()
    if any_redline:
        status = "weighted_money_redline_blocked"
    elif any_soft_penalty:
        status = "weighted_money_soft_penalty"
    elif gate_status in {"pass", "ok"}:
        status = "weighted_money_ready"
    else:
        status = "weighted_money_review"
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
    scored_rows: list[dict[str, Any]] = []
    missing_score_rows: list[dict[str, Any]] = []
    for row in trader_rows:
        if not isinstance(row, dict):
            continue
        trader_type = str(row.get("trader_type") or "").strip()
        weighted_money_layer = row.get("weighted_money_layer") if isinstance(row.get("weighted_money_layer"), dict) else {}
        breadth_layer = row.get("breadth_layer") if isinstance(row.get("breadth_layer"), dict) else {}
        pool_health_layer = row.get("pool_health_layer") if isinstance(row.get("pool_health_layer"), dict) else {}
        compact_row = {
            "trader_type": trader_type,
            "weighted_total_score": _safe_float_or_none(row.get("weighted_total_score")),
            "weighted_top10_avg_return": _safe_float_or_none(weighted_money_layer.get("weighted_top10_avg_return")),
            "weighted_status": str(weighted_money_layer.get("status") or ""),
            "breadth_status": str(breadth_layer.get("status") or ""),
            "pool_status": str(pool_health_layer.get("status") or ""),
        }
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
    return {
        "status": status,
        "summary_line": "｜".join(summary_parts) if summary_parts else "当前无可用 selector 验收摘要。",
        "weighted_money_layer": {
            "status": (
                "redline_fail_present"
                if any_redline
                else ("soft_penalty_present" if any_soft_penalty else "healthy_or_review")
            ),
            "by_trader": trader_rows,
        },
        "final_score_layer": {
            "status": status,
            "summary_line": "｜".join(final_score_parts),
            "overall_mean_score": overall_mean_score,
            "best_trader": best_trader,
            "worst_trader": worst_trader,
            "ranking": ranking,
            "by_trader": final_score_rows,
        },
        "profitability_gate_layer": {
            "status": gate_status,
            "reason": gate_reason,
        },
        "pool_health_layer": {
            "status": (
                "redline_fail_present"
                if any_redline
                else ("soft_penalty_present" if any_soft_penalty else "healthy_or_review")
            ),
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
    allow_experimental_research_label_families: bool = False,
    max_date_yyyymmdd_override: str | None = None,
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
        allow_experimental_research_label_families=bool(allow_experimental_research_label_families),
        max_date_yyyymmdd_override=(str(max_date_yyyymmdd_override or "").strip() or None),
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
        except Exception as exc:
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


def _extract_profitability_gate(promotion_evidence_payload: dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(promotion_evidence_payload, dict) and isinstance(promotion_evidence_payload.get("profitability_gate"), dict):
        return dict(promotion_evidence_payload.get("profitability_gate") or {})
    return {}


def _resolve_selector_quality_repair_retrain_context(
    *,
    trader_types: list[str],
    auto_adopt: bool,
    retrain_feature_scope_spec_by_trader: dict[str, Any] | None,
    retrain_feature_scope_experiment: str,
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
    label_domain_experiment_total = sum(
        1
        for item in (
            str(retrain_shared_label_domain_experiment or "").strip(),
            str(retrain_trader_label_domain_experiment or "").strip(),
            str(retrain_research_trader_label_domain_experiment or "").strip(),
        )
        if item
    )
    if label_domain_experiment_total > 1:
        raise ValueError("shared_label_domain_experiment_conflicts_with_trader_label_domain_experiment")
    if str(retrain_shared_label_domain_experiment or "").strip() and str(retrain_trader_label_domain_experiment or "").strip():
        raise ValueError("shared_label_domain_experiment_conflicts_with_trader_label_domain_experiment")
    if str(retrain_feature_scope_experiment or "").strip() and (
        str(retrain_shared_label_domain_experiment or "").strip()
        or str(retrain_trader_label_domain_experiment or "").strip()
        or str(retrain_research_trader_label_domain_experiment or "").strip()
    ):
        raise ValueError("feature_scope_experiment_conflicts_with_label_domain_experiment")
    resolved_label_domain = (
        resolved_research_trader_label_domain
        if str(retrain_research_trader_label_domain_experiment or "").strip()
        else resolved_trader_label_domain
        if str(retrain_trader_label_domain_experiment or "").strip()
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
    retrain_result: dict[str, Any] | None = None
    adopt_result: dict[str, Any] | None = None
    resolved_label_domain = dict(retrain_context.get("resolved_label_domain") or {})
    effective_feature_scope_spec = dict(retrain_context.get("effective_feature_scope_spec") or {})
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
            allow_experimental_research_label_families=bool(
                resolved_label_domain.get("allow_experimental_research_label_families", False)
            ),
            max_date_yyyymmdd_override=str(retrain_max_date_yyyymmdd or "").strip(),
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
    return retrain_result, adopt_result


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
    retrain_context: dict[str, Any],
) -> dict[str, Any]:
    resolved_label_domain = dict(retrain_context.get("resolved_label_domain") or {})
    resolved_feature_scope_experiment = dict(retrain_context.get("resolved_feature_scope_experiment") or {})
    merged_feature_scope_spec = dict(retrain_context.get("merged_feature_scope_spec") or {})
    effective_feature_scope_spec = dict(retrain_context.get("effective_feature_scope_spec") or {})
    resolved_paired_control_role = str(retrain_context.get("resolved_paired_control_role") or "")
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
        "retrain_exclude_feature_groups": list(retrain_exclude_feature_groups or []),
        "retrain_exclude_features": list(retrain_exclude_features or []),
        "retrain_feature_scope_spec_by_trader": dict(merged_feature_scope_spec or {}),
        "retrain_feature_scope_experiment": str(resolved_feature_scope_experiment.get("experiment_code") or ""),
        "retrain_feature_scope_experiment_note": str(resolved_feature_scope_experiment.get("experiment_note") or ""),
        "retrain_effective_feature_scope_spec_by_trader": dict(effective_feature_scope_spec or {}),
        "retrain_label_spec_overrides_by_trader": dict(resolved_label_domain.get("label_spec_overrides_by_trader") or {}),
        "retrain_label_domain_experiment": str(resolved_label_domain.get("experiment_code") or ""),
        "retrain_label_domain_experiment_kind": str(resolved_label_domain.get("experiment_kind") or ""),
        "retrain_shared_label_domain_experiment": (
            str(resolved_label_domain.get("experiment_code") or "")
            if str(resolved_label_domain.get("experiment_kind") or "") == "shared_label_domain"
            else ""
        ),
        "retrain_trader_label_domain_experiment": (
            str(resolved_label_domain.get("experiment_code") or "")
            if str(resolved_label_domain.get("experiment_kind") or "") == "per_trader_label_domain"
            else ""
        ),
        "retrain_research_trader_label_domain_experiment": (
            str(resolved_label_domain.get("experiment_code") or "")
            if str(resolved_label_domain.get("experiment_kind") or "") == "research_only_trader_label_domain"
            else ""
        ),
        "retrain_label_domain_experiment_note": str(resolved_label_domain.get("experiment_note") or ""),
        "retrain_shared_label_domain_experiment_note": (
            str(resolved_label_domain.get("experiment_note") or "")
            if str(resolved_label_domain.get("experiment_kind") or "") == "shared_label_domain"
            else ""
        ),
        "retrain_trader_label_domain_experiment_note": (
            str(resolved_label_domain.get("experiment_note") or "")
            if str(resolved_label_domain.get("experiment_kind") or "") == "per_trader_label_domain"
            else ""
        ),
        "retrain_research_trader_label_domain_experiment_note": (
            str(resolved_label_domain.get("experiment_note") or "")
            if str(resolved_label_domain.get("experiment_kind") or "") == "research_only_trader_label_domain"
            else ""
        ),
        "retrain_allow_experimental_research_label_families": bool(
            resolved_label_domain.get("allow_experimental_research_label_families", False)
        ),
        "retrain_sample_time_decay_half_life_days": (
            int(resolved_label_domain.get("sample_time_decay_half_life_days"))
            if resolved_label_domain.get("sample_time_decay_half_life_days") is not None
            else None
        ),
        "retrain_paired_control_run_id": str(retrain_paired_control_run_id or ""),
        "retrain_paired_control_role": resolved_paired_control_role,
        "retrain_new_feature_coverage_gate_mode": str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        "retrain_max_date_yyyymmdd": str(retrain_max_date_yyyymmdd or ""),
        "paired_control_history_keep_runs": int(paired_control_history_keep_runs),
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


def _write_selector_quality_repair_report_snapshot(
    *,
    paths: dict[str, Path],
    hist_name: str,
    report: dict[str, Any],
) -> None:
    _safe_write_json(paths["repair_last"], report)
    _safe_write_json(paths["repair_history"] / hist_name, report)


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
    _write_selector_quality_repair_report_snapshot(paths=paths, hist_name=hist_name, report=report)
    report["paired_control_retention"] = _prune_paired_control_history(
        runtime_dir=runtime_dir,
        repair_history_dir=paths["repair_history"],
        current_report=report,
        keep_run_count=int(paired_control_history_keep_runs),
    )
    _write_selector_quality_repair_report_snapshot(paths=paths, hist_name=hist_name, report=report)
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
    _write_selector_quality_repair_report_snapshot(paths=paths, hist_name=hist_name, report=report)
    return report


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
) -> dict[str, Any]:
    paths = _resolve_paths(runtime_dir)
    run_id = f"selector_quality_repair__{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    refresh_result = _resolve_training_manifest_snapshot_step(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        trader_types=list(trader_types),
        refresh_training_manifest_snapshot=bool(refresh_training_manifest_snapshot),
        job_id=run_id,
    )
    payloads = _load_selector_quality_repair_payloads(paths)
    quality_payload = payloads["quality_payload"]
    weekly_rollup_payload = payloads["weekly_rollup_payload"]
    factor_governance_payload = payloads["factor_governance_payload"]
    promotion_evidence_payload = payloads["promotion_evidence_payload"]
    rootcause_payload = payloads["rootcause_payload"]
    factor_matrix_payload = payloads["factor_matrix_payload"]

    weak_traders = _collect_weak_traders(quality_payload)
    global_group_candidates, training_group_candidates, group_candidates = _select_effective_group_candidates(
        refresh_result=refresh_result if isinstance(refresh_result, dict) else None,
        factor_governance_payload=factor_governance_payload if isinstance(factor_governance_payload, dict) else None,
    )
    profitability_gate = _extract_profitability_gate(
        promotion_evidence_payload if isinstance(promotion_evidence_payload, dict) else None
    )
    retrain_context = _resolve_selector_quality_repair_retrain_context(
        trader_types=list(trader_types),
        auto_adopt=bool(auto_adopt),
        retrain_feature_scope_spec_by_trader=retrain_feature_scope_spec_by_trader,
        retrain_feature_scope_experiment=str(retrain_feature_scope_experiment or ""),
        retrain_label_spec_overrides_by_trader=retrain_label_spec_overrides_by_trader,
        retrain_shared_label_domain_experiment=str(retrain_shared_label_domain_experiment or ""),
        retrain_trader_label_domain_experiment=str(retrain_trader_label_domain_experiment or ""),
        retrain_research_trader_label_domain_experiment=str(retrain_research_trader_label_domain_experiment or ""),
        retrain_sample_time_decay_half_life_days=retrain_sample_time_decay_half_life_days,
        retrain_paired_control_run_id=str(retrain_paired_control_run_id or ""),
        retrain_paired_control_role=str(retrain_paired_control_role or ""),
    )
    resolved_label_domain = dict(retrain_context.get("resolved_label_domain") or {})
    resolved_feature_scope_experiment = dict(retrain_context.get("resolved_feature_scope_experiment") or {})
    resolved_paired_control_role = str(retrain_context.get("resolved_paired_control_role") or "")
    merged_feature_scope_spec = dict(retrain_context.get("merged_feature_scope_spec") or {})
    effective_feature_scope_spec = dict(retrain_context.get("effective_feature_scope_spec") or {})
    paired_control_plan = dict(retrain_context.get("paired_control_plan") or {})
    retrain_result, adopt_result = _run_selector_quality_repair_execution(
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
        label_domain_experiment_kind=str(resolved_label_domain.get("experiment_kind") or ""),
    )
    experiment_accounting = _build_experiment_accounting(
        resolved_label_domain=dict(resolved_label_domain or {}),
        resolved_feature_scope_experiment=dict(resolved_feature_scope_experiment or {}),
        retrain_exclude_feature_groups=list(retrain_exclude_feature_groups or []),
        retrain_exclude_features=list(retrain_exclude_features or []),
        merged_feature_scope_spec=dict(merged_feature_scope_spec or {}),
        effective_feature_scope_spec=dict(effective_feature_scope_spec or {}),
    )
    priority_repair_plan = _build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date=str(as_of_date),
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=factor_matrix_payload,
    )
    quality_evidence_paths = _resolve_report_quality_evidence_paths(
        refresh_result=refresh_result,
        retrain_result=retrain_result,
    )
    acceptance_protocol = _build_selector_acceptance_protocol()
    effective_quality_payload = _safe_read_json(Path(str(quality_evidence_paths.get("stock_selection_quality_frozen_snapshot_path") or "").strip()))
    retrain_quality_paths = _resolve_report_quality_evidence_paths(
        refresh_result=None,
        retrain_result=retrain_result,
    )
    retrain_has_fresh_quality_snapshot = bool(
        str(retrain_quality_paths.get("stock_selection_quality_snapshot_path") or "").strip()
        or str(retrain_quality_paths.get("stock_selection_quality_frozen_snapshot_path") or "").strip()
        or str(retrain_quality_paths.get("stock_selection_quality_history_path") or "").strip()
    )
    retrain_failed_without_fresh_quality = bool(
        bool(run_retrain)
        and isinstance(retrain_result, dict)
        and not bool(retrain_result.get("success"))
        and not retrain_has_fresh_quality_snapshot
    )
    if retrain_failed_without_fresh_quality:
        acceptance_summary = _build_training_failed_acceptance_summary(
            retrain_result=retrain_result,
        )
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
    adopt_readiness = _build_report_adopt_readiness(
        factor_matrix_payload=factor_matrix_payload,
        effective_quality_payload=effective_quality_payload,
        acceptance_summary=acceptance_summary,
        retrain_result=retrain_result,
        paired_control_plan=paired_control_plan,
    )
    acceptance_summary = _apply_adopt_headline_to_acceptance_summary(
        dict(acceptance_summary),
        adopt_headline=str(adopt_readiness.get("headline") or "").strip(),
    )

    report = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "generated_at": _utc_now_iso(),
        "facts_only": not bool(run_retrain or auto_adopt),
        "status": str(intervention_summary.get("status") or "unknown"),
        "inputs": _build_selector_quality_repair_report_inputs(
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
            retrain_context=retrain_context,
        ),
        "decision": decision,
        "reference_classification": reference_classification,
        "experiment_accounting": experiment_accounting,
        "priority_repair_plan": priority_repair_plan,
        "paired_control_plan": paired_control_plan,
        "acceptance_protocol": acceptance_protocol,
        "adopt_readiness": adopt_readiness,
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
            "selector_stable_compounding_quality_floor_v1"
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
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
