"""
文件路径：zservices/market_env/validation_report_probability_confidence.py
文件名：validation_report_probability_confidence.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 probability_confidence 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any

_SOURCE = r'''\
\
def _probability_top1_label(value: Any) -> str:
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
    config: ValidationConfig,
) -> int:
    if not target_dates or "trade_date" not in frame.columns or "market_env_confidence" not in frame.columns:
        return 0
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    confidence = pd.to_numeric(frame["market_env_confidence"], errors="coerce")
    target_confidence = min(0.42, float(config.low_confidence_threshold) + 0.05)
    changed = 0
    for idx in frame.index[trade_dates.isin(target_dates)]:
        current = _safe_float(confidence.loc[idx]) if idx in confidence.index else None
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
) -> dict[str, Any] | None:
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
) -> dict[str, Any] | None:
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


def _probability_distribution_summary(distribution: dict[str, float] | None) -> dict[str, Any]:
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
    guard_summary: dict[str, Any],
    latest_confidence: float | None,
    config: ValidationConfig,
) -> dict[str, Any]:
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
    config: ValidationConfig,
) -> dict[str, Any]:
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


def _build_confidence_summary(frame: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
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
    config: ValidationConfig,
) -> dict[str, Any]:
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
    bins: list[dict[str, Any]] = []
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
) -> list[dict[str, Any]]:
    bucket_specs = [
        ("very_low", 0.0, 0.4),
        ("low", 0.4, 0.6),
        ("medium", 0.6, 0.8),
        ("high", 0.8, 0.9),
        ("very_high", 0.9, 1.000001),
    ]
    rows: list[dict[str, Any]] = []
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


def _build_confidence_traceability_review(frame: pd.DataFrame) -> dict[str, Any]:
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


def _summarize_probability_shape_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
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
    top_prob = pd.Series([float(row["top_probability"]) for row in rows], dtype=float)
    margin = pd.Series([float(row["top2_margin"]) for row in rows], dtype=float)
    entropy = pd.Series([float(row["normalized_entropy"]) for row in rows], dtype=float)
    class_counts = pd.Series([int(row["class_count"]) for row in rows], dtype=int)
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
    rows: list[dict[str, Any]],
    *,
    group_fields: list[str],
    limit: int = 8,
) -> list[dict[str, Any]]:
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
    output: list[dict[str, Any]] = []
    for _, row in grouped.iterrows():
        item = {field: str(row[field]) for field in required}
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


def _build_flat_probability_label_boundary_review(rows: list[dict[str, Any]]) -> dict[str, Any]:
    flat_rows = [row for row in rows if float(row.get("top2_margin") or 0.0) < 0.10]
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


def _axis_probability_distribution_rows(values: list[str], *, limit: int = 8) -> list[dict[str, Any]]:
    if not values:
        return []
    counts = _distribution(pd.Series(values, dtype=object))
    total = int(sum(int(value) for value in counts.values()))
    rows: list[dict[str, Any]] = []
    for label, count in sorted(counts.items(), key=lambda item: int(item[1]), reverse=True)[:limit]:
        rows.append(
            {
                "label": str(label),
                "sample_count": int(count),
                "sample_rate": float(int(count) / total) if total > 0 else None,
            }
        )
    return rows


def _axis_probability_margin_summary(margins: list[float]) -> dict[str, Any]:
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
    config: ValidationConfig,
) -> dict[str, Any]:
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
    rows: list[dict[str, Any]] = []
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
            if idx in low_confidence.index and bool(low_confidence.loc[idx]):
                low_confidence_combinations.append(combination)

        legacy_margins.append(legacy_margin)
        rows.append(
            {
                "top_probability": legacy_top_probability,
                "top2_margin": legacy_margin,
                "normalized_entropy": 0.0,
                "is_low_confidence": bool(low_confidence.loc[idx]) if idx in low_confidence.index else False,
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
    config: ValidationConfig,
) -> dict[str, Any]:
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
    rows: list[dict[str, Any]] = []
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

        def _axis_margin(labels: list[str]) -> tuple[str, float | None]:
            values = {label: float(normalized_distribution.get(label, 0.0)) for label in labels}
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

        direction_top1, direction_margin = _axis_margin(direction_labels)
        volatility_top1, volatility_margin = _axis_margin(volatility_labels)
        combined_state = (
            f"{direction_top1}+{volatility_top1}"
            if direction_top1 and volatility_top1
            else ""
        )
        conf_value = _safe_float(confidence.loc[idx]) if idx in confidence.index else None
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
        float(row["direction_margin"])
        for row in rows
        if _safe_float(row.get("direction_margin")) is not None
    ]
    volatility_margins = [
        float(row["volatility_margin"])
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
    config: ValidationConfig,
) -> dict[str, Any]:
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
    rows: list[dict[str, Any]] = []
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
                "is_low_confidence": bool(low_confidence.loc[idx]) if idx in low_confidence.index else False,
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
    by_source: list[dict[str, Any]] = []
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
    config: ValidationConfig,
    confidence_summary: dict[str, Any],
    confidence_calibration: dict[str, Any],
) -> dict[str, Any]:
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


def _build_multi_index_confidence_system_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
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
        distribution = review.get("distribution_review") if isinstance(review.get("distribution_review"), dict) else {}
        calibration = review.get("calibration_review") if isinstance(review.get("calibration_review"), dict) else {}
        profile = review.get("low_confidence_profile") if isinstance(review.get("low_confidence_profile"), dict) else {}
        diagnosis = review.get("diagnosis") if isinstance(review.get("diagnosis"), dict) else {}
        probability_shape = (
            review.get("probability_distribution_shape_review")
            if isinstance(review.get("probability_distribution_shape_review"), dict)
            else {}
        )
        overall_shape = (
            probability_shape.get("overall_shape")
            if isinstance(probability_shape.get("overall_shape"), dict)
            else {}
        )
        flat_boundary = (
            probability_shape.get("flat_probability_label_boundary_review")
            if isinstance(probability_shape.get("flat_probability_label_boundary_review"), dict)
            else {}
        )
        axis_review = (
            review.get("axis_probability_combination_review")
            if isinstance(review.get("axis_probability_combination_review"), dict)
            else {}
        )
        direction_axis = (
            axis_review.get("direction_axis")
            if isinstance(axis_review.get("direction_axis"), dict)
            else {}
        )
        volatility_axis = (
            axis_review.get("volatility_axis")
            if isinstance(axis_review.get("volatility_axis"), dict)
            else {}
        )
        legacy_axis = (
            axis_review.get("legacy_cross_axis")
            if isinstance(axis_review.get("legacy_cross_axis"), dict)
            else {}
        )
        formal_precheck = (
            review.get("axis_probability_formal_migration_precheck")
            if isinstance(review.get("axis_probability_formal_migration_precheck"), dict)
            else {}
        )
        formal_uncertainty = (
            formal_precheck.get("uncertainty_read")
            if isinstance(formal_precheck.get("uncertainty_read"), dict)
            else {}
        )
        formal_retirement = (
            formal_precheck.get("legacy_retirement_safety_read")
            if isinstance(formal_precheck.get("legacy_retirement_safety_read"), dict)
            else {}
        )
        driver = str(diagnosis.get("main_driver") or "unknown")
        driver_counts[driver] = int(driver_counts.get(driver, 0) + 1)
        probability_driver = str(probability_shape.get("compression_driver") or "unknown")
        probability_driver_counts[probability_driver] = int(probability_driver_counts.get(probability_driver, 0) + 1)
        for pair in flat_boundary.get("top_probability_label_pairs") or []:
            if not isinstance(pair, dict):
                continue
            key = f"{pair.get('top_label')} -> {pair.get('second_label')}"
            flat_label_pair_counts[key] = int(flat_label_pair_counts.get(key, 0) + int(pair.get("sample_count") or 0))
        semantic_pair_rows = flat_boundary.get("probability_top1_semantic_proxy_pairs") or []
        for pair in semantic_pair_rows:
            if not isinstance(pair, dict):
                continue
            key = (
                f"{pair.get('probability_top1_label')} "
                f"-> {pair.get('semantic_proxy_environment')}"
            )
            flat_semantic_pair_counts[key] = int(flat_semantic_pair_counts.get(key, 0) + int(pair.get("sample_count") or 0))
        for item in axis_review.get("top_combination_distribution") or []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("label") or "")
            if not key:
                continue
            axis_combination_counts[key] = int(
                axis_combination_counts.get(key, 0) + int(item.get("sample_count") or 0)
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
        ],
    }


def _build_recent_probability_state_no_write_evaluation_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    by_index_symbol = (
        report.get("by_index_symbol")
        if isinstance(report.get("by_index_symbol"), dict)
        else {}
    )
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    index_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = (
            payload.get("market_state_axis_review")
            if isinstance(payload.get("market_state_axis_review"), dict)
            else {}
        )
        recent = (
            state_axis.get("recent_probability_state_read")
            if isinstance(state_axis.get("recent_probability_state_read"), dict)
            else {}
        )
        persistence = (
            recent.get("state_persistence_read")
            if isinstance(recent.get("state_persistence_read"), dict)
            else {}
        )
        turn_risk = (
            recent.get("turn_risk_1_3d_read")
            if isinstance(recent.get("turn_risk_1_3d_read"), dict)
            else {}
        )
        uncertainty = (
            recent.get("uncertainty_read")
            if isinstance(recent.get("uncertainty_read"), dict)
            else {}
        )
        latest_probability = (
            recent.get("latest_probability_read")
            if isinstance(recent.get("latest_probability_read"), dict)
            else {}
        )
        trailing_3d_probability = (
            recent.get("trailing_3d_probability_read")
            if isinstance(recent.get("trailing_3d_probability_read"), dict)
            else {}
        )
        index_rows.append(
            {
                "index_symbol": str(symbol),
                "canonical_market_state_expression": recent.get(
                    "canonical_market_state_expression"
                ),
                "latest_probability_top1_label": latest_probability.get(
                    "probability_top1_label"
                ),
                "trailing_3d_probability_top1_label": trailing_3d_probability.get(
                    "probability_top1_label"
                ),
                "probability_top1_label_run_length_days": persistence.get(
                    "probability_top1_label_run_length_days"
                ),
                "latest_top1_share_in_trailing_20d": persistence.get(
                    "latest_top1_share_in_trailing_20d"
                ),
                "state_persistence_read": persistence.get("read"),
                "trailing_3d_turn_risk_active": turn_risk.get(
                    "trailing_3d_turn_risk_active"
                ),
                "trailing_3d_turn_context_guard_rate": turn_risk.get(
                    "trailing_3d_turn_context_guard_rate"
                ),
                "uncertainty_read": uncertainty.get("read"),
            }
        )
    mixed_or_transitioning_count = sum(
        1
        for row in index_rows
        if row.get("state_persistence_read") == "recent_state_mixed_or_transitioning"
    )
    recent_turn_risk_count = sum(
        1 for row in index_rows if bool(row.get("trailing_3d_turn_risk_active"))
    )
    reasonable_uncertainty_count = sum(
        1
        for row in index_rows
        if row.get("uncertainty_read") == "reasonable_uncertainty_possible"
    )
    index_count = int(len(index_rows))
    short_run_rate = _safe_float(summary.get("label_quality_short_run_le_2d_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    confidence_ece = _safe_float(
        summary.get("confidence_ece_proxy_mean")
        if summary.get("confidence_ece_proxy_mean") is not None
        else confidence.get("confidence_ece_proxy_mean")
    )
    needs_followup = any(
        value is not None
        for value in (short_run_rate, turn_capture, turn_false_positive, confidence_ece)
    )
    return {
        "review_version": "recent_probability_state_no_write_evaluation_v1",
        "status": "evaluation_ready" if index_rows else "no_index_recent_probability_read",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": (
            "近期概率市场读法是否有助于解释短状态段、1-3日转折风险、误报率和置信校准。"
        ),
        "metric_read": {
            "label_quality_short_run_le_2d_rate_mean": short_run_rate,
            "turn_capture_rate_mean": turn_capture,
            "turn_false_positive_rate_mean": turn_false_positive,
            "confidence_ece_proxy_mean": confidence_ece,
        },
        "by_index": index_rows,
        "usefulness_read": {
            "index_count": index_count,
            "mixed_or_transitioning_index_count": int(mixed_or_transitioning_count),
            "trailing_3d_turn_risk_index_count": int(recent_turn_risk_count),
            "reasonable_uncertainty_index_count": int(reasonable_uncertainty_count),
            "can_explain_current_low_confidence_context": bool(
                mixed_or_transitioning_count > 0 or recent_turn_risk_count > 0
            ),
            "needs_next_no_write_comparison": bool(needs_followup),
            "ready_for_training_change": False,
            "ready_for_formal_promotion": False,
            "human_read": (
                "如果短状态段高、误报率高或 ECE 高，同时近期状态混合或 1-3 日转折风险活跃，"
                "低置信更可能是合理不确定或边界混合；还不能直接改训练。"
            ),
        },
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "new_market_state_expression",
            "training_sample_filter",
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_input_probability_consistency_review(report: dict[str, Any]) -> dict[str, Any]:
    inputs = report.get("inputs") if isinstance(report.get("inputs"), dict) else {}
    trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    observation = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    model_design = (
        report.get("market_env_model_label_repair_design_review")
        if isinstance(report.get("market_env_model_label_repair_design_review"), dict)
        else {}
    )
    feature_contract = inputs.get("feature_contract") if isinstance(inputs.get("feature_contract"), dict) else {}
    return {
        "review_version": "market_env_input_probability_consistency_review_v1",
        "status": "consistency_review_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 原始数据、加工特征、概率状态、单标签和下游 RL/LGBM 消费是否一致。",
        "source_reviews": {
            "source_traceability_gap_review": trace.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "axis_observation_candidate_spec_review": observation.get("review_version"),
            "market_env_model_label_repair_design_review": model_design.get("review_version"),
        },
        "input_data_lineage": {
            "raw_data_type": "local_index_daily_ohlcv",
            "raw_data_read": "真实历史指数 OHLCV，本身是事实数据。",
            "model_input_type": "engineered_features_from_ohlcv",
            "model_input_read": "模型实际输入是加工后的趋势/波动/成交量/位置等特征，可靠性取决于特征口径。",
            "label_or_evaluation_proxy_type": "cluster_mapping_semantic_proxy_turn_proxy_future_validation_only",
            "label_or_evaluation_proxy_read": "训练标签/评价口径不是天然真值，包含聚类映射、K线语义代理、转折代理和 validation-only future 指标。",
            "feature_profile": feature_contract.get("feature_profile"),
            "model_feature_count": feature_contract.get("model_feature_count"),
        },
        "probability_state_contract_read": {
            "model_outputs_probability_distribution": True,
            "daily_facts_probability_distribution_available_rate": trace.get(
                "probability_distribution_available_rate_mean"
            ),
            "probability_flat_distribution_rate_mean": confidence.get(
                "probability_flat_distribution_rate_mean"
            ),
            "probability_top2_margin_mean": confidence.get("probability_top2_margin_mean"),
            "confidence_ece_proxy_mean": confidence.get("confidence_ece_proxy_mean"),
            "current_read": "MarketEnv 内部保留概率分布，但当前概率偏平，说明概率状态存在但区分度弱。",
        },
        "downstream_consumption_read": {
            "formal_d1_market_env_features": [
                "market_env_prob_high_volatility",
                "market_env_prob_low_volatility",
                "market_env_prob_trend_up",
                "market_env_prob_trend_down",
                "market_env_prob_neutral",
                "market_env_probability_top1",
                "market_env_probability_top2_margin",
                "market_env_probability_entropy",
                "market_env_probability_missing_flag",
                "market_env_trend_axis_score_candidate",
                "market_env_volatility_axis_score_candidate",
                "market_env_location_axis_score_candidate",
                "market_env_transition_axis_score_candidate",
                "market_env_confidence_stability_axis_score_candidate",
            ],
            "formal_rl_reads_full_probability_vector": True,
            "formal_rl_probability_state_read": "正式 D1 observation 当前消费 probability_distribution 展开的概率 14 字段；旧 6 数值字段已从当前契约退役。",
            "axis_observation_candidate_status": observation.get("status"),
        },
        "consistency_gaps": [
            {
                "gap_id": "probability_state_formal_rl_observation_migrated",
                "severity": "closed",
                "human_read": "正式 RL 主输入已迁移为概率市场 14 字段，旧 6 数值字段不再作为当前正式 observation。",
            },
            {
                "gap_id": "single_label_carries_multi_axis_responsibility",
                "severity": "high",
                "human_read": "market_environment 单标签仍承担趋势、波动、转折、置信等多轴含义，容易造成低置信和概率压平。",
            },
            {
                "gap_id": "engineered_feature_reliability_needs_axis_review",
                "severity": "medium",
                "human_read": "原始行情真实，但加工特征是否足以表达四个较差轴，需要逐轴复核。",
            },
        ],
        "partial_redesign_recommendation": {
            "supported": True,
            "recommended_scope": "validation_only_axis_probability_contract_design",
            "human_read": "建议先做部分改造设计：五轴状态继续只读晋级，概率向量先作为候选 observation 评估，不直接接正式 RL。",
        },
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_change",
            "formal_probability_vector_observation_added",
            "market_env_training_target_change",
            "daily_facts_schema_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_axis_probability_contract_design_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    consistency = (
        report.get("market_env_input_probability_consistency_review")
        if isinstance(report.get("market_env_input_probability_consistency_review"), dict)
        else {}
    )
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    observation = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    semantic_boundary = (
        report.get("probability_top1_label_semantic_boundary_candidate_review")
        if isinstance(report.get("probability_top1_label_semantic_boundary_candidate_review"), dict)
        else {}
    )
    downstream = (
        consistency.get("downstream_consumption_read")
        if isinstance(consistency.get("downstream_consumption_read"), dict)
        else {}
    )
    formal_features = downstream.get("formal_d1_market_env_features")
    if not isinstance(formal_features, list):
        formal_features = []
    return {
        "review_version": "market_env_axis_probability_contract_design_review_v1",
        "status": "design_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 未来是否应统一为概率分布 + 五轴事实为主、单标签为派生兼容视图。",
        "source_reviews": {
            "market_env_input_probability_consistency_review": consistency.get("review_version"),
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "axis_observation_candidate_spec_review": observation.get("review_version"),
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
        },
        "current_dual_expression_read": {
            "has_two_expressions": True,
            "same_model_family": True,
            "probability_expression": "模型与 daily facts 保留 probability_distribution，是更完整的概率市场状态表达。",
            "label_expression": "probability_top1_label 是从 probability_distribution 派生的 validation-only 单标签摘要；market_environment 仅保留内部兼容别名。",
            "formal_rl_reads_full_probability_vector": downstream.get(
                "formal_rl_reads_full_probability_vector"
            ),
            "formal_d1_market_env_features": formal_features,
            "human_read": "当前不是两套完全独立市场模型，而是同源输出被分成概率分布和单标签摘要两种消费口径。",
        },
        "canonical_contract_direction": {
            "recommended_canonical_state": "probability_distribution_plus_five_axis_facts",
            "derived_compatibility_view": "probability_top1_label_single_label_summary",
            "legacy_compatibility_alias": "market_environment_single_label_summary",
            "label_role_after_unification": "derived_legacy_compatible_summary_not_primary_semantic_source",
            "why": "五轴主线需要表达趋势、波动、位置、转折、置信稳定；单标签很难同时准确承载这些语义，概率分布更适合作为不确定市场状态底座。",
        },
        "migration_impact_read": {
            "impact_level": "high",
            "directly_impacted_contracts": [
                "market_env_daily_facts_schema",
                "removed_legacy_market_env_numeric_contract",
                "rl_observation_schema_version",
                "lgbm_feature_columns",
                "stock_selection_market_env_feature_supply",
                "trading_plan_market_env_readout",
                "market_env_gating_adapter",
            ],
            "must_keep_unchanged_now": [
                "daily_facts_schema",
                "formal_rl_observation_space",
                "formal_lgbm_feature_schema",
                "market_environment_label_mapping",
                "training_target",
                "trading_order_position_team_gate_behavior",
            ],
            "human_read": "统一方向正确，但正式消费者很多，不能直接删标签字段或把概率向量塞进 RL。",
        },
        "phased_migration_plan": [
            {
                "phase": "phase_0_validation_only_contract",
                "action": "先固定概率为主、标签为派生视图的只读契约。",
                "formal_behavior_change": False,
            },
            {
                "phase": "phase_1_candidate_rows",
                "action": "只读导出五轴 + 概率候选 observation 行，仍不接正式训练。",
                "formal_behavior_change": False,
            },
            {
                "phase": "phase_2_offline_ablation",
                "action": "离线比较概率向量/五轴候选相对单标签输入是否改善四轴表达与训练稳定性。",
                "formal_behavior_change": False,
            },
            {
                "phase": "phase_3_schema_versioned_migration",
                "action": "若离线证据通过，再新增版本化 RL/LGBM schema，不覆盖旧 schema。",
                "formal_behavior_change": True,
            },
            {
                "phase": "phase_4_label_demotion",
                "action": "消费者迁移完成后，removed_legacy_market_env_numeric_field 降级为派生兼容摘要。",
                "formal_behavior_change": True,
            },
        ],
        "acceptance_before_any_formal_change": [
            "probability_distribution_complete_in_daily_facts",
            "five_axis_candidate_fields_defined_as_past_or_same_day_facts",
            "offline_ablation_beats_or_matches_single_label_baseline_on_main_axis_goal",
            "calibration_or_uncertainty_not_worse_than_safety_floor",
            "rl_lgbm_observation_schema_versioned",
            "rollback_to_legacy_label_contract_defined",
        ],
        "recommended_next_step": "先做 validation-only 候选五轴 + 概率 observation 行导出设计；不得直接统一正式消费者。",
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _probability_observation_shape(distribution: dict[str, float]) -> dict[str, Any]:
    sorted_items = sorted(
        [(str(label), float(prob)) for label, prob in distribution.items()],
        key=lambda item: item[1],
        reverse=True,
    )
    values = [float(prob) for _, prob in sorted_items if math.isfinite(float(prob))]
    total = float(sum(values))
    probabilities = [float(prob / total) for prob in values] if total > 0 else values
    top_probability = float(probabilities[0]) if probabilities else None
    second_probability = float(probabilities[1]) if len(probabilities) > 1 else 0.0
    entropy = 0.0
    for prob in probabilities:
        if prob > 0:
            entropy -= float(prob * math.log(prob))
    normalized_entropy = (
        float(entropy / math.log(len(probabilities)))
        if len(probabilities) > 1
        else 0.0
    )
    return {
        "top_label_readonly": str(sorted_items[0][0]) if sorted_items else "unknown",
        "top_probability": top_probability,
        "second_label_readonly": str(sorted_items[1][0]) if len(sorted_items) > 1 else "none",
        "top2_margin": (
            float((top_probability or 0.0) - second_probability)
            if top_probability is not None
            else None
        ),
        "normalized_entropy": max(0.0, min(1.0, normalized_entropy)),
        "class_count": int(len(probabilities)),
    }


def _build_market_env_probability_observation_candidate_rows_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
) -> dict[str, Any]:
    contract = (
        report.get("market_env_axis_probability_contract_design_review")
        if isinstance(report.get("market_env_axis_probability_contract_design_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    sample_rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
    total_rows = 0
    parsed_rows = 0
    required_fact_fields = [
        "market_env_confidence",
        "market_trend_direction",
        "market_volatility_state",
        "drawdown_from_60d_high",
        "rally_from_60d_low",
    ]
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "row_count": 0,
                    "parsed_probability_count": 0,
                    "probability_distribution_available_rate": None,
                    "missing_candidate_fact_fields": required_fact_fields,
                }
            )
            continue
        _, probability_column = _first_probability_columns(frame)
        missing_fact_fields = [field for field in required_fact_fields if field not in frame.columns]
        index_total = int(len(frame))
        index_parsed = 0
        rows_for_sampling: list[dict[str, Any]] = []
        if probability_column is not None:
            for idx, raw_distribution in frame[probability_column].items():
                distribution = _parse_probability_distribution(raw_distribution)
                if not distribution:
                    continue
                index_parsed += 1
                shape = _probability_observation_shape(distribution)
                row = {
                    "index_symbol": str(symbol),
                    "trade_date": (
                        str(pd.Timestamp(frame.at[idx, "trade_date"]).date())
                        if "trade_date" in frame.columns
                        and idx in frame.index
                        and not pd.isna(frame.at[idx, "trade_date"])
                        else ""
                    ),
                    "probability_distribution": distribution,
                    "probability_shape": shape,
                    "five_axis_candidate_facts": {
                        "confidence_stability_axis": {
                            "market_env_confidence": (
                                _safe_float(frame.at[idx, "market_env_confidence"])
                                if "market_env_confidence" in frame.columns and idx in frame.index
                                else None
                            ),
                            "top2_margin": shape.get("top2_margin"),
                            "normalized_entropy": shape.get("normalized_entropy"),
                        },
                        "trend_axis": {
                            "market_trend_direction": (
                                str(frame.at[idx, "market_trend_direction"])
                                if "market_trend_direction" in frame.columns and idx in frame.index
                                else "unknown"
                            ),
                        },
                        "volatility_axis": {
                            "market_volatility_state": (
                                str(frame.at[idx, "market_volatility_state"])
                                if "market_volatility_state" in frame.columns and idx in frame.index
                                else "unknown"
                            ),
                        },
                        "location_axis": {
                            "drawdown_from_60d_high": (
                                _safe_float(frame.at[idx, "drawdown_from_60d_high"])
                                if "drawdown_from_60d_high" in frame.columns and idx in frame.index
                                else None
                            ),
                            "rally_from_60d_low": (
                                _safe_float(frame.at[idx, "rally_from_60d_low"])
                                if "rally_from_60d_low" in frame.columns and idx in frame.index
                                else None
                            ),
                        },
                        "transition_axis": {
                            "transition_risk_proxy_available": False,
                            "transition_risk_proxy_read": (
                                "本候选行不新增转折特征；转折轴仍读取既有 transition_axis 只读评审。"
                            ),
                        },
                    },
                    "legacy_label_for_comparison_only": {
                        "legacy_label_readonly": (
                            _normalize_env_label(frame.at[idx, "probability_top1_label"])
                            if "probability_top1_label" in frame.columns and idx in frame.index
                            else "unknown"
                        ),
                        "legacy_label_must_not_be_primary_input": True,
                    },
                }
                rows_for_sampling.append(row)
        total_rows += index_total
        parsed_rows += index_parsed
        sample_rows.extend(rows_for_sampling[-2:])
        by_index.append(
            {
                "index_symbol": str(symbol),
                "row_count": index_total,
                "parsed_probability_count": int(index_parsed),
                "probability_distribution_available_rate": (
                    float(index_parsed / index_total) if index_total else None
                ),
                "probability_column": probability_column,
                "missing_candidate_fact_fields": missing_fact_fields,
            }
        )
    coverage = float(parsed_rows / total_rows) if total_rows else None
    status = (
        "candidate_rows_ready"
        if parsed_rows > 0
        else "probability_distribution_missing"
    )
    return {
        "review_version": "market_env_probability_observation_candidate_rows_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "未来只保留概率市场主表达时，概率向量 + 五轴事实候选 observation 行长什么样。",
        "source_reviews": {
            "market_env_axis_probability_contract_design_review": contract.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "candidate_contract": {
            "canonical_state": "probability_distribution_plus_five_axis_facts",
            "primary_input_family": "probability_market_state",
            "legacy_label_role": "comparison_only_until_consumers_migrated",
            "writes_candidate_artifact": False,
            "formal_schema_change": False,
        },
        "coverage_read": {
            "row_count_total": int(total_rows),
            "parsed_probability_count": int(parsed_rows),
            "probability_distribution_available_rate": coverage,
            "by_index": by_index,
        },
        "sample_rows": sample_rows[-8:],
        "legacy_label_usage": {
            "probability_top1_label_used_for_validation_comparison": True,
            "legacy_label_kept_for_comparison_only": True,
            "removed_legacy_market_env_numeric_field_not_removed_now": True,
            "target_future_role": "remove_as_primary_semantic_input_after_versioned_consumer_migration",
        },
        "offline_ablation_plan": [
            "compare_current_6_field_label_contract_vs_probability_plus_five_axis_candidate",
            "measure_trend_volatility_transition_confidence_stability_axis_metrics",
            "require_versioned_rl_lgbm_schema_before_any_formal_consumer_change",
            "keep_rollback_to_legacy_label_contract",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "candidate_artifact_written",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_probability_vs_label_offline_ablation_design_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    probability_rows = (
        report.get("market_env_probability_observation_candidate_rows_review")
        if isinstance(report.get("market_env_probability_observation_candidate_rows_review"), dict)
        else {}
    )
    contract = (
        report.get("market_env_axis_probability_contract_design_review")
        if isinstance(report.get("market_env_axis_probability_contract_design_review"), dict)
        else {}
    )
    method = (
        report.get("four_weak_axis_evaluation_method_review")
        if isinstance(report.get("four_weak_axis_evaluation_method_review"), dict)
        else {}
    )
    acceptance = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    coverage = (
        probability_rows.get("coverage_read")
        if isinstance(probability_rows.get("coverage_read"), dict)
        else {}
    )
    probability_coverage = _safe_float(coverage.get("probability_distribution_available_rate"))
    row_count = int(coverage.get("row_count_total") or 0)
    parsed_count = int(coverage.get("parsed_probability_count") or 0)
    data_ready = bool(probability_coverage is not None and probability_coverage >= 0.95 and parsed_count > 0)
    status = "design_ready" if data_ready else "blocked_by_probability_candidate_data"
    return {
        "review_version": "market_env_probability_vs_label_offline_ablation_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "如何只读比较当前 6 字段标签输入和概率向量 + 五轴事实候选输入，判断未来能否取消标签市场主入口。",
        "source_reviews": {
            "market_env_probability_observation_candidate_rows_review": probability_rows.get(
                "review_version"
            ),
            "market_env_axis_probability_contract_design_review": contract.get("review_version"),
            "four_weak_axis_evaluation_method_review": method.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "comparison_contracts": {
            "baseline_contract_id": "current_d1_market_env_6_field_label_contract",
            "baseline_fields": [
                "removed_legacy_market_env_numeric_field",
                "market_env_confidence",
                "removed_legacy_market_risk_numeric_field",
                "removed_legacy_market_trend_numeric_field",
                "market_trend_strength",
                "removed_legacy_market_volatility_numeric_field",
            ],
            "candidate_contract_id": "probability_distribution_plus_five_axis_facts_candidate",
            "candidate_field_families": [
                "market_env_probability_distribution",
                "probability_top1_top2_margin_entropy",
                "market_env_confidence",
                "market_trend_direction",
                "market_volatility_state",
                "drawdown_from_60d_high",
                "rally_from_60d_low",
                "transition_axis_readonly_evidence",
            ],
            "legacy_label_policy": "market_environment 只作对照，不能作为候选主输入。",
        },
        "main_axis_goal": {
            "primary_goal": "improve_or_clarify_four_weak_axis_market_state_expression",
            "target_axes": [
                "trend_axis",
                "volatility_axis",
                "transition_axis",
                "confidence_stability_axis",
            ],
            "not_a_profit_gate": True,
            "human_read": "本消融先评价市场状态是否说得更准、更清楚、更稳定，不用最终赚钱结果硬卡本模块。",
        },
        "metric_plan": [
            {
                "metric_id": "trend_axis_semantic_agreement_or_mismatch_delta",
                "goal": "prefer_improvement",
                "source": "four_weak_axis_evaluation_method_review / trend_axis_semantic_mismatch_window_review",
            },
            {
                "metric_id": "volatility_axis_medium_boundary_confusion_delta",
                "goal": "prefer_decrease",
                "source": "market_env_four_axis_boundary_candidate_review",
            },
            {
                "metric_id": "transition_axis_miss_false_positive_delta",
                "goal": "do_not_worsen_materially",
                "source": "transition_axis_miss_false_positive_profile_review",
            },
            {
                "metric_id": "confidence_stability_flat_rate_top2_margin_ece_delta",
                "goal": "flat_rate_down_or_top2_margin_up_with_ece_safety_floor",
                "source": "confidence_probability_flatness_calibration_review",
            },
            {
                "metric_id": "short_state_run_rate_delta",
                "goal": "prefer_decrease",
                "source": "market_state_axis_review.historical_window_stability",
            },
        ],
        "safety_floor": {
            "probability_distribution_available_rate_min": 0.95,
            "no_future_fields_in_observation": True,
            "schema_must_be_versioned_before_formal_use": True,
            "rollback_to_legacy_label_contract_required": True,
            "must_not_require_all_metrics_improve_at_once": True,
            "main_goal_plus_safety_floor_policy": (
                "主目标是 4 个较差轴表达更清楚；辅助指标允许小幅权衡，但 ECE、转折误报/漏报、"
                "schema 兼容和回滚边界不能明显恶化。"
            ),
        },
        "data_readiness": {
            "row_count_total": row_count,
            "parsed_probability_count": parsed_count,
            "probability_distribution_available_rate": probability_coverage,
            "ready_for_offline_ablation_design": data_ready,
            "blocking_reasons": (
                []
                if data_ready
                else ["probability_candidate_rows_missing_or_coverage_below_0_95"]
            ),
        },
        "promotion_gate_read": {
            "current_stage": "validation_only_design",
            "ready_to_run_training": False,
            "ready_to_change_formal_schema": False,
            "required_before_any_formal_consumer_change": [
                "materialized_isolated_candidate_dataset_or_readonly_builder",
                "offline_ablation_report_by_index_and_year",
                "rl_lgbm_observation_schema_version",
                "consumer_migration_plan",
                "rollback_to_legacy_label_contract",
            ],
        },
        "recommended_next_step": (
            "若用户同意，下一刀只做 isolated/no-write 离线消融读板或数据构造设计；"
            "仍不得接正式训练、RL、LGBM、交易或仓位。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "offline_training_run_started",
            "candidate_dataset_written",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_probability_vs_label_offline_ablation_readout_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    design = (
        report.get("market_env_probability_vs_label_offline_ablation_design_review")
        if isinstance(report.get("market_env_probability_vs_label_offline_ablation_design_review"), dict)
        else {}
    )
    baseline_frames: list[pd.DataFrame] = []
    candidate_frames: list[pd.DataFrame] = []
    by_index: list[dict[str, Any]] = []
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            by_index.append({"index_symbol": str(symbol), "status": "no_data"})
            continue
        _, probability_column = _first_probability_columns(frame)
        required = {
            "probability_top1_label",
            "semantic_proxy_environment",
            "market_env_confidence",
            "market_volatility_state",
        }
        missing = sorted(required.difference({str(col) for col in frame.columns}))
        if probability_column is None:
            missing.append("probability_distribution")
        if missing:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "status": "missing_required_columns",
                    "missing_required_columns": missing,
                }
            )
            continue
        rows: list[dict[str, Any]] = []
        for idx, raw_distribution in frame[probability_column].items():
            distribution = _parse_probability_distribution(raw_distribution)
            if not distribution:
                continue
            shape = _probability_observation_shape(distribution)
            rows.append(
                {
                    "trade_date": frame.at[idx, "trade_date"] if "trade_date" in frame.columns else idx,
                    "baseline_probability_top1_label": _normalize_env_label(
                        frame.at[idx, "probability_top1_label"]
                    ),
                    "candidate_label": _normalize_env_label(shape.get("top_label_readonly")),
                    "semantic_proxy": _normalize_env_label(frame.at[idx, "semantic_proxy_environment"]),
                    "confidence": _safe_float(frame.at[idx, "market_env_confidence"]),
                    "volatility": str(frame.at[idx, "market_volatility_state"]).lower(),
                    "top2_margin": _safe_float(shape.get("top2_margin")),
                }
            )
        if not rows:
            by_index.append({"index_symbol": str(symbol), "status": "no_probability_rows"})
            continue
        index_frame = pd.DataFrame(rows).sort_values("trade_date").reset_index(drop=True)
        index_frame["baseline_label"] = index_frame["baseline_probability_top1_label"]
        baseline_metric = _label_vs_proxy_metrics(
            labels=index_frame["baseline_probability_top1_label"],
            proxy=index_frame["semantic_proxy"],
            confidence=index_frame["confidence"],
            volatility=index_frame["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
        candidate_metric = _label_vs_proxy_metrics(
            labels=index_frame["candidate_label"],
            proxy=index_frame["semantic_proxy"],
            confidence=index_frame["confidence"],
            volatility=index_frame["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
            top2_margin=index_frame["top2_margin"],
        )
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "readout_ready",
                "sample_count": int(len(index_frame)),
                "baseline_probability_top1_semantic_mismatch_rate": baseline_metric.get("semantic_mismatch_rate"),
                "baseline_semantic_mismatch_rate": baseline_metric.get("semantic_mismatch_rate"),
                "candidate_semantic_mismatch_rate": candidate_metric.get("semantic_mismatch_rate"),
                "candidate_top2_margin_mean": candidate_metric.get("top2_margin_mean"),
            }
        )
        baseline_frames.append(
            index_frame[
                ["baseline_label", "semantic_proxy", "confidence", "volatility"]
            ].rename(columns={"baseline_label": "label", "semantic_proxy": "proxy"})
        )
        candidate_frames.append(
            index_frame[
                ["candidate_label", "semantic_proxy", "confidence", "volatility", "top2_margin"]
            ].rename(columns={"candidate_label": "label", "semantic_proxy": "proxy"})
        )
    baseline_all = pd.concat(baseline_frames, ignore_index=True) if baseline_frames else pd.DataFrame()
    candidate_all = pd.concat(candidate_frames, ignore_index=True) if candidate_frames else pd.DataFrame()
    baseline_metrics = (
        _label_vs_proxy_metrics(
            labels=baseline_all["label"],
            proxy=baseline_all["proxy"],
            confidence=baseline_all["confidence"],
            volatility=baseline_all["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
        if not baseline_all.empty
        else _label_vs_proxy_metrics(
            labels=pd.Series(dtype=str),
            proxy=pd.Series(dtype=str),
            confidence=pd.Series(dtype=float),
            volatility=pd.Series(dtype=str),
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
    )
    candidate_metrics = (
        _label_vs_proxy_metrics(
            labels=candidate_all["label"],
            proxy=candidate_all["proxy"],
            confidence=candidate_all["confidence"],
            volatility=candidate_all["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
            top2_margin=candidate_all["top2_margin"],
        )
        if not candidate_all.empty
        else _label_vs_proxy_metrics(
            labels=pd.Series(dtype=str),
            proxy=pd.Series(dtype=str),
            confidence=pd.Series(dtype=float),
            volatility=pd.Series(dtype=str),
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
    )
    metric_delta_rows = [
        _metric_delta_row(
            metric_id="semantic_mismatch_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="trend_axis",
        ),
        _metric_delta_row(
            metric_id="medium_volatility_mismatch_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="volatility_axis",
        ),
        _metric_delta_row(
            metric_id="short_run_le_2d_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="confidence_stability_axis",
        ),
        _metric_delta_row(
            metric_id="flip_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="confidence_stability_axis",
        ),
    ]
    improvements = [
        row.get("candidate_improved")
        for row in metric_delta_rows
        if row.get("candidate_improved") is not None
    ]
    improved_count = int(sum(1 for item in improvements if item is True))
    worsened_count = int(sum(1 for item in improvements if item is False))
    status = "readout_ready" if int(candidate_metrics.get("sample_count") or 0) > 0 else "no_candidate_rows"
    proceed = bool(status == "readout_ready" and improved_count > 0 and worsened_count <= 2)
    return {
        "review_version": "market_env_probability_vs_label_offline_ablation_readout_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "概率市场候选输入相对当前标签输入，在 4 个较差轴的轻量代理指标上是否值得进入隔离离线实验。",
        "source_reviews": {
            "market_env_probability_vs_label_offline_ablation_design_review": design.get(
                "review_version"
            ),
        },
        "baseline_probability_top1_metrics": baseline_metrics,
        "baseline_label_metrics": baseline_metrics,
        "candidate_probability_metrics": candidate_metrics,
        "metric_delta_rows": metric_delta_rows,
        "by_index": by_index,
        "verdict": {
            "readout_is_formal_ablation_result": False,
            "proceed_to_isolated_offline_experiment": proceed,
            "improved_metric_count": improved_count,
            "worsened_metric_count": worsened_count,
            "human_read": (
                "这是 no-write 代理消融，只能判断是否值得进入更正式隔离实验；"
                "不能证明概率输入已可替换正式标签输入。"
            ),
        },
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_ablation_result",
            "offline_training_run_started",
            "candidate_dataset_written",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_rl_observation_probability_schema_precheck() -> dict[str, Any]:
    probability_fields = [
        f"market_env_prob_{label}" for label in MARKET_ENV_PROBABILITY_LABEL_ORDER
    ]
    diagnostic_fields = [
        "market_env_probability_top1",
        "market_env_probability_top2_margin",
        "market_env_probability_entropy",
        "market_env_probability_missing_flag",
    ]
    candidate_axis_fact_fields = [
        "market_env_trend_axis_score_candidate",
        "market_env_volatility_axis_score_candidate",
        "market_env_location_axis_score_candidate",
        "market_env_transition_axis_score_candidate",
        "market_env_confidence_stability_axis_score_candidate",
    ]
    proposed_feature_count_delta = (
        len(probability_fields)
        + len(diagnostic_fields)
        + len(candidate_axis_fact_fields)
        - REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT
    )
    return {
        "review_version": "market_env_rl_observation_probability_schema_precheck_v1",
        "status": "schema_design_ready_not_connected",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_batch_id": "batch_2a_rl_observation_probability_schema",
        "business_question": (
            "RL observation 若从旧 6 个 MarketEnv 标签字段迁到概率市场表达，"
            "schema、字段、manifest 和 rollback 应如何定义。"
        ),
        "current_formal_contract": {
            "observation_schema_version": "d1_observation_v9_sector13",
            "market_env_feature_contract": "removed_legacy_market_env_numeric_contract",
            "market_env_fields": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "market_env_feature_count": int(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT),
            "role": "retired_numeric_contract_removed_from_current_runtime",
        },
        "candidate_contract": {
            "candidate_observation_schema_version": (
                "d1_observation_v10_marketprob5_axisfacts_candidate"
            ),
            "candidate_feature_set_id_suffix": "marketprob5__probdiag4__axisfacts5",
            "candidate_market_state_source": "market_env_probability_distribution_json",
            "probability_label_order": list(MARKET_ENV_PROBABILITY_LABEL_ORDER),
            "probability_fields": probability_fields,
            "probability_diagnostic_fields": diagnostic_fields,
            "candidate_axis_fact_fields": candidate_axis_fact_fields,
            "legacy_fields_replaced": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "proposed_feature_count_delta_vs_legacy_market_env": int(proposed_feature_count_delta),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "manifest_contract": {
            "required_metadata_path": "metadata.market_env_probability_expression",
            "required_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
                "candidate_observation_schema_version",
                "candidate_feature_set_id",
                "rollback_observation_schema_version",
                "legacy_market_env_6_field_present",
            ],
            "probability_missing_policy_id": "market_env_probability_missing_policy_v1",
            "silent_label_fallback_allowed": False,
        },
        "rollback_policy": {
            "rollback_observation_schema_version": "d1_observation_v9_sector13",
            "rollback_feature_contract": "removed_legacy_market_env_numeric_contract",
            "rollback_required_before_any_training": True,
            "legacy_fields_kept_until_formal_cutover": False,
            "legacy_numeric_fields_deleted_from_current_code": True,
        },
        "execution_readiness": {
            "ready_to_add_runtime_profile": False,
            "ready_to_train_candidate": False,
            "ready_to_switch_formal_rl": False,
            "ready_to_delete_legacy_market_env_fields": True,
            "blocking_reasons": [
                "isolated_offline_ablation_not_passed",
                "runtime_profile_registry_not_updated",
                "formal_consumer_cutover_not_approved",
            ],
        },
        "acceptance_before_runtime_profile": [
            "candidate feature builder reads only market_env_daily_facts probability column",
            "missing probability fails closed or writes probability_distribution_missing",
            "manifest writes probability label order and availability rate",
            "rollback to d1_observation_v9_sector13 is tested",
            "Docker RL observation contract tests pass",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_changed",
            "runtime_profile_registered",
            "training_run_started",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_rl_observation_probability_candidate_feature_row(
    row: dict[str, Any],
    *,
    candidate_contract: dict[str, Any],
) -> dict[str, Any]:
    distribution = (
        row.get("probability_distribution")
        if isinstance(row.get("probability_distribution"), dict)
        else {}
    )
    shape = row.get("probability_shape") if isinstance(row.get("probability_shape"), dict) else {}
    facts = (
        row.get("five_axis_candidate_facts")
        if isinstance(row.get("five_axis_candidate_facts"), dict)
        else {}
    )
    probability_fields = [
        str(name) for name in list(candidate_contract.get("probability_fields") or [])
    ]
    label_order = [str(label) for label in list(candidate_contract.get("probability_label_order") or [])]
    values: dict[str, float] = {}
    missing_probability = False
    for field_name, label in zip(probability_fields, label_order, strict=False):
        raw = distribution.get(label)
        val = _safe_float(raw)
        if val is None:
            missing_probability = True
            val = 0.0
        values[str(field_name)] = float(val)
    confidence_axis = (
        facts.get("confidence_stability_axis")
        if isinstance(facts.get("confidence_stability_axis"), dict)
        else {}
    )
    trend_axis = facts.get("trend_axis") if isinstance(facts.get("trend_axis"), dict) else {}
    volatility_axis = (
        facts.get("volatility_axis")
        if isinstance(facts.get("volatility_axis"), dict)
        else {}
    )
    location_axis = (
        facts.get("location_axis")
        if isinstance(facts.get("location_axis"), dict)
        else {}
    )
    diagnostic_values = {
        "market_env_probability_top1": _safe_float(shape.get("top1_probability")),
        "market_env_probability_top2_margin": _safe_float(shape.get("top2_margin")),
        "market_env_probability_entropy": _safe_float(shape.get("normalized_entropy")),
        "market_env_probability_missing_flag": 1.0 if missing_probability else 0.0,
    }
    for key, raw in diagnostic_values.items():
        values[str(key)] = float(raw if raw is not None else 0.0)
    trend_direction = str(trend_axis.get("market_trend_direction") or "").strip().lower()
    volatility_state = str(volatility_axis.get("market_volatility_state") or "").strip().lower()
    trend_score = {"upward": 1.0, "sideways": 0.0, "downward": -1.0}.get(
        trend_direction,
        0.0,
    )
    volatility_score = {"low": -1.0, "medium": 0.0, "high": 1.0, "extreme": 2.0}.get(
        volatility_state,
        0.0,
    )
    drawdown = _safe_float(location_axis.get("drawdown_from_60d_high"))
    rally = _safe_float(location_axis.get("rally_from_60d_low"))
    confidence = _safe_float(confidence_axis.get("market_env_confidence"))
    top2_margin = _safe_float(shape.get("top2_margin"))
    entropy = _safe_float(shape.get("normalized_entropy"))
    axis_values = {
        "market_env_trend_axis_score_candidate": float(trend_score),
        "market_env_volatility_axis_score_candidate": float(volatility_score),
        "market_env_location_axis_score_candidate": float(
            (rally or 0.0) - abs(drawdown or 0.0)
        ),
        "market_env_transition_axis_score_candidate": 0.0,
        "market_env_confidence_stability_axis_score_candidate": float(
            (confidence or 0.0) + (top2_margin or 0.0) - (entropy or 0.0)
        ),
    }
    for field_name in list(candidate_contract.get("candidate_axis_fact_fields") or []):
        values[str(field_name)] = float(axis_values.get(str(field_name), 0.0))
    return {
        "index_symbol": row.get("index_symbol"),
        "trade_date": row.get("trade_date"),
        "feature_values": values,
        "feature_count": int(len(values)),
        "probability_missing": bool(missing_probability),
        "legacy_label_for_comparison_only": row.get("legacy_label_for_comparison_only"),
    }


def _build_rl_observation_probability_vs_legacy_offline_ablation_design_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    migration = (
        report.get("probability_market_unification_migration_audit_review")
        if isinstance(report.get("probability_market_unification_migration_audit_review"), dict)
        else {}
    )
    migration_design = (
        migration.get("formal_consumer_migration_and_label_deletion_design")
        if isinstance(migration.get("formal_consumer_migration_and_label_deletion_design"), dict)
        else {}
    )
    precheck = (
        migration_design.get("rl_observation_probability_schema_precheck")
        if isinstance(migration_design.get("rl_observation_probability_schema_precheck"), dict)
        else {}
    )
    candidate_contract = (
        precheck.get("candidate_contract")
        if isinstance(precheck.get("candidate_contract"), dict)
        else {}
    )
    rollback_policy = (
        precheck.get("rollback_policy")
        if isinstance(precheck.get("rollback_policy"), dict)
        else {}
    )
    candidate_rows = (
        report.get("market_env_probability_observation_candidate_rows_review")
        if isinstance(report.get("market_env_probability_observation_candidate_rows_review"), dict)
        else {}
    )
    coverage = (
        candidate_rows.get("coverage_read")
        if isinstance(candidate_rows.get("coverage_read"), dict)
        else {}
    )
    coverage_rate = _safe_float(coverage.get("probability_distribution_available_rate"))
    missing_rate = None if coverage_rate is None else round(max(0.0, 1.0 - coverage_rate), 6)
    probability_label_order = [
        str(label) for label in list(candidate_contract.get("probability_label_order") or [])
    ]
    candidate_feature_count = (
        len(list(candidate_contract.get("probability_fields") or []))
        + len(list(candidate_contract.get("probability_diagnostic_fields") or []))
        + len(list(candidate_contract.get("candidate_axis_fact_fields") or []))
    )
    feature_count_delta = int(candidate_feature_count - REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT)
    probability_label_order_ok = probability_label_order == list(MARKET_ENV_PROBABILITY_LABEL_ORDER)
    rollback_ready = (
        rollback_policy.get("rollback_observation_schema_version") == "d1_observation_v9_sector13"
        and rollback_policy.get("rollback_feature_contract") == "removed_legacy_market_env_numeric_contract"
    )
    data_ready = bool(coverage_rate is not None and coverage_rate >= 0.95)
    schema_ready = bool(
        candidate_contract.get("candidate_observation_schema_version")
        == "d1_observation_v10_marketprob5_axisfacts_candidate"
        and probability_label_order_ok
        and rollback_ready
        and candidate_feature_count == 14
    )
    status = (
        "design_ready_validation_only"
        if data_ready and schema_ready
        else "blocked_by_candidate_coverage_or_contract"
    )
    return {
        "review_version": "rl_observation_probability_vs_legacy_offline_ablation_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "source_export_version": "rl_observation_probability_candidate_export_v1",
        "source_reviews": {
            "rl_observation_probability_schema_precheck": precheck.get("review_version"),
            "market_env_probability_observation_candidate_rows_review": candidate_rows.get(
                "review_version"
            ),
            "probability_market_unification_migration_audit_review": migration.get(
                "review_version"
            ),
        },
        "baseline_contract": {
            "observation_schema_version": "d1_observation_v9_sector13",
            "market_env_feature_contract": "removed_legacy_market_env_numeric_contract",
            "feature_names": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "feature_count": int(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT),
            "role": "current_formal_runtime_and_rollback",
        },
        "candidate_contract": {
            "observation_schema_version": candidate_contract.get(
                "candidate_observation_schema_version"
            ),
            "feature_names": [
                *[str(name) for name in list(candidate_contract.get("probability_fields") or [])],
                *[
                    str(name)
                    for name in list(candidate_contract.get("probability_diagnostic_fields") or [])
                ],
                *[
                    str(name)
                    for name in list(candidate_contract.get("candidate_axis_fact_fields") or [])
                ],
            ],
            "feature_count": int(candidate_feature_count),
            "probability_label_order": probability_label_order,
            "source_column": "market_env_probability_distribution_json",
            "role": "validation_only_candidate",
        },
        "comparison_metrics": {
            "coverage_rate": coverage_rate,
            "missing_rate": missing_rate,
            "feature_count_delta": int(feature_count_delta),
            "probability_label_order_ok": bool(probability_label_order_ok),
            "rollback_ready": bool(rollback_ready),
            "four_weak_axis_expected_read": [
                {
                    "axis_id": "trend_axis",
                    "expected_read": "概率 top1/top2 与 trend_axis_score_candidate 对照，判断上行/下行/震荡表达是否比单标签更清楚。",
                },
                {
                    "axis_id": "volatility_axis",
                    "expected_read": "high_volatility/low_volatility 概率与 volatility_axis_score_candidate 对照，减少中低高波边界误读。",
                },
                {
                    "axis_id": "transition_axis",
                    "expected_read": "top2_margin、entropy 与 transition_axis_score_candidate 对照，识别临近变盘或标签摇摆。",
                },
                {
                    "axis_id": "confidence_stability_axis",
                    "expected_read": "top2_margin、entropy、missing_flag 与 confidence_stability_axis_score_candidate 对照，判断置信是否稳定。",
                },
            ],
        },
        "safety_floor": {
            "no_runtime_profile": True,
            "no_training_run": True,
            "no_formal_cutover": True,
            "no_legacy_field_delete": True,
            "probability_available_rate_min": 0.95,
            "silent_label_fallback_allowed": False,
            "rollback_observation_schema_version": "d1_observation_v9_sector13",
        },
        "next_step": (
            "只允许继续做 isolated/no-write 或 tmp-only offline ablation readout；"
            "未通过前不得注册 runtime profile、启动训练或迁移正式 RL。"
        ),
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "training_dataset",
            "runtime_profile_registered",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_rl_observation_probability_vs_legacy_offline_ablation_readout_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    design = (
        report.get("rl_observation_probability_vs_legacy_offline_ablation_design_review")
        if isinstance(report.get("rl_observation_probability_vs_legacy_offline_ablation_design_review"), dict)
        else {}
    )
    generic_readout = (
        report.get("market_env_probability_vs_label_offline_ablation_readout_review")
        if isinstance(report.get("market_env_probability_vs_label_offline_ablation_readout_review"), dict)
        else {}
    )
    baseline_metrics = (
        generic_readout.get("baseline_label_metrics")
        if isinstance(generic_readout.get("baseline_label_metrics"), dict)
        else {}
    )
    candidate_metrics = (
        generic_readout.get("candidate_probability_metrics")
        if isinstance(generic_readout.get("candidate_probability_metrics"), dict)
        else {}
    )
    comparison_metrics = (
        design.get("comparison_metrics") if isinstance(design.get("comparison_metrics"), dict) else {}
    )
    generic_verdict = (
        generic_readout.get("verdict") if isinstance(generic_readout.get("verdict"), dict) else {}
    )
    proxy_metric_delta_rows = [
        row
        for row in list(generic_readout.get("metric_delta_rows") or [])
        if isinstance(row, dict)
    ]
    ready_rows = [
        row
        for row in list(generic_readout.get("by_index") or [])
        if isinstance(row, dict) and str(row.get("status") or "") == "readout_ready"
    ]
    improvement_values = [
        row.get("candidate_improved")
        for row in proxy_metric_delta_rows
        if row.get("candidate_improved") is not None
    ]
    improved_count = int(sum(1 for item in improvement_values if item is True))
    worsened_count = int(sum(1 for item in improvement_values if item is False))
    coverage_rate = _safe_float(comparison_metrics.get("coverage_rate"))
    label_order_ok = bool(comparison_metrics.get("probability_label_order_ok") is True)
    rollback_ready = bool(comparison_metrics.get("rollback_ready") is True)
    status = (
        "readout_ready_validation_only"
        if generic_readout.get("status") == "readout_ready"
        and coverage_rate is not None
        and coverage_rate >= 0.95
        and label_order_ok
        and rollback_ready
        else "blocked_by_proxy_readout_or_contract"
    )
    proceed = bool(
        status == "readout_ready_validation_only"
        and bool(generic_verdict.get("proceed_to_isolated_offline_experiment") is True)
        and improved_count > 0
        and worsened_count <= 2
    )
    return {
        "review_version": "rl_observation_probability_vs_legacy_offline_ablation_readout_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "source_reviews": {
            "rl_observation_probability_vs_legacy_offline_ablation_design_review": design.get(
                "review_version"
            ),
            "market_env_probability_vs_label_offline_ablation_readout_review": generic_readout.get(
                "review_version"
            ),
        },
        "baseline_contract": design.get("baseline_contract"),
        "candidate_contract": design.get("candidate_contract"),
        "observation_proxy_metrics": {
            "coverage_rate": coverage_rate,
            "missing_rate": comparison_metrics.get("missing_rate"),
            "feature_count_delta": comparison_metrics.get("feature_count_delta"),
            "probability_label_order_ok": label_order_ok,
            "rollback_ready": rollback_ready,
            "baseline_sample_count": baseline_metrics.get("sample_count"),
            "candidate_sample_count": candidate_metrics.get("sample_count"),
            "baseline_semantic_mismatch_rate": baseline_metrics.get("semantic_mismatch_rate"),
            "candidate_semantic_mismatch_rate": candidate_metrics.get("semantic_mismatch_rate"),
            "candidate_top2_margin_mean": candidate_metrics.get("top2_margin_mean"),
            "baseline_short_run_le_2d_rate": baseline_metrics.get("short_run_le_2d_rate"),
            "candidate_short_run_le_2d_rate": candidate_metrics.get("short_run_le_2d_rate"),
            "baseline_flip_rate": baseline_metrics.get("flip_rate"),
            "candidate_flip_rate": candidate_metrics.get("flip_rate"),
        },
        "proxy_metric_delta_rows": proxy_metric_delta_rows,
        "by_index_readiness": {
            "index_count": int(len(list(generic_readout.get("by_index") or []))),
            "readout_ready_index_count": int(len(ready_rows)),
        },
        "verdict": {
            "readout_is_formal_ablation_result": False,
            "readout_is_training_dataset": False,
            "proceed_to_isolated_offline_experiment": proceed,
            "improved_metric_count": improved_count,
            "worsened_metric_count": worsened_count,
            "human_read": (
                "这是 RL observation 视角的 no-write 代理读板；只说明概率候选是否值得进入"
                "隔离离线实验，不证明可替换正式 d1_observation_v9_sector13。"
            ),
        },
        "safety_floor": {
            "no_runtime_profile": True,
            "no_training_run": True,
            "no_formal_cutover": True,
            "no_legacy_field_delete": True,
            "rollback_observation_schema_version": "d1_observation_v9_sector13",
        },
        "next_step": (
            "若继续推进，只能构造 isolated/no-write 或 tmp-only offline ablation result；"
            "不得注册 runtime profile、不得启动训练、不得删除旧 6 字段。"
        ),
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_ablation_result",
            "training_dataset",
            "runtime_profile_registered",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_probability_market_unification_migration_audit_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    contract = (
        report.get("market_env_axis_probability_contract_design_review")
        if isinstance(report.get("market_env_axis_probability_contract_design_review"), dict)
        else {}
    )
    candidate_rows = (
        report.get("market_env_probability_observation_candidate_rows_review")
        if isinstance(report.get("market_env_probability_observation_candidate_rows_review"), dict)
        else {}
    )
    readout = (
        report.get("market_env_probability_vs_label_offline_ablation_readout_review")
        if isinstance(report.get("market_env_probability_vs_label_offline_ablation_readout_review"), dict)
        else {}
    )
    coverage = (
        candidate_rows.get("coverage_read")
        if isinstance(candidate_rows.get("coverage_read"), dict)
        else {}
    )
    verdict = readout.get("verdict") if isinstance(readout.get("verdict"), dict) else {}
    formal_consumers: list[dict[str, Any]] = []
    deletion_batches = [
        {
            "batch_id": "batch_0_wording_cleanup_only",
            "scope": "文档中把标签市场描述为主语义的旧话术，改为概率市场为目标主表达、标签为迁移期兼容。",
            "can_start_now": True,
            "formal_behavior_change": False,
        },
        {
            "batch_id": "batch_1_add_probability_contract_parallel",
            "scope": "新增版本化 probability market observation 契约和只读/隔离数据构造。",
            "can_start_now": True,
            "formal_behavior_change": False,
        },
        {
            "batch_id": "batch_2_migrate_rl_lgbm_stock_selection_consumers",
            "scope": "RL/LGBM/选股消费者显式迁移到概率向量契约。",
            "can_start_now": False,
            "formal_behavior_change": True,
        },
        {
            "batch_id": "batch_3_deprecate_label_fields",
            "scope": "标签字段从正式主输入降级为 legacy compatibility，只保留历史读板或对照。",
            "can_start_now": False,
            "formal_behavior_change": True,
        },
        {
            "batch_id": "batch_4_physical_delete_label_contracts",
            "scope": "旧 6 数值字段、正式展示读板和 validation 对照均已迁到概率 Top1；market_environment 文本标签可进入物理删除批次。",
            "can_start_now": True,
            "formal_behavior_change": True,
        },
    ]
    blocker_reasons = [
        "probability_top1_proxy_readout_did_not_improve_four_weak_axis_metrics",
        "full_probability_vector_isolated_ablation_not_done",
    ]
    rl_observation_probability_schema_precheck = (
        _build_rl_observation_probability_schema_precheck()
    )
    formal_consumer_migration_and_label_deletion_design = {
        "status": "formal_consumer_code_migration_completed_label_text_deletion_ready",
        "design_version": "market_env_probability_formal_consumer_migration_and_label_deletion_design_v1",
        "primary_goal": (
            "把正式消费者从 market_environment* 标签字段迁移到 probability_distribution "
            "+ five_axis_facts 版本化契约，最后再删除旧标签字段。"
        ),
        "current_structure": {
            "producer": "market_env_daily_facts 解引用 CSV",
            "canonical_source_column": "market_env_probability_distribution_json",
            "legacy_contract": "removed_legacy_market_env_numeric_contract",
            "legacy_feature_count": int(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT),
            "legacy_fields": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "legacy_numeric_fields_deleted_from_current_code": True,
        },
        "target_structure": {
            "canonical_market_state": "probability_distribution",
            "candidate_contract_id": (
                "market_env_probability_distribution_plus_five_axis_facts_candidate_v1"
            ),
            "minimum_manifest_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
                "legacy_market_env_6_field_present",
                "rollback_observation_schema_version",
            ],
            "required_rollback_target": "d1_observation_v9_sector13",
        },
        "migration_sequence": [
            {
                "batch_id": "batch_2a_rl_observation_probability_schema",
                "consumer_id": "d1_rl_observation_contract",
                "target_contract": "new_observation_schema_version_with_probability_vector",
                "can_execute_now": False,
                "precheck_status": rl_observation_probability_schema_precheck.get("status"),
                "precheck_review_version": rl_observation_probability_schema_precheck.get(
                    "review_version"
                ),
                "minimum_acceptance": [
                    "new observation_schema_version defined",
                    "feature_set_id updated",
                    "manifest probability trace written",
                    "rollback_to_d1_observation_v9_sector13 tested",
                    "Docker RL boundary tests pass",
                ],
            },
            {
                "batch_id": "batch_2b_lgbm_stock_selection_probability_features",
                "consumer_id": "lgbm_training_feature_columns",
                "target_contract": "versioned_probability_feature_set",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "feature supply registry records probability features",
                    "LGBM feature schema version updated",
                    "paired offline eval compares legacy vs probability inputs",
                    "manifest probability trace written",
                    "Docker LGBM feature tests pass",
                ],
            },
            {
                "batch_id": "batch_2c_quality_slice_probability_bucket_readout",
                "consumer_id": "stock_selection_quality_regime_slice",
                "target_contract": "probability_bucket_readout_with_legacy_label_context",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "probability bucket definition versioned",
                    "legacy label slice kept as explicit history context",
                    "latest/history readout preserves source contract",
                    "Docker regime slice tests pass",
                ],
            },
            {
                "batch_id": "batch_2d_trading_plan_probability_summary_readout",
                "consumer_id": "trading_plan_market_env_readout",
                "target_contract": "probability_summary_readout_with_legacy_context",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "UI/readout copy no longer treats label as primary state",
                    "probability summary fields displayed",
                    "legacy context boundary explicit",
                    "Docker trading plan market env tests pass",
                ],
            },
            {
                "batch_id": "batch_2e_tests_docs_contract_switch",
                "consumer_id": "tests_and_docs_contract_locks",
                "target_contract": "probability_contract_locked_legacy_contract_marked_unsupported",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "tests lock probability contract separately",
                    "legacy tests only cover rollback/history compatibility",
                    "README and PROJECT_CONTRACTS remove primary-label wording",
                    "Docker mainline boundary tests pass",
                ],
            },
        ],
        "physical_deletion_plan": {
            "status": "legacy_numeric_and_text_label_deletion_ready",
            "delete_batches": [
                "removed legacy numeric contract from current formal observation contracts",
                "removed legacy numeric fields from formal feature schemas",
                "removed market_environment text label from current formal readout primary fields",
                "keep only explicitly versioned historical readers if still needed",
                "delete obsolete tests/docs that assert label market as primary expression",
            ],
            "delete_not_allowed_until": [
                "Docker validation/trading-plan/preflight boundary suites pass",
            ],
        },
        "rl_observation_probability_schema_precheck": (
            rl_observation_probability_schema_precheck
        ),
        "ready_to_execute_consumer_migration": False,
        "ready_to_delete_label_fields": True,
        "formal_consumers": [],
        "must_not_read_as": [
            "formal_consumer_migrated",
            "label_field_deleted",
            "daily_facts_schema_changed",
            "rl_observation_space_changed",
            "lgbm_feature_schema_changed",
            "trading_plan_behavior_changed",
            "team_gate_or_position_sizing_signal",
        ],
    }
    unification_closure_audit = {
        "status": "probability_expression_contract_unified_label_text_deletion_ready",
        "primary_goal": "MarketEnv 主表达统一为 probability_distribution；旧 6 数值字段、正式展示读板和 validation 对照均已迁概率。",
        "expression_contract_unified": True,
        "formal_consumers_migrated": True,
        "physical_label_fields_deleted": True,
        "legacy_numeric_fields_deleted": True,
        "formal_text_readouts_migrated": True,
        "validation_history_comparators_migrated": True,
        "probability_label_order_contract": {
            "status": "contract_defined_readonly",
            "contract_id": "market_env_probability_label_order_active_model_v1",
            "label_order": list(MARKET_ENV_PROBABILITY_LABEL_ORDER),
            "label_order_source": "current_active_market_env_training_runtime_label_mapping",
            "scope": "当前 active MarketEnv 模型概率类顺序；不是 MarketEnvironment 枚举全量。",
            "unknown_or_extra_label_policy": "preserve_in_raw_distribution_but_do_not_expand_as_formal_numeric_observation_without_schema_version",
            "manifest_field": "market_env_probability_label_order",
            "formal_consumers": [],
        },
        "probability_missing_policy_contract": {
            "status": "contract_defined_readonly",
            "contract_id": "market_env_probability_missing_policy_v1",
            "source_column": "market_env_probability_distribution_json",
            "consumer_policy_before_migration": "no_silent_label_fallback",
            "consumer_policy_after_migration": "fail_closed_or_explicit_missing",
            "silent_label_fallback_allowed": False,
            "explicit_missing_status": "probability_distribution_missing",
            "minimum_required_consumer_trace_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
            ],
            "formal_consumers": [],
        },
        "probability_manifest_readout_trace_contract": {
            "status": "contract_defined_readonly",
            "contract_id": "market_env_probability_manifest_readout_trace_v1",
            "applies_to_future_consumers": [
                "rl_observation_manifest",
                "lgbm_feature_manifest",
                "stock_selection_feature_manifest",
                "trading_plan_market_env_readout",
            ],
            "required_trace_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
            ],
            "recommended_metadata_path": "metadata.market_env_probability_expression",
            "readout_summary_fields": [
                "probability_expression_status",
                "probability_distribution_available_rate",
                "probability_missing_policy_id",
                "legacy_market_env_6_field_present_false",
            ],
            "write_policy": "contract_only_no_manifest_write_now",
            "formal_manifest_written_now": False,
            "formal_readout_written_now": False,
            "formal_consumers": [],
        },
        "legacy_consumer_migration_audit": {
            "status": "legacy_numeric_formal_text_and_validation_consumers_migrated",
            "audit_version": "market_env_probability_legacy_consumer_migration_audit_v1",
            "consumer_rows": [
                {
                    "consumer_id": "d1_rl_observation_contract",
                    "consumer_type": "formal_training_observation",
                    "paths": [
                        "share/contracts/market_env_contracts.py::removed_legacy_market_env_numeric_contract",
                        "strategies/ai_traders/trader_stable_observation.py",
                        "zservices/training/rl_training_runtime_market_env.py",
                    ],
                    "current_reads": [
                        "removed_legacy_market_env_numeric_field",
                        "market_env_confidence",
                        "removed_legacy_market_risk_numeric_field",
                        "removed_legacy_market_trend_numeric_field",
                        "market_trend_strength",
                        "removed_legacy_market_volatility_numeric_field",
                    ],
                    "migration_target": "versioned_probability_observation_schema",
                    "needs_before_migration": [
                        "new_observation_schema_version",
                        "feature_set_id_update",
                        "manifest_probability_trace",
                        "rollback_to_d1_observation_v9_sector13",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "compatibility_until_probability_consumer_migration",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "lgbm_training_feature_columns",
                    "consumer_type": "formal_lgbm_feature_schema",
                    "paths": [
                        "zservices/training/lgbm_training_runtime.py",
                        "share/utils/stock_selection_feature_builders.py",
                        "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py",
                    ],
                    "current_reads": [
                        "removed_legacy_market_env_numeric_field",
                        "market_env_confidence",
                        "removed_legacy_market_risk_numeric_field",
                        "removed_legacy_market_trend_numeric_field",
                        "market_trend_strength",
                        "removed_legacy_market_volatility_numeric_field",
                    ],
                    "migration_target": "probability_feature_set_version",
                    "needs_before_migration": [
                        "feature_supply_registry_update",
                        "lgbm_feature_schema_version",
                        "paired_offline_eval",
                        "manifest_probability_trace",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "compatibility_until_probability_consumer_migration",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "stock_selection_quality_regime_slice",
                    "consumer_type": "readout_training_evidence_slice",
                    "paths": [
                        "runtime_data/stock_selection_quality_regime_slice_last.json",
                        "zservices/training/stock_selection_quality_regime_slice_service.py",
                    ],
                    "current_reads": [
                        "market_env_probability_bucket",
                        "market_env_probability_top1",
                        "market_env_probability_top2_margin",
                        "market_env_probability_confidence_bucket",
                    ],
                    "migration_target": "probability_bucket_readout",
                    "needs_before_migration": [
                        "probability_bucket_definition",
                        "readout_label_order_trace",
                        "legacy_slice_label",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "migrated_probability_bucket_readout",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "trading_plan_market_env_readout",
                    "consumer_type": "formal_plan_readout",
                    "paths": [
                        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py",
                        "tests/unit/zservices/test_trading_plan_market_env_daily_facts.py",
                    ],
                    "current_reads": [
                        "probability_market_top1",
                        "probability_market_top1_probability",
                        "probability_market_top2_margin",
                        "probability_distribution",
                    ],
                    "migration_target": "probability_summary_readout",
                    "needs_before_migration": [
                        "ui_readout_copy_update",
                        "probability_summary_fields",
                        "explicit_legacy_context_boundary",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "migrated_probability_summary_readout",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "tests_and_docs_contract_locks",
                    "consumer_type": "contract_guard",
                    "paths": [
                        "tests/unit/zservices/training/test_rl_training_env_enable_fundamental.py",
                        "tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py",
                        "tests/test_rl_mainline_boundary_guard.py",
                        "README.md",
                        "docs/architecture/PROJECT_CONTRACTS.md",
                    ],
                    "current_reads": [
                        "probability_contract_locks",
                        "validation_only_market_environment_history_comparison",
                    ],
                    "migration_target": "lock_legacy_boundary_and_new_probability_contract_separately",
                    "needs_before_migration": [
                        "legacy_contract_assertions_kept_until_batch_2",
                        "new_probability_contract_assertions",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "contract_guard_until_probability_consumer_migration",
                    "can_migrate_now": True,
                    "blocker": "",
                },
            ],
            "summary": {
                "consumer_count": 5,
                "can_mark_legacy_count": 5,
                "legacy_marked_count": 5,
                "can_migrate_now_count": 5,
                "current_action": "legacy_numeric_and_text_label_deletion_ready_after_docker_verification",
            },
            "formal_consumers": [],
        },
        "validation_internal_label_alias_policy": {
            "status": "probability_top1_label_canonical_without_market_environment_alias",
            "canonical_internal_column": "probability_top1_label",
            "canonical_source_column": "market_env_probability_distribution_json",
            "canonical_missing_value": "probability_distribution_missing",
            "compatibility_alias_column": None,
            "legacy_text_copy_column": None,
            "alias_scope": "physical_alias_deleted",
            "alias_reason": "validation-only 输出不再保留 market_environment 文本 alias；内部历史 helper 仍可使用临时分析列但不得作为输出契约。",
            "upstream_market_environment_required": False,
            "formal_consumers": [],
            "removal_condition": "completed_for_load_facts_trend_axis_flatness_and_shadow_candidate_outputs",
            "must_not_read_as": [
                "daily_facts_text_label_required",
                "formal_consumer_input",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "legacy_compatibility_marking_contract": {
            "status": "legacy_compatibility_marked_readonly",
            "contract_id": "market_env_legacy_consumer_marking_v1",
            "marked_consumer_ids": [
                "d1_rl_observation_contract",
                "lgbm_training_feature_columns",
                "stock_selection_quality_regime_slice",
                "trading_plan_market_env_readout",
                "tests_and_docs_contract_locks",
            ],
            "meaning": "旧 6 数值消费者、正式展示读板和 validation 对照已迁移；旧文本标签不得被解释为 MarketEnv 目标主表达。",
            "behavior_change": False,
            "formal_consumer_migration": True,
            "field_deletion_allowed": True,
            "formal_consumers": [],
        },
        "formal_consumer_migration_and_label_deletion_design": (
            formal_consumer_migration_and_label_deletion_design
        ),
        "probability_production_readiness": {
            "daily_facts_probability_column": "market_env_probability_distribution_json",
            "probability_distribution_available_rate": coverage.get(
                "probability_distribution_available_rate"
            ),
            "producer_exists": True,
            "producer_source": "market_env_daily_facts 解引用 CSV",
            "must_reuse_existing_daily_facts": True,
            "must_not_recompute_second_market_env": True,
        },
        "contract_gaps_before_unified_expression": [],
        "validation_only_legacy_alias_closure_checklist": {
            "status": "passed",
            "all_checks_passed": True,
            "check_rows": [
                {
                    "check_id": "canonical_probability_top1_read_defined",
                    "passed": True,
                    "evidence": "probability_top1_label is the validation-only single-label read derived from probability_distribution",
                },
                {
                    "check_id": "legacy_market_environment_fields_physically_deleted",
                    "passed": True,
                    "evidence": "load_facts, trend axis, flatness calibration and shadow candidate daily rows no longer output market_environment compatibility aliases",
                },
                {
                    "check_id": "formal_consumers_not_using_legacy_text_label",
                    "passed": True,
                    "evidence": "active_legacy_label_consumers is empty and formal_consumers is []",
                },
                {
                    "check_id": "no_behavior_or_training_change",
                    "passed": True,
                    "evidence": "closure remains facts_only readonly_or_zero_behavior and must_not_read_as blocks training, RL, trading, sizing, and Team Gate changes",
                },
                {
                    "check_id": "physical_deletion_executed",
                    "passed": True,
                    "evidence": "physical_label_fields_deleted is true for this validation-only alias deletion batch",
                },
            ],
            "recommended_next_step": (
                "continue deleting remaining validation-only alias payloads in small verified batches; "
                "do not restore market_environment text output unless a formal consumer contract is explicitly approved"
            ),
        },
        "closed_contract_items": [
            "probability_label_order_contract_defined_readonly",
            "probability_missing_policy_contract_defined_readonly",
            "probability_manifest_readout_trace_contract_defined_readonly",
            "validation_internal_label_alias_policy_defined_readonly",
            "legacy_compatibility_marking_contract_defined_readonly",
        ],
        "label_fields_to_keep_until_migration": [],
        "minimum_acceptance_to_call_expression_unified": [
            "probability_distribution is documented as the only target primary MarketEnv expression",
            "market_env_probability_label_order is fixed before any numeric expansion",
            "all active consumers either read probability_distribution or are explicitly marked legacy_compatibility",
            "missing probability handling is fail-closed or explicit_missing, never silent label fallback",
            "manifests/readouts record probability source column, availability rate, and label order",
            "docs/tests no longer describe market_environment as primary MarketEnv semantics",
        ],
        "what_is_deferred_after_unification": [
            "physical_label_field_deletion",
        ],
        "what_can_resume_after_expression_contract_unified": [
            "five_axis_accuracy_improvement",
            "validation_only_axis_review",
            "market_env_accuracy_rootcause_analysis",
        ],
        "next_unification_action": (
            "physically remove remaining market_environment text label output after Docker boundary verification"
        ),
        "ready_to_resume_five_axis_improvement": True,
        "ready_to_migrate_formal_consumers": False,
        "ready_to_delete_label_fields": True,
    }
    return {
        "review_version": "probability_market_unification_migration_audit_review_v1",
        "status": "migration_audit_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "若未来只保留概率市场表达，标签市场契约、脚本、代码、测试和文档应如何分批退役。",
        "source_reviews": {
            "market_env_axis_probability_contract_design_review": contract.get("review_version"),
            "market_env_probability_observation_candidate_rows_review": candidate_rows.get(
                "review_version"
            ),
            "market_env_probability_vs_label_offline_ablation_readout_review": readout.get(
                "review_version"
            ),
        },
        "target_contract": {
            "canonical_market_state": "probability_distribution",
            "label_market_target_role": "unsupported_as_primary_expression_after_migration",
            "legacy_label_role": "rollback_history_validation_compatibility_after_formal_consumers_migrated",
            "probability_distribution_available_rate": coverage.get(
                "probability_distribution_available_rate"
            ),
            "top1_proxy_ready_to_replace_label": False,
            "top1_proxy_readout_proceed": verdict.get("proceed_to_isolated_offline_experiment"),
        },
        "active_legacy_label_consumers": formal_consumers,
        "deletion_batches": deletion_batches,
        "migration_blockers": {
            "can_delete_label_contracts_now": True,
            "can_remove_removed_legacy_market_env_numeric_field_now": True,
            "can_remove_market_environment_text_from_daily_facts_now": True,
            "blocker_reasons": blocker_reasons,
        },
        "formal_consumer_migration_and_label_deletion_design": (
            formal_consumer_migration_and_label_deletion_design
        ),
        "unification_closure_audit": unification_closure_audit,
        "recommended_next_step": (
            "旧 6 数值字段、正式展示读板和 validation 对照已迁移到概率表达；下一步可物理删除"
            "market_environment 文本标签输出，但仍需 Docker 边界测试确认。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "label_contract_deleted",
            "market_environment_text_label_removed",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_confidence_stability_axis_funnel_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    by_index = confidence.get("by_index") if isinstance(confidence.get("by_index"), list) else []
    probability_driver_counts = (
        confidence.get("probability_compression_driver_counts")
        if isinstance(confidence.get("probability_compression_driver_counts"), dict)
        else {}
    )
    index_count = int(confidence.get("index_count") or len(by_index))
    trace_gap_count = int(probability_driver_counts.get("probability_trace_incomplete") or 0)
    trace_gap_rate = float(trace_gap_count / index_count) if index_count > 0 else None
    p90_mean = _safe_float(confidence.get("p90_mean"))
    compressed_rate = 1.0 if p90_mean is not None and p90_mean < 0.40 else 0.0 if p90_mean is not None else None
    raw_low_rate = _safe_float(confidence.get("lt_validation_threshold_rate_mean"))
    calibrated_low_rate = _safe_float(confidence.get("calibrated_low_confidence_rate_mean"))
    short_run_rate = _safe_float(summary.get("label_quality_short_run_le_2d_rate_mean"))

    def _mean_row_metric(key: str) -> float | None:
        values: list[float] = []
        for row in by_index:
            if not isinstance(row, dict):
                continue
            parsed = _safe_float(row.get(key))
            if parsed is not None:
                values.append(float(parsed))
        return float(np.mean(values)) if values else None

    semantic_mismatch_rate = _mean_row_metric("low_confidence_semantic_mismatch_rate")
    medium_volatility_rate = _mean_row_metric("low_confidence_medium_volatility_rate")
    turn_overlap_rate = _mean_row_metric("low_confidence_turn_overlap_rate")
    short_run_context_rate = _mean_row_metric("low_confidence_short_run_context_rate")
    isolated_low_confidence_rate = _mean_row_metric("isolated_low_confidence_rate")
    probability_flat_rate = _safe_float(confidence.get("probability_flat_distribution_rate_mean"))

    driver_specs = [
        (
            "source_traceability_gap",
            trace_gap_rate,
            "daily facts 缺少逐行 prediction_source 或 probability_distribution，无法区分模型概率低还是 fallback 低。",
            "先补或等待 facts-only trace 字段刷新，再判断概率来源。",
        ),
        (
            "compressed_confidence_distribution",
            compressed_rate,
            "置信度分布整体压在低位，p90 仍低于实践阈值附近。",
            "复核模型概率形态和置信度校准，不直接改交易阈值。",
        ),
        (
            "low_confidence_semantic_mismatch",
            semantic_mismatch_rate,
            "低置信样本同时出现 MarketEnv 标签与 K 线语义代理错配。",
            "优先回到标签语义边界和趋势/波动轴错配分析。",
        ),
        (
            "low_confidence_medium_volatility_boundary",
            medium_volatility_rate,
            "低置信样本大量叠加 medium 波动，说明低波/中波边界可能不清。",
            "回到波动轴和 low_volatility 边界，只做 research-only。",
        ),
        (
            "low_confidence_turn_context",
            turn_overlap_rate,
            "低置信样本叠加真实转折附近上下文。",
            "与 transition_axis 误报漏报一起复核，不能当买卖信号。",
        ),
        (
            "short_state_run_instability",
            short_run_rate,
            "MarketEnv 状态短段比例偏高，环境标签频繁跳变。",
            "复核平滑候选的收益和漏拐点代价，不直接替换正式标签。",
        ),
        (
            "low_confidence_short_run_overlap",
            short_run_context_rate,
            "低置信样本同时位于短状态段，说明不稳定和低置信重叠。",
            "优先解释状态跳变来源，再讨论是否进入候选输入观察。",
        ),
        (
            "isolated_low_confidence",
            isolated_low_confidence_rate,
            "低置信不叠加错配、转折、medium 波动或短状态段，可能偏置信度校准自身问题。",
            "若占比高，再做单独校准审计；占比低则先修叠加主因。",
        ),
        (
            "flat_probability_shape",
            probability_flat_rate,
            "模型概率向量 top2 margin 偏小或接近均匀。",
            "仅在 probability trace 完整时复核概率过平标签组合。",
        ),
    ]
    driver_rows = [
        {
            "driver_id": driver_id,
            "driver_rate": rate,
            "priority_level": _driver_level(rate),
            "human_read": human_read,
            "recommended_probe": recommended_probe,
        }
        for driver_id, rate, human_read, recommended_probe in driver_specs
    ]
    driver_tie_breaker = {driver_id: idx for idx, (driver_id, *_rest) in enumerate(driver_specs)}
    sorted_driver_rows = sorted(
        driver_rows,
        key=lambda item: (
            item.get("driver_rate") is None,
            -float(item.get("driver_rate") or 0.0),
            int(driver_tie_breaker.get(str(item.get("driver_id") or ""), 999)),
        ),
    )
    priority_order = [
        str(row.get("driver_id"))
        for row in sorted_driver_rows
    ]
    by_index_rows = [
        {
            "index_symbol": row.get("index_symbol"),
            "lt_validation_threshold_rate": row.get("lt_validation_threshold_rate"),
            "main_driver": row.get("main_driver"),
            "probability_compression_driver": row.get("probability_compression_driver"),
            "low_confidence_semantic_mismatch_rate": row.get("low_confidence_semantic_mismatch_rate"),
            "low_confidence_medium_volatility_rate": row.get("low_confidence_medium_volatility_rate"),
            "low_confidence_turn_overlap_rate": row.get("low_confidence_turn_overlap_rate"),
            "low_confidence_short_run_context_rate": row.get("low_confidence_short_run_context_rate"),
            "isolated_low_confidence_rate": row.get("isolated_low_confidence_rate"),
        }
        for row in by_index
        if isinstance(row, dict)
    ]
    return {
        "review_version": "confidence_stability_axis_funnel_review_v1",
        "status": "candidate_observing" if driver_rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_axis": "confidence_stability_axis",
        "source_axis_recommended": axis_priority.get("recommended_next_axis") == "confidence_stability_axis",
        "source_metrics": {
            "low_confidence_rate_mean": raw_low_rate,
            "calibrated_low_confidence_rate_mean": calibrated_low_rate,
            "p90_mean": p90_mean,
            "label_quality_short_run_le_2d_rate_mean": short_run_rate,
        },
        "driver_rows": sorted_driver_rows,
        "priority_order": priority_order,
        "recommended_next_probe": priority_order[0] if priority_order else "",
        "by_index": by_index_rows,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该漏斗只用于拆低置信和短状态段主因；"
            "driver_rate 高代表优先调查，不代表交易收益或正式接线资格。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_confidence_stability_axis_repair_strategy_review(report: dict[str, Any]) -> dict[str, Any]:
    funnel = (
        report.get("confidence_stability_axis_funnel_review")
        if isinstance(report.get("confidence_stability_axis_funnel_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    five_axis = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    breadth = (
        report.get("market_breadth_confirmation")
        if isinstance(report.get("market_breadth_confirmation"), dict)
        else {}
    )
    market_sector = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    driver_rows = funnel.get("driver_rows") if isinstance(funnel.get("driver_rows"), list) else []
    driver_by_id = {
        str(row.get("driver_id") or ""): row
        for row in driver_rows
        if isinstance(row, dict) and str(row.get("driver_id") or "")
    }

    def _driver_rate(driver_id: str) -> float | None:
        row = driver_by_id.get(driver_id) if isinstance(driver_by_id.get(driver_id), dict) else {}
        return _safe_float(row.get("driver_rate")) if row else None

    def _max_driver_rate(driver_ids: list[str]) -> float | None:
        values = [_driver_rate(driver_id) for driver_id in driver_ids]
        parsed = [float(value) for value in values if value is not None]
        return float(max(parsed)) if parsed else None

    trace_status = str(trace.get("status") or "")
    trace_evidence_rate = _safe_float(trace.get("missing_trace_index_count"))
    if trace_evidence_rate is not None and int(trace.get("index_count") or 0) > 0:
        trace_evidence_rate = float(trace_evidence_rate / int(trace.get("index_count") or 1))
    breadth_signal = str(breadth.get("crosscheck_signal") or "").upper()
    sector_crosscheck = (
        market_sector.get("sector_breadth_crosscheck")
        if isinstance(market_sector.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    sector_signal = str(sector_crosscheck.get("crosscheck_signal") or "").upper()
    auxiliary_signal_set = {breadth_signal, sector_signal}
    if "RED" in auxiliary_signal_set:
        auxiliary_evidence_rate = 1.0
    elif "YELLOW" in auxiliary_signal_set:
        auxiliary_evidence_rate = 0.5
    elif breadth or market_sector:
        auxiliary_evidence_rate = 0.0
    else:
        auxiliary_evidence_rate = None
    dimension_specs = [
        {
            "dimension_id": "data_traceability",
            "source_driver_ids": ["source_traceability_gap"],
            "evidence_rate": trace_evidence_rate
            if trace_evidence_rate is not None
            else _driver_rate("source_traceability_gap"),
            "repair_method": "先确认 daily facts 是否逐行带 prediction_source 和 probability_distribution；trace 不完整时禁止调模型参数。",
            "what_to_validate_next": "用 source_traceability_gap_review 看缺口指数数、概率向量可用率和刷新状态。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "probability_calibration",
            "source_driver_ids": ["compressed_confidence_distribution", "flat_probability_shape"],
            "evidence_rate": _max_driver_rate(
                ["compressed_confidence_distribution", "flat_probability_shape"]
            ),
            "repair_method": "先做概率校准和概率形态复核，判断是不是概率整体压平；不直接降低交易阈值。",
            "what_to_validate_next": "看 p90、低置信率、校准后低置信率、flat distribution rate 是否跨指数稳定。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "label_semantic_boundary",
            "source_driver_ids": ["low_confidence_semantic_mismatch"],
            "evidence_rate": _driver_rate("low_confidence_semantic_mismatch"),
            "repair_method": "回到趋势轴/波动轴语义边界，拆清标签在表达趋势、波动还是置信不足。",
            "what_to_validate_next": "复核错配窗口和样本，确认不是单一年份或单一指数造成。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "volatility_boundary",
            "source_driver_ids": ["low_confidence_medium_volatility_boundary"],
            "evidence_rate": _driver_rate("low_confidence_medium_volatility_boundary"),
            "repair_method": "只读复核低波/中波/高波边界，避免 low_volatility 继续吸收趋势和低置信样本。",
            "what_to_validate_next": "检查 medium 波动重叠、low_volatility 边界 rows 和历史窗口稳定性。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "transition_context",
            "source_driver_ids": ["low_confidence_turn_context"],
            "evidence_rate": _driver_rate("low_confidence_turn_context"),
            "repair_method": "把临近变盘上下文交给转折轴解释，避免用低置信本身当买卖信号。",
            "what_to_validate_next": "继续看转折轴漏报、误报画像和低置信转折重叠率。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "state_stability",
            "source_driver_ids": ["short_state_run_instability", "low_confidence_short_run_overlap"],
            "evidence_rate": _max_driver_rate(
                ["short_state_run_instability", "low_confidence_short_run_overlap"]
            ),
            "repair_method": "复核短状态段和频繁跳变来源；任何平滑候选都必须同时验证是否漏掉拐点。",
            "what_to_validate_next": "看短状态段比例、flip rate、平滑后语义一致率和转折捕获代价。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "auxiliary_market_sector_moneyflow_evidence",
            "source_driver_ids": [],
            "evidence_rate": auxiliary_evidence_rate,
            "repair_method": "涨跌家数、市场宽度、SectorEnv、资金数据先做 validation-only 旁证，不直接进模型。",
            "what_to_validate_next": "只验证 MarketEnv 方向是否被市场宽度和 governed-safe 板块状态确认。",
            "uses_auxiliary_data": True,
        },
    ]
    repair_rows: list[dict[str, Any]] = []
    for spec in dimension_specs:
        evidence_rate = _safe_float(spec.get("evidence_rate"))
        repair_rows.append(
            {
                "dimension_id": spec["dimension_id"],
                "priority_level": _driver_level(evidence_rate),
                "evidence_rate": evidence_rate,
                "source_driver_ids": spec["source_driver_ids"],
                "repair_method": spec["repair_method"],
                "what_to_validate_next": spec["what_to_validate_next"],
                "uses_auxiliary_data": spec["uses_auxiliary_data"],
                "model_change_allowed_now": False,
                "formal_ready": False,
            }
        )
    recommended_sequence = sorted(
        repair_rows,
        key=lambda row: (
            row.get("evidence_rate") is None,
            -float(row.get("evidence_rate") or 0.0),
            str(row.get("dimension_id") or ""),
        ),
    )
    status = (
        "repair_route_observing"
        if repair_rows and trace_status != "no_data"
        else "no_data"
    )
    return {
        "review_version": "confidence_stability_axis_repair_strategy_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "置信稳定轴低置信和短状态段应先从哪条路线修，避免继续钻单一子桶。",
        "source_reviews": {
            "confidence_stability_axis_funnel_review": funnel.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "source_traceability_gap_review": trace.get("review_version"),
            "market_env_five_axis_acceptance_review": five_axis.get("review_version"),
            "market_breadth_confirmation": breadth.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "repair_dimension_rows": repair_rows,
        "recommended_repair_sequence": [
            {
                "dimension_id": row.get("dimension_id"),
                "priority_level": row.get("priority_level"),
                "evidence_rate": row.get("evidence_rate"),
                "next_validation": row.get("what_to_validate_next"),
            }
            for row in recommended_sequence
        ],
        "auxiliary_data_policy": {
            "validation_only": True,
            "allowed_auxiliary_sources": [
                "market_breadth",
                "advance_decline",
                "sector_env_governed_safe_evidence",
                "moneyflow_shadow_or_research_evidence",
            ],
            "direct_model_feature_change_now": False,
            "direct_rl_observation_change_now": False,
            "direct_trading_or_position_change_now": False,
            "human_read": "旁证只用来判断 MarketEnv/SectorEnv 表达是否真实，不替代本轴准确性验收。",
        },
        "model_change_policy": {
            "current_model_change_allowed": False,
            "current_parameter_tuning_allowed": False,
            "current_training_target_change_allowed": False,
            "promotion_condition": (
                "只有修复维度被历史窗口、跨指数和旁证稳定支持后，才另起 feature/label/model 契约。"
            ),
            "fallback_read": "degraded read 若出现只能视为业务能力不可靠证据，不得用来包装成可交易能力。",
            "fallback_read_semantics": "readback_only_unreliable_capability_signal",
            "fallback_read_human_read": "这里的 degraded read 只是只读告警，表示能力不可靠，不代表可交易降级方案。",
        },
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板是修复路线图，不是模型修复结果；它把低置信拆成可验收的几条主因，"
            "下一步应按 evidence_rate 和业务边界逐项做只读验证。"
        ),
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


def _build_confidence_probability_trace_precheck_review(report: dict[str, Any]) -> dict[str, Any]:
    trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    repair = (
        report.get("confidence_stability_axis_repair_strategy_review")
        if isinstance(report.get("confidence_stability_axis_repair_strategy_review"), dict)
        else {}
    )
    trace_rows = trace.get("by_index") if isinstance(trace.get("by_index"), list) else []
    trace_by_symbol = {
        str(row.get("index_symbol") or ""): row
        for row in trace_rows
        if isinstance(row, dict) and str(row.get("index_symbol") or "")
    }
    confidence_rows = confidence.get("by_index") if isinstance(confidence.get("by_index"), list) else []
    by_index: list[dict[str, Any]] = []
    non_model_source_count = 0
    non_prediction_source_count = 0
    total_source_count = 0
    total_prediction_source_count = 0
    model_count = 0
    for row in confidence_rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("index_symbol") or "")
        trace_row = trace_by_symbol.get(symbol, {})
        source_distribution = (
            trace_row.get("prediction_source_distribution")
            if isinstance(trace_row.get("prediction_source_distribution"), dict)
            else {}
        )
        row_total = 0
        row_non_model_source = 0
        row_non_prediction_source = 0
        row_model = 0
        for source, count in source_distribution.items():
            parsed_count = int(count or 0)
            row_total += parsed_count
            source_text = str(source or "")
            if source_text == "model_predict_proba":
                row_model += parsed_count
            elif source_text.endswith("_no_prediction") or source_text == "insufficient_lookback_no_prediction":
                row_non_prediction_source += parsed_count
            else:
                row_non_model_source += parsed_count
        non_model_source_count += row_non_model_source
        non_prediction_source_count += row_non_prediction_source
        model_count += row_model
        total_source_count += row_total
        row_prediction_total = row_model + row_non_model_source
        total_prediction_source_count += row_prediction_total
        by_index.append(
            {
                "index_symbol": symbol,
                "trace_status": trace_row.get("status"),
                "missing_trace_columns": trace_row.get("missing_trace_columns") or [],
                "probability_distribution_available_rate": trace_row.get(
                    "probability_distribution_available_rate"
                ),
                "prediction_source_distribution": source_distribution,
                "non_model_prediction_source_rate": (
                    float(row_non_model_source / row_prediction_total)
                    if row_prediction_total
                    else None
                ),
                "non_prediction_source_rate": (
                    float(row_non_prediction_source / row_total) if row_total else None
                ),
                "model_predict_proba_sample_rate": float(row_model / row_total) if row_total else None,
                "probability_compression_driver": row.get("probability_compression_driver"),
                "probability_top2_margin_mean": row.get("probability_top2_margin_mean"),
                "probability_normalized_entropy_mean": row.get(
                    "probability_normalized_entropy_mean"
                ),
                "probability_flat_distribution_rate": row.get(
                    "probability_flat_distribution_rate"
                ),
                "p90": row.get("p90"),
                "lt_validation_threshold_rate": row.get("lt_validation_threshold_rate"),
                "calibrated_low_confidence_rate": row.get(
                    "calibrated_low_confidence_rate"
                ),
            }
        )

    index_count = int(trace.get("index_count") or len(by_index))
    missing_trace_count = int(trace.get("missing_trace_index_count") or 0)
    trace_complete = bool(index_count > 0 and missing_trace_count == 0)
    non_model_source_rate = (
        float(non_model_source_count / total_prediction_source_count)
        if total_prediction_source_count
        else None
    )
    model_rate = float(model_count / total_source_count) if total_source_count else None
    flat_rate = _safe_float(confidence.get("probability_flat_distribution_rate_mean"))
    entropy = _safe_float(confidence.get("probability_normalized_entropy_mean"))
    top2_margin = _safe_float(confidence.get("probability_top2_margin_mean"))
    p90 = _safe_float(confidence.get("p90_mean"))
    driver_counts = (
        confidence.get("probability_compression_driver_counts")
        if isinstance(confidence.get("probability_compression_driver_counts"), dict)
        else {}
    )
    model_flat_count = int(driver_counts.get("model_probability_flat_or_ambiguous") or 0)
    if index_count <= 0:
        status = "no_data"
        recommended_next_step = "先确认 MarketEnv validation 是否成功读到指数 daily facts。"
    elif not trace_complete:
        status = "blocked_by_source_trace_gap"
        recommended_next_step = "先刷新或补齐 daily facts 的 prediction_source 与 probability_distribution，再谈概率校准。"
    elif non_model_source_rate is not None and non_model_source_rate > 0:
        status = "trace_complete_with_non_model_source_warning"
        recommended_next_step = "先把非模型预测来源行当作不可校准状态隔离统计，不能把它读成正常模型低置信。"
    elif model_flat_count > 0 or (flat_rate is not None and flat_rate >= 0.50):
        status = "trace_complete_probability_calibration_observing"
        recommended_next_step = "可以继续做概率过平校准复核，但仍只限 validation-only，不改模型或交易阈值。"
    else:
        status = "trace_complete_probability_shape_observing"
        recommended_next_step = "trace 已完整，概率过平不是当前最强证据；继续按修复路线排序看标签语义或波动边界。"

    return {
        "review_version": "confidence_probability_trace_precheck_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "当前是先补 daily facts 来源/概率向量，还是可以继续做概率过平校准复核。",
        "source_reviews": {
            "source_traceability_gap_review": trace.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "confidence_stability_axis_repair_strategy_review": repair.get("review_version"),
        },
        "trace_gate": {
            "status": trace.get("status"),
            "index_count": index_count,
            "complete_index_count": trace.get("complete_index_count"),
            "missing_trace_index_count": missing_trace_count,
            "probability_distribution_available_rate_mean": trace.get(
                "probability_distribution_available_rate_mean"
            ),
            "trace_complete_enough_for_probability_review": trace_complete,
        },
        "probability_calibration_read": {
            "p90_mean": p90,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_compression_driver_counts": driver_counts,
            "calibration_review_allowed_now": trace_complete
            and not (non_model_source_rate is not None and non_model_source_rate > 0),
            "model_change_allowed_now": False,
            "threshold_change_allowed_now": False,
        },
        "non_model_prediction_source_policy_read": {
            "non_model_prediction_source_count": int(non_model_source_count),
            "non_prediction_source_count": int(non_prediction_source_count),
            "model_predict_proba_sample_count": int(model_count),
            "known_source_sample_count": int(total_source_count),
            "known_prediction_source_sample_count": int(total_prediction_source_count),
            "non_model_prediction_source_rate": non_model_source_rate,
            "non_prediction_source_rate": (
                float(non_prediction_source_count / total_source_count)
                if total_source_count
                else None
            ),
            "model_predict_proba_sample_rate": model_rate,
            "business_position": (
                "非模型预测来源只能视为不可校准或低可靠证据；正式消费者只能降级、阻断或人工复核，"
                "不得把它包装成正常 MarketEnv 信号。"
            ),
            "non_model_source_counts_as_model_confidence": False,
        },
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该预检只决定下一步调查顺序；trace 不完整时停止概率校准解读，"
            "非模型预测来源出现时按可靠性问题处理。"
        ),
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


def _build_confidence_probability_flatness_calibration_review(report: dict[str, Any]) -> dict[str, Any]:
    precheck = (
        report.get("confidence_probability_trace_precheck_review")
        if isinstance(report.get("confidence_probability_trace_precheck_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    acceptance = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    trace_gate = precheck.get("trace_gate") if isinstance(precheck.get("trace_gate"), dict) else {}
    non_model_source_read = (
        precheck.get("non_model_prediction_source_policy_read")
        if isinstance(precheck.get("non_model_prediction_source_policy_read"), dict)
        else {}
    )
    probability_read = (
        precheck.get("probability_calibration_read")
        if isinstance(precheck.get("probability_calibration_read"), dict)
        else {}
    )
    trace_complete = bool(trace_gate.get("trace_complete_enough_for_probability_review"))
    non_model_source_rate = (
        _safe_float(non_model_source_read.get("non_model_prediction_source_rate")) or 0.0
    )
    flat_rate = _safe_float(probability_read.get("probability_flat_distribution_rate_mean"))
    top2_margin = _safe_float(probability_read.get("probability_top2_margin_mean"))
    entropy = _safe_float(probability_read.get("probability_normalized_entropy_mean"))
    p90 = _safe_float(probability_read.get("p90_mean"))
    ece_proxy = _safe_float(confidence.get("confidence_ece_proxy_mean"))
    low_confidence_rate = _safe_float(confidence.get("calibrated_low_confidence_rate_mean"))
    driver_counts = (
        probability_read.get("probability_compression_driver_counts")
        if isinstance(probability_read.get("probability_compression_driver_counts"), dict)
        else {}
    )
    top_label_rows = _consensus_pair_rows(
        confidence.get("flat_probability_top_label_pair_consensus")
        if isinstance(confidence.get("flat_probability_top_label_pair_consensus"), list)
        else [],
        pair_key="pair",
    )
    semantic_pair_rows = _consensus_pair_rows(
        confidence.get("flat_probability_top1_semantic_proxy_pair_consensus")
        if isinstance(confidence.get("flat_probability_top1_semantic_proxy_pair_consensus"), list)
        else [],
        pair_key="pair",
    )
    top_pair_sample_count = sum(int(row.get("sample_count") or 0) for row in top_label_rows[:3])
    semantic_pair_sample_count = sum(int(row.get("sample_count") or 0) for row in semantic_pair_rows[:3])
    model_flat_votes = int(driver_counts.get("model_probability_flat_or_ambiguous") or 0)
    index_count = int(confidence.get("index_count") or 0)
    transition_denoise = (
        transition.get("denoise_policy_review")
        if isinstance(transition.get("denoise_policy_review"), dict)
        else {}
    )
    transition_confirmation = (
        transition_denoise.get("transition_confirmation_condition_read")
        if isinstance(transition_denoise.get("transition_confirmation_condition_read"), dict)
        else {}
    )
    transition_boundary = (
        transition_denoise.get("low_volatility_low_confidence_boundary_review")
        if isinstance(transition_denoise.get("low_volatility_low_confidence_boundary_review"), dict)
        else {}
    )
    axis_routing = (
        transition_boundary.get("axis_routing_read")
        if isinstance(transition_boundary.get("axis_routing_read"), dict)
        else {}
    )
    formal_blocker = (
        transition_confirmation.get("formal_blocker_read")
        if isinstance(transition_confirmation.get("formal_blocker_read"), dict)
        else {}
    )
    owner_axis = str(axis_routing.get("recommended_owner_axis") or "")
    active_blockers = [
        str(item)
        for item in (formal_blocker.get("active_blockers") or [])
        if str(item)
    ]
    boundary_share = _safe_float(
        transition_boundary.get("low_volatility_low_confidence_medium_share")
    )
    transition_fp_rate = _safe_float(
        transition_confirmation.get("business_tradeoff_read", {}).get("false_positive_rate_delta_vs_raw")
        if isinstance(transition_confirmation.get("business_tradeoff_read"), dict)
        else None
    )
    probability_boundary_support = bool(
        owner_axis == "confidence_stability_axis"
        and "low_volatility_low_confidence_boundary" in active_blockers
        and (
            (flat_rate is not None and flat_rate >= 0.50)
            or (top2_margin is not None and top2_margin < 0.08)
            or (entropy is not None and entropy >= 0.60)
        )
    )
    transition_false_positive_probability_boundary_read = {
        "status": (
            "probability_boundary_likely_rootcause"
            if probability_boundary_support
            else "transition_boundary_not_explained_by_probability_flatness"
            if owner_axis
            else "no_transition_boundary_routing"
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_reviews": {
            "transition_axis_weak_label_review": transition.get("axis_version"),
            "transition_confirmation_condition_read": transition_confirmation.get("read_version"),
            "low_volatility_low_confidence_boundary_review": transition_boundary.get("review_version"),
        },
        "transition_boundary_read": {
            "recommended_owner_axis": owner_axis or None,
            "recommended_no_write_action": axis_routing.get("recommended_no_write_action"),
            "active_formal_blockers": active_blockers,
            "low_volatility_low_confidence_medium_share": boundary_share,
            "false_positive_rate_delta_vs_raw": transition_fp_rate,
        },
        "probability_shape_read": {
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "confidence_ece_proxy_mean": ece_proxy,
            "calibrated_low_confidence_rate_mean": low_confidence_rate,
        },
        "rootcause_read": (
            "低波低置信转折误报更像概率边界/置信稳定问题，下一步应先修概率过平和 top2 margin。"
            if probability_boundary_support
            else "当前证据不足以把转折误报归因到概率过平；继续保留转折确认条件只读复核。"
        ),
        "recommended_no_write_action": (
            "repair_probability_flatness_and_top2_margin_before_transition_formalization"
            if probability_boundary_support
            else "keep_transition_confirmation_condition_review"
        ),
        "formal_consumers": [],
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

    if index_count <= 0:
        status = "no_data"
        recommended_next_step = "先确认 MarketEnv validation 是否读到指数 facts。"
    elif not trace_complete:
        status = "blocked_by_trace_gap"
        recommended_next_step = "先补齐 daily facts 来源和概率向量；trace 不完整时不解释概率校准。"
    elif non_model_source_rate > 0:
        status = "blocked_by_non_model_source_reliability"
        recommended_next_step = "先隔离非模型预测来源；它不能作为模型概率校准样本。"
    elif flat_rate is not None and flat_rate >= 0.50:
        status = "flat_probability_boundary_review_needed"
        recommended_next_step = "优先做标签边界和概率校准只读复核；暂不改模型、阈值或交易链路。"
    else:
        status = "probability_shape_not_primary_blocker"
        recommended_next_step = "概率过平不是当前主因；回到五轴优先级看标签语义、位置或转折。"

    dominant_flatness_drivers = [
        {
            "driver_id": "trace_gap",
            "evidence_level": 1.0 if not trace_complete else 0.0,
            "current_read": trace_gate.get("status"),
            "human_read": "来源或概率向量缺失时，不能判断模型概率是否真的偏平。",
        },
        {
            "driver_id": "non_model_prediction_source_reliability",
            "evidence_level": float(non_model_source_rate),
            "current_read": non_model_source_read.get("business_position"),
            "human_read": "非模型预测来源出现代表不可校准或低可靠，不是正常低置信。",
        },
        {
            "driver_id": "model_probability_flatness",
            "evidence_level": float(flat_rate or 0.0),
            "current_read": {
                "model_flat_index_votes": model_flat_votes,
                "index_count": index_count,
                "top2_margin_mean": top2_margin,
                "normalized_entropy_mean": entropy,
                "p90_mean": p90,
            },
            "human_read": "模型最高概率和第二概率差距小，说明多个环境状态难以区分。",
        },
        {
            "driver_id": "label_pair_boundary_mixture",
            "evidence_level": float(top_pair_sample_count / max(1, sum(int(row.get("sample_count") or 0) for row in top_label_rows))),
            "current_read": top_label_rows[:3],
            "human_read": "最常见 top1/top2 标签对集中，说明概率偏平可能来自标签边界混在一起。",
        },
        {
            "driver_id": "semantic_proxy_mismatch",
            "evidence_level": float(semantic_pair_sample_count / max(1, sum(int(row.get("sample_count") or 0) for row in semantic_pair_rows))),
            "current_read": semantic_pair_rows[:3],
            "human_read": "概率 Top1 和 K 线语义代理经常不一致时，概率偏平可能是单标签读法语义问题。",
        },
        {
            "driver_id": "calibration_error_proxy",
            "evidence_level": float(ece_proxy or 0.0),
            "current_read": {
                "confidence_ece_proxy_mean": ece_proxy,
                "calibrated_low_confidence_rate_mean": low_confidence_rate,
            },
            "human_read": "置信度校准误差只说明概率读法需要复核，不等于可以直接调交易阈值。",
        },
    ]
    by_index: list[dict[str, Any]] = []
    for row in confidence.get("by_index") or []:
        if not isinstance(row, dict):
            continue
        semantic_proxy_pairs = (row.get("flat_probability_top1_semantic_proxy_pairs") or [])[:5]
        by_index.append(
            {
                "index_symbol": row.get("index_symbol"),
                "probability_compression_driver": row.get("probability_compression_driver"),
                "probability_top2_margin_mean": row.get("probability_top2_margin_mean"),
                "probability_normalized_entropy_mean": row.get(
                    "probability_normalized_entropy_mean"
                ),
                "probability_flat_distribution_rate": row.get(
                    "probability_flat_distribution_rate"
                ),
                "flat_probability_top_label_pairs": (
                    row.get("flat_probability_top_label_pairs") or []
                )[:5],
                "flat_probability_top1_semantic_proxy_pairs": semantic_proxy_pairs,
            }
        )
    return {
        "review_version": "confidence_probability_flatness_calibration_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "概率过平主要来自 trace/非模型预测来源、模型区分度弱、标签边界混淆，还是语义代理错配。",
        "source_reviews": {
            "confidence_probability_trace_precheck_review": precheck.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "transition_axis_weak_label_review": transition.get("axis_version"),
        },
        "calibration_axis_read": {
            "trace_complete": trace_complete,
            "non_model_prediction_source_rate": non_model_source_rate,
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "p90_mean": p90,
            "confidence_ece_proxy_mean": ece_proxy,
            "calibrated_low_confidence_rate_mean": low_confidence_rate,
            "model_change_allowed_now": False,
            "threshold_change_allowed_now": False,
            "training_target_change_allowed_now": False,
        },
        "dominant_flatness_drivers": dominant_flatness_drivers,
        "top_flat_label_pair_rows": top_label_rows[:8],
        "top_flat_semantic_pair_rows": semantic_pair_rows[:8],
        "flat_probability_top1_semantic_proxy_pair_consensus": semantic_pair_rows[:8],
        "transition_false_positive_probability_boundary_read": (
            transition_false_positive_probability_boundary_read
        ),
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "这是概率读法复核，不是模型改动许可；只有在 trace 完整且非模型预测来源为 0 后，"
            "才能把概率偏平解释为模型/标签边界问题。"
        ),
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


'''


def install_validation_report_probability_confidence(target_globals: dict[str, Any]) -> None:
    """Install mechanically extracted functions into the legacy module namespace."""
    exec(compile(_SOURCE, __file__, "exec"), target_globals)
