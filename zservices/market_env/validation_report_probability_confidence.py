"""
文件路径：zservices/market_env/validation_report_probability_confidence.py
文件名：validation_report_probability_confidence.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 probability_confidence 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

import json
import math
from typing import Protocol

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_market_env_core import _current_env_label_series
from zservices.market_env.validation_report_utils import (
    _build_turn_overlap_mask,
    _distribution,
    _mean_if_present,
    _normalize_env_label,
    _parse_probability_distribution,
    _parse_probability_distribution_for_label,
    _safe_float,
    _short_run_context_mask,
)

MARKET_ENV_PROBABILITY_LABEL_ORDER: tuple[str, ...] = (
    "high_volatility",
    "low_volatility",
    "trend_up",
    "trend_down",
    "neutral",
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _ValidationConfigLike(Protocol):
    @property
    def low_confidence_threshold(self) -> float: ...

    @property
    def calibration_bin_edges(self) -> tuple[float, ...]: ...

    @property
    def calibration_gap_tolerance(self) -> float: ...

    @property
    def turn_tolerance_days(self) -> int: ...


def _current_run_length(values: pd.Series) -> int:
    if values.empty:
        return 0
    last_value = values.iloc[-1]
    count = 0
    for value in reversed(values.tolist()):
        if value != last_value:
            break
        count += 1
    return int(count)


def _dict_or_empty(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _bool_at(series: pd.Series, index: object) -> bool:
    if index not in series.index:
        return False
    return bool(series.reindex([index]).iloc[0])


def _float_at(series: pd.Series, index: object) -> float | None:
    if index not in series.index:
        return None
    return _safe_float(series.reindex([index]).iloc[0])


def _probability_top1_label(value: object) -> str:
    distribution = _parse_probability_distribution_for_label(value)
    if not distribution:
        return "unknown"
    label, _probability = max(distribution.items(), key=lambda item: float(item[1]))
    return _normalize_env_label(label)


def _serialize_probability_distribution(distribution: dict[str, float]) -> str:
    cleaned: dict[str, float] = {}
    for label in MARKET_ENV_PROBABILITY_LABEL_ORDER:
        value = _safe_float(distribution.get(label))
        if value is not None and value >= 0.0:
            cleaned[str(label)] = float(value)
    for label, value in distribution.items():
        if label in cleaned:
            continue
        number = _safe_float(value)
        if number is not None and number >= 0.0:
            cleaned[str(label)] = float(number)
    total = float(sum(cleaned.values()))
    if total > 0.0:
        cleaned = {label: float(value / total) for label, value in cleaned.items()}
    return json.dumps(cleaned, ensure_ascii=True, sort_keys=True)


def _apply_boundary_confidence_calibration_proxy(
    frame: pd.DataFrame,
    *,
    target_dates: set[str],
    config: _ValidationConfigLike,
) -> int:
    if not target_dates or "trade_date" not in frame.columns or "market_env_confidence" not in frame.columns:
        return 0
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    confidence = pd.to_numeric(frame["market_env_confidence"], errors="coerce")
    target_confidence = min(0.42, float(config.low_confidence_threshold) + 0.05)
    changed = 0
    for idx in frame.index[trade_dates.isin(target_dates)]:
        current = _float_at(confidence, idx)
        if current is None or current >= float(config.low_confidence_threshold):
            continue
        frame.at[idx, "market_env_confidence"] = float(max(current, target_confidence))
        changed += 1
    return int(changed)


def _build_low_confidence_high_position_detail(
    *,
    group: pd.DataFrame,
    low_confidence_high_position: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
    rsi_move: pd.Series,
) -> JsonDict:
    sample_count = int(len(group))
    low_confidence_high_position_count = int(low_confidence_high_position.sum())
    if low_confidence_high_position_count <= 0:
        return {
            "status": "not_enough_low_confidence_high_position_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "low_confidence_high_position_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_low_confidence_high_position": {},
            "candidate_read_counts": {},
            "dominant_low_confidence_high_position_read": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    transition_risk = low_confidence_high_position & (turn_context | rsi_move)
    consolidation_like = (
        low_confidence_high_position
        & ~turn_context
        & ~short_run_context
        & ~rsi_move
    )
    breakdown_counts = {
        "low_confidence_high_position_with_turn_context": int(
            (low_confidence_high_position & turn_context).sum()
        ),
        "low_confidence_high_position_with_rsi_move": int(
            (low_confidence_high_position & rsi_move).sum()
        ),
        "low_confidence_high_position_with_turn_context_and_rsi_move": int(
            (low_confidence_high_position & turn_context & rsi_move).sum()
        ),
        "low_confidence_high_position_with_short_run_context": int(
            (low_confidence_high_position & short_run_context).sum()
        ),
        "low_confidence_high_position_transition_risk_like": int(transition_risk.sum()),
        "low_confidence_high_position_consolidation_like": int(consolidation_like.sum()),
    }
    candidate_read_counts = {
        "low_confidence_high_position_transition_risk_neutral": int(transition_risk.sum()),
        "low_confidence_high_position_turn_risk_neutral": int(
            (low_confidence_high_position & turn_context).sum()
        ),
        "low_confidence_high_position_momentum_shift_neutral": int(
            (low_confidence_high_position & rsi_move).sum()
        ),
        "low_confidence_high_position_consolidation_neutral": int(consolidation_like.sum()),
    }
    dominant_read = max(
        candidate_read_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    detail_group = group.loc[low_confidence_high_position]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "low_confidence_high_position_count": low_confidence_high_position_count,
        "market_env_confidence_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "market_env_confidence",
        ),
        "rsi_5d_change_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "rsi_5d_change",
        ),
        "drawdown_from_60d_high_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "drawdown_from_60d_high",
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_low_confidence_high_position": {
            key: float(value / low_confidence_high_position_count)
            for key, value in breakdown_counts.items()
        },
        "candidate_read_counts": candidate_read_counts,
        "candidate_read_rates_within_low_confidence_high_position": {
            key: float(value / low_confidence_high_position_count)
            for key, value in candidate_read_counts.items()
        },
        "dominant_low_confidence_high_position_read": dominant_read,
        "business_question": "低置信高位 medium neutral 更像高位盘整，还是变盘前震荡。",
        "human_read": (
            "低置信高位子画像：若 transition_risk_like 高，更像变盘前震荡；"
            "若 consolidation_like 高，才更像高位盘整。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_confidence_neutral_boundary_detail(
    *,
    group: pd.DataFrame,
    volatility_state: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
) -> JsonDict:
    sample_count = int(len(group))
    low_confidence_count = int(low_confidence.sum())
    if low_confidence_count <= 0:
        return {
            "status": "not_enough_low_confidence_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "low_confidence_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_low_confidence": {},
            "dominant_low_confidence_subreason": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    medium_volatility = volatility_state.eq("medium")
    low_volatility = volatility_state.eq("low")
    isolated_low_confidence = low_confidence & ~medium_volatility & ~turn_context & ~short_run_context
    breakdown_counts = {
        "low_confidence_with_medium_volatility": int((low_confidence & medium_volatility).sum()),
        "low_confidence_with_low_volatility_state": int((low_confidence & low_volatility).sum()),
        "low_confidence_with_turn_context": int((low_confidence & turn_context).sum()),
        "low_confidence_with_short_run_context": int((low_confidence & short_run_context).sum()),
        "low_confidence_with_medium_volatility_and_turn_context": int(
            (low_confidence & medium_volatility & turn_context).sum()
        ),
        "isolated_low_confidence_without_medium_turn_or_short_run": int(isolated_low_confidence.sum()),
    }
    dominant_low_confidence_subreason = max(
        breakdown_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    confidence = (
        pd.to_numeric(group.loc[low_confidence, "market_env_confidence"], errors="coerce").dropna()
        if "market_env_confidence" in group.columns
        else pd.Series(dtype=float)
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "low_confidence_count": low_confidence_count,
        "market_env_confidence_mean_within_low_confidence": (
            float(confidence.mean()) if not confidence.empty else None
        ),
        "market_env_confidence_median_within_low_confidence": (
            float(confidence.median()) if not confidence.empty else None
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_low_confidence": {
            key: float(value / low_confidence_count) for key, value in breakdown_counts.items()
        },
        "dominant_low_confidence_subreason": dominant_low_confidence_subreason,
        "human_read": "低置信样本内部拆解：看它是不是主要叠加 medium 波动、转折上下文或短状态段。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_low_confidence_high_position_detail(
    merged_counts: dict[str, int],
    *,
    merged_read_counts: dict[str, int],
    low_confidence_high_position_count: int,
    sample_count: int,
) -> JsonDict | None:
    if not merged_counts and low_confidence_high_position_count <= 0:
        return None
    sorted_counts = dict(sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0])))
    sorted_read_counts = dict(
        sorted(merged_read_counts.items(), key=lambda item: (-int(item[1]), item[0]))
    )
    dominant_read = (
        max(sorted_read_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if sorted_read_counts
        else None
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "low_confidence_high_position_count": int(low_confidence_high_position_count),
        "breakdown_counts": sorted_counts,
        "breakdown_rates_within_low_confidence_high_position": {
            key: (
                float(value / low_confidence_high_position_count)
                if low_confidence_high_position_count > 0
                else None
            )
            for key, value in sorted_counts.items()
        },
        "candidate_read_counts": sorted_read_counts,
        "candidate_read_rates_within_low_confidence_high_position": {
            key: (
                float(value / low_confidence_high_position_count)
                if low_confidence_high_position_count > 0
                else None
            )
            for key, value in sorted_read_counts.items()
        },
        "dominant_low_confidence_high_position_read": dominant_read,
        "human_read": "跨指数低置信高位子画像：transition_risk_like 高则偏变盘前震荡，consolidation_like 高才偏高位盘整。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_low_confidence_neutral_boundary_detail(
    merged_counts: dict[str, int],
    *,
    low_confidence_count: int,
    weighted_confidence_sum: float,
    weighted_confidence_weight: int,
    sample_count: int,
) -> JsonDict | None:
    if not merged_counts and low_confidence_count <= 0:
        return None
    dominant_low_confidence_subreason = (
        max(merged_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if merged_counts
        else None
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "low_confidence_count": int(low_confidence_count),
        "market_env_confidence_mean_within_low_confidence": (
            float(weighted_confidence_sum / weighted_confidence_weight)
            if weighted_confidence_weight > 0
            else None
        ),
        "breakdown_counts": dict(
            sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "breakdown_rates_within_low_confidence": {
            key: (float(value / low_confidence_count) if low_confidence_count > 0 else None)
            for key, value in sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        },
        "dominant_low_confidence_subreason": dominant_low_confidence_subreason,
        "human_read": "跨指数低置信子画像：判断低置信主要和 medium 波动、转折上下文、短状态段哪个叠加。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _probability_distribution_column(frame: pd.DataFrame) -> str | None:
    for column in (
        "market_env_probability_distribution_json",
        "market_env_probability_distribution",
        "probability_distribution",
    ):
        if column in frame.columns:
            return column
    return None


def _mean_probability_distribution(frame: pd.DataFrame) -> dict[str, float] | None:
    column = _probability_distribution_column(frame)
    if column is None or frame.empty:
        return None
    sums: dict[str, float] = {}
    count = 0
    for value in frame[column].tolist():
        distribution = _parse_probability_distribution_for_label(value)
        if not distribution:
            continue
        count += 1
        for label, probability in distribution.items():
            normalized_label = _normalize_env_label(label)
            sums[normalized_label] = float(sums.get(normalized_label, 0.0) + float(probability))
    if count <= 0:
        return None
    return {label: float(value / count) for label, value in sums.items()}


def _probability_distribution_summary(distribution: dict[str, float] | None) -> JsonDict:
    if not distribution:
        return {
            "probability_distribution": {},
            "probability_top1_label": "probability_distribution_missing",
            "probability_top1_probability": None,
            "probability_top2_margin": None,
        }
    normalized: dict[str, float] = {}
    for label, value in distribution.items():
        normalized_label = _normalize_env_label(label)
        normalized[normalized_label] = float(normalized.get(normalized_label, 0.0) + float(value))
    ranked = sorted(normalized.items(), key=lambda item: (-float(item[1]), str(item[0])))
    top1_label, top1_probability = ranked[0]
    top2_probability = ranked[1][1] if len(ranked) > 1 else 0.0
    return {
        "probability_distribution": {label: float(value) for label, value in ranked},
        "probability_top1_label": str(top1_label),
        "probability_top1_probability": float(top1_probability),
        "probability_top2_margin": float(top1_probability - top2_probability),
    }


def _build_recent_probability_state_read(
    merged: pd.DataFrame,
    *,
    labels: pd.Series,
    guard_mask: pd.Series,
    guard_summary: JsonDict,
    latest_confidence: float | None,
    config: _ValidationConfigLike,
) -> JsonDict:
    latest_frame = merged.tail(1)
    recent_3 = merged.tail(3)
    recent_20 = merged.tail(20)
    recent_60 = merged.tail(60)
    latest_summary = _probability_distribution_summary(_mean_probability_distribution(latest_frame))
    recent_3_summary = _probability_distribution_summary(_mean_probability_distribution(recent_3))
    recent_20_summary = _probability_distribution_summary(_mean_probability_distribution(recent_20))
    recent_60_summary = _probability_distribution_summary(_mean_probability_distribution(recent_60))
    recent_20_labels = labels.tail(20)
    recent_3_guard = guard_mask.tail(3)
    recent_3_guard_rate = float(recent_3_guard.mean()) if len(recent_3_guard) else None
    latest_turn_risk = bool(guard_mask.iloc[-1]) if len(guard_mask) else False
    recent_3_turn_risk = bool(recent_3_guard.any()) if len(recent_3_guard) else False
    latest_top1 = str(latest_summary.get("probability_top1_label") or "")
    recent_20_top1_share = (
        float(recent_20_labels.eq(latest_top1).mean())
        if len(recent_20_labels) and latest_top1
        else None
    )
    state_persistence_read = (
        "recent_state_persistent"
        if recent_20_top1_share is not None and recent_20_top1_share >= 0.60
        else "recent_state_mixed_or_transitioning"
    )
    confidence_read = (
        "reasonable_uncertainty_possible"
        if latest_confidence is not None and latest_confidence < float(config.low_confidence_threshold)
        and (recent_3_turn_risk or state_persistence_read == "recent_state_mixed_or_transitioning")
        else "confidence_needs_probability_calibration_review"
        if latest_confidence is not None and latest_confidence < float(config.low_confidence_threshold)
        else "confidence_not_low"
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "canonical_market_state_expression": "probability_distribution",
        "does_not_create_second_market_state_expression": True,
        "source_columns": {
            "probability_distribution": _probability_distribution_column(merged),
            "probability_top1_label": "probability_distribution_top1_derived",
        },
        "latest_probability_read": latest_summary,
        "trailing_3d_probability_read": recent_3_summary,
        "trailing_20d_probability_read": recent_20_summary,
        "trailing_60d_probability_read": recent_60_summary,
        "state_persistence_read": {
            "probability_top1_label_run_length_days": _current_run_length(labels),
            "latest_top1_share_in_trailing_20d": recent_20_top1_share,
            "read": state_persistence_read,
        },
        "turn_risk_1_3d_read": {
            "latest_turn_risk_active": latest_turn_risk,
            "trailing_3d_turn_risk_active": recent_3_turn_risk,
            "trailing_3d_turn_context_guard_rate": recent_3_guard_rate,
            "guard_components_all_history": guard_summary,
        },
        "uncertainty_read": {
            "latest_market_env_confidence": latest_confidence,
            "low_confidence_threshold": float(config.low_confidence_threshold),
            "read": confidence_read,
            "human_read": (
                "低置信若发生在近期状态混合或 1-3 日转折风险附近，可能是合理不确定；"
                "若近期状态很稳定但仍低置信，才优先查概率校准或边界混淆。"
            ),
        },
        "validation_metrics_to_watch": [
            "label_quality_short_run_le_2d_rate_mean",
            "turn_capture_rate_mean",
            "turn_false_positive_rate_mean",
            "confidence_ece_proxy_mean",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "new_market_state_expression",
            "training_sample_filter",
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _summarize_low_confidence(
    frame: pd.DataFrame,
    *,
    actual_turn_dates: list[pd.Timestamp],
    config: _ValidationConfigLike,
) -> JsonDict:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce")
    mask = conf < float(config.low_confidence_threshold)
    count = int(mask.sum())
    sample_size = int(conf.notna().sum())
    labels = _current_env_label_series(frame)
    mismatch_mask = labels != frame["semantic_proxy_environment"]
    turn_overlap_mask = _build_turn_overlap_mask(
        frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    turn_overlap = int((mask & turn_overlap_mask).sum()) if count > 0 else 0
    harmful_mask = mask & mismatch_mask & ~turn_overlap_mask
    harmful_count = int(harmful_mask.sum())
    return {
        "threshold": float(config.low_confidence_threshold),
        "sample_count": count,
        "rate": float(count / sample_size) if sample_size > 0 else None,
        "proxy_mismatch_rate": float(mismatch_mask[mask].mean()) if count > 0 else None,
        "turn_overlap_rate": float(turn_overlap / count) if count > 0 else None,
        "harmful_count": harmful_count,
        "harmful_rate": float(harmful_count / sample_size) if sample_size > 0 else None,
        "harmful_share_within_low_confidence": float(harmful_count / count) if count > 0 else None,
    }


def _build_confidence_summary(frame: pd.DataFrame, config: _ValidationConfigLike) -> JsonDict:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").dropna()
    if conf.empty:
        return {
            "threshold": float(config.low_confidence_threshold),
            "sample_count": 0,
            "min": None,
            "p10": None,
            "p50": None,
            "p90": None,
            "max": None,
            "lt_threshold_rate": None,
        }
    return {
        "threshold": float(config.low_confidence_threshold),
        "sample_count": int(conf.shape[0]),
        "min": float(conf.min()),
        "p10": float(conf.quantile(0.10)),
        "p50": float(conf.quantile(0.50)),
        "p90": float(conf.quantile(0.90)),
        "max": float(conf.max()),
        "lt_threshold_rate": float((conf < float(config.low_confidence_threshold)).mean()),
    }


def _build_confidence_calibration(
    frame: pd.DataFrame,
    *,
    actual_turn_dates: list[pd.Timestamp],
    config: _ValidationConfigLike,
) -> JsonDict:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
    valid_mask = conf.notna()
    sample_size = int(valid_mask.sum())
    base = {
        "target_definition": "semantic_match_or_turn_overlap",
        "sample_count": sample_size,
        "accuracy_rate": None,
        "ece_proxy": None,
        "brier_proxy": None,
        "calibrated_low_confidence_rate": None,
        "overconfidence_rate": None,
        "underconfidence_rate": None,
        "bins": [],
    }
    if sample_size <= 0:
        return base

    labels = _current_env_label_series(frame)
    semantic_match = labels == frame["semantic_proxy_environment"]
    turn_overlap_mask = _build_turn_overlap_mask(
        frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    effective_correct = (semantic_match | turn_overlap_mask).astype(float)
    valid_conf = conf.loc[valid_mask].astype(float)
    valid_correct = effective_correct.loc[valid_mask].astype(float)
    calibrated_conf = pd.Series(np.nan, index=valid_conf.index, dtype=float)
    bins: JsonRows = []
    total_abs_gap = 0.0
    edges = tuple(float(value) for value in config.calibration_bin_edges)
    for idx in range(len(edges) - 1):
        low = float(edges[idx])
        high = float(edges[idx + 1])
        if idx == len(edges) - 2:
            bin_mask = (valid_conf >= low) & (valid_conf <= high)
        else:
            bin_mask = (valid_conf >= low) & (valid_conf < high)
        count = int(bin_mask.sum())
        if count <= 0:
            continue
        conf_mean = float(valid_conf.loc[bin_mask].mean())
        empirical_accuracy = float(valid_correct.loc[bin_mask].mean())
        gap = float(conf_mean - empirical_accuracy)
        calibrated_conf.loc[valid_conf.loc[bin_mask].index] = empirical_accuracy
        total_abs_gap += abs(gap) * count
        bins.append(
            {
                "bin_left": low,
                "bin_right": high,
                "sample_count": count,
                "confidence_mean": conf_mean,
                "empirical_accuracy": empirical_accuracy,
                "gap": gap,
            }
        )

    if calibrated_conf.isna().any():
        calibrated_conf = calibrated_conf.fillna(valid_conf)

    calibrated_array = calibrated_conf.to_numpy(dtype=float)
    raw_array = valid_conf.to_numpy(dtype=float)
    correct_array = valid_correct.to_numpy(dtype=float)
    gap_tolerance = float(config.calibration_gap_tolerance)
    return {
        "target_definition": "semantic_match_or_turn_overlap",
        "sample_count": sample_size,
        "accuracy_rate": float(correct_array.mean()),
        "ece_proxy": float(total_abs_gap / sample_size),
        "brier_proxy": float(np.mean((raw_array - correct_array) ** 2)),
        "calibrated_low_confidence_rate": float((calibrated_array < float(config.low_confidence_threshold)).mean()),
        "overconfidence_rate": float(((raw_array - calibrated_array) > gap_tolerance).mean()),
        "underconfidence_rate": float(((calibrated_array - raw_array) > gap_tolerance).mean()),
        "bins": bins,
    }


def _build_confidence_bucket_rows(
    *,
    frame: pd.DataFrame,
    conf: pd.Series,
    effective_correct: pd.Series,
    low_confidence: pd.Series,
    semantic_mismatch: pd.Series,
    turn_overlap: pd.Series,
) -> JsonRows:
    bucket_specs = [
        ("very_low", 0.0, 0.4),
        ("low", 0.4, 0.6),
        ("medium", 0.6, 0.8),
        ("high", 0.8, 0.9),
        ("very_high", 0.9, 1.000001),
    ]
    rows: JsonRows = []
    for idx, (bucket, low, high) in enumerate(bucket_specs):
        if idx == len(bucket_specs) - 1:
            mask = conf.ge(low) & conf.le(high)
        else:
            mask = conf.ge(low) & conf.lt(high)
        count = int(mask.fillna(False).sum())
        if count <= 0:
            rows.append(
                {
                    "bucket": bucket,
                    "left": float(low),
                    "right": float(high),
                    "sample_count": 0,
                    "confidence_mean": None,
                    "empirical_accuracy": None,
                    "semantic_mismatch_rate": None,
                    "turn_overlap_rate": None,
                    "low_confidence_rate": None,
                    "probability_top1_label_distribution": {},
                    "semantic_proxy_distribution": {},
                    "market_volatility_state_distribution": {},
                }
            )
            continue
        rows.append(
            {
                "bucket": bucket,
                "left": float(low),
                "right": float(high),
                "sample_count": count,
                "confidence_mean": float(conf.loc[mask].mean()),
                "empirical_accuracy": float(effective_correct.loc[mask].mean()),
                "semantic_mismatch_rate": float(semantic_mismatch.loc[mask].mean()),
                "turn_overlap_rate": float(turn_overlap.loc[mask].mean()),
                "low_confidence_rate": float(low_confidence.loc[mask].mean()),
                "probability_top1_label_distribution": (
                    _distribution(frame.loc[mask, "probability_top1_label"])
                    if "probability_top1_label" in frame.columns
                    else {}
                ),
                "semantic_proxy_distribution": _distribution(frame.loc[mask, "semantic_proxy_environment"]),
                "market_volatility_state_distribution": _distribution(
                    frame.loc[mask, "market_volatility_state"]
                    if "market_volatility_state" in frame.columns
                    else pd.Series(dtype=object)
                ),
            }
        )
    return rows


def _build_confidence_traceability_review(frame: pd.DataFrame) -> JsonDict:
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
    present_source_columns = [column for column in source_candidates if column in frame.columns]
    present_probability_columns = [column for column in probability_candidates if column in frame.columns]
    source_distribution: dict[str, int] = {}
    if present_source_columns:
        source_distribution = _distribution(frame[present_source_columns[0]])
    probability_available_rate: float | None = None
    if present_probability_columns:
        probability_column = present_probability_columns[0]
        probability_available_rate = float(frame[probability_column].notna().mean()) if len(frame) else None
    status = "complete"
    missing: list[str] = []
    if not present_source_columns:
        missing.append("per_row_prediction_source")
    if not present_probability_columns:
        missing.append("per_row_probability_distribution")
    if missing:
        status = "source_trace_missing"
    return {
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(frame)),
        "persisted_confidence_column": "market_env_confidence" in frame.columns,
        "present_source_columns": present_source_columns,
        "present_probability_columns": present_probability_columns,
        "missing_trace_columns": missing,
        "prediction_source_distribution": source_distribution,
        "probability_distribution_available_rate": probability_available_rate,
        "current_limitation": (
            "daily facts can audit persisted confidence values, but cannot split rows by model/fallback "
            "or inspect per-row probability vectors until source/probability columns are persisted."
            if missing
            else "daily facts include enough source/probability columns for per-row confidence source review."
        ),
        "next_minimal_action": (
            "If deeper source audit is needed, add facts-only provenance columns to daily facts in a separate "
            "zero-behavior patch after consumer impact review."
            if missing
            else "Use source/probability columns to compare model rows vs fallback rows."
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _summarize_probability_shape_rows(rows: JsonRows) -> JsonDict:
    count = int(len(rows))
    if count <= 0:
        return {
            "sample_count": 0,
            "top_probability_mean": None,
            "top_probability_p50": None,
            "top_probability_p90": None,
            "top2_margin_mean": None,
            "top2_margin_p50": None,
            "normalized_entropy_mean": None,
            "flat_distribution_rate": None,
            "near_uniform_rate": None,
            "single_class_distribution_rate": None,
            "top_label_distribution": {},
        }
    top_prob = pd.Series(
        [float(_safe_float(row.get("top_probability")) or 0.0) for row in rows],
        dtype=float,
    )
    margin = pd.Series(
        [float(_safe_float(row.get("top2_margin")) or 0.0) for row in rows],
        dtype=float,
    )
    entropy = pd.Series(
        [float(_safe_float(row.get("normalized_entropy")) or 0.0) for row in rows],
        dtype=float,
    )
    class_counts = pd.Series(
        [int(_safe_float(row.get("class_count")) or 0) for row in rows],
        dtype=int,
    )
    return {
        "sample_count": count,
        "top_probability_mean": float(top_prob.mean()),
        "top_probability_p50": float(top_prob.quantile(0.50)),
        "top_probability_p90": float(top_prob.quantile(0.90)),
        "top2_margin_mean": float(margin.mean()),
        "top2_margin_p50": float(margin.quantile(0.50)),
        "normalized_entropy_mean": float(entropy.mean()),
        "flat_distribution_rate": float(margin.lt(0.10).mean()),
        "near_uniform_rate": float(entropy.ge(0.95).mean()),
        "single_class_distribution_rate": float(class_counts.le(1).mean()),
        "top_label_distribution": _distribution(pd.Series([str(row["top_label"]) for row in rows])),
    }


def _top_probability_boundary_rows(
    rows: JsonRows,
    *,
    group_fields: list[str],
    limit: int = 8,
) -> JsonRows:
    if not rows:
        return []
    frame = pd.DataFrame(rows)
    required = [field for field in group_fields if field in frame.columns]
    if not required:
        return []
    grouped = (
        frame.groupby(required, dropna=False)
        .agg(
            sample_count=("top_probability", "size"),
            low_confidence_rate=("is_low_confidence", "mean"),
            semantic_mismatch_rate=("is_semantic_mismatch", "mean"),
            top_probability_mean=("top_probability", "mean"),
            top2_margin_mean=("top2_margin", "mean"),
            normalized_entropy_mean=("normalized_entropy", "mean"),
        )
        .reset_index()
        .sort_values(["sample_count", "top2_margin_mean"], ascending=[False, True])
        .head(limit)
    )
    output: JsonRows = []
    for _, row in grouped.iterrows():
        item: JsonDict = {field: str(row[field]) for field in required}
        item.update(
            {
                "sample_count": int(row["sample_count"]),
                "low_confidence_rate": float(row["low_confidence_rate"]),
                "semantic_mismatch_rate": float(row["semantic_mismatch_rate"]),
                "top_probability_mean": float(row["top_probability_mean"]),
                "top2_margin_mean": float(row["top2_margin_mean"]),
                "normalized_entropy_mean": float(row["normalized_entropy_mean"]),
            }
        )
        output.append(item)
    return output


def _build_flat_probability_label_boundary_review(rows: JsonRows) -> JsonDict:
    flat_rows = [row for row in rows if float(_safe_float(row.get("top2_margin")) or 0.0) < 0.10]
    sample_count = int(len(flat_rows))
    return {
        "status": "candidate_observing" if sample_count else "no_flat_probability_rows",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "flat_probability_definition": "top1_probability_minus_top2_probability < 0.10",
        "low_confidence_rate": (
            float(np.mean([bool(row.get("is_low_confidence")) for row in flat_rows]))
            if flat_rows
            else None
        ),
        "semantic_mismatch_rate": (
            float(np.mean([bool(row.get("is_semantic_mismatch")) for row in flat_rows]))
            if flat_rows
            else None
        ),
        "top_probability_label_pairs": _top_probability_boundary_rows(
            flat_rows,
            group_fields=["top_label", "second_label"],
        ),
        "probability_top1_semantic_proxy_pairs": _top_probability_boundary_rows(
            flat_rows,
            group_fields=["probability_top1_label", "semantic_proxy_environment"],
        ),
        "prediction_source_pairs": _top_probability_boundary_rows(
            flat_rows,
            group_fields=["source", "top_label", "second_label"],
        ),
        "human_read": "优先看哪些 top1/top2 概率边界最常把概率压平，再看这些样本对应的概率 Top1 与语义代理错配组合。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _axis_probability_distribution_rows(values: list[str], *, limit: int = 8) -> JsonRows:
    if not values:
        return []
    counts = _distribution(pd.Series(values, dtype=object))
    total = int(sum(int(value) for value in counts.values()))
    rows: JsonRows = []
    for label, count in sorted(counts.items(), key=lambda item: int(item[1]), reverse=True)[:limit]:
        rows.append(
            {
                "label": str(label),
                "sample_count": int(count),
                "sample_rate": float(int(count) / total) if total > 0 else None,
            }
        )
    return rows


def _axis_probability_margin_summary(margins: list[float]) -> JsonDict:
    if not margins:
        return {
            "sample_count": 0,
            "margin_mean": None,
            "margin_p50": None,
            "unclear_rate_lt_0_10": None,
        }
    series = pd.Series(margins, dtype=float)
    return {
        "sample_count": int(series.shape[0]),
        "margin_mean": float(series.mean()),
        "margin_p50": float(series.quantile(0.50)),
        "unclear_rate_lt_0_10": float(series.lt(0.10).mean()),
    }


def _build_axis_probability_combination_review(
    frame: pd.DataFrame,
    *,
    config: _ValidationConfigLike,
) -> JsonDict:
    probability_candidates = [
        "market_env_probability_distribution_json",
        "market_env_probability_distribution",
        "probability_distribution",
    ]
    probability_column = next((column for column in probability_candidates if column in frame.columns), None)
    base = {
        "review_version": "market_env_axis_probability_combination_review_v1",
        "status": "missing_probability_column",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(frame)),
        "probability_column": probability_column,
        "parsed_probability_count": 0,
        "axis_definitions": {
            "direction_axis": ["trend_up", "trend_down", "neutral"],
            "volatility_axis": ["high_volatility", "low_volatility"],
            "business_read": (
                "trend_up/trend_down/neutral 是方向轴，high_volatility/low_volatility 是波动轴；"
                "两组应分开读，再组合成类似 trend_down+high_volatility 的状态。"
            ),
        },
        "direction_axis": _axis_probability_margin_summary([]),
        "volatility_axis": _axis_probability_margin_summary([]),
        "legacy_cross_axis": _axis_probability_margin_summary([]),
        "top_combination_distribution": [],
        "legacy_top_second_pair_distribution": [],
        "consumer_impact_read": {
            "lgbm_rl_raw_probability_features": "continue_to_consume_same_numeric_probability_features",
            "trading_plan_evidence": "should_prefer_axis_or_combination_read_when_explaining_probability_state",
            "governance_read": "do_not_treat_five_labels_as_one_mutually_exclusive_business_axis",
        },
        "recommended_next_step": (
            "先用两轴 no-write 读板确认方向轴、波动轴分别哪里不稳；"
            "不要在证据不足时直接推进五标签 flatness 惩罚。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_change",
            "rl_observation_space_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "model_training_change",
            "market_env_training_target_change",
        ],
    }
    if probability_column is None:
        return base

    confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
        if "market_env_confidence" in frame.columns
        else pd.Series(np.nan, index=frame.index, dtype=float)
    )
    low_confidence = confidence.lt(float(config.low_confidence_threshold)).fillna(False)
    direction_labels = ["trend_up", "trend_down", "neutral"]
    volatility_labels = ["high_volatility", "low_volatility"]
    rows: JsonRows = []
    direction_margins: list[float] = []
    volatility_margins: list[float] = []
    legacy_margins: list[float] = []
    combinations: list[str] = []
    low_confidence_combinations: list[str] = []

    for idx, value in frame[probability_column].items():
        distribution = _parse_probability_distribution(value)
        if distribution is None:
            continue
        normalized_distribution: dict[str, float] = {}
        for label, probability in distribution.items():
            normalized_label = _normalize_env_label(label)
            normalized_distribution[normalized_label] = float(
                normalized_distribution.get(normalized_label, 0.0) + float(probability)
            )
        if not normalized_distribution:
            continue

        legacy_items = sorted(
            normalized_distribution.items(),
            key=lambda item: (float(item[1]), str(item[0])),
            reverse=True,
        )
        legacy_total = float(sum(float(value) for _, value in legacy_items))
        if legacy_total <= 0.0:
            continue
        legacy_probabilities = [
            float(probability / legacy_total)
            for _, probability in legacy_items
        ]
        legacy_top_label = str(legacy_items[0][0])
        legacy_second_label = str(legacy_items[1][0]) if len(legacy_items) > 1 else "none"
        legacy_top_probability = float(legacy_probabilities[0])
        legacy_second_probability = float(legacy_probabilities[1]) if len(legacy_probabilities) > 1 else 0.0
        legacy_margin = float(legacy_top_probability - legacy_second_probability)

        direction_values = {
            label: float(normalized_distribution.get(label, 0.0))
            for label in direction_labels
        }
        direction_total = float(sum(direction_values.values()))
        direction_top_label: str | None = None
        direction_margin: float | None = None
        if direction_total > 0.0:
            ranked_direction = sorted(
                (
                    (label, float(probability / direction_total))
                    for label, probability in direction_values.items()
                ),
                key=lambda item: (float(item[1]), str(item[0])),
                reverse=True,
            )
            direction_top_label = str(ranked_direction[0][0])
            direction_second_probability = float(ranked_direction[1][1]) if len(ranked_direction) > 1 else 0.0
            direction_margin = float(float(ranked_direction[0][1]) - direction_second_probability)
            direction_margins.append(direction_margin)

        volatility_values = {
            label: float(normalized_distribution.get(label, 0.0))
            for label in volatility_labels
        }
        volatility_total = float(sum(volatility_values.values()))
        volatility_top_label: str | None = None
        volatility_margin: float | None = None
        if volatility_total > 0.0:
            ranked_volatility = sorted(
                (
                    (label, float(probability / volatility_total))
                    for label, probability in volatility_values.items()
                ),
                key=lambda item: (float(item[1]), str(item[0])),
                reverse=True,
            )
            volatility_top_label = str(ranked_volatility[0][0])
            volatility_second_probability = float(ranked_volatility[1][1]) if len(ranked_volatility) > 1 else 0.0
            volatility_margin = float(float(ranked_volatility[0][1]) - volatility_second_probability)
            volatility_margins.append(volatility_margin)

        combination = None
        if direction_top_label is not None and volatility_top_label is not None:
            combination = f"{direction_top_label}+{volatility_top_label}"
            combinations.append(combination)
            if _bool_at(low_confidence, idx):
                low_confidence_combinations.append(combination)

        legacy_margins.append(legacy_margin)
        rows.append(
            {
                "top_probability": legacy_top_probability,
                "top2_margin": legacy_margin,
                "normalized_entropy": 0.0,
                "is_low_confidence": _bool_at(low_confidence, idx),
                "is_semantic_mismatch": False,
                "legacy_top_label": legacy_top_label,
                "legacy_second_label": legacy_second_label,
                "direction_top_label": direction_top_label,
                "direction_margin": direction_margin,
                "volatility_top_label": volatility_top_label,
                "volatility_margin": volatility_margin,
                "top_combination": combination,
            }
        )

    if not rows:
        return {
            **base,
            "status": "no_probability_rows",
            "probability_column": probability_column,
        }

    return {
        **base,
        "status": "complete",
        "probability_column": probability_column,
        "parsed_probability_count": int(len(rows)),
        "direction_axis": {
            **_axis_probability_margin_summary(direction_margins),
            "top_label_distribution": _axis_probability_distribution_rows(
                [
                    str(row.get("direction_top_label"))
                    for row in rows
                    if row.get("direction_top_label") is not None
                ]
            ),
        },
        "volatility_axis": {
            **_axis_probability_margin_summary(volatility_margins),
            "top_label_distribution": _axis_probability_distribution_rows(
                [
                    str(row.get("volatility_top_label"))
                    for row in rows
                    if row.get("volatility_top_label") is not None
                ]
            ),
        },
        "legacy_cross_axis": {
            **_axis_probability_margin_summary(legacy_margins),
            "flat_rate_lt_0_10": float(pd.Series(legacy_margins, dtype=float).lt(0.10).mean()),
            "human_read": "历史兼容口径：五个工程标签混在一起排序，只用于对照，不应作为业务主读法。",
        },
        "top_combination_distribution": _axis_probability_distribution_rows(combinations),
        "low_confidence_top_combination_distribution": _axis_probability_distribution_rows(
            low_confidence_combinations
        ),
        "legacy_top_second_pair_distribution": _top_probability_boundary_rows(
            rows,
            group_fields=["legacy_top_label", "legacy_second_label"],
        ),
    }


def _build_axis_probability_formal_migration_precheck(
    frame: pd.DataFrame,
    *,
    config: _ValidationConfigLike,
) -> JsonDict:
    probability_candidates = [
        "market_env_probability_distribution_json",
        "market_env_probability_distribution",
        "probability_distribution",
    ]
    probability_column = next((column for column in probability_candidates if column in frame.columns), None)
    base = {
        "review_version": "market_env_axis_probability_formal_migration_precheck_v1",
        "status": "missing_probability_column",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(frame)),
        "probability_column": probability_column,
        "parsed_probability_count": 0,
        "behavior_gate_candidate": {
            "confidence_floor": 0.65,
            "axis_margin_floor": 0.10,
            "legacy_margin_floor": 0.10,
            "candidate_read": "confidence_ok AND direction_axis_clear AND volatility_axis_clear",
        },
        "coverage_read": {
            "direction_axis_available_rate": None,
            "volatility_axis_available_rate": None,
            "combined_state_available_rate": None,
        },
        "uncertainty_read": {
            "low_confidence_rate_lt_0_65": None,
            "direction_uncertain_rate_lt_0_10": None,
            "volatility_uncertain_rate_lt_0_10": None,
            "two_axis_uncertain_rate": None,
        },
        "legacy_retirement_safety_read": {
            "legacy_cross_axis_gate_noop_rate": None,
            "candidate_two_axis_gate_noop_rate": None,
            "legacy_allows_axis_blocks_rate": None,
            "legacy_blocks_axis_allows_rate": None,
            "safe_to_retire_legacy_now": False,
        },
        "timing_read": {
            "trade_date_semantics": "same_trade_date_after_close_or_latest_completed_trade_day",
            "uses_future_data": False,
            "prediction_horizon": "not_forward_return_prediction",
            "human_read": (
                "每行概率是用该 trade_date 及之前指数K线窗口生成的当日市场状态概率；"
                "盘前使用时通常代表最近一个已完成交易日，不是明天涨跌预测。"
            ),
        },
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_change",
            "lgbm_feature_schema_change",
            "model_training_change",
            "trading_decision_change",
            "formal_latest_history_manifest_written",
        ],
    }
    if probability_column is None:
        return base

    confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
        if "market_env_confidence" in frame.columns
        else pd.Series(np.nan, index=frame.index, dtype=float)
    )
    direction_labels = ["trend_up", "trend_down", "neutral"]
    volatility_labels = ["high_volatility", "low_volatility"]
    rows: JsonRows = []
    for idx, value in frame[probability_column].items():
        distribution = _parse_probability_distribution(value)
        if distribution is None:
            continue
        normalized_distribution: dict[str, float] = {}
        for label, probability in distribution.items():
            normalized_label = _normalize_env_label(label)
            normalized_distribution[normalized_label] = float(
                normalized_distribution.get(normalized_label, 0.0) + float(probability)
            )
        total = float(sum(float(v) for v in normalized_distribution.values()))
        if total <= 0.0:
            continue
        legacy_ranked = sorted(
            (
                (label, float(value / total))
                for label, value in normalized_distribution.items()
            ),
            key=lambda item: (float(item[1]), str(item[0])),
            reverse=True,
        )
        legacy_margin = float(
            float(legacy_ranked[0][1])
            - (float(legacy_ranked[1][1]) if len(legacy_ranked) > 1 else 0.0)
        )

        def _axis_margin(
            labels: list[str],
            distribution_by_label: dict[str, float],
        ) -> tuple[str, float | None]:
            values = {label: float(distribution_by_label.get(label, 0.0)) for label in labels}
            axis_total = float(sum(values.values()))
            if axis_total <= 0.0:
                return "", None
            ranked = sorted(
                ((label, float(probability / axis_total)) for label, probability in values.items()),
                key=lambda item: (float(item[1]), str(item[0])),
                reverse=True,
            )
            top_label = str(ranked[0][0])
            second_probability = float(ranked[1][1]) if len(ranked) > 1 else 0.0
            return top_label, float(float(ranked[0][1]) - second_probability)

        direction_top1, direction_margin = _axis_margin(direction_labels, normalized_distribution)
        volatility_top1, volatility_margin = _axis_margin(volatility_labels, normalized_distribution)
        combined_state = (
            f"{direction_top1}+{volatility_top1}"
            if direction_top1 and volatility_top1
            else ""
        )
        conf_value = _float_at(confidence, idx)
        confidence_ok = bool(conf_value is not None and conf_value >= 0.65)
        legacy_clear = bool(legacy_margin >= 0.10)
        direction_clear = bool(direction_margin is not None and direction_margin >= 0.10)
        volatility_clear = bool(volatility_margin is not None and volatility_margin >= 0.10)
        rows.append(
            {
                "confidence": conf_value,
                "confidence_ok": confidence_ok,
                "legacy_margin": legacy_margin,
                "legacy_gate_allows": bool(confidence_ok and legacy_clear),
                "direction_top1": direction_top1,
                "direction_margin": direction_margin,
                "direction_available": bool(direction_margin is not None),
                "direction_uncertain": bool(direction_margin is None or direction_margin < 0.10),
                "volatility_top1": volatility_top1,
                "volatility_margin": volatility_margin,
                "volatility_available": bool(volatility_margin is not None),
                "volatility_uncertain": bool(volatility_margin is None or volatility_margin < 0.10),
                "combined_state": combined_state,
                "combined_state_available": bool(combined_state),
                "two_axis_gate_allows": bool(confidence_ok and direction_clear and volatility_clear),
            }
        )

    if not rows:
        return {
            **base,
            "status": "no_probability_rows",
            "probability_column": probability_column,
        }

    count = int(len(rows))
    legacy_gate_allows = pd.Series([bool(row["legacy_gate_allows"]) for row in rows], dtype=bool)
    two_axis_gate_allows = pd.Series([bool(row["two_axis_gate_allows"]) for row in rows], dtype=bool)
    direction_uncertain = pd.Series([bool(row["direction_uncertain"]) for row in rows], dtype=bool)
    volatility_uncertain = pd.Series([bool(row["volatility_uncertain"]) for row in rows], dtype=bool)
    low_confidence = pd.Series(
        [not bool(row["confidence_ok"]) for row in rows],
        dtype=bool,
    )
    two_axis_uncertain = low_confidence | direction_uncertain | volatility_uncertain
    legacy_allows_axis_blocks = legacy_gate_allows & ~two_axis_gate_allows
    legacy_blocks_axis_allows = ~legacy_gate_allows & two_axis_gate_allows
    direction_margins = [
        float(_safe_float(row.get("direction_margin")) or 0.0)
        for row in rows
        if _safe_float(row.get("direction_margin")) is not None
    ]
    volatility_margins = [
        float(_safe_float(row.get("volatility_margin")) or 0.0)
        for row in rows
        if _safe_float(row.get("volatility_margin")) is not None
    ]
    retirement_safe = bool(
        float(legacy_allows_axis_blocks.mean()) == 0.0
        and float(legacy_blocks_axis_allows.mean()) == 0.0
        and count > 0
    )
    return {
        **base,
        "status": "candidate_observing",
        "probability_column": probability_column,
        "parsed_probability_count": count,
        "coverage_read": {
            "direction_axis_available_rate": float(np.mean([bool(row["direction_available"]) for row in rows])),
            "volatility_axis_available_rate": float(np.mean([bool(row["volatility_available"]) for row in rows])),
            "combined_state_available_rate": float(np.mean([bool(row["combined_state_available"]) for row in rows])),
        },
        "uncertainty_read": {
            "low_confidence_rate_lt_0_65": float(low_confidence.mean()),
            "direction_uncertain_rate_lt_0_10": float(direction_uncertain.mean()),
            "volatility_uncertain_rate_lt_0_10": float(volatility_uncertain.mean()),
            "two_axis_uncertain_rate": float(two_axis_uncertain.mean()),
            "direction_axis_margin_mean": float(np.mean(direction_margins)) if direction_margins else None,
            "volatility_axis_margin_mean": float(np.mean(volatility_margins)) if volatility_margins else None,
        },
        "legacy_retirement_safety_read": {
            "legacy_cross_axis_gate_noop_rate": float((~legacy_gate_allows).mean()),
            "candidate_two_axis_gate_noop_rate": float((~two_axis_gate_allows).mean()),
            "legacy_allows_axis_blocks_rate": float(legacy_allows_axis_blocks.mean()),
            "legacy_blocks_axis_allows_rate": float(legacy_blocks_axis_allows.mean()),
            "safe_to_retire_legacy_now": retirement_safe,
            "human_read": (
                "若两个 disagreement rate 都为 0，说明当前门禁层可考虑退役 legacy cross-axis；"
                "若非 0，必须先做 no-write/回测对照，不能直接删除。"
            ),
        },
        "top_combination_distribution": _axis_probability_distribution_rows(
            [
                str(row.get("combined_state"))
                for row in rows
                if str(row.get("combined_state") or "").strip()
            ]
        ),
        "recommended_next_step": (
            "若 legacy_allows_axis_blocks_rate 或 legacy_blocks_axis_allows_rate 非 0，"
            "先做隔离 no-write behavior-gate 对照；否则再进入正式 schema/manifest 迁移设计。"
        ),
    }


def _build_probability_distribution_shape_review(
    frame: pd.DataFrame,
    *,
    config: _ValidationConfigLike,
) -> JsonDict:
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
    base = {
        "status": "source_trace_missing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(frame)),
        "source_column": source_column,
        "probability_column": probability_column,
        "parsed_probability_count": 0,
        "empty_probability_distribution_rate": None,
        "overall_shape": _summarize_probability_shape_rows([]),
        "low_confidence_shape": _summarize_probability_shape_rows([]),
        "by_prediction_source": [],
        "compression_driver": "probability_trace_incomplete",
        "human_read": "用概率向量的最高概率、前两名差距和熵判断模型是不是把多个环境看得差不多。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    if probability_column is None:
        return base

    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
    low_confidence = conf.lt(float(config.low_confidence_threshold)).fillna(False)
    has_probability_top1_label = "probability_top1_label" in frame.columns
    has_semantic_proxy = "semantic_proxy_environment" in frame.columns
    rows: JsonRows = []
    for idx, value in frame[probability_column].items():
        distribution = _parse_probability_distribution(value)
        if distribution is None:
            continue
        sorted_items = sorted(
            [(str(label), float(prob)) for label, prob in distribution.items()],
            key=lambda item: item[1],
            reverse=True,
        )
        if not sorted_items:
            continue
        values = [float(prob) for _, prob in sorted_items]
        total = float(sum(values))
        probabilities = [float(prob / total) for prob in values] if total > 0 else values
        top_probability = float(probabilities[0])
        second_probability = float(probabilities[1]) if len(probabilities) > 1 else 0.0
        entropy = 0.0
        for prob in probabilities:
            if prob > 0:
                entropy -= float(prob * math.log(prob))
        normalized_entropy = float(entropy / math.log(len(probabilities))) if len(probabilities) > 1 else 0.0
        top_label = str(sorted_items[0][0])
        second_label = str(sorted_items[1][0]) if len(sorted_items) > 1 else "none"
        probability_top1_label = (
            str(frame.at[idx, "probability_top1_label"])
            if has_probability_top1_label and idx in frame.index
            else "unknown"
        )
        semantic_proxy = (
            str(frame.at[idx, "semantic_proxy_environment"])
            if has_semantic_proxy and idx in frame.index
            else "unknown"
        )
        rows.append(
            {
                "index": idx,
                "source": (
                    str(frame.at[idx, source_column])
                    if source_column is not None and idx in frame.index
                    else "unknown"
                ),
                "is_low_confidence": _bool_at(low_confidence, idx),
                "top_label": str(top_label),
                "second_label": str(second_label),
                "probability_top1_label": probability_top1_label,
                "legacy_label_readonly": probability_top1_label,
                "semantic_proxy_environment": semantic_proxy,
                "is_semantic_mismatch": bool(probability_top1_label != semantic_proxy) if semantic_proxy != "unknown" else False,
                "top_probability": top_probability,
                "top2_margin": float(top_probability - second_probability),
                "normalized_entropy": max(0.0, min(1.0, normalized_entropy)),
                "class_count": int(len(probabilities)),
            }
        )

    parsed_count = int(len(rows))
    empty_rate = float(1.0 - parsed_count / len(frame)) if len(frame) else None
    low_rows = [row for row in rows if bool(row["is_low_confidence"])]
    by_source: JsonRows = []
    source_values = sorted({str(row["source"]) for row in rows})
    for source in source_values:
        source_rows = [row for row in rows if str(row["source"]) == source]
        low_source_rows = [row for row in source_rows if bool(row["is_low_confidence"])]
        by_source.append(
            {
                "prediction_source": source,
                "sample_count": int(len(source_rows)),
                "sample_rate": float(len(source_rows) / parsed_count) if parsed_count else None,
                "low_confidence_count": int(len(low_source_rows)),
                "low_confidence_rate": (
                    float(len(low_source_rows) / len(source_rows)) if source_rows else None
                ),
                "shape": _summarize_probability_shape_rows(source_rows),
            }
        )

    overall_shape = _summarize_probability_shape_rows(rows)
    low_shape = _summarize_probability_shape_rows(low_rows)
    model_rows = [row for row in rows if str(row["source"]) == "model_predict_proba"]
    fallback_rows = [row for row in rows if str(row["source"]).startswith("fallback")]
    compression_driver = "probability_trace_incomplete"
    if parsed_count > 0:
        model_rate = float(len(model_rows) / parsed_count)
        fallback_rate = float(len(fallback_rows) / parsed_count)
        flat_rate = _safe_float(overall_shape.get("flat_distribution_rate")) or 0.0
        entropy_mean = _safe_float(overall_shape.get("normalized_entropy_mean")) or 0.0
        if model_rate >= 0.80 and (flat_rate >= 0.50 or entropy_mean >= 0.90):
            compression_driver = "model_probability_flat_or_ambiguous"
        elif fallback_rate >= 0.30:
            compression_driver = "degraded_or_missing_probability_dominates"
        elif model_rate >= 0.80:
            compression_driver = "model_predict_proba_dominates_low_confidence"
        else:
            compression_driver = "mixed_source_probability_shape"

    return {
        **base,
        "status": "complete",
        "parsed_probability_count": parsed_count,
        "empty_probability_distribution_rate": empty_rate,
        "overall_shape": overall_shape,
        "low_confidence_shape": low_shape,
        "flat_probability_label_boundary_review": _build_flat_probability_label_boundary_review(rows),
        "by_prediction_source": by_source,
        "compression_driver": compression_driver,
    }


def _build_confidence_system_review(
    *,
    frame: pd.DataFrame,
    actual_turn_dates: list[pd.Timestamp],
    config: _ValidationConfigLike,
    confidence_summary: JsonDict,
    confidence_calibration: JsonDict,
) -> JsonDict:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
    valid = conf.notna()
    sample_size = int(valid.sum())
    current_label = _current_env_label_series(frame)
    semantic_match = current_label == frame["semantic_proxy_environment"]
    semantic_mismatch = (~semantic_match).fillna(False)
    turn_overlap = _build_turn_overlap_mask(
        frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    effective_correct = (semantic_match | turn_overlap).astype(float)
    low_confidence = conf.lt(float(config.low_confidence_threshold)).fillna(False)
    medium_volatility = (
        frame["market_volatility_state"].astype(str).str.lower().eq("medium")
        if "market_volatility_state" in frame.columns
        else pd.Series(False, index=frame.index)
    )
    high_position = (
        pd.to_numeric(frame["drawdown_from_60d_high"], errors="coerce").ge(-0.05).fillna(False)
        if "drawdown_from_60d_high" in frame.columns
        else pd.Series(False, index=frame.index)
    )
    short_run = _short_run_context_mask(current_label, max_run_length=2)
    low_conf_count = int(low_confidence.sum())
    traceability_review = _build_confidence_traceability_review(frame)
    probability_shape_review = _build_probability_distribution_shape_review(frame, config=config)
    axis_probability_combination_review = _build_axis_probability_combination_review(
        frame,
        config=config,
    )
    axis_probability_formal_migration_precheck = _build_axis_probability_formal_migration_precheck(
        frame,
        config=config,
    )
    p90 = _safe_float(confidence_summary.get("p90"))
    raw_low_rate = _safe_float(confidence_summary.get("lt_threshold_rate"))
    calibrated_low_rate = _safe_float(confidence_calibration.get("calibrated_low_confidence_rate"))
    over_rate = _safe_float(confidence_calibration.get("overconfidence_rate"))
    under_rate = _safe_float(confidence_calibration.get("underconfidence_rate"))
    main_driver = "insufficient_samples"
    if sample_size > 0:
        if p90 is not None and p90 < 0.4:
            main_driver = "compressed_low_confidence_distribution"
        elif calibrated_low_rate is not None and raw_low_rate is not None and calibrated_low_rate < raw_low_rate - 0.10:
            main_driver = "raw_confidence_underestimated_after_calibration"
        elif over_rate is not None and under_rate is not None and over_rate > under_rate + 0.10:
            main_driver = "raw_confidence_overestimated_in_some_bins"
        elif low_conf_count > 0 and float(semantic_mismatch.loc[low_confidence].mean()) >= 0.5:
            main_driver = "low_confidence_semantic_mismatch"
        else:
            main_driver = "mixed_or_weak_separation"

    low_confidence_profile = {
        "sample_count": low_conf_count,
        "semantic_mismatch_rate": (
            float(semantic_mismatch.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "turn_overlap_rate": (
            float(turn_overlap.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "medium_volatility_rate": (
            float(medium_volatility.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "high_position_rate": (
            float(high_position.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "short_run_context_rate": (
            float(short_run.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "isolated_low_confidence_rate": (
            float(
                (
                    low_confidence
                    & ~semantic_mismatch
                    & ~turn_overlap
                    & ~medium_volatility
                    & ~high_position
                    & ~short_run
                ).sum()
                / low_conf_count
            )
            if low_conf_count > 0
            else None
        ),
        "probability_top1_label_distribution": (
            _distribution(frame.loc[low_confidence, "probability_top1_label"])
            if "probability_top1_label" in frame.columns
            else {}
        ),
        "semantic_proxy_distribution": _distribution(frame.loc[low_confidence, "semantic_proxy_environment"]),
        "market_volatility_state_distribution": _distribution(
            frame.loc[low_confidence, "market_volatility_state"]
            if "market_volatility_state" in frame.columns
            else pd.Series(dtype=object)
        ),
    }
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "置信度是否真能区分 MarketEnv 什么时候可信、什么时候不可信。",
        "confidence_source_review": {
            "runtime_source": (
                "daily_facts_runtime uses _predict_with_model only; model unavailable or predict failure is fail-closed."
            ),
            "model_confidence_source": "max environment probability from transformer predict_proba after cluster-to-environment mapping",
            "non_model_prediction_confidence_source": "disabled_for_market_env_daily_facts_mainline",
            "traceability_status": traceability_review.get("status"),
            "report_limitation": traceability_review.get("current_limitation"),
        },
        "confidence_traceability_review": traceability_review,
        "probability_distribution_shape_review": probability_shape_review,
        "axis_probability_combination_review": axis_probability_combination_review,
        "axis_probability_formal_migration_precheck": axis_probability_formal_migration_precheck,
        "threshold_review": {
            "validation_low_confidence_threshold": float(config.low_confidence_threshold),
            "threshold_interpretation": "practice_threshold_not_theoretical_calibration_rule",
            "legacy_monitor_bucket_definition": {
                "very_low": "<0.4",
                "low": "0.4-0.6",
                "medium": "0.6-0.8",
                "high": "0.8-0.9",
                "very_high": ">=0.9",
            },
        },
        "distribution_review": dict(confidence_summary),
        "calibration_review": dict(confidence_calibration),
        "bucket_review": _build_confidence_bucket_rows(
            frame=frame,
            conf=conf,
            effective_correct=effective_correct,
            low_confidence=low_confidence,
            semantic_mismatch=semantic_mismatch,
            turn_overlap=turn_overlap,
        ),
        "low_confidence_profile": low_confidence_profile,
        "diagnosis": {
            "main_driver": main_driver,
            "confidence_range_compressed_below_0_4": bool(p90 is not None and p90 < 0.4),
            "raw_vs_calibrated_low_confidence_delta": (
                float(raw_low_rate - calibrated_low_rate)
                if raw_low_rate is not None and calibrated_low_rate is not None
                else None
            ),
            "needs_probability_source_audit": True,
            "source_traceability_status": traceability_review.get("status"),
            "probability_shape_status": probability_shape_review.get("status"),
            "probability_compression_driver": probability_shape_review.get("compression_driver"),
            "human_read": (
                "先看分布是否整体挤在低位，再看分箱准确率是否跟置信度同向，"
                "最后看低置信是否主要叠加错配、转折、medium波动或高位位置。"
            ),
        },
        "candidate_future_use_boundary": {
            "can_support": [
                "confidence_calibration_readonly_review",
                "label_semantic_boundary_review",
                "feature_expression_gap_review",
            ],
            "cannot_support": [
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
    }


def _build_multi_index_confidence_system_review(by_symbol_report: JsonDict) -> JsonDict:
    rows: JsonRows = []
    driver_counts: dict[str, int] = {}
    p50_values: list[float] = []
    p90_values: list[float] = []
    raw_low_rates: list[float] = []
    calibrated_low_rates: list[float] = []
    ece_values: list[float] = []
    probability_margin_values: list[float] = []
    probability_entropy_values: list[float] = []
    probability_flat_rates: list[float] = []
    axis_direction_margin_values: list[float] = []
    axis_direction_unclear_rates: list[float] = []
    axis_volatility_margin_values: list[float] = []
    axis_volatility_unclear_rates: list[float] = []
    axis_legacy_cross_axis_flat_rates: list[float] = []
    axis_formal_low_confidence_rates: list[float] = []
    axis_formal_two_axis_uncertain_rates: list[float] = []
    axis_formal_legacy_gate_noop_rates: list[float] = []
    axis_formal_candidate_gate_noop_rates: list[float] = []
    axis_formal_legacy_allows_axis_blocks_rates: list[float] = []
    axis_formal_legacy_blocks_axis_allows_rates: list[float] = []
    probability_driver_counts: dict[str, int] = {}
    flat_label_pair_counts: dict[str, int] = {}
    flat_semantic_pair_counts: dict[str, int] = {}
    axis_combination_counts: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("confidence_system_review")
        if not isinstance(review, dict):
            continue
        distribution = _dict_or_empty(review.get("distribution_review"))
        calibration = _dict_or_empty(review.get("calibration_review"))
        profile = _dict_or_empty(review.get("low_confidence_profile"))
        diagnosis = _dict_or_empty(review.get("diagnosis"))
        probability_shape = _dict_or_empty(review.get("probability_distribution_shape_review"))
        overall_shape = _dict_or_empty(probability_shape.get("overall_shape"))
        flat_boundary = _dict_or_empty(probability_shape.get("flat_probability_label_boundary_review"))
        axis_review = _dict_or_empty(review.get("axis_probability_combination_review"))
        direction_axis = _dict_or_empty(axis_review.get("direction_axis"))
        volatility_axis = _dict_or_empty(axis_review.get("volatility_axis"))
        legacy_axis = _dict_or_empty(axis_review.get("legacy_cross_axis"))
        formal_precheck = _dict_or_empty(review.get("axis_probability_formal_migration_precheck"))
        formal_uncertainty = _dict_or_empty(formal_precheck.get("uncertainty_read"))
        formal_retirement = _dict_or_empty(formal_precheck.get("legacy_retirement_safety_read"))
        driver = str(diagnosis.get("main_driver") or "unknown")
        driver_counts[driver] = int(driver_counts.get(driver, 0) + 1)
        probability_driver = str(probability_shape.get("compression_driver") or "unknown")
        probability_driver_counts[probability_driver] = int(probability_driver_counts.get(probability_driver, 0) + 1)
        flat_label_pairs = flat_boundary.get("top_probability_label_pairs")
        for pair in flat_label_pairs if isinstance(flat_label_pairs, list) else []:
            if not isinstance(pair, dict):
                continue
            key = f"{pair.get('top_label')} -> {pair.get('second_label')}"
            flat_label_pair_counts[key] = int(
                flat_label_pair_counts.get(key, 0) + int(_safe_float(pair.get("sample_count")) or 0)
            )
        semantic_pair_rows = flat_boundary.get("probability_top1_semantic_proxy_pairs")
        semantic_pairs = semantic_pair_rows if isinstance(semantic_pair_rows, list) else []
        for pair in semantic_pairs:
            if not isinstance(pair, dict):
                continue
            key = (
                f"{pair.get('probability_top1_label')} "
                f"-> {pair.get('semantic_proxy_environment')}"
            )
            flat_semantic_pair_counts[key] = int(
                flat_semantic_pair_counts.get(key, 0) + int(_safe_float(pair.get("sample_count")) or 0)
            )
        top_combinations = axis_review.get("top_combination_distribution")
        for item in top_combinations if isinstance(top_combinations, list) else []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("label") or "")
            if not key:
                continue
            axis_combination_counts[key] = int(
                axis_combination_counts.get(key, 0) + int(_safe_float(item.get("sample_count")) or 0)
            )
        for target, value in (
            (p50_values, distribution.get("p50")),
            (p90_values, distribution.get("p90")),
            (raw_low_rates, distribution.get("lt_threshold_rate")),
            (calibrated_low_rates, calibration.get("calibrated_low_confidence_rate")),
            (ece_values, calibration.get("ece_proxy")),
            (probability_margin_values, overall_shape.get("top2_margin_mean")),
            (probability_entropy_values, overall_shape.get("normalized_entropy_mean")),
            (probability_flat_rates, overall_shape.get("flat_distribution_rate")),
            (axis_direction_margin_values, direction_axis.get("margin_mean")),
            (axis_direction_unclear_rates, direction_axis.get("unclear_rate_lt_0_10")),
            (axis_volatility_margin_values, volatility_axis.get("margin_mean")),
            (axis_volatility_unclear_rates, volatility_axis.get("unclear_rate_lt_0_10")),
            (axis_legacy_cross_axis_flat_rates, legacy_axis.get("flat_rate_lt_0_10")),
            (axis_formal_low_confidence_rates, formal_uncertainty.get("low_confidence_rate_lt_0_65")),
            (axis_formal_two_axis_uncertain_rates, formal_uncertainty.get("two_axis_uncertain_rate")),
            (axis_formal_legacy_gate_noop_rates, formal_retirement.get("legacy_cross_axis_gate_noop_rate")),
            (axis_formal_candidate_gate_noop_rates, formal_retirement.get("candidate_two_axis_gate_noop_rate")),
            (axis_formal_legacy_allows_axis_blocks_rates, formal_retirement.get("legacy_allows_axis_blocks_rate")),
            (axis_formal_legacy_blocks_axis_allows_rates, formal_retirement.get("legacy_blocks_axis_allows_rate")),
        ):
            parsed = _safe_float(value)
            if parsed is not None:
                target.append(float(parsed))
        rows.append(
            {
                "index_symbol": str(symbol),
                "sample_count": distribution.get("sample_count"),
                "p50": distribution.get("p50"),
                "p90": distribution.get("p90"),
                "lt_validation_threshold_rate": distribution.get("lt_threshold_rate"),
                "calibrated_low_confidence_rate": calibration.get("calibrated_low_confidence_rate"),
                "ece_proxy": calibration.get("ece_proxy"),
                "overconfidence_rate": calibration.get("overconfidence_rate"),
                "underconfidence_rate": calibration.get("underconfidence_rate"),
                "main_driver": driver,
                "low_confidence_semantic_mismatch_rate": profile.get("semantic_mismatch_rate"),
                "low_confidence_turn_overlap_rate": profile.get("turn_overlap_rate"),
                "low_confidence_medium_volatility_rate": profile.get("medium_volatility_rate"),
                "low_confidence_high_position_rate": profile.get("high_position_rate"),
                "low_confidence_short_run_context_rate": profile.get("short_run_context_rate"),
                "isolated_low_confidence_rate": profile.get("isolated_low_confidence_rate"),
                "probability_compression_driver": probability_driver,
                "probability_top2_margin_mean": overall_shape.get("top2_margin_mean"),
                "probability_normalized_entropy_mean": overall_shape.get("normalized_entropy_mean"),
                "probability_flat_distribution_rate": overall_shape.get("flat_distribution_rate"),
                "probability_empty_distribution_rate": probability_shape.get("empty_probability_distribution_rate"),
                "axis_direction_margin_mean": direction_axis.get("margin_mean"),
                "axis_direction_unclear_rate_lt_0_10": direction_axis.get("unclear_rate_lt_0_10"),
                "axis_volatility_margin_mean": volatility_axis.get("margin_mean"),
                "axis_volatility_unclear_rate_lt_0_10": volatility_axis.get("unclear_rate_lt_0_10"),
                "axis_legacy_cross_axis_flat_rate_lt_0_10": legacy_axis.get("flat_rate_lt_0_10"),
                "axis_formal_two_axis_uncertain_rate": formal_uncertainty.get("two_axis_uncertain_rate"),
                "axis_formal_legacy_allows_axis_blocks_rate": formal_retirement.get("legacy_allows_axis_blocks_rate"),
                "axis_formal_legacy_blocks_axis_allows_rate": formal_retirement.get("legacy_blocks_axis_allows_rate"),
                "axis_formal_safe_to_retire_legacy_now": formal_retirement.get("safe_to_retire_legacy_now"),
                "axis_top_combination_distribution": axis_review.get("top_combination_distribution"),
                "flat_probability_top_label_pairs": flat_boundary.get("top_probability_label_pairs"),
                "flat_probability_top1_semantic_proxy_pairs": flat_boundary.get(
                    "probability_top1_semantic_proxy_pairs"
                ),
            }
        )
    return {
        "status": "candidate_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "index_count": int(len(rows)),
        "by_index": rows,
        "driver_counts": driver_counts,
        "probability_compression_driver_counts": probability_driver_counts,
        "p50_mean": float(np.mean(p50_values)) if p50_values else None,
        "p90_mean": float(np.mean(p90_values)) if p90_values else None,
        "lt_validation_threshold_rate_mean": float(np.mean(raw_low_rates)) if raw_low_rates else None,
        "calibrated_low_confidence_rate_mean": (
            float(np.mean(calibrated_low_rates)) if calibrated_low_rates else None
        ),
        "confidence_ece_proxy_mean": float(np.mean(ece_values)) if ece_values else None,
        "probability_top2_margin_mean": (
            float(np.mean(probability_margin_values)) if probability_margin_values else None
        ),
        "probability_normalized_entropy_mean": (
            float(np.mean(probability_entropy_values)) if probability_entropy_values else None
        ),
        "probability_flat_distribution_rate_mean": (
            float(np.mean(probability_flat_rates)) if probability_flat_rates else None
        ),
        "axis_probability_combination_review": {
            "review_version": "market_env_axis_probability_combination_review_v1",
            "status": "candidate_observing" if rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "index_count": int(len(rows)),
            "axis_definitions": {
                "direction_axis": ["trend_up", "trend_down", "neutral"],
                "volatility_axis": ["high_volatility", "low_volatility"],
            },
            "direction_axis_margin_mean": (
                float(np.mean(axis_direction_margin_values)) if axis_direction_margin_values else None
            ),
            "direction_axis_unclear_rate_lt_0_10_mean": (
                float(np.mean(axis_direction_unclear_rates)) if axis_direction_unclear_rates else None
            ),
            "volatility_axis_margin_mean": (
                float(np.mean(axis_volatility_margin_values)) if axis_volatility_margin_values else None
            ),
            "volatility_axis_unclear_rate_lt_0_10_mean": (
                float(np.mean(axis_volatility_unclear_rates)) if axis_volatility_unclear_rates else None
            ),
            "legacy_cross_axis_flat_rate_lt_0_10_mean": (
                float(np.mean(axis_legacy_cross_axis_flat_rates))
                if axis_legacy_cross_axis_flat_rates
                else None
            ),
            "top_combination_consensus": [
                {"label": key, "sample_count": int(value)}
                for key, value in sorted(axis_combination_counts.items(), key=lambda item: item[1], reverse=True)[:8]
            ],
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "rl_observation_change",
                "rl_observation_space_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
                "model_training_change",
            ],
        },
        "axis_probability_formal_migration_precheck": {
            "review_version": "market_env_axis_probability_formal_migration_precheck_v1",
            "status": "candidate_observing" if rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "index_count": int(len(rows)),
            "behavior_gate_candidate": {
                "confidence_floor": 0.65,
                "axis_margin_floor": 0.10,
                "legacy_margin_floor": 0.10,
                "candidate_read": "confidence_ok AND direction_axis_clear AND volatility_axis_clear",
            },
            "uncertainty_read": {
                "low_confidence_rate_lt_0_65_mean": (
                    float(np.mean(axis_formal_low_confidence_rates))
                    if axis_formal_low_confidence_rates
                    else None
                ),
                "two_axis_uncertain_rate_mean": (
                    float(np.mean(axis_formal_two_axis_uncertain_rates))
                    if axis_formal_two_axis_uncertain_rates
                    else None
                ),
            },
            "legacy_retirement_safety_read": {
                "legacy_cross_axis_gate_noop_rate_mean": (
                    float(np.mean(axis_formal_legacy_gate_noop_rates))
                    if axis_formal_legacy_gate_noop_rates
                    else None
                ),
                "candidate_two_axis_gate_noop_rate_mean": (
                    float(np.mean(axis_formal_candidate_gate_noop_rates))
                    if axis_formal_candidate_gate_noop_rates
                    else None
                ),
                "legacy_allows_axis_blocks_rate_mean": (
                    float(np.mean(axis_formal_legacy_allows_axis_blocks_rates))
                    if axis_formal_legacy_allows_axis_blocks_rates
                    else None
                ),
                "legacy_blocks_axis_allows_rate_mean": (
                    float(np.mean(axis_formal_legacy_blocks_axis_allows_rates))
                    if axis_formal_legacy_blocks_axis_allows_rates
                    else None
                ),
                "safe_to_retire_legacy_now": bool(
                    axis_formal_legacy_allows_axis_blocks_rates
                    and axis_formal_legacy_blocks_axis_allows_rates
                    and max(axis_formal_legacy_allows_axis_blocks_rates) == 0.0
                    and max(axis_formal_legacy_blocks_axis_allows_rates) == 0.0
                ),
            },
            "timing_read": {
                "trade_date_semantics": "same_trade_date_after_close_or_latest_completed_trade_day",
                "uses_future_data": False,
                "prediction_horizon": "not_forward_return_prediction",
            },
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "rl_observation_change",
                "lgbm_feature_schema_change",
                "model_training_change",
                "trading_decision_change",
                "formal_latest_history_manifest_written",
            ],
        },
        "axis_formal_two_axis_uncertain_rate_mean": (
            float(np.mean(axis_formal_two_axis_uncertain_rates))
            if axis_formal_two_axis_uncertain_rates
            else None
        ),
        "axis_formal_legacy_allows_axis_blocks_rate_mean": (
            float(np.mean(axis_formal_legacy_allows_axis_blocks_rates))
            if axis_formal_legacy_allows_axis_blocks_rates
            else None
        ),
        "axis_formal_legacy_blocks_axis_allows_rate_mean": (
            float(np.mean(axis_formal_legacy_blocks_axis_allows_rates))
            if axis_formal_legacy_blocks_axis_allows_rates
            else None
        ),
        "axis_direction_margin_mean": (
            float(np.mean(axis_direction_margin_values)) if axis_direction_margin_values else None
        ),
        "axis_direction_unclear_rate_lt_0_10_mean": (
            float(np.mean(axis_direction_unclear_rates)) if axis_direction_unclear_rates else None
        ),
        "axis_volatility_margin_mean": (
            float(np.mean(axis_volatility_margin_values)) if axis_volatility_margin_values else None
        ),
        "axis_volatility_unclear_rate_lt_0_10_mean": (
            float(np.mean(axis_volatility_unclear_rates)) if axis_volatility_unclear_rates else None
        ),
        "axis_legacy_cross_axis_flat_rate_lt_0_10_mean": (
            float(np.mean(axis_legacy_cross_axis_flat_rates))
            if axis_legacy_cross_axis_flat_rates
            else None
        ),
        "flat_probability_top_label_pair_consensus": [
            {"pair": key, "sample_count": int(value)}
            for key, value in sorted(flat_label_pair_counts.items(), key=lambda item: item[1], reverse=True)[:8]
        ],
        "flat_probability_top1_semantic_proxy_pair_consensus": [
            {"pair": key, "sample_count": int(value)}
            for key, value in sorted(flat_semantic_pair_counts.items(), key=lambda item: item[1], reverse=True)[:8]
        ],
        "human_read": "跨指数看置信度是否整体挤在低位，以及低置信主因是否集中在同一类错配/转折/波动画像。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_current_run_length",
    "_dict_or_empty",
    "_bool_at",
    "_float_at",
    "_probability_top1_label",
    "_serialize_probability_distribution",
    "_apply_boundary_confidence_calibration_proxy",
    "_build_low_confidence_high_position_detail",
    "_build_low_confidence_neutral_boundary_detail",
    "_merge_low_confidence_high_position_detail",
    "_merge_low_confidence_neutral_boundary_detail",
    "_probability_distribution_column",
    "_mean_probability_distribution",
    "_probability_distribution_summary",
    "_build_recent_probability_state_read",
    "_summarize_low_confidence",
    "_build_confidence_summary",
    "_build_confidence_calibration",
    "_build_confidence_bucket_rows",
    "_build_confidence_traceability_review",
    "_summarize_probability_shape_rows",
    "_top_probability_boundary_rows",
    "_build_flat_probability_label_boundary_review",
    "_axis_probability_distribution_rows",
    "_axis_probability_margin_summary",
    "_build_axis_probability_combination_review",
    "_build_axis_probability_formal_migration_precheck",
    "_build_probability_distribution_shape_review",
    "_build_confidence_system_review",
    "_build_multi_index_confidence_system_review",
)

