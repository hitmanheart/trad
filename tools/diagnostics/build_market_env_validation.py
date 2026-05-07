#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_market_env_validation.py
文件名：build_market_env_validation.py
文件职责：
- 统一生成 MarketEnv 验证闭环报告（facts-only）；
- 输出 `runtime_data/market_env_validation_last.json`（+ history）；
- 供 Docker 内定向验证与后续周度治理接入复用。
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from zservices.market_env.validation_report_service import (
    ValidationConfig,
    generate_market_env_validation_report,
    write_low_volatility_shadow_candidate_research_artifact,
    write_market_env_boundary_candidate_pointer_artifact,
    write_market_env_shadow_training_manifest_artifact,
    write_rl_observation_probability_candidate_export_artifact,
)

TREND_OVERRIDE_CANDIDATE_ID = "score_ema3_ema5_raw_v1"
TREND_OVERRIDE_DIR_NAME = "market_env_trend_override_candidate"
TREND_OVERRIDE_POINTER_NAME = "market_env_trend_override_candidate_pointer_last.json"
TREND_SCORE_THRESHOLD = 0.15
TREND_OVERRIDE_FORBIDDEN_USES = [
    "formal_analyze_trend_replacement",
    "market_env_training_target_change",
    "model_training_run",
    "rl_observation_change",
    "trading_decision_change",
    "team_gate_or_position_sizing_signal",
    "formal_latest_history_manifest_written",
]


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _trend_raw_score(row: pd.Series) -> float | None:
    rsi = _safe_float(row.get("rsi"))
    macd = _safe_float(row.get("macd"))
    bollinger_position = _safe_float(row.get("bollinger_position"))
    volume_trend = _safe_float(row.get("volume_trend"))
    components: list[float] = []
    if rsi is not None:
        components.append(float(max(min((rsi - 50.0) / 25.0, 1.0), -1.0)))
    if macd is not None:
        components.append(float(math.tanh(macd * 4.0)))
    if bollinger_position is not None:
        components.append(float(math.tanh(bollinger_position * 4.0)))
    if volume_trend is not None:
        components.append(float(math.tanh(volume_trend * 2.0) * 0.5))
    if not components:
        return None
    return float(sum(components) / float(len(components)))


def _trend_direction_from_score(score: float | None) -> str:
    if score is None:
        return "unknown"
    if score >= TREND_SCORE_THRESHOLD:
        return "upward"
    if score <= -TREND_SCORE_THRESHOLD:
        return "downward"
    return "sideways"


