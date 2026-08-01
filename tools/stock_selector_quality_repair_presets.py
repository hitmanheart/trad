"""
文件路径：tools/stock_selector_quality_repair_presets.py
文件名：stock_selector_quality_repair_presets.py
文件职责：
- 承载 selector quality repair 的实验 preset、scope/label 解析与 paired-control 角色判断；
- 不执行训练、不写 registry、不写 runtime latest/history；
- 供 tools/run_stock_selector_quality_repair.py 复用，避免主编排脚本继续堆实验菜单。
"""

from __future__ import annotations

from typing import Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)
from share.utils.stock_selection_feature_builders import (
    STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
)

DEFAULT_TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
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
PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES: set[str] = {"shared_feature_set_delta"}
FEATURE_SET_EXPERIMENT_PRESETS: dict[str, dict[str, Any]] = {
    "v7_sector_resonance_candidate": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE,
        "experiment_note": (
            "V7-S2: candidate-only sector resonance feature set; paired-control compare only, "
            "no registry adopt or formal model promotion by itself."
        ),
    },
    "v9_structure_intent_candidate": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE,
        "experiment_note": (
            "V9: candidate-only structure_intent scores; paired-control compare only, "
            "no registry adopt or formal model promotion by itself."
        ),
    },
    "v10_1_market_heat_plus_structure_candidate": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        "experiment_note": (
            "V10.1: candidate-only market heat + location + structure features; paired-control compare only, "
            "no registry adopt or formal model promotion by itself."
        ),
    },
    "v10_2a_market_heat_candidate": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE,
        "experiment_note": (
            "V10.2A: candidate-only market heat/location features; paired-control compare only, "
            "no registry adopt or formal model promotion by itself."
        ),
    },
    "v10_2b_structure_candidate": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
        "experiment_note": (
            "V10.2B: candidate-only structure quality/risk features; paired-control compare only, "
            "no registry adopt or formal model promotion by itself."
        ),
    },
    "v11_structure_stable_heat_formal": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
        "experiment_note": (
            "V11 formal target: shared structure quality/risk features plus stable-only market heat/location facts; "
            "paired-control compare only unless explicitly adopted."
        ),
    },
    "v11_1_energy_profile_candidate": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
        "experiment_note": (
            "V11.1: candidate-only energy_profile_v1 fields on top of v11; paired-control compare only, "
            "no registry adopt or formal model promotion by itself."
        ),
    },
    "v11_1_energy_profile_trader_specific_formal": {
        "paired_control_role": "shared_feature_set_delta",
        "feature_set_version": STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        "experiment_note": (
            "V11.1 formal target: stable excludes energy_profile_v1 while trend/opportunistic/explorer consume it; "
            "paired-control/retrain entry only unless explicitly adopted."
        ),
    },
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
            "scope_delta_base": "formal_current",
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


