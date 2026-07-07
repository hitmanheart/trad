"""
文件路径：zservices/market_env/validation_report_multi_index_axis_consensus_helpers.py
文件名：validation_report_multi_index_axis_consensus_helpers.py
文件职责：承接 validation_report_multi_index_axis 中轴驱动拆解、多窗口汇总与多指数共识评审函数簇，保持 legacy 命名空间与行为契约不变。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_probability_confidence import (
    _build_low_confidence_high_position_detail,
    _build_low_confidence_neutral_boundary_detail,
    _merge_low_confidence_high_position_detail,
    _merge_low_confidence_neutral_boundary_detail,
)
from zservices.market_env.validation_report_utils import (
    _distribution,
    _mean_if_present,
    _safe_float,
    _short_run_context_mask,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _rate_level(value: float | None) -> str:
    if value is None:
        return "unknown"
    if value >= 0.80:
        return "severe"
    if value >= 0.55:
        return "high"
    if value >= 0.35:
        return "medium"
    return "low"


def _top_mismatches(predicted: pd.Series, proxy: pd.Series, *, limit: int = 5) -> JsonRows:
    subset = pd.DataFrame({"predicted": predicted, "proxy": proxy})
    subset = subset[(subset["predicted"] != subset["proxy"]) & subset["proxy"].notna()]
    if subset.empty:
        return []
    counts = (
        subset.groupby(["predicted", "proxy"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        .head(limit)
    )
    return [
        {
            "predicted": str(row["predicted"]),
            "proxy": str(row["proxy"]),
            "count": int(row["count"]),
        }
        for _, row in counts.iterrows()
    ]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _merge_high_position_medium_neutral_detail(
    merged_counts: dict[str, int],
    *,
    merged_expression_counts: dict[str, int],
    low_confidence_high_position_detail: JsonDict | None,
    high_position_medium_count: int,
    weighted_high_position_confidence_sum: float,
    weighted_high_position_confidence_weight: int,
    sample_count: int,
) -> JsonDict | None:
    if not merged_counts and high_position_medium_count <= 0:
        return None
    dominant_high_position_read = (
        max(merged_expression_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if merged_expression_counts
        else None
    )
    sorted_counts = dict(sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0])))
    sorted_expression_counts = dict(
        sorted(merged_expression_counts.items(), key=lambda item: (-int(item[1]), item[0]))
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "high_position_medium_count": int(high_position_medium_count),
        "market_env_confidence_mean_within_high_position_medium": (
            float(weighted_high_position_confidence_sum / weighted_high_position_confidence_weight)
            if weighted_high_position_confidence_weight > 0
            else None
        ),
        "breakdown_counts": sorted_counts,
        "breakdown_rates_within_high_position_medium": {
            key: (float(value / high_position_medium_count) if high_position_medium_count > 0 else None)
            for key, value in sorted_counts.items()
        },
        "candidate_expression_counts": sorted_expression_counts,
        "candidate_expression_rates_within_high_position_medium": {
            key: (float(value / high_position_medium_count) if high_position_medium_count > 0 else None)
            for key, value in sorted_expression_counts.items()
        },
        "low_confidence_high_position_detail": low_confidence_high_position_detail,
        "dominant_high_position_read": dominant_high_position_read,
        "human_read": "跨指数高位 medium neutral 子画像：判断高位附近样本主要叠加低置信、RSI 变化还是转折风险。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_axis_driver_breakdown(
    *,
    frame_window: pd.DataFrame,
    labels: pd.Series,
    proxy: pd.Series,
    low_confidence: pd.Series,
    semantic_mismatch: pd.Series,
    guard_mask: pd.Series,
    short_run_le_2d_rate: float | None,
) -> JsonDict:
    sample_count = int(len(frame_window))
    volatility_state = (
        frame_window["market_volatility_state"].astype(str).str.lower()
        if "market_volatility_state" in frame_window.columns
        else pd.Series("", index=frame_window.index, dtype=object)
    )
    low_volatility_label = labels == "low_volatility"
    high_volatility_label = labels == "high_volatility"
    volatility_label_conflict = (low_volatility_label & (volatility_state != "low")) | (
        high_volatility_label & (volatility_state != "high")
    )
    low_volatility_conflict = low_volatility_label & (volatility_state != "low")
    short_run_context = _short_run_context_mask(labels)
    driver_rows = [
        {
            "axis": "semantic_mismatch_axis",
            "rate": float(semantic_mismatch.mean()) if sample_count else None,
            "meaning": "概率 Top1 与语义代理不一致，人话：系统说的市场状态和K线事实侧画像对不上。",
        },
        {
            "axis": "low_confidence_axis",
            "rate": float(low_confidence.mean()) if sample_count else None,
            "meaning": "置信度偏低，人话：系统自己也不确定当前判断。",
        },
        {
            "axis": "short_run_axis",
            "rate": short_run_le_2d_rate,
            "meaning": "短状态段比例偏高，人话：状态切得太碎，容易带来噪音。",
        },
        {
            "axis": "turn_risk_axis",
            "rate": float(guard_mask.mean()) if sample_count else None,
            "meaning": "转折上下文较多，人话：处在容易变盘或标签切换的区域。",
        },
        {
            "axis": "volatility_label_conflict_axis",
            "rate": float(volatility_label_conflict.mean()) if sample_count else None,
            "meaning": "波动标签和波动事实不一致，人话：标签说低波/高波，但波动状态不支持。",
        },
        {
            "axis": "low_volatility_conflict_axis",
            "rate": float(low_volatility_conflict.mean()) if sample_count else None,
            "meaning": "`low_volatility` 与波动事实冲突，人话：低波标签桶仍可能吸收了非低波样本。",
        },
    ]
    driver_rows = sorted(
        driver_rows,
        key=lambda item: -1.0 if item.get("rate") is None else -float(item.get("rate") or 0.0),
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "driver_priorities": [
            {
                **item,
                "severity": _rate_level(_safe_float(item.get("rate"))),
            }
            for item in driver_rows
        ],
        "top_driver_axis": str(driver_rows[0].get("axis") or "") if driver_rows else "",
        "uncertainty_reason_breakdown": {
            "low_confidence_count": int(low_confidence.sum()),
            "semantic_mismatch_count": int(semantic_mismatch.sum()),
            "turn_context_guard_count": int(guard_mask.sum()),
            "short_run_context_count": int(short_run_context.sum()),
            "low_confidence_and_semantic_mismatch_count": int((low_confidence & semantic_mismatch).sum()),
            "low_confidence_and_turn_context_count": int((low_confidence & guard_mask).sum()),
            "semantic_mismatch_and_turn_context_count": int((semantic_mismatch & guard_mask).sum()),
        },
        "semantic_mismatch_breakdown": _top_mismatches(labels, proxy),
        "volatility_label_conflict_review": {
            "conflict_rate": float(volatility_label_conflict.mean()) if sample_count else None,
            "low_volatility_non_low_vol_state_rate": (
                float(low_volatility_conflict.sum() / max(int(low_volatility_label.sum()), 1))
                if int(low_volatility_label.sum()) > 0
                else None
            ),
            "probability_top1_label_distribution_when_conflict": _distribution(
                labels[volatility_label_conflict]
            ),
            "market_volatility_state_distribution_when_conflict": _distribution(
                volatility_state[volatility_label_conflict]
            ),
        },
        "candidate_future_use_boundary": {
            "bounded_responsibility_transfer_candidate": [
                "uncertainty_reason_breakdown",
                "semantic_mismatch_breakdown",
                "volatility_label_conflict_review",
            ],
            "diagnostic_only_until_proven": [
                "driver_priorities",
                "top_driver_axis",
            ],
            "human_read": "这些字段未来最多先申请进入有界职责迁移评审；当前只能解释问题，不能直接当交易信号。",
        },
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_neutral_boundary_fact_classification(
    *,
    group: pd.DataFrame,
    predicted: str,
    proxy: str,
) -> JsonDict | None:
    if predicted != "low_volatility" or proxy != "neutral":
        return None
    sample_count = int(len(group))
    if sample_count <= 0:
        return {
            "status": "not_enough_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": 0,
            "classification_mode": "multi_label_not_exclusive",
            "classification_counts": {},
            "classification_rates": {},
            "dominant_boundary_type": None,
            "candidate_read": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    volatility_state = (
        group["market_volatility_state"].astype(str).str.lower()
        if "market_volatility_state" in group.columns
        else pd.Series("", index=group.index, dtype=object)
    )
    low_confidence = (
        group["low_confidence"].astype(bool)
        if "low_confidence" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    turn_context = (
        group["turn_context_guard"].astype(bool)
        if "turn_context_guard" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    short_run_context = (
        group["short_run_context"].astype(bool)
        if "short_run_context" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    low_volatility_like = (
        volatility_state.eq("low") & ~low_confidence & ~turn_context & ~short_run_context
    )
    low_confidence_detail = _build_low_confidence_neutral_boundary_detail(
        group=group,
        volatility_state=volatility_state,
        low_confidence=low_confidence,
        turn_context=turn_context,
        short_run_context=short_run_context,
    )
    medium_volatility_detail = _build_medium_volatility_neutral_boundary_detail(
        group=group,
        volatility_state=volatility_state,
        low_confidence=low_confidence,
        turn_context=turn_context,
        short_run_context=short_run_context,
    )
    classification_counts = {
        "medium_volatility_neutral_boundary": int(volatility_state.eq("medium").sum()),
        "low_confidence_neutral_boundary": int(low_confidence.sum()),
        "turn_context_neutral_boundary": int(turn_context.sum()),
        "short_run_neutral_boundary": int(short_run_context.sum()),
        "calm_neutral_low_volatility_like": int(low_volatility_like.sum()),
    }
    dominant_boundary_type = max(
        classification_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    candidate_read_by_type = {
        "medium_volatility_neutral_boundary": (
            "low_confidence_neutral_boundary"
            if classification_counts["low_confidence_neutral_boundary"]
            > classification_counts["medium_volatility_neutral_boundary"]
            else "low_confidence_neutral_boundary_or_medium_volatility_neutral_boundary"
        ),
        "low_confidence_neutral_boundary": "low_confidence_neutral_boundary",
        "turn_context_neutral_boundary": "turn_risk_neutral_boundary",
        "short_run_neutral_boundary": "short_run_neutral_boundary",
        "calm_neutral_low_volatility_like": "calm_neutral_low_volatility_like",
    }
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "classification_mode": "multi_label_not_exclusive",
        "classification_counts": classification_counts,
        "classification_rates": {
            key: float(value / sample_count) for key, value in classification_counts.items()
        },
        "low_confidence_detail": low_confidence_detail,
        "medium_volatility_detail": medium_volatility_detail,
        "dominant_boundary_type": dominant_boundary_type,
        "candidate_read": candidate_read_by_type.get(dominant_boundary_type),
        "business_question": "low_volatility -> neutral 到底更像中性震荡、低置信边界、临近转折，还是 medium 波动导致边界不清。",
        "human_read": "这是只读分类，一条样本可能同时属于低置信和转折上下文；它只解释错配来源，不改正式标签。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_high_position_medium_neutral_detail(
    *,
    group: pd.DataFrame,
    medium_mask: pd.Series,
    near_high: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
    rsi_move: pd.Series,
) -> JsonDict:
    sample_count = int(len(group))
    high_position_medium = medium_mask & near_high
    high_position_medium_count = int(high_position_medium.sum())
    if high_position_medium_count <= 0:
        return {
            "status": "not_enough_high_position_medium_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "high_position_medium_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_high_position_medium": {},
            "candidate_expression_counts": {},
            "dominant_high_position_read": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    low_confidence_high_position = high_position_medium & low_confidence
    turn_risk_high_position = high_position_medium & turn_context
    rsi_move_high_position = high_position_medium & rsi_move
    low_confidence_high_position_detail = _build_low_confidence_high_position_detail(
        group=group,
        low_confidence_high_position=low_confidence_high_position,
        turn_context=turn_context,
        short_run_context=short_run_context,
        rsi_move=rsi_move,
    )
    calm_high_position = (
        high_position_medium
        & ~low_confidence
        & ~turn_context
        & ~short_run_context
        & ~rsi_move
    )
    breakdown_counts = {
        "high_position_medium_with_low_confidence": int(low_confidence_high_position.sum()),
        "high_position_medium_with_turn_context": int(turn_risk_high_position.sum()),
        "high_position_medium_with_short_run_context": int(
            (high_position_medium & short_run_context).sum()
        ),
        "high_position_medium_with_rsi_move": int(rsi_move_high_position.sum()),
        "high_position_medium_with_low_confidence_and_rsi_move": int(
            (high_position_medium & low_confidence & rsi_move).sum()
        ),
        "high_position_medium_with_low_confidence_and_turn_context": int(
            (high_position_medium & low_confidence & turn_context).sum()
        ),
        "isolated_high_position_medium_without_low_confidence_turn_short_or_rsi": int(
            calm_high_position.sum()
        ),
    }
    candidate_expression_counts = {
        "low_confidence_high_position_boundary": int(low_confidence_high_position.sum()),
        "high_position_turn_risk_neutral": int(turn_risk_high_position.sum()),
        "high_position_rsi_move_neutral_boundary": int(rsi_move_high_position.sum()),
        "high_position_calm_neutral": int(calm_high_position.sum()),
    }
    dominant_high_position_read = max(
        candidate_expression_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    high_position_group = group.loc[high_position_medium]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "high_position_medium_count": high_position_medium_count,
        "drawdown_from_60d_high_floor": -0.03,
        "rsi_abs_move_threshold": 8.0,
        "market_env_confidence_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "market_env_confidence",
        ),
        "drawdown_from_60d_high_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "drawdown_from_60d_high",
        ),
        "rsi_5d_change_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "rsi_5d_change",
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_high_position_medium": {
            key: float(value / high_position_medium_count) for key, value in breakdown_counts.items()
        },
        "low_confidence_high_position_detail": low_confidence_high_position_detail,
        "candidate_expression_counts": candidate_expression_counts,
        "candidate_expression_rates_within_high_position_medium": {
            key: float(value / high_position_medium_count)
            for key, value in candidate_expression_counts.items()
        },
        "dominant_high_position_read": dominant_high_position_read,
        "business_question": "60日高位附近的 medium 波动 neutral 为什么被 low_volatility 吸收。",
        "human_read": (
            "高位 medium neutral 子画像：判断它更像低置信高位边界、变盘前震荡、"
            "RSI 变化边界，还是单纯高位平静中性。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_medium_volatility_neutral_boundary_detail(
    *,
    group: pd.DataFrame,
    volatility_state: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
) -> JsonDict:
    sample_count = int(len(group))
    medium_mask = volatility_state.eq("medium")
    medium_count = int(medium_mask.sum())
    if medium_count <= 0:
        return {
            "status": "not_enough_medium_volatility_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "medium_volatility_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_medium_volatility": {},
            "dominant_medium_volatility_subreason": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    near_high = (
        pd.to_numeric(group["drawdown_from_60d_high"], errors="coerce").ge(-0.03).fillna(False)
        if "drawdown_from_60d_high" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    near_low = (
        pd.to_numeric(group["rally_from_60d_low"], errors="coerce").le(0.03).fillna(False)
        if "rally_from_60d_low" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    rsi_move = (
        pd.to_numeric(group["rsi_5d_change"], errors="coerce").abs().ge(8.0).fillna(False)
        if "rsi_5d_change" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    isolated_medium = medium_mask & ~low_confidence & ~turn_context & ~short_run_context & ~near_high & ~near_low
    high_position_medium_detail = _build_high_position_medium_neutral_detail(
        group=group,
        medium_mask=medium_mask,
        near_high=near_high,
        low_confidence=low_confidence,
        turn_context=turn_context,
        short_run_context=short_run_context,
        rsi_move=rsi_move,
    )
    breakdown_counts = {
        "medium_volatility_with_low_confidence": int((medium_mask & low_confidence).sum()),
        "medium_volatility_with_turn_context": int((medium_mask & turn_context).sum()),
        "medium_volatility_with_short_run_context": int((medium_mask & short_run_context).sum()),
        "medium_volatility_near_60d_high": int((medium_mask & near_high).sum()),
        "medium_volatility_near_60d_low": int((medium_mask & near_low).sum()),
        "medium_volatility_with_rsi_move": int((medium_mask & rsi_move).sum()),
        "isolated_medium_volatility_neutral": int(isolated_medium.sum()),
    }
    dominant_medium_volatility_subreason = max(
        breakdown_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    medium_group = group.loc[medium_mask]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "medium_volatility_count": medium_count,
        "market_trend_strength_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "market_trend_strength",
        ),
        "market_env_confidence_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "market_env_confidence",
        ),
        "drawdown_from_60d_high_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "drawdown_from_60d_high",
        ),
        "rally_from_60d_low_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "rally_from_60d_low",
        ),
        "rsi_5d_change_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "rsi_5d_change",
        ),
        "high_position_medium_neutral_detail": high_position_medium_detail,
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_medium_volatility": {
            key: float(value / medium_count) for key, value in breakdown_counts.items()
        },
        "dominant_medium_volatility_subreason": dominant_medium_volatility_subreason,
        "rsi_abs_move_threshold": 8.0,
        "near_60d_high_drawdown_floor": -0.03,
        "near_60d_low_rally_cap": 0.03,
        "human_read": "medium 波动样本内部拆解：看它是否主要叠加低置信、转折上下文、60日位置边界或 RSI 变化。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_neutral_boundary_fact_classifications(
    pair_rows: JsonRows,
    *,
    total_count: int,
) -> JsonDict | None:
    merged_counts: dict[str, int] = {}
    merged_low_confidence_detail_counts: dict[str, int] = {}
    merged_medium_volatility_detail_counts: dict[str, int] = {}
    merged_high_position_medium_detail_counts: dict[str, int] = {}
    merged_high_position_medium_expression_counts: dict[str, int] = {}
    merged_low_confidence_high_position_counts: dict[str, int] = {}
    merged_low_confidence_high_position_read_counts: dict[str, int] = {}
    low_confidence_detail_count = 0
    medium_volatility_detail_count = 0
    high_position_medium_detail_count = 0
    low_confidence_high_position_detail_count = 0
    weighted_confidence_sum = 0.0
    weighted_confidence_weight = 0
    weighted_medium_confidence_sum = 0.0
    weighted_medium_confidence_weight = 0
    weighted_high_position_confidence_sum = 0.0
    weighted_high_position_confidence_weight = 0
    for row in pair_rows:
        classification = _dict_or_empty(row.get("neutral_boundary_fact_classification"))
        if not classification:
            continue
        counts = _dict_or_empty(classification.get("classification_counts"))
        if not counts:
            continue
        for key, value in counts.items():
            merged_counts[str(key)] = int(merged_counts.get(str(key), 0) + int(_safe_float(value) or 0))
        detail = _dict_or_empty(classification.get("low_confidence_detail"))
        if not detail:
            continue
        low_confidence_detail_count += int(_safe_float(detail.get("low_confidence_count")) or 0)
        detail_counts = _dict_or_empty(detail.get("breakdown_counts"))
        for key, value in detail_counts.items():
            merged_low_confidence_detail_counts[str(key)] = int(
                merged_low_confidence_detail_counts.get(str(key), 0) + int(_safe_float(value) or 0)
            )
        mean_confidence = _safe_float(detail.get("market_env_confidence_mean_within_low_confidence"))
        detail_weight = int(_safe_float(detail.get("low_confidence_count")) or 0)
        if mean_confidence is not None and detail_weight > 0:
            weighted_confidence_sum += float(mean_confidence) * detail_weight
            weighted_confidence_weight += detail_weight
        medium_detail = _dict_or_empty(classification.get("medium_volatility_detail"))
        if not medium_detail:
            continue
        medium_volatility_detail_count += int(_safe_float(medium_detail.get("medium_volatility_count")) or 0)
        medium_counts = _dict_or_empty(medium_detail.get("breakdown_counts"))
        for key, value in medium_counts.items():
            merged_medium_volatility_detail_counts[str(key)] = int(
                merged_medium_volatility_detail_counts.get(str(key), 0) + int(_safe_float(value) or 0)
            )
        medium_mean_confidence = _safe_float(
            medium_detail.get("market_env_confidence_mean_within_medium_volatility")
        )
        medium_detail_weight = int(_safe_float(medium_detail.get("medium_volatility_count")) or 0)
        if medium_mean_confidence is not None and medium_detail_weight > 0:
            weighted_medium_confidence_sum += float(medium_mean_confidence) * medium_detail_weight
            weighted_medium_confidence_weight += medium_detail_weight
        high_position_detail = _dict_or_empty(medium_detail.get("high_position_medium_neutral_detail"))
        if not high_position_detail:
            continue
        high_position_medium_detail_count += int(
            _safe_float(high_position_detail.get("high_position_medium_count")) or 0
        )
        low_confidence_high_position_detail = _dict_or_empty(
            high_position_detail.get("low_confidence_high_position_detail")
        )
        high_position_counts = _dict_or_empty(high_position_detail.get("breakdown_counts"))
        for key, value in high_position_counts.items():
            merged_high_position_medium_detail_counts[str(key)] = int(
                merged_high_position_medium_detail_counts.get(str(key), 0) + int(_safe_float(value) or 0)
            )
        expression_counts = _dict_or_empty(high_position_detail.get("candidate_expression_counts"))
        for key, value in expression_counts.items():
            merged_high_position_medium_expression_counts[str(key)] = int(
                merged_high_position_medium_expression_counts.get(str(key), 0) + int(_safe_float(value) or 0)
            )
        high_position_mean_confidence = _safe_float(
            high_position_detail.get("market_env_confidence_mean_within_high_position_medium")
        )
        high_position_weight = int(_safe_float(high_position_detail.get("high_position_medium_count")) or 0)
        if high_position_mean_confidence is not None and high_position_weight > 0:
            weighted_high_position_confidence_sum += float(high_position_mean_confidence) * high_position_weight
            weighted_high_position_confidence_weight += high_position_weight
        if low_confidence_high_position_detail:
            low_confidence_high_position_detail_count += int(
                _safe_float(
                    low_confidence_high_position_detail.get("low_confidence_high_position_count")
                )
                or 0
            )
            low_confidence_counts = _dict_or_empty(low_confidence_high_position_detail.get("breakdown_counts"))
            low_confidence_read_counts = _dict_or_empty(low_confidence_high_position_detail.get("candidate_read_counts"))
            for key, value in low_confidence_counts.items():
                merged_low_confidence_high_position_counts[str(key)] = int(
                    merged_low_confidence_high_position_counts.get(str(key), 0) + int(_safe_float(value) or 0)
                )
            for key, value in low_confidence_read_counts.items():
                merged_low_confidence_high_position_read_counts[str(key)] = int(
                    merged_low_confidence_high_position_read_counts.get(str(key), 0) + int(_safe_float(value) or 0)
                )
    if not merged_counts:
        return None
    denominator = int(total_count)
    dominant_boundary_type = max(
        merged_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    candidate_read_by_type = {
        "medium_volatility_neutral_boundary": "low_confidence_neutral_boundary_or_medium_volatility_neutral_boundary",
        "low_confidence_neutral_boundary": "low_confidence_neutral_boundary",
        "turn_context_neutral_boundary": "turn_risk_neutral_boundary",
        "short_run_neutral_boundary": "short_run_neutral_boundary",
        "calm_neutral_low_volatility_like": "calm_neutral_low_volatility_like",
    }
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": denominator,
        "classification_mode": "multi_label_not_exclusive",
        "classification_counts": dict(
            sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "classification_rates": {
            key: (float(value / denominator) if denominator > 0 else None)
            for key, value in sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        },
        "low_confidence_detail": _merge_low_confidence_neutral_boundary_detail(
            merged_low_confidence_detail_counts,
            low_confidence_count=low_confidence_detail_count,
            weighted_confidence_sum=weighted_confidence_sum,
            weighted_confidence_weight=weighted_confidence_weight,
            sample_count=denominator,
        ),
        "medium_volatility_detail": _merge_medium_volatility_neutral_boundary_detail(
            merged_medium_volatility_detail_counts,
            medium_volatility_count=medium_volatility_detail_count,
            weighted_medium_confidence_sum=weighted_medium_confidence_sum,
            weighted_medium_confidence_weight=weighted_medium_confidence_weight,
            high_position_medium_detail=_merge_high_position_medium_neutral_detail(
                merged_high_position_medium_detail_counts,
                merged_expression_counts=merged_high_position_medium_expression_counts,
                low_confidence_high_position_detail=_merge_low_confidence_high_position_detail(
                    merged_low_confidence_high_position_counts,
                    merged_read_counts=merged_low_confidence_high_position_read_counts,
                    low_confidence_high_position_count=low_confidence_high_position_detail_count,
                    sample_count=denominator,
                ),
                high_position_medium_count=high_position_medium_detail_count,
                weighted_high_position_confidence_sum=weighted_high_position_confidence_sum,
                weighted_high_position_confidence_weight=weighted_high_position_confidence_weight,
                sample_count=denominator,
            ),
            sample_count=denominator,
        ),
        "dominant_boundary_type": dominant_boundary_type,
        "candidate_read": candidate_read_by_type.get(dominant_boundary_type),
        "human_read": "跨指数汇总 low_volatility -> neutral 的只读边界分类，用于决定下一轮先修哪类事实表达。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_medium_volatility_neutral_boundary_detail(
    merged_counts: dict[str, int],
    *,
    medium_volatility_count: int,
    weighted_medium_confidence_sum: float,
    weighted_medium_confidence_weight: int,
    high_position_medium_detail: JsonDict | None,
    sample_count: int,
) -> JsonDict | None:
    if not merged_counts and medium_volatility_count <= 0:
        return None
    dominant_medium_volatility_subreason = (
        max(merged_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if merged_counts
        else None
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "medium_volatility_count": int(medium_volatility_count),
        "market_env_confidence_mean_within_medium_volatility": (
            float(weighted_medium_confidence_sum / weighted_medium_confidence_weight)
            if weighted_medium_confidence_weight > 0
            else None
        ),
        "high_position_medium_neutral_detail": high_position_medium_detail,
        "breakdown_counts": dict(
            sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "breakdown_rates_within_medium_volatility": {
            key: (float(value / medium_volatility_count) if medium_volatility_count > 0 else None)
            for key, value in sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        },
        "dominant_medium_volatility_subreason": dominant_medium_volatility_subreason,
        "human_read": "跨指数 medium 波动子画像：判断 medium 波动主要和低置信、转折上下文、60日位置或 RSI 变化哪个叠加。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _axis_driver_row_by_axis(axis_driver: JsonDict) -> dict[str, JsonDict]:
    rows = _list_or_empty(axis_driver.get("driver_priorities"))
    out: dict[str, JsonDict] = {}
    for item in rows:
        row = _dict_or_empty(item)
        axis = str(row.get("axis") or "")
        if axis:
            out[axis] = row
    return out


def _build_multi_window_axis_driver_summary(windows: JsonRows) -> JsonDict:
    top_axis_counts: dict[str, int] = {}
    axis_rates: dict[str, list[float]] = {}
    axis_high_or_severe_counts: dict[str, int] = {}
    window_top_drivers: JsonRows = []
    mismatch_pair_counts: dict[tuple[str, str], int] = {}
    mismatch_pair_windows: dict[tuple[str, str], set[int]] = {}
    mismatch_window_rows: JsonRows = []
    for window in windows:
        axis_driver = _dict_or_empty(window.get("axis_driver_breakdown"))
        axis_driver_rows = _axis_driver_row_by_axis(axis_driver)
        top_axis = str(axis_driver.get("top_driver_axis") or "")
        if top_axis:
            top_axis_counts[top_axis] = int(top_axis_counts.get(top_axis, 0) + 1)
        lookback = int(_safe_float(window.get("lookback_trade_days")) or 0)
        window_top_drivers.append(
            {
                "lookback_trade_days": lookback,
                "top_driver_axis": top_axis,
                "top_driver_rate": _safe_float(
                    axis_driver_rows.get(top_axis, {}).get("rate")
                ),
                "top_driver_severity": str(
                    axis_driver_rows.get(top_axis, {}).get("severity") or ""
                ),
            }
        )
        for axis, row in axis_driver_rows.items():
            rate = _safe_float(row.get("rate"))
            if rate is not None:
                axis_rates.setdefault(axis, []).append(float(rate))
            if str(row.get("severity") or "") in {"high", "severe"}:
                axis_high_or_severe_counts[axis] = int(axis_high_or_severe_counts.get(axis, 0) + 1)
        mismatches = _list_or_empty(axis_driver.get("semantic_mismatch_breakdown"))
        mismatch_window_rows.append(
            {
                "lookback_trade_days": lookback,
                "semantic_mismatch_rate": window.get("semantic_proxy_mismatch_rate"),
                "top_mismatches": mismatches,
            }
        )
        for mismatch in mismatches:
            mismatch_row = _dict_or_empty(mismatch)
            if not mismatch_row:
                continue
            key = (
                str(mismatch_row.get("predicted") or ""),
                str(mismatch_row.get("proxy") or ""),
            )
            mismatch_pair_counts[key] = int(
                mismatch_pair_counts.get(key, 0) + int(_safe_float(mismatch_row.get("count")) or 0)
            )
            mismatch_pair_windows.setdefault(key, set()).add(lookback)

    axis_mean_rates = {
        axis: float(np.mean(values))
        for axis, values in sorted(axis_rates.items())
        if values
    }
    persistent_axes = [
        {
            "axis": axis,
            "high_or_severe_window_count": int(count),
            "window_count": int(len(windows)),
            "mean_rate": axis_mean_rates.get(axis),
        }
        for axis, count in sorted(
            axis_high_or_severe_counts.items(),
            key=lambda item: (-int(item[1]), -float(axis_mean_rates.get(item[0]) or 0.0), str(item[0])),
        )
    ]
    mismatch_rows = [
        {
            "predicted": predicted,
            "proxy": proxy,
            "count": int(count),
        }
        for (predicted, proxy), count in sorted(
            mismatch_pair_counts.items(),
            key=lambda item: (-int(item[1]), item[0][0], item[0][1]),
        )[:8]
    ]
    mismatch_pair_summary = [
        {
            "predicted": predicted,
            "proxy": proxy,
            "total_count": int(count),
            "window_count": int(len(mismatch_pair_windows.get((predicted, proxy), set()))),
            "lookback_trade_days": sorted(int(value) for value in mismatch_pair_windows.get((predicted, proxy), set())),
        }
        for (predicted, proxy), count in sorted(
            mismatch_pair_counts.items(),
            key=lambda item: (
                -len(mismatch_pair_windows.get(item[0], set())),
                -int(item[1]),
                item[0][0],
                item[0][1],
            ),
        )[:8]
    ]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "window_count": int(len(windows)),
        "top_driver_axis_counts": top_axis_counts,
        "axis_mean_rates": axis_mean_rates,
        "persistent_high_or_severe_axes": persistent_axes,
        "window_top_drivers": window_top_drivers,
        "semantic_mismatch_breakdown_by_window": mismatch_rows,
        "semantic_mismatch_window_rows": mismatch_window_rows,
        "semantic_mismatch_pair_summary": mismatch_pair_summary,
        "human_read": "跨 60/120/252 日窗口看主因是否稳定，避免只拿单一窗口下结论。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_multi_index_axis_consensus_review(by_index_symbol: JsonDict) -> JsonDict:
    rows: JsonRows = []
    axis_index_counts: dict[str, int] = {}
    axis_window_counts: dict[str, int] = {}
    mismatch_pair_counts: dict[tuple[str, str], int] = {}
    mismatch_pair_index_symbols: dict[tuple[str, str], set[str]] = {}
    mismatch_pair_window_counts: dict[tuple[str, str], int] = {}
    mismatch_fact_profile_rows: JsonRows = []
    for symbol, payload in by_index_symbol.items():
        payload_row = _dict_or_empty(payload)
        if not payload_row or str(payload_row.get("status") or "") != "ok":
            continue
        state_axis = _dict_or_empty(payload_row.get("market_state_axis_review"))
        historical_window_stability = _dict_or_empty(state_axis.get("historical_window_stability"))
        window_summary = _dict_or_empty(historical_window_stability.get("multi_window_axis_driver_summary"))
        if not window_summary:
            continue
        top_counts = _dict_or_empty(window_summary.get("top_driver_axis_counts"))
        dominant_axis = ""
        if top_counts:
            dominant_axis = max(
                top_counts.items(),
                key=lambda item: (int(_safe_float(item[1]) or 0), str(item[0])),
            )[0]
        if dominant_axis:
            axis_index_counts[dominant_axis] = int(axis_index_counts.get(dominant_axis, 0) + 1)
        for axis, count in top_counts.items():
            axis_window_counts[str(axis)] = int(
                axis_window_counts.get(str(axis), 0) + int(_safe_float(count) or 0)
            )
        mismatch_pairs = _list_or_empty(window_summary.get("semantic_mismatch_pair_summary"))
        for pair in mismatch_pairs:
            pair_row = _dict_or_empty(pair)
            if not pair_row:
                continue
            key = (str(pair_row.get("predicted") or ""), str(pair_row.get("proxy") or ""))
            mismatch_pair_counts[key] = int(
                mismatch_pair_counts.get(key, 0) + int(_safe_float(pair_row.get("total_count")) or 0)
            )
            mismatch_pair_window_counts[key] = int(
                mismatch_pair_window_counts.get(key, 0) + int(_safe_float(pair_row.get("window_count")) or 0)
            )
            mismatch_pair_index_symbols.setdefault(key, set()).add(str(symbol))
        fact_profile = _dict_or_empty(historical_window_stability.get("semantic_mismatch_fact_profile"))
        fact_pairs = _list_or_empty(fact_profile.get("pairs"))
        for pair in fact_pairs:
            pair_row = _dict_or_empty(pair)
            if not pair_row:
                continue
            mismatch_fact_profile_rows.append(
                {
                    "index_symbol": str(symbol),
                    **pair_row,
                }
            )
        rows.append(
            {
                "index_symbol": str(symbol),
                "dominant_axis": dominant_axis,
                "top_driver_axis_counts": top_counts,
                "persistent_high_or_severe_axes": window_summary.get("persistent_high_or_severe_axes"),
                "top_semantic_mismatch_pairs": mismatch_pairs[:5],
                "top_semantic_mismatch_fact_profile": fact_pairs[:5],
            }
        )

    consensus_axis = ""
    if axis_index_counts:
        consensus_axis = max(
            axis_index_counts.items(),
            key=lambda item: (int(item[1] or 0), int(axis_window_counts.get(item[0], 0)), str(item[0])),
        )[0]
    semantic_mismatch_pair_consensus = [
        {
            "predicted": predicted,
            "proxy": proxy,
            "total_count": int(mismatch_pair_counts.get((predicted, proxy), 0)),
            "index_count": int(len(mismatch_pair_index_symbols.get((predicted, proxy), set()))),
            "index_symbols": sorted(mismatch_pair_index_symbols.get((predicted, proxy), set())),
            "window_count_sum": int(mismatch_pair_window_counts.get((predicted, proxy), 0)),
        }
        for (predicted, proxy), _count in sorted(
            mismatch_pair_counts.items(),
            key=lambda item: (
                -len(mismatch_pair_index_symbols.get(item[0], set())),
                -int(mismatch_pair_window_counts.get(item[0], 0)),
                -int(item[1]),
                item[0][0],
                item[0][1],
            ),
        )[:10]
    ]
    fact_profile_by_pair: dict[tuple[str, str], JsonRows] = {}
    for row in mismatch_fact_profile_rows:
        key = (str(row.get("predicted") or ""), str(row.get("proxy") or ""))
        if key[0] and key[1]:
            fact_profile_by_pair.setdefault(key, []).append(row)

    fact_profile_pair_summary: JsonRows = []
    weighted_metric_keys = (
        "market_trend_strength_mean",
        "market_env_confidence_mean",
        "low_confidence_rate",
        "drawdown_from_60d_high_mean",
        "rally_from_60d_low_mean",
        "turn_context_guard_rate",
        "short_run_context_rate",
    )
    for (predicted, proxy), pair_rows in fact_profile_by_pair.items():
        total_count = int(sum(int(_safe_float(row.get("sample_count")) or 0) for row in pair_rows))
        merged_distribution: dict[str, int] = {}
        for row in pair_rows:
            distribution = _dict_or_empty(row.get("market_volatility_state_distribution"))
            for state, count in distribution.items():
                merged_distribution[str(state)] = int(
                    merged_distribution.get(str(state), 0) + int(_safe_float(count) or 0)
                )
        summary_row: JsonDict = {
            "predicted": predicted,
            "proxy": proxy,
            "sample_count": total_count,
            "index_count": int(len({str(row.get("index_symbol") or "") for row in pair_rows})),
            "index_symbols": sorted({str(row.get("index_symbol") or "") for row in pair_rows}),
            "market_volatility_state_distribution": dict(
                sorted(merged_distribution.items(), key=lambda item: (-int(item[1]), item[0]))
            ),
            "probability_top1_label_distribution": {predicted: total_count},
            "human_read": (
                f"跨指数汇总：MarketEnv 概率 Top1 把 `{proxy}` 事实画像说成 `{predicted}`；"
                "用于判断下一步优先修哪类只读边界表达。"
            ),
        }
        for metric in weighted_metric_keys:
            numerator = 0.0
            denominator = 0
            for row in pair_rows:
                value = _safe_float(row.get(metric))
                weight = int(_safe_float(row.get("sample_count")) or 0)
                if value is None or weight <= 0:
                    continue
                numerator += float(value) * weight
                denominator += weight
            summary_row[metric] = float(numerator / denominator) if denominator else None
        summary_row["neutral_boundary_fact_classification"] = _merge_neutral_boundary_fact_classifications(
            pair_rows,
            total_count=total_count,
        )
        fact_profile_pair_summary.append(summary_row)
    fact_profile_pair_summary = sorted(
        fact_profile_pair_summary,
        key=lambda item: (
            -int(_safe_float(item.get("index_count")) or 0),
            -int(_safe_float(item.get("sample_count")) or 0),
            str(item.get("predicted") or ""),
            str(item.get("proxy") or ""),
        ),
    )[:12]
    probability_top1_label_totals: dict[str, int] = {}
    for row in fact_profile_pair_summary:
        predicted = str(row.get("predicted") or "")
        if predicted:
            probability_top1_label_totals[predicted] = int(
                probability_top1_label_totals.get(predicted, 0)
                + int(_safe_float(row.get("sample_count")) or 0)
            )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "index_count": int(len(rows)),
        "consensus_top_driver_axis": consensus_axis,
        "dominant_axis_index_counts": axis_index_counts,
        "top_driver_axis_window_counts": axis_window_counts,
        "semantic_mismatch_pair_consensus": semantic_mismatch_pair_consensus,
        "semantic_mismatch_fact_profile": {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "probability_top1_label_distribution": dict(
                sorted(
                    probability_top1_label_totals.items(),
                    key=lambda item: (-int(item[1]), item[0]),
                )
            ),
            "pair_summary": fact_profile_pair_summary,
            "pairs": sorted(
                mismatch_fact_profile_rows,
                key=lambda item: (
                    -int(_safe_float(item.get("sample_count")) or 0),
                    str(item.get("index_symbol") or ""),
                ),
            )[:20],
            "human_read": "跨指数保留高频错配画像明细，便于看同一错配在不同指数上是否有类似事实特征。",
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "by_index": rows,
        "human_read": "跨指数看主因是否一致；只用于定位 MarketEnv 准确性短板，不用于交易裁决。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_build_axis_driver_breakdown",
    "_build_neutral_boundary_fact_classification",
    "_build_medium_volatility_neutral_boundary_detail",
    "_merge_neutral_boundary_fact_classifications",
    "_merge_medium_volatility_neutral_boundary_detail",
    "_axis_driver_row_by_axis",
    "_build_multi_window_axis_driver_summary",
    "_build_multi_index_axis_consensus_review",
)
