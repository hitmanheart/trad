"""
文件路径：zservices/market_env/validation_report_probability_boundary_helpers.py
文件名：validation_report_probability_boundary_helpers.py
文件职责：MarketEnv validation report 概率边界 helper 拆分模块；承接概率边界样本行与 flatness 小修复只读候选构建，保持原命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_utils import (
    _normalize_env_label,
    _parse_probability_distribution,
    _safe_float,
    _short_run_context_mask,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _series_value(series: pd.Series, index: object) -> object:
    if index not in series.index:
        return None
    return series.reindex([index]).iloc[0]


def _series_bool(series: pd.Series, index: object) -> bool:
    return bool(_series_value(series, index))


def _date_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, np.datetime64):
        value = str(value)
    if isinstance(value, np.integer):
        value = int(value)
    if isinstance(value, np.floating):
        value = float(value)
    if not isinstance(value, (str, datetime, int, float)):
        return ""
    try:
        return str(pd.Timestamp(value).date())
    except (TypeError, ValueError, OverflowError):
        return ""


def _first_probability_columns(frame: pd.DataFrame) -> tuple[str | None, str | None]:
    source_candidates = [
        "market_env_prediction_source",
        "prediction_source",
        "confidence_source",
    ]
    probability_candidates = [
        "market_env_probability_distribution",
        "market_env_probability_distribution_json",
        "probability_distribution",
    ]
    source_column = next((column for column in source_candidates if column in frame.columns), None)
    probability_column = next((column for column in probability_candidates if column in frame.columns), None)
    return source_column, probability_column


def _probability_boundary_rows_for_frame(
    frame: pd.DataFrame,
    *,
    index_symbol: str,
    low_confidence_threshold: float,
    turn_overlap_mask: pd.Series | None = None,
  ) -> JsonRows:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return []
    source_column, probability_column = _first_probability_columns(frame)
    if probability_column is None:
        return []
    rows: JsonRows = []
    confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
        if "market_env_confidence" in frame.columns
        else pd.Series(np.nan, index=frame.index)
    )
    short_run_labels = (
        frame["probability_top1_label"]
        if "probability_top1_label" in frame.columns
        else None
    )
    short_run_context = (
        _short_run_context_mask(short_run_labels, max_run_length=2)
        if short_run_labels is not None
        else pd.Series(False, index=frame.index, dtype=bool)
    )
    for idx, value in frame[probability_column].items():
        distribution = _parse_probability_distribution(value)
        if not distribution:
            continue
        sorted_items = sorted(
            [(str(label), float(prob)) for label, prob in distribution.items()],
            key=lambda item: item[1],
            reverse=True,
        )
        if len(sorted_items) < 2:
            continue
        values = [float(prob) for _, prob in sorted_items]
        total = float(sum(values))
        probabilities = [float(prob / total) for prob in values] if total > 0 else values
        top_probability = float(probabilities[0])
        second_probability = float(probabilities[1])
        top_label = str(sorted_items[0][0])
        second_label = str(sorted_items[1][0])
        pair_set = {top_label, second_label}
        if "low_volatility" not in pair_set or not pair_set.intersection({"trend_down", "neutral"}):
            continue
        top2_margin = float(top_probability - second_probability)
        if top2_margin >= 0.10:
            continue
        probability_top1_label = (
            _normalize_env_label(frame.at[idx, "probability_top1_label"])
            if "probability_top1_label" in frame.columns and idx in frame.index
            else "unknown"
        )
        semantic_proxy = (
            _normalize_env_label(frame.at[idx, "semantic_proxy_environment"])
            if "semantic_proxy_environment" in frame.columns and idx in frame.index
            else "unknown"
        )
        confidence_value = _safe_float(_series_value(confidence, idx))
        raw_trade_date = frame.at[idx, "trade_date"] if "trade_date" in frame.columns and idx in frame.index else None
        row: JsonDict = {
            "index_symbol": str(index_symbol),
            "trade_date": _date_text(raw_trade_date),
            "top_label": top_label,
            "second_label": second_label,
            "boundary_pair": f"{top_label}->{second_label}",
            "boundary_family": (
                "low_volatility_vs_trend_down"
                if "trend_down" in pair_set
                else "low_volatility_vs_neutral"
            ),
            "top_probability": top_probability,
            "top2_margin": top2_margin,
            "probability_top1_label": probability_top1_label,
            "legacy_label_readonly": probability_top1_label,
            "semantic_proxy_environment": semantic_proxy,
            "semantic_mismatch": bool(probability_top1_label != semantic_proxy and semantic_proxy != "unknown"),
            "market_env_confidence": confidence_value,
            "low_confidence": bool(
                confidence_value is not None and confidence_value < float(low_confidence_threshold)
            ),
            "prediction_source": (
                str(frame.at[idx, source_column])
                if source_column is not None and idx in frame.index
                else "unknown"
            ),
            "turn_overlap": _series_bool(turn_overlap_mask, idx)
            if turn_overlap_mask is not None and idx in turn_overlap_mask.index
            else False,
            "short_run_context": _series_bool(short_run_context, idx)
            if idx in short_run_context.index
            else False,
        }
        for column in (
            "market_volatility_state",
            "market_trend_direction",
        ):
            row[column] = str(frame.at[idx, column]) if column in frame.columns and idx in frame.index else "unknown"
        for column in (
            "market_trend_strength",
            "volatility_percentile",
            "volatility_ratio",
            "drawdown_from_60d_high",
            "rally_from_60d_low",
            "rsi_5d_change",
            "future_20d_return",
            "future_20d_max_drawdown",
        ):
            row[column] = _safe_float(frame.at[idx, column]) if column in frame.columns and idx in frame.index else None
        rows.append(row)
    return rows


def _build_probability_flatness_confidence_small_repair_candidate(
    *,
    flatness: Mapping[str, object],
    flatness_read: Mapping[str, object],
    transition_probability_boundary: Mapping[str, object],
    four_axis_scope: Mapping[str, object],
    shadow_read: Mapping[str, object],
) -> JsonDict:
    flat_rate = _safe_float(flatness_read.get("probability_flat_distribution_rate_mean"))
    top2_margin = _safe_float(flatness_read.get("probability_top2_margin_mean"))
    ece_proxy = _safe_float(flatness_read.get("confidence_ece_proxy_mean"))
    calibrated_low = _safe_float(flatness_read.get("calibrated_low_confidence_rate_mean"))
    boundary_count = int(_safe_float(four_axis_scope.get("sample_count_total")) or 0)
    transition_boundary_status = str(transition_probability_boundary.get("status") or "")
    transition_rootcause_supported = transition_boundary_status == "probability_boundary_likely_rootcause"
    transition_shape = (
        transition_probability_boundary.get("probability_shape_read")
        if isinstance(transition_probability_boundary.get("probability_shape_read"), dict)
        else {}
    )
    transition_read = (
        transition_probability_boundary.get("transition_boundary_read")
        if isinstance(transition_probability_boundary.get("transition_boundary_read"), dict)
        else {}
    )
    return {
        "candidate_version": "market_env_probability_flatness_confidence_small_repair_candidate_v1_readonly",
        "status": (
            "small_repair_design_ready"
            if flatness and flat_rate is not None and boundary_count > 0
            else "waiting_for_flatness_or_boundary_evidence"
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "current_failed_shadow_candidate_read": {
            "source": "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json",
            "last_result_record_version": "market_env_shadow_validation_result_record_v1",
            "last_promotion_recommendation": "stop_current_candidate",
            "failure_pattern": "semantic_improved_but_probability_flatter_and_ece_worse",
            "must_use_as_negative_control": True,
        },
        "target_problem": {
            "flat_probability_rate_current": flat_rate,
            "top2_margin_current": top2_margin,
            "confidence_ece_proxy_current": ece_proxy,
            "calibrated_low_confidence_rate_current": calibrated_low,
            "four_axis_boundary_sample_count": boundary_count,
            "shadow_explained_sample_share": shadow_read.get("explained_sample_share"),
        },
        "transition_false_positive_target_alignment_read": {
            "status": (
                "aligned_with_probability_boundary_rootcause"
                if transition_rootcause_supported
                else "waiting_for_transition_probability_boundary_evidence"
            ),
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "source_status": transition_boundary_status or None,
            "source_recommended_no_write_action": transition_probability_boundary.get(
                "recommended_no_write_action"
            ),
            "transition_boundary_read": transition_read,
            "probability_shape_read": transition_shape,
            "candidate_targets_cover_rootcause": bool(transition_rootcause_supported),
            "target_alignment_rows": [
                {
                    "target_metric": "probability_flat_distribution_rate_mean",
                    "direction": "decrease_preferred",
                    "covers_business_risk": "减少概率过平，避免把看不清的低波震荡误读成确定变盘。",
                },
                {
                    "target_metric": "probability_top2_margin_mean",
                    "direction": "increase_preferred",
                    "covers_business_risk": "拉开第一/第二概率差距，让市场状态边界更清楚。",
                },
                {
                    "target_metric": "turn_capture_rate_mean",
                    "direction": "must_not_show_large_worsening",
                    "covers_business_risk": "不能为了减少误报而漏掉 1-3 天真实变盘。",
                },
                {
                    "target_metric": "confidence_ece_proxy_mean",
                    "direction": "must_not_show_large_worsening",
                    "covers_business_risk": "不能让概率读法更不准，只换来表面更自信。",
                },
            ],
            "formal_consumers": [],
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "model_training_run",
                "market_env_training_target_change",
                "model_parameter_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "small_repair_scope": {
            "training_run_allowed_now": False,
            "legacy_label_change_allowed_now": False,
            "feature_profile_change_allowed_now": False,
            "allowed_next_design_focus": [
                "flatness_acceptance_policy",
                "confidence_calibration_target_review_readonly",
                "label_boundary_sampling_weight_review_readonly",
            ],
            "excluded_scope": [
                "new_trading_threshold",
                "rl_observation_change",
                "team_gate_weight_change",
                "portfolio_position_sizing_change",
                "full_market_env_relabel_without_shadow_validation",
            ],
        },
        "acceptance_policy": {
            "policy_version": "small_repair_tradeoff_policy_v1_readonly",
            "status": (
                "flatness_acceptance_policy_ready"
                if flat_rate is not None and top2_margin is not None and boundary_count > 0
                else "waiting_for_probability_shape_evidence"
            ),
            "stage": "candidate_design_not_promotion_gate",
            "principle": (
                "小幅因子或参数调整不要求所有指标同时优化；先看主目标是否改善，"
                "再看安全底线是否被明显打破。"
            ),
            "absorbed_prior_results": {
                "positive_signal_from_four_axis_shadow_replay": {
                    "source": "minimal_four_axis_candidate_shadow_replay_review",
                    "top2_margin_mean_delta": 0.0282,
                    "human_read": "前面规则回放显示 top2 margin 可以改善，说明概率边界并非完全不可修。",
                },
                "negative_control_from_shadow_validation": {
                    "source": "market_env_shadow_validation_result_record_v1",
                    "promotion_recommendation": "stop_current_candidate",
                    "failure_pattern": "semantic_improved_but_probability_flatter_and_ece_worse",
                    "human_read": "上一轮候选证明不能只追语义一致性，必须防止概率更平和 ECE 恶化。",
                },
                "current_boundary_context": {
                    "four_axis_boundary_sample_count": int(boundary_count),
                    "shadow_explained_sample_share": shadow_read.get("explained_sample_share"),
                },
            },
            "baseline_read": {
                "probability_flat_distribution_rate_mean": flat_rate,
                "probability_top2_margin_mean": top2_margin,
                "confidence_ece_proxy_mean": ece_proxy,
                "calibrated_low_confidence_rate_mean": calibrated_low,
            },
            "primary_objective": {
                "metric_id": "probability_flat_distribution_rate_mean",
                "direction": "decrease_preferred",
                "minimum_read": "must_show_clear_non_noise_improvement_before_any_new_shadow_run_is_considered",
                "why": "当前失败候选最大问题是概率更平，下一轮小修复主目标应先降低 flat rate。",
            },
            "candidate_objective_terms": [
                {
                    "term_id": "flat_distribution_penalty",
                    "target_metric": "probability_flat_distribution_rate_mean",
                    "intended_direction": "decrease",
                    "human_read": "减少 top1/top2 过近的样本比例，先解决模型总是犹豫的问题。",
                },
                {
                    "term_id": "top2_margin_floor_reward",
                    "target_metric": "probability_top2_margin_mean",
                    "intended_direction": "increase_soft",
                    "human_read": "鼓励边界样本拉开第一名和第二名，但不能强迫所有样本高置信。",
                },
                {
                    "term_id": "ece_safety_penalty",
                    "target_metric": "confidence_ece_proxy_mean",
                    "intended_direction": "large_worsening_forbidden",
                    "human_read": "防止模型为了显得更确定而变成错误高置信。",
                },
            ],
            "secondary_confirmation": [
                {
                    "metric_id": "probability_top2_margin_mean",
                    "direction": "increase_preferred",
                    "role": "confirm_probability_separation",
                    "allow_small_non_material_move": True,
                },
                {
                    "metric_id": "semantic_agreement_rate_mean",
                    "direction": "not_primary",
                    "role": "benefit_readout",
                    "allow_small_worse_if_primary_improves": True,
                },
            ],
            "safety_guardrails": [
                {
                    "metric_id": "confidence_ece_proxy_mean",
                    "guardrail": "must_not_show_large_worsening",
                    "why": "上一轮 ECE 大幅恶化，下一轮不能再用概率更不准换取表面改善。",
                },
                {
                    "metric_id": "turn_capture_rate_mean",
                    "guardrail": "must_not_show_large_worsening",
                    "why": "转折轴是当前较弱轴之一，小修复不能明显牺牲转折捕获。",
                },
                {
                    "metric_id": "formal_consumers",
                    "guardrail": "must_remain_empty",
                    "why": "候选设计阶段不得接正式消费者。",
                },
            ],
            "allowed_tradeoffs": [
                "允许 semantic_agreement_rate_mean 小幅波动，只要主目标 flat rate 明确改善且安全底线未破。",
                "允许 calibrated_low_confidence_rate_mean 与 raw_low_confidence_rate_mean 不同步，因为二者衡量的是不同置信读法。",
                "不要求 top2 margin 与 flat rate 每次同时显著改善，但方向冲突时必须人工解释。",
            ],
            "stop_conditions": [
                "flat rate 未改善且 ECE 或 turn_capture 明显恶化。",
                "只改善语义一致性但概率更平或 ECE 明显更差。",
                "任何正式训练、RL、交易、仓位或 Team Gate 消费者出现。",
            ],
            "thresholds_are": "soft_design_thresholds_not_formal_promotion_gates",
            "baseline_metrics": {
                "probability_flat_distribution_rate_mean": flat_rate,
                "confidence_ece_proxy_mean": ece_proxy,
                "turn_capture_rate_mean": 0.06973581973581974,
            },
            "noise_band_for_flat_rate_delta": {
                "metric_id": "probability_flat_distribution_rate_mean",
                "noise_band_abs": 0.01,
                "clear_improvement_delta_lte": -0.02,
                "weak_improvement_delta_lte": -0.01,
                "no_clear_change_range": [-0.01, 0.01],
                "human_read": "flat rate 变化小于约 1 个百分点先视为噪音；下降 2 个百分点以上才算清晰小步改善。",
            },
            "large_worsening_threshold_for_ece_and_turn_capture": {
                "confidence_ece_proxy_mean": {
                    "large_worsening_delta_gte": 0.02,
                    "review_required_delta_gte": 0.01,
                    "human_read": "上一轮 ECE 恶化约 0.06，后续小候选若 ECE 上升 0.02 以上应直接停止。",
                },
                "turn_capture_rate_mean": {
                    "large_worsening_delta_lte": -0.02,
                    "review_required_delta_lte": -0.01,
                    "human_read": "转折捕获本来就低，下降 2 个百分点以上视为明显伤害。",
                },
            },
            "decision_examples": [
                {
                    "case_id": "continue_observe",
                    "condition": "flat_rate_delta <= -0.02 and ece_delta < 0.01 and turn_capture_delta > -0.01",
                    "decision": "continue_validation_only_review",
                },
                {
                    "case_id": "manual_review",
                    "condition": "flat_rate_delta <= -0.02 and (ece_delta between 0.01 and 0.02 or turn_capture_delta between -0.02 and -0.01)",
                    "decision": "manual_tradeoff_review",
                },
                {
                    "case_id": "stop",
                    "condition": "flat_rate_delta > -0.01 or ece_delta >= 0.02 or turn_capture_delta <= -0.02",
                    "decision": "stop_current_candidate",
                },
            ],
            "future_shadow_run_gate": {
                "ready_for_training_run": False,
                "minimum_design_before_run": [
                    "review_noise_band_for_flat_rate_delta",
                    "review_large_worsening_threshold_for_ece_and_turn_capture",
                    "define_negative_control_compare_against_current_failed_shadow_result_record",
                ],
                "must_compare_against": [
                    "current_formal_validation_summary",
                    "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json",
                ],
            },
        },
        "next_candidate_design_steps": [
            {
                "step_id": "S1_negative_control_lock",
                "action": "把当前 shadow result_record 固定为负例基线，不再复跑重回测。",
                "exit_condition": "新候选 result_record 必须显式对比该负例。",
            },
            {
                "step_id": "S2_flatness_objective_review",
                "action": "只读设计概率压平惩罚或标签边界采样权重，不改正式训练。",
                "exit_condition": "能说明如何优先降低 flat rate，并定义 ECE/turn_capture 的安全底线。",
            },
            {
                "step_id": "S3_confidence_target_review",
                "action": "只读复核校准目标是否过度奖励低置信下降。",
                "exit_condition": "明确 raw low confidence、calibrated low confidence、ECE 三者主次。",
            },
        ],
        "formal_consumers": [],
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "model_training_run",
            "market_env_training_target_change",
            "feature_profile_change",
            "active_pointer_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_series_value",
    "_series_bool",
    "_date_text",
    "_first_probability_columns",
    "_probability_boundary_rows_for_frame",
    "_build_probability_flatness_confidence_small_repair_candidate",
)