def _resolve_feature_set_experiment(
    *,
    experiment_code: str,
    manual_feature_set_version: str = "",
) -> dict[str, Any]:
    code = str(experiment_code or "").strip()
    manual_version = str(manual_feature_set_version or "").strip()
    if code:
        preset = FEATURE_SET_EXPERIMENT_PRESETS.get(code)
        if not isinstance(preset, dict):
            raise ValueError(f"unknown_feature_set_experiment:{code}")
        preset_version = str(preset.get("feature_set_version") or "").strip()
        if manual_version and manual_version != preset_version:
            raise ValueError("feature_set_experiment_conflicts_with_manual_feature_set_version")
        return {
            "experiment_code": code,
            "experiment_kind": "candidate_feature_set",
            "paired_control_role": str(preset.get("paired_control_role") or ""),
            "feature_set_version": preset_version,
            "experiment_note": str(preset.get("experiment_note") or ""),
            "candidate_only": True,
        }
    if manual_version:
        return {
            "experiment_code": "",
            "experiment_kind": "manual_feature_set_version",
            "paired_control_role": "shared_feature_set_delta",
            "feature_set_version": manual_version,
            "experiment_note": "Manual feature_set_version override for paired-control compare only.",
            "candidate_only": True,
        }
    return {
        "experiment_code": "",
        "experiment_kind": "",
        "paired_control_role": "",
        "feature_set_version": "",
        "experiment_note": "",
        "candidate_only": False,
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
    "selector_stable_drawdown_aware_compounding_quality_v2": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_compounding_quality_floor_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S3: stable 基于 selector registry fresh 20 日隔离 replay 后续复测；"
            "先复用已正式支持的 compounding_quality_floor 多周期标签，不新增训练语义，"
            "用于验证 stable 是否能在保留中长复利收益地板的同时继续约束回撤和终点亏损；"
            "当前只是手动 paired-control 实验入口，不改变 stable 默认 priority，也不直接 adopt。"
        ),
    ),
    "selector_stable_short_mid_confirmation_floor_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_short_mid_confirmation_floor_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S4: stable 改用 short_mid_confirmation_floor 多周期标签，"
            "在保留 20d/60d 中长复利收益地板时加入 5d/10d/20d 短中期确认硬线，"
            "防止短中期已明显走弱、只剩 60 日后验好看的票进入 stable 前排；"
            "当前只是手动 paired-control 实验入口，不直接 adopt。"
        ),
    ),
    "selector_stable_high_certainty_trade_quality_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_high_certainty_trade_quality_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S5: stable 改用 high_certainty_trade_quality 多周期标签，"
            "奖励 5d/10d/20d 温和正收益与低回撤，超过小赚目标后只做训练奖励封顶，"
            "重罚短中期亏损、深回撤和尾部亏损；"
            "目标是让 stable 做高确定性小赚交易，而不是温和波段。"
        ),
    ),
    "selector_stable_positive_rate_return_floor_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_positive_rate_return_floor_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S6: stable 改用 positive_rate_return_floor 多周期标签，"
            "在保留 S5 尾部亏损约束收益的同时，显式保护 5d/10d/20d 前排正收益率和平均收益地板；"
            "当前只是手动 paired-control 实验入口，不改变 stable 默认 priority，也不直接 adopt。"
        ),
    ),
    "selector_stable_return_first_compounding_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_return_first_compounding_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S7: stable 改用 return_first_compounding 多周期标签，"
            "取消 S5/S6 的收益封顶，降低回撤与终点亏损惩罚，只用硬线挡明显亏损或深回撤路径；"
            "当前只是手动 paired-control 实验入口，不改变 stable 默认 priority，也不直接 adopt。"
        ),
    ),
    "selector_stable_mid_short_return_confirmation_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_mid_short_return_confirmation_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S8: stable 改用 mid_short_return_confirmation 多周期标签，"
            "把 10d/20d 真实收益确认放在主位，避免只靠 60d 后验好看但短中期已走弱的票；"
            "当前只是手动 paired-control 实验入口，不改变 stable 默认 priority，也不直接 adopt。"
        ),
    ),
    "selector_stable_profit_capture_no_cap_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="stable_label_only_delta",
        trader_type="stable",
        trader_overrides={"label_family": "stable_profit_capture_no_cap_v1"},
        sample_time_decay_half_life_days=84,
        experiment_note=(
            "Selector-Hyp-S9: stable 改用 profit_capture_no_cap 多周期标签，"
            "允许回撤可控的大赢家胜过过度平滑的小收益票，同时用宽硬线挡真实破位路径；"
            "当前只是手动 paired-control 实验入口，不改变 stable 默认 priority，也不直接 adopt。"
        ),
    ),
}
RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS: dict[str, dict[str, Any]] = {
    "selector_explorer_repair_max20_confirmation_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="explorer_label_only_delta",
        trader_type="explorer",
        trader_overrides={"label_family": "explorer_repair_max20_confirmation_v1"},
        sample_time_decay_half_life_days=42,
        experiment_note=(
            "Research-Only Selector-Hyp-E4: explorer 保留正式标签 5d/10d/20d 各项的相对权重，"
            "完整移除 60d 收益、回撤、终点亏损和硬风险语义；最长成熟时域收敛为 20d。"
            "特征、数据窗口、42d 衰减和训练参数保持不变；只允许 paired-control 研究，"
            "不允许正式 adopt 或 registry 变更。"
        ),
        allow_experimental_research_label_families=True,
        evidence_strength="research_only",
    ),
    "selector_explorer_repair_short_confirmation_v1": _build_trader_label_domain_experiment_preset(
        paired_control_role="explorer_label_only_delta",
        trader_type="explorer",
        trader_overrides={"label_family": "explorer_repair_short_confirmation_v1"},
        sample_time_decay_half_life_days=42,
        experiment_note=(
            "Research-Only Selector-Hyp-E3: explorer 仅把 5d/10d/20d/60d 收益权重从 "
            "5/35/45/15 调整为 15/35/35/15，验证更早的修复确认能否改善近期前排质量；"
            "回撤惩罚、终点亏损惩罚、硬风险线、特征、数据窗口和训练参数全部保持不变。"
            "当前只允许研究，不允许正式 adopt 或 registry 变更。"
        ),
        allow_experimental_research_label_families=True,
        evidence_strength="research_only",
    ),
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
        *PAIRED_CONTROL_FEATURE_SET_DELTA_ROLES,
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
    by_trader_obj = raw.get("by_trader")
    by_trader = by_trader_obj if isinstance(by_trader_obj, dict) else {}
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
    scope_delta_base = str(raw.get("scope_delta_base") or "").strip()
    if scope_delta_base:
        out["scope_delta_base"] = scope_delta_base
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
    scope_delta_base = str(overlay_norm.get("scope_delta_base") or base_norm.get("scope_delta_base") or "").strip()
    if scope_delta_base:
        out["scope_delta_base"] = scope_delta_base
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
            label_epsilon = node.get("label_epsilon")
            if label_epsilon is None:
                continue
            try:
                normalized["label_epsilon"] = float(label_epsilon)
            except (TypeError, ValueError, OverflowError):
                pass
        if "tail_risk_threshold" in node:
            tail_risk_threshold = node.get("tail_risk_threshold")
            if tail_risk_threshold is None:
                continue
            try:
                normalized["tail_risk_threshold"] = float(tail_risk_threshold)
            except (TypeError, ValueError, OverflowError):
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


def _positive_int_or_none(value: int | None) -> int | None:
    parsed = int(value or 0)
    return parsed if parsed > 0 else None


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
    manual_half_life = _positive_int_or_none(manual_sample_time_decay_half_life_days)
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
    manual_half_life = _positive_int_or_none(manual_sample_time_decay_half_life_days)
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
    manual_half_life = _positive_int_or_none(manual_sample_time_decay_half_life_days)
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
        "scope_delta_base": str(preset_spec.get("scope_delta_base") or "").strip(),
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

