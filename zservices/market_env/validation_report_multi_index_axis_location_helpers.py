"""
文件路径：zservices/market_env/validation_report_multi_index_axis_location_helpers.py
文件名：validation_report_multi_index_axis_location_helpers.py
文件职责：承接 validation_report_multi_index_axis 中位置轴与五轴优先级只读评审函数簇，保持 legacy validation_report_service 命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pandas as pd

from zservices.market_env.validation_report_utils import (
    _distribution,
    _mean_if_present,
    _safe_float,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _dict_or_empty(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _numeric_dropna(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(dtype="float64")
    return pd.to_numeric(frame[column], errors="coerce").dropna()


def _safe_float_values(rows: Sequence[Mapping[str, object]], column: str) -> list[float]:
    return [
        value
        for row in rows
        if (value := _safe_float(row.get(column))) is not None
    ]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return [str(item) for item in value]


def _metric_gap(value: float | None, *, target: float, higher_is_better: bool) -> float | None:
    if value is None:
        return None
    if higher_is_better:
        return max(0.0, min(1.0, (float(target) - float(value)) / max(float(target), 1e-9)))
    return max(0.0, min(1.0, float(value) / max(float(target), 1e-9)))


def _axis_priority_level(gap_score: float | None) -> str:
    if gap_score is None:
        return "evidence_gap"
    if gap_score >= 0.75:
        return "P0"
    if gap_score >= 0.50:
        return "P1"
    if gap_score >= 0.25:
        return "P2"
    return "observe"


def _axis_readiness_from_gap(gap_score: float | None, *, has_standalone_validation: bool = True) -> str:
    if not has_standalone_validation:
        return "research_only_missing_standalone_validation"
    if gap_score is None:
        return "research_only_evidence_gap"
    if gap_score >= 0.50:
        return "research_only_gap_too_large"
    if gap_score >= 0.25:
        return "candidate_observing"
    return "candidate_input_watchlist_only"


def _location_axis_bucket(row: pd.Series) -> str:
    drawdown = _safe_float(row.get("drawdown_from_60d_high"))
    rally = _safe_float(row.get("rally_from_60d_low"))
    if drawdown is not None and drawdown <= -0.08:
        return "deep_drawdown"
    if rally is not None and rally <= 0.03:
        return "near_low"
    if drawdown is not None and drawdown >= -0.03:
        return "near_high"
    if rally is not None and rally >= 0.08:
        return "strong_rebound"
    return "middle_position"


def _summarize_location_axis_bucket_frame(
    frame: pd.DataFrame,
    *,
    bucket_id: str,
    index_symbol: str | None = None,
) -> JsonDict:
    if frame.empty:
        return {
            "bucket_id": str(bucket_id),
            "index_symbol": index_symbol,
            "sample_count": 0,
        }
    ret_20 = _numeric_dropna(frame, "future_20d_return")
    dd_20 = _numeric_dropna(frame, "future_20d_max_drawdown")
    return {
        "bucket_id": str(bucket_id),
        "index_symbol": index_symbol,
        "sample_count": int(len(frame)),
        "trade_date_min": str(pd.Timestamp(frame["trade_date"].min()).date())
        if "trade_date" in frame.columns and not frame["trade_date"].dropna().empty
        else "",
        "trade_date_max": str(pd.Timestamp(frame["trade_date"].max()).date())
        if "trade_date" in frame.columns and not frame["trade_date"].dropna().empty
        else "",
        "drawdown_from_60d_high_mean": _mean_if_present(frame, "drawdown_from_60d_high"),
        "rally_from_60d_low_mean": _mean_if_present(frame, "rally_from_60d_low"),
        "future_20d_return_validation_only_mean": (
            float(ret_20.mean()) if not ret_20.empty else None
        ),
        "future_20d_return_validation_only_median": (
            float(ret_20.median()) if not ret_20.empty else None
        ),
        "future_20d_negative_return_validation_only_rate": (
            float((ret_20 < 0).mean()) if not ret_20.empty else None
        ),
        "future_20d_max_drawdown_validation_only_mean": (
            float(dd_20.mean()) if not dd_20.empty else None
        ),
        "future_20d_drawdown_worse_than_5pct_validation_only_rate": (
            float((dd_20 < -0.05).mean()) if not dd_20.empty else None
        ),
        "probability_top1_label_distribution": (
            _distribution(frame["probability_top1_label"])
            if "probability_top1_label" in frame.columns
            else {}
        ),
        "market_trend_direction_distribution": (
            _distribution(frame["market_trend_direction"])
            if "market_trend_direction" in frame.columns
            else {}
        ),
        "market_volatility_state_distribution": (
            _distribution(frame["market_volatility_state"])
            if "market_volatility_state" in frame.columns
            else {}
        ),
    }


def _location_axis_target_vs_rest_row(
    frame: pd.DataFrame,
    *,
    window_id: str,
    window_type: str,
    target_bucket_id: str = "deep_drawdown",
    min_sample_count: int = 20,
    index_symbol: str | None = None,
) -> JsonDict:
    if frame.empty or "location_axis_bucket" not in frame.columns:
        return {
            "window_id": str(window_id),
            "window_type": str(window_type),
            "index_symbol": index_symbol,
            "sample_count": 0,
            "target_bucket_id": str(target_bucket_id),
            "sample_support": "missing",
        }
    target = frame[frame["location_axis_bucket"] == target_bucket_id]
    rest = frame[frame["location_axis_bucket"] != target_bucket_id]
    target_ret = _numeric_dropna(target, "future_20d_return")
    rest_ret = _numeric_dropna(rest, "future_20d_return")
    target_dd = _numeric_dropna(target, "future_20d_max_drawdown")
    rest_dd = _numeric_dropna(rest, "future_20d_max_drawdown")
    target_ret_mean = float(target_ret.mean()) if not target_ret.empty else None
    rest_ret_mean = float(rest_ret.mean()) if not rest_ret.empty else None
    target_dd_mean = float(target_dd.mean()) if not target_dd.empty else None
    rest_dd_mean = float(rest_dd.mean()) if not rest_dd.empty else None
    enough_samples = bool(len(target) >= min_sample_count and len(rest) >= min_sample_count)
    return_delta = (
        float(target_ret_mean - rest_ret_mean)
        if target_ret_mean is not None and rest_ret_mean is not None
        else None
    )
    drawdown_delta = (
        float(target_dd_mean - rest_dd_mean)
        if target_dd_mean is not None and rest_dd_mean is not None
        else None
    )
    return {
        "window_id": str(window_id),
        "window_type": str(window_type),
        "index_symbol": index_symbol,
        "sample_count": int(len(frame)),
        "target_bucket_id": str(target_bucket_id),
        "target_bucket_sample_count": int(len(target)),
        "non_target_sample_count": int(len(rest)),
        "sample_support": "pass" if enough_samples else "sparse",
        "target_future_20d_return_validation_only_mean": target_ret_mean,
        "non_target_future_20d_return_validation_only_mean": rest_ret_mean,
        "target_minus_non_target_future_20d_return_validation_only_delta": return_delta,
        "target_future_20d_max_drawdown_validation_only_mean": target_dd_mean,
        "non_target_future_20d_max_drawdown_validation_only_mean": rest_dd_mean,
        "target_minus_non_target_future_20d_max_drawdown_validation_only_delta": drawdown_delta,
        "target_return_advantage_observed": (
            bool(return_delta is not None and return_delta > 0.0) if enough_samples else False
        ),
        "target_drawdown_worse_observed": (
            bool(drawdown_delta is not None and drawdown_delta < 0.0) if enough_samples else False
        ),
    }


def _build_location_axis_stability_read(
    *,
    all_frame: pd.DataFrame,
    by_index_frames: dict[str, pd.DataFrame],
    candidate_history_signal_observed: bool,
    stable_bucket_count: int,
    return_spread: float | None,
    drawdown_spread: float | None,
) -> JsonDict:
    target_bucket_id = "deep_drawdown"
    cross_index_rows = [
        _location_axis_target_vs_rest_row(
            frame,
            window_id=str(symbol),
            window_type="index_symbol",
            target_bucket_id=target_bucket_id,
            min_sample_count=20,
            index_symbol=str(symbol),
        )
        for symbol, frame in sorted(by_index_frames.items())
    ]
    calendar_year_rows: JsonRows = []
    if not all_frame.empty and "trade_date" in all_frame.columns:
        years = pd.to_datetime(all_frame["trade_date"], errors="coerce").dt.year
        for year in sorted({int(value) for value in years.dropna().unique()}):
            year_frame = all_frame[years == year]
            calendar_year_rows.append(
                _location_axis_target_vs_rest_row(
                    year_frame,
                    window_id=str(year),
                    window_type="calendar_year",
                    target_bucket_id=target_bucket_id,
                    min_sample_count=20,
                    index_symbol=None,
                )
            )

    supported_index_rows = [
        row for row in cross_index_rows if str(row.get("sample_support") or "") == "pass"
    ]
    supported_year_rows = [
        row for row in calendar_year_rows if str(row.get("sample_support") or "") == "pass"
    ]
    positive_index_rows = [
        row for row in supported_index_rows if bool(row.get("target_return_advantage_observed"))
    ]
    positive_year_rows = [
        row for row in supported_year_rows if bool(row.get("target_return_advantage_observed"))
    ]
    stable_across_index = bool(
        len(supported_index_rows) >= 3 and len(positive_index_rows) == len(supported_index_rows)
    )
    stable_across_year = bool(
        len(supported_year_rows) >= 3 and len(positive_year_rows) == len(supported_year_rows)
    )
    blocker_reasons = [
        reason
        for reason, active in (
            ("cross_index_stability_not_proven", not stable_across_index),
            ("calendar_year_stability_not_proven", not stable_across_year),
            ("offline_rl_ablation_missing", True),
            ("observation_contract_not_defined", True),
        )
        if active
    ]
    return {
        "stable_enough_for_rl_observation": False,
        "stable_enough_for_formal_promotion": False,
        "candidate_history_signal_observed": bool(candidate_history_signal_observed),
        "stable_bucket_count": int(stable_bucket_count),
        "future_20d_return_validation_only_mean_spread": return_spread,
        "future_20d_max_drawdown_validation_only_mean_spread": drawdown_spread,
        "target_bucket_id": target_bucket_id,
        "cross_index_rows": cross_index_rows,
        "calendar_year_rows": calendar_year_rows,
        "supported_index_count": int(len(supported_index_rows)),
        "supported_year_count": int(len(supported_year_rows)),
        "deep_drawdown_positive_delta_index_count": int(len(positive_index_rows)),
        "deep_drawdown_positive_delta_year_count": int(len(positive_year_rows)),
        "stable_across_index": stable_across_index,
        "stable_across_year": stable_across_year,
        "blocker_reasons": blocker_reasons,
        "minimum_before_promotion": [
            "by_index_and_year_stability",
            "no_single_year_reversal_dominates",
            "offline_rl_ablation_no_harm",
            "observation_contract_version_and_rollback_policy",
        ],
    }


def _build_location_axis_standalone_validation_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
) -> JsonDict:
    required_columns = {
        "trade_date",
        "drawdown_from_60d_high",
        "rally_from_60d_low",
        "future_20d_return",
        "future_20d_max_drawdown",
    }
    bucket_order = [
        "near_high",
        "deep_drawdown",
        "strong_rebound",
        "near_low",
        "middle_position",
    ]
    bucket_definition = {
        "near_high": "drawdown_from_60d_high >= -0.03",
        "deep_drawdown": "drawdown_from_60d_high <= -0.08",
        "strong_rebound": "rally_from_60d_low >= 0.08",
        "near_low": "rally_from_60d_low <= 0.03",
        "middle_position": "其余样本",
        "priority_order": bucket_order,
        "future_fields_usage": "validation_only_not_same_day_classification",
    }

    frames: list[pd.DataFrame] = []
    by_index_frames: dict[str, pd.DataFrame] = {}
    by_index: JsonRows = []
    missing_by_index: dict[str, list[str]] = {}
    for symbol, source_frame in frames_by_symbol.items():
        missing = sorted(required_columns.difference({str(col) for col in source_frame.columns}))
        if missing:
            missing_by_index[str(symbol)] = missing
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "status": "missing_required_columns",
                    "missing_required_columns": missing,
                    "bucket_rows": [],
                }
            )
            continue
        frame = source_frame.copy()
        frame["location_axis_bucket"] = frame.apply(_location_axis_bucket, axis=1)
        frame = frame.assign(index_symbol=str(symbol))
        by_index_frames[str(symbol)] = frame
        frames.append(frame)
        bucket_rows = [
            _summarize_location_axis_bucket_frame(
                frame[frame["location_axis_bucket"] == bucket],
                bucket_id=bucket,
                index_symbol=str(symbol),
            )
            for bucket in bucket_order
        ]
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "candidate_observing",
                "sample_count": int(len(frame)),
                "bucket_rows": bucket_rows,
                "dominant_bucket": max(
                    bucket_rows,
                    key=lambda row: int(_safe_float(row.get("sample_count")) or 0),
                ).get("bucket_id")
                if bucket_rows
                else "",
            }
        )

    all_frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    bucket_rows = [
        _summarize_location_axis_bucket_frame(
            all_frame[all_frame["location_axis_bucket"] == bucket],
            bucket_id=bucket,
            index_symbol=None,
        )
        for bucket in bucket_order
    ] if not all_frame.empty else []
    rows_with_return = [
        row
        for row in bucket_rows
        if int(_safe_float(row.get("sample_count")) or 0) >= 40
        and _safe_float(row.get("future_20d_return_validation_only_mean")) is not None
    ]
    return_values = _safe_float_values(rows_with_return, "future_20d_return_validation_only_mean")
    drawdown_values = _safe_float_values(
        rows_with_return,
        "future_20d_max_drawdown_validation_only_mean",
    )
    return_spread = (
        float(max(return_values) - min(return_values)) if len(return_values) >= 2 else None
    )
    drawdown_spread = (
        float(max(drawdown_values) - min(drawdown_values)) if len(drawdown_values) >= 2 else None
    )
    stable_bucket_count = int(len(rows_with_return))
    enough_stable = bool(
        stable_bucket_count >= 3
        and (
            (return_spread is not None and abs(return_spread) >= 0.02)
            or (drawdown_spread is not None and abs(drawdown_spread) >= 0.02)
        )
    )
    status = "candidate_observing" if bucket_rows else "no_data"
    if missing_by_index and not bucket_rows:
        status = "missing_required_columns"
    return {
        "review_version": "location_axis_standalone_validation_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "location_axis",
        "business_question": "高位、低位、回撤、反弹位置是否有独立历史收益/回撤分层。",
        "bucket_definition": bucket_definition,
        "sample_count_total": int(len(all_frame)) if not all_frame.empty else 0,
        "bucket_rows": bucket_rows,
        "by_index": by_index,
        "stability_read": _build_location_axis_stability_read(
            all_frame=all_frame,
            by_index_frames=by_index_frames,
            candidate_history_signal_observed=enough_stable,
            stable_bucket_count=stable_bucket_count,
            return_spread=return_spread,
            drawdown_spread=drawdown_spread,
        ),
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "missing_required_columns_by_index": missing_by_index,
        "recommended_next_step": (
            "若分桶在跨指数和年度窗口都稳定，再另起 RL observation 契约；"
            "本轮只作为 MarketEnv 五轴准确率证据。"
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


def _build_market_env_axis_accuracy_priority_review(report: Mapping[str, object]) -> JsonDict:
    summary = _dict_or_empty(report.get("summary"))
    transition = _dict_or_empty(report.get("transition_axis_weak_label_review"))
    confidence = _dict_or_empty(report.get("confidence_system_review"))
    axis_consensus = _dict_or_empty(report.get("multi_index_axis_consensus_review"))
    location_review = _dict_or_empty(report.get("location_axis_standalone_validation_review"))
    location_stability = _dict_or_empty(location_review.get("stability_read"))

    semantic_agreement = _safe_float(summary.get("semantic_agreement_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    low_confidence = _safe_float(summary.get("low_confidence_rate_mean"))
    low_vol_absorption = _safe_float(summary.get("label_quality_low_volatility_absorption_mismatch_rate_mean"))
    short_run_rate = _safe_float(summary.get("label_quality_short_run_le_2d_rate_mean"))
    divergence_rate = _safe_float(summary.get("multi_index_divergence_rate_mean"))
    transition_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    confidence_ece = _safe_float(confidence.get("confidence_ece_proxy_mean"))
    location_return_spread = _safe_float(
        location_stability.get("future_20d_return_validation_only_mean_spread")
    )
    location_drawdown_spread = _safe_float(
        location_stability.get("future_20d_max_drawdown_validation_only_mean_spread")
    )
    location_has_validation = bool(location_review.get("bucket_rows"))
    location_stable_across_index = bool(location_stability.get("stable_across_index"))
    location_stable_across_year = bool(location_stability.get("stable_across_year"))
    location_blockers = (
        _string_list(location_stability.get("blocker_reasons"))
        if location_has_validation and location_stable_across_index and location_stable_across_year
        else ["by_index_and_year_location_stability_missing"]
        if location_has_validation
        else ["standalone_location_axis_accuracy_missing"]
    )

    trend_gap = _metric_gap(semantic_agreement, target=0.50, higher_is_better=True)
    volatility_gap = _metric_gap(low_vol_absorption, target=0.50, higher_is_better=False)
    location_signal = max(
        [value for value in (location_return_spread, location_drawdown_spread) if value is not None],
        default=None,
    )
    position_gap = 0.45 if location_signal is not None and location_signal >= 0.02 else 0.65
    transition_gap_values = [
        value
        for value in (
            _metric_gap(turn_capture, target=0.30, higher_is_better=True),
            _metric_gap(transition_false_positive, target=0.60, higher_is_better=False),
        )
        if value is not None
    ]
    transition_gap = max(transition_gap_values) if transition_gap_values else None
    confidence_gap_values = [
        value
        for value in (
            _metric_gap(low_confidence, target=0.50, higher_is_better=False),
            _metric_gap(short_run_rate, target=0.40, higher_is_better=False),
            _metric_gap(confidence_ece, target=0.12, higher_is_better=False),
        )
        if value is not None
    ]
    confidence_gap = max(confidence_gap_values) if confidence_gap_values else None

    axis_rows = [
        {
            "axis_id": "trend_axis",
            "axis_name": "趋势轴",
            "business_question": "上行、下行、震荡是否识别准确。",
            "has_kline_validation": True,
            "primary_metric": "semantic_agreement_rate_mean",
            "primary_metric_value": semantic_agreement,
            "target_reference": 0.50,
            "gap_score": trend_gap,
            "priority_level": _axis_priority_level(trend_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(trend_gap),
            "main_blockers": ["semantic_agreement_low"] if trend_gap and trend_gap >= 0.25 else [],
            "supporting_metrics": {
                "multi_index_divergence_rate_mean": divergence_rate,
                "consensus_top_driver_axis": axis_consensus.get("consensus_top_driver_axis"),
            },
            "recommended_next_step": "复核趋势语义代理错配和多指数分歧，不直接改正式标签。",
        },
        {
            "axis_id": "volatility_axis",
            "axis_name": "波动轴",
            "business_question": "低波、中波、高波是否识别准确。",
            "has_kline_validation": True,
            "primary_metric": "label_quality_low_volatility_absorption_mismatch_rate_mean",
            "primary_metric_value": low_vol_absorption,
            "target_reference": 0.50,
            "gap_score": volatility_gap,
            "priority_level": _axis_priority_level(volatility_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(volatility_gap),
            "main_blockers": ["low_volatility_absorption"] if volatility_gap and volatility_gap >= 0.25 else [],
            "supporting_metrics": {
                "low_volatility_taxonomy_review_present": isinstance(
                    report.get("low_volatility_taxonomy_consensus_review"), dict
                ),
                "low_volatility_shadow_candidate_present": isinstance(
                    report.get("low_volatility_shadow_candidate_daily_rows_review"), dict
                ),
            },
            "recommended_next_step": "保留低波治理为 research-only，优先判断低波吸收是否仍是主因。",
        },
        {
            "axis_id": "location_axis",
            "axis_name": "位置轴",
            "business_question": "高位、低位、回撤、反弹位置是否识别准确。",
            "has_kline_validation": location_has_validation,
            "primary_metric": "future_20d_location_bucket_spread_validation_only",
            "primary_metric_value": location_signal,
            "target_reference": "needs_by_index_and_year_stability_before_rl",
            "gap_score": position_gap,
            "priority_level": _axis_priority_level(position_gap),
            "rl_candidate_readiness": (
                "research_only_needs_rl_ablation_or_contract"
                if location_stable_across_index and location_stable_across_year
                else "research_only_needs_stability_validation"
                if location_has_validation
                else "research_only_missing_standalone_validation"
            ),
            "main_blockers": location_blockers,
            "supporting_metrics": {
                "location_axis_standalone_validation_review": location_review.get("review_version"),
                "candidate_history_signal_observed": location_stability.get(
                    "candidate_history_signal_observed"
                ),
                "stable_bucket_count": location_stability.get("stable_bucket_count"),
                "stable_across_index": location_stability.get("stable_across_index"),
                "stable_across_year": location_stability.get("stable_across_year"),
                "deep_drawdown_positive_delta_index_count": location_stability.get(
                    "deep_drawdown_positive_delta_index_count"
                ),
                "deep_drawdown_positive_delta_year_count": location_stability.get(
                    "deep_drawdown_positive_delta_year_count"
                ),
                "existing_fact_fields": [
                    "drawdown_from_60d_high",
                    "rally_from_60d_low",
                    "rsi_5d_change",
                ],
            },
            "recommended_next_step": (
                "年度/跨指数稳定性初步通过后，下一步只能做 offline RL ablation 与 observation 契约评审。"
                if location_stable_across_index and location_stable_across_year
                else "补年度和跨指数稳定性复核；不能把一次历史分层直接当 RL 输入。"
            ),
        },
        {
            "axis_id": "transition_axis",
            "axis_name": "转折轴",
            "business_question": "临近变盘、拐点风险是否识别准确，误报漏报如何。",
            "has_kline_validation": True,
            "primary_metric": "turn_capture_rate_mean",
            "primary_metric_value": turn_capture,
            "target_reference": 0.30,
            "gap_score": transition_gap,
            "priority_level": _axis_priority_level(transition_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(transition_gap),
            "main_blockers": [
                item
                for item, active in (
                    ("turn_capture_weak", turn_capture is not None and turn_capture < 0.30),
                    (
                        "turn_false_positive_high",
                        transition_false_positive is not None and transition_false_positive > 0.60,
                    ),
                )
                if active
            ],
            "supporting_metrics": {
                "turn_false_positive_rate_mean": transition_false_positive,
                "transition_risk_rate_mean": transition.get("transition_risk_rate_mean"),
            },
            "recommended_next_step": "优先做漏报/误报读板，不把变盘雷达接成交易开关。",
        },
        {
            "axis_id": "confidence_stability_axis",
            "axis_name": "置信与稳定轴",
            "business_question": "判断是否可信、是否频繁跳变、是否低置信。",
            "has_kline_validation": True,
            "primary_metric": "low_confidence_rate_mean",
            "primary_metric_value": low_confidence,
            "target_reference": 0.50,
            "gap_score": confidence_gap,
            "priority_level": _axis_priority_level(confidence_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(confidence_gap),
            "main_blockers": [
                item
                for item, active in (
                    ("low_confidence_high", low_confidence is not None and low_confidence > 0.50),
                    ("short_state_runs", short_run_rate is not None and short_run_rate > 0.40),
                )
                if active
            ],
            "supporting_metrics": {
                "label_quality_short_run_le_2d_rate_mean": short_run_rate,
                "confidence_ece_proxy_mean": confidence_ece,
            },
            "recommended_next_step": "先把低置信来源和短状态段解释清楚，再讨论是否进入候选输入。",
        },
    ]
    for row in axis_rows:
        row["must_not_read_as"] = [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ]

    priority_order = [
        str(row.get("axis_id"))
        for row in sorted(
            axis_rows,
            key=lambda item: (
                -(_safe_float(item.get("gap_score")) or 0.0),
                str(item.get("axis_id") or ""),
            ),
        )
    ]
    return {
        "review_version": "market_env_axis_accuracy_priority_review_v1",
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 五轴哪个最该先修，哪些轴只能 research-only，哪些可进入候选输入观察。",
        "axis_rows": axis_rows,
        "priority_order": priority_order,
        "recommended_next_axis": priority_order[0] if priority_order else "",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "当前优先修 gap_score 最高的轴；即使某轴进入 candidate_observing，"
            "也只能作为只读候选输入观察，不能直接接训练、RL、交易或 Team Gate。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_dict_or_empty",
    "_numeric_dropna",
    "_safe_float_values",
    "_string_list",
    "_metric_gap",
    "_axis_priority_level",
    "_axis_readiness_from_gap",
    "_location_axis_bucket",
    "_summarize_location_axis_bucket_frame",
    "_location_axis_target_vs_rest_row",
    "_build_location_axis_stability_read",
    "_build_location_axis_standalone_validation_review",
    "_build_market_env_axis_accuracy_priority_review",
)
