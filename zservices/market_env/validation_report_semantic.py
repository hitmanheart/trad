"""
文件路径：zservices/market_env/validation_report_semantic.py
文件名：validation_report_semantic.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 semantic 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_market_env_core import (
    _build_turning_delta,
    _compute_flip_rate,
    _current_env_label_series,
    _detect_candidate_label_turn_dates,
    _evaluate_turn_points,
    _is_60d_position_switch_risk,
    _is_trend_turn_risk,
    _numeric_abs_change_exceeds,
    _summarize_label_candidate,
    _summarize_run_lengths,
    _trailing_majority_smooth,
    _turn_guarded_trailing_majority_smooth,
)
from zservices.market_env.validation_report_multi_index_axis_consensus_helpers import (
    _build_neutral_boundary_fact_classification,
)
from zservices.market_env.validation_report_utils import (
    _detect_actual_turn_dates,
    _distribution,
    _mean_if_present,
    _median_if_present,
    _normalize_candidate_semantic_label,
    _normalize_env_label,
    _normalize_trend_sign,
    _safe_float,
    _short_run_context_mask,
)

if TYPE_CHECKING:
    from zservices.market_env.validation_report_service import ValidationConfig


def _dict_or_empty(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _profile_distribution_share(
    profile: dict[str, Any],
    distribution_key: str,
    value: str,
) -> float | None:
    distribution = profile.get(distribution_key)
    if not isinstance(distribution, dict):
        return None
    sample_count = int(profile.get("sample_count") or 0)
    if sample_count <= 0:
        return None
    return float(int(distribution.get(value) or 0) / sample_count)


def _float_delta(left: object, right: object) -> float | None:
    left_value = _safe_float(left)
    right_value = _safe_float(right)
    if left_value is None or right_value is None:
        return None
    return float(right_value - left_value)


def _candidate_metric_delta(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    left_runs = _dict_or_empty(left.get("run_lengths"))
    right_runs = _dict_or_empty(right.get("run_lengths"))
    return {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "left_candidate_id": left.get("candidate_id"),
        "right_candidate_id": right.get("candidate_id"),
        "meaning": "right_minus_left; semantic_agreement higher is better, flip/short_run lower is usually more stable.",
        "semantic_agreement_rate_delta": _float_delta(
            left.get("semantic_agreement_rate"),
            right.get("semantic_agreement_rate"),
        ),
        "flip_rate_delta": _float_delta(left.get("flip_rate"), right.get("flip_rate")),
        "short_run_le_2d_rate_delta": _float_delta(
            left_runs.get("short_run_le_2d_rate"),
            right_runs.get("short_run_le_2d_rate"),
        ),
        "low_volatility_absorption_mismatch_rate_delta": _float_delta(
            left.get("low_volatility_absorption_mismatch_rate"),
            right.get("low_volatility_absorption_mismatch_rate"),
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_candidate_comparison_rows(
    *,
    frame: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    smoothed: pd.Series,
    low_vol_remapped: pd.Series,
    low_vol_boundary_expression: pd.Series,
    low_vol_boundary_expression_smoothed: pd.Series,
    low_vol_boundary_expression_turn_guarded: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> list[dict[str, Any]]:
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
    return [
        probability_top1_summary,
        current_summary,
        _summarize_label_candidate(
            candidate_id="trailing_3_day_majority_without_lookahead",
            label_source="candidate_smoothing",
            labels=smoothed,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_proxy_remap_readonly",
            label_source="diagnostic_semantic_proxy_remap",
            labels=low_vol_remapped,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_readonly",
            label_source="diagnostic_boundary_expression_candidate",
            labels=low_vol_boundary_expression,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_trailing_3d_readonly",
            label_source="diagnostic_boundary_expression_trailing_3d_candidate",
            labels=low_vol_boundary_expression_smoothed,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_turn_guarded_smoothing_readonly",
            label_source="diagnostic_boundary_expression_turn_guarded_smoothing_candidate",
            labels=low_vol_boundary_expression_turn_guarded,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
    ]


def _build_candidate_window_comparison(
    *,
    merged: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    smoothed: pd.Series,
    low_vol_remapped: pd.Series,
    low_vol_boundary_expression: pd.Series,
    low_vol_boundary_expression_smoothed: pd.Series,
    low_vol_boundary_expression_turn_guarded: pd.Series,
    config: ValidationConfig,
) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    total = int(len(merged))
    for lookback in config.candidate_lookback_trade_days:
        window_size = int(lookback)
        if window_size <= 0 or total < max(window_size, int(config.candidate_min_window_samples)):
            continue
        start = total - window_size
        frame_window = merged.iloc[start:].copy()
        predicted_window = predicted.iloc[start:]
        proxy_window = proxy.iloc[start:]
        smoothed_window = smoothed.iloc[start:]
        remapped_window = low_vol_remapped.iloc[start:]
        boundary_window = low_vol_boundary_expression.iloc[start:]
        boundary_smoothed_window = low_vol_boundary_expression_smoothed.iloc[start:]
        boundary_turn_guarded_window = low_vol_boundary_expression_turn_guarded.iloc[start:]
        actual_turn_dates = _detect_actual_turn_dates(frame_window, config)
        candidate_rows = _build_candidate_comparison_rows(
            frame=frame_window,
            predicted=predicted_window,
            proxy=proxy_window,
            smoothed=smoothed_window,
            low_vol_remapped=remapped_window,
            low_vol_boundary_expression=boundary_window,
            low_vol_boundary_expression_smoothed=boundary_smoothed_window,
            low_vol_boundary_expression_turn_guarded=boundary_turn_guarded_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        candidate_by_id = {str(item.get("candidate_id") or ""): item for item in candidate_rows}
        windows.append(
            {
                "lookback_trade_days": window_size,
                "sample_count": int(len(frame_window)),
                "trade_date_min": str(pd.Timestamp(frame_window["trade_date"].min()).date()),
                "trade_date_max": str(pd.Timestamp(frame_window["trade_date"].max()).date()),
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "smoothing_delta_vs_current": _candidate_metric_delta(
                    candidate_by_id.get("current_market_env_label") or {},
                    candidate_by_id.get("trailing_3_day_majority_without_lookahead") or {},
                ),
                "boundary_expression_trailing_3d_delta_vs_boundary_expression": _candidate_metric_delta(
                    candidate_by_id.get("low_volatility_boundary_expression_readonly") or {},
                    candidate_by_id.get("low_volatility_boundary_expression_trailing_3d_readonly") or {},
                ),
                "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression": _candidate_metric_delta(
                    candidate_by_id.get("low_volatility_boundary_expression_readonly") or {},
                    candidate_by_id.get("low_volatility_boundary_expression_turn_guarded_smoothing_readonly") or {},
                ),
                "candidates": candidate_rows,
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    return windows


def _days_since_latest(dates: list[pd.Timestamp], latest: pd.Timestamp) -> int | None:
    if not dates:
        return None
    normalized_latest = pd.Timestamp(latest).normalize()
    past = [
        pd.Timestamp(item).normalize()
        for item in dates
        if pd.Timestamp(item).normalize() <= normalized_latest
    ]
    if not past:
        return None
    return int((normalized_latest - max(past)).days)


def _rolling_last_rank_pct(series: pd.Series, *, window: int, min_periods: int) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    out = np.full(len(values), np.nan, dtype=float)
    for idx, value in enumerate(values):
        if not math.isfinite(value):
            continue
        start = max(0, idx - int(window) + 1)
        window_values = values[start : idx + 1]
        valid = window_values[np.isfinite(window_values)]
        if valid.size < int(min_periods):
            continue
        out[idx] = float(np.sum(valid <= value) / float(valid.size))
    return pd.Series(out, index=series.index)


def _build_semantic_proxy(frame: pd.DataFrame, config: ValidationConfig) -> pd.Series:
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma_short = close.rolling(config.trend_short_ma, min_periods=config.trend_short_ma).mean()
    ma_mid = close.rolling(config.trend_mid_ma, min_periods=config.trend_mid_ma).mean()
    ma_long = close.rolling(config.trend_long_ma, min_periods=config.trend_long_ma).mean()
    ma_mid_slope = ma_mid - ma_mid.shift(config.trend_slope_days)

    daily_ret = close.pct_change(fill_method=None)
    vol20 = daily_ret.rolling(config.volatility_window, min_periods=config.volatility_window).std() * np.sqrt(252.0)
    vol_rank = _rolling_last_rank_pct(
        vol20,
        window=config.volatility_rank_window,
        min_periods=config.volatility_rank_min_periods,
    )
    ret20 = close.pct_change(config.trend_short_ma, fill_method=None)
    distance_to_ma_short = close / ma_short - 1.0

    proxy: list[str] = []
    for idx in range(len(frame)):
        vol_rank_val = _safe_float(vol_rank.iloc[idx])
        ret20_val = _safe_float(ret20.iloc[idx]) or 0.0
        ma_short_val = _safe_float(ma_short.iloc[idx])
        ma_mid_val = _safe_float(ma_mid.iloc[idx])
        ma_long_val = _safe_float(ma_long.iloc[idx])
        ma_mid_slope_val = _safe_float(ma_mid_slope.iloc[idx]) or 0.0
        close_val = _safe_float(close.iloc[idx])
        distance_val = _safe_float(distance_to_ma_short.iloc[idx]) or 0.0

        if vol_rank_val is not None and vol_rank_val >= config.high_volatility_rank_floor:
            proxy.append("high_volatility")
            continue
        if (
            vol_rank_val is not None
            and vol_rank_val <= config.low_volatility_rank_cap
            and abs(ret20_val) <= config.calm_return_abs_cap
        ):
            proxy.append("low_volatility")
            continue
        if (
            ma_short_val is not None
            and ma_mid_val is not None
            and ma_long_val is not None
            and close_val is not None
        ):
            if (
                ma_short_val > ma_mid_val > ma_long_val
                and close_val >= ma_short_val
                and ma_mid_slope_val > 0.0
            ):
                proxy.append("trend_up")
                continue
            if (
                ma_short_val < ma_mid_val < ma_long_val
                and close_val <= ma_short_val
                and ma_mid_slope_val < 0.0
            ):
                proxy.append("trend_down")
                continue
        if abs(distance_val) <= 0.03 and abs(ret20_val) <= config.calm_return_abs_cap:
            proxy.append("neutral")
            continue
        proxy.append("neutral")
    return pd.Series(proxy, index=frame.index, dtype="object")


def _build_semantic_mismatch_fact_profile(
    *,
    frame: pd.DataFrame,
    labels: pd.Series,
    proxy: pd.Series,
    low_confidence: pd.Series,
    guard_mask: pd.Series,
    limit: int = 8,
) -> dict[str, Any]:
    aligned = pd.DataFrame(
        {
            "predicted": labels.map(_normalize_env_label),
            "proxy": proxy.map(_normalize_env_label),
            "low_confidence": low_confidence.astype(bool),
            "turn_context_guard": guard_mask.astype(bool),
            "short_run_context": _short_run_context_mask(labels).astype(bool),
        },
        index=frame.index,
    )
    aligned = aligned[aligned["predicted"] != aligned["proxy"]]
    if aligned.empty:
        pairs: list[dict[str, Any]] = []
    else:
        profile_frame = frame.join(aligned, how="inner")
        pairs = []
        grouped = (
            profile_frame.groupby(["predicted", "proxy"], dropna=False)
            .size()
            .reset_index(name="sample_count")
            .sort_values("sample_count", ascending=False)
            .head(limit)
        )
        for _, row in grouped.iterrows():
            predicted = str(row["predicted"])
            proxy_label = str(row["proxy"])
            group = profile_frame[
                (profile_frame["predicted"] == predicted) & (profile_frame["proxy"] == proxy_label)
            ]
            sample_count = int(len(group))
            neutral_boundary_fact_classification = _build_neutral_boundary_fact_classification(
                group=group,
                predicted=predicted,
                proxy=proxy_label,
            )
            pairs.append(
                {
                    "predicted": predicted,
                    "proxy": proxy_label,
                    "sample_count": sample_count,
                    "market_trend_strength_mean": _mean_if_present(group, "market_trend_strength"),
                    "market_trend_strength_median": _median_if_present(group, "market_trend_strength"),
                    "market_env_confidence_mean": _mean_if_present(group, "market_env_confidence"),
                    "market_env_confidence_median": _median_if_present(group, "market_env_confidence"),
                    "low_confidence_rate": (
                        float(group["low_confidence"].mean()) if sample_count else None
                    ),
                    "market_volatility_state_distribution": _distribution(
                        group["market_volatility_state"]
                        if "market_volatility_state" in group.columns
                        else pd.Series(dtype=object)
                    ),
                    "probability_top1_label_distribution": {predicted: sample_count},
                    "drawdown_from_60d_high_mean": _mean_if_present(group, "drawdown_from_60d_high"),
                    "drawdown_from_60d_high_median": _median_if_present(group, "drawdown_from_60d_high"),
                    "rally_from_60d_low_mean": _mean_if_present(group, "rally_from_60d_low"),
                    "rally_from_60d_low_median": _median_if_present(group, "rally_from_60d_low"),
                    "turn_context_guard_rate": (
                        float(group["turn_context_guard"].mean()) if sample_count else None
                    ),
                    "short_run_context_rate": (
                        float(group["short_run_context"].mean()) if sample_count else None
                    ),
                    "neutral_boundary_fact_classification": neutral_boundary_fact_classification,
                    "human_read": (
                        f"MarketEnv 概率 Top1 当前把 `{proxy_label}` 事实画像说成 `{predicted}`；"
                        "这些均值和分布只用于解释错配样本共同特征。"
                    ),
                }
            )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(aligned)),
        "pair_count": int(len(pairs)),
        "pairs": pairs,
        "business_question": "高频语义错配样本有哪些共同事实特征，避免只知道错配数量、不知道错在哪里。",
        "human_read": "只读画像：看错配样本的趋势强度、置信度、波动状态、60日位置、转折上下文和短状态段是否集中。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_weak_label_turn_miss_rootcause_review(
    *,
    frame: pd.DataFrame,
    weak_labels: pd.Series,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    normalized_labels = weak_labels.map(_normalize_candidate_semantic_label)
    predicted_turn_dates = _detect_candidate_label_turn_dates(frame, normalized_labels)
    tolerance = pd.Timedelta(days=int(config.turn_tolerance_days))
    rows: list[dict[str, Any]] = []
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


def _build_label_quality_candidate_review(merged: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
    from zservices.market_env.validation_report_low_volatility import (
        _build_low_volatility_mapping_review,
        _low_volatility_boundary_expression_candidate,
        _low_volatility_proxy_remap_candidate,
    )

    predicted = _current_env_label_series(merged)
    proxy = merged["semantic_proxy_environment"].map(_normalize_env_label)
    actual_turn_dates = _detect_actual_turn_dates(merged, config)
    semantic_before = float((predicted == proxy).mean()) if len(merged) else None
    run_summary = _summarize_run_lengths(predicted)
    flip_before = _compute_flip_rate(predicted)

    low_vol_mask = predicted == "low_volatility"
    low_vol_proxy_counts = proxy[low_vol_mask].value_counts(dropna=False).to_dict()
    low_vol_count = int(low_vol_mask.sum())
    low_vol_mismatch_rate = (
        float((proxy[low_vol_mask] != "low_volatility").mean()) if low_vol_count > 0 else None
    )

    smoothed = _trailing_majority_smooth(predicted, window=3)
    low_vol_remapped = _low_volatility_proxy_remap_candidate(predicted, proxy)
    low_vol_boundary_expression = _low_volatility_boundary_expression_candidate(predicted, proxy)
    low_vol_boundary_expression_smoothed = _trailing_majority_smooth(low_vol_boundary_expression, window=3)
    (
        low_vol_boundary_expression_turn_guarded,
        turn_guarded_smoothing_summary,
    ) = _turn_guarded_trailing_majority_smooth(
        merged,
        low_vol_boundary_expression,
        config=config,
        window=3,
    )
    semantic_after = float((smoothed == proxy).mean()) if len(merged) else None
    flip_after = _compute_flip_rate(smoothed)
    changed_rate = float((smoothed != predicted).mean()) if len(merged) else None
    smoothing_candidate = {
        "status": "candidate_only",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "method": "trailing_3_day_majority_without_lookahead",
        "semantic_agreement_before": semantic_before,
        "semantic_agreement_after": semantic_after,
        "semantic_agreement_delta": (
            float(semantic_after - semantic_before)
            if semantic_before is not None and semantic_after is not None
            else None
        ),
        "flip_rate_before": flip_before,
        "flip_rate_after": flip_after,
        "flip_rate_delta": float(flip_after - flip_before)
        if flip_before is not None and flip_after is not None
        else None,
        "changed_label_rate": changed_rate,
        "must_not_read_as": [
            "market_env_primary_state_change",
            "rl_observation_change",
            "trading_decision_change",
        ],
    }
    candidate_rows = _build_candidate_comparison_rows(
        frame=merged,
        predicted=predicted,
        proxy=proxy,
        smoothed=smoothed,
        low_vol_remapped=low_vol_remapped,
        low_vol_boundary_expression=low_vol_boundary_expression,
        low_vol_boundary_expression_smoothed=low_vol_boundary_expression_smoothed,
        low_vol_boundary_expression_turn_guarded=low_vol_boundary_expression_turn_guarded,
        horizons=config.future_horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    candidate_by_id = {str(item.get("candidate_id") or ""): item for item in candidate_rows}
    candidate_comparison = {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "walk_forward_style": "same_index_history_forward_5_10_20d_no_formal_write",
        "boundary_expression_trailing_3d_turning_delta_vs_boundary_expression": _build_turning_delta(
            candidate_by_id.get("low_volatility_boundary_expression_readonly") or {},
            candidate_by_id.get("low_volatility_boundary_expression_trailing_3d_readonly") or {},
        ),
        "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression": _build_turning_delta(
            candidate_by_id.get("low_volatility_boundary_expression_readonly") or {},
            candidate_by_id.get("low_volatility_boundary_expression_turn_guarded_smoothing_readonly") or {},
        ),
        "turn_guarded_smoothing_summary": {
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            **turn_guarded_smoothing_summary,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "candidates": candidate_rows,
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }

    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "business_question": "当前 MarketEnv 标签是否存在低波吸收、短状态段过多或可由轻量平滑降低噪声的问题。",
        "low_volatility_absorption": {
            "predicted_low_volatility_count": low_vol_count,
            "predicted_low_volatility_rate": float(low_vol_count / len(merged)) if len(merged) else None,
            "proxy_distribution_within_predicted_low_volatility": {
                str(key): int(value) for key, value in low_vol_proxy_counts.items()
            },
            "proxy_mismatch_rate_within_predicted_low_volatility": low_vol_mismatch_rate,
        },
        "state_persistence": {
            "flip_rate": flip_before,
            **run_summary,
        },
        "low_volatility_mapping_review": _build_low_volatility_mapping_review(
            merged=merged,
            predicted=predicted,
            proxy=proxy,
            config=config,
            actual_turn_dates=actual_turn_dates,
        ),
        "smoothing_candidate": smoothing_candidate,
        "candidate_comparison": candidate_comparison,
        "historical_window_comparison": {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "window_axis": "trailing_trade_days_within_same_index_history",
            "windows": _build_candidate_window_comparison(
                merged=merged,
                predicted=predicted,
                proxy=proxy,
                smoothed=smoothed,
                low_vol_remapped=low_vol_remapped,
                low_vol_boundary_expression=low_vol_boundary_expression,
                low_vol_boundary_expression_smoothed=low_vol_boundary_expression_smoothed,
                low_vol_boundary_expression_turn_guarded=low_vol_boundary_expression_turn_guarded,
                config=config,
            ),
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "next_action": (
            "若 low_volatility 吸收明显或短状态段比例高，下一步只做候选标签映射/平滑对照；"
            "禁止直接改正式 RL observation 或交易裁决。"
        ),
        "facts_only": True,
    }


def _build_transition_axis_weak_label_review(
    *,
    merged: pd.DataFrame,
    weak_labels: pd.Series,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    frame = merged.copy()
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma_short = close.rolling(config.trend_short_ma, min_periods=config.trend_short_ma).mean()
    ma_mid = close.rolling(config.trend_mid_ma, min_periods=config.trend_mid_ma).mean()
    ma_gap_ratio = ((ma_short - ma_mid) / close.replace(0.0, np.nan)).abs()
    ma_sign = np.sign((ma_short - ma_mid).to_numpy(dtype=float))
    ma_cross_recent = pd.Series(ma_sign, index=frame.index).ne(pd.Series(ma_sign, index=frame.index).shift(1))
    ma_cross_recent = ma_cross_recent & pd.Series(ma_sign, index=frame.index).replace(0.0, np.nan).notna()
    ma_cross_recent = ma_cross_recent.rolling(int(config.turn_tolerance_days) + 1, min_periods=1).max().astype(bool)
    ma_gap_near_zero = ma_gap_ratio.le(0.01).fillna(False)

    normalized_weak = weak_labels.map(_normalize_candidate_semantic_label)
    weak_label_trend_change = _is_trend_turn_risk(normalized_weak)
    rsi_shock = _numeric_abs_change_exceeds(frame, "rsi_5d_change", 12.0)
    position_switch = _is_60d_position_switch_risk(frame)
    volatility_state_change = (
        frame["market_volatility_state"].astype(str).ne(frame["market_volatility_state"].astype(str).shift(1)).fillna(False)
        if "market_volatility_state" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    low_confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").lt(float(config.low_confidence_threshold)).fillna(False)
        if "market_env_confidence" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    transition_mask = (
        weak_label_trend_change
        | ma_cross_recent
        | ma_gap_near_zero
        | rsi_shock
        | position_switch
        | volatility_state_change
    ).fillna(False)
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    component_frame = pd.DataFrame(
        {
            "weak_label_trend_change": weak_label_trend_change,
            "ma20_ma60_cross_recent": ma_cross_recent,
            "ma20_ma60_gap_near_zero": ma_gap_near_zero,
            "rsi_shock": rsi_shock,
            "sixty_day_position_switch": position_switch,
            "volatility_state_change": volatility_state_change,
        },
        index=frame.index,
    ).fillna(False)
    component_score = component_frame.astype(int).sum(axis=1)
    strong_component_mask = (
        weak_label_trend_change | ma_cross_recent | position_switch | volatility_state_change
    ).fillna(False)
    denoise_policies: dict[str, pd.Series] = {
        "raw_or_v1": transition_mask,
        "quorum_2_components": component_score.ge(2),
        "strong_or_confirmed_v1": (
            (strong_component_mask & component_score.ge(2))
            | ((ma_gap_near_zero | rsi_shock) & strong_component_mask)
            | (ma_gap_near_zero & rsi_shock & low_confidence)
        ).fillna(False),
        "strict_3_components": component_score.ge(3),
        "trend_cross_or_quorum_3_v1": (
            (weak_label_trend_change & ma_cross_recent)
            | (ma_cross_recent & position_switch)
            | (component_score.ge(3) & strong_component_mask)
        ).fillna(False),
    }

    def _dates_from_mask(mask: pd.Series) -> list[pd.Timestamp]:
        return [
            pd.Timestamp(date_value).normalize()
            for date_value, active in zip(trade_dates.tolist(), mask.tolist(), strict=False)
            if bool(active) and not pd.isna(date_value)
        ]

    def _summarize_policy(policy_id: str, mask: pd.Series) -> dict[str, Any]:
        policy_turning = _evaluate_turn_points(
            actual_turn_dates,
            _dates_from_mask(mask),
            tolerance_days=config.turn_tolerance_days,
        )
        return {
            "policy_id": policy_id,
            "transition_risk_count": int(mask.sum()),
            "transition_risk_rate": float(mask.mean()) if len(frame) else None,
            "turn_capture_rate": policy_turning.get("capture_rate"),
            "turn_false_positive_rate": policy_turning.get("false_positive_rate"),
            "missed_count": policy_turning.get("missed_count"),
            "false_positive_count": policy_turning.get("false_positive_count"),
            "predicted_count": policy_turning.get("predicted_count"),
        }

    policy_rows = [_summarize_policy(policy_id, mask) for policy_id, mask in denoise_policies.items()]
    raw_policy = next((row for row in policy_rows if row.get("policy_id") == "raw_or_v1"), {})
    eligible_policy_rows = [
        row for row in policy_rows if (_safe_float(row.get("turn_capture_rate")) or 0.0) >= 0.8
    ]
    recommended_policy = min(
        eligible_policy_rows or policy_rows,
        key=lambda row: (
            _safe_float(row.get("turn_false_positive_rate"))
            if _safe_float(row.get("turn_false_positive_rate")) is not None
            else 1.0,
            -(_safe_float(row.get("turn_capture_rate")) or 0.0),
        ),
    )
    raw_false_positive = _safe_float(raw_policy.get("turn_false_positive_rate"))
    recommended_false_positive = _safe_float(recommended_policy.get("turn_false_positive_rate"))

    def _build_confirmation_condition_read(
        *,
        rows: list[dict[str, Any]],
        raw_row: dict[str, Any],
        recommended_row: dict[str, Any],
        false_positive_profile: dict[str, Any],
        low_vol_boundary_review: dict[str, Any],
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "no_policy_data",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "read_version": "transition_confirmation_condition_read_v1",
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
        strict_row = next(
            (
                row
                for row in rows
                if row.get("policy_id")
                in {"strict_3_components", "trend_cross_or_quorum_3_v1"}
            ),
            {},
        )
        recommended_capture = _safe_float(recommended_row.get("turn_capture_rate"))
        recommended_fp = _safe_float(recommended_row.get("turn_false_positive_rate"))
        raw_fp = _safe_float(raw_row.get("turn_false_positive_rate"))
        status = "confirmation_candidate_observing"
        if recommended_capture is not None and recommended_capture < 0.8:
            status = "blocked_by_turn_capture_loss"
        elif recommended_fp is not None and recommended_fp > 0.6:
            status = "needs_stronger_confirmation_but_not_formal"
        fp_delta = (
            float(recommended_fp - raw_fp)
            if recommended_fp is not None and raw_fp is not None
            else None
        )
        low_vol_boundary_share = _safe_float(
            low_vol_boundary_review.get("low_volatility_low_confidence_medium_share")
        )
        no_strong_rate = _safe_float(false_positive_profile.get("no_strong_component_rate"))
        ma_gap_only_rate = _safe_float(false_positive_profile.get("ma_gap_only_rate"))
        rsi_only_rate = _safe_float(false_positive_profile.get("rsi_shock_only_rate"))
        blocker_rows = [
            {
                "blocker_id": "turn_false_positive_still_high",
                "active": recommended_fp is not None and recommended_fp > 0.6,
                "value": recommended_fp,
                "business_cost": "误报仍高，真实交易里容易过早降仓或频繁切换观察重点。",
            },
            {
                "blocker_id": "turn_capture_would_be_too_low",
                "active": recommended_capture is not None and recommended_capture < 0.8,
                "value": recommended_capture,
                "business_cost": "确认条件太严会漏掉 1-3 天新变盘，容易在市场转向后反应慢。",
            },
            {
                "blocker_id": "low_volatility_low_confidence_boundary",
                "active": low_vol_boundary_share is not None and low_vol_boundary_share >= 0.15,
                "value": low_vol_boundary_share,
                "business_cost": "误报可能来自低波低置信边界，而不是转折事实本身。",
            },
            {
                "blocker_id": "single_component_noise",
                "active": any(
                    value is not None and value >= 0.30
                    for value in (no_strong_rate, ma_gap_only_rate, rsi_only_rate)
                ),
                "value": {
                    "no_strong_component_rate": no_strong_rate,
                    "ma_gap_only_rate": ma_gap_only_rate,
                    "rsi_shock_only_rate": rsi_only_rate,
                },
                "business_cost": "单个技术现象独立报警时容易把普通波动误读成变盘。",
            },
        ]
        active_blockers = [
            str(row.get("blocker_id") or "")
            for row in blocker_rows
            if bool(row.get("active"))
        ]
        return {
            "status": status,
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "read_version": "transition_confirmation_condition_read_v1",
            "business_question": "减少无效变盘报警时，是否还能保留 1-3 天提前发现转折的能力。",
            "early_warning_policy_id": raw_row.get("policy_id") or "raw_or_v1",
            "recommended_confirmation_policy_id": recommended_row.get("policy_id"),
            "strict_confirmation_policy_id": strict_row.get("policy_id"),
            "policy_candidate_rows": [
                {
                    "policy_id": row.get("policy_id"),
                    "transition_risk_rate": row.get("transition_risk_rate"),
                    "turn_capture_rate": row.get("turn_capture_rate"),
                    "turn_false_positive_rate": row.get("turn_false_positive_rate"),
                    "missed_count": row.get("missed_count"),
                    "false_positive_count": row.get("false_positive_count"),
                    "business_role": (
                        "early_warning_watchlist_only"
                        if row.get("policy_id") == "raw_or_v1"
                        else "stricter_confirmation_reference"
                        if row.get("policy_id") in {"strict_3_components", "trend_cross_or_quorum_3_v1"}
                        else "confirmation_candidate_readonly"
                    ),
                }
                for row in rows
            ],
            "business_tradeoff_read": {
                "false_positive_rate_delta_vs_raw": fp_delta,
                "keeps_early_warning_as_watchlist_only": True,
                "confirmation_can_reduce_noise": fp_delta is not None and fp_delta < 0.0,
                "confirmation_may_miss_turns": recommended_capture is not None and recommended_capture < 0.8,
                "do_not_reduce_position_from_this_read": True,
            },
            "formal_blocker_read": {
                "status": "blocked" if active_blockers else "evidence_gap",
                "active_blockers": active_blockers,
                "blocker_rows": blocker_rows,
                "minimum_business_condition_before_formal": [
                    "turn_false_positive_rate_not_high",
                    "turn_capture_rate_not_lost",
                    "low_volatility_low_confidence_boundary_not_main_driver",
                    "single_component_noise_not_main_driver",
                ],
                "human_read": (
                    "能保留早预警不等于能正式接线；正式化至少要证明误报不会诱导过早降仓，"
                    "且不会为了降噪漏掉真实变盘。"
                ),
            },
            "recommended_next_step": (
                "repair_confirmation_condition_before_any_trade_connection"
                if status != "confirmation_candidate_observing"
                else "keep_no_write_confirmation_review"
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

    def _near_actual_turn_mask() -> pd.Series:
        near_mask = pd.Series(False, index=frame.index, dtype="bool")
        if not actual_turn_dates:
            return near_mask
        tolerance = pd.Timedelta(days=int(config.turn_tolerance_days))
        normalized_actual = [pd.Timestamp(item).normalize() for item in actual_turn_dates]
        for idx, trade_date in enumerate(trade_dates.tolist()):
            if pd.isna(trade_date):
                continue
            normalized_trade_date = pd.Timestamp(trade_date).normalize()
            if any(abs(normalized_trade_date - actual_date) <= tolerance for actual_date in normalized_actual):
                near_mask.iloc[idx] = True
        return near_mask

    near_actual_turn = _near_actual_turn_mask()

    def _build_false_positive_profile(policy_id: str, mask: pd.Series) -> dict[str, Any]:
        policy_summary = next((row for row in policy_rows if row.get("policy_id") == policy_id), {})
        false_positive_mask = mask & ~near_actual_turn
        false_positive_count = int(false_positive_mask.sum())
        false_positive_components = component_frame.loc[false_positive_mask]
        component_combo_series = false_positive_components.apply(
            lambda row: "+".join([key for key, value in row.items() if bool(value)]) or "none",
            axis=1,
        )
        component_counts_for_false_positive = {
            key: int(false_positive_components[key].sum())
            for key in false_positive_components.columns
        }
        ma_gap_only = (
            false_positive_mask
            & ma_gap_near_zero
            & ~weak_label_trend_change
            & ~ma_cross_recent
            & ~rsi_shock
            & ~position_switch
            & ~volatility_state_change
        )
        rsi_only = (
            false_positive_mask
            & rsi_shock
            & ~weak_label_trend_change
            & ~ma_cross_recent
            & ~ma_gap_near_zero
            & ~position_switch
            & ~volatility_state_change
        )
        no_strong_component = false_positive_mask & ~strong_component_mask
        fp_frame = frame.loc[false_positive_mask]
        dominant_combo = next(iter(_distribution(component_combo_series, limit=1)), None)
        probability_top1_label_distribution = (
            _distribution(fp_frame["probability_top1_label"])
            if "probability_top1_label" in fp_frame.columns
            else {}
        )
        return {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "profile_version": "transition_axis_false_positive_profile_v1",
            "profile_policy_id": policy_id,
            "profile_false_positive_definition": "predicted_transition_outside_actual_turn_tolerance_window",
            "evaluation_false_positive_count": policy_summary.get("false_positive_count"),
            "outside_turn_window_false_positive_count": false_positive_count,
            "false_positive_count": false_positive_count,
            "false_positive_rate_within_policy": (
                float(false_positive_count / int(mask.sum())) if int(mask.sum()) > 0 else None
            ),
            "dominant_component_combination": dominant_combo,
            "top_component_combinations": _distribution(component_combo_series, limit=8),
            "component_counts": component_counts_for_false_positive,
            "probability_top1_label_distribution": probability_top1_label_distribution,
            "semantic_proxy_environment_distribution": (
                _distribution(fp_frame["semantic_proxy_environment"])
                if "semantic_proxy_environment" in fp_frame.columns
                else {}
            ),
            "market_volatility_state_distribution": (
                _distribution(fp_frame["market_volatility_state"])
                if "market_volatility_state" in fp_frame.columns
                else {}
            ),
            "low_confidence_rate": (
                float(low_confidence.loc[false_positive_mask].mean()) if false_positive_count > 0 else None
            ),
            "ma_gap_only_rate": float(ma_gap_only.sum() / false_positive_count) if false_positive_count > 0 else None,
            "rsi_shock_only_rate": float(rsi_only.sum() / false_positive_count) if false_positive_count > 0 else None,
            "no_strong_component_rate": (
                float(no_strong_component.sum() / false_positive_count) if false_positive_count > 0 else None
            ),
            "sample_rows": [
                {
                    "trade_date": str(pd.Timestamp(row["trade_date"]).date()),
                    "current_probability_top1_label": row.get("probability_top1_label"),
                    "semantic_proxy_environment": row.get("semantic_proxy_environment"),
                    "market_volatility_state": row.get("market_volatility_state"),
                    "market_env_confidence": _safe_float(row.get("market_env_confidence")),
                    "active_components": [
                        key
                        for key, value in component_frame.loc[pd.Index([idx])].iloc[0].items()
                        if bool(value)
                    ],
                }
                for idx, row in fp_frame.head(10).iterrows()
            ],
            "ai_read": (
                "误报画像只解释推荐只读策略为什么报警但未落在真实 MA 转折代理附近；"
                "若误报集中在无强组件或单一 MA/RSI 触发，下一步才考虑更强共振条件。"
            ),
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    def _build_low_volatility_low_confidence_boundary_review(policy_id: str, mask: pd.Series) -> dict[str, Any]:
        false_positive_mask = mask & ~near_actual_turn
        fp_count = int(false_positive_mask.sum())
        def _axis_routing_read(
            *,
            sample_count: int,
            boundary_share_value: float | None,
            low_confidence_share_value: float | None,
            medium_volatility_share_value: float | None,
            semantic_mismatch_share_value: float | None,
        ) -> dict[str, Any]:
            route_scores = {
                "confidence_stability_axis": float(low_confidence_share_value or 0.0),
                "volatility_axis": float(medium_volatility_share_value or 0.0),
                "trend_axis": float(semantic_mismatch_share_value or 0.0),
                "transition_axis": 1.0 - float(boundary_share_value or 0.0),
            }
            recommended_axis = max(route_scores.items(), key=lambda item: (float(item[1]), item[0]))[0]
            if sample_count <= 0:
                recommended_axis = "transition_axis"
            elif boundary_share_value is None or boundary_share_value < 0.15:
                recommended_axis = "transition_axis"
            return {
                "status": "routing_observed" if sample_count > 0 else "no_false_positive_samples",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "recommended_owner_axis": recommended_axis,
                "candidate_axis_rows": [
                    {
                        "axis_id": "confidence_stability_axis",
                        "evidence_value": low_confidence_share_value,
                        "business_read": "低置信占比高时，误报更像模型看不清，不应当作确定变盘。",
                    },
                    {
                        "axis_id": "volatility_axis",
                        "evidence_value": medium_volatility_share_value,
                        "business_read": "medium 波动集中时，误报更像波动边界不清，不应只提高转折阈值。",
                    },
                    {
                        "axis_id": "trend_axis",
                        "evidence_value": semantic_mismatch_share_value,
                        "business_read": "语义错配集中时，误报可能来自趋势语义边界混淆。",
                    },
                    {
                        "axis_id": "transition_axis",
                        "evidence_value": 1.0 - float(boundary_share_value or 0.0),
                        "business_read": "边界样本不集中时，才优先继续修转折确认条件。",
                    },
                ],
                "recommended_no_write_action": (
                    "route_to_confidence_probability_boundary_review"
                    if recommended_axis == "confidence_stability_axis"
                    else "route_to_volatility_boundary_review"
                    if recommended_axis == "volatility_axis"
                    else "route_to_trend_semantic_boundary_review"
                    if recommended_axis == "trend_axis"
                    else "keep_transition_confirmation_condition_review"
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
        if fp_count <= 0:
            return {
                "status": "no_false_positive_samples",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "review_version": "transition_axis_low_volatility_low_confidence_boundary_review_v1",
                "source_policy_id": policy_id,
                "false_positive_scope": "predicted_transition_outside_actual_turn_tolerance_window",
                "sample_count": 0,
                "low_volatility_count": 0,
                "low_volatility_share": None,
                "low_confidence_count": 0,
                "low_confidence_share": None,
                "medium_volatility_count": 0,
                "medium_volatility_share": None,
                "semantic_mismatch_count": 0,
                "semantic_mismatch_share": None,
                "low_volatility_low_confidence_medium_count": 0,
                "low_volatility_low_confidence_medium_share": None,
                "semantic_proxy_distribution_within_boundary": {},
                "probability_top1_label_distribution_within_boundary": {},
                "component_counts_within_boundary": {},
                "component_combination_distribution_within_boundary": {},
                "axis_routing_read": _axis_routing_read(
                    sample_count=0,
                    boundary_share_value=None,
                    low_confidence_share_value=None,
                    medium_volatility_share_value=None,
                    semantic_mismatch_share_value=None,
                ),
                "recommended_next_step": "keep_transition_axis_readonly_radar",
                "must_not_read_as": [
                    "market_env_training_target_change",
                    "rl_observation_change",
                    "reward_or_action_label_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        semantic_proxy = (
            frame["semantic_proxy_environment"].map(_normalize_env_label)
            if "semantic_proxy_environment" in frame.columns
            else pd.Series("unknown", index=frame.index, dtype=object)
        )
        volatility_state = (
            frame["market_volatility_state"].astype(str)
            if "market_volatility_state" in frame.columns
            else pd.Series("unknown", index=frame.index, dtype=object)
        )
        probability_top1_label = (
            frame["probability_top1_label"].map(_normalize_env_label)
            if "probability_top1_label" in frame.columns
            else pd.Series("unknown", index=frame.index, dtype=object)
        )
        low_volatility_mask = probability_top1_label.eq("low_volatility")
        medium_volatility_mask = volatility_state.eq("medium")
        semantic_mismatch_mask = probability_top1_label.ne(semantic_proxy)
        boundary_mask = false_positive_mask & low_volatility_mask & low_confidence & medium_volatility_mask
        boundary_count = int(boundary_mask.sum())
        boundary_components = component_frame.loc[boundary_mask]
        boundary_frame = frame.loc[boundary_mask]
        boundary_share = float(boundary_count / fp_count) if fp_count > 0 else None
        status = "boundary_candidate_observing" if boundary_count > 0 else "no_boundary_samples"
        if boundary_share is not None and boundary_share >= 0.30:
            status = "boundary_likely_major_driver"
        elif boundary_share is not None and boundary_share >= 0.15:
            status = "boundary_material_driver"
        low_volatility_share = float((false_positive_mask & low_volatility_mask).sum() / fp_count)
        low_confidence_share = float((false_positive_mask & low_confidence).sum() / fp_count)
        medium_volatility_share = float((false_positive_mask & medium_volatility_mask).sum() / fp_count)
        semantic_mismatch_share = float((false_positive_mask & semantic_mismatch_mask).sum() / fp_count)
        return {
            "status": status,
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "transition_axis_low_volatility_low_confidence_boundary_review_v1",
            "source_policy_id": policy_id,
            "false_positive_scope": "predicted_transition_outside_actual_turn_tolerance_window",
            "sample_count": fp_count,
            "low_volatility_count": int((false_positive_mask & low_volatility_mask).sum()),
            "low_volatility_share": low_volatility_share,
            "low_confidence_count": int((false_positive_mask & low_confidence).sum()),
            "low_confidence_share": low_confidence_share,
            "medium_volatility_count": int((false_positive_mask & medium_volatility_mask).sum()),
            "medium_volatility_share": medium_volatility_share,
            "semantic_mismatch_count": int((false_positive_mask & semantic_mismatch_mask).sum()),
            "semantic_mismatch_share": semantic_mismatch_share,
            "low_volatility_low_confidence_medium_count": boundary_count,
            "low_volatility_low_confidence_medium_share": boundary_share,
            "semantic_proxy_distribution_within_boundary": (
                _distribution(boundary_frame["semantic_proxy_environment"])
                if "semantic_proxy_environment" in boundary_frame.columns
                else {}
            ),
            "probability_top1_label_distribution_within_boundary": (
                _distribution(boundary_frame["probability_top1_label"])
                if "probability_top1_label" in boundary_frame.columns
                else {}
            ),
            "component_counts_within_boundary": {
                key: int(boundary_components[key].sum()) for key in boundary_components.columns
            },
            "component_combination_distribution_within_boundary": _distribution(
                boundary_components.apply(
                    lambda row: "+".join([key for key, value in row.items() if bool(value)]) or "none",
                    axis=1,
                ),
                limit=8,
            ),
            "axis_routing_read": _axis_routing_read(
                sample_count=fp_count,
                boundary_share_value=boundary_share,
                low_confidence_share_value=low_confidence_share,
                medium_volatility_share_value=medium_volatility_share,
                semantic_mismatch_share_value=semantic_mismatch_share,
            ),
            "recommended_next_step": (
                "return_to_low_volatility_boundary_and_confidence_calibration"
                if boundary_share is not None and boundary_share >= 0.15
                else "keep_transition_axis_readonly_radar"
            ),
            "ai_read": (
                "若低波+低置信+medium 波动在误报中占比高，说明误报更像标签边界/置信度问题，"
                "不应继续单纯提高 transition 组件阈值。"
            ),
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    false_positive_profile = _build_false_positive_profile(
        str(recommended_policy.get("policy_id") or ""),
        denoise_policies.get(str(recommended_policy.get("policy_id") or ""), transition_mask),
    )
    low_vol_boundary_review = _build_low_volatility_low_confidence_boundary_review(
        str(recommended_policy.get("policy_id") or ""),
        denoise_policies.get(str(recommended_policy.get("policy_id") or ""), transition_mask),
    )
    confirmation_condition_read = _build_confirmation_condition_read(
        rows=policy_rows,
        raw_row=raw_policy,
        recommended_row=recommended_policy,
        false_positive_profile=false_positive_profile,
        low_vol_boundary_review=low_vol_boundary_review,
    )
    predicted_dates = [
        pd.Timestamp(date_value).normalize()
        for date_value, active in zip(trade_dates.tolist(), transition_mask.tolist(), strict=False)
        if bool(active) and not pd.isna(date_value)
    ]
    turning_eval = _evaluate_turn_points(
        actual_turn_dates,
        predicted_dates,
        tolerance_days=config.turn_tolerance_days,
    )
    component_counts = {
        "weak_label_trend_change": int(weak_label_trend_change.sum()),
        "ma20_ma60_cross_recent": int(ma_cross_recent.sum()),
        "ma20_ma60_gap_near_zero": int(ma_gap_near_zero.sum()),
        "rsi_shock": int(rsi_shock.sum()),
        "sixty_day_position_switch": int(position_switch.sum()),
        "volatility_state_change": int(volatility_state_change.sum()),
    }
    latest_components = {
        "weak_label_trend_change": bool(weak_label_trend_change.iloc[-1]) if len(frame) else False,
        "ma20_ma60_cross_recent": bool(ma_cross_recent.iloc[-1]) if len(frame) else False,
        "ma20_ma60_gap_near_zero": bool(ma_gap_near_zero.iloc[-1]) if len(frame) else False,
        "rsi_shock": bool(rsi_shock.iloc[-1]) if len(frame) else False,
        "sixty_day_position_switch": bool(position_switch.iloc[-1]) if len(frame) else False,
        "volatility_state_change": bool(volatility_state_change.iloc[-1]) if len(frame) else False,
    }
    transition_group = frame.loc[transition_mask]
    non_transition_group = frame.loc[~transition_mask]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "transition_axis_weak_label_readonly",
        "axis_version": "transition_axis_weak_label_v1",
        "business_question": "把变盘/拐点风险从单一 market_environment 阶段标签里拆出来单独验证。",
        "sample_count": int(len(frame)),
        "transition_risk_count": int(transition_mask.sum()),
        "transition_risk_rate": float(transition_mask.mean()) if len(frame) else None,
        "component_counts": component_counts,
        "component_rates": {
            key: float(value / len(frame)) if len(frame) else None for key, value in component_counts.items()
        },
        "latest": {
            "as_of_date": str(pd.Timestamp(frame["trade_date"].iloc[-1]).date()) if len(frame) else "",
            "transition_risk_active": bool(transition_mask.iloc[-1]) if len(frame) else False,
            "active_components": [key for key, value in latest_components.items() if bool(value)],
            "days_since_latest_actual_turn_proxy": _days_since_latest(
                actual_turn_dates,
                pd.Timestamp(frame["trade_date"].iloc[-1]).normalize(),
            )
            if len(frame)
            else None,
        },
        "turning_points": turning_eval,
        "denoise_policy_review": {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "transition_axis_denoise_policy_review_v1",
            "recommended_readonly_policy": recommended_policy.get("policy_id"),
            "raw_policy_id": "raw_or_v1",
            "policies": policy_rows,
            "false_positive_profile": false_positive_profile,
            "low_volatility_low_confidence_boundary_review": low_vol_boundary_review,
            "transition_confirmation_condition_read": confirmation_condition_read,
            "false_positive_rate_delta_vs_raw": (
                float(recommended_false_positive - raw_false_positive)
                if recommended_false_positive is not None and raw_false_positive is not None
                else None
            ),
            "human_read": (
                "只读比较不同降噪策略：raw_or_v1 是原始 OR 雷达；quorum/confirmed 策略要求多个事实共振，"
                "只能用于判断下一步怎么降噪，不能改变正式交易行为。"
            ),
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "low_confidence_overlap": {
            "low_confidence_rate_within_transition": (
                float(low_confidence.loc[transition_mask].mean()) if int(transition_mask.sum()) > 0 else None
            ),
            "transition_rate_within_low_confidence": (
                float(transition_mask.loc[low_confidence].mean()) if int(low_confidence.sum()) > 0 else None
            ),
            "low_confidence_and_transition_count": int((low_confidence & transition_mask).sum()),
        },
        "future_risk_probe": {
            "future_20d_max_drawdown_mean_within_transition": _mean_if_present(
                transition_group,
                "future_20d_max_drawdown",
            ),
            "future_20d_max_drawdown_mean_outside_transition": _mean_if_present(
                non_transition_group,
                "future_20d_max_drawdown",
            ),
            "future_20d_volatility_mean_within_transition": _mean_if_present(
                transition_group,
                "future_20d_volatility",
            ),
            "future_20d_volatility_mean_outside_transition": _mean_if_present(
                non_transition_group,
                "future_20d_volatility",
            ),
            "validation_only_no_label_generation": True,
        },
        "human_read": (
            "这是独立变盘风险轴：用 MA 交叉邻近、RSI 冲击、60日位置快速变化、波动切换等当日/过去事实提示转折风险；"
            "未来收益回撤只用于事后验证，不生成当天标签。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_trend_axis_semantic_mismatch_window_review(report: dict[str, Any]) -> dict[str, Any]:
    by_index_symbol = _dict_or_empty(report.get("by_index_symbol"))
    consensus = _dict_or_empty(report.get("multi_index_axis_consensus_review"))
    mainline = _dict_or_empty(report.get("market_env_trend_transition_mainline_review"))
    window_focus_rows: list[dict[str, Any]] = []
    by_index_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = _dict_or_empty(payload.get("market_state_axis_review"))
        historical = _dict_or_empty(state_axis.get("historical_window_stability"))
        windows = _list_or_empty(historical.get("windows"))
        index_window_rows: list[dict[str, Any]] = []
        for window in windows:
            if not isinstance(window, dict):
                continue
            axis_driver = _dict_or_empty(window.get("axis_driver_breakdown"))
            mismatch_rate = _safe_float(window.get("semantic_proxy_mismatch_rate"))
            row = {
                "index_symbol": str(symbol),
                "lookback_trade_days": int(window.get("lookback_trade_days") or 0),
                "semantic_proxy_mismatch_rate": mismatch_rate,
                "top_driver_axis": axis_driver.get("top_driver_axis"),
                "top_mismatches": axis_driver.get("semantic_mismatch_breakdown") or [],
                "probability_top1_label_distribution": window.get(
                    "probability_top1_label_distribution"
                ),
                "semantic_proxy_environment_distribution": window.get(
                    "semantic_proxy_distribution"
                ),
            }
            index_window_rows.append(row)
            window_focus_rows.append(row)
        worst_window = max(
            index_window_rows,
            key=lambda row: (
                _safe_float(row.get("semantic_proxy_mismatch_rate")) or -1.0,
                int(row.get("lookback_trade_days") or 0),
            ),
            default={},
        )
        multi_window = _dict_or_empty(historical.get("multi_window_axis_driver_summary"))
        by_index_rows.append(
            {
                "index_symbol": str(symbol),
                "worst_window": worst_window,
                "top_driver_axis_counts": multi_window.get("top_driver_axis_counts"),
                "semantic_mismatch_pair_summary": multi_window.get(
                    "semantic_mismatch_pair_summary"
                ),
            }
        )
    window_focus_rows = sorted(
        window_focus_rows,
        key=lambda row: (
            -(_safe_float(row.get("semantic_proxy_mismatch_rate")) or -1.0),
            str(row.get("index_symbol") or ""),
            int(row.get("lookback_trade_days") or 0),
        ),
    )[:12]
    pair_consensus = _list_or_empty(consensus.get("semantic_mismatch_pair_consensus"))
    fact_profile = _dict_or_empty(consensus.get("semantic_mismatch_fact_profile"))
    fact_pairs = _list_or_empty(fact_profile.get("pair_summary"))
    summary = _dict_or_empty(report.get("summary"))
    mean_mismatch = _safe_float(summary.get("semantic_agreement_rate_mean"))
    status = "no_data"
    if window_focus_rows:
        status = "trend_semantic_mismatch_needs_repair"
    if mean_mismatch is not None and mean_mismatch >= 0.50:
        status = "trend_semantic_mismatch_watchlist_only"
    return {
        "review_version": "trend_axis_semantic_mismatch_window_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": mainline.get("review_version"),
        "business_question": "趋势轴错配集中在哪些指数、窗口和概率 Top1/语义代理组合。",
        "window_focus_rows": window_focus_rows,
        "top_mismatch_pairs": pair_consensus[:8],
        "top_mismatch_fact_pairs": fact_pairs[:8],
        "by_index": by_index_rows,
        "recommended_next_step": (
            "先复核 window_focus_rows 里错配率最高的指数/窗口，确认是趋势代理定义偏差、"
            "概率 Top1 单标签读法吸收波动/位置含义，还是 facts 源字段缺口。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_probability_top1_label_semantic_boundary_candidate_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    trend_sample = _dict_or_empty(report.get("trend_axis_top_mismatch_window_sample_review"))
    trend_window = _dict_or_empty(report.get("trend_axis_semantic_mismatch_window_review"))
    axis_priority = _dict_or_empty(report.get("market_env_axis_accuracy_priority_review"))
    focus_rows = _list_or_empty(trend_sample.get("focus_pair_rows"))
    rows_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in focus_rows:
        if not isinstance(row, dict):
            continue
        key = (str(row.get("predicted") or ""), str(row.get("proxy") or ""))
        rows_by_pair.setdefault(key, []).append(row)

    def _weighted_mean(rows: list[dict[str, Any]], key: str) -> float | None:
        total_weight = 0
        weighted_sum = 0.0
        for row in rows:
            weight = int(row.get("sample_count") or 0)
            value = _safe_float(row.get(key))
            if weight <= 0 or value is None:
                continue
            total_weight += weight
            weighted_sum += float(value) * weight
        return float(weighted_sum / total_weight) if total_weight > 0 else None

    def _merge_distribution(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
        totals: dict[str, int] = {}
        for row in rows:
            values = _dict_or_empty(row.get(key))
            for item_key, item_value in values.items():
                totals[str(item_key)] = int(totals.get(str(item_key), 0) + int(item_value or 0))
        return dict(sorted(totals.items(), key=lambda item: (-int(item[1]), item[0])))

    boundary_candidate_rows: list[dict[str, Any]] = []
    for predicted, proxy in [
        ("low_volatility", "neutral"),
        ("trend_down", "high_volatility"),
    ]:
        pair_rows = rows_by_pair.get((predicted, proxy), [])
        sample_count = int(sum(int(row.get("sample_count") or 0) for row in pair_rows))
        volatility_distribution = _merge_distribution(pair_rows, "market_volatility_state_distribution")
        trend_distribution = _merge_distribution(pair_rows, "market_trend_direction_distribution")
        confidence_mean = _weighted_mean(pair_rows, "market_env_confidence_mean")
        if predicted == "low_volatility" and proxy == "neutral":
            split_to_axes = ["volatility_axis", "trend_axis", "confidence_stability_axis"]
            candidate_read = (
                "low_volatility 当前吸收了 neutral/upward/low_confidence 样本；"
                "先把波动、方向、置信拆到五轴，不生成新正式标签。"
            )
            recommended_boundary_action = "split_low_volatility_neutral_semantics_readonly"
            primary_risk = "low_volatility_not_clean_safe_state"
        else:
            split_to_axes = ["trend_axis", "volatility_axis", "confidence_stability_axis"]
            candidate_read = (
                "trend_down 与 high_volatility 代理冲突，但样本 volatility_state 多为 medium；"
                "先拆趋势方向和波动强度，不直接改成 high_volatility。"
            )
            recommended_boundary_action = "split_trend_down_high_volatility_semantics_readonly"
            primary_risk = "trend_and_volatility_axes_mixed"
        boundary_candidate_rows.append(
            {
                "current_probability_top1_label": predicted,
                "semantic_proxy_environment": proxy,
                "sample_count": sample_count,
                "market_env_confidence_mean": confidence_mean,
                "market_volatility_state_distribution": volatility_distribution,
                "market_trend_direction_distribution": trend_distribution,
                "recommended_boundary_action": recommended_boundary_action,
                "split_to_axes": split_to_axes,
                "primary_risk_if_used_as_single_label": primary_risk,
                "candidate_read": candidate_read,
                "ready_for_label_change": False,
            }
        )
    axis_rows = _list_or_empty(axis_priority.get("axis_rows"))
    axis_status = {
        str(row.get("axis_id") or ""): row.get("rl_candidate_readiness")
        for row in axis_rows
        if isinstance(row, dict)
    }
    status = "semantic_boundary_candidate_observing" if any(
        int(row.get("sample_count") or 0) > 0 for row in boundary_candidate_rows
    ) else "no_boundary_candidate_samples"
    return {
        "review_version": "probability_top1_label_semantic_boundary_candidate_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_reviews": {
            "trend_axis_top_mismatch_window_sample_review": trend_sample.get("review_version"),
            "trend_axis_semantic_mismatch_window_review": trend_window.get("review_version"),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
        },
        "business_question": "概率 Top1 单标签读法里哪些职责应拆到趋势轴、波动轴、置信轴。",
        "boundary_candidate_rows": boundary_candidate_rows,
        "axis_responsibility_split": {
            "probability_top1_label_current_read": (
                "当前作为概率市场表达的只读 Top1 摘要；五轴未修好前，不应扩展正式用途。"
            ),
            "trend_axis": "承接上行/下行/震荡方向与趋势质量。",
            "volatility_axis": "承接低波/中波/高波事实，避免趋势标签吸收波动含义。",
            "confidence_stability_axis": "承接低置信、短状态段和频繁跳变，不让低置信样本冒充确定环境。",
            "transition_axis": "承接临近变盘和状态切换风险，只读雷达高误报未修前不得接交易。",
            "axis_candidate_readiness": axis_status,
        },
        "acceptance_checks_before_any_label_change": [
            "history_window_validation_by_index_and_year",
            "future_return_drawdown_stratification_no_reverse_read",
            "transition_capture_and_false_positive_not_worse",
            "confidence_source_trace_complete",
            "formal_consumers_contract_review_before_training_or_rl",
        ],
        "recommended_next_step": (
            "先把这两个边界候选作为五轴职责拆分说明；若要进入弱监督标签候选，"
            "必须另做历史窗口和未来收益/回撤分层验证。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "new_training_label_contract",
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_medium_volatility_semantic_mismatch_low_confidence_boundary_design_review(
    *,
    rows: list[dict[str, Any]],
    market_breadth_confirmation: dict[str, Any] | None = None,
    market_sector_state_framework_review: dict[str, Any] | None = None,
    sector_env_validation: dict[str, Any] | None = None,
    sector_env_validation_source_path: str | None = None,
) -> dict[str, Any]:
    from zservices.market_env.validation_report_multi_index_axis_boundary_helpers import (
        _four_axis_boundary_candidate_profile,
        _four_axis_minimal_rule_matches,
    )

    matched_rows = _four_axis_minimal_rule_matches(rows).get(
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        [],
    )
    sample_count_total = int(len(rows))
    matched_count = int(len(matched_rows))
    profile = _four_axis_boundary_candidate_profile(matched_rows)
    by_index: list[dict[str, Any]] = []
    for index_symbol in sorted({str(row.get("index_symbol") or "") for row in matched_rows if str(row.get("index_symbol") or "")}):
        index_rows = [
            row for row in matched_rows if str(row.get("index_symbol") or "") == index_symbol
        ]
        by_index.append(
            {
                "index_symbol": index_symbol,
                "sample_count": int(len(index_rows)),
                "sample_share_within_design_scope": (
                    float(len(index_rows) / matched_count) if matched_count > 0 else None
                ),
                "four_axis_profile": _four_axis_boundary_candidate_profile(index_rows),
            }
        )

    transition_read = _dict_or_empty(profile.get("transition_axis_read"))
    medium_share = _profile_distribution_share(profile, "market_volatility_state_distribution", "medium")
    semantic_mismatch_rate = _safe_float(profile.get("semantic_mismatch_rate"))
    low_confidence_rate = _safe_float(profile.get("low_confidence_rate"))
    turn_overlap_rate = _safe_float(transition_read.get("turn_overlap_rate"))
    top2_margin_mean = _safe_float(profile.get("top2_margin_mean"))
    breadth = _dict_or_empty(market_breadth_confirmation)
    market_sector = _dict_or_empty(market_sector_state_framework_review)
    sector_env = _dict_or_empty(sector_env_validation)
    sector_summary = _dict_or_empty(sector_env.get("summary"))
    sector_resonance = _dict_or_empty(sector_env.get("resonance_shadow_summary"))
    sector_latest = _dict_or_empty(sector_resonance.get("latest"))

    axis_assignment_rows = [
        {
            "axis_id": "volatility_axis",
            "support_level": float(medium_share or 0.0),
            "supporting_evidence": [
                "样本条件明确要求 market_volatility_state == medium。",
                f"设计样本中 medium 占比={medium_share if medium_share is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "中波事实本身不说明总标签应该改成 medium_volatility。",
                "必须继续检查趋势语义和置信稳定，避免把复合边界简化成波动轴单因子。",
            ],
            "design_decision": "primary_axis_candidate",
        },
        {
            "axis_id": "confidence_stability_axis",
            "support_level": float(low_confidence_rate or 0.0),
            "supporting_evidence": [
                "样本条件明确要求 low_confidence == true。",
                f"低置信率={low_confidence_rate if low_confidence_rate is not None else 'N/A'}；top2_margin_mean={top2_margin_mean if top2_margin_mean is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "低置信是模型读法问题，不等于可以直接调阈值或放宽交易。",
                "如果概率过平来自标签语义混合，单独校准置信度不够。",
            ],
            "design_decision": "primary_axis_candidate",
        },
        {
            "axis_id": "trend_axis",
            "support_level": float(semantic_mismatch_rate or 0.0),
            "supporting_evidence": [
                "样本条件明确要求 semantic_mismatch == true。",
                f"语义错配率={semantic_mismatch_rate if semantic_mismatch_rate is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "语义错配可能由波动标签过宽触发，不一定是趋势轴单独失效。",
                "不能据此直接修改 trend_down / neutral / low_volatility 标签映射。",
            ],
            "design_decision": "secondary_axis_candidate",
        },
        {
            "axis_id": "transition_axis",
            "support_level": float(turn_overlap_rate or 0.0),
            "supporting_evidence": [
                f"turn_overlap_rate={turn_overlap_rate if turn_overlap_rate is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "该设计样本不是按 turn_overlap 选择，转折轴只能作为旁证。",
                "不能把接近变盘读成当天正式交易开关。",
            ],
            "design_decision": "auxiliary_evidence_only",
        },
    ]
    recommended_axis_order = [
        row["axis_id"]
        for row in sorted(
            axis_assignment_rows,
            key=lambda item: (
                0 if item.get("design_decision") == "primary_axis_candidate" else 1,
                -float(_safe_float(item.get("support_level")) or 0.0),
                str(item.get("axis_id") or ""),
            ),
        )
    ]
    bounded_axis_candidate_read_rows = [
        {
            "candidate_id": "medium_volatility_boundary_readonly",
            "axis_id": "volatility_axis",
            "candidate_read": "把命中样本先读成中波边界问题，而不是 low_volatility 安全状态。",
            "supporting_evidence": [
                "market_volatility_state == medium",
                f"medium_share={medium_share if medium_share is not None else 'N/A'}",
                f"sample_count={matched_count}",
            ],
            "opposing_evidence": [
                "中波事实不能单独说明上涨、下跌或震荡方向。",
                "不能把 medium_volatility 新增成正式概率标签或交易信号。",
            ],
            "next_no_write_validation_metrics": [
                "medium_volatility_boundary_share_delta",
                "semantic_mismatch_rate_delta",
                "top2_margin_mean_delta",
            ],
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
        },
        {
            "candidate_id": "flat_low_confidence_boundary_readonly",
            "axis_id": "confidence_stability_axis",
            "candidate_read": "把命中样本先读成低置信概率压平边界，继续验证 top2 margin 和校准，不调交易阈值。",
            "supporting_evidence": [
                "low_confidence == true",
                f"low_confidence_rate={low_confidence_rate if low_confidence_rate is not None else 'N/A'}",
                f"top2_margin_mean={top2_margin_mean if top2_margin_mean is not None else 'N/A'}",
            ],
            "opposing_evidence": [
                "低置信不是看空或看多信号，只能说明模型不确定。",
                "如果语义边界混合不解决，单独校准置信度可能继续压平概率。",
            ],
            "next_no_write_validation_metrics": [
                "low_confidence_rate_delta",
                "top2_margin_mean_delta",
                "confidence_ece_proxy_delta",
                "short_state_run_rate_delta",
            ],
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
        },
        {
            "candidate_id": "semantic_trend_boundary_readonly",
            "axis_id": "trend_axis",
            "candidate_read": "把命中样本的概率 Top1 与 K 线语义错配拆给趋势轴复核，不直接改标签映射。",
            "supporting_evidence": [
                "semantic_mismatch == true",
                f"semantic_mismatch_rate={semantic_mismatch_rate if semantic_mismatch_rate is not None else 'N/A'}",
            ],
            "opposing_evidence": [
                "语义错配可能由波动轴或置信轴混合触发，不一定是趋势轴单独错误。",
                "不能据此直接修改训练 target 或 probability label order。",
            ],
            "next_no_write_validation_metrics": [
                "semantic_mismatch_rate_delta",
                "trend_axis_semantic_match_rate_delta",
                "turn_capture_rate_delta",
            ],
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
        },
    ]
    status = "design_review_ready" if matched_rows else "no_matching_rows"
    return {
        "review_version": "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "中波 + 语义错配 + 低置信这条最强边界，应该先拆到波动轴、置信稳定轴、趋势轴，还是继续留在不可判定边界。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "candidate_scope": {
            "rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "sample_count_total": sample_count_total,
            "matched_sample_count": matched_count,
            "matched_sample_share": (
                float(matched_count / sample_count_total) if sample_count_total > 0 else None
            ),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "four_axis_profile": profile,
        "by_index": by_index,
        "axis_assignment_rows": axis_assignment_rows,
        "bounded_axis_candidate_read_rows": bounded_axis_candidate_read_rows,
        "recommended_axis_order": recommended_axis_order,
        "design_read": {
            "primary_axis_candidates": [
                row.get("axis_id")
                for row in axis_assignment_rows
                if row.get("design_decision") == "primary_axis_candidate"
            ],
            "secondary_axis_candidates": [
                row.get("axis_id")
                for row in axis_assignment_rows
                if row.get("design_decision") == "secondary_axis_candidate"
            ],
            "remain_ambiguous_boundary": False if matched_rows else True,
            "formal_ready": False,
            "human_read": (
                "这条边界更像波动轴与置信稳定轴的联合问题，趋势轴提供语义错配旁证；"
                "当前只能作为只读设计评审，不能改正式 market_environment。"
                if matched_rows
                else "没有命中样本，不能推进设计。"
            ),
        },
        "auxiliary_crosscheck_read": {
            "status": "readonly_crosscheck_ready" if breadth or sector_env else "missing_auxiliary_facts",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
            "market_breadth_crosscheck": {
                "status": breadth.get("status"),
                "crosscheck_signal": breadth.get("crosscheck_signal"),
                "health_state": breadth.get("health_state"),
                "breadth": breadth.get("breadth"),
                "index_direction": breadth.get("index_direction"),
                "sector_direction": breadth.get("sector_direction"),
                "stock_direction": breadth.get("stock_direction"),
                "risk_note": breadth.get("risk_note"),
                "source_path": breadth.get("source_path"),
                "no_behavior_change": breadth.get("no_behavior_change", True),
            },
            "market_sector_state_framework": {
                "status": market_sector.get("status"),
                "sector_breadth_crosscheck": market_sector.get("sector_breadth_crosscheck")
                if isinstance(market_sector.get("sector_breadth_crosscheck"), dict)
                else {},
                "market_state_axes_index_count": len(
                    _list_or_empty(market_sector.get("market_state_axes_by_index"))
                ),
            },
            "sector_env_validation_boundary": {
                "status": sector_env.get("status"),
                "source_path": str(sector_env_validation_source_path or ""),
                "ready_for_governed_reference": bool(
                    sector_summary.get("ready_for_governed_reference")
                ),
                "claim_boundary": sector_summary.get("claim_boundary"),
                "member_snapshot_effective_date": sector_summary.get("member_snapshot_effective_date"),
                "member_snapshot_proxy_window_used": bool(
                    sector_summary.get("member_snapshot_proxy_window_used")
                ),
                "resonance_status": sector_resonance.get("status"),
                "sector_heat_resonance_score": sector_latest.get("sector_heat_resonance_score"),
                "no_behavior_change": bool(sector_resonance.get("no_behavior_change", True)),
            },
            "crosscheck_read": {
                "supports_volatility_confidence_joint_problem": bool(
                    breadth.get("market_env_direction_warning")
                    or not bool(sector_summary.get("ready_for_governed_reference"))
                ),
                "sector_env_can_be_used_as_historical_truth": bool(
                    sector_summary.get("ready_for_governed_reference")
                ),
                "human_read": (
                    "市场广度/板块方向和 SectorEnv 当前边界只能作为只读旁证；"
                    "SectorEnv 若不是 governed reference，不能逐日 join 成历史真值。"
                ),
            },
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "market_env_training_target_change",
                "sector_env_historical_truth_join",
                "rl_observation_change",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "support_evidence": [
            "命中条件同时包含中波事实、语义错配和低置信，说明它不是单一 low_volatility 子桶。",
            "用同一批 boundary rows 画像，不新增数据源，不使用未来收益定义当天分类。",
            "跨指数 by_index 分布用于检查是否只是单指数偶然现象。",
        ],
        "opposing_evidence": [
            "该评审只解释边界成因，不证明候选规则更赚钱。",
            "语义错配可能来自标签边界、特征表达或概率校准混合，不能直接改训练 target。",
            "如果后续需要 SectorEnv、涨跌家数或资金旁证，必须另走 validation-only 交叉验证。"
        ],
        "stop_conditions": [
            "matched_sample_count == 0 时停止。",
            "如果需要使用 future_20d_return / future_20d_max_drawdown 定义当天分类，停止。",
            "如果要接正式标签、训练 target、RL observation/reward/action/label、交易、仓位或 Team Gate，停止并重新做契约评审。",
            "如果跨指数分布显示只来自单一指数且无法解释，降级为观察，不进入候选设计。"
        ],
        "recommended_next_step": (
            "下一步只做 validation-only 旁证交叉验证或更小范围规则设计；不得直接改总标签。"
            if matched_rows
            else "没有命中样本，停止该设计评审。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_build_semantic_proxy",
    "_build_semantic_mismatch_fact_profile",
    "_build_weak_label_turn_miss_rootcause_review",
    "_build_label_quality_candidate_review",
    "_build_transition_axis_weak_label_review",
    "_build_trend_axis_semantic_mismatch_window_review",
    "_build_probability_top1_label_semantic_boundary_candidate_review",
    "_build_medium_volatility_semantic_mismatch_low_confidence_boundary_design_review",
)
