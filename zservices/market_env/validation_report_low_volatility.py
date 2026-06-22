"""
文件路径：zservices/market_env/validation_report_low_volatility.py
文件名：validation_report_low_volatility.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 low_volatility 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_multi_index_axis import (
    _boundary_fact_profile,
    _boundary_shadow_rows_to_frame,
    _downtrend_boundary_shadow_candidate_id,
    _summarize_boundary_shadow_frame,
)
from zservices.market_env.validation_report_probability_boundary_helpers import (
    _probability_boundary_rows_for_frame,
)
from zservices.market_env.validation_report_utils import (
    _build_turn_overlap_mask,
    _candidate_metric_from_summary,
    _detect_actual_turn_dates,
    _distribution,
    _mean_if_present,
    _median_if_present,
    _metrics_by_candidate_id,
    _normalize_env_label,
    _safe_float,
    _shadow_candidate_rows_to_frame,
    _summarize_future_by_label,
    _summarize_shadow_candidate_validation_window,
)


def _low_volatility_proxy_remap_candidate(
    predicted: pd.Series,
    proxy: pd.Series,
) -> pd.Series:
    labels = predicted.astype("object").copy()
    known_proxy = proxy.isin(["trend_up", "trend_down", "high_volatility", "low_volatility", "neutral"])
    remap_mask = (predicted == "low_volatility") & (proxy != "low_volatility") & known_proxy
    labels.loc[remap_mask] = proxy.loc[remap_mask]
    return labels


def _low_volatility_boundary_expression_candidate(
    predicted: pd.Series,
    proxy: pd.Series,
) -> pd.Series:
    labels = predicted.astype("object").copy()
    low_vol_mask = predicted == "low_volatility"
    labels.loc[low_vol_mask & (proxy == "neutral")] = "calm_neutral"
    labels.loc[low_vol_mask & (proxy == "trend_up")] = "low_volatility_trend_up"
    labels.loc[low_vol_mask & (proxy == "trend_down")] = "low_volatility_trend_down"
    labels.loc[low_vol_mask & (proxy == "low_volatility")] = "low_volatility_range"
    labels.loc[low_vol_mask & (proxy == "high_volatility")] = "high_volatility"
    return labels


def _low_volatility_bucket_taxonomy_class(row: pd.Series, proxy_label: str) -> str:
    proxy_key = str(proxy_label or "").strip().lower()
    trend_direction = str(row.get("market_trend_direction") or "").strip().lower()
    volatility_state = str(row.get("market_volatility_state") or "").strip().lower()
    if proxy_key == "high_volatility" or volatility_state == "high":
        return "high_volatility_absorbed"
    if proxy_key == "trend_down" or trend_direction == "downward":
        return "downtrend_low_volatility"
    if proxy_key == "trend_up" or trend_direction == "upward":
        return "uptrend_low_volatility"
    if proxy_key == "low_volatility" and volatility_state == "low":
        return "true_low_volatility_low_amplitude"
    if proxy_key == "neutral":
        return "neutral_chop_boundary"
    if proxy_key == "low_volatility":
        return "low_volatility_state_boundary"
    return "other_low_volatility_boundary"


def _build_low_volatility_bucket_taxonomy_review(
    *,
    low_vol: pd.DataFrame,
    proxy_low_vol: pd.Series,
    total_low_vol: int,
    config: ValidationConfig | None = None,
    actual_turn_dates: list[pd.Timestamp] | None = None,
) -> dict[str, Any]:
    class_rules = {
        "true_low_volatility_low_amplitude": "semantic_proxy=low_volatility 且 market_volatility_state=low。",
        "neutral_chop_boundary": "semantic_proxy=neutral，代表更像中性震荡边界。",
        "downtrend_low_volatility": "semantic_proxy=trend_down 或 market_trend_direction=downward。",
        "uptrend_low_volatility": "semantic_proxy=trend_up 或 market_trend_direction=upward。",
        "high_volatility_absorbed": "semantic_proxy=high_volatility 或 market_volatility_state=high。",
        "low_volatility_state_boundary": "semantic_proxy=low_volatility 但波动状态不是 low。",
        "other_low_volatility_boundary": "不落入以上稳定类别的低波桶样本。",
    }
    if total_low_vol <= 0:
        return {
            "status": "not_enough_low_volatility_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "taxonomy_version": "low_volatility_bucket_taxonomy_v1",
            "sample_count": 0,
            "class_rules": class_rules,
            "classes": [],
            "dominant_class": None,
            "future_performance_by_taxonomy_class": {},
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    working = low_vol.copy()
    aligned_proxy = proxy_low_vol.reindex(working.index).astype("object")
    working["_semantic_proxy_environment"] = aligned_proxy
    working["_taxonomy_class"] = [
        _low_volatility_bucket_taxonomy_class(row, str(aligned_proxy.loc[idx]))
        for idx, row in working.iterrows()
    ]
    taxonomy_labels = working["_taxonomy_class"].astype("object")
    low_confidence = (
        pd.to_numeric(working["market_env_confidence"], errors="coerce").lt(0.35).fillna(False)
        if "market_env_confidence" in working.columns
        else pd.Series(False, index=working.index)
    )
    turn_overlap = (
        _build_turn_overlap_mask(
            working,
            actual_turn_dates=list(actual_turn_dates or []),
            config=config,
        )
        if config is not None and "trade_date" in working.columns
        else pd.Series(False, index=working.index)
    )
    rows: list[dict[str, Any]] = []
    calendar_year_rows: list[dict[str, Any]] = []
    for class_name, group in working.groupby("_taxonomy_class", dropna=False):
        group_index = group.index
        sample_count = int(len(group))
        rows.append(
            {
                "class_name": str(class_name),
                "sample_count": sample_count,
                "share_within_predicted_low_volatility": float(sample_count / total_low_vol),
                "semantic_proxy_distribution": _distribution(group["_semantic_proxy_environment"]),
                "market_trend_direction_distribution": _distribution(
                    group["market_trend_direction"] if "market_trend_direction" in group.columns else pd.Series(dtype=object)
                ),
                "market_volatility_state_distribution": _distribution(
                    group["market_volatility_state"] if "market_volatility_state" in group.columns else pd.Series(dtype=object)
                ),
                "low_confidence_rate": (
                    float(low_confidence.loc[group_index].mean()) if len(group_index) else None
                ),
                "turn_overlap_rate": (
                    float(turn_overlap.loc[group_index].mean()) if len(group_index) else None
                ),
                "market_trend_strength_mean": _mean_if_present(group, "market_trend_strength"),
                "market_trend_strength_median": _median_if_present(group, "market_trend_strength"),
                "market_env_confidence_mean": _mean_if_present(group, "market_env_confidence"),
                "market_env_confidence_median": _median_if_present(group, "market_env_confidence"),
                "drawdown_from_60d_high_mean": _mean_if_present(group, "drawdown_from_60d_high"),
                "drawdown_from_60d_high_median": _median_if_present(group, "drawdown_from_60d_high"),
                "rally_from_60d_low_mean": _mean_if_present(group, "rally_from_60d_low"),
                "rally_from_60d_low_median": _median_if_present(group, "rally_from_60d_low"),
                "rsi_5d_change_mean": _mean_if_present(group, "rsi_5d_change"),
                "rsi_5d_change_median": _median_if_present(group, "rsi_5d_change"),
            }
        )
    working["_calendar_year"] = pd.to_datetime(working["trade_date"], errors="coerce").dt.year.astype("Int64")
    for (year, class_name), group in working.dropna(subset=["_calendar_year"]).groupby(
        ["_calendar_year", "_taxonomy_class"],
        dropna=False,
    ):
        group_index = group.index
        row: dict[str, Any] = {
            "period_type": "calendar_year",
            "period": str(int(year)),
            "class_name": str(class_name),
            "sample_count": int(len(group)),
            "turn_overlap_rate": float(turn_overlap.loc[group_index].mean()) if len(group_index) else None,
            "low_confidence_rate": float(low_confidence.loc[group_index].mean()) if len(group_index) else None,
        }
        for horizon in config.future_horizons if config is not None else (5, 10, 20):
            ret_col = f"future_{int(horizon)}d_return"
            dd_col = f"future_{int(horizon)}d_max_drawdown"
            vol_col = f"future_{int(horizon)}d_volatility"
            ret = pd.to_numeric(group[ret_col], errors="coerce").dropna() if ret_col in group.columns else pd.Series(dtype=float)
            dd = pd.to_numeric(group[dd_col], errors="coerce").dropna() if dd_col in group.columns else pd.Series(dtype=float)
            vol = pd.to_numeric(group[vol_col], errors="coerce").dropna() if vol_col in group.columns else pd.Series(dtype=float)
            row[f"future_{int(horizon)}d_return_mean"] = float(ret.mean()) if not ret.empty else None
            row[f"future_{int(horizon)}d_max_drawdown_mean"] = float(dd.mean()) if not dd.empty else None
            row[f"future_{int(horizon)}d_volatility_mean"] = float(vol.mean()) if not vol.empty else None
        calendar_year_rows.append(row)
    rows = sorted(rows, key=lambda item: int(item.get("sample_count") or 0), reverse=True)
    calendar_year_rows = sorted(
        calendar_year_rows,
        key=lambda item: (str(item.get("period") or ""), str(item.get("class_name") or "")),
    )
    dominant_class = rows[0] if rows else None
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "taxonomy_version": "low_volatility_bucket_taxonomy_v1",
        "business_question": "predicted low_volatility 内部到底是真低波、震荡中性、低波下跌，还是吸收了高波样本。",
        "sample_count": total_low_vol,
        "class_rules": class_rules,
        "classes": rows,
        "dominant_class": dominant_class,
        "calendar_year_stability": calendar_year_rows,
        "future_performance_by_taxonomy_class": (
            _summarize_future_by_label(working, taxonomy_labels, config.future_horizons)
            if config is not None
            else {}
        ),
        "candidate_verdict": (
            "该画像只说明 low_volatility 桶内部语义混合程度；"
            "不能直接作为正式标签拆分、训练标签变更或交易信号。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_boundary_confidence_review(
    *,
    low_vol: pd.DataFrame,
    proxy_low_vol: pd.Series,
    total_low_vol: int,
    config: ValidationConfig,
    actual_turn_dates: list[pd.Timestamp],
) -> dict[str, Any]:
    base = {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "low_volatility_boundary_confidence_review_v1",
        "business_question": (
            "predicted low_volatility 是否应拆成真实低波与低波边界不确定，"
            "并回到置信度/标签边界治理。"
        ),
        "low_confidence_threshold": float(config.low_confidence_threshold),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    if total_low_vol <= 0:
        return {
            "status": "not_enough_low_volatility_samples",
            **base,
            "sample_count": 0,
            "true_low_volatility_count": 0,
            "true_low_volatility_share": None,
            "boundary_uncertain_count": 0,
            "boundary_uncertain_share": None,
            "low_confidence_count": 0,
            "low_confidence_share": None,
            "medium_volatility_count": 0,
            "medium_volatility_share": None,
            "semantic_mismatch_count": 0,
            "semantic_mismatch_share": None,
            "turn_overlap_count": 0,
            "turn_overlap_share": None,
            "semantic_proxy_distribution_within_boundary": {},
            "volatility_state_distribution_within_boundary": {},
            "trend_direction_distribution_within_boundary": {},
            "confidence_mean_within_boundary": None,
            "confidence_mean_within_true_low_volatility": None,
            "candidate_expression_options": [],
            "recommended_next_step": "wait_for_low_volatility_samples",
        }

    working = low_vol.copy()
    aligned_proxy = proxy_low_vol.reindex(working.index).map(_normalize_env_label)
    confidence = (
        pd.to_numeric(working["market_env_confidence"], errors="coerce")
        if "market_env_confidence" in working.columns
        else pd.Series(np.nan, index=working.index)
    )
    volatility_state = (
        working["market_volatility_state"].astype(str)
        if "market_volatility_state" in working.columns
        else pd.Series("unknown", index=working.index, dtype=object)
    )
    low_confidence = confidence.lt(float(config.low_confidence_threshold)).fillna(False)
    medium_volatility = volatility_state.eq("medium")
    true_low_volatility = aligned_proxy.eq("low_volatility") & volatility_state.eq("low") & ~low_confidence
    semantic_mismatch = aligned_proxy.ne("low_volatility")
    turn_overlap = _build_turn_overlap_mask(
        working,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    boundary_uncertain = low_confidence & (medium_volatility | semantic_mismatch | turn_overlap)
    boundary_group = working.loc[boundary_uncertain]
    true_group = working.loc[true_low_volatility]
    boundary_count = int(boundary_uncertain.sum())
    true_count = int(true_low_volatility.sum())
    boundary_share = float(boundary_count / total_low_vol)
    true_share = float(true_count / total_low_vol)
    status = "boundary_candidate_observing"
    if boundary_share >= 0.50:
        status = "boundary_uncertain_dominant"
    elif boundary_share >= 0.30:
        status = "boundary_uncertain_material"
    return {
        "status": status,
        **base,
        "sample_count": total_low_vol,
        "true_low_volatility_count": true_count,
        "true_low_volatility_share": true_share,
        "boundary_uncertain_count": boundary_count,
        "boundary_uncertain_share": boundary_share,
        "low_confidence_count": int(low_confidence.sum()),
        "low_confidence_share": float(low_confidence.mean()) if total_low_vol else None,
        "medium_volatility_count": int(medium_volatility.sum()),
        "medium_volatility_share": float(medium_volatility.mean()) if total_low_vol else None,
        "semantic_mismatch_count": int(semantic_mismatch.sum()),
        "semantic_mismatch_share": float(semantic_mismatch.mean()) if total_low_vol else None,
        "turn_overlap_count": int(turn_overlap.sum()),
        "turn_overlap_share": float(turn_overlap.mean()) if total_low_vol else None,
        "semantic_proxy_distribution_within_boundary": _distribution(aligned_proxy.loc[boundary_uncertain]),
        "volatility_state_distribution_within_boundary": (
            _distribution(boundary_group["market_volatility_state"])
            if "market_volatility_state" in boundary_group.columns
            else {}
        ),
        "trend_direction_distribution_within_boundary": (
            _distribution(boundary_group["market_trend_direction"])
            if "market_trend_direction" in boundary_group.columns
            else {}
        ),
        "confidence_mean_within_boundary": _mean_if_present(boundary_group, "market_env_confidence"),
        "confidence_mean_within_true_low_volatility": _mean_if_present(true_group, "market_env_confidence"),
        "candidate_expression_options": [
            {
                "candidate_expression": "true_low_volatility_readonly",
                "source_rule": "semantic_proxy=low_volatility and volatility_state=low and not low_confidence",
                "sample_count": true_count,
                "human_read": "更像真实低波的稳定低振幅样本；当前只读，不替换正式标签。",
            },
            {
                "candidate_expression": "low_volatility_boundary_uncertain_readonly",
                "source_rule": "low_confidence and (medium_volatility or semantic_mismatch or turn_overlap)",
                "sample_count": boundary_count,
                "human_read": "低波桶里的边界不确定样本；应回到标签边界/置信度校准，不是交易信号。",
            },
        ],
        "recommended_next_step": (
            "return_to_low_volatility_boundary_and_confidence_calibration"
            if boundary_share >= 0.30
            else "keep_observing_low_volatility_boundary"
        ),
        "ai_read": (
            "若 boundary_uncertain 占比高，说明 low_volatility 不是单纯低波阶段，"
            "而是混入低置信、medium 波动、语义错配或转折上下文。"
        ),
    }


def _build_low_volatility_mapping_review(
    *,
    merged: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    config: ValidationConfig,
    actual_turn_dates: list[pd.Timestamp],
) -> dict[str, Any]:
    low_vol = merged.loc[predicted == "low_volatility"].copy()
    total_low_vol = int(len(low_vol))
    if total_low_vol <= 0:
        return {
            "status": "not_enough_low_volatility_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": 0,
            "absorbed_non_low_volatility_count": 0,
            "absorbed_non_low_volatility_rate": None,
            "dominant_absorbed_proxy": None,
            "by_semantic_proxy": [],
            "low_volatility_bucket_taxonomy_review": _build_low_volatility_bucket_taxonomy_review(
                low_vol=low_vol,
                proxy_low_vol=pd.Series(dtype=object),
                total_low_vol=0,
                config=config,
                actual_turn_dates=actual_turn_dates,
            ),
            "low_volatility_boundary_confidence_review": _build_low_volatility_boundary_confidence_review(
                low_vol=low_vol,
                proxy_low_vol=pd.Series(dtype=object),
                total_low_vol=0,
                config=config,
                actual_turn_dates=actual_turn_dates,
            ),
            "low_volatility_vs_neutral_boundary_review": {
                "status": "not_enough_low_volatility_samples",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "business_question": "当前 low_volatility 大量吸收 neutral 时，二者边界是否应先作为只读表达候选复核。",
                "neutral_absorption_profile": None,
                "true_low_volatility_profile": None,
                "neutral_vs_true_low_volatility_delta": {},
                "candidate_expression_options": [
                    {
                        "candidate_expression": "calm_neutral",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                    {
                        "candidate_expression": "low_volatility_trend_up",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                    {
                        "candidate_expression": "low_volatility_trend_down",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                    {
                        "candidate_expression": "low_volatility_range",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                ],
                "candidate_verdict": "样本不足，不能判断低波 vs 中性震荡边界，也不能修改正式标签映射。",
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            },
            "candidate_interpretation": (
                "当前样本没有 predicted low_volatility，无法复核低波吸收；"
                "这不能直接作为正式标签规则，也不代表正式标签映射已可变更。"
            ),
            "next_action": "等待或扩大样本后再复核 low_volatility 标签映射。",
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    proxy_low_vol = proxy.loc[low_vol.index]
    taxonomy_review = _build_low_volatility_bucket_taxonomy_review(
        low_vol=low_vol,
        proxy_low_vol=proxy_low_vol,
        total_low_vol=total_low_vol,
        config=config,
        actual_turn_dates=actual_turn_dates,
    )
    rows: list[dict[str, Any]] = []
    for proxy_label, group in low_vol.groupby(proxy_low_vol, dropna=False):
        proxy_key = str(proxy_label)
        sample_count = int(len(group))
        rows.append(
            {
                "proxy_environment": proxy_key,
                "sample_count": sample_count,
                "share_within_predicted_low_volatility": float(sample_count / total_low_vol),
                "market_trend_direction_distribution": _distribution(
                    group["market_trend_direction"] if "market_trend_direction" in group.columns else pd.Series(dtype=object)
                ),
                "market_volatility_state_distribution": _distribution(
                    group["market_volatility_state"] if "market_volatility_state" in group.columns else pd.Series(dtype=object)
                ),
                "market_trend_strength_mean": _mean_if_present(group, "market_trend_strength"),
                "market_env_confidence_mean": _mean_if_present(group, "market_env_confidence"),
                "drawdown_from_60d_high_mean": _mean_if_present(group, "drawdown_from_60d_high"),
                "rally_from_60d_low_mean": _mean_if_present(group, "rally_from_60d_low"),
                "rsi_5d_change_mean": _mean_if_present(group, "rsi_5d_change"),
            }
        )
    rows = sorted(rows, key=lambda item: int(item.get("sample_count") or 0), reverse=True)
    absorbed = [item for item in rows if str(item.get("proxy_environment") or "") != "low_volatility"]
    absorbed_count = int(sum(int(item.get("sample_count") or 0) for item in absorbed))
    row_by_proxy = {str(item.get("proxy_environment") or ""): item for item in rows}
    neutral_row = row_by_proxy.get("neutral")
    low_volatility_row = row_by_proxy.get("low_volatility")
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "low_volatility 是否是过宽表达桶，吸收了趋势、高波或中性市场状态。",
        "sample_count": total_low_vol,
        "absorbed_non_low_volatility_count": absorbed_count,
        "absorbed_non_low_volatility_rate": float(absorbed_count / total_low_vol),
        "dominant_absorbed_proxy": absorbed[0] if absorbed else None,
        "by_semantic_proxy": rows,
        "low_volatility_bucket_taxonomy_review": taxonomy_review,
        "low_volatility_boundary_confidence_review": _build_low_volatility_boundary_confidence_review(
            low_vol=low_vol,
            proxy_low_vol=proxy_low_vol,
            total_low_vol=total_low_vol,
            config=config,
            actual_turn_dates=actual_turn_dates,
        ),
        "low_volatility_vs_neutral_boundary_review": {
            "status": "candidate_observing" if neutral_row else "neutral_absorption_not_dominant",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "business_question": "当前 low_volatility 大量吸收 neutral 时，二者边界是否应先作为只读表达候选复核。",
            "neutral_absorption_profile": neutral_row,
            "true_low_volatility_profile": low_volatility_row,
            "neutral_vs_true_low_volatility_delta": _numeric_profile_delta(
                left=neutral_row,
                right=low_volatility_row,
                keys=(
                    "market_trend_strength_mean",
                    "market_env_confidence_mean",
                    "drawdown_from_60d_high_mean",
                    "rally_from_60d_low_mean",
                    "rsi_5d_change_mean",
                ),
            ),
            "candidate_expression_options": [
                {
                    "candidate_expression": "calm_neutral",
                    "human_read": "低波桶里方向不强、趋势不连续的中性震荡，只能先作为解释字段观察。",
                    "source_hint": "predicted_low_volatility_with_neutral_semantic_proxy",
                },
                {
                    "candidate_expression": "low_volatility_trend_up",
                    "human_read": "低波桶里仍有上行趋势结构的样本，优先看趋势方向、60日高位距离和RSI变化。",
                    "source_hint": "predicted_low_volatility_with_trend_up_semantic_proxy",
                },
                {
                    "candidate_expression": "low_volatility_trend_down",
                    "human_read": "低波桶里仍有下行趋势结构的样本，优先看趋势方向、60日回撤和反弹力度。",
                    "source_hint": "predicted_low_volatility_with_trend_down_semantic_proxy",
                },
                {
                    "candidate_expression": "low_volatility_range",
                    "human_read": "真正低波但方向未分明的窄幅震荡，可继续和 calm_neutral 做只读边界对照。",
                    "source_hint": "predicted_low_volatility_with_low_volatility_semantic_proxy",
                },
            ],
            "candidate_verdict": (
                "当前只支持把 low_volatility 拆成更清晰的只读候选表达；"
                "不支持直接修改正式标签映射。若后续候选能提升语义一致率、降低低波吸收错配、减少短状态段，"
                "仍需先进入 bounded_responsibility_transfer 评审。"
            ),
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "candidate_interpretation": (
            "`low_volatility_proxy_remap_readonly` 只能证明当前标签桶过宽；"
            "因为它使用语义代理做诊断重映射，不能直接作为正式标签规则。"
        ),
        "next_action": (
            "若吸收主要来自 trend_up/trend_down，应优先补趋势持续/MA结构字段；"
            "若吸收主要来自 high_volatility，应优先复核波动分位或阈值映射。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_trend_down_neutral_boundary_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    source_trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    source_status = str(source_trace.get("status") or "")
    all_rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
    for symbol, frame in frames_by_symbol.items():
        rows = _probability_boundary_rows_for_frame(
            frame,
            index_symbol=str(symbol),
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
        all_rows.extend(rows)
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "candidate_observing" if rows else "no_target_boundary_rows",
                "profile": _boundary_fact_profile(rows),
                "top_boundary_pairs": [
                    {"pair": key, "sample_count": int(value)}
                    for key, value in sorted(
                        _distribution(pd.Series([row["boundary_pair"] for row in rows])).items(),
                        key=lambda item: (-int(item[1]), item[0]),
                    )[:8]
                ],
            }
        )
    family_rows: list[dict[str, Any]] = []
    for family in ("low_volatility_vs_trend_down", "low_volatility_vs_neutral"):
        family_rows.append(
            {
                "boundary_family": family,
                "profile": _boundary_fact_profile(
                    [row for row in all_rows if row.get("boundary_family") == family]
                ),
            }
        )
    status = "candidate_observing" if all_rows else "no_target_boundary_rows"
    if source_status and source_status != "complete":
        status = "source_trace_missing"
    return {
        "review_version": "low_volatility_trend_down_neutral_boundary_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_traceability_status": source_status or None,
        "target_boundary_pairs": [
            "low_volatility->trend_down",
            "trend_down->low_volatility",
            "low_volatility->neutral",
            "neutral->low_volatility",
        ],
        "boundary_rows": family_rows,
        "overall_profile": _boundary_fact_profile(all_rows),
        "by_index": by_index,
        "recommended_next_step": (
            "优先复核 low_volatility 与 trend_down/neutral 的标签边界和特征表达；"
            "不要直接调交易阈值或取消风险保护。"
            if all_rows
            else "未发现目标概率压平边界；先确认 trace 和 probability_distribution 是否完整。"
        ),
        "non_model_prediction_source_policy_read": {
            "business_position": (
                "非模型预测来源不是可靠业务判断，只能作为显式降级或失败证据；"
                "不应被下游当成正常 MarketEnv 能力。"
            ),
            "recommended_policy": (
                "短期保留可观测非模型预测来源，长期改为 model_unavailable_or_low_reliability，"
                "并由交易/RL消费者按不可交易或低可信处理。"
            ),
            "must_not_do": [
                "do_not_silently_convert_non_model_source_to_normal_environment",
                "do_not_train_rl_on_non_model_source_as_ground_truth",
                "do_not_use_non_model_source_as_team_gate_or_position_signal",
            ],
        },
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板只解释低波、下跌、震荡之间的概率压平边界；"
            "future 字段只用于历史验证，不能反向定义当天状态。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_boundary_feature_expression_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_trend_down_neutral_boundary_review")
        if isinstance(report.get("low_volatility_trend_down_neutral_boundary_review"), dict)
        else {}
    )
    rows = boundary.get("boundary_rows") if isinstance(boundary.get("boundary_rows"), list) else []
    profile_by_family: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        family = str(row.get("boundary_family") or "")
        profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
        if family and profile:
            profile_by_family[family] = profile
    down = profile_by_family.get("low_volatility_vs_trend_down")
    neutral = profile_by_family.get("low_volatility_vs_neutral")
    feature_specs = [
        ("drawdown_from_60d_high_mean", "location_axis", "回撤位置"),
        ("rally_from_60d_low_mean", "location_axis", "低位反弹"),
        ("rsi_5d_change_mean", "trend_axis", "短期动量"),
        ("market_trend_strength_mean", "trend_axis", "趋势强度"),
        ("volatility_percentile_mean", "volatility_axis", "波动分位"),
        ("volatility_ratio_mean", "volatility_axis", "波动比率"),
        ("top2_margin_mean", "confidence_stability_axis", "概率边界间隔"),
    ]
    separation_rows: list[dict[str, Any]] = []
    axis_scores: dict[str, float] = {}
    if isinstance(down, dict) and isinstance(neutral, dict):
        for key, axis, human_name in feature_specs:
            down_value = _safe_float(down.get(key))
            neutral_value = _safe_float(neutral.get(key))
            delta = (
                float(down_value - neutral_value)
                if down_value is not None and neutral_value is not None
                else None
            )
            separation_strength = abs(float(delta)) if delta is not None else None
            if separation_strength is not None:
                axis_scores[axis] = float(axis_scores.get(axis, 0.0) + separation_strength)
            separation_rows.append(
                {
                    "feature_name": key,
                    "human_name": human_name,
                    "axis": axis,
                    "low_volatility_vs_trend_down_value": down_value,
                    "low_volatility_vs_neutral_value": neutral_value,
                    "delta_trend_down_minus_neutral": delta,
                    "separation_strength": separation_strength,
                    "read": (
                        "有区分度，可优先保留为边界解释特征。"
                        if separation_strength is not None and separation_strength >= 0.03
                        else "区分度偏弱，只能作为辅助解释。"
                    ),
                }
            )
    recommended_focus = (
        max(axis_scores.items(), key=lambda item: (float(item[1]), str(item[0])))[0]
        if axis_scores
        else "evidence_gap"
    )
    status = "candidate_observing" if separation_rows else "no_boundary_profiles"
    return {
        "review_version": "low_volatility_boundary_feature_expression_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": boundary.get("review_version"),
        "source_status": boundary.get("status"),
        "source_traceability_status": boundary.get("source_traceability_status"),
        "feature_profile_read": "index_core_v5_existing_features_only",
        "feature_separation_rows": sorted(
            separation_rows,
            key=lambda row: (
                -float(row.get("separation_strength") or 0.0),
                str(row.get("feature_name") or ""),
            ),
        ),
        "axis_separation_scores": dict(sorted(axis_scores.items())),
        "recommended_expression_focus": recommended_focus,
        "recommended_next_step": (
            "优先沿位置/趋势表达拆低波下跌与低波震荡/反弹边界；"
            "仍保持只读，不新增训练特征或正式标签。"
            if recommended_focus in {"location_axis", "trend_axis"}
            else "先补足边界画像证据，再决定是否进入特征表达专项。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板只比较现有 index_core_v5 特征在两类低波边界上的区分度；"
            "不是新增特征方案，也不是正式标签拆分。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_feature_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_trend_label_boundary_repair_plan_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_trend_down_neutral_boundary_review")
        if isinstance(report.get("low_volatility_trend_down_neutral_boundary_review"), dict)
        else {}
    )
    feature = (
        report.get("low_volatility_boundary_feature_expression_review")
        if isinstance(report.get("low_volatility_boundary_feature_expression_review"), dict)
        else {}
    )
    boundary_rows = boundary.get("boundary_rows") if isinstance(boundary.get("boundary_rows"), list) else []
    profile_by_family: dict[str, dict[str, Any]] = {}
    for row in boundary_rows:
        if not isinstance(row, dict):
            continue
        family = str(row.get("boundary_family") or "")
        profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
        if family:
            profile_by_family[family] = profile

    down_profile = profile_by_family.get("low_volatility_vs_trend_down") or {}
    neutral_profile = profile_by_family.get("low_volatility_vs_neutral") or {}
    down_count = int(down_profile.get("sample_count") or 0)
    neutral_count = int(neutral_profile.get("sample_count") or 0)
    recommended_focus = str(feature.get("recommended_expression_focus") or "")

    repair_rows: list[dict[str, Any]] = []
    if down_count > 0:
        repair_rows.append(
            {
                "candidate_id": "downtrend_low_volatility_boundary_readonly",
                "source_boundary_family": "low_volatility_vs_trend_down",
                "sample_count": down_count,
                "boundary_action": "split_low_volatility_when_trend_down_evidence_is_dominant",
                "human_read": (
                    "低波和下跌打平时，优先按趋势下行边界观察，不能读成安全低波。"
                ),
                "evidence": {
                    "market_trend_direction_distribution": down_profile.get(
                        "market_trend_direction_distribution"
                    ),
                    "rsi_5d_change_mean": down_profile.get("rsi_5d_change_mean"),
                    "drawdown_from_60d_high_mean": down_profile.get(
                        "drawdown_from_60d_high_mean"
                    ),
                    "semantic_mismatch_rate": down_profile.get("semantic_mismatch_rate"),
                    "low_confidence_rate": down_profile.get("low_confidence_rate"),
                },
                "formal_status": "research_only_not_a_label",
            }
        )
    if neutral_count > 0:
        repair_rows.append(
            {
                "candidate_id": "rebound_or_calm_neutral_low_volatility_boundary_readonly",
                "source_boundary_family": "low_volatility_vs_neutral",
                "sample_count": neutral_count,
                "boundary_action": "separate_neutral_or_rebound_context_from_safe_low_volatility",
                "human_read": (
                    "低波和震荡打平时，优先区分反弹/震荡低波，不能直接当作低风险环境。"
                ),
                "evidence": {
                    "market_trend_direction_distribution": neutral_profile.get(
                        "market_trend_direction_distribution"
                    ),
                    "rally_from_60d_low_mean": neutral_profile.get("rally_from_60d_low_mean"),
                    "drawdown_from_60d_high_mean": neutral_profile.get(
                        "drawdown_from_60d_high_mean"
                    ),
                    "semantic_mismatch_rate": neutral_profile.get("semantic_mismatch_rate"),
                    "low_confidence_rate": neutral_profile.get("low_confidence_rate"),
                },
                "formal_status": "research_only_not_a_label",
            }
        )

    status = "candidate_plan_ready" if repair_rows and recommended_focus == "trend_axis" else "candidate_observing"
    if not repair_rows:
        status = "no_boundary_profiles"
    if recommended_focus and recommended_focus not in {"trend_axis", "location_axis"}:
        recommended_action = "keep_observing_before_label_boundary_repair"
    elif down_count >= neutral_count and down_count > 0:
        recommended_action = "prioritize_downtrend_low_volatility_boundary"
    elif neutral_count > 0:
        recommended_action = "prioritize_neutral_rebound_low_volatility_boundary"
    else:
        recommended_action = "evidence_gap"

    return {
        "review_version": "low_volatility_trend_label_boundary_repair_plan_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_reviews": {
            "boundary_review_version": boundary.get("review_version"),
            "boundary_review_status": boundary.get("status"),
            "feature_expression_review_version": feature.get("review_version"),
            "feature_expression_status": feature.get("status"),
            "recommended_expression_focus": recommended_focus or None,
        },
        "recommended_boundary_action": recommended_action,
        "repair_candidate_rows": repair_rows,
        "acceptance_checks": [
            "candidate_rows_only_use_same_day_or_past_features_for_classification_design",
            "future_return_and_drawdown_only_for_history_validation",
            "formal_promotion_requires_new_label_contract_version_manifest_and_consumer_review",
            "degraded_read_must_be_model_unavailable_or_low_reliability_not_normal_prediction",
        ],
        "degraded_read_policy": {
            "can_remove_as_normal_judgment": True,
            "runtime_change_in_this_review": False,
            "recommended_future_state": "model_unavailable_or_low_reliability",
            "business_read": "degraded read 只能表示模型能力不可用或低可靠，不能表示可交易环境。",
            "business_read_semantics": "readback_only_unreliable_capability_signal",
            "business_read_human_read": "这里只是在提醒当前 low-vol 读法不可信，不能把它当成可交易环境标签。",
        },
        "recommended_next_step": (
            "先做只读标签边界候选回放，验证 downtrend_low_volatility_boundary 与 "
            "rebound_or_calm_neutral_low_volatility_boundary 是否比当前 low_volatility 更稳定。"
            if repair_rows
            else "边界画像不足，先补 trace 完整样本再讨论标签修复。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板是下一步标签边界修复方案，不是正式标签变更；"
            "它只决定后续影子回放优先级。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_label_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_downtrend_boundary_shadow_replay_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    plan = (
        report.get("low_volatility_trend_label_boundary_repair_plan_review")
        if isinstance(report.get("low_volatility_trend_label_boundary_repair_plan_review"), dict)
        else {}
    )
    rows: list[dict[str, Any]] = []
    for symbol, frame in frames_by_symbol.items():
        for row in _probability_boundary_rows_for_frame(
            frame,
            index_symbol=str(symbol),
            low_confidence_threshold=float(config.low_confidence_threshold),
        ):
            boundary_family = str(row.get("boundary_family") or "")
            replay_row = {
                **row,
                "shadow_candidate_id": _downtrend_boundary_shadow_candidate_id(boundary_family),
                "classification_uses_future_data": False,
                "future_20d_return_validation_only": row.get("future_20d_return"),
                "future_20d_max_drawdown_validation_only": row.get("future_20d_max_drawdown"),
            }
            rows.append(replay_row)

    frame = _boundary_shadow_rows_to_frame(rows)
    full_summary = _summarize_boundary_shadow_frame(
        frame=frame,
        window_id="full_probability_boundary_rows",
        window_type="all_available_boundary_rows",
    )
    recent_window_rows: list[dict[str, Any]] = []
    if not frame.empty:
        recent_window_rows.append(
            _summarize_boundary_shadow_frame(
                frame=frame.tail(252),
                window_id="latest_252_boundary_rows",
                window_type="row_count_window",
            )
        )
        recent_window_rows.append(
            _summarize_boundary_shadow_frame(
                frame=frame.tail(120),
                window_id="latest_120_boundary_rows",
                window_type="row_count_window",
            )
        )
    calendar_year_rows: list[dict[str, Any]] = []
    if not frame.empty and "trade_date" in frame.columns:
        dated = frame.copy()
        dated["trade_date"] = pd.to_datetime(dated["trade_date"], errors="coerce")
        dated = dated.dropna(subset=["trade_date"])
        if not dated.empty:
            dated["calendar_year"] = dated["trade_date"].dt.year.astype(str)
            for year, group in dated.groupby("calendar_year", dropna=False):
                calendar_year_rows.append(
                    _summarize_boundary_shadow_frame(
                        frame=group,
                        window_id=str(year),
                        window_type="calendar_year",
                    )
                )

    metrics = _metrics_by_candidate_id(full_summary.get("candidate_metrics") or [])
    down = metrics.get("downtrend_low_volatility_boundary_readonly") or {}
    neutral = metrics.get("rebound_or_calm_neutral_low_volatility_boundary_readonly") or {}
    down_ret = _safe_float(down.get("future_20d_return_mean"))
    neutral_ret = _safe_float(neutral.get("future_20d_return_mean"))
    down_dd = _safe_float(down.get("future_20d_max_drawdown_mean"))
    neutral_dd = _safe_float(neutral.get("future_20d_max_drawdown_mean"))
    down_neg = _safe_float(down.get("future_20d_negative_return_rate"))
    neutral_neg = _safe_float(neutral.get("future_20d_negative_return_rate"))
    delta_summary = {
        "downtrend_minus_neutral_future_20d_return_mean_delta": (
            float(down_ret - neutral_ret) if down_ret is not None and neutral_ret is not None else None
        ),
        "downtrend_minus_neutral_future_20d_max_drawdown_mean_delta": (
            float(down_dd - neutral_dd) if down_dd is not None and neutral_dd is not None else None
        ),
        "downtrend_minus_neutral_negative_return_rate_delta": (
            float(down_neg - neutral_neg) if down_neg is not None and neutral_neg is not None else None
        ),
    }
    status = "shadow_replay_ready" if rows else "no_boundary_rows"
    if str(plan.get("recommended_boundary_action") or "") != "prioritize_downtrend_low_volatility_boundary":
        status = "plan_not_prioritizing_downtrend_boundary" if rows else status
    return {
        "review_version": "low_volatility_downtrend_boundary_shadow_replay_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_plan": {
            "review_version": plan.get("review_version"),
            "status": plan.get("status"),
            "recommended_boundary_action": plan.get("recommended_boundary_action"),
        },
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only_not_classification",
        "row_count_total": int(len(rows)),
        "candidate_metrics": full_summary.get("candidate_metrics") or [],
        "calendar_year_rows": calendar_year_rows,
        "recent_window_rows": recent_window_rows,
        "delta_summary": delta_summary,
        "validation_read": (
            "若 downtrend 候选的未来收益更差、负收益率更高或回撤更深，说明它有资格进入下一轮只读标签候选回放；"
            "若没有稳定分层，则停止把它推进正式标签。"
        ),
        "recommended_next_step": (
            "用同一候选进入逐日只读候选回放，检查年度稳定性和代表日期；仍不得接正式训练或交易。"
            if rows
            else "未获得概率边界样本，先补 trace 或 probability_distribution。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_label_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_low_volatility_downtrend_annual_reversal_rootcause_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    replay = (
        report.get("low_volatility_downtrend_boundary_shadow_replay_review")
        if isinstance(report.get("low_volatility_downtrend_boundary_shadow_replay_review"), dict)
        else {}
    )
    source_rows: list[dict[str, Any]] = []
    for row in replay.get("calendar_year_rows") or []:
        if isinstance(row, dict):
            source_rows.append({**row, "source_scope": "calendar_year"})
    for row in replay.get("recent_window_rows") or []:
        if isinstance(row, dict):
            source_rows.append({**row, "source_scope": "recent_window"})

    target_rows: list[dict[str, Any]] = []
    rootcause_counts: dict[str, int] = {}
    for row in source_rows:
        down = _candidate_metric_from_summary(row, "downtrend_low_volatility_boundary_readonly")
        neutral = _candidate_metric_from_summary(
            row,
            "rebound_or_calm_neutral_low_volatility_boundary_readonly",
        )
        if not down or not neutral:
            continue
        down_count = int(down.get("sample_count") or 0)
        neutral_count = int(neutral.get("sample_count") or 0)
        down_ret = _safe_float(down.get("future_20d_return_mean"))
        neutral_ret = _safe_float(neutral.get("future_20d_return_mean"))
        down_median = _safe_float(down.get("future_20d_return_median"))
        down_dd = _safe_float(down.get("future_20d_max_drawdown_mean"))
        neutral_dd = _safe_float(neutral.get("future_20d_max_drawdown_mean"))
        down_neg = _safe_float(down.get("future_20d_negative_return_rate"))
        neutral_neg = _safe_float(neutral.get("future_20d_negative_return_rate"))
        return_delta = (
            float(down_ret - neutral_ret)
            if down_ret is not None and neutral_ret is not None
            else None
        )
        drawdown_delta = (
            float(down_dd - neutral_dd)
            if down_dd is not None and neutral_dd is not None
            else None
        )
        negative_delta = (
            float(down_neg - neutral_neg)
            if down_neg is not None and neutral_neg is not None
            else None
        )
        rootcauses: list[str] = []
        if down_count < 30:
            rootcauses.append("downtrend_sample_too_sparse")
        if neutral_count < 30:
            rootcauses.append("neutral_reference_sample_too_sparse")
        if return_delta is not None and return_delta > 0:
            rootcauses.append("downtrend_mean_return_not_worse")
        if down_ret is not None and down_median is not None and down_ret > 0 and down_median < 0:
            rootcauses.append("positive_mean_negative_median_extreme_tail")
        if drawdown_delta is not None and drawdown_delta < 0:
            rootcauses.append("downtrend_drawdown_worse_despite_return")
        if negative_delta is not None and negative_delta > 0:
            rootcauses.append("downtrend_negative_return_rate_higher")
        if return_delta is not None and return_delta > 0 and drawdown_delta is not None and drawdown_delta >= 0:
            rootcauses.append("candidate_direction_reversal_against_risk_hypothesis")
        if not rootcauses:
            rootcauses.append("no_material_reversal_in_period")

        for rootcause in rootcauses:
            rootcause_counts[rootcause] = int(rootcause_counts.get(rootcause, 0) + 1)
        target_rows.append(
            {
                "period_id": str(row.get("window_id") or ""),
                "period_type": str(row.get("window_type") or ""),
                "source_scope": str(row.get("source_scope") or ""),
                "downtrend_sample_count": down_count,
                "neutral_sample_count": neutral_count,
                "return_delta_downtrend_minus_neutral": return_delta,
                "drawdown_delta_downtrend_minus_neutral": drawdown_delta,
                "negative_return_rate_delta_downtrend_minus_neutral": negative_delta,
                "downtrend_return_mean": down_ret,
                "downtrend_return_median": down_median,
                "downtrend_drawdown_mean": down_dd,
                "neutral_return_mean": neutral_ret,
                "neutral_drawdown_mean": neutral_dd,
                "rootcauses": rootcauses,
                "human_read": (
                    "样本太少，不能证明候选稳定。"
                    if "downtrend_sample_too_sparse" in rootcauses
                    else "均值和回撤/负收益率冲突，只能作为风险提示，不能作为收益标签。"
                    if "downtrend_drawdown_worse_despite_return" in rootcauses
                    and "downtrend_mean_return_not_worse" in rootcauses
                    else "该窗口没有形成稳定反向根因。"
                ),
            }
        )

    reversal_rows = [
        row
        for row in target_rows
        if "downtrend_mean_return_not_worse" in (row.get("rootcauses") or [])
        or "downtrend_sample_too_sparse" in (row.get("rootcauses") or [])
        or "candidate_direction_reversal_against_risk_hypothesis" in (row.get("rootcauses") or [])
    ]
    status = "annual_reversal_rootcause_observed" if reversal_rows else "no_material_reversal"
    if not target_rows:
        status = "no_replay_period_rows"
    return {
        "review_version": "low_volatility_downtrend_annual_reversal_rootcause_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": replay.get("review_version"),
        "source_status": replay.get("status"),
        "target_period_rows": target_rows,
        "rootcause_counts": dict(
            sorted(rootcause_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "stability_read": {
            "stable_for_legacy_label": False,
            "reason": (
                "年度与近期窗口存在均值收益、回撤和样本数冲突；"
                "downtrend_low_volatility_boundary_readonly 只能保留为只读风险提示。"
            ),
            "fallback_read": (
                "degraded read 仍应读作模型不可用或低可靠的降级读取，不应参与解释年度反转。"
            ),
        },
        "recommended_next_step": (
            "停止推进正式标签；若继续，只能在只读层拆极端反弹尾部和样本稀疏窗口，"
            "并以年度稳定性作为退出条件。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_label_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_multi_index_low_volatility_boundary_confidence_review(
    by_symbol_report: dict[str, Any],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    proxy_totals: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        label_review = payload.get("label_quality_candidate_review")
        if not isinstance(label_review, dict):
            continue
        mapping = label_review.get("low_volatility_mapping_review")
        if not isinstance(mapping, dict):
            continue
        review = mapping.get("low_volatility_boundary_confidence_review")
        if not isinstance(review, dict):
            continue
        rows.append({"index_symbol": str(symbol), **review})
        for key, value in (review.get("semantic_proxy_distribution_within_boundary") or {}).items():
            proxy_totals[str(key)] = int(proxy_totals.get(str(key), 0) + int(value or 0))

    sample_total = int(sum(int(row.get("sample_count") or 0) for row in rows))
    true_total = int(sum(int(row.get("true_low_volatility_count") or 0) for row in rows))
    boundary_total = int(sum(int(row.get("boundary_uncertain_count") or 0) for row in rows))
    low_conf_total = int(sum(int(row.get("low_confidence_count") or 0) for row in rows))
    medium_total = int(sum(int(row.get("medium_volatility_count") or 0) for row in rows))
    mismatch_total = int(sum(int(row.get("semantic_mismatch_count") or 0) for row in rows))
    turn_total = int(sum(int(row.get("turn_overlap_count") or 0) for row in rows))
    boundary_share = float(boundary_total / sample_total) if sample_total > 0 else None
    status = "candidate_observing" if rows else "no_data"
    if boundary_share is not None and boundary_share >= 0.50:
        status = "boundary_uncertain_dominant"
    elif boundary_share is not None and boundary_share >= 0.30:
        status = "boundary_uncertain_material"
    return {
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "low_volatility_boundary_confidence_multi_index_review_v1",
        "index_count": int(len(rows)),
        "sample_count_total": sample_total,
        "true_low_volatility_count_total": true_total,
        "true_low_volatility_share": float(true_total / sample_total) if sample_total > 0 else None,
        "boundary_uncertain_count_total": boundary_total,
        "boundary_uncertain_share": boundary_share,
        "low_confidence_count_total": low_conf_total,
        "low_confidence_share": float(low_conf_total / sample_total) if sample_total > 0 else None,
        "medium_volatility_count_total": medium_total,
        "medium_volatility_share": float(medium_total / sample_total) if sample_total > 0 else None,
        "semantic_mismatch_count_total": mismatch_total,
        "semantic_mismatch_share": float(mismatch_total / sample_total) if sample_total > 0 else None,
        "turn_overlap_count_total": turn_total,
        "turn_overlap_share": float(turn_total / sample_total) if sample_total > 0 else None,
        "semantic_proxy_distribution_within_boundary": dict(
            sorted(proxy_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "by_index": [
            {
                "index_symbol": row.get("index_symbol"),
                "status": row.get("status"),
                "sample_count": row.get("sample_count"),
                "true_low_volatility_share": row.get("true_low_volatility_share"),
                "boundary_uncertain_share": row.get("boundary_uncertain_share"),
                "low_confidence_share": row.get("low_confidence_share"),
                "medium_volatility_share": row.get("medium_volatility_share"),
                "semantic_mismatch_share": row.get("semantic_mismatch_share"),
                "recommended_next_step": row.get("recommended_next_step"),
            }
            for row in rows
        ],
        "recommended_next_step": (
            "return_to_low_volatility_boundary_and_confidence_calibration"
            if boundary_share is not None and boundary_share >= 0.30
            else "keep_observing_low_volatility_boundary"
        ),
        "ai_read": (
            "跨指数复核 low_volatility 是否主要由真实低波组成，还是大量混入低置信、"
            "medium 波动、语义错配或转折上下文。该字段只指导标签边界/置信度治理。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_taxonomy_consensus_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    class_totals: dict[str, dict[str, Any]] = {}
    period_totals: dict[tuple[str, str], dict[str, Any]] = {}
    by_index: list[dict[str, Any]] = []
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        label_review = payload.get("label_quality_candidate_review")
        if not isinstance(label_review, dict):
            continue
        mapping = label_review.get("low_volatility_mapping_review")
        if not isinstance(mapping, dict):
            continue
        taxonomy = mapping.get("low_volatility_bucket_taxonomy_review")
        if not isinstance(taxonomy, dict):
            continue
        future_by_class = (
            taxonomy.get("future_performance_by_taxonomy_class")
            if isinstance(taxonomy.get("future_performance_by_taxonomy_class"), dict)
            else {}
        )
        for period_row in taxonomy.get("calendar_year_stability") or []:
            if not isinstance(period_row, dict):
                continue
            class_name = str(period_row.get("class_name") or "")
            period = str(period_row.get("period") or "")
            if not class_name or not period:
                continue
            bucket = period_totals.setdefault(
                (period, class_name),
                {
                    "period": period,
                    "class_name": class_name,
                    "sample_count": 0,
                    "index_count": 0,
                    "turn_overlap_rates": [],
                    "low_confidence_rates": [],
                    "future_5d_return_means": [],
                    "future_10d_return_means": [],
                    "future_20d_return_means": [],
                    "future_20d_max_drawdown_means": [],
                    "future_20d_volatility_means": [],
                },
            )
            bucket["sample_count"] = int(bucket.get("sample_count") or 0) + int(period_row.get("sample_count") or 0)
            bucket["index_count"] = int(bucket.get("index_count") or 0) + 1
            for key, target in (
                ("turn_overlap_rate", "turn_overlap_rates"),
                ("low_confidence_rate", "low_confidence_rates"),
                ("future_5d_return_mean", "future_5d_return_means"),
                ("future_10d_return_mean", "future_10d_return_means"),
                ("future_20d_return_mean", "future_20d_return_means"),
                ("future_20d_max_drawdown_mean", "future_20d_max_drawdown_means"),
                ("future_20d_volatility_mean", "future_20d_volatility_means"),
            ):
                parsed = _safe_float(period_row.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
        index_classes: list[dict[str, Any]] = []
        for item in taxonomy.get("classes") or []:
            if not isinstance(item, dict):
                continue
            class_name = str(item.get("class_name") or "")
            if not class_name:
                continue
            perf = future_by_class.get(class_name) if isinstance(future_by_class.get(class_name), dict) else {}
            bucket = class_totals.setdefault(
                class_name,
                {
                    "sample_count": 0,
                    "index_count": 0,
                    "turn_overlap_rates": [],
                    "low_confidence_rates": [],
                    "future_5d_return_means": [],
                    "future_10d_return_means": [],
                    "future_20d_return_means": [],
                    "future_20d_max_drawdown_means": [],
                    "future_20d_volatility_means": [],
                },
            )
            sample_count = int(item.get("sample_count") or 0)
            bucket["sample_count"] = int(bucket.get("sample_count") or 0) + sample_count
            bucket["index_count"] = int(bucket.get("index_count") or 0) + 1
            for key, target in (
                ("turn_overlap_rate", "turn_overlap_rates"),
                ("low_confidence_rate", "low_confidence_rates"),
            ):
                parsed = _safe_float(item.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
            for key, target in (
                ("future_5d_return_mean", "future_5d_return_means"),
                ("future_10d_return_mean", "future_10d_return_means"),
                ("future_20d_return_mean", "future_20d_return_means"),
                ("future_20d_max_drawdown_mean", "future_20d_max_drawdown_means"),
                ("future_20d_volatility_mean", "future_20d_volatility_means"),
            ):
                parsed = _safe_float(perf.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
            index_classes.append(
                {
                    "class_name": class_name,
                    "sample_count": sample_count,
                    "share_within_predicted_low_volatility": item.get(
                        "share_within_predicted_low_volatility"
                    ),
                    "turn_overlap_rate": item.get("turn_overlap_rate"),
                    "low_confidence_rate": item.get("low_confidence_rate"),
                    "future_20d_return_mean": perf.get("future_20d_return_mean"),
                    "future_20d_max_drawdown_mean": perf.get("future_20d_max_drawdown_mean"),
                    "future_20d_volatility_mean": perf.get("future_20d_volatility_mean"),
                }
            )
        if index_classes:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "taxonomy_version": taxonomy.get("taxonomy_version"),
                    "sample_count": taxonomy.get("sample_count"),
                    "dominant_class": (taxonomy.get("dominant_class") or {}).get("class_name")
                    if isinstance(taxonomy.get("dominant_class"), dict)
                    else None,
                    "classes": index_classes,
                }
            )

    class_rows: list[dict[str, Any]] = []
    for class_name, bucket in class_totals.items():
        class_rows.append(
            {
                "class_name": str(class_name),
                "sample_count": int(bucket.get("sample_count") or 0),
                "index_count": int(bucket.get("index_count") or 0),
                "turn_overlap_rate_mean": (
                    float(np.mean(bucket["turn_overlap_rates"])) if bucket["turn_overlap_rates"] else None
                ),
                "low_confidence_rate_mean": (
                    float(np.mean(bucket["low_confidence_rates"])) if bucket["low_confidence_rates"] else None
                ),
                "future_5d_return_mean": (
                    float(np.mean(bucket["future_5d_return_means"])) if bucket["future_5d_return_means"] else None
                ),
                "future_10d_return_mean": (
                    float(np.mean(bucket["future_10d_return_means"])) if bucket["future_10d_return_means"] else None
                ),
                "future_20d_return_mean": (
                    float(np.mean(bucket["future_20d_return_means"])) if bucket["future_20d_return_means"] else None
                ),
                "future_20d_max_drawdown_mean": (
                    float(np.mean(bucket["future_20d_max_drawdown_means"]))
                    if bucket["future_20d_max_drawdown_means"]
                    else None
                ),
                "future_20d_volatility_mean": (
                    float(np.mean(bucket["future_20d_volatility_means"]))
                    if bucket["future_20d_volatility_means"]
                    else None
                ),
            }
        )
    class_rows = sorted(class_rows, key=lambda row: int(row.get("sample_count") or 0), reverse=True)
    period_rows: list[dict[str, Any]] = []
    for (_period, _class_name), bucket in period_totals.items():
        period_rows.append(
            {
                "period_type": "calendar_year",
                "period": str(bucket.get("period") or ""),
                "class_name": str(bucket.get("class_name") or ""),
                "sample_count": int(bucket.get("sample_count") or 0),
                "index_count": int(bucket.get("index_count") or 0),
                "turn_overlap_rate_mean": (
                    float(np.mean(bucket["turn_overlap_rates"])) if bucket["turn_overlap_rates"] else None
                ),
                "low_confidence_rate_mean": (
                    float(np.mean(bucket["low_confidence_rates"])) if bucket["low_confidence_rates"] else None
                ),
                "future_5d_return_mean": (
                    float(np.mean(bucket["future_5d_return_means"])) if bucket["future_5d_return_means"] else None
                ),
                "future_10d_return_mean": (
                    float(np.mean(bucket["future_10d_return_means"])) if bucket["future_10d_return_means"] else None
                ),
                "future_20d_return_mean": (
                    float(np.mean(bucket["future_20d_return_means"])) if bucket["future_20d_return_means"] else None
                ),
                "future_20d_max_drawdown_mean": (
                    float(np.mean(bucket["future_20d_max_drawdown_means"]))
                    if bucket["future_20d_max_drawdown_means"]
                    else None
                ),
                "future_20d_volatility_mean": (
                    float(np.mean(bucket["future_20d_volatility_means"]))
                    if bucket["future_20d_volatility_means"]
                    else None
                ),
            }
        )
    period_rows = sorted(
        period_rows,
        key=lambda row: (str(row.get("period") or ""), int(row.get("sample_count") or 0)),
        reverse=True,
    )
    uptrend = next((row for row in class_rows if row.get("class_name") == "uptrend_low_volatility"), None)
    downtrend = next((row for row in class_rows if row.get("class_name") == "downtrend_low_volatility"), None)
    up_ret = _safe_float((uptrend or {}).get("future_20d_return_mean"))
    down_ret = _safe_float((downtrend or {}).get("future_20d_return_mean"))
    up_dd = _safe_float((uptrend or {}).get("future_20d_max_drawdown_mean"))
    down_dd = _safe_float((downtrend or {}).get("future_20d_max_drawdown_mean"))
    period_rows_for_candidates = [
        row
        for row in period_rows
        if str(row.get("class_name") or "") in {"uptrend_low_volatility", "downtrend_low_volatility"}
    ]
    periods_by_class: dict[str, list[dict[str, Any]]] = {}
    for row in period_rows_for_candidates:
        periods_by_class.setdefault(str(row.get("class_name") or ""), []).append(row)
    candidate_expression_rows: list[dict[str, Any]] = []
    for candidate_id, source_class, human_read in (
        (
            "low_volatility_uptrend_boundary_readonly",
            "uptrend_low_volatility",
            "低波桶里的上行趋势段；只读候选表达，不改变正式 low_volatility 标签。",
        ),
        (
            "low_volatility_downtrend_boundary_readonly",
            "downtrend_low_volatility",
            "低波桶里的下行趋势段；只读候选表达，不改变正式 low_volatility 标签。",
        ),
    ):
        source_row = next((row for row in class_rows if row.get("class_name") == source_class), None)
        if not isinstance(source_row, dict):
            candidate_expression_rows.append(
                {
                    "candidate_id": candidate_id,
                    "source_taxonomy_class": source_class,
                    "status": "no_source_class",
                    "sample_count": 0,
                    "index_count": 0,
                    "human_read": human_read,
                    "must_not_read_as": [
                        "rl_observation_change",
                        "trading_decision_change",
                        "team_gate_or_position_sizing_signal",
                    ],
                }
            )
            continue
        sample_count = int(source_row.get("sample_count") or 0)
        index_count = int(source_row.get("index_count") or 0)
        status = "candidate_observing"
        if index_count >= 3 and sample_count >= 100:
            status = "candidate_has_cross_index_evidence"
        candidate_expression_rows.append(
            {
                "candidate_id": candidate_id,
                "source_taxonomy_class": source_class,
                "status": status,
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "sample_count": sample_count,
                "index_count": index_count,
                "turn_overlap_rate_mean": source_row.get("turn_overlap_rate_mean"),
                "low_confidence_rate_mean": source_row.get("low_confidence_rate_mean"),
                "future_5d_return_mean": source_row.get("future_5d_return_mean"),
                "future_10d_return_mean": source_row.get("future_10d_return_mean"),
                "future_20d_return_mean": source_row.get("future_20d_return_mean"),
                "future_20d_max_drawdown_mean": source_row.get("future_20d_max_drawdown_mean"),
                "future_20d_volatility_mean": source_row.get("future_20d_volatility_mean"),
                "calendar_year_period_count": len(periods_by_class.get(source_class, [])),
                "human_read": human_read,
                "promotion_boundary": (
                    "后续若要进入正式标签或 RL 输入，必须另走 bounded_responsibility_transfer；"
                    "当前证据只支持只读候选表达评审。"
                ),
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    has_cross_index_sample_support = bool(
        uptrend
        and downtrend
        and int(uptrend.get("index_count") or 0) >= 3
        and int(downtrend.get("index_count") or 0) >= 3
        and int(uptrend.get("sample_count") or 0) >= 100
        and int(downtrend.get("sample_count") or 0) >= 100
    )
    has_cross_index_directional_separation = bool(
        up_ret is not None
        and down_ret is not None
        and up_dd is not None
        and down_dd is not None
        and up_ret > down_ret
        and up_dd > down_dd
    )
    return {
        "status": "candidate_observing" if class_rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "taxonomy_version": "low_volatility_bucket_taxonomy_v1",
        "index_count": int(len(by_index)),
        "class_consensus": class_rows,
        "by_index": by_index,
        "uptrend_vs_downtrend_delta": {
            "future_20d_return_mean_delta": (
                float(up_ret - down_ret) if up_ret is not None and down_ret is not None else None
            ),
            "future_20d_max_drawdown_mean_delta": (
                float(up_dd - down_dd) if up_dd is not None and down_dd is not None else None
            ),
            "human_read": "positive return delta means uptrend_low_volatility has higher future 20d return; less negative drawdown delta means smaller drawdown.",
        },
        "candidate_expression_review": {
            "status": "candidate_observing" if candidate_expression_rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "low_volatility_boundary_candidate_expression_review_v1",
            "business_question": (
                "是否值得把 low_volatility 桶里的上行/下行趋势段作为只读候选表达继续评审。"
            ),
            "candidates": candidate_expression_rows,
            "period_stability_review": {
                "status": "candidate_observing" if period_rows else "no_data",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "period_type": "calendar_year",
                "period_rows": [
                    row
                    for row in period_rows_for_candidates
                ],
                "human_read": "按日历年度复核候选表达是否跨时期稳定；这是只读稳定性证据，不是正式行情阶段定义。",
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            },
            "candidate_verdict": (
                "当前只支持只读候选表达评审；不得读作正式标签拆分、训练标签变更、"
                "RL observation、交易决策或 Team Gate 信号。"
            ),
            "minimal_candidate_rule_draft": {
                "status": "draft_observing",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "draft_version": "low_volatility_boundary_minimal_candidate_rule_v1",
                "business_question": "候选表达是否具备进入下一轮 bounded_responsibility_transfer 评审的最低证据。",
                "support_conditions": [
                    {
                        "condition_id": "cross_index_sample_support",
                        "rule": "uptrend/downtrend candidates each index_count >= 3 and sample_count >= 100",
                        "current_status": "pass" if has_cross_index_sample_support else "fail",
                    },
                    {
                        "condition_id": "cross_index_directional_separation",
                        "rule": "uptrend future_20d_return_mean > downtrend future_20d_return_mean and uptrend max_drawdown is less severe",
                        "current_status": (
                            "pass" if has_cross_index_directional_separation else "fail"
                        ),
                    },
                    {
                        "condition_id": "calendar_year_stability_not_proven",
                        "rule": "calendar-year rows must not be treated as formal stability proof until reviewed separately",
                        "current_status": "observe_only",
                    },
                ],
                "stop_conditions": [
                    "如果年度拆分显示收益/回撤方向反复反转，停止推进正式拆分。",
                    "如果只能解释收益均值，不能解释回撤或转折覆盖，停止推进正式拆分。",
                    "如果需要改变正式标签、RL observation、reward、action、label、订单、仓位或 Team Gate，立即停止并进入设计评审。",
                ],
                "recommended_next_step": (
                    "保留只读候选，下一轮只做更小范围的证据整理；暂不进入正式标签或 RL 接线。"
                ),
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            },
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "candidate_verdict": (
            "只读共识表用于判断 taxonomy 类别是否稳定有差异；"
            "不得直接作为正式标签拆分、RL observation、交易决策或 Team Gate 信号。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_label_governance_review(report: dict[str, Any]) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_boundary_confidence_review")
        if isinstance(report.get("low_volatility_boundary_confidence_review"), dict)
        else {}
    )
    taxonomy = (
        report.get("low_volatility_taxonomy_consensus_review")
        if isinstance(report.get("low_volatility_taxonomy_consensus_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    weak = (
        report.get("weak_supervision_label_candidate_review")
        if isinstance(report.get("weak_supervision_label_candidate_review"), dict)
        else {}
    )
    paired = (
        report.get("market_env_label_candidate_paired_review")
        if isinstance(report.get("market_env_label_candidate_paired_review"), dict)
        else {}
    )
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    boundary_uncertain_share = _safe_float(boundary.get("boundary_uncertain_share"))
    true_low_share = _safe_float(boundary.get("true_low_volatility_share"))
    low_confidence_share = _safe_float(boundary.get("low_confidence_share"))
    semantic_mismatch_share = _safe_float(boundary.get("semantic_mismatch_share"))
    semantic_agreement = _safe_float(summary.get("semantic_agreement_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    confidence_ece = _safe_float(summary.get("confidence_ece_proxy_mean"))
    rebuild_supported = bool(
        boundary_uncertain_share is not None
        and boundary_uncertain_share >= 0.50
        and (true_low_share is None or true_low_share <= 0.20)
    )
    freeze_supported = bool(
        low_confidence_share is not None
        and low_confidence_share >= 0.50
        and semantic_mismatch_share is not None
        and semantic_mismatch_share >= 0.50
    )
    recommended = (
        "rebuild_label_and_confidence_calibration_readonly"
        if rebuild_supported
        else "freeze_low_volatility_as_weak_signal_readonly"
        if freeze_supported
        else "keep_legacy_label_add_uncertainty_readonly"
    )
    options = [
        {
            "option_id": "keep_legacy_label_add_uncertainty_readonly",
            "status": "safe_immediate_only",
            "supporting_evidence": [
                "正式 market_environment 不变，低波边界不确定只做解释字段。",
                "适合短期避免训练、RL、交易链路被不干净标签污染。",
            ],
            "main_risk": "如果只加解释不重建标签，长期仍会把宽口径 low_volatility 留在主标签里。",
            "promotion_boundary": "不得读作正式标签拆分；只能作为诊断和人工评审依据。",
        },
        {
            "option_id": "rebuild_label_and_confidence_calibration_readonly",
            "status": "recommended_readonly_design"
            if recommended == "rebuild_label_and_confidence_calibration_readonly"
            else "candidate_design",
            "supporting_evidence": [
                "boundary_uncertain_share 较高时，说明 low_volatility 更像过宽吸收桶。",
                "true_low_volatility_share 较低时，说明真实低波样本不足以支撑强交易读法。",
                "置信度校准必须和标签边界一起治理，避免低置信样本被误当低风险。",
            ],
            "main_risk": "需要另起版本、回测、影子验证和消费者迁移，不能直接接正式交易。",
            "promotion_boundary": "必须先产出新 label_version、manifest、latest/history 和回退规则。",
        },
        {
            "option_id": "freeze_low_volatility_as_weak_signal_readonly",
            "status": "risk_control_candidate",
            "supporting_evidence": [
                "当低置信和语义错配占比高时，低波只能当弱信号或风险提示。",
                "冻结强读法能降低 RL 输入和交易规则过拟合当前错误标签的风险。",
            ],
            "main_risk": "交易系统会少用一个潜在有用信号，但比误用脏标签更安全。",
            "promotion_boundary": "只能限制读法，不能静默改变正式标签或下游字段含义。",
        },
    ]
    return {
        "status": "candidate_governance_review" if boundary else "no_data",
        "review_version": "low_volatility_label_governance_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation",
            "fix-menv-1.md",
            "weekly_governance_review_readonly",
        ],
        "source_evidence": {
            "low_volatility_boundary_confidence_review_version": boundary.get("review_version"),
            "low_volatility_taxonomy_version": taxonomy.get("taxonomy_version"),
            "confidence_system_review_version": (
                confidence.get("review_version") or "confidence_system_multi_index_review_v1"
            ),
            "weak_supervision_review_version": weak.get("review_version"),
            "paired_review_version": paired.get("review_version"),
            "sample_count_total": boundary.get("sample_count_total"),
            "true_low_volatility_share": true_low_share,
            "boundary_uncertain_share": boundary_uncertain_share,
            "low_confidence_share": low_confidence_share,
            "medium_volatility_share": boundary.get("medium_volatility_share"),
            "semantic_mismatch_share": semantic_mismatch_share,
            "semantic_agreement_rate_mean": semantic_agreement,
            "turn_capture_rate_mean": turn_capture,
            "confidence_ece_proxy_mean": confidence_ece,
        },
        "options": options,
        "recommended_readonly_option": recommended,
        "versioning_required_before_promotion": [
            "new_market_env_label_version",
            "confidence_calibration_version",
            "manifest_with_latest_history_and_source_evidence",
            "consumer_contract_migration_plan",
            "shadow_backtest_and_no_write_validation_report",
            "degraded_read_to_current_formal_market_environment",
        ],
        "degraded_read_before_promotion": (
            "正式 market_environment、训练 target、RL observation/reward/action/label、订单、仓位、"
            "Team Gate 均保持旧口径；P10 只输出治理建议。"
        ),
        "promotion_blockers": [
            "low_volatility 真实低波样本占比过低时，禁止把它读作低风险或加仓信号。",
            "低置信、medium 波动、语义错配未被校准前，禁止进入 RL 强输入。",
            "弱监督候选主目标未改善或转折捕获安全底线被打破前，禁止替换正式标签。",
            "未建立 label_version、manifest、latest/history、失败回退前，禁止正式接线。",
        ],
        "ai_read": (
            "P10 结论是路线选择，不是行为变更；当前更像应重建标签边界并同步校准置信度，"
            "短期则冻结 low_volatility 的强交易读法。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_rebuild_candidate_spec_review(report: dict[str, Any]) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_boundary_confidence_review")
        if isinstance(report.get("low_volatility_boundary_confidence_review"), dict)
        else {}
    )
    taxonomy = (
        report.get("low_volatility_taxonomy_consensus_review")
        if isinstance(report.get("low_volatility_taxonomy_consensus_review"), dict)
        else {}
    )
    governance = (
        report.get("low_volatility_label_governance_review")
        if isinstance(report.get("low_volatility_label_governance_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    source_evidence = (
        governance.get("source_evidence") if isinstance(governance.get("source_evidence"), dict) else {}
    )
    boundary_uncertain_share = _safe_float(source_evidence.get("boundary_uncertain_share"))
    true_low_share = _safe_float(source_evidence.get("true_low_volatility_share"))
    low_confidence_share = _safe_float(source_evidence.get("low_confidence_share"))
    semantic_mismatch_share = _safe_float(source_evidence.get("semantic_mismatch_share"))
    recommended_governance = str(governance.get("recommended_readonly_option") or "")
    needs_rebuild = recommended_governance == "rebuild_label_and_confidence_calibration_readonly"
    boundary_dominant = bool(boundary_uncertain_share is not None and boundary_uncertain_share >= 0.50)
    confidence_dominant = bool(low_confidence_share is not None and low_confidence_share >= 0.50)
    mismatch_dominant = bool(semantic_mismatch_share is not None and semantic_mismatch_share >= 0.50)
    readiness_status = "draft_ready_for_shadow_spec_review" if needs_rebuild and boundary_dominant else "draft_observing"
    candidate_labels = [
        {
            "label_id": "true_low_volatility_readonly_candidate",
            "human_read": "真正低波：低波动状态、语义一致或趋势不冲突、置信度不过低；只能作为下一版候选标签草案。",
            "source_basis": [
                "market_volatility_state=low",
                "low_volatility_boundary_confidence_review.true_low_volatility",
                "semantic_proxy_environment is low_volatility or neutral-compatible",
                "market_env_confidence >= calibrated_low_confidence_threshold_draft",
            ],
            "intended_role": "describe_calm_low_risk_like_market_state",
            "known_risk": "若只看低波动而忽略趋势下行，会把阴跌低波误读成安全。",
            "must_validate": [
                "future_20d_max_drawdown_not_worse_than_boundary_uncertain",
                "cross_index_sample_count_sufficient",
                "calendar_period_stability",
            ],
        },
        {
            "label_id": "low_volatility_boundary_uncertain_readonly_candidate",
            "human_read": "低波边界不确定：当前 low_volatility 桶中混入低置信、medium 波动、语义错配或转折上下文的样本。",
            "source_basis": [
                "market_environment=low_volatility",
                "low_confidence or medium_volatility or semantic_mismatch or turn_overlap",
                "low_volatility_boundary_confidence_review.boundary_uncertain",
            ],
            "intended_role": "block_strong_low_risk_reading_and_feed_diagnostics",
            "known_risk": "如果直接变成交易卖出信号，会把诊断标签误用成行为标签。",
            "must_validate": [
                "higher_drawdown_or_instability_than_true_low_volatility",
                "does_not_hide_actual_turning_points",
                "does_not_reduce_semantic_agreement_when_added_as_separate_axis",
            ],
        },
        {
            "label_id": "low_volatility_trend_context_readonly_candidate",
            "human_read": "低波趋势上下文：承接 taxonomy 中上行低波和下行低波差异，只作为事实轴候选，不替换主标签。",
            "source_basis": [
                "low_volatility_taxonomy_consensus_review.candidate_expression_review",
                "uptrend_low_volatility and downtrend_low_volatility classes",
            ],
            "intended_role": "separate_trend_context_from_volatility_bucket",
            "known_risk": "趋势上下文如果和 transition_axis 混用，可能重新造成单一标签职责过载。",
            "must_validate": [
                "uptrend_downtrend_future_return_and_drawdown_separation",
                "calendar_year_stability",
                "no_formal_consumer_until_versioned",
            ],
        },
    ]
    return {
        "status": readiness_status if boundary else "no_data",
        "review_version": "low_volatility_rebuild_candidate_spec_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "candidate_label_version_draft": "market_env_low_volatility_rebuild_candidate_v1_readonly",
        "confidence_calibration_version_draft": "market_env_confidence_calibration_candidate_v1_readonly",
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation",
            "fix-menv-1.md",
            "future_shadow_market_env_label_rebuild_review",
        ],
        "source_evidence": {
            "governance_recommended_readonly_option": recommended_governance,
            "boundary_review_version": boundary.get("review_version"),
            "taxonomy_version": taxonomy.get("taxonomy_version"),
            "confidence_system_review_version": (
                confidence.get("review_version") or "confidence_system_multi_index_review_v1"
            ),
            "sample_count_total": source_evidence.get("sample_count_total"),
            "true_low_volatility_share": true_low_share,
            "boundary_uncertain_share": boundary_uncertain_share,
            "low_confidence_share": low_confidence_share,
            "semantic_mismatch_share": semantic_mismatch_share,
            "boundary_uncertain_dominant": boundary_dominant,
            "low_confidence_dominant": confidence_dominant,
            "semantic_mismatch_dominant": mismatch_dominant,
        },
        "candidate_labels": candidate_labels,
        "candidate_confidence_rules": {
            "rule_version": "confidence_calibration_candidate_v1_readonly",
            "target_definition": "semantic_match_or_turn_overlap",
            "calibrated_low_confidence_threshold_source": (
                "reuse current validation config threshold first; later candidate may learn threshold only in shadow."
            ),
            "required_outputs": [
                "calibrated_confidence",
                "low_confidence_reason",
                "overconfidence_rate",
                "underconfidence_rate",
                "ece_proxy",
                "confidence_bins",
            ],
            "must_not_do": [
                "do_not_overwrite_market_env_confidence",
                "do_not_change_training_reward_or_label",
                "do_not_feed_rl_until_shadow_validation_passes",
            ],
        },
        "validation_plan": {
            "plan_version": "low_volatility_rebuild_shadow_validation_plan_v1",
            "required_windows": [
                "multi_index_full_available_history",
                "calendar_year_split",
                "recent_120_trading_days",
                "turn_event_windows",
            ],
            "primary_metrics": [
                "semantic_agreement_rate_delta_vs_current",
                "turn_capture_rate_delta_vs_current",
                "low_volatility_true_boundary_separation",
                "future_20d_return_and_drawdown_stratification",
                "confidence_ece_proxy_delta_vs_current",
            ],
            "safety_metrics": [
                "short_run_le_2d_rate_not_worse",
                "boundary_uncertain_share_explained",
                "no_hidden_rl_or_trading_consumer",
                "latest_history_manifest_draft_only",
            ],
            "minimum_shadow_pass_conditions": [
                "semantic_agreement_rate improves without reducing turn_capture_rate",
                "true_low_volatility has better drawdown profile than boundary_uncertain",
                "confidence_ece_proxy does not worsen",
                "all consumers remain shadow_or_research until explicit promotion review",
            ],
        },
        "artifact_contract_draft": {
            "write_policy": "no_write_in_p11",
            "future_latest_path_draft": "runtime_data/market_env_low_volatility_rebuild_candidate_last.json",
            "future_history_dir_draft": "runtime_data/market_env_low_volatility_rebuild_candidate_history/",
            "future_manifest_fields": [
                "candidate_label_version",
                "confidence_calibration_version",
                "source_report_run_id",
                "source_evidence",
                "created_at_utc",
                "producer",
                "formal_consumers",
                "shadow_or_research_consumers",
                "rollback_label_source",
            ],
        },
        "rollback_policy": {
            "rollback_label_source": "current_formal_market_environment",
            "rollback_confidence_source": "current_market_env_confidence",
            "failure_behavior": "keep_current_formal_behavior_and_report_shadow_failure",
        },
        "readiness": {
            "status": readiness_status,
            "ready_for_formal_promotion": False,
            "ready_for_shadow_spec_review": bool(needs_rebuild and boundary_dominant),
            "blocking_reason": (
                None
                if needs_rebuild and boundary_dominant
                else "governance_or_boundary_evidence_not_strong_enough_for_shadow_spec_review"
            ),
        },
        "promotion_blockers": [
            "P11 不生成正式 latest/history/manifest，只定义草案。",
            "未完成跨指数、年度拆分、近期窗口和转折窗口验证前，禁止替换正式标签。",
            "置信度校准未证明不恶化 ece_proxy 前，禁止进入 RL observation。",
            "任何正式消费者接入前，必须另走 bounded_responsibility_transfer 和回退评审。",
        ],
        "ai_read": (
            "P11 的干净方案是把低波桶拆成真实低波、边界不确定、趋势上下文三个候选读法，"
            "并同步校准置信度；它只是候选规格，不是正式标签。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_low_volatility_shadow_candidate_daily_rows_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    spec = (
        report.get("low_volatility_rebuild_candidate_spec_review")
        if isinstance(report.get("low_volatility_rebuild_candidate_spec_review"), dict)
        else {}
    )
    candidate_label_version = str(
        spec.get("candidate_label_version_draft")
        or "market_env_low_volatility_rebuild_candidate_v1_readonly"
    )
    confidence_version = str(
        spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
    future_frames: list[pd.DataFrame] = []
    future_labels: list[pd.Series] = []
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        working = frame.copy().sort_values("trade_date").reset_index(drop=True)
        if "probability_top1_label" not in working.columns:
            continue
        predicted = working["probability_top1_label"].map(_normalize_env_label)
        low_vol_mask = predicted.eq("low_volatility")
        if "semantic_proxy_environment" in working.columns:
            proxy = working["semantic_proxy_environment"].map(_normalize_env_label)
        else:
            proxy = pd.Series("unknown", index=working.index, dtype=object)
        confidence = (
            pd.to_numeric(working["market_env_confidence"], errors="coerce")
            if "market_env_confidence" in working.columns
            else pd.Series(np.nan, index=working.index)
        )
        volatility_state = (
            working["market_volatility_state"].astype(str).str.lower()
            if "market_volatility_state" in working.columns
            else pd.Series("unknown", index=working.index, dtype=object)
        )
        actual_turn_dates = _detect_actual_turn_dates(working, config)
        turn_overlap = _build_turn_overlap_mask(
            working,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        symbol_rows: list[dict[str, Any]] = []
        symbol_labels = pd.Series(index=working.index, dtype=object)
        for idx, row in working.loc[low_vol_mask].iterrows():
            proxy_label = str(proxy.loc[idx])
            taxonomy_class = _low_volatility_bucket_taxonomy_class(row, proxy_label)
            confidence_value = _safe_float(confidence.loc[idx])
            is_low_confidence = bool(
                confidence_value is not None
                and confidence_value < float(config.low_confidence_threshold)
            )
            is_medium_volatility = str(volatility_state.loc[idx]) == "medium"
            is_semantic_mismatch = proxy_label != "low_volatility"
            is_turn_overlap = bool(turn_overlap.loc[idx])
            true_low = bool(
                proxy_label == "low_volatility"
                and str(volatility_state.loc[idx]) == "low"
                and not is_low_confidence
            )
            reason_codes: list[str] = []
            if is_low_confidence:
                reason_codes.append("low_confidence")
            if is_medium_volatility:
                reason_codes.append("medium_volatility")
            if is_semantic_mismatch:
                reason_codes.append("semantic_mismatch")
            if is_turn_overlap:
                reason_codes.append("turn_overlap")
            if true_low:
                candidate_label = "true_low_volatility_readonly_candidate"
                reason_codes.append("true_low_volatility_rule")
            elif taxonomy_class in {"uptrend_low_volatility", "downtrend_low_volatility"}:
                candidate_label = "low_volatility_trend_context_readonly_candidate"
                reason_codes.append(taxonomy_class)
            else:
                candidate_label = "low_volatility_boundary_uncertain_readonly_candidate"
                if not reason_codes:
                    reason_codes.append("residual_low_volatility_boundary")
            symbol_labels.loc[idx] = candidate_label
            daily_row = {
                "index_symbol": str(symbol),
                "trade_date": str(pd.Timestamp(row.get("trade_date")).date())
                if not pd.isna(row.get("trade_date"))
                else "",
                "current_probability_top1_label": _normalize_env_label(
                    row.get("probability_top1_label")
                ),
                "semantic_proxy_environment": proxy_label,
                "shadow_candidate_label": candidate_label,
                "taxonomy_class": taxonomy_class,
                "market_env_confidence": confidence_value,
                "low_confidence": is_low_confidence,
                "market_volatility_state": str(volatility_state.loc[idx]),
                "market_trend_direction": str(row.get("market_trend_direction") or "unknown"),
                "turn_overlap": is_turn_overlap,
                "reason_codes": reason_codes,
                "classification_uses_future_data": False,
                "future_5d_return_validation_only": _safe_float(row.get("future_5d_return")),
                "future_20d_return_validation_only": _safe_float(row.get("future_20d_return")),
                "future_20d_max_drawdown_validation_only": _safe_float(
                    row.get("future_20d_max_drawdown")
                ),
            }
            symbol_rows.append(daily_row)
            rows.append(daily_row)
        if symbol_rows:
            candidate_series = pd.Series(
                [item["shadow_candidate_label"] for item in symbol_rows],
                dtype=object,
            )
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "row_count": int(len(symbol_rows)),
                    "candidate_label_distribution": _distribution(candidate_series),
                    "latest_rows": symbol_rows[-5:],
                    "must_not_read_as": [
                        "market_env_training_target_change",
                        "rl_observation_change",
                        "trading_decision_change",
                        "team_gate_or_position_sizing_signal",
                    ],
                }
            )
            labeled_frame = working.loc[symbol_labels.dropna().index].copy()
            future_frames.append(labeled_frame)
            future_labels.append(symbol_labels.dropna())
        else:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "row_count": 0,
                    "candidate_label_distribution": {},
                    "latest_rows": [],
                    "must_not_read_as": [
                        "market_env_training_target_change",
                        "rl_observation_change",
                        "trading_decision_change",
                        "team_gate_or_position_sizing_signal",
                    ],
                }
            )
    if future_frames:
        combined_future_frame = pd.concat(future_frames, axis=0).reset_index(drop=True)
        combined_future_labels = pd.concat(future_labels, axis=0).reset_index(drop=True)
        future_performance = _summarize_future_by_label(
            combined_future_frame,
            combined_future_labels,
            config.future_horizons,
        )
    else:
        future_performance = {}
    candidate_distribution = _distribution(
        pd.Series([item["shadow_candidate_label"] for item in rows], dtype=object)
    )
    return {
        "status": "candidate_daily_rows_ready" if rows else "no_low_volatility_candidate_rows",
        "review_version": "low_volatility_shadow_candidate_daily_rows_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "candidate_label_version": candidate_label_version,
        "confidence_calibration_version": confidence_version,
        "diagnostic_write_policy": "embedded_in_market_env_validation_report_only",
        "formal_latest_written": False,
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only_not_classification",
        "row_count_total": int(len(rows)),
        "candidate_label_distribution": candidate_distribution,
        "by_index": by_index,
        "rows": rows,
        "future_performance_by_candidate_label": future_performance,
        "readiness": {
            "ready_for_shadow_history_validation": bool(rows),
            "ready_for_formal_promotion": False,
        },
        "ai_read": (
            "P12 逐日行只解释 low_volatility 桶内每天为何被读成真实低波、边界不确定或趋势上下文；"
            "分类只用当日/过去事实，future 字段只给历史验证用。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_low_volatility_shadow_candidate_history_validation_review(
    daily_rows_review: dict[str, Any],
) -> dict[str, Any]:
    rows = daily_rows_review.get("rows") if isinstance(daily_rows_review.get("rows"), list) else []
    frame = _shadow_candidate_rows_to_frame([row for row in rows if isinstance(row, dict)])
    base_must_not = [
        "market_env_training_target_change",
        "rl_observation_change",
        "reward_or_action_label_change",
        "trading_decision_change",
        "team_gate_or_position_sizing_signal",
        "formal_latest_history_manifest_written",
    ]
    if frame.empty:
        return {
            "status": "no_low_volatility_candidate_rows",
            "review_version": "low_volatility_shadow_candidate_history_validation_review_v1",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "diagnostic_only": True,
            "formal_latest_written": False,
            "classification_uses_future_data": False,
            "source_candidate_label_version": daily_rows_review.get("candidate_label_version"),
            "windows": [],
            "calendar_year_rows": [],
            "turn_window_rows": [],
            "candidate_label_delta_summary": {},
            "validation_verdict": {
                "status": "no_data",
                "ready_for_formal_promotion": False,
                "support_conditions": [
                    {
                        "condition_id": "all_candidate_labels_have_samples",
                        "current_status": "fail",
                    },
                    {
                        "condition_id": "formal_promotion_forbidden_in_p13",
                        "current_status": "observe_only",
                    },
                ],
                "recommended_next_step": "wait_for_shadow_candidate_rows",
            },
            "must_not_read_as": base_must_not,
        }

    windows: list[dict[str, Any]] = [
        _summarize_shadow_candidate_validation_window(
            frame=frame,
            window_id="full_available_history",
            window_type="all_rows",
        )
    ]
    for lookback in (120, 252):
        recent = frame.sort_values("trade_date").tail(int(lookback))
        windows.append(
            _summarize_shadow_candidate_validation_window(
                frame=recent,
                window_id=f"recent_{int(lookback)}_candidate_rows",
                window_type="recent_candidate_rows",
            )
        )

    calendar_year_rows: list[dict[str, Any]] = []
    working = frame.copy()
    working["_calendar_year"] = working["trade_date"].dt.year.astype("Int64")
    for year, group in working.dropna(subset=["_calendar_year"]).groupby("_calendar_year"):
        calendar_year_rows.append(
            _summarize_shadow_candidate_validation_window(
                frame=group,
                window_id=str(int(year)),
                window_type="calendar_year",
            )
        )
    calendar_year_rows = sorted(calendar_year_rows, key=lambda item: str(item.get("window_id") or ""))
    turn_frame = frame.loc[frame["turn_overlap"]].copy()
    turn_window_rows = [
        _summarize_shadow_candidate_validation_window(
            frame=turn_frame,
            window_id="actual_turn_overlap_rows",
            window_type="turn_event_window",
        )
    ]
    full_metrics = {
        str(item.get("shadow_candidate_label")): item
        for item in (windows[0].get("candidate_metrics") or [])
        if isinstance(item, dict)
    }
    true_metrics = full_metrics.get("true_low_volatility_readonly_candidate", {})
    boundary_metrics = full_metrics.get("low_volatility_boundary_uncertain_readonly_candidate", {})
    trend_metrics = full_metrics.get("low_volatility_trend_context_readonly_candidate", {})

    def _delta(left: dict[str, Any], right: dict[str, Any], key: str) -> float | None:
        left_value = _safe_float(left.get(key))
        right_value = _safe_float(right.get(key))
        return float(left_value - right_value) if left_value is not None and right_value is not None else None

    true_vs_boundary_return_delta = _delta(true_metrics, boundary_metrics, "future_20d_return_mean")
    true_vs_boundary_drawdown_delta = _delta(true_metrics, boundary_metrics, "future_20d_max_drawdown_mean")
    boundary_turn_rate = _safe_float(boundary_metrics.get("turn_overlap_rate"))
    true_turn_rate = _safe_float(true_metrics.get("turn_overlap_rate"))
    has_sample_support = all(
        int(metrics.get("sample_count") or 0) > 0
        for metrics in (true_metrics, boundary_metrics, trend_metrics)
    )
    has_directional_separation = bool(
        true_vs_boundary_return_delta is not None
        and true_vs_boundary_drawdown_delta is not None
        and true_vs_boundary_return_delta >= 0
        and true_vs_boundary_drawdown_delta >= 0
    )
    has_turn_risk_separation = bool(
        boundary_turn_rate is not None
        and true_turn_rate is not None
        and boundary_turn_rate >= true_turn_rate
    )
    support_conditions = [
        {
            "condition_id": "all_candidate_labels_have_samples",
            "current_status": "pass" if has_sample_support else "fail",
        },
        {
            "condition_id": "true_low_volatility_not_worse_than_boundary_uncertain_20d",
            "current_status": "pass" if has_directional_separation else "fail",
        },
        {
            "condition_id": "boundary_uncertain_has_at_least_true_low_turn_overlap",
            "current_status": "pass" if has_turn_risk_separation else "fail",
        },
        {
            "condition_id": "formal_promotion_forbidden_in_p13",
            "current_status": "observe_only",
        },
    ]
    pass_count = sum(1 for item in support_conditions if item.get("current_status") == "pass")
    verdict_status = (
        "candidate_separation_observed_readonly"
        if pass_count >= 2 and has_sample_support
        else "candidate_separation_not_proven"
    )
    return {
        "status": verdict_status,
        "review_version": "low_volatility_shadow_candidate_history_validation_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "formal_latest_written": False,
        "classification_uses_future_data": False,
        "source_candidate_label_version": daily_rows_review.get("candidate_label_version"),
        "source_confidence_calibration_version": daily_rows_review.get("confidence_calibration_version"),
        "source_row_count_total": int(len(frame)),
        "windows": windows,
        "calendar_year_rows": calendar_year_rows,
        "turn_window_rows": turn_window_rows,
        "candidate_label_delta_summary": {
            "true_vs_boundary_future_20d_return_mean_delta": true_vs_boundary_return_delta,
            "true_vs_boundary_future_20d_max_drawdown_mean_delta": true_vs_boundary_drawdown_delta,
            "boundary_minus_true_turn_overlap_rate_delta": (
                float(boundary_turn_rate - true_turn_rate)
                if boundary_turn_rate is not None and true_turn_rate is not None
                else None
            ),
            "trend_context_future_20d_return_mean": trend_metrics.get("future_20d_return_mean"),
            "human_read": (
                "正的 true_vs_boundary return delta 代表真实低波未来20日收益均值更高；"
                "正的 drawdown delta 代表真实低波最大回撤均值没那么深。"
            ),
        },
        "validation_verdict": {
            "status": verdict_status,
            "ready_for_formal_promotion": False,
            "ready_for_next_shadow_artifact_review": bool(has_sample_support),
            "support_conditions": support_conditions,
            "recommended_next_step": (
                "build_research_shadow_artifact_or_deeper_window_validation"
                if has_sample_support
                else "collect_more_candidate_rows_before_artifact"
            ),
        },
        "ai_read": (
            "P13 只验证 P12 三类候选是否有历史分层；即使观察到分层，也只能进入下一轮影子产物或更深窗口验证，"
            "不能直接变成正式标签、RL 输入或交易信号。"
        ),
        "must_not_read_as": base_must_not,
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_low_volatility_proxy_remap_candidate",
    "_low_volatility_boundary_expression_candidate",
    "_low_volatility_bucket_taxonomy_class",
    "_build_low_volatility_bucket_taxonomy_review",
    "_build_low_volatility_boundary_confidence_review",
    "_build_low_volatility_mapping_review",
    "_build_low_volatility_trend_down_neutral_boundary_review",
    "_build_low_volatility_boundary_feature_expression_review",
    "_build_low_volatility_trend_label_boundary_repair_plan_review",
    "_build_low_volatility_downtrend_boundary_shadow_replay_review",
    "_build_low_volatility_downtrend_annual_reversal_rootcause_review",
    "_build_multi_index_low_volatility_boundary_confidence_review",
    "_build_low_volatility_taxonomy_consensus_review",
    "_build_low_volatility_label_governance_review",
    "_build_low_volatility_rebuild_candidate_spec_review",
    "_build_low_volatility_shadow_candidate_daily_rows_review",
    "_build_low_volatility_shadow_candidate_history_validation_review",
)
