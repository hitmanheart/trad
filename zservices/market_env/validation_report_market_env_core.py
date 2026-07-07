"""
文件路径：zservices/market_env/validation_report_market_env_core.py
文件名：validation_report_market_env_core.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 market_env_core 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Protocol

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_probability_boundary_helpers import (
    _build_probability_flatness_confidence_small_repair_candidate,
)
from zservices.market_env.validation_report_utils import (
    _build_turn_overlap_mask,
    _distribution,
    _normalize_candidate_semantic_label,
    _normalize_env_label,
    _normalize_trend_sign,
    _safe_float,
    _summarize_future_by_label,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _ValidationConfigLike(Protocol):
    @property
    def low_confidence_threshold(self) -> float: ...

    @property
    def turn_tolerance_days(self) -> int: ...


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _current_env_label_series(frame: pd.DataFrame) -> pd.Series:
    if "probability_top1_label" in frame.columns:
        return frame["probability_top1_label"].map(_normalize_env_label)
    return pd.Series(["unknown"] * len(frame), index=frame.index, dtype="object")


def _detect_candidate_label_turn_dates(frame: pd.DataFrame, labels: pd.Series) -> list[pd.Timestamp]:
    env_signs = [_normalize_trend_sign(_normalize_candidate_semantic_label(env), None) for env in labels.tolist()]
    dates: list[pd.Timestamp] = []
    prev_sign = 0
    for idx, current_sign in enumerate(env_signs):
        if current_sign == 0:
            continue
        if prev_sign != 0 and current_sign != prev_sign:
            dates.append(pd.Timestamp(frame["trade_date"].iloc[idx]).normalize())
        prev_sign = current_sign
    return dates


def _evaluate_turn_points(
    actual_dates: list[pd.Timestamp],
    predicted_dates: list[pd.Timestamp],
    *,
    tolerance_days: int,
) -> JsonDict:
    actual = [pd.Timestamp(x).normalize() for x in actual_dates]
    predicted = [pd.Timestamp(x).normalize() for x in predicted_dates]
    matched_actual: set[int] = set()
    matched_predicted: set[int] = set()
    tolerance = pd.Timedelta(days=int(tolerance_days))

    for pred_idx, pred_date in enumerate(predicted):
        best_actual_idx: int | None = None
        best_delta: pd.Timedelta | None = None
        for actual_idx, actual_date in enumerate(actual):
            if actual_idx in matched_actual:
                continue
            delta = abs(actual_date - pred_date)
            if delta <= tolerance and (best_delta is None or delta < best_delta):
                best_delta = delta
                best_actual_idx = actual_idx
        if best_actual_idx is not None:
            matched_actual.add(best_actual_idx)
            matched_predicted.add(pred_idx)

    captured_count = int(len(matched_actual))
    actual_count = int(len(actual))
    predicted_count = int(len(predicted))
    false_positive_count = int(max(predicted_count - len(matched_predicted), 0))
    missed_count = int(max(actual_count - captured_count, 0))
    missed_samples: JsonRows = []
    for actual_idx, actual_date in enumerate(actual):
        if actual_idx in matched_actual:
            continue
        nearest_predicted: pd.Timestamp | None = None
        nearest_delta_days: int | None = None
        if predicted:
            nearest_predicted = predicted[0]
            nearest_delta = abs(nearest_predicted - actual_date)
            for pred_date in predicted[1:]:
                delta = abs(pred_date - actual_date)
                if delta < nearest_delta:
                    nearest_predicted = pred_date
                    nearest_delta = delta
            nearest_delta_days = int(abs(nearest_predicted - actual_date).days)
        missed_samples.append(
            {
                "actual_turn_date": str(actual_date.date()),
                "nearest_predicted_turn_date": (
                    str(nearest_predicted.date()) if nearest_predicted is not None else None
                ),
                "nearest_delta_days": nearest_delta_days,
            }
        )
    return {
        "actual_count": actual_count,
        "predicted_count": predicted_count,
        "captured_count": captured_count,
        "missed_count": missed_count,
        "false_positive_count": false_positive_count,
        "capture_rate": float(captured_count / actual_count) if actual_count > 0 else None,
        "false_positive_rate": float(false_positive_count / predicted_count) if predicted_count > 0 else None,
        "tolerance_days": int(tolerance_days),
        "actual_dates_sample": [str(x.date()) for x in actual[:10]],
        "predicted_dates_sample": [str(x.date()) for x in predicted[:10]],
        "missed_turn_samples": missed_samples[:10],
    }


def _build_turning_delta(left: JsonDict, right: JsonDict) -> JsonDict:
    left_turning = _as_dict(left.get("turning_points"))
    right_turning = _as_dict(right.get("turning_points"))
    left_missed_samples = _as_list(left_turning.get("missed_turn_samples"))
    right_missed_samples = _as_list(right_turning.get("missed_turn_samples"))
    left_missed_dates = {
        str(item.get("actual_turn_date") or "")
        for item in left_missed_samples
        if isinstance(item, dict) and item.get("actual_turn_date")
    }
    right_missed_dates = {
        str(item.get("actual_turn_date") or "")
        for item in right_missed_samples
        if isinstance(item, dict) and item.get("actual_turn_date")
    }
    right_capture_rate = _safe_float(right_turning.get("capture_rate"))
    left_capture_rate = _safe_float(left_turning.get("capture_rate"))
    right_false_positive_rate = _safe_float(right_turning.get("false_positive_rate"))
    left_false_positive_rate = _safe_float(left_turning.get("false_positive_rate"))
    right_captured_count = int(_safe_float(right_turning.get("captured_count")) or 0)
    left_captured_count = int(_safe_float(left_turning.get("captured_count")) or 0)
    right_missed_count = int(_safe_float(right_turning.get("missed_count")) or 0)
    left_missed_count = int(_safe_float(left_turning.get("missed_count")) or 0)
    right_predicted_count = int(_safe_float(right_turning.get("predicted_count")) or 0)
    left_predicted_count = int(_safe_float(left_turning.get("predicted_count")) or 0)
    return {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "left_candidate_id": left.get("candidate_id"),
        "right_candidate_id": right.get("candidate_id"),
        "meaning": "right_minus_left; positive missed_count_delta means smoothing lost extra actual turns",
        "capture_rate_delta": (
            float(right_capture_rate - left_capture_rate)
            if right_capture_rate is not None and left_capture_rate is not None
            else None
        ),
        "captured_count_delta": int(right_captured_count - left_captured_count),
        "missed_count_delta": int(right_missed_count - left_missed_count),
        "predicted_count_delta": int(right_predicted_count - left_predicted_count),
        "false_positive_rate_delta": (
            float(right_false_positive_rate - left_false_positive_rate)
            if right_false_positive_rate is not None and left_false_positive_rate is not None
            else None
        ),
        "newly_missed_turn_samples": [
            item
            for item in right_missed_samples
            if isinstance(item, dict) and str(item.get("actual_turn_date") or "") not in left_missed_dates
        ][:10],
        "newly_recovered_turn_samples": [
            item
            for item in left_missed_samples
            if isinstance(item, dict) and str(item.get("actual_turn_date") or "") not in right_missed_dates
        ][:10],
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _compute_run_lengths(values: pd.Series) -> list[int]:
    if values.empty:
        return []
    runs: list[int] = []
    last_value = object()
    current_run = 0
    for value in values.tolist():
        if value == last_value:
            current_run += 1
            continue
        if current_run > 0:
            runs.append(current_run)
        last_value = value
        current_run = 1
    if current_run > 0:
        runs.append(current_run)
    return runs


def _summarize_run_lengths(values: pd.Series) -> JsonDict:
    runs = _compute_run_lengths(values)
    if not runs:
        return {
            "run_count": 0,
            "avg_run_length_days": None,
            "median_run_length_days": None,
            "short_run_le_2d_rate": None,
            "max_run_length_days": None,
        }
    return {
        "run_count": int(len(runs)),
        "avg_run_length_days": float(np.mean(runs)),
        "median_run_length_days": float(np.median(runs)),
        "short_run_le_2d_rate": float(sum(1 for run in runs if run <= 2) / len(runs)),
        "max_run_length_days": int(max(runs)),
    }


def _compute_flip_rate(values: pd.Series) -> float | None:
    if len(values) <= 1:
        return None
    return float((values != values.shift(1)).iloc[1:].mean())


def _trailing_majority_smooth(values: pd.Series, *, window: int = 3) -> pd.Series:
    labels = [str(value) for value in values.tolist()]
    smoothed: list[str] = []
    for idx, label in enumerate(labels):
        start = max(0, idx - int(window) + 1)
        trailing = labels[start : idx + 1]
        counts = {item: trailing.count(item) for item in set(trailing)}
        best_count = max(counts.values()) if counts else 0
        winners = [item for item, count in counts.items() if count == best_count]
        if len(winners) == 1 and best_count >= 2:
            smoothed.append(str(winners[0]))
        else:
            smoothed.append(label)
    return pd.Series(smoothed, index=values.index, dtype="object")


def _is_trend_turn_risk(labels: pd.Series) -> pd.Series:
    normalized = labels.map(_normalize_candidate_semantic_label)
    signs = pd.Series(
        [_normalize_trend_sign(str(label), None) for label in normalized.tolist()],
        index=labels.index,
        dtype="int64",
    )
    previous = signs.shift(1).fillna(0).astype("int64")
    return (signs != previous) & ((signs != 0) | (previous != 0))


def _numeric_abs_change_exceeds(frame: pd.DataFrame, column: str, threshold: float) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(False, index=frame.index, dtype="bool")
    values = pd.to_numeric(frame[column], errors="coerce")
    return values.diff().abs().ge(float(threshold)).fillna(False)


def _is_60d_position_switch_risk(frame: pd.DataFrame) -> pd.Series:
    if "drawdown_from_60d_high" not in frame.columns or "rally_from_60d_low" not in frame.columns:
        return pd.Series(False, index=frame.index, dtype="bool")
    drawdown = pd.to_numeric(frame["drawdown_from_60d_high"], errors="coerce")
    rally = pd.to_numeric(frame["rally_from_60d_low"], errors="coerce")
    near_high = drawdown.ge(-0.03)
    near_low = rally.le(0.03)
    previous_near_high = near_high.shift(1, fill_value=False).astype("bool")
    previous_near_low = near_low.shift(1, fill_value=False).astype("bool")
    edge_switch = (near_high & previous_near_low) | (near_low & previous_near_high)
    fast_distance_change = drawdown.diff().abs().ge(0.08) | rally.diff().abs().ge(0.08)
    return (edge_switch | fast_distance_change).fillna(False)


def _turn_guard_mask(
    frame: pd.DataFrame,
    labels: pd.Series,
    config: _ValidationConfigLike,
) -> tuple[pd.Series, JsonDict]:
    trend_direction_change = _is_trend_turn_risk(labels)
    rsi_shock = _numeric_abs_change_exceeds(frame, "rsi_5d_change", 12.0)
    position_switch = _is_60d_position_switch_risk(frame)
    low_confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce")
        .lt(float(config.low_confidence_threshold))
        .fillna(False)
        if "market_env_confidence" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    volatility_state_change = (
        frame["market_volatility_state"].astype(str).ne(frame["market_volatility_state"].astype(str).shift(1)).fillna(False)
        if "market_volatility_state" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    turn_context = trend_direction_change | rsi_shock | position_switch | volatility_state_change
    low_confidence_turn_context = low_confidence & turn_context
    guard_mask = turn_context
    return guard_mask.astype("bool"), {
        "trend_direction_change_count": int(trend_direction_change.sum()),
        "rsi_shock_count": int(rsi_shock.sum()),
        "sixty_day_position_switch_count": int(position_switch.sum()),
        "low_confidence_count": int(low_confidence.sum()),
        "low_confidence_turn_context_count": int(low_confidence_turn_context.sum()),
        "volatility_state_change_count": int(volatility_state_change.sum()),
        "guarded_sample_count": int(guard_mask.sum()),
        "guarded_sample_rate": float(guard_mask.mean()) if len(guard_mask) else None,
        "rsi_abs_change_threshold": 12.0,
        "sixty_day_near_high_drawdown_floor": -0.03,
        "sixty_day_near_low_rally_cap": 0.03,
        "sixty_day_fast_distance_change_threshold": 0.08,
        "low_confidence_threshold": float(config.low_confidence_threshold),
    }


def _turn_guarded_trailing_majority_smooth(
    frame: pd.DataFrame,
    values: pd.Series,
    *,
    config: _ValidationConfigLike,
    window: int = 3,
    base_candidate: str = "low_volatility_boundary_expression_readonly",
) -> tuple[pd.Series, JsonDict]:
    smoothed = _trailing_majority_smooth(values, window=window)
    guard_mask, guard_summary = _turn_guard_mask(frame, values, config)
    guarded = smoothed.copy()
    guarded.loc[guard_mask] = values.loc[guard_mask]
    guard_summary.update(
        {
            "method": "trailing_3_day_majority_with_turn_guard_without_lookahead",
            "base_candidate": str(base_candidate),
            "changed_label_count": int((guarded != values).sum()),
            "changed_label_rate": float((guarded != values).mean()) if len(values) else None,
            "prevented_smoothing_count": int(((smoothed != values) & guard_mask).sum()),
        }
    )
    return guarded.astype("object"), guard_summary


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


def _summarize_label_candidate(
    *,
    candidate_id: str,
    label_source: str,
    labels: pd.Series,
    proxy: pd.Series,
    frame: pd.DataFrame,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: _ValidationConfigLike,
) -> JsonDict:
    normalized = labels.map(_normalize_candidate_semantic_label)
    semantic_rate = float((normalized == proxy).mean()) if len(frame) else None
    run_summary = _summarize_run_lengths(normalized)
    low_vol_mask = normalized == "low_volatility"
    low_vol_count = int(low_vol_mask.sum())
    candidate_frame = frame.copy()
    candidate_frame["market_environment"] = normalized.reindex(frame.index).astype("object")
    predicted_turn_dates = _detect_candidate_label_turn_dates(candidate_frame, normalized)
    return {
        "candidate_id": str(candidate_id),
        "label_source": str(label_source),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "usage_boundary": "market_env_label_candidate_readonly_diagnostic",
        "sample_count": int(len(frame)),
        "semantic_agreement_rate": semantic_rate,
        "flip_rate": _compute_flip_rate(normalized),
        "low_volatility_absorption_mismatch_rate": (
            float((proxy[low_vol_mask] != "low_volatility").mean()) if low_vol_count > 0 else None
        ),
        "run_lengths": run_summary,
        "turning_points": _evaluate_turn_points(
            actual_turn_dates,
            predicted_turn_dates,
            tolerance_days=config.turn_tolerance_days,
        ),
        "low_confidence_boundary_review": _summarize_low_confidence(
            candidate_frame,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "future_performance_by_environment": _summarize_future_by_label(frame, normalized, horizons),
        "candidate_expression_distribution": _distribution(labels),
        "must_not_read_as": [
            "market_env_primary_state_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "order_or_position_change",
            "team_gate_decision_change",
        ],
    }


def _candidate_metric_delta(left: JsonDict, right: JsonDict) -> JsonDict:
    left_runs = _as_dict(left.get("run_lengths"))
    right_runs = _as_dict(right.get("run_lengths"))
    right_semantic_rate = _safe_float(right.get("semantic_agreement_rate"))
    left_semantic_rate = _safe_float(left.get("semantic_agreement_rate"))
    right_flip_rate = _safe_float(right.get("flip_rate"))
    left_flip_rate = _safe_float(left.get("flip_rate"))
    right_short_run_rate = _safe_float(right_runs.get("short_run_le_2d_rate"))
    left_short_run_rate = _safe_float(left_runs.get("short_run_le_2d_rate"))
    right_low_vol_mismatch_rate = _safe_float(right.get("low_volatility_absorption_mismatch_rate"))
    left_low_vol_mismatch_rate = _safe_float(left.get("low_volatility_absorption_mismatch_rate"))
    return {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "left_candidate_id": left.get("candidate_id"),
        "right_candidate_id": right.get("candidate_id"),
        "meaning": "right_minus_left; semantic_agreement higher is better, flip/short_run lower is usually more stable.",
        "semantic_agreement_rate_delta": (
            float(right_semantic_rate - left_semantic_rate)
            if right_semantic_rate is not None and left_semantic_rate is not None
            else None
        ),
        "flip_rate_delta": (
            float(right_flip_rate - left_flip_rate)
            if right_flip_rate is not None and left_flip_rate is not None
            else None
        ),
        "short_run_le_2d_rate_delta": (
            float(right_short_run_rate - left_short_run_rate)
            if right_short_run_rate is not None and left_short_run_rate is not None
            else None
        ),
        "low_volatility_absorption_mismatch_rate_delta": (
            float(right_low_vol_mismatch_rate - left_low_vol_mismatch_rate)
            if right_low_vol_mismatch_rate is not None and left_low_vol_mismatch_rate is not None
            else None
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_weak_label_turn_miss_rootcause_review(
    *,
    frame: pd.DataFrame,
    weak_labels: pd.Series,
    actual_turn_dates: list[pd.Timestamp],
    config: _ValidationConfigLike,
) -> JsonDict:
    normalized_labels = weak_labels.map(_normalize_candidate_semantic_label)
    predicted_turn_dates = _detect_candidate_label_turn_dates(frame, normalized_labels)
    tolerance = pd.Timedelta(days=int(config.turn_tolerance_days))
    rows: JsonRows = []
    reason_counts: dict[str, int] = {}
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    for actual_date in actual_turn_dates:
        actual_ts = pd.Timestamp(actual_date).normalize()
        in_window = (trade_dates - actual_ts).abs().le(tolerance).fillna(False)
        window_labels = normalized_labels.loc[in_window]
        if window_labels.empty:
            reason = "no_samples_in_turn_window"
            label_distribution: dict[str, int] = {}
            trend_sign_distribution: dict[str, int] = {}
        else:
            label_distribution = _distribution(window_labels)
            trend_signs = [
                str(_normalize_trend_sign(str(label), None))
                for label in window_labels.tolist()
            ]
            trend_sign_distribution = {sign: int(trend_signs.count(sign)) for sign in sorted(set(trend_signs))}
            non_zero_signs = {sign for sign in trend_signs if sign != "0"}
            dominant_label = max(label_distribution.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
            has_predicted_turn_nearby = any(abs(pred_date - actual_ts) <= tolerance for pred_date in predicted_turn_dates)
            if has_predicted_turn_nearby:
                reason = "captured_by_candidate"
            elif not non_zero_signs:
                if dominant_label in {"high_volatility", "low_volatility"}:
                    reason = "volatility_or_low_vol_bucket_masks_transition"
                elif dominant_label == "neutral":
                    reason = "neutral_bucket_masks_transition"
                else:
                    reason = "no_trend_label_in_turn_window"
            elif len(non_zero_signs) == 1:
                reason = "single_trend_sign_no_cross_in_turn_window"
            else:
                reason = "trend_signs_present_but_turn_timing_missed"
        reason_counts[reason] = int(reason_counts.get(reason, 0) + 1)
        nearest_predicted = None
        nearest_delta_days = None
        if predicted_turn_dates:
            nearest_predicted = min(predicted_turn_dates, key=lambda pred_date: abs(pred_date - actual_ts))
            nearest_delta_days = int(abs(nearest_predicted - actual_ts).days)
        rows.append(
            {
                "actual_turn_date": str(actual_ts.date()),
                "nearest_weak_predicted_turn_date": (
                    str(nearest_predicted.date()) if nearest_predicted is not None else None
                ),
                "nearest_delta_days": nearest_delta_days,
                "rootcause": reason,
                "weak_label_distribution_in_tolerance_window": label_distribution,
                "trend_sign_distribution_in_tolerance_window": trend_sign_distribution,
            }
        )
    return {
        "status": "candidate_observing" if actual_turn_dates else "no_actual_turns",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "weak_label_turn_miss_rootcause_v1",
        "actual_turn_count": int(len(actual_turn_dates)),
        "weak_predicted_turn_count": int(len(predicted_turn_dates)),
        "turn_tolerance_days": int(config.turn_tolerance_days),
        "rootcause_counts": reason_counts,
        "top_rootcause": (
            max(reason_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
            if reason_counts
            else None
        ),
        "turn_rows": rows[:20],
        "ai_read": (
            "如果主因是 volatility/neutral bucket masks transition，说明单一阶段标签把趋势拐点和波动/震荡状态混在一起；"
            "下一步应拆 transition_axis_weak_label_readonly，而不是直接训练弱监督阶段标签。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_label_candidate_paired_review(
    *,
    frame: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: _ValidationConfigLike,
) -> JsonDict:
    weak_turn_guarded, guard_summary = _turn_guarded_trailing_majority_smooth(
        frame,
        proxy,
        config=config,
        base_candidate="first_principles_kline_weak_label_readonly",
    )
    current_summary = _summarize_label_candidate(
        candidate_id="current_market_env_label",
        label_source="probability_top1_label",
        labels=predicted,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    probability_top1_summary = {
        **current_summary,
        "candidate_id": "probability_top1_label_current_readonly",
        "label_source": "probability_top1_label",
        "legacy_compatibility_alias": "current_market_env_label",
    }
    weak_summary = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_readonly",
        label_source="semantic_proxy_environment_trailing_kline_rules",
        labels=proxy,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    weak_turn_guarded_summary = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_turn_guarded_smoothing_readonly",
        label_source="semantic_proxy_environment_turn_guarded_trailing_3d",
        labels=weak_turn_guarded,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "market_env_label_candidate_paired_review_v1",
        "business_question": "概率 Top1 当前读法、第一性原理弱监督标签、转折保护弱监督标签，谁更准、更稳、更不漏转折。",
        "candidates": [
            probability_top1_summary,
            current_summary,
            weak_summary,
            weak_turn_guarded_summary,
        ],
        "compatibility_candidate_aliases": {
            "probability_top1_label_current_readonly": "current_market_env_label",
        },
        "metric_delta_vs_current": {
            "weak_label_minus_current": _candidate_metric_delta(current_summary, weak_summary),
            "weak_turn_guarded_minus_current": _candidate_metric_delta(current_summary, weak_turn_guarded_summary),
        },
        "metric_delta_vs_weak_label": {
            "weak_turn_guarded_minus_weak_label": _candidate_metric_delta(weak_summary, weak_turn_guarded_summary),
        },
        "turning_delta_vs_current": {
            "weak_label_minus_current": _build_turning_delta(current_summary, weak_summary),
            "weak_turn_guarded_minus_current": _build_turning_delta(current_summary, weak_turn_guarded_summary),
        },
        "turning_delta_vs_weak_label": {
            "weak_turn_guarded_minus_weak_label": _build_turning_delta(weak_summary, weak_turn_guarded_summary),
        },
        "weak_label_turn_miss_rootcause_review": _build_weak_label_turn_miss_rootcause_review(
            frame=frame,
            weak_labels=proxy,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "weak_turn_guarded_smoothing_summary": {
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            **guard_summary,
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "decision_read": (
            "若弱监督候选只改善平滑但不改善转折捕获，只能继续观察；"
            "训练候选评审必须先看语义或稳定性主目标是否改善，并确认转折捕获安全底线未被打破。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_model_label_repair_design_review(report: JsonDict) -> JsonDict:
    flatness = _as_dict(report.get("confidence_probability_flatness_calibration_review"))
    semantic_boundary = _as_dict(report.get("probability_top1_label_semantic_boundary_candidate_review"))
    four_axis = _as_dict(report.get("market_env_four_axis_boundary_candidate_review"))
    low_vol_spec = _as_dict(report.get("low_volatility_rebuild_candidate_spec_review"))
    observation_spec = _as_dict(report.get("axis_observation_candidate_spec_review"))
    medium_design = _as_dict(
        four_axis.get("medium_volatility_semantic_mismatch_low_confidence_boundary_design_review")
    )
    shadow_replay = _as_dict(four_axis.get("minimal_four_axis_candidate_shadow_replay_review"))
    four_axis_scope = _as_dict(four_axis.get("candidate_scope"))
    medium_scope = _as_dict(medium_design.get("candidate_scope"))
    strongest_boundary_sample_count = (
        medium_scope.get("matched_sample_count")
        if medium_scope.get("matched_sample_count") is not None
        else medium_scope.get("sample_count")
    )
    shadow_read = _as_dict(shadow_replay.get("shadow_replay_read"))
    flatness_read = _as_dict(flatness.get("calibration_axis_read"))
    transition_probability_boundary = _as_dict(flatness.get("transition_false_positive_probability_boundary_read"))
    source_evidence = _as_dict(low_vol_spec.get("source_evidence"))
    observation_readiness = _as_dict(observation_spec.get("rl_readiness"))
    candidate_label_version = str(
        low_vol_spec.get("candidate_label_version_draft")
        or "market_env_axis_label_repair_candidate_v1_readonly"
    )
    confidence_version = str(
        low_vol_spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    has_boundary_evidence = int(_safe_float(four_axis_scope.get("sample_count_total")) or 0) > 0
    has_design_evidence = int(_safe_float(medium_scope.get("sample_count")) or 0) > 0 or bool(
        medium_design.get("axis_assignment_rows")
    )
    status = (
        "design_review_ready"
        if flatness and semantic_boundary and has_boundary_evidence
        else "design_review_waiting_for_validation_evidence"
    )
    return {
        "review_version": "market_env_model_label_repair_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation --no-write",
            "fix-menv-1.md",
            "future_shadow_market_env_training_design_review",
        ],
        "source_reviews": {
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
            "market_env_four_axis_boundary_candidate_review": four_axis.get("review_version"),
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": (
                medium_design.get("review_version")
            ),
            "low_volatility_rebuild_candidate_spec_review": low_vol_spec.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "model_governance_read": {
            "model_family_current": "market_env_kmeans_transformer_v1",
            "feature_profile_current": "market_env_feature_profile_v5_active_pointer",
            "active_profile_current": "index_core_v5",
            "manifest_version_current": "market_env_training_manifest_v1",
            "model_should_learn": [
                "separate_trend_direction_from_volatility_state",
                "separate_medium_volatility_boundary_from_low_volatility_bucket",
                "calibrate_confidence_for_flat_probability_and_semantic_mismatch",
                "keep_transition_risk_as_axis_evidence_not_single_label_overload",
            ],
            "producer_if_promoted_later": "zservices.market_env.training_runtime",
            "formal_consumers_if_promoted_later": [
                "zservices.market_env.daily_facts_runtime",
                "tools.diagnostics.build_market_env_validation",
            ],
            "current_formal_consumers_changed": False,
            "failure_recovery_policy": (
                "keep current probability_distribution, market_env_confidence, active profile and manifest"
            ),
            "version_tracking_required_before_any_training": [
                "new_candidate_label_version",
                "new_candidate_feature_profile_or_no_profile_change_decision",
                "new_candidate_confidence_calibration_version",
                "candidate_manifest_with_latest_history_and_rollback",
                "shadow_validation_report_id",
            ],
        },
        "current_problem_statement": {
            "non_model_prediction_source_is_rootcause": False,
            "trace_missing_is_rootcause": False,
            "dominant_issue": "label_boundary_and_probability_flatness_need_repair",
            "probability_flatness_status": flatness.get("status"),
            "flatness_driver_read": flatness_read,
            "semantic_boundary_status": semantic_boundary.get("status"),
            "four_axis_boundary_status": four_axis.get("status"),
            "four_axis_boundary_sample_count": four_axis_scope.get("sample_count_total"),
            "shadow_explained_sample_share": shadow_read.get("explained_sample_share"),
            "strongest_boundary_rule": medium_scope.get("rule_id"),
            "strongest_boundary_sample_count": strongest_boundary_sample_count,
            "low_volatility_boundary_uncertain_share": source_evidence.get(
                "boundary_uncertain_share"
            ),
            "low_volatility_low_confidence_share": source_evidence.get("low_confidence_share"),
        },
        "candidate_design": {
            "candidate_label_version_draft": candidate_label_version,
            "confidence_calibration_version_draft": confidence_version,
            "candidate_model_profile_draft": "market_env_axis_repair_profile_v1_readonly",
            "training_change_allowed_now": False,
            "legacy_label_change_allowed_now": False,
            "design_principles": [
                "single_market_environment_must_not_absorb_all_axis_responsibilities",
                "confidence_should_express_uncertainty_not_hide_boundary_mismatch",
                "transition_axis_must_remain_separate_until_false_positive_profile_is_repaired",
                "sector_and_breadth_crosscheck_remain_validation_only_until_governed_safe",
            ],
            "candidate_targets": [
                {
                    "target_id": "axis_aware_market_environment_candidate",
                    "role": "keep coarse environment label but stop using it as the only state truth",
                    "required_shadow_evidence": [
                        "semantic_agreement_rate_not_worse",
                        "turn_capture_rate_not_worse",
                        "medium_volatility_boundary_separation_improves",
                    ],
                },
                {
                    "target_id": "confidence_calibration_candidate",
                    "role": "calibrate low confidence and flat probability distribution into explicit uncertainty",
                    "required_shadow_evidence": [
                        "confidence_ece_proxy_not_worse",
                        "low_confidence_reason_distribution_available",
                        "top2_margin_boundary_rows_explainable",
                    ],
                },
                {
                    "target_id": "five_axis_observation_candidate_not_for_rl_yet",
                    "role": "document future axis facts without changing RL observation",
                    "required_shadow_evidence": [
                        "axis_observation_contract_defined",
                        "offline_rl_ablation_no_harm",
                        "formal_feature_names_version_defined",
                    ],
                },
            ],
        },
        "probability_flatness_confidence_small_repair_candidate": (
            _build_probability_flatness_confidence_small_repair_candidate(
                flatness=flatness,
                flatness_read=flatness_read,
                transition_probability_boundary=transition_probability_boundary,
                four_axis_scope=four_axis_scope,
                shadow_read=shadow_read,
            )
        ),
        "artifact_contract_draft": {
            "write_policy": "no_write_design_only",
            "future_latest_path_draft": "runtime_data/market_env_model_label_repair_candidate_last.json",
            "future_history_dir_draft": "runtime_data/market_env_model_label_repair_candidate_history/",
            "future_manifest_fields": [
                "candidate_model_version",
                "candidate_label_version",
                "candidate_feature_profile",
                "confidence_calibration_version",
                "source_validation_report_id",
                "training_data_window",
                "source_reviews",
                "created_at_utc",
                "producer",
                "formal_consumers",
                "shadow_or_research_consumers",
                "fallback_model_version",
                "rollback_policy",
            ],
            "formal_latest_written": False,
            "formal_history_written": False,
            "formal_manifest_written": False,
        },
        "promotion_blockers": [
            "本轮没有训练模型，也没有生成候选 artifact。",
            "未完成候选 label/profile/manifest 的 shadow validation 前，禁止训练晋级。",
            "未证明五轴准确率、置信校准和转折漏报/误报不恶化前，禁止替换正式标签。",
            "RL observation、交易、仓位、Team Gate 接线必须另走消费者契约和离线消融。",
        ],
        "readiness": {
            "ready_for_shadow_training_design": bool(has_design_evidence),
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": bool(observation_readiness.get("ready_for_rl_observation") is True),
            "blocking_reason": "design_only_no_candidate_artifact_or_shadow_validation",
        },
        "recommended_next_step": (
            "下一步若继续推进，只能先做 shadow training spec 和候选 artifact 契约；"
            "不得直接训练、改正式标签或接 RL/交易。"
        ),
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_training_run",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_shadow_training_spec_review(report: JsonDict) -> JsonDict:
    design = _as_dict(report.get("market_env_model_label_repair_design_review"))
    low_vol_spec = _as_dict(report.get("low_volatility_rebuild_candidate_spec_review"))
    observation_spec = _as_dict(report.get("axis_observation_candidate_spec_review"))
    design_candidate = _as_dict(design.get("candidate_design"))
    small_repair = _as_dict(design.get("probability_flatness_confidence_small_repair_candidate"))
    four_axis = _as_dict(report.get("market_env_four_axis_boundary_candidate_review"))
    boundary_review = _as_dict(four_axis.get("boundary_exclusion_or_split_review"))
    boundary_gate = _as_dict(boundary_review.get("shadow_spec_entry_gate_read"))
    design_artifact = _as_dict(design.get("artifact_contract_draft"))
    low_vol_validation = _as_dict(low_vol_spec.get("validation_plan"))
    low_vol_artifact = _as_dict(low_vol_spec.get("artifact_contract_draft"))
    observation_readiness = _as_dict(observation_spec.get("rl_readiness"))
    candidate_label_version = str(
        design_candidate.get("candidate_label_version_draft")
        or low_vol_spec.get("candidate_label_version_draft")
        or "market_env_axis_label_repair_candidate_v1_readonly"
    )
    confidence_version = str(
        design_candidate.get("confidence_calibration_version_draft")
        or low_vol_spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    candidate_profile = str(
        design_candidate.get("candidate_model_profile_draft")
        or "market_env_axis_repair_profile_v1_readonly"
    )
    design_ready = bool(_as_dict(design.get("readiness")).get("ready_for_shadow_training_design"))
    status = "shadow_training_spec_ready" if design_ready else "shadow_training_spec_blocked"
    return {
        "review_version": "market_env_shadow_training_spec_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation --no-write",
            "fix-menv-1.md",
            "future_explicit_market_env_shadow_training_run",
        ],
        "source_reviews": {
            "market_env_model_label_repair_design_review": design.get("review_version"),
            "low_volatility_rebuild_candidate_spec_review": low_vol_spec.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
            "market_env_four_axis_boundary_candidate_review": four_axis.get("review_version"),
            "boundary_exclusion_or_split_review": boundary_review.get("review_version"),
        },
        "shadow_training_spec": {
            "spec_version": "market_env_shadow_training_spec_v1_readonly",
            "training_run_allowed_now": False,
            "training_entrypoint_if_user_explicitly_approves_later": (
                "zservices.market_env.training_runtime.run_scheduled_market_env_training_job"
            ),
            "trigger_policy": "manual_explicit_approval_required",
            "window_policy": {
                "candidate_window_days": 730,
                "must_include_recent_120_trading_days_check": True,
                "must_include_calendar_year_split": True,
                "must_include_turn_event_windows": True,
            },
            "candidate_versions": {
                "candidate_label_version": candidate_label_version,
                "candidate_feature_profile": candidate_profile,
                "confidence_calibration_version": confidence_version,
                "candidate_manifest_schema_version": "market_env_shadow_training_manifest_v1_readonly",
            },
            "model_should_learn": [
                "axis_aware_market_environment_candidate",
                "confidence_calibration_candidate",
            ],
            "model_must_not_learn": [
                "future_return_as_same_day_label",
                "trading_profit_as_market_env_training_target",
                "rl_reward_or_action_label",
                "team_gate_weight_or_position_sizing_signal",
            ],
        },
        "data_isolation_policy": {
            "write_policy": "no_write_in_spec_review",
            "research_or_shadow_only_root_draft": "runtime_data/tmp/market_env_shadow_training/",
            "must_not_write_paths": [
                "runtime_data/market_env_training_latest.json",
                "runtime_data/market_env_training_history.json",
                "runtime_data/market_env_model_active_pointer.json",
            ],
            "formal_data_pollution_guard": [
                "candidate artifacts must stay under tmp or dedicated shadow root",
                "candidate manifest must carry source_validation_report_id",
                "candidate run must not update daily_facts active model pointer",
            ],
        },
        "candidate_artifact_contract": {
            "candidate_latest_path_draft": (
                "runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json"
            ),
            "candidate_history_dir_draft": "runtime_data/tmp/market_env_shadow_training/history/",
            "candidate_model_path_draft": (
                "runtime_data/tmp/market_env_shadow_training/models/{run_id}/model.pkl"
            ),
            "candidate_manifest_fields": list(
                dict.fromkeys(
                    _as_list(design_artifact.get("future_manifest_fields"))
                    + _as_list(low_vol_artifact.get("future_manifest_fields"))
                    + [
                        "shadow_training_spec_version",
                        "training_run_allowed_now",
                        "formal_latest_written",
                        "formal_consumers",
                    ]
                )
            ),
            "formal_latest_written": False,
            "formal_history_written": False,
            "formal_manifest_written": False,
            "candidate_artifact_written_now": False,
        },
        "shadow_validation_plan": {
            "plan_version": "market_env_shadow_training_validation_plan_v1_readonly",
            "primary_metrics": list(
                dict.fromkeys(
                    _as_list(low_vol_validation.get("primary_metrics"))
                    + [
                        "five_axis_acceptance_not_worse",
                        "probability_flat_distribution_rate_not_worse",
                        "medium_volatility_boundary_separation_improves",
                    ]
                )
            ),
            "safety_metrics": list(
                dict.fromkeys(
                    _as_list(low_vol_validation.get("safety_metrics"))
                    + [
                        "no_formal_consumer_change",
                        "active_pointer_unchanged",
                        "rl_observation_contract_unchanged",
                    ]
                )
            ),
            "minimum_pass_conditions": [
                "semantic_agreement_rate improves or remains within noise band",
                "turn_capture_rate does not worsen",
                "confidence_ece_proxy does not worsen",
                "candidate artifacts remain isolated from formal latest/history/manifest",
            ],
        },
        "shadow_run_preflight_readiness": _build_market_env_shadow_run_preflight_readiness(
            design_ready=design_ready,
            small_repair=small_repair,
            boundary_gate=boundary_gate,
        ),
        "readiness": {
            "ready_for_shadow_training_spec": bool(design_ready),
            "ready_for_training_run": False,
            "ready_for_candidate_artifact_write": False,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": bool(observation_readiness.get("ready_for_rl_observation") is True),
            "blocking_reason": "spec_only_requires_explicit_shadow_run_approval_and_isolated_writer",
        },
        "recommended_next_step": (
            "若继续推进，下一步才是单独实现显式 shadow run 命令和隔离 writer；"
            "本 spec review 不启动训练。"
        ),
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "market_env_training_target_change",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_shadow_run_preflight_readiness(
    *,
    design_ready: bool,
    small_repair: JsonDict,
    boundary_gate: JsonDict,
) -> JsonDict:
    acceptance_policy = _as_dict(small_repair.get("acceptance_policy"))
    negative_control = _as_dict(small_repair.get("current_failed_shadow_candidate_read"))
    transition_alignment = _as_dict(small_repair.get("transition_false_positive_target_alignment_read"))
    candidate_implementation = {
        "candidate_id": "direction_axis_kline_label_mapping",
        "candidate_implementation_ready": True,
        "candidate_objective": "direction_axis_kline_label_mapping_v1",
        "implementation_kind": "shadow_only_direction_axis_label_mapping",
        "implemented_change_surfaces": [
            "candidate_label_mapping_policy",
            "candidate_manifest_attribution_for_this_candidate",
        ],
        "missing_change_surfaces": [
            "formal_training_loss_or_objective_term",
            "formal_training_runtime_consumption",
            "formal_shadow_validation_result_attribution_after_candidate_run",
        ],
        "blocking_reason": "manual_shadow_run_not_started",
        "human_read": (
            "当前已有 shadow-only 方向轴代理实现：显式 candidate_objective 打开后，会用同日及过去 K 线方向代理"
            "重排 shadow 模型的 trend_up/trend_down/neutral 标签映射。它只验证方向轴是否错在标签映射，"
            "不改变正式训练 loss、正式模型或 active pointer。"
        ),
    }
    boundary_gate_ready_for_review = bool(
        boundary_gate.get("ready_for_shadow_spec_review") is True
        or boundary_gate.get("ready_for_shadow_spec") is True
    )
    boundary_gate_training_blocked = bool(boundary_gate.get("ready_for_training_run") is False)
    boundary_training_blockers = _as_list(boundary_gate.get("training_blockers"))
    boundary_evidence = _as_dict(boundary_gate.get("candidate_no_write_evidence_read"))
    future_shadow_run_gate = _as_dict(acceptance_policy.get("future_shadow_run_gate"))
    checks = [
        {
            "check_id": "model_label_design_ready",
            "passed": bool(design_ready),
        },
        {
            "check_id": "small_repair_design_ready",
            "passed": str(small_repair.get("status") or "") == "small_repair_design_ready",
        },
        {
            "check_id": "flatness_acceptance_policy_ready",
            "passed": str(acceptance_policy.get("status") or "") == "flatness_acceptance_policy_ready",
        },
        {
            "check_id": "soft_threshold_policy_defined",
            "passed": (
                str(acceptance_policy.get("thresholds_are") or "")
                == "soft_design_thresholds_not_formal_promotion_gates"
            ),
        },
        {
            "check_id": "failed_shadow_negative_control_locked",
            "passed": bool(negative_control.get("must_use_as_negative_control") is True),
        },
        {
            "check_id": "transition_false_positive_rootcause_aligned",
            "passed": bool(transition_alignment.get("candidate_targets_cover_rootcause") is True),
            "source_status": transition_alignment.get("source_status"),
            "candidate_targets_cover_rootcause": bool(
                transition_alignment.get("candidate_targets_cover_rootcause") is True
            ),
        },
        {
            "check_id": "formal_consumers_empty",
            "passed": small_repair.get("formal_consumers") == [],
        },
        {
            "check_id": "training_still_blocked",
            "passed": (
                small_repair.get("ready_for_training_run") is False
                and (
                    future_shadow_run_gate.get("ready_for_training_run") is False
                )
            ),
        },
        {
            "check_id": "boundary_shadow_spec_gate_review_ready",
            "passed": boundary_gate_ready_for_review,
            "source_status": boundary_gate.get("status"),
            "ready_for_shadow_spec_review": boundary_gate.get("ready_for_shadow_spec_review"),
            "ready_for_training_run": boundary_gate.get("ready_for_training_run"),
        },
        {
            "check_id": "boundary_gate_training_blockers_preserved",
            "passed": bool(boundary_gate_training_blocked and boundary_training_blockers),
            "training_blockers": boundary_training_blockers,
        },
        {
            "check_id": "candidate_implementation_ready",
            "passed": bool(candidate_implementation.get("candidate_implementation_ready") is True),
            "blocking_reason": candidate_implementation.get("blocking_reason"),
        },
    ]
    design_prereqs_ready = bool(
        all(
            bool(row.get("passed"))
            for row in checks
            if row.get("check_id") != "candidate_implementation_ready"
        )
    )
    implementation_ready = bool(candidate_implementation.get("candidate_implementation_ready") is True)
    design_ready_for_manual_approval = bool(design_prereqs_ready and implementation_ready)
    return {
        "review_version": "market_env_shadow_run_preflight_readiness_v1",
        "status": (
            "manual_shadow_run_approval_prereqs_ready"
            if design_ready_for_manual_approval
            else (
                "blocked_no_new_candidate_implementation"
                if design_prereqs_ready and not implementation_ready
                else "blocked_before_manual_shadow_run_approval"
            )
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "checks": checks,
        "boundary_shadow_spec_gate_read": {
            "status": boundary_gate.get("status"),
            "ready_for_shadow_spec_review": boundary_gate.get("ready_for_shadow_spec_review"),
            "ready_for_training_run": boundary_gate.get("ready_for_training_run"),
            "training_blockers": boundary_training_blockers,
            "candidate_no_write_evidence_read": boundary_evidence,
            "human_read": (
                "边界候选已可进入只读 shadow spec 评审，但训练仍被局部 ECE 和 tmp-only 证据阻断。"
            ),
        },
        "candidate_implementation_readiness": candidate_implementation,
        "design_prereqs_ready": design_prereqs_ready,
        "design_ready_for_manual_shadow_run_approval": design_ready_for_manual_approval,
        "ready_for_training_run": False,
        "ready_for_candidate_artifact_write": False,
        "ready_for_formal_promotion": False,
        "manual_shadow_run_command_draft": {
            "container": "scheduler_iofast",
            "cmd": (
                "python tools/diagnostics/train_market_env_shadow_dry_run.py "
                "--candidate-objective direction_axis_kline_label_mapping_v1 "
                "--num-epochs 1 --early-stopping-patience 1"
            ),
            "writes_only_under": "runtime_data/tmp/market_env_shadow_training/",
        },
        "required_before_any_shadow_run": [
            "user_explicit_approval",
            "isolated_tmp_output_root",
            "negative_control_compare_against_current_failed_shadow_validation_last",
            "result_record_history_enabled",
            "explicit_candidate_objective_direction_axis_kline_label_mapping_v1",
        ],
        "must_compare_against": [
            "current_formal_validation_summary",
            "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json",
        ],
        "formal_consumers": [],
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "active_pointer_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_as_dict",
    "_as_list",
    "_current_env_label_series",
    "_detect_candidate_label_turn_dates",
    "_evaluate_turn_points",
    "_build_turning_delta",
    "_compute_run_lengths",
    "_summarize_run_lengths",
    "_compute_flip_rate",
    "_trailing_majority_smooth",
    "_is_trend_turn_risk",
    "_numeric_abs_change_exceeds",
    "_is_60d_position_switch_risk",
    "_turn_guard_mask",
    "_turn_guarded_trailing_majority_smooth",
    "_summarize_low_confidence",
    "_summarize_label_candidate",
    "_candidate_metric_delta",
    "_build_weak_label_turn_miss_rootcause_review",
    "_build_market_env_label_candidate_paired_review",
    "_build_market_env_model_label_repair_design_review",
    "_build_market_env_shadow_training_spec_review",
    "_build_market_env_shadow_run_preflight_readiness",
)
