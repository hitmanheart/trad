"""
文件路径：zservices/market_env/validation_report_multi_index_axis.py
文件名：validation_report_multi_index_axis.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 multi_index_axis 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_market_env_core import (
    _current_env_label_series,
    _summarize_run_lengths,
    _turn_guard_mask,
)
from zservices.market_env.validation_report_multi_index_axis_consensus_helpers import (
    _build_axis_driver_breakdown,
    _build_multi_window_axis_driver_summary,
)
from zservices.market_env.validation_report_probability_boundary_helpers import (
    _probability_boundary_rows_for_frame,
)
from zservices.market_env.validation_report_probability_confidence import (
    _apply_boundary_confidence_calibration_proxy,
    _build_recent_probability_state_read,
    _probability_distribution_column,
    _serialize_probability_distribution,
)
from zservices.market_env.validation_report_semantic import (
    _build_medium_volatility_semantic_mismatch_low_confidence_boundary_design_review,
    _build_semantic_mismatch_fact_profile,
    _build_transition_axis_weak_label_review,
)
from zservices.market_env.validation_report_utils import (
    MARKET_ENV_DAILY_FACTS_LAST_PATH,
    _build_turn_overlap_mask,
    _detect_actual_turn_dates,
    _distribution,
    _load_facts_frame,
    _load_pointer_payload,
    _mean_if_present,
    _mean_metric,
    _normalize_boundary_pair_text,
    _normalize_env_label,
    _parse_probability_distribution,
    _safe_float,
    _safe_write_json,
    _utc_now_iso,
)

if TYPE_CHECKING:
    from zservices.market_env.validation_report_service import ValidationConfig

INDEX_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "index" / "daily"
MARKET_ENV_BOUNDARY_CANDIDATE_DIR_NAME = "market_env_boundary_candidate"
MARKET_ENV_BOUNDARY_CANDIDATE_POINTER_NAME = "market_env_boundary_candidate_pointer_last.json"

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
    def candidate_lookback_trade_days(self) -> tuple[int, ...]: ...

    @property
    def candidate_min_window_samples(self) -> int: ...

    @property
    def turn_tolerance_days(self) -> int: ...

    @property
    def future_horizons(self) -> tuple[int, ...]: ...

    @property
    def trend_short_ma(self) -> int: ...

    @property
    def trend_mid_ma(self) -> int: ...

    @property
    def trend_long_ma(self) -> int: ...

    @property
    def trend_slope_days(self) -> int: ...

    @property
    def calm_return_abs_cap(self) -> float: ...


def _default_validation_config() -> _ValidationConfigLike:
    from zservices.market_env.validation_report_service import ValidationConfig

    return ValidationConfig()


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _json_int(value: object) -> int:
    parsed = _safe_float(value)
    return int(parsed) if parsed is not None else 0


def _dict_list_or_empty(value: object) -> JsonRows:
    return [dict(item) for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _float_list_bucket(bucket: JsonDict, key: str) -> list[float]:
    values = bucket.get(key)
    if isinstance(values, list):
        bucket_values = [float(parsed) for value in values if (parsed := _safe_float(value)) is not None]
        bucket[key] = bucket_values
        return bucket_values
    new_bucket_values: list[float] = []
    bucket[key] = new_bucket_values
    return new_bucket_values


def _int_list_bucket(bucket: JsonDict, key: str) -> list[int]:
    values = bucket.get(key)
    if isinstance(values, list):
        bucket_values = [_json_int(value) for value in values]
        bucket[key] = bucket_values
        return bucket_values
    new_bucket_values: list[int] = []
    bucket[key] = new_bucket_values
    return new_bucket_values


def _mean_json_metric(rows: JsonRows, key: str) -> float | None:
    metric_rows: list[Mapping[str, object]] = [row for row in rows]
    return _mean_metric(metric_rows, key)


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


def _latest_value(frame: pd.DataFrame, column: str) -> object:
    if frame.empty or column not in frame.columns:
        return None
    value = frame[column].iloc[-1]
    if pd.isna(value):
        return None
    return value


def _days_since_latest(dates: list[pd.Timestamp], latest: pd.Timestamp) -> int | None:
    if not dates:
        return None
    past = [pd.Timestamp(item).normalize() for item in dates if pd.Timestamp(item).normalize() <= latest]
    if not past:
        return None
    return int((latest - max(past)).days)


def _build_symbol_report_for_boundary_candidate(
    *,
    symbol: str,
    facts_path: Path,
    index_path: Path,
    pointer_payload: JsonDict,
    symbol_payload: JsonDict,
    config: _ValidationConfigLike,
) -> tuple[JsonDict, pd.DataFrame]:
    del symbol, index_path, pointer_payload, symbol_payload, config
    merged = _load_facts_frame(facts_path)
    return {"status": "facts_only_boundary_candidate_frame"}, merged


def _four_axis_minimal_rule_matches(rows: JsonRows) -> dict[str, JsonRows]:
    from zservices.market_env.validation_report_multi_index_axis_boundary_helpers import (
        _four_axis_minimal_rule_matches as _impl,
    )

    return _impl(rows)


def _four_axis_boundary_candidate_profile(rows: JsonRows) -> JsonDict:
    from zservices.market_env.validation_report_multi_index_axis_boundary_helpers import (
        _four_axis_boundary_candidate_profile as _impl,
    )

    return _impl(rows)


def _build_minimal_four_axis_candidate_rule_draft(
    *,
    rows: JsonRows,
    required_axes_represented: bool,
) -> JsonDict:
    from zservices.market_env.validation_report_multi_index_axis_boundary_helpers import (
        _build_minimal_four_axis_candidate_rule_draft as _impl,
    )

    return _impl(rows=rows, required_axes_represented=required_axes_represented)


def _build_minimal_four_axis_candidate_shadow_replay_review(
    *,
    rows: JsonRows,
    rule_draft: JsonDict,
) -> JsonDict:
    from zservices.market_env.validation_report_multi_index_axis_boundary_helpers import (
        _build_minimal_four_axis_candidate_shadow_replay_review as _impl,
    )

    return _impl(rows=rows, rule_draft=rule_draft)


def _build_boundary_exclusion_or_split_review(
    *,
    rows: JsonRows,
    rule_draft: JsonDict,
    shadow_replay: JsonDict,
    medium_design_review: JsonDict,
    flatness_review: JsonDict,
    report_summary: JsonDict,
) -> JsonDict:
    from zservices.market_env.validation_report_multi_index_axis_boundary_helpers import (
        _build_boundary_exclusion_or_split_review as _impl,
    )

    return _impl(
        rows=rows,
        rule_draft=rule_draft,
        shadow_replay=shadow_replay,
        medium_design_review=medium_design_review,
        flatness_review=flatness_review,
        report_summary=report_summary,
    )


def _apply_downward_boundary_split_proxy(
    frame: pd.DataFrame,
    *,
    target_dates: set[str],
) -> int:
    if not target_dates or "trade_date" not in frame.columns:
        return 0
    probability_column = _probability_distribution_column(frame)
    if probability_column is None:
        return 0
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    changed = 0
    for idx in frame.index[trade_dates.isin(target_dates)]:
        distribution = _parse_probability_distribution(frame.at[idx, probability_column])
        if not distribution or "trend_down" not in distribution:
            continue
        adjusted = dict(distribution)
        adjusted["trend_down"] = float(adjusted.get("trend_down", 0.0)) * 1.18
        for label in ("low_volatility", "neutral"):
            if label in adjusted:
                adjusted[label] = float(adjusted[label]) * 0.90
        frame.at[idx, probability_column] = _serialize_probability_distribution(adjusted)
        changed += 1
    return int(changed)


def _narrow_downward_boundary_split_rows(rows: JsonRows) -> JsonRows:
    return [
        row
        for row in rows
        if bool(row.get("low_confidence"))
        and (_safe_float(row.get("top2_margin")) is not None)
        and float(_safe_float(row.get("top2_margin")) or 0.0) < 0.05
    ]


def _frame_numeric_mean(frame: pd.DataFrame, column: str) -> float | None:
    if column not in frame.columns:
        return None
    values = pd.to_numeric(frame[column], errors="coerce").dropna()
    return float(values.mean()) if not values.empty else None


def write_market_env_boundary_candidate_pointer_artifact(
    *,
    candidate_id: str,
    source_pointer_path: str | Path | None = None,
    output_root: str | Path = "runtime_data/tmp",
    config: _ValidationConfigLike | None = None,
) -> JsonDict:
    cfg = config or _default_validation_config()
    source_path = Path(source_pointer_path) if source_pointer_path is not None else MARKET_ENV_DAILY_FACTS_LAST_PATH
    source_payload = _load_pointer_payload(source_path)
    source_files = _dict_or_empty(source_payload.get("files_by_index_symbol"))
    if candidate_id not in {
        "exclude_medium_low_confidence_boundary_from_resampling",
        "split_downward_trend_boundary_before_weighting",
    }:
        raise ValueError(f"unsupported_market_env_boundary_candidate_id:{candidate_id}")

    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate_root = (
        Path(output_root)
        / MARKET_ENV_BOUNDARY_CANDIDATE_DIR_NAME
        / str(candidate_id)
        / stamp
    )
    candidate_root.mkdir(parents=True, exist_ok=True)
    files_by_index_symbol: JsonDict = {}
    total_rows_removed = 0
    total_rows_transformed = 0
    total_confidence_rows_adjusted = 0
    total_rows_matched = 0
    total_rows_selected = 0
    narrowing_policy = (
        "low_confidence_and_top2_margin_lt_0_05"
        if candidate_id == "split_downward_trend_boundary_before_weighting"
        else None
    )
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
        raw_frame = pd.read_csv(source_csv)
        try:
            _symbol_report, merged_frame = _build_symbol_report_for_boundary_candidate(
                symbol=str(symbol),
                facts_path=source_csv,
                index_path=INDEX_DAILY_DIR / f"{symbol}_daily.csv",
                pointer_payload=source_payload,
                symbol_payload=symbol_payload,
                config=cfg,
            )
        except (OSError, ValueError, TypeError, AttributeError):
            merged_frame = _load_facts_frame(source_csv)
        rows = _probability_boundary_rows_for_frame(
            merged_frame,
            index_symbol=str(symbol),
            low_confidence_threshold=float(cfg.low_confidence_threshold),
        )
        matches = _four_axis_minimal_rule_matches(rows)
        if candidate_id == "exclude_medium_low_confidence_boundary_from_resampling":
            selected_rows = matches.get(
                "medium_volatility_semantic_mismatch_low_confidence_boundary",
                [],
            )
        else:
            matched_rows = matches.get("downward_trend_probability_boundary", [])
            selected_rows = _narrow_downward_boundary_split_rows(matched_rows)
            total_rows_matched += int(len(matched_rows))
            total_rows_selected += int(len(selected_rows))
        target_dates = {
            str(row.get("trade_date") or "")
            for row in selected_rows
            if str(row.get("trade_date") or "")
        }
        before_count = int(len(raw_frame))
        if (
            candidate_id == "exclude_medium_low_confidence_boundary_from_resampling"
            and target_dates
            and "trade_date" in raw_frame.columns
        ):
            raw_dates = pd.to_datetime(raw_frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
            keep_mask = ~raw_dates.isin(target_dates)
            raw_frame = raw_frame.loc[keep_mask].copy()
        elif candidate_id == "split_downward_trend_boundary_before_weighting":
            total_rows_transformed += _apply_downward_boundary_split_proxy(
                raw_frame,
                target_dates=target_dates,
            )
            total_confidence_rows_adjusted += _apply_boundary_confidence_calibration_proxy(
                raw_frame,
                target_dates=target_dates,
                config=cfg,
            )
        removed = int(before_count - len(raw_frame))
        total_rows_removed += removed
        output_csv = candidate_root / f"market_env_daily_facts__{symbol}__{candidate_id}.csv"
        raw_frame.to_csv(output_csv, index=False, encoding="utf-8")
        files_by_index_symbol[str(symbol)] = {
            **symbol_payload,
            "status": "ready",
            "path": str(output_csv).replace("\\", "/"),
            "source_path": str(source_csv).replace("\\", "/"),
            "candidate_id": str(candidate_id),
            "validation_only": True,
            "proxy_transform_validation_only": True,
            "candidate_matched_row_count": int(len(target_dates)),
            "candidate_removed_row_count": int(removed),
            "row_count": int(len(raw_frame)),
            "candidate_narrowing_policy": narrowing_policy,
        }

    pointer_payload = {
        **source_payload,
        "pointer_version": "market_env_boundary_candidate_pointer_v1",
        "status": "ready" if files_by_index_symbol else "no_data",
        "candidate_id": str(candidate_id),
        "source_pointer_path": str(source_path).replace("\\", "/"),
        "generated_at_utc": _utc_now_iso(),
        "validation_only": True,
        "proxy_transform_validation_only": True,
        "model_training_executed": False,
        "model_artifact_written": False,
        "formal_latest_written": False,
        "formal_consumers": [],
        "files_by_index_symbol": files_by_index_symbol,
        "candidate_transform_summary": {
            "rows_removed": int(total_rows_removed),
            "rows_transformed": int(total_rows_transformed),
            "confidence_rows_adjusted": int(total_confidence_rows_adjusted),
            "rows_matched_before_narrowing": int(total_rows_matched),
            "rows_selected_after_narrowing": int(total_rows_selected),
            "narrowing_policy": narrowing_policy,
            "confidence_calibration_proxy": (
                "raise_selected_low_confidence_rows_to_low_confidence_threshold_plus_0_05_capped_0_42"
                if candidate_id == "split_downward_trend_boundary_before_weighting"
                else None
            ),
            "candidate_input_policy": (
                "tmp pointer only; run generate_market_env_validation_report(write=false, pointer_path=<this_pointer>)"
            ),
        },
        "must_not_read_as": [
            "market_env_training_target_change",
            "training_sample_filter",
            "training_sample_weight_change",
            "model_training_run",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }
    pointer_path = candidate_root / MARKET_ENV_BOUNDARY_CANDIDATE_POINTER_NAME
    pointer_payload["artifacts"] = {
        "pointer": str(pointer_path).replace("\\", "/"),
        "root": str(candidate_root).replace("\\", "/"),
    }
    _safe_write_json(pointer_path, pointer_payload)
    return pointer_payload


def _build_market_state_axis_window_stability(merged: pd.DataFrame, config: ValidationConfig) -> JsonDict:
    windows: JsonRows = []
    total = int(len(merged))
    all_labels = _current_env_label_series(merged)
    all_proxy = merged["semantic_proxy_environment"].map(_normalize_env_label)
    all_confidence = pd.to_numeric(merged["market_env_confidence"], errors="coerce")
    all_guard_mask, _ = _turn_guard_mask(merged, all_labels, config)
    all_low_confidence = all_confidence.lt(float(config.low_confidence_threshold)).fillna(False)
    for lookback in config.candidate_lookback_trade_days:
        window_size = int(lookback)
        if window_size <= 0 or total < max(window_size, int(config.candidate_min_window_samples)):
            continue
        frame_window = merged.iloc[total - window_size :].copy()
        labels = _current_env_label_series(frame_window)
        proxy = frame_window["semantic_proxy_environment"].map(_normalize_env_label)
        confidence = pd.to_numeric(frame_window["market_env_confidence"], errors="coerce")
        guard_mask, guard_summary = _turn_guard_mask(frame_window, labels, config)
        semantic_mismatch = labels != proxy
        low_confidence = confidence.lt(float(config.low_confidence_threshold)).fillna(False)
        short_run_le_2d_rate = _safe_float(_summarize_run_lengths(labels).get("short_run_le_2d_rate"))
        windows.append(
            {
                "lookback_trade_days": window_size,
                "sample_count": int(len(frame_window)),
                "trade_date_min": str(pd.Timestamp(frame_window["trade_date"].min()).date()),
                "trade_date_max": str(pd.Timestamp(frame_window["trade_date"].max()).date()),
                "low_confidence_rate": float(low_confidence.mean()) if len(frame_window) else None,
                "semantic_proxy_mismatch_rate": float(semantic_mismatch.mean()) if len(frame_window) else None,
                "turn_context_guard_rate": _safe_float(guard_summary.get("guarded_sample_rate")),
                "short_run_le_2d_rate": short_run_le_2d_rate,
                "probability_top1_label_distribution": _distribution(labels),
                "semantic_proxy_distribution": _distribution(proxy),
                "market_volatility_state_distribution": _distribution(
                    frame_window["market_volatility_state"]
                    if "market_volatility_state" in frame_window.columns
                    else pd.Series(dtype=object)
                ),
                "market_env_confidence_mean": float(confidence.dropna().mean())
                if not confidence.dropna().empty
                else None,
                "turn_context_guard_summary": guard_summary,
                "axis_driver_breakdown": _build_axis_driver_breakdown(
                    frame_window=frame_window,
                    labels=labels,
                    proxy=proxy,
                    low_confidence=low_confidence,
                    semantic_mismatch=semantic_mismatch,
                    guard_mask=guard_mask,
                    short_run_le_2d_rate=short_run_le_2d_rate,
                ),
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "window_axis": "trailing_trade_days_within_same_index_history",
        "windows": windows,
        "semantic_mismatch_fact_profile": _build_semantic_mismatch_fact_profile(
            frame=merged,
            labels=all_labels,
            proxy=all_proxy,
            low_confidence=all_low_confidence,
            guard_mask=all_guard_mask,
        ),
        "multi_window_axis_driver_summary": _build_multi_window_axis_driver_summary(windows),
        "human_read": "看多轴识别在不同历史窗口里是否长期低置信、长期错配或长期临近转折风险。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_state_axis_review(
    *,
    merged: pd.DataFrame,
    actual_turn_dates: list[pd.Timestamp],
    predicted_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> JsonDict:
    latest_date = pd.Timestamp(merged["trade_date"].iloc[-1]).normalize()
    labels = (
        merged["probability_top1_label"].map(_normalize_env_label)
        if "probability_top1_label" in merged.columns
        else pd.Series("unknown", index=merged.index, dtype=object)
    )
    guard_mask, guard_summary = _turn_guard_mask(merged, labels, config)
    latest_guarded = bool(guard_mask.iloc[-1]) if len(guard_mask) else False
    latest_proxy = _normalize_env_label(_latest_value(merged, "semantic_proxy_environment"))
    latest_env = _normalize_env_label(
        _latest_value(
            merged,
        "probability_top1_label"
        if "probability_top1_label" in merged.columns
        else "probability_top1_label_missing",
        )
    )
    latest_confidence = _safe_float(_latest_value(merged, "market_env_confidence"))
    risk_reasons: list[str] = []
    if latest_guarded:
        risk_reasons.append("turn_context_guard_active")
    if latest_confidence is not None and latest_confidence < float(config.low_confidence_threshold):
        risk_reasons.append("low_confidence")
    if latest_env != latest_proxy:
        risk_reasons.append("semantic_proxy_mismatch")

    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "business_question": "把市场状态拆成趋势、波动、位置、转折风险、置信度多轴识别，避免单一标签吸收过多含义。",
        "as_of_date": str(latest_date.date()),
        "state_axes": {
            "trend_direction_axis": {
                "probability_top1_label": latest_env,
                "market_trend_direction": str(_latest_value(merged, "market_trend_direction") or ""),
                "semantic_proxy_environment": latest_proxy,
                "probability_top1_label_run_length_days": _current_run_length(labels),
                "days_since_latest_predicted_turn": _days_since_latest(predicted_turn_dates, latest_date),
            },
            "trend_quality_axis": {
                "market_trend_strength": _safe_float(_latest_value(merged, "market_trend_strength")),
                "market_env_confidence": latest_confidence,
                "semantic_proxy_matches_probability_top1_label": bool(latest_env == latest_proxy),
            },
            "volatility_axis": {
                "market_volatility_state": str(_latest_value(merged, "market_volatility_state") or ""),
                "normalized_environment_volatility_bucket": (
                    "high_volatility"
                    if latest_env == "high_volatility"
                    else "low_volatility"
                    if latest_env == "low_volatility"
                    else "not_primary_volatility_label"
                ),
            },
            "location_axis": {
                "drawdown_from_60d_high": _safe_float(_latest_value(merged, "drawdown_from_60d_high")),
                "rally_from_60d_low": _safe_float(_latest_value(merged, "rally_from_60d_low")),
            },
            "turn_risk_axis": {
                "turn_risk_nearby": bool(latest_guarded or "low_confidence" in risk_reasons or latest_env != latest_proxy),
                "risk_reasons": risk_reasons,
                "days_since_latest_actual_turn_proxy": _days_since_latest(actual_turn_dates, latest_date),
                "turn_context_guard_summary": guard_summary,
            },
            "confidence_axis": {
                "low_confidence_threshold": float(config.low_confidence_threshold),
                "is_low_confidence": (
                    bool(latest_confidence < float(config.low_confidence_threshold))
                    if latest_confidence is not None
                    else None
                ),
                "must_treat_as_uncertain_when_low": True,
            },
            "transition_axis": _build_transition_axis_weak_label_review(
                merged=merged,
                weak_labels=merged["semantic_proxy_environment"],
                actual_turn_dates=actual_turn_dates,
                config=config,
            ),
        },
        "recommended_reading_order": [
            "recent_probability_state_read",
            "trend_direction_axis",
            "trend_quality_axis",
            "volatility_axis",
            "location_axis",
            "turn_risk_axis",
            "confidence_axis",
            "transition_axis",
        ],
        "recent_probability_state_read": _build_recent_probability_state_read(
            merged,
            labels=labels,
            guard_mask=guard_mask,
            guard_summary=guard_summary,
            latest_confidence=latest_confidence,
            config=config,
        ),
        "probability_state_transition_responsibility_read": {
            "status": "responsibility_split_readonly",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "business_question": "主市场状态和 1-3 日变盘风险如何分工，避免单一 Top1 标签承担过多职责。",
            "canonical_market_state_expression": "probability_distribution",
            "main_state_owner": "probability_distribution_with_probability_top1_label_readonly_summary",
            "main_state_responsibility": [
                "describe_recent_dominant_market_state",
                "describe_state_persistence",
                "preserve_uncertainty_when_distribution_is_mixed",
            ],
            "transition_risk_owner": "transition_axis_weak_label_readonly",
            "transition_risk_responsibility": [
                "watch_1_to_3_day_possible_turning_risk",
                "explain_recent_turn_context_components",
                "remain_watchlist_only_until_false_positive_and_missed_turn_repaired",
            ],
            "current_evidence": {
                "probability_top1_label": latest_env,
                "probability_top1_label_run_length_days": _current_run_length(labels),
                "latest_turn_risk_active": latest_guarded,
                "risk_reasons": risk_reasons,
                "days_since_latest_predicted_turn": _days_since_latest(
                    predicted_turn_dates,
                    latest_date,
                ),
                "days_since_latest_actual_turn_proxy": _days_since_latest(
                    actual_turn_dates,
                    latest_date,
                ),
            },
            "business_read": (
                "Top1 负责说明当前主状态，不应强行追每个 1-3 日转折；"
                "transition_axis 负责提醒近期可能变盘，但高误报/漏报修好前不能变成交易开关。"
            ),
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "new_market_state_expression",
                "probability_top1_as_turning_signal",
                "transition_axis_as_main_market_state",
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "historical_window_stability": _build_market_state_axis_window_stability(merged, config),
        "human_read": (
            "先看方向，再看趋势质量和波动，再看60日高低位位置；"
            "如果转折风险或低置信度亮起，只能当不确定事实，不能直接放大仓位。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_multi_index_divergence(frames_by_symbol: dict[str, pd.DataFrame]) -> JsonDict:
    if len(frames_by_symbol) < 2:
        return {
            "status": "not_enough_indices",
            "index_count": int(len(frames_by_symbol)),
            "daily_divergence_rate_mean": None,
            "pairwise_divergence_rate_mean": None,
        }

    aligned_frames: list[pd.DataFrame] = []
    for symbol, frame in frames_by_symbol.items():
        aligned_frames.append(
            frame[["trade_date", "probability_top1_label_current_read"]].rename(
                columns={"probability_top1_label_current_read": str(symbol)}
            )
        )
    merged = aligned_frames[0]
    for frame in aligned_frames[1:]:
        merged = merged.merge(frame, on="trade_date", how="inner")
    if merged.empty:
        return {
            "status": "no_common_trade_dates",
            "index_count": int(len(frames_by_symbol)),
            "daily_divergence_rate_mean": None,
            "pairwise_divergence_rate_mean": None,
        }

    symbol_columns = [col for col in merged.columns if col != "trade_date"]
    daily_rates: list[float] = []
    pairwise_rows: JsonRows = []
    for _, row in merged.iterrows():
        values = [str(row[col]) for col in symbol_columns if str(row[col])]
        if len(values) <= 1:
            daily_rates.append(0.0)
            continue
        majority = max(values.count(value) for value in set(values))
        daily_rates.append(float(1.0 - majority / len(values)))

    for idx, left in enumerate(symbol_columns):
        for right in symbol_columns[idx + 1 :]:
            diff_rate = float((merged[left] != merged[right]).mean())
            pairwise_rows.append(
                {
                    "left_index_symbol": str(left),
                    "right_index_symbol": str(right),
                    "divergence_rate": diff_rate,
                }
            )
    pairwise_rows = sorted(
        pairwise_rows,
        key=lambda item: _safe_float(item.get("divergence_rate")) or 0.0,
        reverse=True,
    )
    top_dates = (
        pd.DataFrame(
            {
                "trade_date": merged["trade_date"].dt.date.astype(str),
                "divergence_rate": daily_rates,
            }
        )
        .sort_values("divergence_rate", ascending=False)
        .head(10)
    )
    return {
        "status": "ok",
        "index_count": int(len(symbol_columns)),
        "common_trade_dates": int(len(merged)),
        "daily_divergence_rate_mean": float(np.mean(daily_rates)) if daily_rates else None,
        "pairwise_divergence_rate_mean": (
            float(np.mean([row["divergence_rate"] for row in pairwise_rows])) if pairwise_rows else None
        ),
        "pairwise_divergence_top": pairwise_rows[:6],
        "top_divergent_dates": [
            {
                "trade_date": str(row["trade_date"]),
                "divergence_rate": float(row["divergence_rate"]),
            }
            for _, row in top_dates.iterrows()
        ],
    }


def _build_multi_index_weak_supervision_label_review(by_symbol_report: JsonDict) -> JsonDict:
    rows: JsonRows = []
    agreement_values: list[float] = []
    mismatch_counts: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("weak_supervision_label_candidate_review")
        if not isinstance(review, dict):
            continue
        candidate = _dict_or_empty(review.get("candidate_summary"))
        run_lengths = _dict_or_empty(candidate.get("run_lengths"))
        turning = _dict_or_empty(candidate.get("turning_points"))
        agreement = _safe_float(review.get("probability_top1_label_agreement_rate"))
        if agreement is not None:
            agreement_values.append(float(agreement))
        top_mismatches = _list_or_empty(review.get("probability_top1_label_top_mismatches"))
        for item in top_mismatches:
            if not isinstance(item, dict):
                continue
            key = f"{item.get('predicted')} -> {item.get('proxy')}"
            mismatch_counts[key] = int(mismatch_counts.get(key, 0) + int(item.get("count") or 0))
        rows.append(
            {
                "index_symbol": str(symbol),
                "candidate_id": review.get("candidate_id"),
                "candidate_version": review.get("candidate_version"),
                "probability_top1_label_agreement_rate": review.get(
                    "probability_top1_label_agreement_rate"
                ),
                "probability_top1_label_mismatch_rate": review.get(
                    "probability_top1_label_mismatch_rate"
                ),
                "weak_label_flip_rate": candidate.get("flip_rate"),
                "weak_label_median_run_length_days": run_lengths.get("median_run_length_days"),
                "weak_label_short_run_le_2d_rate": run_lengths.get("short_run_le_2d_rate"),
                "weak_label_turn_capture_rate": turning.get("capture_rate"),
                "training_alignment_status": (
                    (review.get("training_alignment_check") or {}).get("status")
                    if isinstance(review.get("training_alignment_check"), dict)
                    else None
                ),
            }
        )
    return {
        "status": "candidate_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "market_env_weak_supervision_multi_index_review_v1",
        "candidate_id": "first_principles_kline_weak_label_readonly",
        "index_count": int(len(rows)),
        "probability_top1_label_agreement_rate_mean": float(np.mean(agreement_values)) if agreement_values else None,
        "probability_top1_label_mismatch_rate_mean": (
            float(1.0 - np.mean(agreement_values)) if agreement_values else None
        ),
        "top_probability_top1_vs_weak_label_mismatches": [
            {"pair": key, "count": int(value)}
            for key, value in sorted(mismatch_counts.items(), key=lambda item: item[1], reverse=True)[:10]
        ],
        "by_index": rows,
        "recommended_next_step": (
            "若要进入长期标签重建，先做 paired no-write 对照：当前聚类标签 vs 弱监督候选标签，"
            "比较语义一致率、转折捕获、短状态段、未来收益/回撤分层；不得直接训练或接 RL。"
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


def _build_multi_index_label_candidate_paired_review(by_symbol_report: JsonDict) -> JsonDict:
    by_index: JsonRows = []
    candidate_rows: dict[str, JsonRows] = {}
    rootcause_counts: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("market_env_label_candidate_paired_review")
        if not isinstance(review, dict):
            continue
        row: JsonDict = {
            "index_symbol": str(symbol),
            "status": review.get("status"),
            "metric_delta_vs_current": review.get("metric_delta_vs_current"),
            "turning_delta_vs_current": review.get("turning_delta_vs_current"),
            "weak_label_turn_miss_rootcause_review": review.get("weak_label_turn_miss_rootcause_review"),
            "weak_turn_guarded_smoothing_summary": review.get("weak_turn_guarded_smoothing_summary"),
        }
        by_index.append(row)
        rootcause = _dict_or_empty(review.get("weak_label_turn_miss_rootcause_review"))
        for reason, count in _dict_or_empty(rootcause.get("rootcause_counts")).items():
            rootcause_counts[str(reason)] = int(rootcause_counts.get(str(reason), 0) + _json_int(count))
        for candidate in _list_or_empty(review.get("candidates")):
            if not isinstance(candidate, dict):
                continue
            candidate_id = str(candidate.get("candidate_id") or "")
            if candidate_id:
                candidate_rows.setdefault(candidate_id, []).append(candidate)
    candidate_consensus: JsonRows = []
    for candidate_id, rows in sorted(candidate_rows.items()):
        run_rows = [_dict_or_empty(row.get("run_lengths")) for row in rows]
        turn_rows = [_dict_or_empty(row.get("turning_points")) for row in rows]
        candidate_consensus.append(
            {
                "candidate_id": candidate_id,
                "index_count": int(len(rows)),
                "semantic_agreement_rate_mean": _mean_json_metric(rows, "semantic_agreement_rate"),
                "flip_rate_mean": _mean_json_metric(rows, "flip_rate"),
                "short_run_le_2d_rate_mean": _mean_json_metric(run_rows, "short_run_le_2d_rate"),
                "median_run_length_days_mean": _mean_json_metric(run_rows, "median_run_length_days"),
                "turn_capture_rate_mean": _mean_json_metric(turn_rows, "capture_rate"),
                "turn_predicted_count_mean": _mean_json_metric(turn_rows, "predicted_count"),
                "low_volatility_absorption_mismatch_rate_mean": _mean_json_metric(
                    rows,
                    "low_volatility_absorption_mismatch_rate",
                ),
            }
        )
    return {
        "status": "candidate_observing" if by_index else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "market_env_label_candidate_paired_multi_index_review_v1",
        "candidate_consensus": candidate_consensus,
        "weak_label_turn_miss_rootcause_consensus": {
            "status": "candidate_observing" if rootcause_counts else "no_data",
            "rootcause_counts": dict(sorted(rootcause_counts.items(), key=lambda item: (-int(item[1]), item[0]))),
            "top_rootcause": (
                max(rootcause_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
                if rootcause_counts
                else None
            ),
            "recommended_next_step": (
                "若主因集中在 volatility/neutral bucket masks transition，下一步拆 transition_axis_weak_label_readonly，"
                "不要继续把拐点职责塞进单一阶段标签。"
            ),
        },
        "by_index": by_index,
        "decision_read": (
            "跨指数比较候选标签：只要候选只是更平滑但转折捕获没有改善，就不能进入训练或交易。"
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


def _build_multi_index_transition_axis_review(by_symbol_report: JsonDict) -> JsonDict:
    rows: JsonRows = []
    component_counts: dict[str, int] = {}
    policy_totals: dict[str, JsonDict] = {}
    false_positive_profile_rows: JsonRows = []
    low_vol_boundary_rows: JsonRows = []
    transition_rates: list[float] = []
    capture_rates: list[float] = []
    false_positive_rates: list[float] = []
    low_conf_overlap_rates: list[float] = []
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = _dict_or_empty(payload.get("market_state_axis_review"))
        axes = _dict_or_empty(state_axis.get("state_axes"))
        transition = _dict_or_empty(axes.get("transition_axis"))
        if not transition:
            continue
        turning = _dict_or_empty(transition.get("turning_points"))
        low_conf = _dict_or_empty(transition.get("low_confidence_overlap"))
        denoise_review = _dict_or_empty(transition.get("denoise_policy_review"))
        fp_profile = _dict_or_empty(denoise_review.get("false_positive_profile"))
        if fp_profile:
            false_positive_profile_rows.append(
                {
                    "index_symbol": str(symbol),
                    **fp_profile,
                }
            )
        low_vol_boundary = _dict_or_empty(denoise_review.get("low_volatility_low_confidence_boundary_review"))
        if low_vol_boundary:
            low_vol_boundary_rows.append(
                {
                    "index_symbol": str(symbol),
                    **low_vol_boundary,
                }
            )
        for key, count in _dict_or_empty(transition.get("component_counts")).items():
            component_counts[str(key)] = int(component_counts.get(str(key), 0) + _json_int(count))
        for policy in _list_or_empty(denoise_review.get("policies")):
            if not isinstance(policy, dict):
                continue
            policy_id = str(policy.get("policy_id") or "")
            if not policy_id:
                continue
            bucket = policy_totals.setdefault(
                policy_id,
                {
                    "index_count": 0,
                    "transition_risk_rates": [],
                    "turn_capture_rates": [],
                    "turn_false_positive_rates": [],
                    "missed_counts": [],
                    "false_positive_counts": [],
                    "predicted_counts": [],
                },
            )
            bucket["index_count"] = _json_int(bucket.get("index_count")) + 1
            for metric_key, bucket_key in (
                ("transition_risk_rate", "transition_risk_rates"),
                ("turn_capture_rate", "turn_capture_rates"),
                ("turn_false_positive_rate", "turn_false_positive_rates"),
            ):
                parsed = _safe_float(policy.get(metric_key))
                if parsed is not None:
                    _float_list_bucket(bucket, bucket_key).append(float(parsed))
            for metric_key, bucket_key in (
                ("missed_count", "missed_counts"),
                ("false_positive_count", "false_positive_counts"),
                ("predicted_count", "predicted_counts"),
            ):
                _int_list_bucket(bucket, bucket_key).append(_json_int(policy.get(metric_key)))
        transition_rate = _safe_float(transition.get("transition_risk_rate"))
        if transition_rate is not None:
            transition_rates.append(float(transition_rate))
        capture_rate = _safe_float(turning.get("capture_rate"))
        if capture_rate is not None:
            capture_rates.append(float(capture_rate))
        false_positive_rate = _safe_float(turning.get("false_positive_rate"))
        if false_positive_rate is not None:
            false_positive_rates.append(float(false_positive_rate))
        low_conf_overlap_rate = _safe_float(low_conf.get("low_confidence_rate_within_transition"))
        if low_conf_overlap_rate is not None:
            low_conf_overlap_rates.append(float(low_conf_overlap_rate))
        rows.append(
            {
                "index_symbol": str(symbol),
                "transition_risk_rate": transition.get("transition_risk_rate"),
                "turn_capture_rate": turning.get("capture_rate"),
                "turn_false_positive_rate": turning.get("false_positive_rate"),
                "component_counts": transition.get("component_counts"),
                "latest": transition.get("latest"),
                "low_confidence_overlap": transition.get("low_confidence_overlap"),
                "future_risk_probe": transition.get("future_risk_probe"),
                "denoise_policy_review": denoise_review,
            }
        )
    policy_rows: JsonRows = []
    for policy_id, bucket in policy_totals.items():
        policy_rows.append(
            {
                "policy_id": policy_id,
                "index_count": _json_int(bucket.get("index_count")),
                "transition_risk_rate_mean": (
                    float(np.mean(_float_list_bucket(bucket, "transition_risk_rates")))
                    if _float_list_bucket(bucket, "transition_risk_rates")
                    else None
                ),
                "turn_capture_rate_mean": (
                    float(np.mean(_float_list_bucket(bucket, "turn_capture_rates")))
                    if _float_list_bucket(bucket, "turn_capture_rates")
                    else None
                ),
                "turn_false_positive_rate_mean": (
                    float(np.mean(_float_list_bucket(bucket, "turn_false_positive_rates")))
                    if _float_list_bucket(bucket, "turn_false_positive_rates")
                    else None
                ),
                "missed_count_total": int(sum(_int_list_bucket(bucket, "missed_counts"))),
                "false_positive_count_total": int(sum(_int_list_bucket(bucket, "false_positive_counts"))),
                "predicted_count_total": int(sum(_int_list_bucket(bucket, "predicted_counts"))),
            }
        )
    raw_policy = next((row for row in policy_rows if row.get("policy_id") == "raw_or_v1"), {})
    eligible_policy_rows = [
        row for row in policy_rows if (_safe_float(row.get("turn_capture_rate_mean")) or 0.0) >= 0.8
    ]
    recommended_policy = min(
        eligible_policy_rows or policy_rows,
        key=lambda row: (
            _safe_float(row.get("turn_false_positive_rate_mean"))
            if _safe_float(row.get("turn_false_positive_rate_mean")) is not None
            else 1.0,
            -(_safe_float(row.get("turn_capture_rate_mean")) or 0.0),
        ),
    ) if policy_rows else {}
    raw_false_positive = _safe_float(raw_policy.get("turn_false_positive_rate_mean"))
    recommended_false_positive = _safe_float(recommended_policy.get("turn_false_positive_rate_mean"))

    def _build_multi_confirmation_condition_read(
        *,
        rows: JsonRows,
        raw_row: JsonDict,
        recommended_row: JsonDict,
        false_positive_profile: JsonDict,
        low_vol_boundary_review: JsonDict,
    ) -> JsonDict:
        if not rows:
            return {
                "status": "no_policy_data",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "read_version": "transition_confirmation_condition_multi_index_read_v1",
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
        recommended_capture = _safe_float(recommended_row.get("turn_capture_rate_mean"))
        recommended_fp = _safe_float(recommended_row.get("turn_false_positive_rate_mean"))
        raw_fp = _safe_float(raw_row.get("turn_false_positive_rate_mean"))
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
        no_strong_rate = _safe_float(false_positive_profile.get("no_strong_component_rate_mean"))
        ma_gap_only_rate = _safe_float(false_positive_profile.get("ma_gap_only_rate_mean"))
        rsi_only_rate = _safe_float(false_positive_profile.get("rsi_shock_only_rate_mean"))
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
                    "no_strong_component_rate_mean": no_strong_rate,
                    "ma_gap_only_rate_mean": ma_gap_only_rate,
                    "rsi_shock_only_rate_mean": rsi_only_rate,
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
            "read_version": "transition_confirmation_condition_multi_index_read_v1",
            "business_question": "跨指数复核：减少无效变盘报警时，是否还能保留 1-3 天提前发现转折的能力。",
            "early_warning_policy_id": raw_row.get("policy_id") or "raw_or_v1",
            "recommended_confirmation_policy_id": recommended_row.get("policy_id"),
            "strict_confirmation_policy_id": strict_row.get("policy_id"),
            "policy_candidate_rows": [
                {
                    "policy_id": row.get("policy_id"),
                    "index_count": row.get("index_count"),
                    "transition_risk_rate_mean": row.get("transition_risk_rate_mean"),
                    "turn_capture_rate_mean": row.get("turn_capture_rate_mean"),
                    "turn_false_positive_rate_mean": row.get("turn_false_positive_rate_mean"),
                    "missed_count_total": row.get("missed_count_total"),
                    "false_positive_count_total": row.get("false_positive_count_total"),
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

    def _sum_nested_counts(key: str) -> dict[str, int]:
        totals: dict[str, int] = {}
        for row in false_positive_profile_rows:
            values = _dict_or_empty(row.get(key))
            for item_key, item_value in values.items():
                totals[str(item_key)] = int(totals.get(str(item_key), 0) + _json_int(item_value))
        return dict(sorted(totals.items(), key=lambda item: (-int(item[1]), item[0])))

    def _mean_profile_rate(key: str) -> float | None:
        values = [_safe_float(row.get(key)) for row in false_positive_profile_rows]
        clean_values = [float(value) for value in values if value is not None]
        return float(np.mean(clean_values)) if clean_values else None

    false_positive_profile = {
        "status": "candidate_observing" if false_positive_profile_rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "profile_version": "transition_axis_false_positive_profile_multi_index_v1",
        "profile_policy_id": recommended_policy.get("policy_id"),
        "profile_false_positive_definition": "predicted_transition_outside_actual_turn_tolerance_window",
        "index_count": int(len(false_positive_profile_rows)),
        "evaluation_false_positive_count_total": int(
            sum(_json_int(row.get("evaluation_false_positive_count")) for row in false_positive_profile_rows)
        ),
        "outside_turn_window_false_positive_count_total": int(
            sum(
                _json_int(row.get("outside_turn_window_false_positive_count") or row.get("false_positive_count"))
                for row in false_positive_profile_rows
            )
        ),
        "false_positive_count_total": int(
            sum(_json_int(row.get("false_positive_count")) for row in false_positive_profile_rows)
        ),
        "false_positive_rate_within_policy_mean": _mean_profile_rate("false_positive_rate_within_policy"),
        "top_component_combinations": _sum_nested_counts("top_component_combinations"),
        "component_counts": _sum_nested_counts("component_counts"),
        "probability_top1_label_distribution": _sum_nested_counts("probability_top1_label_distribution"),
        "semantic_proxy_environment_distribution": _sum_nested_counts("semantic_proxy_environment_distribution"),
        "market_volatility_state_distribution": _sum_nested_counts("market_volatility_state_distribution"),
        "low_confidence_rate_mean": _mean_profile_rate("low_confidence_rate"),
        "ma_gap_only_rate_mean": _mean_profile_rate("ma_gap_only_rate"),
        "rsi_shock_only_rate_mean": _mean_profile_rate("rsi_shock_only_rate"),
        "no_strong_component_rate_mean": _mean_profile_rate("no_strong_component_rate"),
        "by_index": [
            {
                "index_symbol": row.get("index_symbol"),
                "profile_policy_id": row.get("profile_policy_id"),
                "evaluation_false_positive_count": row.get("evaluation_false_positive_count"),
                "outside_turn_window_false_positive_count": row.get("outside_turn_window_false_positive_count"),
                "false_positive_count": row.get("false_positive_count"),
                "false_positive_rate_within_policy": row.get("false_positive_rate_within_policy"),
                "dominant_component_combination": row.get("dominant_component_combination"),
                "low_confidence_rate": row.get("low_confidence_rate"),
                "ma_gap_only_rate": row.get("ma_gap_only_rate"),
                "rsi_shock_only_rate": row.get("rsi_shock_only_rate"),
                "no_strong_component_rate": row.get("no_strong_component_rate"),
            }
            for row in false_positive_profile_rows
        ],
        "ai_read": (
            "跨指数误报画像用于找推荐只读策略的共同误报来源；"
            "它只指导下一轮降噪研究，不改变正式 MarketEnv 或交易行为。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }

    def _sum_boundary_key(key: str) -> int:
        return int(sum(_json_int(row.get(key)) for row in low_vol_boundary_rows))

    boundary_sample_total = _sum_boundary_key("sample_count")
    low_confidence_total = _sum_boundary_key("low_confidence_count")
    medium_volatility_total = _sum_boundary_key("medium_volatility_count")
    semantic_mismatch_total = _sum_boundary_key("semantic_mismatch_count")
    low_vol_boundary_total = _sum_boundary_key("low_volatility_low_confidence_medium_count")
    boundary_share = (
        float(low_vol_boundary_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    low_confidence_share = (
        float(low_confidence_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    medium_volatility_share = (
        float(medium_volatility_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    semantic_mismatch_share = (
        float(semantic_mismatch_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    boundary_component_totals: dict[str, int] = {}
    boundary_combo_totals: dict[str, int] = {}
    boundary_proxy_totals: dict[str, int] = {}
    boundary_probability_top1_totals: dict[str, int] = {}
    for row in low_vol_boundary_rows:
        for source_key, target_totals in (
            ("component_counts_within_boundary", boundary_component_totals),
            ("component_combination_distribution_within_boundary", boundary_combo_totals),
            ("semantic_proxy_distribution_within_boundary", boundary_proxy_totals),
            (
                "probability_top1_label_distribution_within_boundary",
                boundary_probability_top1_totals,
            ),
        ):
            values = _dict_or_empty(row.get(source_key))
            for item_key, item_value in values.items():
                target_totals[str(item_key)] = int(
                    target_totals.get(str(item_key), 0) + _json_int(item_value)
                )
    boundary_status = "boundary_candidate_observing" if low_vol_boundary_rows else "no_data"
    if boundary_share is not None and boundary_share >= 0.30:
        boundary_status = "boundary_likely_major_driver"
    elif boundary_share is not None and boundary_share >= 0.15:
        boundary_status = "boundary_material_driver"
    route_scores = {
        "confidence_stability_axis": float(low_confidence_share or 0.0),
        "volatility_axis": float(medium_volatility_share or 0.0),
        "trend_axis": float(semantic_mismatch_share or 0.0),
        "transition_axis": 1.0 - float(boundary_share or 0.0),
    }
    recommended_owner_axis = max(route_scores.items(), key=lambda item: (float(item[1]), item[0]))[0]
    if boundary_sample_total <= 0 or boundary_share is None or boundary_share < 0.15:
        recommended_owner_axis = "transition_axis"
    axis_routing_read = {
        "status": "routing_observed" if boundary_sample_total > 0 else "no_false_positive_samples",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "recommended_owner_axis": recommended_owner_axis,
        "candidate_axis_rows": [
            {
                "axis_id": "confidence_stability_axis",
                "evidence_value": low_confidence_share,
                "business_read": "低置信占比高时，误报更像模型看不清，不应当作确定变盘。",
            },
            {
                "axis_id": "volatility_axis",
                "evidence_value": medium_volatility_share,
                "business_read": "medium 波动集中时，误报更像波动边界不清，不应只提高转折阈值。",
            },
            {
                "axis_id": "trend_axis",
                "evidence_value": semantic_mismatch_share,
                "business_read": "语义错配集中时，误报可能来自趋势语义边界混淆。",
            },
            {
                "axis_id": "transition_axis",
                "evidence_value": 1.0 - float(boundary_share or 0.0),
                "business_read": "边界样本不集中时，才优先继续修转折确认条件。",
            },
        ],
        "recommended_no_write_action": (
            "route_to_confidence_probability_boundary_review"
            if recommended_owner_axis == "confidence_stability_axis"
            else "route_to_volatility_boundary_review"
            if recommended_owner_axis == "volatility_axis"
            else "route_to_trend_semantic_boundary_review"
            if recommended_owner_axis == "trend_axis"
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
    low_vol_boundary_review = {
        "status": boundary_status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "transition_axis_low_volatility_low_confidence_boundary_multi_index_review_v1",
        "source_policy_id": recommended_policy.get("policy_id"),
        "false_positive_scope": "predicted_transition_outside_actual_turn_tolerance_window",
        "index_count": int(len(low_vol_boundary_rows)),
        "sample_count_total": boundary_sample_total,
        "low_volatility_count_total": _sum_boundary_key("low_volatility_count"),
        "low_confidence_count_total": low_confidence_total,
        "medium_volatility_count_total": medium_volatility_total,
        "semantic_mismatch_count_total": semantic_mismatch_total,
        "low_volatility_low_confidence_medium_count_total": low_vol_boundary_total,
        "low_volatility_low_confidence_medium_share": boundary_share,
        "semantic_proxy_distribution_within_boundary": dict(
            sorted(boundary_proxy_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "probability_top1_label_distribution_within_boundary": dict(
            sorted(
                boundary_probability_top1_totals.items(),
                key=lambda item: (-int(item[1]), item[0]),
            )
        ),
        "component_counts_within_boundary": dict(
            sorted(boundary_component_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "component_combination_distribution_within_boundary": dict(
            sorted(boundary_combo_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "axis_routing_read": axis_routing_read,
        "by_index": [
            {
                "index_symbol": row.get("index_symbol"),
                "status": row.get("status"),
                "sample_count": row.get("sample_count"),
                "low_volatility_low_confidence_medium_count": row.get(
                    "low_volatility_low_confidence_medium_count"
                ),
                "low_volatility_low_confidence_medium_share": row.get(
                    "low_volatility_low_confidence_medium_share"
                ),
                "recommended_next_step": row.get("recommended_next_step"),
            }
            for row in low_vol_boundary_rows
        ],
        "recommended_next_step": (
            "return_to_low_volatility_boundary_and_confidence_calibration"
            if boundary_share is not None and boundary_share >= 0.15
            else "keep_transition_axis_readonly_radar"
        ),
        "ai_read": (
            "跨指数复核低波+低置信+medium 波动是否解释 transition 误报；"
            "若占比达到材料级别，应回到标签边界/置信度治理，而不是继续堆 transition 阈值。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    confirmation_condition_read = _build_multi_confirmation_condition_read(
        rows=policy_rows,
        raw_row=raw_policy,
        recommended_row=recommended_policy,
        false_positive_profile=false_positive_profile,
        low_vol_boundary_review=low_vol_boundary_review,
    )
    return {
        "status": "candidate_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "transition_axis_weak_label_readonly",
        "axis_version": "transition_axis_weak_label_v1",
        "index_count": int(len(rows)),
        "transition_risk_rate_mean": float(np.mean(transition_rates)) if transition_rates else None,
        "turn_capture_rate_mean": float(np.mean(capture_rates)) if capture_rates else None,
        "turn_false_positive_rate_mean": (
            float(np.mean(false_positive_rates)) if false_positive_rates else None
        ),
        "low_confidence_rate_within_transition_mean": (
            float(np.mean(low_conf_overlap_rates)) if low_conf_overlap_rates else None
        ),
        "component_counts": dict(sorted(component_counts.items(), key=lambda item: (-int(item[1]), item[0]))),
        "denoise_policy_review": {
            "status": "candidate_observing" if policy_rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "transition_axis_denoise_policy_multi_index_review_v1",
            "recommended_readonly_policy": recommended_policy.get("policy_id"),
            "raw_policy_id": "raw_or_v1",
            "policies": sorted(
                policy_rows,
                key=lambda row: (
                    _safe_float(row.get("turn_false_positive_rate_mean"))
                    if _safe_float(row.get("turn_false_positive_rate_mean")) is not None
                    else 1.0,
                    -(_safe_float(row.get("turn_capture_rate_mean")) or 0.0),
                ),
            ),
            "false_positive_rate_delta_vs_raw": (
                float(recommended_false_positive - raw_false_positive)
                if recommended_false_positive is not None and raw_false_positive is not None
                else None
            ),
            "false_positive_profile": false_positive_profile,
            "low_volatility_low_confidence_boundary_review": low_vol_boundary_review,
            "transition_confirmation_condition_read": confirmation_condition_read,
            "decision_read": "只读策略对照；推荐策略只代表下一步降噪观察口径，不代表正式接线。",
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "by_index": rows,
        "decision_read": (
            "该轴只评估变盘风险是否被单独识别；若误报率过高，只能继续只读调试，不能接交易或 RL。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_trend_axis_top_mismatch_window_sample_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: JsonDict,
) -> JsonDict:
    trend_review = _dict_or_empty(report.get("trend_axis_semantic_mismatch_window_review"))
    focus_rows = _list_or_empty(trend_review.get("window_focus_rows"))
    target_pairs = {
        ("trend_down", "high_volatility"),
        ("low_volatility", "neutral"),
    }
    focus_pair_rows: JsonRows = []
    sample_rows: JsonRows = []
    for focus in focus_rows[:8]:
        if not isinstance(focus, dict):
            continue
        symbol = str(focus.get("index_symbol") or "")
        lookback = int(focus.get("lookback_trade_days") or 0)
        frame = frames_by_symbol.get(symbol)
        if frame is None or frame.empty or lookback <= 0:
            continue
        window = frame.iloc[max(0, len(frame) - lookback) :].copy()
        if window.empty:
            continue
        predicted = (
            window["probability_top1_label"].map(_normalize_env_label)
            if "probability_top1_label" in window.columns
            else pd.Series("unknown", index=window.index, dtype=object)
        )
        proxy = window["semantic_proxy_environment"].map(_normalize_env_label)
        for predicted_label, proxy_label in sorted(target_pairs):
            pair_mask = predicted.eq(predicted_label) & proxy.eq(proxy_label)
            pair_frame = window.loc[pair_mask].copy()
            if pair_frame.empty:
                continue
            confidence_source = (
                pair_frame["market_env_confidence"]
                if "market_env_confidence" in pair_frame.columns
                else pd.Series(np.nan, index=pair_frame.index)
            )
            confidence = pd.to_numeric(confidence_source, errors="coerce")
            focus_pair_rows.append(
                {
                    "index_symbol": symbol,
                    "lookback_trade_days": lookback,
                    "probability_top1_label": predicted_label,
                    "legacy_label_readonly": predicted_label,
                    "predicted": predicted_label,
                    "proxy": proxy_label,
                    "sample_count": int(len(pair_frame)),
                    "market_env_confidence_mean": (
                        float(confidence.dropna().mean()) if not confidence.dropna().empty else None
                    ),
                    "market_volatility_state_distribution": (
                        _distribution(pair_frame["market_volatility_state"])
                        if "market_volatility_state" in pair_frame.columns
                        else {}
                    ),
                    "market_trend_direction_distribution": (
                        _distribution(pair_frame["market_trend_direction"])
                        if "market_trend_direction" in pair_frame.columns
                        else {}
                    ),
                    "drawdown_from_60d_high_mean": _mean_if_present(
                        pair_frame, "drawdown_from_60d_high"
                    ),
                    "rally_from_60d_low_mean": _mean_if_present(pair_frame, "rally_from_60d_low"),
                    "rsi_5d_change_mean": _mean_if_present(pair_frame, "rsi_5d_change"),
                }
            )
            for _, row in pair_frame.head(6).iterrows():
                sample_rows.append(
                    {
                        "index_symbol": symbol,
                        "lookback_trade_days": lookback,
                        "trade_date": str(pd.Timestamp(row["trade_date"]).date()),
                        "probability_top1_label": _normalize_env_label(
                            row.get("probability_top1_label")
                        ),
                        "semantic_proxy_environment": _normalize_env_label(
                            row.get("semantic_proxy_environment")
                        ),
                        "market_trend_direction": str(row.get("market_trend_direction") or ""),
                        "market_volatility_state": str(row.get("market_volatility_state") or ""),
                        "market_env_confidence": _safe_float(row.get("market_env_confidence")),
                        "market_trend_strength": _safe_float(row.get("market_trend_strength")),
                        "drawdown_from_60d_high": _safe_float(row.get("drawdown_from_60d_high")),
                        "rally_from_60d_low": _safe_float(row.get("rally_from_60d_low")),
                        "rsi_5d_change": _safe_float(row.get("rsi_5d_change")),
                    }
                )
    status = "candidate_observing" if focus_pair_rows else "no_target_pair_samples"
    return {
        "review_version": "trend_axis_top_mismatch_window_sample_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": trend_review.get("review_version"),
        "business_question": "最高趋势错配窗口里的目标错配日到底长什么样。",
        "target_pairs": [
            {"predicted": predicted, "proxy": proxy}
            for predicted, proxy in sorted(target_pairs)
        ],
        "focus_pair_rows": focus_pair_rows[:12],
        "sample_rows": sample_rows[:24],
        "recommended_next_step": (
            "若 target pair 样本普遍低置信且 volatility_state 多为 medium，优先修标签语义边界；"
            "若 K 线代理明显偏离业务直觉，先复核 semantic_proxy 规则。"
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


def _build_market_env_four_axis_boundary_candidate_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: JsonDict,
    config: ValidationConfig,
    sector_env_validation: JsonDict | None = None,
    sector_env_validation_source_path: str | None = None,
) -> JsonDict:
    focus = _dict_or_empty(report.get("market_env_four_axis_repair_focus_review"))
    flatness = _dict_or_empty(report.get("confidence_probability_flatness_calibration_review"))
    boundary_map = _list_or_empty(focus.get("boundary_pair_to_axis_map"))
    target_pairs = {
        _normalize_boundary_pair_text(row.get("pair"))
        for row in boundary_map
        if isinstance(row, dict) and str(row.get("pair") or "")
    }
    if not target_pairs:
        target_pairs = {
            "low_volatility->trend_down",
            "low_volatility->neutral",
            "trend_down->low_volatility",
        }
    all_rows: JsonRows = []
    by_index: JsonRows = []
    for symbol, frame in frames_by_symbol.items():
        actual_turn_dates = _detect_actual_turn_dates(frame, config)
        turn_overlap = _build_turn_overlap_mask(
            frame,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        rows = [
            row
            for row in _probability_boundary_rows_for_frame(
                frame,
                index_symbol=str(symbol),
                low_confidence_threshold=float(config.low_confidence_threshold),
                turn_overlap_mask=turn_overlap,
            )
            if _normalize_boundary_pair_text(row.get("boundary_pair")) in target_pairs
        ]
        all_rows.extend(rows)
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "candidate_observing" if rows else "no_target_boundary_rows",
                "actual_turn_count": int(len(actual_turn_dates)),
                "four_axis_profile": _four_axis_boundary_candidate_profile(rows),
            }
        )
    boundary_candidate_rows: JsonRows = []
    for pair in sorted(target_pairs):
        pair_rows = [
            row
            for row in all_rows
            if _normalize_boundary_pair_text(row.get("boundary_pair")) == pair
        ]
        mapped: object = next(
            (
                row.get("mapped_axis_ids")
                for row in boundary_map
                if isinstance(row, dict)
                and _normalize_boundary_pair_text(row.get("pair")) == pair
            ),
            [],
        )
        mapped_axis_ids = [str(axis) for axis in mapped] if isinstance(mapped, list) else []
        boundary_candidate_rows.append(
            {
                "boundary_pair": pair,
                "mapped_axis_ids": mapped_axis_ids,
                "four_axis_profile": _four_axis_boundary_candidate_profile(pair_rows),
                "candidate_action": "four_axis_readonly_boundary_sample",
            }
        )
    profile = _four_axis_boundary_candidate_profile(all_rows)
    required_axes = {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    }
    mapped_axes = {
        str(axis)
        for row in boundary_candidate_rows
        for axis in _list_or_empty(row.get("mapped_axis_ids"))
    }
    required_axes_represented = required_axes <= mapped_axes
    minimal_rule_draft = _build_minimal_four_axis_candidate_rule_draft(
        rows=all_rows,
        required_axes_represented=required_axes_represented,
    )
    shadow_replay = _build_minimal_four_axis_candidate_shadow_replay_review(
        rows=all_rows,
        rule_draft=minimal_rule_draft,
    )
    medium_design_review = (
        _build_medium_volatility_semantic_mismatch_low_confidence_boundary_design_review(
            rows=all_rows,
            market_breadth_confirmation=_dict_or_empty(report.get("market_breadth_confirmation")),
            market_sector_state_framework_review=_dict_or_empty(report.get("market_sector_state_framework_review")),
            sector_env_validation=sector_env_validation,
            sector_env_validation_source_path=sector_env_validation_source_path,
        )
    )
    boundary_exclusion_or_split_review = _build_boundary_exclusion_or_split_review(
        rows=all_rows,
        rule_draft=minimal_rule_draft,
        shadow_replay=shadow_replay,
        medium_design_review=medium_design_review,
        flatness_review=flatness,
        report_summary=_dict_or_empty(report.get("summary")),
    )
    status = "candidate_observing" if all_rows else "no_target_boundary_rows"
    return {
        "review_version": "market_env_four_axis_boundary_candidate_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "同一批 top 概率边界样本，是否同时暴露趋势、波动、转折、置信稳定 4 个轴的可修复缺口。",
        "source_reviews": {
            "market_env_four_axis_repair_focus_review": focus.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
        },
        "candidate_scope": {
            "target_boundary_pairs": sorted(target_pairs),
            "sample_count_total": int(len(all_rows)),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "boundary_candidate_rows": boundary_candidate_rows,
        "by_index": by_index,
        "four_axis_acceptance_read": {
            "required_axis_ids": sorted(required_axes),
            "mapped_axis_ids": sorted(mapped_axes),
            "all_required_axes_represented": required_axes_represented,
            "overall_profile": profile,
            "formal_ready": False,
        },
        "minimal_four_axis_candidate_rule_draft": minimal_rule_draft,
        "minimal_four_axis_candidate_shadow_replay_review": shadow_replay,
        "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": medium_design_review,
        "boundary_exclusion_or_split_review": boundary_exclusion_or_split_review,
        "recommended_next_step": (
            "下一轮只能基于 shadow replay 指标做停止判断或更小范围候选设计评审；不得继续扩写单一 low_volatility 子桶。"
            if all_rows
            else "未发现 top 边界候选样本；先复核概率向量和四轴聚焦读板。"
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
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _boundary_fact_profile(rows: JsonRows) -> JsonDict:
    if not rows:
        return {
            "sample_count": 0,
            "low_confidence_rate": None,
            "semantic_mismatch_rate": None,
            "prediction_source_distribution": {},
            "probability_top1_label_distribution": {},
            "semantic_proxy_distribution": {},
            "market_volatility_state_distribution": {},
            "market_trend_direction_distribution": {},
            "short_run_context_rate": None,
        }
    frame = pd.DataFrame(rows)

    return {
        "sample_count": int(len(frame)),
        "low_confidence_rate": float(frame["low_confidence"].astype(bool).mean())
        if "low_confidence" in frame.columns
        else None,
        "semantic_mismatch_rate": float(frame["semantic_mismatch"].astype(bool).mean())
        if "semantic_mismatch" in frame.columns
        else None,
        "top2_margin_mean": _frame_numeric_mean(frame, "top2_margin"),
        "market_env_confidence_mean": _frame_numeric_mean(frame, "market_env_confidence"),
        "market_trend_strength_mean": _frame_numeric_mean(frame, "market_trend_strength"),
        "volatility_percentile_mean": _frame_numeric_mean(frame, "volatility_percentile"),
        "volatility_ratio_mean": _frame_numeric_mean(frame, "volatility_ratio"),
        "drawdown_from_60d_high_mean": _frame_numeric_mean(frame, "drawdown_from_60d_high"),
        "rally_from_60d_low_mean": _frame_numeric_mean(frame, "rally_from_60d_low"),
        "rsi_5d_change_mean": _frame_numeric_mean(frame, "rsi_5d_change"),
        "future_20d_return_validation_only_mean": _frame_numeric_mean(frame, "future_20d_return"),
        "future_20d_max_drawdown_validation_only_mean": _frame_numeric_mean(frame, "future_20d_max_drawdown"),
        "prediction_source_distribution": _distribution(frame["prediction_source"]),
        "probability_top1_label_distribution": (
            _distribution(frame["probability_top1_label"])
            if "probability_top1_label" in frame.columns
            else {}
        ),
        "semantic_proxy_distribution": _distribution(frame["semantic_proxy_environment"]),
        "market_volatility_state_distribution": _distribution(frame["market_volatility_state"]),
        "market_trend_direction_distribution": _distribution(frame["market_trend_direction"]),
        "short_run_context_rate": float(frame["short_run_context"].astype(bool).mean())
        if "short_run_context" in frame.columns
        else None,
    }


def _downtrend_boundary_shadow_candidate_id(boundary_family: str) -> str:
    if boundary_family == "low_volatility_vs_trend_down":
        return "downtrend_low_volatility_boundary_readonly"
    if boundary_family == "low_volatility_vs_neutral":
        return "rebound_or_calm_neutral_low_volatility_boundary_readonly"
    return "other_low_volatility_probability_boundary_readonly"


def _direction_axis_label_from_probability_row(row: pd.Series) -> str:
    direction_labels = ("trend_up", "trend_down", "neutral")
    values = {
        "trend_up": _safe_float(row.get("market_env_prob_trend_up")),
        "trend_down": _safe_float(row.get("market_env_prob_trend_down")),
        "neutral": _safe_float(row.get("market_env_prob_neutral")),
    }
    finite_values = {label: value for label, value in values.items() if value is not None}
    if finite_values and float(sum(finite_values.values())) > 0.0:
        return str(max(finite_values.items(), key=lambda item: (float(item[1]), str(item[0])))[0])

    axis_state = str(row.get("market_env_axis_combined_state") or "").strip()
    axis_direction = axis_state.split("+", 1)[0] if "+" in axis_state else axis_state
    if axis_direction in direction_labels:
        return axis_direction

    distribution = _parse_probability_distribution(row.get("market_env_probability_distribution_json"))
    if distribution is None:
        distribution = _parse_probability_distribution(row.get("probability_distribution"))
    if not distribution:
        return "unknown"
    normalized: dict[str, float] = {label: 0.0 for label in direction_labels}
    for label, probability in distribution.items():
        normalized_label = _normalize_env_label(label)
        if normalized_label in normalized:
            normalized[normalized_label] = float(normalized.get(normalized_label, 0.0) + float(probability))
    if float(sum(normalized.values())) <= 0.0:
        return "unknown"
    return str(max(normalized.items(), key=lambda item: (float(item[1]), str(item[0])))[0])


def _build_direction_axis_kline_proxy(frame: pd.DataFrame, config: ValidationConfig) -> pd.Series:
    if "close" not in frame.columns:
        return pd.Series(["unknown"] * len(frame), index=frame.index, dtype="object")
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma_short = close.rolling(config.trend_short_ma, min_periods=config.trend_short_ma).mean()
    ma_mid = close.rolling(config.trend_mid_ma, min_periods=config.trend_mid_ma).mean()
    ma_long = close.rolling(config.trend_long_ma, min_periods=config.trend_long_ma).mean()
    ma_mid_slope = ma_mid - ma_mid.shift(config.trend_slope_days)
    ret_short = close.pct_change(config.trend_short_ma, fill_method=None)
    distance_to_ma_short = close / ma_short - 1.0

    labels: list[str] = []
    for idx in range(len(frame)):
        close_value = _safe_float(close.iloc[idx])
        short_value = _safe_float(ma_short.iloc[idx])
        mid_value = _safe_float(ma_mid.iloc[idx])
        long_value = _safe_float(ma_long.iloc[idx])
        slope_value = _safe_float(ma_mid_slope.iloc[idx]) or 0.0
        ret_value = _safe_float(ret_short.iloc[idx]) or 0.0
        distance_value = _safe_float(distance_to_ma_short.iloc[idx]) or 0.0
        if close_value is not None and short_value is not None and mid_value is not None and long_value is not None:
            if short_value > mid_value > long_value and close_value >= short_value and slope_value > 0.0:
                labels.append("trend_up")
                continue
            if short_value < mid_value < long_value and close_value <= short_value and slope_value < 0.0:
                labels.append("trend_down")
                continue
        if abs(distance_value) <= 0.03 and abs(ret_value) <= float(config.calm_return_abs_cap):
            labels.append("neutral")
            continue
        labels.append("neutral")
    return pd.Series(labels, index=frame.index, dtype="object")


def _direction_axis_future_match_series(
    labels: pd.Series,
    returns: pd.Series,
    *,
    neutral_abs_return: float,
) -> pd.Series:
    label_values = labels.astype(str)
    ret_values = pd.to_numeric(returns, errors="coerce")
    out = pd.Series(np.nan, index=labels.index, dtype="object")
    up_mask = label_values.eq("trend_up") & ret_values.notna()
    down_mask = label_values.eq("trend_down") & ret_values.notna()
    neutral_mask = label_values.eq("neutral") & ret_values.notna()
    out.loc[up_mask] = (ret_values.loc[up_mask] > float(neutral_abs_return)).astype(object)
    out.loc[down_mask] = (ret_values.loc[down_mask] < -float(neutral_abs_return)).astype(object)
    out.loc[neutral_mask] = (ret_values.loc[neutral_mask].abs() <= float(neutral_abs_return)).astype(object)
    return out


def _direction_axis_match_rate(values: pd.Series) -> float | None:
    numeric = pd.to_numeric(values, errors="coerce").dropna()
    return float(numeric.mean()) if not numeric.empty else None


def _summarize_direction_axis_read(
    frame: pd.DataFrame,
    *,
    label_column: str,
    proxy_column: str,
    config: ValidationConfig,
) -> JsonDict:
    if frame.empty or label_column not in frame.columns:
        return {
            "sample_count": 0,
            "label_distribution": {},
            "trailing_kline_direction_match_rate": None,
            "future_direction_match_rates_validation_only": {},
        }
    labels = frame[label_column].astype(str)
    proxy = frame[proxy_column].astype(str) if proxy_column in frame.columns else pd.Series("", index=frame.index)
    known_mask = labels.isin(["trend_up", "trend_down", "neutral"])
    work = frame.loc[known_mask].copy()
    labels = labels.loc[known_mask]
    proxy = proxy.loc[known_mask]
    future_rates: dict[str, float | None] = {}
    future_thresholds = {5: 0.005, 10: 0.01, 20: 0.02}
    for horizon in config.future_horizons:
        column = f"future_{int(horizon)}d_return"
        if column not in work.columns:
            future_rates[f"future_{int(horizon)}d_direction_match_rate"] = None
            continue
        match = _direction_axis_future_match_series(
            labels,
            work[column],
            neutral_abs_return=float(future_thresholds.get(int(horizon), min(0.03, 0.001 * int(horizon)))),
        )
        future_rates[f"future_{int(horizon)}d_direction_match_rate"] = _direction_axis_match_rate(match)

    rows_by_label: JsonRows = []
    for label in ("trend_up", "trend_down", "neutral"):
        subset = work.loc[labels.eq(label)]
        if subset.empty:
            continue
        item: JsonDict = {
            "label": label,
            "sample_count": int(len(subset)),
            "trailing_kline_direction_match_rate": float(proxy.loc[subset.index].eq(label).mean()),
        }
        future_20_column = "future_20d_return"
        if future_20_column in subset.columns:
            match_20 = _direction_axis_future_match_series(
                pd.Series([label] * len(subset), index=subset.index),
                subset[future_20_column],
                neutral_abs_return=0.02,
            )
            item["future_20d_direction_match_rate_validation_only"] = _direction_axis_match_rate(match_20)
            future_20 = pd.to_numeric(subset[future_20_column], errors="coerce").dropna()
            item["future_20d_return_mean_validation_only"] = float(future_20.mean()) if not future_20.empty else None
        rows_by_label.append(item)

    return {
        "sample_count": int(len(work)),
        "label_distribution": _distribution(labels),
        "trailing_kline_direction_match_rate": float(labels.eq(proxy).mean()) if len(work) else None,
        "future_direction_match_rates_validation_only": future_rates,
        "by_label": rows_by_label,
    }


def _build_direction_axis_shadow_candidate_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: JsonDict,
    config: ValidationConfig,
) -> JsonDict:
    rows: list[pd.DataFrame] = []
    by_index: JsonRows = []
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        work = frame.copy()
        source = (
            work["market_env_prediction_source"].astype(str)
            if "market_env_prediction_source" in work.columns
            else pd.Series([""] * len(work), index=work.index, dtype="object")
        )
        if source.ne("").any():
            work = work.loc[source.eq("model_predict_proba")].copy()
        if work.empty:
            continue
        work["formal_direction_axis_label"] = work.apply(_direction_axis_label_from_probability_row, axis=1)
        work["kline_direction_axis_shadow_label"] = _build_direction_axis_kline_proxy(work, config)
        work["index_symbol"] = str(symbol)
        for horizon in config.future_horizons:
            column = f"future_{int(horizon)}d_return"
            if column not in work.columns:
                continue
            threshold = {5: 0.005, 10: 0.01, 20: 0.02}.get(
                int(horizon),
                min(0.03, 0.001 * int(horizon)),
            )
            work[f"formal_future_{int(horizon)}d_direction_match_validation_only"] = (
                _direction_axis_future_match_series(
                    work["formal_direction_axis_label"],
                    work[column],
                    neutral_abs_return=float(threshold),
                )
            )
            work[f"candidate_future_{int(horizon)}d_direction_match_validation_only"] = (
                _direction_axis_future_match_series(
                    work["kline_direction_axis_shadow_label"],
                    work[column],
                    neutral_abs_return=float(threshold),
                )
            )
        rows.append(work)
        formal = _summarize_direction_axis_read(
            work,
            label_column="formal_direction_axis_label",
            proxy_column="kline_direction_axis_shadow_label",
            config=config,
        )
        candidate = _summarize_direction_axis_read(
            work,
            label_column="kline_direction_axis_shadow_label",
            proxy_column="kline_direction_axis_shadow_label",
            config=config,
        )
        by_index.append(
            {
                "index_symbol": str(symbol),
                "sample_count": int(len(work)),
                "formal_direction_read": formal,
                "shadow_candidate_read": candidate,
                "formal_vs_candidate_agreement_rate": (
                    formal.get("trailing_kline_direction_match_rate")
                ),
            }
        )

    if not rows:
        return {
            "review_version": "direction_axis_shadow_candidate_review_v1",
            "status": "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": 0,
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "model_training_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    merged = pd.concat(rows, ignore_index=True)
    formal_overall = _summarize_direction_axis_read(
        merged,
        label_column="formal_direction_axis_label",
        proxy_column="kline_direction_axis_shadow_label",
        config=config,
    )
    candidate_overall = _summarize_direction_axis_read(
        merged,
        label_column="kline_direction_axis_shadow_label",
        proxy_column="kline_direction_axis_shadow_label",
        config=config,
    )
    formal_future_rates = _dict_or_empty(formal_overall.get("future_direction_match_rates_validation_only"))
    candidate_future_rates = _dict_or_empty(candidate_overall.get("future_direction_match_rates_validation_only"))
    formal_future_20 = formal_future_rates.get("future_20d_direction_match_rate")
    candidate_future_20 = candidate_future_rates.get("future_20d_direction_match_rate")
    candidate_future_20_value = _safe_float(candidate_future_20)
    formal_future_20_value = _safe_float(formal_future_20)
    future_20_delta = (
        float(candidate_future_20_value - formal_future_20_value)
        if candidate_future_20_value is not None and formal_future_20_value is not None
        else None
    )
    candidate_state_alignment = _safe_float(candidate_overall.get("trailing_kline_direction_match_rate"))
    formal_state_alignment = _safe_float(formal_overall.get("trailing_kline_direction_match_rate"))
    recommended_next_step = (
        "候选方向读法只提高当前状态解释，不提高未来方向验证；先设计 shadow-only 训练/标签对照，不得接正式消费者。"
    )
    status = "candidate_observing"
    if (
        future_20_delta is not None
        and future_20_delta > 0.05
        and formal_state_alignment is not None
        and candidate_state_alignment is not None
        and candidate_state_alignment > formal_state_alignment
    ):
        status = "candidate_promising_for_shadow_experiment"
        recommended_next_step = (
            "可进入 shadow-only 训练/标签对照设计；仍不得改正式模型、active pointer、RL、交易或 Team Gate。"
        )

    return {
        "review_version": "direction_axis_shadow_candidate_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(merged)),
        "candidate_id": "direction_axis_kline_proxy_shadow_v1",
        "candidate_definition": {
            "label_source": "same_day_or_past_kline_direction_proxy",
            "uses_future_data_for_label": False,
            "rules": [
                "trend_up: MA20 > MA60 > MA120 且 close >= MA20 且 MA60 近20日斜率 > 0",
                "trend_down: MA20 < MA60 < MA120 且 close <= MA20 且 MA60 近20日斜率 < 0",
                "其他情况: neutral",
            ],
        },
        "baseline_formal_direction_read": formal_overall,
        "shadow_candidate_read": candidate_overall,
        "candidate_minus_formal": {
            "trailing_kline_direction_match_rate_delta": (
                float(candidate_state_alignment) - float(formal_state_alignment)
                if candidate_state_alignment is not None and formal_state_alignment is not None
                else None
            ),
            "future_20d_direction_match_rate_delta_validation_only": future_20_delta,
        },
        "by_index": by_index,
        "future_fields_usage": "validation_only_not_same_day_classification",
        "acceptance_before_any_training_change": {
            "minimum_sample_count": 400,
            "candidate_future_20d_match_delta_floor": 0.05,
            "must_improve_current_state_alignment": True,
            "requires_shadow_only_manifest": True,
        },
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "model_training_change",
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": _dict_or_empty(
                report.get("market_env_axis_accuracy_priority_review")
            ).get("review_version"),
            "trend_axis_semantic_mismatch_window_review": _dict_or_empty(
                report.get("trend_axis_semantic_mismatch_window_review")
            ).get("review_version"),
        },
    }


def _build_confidence_improvement_feasibility_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: JsonDict,
    config: ValidationConfig,
) -> JsonDict:
    rows: list[pd.DataFrame] = []
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        work = frame.copy()
        source = (
            work["market_env_prediction_source"].astype(str)
            if "market_env_prediction_source" in work.columns
            else pd.Series([""] * len(work), index=work.index, dtype="object")
        )
        if source.ne("").any():
            work = work.loc[source.eq("model_predict_proba")].copy()
        if work.empty:
            continue
        work["index_symbol"] = str(symbol)
        work["formal_direction_axis_label"] = work.apply(_direction_axis_label_from_probability_row, axis=1)
        work["kline_direction_axis_shadow_label"] = _build_direction_axis_kline_proxy(work, config)
        work["direction_axis_trailing_match"] = work["formal_direction_axis_label"].eq(
            work["kline_direction_axis_shadow_label"]
        )
        for column, fallback in (
            ("market_env_axis_combined_confidence", "market_env_confidence"),
            ("market_env_direction_confidence", "market_env_confidence"),
            ("market_env_direction_top2_margin", "market_env_axis_combined_margin"),
            ("market_env_volatility_confidence", "market_env_confidence"),
        ):
            if column not in work.columns and fallback in work.columns:
                work[column] = work[fallback]
            if column in work.columns:
                work[column] = pd.to_numeric(work[column], errors="coerce")
        for horizon in config.future_horizons:
            future_col = f"future_{int(horizon)}d_return"
            if future_col not in work.columns:
                continue
            threshold = {5: 0.005, 10: 0.01, 20: 0.02}.get(
                int(horizon),
                min(0.03, 0.001 * int(horizon)),
            )
            work[f"future_{int(horizon)}d_direction_match_validation_only"] = (
                _direction_axis_future_match_series(
                    work["formal_direction_axis_label"],
                    work[future_col],
                    neutral_abs_return=float(threshold),
                )
            )
        rows.append(work)

    if not rows:
        return {
            "review_version": "confidence_improvement_feasibility_review_v1",
            "status": "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "confidence_threshold_change",
                "model_training_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    merged = pd.concat(rows, ignore_index=True)
    sample_count = int(len(merged))

    def _metric_rate(frame: pd.DataFrame, column: str) -> float | None:
        if column not in frame.columns:
            return None
        return _direction_axis_match_rate(frame[column])

    def _bucket_rows(column: str, bins: list[float]) -> JsonRows:
        if column not in merged.columns:
            return []
        work = merged.copy()
        work["_bucket"] = pd.cut(work[column], bins=bins, right=False, include_lowest=True).astype(str)
        out: JsonRows = []
        for bucket, group in work.groupby("_bucket", dropna=False):
            if group.empty:
                continue
            out.append(
                {
                    "bucket": str(bucket),
                    "sample_count": int(len(group)),
                    "confidence_or_margin_mean": _mean_if_present(group, column),
                    "trailing_kline_direction_match_rate": _metric_rate(
                        group,
                        "direction_axis_trailing_match",
                    ),
                    "future_20d_direction_match_rate_validation_only": _metric_rate(
                        group,
                        "future_20d_direction_match_validation_only",
                    ),
                }
            )
        return out

    def _spearman(column: str, target: str) -> float | None:
        if column not in merged.columns or target not in merged.columns:
            return None
        aligned = merged[[column, target]].copy()
        aligned[target] = pd.to_numeric(aligned[target], errors="coerce")
        aligned = aligned.dropna()
        if len(aligned) <= 5:
            return None
        return float(aligned[column].corr(aligned[target], method="spearman"))

    combined = (
        pd.to_numeric(merged["market_env_axis_combined_confidence"], errors="coerce")
        if "market_env_axis_combined_confidence" in merged.columns
        else pd.Series(dtype=float)
    )
    direction_margin = (
        pd.to_numeric(merged["market_env_direction_top2_margin"], errors="coerce")
        if "market_env_direction_top2_margin" in merged.columns
        else pd.Series(dtype=float)
    )
    formal_future_20 = _metric_rate(merged, "future_20d_direction_match_validation_only")
    trailing_match = _metric_rate(merged, "direction_axis_trailing_match")
    gate_065_count = (
        int((combined.ge(0.65) & direction_margin.ge(0.10)).sum())
        if not combined.empty and not direction_margin.empty
        else 0
    )
    gate_050_count = (
        int((combined.ge(0.50) & direction_margin.ge(0.10)).sum())
        if not combined.empty and not direction_margin.empty
        else 0
    )
    quantiles = {
        str(q): float(combined.quantile(q))
        for q in (0.50, 0.90, 0.95, 0.99)
        if not combined.dropna().empty
    }
    future20_corr = _spearman("market_env_axis_combined_confidence", "future_20d_direction_match_validation_only")
    trailing_corr = _spearman("market_env_axis_combined_confidence", "direction_axis_trailing_match")
    direction_shadow = _dict_or_empty(report.get("direction_axis_shadow_candidate_review"))
    shadow_delta = _dict_or_empty(direction_shadow.get("candidate_minus_formal"))
    future20_delta = _safe_float(shadow_delta.get("future_20d_direction_match_rate_delta_validation_only"))
    can_walk_confidence_only = bool(
        gate_065_count > 0
        and future20_corr is not None
        and future20_corr > 0.10
        and formal_future_20 is not None
        and formal_future_20 >= 0.45
    )
    if can_walk_confidence_only:
        status = "confidence_only_path_has_evidence"
        verdict = "can_continue_confidence_calibration_after_no_write_backtest"
        recommended_next_step = "可继续做 no-write 置信校准候选，但仍不得直接提高正式阈值或放宽行为门禁。"
    else:
        status = "confidence_only_path_not_supported"
        verdict = "do_not_raise_confidence_without_label_or_model_repair"
        recommended_next_step = (
            "不要单独提高置信度；优先做方向轴 label_mapping/训练目标/shadow-only 子模型设计，"
            "置信度只作为修复后的校准层。"
        )

    return {
        "review_version": "confidence_improvement_feasibility_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "business_question": "只提高 MarketEnv 置信度这条路是否能走通，机会大不大。",
        "current_read": {
            "combined_confidence_quantiles": quantiles,
            "combined_confidence_mean": _mean_if_present(merged, "market_env_axis_combined_confidence"),
            "volatility_confidence_mean": _mean_if_present(merged, "market_env_volatility_confidence"),
            "direction_margin_mean": _mean_if_present(merged, "market_env_direction_top2_margin"),
            "trailing_kline_direction_match_rate": trailing_match,
            "future_20d_direction_match_rate_validation_only": formal_future_20,
            "gate_0_65_combined_conf_and_0_10_direction_margin_count": gate_065_count,
            "gate_0_50_combined_conf_and_0_10_direction_margin_count": gate_050_count,
        },
        "correlation_read": {
            "combined_confidence_vs_trailing_kline_direction_match_spearman": trailing_corr,
            "combined_confidence_vs_future_20d_direction_match_spearman_validation_only": future20_corr,
            "direction_margin_vs_future_20d_direction_match_spearman_validation_only": _spearman(
                "market_env_direction_top2_margin",
                "future_20d_direction_match_validation_only",
            ),
        },
        "bucket_review": {
            "combined_confidence": _bucket_rows(
                "market_env_axis_combined_confidence",
                [0.0, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 1.000001],
            ),
            "direction_margin": _bucket_rows(
                "market_env_direction_top2_margin",
                [0.0, 0.03, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20, 1.000001],
            ),
        },
        "route_assessment": [
            {
                "route": "score_calibration_only",
                "verdict": "low_opportunity",
                "reason": "当前高置信桶没有稳定对应更高未来方向匹配；校准只能让分数更诚实，不能凭空制造方向能力。",
            },
            {
                "route": "probability_sharpening_or_temperature_only",
                "verdict": "not_recommended",
                "reason": "如果只把概率分布变尖而不提升方向正确性，会绕过低置信门禁，放大错误交易解释。",
            },
            {
                "route": "label_or_model_repair_then_calibration",
                "verdict": "recommended",
                "reason": "先修方向轴语义或训练目标，再校准置信度；置信度应反映能力，不应替代能力。",
            },
        ],
        "direction_shadow_candidate_delta": {
            "future_20d_direction_match_rate_delta_validation_only": future20_delta,
            "meets_shadow_experiment_floor": bool(future20_delta is not None and future20_delta >= 0.05),
        },
        "verdict": verdict,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "confidence_threshold_change",
            "behavior_gate_relaxation",
            "model_training_change",
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _boundary_shadow_rows_to_frame(rows: JsonRows) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    for column in (
        "future_20d_return_validation_only",
        "future_20d_max_drawdown_validation_only",
        "top2_margin",
        "market_env_confidence",
    ):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    for column in ("low_confidence", "semantic_mismatch"):
        if column in frame.columns:
            frame[column] = frame[column].fillna(False).astype(bool)
    return frame


def _summarize_boundary_shadow_frame(
    *,
    frame: pd.DataFrame,
    window_id: str,
    window_type: str,
) -> JsonDict:
    if frame.empty:
        return {
            "window_id": str(window_id),
            "window_type": str(window_type),
            "sample_count": 0,
            "candidate_metrics": [],
        }
    rows: JsonRows = []
    for candidate_id, group in frame.groupby("shadow_candidate_id", dropna=False):
        ret_20_source = (
            group["future_20d_return_validation_only"]
            if "future_20d_return_validation_only" in group.columns
            else pd.Series(np.nan, index=group.index)
        )
        dd_20_source = (
            group["future_20d_max_drawdown_validation_only"]
            if "future_20d_max_drawdown_validation_only" in group.columns
            else pd.Series(np.nan, index=group.index)
        )
        ret_20 = pd.to_numeric(
            ret_20_source,
            errors="coerce",
        ).dropna()
        dd_20 = pd.to_numeric(
            dd_20_source,
            errors="coerce",
        ).dropna()
        rows.append(
            {
                "shadow_candidate_id": str(candidate_id),
                "sample_count": int(len(group)),
                "future_20d_return_mean": float(ret_20.mean()) if not ret_20.empty else None,
                "future_20d_return_median": float(ret_20.median()) if not ret_20.empty else None,
                "future_20d_negative_return_rate": (
                    float((ret_20 < 0).mean()) if not ret_20.empty else None
                ),
                "future_20d_max_drawdown_mean": float(dd_20.mean()) if not dd_20.empty else None,
                "future_20d_drawdown_worse_than_5pct_rate": (
                    float((dd_20 < -0.05).mean()) if not dd_20.empty else None
                ),
                "low_confidence_rate": (
                    float(group["low_confidence"].astype(bool).mean())
                    if "low_confidence" in group.columns and len(group)
                    else None
                ),
                "semantic_mismatch_rate": (
                    float(group["semantic_mismatch"].astype(bool).mean())
                    if "semantic_mismatch" in group.columns and len(group)
                    else None
                ),
                "market_trend_direction_distribution": (
                    _distribution(group["market_trend_direction"])
                    if "market_trend_direction" in group.columns
                    else {}
                ),
            }
        )
    return {
        "window_id": str(window_id),
        "window_type": str(window_type),
        "sample_count": int(len(frame)),
        "candidate_distribution": _distribution(frame["shadow_candidate_id"]),
        "candidate_metrics": sorted(
            rows,
            key=lambda row: _json_int(row.get("sample_count")),
            reverse=True,
        ),
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_default_validation_config",
    "_dict_or_empty",
    "_list_or_empty",
    "_json_int",
    "_dict_list_or_empty",
    "_float_list_bucket",
    "_int_list_bucket",
    "_mean_json_metric",
    "_current_run_length",
    "_latest_value",
    "_days_since_latest",
    "_build_symbol_report_for_boundary_candidate",
    "_four_axis_minimal_rule_matches",
    "_four_axis_boundary_candidate_profile",
    "_build_minimal_four_axis_candidate_rule_draft",
    "_build_minimal_four_axis_candidate_shadow_replay_review",
    "_build_boundary_exclusion_or_split_review",
    "_apply_downward_boundary_split_proxy",
    "_narrow_downward_boundary_split_rows",
    "_frame_numeric_mean",
    "write_market_env_boundary_candidate_pointer_artifact",
    "_build_market_state_axis_window_stability",
    "_build_market_state_axis_review",
    "_build_multi_index_divergence",
    "_build_multi_index_weak_supervision_label_review",
    "_build_multi_index_label_candidate_paired_review",
    "_build_multi_index_transition_axis_review",
    "_build_trend_axis_top_mismatch_window_sample_review",
    "_build_market_env_four_axis_boundary_candidate_review",
    "_boundary_fact_profile",
    "_downtrend_boundary_shadow_candidate_id",
    "_direction_axis_label_from_probability_row",
    "_build_direction_axis_kline_proxy",
    "_direction_axis_future_match_series",
    "_direction_axis_match_rate",
    "_summarize_direction_axis_read",
    "_build_direction_axis_shadow_candidate_review",
    "_build_confidence_improvement_feasibility_review",
    "_boundary_shadow_rows_to_frame",
    "_summarize_boundary_shadow_frame",
)