def write_market_env_trend_override_candidate_pointer_artifact(
    *,
    candidate_id: str,
    source_pointer_path: str | Path | None = "runtime_data/market_env_daily_facts_last.json",
    output_root: str | Path = "runtime_data/tmp",
) -> dict[str, Any]:
    if candidate_id != TREND_OVERRIDE_CANDIDATE_ID:
        raise ValueError(f"unsupported_market_env_trend_override_candidate_id:{candidate_id}")
    source_path = Path(source_pointer_path or "runtime_data/market_env_daily_facts_last.json")
    source_payload = json.loads(source_path.read_text(encoding="utf-8"))
    source_files = (
        source_payload.get("files_by_index_symbol")
        if isinstance(source_payload.get("files_by_index_symbol"), dict)
        else {}
    )
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate_root = Path(output_root) / TREND_OVERRIDE_DIR_NAME / str(candidate_id) / stamp
    candidate_root.mkdir(parents=True, exist_ok=True)
    files_by_index_symbol: dict[str, Any] = {}
    total_rows = 0
    total_rows_changed = 0
    for symbol, symbol_payload in source_files.items():
        if not isinstance(symbol_payload, dict):
            continue
        source_csv = Path(str(symbol_payload.get("path") or ""))
        if not source_csv.exists():
            files_by_index_symbol[str(symbol)] = {
                "status": "source_facts_missing",
                "source_path": str(source_csv).replace("\\", "/"),
            }
            continue
        frame = pd.read_csv(source_csv)
        if "trade_date" in frame.columns:
            frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
            frame = frame.dropna(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)
            frame["trade_date"] = frame["trade_date"].dt.strftime("%Y-%m-%d")
        raw_scores = frame.apply(_trend_raw_score, axis=1)
        ema_3d = raw_scores.ewm(span=3, adjust=False, min_periods=1).mean()
        ema_5d = raw_scores.ewm(span=5, adjust=False, min_periods=1).mean()
        candidate_scores = 0.3 * ema_3d + 0.3 * ema_5d + 0.4 * raw_scores
        candidate_directions = candidate_scores.map(_trend_direction_from_score)
        previous_direction = (
            frame["market_trend_direction"].astype(str)
            if "market_trend_direction" in frame.columns
            else pd.Series("unknown", index=frame.index, dtype=object)
        )
        changed_mask = previous_direction.ne(candidate_directions)
        frame["market_trend_direction_before_trend_override"] = previous_direction
        frame["market_trend_direction"] = candidate_directions
        frame["market_trend_direction_candidate_score"] = candidate_scores
        frame["market_trend_direction_override_candidate_id"] = str(candidate_id)
        output_csv = candidate_root / f"market_env_daily_facts__{symbol}__{candidate_id}.csv"
        frame.to_csv(output_csv, index=False, encoding="utf-8")
        total_rows += int(len(frame))
        total_rows_changed += int(changed_mask.sum())
        files_by_index_symbol[str(symbol)] = {
            **symbol_payload,
            "status": "ready",
            "path": str(output_csv).replace("\\", "/"),
            "source_path": str(source_csv).replace("\\", "/"),
            "candidate_id": str(candidate_id),
            "validation_only": True,
            "proxy_transform_validation_only": True,
            "row_count": int(len(frame)),
            "trend_direction_rows_changed": int(changed_mask.sum()),
        }
    pointer_path = candidate_root / TREND_OVERRIDE_POINTER_NAME
    pointer_payload = {
        **source_payload,
        "pointer_version": "market_env_trend_override_candidate_pointer_v1",
        "status": "ready" if files_by_index_symbol else "no_data",
        "candidate_id": str(candidate_id),
        "source_pointer_path": str(source_path).replace("\\", "/"),
        "generated_at_utc": datetime.now(tz=timezone.utc).isoformat(),
        "validation_only": True,
        "proxy_transform_validation_only": True,
        "model_training_executed": False,
        "model_artifact_written": False,
        "formal_latest_written": False,
        "formal_history_written": False,
        "active_pointer_updated": False,
        "formal_consumers": [],
        "files_by_index_symbol": files_by_index_symbol,
        "candidate_transform_summary": {
            "formula": "0.3*ema_3d + 0.3*ema_5d + 0.4*raw_score",
            "threshold": TREND_SCORE_THRESHOLD,
            "rows_total": int(total_rows),
            "trend_direction_rows_changed": int(total_rows_changed),
            "probability_distribution_recomputed": False,
            "semantic_agreement_expected_to_change": False,
            "candidate_input_policy": (
                "tmp pointer only; run build_market_env_validation.py --no-write --pointer-path <this_pointer>"
            ),
        },
        "must_not_read_as": TREND_OVERRIDE_FORBIDDEN_USES,
    }
    pointer_payload["artifacts"] = {
        "pointer": str(pointer_path).replace("\\", "/"),
        "root": str(candidate_root).replace("\\", "/"),
    }
    pointer_path.write_text(json.dumps(pointer_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return pointer_payload


def _future_risk_return_summary(future: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for env, payload in future.items():
        if not isinstance(payload, dict):
            continue
        out[str(env)] = {
            "count": payload.get("count"),
            "future_5d_return_mean": payload.get("future_5d_return_mean"),
            "future_5d_max_drawdown_mean": payload.get("future_5d_max_drawdown_mean"),
            "future_5d_volatility_mean": payload.get("future_5d_volatility_mean"),
            "future_10d_return_mean": payload.get("future_10d_return_mean"),
            "future_10d_max_drawdown_mean": payload.get("future_10d_max_drawdown_mean"),
            "future_10d_volatility_mean": payload.get("future_10d_volatility_mean"),
            "future_20d_return_mean": payload.get("future_20d_return_mean"),
            "future_20d_max_drawdown_mean": payload.get("future_20d_max_drawdown_mean"),
            "future_20d_volatility_mean": payload.get("future_20d_volatility_mean"),
        }
    return out


def _short(payload: dict[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    divergence = payload.get("multi_index_divergence") if isinstance(payload.get("multi_index_divergence"), dict) else {}
    primary_rows: list[dict[str, Any]] = []
    primary_review_rows: list[dict[str, Any]] = []
    low_vol_mapping_rows: list[dict[str, Any]] = []
    candidate_rows: list[dict[str, Any]] = []
    candidate_turning_delta_rows: list[dict[str, Any]] = []
    state_axis_rows: list[dict[str, Any]] = []
    state_axis_window_rows: list[dict[str, Any]] = []
    state_axis_fact_profile_rows: list[dict[str, Any]] = []
    confidence_system_rows: list[dict[str, Any]] = []
    window_rows: list[dict[str, Any]] = []
    by_index = payload.get("by_index_symbol") if isinstance(payload.get("by_index_symbol"), dict) else {}
    consensus = (
        payload.get("multi_index_axis_consensus_review")
        if isinstance(payload.get("multi_index_axis_consensus_review"), dict)
        else {}
    )
    consensus_fact_profile = (
        consensus.get("semantic_mismatch_fact_profile")
        if isinstance(consensus.get("semantic_mismatch_fact_profile"), dict)
        else {}
    )
    weak_supervision_review = (
        payload.get("weak_supervision_label_candidate_review")
        if isinstance(payload.get("weak_supervision_label_candidate_review"), dict)
        else {}
    )
    paired_review = (
        payload.get("market_env_label_candidate_paired_review")
        if isinstance(payload.get("market_env_label_candidate_paired_review"), dict)
        else {}
    )
    for symbol, item in by_index.items():
        if not isinstance(item, dict) or str(item.get("status") or "") != "ok":
            continue
        semantic_proxy = item.get("semantic_proxy") if isinstance(item.get("semantic_proxy"), dict) else {}
        turning_points = item.get("turning_points") if isinstance(item.get("turning_points"), dict) else {}
        low_confidence = item.get("low_confidence") if isinstance(item.get("low_confidence"), dict) else {}
        confidence_system = (
            item.get("confidence_system_review")
            if isinstance(item.get("confidence_system_review"), dict)
            else {}
        )
        confidence_distribution = (
            confidence_system.get("distribution_review")
            if isinstance(confidence_system.get("distribution_review"), dict)
            else {}
        )
        confidence_calibration = (
            confidence_system.get("calibration_review")
            if isinstance(confidence_system.get("calibration_review"), dict)
            else {}
        )
        confidence_profile = (
            confidence_system.get("low_confidence_profile")
            if isinstance(confidence_system.get("low_confidence_profile"), dict)
            else {}
        )
        confidence_traceability = (
            confidence_system.get("confidence_traceability_review")
            if isinstance(confidence_system.get("confidence_traceability_review"), dict)
            else {}
        )
        confidence_diagnosis = (
            confidence_system.get("diagnosis")
            if isinstance(confidence_system.get("diagnosis"), dict)
            else {}
        )
        probability_shape = (
            confidence_system.get("probability_distribution_shape_review")
            if isinstance(confidence_system.get("probability_distribution_shape_review"), dict)
            else {}
        )
        probability_overall_shape = (
            probability_shape.get("overall_shape")
            if isinstance(probability_shape.get("overall_shape"), dict)
            else {}
        )
        flat_boundary = (
            probability_shape.get("flat_probability_label_boundary_review")
            if isinstance(probability_shape.get("flat_probability_label_boundary_review"), dict)
            else {}
        )
        stability = item.get("stability") if isinstance(item.get("stability"), dict) else {}
        primary_review = (
            item.get("primary_judgment_review")
            if isinstance(item.get("primary_judgment_review"), dict)
            else {}
        )
        label_review = item.get("label_quality_candidate_review")
        if not isinstance(label_review, dict):
            continue
        state_axis_review = (
            item.get("market_state_axis_review")
            if isinstance(item.get("market_state_axis_review"), dict)
            else {}
        )
        historical_axis = (
            state_axis_review.get("historical_window_stability")
            if isinstance(state_axis_review.get("historical_window_stability"), dict)
            else {}
        )
        multi_window_axis = (
            historical_axis.get("multi_window_axis_driver_summary")
            if isinstance(historical_axis.get("multi_window_axis_driver_summary"), dict)
            else {}
        )
        semantic_mismatch_fact_profile = (
            historical_axis.get("semantic_mismatch_fact_profile")
            if isinstance(historical_axis.get("semantic_mismatch_fact_profile"), dict)
            else {}
        )
        state_axes = (
            state_axis_review.get("state_axes")
            if isinstance(state_axis_review.get("state_axes"), dict)
            else {}
        )
        trend_axis = (
            state_axes.get("trend_direction_axis")
            if isinstance(state_axes.get("trend_direction_axis"), dict)
            else {}
        )
        trend_quality_axis = (
            state_axes.get("trend_quality_axis")
            if isinstance(state_axes.get("trend_quality_axis"), dict)
            else {}
        )
        volatility_axis = (
            state_axes.get("volatility_axis")
            if isinstance(state_axes.get("volatility_axis"), dict)
            else {}
        )
        turn_axis = (
            state_axes.get("turn_risk_axis")
            if isinstance(state_axes.get("turn_risk_axis"), dict)
            else {}
        )
        confidence_axis = (
            state_axes.get("confidence_axis")
            if isinstance(state_axes.get("confidence_axis"), dict)
            else {}
        )
        transition_axis = (
            state_axes.get("transition_axis")
            if isinstance(state_axes.get("transition_axis"), dict)
            else {}
        )
        transition_turning = (
            transition_axis.get("turning_points")
            if isinstance(transition_axis.get("turning_points"), dict)
            else {}
        )
        state_axis_rows.append(
            {
                "index_symbol": str(symbol),
                "status": state_axis_review.get("status"),
                "apply_path": state_axis_review.get("apply_path"),
                "probability_top1_label": trend_axis.get("probability_top1_label"),
                "semantic_proxy_environment": trend_axis.get("semantic_proxy_environment"),
                "probability_top1_label_run_length_days": trend_axis.get(
                    "probability_top1_label_run_length_days"
                ),
                "market_trend_strength": trend_quality_axis.get("market_trend_strength"),
                "market_env_confidence": trend_quality_axis.get("market_env_confidence"),
                "market_volatility_state": volatility_axis.get("market_volatility_state"),
                "turn_risk_nearby": turn_axis.get("turn_risk_nearby"),
                "risk_reasons": turn_axis.get("risk_reasons"),
                "is_low_confidence": confidence_axis.get("is_low_confidence"),
                "transition_axis": {
                    "status": transition_axis.get("status"),
                    "axis_id": transition_axis.get("axis_id"),
                    "transition_risk_rate": transition_axis.get("transition_risk_rate"),
                    "turn_capture_rate": transition_turning.get("capture_rate"),
                    "turn_false_positive_rate": transition_turning.get("false_positive_rate"),
                    "component_counts": transition_axis.get("component_counts"),
                    "denoise_policy_review": transition_axis.get("denoise_policy_review"),
                    "low_volatility_low_confidence_boundary_review": (
                        (transition_axis.get("denoise_policy_review") or {}).get(
                            "low_volatility_low_confidence_boundary_review"
                        )
                        if isinstance(transition_axis.get("denoise_policy_review"), dict)
                        else None
                    ),
                    "latest": transition_axis.get("latest"),
                },
                "multi_window_top_driver_axis_counts": multi_window_axis.get("top_driver_axis_counts"),
                "multi_window_persistent_high_or_severe_axes": multi_window_axis.get(
                    "persistent_high_or_severe_axes"
                ),
                "multi_window_semantic_mismatch_breakdown": multi_window_axis.get(
                    "semantic_mismatch_breakdown_by_window"
                ),
                "multi_window_semantic_mismatch_window_rows": multi_window_axis.get(
                    "semantic_mismatch_window_rows"
                ),
                "multi_window_semantic_mismatch_pair_summary": multi_window_axis.get(
                    "semantic_mismatch_pair_summary"
                ),
                "must_not_read_as": state_axis_review.get("must_not_read_as"),
            }
        )
        for window in historical_axis.get("windows") or []:
            if not isinstance(window, dict):
                continue
            axis_driver = (
                window.get("axis_driver_breakdown")
                if isinstance(window.get("axis_driver_breakdown"), dict)
                else {}
            )
            state_axis_window_rows.append(
                {
                    "index_symbol": str(symbol),
                    "lookback_trade_days": window.get("lookback_trade_days"),
                    "sample_count": window.get("sample_count"),
                    "trade_date_min": window.get("trade_date_min"),
                    "trade_date_max": window.get("trade_date_max"),
                    "low_confidence_rate": window.get("low_confidence_rate"),
                    "semantic_proxy_mismatch_rate": window.get("semantic_proxy_mismatch_rate"),
                    "turn_context_guard_rate": window.get("turn_context_guard_rate"),
                    "short_run_le_2d_rate": window.get("short_run_le_2d_rate"),
                    "probability_top1_label_distribution": window.get(
                        "probability_top1_label_distribution"
                    ),
                    "semantic_proxy_distribution": window.get("semantic_proxy_distribution"),
                    "market_volatility_state_distribution": window.get(
                        "market_volatility_state_distribution"
                    ),
                    "market_env_confidence_mean": window.get("market_env_confidence_mean"),
                    "top_driver_axis": axis_driver.get("top_driver_axis"),
                    "axis_driver_priorities": axis_driver.get("driver_priorities"),
                    "uncertainty_reason_breakdown": axis_driver.get("uncertainty_reason_breakdown"),
                    "semantic_mismatch_breakdown": axis_driver.get("semantic_mismatch_breakdown"),
                    "volatility_label_conflict_review": axis_driver.get(
                        "volatility_label_conflict_review"
                    ),
                    "must_not_read_as": window.get("must_not_read_as"),
                }
            )
        for pair in semantic_mismatch_fact_profile.get("pairs") or []:
            if not isinstance(pair, dict):
                continue
            state_axis_fact_profile_rows.append(
                {
                    "index_symbol": str(symbol),
                    "predicted": pair.get("predicted"),
                    "proxy": pair.get("proxy"),
                    "sample_count": pair.get("sample_count"),
                    "market_trend_strength_mean": pair.get("market_trend_strength_mean"),
                    "market_trend_strength_median": pair.get("market_trend_strength_median"),
                    "market_env_confidence_mean": pair.get("market_env_confidence_mean"),
                    "market_env_confidence_median": pair.get("market_env_confidence_median"),
                    "low_confidence_rate": pair.get("low_confidence_rate"),
                    "market_volatility_state_distribution": pair.get(
                        "market_volatility_state_distribution"
                    ),
                    "drawdown_from_60d_high_mean": pair.get("drawdown_from_60d_high_mean"),
                    "drawdown_from_60d_high_median": pair.get("drawdown_from_60d_high_median"),
                    "rally_from_60d_low_mean": pair.get("rally_from_60d_low_mean"),
                    "rally_from_60d_low_median": pair.get("rally_from_60d_low_median"),
                    "turn_context_guard_rate": pair.get("turn_context_guard_rate"),
                    "short_run_context_rate": pair.get("short_run_context_rate"),
                    "neutral_boundary_fact_classification": pair.get(
                        "neutral_boundary_fact_classification"
                    ),
                    "must_not_read_as": semantic_mismatch_fact_profile.get("must_not_read_as"),
                }
            )
        state_persistence = (
            label_review.get("state_persistence")
            if isinstance(label_review.get("state_persistence"), dict)
            else {}
        )
        primary_rows.append(
            {
                "index_symbol": str(symbol),
                "sample_count": item.get("sample_count"),
                "trade_date_min": item.get("trade_date_min"),
                "trade_date_max": item.get("trade_date_max"),
                "semantic_agreement_rate": semantic_proxy.get("agreement_rate"),
                "turn_capture_rate": turning_points.get("capture_rate"),
                "low_confidence_rate": low_confidence.get("rate"),
                "flip_rate": stability.get("flip_rate"),
                "avg_run_length_days": stability.get("avg_run_length_days"),
                "median_run_length_days": stability.get("median_run_length_days"),
                "short_run_le_2d_rate": state_persistence.get("short_run_le_2d_rate"),
            }
        )
        confidence_system_rows.append(
            {
                "index_symbol": str(symbol),
                "status": confidence_system.get("status"),
                "apply_path": confidence_system.get("apply_path"),
                "p50": confidence_distribution.get("p50"),
                "p90": confidence_distribution.get("p90"),
                "lt_validation_threshold_rate": confidence_distribution.get("lt_threshold_rate"),
                "calibrated_low_confidence_rate": confidence_calibration.get(
                    "calibrated_low_confidence_rate"
                ),
                "ece_proxy": confidence_calibration.get("ece_proxy"),
                "main_driver": confidence_diagnosis.get("main_driver"),
                "source_traceability_status": confidence_traceability.get("status"),
                "missing_trace_columns": confidence_traceability.get("missing_trace_columns"),
                "probability_shape_status": probability_shape.get("status"),
                "probability_compression_driver": probability_shape.get("compression_driver"),
                "probability_top2_margin_mean": probability_overall_shape.get("top2_margin_mean"),
                "probability_normalized_entropy_mean": probability_overall_shape.get(
                    "normalized_entropy_mean"
                ),
                "probability_flat_distribution_rate": probability_overall_shape.get(
                    "flat_distribution_rate"
                ),
                "probability_empty_distribution_rate": probability_shape.get(
                    "empty_probability_distribution_rate"
                ),
                "flat_probability_top_label_pairs": flat_boundary.get(
                    "top_probability_label_pairs"
                ),
                "flat_probability_top1_semantic_proxy_pairs": flat_boundary.get(
                    "probability_top1_semantic_proxy_pairs"
                ),
                "low_confidence_semantic_mismatch_rate": confidence_profile.get(
                    "semantic_mismatch_rate"
                ),
                "low_confidence_turn_overlap_rate": confidence_profile.get("turn_overlap_rate"),
                "low_confidence_medium_volatility_rate": confidence_profile.get(
                    "medium_volatility_rate"
                ),
                "low_confidence_high_position_rate": confidence_profile.get("high_position_rate"),
                "isolated_low_confidence_rate": confidence_profile.get(
                    "isolated_low_confidence_rate"
                ),
                "must_not_read_as": confidence_system.get("must_not_read_as"),
            }
        )
        primary_review_rows.append(
            {
                "index_symbol": str(symbol),
                "status": primary_review.get("status"),
                "apply_path": primary_review.get("apply_path"),
                "primary_role": primary_review.get("primary_role"),
                "main_blockers": primary_review.get("main_blockers"),
                "candidate_next_actions": primary_review.get("candidate_next_actions"),
                "auxiliary_metrics_only": primary_review.get("auxiliary_metrics_only"),
                "must_not_read_as": primary_review.get("must_not_read_as"),
            }
        )
        mapping_review = (
            label_review.get("low_volatility_mapping_review")
            if isinstance(label_review.get("low_volatility_mapping_review"), dict)
            else {}
        )
        low_vol_mapping_rows.append(
            {
                "index_symbol": str(symbol),
                "status": mapping_review.get("status"),
                "apply_path": mapping_review.get("apply_path"),
                "sample_count": mapping_review.get("sample_count"),
                "absorbed_non_low_volatility_rate": mapping_review.get(
                    "absorbed_non_low_volatility_rate"
                ),
                "dominant_absorbed_proxy": mapping_review.get("dominant_absorbed_proxy"),
                "by_semantic_proxy": mapping_review.get("by_semantic_proxy"),
                "low_volatility_bucket_taxonomy_review": mapping_review.get(
                    "low_volatility_bucket_taxonomy_review"
                ),
                "low_volatility_boundary_confidence_review": mapping_review.get(
                    "low_volatility_boundary_confidence_review"
                ),
                "low_volatility_vs_neutral_boundary_review": mapping_review.get(
                    "low_volatility_vs_neutral_boundary_review"
                ),
                "candidate_interpretation": mapping_review.get("candidate_interpretation"),
                "next_action": mapping_review.get("next_action"),
                "must_not_read_as": mapping_review.get("must_not_read_as"),
            }
        )
        comparison = label_review.get("candidate_comparison")
        if not isinstance(comparison, dict):
            continue
        candidate_turning_delta_rows.append(
            {
                "index_symbol": str(symbol),
                "boundary_expression_trailing_3d_turning_delta_vs_boundary_expression": comparison.get(
                    "boundary_expression_trailing_3d_turning_delta_vs_boundary_expression"
                ),
                "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression": comparison.get(
                    "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression"
                ),
                "turn_guarded_smoothing_summary": comparison.get("turn_guarded_smoothing_summary"),
            }
        )
        for candidate in comparison.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            run_lengths = candidate.get("run_lengths") if isinstance(candidate.get("run_lengths"), dict) else {}
            candidate_turning = (
                candidate.get("turning_points") if isinstance(candidate.get("turning_points"), dict) else {}
            )
            candidate_low_confidence = (
                candidate.get("low_confidence_boundary_review")
                if isinstance(candidate.get("low_confidence_boundary_review"), dict)
                else {}
            )
            future = (
                candidate.get("future_performance_by_environment")
                if isinstance(candidate.get("future_performance_by_environment"), dict)
                else {}
            )
            candidate_rows.append(
                {
                    "index_symbol": str(symbol),
                    "candidate_id": candidate.get("candidate_id"),
                    "apply_path": candidate.get("apply_path"),
                    "facts_only": candidate.get("facts_only"),
                    "semantic_agreement_rate": candidate.get("semantic_agreement_rate"),
                    "flip_rate": candidate.get("flip_rate"),
                    "low_volatility_absorption_mismatch_rate": candidate.get(
                        "low_volatility_absorption_mismatch_rate"
                    ),
                    "short_run_le_2d_rate": run_lengths.get("short_run_le_2d_rate"),
                    "turn_capture_rate": candidate_turning.get("capture_rate"),
                    "turn_false_positive_rate": candidate_turning.get("false_positive_rate"),
                    "turn_predicted_count": candidate_turning.get("predicted_count"),
                    "low_confidence_rate": candidate_low_confidence.get("rate"),
                    "low_confidence_proxy_mismatch_rate": candidate_low_confidence.get(
                        "proxy_mismatch_rate"
                    ),
                    "low_confidence_harmful_rate": candidate_low_confidence.get("harmful_rate"),
                    "candidate_expression_distribution": candidate.get("candidate_expression_distribution"),
                    "future_risk_return_by_environment": _future_risk_return_summary(future),
                    "must_not_read_as": candidate.get("must_not_read_as"),
                }
            )
        window_comparison = label_review.get("historical_window_comparison")
        if not isinstance(window_comparison, dict):
            continue
        for window in window_comparison.get("windows") or []:
            if not isinstance(window, dict):
                continue
            window_rows.append(
                {
                    "index_symbol": str(symbol),
                    "lookback_trade_days": window.get("lookback_trade_days"),
                    "sample_count": window.get("sample_count"),
                    "trade_date_min": window.get("trade_date_min"),
                    "trade_date_max": window.get("trade_date_max"),
                    "apply_path": window.get("apply_path"),
                    "facts_only": window.get("facts_only"),
                    "smoothing_delta_vs_current": window.get("smoothing_delta_vs_current"),
                    "boundary_expression_trailing_3d_delta_vs_boundary_expression": window.get(
                        "boundary_expression_trailing_3d_delta_vs_boundary_expression"
                    ),
                    "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression": window.get(
                        "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression"
                    ),
                    "must_not_read_as": window.get("must_not_read_as"),
                }
            )
    return {
        "status": payload.get("status"),
        "run_id": payload.get("run_id"),
        "summary": {
            "index_count_requested": summary.get("index_count_requested"),
            "index_count_ready": summary.get("index_count_ready"),
            "as_of_date_max": summary.get("as_of_date_max"),
            "semantic_agreement_rate_mean": summary.get("semantic_agreement_rate_mean"),
            "turn_capture_rate_mean": summary.get("turn_capture_rate_mean"),
            "low_confidence_rate_mean": summary.get("low_confidence_rate_mean"),
            "calibrated_low_confidence_rate_mean": summary.get(
                "calibrated_low_confidence_rate_mean"
            ),
            "confidence_ece_proxy_mean": summary.get("confidence_ece_proxy_mean"),
            "label_quality_low_volatility_absorption_mismatch_rate_mean": summary.get(
                "label_quality_low_volatility_absorption_mismatch_rate_mean"
            ),
            "label_quality_short_run_le_2d_rate_mean": summary.get(
                "label_quality_short_run_le_2d_rate_mean"
            ),
            "label_quality_smoothing_semantic_delta_mean": summary.get(
                "label_quality_smoothing_semantic_delta_mean"
            ),
            "label_quality_smoothing_flip_rate_delta_mean": summary.get(
                "label_quality_smoothing_flip_rate_delta_mean"
            ),
            "multi_index_divergence_rate_mean": summary.get("multi_index_divergence_rate_mean"),
        },
        "market_env_primary_judgment_metrics": primary_rows,
        "market_env_primary_judgment_review": primary_review_rows,
        "confidence_system_review": payload.get("confidence_system_review"),
        "confidence_system_review_by_index": confidence_system_rows,
        "market_state_axis_review": state_axis_rows,
        "market_state_axis_historical_window_stability": state_axis_window_rows,
        "semantic_mismatch_fact_profile": state_axis_fact_profile_rows,
        "semantic_mismatch_fact_profile_pair_summary": consensus_fact_profile.get("pair_summary"),
        "multi_index_axis_consensus_review": payload.get("multi_index_axis_consensus_review"),
        "weak_supervision_label_candidate_review": weak_supervision_review,
        "market_env_label_candidate_paired_review": paired_review,
        "transition_axis_weak_label_review": payload.get("transition_axis_weak_label_review"),
        "market_env_axis_accuracy_priority_review": payload.get(
            "market_env_axis_accuracy_priority_review"
        ),
        "location_axis_standalone_validation_review": payload.get(
            "location_axis_standalone_validation_review"
        ),
        "market_env_trend_transition_mainline_review": payload.get(
            "market_env_trend_transition_mainline_review"
        ),
        "trend_axis_semantic_mismatch_window_review": payload.get(
            "trend_axis_semantic_mismatch_window_review"
        ),
        "trend_axis_top_mismatch_window_sample_review": payload.get(
            "trend_axis_top_mismatch_window_sample_review"
        ),
        "probability_top1_label_semantic_boundary_candidate_review": payload.get(
            "probability_top1_label_semantic_boundary_candidate_review"
        ),
        "transition_axis_miss_false_positive_profile_review": payload.get(
            "transition_axis_miss_false_positive_profile_review"
        ),
        "axis_observation_candidate_spec_review": payload.get(
            "axis_observation_candidate_spec_review"
        ),
        "location_axis_rl_observation_contract_precheck_review": payload.get(
            "location_axis_rl_observation_contract_precheck_review"
        ),
        "confidence_stability_axis_funnel_review": payload.get(
            "confidence_stability_axis_funnel_review"
        ),
        "market_env_five_axis_acceptance_review": payload.get(
            "market_env_five_axis_acceptance_review"
        ),
        "source_traceability_gap_review": payload.get("source_traceability_gap_review"),
        "confidence_stability_axis_repair_strategy_review": payload.get(
            "confidence_stability_axis_repair_strategy_review"
        ),
        "confidence_probability_trace_precheck_review": payload.get(
            "confidence_probability_trace_precheck_review"
        ),
        "confidence_probability_flatness_calibration_review": payload.get(
            "confidence_probability_flatness_calibration_review"
        ),
        "market_env_four_axis_repair_focus_review": payload.get(
            "market_env_four_axis_repair_focus_review"
        ),
        "market_env_four_axis_boundary_candidate_review": payload.get(
            "market_env_four_axis_boundary_candidate_review"
        ),
        "market_env_model_label_repair_design_review": payload.get(
            "market_env_model_label_repair_design_review"
        ),
        "market_env_shadow_training_spec_review": payload.get(
            "market_env_shadow_training_spec_review"
        ),
        "rl_observation_probability_vs_legacy_offline_ablation_design_review": payload.get(
            "rl_observation_probability_vs_legacy_offline_ablation_design_review"
        ),
        "rl_observation_probability_vs_legacy_offline_ablation_readout_review": payload.get(
            "rl_observation_probability_vs_legacy_offline_ablation_readout_review"
        ),
        "low_volatility_trend_down_neutral_boundary_review": payload.get(
            "low_volatility_trend_down_neutral_boundary_review"
        ),
        "low_volatility_boundary_feature_expression_review": payload.get(
            "low_volatility_boundary_feature_expression_review"
        ),
        "low_volatility_trend_label_boundary_repair_plan_review": payload.get(
            "low_volatility_trend_label_boundary_repair_plan_review"
        ),
        "low_volatility_downtrend_boundary_shadow_replay_review": payload.get(
            "low_volatility_downtrend_boundary_shadow_replay_review"
        ),
        "low_volatility_downtrend_annual_reversal_rootcause_review": payload.get(
            "low_volatility_downtrend_annual_reversal_rootcause_review"
        ),
        "low_volatility_boundary_confidence_review": payload.get(
            "low_volatility_boundary_confidence_review"
        ),
        "low_volatility_taxonomy_consensus_review": payload.get(
            "low_volatility_taxonomy_consensus_review"
        ),
        "low_volatility_label_governance_review": payload.get(
            "low_volatility_label_governance_review"
        ),
        "low_volatility_rebuild_candidate_spec_review": payload.get(
            "low_volatility_rebuild_candidate_spec_review"
        ),
        "low_volatility_shadow_candidate_daily_rows_review": payload.get(
            "low_volatility_shadow_candidate_daily_rows_review"
        ),
        "low_volatility_shadow_candidate_history_validation_review": payload.get(
            "low_volatility_shadow_candidate_history_validation_review"
        ),
        "market_sector_state_framework_review": payload.get("market_sector_state_framework_review"),
        "low_volatility_mapping_review": low_vol_mapping_rows,
        "label_quality_candidate_comparison": candidate_rows,
        "label_quality_candidate_turning_delta": candidate_turning_delta_rows,
        "label_quality_historical_window_comparison": window_rows,
        "multi_index_divergence": {
            "status": divergence.get("status"),
            "common_trade_dates": divergence.get("common_trade_dates"),
            "pairwise_divergence_top": divergence.get("pairwise_divergence_top"),
        },
        "recommendations": payload.get("recommendations"),
        "artifacts": payload.get("artifacts"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index-symbols", nargs="*", default=None, help="可选：指定指数代码列表，默认读取 daily_facts pointer 里的全部指数。")
    parser.add_argument(
        "--low-confidence-threshold",
        type=float,
        default=float(ValidationConfig().low_confidence_threshold),
    )
    parser.add_argument("--turn-tolerance-days", type=int, default=5)
    parser.add_argument(
        "--pointer-path",
        default=None,
        help="可选：读取指定 daily_facts pointer，适合候选 profile 只读验证。",
    )
    parser.add_argument("--no-write", action="store_true", help="只在 stdout 输出，不写 latest/history。")
    parser.add_argument(
        "--write-low-vol-shadow-research",
        action="store_true",
        help="显式写入 runtime_data/tmp 低波影子候选研究读板，不写正式 MarketEnv latest。",
    )
    parser.add_argument(
        "--low-vol-shadow-research-output-root",
        default="runtime_data/tmp",
        help="低波影子候选研究读板输出根目录，默认 runtime_data/tmp。",
    )
    parser.add_argument(
        "--write-market-env-shadow-training-manifest",
        action="store_true",
        help="显式写入 runtime_data/tmp MarketEnv 影子训练 manifest，不启动训练、不写正式 latest。",
    )
    parser.add_argument(
        "--market-env-shadow-training-output-root",
        default="runtime_data/tmp",
        help="MarketEnv 影子训练 manifest 输出根目录，默认 runtime_data/tmp。",
    )
    parser.add_argument(
        "--write-rl-observation-probability-candidate-export",
        action="store_true",
        help="显式写入 runtime_data/tmp RL observation 概率候选特征展开样本，不注册 runtime profile、不启动训练。",
    )
    parser.add_argument(
        "--rl-observation-probability-candidate-output-root",
        default="runtime_data/tmp",
        help="RL observation 概率候选特征展开样本输出根目录，默认 runtime_data/tmp。",
    )
    parser.add_argument(
        "--write-market-env-boundary-candidate-pointer",
        choices=[
            "exclude_medium_low_confidence_boundary_from_resampling",
            "split_downward_trend_boundary_before_weighting",
        ],
        default=None,
        help="显式写入 runtime_data/tmp MarketEnv 边界候选 pointer，不覆盖正式 daily facts pointer。",
    )
    parser.add_argument(
        "--market-env-boundary-candidate-output-root",
        default="runtime_data/tmp",
        help="MarketEnv 边界候选 pointer 输出根目录，默认 runtime_data/tmp。",
    )
    parser.add_argument(
        "--write-market-env-trend-override-candidate-pointer",
        choices=[TREND_OVERRIDE_CANDIDATE_ID],
        default=None,
        help="显式写入 runtime_data/tmp MarketEnv 趋势平滑 override 候选 pointer，不覆盖正式 daily facts pointer。",
    )
    parser.add_argument(
        "--market-env-trend-override-candidate-output-root",
        default="runtime_data/tmp",
        help="MarketEnv 趋势平滑 override 候选 pointer 输出根目录，默认 runtime_data/tmp。",
    )
    args = parser.parse_args()

    config = ValidationConfig(
        low_confidence_threshold=float(args.low_confidence_threshold),
        turn_tolerance_days=int(args.turn_tolerance_days),
    )
    payload = generate_market_env_validation_report(
        index_symbols=args.index_symbols,
        write=not bool(args.no_write),
        config=config,
        pointer_path=args.pointer_path,
    )
    short_payload = _short(payload)
    if bool(args.write_low_vol_shadow_research):
        research_payload = write_low_volatility_shadow_candidate_research_artifact(
            payload,
            output_root=args.low_vol_shadow_research_output_root,
        )
        short_payload["low_volatility_shadow_candidate_research_artifact"] = {
            "research_version": research_payload.get("research_version"),
            "summary": research_payload.get("summary"),
            "artifacts": research_payload.get("artifacts"),
            "formal_latest_written": research_payload.get("formal_latest_written"),
            "must_not_read_as": research_payload.get("must_not_read_as"),
        }
    if bool(args.write_market_env_shadow_training_manifest):
        manifest_payload = write_market_env_shadow_training_manifest_artifact(
            payload,
            output_root=args.market_env_shadow_training_output_root,
        )
        short_payload["market_env_shadow_training_manifest_artifact"] = {
            "manifest_version": manifest_payload.get("manifest_version"),
            "candidate_versions": manifest_payload.get("candidate_versions"),
            "training_executed": manifest_payload.get("training_executed"),
            "model_artifact_written": manifest_payload.get("model_artifact_written"),
            "formal_latest_written": manifest_payload.get("formal_latest_written"),
            "formal_consumers": manifest_payload.get("formal_consumers"),
            "artifacts": manifest_payload.get("artifacts"),
            "must_not_read_as": manifest_payload.get("must_not_read_as"),
        }
    if bool(args.write_rl_observation_probability_candidate_export):
        export_payload = write_rl_observation_probability_candidate_export_artifact(
            payload,
            output_root=args.rl_observation_probability_candidate_output_root,
        )
        short_payload["rl_observation_probability_candidate_export_artifact"] = {
            "export_version": export_payload.get("export_version"),
            "candidate_observation_schema_version": export_payload.get(
                "candidate_observation_schema_version"
            ),
            "rollback_observation_schema_version": export_payload.get(
                "rollback_observation_schema_version"
            ),
            "feature_count": export_payload.get("feature_count"),
            "coverage_read": export_payload.get("coverage_read"),
            "write_policy": export_payload.get("write_policy"),
            "formal_consumers": export_payload.get("formal_consumers"),
            "artifacts": export_payload.get("artifacts"),
            "must_not_read_as": export_payload.get("must_not_read_as"),
        }
    if args.write_market_env_boundary_candidate_pointer:
        candidate_payload = write_market_env_boundary_candidate_pointer_artifact(
            candidate_id=str(args.write_market_env_boundary_candidate_pointer),
            source_pointer_path=args.pointer_path,
            output_root=args.market_env_boundary_candidate_output_root,
            config=config,
        )
        short_payload["market_env_boundary_candidate_pointer_artifact"] = {
            "pointer_version": candidate_payload.get("pointer_version"),
            "candidate_id": candidate_payload.get("candidate_id"),
            "status": candidate_payload.get("status"),
            "source_pointer_path": candidate_payload.get("source_pointer_path"),
            "validation_only": candidate_payload.get("validation_only"),
            "proxy_transform_validation_only": candidate_payload.get(
                "proxy_transform_validation_only"
            ),
            "formal_latest_written": candidate_payload.get("formal_latest_written"),
            "formal_consumers": candidate_payload.get("formal_consumers"),
            "candidate_transform_summary": candidate_payload.get("candidate_transform_summary"),
            "artifacts": candidate_payload.get("artifacts"),
            "must_not_read_as": candidate_payload.get("must_not_read_as"),
        }
    if args.write_market_env_trend_override_candidate_pointer:
        trend_payload = write_market_env_trend_override_candidate_pointer_artifact(
            candidate_id=str(args.write_market_env_trend_override_candidate_pointer),
            source_pointer_path=args.pointer_path,
            output_root=args.market_env_trend_override_candidate_output_root,
        )
        short_payload["market_env_trend_override_candidate_pointer_artifact"] = {
            "pointer_version": trend_payload.get("pointer_version"),
            "candidate_id": trend_payload.get("candidate_id"),
            "status": trend_payload.get("status"),
            "source_pointer_path": trend_payload.get("source_pointer_path"),
            "validation_only": trend_payload.get("validation_only"),
            "proxy_transform_validation_only": trend_payload.get("proxy_transform_validation_only"),
            "formal_latest_written": trend_payload.get("formal_latest_written"),
            "formal_history_written": trend_payload.get("formal_history_written"),
            "active_pointer_updated": trend_payload.get("active_pointer_updated"),
            "formal_consumers": trend_payload.get("formal_consumers"),
            "candidate_transform_summary": trend_payload.get("candidate_transform_summary"),
            "artifacts": trend_payload.get("artifacts"),
            "must_not_read_as": trend_payload.get("must_not_read_as"),
        }
    print(json.dumps(short_payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
