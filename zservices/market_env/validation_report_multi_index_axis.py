"""
文件路径：zservices/market_env/validation_report_multi_index_axis.py
文件名：validation_report_multi_index_axis.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 multi_index_axis 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any

_SOURCE = r'''\
\
\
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


def _narrow_downward_boundary_split_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row
        for row in rows
        if bool(row.get("low_confidence"))
        and (_safe_float(row.get("top2_margin")) is not None)
        and float(row.get("top2_margin") or 0.0) < 0.05
    ]


def _frame_numeric_mean(frame, column: str) -> float | None:
    if column not in frame.columns:
        return None
    values = pd.to_numeric(frame[column], errors="coerce").dropna()
    return float(values.mean()) if not values.empty else None


def write_market_env_boundary_candidate_pointer_artifact(
    *,
    candidate_id: str,
    source_pointer_path: str | Path | None = None,
    output_root: str | Path = "runtime_data/tmp",
    config: ValidationConfig | None = None,
) -> dict[str, Any]:
    cfg = config or ValidationConfig()
    source_path = Path(source_pointer_path) if source_pointer_path is not None else MARKET_ENV_DAILY_FACTS_LAST_PATH
    source_payload = _load_pointer_payload(source_path)
    source_files = (
        source_payload.get("files_by_index_symbol")
        if isinstance(source_payload.get("files_by_index_symbol"), dict)
        else {}
    )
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
    files_by_index_symbol: dict[str, Any] = {}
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
            _symbol_report, merged_frame = _build_symbol_report(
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


def _build_axis_driver_breakdown(
    *,
    frame_window: pd.DataFrame,
    labels: pd.Series,
    proxy: pd.Series,
    low_confidence: pd.Series,
    semantic_mismatch: pd.Series,
    guard_mask: pd.Series,
    short_run_le_2d_rate: float | None,
) -> dict[str, Any]:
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
) -> dict[str, Any] | None:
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


def _build_medium_volatility_neutral_boundary_detail(
    *,
    group: pd.DataFrame,
    volatility_state: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
) -> dict[str, Any]:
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
    pair_rows: list[dict[str, Any]],
    *,
    total_count: int,
) -> dict[str, Any] | None:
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
        classification = row.get("neutral_boundary_fact_classification")
        if not isinstance(classification, dict):
            continue
        counts = classification.get("classification_counts")
        if not isinstance(counts, dict):
            continue
        for key, value in counts.items():
            merged_counts[str(key)] = int(merged_counts.get(str(key), 0) + int(value or 0))
        detail = classification.get("low_confidence_detail")
        if not isinstance(detail, dict):
            continue
        low_confidence_detail_count += int(detail.get("low_confidence_count") or 0)
        detail_counts = detail.get("breakdown_counts") if isinstance(detail.get("breakdown_counts"), dict) else {}
        for key, value in detail_counts.items():
            merged_low_confidence_detail_counts[str(key)] = int(
                merged_low_confidence_detail_counts.get(str(key), 0) + int(value or 0)
            )
        mean_confidence = _safe_float(detail.get("market_env_confidence_mean_within_low_confidence"))
        detail_weight = int(detail.get("low_confidence_count") or 0)
        if mean_confidence is not None and detail_weight > 0:
            weighted_confidence_sum += float(mean_confidence) * detail_weight
            weighted_confidence_weight += detail_weight
        medium_detail = classification.get("medium_volatility_detail")
        if not isinstance(medium_detail, dict):
            continue
        medium_volatility_detail_count += int(medium_detail.get("medium_volatility_count") or 0)
        medium_counts = (
            medium_detail.get("breakdown_counts")
            if isinstance(medium_detail.get("breakdown_counts"), dict)
            else {}
        )
        for key, value in medium_counts.items():
            merged_medium_volatility_detail_counts[str(key)] = int(
                merged_medium_volatility_detail_counts.get(str(key), 0) + int(value or 0)
            )
        medium_mean_confidence = _safe_float(
            medium_detail.get("market_env_confidence_mean_within_medium_volatility")
        )
        medium_detail_weight = int(medium_detail.get("medium_volatility_count") or 0)
        if medium_mean_confidence is not None and medium_detail_weight > 0:
            weighted_medium_confidence_sum += float(medium_mean_confidence) * medium_detail_weight
            weighted_medium_confidence_weight += medium_detail_weight
        high_position_detail = medium_detail.get("high_position_medium_neutral_detail")
        if not isinstance(high_position_detail, dict):
            continue
        high_position_medium_detail_count += int(high_position_detail.get("high_position_medium_count") or 0)
        low_confidence_high_position_detail = high_position_detail.get(
            "low_confidence_high_position_detail"
        )
        high_position_counts = (
            high_position_detail.get("breakdown_counts")
            if isinstance(high_position_detail.get("breakdown_counts"), dict)
            else {}
        )
        for key, value in high_position_counts.items():
            merged_high_position_medium_detail_counts[str(key)] = int(
                merged_high_position_medium_detail_counts.get(str(key), 0) + int(value or 0)
            )
        expression_counts = (
            high_position_detail.get("candidate_expression_counts")
            if isinstance(high_position_detail.get("candidate_expression_counts"), dict)
            else {}
        )
        for key, value in expression_counts.items():
            merged_high_position_medium_expression_counts[str(key)] = int(
                merged_high_position_medium_expression_counts.get(str(key), 0) + int(value or 0)
            )
        high_position_mean_confidence = _safe_float(
            high_position_detail.get("market_env_confidence_mean_within_high_position_medium")
        )
        high_position_weight = int(high_position_detail.get("high_position_medium_count") or 0)
        if high_position_mean_confidence is not None and high_position_weight > 0:
            weighted_high_position_confidence_sum += float(high_position_mean_confidence) * high_position_weight
            weighted_high_position_confidence_weight += high_position_weight
        if isinstance(low_confidence_high_position_detail, dict):
            low_confidence_high_position_detail_count += int(
                low_confidence_high_position_detail.get("low_confidence_high_position_count") or 0
            )
            low_confidence_counts = (
                low_confidence_high_position_detail.get("breakdown_counts")
                if isinstance(low_confidence_high_position_detail.get("breakdown_counts"), dict)
                else {}
            )
            low_confidence_read_counts = (
                low_confidence_high_position_detail.get("candidate_read_counts")
                if isinstance(low_confidence_high_position_detail.get("candidate_read_counts"), dict)
                else {}
            )
            for key, value in low_confidence_counts.items():
                merged_low_confidence_high_position_counts[str(key)] = int(
                    merged_low_confidence_high_position_counts.get(str(key), 0) + int(value or 0)
                )
            for key, value in low_confidence_read_counts.items():
                merged_low_confidence_high_position_read_counts[str(key)] = int(
                    merged_low_confidence_high_position_read_counts.get(str(key), 0) + int(value or 0)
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
    high_position_medium_detail: dict[str, Any] | None,
    sample_count: int,
) -> dict[str, Any] | None:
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


def _axis_driver_row_by_axis(axis_driver: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = axis_driver.get("driver_priorities") if isinstance(axis_driver.get("driver_priorities"), list) else []
    return {
        str(row.get("axis") or ""): row
        for row in rows
        if isinstance(row, dict) and str(row.get("axis") or "")
    }


def _build_multi_window_axis_driver_summary(windows: list[dict[str, Any]]) -> dict[str, Any]:
    top_axis_counts: dict[str, int] = {}
    axis_rates: dict[str, list[float]] = {}
    axis_high_or_severe_counts: dict[str, int] = {}
    window_top_drivers: list[dict[str, Any]] = []
    mismatch_pair_counts: dict[tuple[str, str], int] = {}
    mismatch_pair_windows: dict[tuple[str, str], set[int]] = {}
    mismatch_window_rows: list[dict[str, Any]] = []
    for window in windows:
        axis_driver = (
            window.get("axis_driver_breakdown")
            if isinstance(window.get("axis_driver_breakdown"), dict)
            else {}
        )
        top_axis = str(axis_driver.get("top_driver_axis") or "")
        if top_axis:
            top_axis_counts[top_axis] = int(top_axis_counts.get(top_axis, 0) + 1)
        lookback = int(window.get("lookback_trade_days") or 0)
        window_top_drivers.append(
            {
                "lookback_trade_days": lookback,
                "top_driver_axis": top_axis,
                "top_driver_rate": _safe_float(
                    _axis_driver_row_by_axis(axis_driver).get(top_axis, {}).get("rate")
                ),
                "top_driver_severity": str(
                    _axis_driver_row_by_axis(axis_driver).get(top_axis, {}).get("severity") or ""
                ),
            }
        )
        for axis, row in _axis_driver_row_by_axis(axis_driver).items():
            rate = _safe_float(row.get("rate"))
            if rate is not None:
                axis_rates.setdefault(axis, []).append(float(rate))
            if str(row.get("severity") or "") in {"high", "severe"}:
                axis_high_or_severe_counts[axis] = int(axis_high_or_severe_counts.get(axis, 0) + 1)
        mismatches = (
            axis_driver.get("semantic_mismatch_breakdown")
            if isinstance(axis_driver.get("semantic_mismatch_breakdown"), list)
            else []
        )
        mismatch_window_rows.append(
            {
                "lookback_trade_days": lookback,
                "semantic_mismatch_rate": window.get("semantic_proxy_mismatch_rate"),
                "top_mismatches": mismatches,
            }
        )
        for mismatch in mismatches:
            if not isinstance(mismatch, dict):
                continue
            key = (str(mismatch.get("predicted") or ""), str(mismatch.get("proxy") or ""))
            mismatch_pair_counts[key] = int(mismatch_pair_counts.get(key, 0) + int(mismatch.get("count") or 0))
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


def _build_multi_index_axis_consensus_review(by_index_symbol: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    axis_index_counts: dict[str, int] = {}
    axis_window_counts: dict[str, int] = {}
    mismatch_pair_counts: dict[tuple[str, str], int] = {}
    mismatch_pair_index_symbols: dict[tuple[str, str], set[str]] = {}
    mismatch_pair_window_counts: dict[tuple[str, str], int] = {}
    mismatch_fact_profile_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = (
            payload.get("market_state_axis_review")
            if isinstance(payload.get("market_state_axis_review"), dict)
            else {}
        )
        window_summary = (
            (state_axis.get("historical_window_stability") or {}).get("multi_window_axis_driver_summary")
            if isinstance(state_axis.get("historical_window_stability"), dict)
            else {}
        )
        if not isinstance(window_summary, dict):
            continue
        top_counts = (
            window_summary.get("top_driver_axis_counts")
            if isinstance(window_summary.get("top_driver_axis_counts"), dict)
            else {}
        )
        dominant_axis = ""
        if top_counts:
            dominant_axis = max(
                top_counts.items(),
                key=lambda item: (int(item[1] or 0), str(item[0])),
            )[0]
        if dominant_axis:
            axis_index_counts[dominant_axis] = int(axis_index_counts.get(dominant_axis, 0) + 1)
        for axis, count in top_counts.items():
            axis_window_counts[str(axis)] = int(axis_window_counts.get(str(axis), 0) + int(count or 0))
        mismatch_pairs = (
            window_summary.get("semantic_mismatch_pair_summary")
            if isinstance(window_summary.get("semantic_mismatch_pair_summary"), list)
            else []
        )
        for pair in mismatch_pairs:
            if not isinstance(pair, dict):
                continue
            key = (str(pair.get("predicted") or ""), str(pair.get("proxy") or ""))
            mismatch_pair_counts[key] = int(mismatch_pair_counts.get(key, 0) + int(pair.get("total_count") or 0))
            mismatch_pair_window_counts[key] = int(
                mismatch_pair_window_counts.get(key, 0) + int(pair.get("window_count") or 0)
            )
            mismatch_pair_index_symbols.setdefault(key, set()).add(str(symbol))
        fact_profile = (
            (state_axis.get("historical_window_stability") or {}).get("semantic_mismatch_fact_profile")
            if isinstance(state_axis.get("historical_window_stability"), dict)
            else {}
        )
        fact_pairs = fact_profile.get("pairs") if isinstance(fact_profile.get("pairs"), list) else []
        for pair in fact_pairs:
            if not isinstance(pair, dict):
                continue
            mismatch_fact_profile_rows.append(
                {
                    "index_symbol": str(symbol),
                    **pair,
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
    fact_profile_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in mismatch_fact_profile_rows:
        key = (str(row.get("predicted") or ""), str(row.get("proxy") or ""))
        if key[0] and key[1]:
            fact_profile_by_pair.setdefault(key, []).append(row)

    fact_profile_pair_summary: list[dict[str, Any]] = []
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
        total_count = int(sum(int(row.get("sample_count") or 0) for row in pair_rows))
        merged_distribution: dict[str, int] = {}
        for row in pair_rows:
            distribution = (
                row.get("market_volatility_state_distribution")
                if isinstance(row.get("market_volatility_state_distribution"), dict)
                else {}
            )
            for state, count in distribution.items():
                merged_distribution[str(state)] = int(
                    merged_distribution.get(str(state), 0) + int(count or 0)
                )
        summary_row: dict[str, Any] = {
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
                weight = int(row.get("sample_count") or 0)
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
            -int(item.get("index_count") or 0),
            -int(item.get("sample_count") or 0),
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
                + int(row.get("sample_count") or 0)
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
                key=lambda item: (-int(item.get("sample_count") or 0), str(item.get("index_symbol") or "")),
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


def _build_market_state_axis_window_stability(merged: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
    windows: list[dict[str, Any]] = []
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
) -> dict[str, Any]:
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


def _build_multi_index_divergence(frames_by_symbol: dict[str, pd.DataFrame]) -> dict[str, Any]:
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
    pairwise_rows: list[dict[str, Any]] = []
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
    pairwise_rows = sorted(pairwise_rows, key=lambda item: item["divergence_rate"], reverse=True)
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


def _build_multi_index_weak_supervision_label_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    agreement_values: list[float] = []
    mismatch_counts: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("weak_supervision_label_candidate_review")
        if not isinstance(review, dict):
            continue
        candidate = review.get("candidate_summary") if isinstance(review.get("candidate_summary"), dict) else {}
        run_lengths = candidate.get("run_lengths") if isinstance(candidate.get("run_lengths"), dict) else {}
        turning = candidate.get("turning_points") if isinstance(candidate.get("turning_points"), dict) else {}
        agreement = _safe_float(review.get("probability_top1_label_agreement_rate"))
        if agreement is not None:
            agreement_values.append(float(agreement))
        top_mismatches = review.get("probability_top1_label_top_mismatches") or []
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


def _build_multi_index_label_candidate_paired_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    by_index: list[dict[str, Any]] = []
    candidate_rows: dict[str, list[dict[str, Any]]] = {}
    rootcause_counts: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("market_env_label_candidate_paired_review")
        if not isinstance(review, dict):
            continue
        row: dict[str, Any] = {
            "index_symbol": str(symbol),
            "status": review.get("status"),
            "metric_delta_vs_current": review.get("metric_delta_vs_current"),
            "turning_delta_vs_current": review.get("turning_delta_vs_current"),
            "weak_label_turn_miss_rootcause_review": review.get("weak_label_turn_miss_rootcause_review"),
            "weak_turn_guarded_smoothing_summary": review.get("weak_turn_guarded_smoothing_summary"),
        }
        by_index.append(row)
        rootcause = (
            review.get("weak_label_turn_miss_rootcause_review")
            if isinstance(review.get("weak_label_turn_miss_rootcause_review"), dict)
            else {}
        )
        for reason, count in (rootcause.get("rootcause_counts") or {}).items():
            rootcause_counts[str(reason)] = int(rootcause_counts.get(str(reason), 0) + int(count or 0))
        for candidate in review.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            candidate_id = str(candidate.get("candidate_id") or "")
            if candidate_id:
                candidate_rows.setdefault(candidate_id, []).append(candidate)
    candidate_consensus: list[dict[str, Any]] = []
    for candidate_id, rows in sorted(candidate_rows.items()):
        run_rows = [row.get("run_lengths") if isinstance(row.get("run_lengths"), dict) else {} for row in rows]
        turn_rows = [row.get("turning_points") if isinstance(row.get("turning_points"), dict) else {} for row in rows]
        candidate_consensus.append(
            {
                "candidate_id": candidate_id,
                "index_count": int(len(rows)),
                "semantic_agreement_rate_mean": _mean_metric(rows, "semantic_agreement_rate"),
                "flip_rate_mean": _mean_metric(rows, "flip_rate"),
                "short_run_le_2d_rate_mean": _mean_metric(run_rows, "short_run_le_2d_rate"),
                "median_run_length_days_mean": _mean_metric(run_rows, "median_run_length_days"),
                "turn_capture_rate_mean": _mean_metric(turn_rows, "capture_rate"),
                "turn_predicted_count_mean": _mean_metric(turn_rows, "predicted_count"),
                "low_volatility_absorption_mismatch_rate_mean": _mean_metric(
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


def _build_multi_index_transition_axis_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    component_counts: dict[str, int] = {}
    policy_totals: dict[str, dict[str, Any]] = {}
    false_positive_profile_rows: list[dict[str, Any]] = []
    low_vol_boundary_rows: list[dict[str, Any]] = []
    transition_rates: list[float] = []
    capture_rates: list[float] = []
    false_positive_rates: list[float] = []
    low_conf_overlap_rates: list[float] = []
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = payload.get("market_state_axis_review") if isinstance(payload.get("market_state_axis_review"), dict) else {}
        axes = state_axis.get("state_axes") if isinstance(state_axis.get("state_axes"), dict) else {}
        transition = axes.get("transition_axis") if isinstance(axes.get("transition_axis"), dict) else {}
        if not transition:
            continue
        turning = transition.get("turning_points") if isinstance(transition.get("turning_points"), dict) else {}
        low_conf = transition.get("low_confidence_overlap") if isinstance(transition.get("low_confidence_overlap"), dict) else {}
        denoise_review = (
            transition.get("denoise_policy_review")
            if isinstance(transition.get("denoise_policy_review"), dict)
            else {}
        )
        fp_profile = (
            denoise_review.get("false_positive_profile")
            if isinstance(denoise_review.get("false_positive_profile"), dict)
            else {}
        )
        if fp_profile:
            false_positive_profile_rows.append(
                {
                    "index_symbol": str(symbol),
                    **fp_profile,
                }
            )
        low_vol_boundary = (
            denoise_review.get("low_volatility_low_confidence_boundary_review")
            if isinstance(denoise_review.get("low_volatility_low_confidence_boundary_review"), dict)
            else {}
        )
        if low_vol_boundary:
            low_vol_boundary_rows.append(
                {
                    "index_symbol": str(symbol),
                    **low_vol_boundary,
                }
            )
        for key, count in (transition.get("component_counts") or {}).items():
            component_counts[str(key)] = int(component_counts.get(str(key), 0) + int(count or 0))
        for policy in denoise_review.get("policies") or []:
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
            bucket["index_count"] = int(bucket.get("index_count") or 0) + 1
            for key, target in (
                ("transition_risk_rate", "transition_risk_rates"),
                ("turn_capture_rate", "turn_capture_rates"),
                ("turn_false_positive_rate", "turn_false_positive_rates"),
            ):
                parsed = _safe_float(policy.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
            for key, target in (
                ("missed_count", "missed_counts"),
                ("false_positive_count", "false_positive_counts"),
                ("predicted_count", "predicted_counts"),
            ):
                bucket[target].append(int(policy.get(key) or 0))
        for target, value in (
            (transition_rates, transition.get("transition_risk_rate")),
            (capture_rates, turning.get("capture_rate")),
            (false_positive_rates, turning.get("false_positive_rate")),
            (low_conf_overlap_rates, low_conf.get("low_confidence_rate_within_transition")),
        ):
            parsed = _safe_float(value)
            if parsed is not None:
                target.append(float(parsed))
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
    policy_rows: list[dict[str, Any]] = []
    for policy_id, bucket in policy_totals.items():
        policy_rows.append(
            {
                "policy_id": policy_id,
                "index_count": int(bucket.get("index_count") or 0),
                "transition_risk_rate_mean": (
                    float(np.mean(bucket["transition_risk_rates"])) if bucket["transition_risk_rates"] else None
                ),
                "turn_capture_rate_mean": (
                    float(np.mean(bucket["turn_capture_rates"])) if bucket["turn_capture_rates"] else None
                ),
                "turn_false_positive_rate_mean": (
                    float(np.mean(bucket["turn_false_positive_rates"]))
                    if bucket["turn_false_positive_rates"]
                    else None
                ),
                "missed_count_total": int(sum(bucket["missed_counts"])),
                "false_positive_count_total": int(sum(bucket["false_positive_counts"])),
                "predicted_count_total": int(sum(bucket["predicted_counts"])),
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
            values = row.get(key) if isinstance(row.get(key), dict) else {}
            for item_key, item_value in values.items():
                totals[str(item_key)] = int(totals.get(str(item_key), 0) + int(item_value or 0))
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
            sum(int(row.get("evaluation_false_positive_count") or 0) for row in false_positive_profile_rows)
        ),
        "outside_turn_window_false_positive_count_total": int(
            sum(
                int(
                    row.get("outside_turn_window_false_positive_count")
                    if row.get("outside_turn_window_false_positive_count") is not None
                    else row.get("false_positive_count")
                    or 0
                )
                for row in false_positive_profile_rows
            )
        ),
        "false_positive_count_total": int(
            sum(int(row.get("false_positive_count") or 0) for row in false_positive_profile_rows)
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
        return int(sum(int(row.get(key) or 0) for row in low_vol_boundary_rows))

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
        for source_key, target in (
            ("component_counts_within_boundary", boundary_component_totals),
            ("component_combination_distribution_within_boundary", boundary_combo_totals),
            ("semantic_proxy_distribution_within_boundary", boundary_proxy_totals),
            (
                "probability_top1_label_distribution_within_boundary",
                boundary_probability_top1_totals,
            ),
        ):
            values = row.get(source_key) if isinstance(row.get(source_key), dict) else {}
            for item_key, item_value in values.items():
                target[str(item_key)] = int(target.get(str(item_key), 0) + int(item_value or 0))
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
) -> dict[str, Any]:
    if frame.empty:
        return {
            "bucket_id": str(bucket_id),
            "index_symbol": index_symbol,
            "sample_count": 0,
        }
    ret_20 = pd.to_numeric(frame.get("future_20d_return"), errors="coerce").dropna()
    dd_20 = pd.to_numeric(frame.get("future_20d_max_drawdown"), errors="coerce").dropna()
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
) -> dict[str, Any]:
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
    target_ret = pd.to_numeric(target.get("future_20d_return"), errors="coerce").dropna()
    rest_ret = pd.to_numeric(rest.get("future_20d_return"), errors="coerce").dropna()
    target_dd = pd.to_numeric(target.get("future_20d_max_drawdown"), errors="coerce").dropna()
    rest_dd = pd.to_numeric(rest.get("future_20d_max_drawdown"), errors="coerce").dropna()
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
) -> dict[str, Any]:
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
    calendar_year_rows: list[dict[str, Any]] = []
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
) -> dict[str, Any]:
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
    by_index: list[dict[str, Any]] = []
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
                    key=lambda row: int(row.get("sample_count") or 0),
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
        if int(row.get("sample_count") or 0) >= 40
        and _safe_float(row.get("future_20d_return_validation_only_mean")) is not None
    ]
    return_values = [
        float(row.get("future_20d_return_validation_only_mean"))
        for row in rows_with_return
        if _safe_float(row.get("future_20d_return_validation_only_mean")) is not None
    ]
    drawdown_values = [
        float(row.get("future_20d_max_drawdown_validation_only_mean"))
        for row in rows_with_return
        if _safe_float(row.get("future_20d_max_drawdown_validation_only_mean")) is not None
    ]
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


def _build_market_env_axis_accuracy_priority_review(report: dict[str, Any]) -> dict[str, Any]:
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
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    axis_consensus = (
        report.get("multi_index_axis_consensus_review")
        if isinstance(report.get("multi_index_axis_consensus_review"), dict)
        else {}
    )
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    location_stability = (
        location_review.get("stability_read")
        if isinstance(location_review.get("stability_read"), dict)
        else {}
    )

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
        list(location_stability.get("blocker_reasons") or [])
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
            key=lambda item: (-float(item.get("gap_score") or 0.0), str(item.get("axis_id") or "")),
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


def _build_market_env_five_axis_acceptance_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    trend_transition = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    confidence_funnel = (
        report.get("confidence_stability_axis_funnel_review")
        if isinstance(report.get("confidence_stability_axis_funnel_review"), dict)
        else {}
    )
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    market_sector = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    axis_rows = priority.get("axis_rows") if isinstance(priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    readiness_rank = {
        "candidate_observing": 0,
        "research_only_needs_rl_ablation_or_contract": 1,
        "research_only_needs_stability_validation": 2,
        "research_only_gap_too_large": 3,
        "research_only_missing_standalone_validation": 3,
        "research_only_evidence_gap": 3,
    }
    axis_order = [
        ("trend_axis", "趋势轴", "先判断上行、下行、震荡是否说准。"),
        ("volatility_axis", "波动轴", "再判断低波、中波、高波是否说准。"),
        ("location_axis", "位置轴", "判断高位、低位、回撤、反弹位置是否说准。"),
        ("transition_axis", "转折轴", "判断临近变盘是否少漏报、少误报。"),
        ("confidence_stability_axis", "置信与稳定轴", "判断系统是否诚实表达不确定和状态跳变。"),
    ]
    reliability_read_by_status = {
        "acceptance_observing_not_formal": {
            "reliability_level": "观察中但未可靠",
            "human_note": "有部分信号，但还不能给 RL、交易、仓位或 Team Gate 当正式输入。",
            "next_decision": "继续只读观察；若后续稳定改善，再走离线契约和消融。",
        },
        "accuracy_evidence_observed_contract_blocked": {
            "reliability_level": "有局部证据但未可靠",
            "human_note": "数值有解释价值，但缺正式 observation 契约或离线验证，不能直接消费。",
            "next_decision": "先补契约和离线证据；没有证据前保持诊断专用。",
        },
        "research_only_needs_accuracy_repair": {
            "reliability_level": "不可靠",
            "human_note": "当前准确性或稳定性缺口较大，直接用于交易容易把噪声当信号。",
            "next_decision": "优先尝试修复；若连续只读验证仍无改善，应放弃正式化。",
        },
        "research_only_missing_validation": {
            "reliability_level": "证据不足",
            "human_note": "缺少足够历史 K 线验证，不能判断是否可靠。",
            "next_decision": "先补只读验证；补不齐则放弃正式化。",
        },
    }
    acceptance_rows: list[dict[str, Any]] = []
    blocker_counts: dict[str, int] = {}
    for axis_id, axis_name, human_read in axis_order:
        source = axis_by_id.get(axis_id, {})
        readiness = str(source.get("rl_candidate_readiness") or "research_only_evidence_gap")
        blockers = [str(item) for item in source.get("main_blockers") or [] if str(item or "")]
        for blocker in blockers:
            blocker_counts[blocker] = blocker_counts.get(blocker, 0) + 1
        has_validation = bool(source.get("has_kline_validation"))
        rank = readiness_rank.get(readiness, 3)
        if readiness == "candidate_observing":
            acceptance_status = "acceptance_observing_not_formal"
        elif readiness == "research_only_needs_rl_ablation_or_contract":
            acceptance_status = "accuracy_evidence_observed_contract_blocked"
        elif has_validation:
            acceptance_status = "research_only_needs_accuracy_repair"
        else:
            acceptance_status = "research_only_missing_validation"
        reliability_read = reliability_read_by_status.get(
            acceptance_status,
            {
                "reliability_level": "未评估",
                "human_note": "当前状态缺少明确可靠性解释。",
                "next_decision": "保持诊断专用，等待下一次只读验证。",
            },
        )
        acceptance_rows.append(
            {
                "axis_id": axis_id,
                "axis_name": axis_name,
                "acceptance_status": acceptance_status,
                "source_rl_candidate_readiness": readiness,
                "source_priority_level": source.get("priority_level"),
                "gap_score": source.get("gap_score"),
                "has_historical_kline_validation": has_validation,
                "primary_metric": source.get("primary_metric"),
                "primary_metric_value": source.get("primary_metric_value"),
                "target_reference": source.get("target_reference"),
                "axis_value_read": {
                    "metric": source.get("primary_metric"),
                    "value": source.get("primary_metric_value"),
                    "target_reference": source.get("target_reference"),
                    "reliability_level": reliability_read.get("reliability_level"),
                    "human_note": reliability_read.get("human_note"),
                    "next_decision": reliability_read.get("next_decision"),
                },
                "main_blockers": blockers,
                "supporting_metrics": source.get("supporting_metrics") or {},
                "future_return_or_drawdown_usage": (
                    "auxiliary_validation_only"
                    if axis_id == "location_axis"
                    else "not_primary_acceptance_metric"
                ),
                "ready_for_rl_observation": False,
                "ready_for_trading_or_position_signal": False,
                "human_read": human_read,
                "recommended_next_step": source.get("recommended_next_step"),
                "_rank_for_summary": rank,
            }
        )
    worst_rank = max((int(row.get("_rank_for_summary") or 0) for row in acceptance_rows), default=3)
    best_rank = min((int(row.get("_rank_for_summary") or 3) for row in acceptance_rows), default=3)
    axis_counts_by_status: dict[str, int] = {}
    for row in acceptance_rows:
        row.pop("_rank_for_summary", None)
        status = str(row.get("acceptance_status") or "")
        axis_counts_by_status[status] = axis_counts_by_status.get(status, 0) + 1
    if best_rank == 0 and worst_rank <= 1:
        status = "candidate_watchlist_only"
    elif any(row.get("acceptance_status") == "research_only_missing_validation" for row in acceptance_rows):
        status = "research_only_missing_axis_validation"
    else:
        status = "research_only_needs_axis_accuracy_repair"
    sector_crosscheck = (
        market_sector.get("sector_breadth_crosscheck")
        if isinstance(market_sector.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    return {
        "review_version": "market_env_five_axis_acceptance_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 五轴当前是否把市场状态说清楚、准不准、稳不稳。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "market_env_trend_transition_mainline_review": trend_transition.get("review_version"),
            "confidence_stability_axis_funnel_review": confidence_funnel.get("review_version"),
            "location_axis_standalone_validation_review": location_review.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "acceptance_summary": {
            "axis_count": len(acceptance_rows),
            "axis_counts_by_status": axis_counts_by_status,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": False,
            "ready_for_trading_or_position_signal": False,
            "top_blockers": [
                {"blocker": key, "count": value}
                for key, value in sorted(
                    blocker_counts.items(),
                    key=lambda item: (-int(item[1]), str(item[0])),
                )
            ],
            "primary_acceptance_principle": (
                "先验状态判断准确性和稳定性；未来收益/回撤只作辅助历史验证，"
                "不得替代本层主责。"
            ),
            "formal_consumption_policy": (
                "五轴候选字段已降级为诊断专用；可靠性未通过前，正式消费者必须保持为 0。"
            ),
        },
        "acceptance_axis_rows": acceptance_rows,
        "sector_env_boundary": {
            "status": "research_only_or_governed_safe_side_evidence",
            "market_sector_framework_status": market_sector.get("status"),
            "sector_breadth_crosscheck_status": sector_crosscheck.get("status"),
            "sector_breadth_crosscheck_signal": sector_crosscheck.get("crosscheck_signal"),
            "governed_safe_read": (
                "SectorEnv 只能在已有 governed-safe 成员边界内作旁证；"
                "历史成员不完整时不能伪造成旧历史板块真值。"
            ),
            "touches_sector_env_code": False,
        },
        "recommended_next_step": (
            "围绕 fix-menv-1 继续做五轴准确性最小闭环；优先补 gap 最大且已有数据支撑的轴，"
            "暂停把位置轴或低波子桶直接推进 RL/交易。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_change",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_four_weak_axis_evaluation_method_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    acceptance = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    boundary = (
        report.get("market_env_four_axis_boundary_candidate_review")
        if isinstance(report.get("market_env_four_axis_boundary_candidate_review"), dict)
        else {}
    )
    axis_rows = {
        str(row.get("axis_id") or ""): row
        for row in (priority.get("axis_rows") or [])
        if isinstance(row, dict)
    }
    method_rows = [
        {
            "axis_id": "trend_axis",
            "evaluation_method": "semantic_proxy_and_window_mismatch",
            "current_metric": (axis_rows.get("trend_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("trend_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "directionally_reasonable_but_proxy_weak",
            "main_risk": "K线语义代理不是绝对真值，可能把震荡反弹或横盘误读成趋势错配。",
            "recommended_review": "保留趋势轴评价，但需要按窗口/指数分层确认代理稳定性。",
        },
        {
            "axis_id": "volatility_axis",
            "evaluation_method": "low_volatility_absorption_and_medium_boundary_share",
            "current_metric": (axis_rows.get("volatility_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("volatility_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_for_boundary_detection_not_final_truth",
            "main_risk": "low_volatility 当前更像宽口径吸收桶，不能把 mismatch 全部读作模型错误。",
            "recommended_review": "波动轴应从单标签 market_environment 中拆得更独立。",
        },
        {
            "axis_id": "transition_axis",
            "evaluation_method": "turn_capture_false_positive_profile",
            "current_metric": (axis_rows.get("transition_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("transition_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_but_threshold_sensitive",
            "main_risk": "转折定义和容忍窗口会明显影响漏报/误报，不能用单一赚钱结果反推。",
            "recommended_review": "转折轴继续用漏报/误报画像，但要单独复核转折定义窗口。",
            "source_profile_status": transition_profile.get("status"),
        },
        {
            "axis_id": "confidence_stability_axis",
            "evaluation_method": "low_confidence_top2_margin_flat_rate_ece_short_run",
            "current_metric": (axis_rows.get("confidence_stability_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("confidence_stability_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_if_uncertainty_is_not_treated_as_error",
            "main_risk": "低置信可能是模型诚实表达边界不确定，不一定是错误；flat rate/ECE 才能判断概率是否有害。",
            "recommended_review": "把低置信拆成合理不确定、概率压平、标签边界混合三类再处理。",
            "flatness_status": flatness.get("status"),
        },
    ]
    return {
        "review_version": "market_env_four_weak_axis_evaluation_method_review_v1",
        "status": "method_review_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "趋势、波动、转折、置信稳定 4 个较差轴的评价方法是否合理。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get("review_version"),
            "market_env_four_axis_boundary_candidate_review": boundary.get("review_version"),
        },
        "axis_method_rows": method_rows,
        "confidence_uncertainty_read": {
            "low_confidence_can_be_correct": True,
            "when_low_confidence_is_healthy": [
                "边界样本确实处在趋势/波动/转折混合区。",
                "top2 margin 低但 ECE 不恶化，说明模型承认不确定。",
            ],
            "when_low_confidence_is_harmful": [
                "flat distribution rate 高且 ECE 恶化。",
                "短状态段频繁跳变，导致下游无法稳定消费。",
                "单标签语义混合，导致概率长期压平。",
            ],
            "current_read": "当前更像合理不确定与标签/概率区分度不足混合存在；不能简单把低置信当错误，也不能直接把低置信降下来。",
        },
        "overall_judgment": "evaluation_framework_directionally_valid_but_needs_axis_specific_calibration",
        "partial_redesign_supported": True,
        "recommended_next_step": "先复核输入特征与概率状态消费一致性，再决定是否做五轴分层部分改造。",
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "metric_gate_change",
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_trend_transition_mainline_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    framework = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    consensus = (
        report.get("multi_index_axis_consensus_review")
        if isinstance(report.get("multi_index_axis_consensus_review"), dict)
        else {}
    )
    axis_rows_by_id = {
        str(row.get("axis_id") or ""): row
        for row in (priority.get("axis_rows") or [])
        if isinstance(row, dict)
    }
    semantic_agreement = _safe_float(summary.get("semantic_agreement_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    transition_risk = _safe_float(transition.get("transition_risk_rate_mean"))
    trend_axis = axis_rows_by_id.get("trend_axis") or {}
    transition_axis = axis_rows_by_id.get("transition_axis") or {}
    trend_ready = bool(semantic_agreement is not None and semantic_agreement >= 0.50)
    transition_ready = bool(
        turn_capture is not None
        and turn_capture >= 0.30
        and (turn_false_positive is None or turn_false_positive <= 0.60)
    )
    focus_rows = [
        {
            "axis_id": "trend_axis",
            "axis_name": "趋势轴",
            "business_question": "上行、下行、震荡是否识别准确。",
            "primary_metric": "semantic_agreement_rate_mean",
            "primary_metric_value": semantic_agreement,
            "target_reference": 0.50,
            "ready_for_candidate_input": trend_ready,
            "main_blockers": trend_axis.get("main_blockers") or [],
            "supporting_metrics": {
                "multi_index_divergence_rate_mean": summary.get("multi_index_divergence_rate_mean"),
                "consensus_top_driver_axis": consensus.get("consensus_top_driver_axis"),
            },
            "recommended_probe": "semantic_proxy_mismatch_by_index_and_window",
            "human_read": "趋势轴不准时，RL 会学错大方向；必须先证明上行/下行/震荡描述可靠。",
        },
        {
            "axis_id": "transition_axis",
            "axis_name": "转折轴",
            "business_question": "临近变盘和拐点风险是否识别准确，误报漏报如何。",
            "primary_metric": "turn_capture_rate_mean",
            "primary_metric_value": turn_capture,
            "target_reference": 0.30,
            "ready_for_candidate_input": transition_ready,
            "main_blockers": transition_axis.get("main_blockers") or [],
            "supporting_metrics": {
                "turn_false_positive_rate_mean": turn_false_positive,
                "transition_risk_rate_mean": transition_risk,
                "recommended_readonly_policy": (
                    (transition.get("denoise_policy_review") or {}).get("recommended_readonly_policy")
                    if isinstance(transition.get("denoise_policy_review"), dict)
                    else None
                ),
            },
            "recommended_probe": "missed_turn_and_false_positive_profile_by_index",
            "human_read": "转折轴不准时，系统会在该防守或换挡时慢半拍；先看漏报和误报，不直接接交易开关。",
        },
    ]
    sector_crosscheck = (
        framework.get("sector_breadth_crosscheck")
        if isinstance(framework.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    market_state_axes = (
        framework.get("market_state_axes_by_index")
        if isinstance(framework.get("market_state_axes_by_index"), list)
        else []
    )
    status = "mainline_focus_ready"
    if trend_ready and transition_ready:
        status = "candidate_input_watchlist_only"
    elif not trend_ready and not transition_ready:
        status = "trend_and_transition_need_repair"
    elif not trend_ready:
        status = "trend_axis_needs_repair"
    elif not transition_ready:
        status = "transition_axis_needs_repair"
    return {
        "review_version": "market_env_trend_transition_mainline_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "回到五轴主线：先验证趋势方向是否准、转折风险是否漏报/误报，再讨论 RL 或交易输入。",
        "focus_axis_rows": focus_rows,
        "market_sector_boundary": {
            "market_sector_framework_status": framework.get("status"),
            "market_state_axes_index_count": len([row for row in market_state_axes if isinstance(row, dict)]),
            "sector_breadth_crosscheck": {
                "status": sector_crosscheck.get("status"),
                "crosscheck_signal": sector_crosscheck.get("crosscheck_signal"),
                "health_state": sector_crosscheck.get("health_state"),
                "risk_note": sector_crosscheck.get("risk_note"),
            },
            "sector_env_read": (
                "SectorEnv 只能作为 governed-safe 旁证；历史成员边界不完整时，不能伪造成旧历史真值。"
            ),
        },
        "rl_trade_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_trading_or_position_signal": False,
            "reason": "趋势轴语义一致率和转折轴误报/漏报仍需只读复核，未达到正式消费者边界。",
        },
        "recommended_next_step": (
            "优先做趋势轴语义错配按指数/窗口复核，并同步保留转折轴漏报误报画像；"
            "停止继续扩写低波子桶，除非它能解释趋势或转折主线指标。"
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


def _build_trend_axis_top_mismatch_window_sample_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
) -> dict[str, Any]:
    trend_review = (
        report.get("trend_axis_semantic_mismatch_window_review")
        if isinstance(report.get("trend_axis_semantic_mismatch_window_review"), dict)
        else {}
    )
    focus_rows = trend_review.get("window_focus_rows") if isinstance(trend_review.get("window_focus_rows"), list) else []
    target_pairs = {
        ("trend_down", "high_volatility"),
        ("low_volatility", "neutral"),
    }
    focus_pair_rows: list[dict[str, Any]] = []
    sample_rows: list[dict[str, Any]] = []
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
            confidence = pd.to_numeric(pair_frame.get("market_env_confidence"), errors="coerce")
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


def _build_axis_observation_candidate_spec_review(report: dict[str, Any]) -> dict[str, Any]:
    semantic_boundary = (
        report.get("probability_top1_label_semantic_boundary_candidate_review")
        if isinstance(report.get("probability_top1_label_semantic_boundary_candidate_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    mainline = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    axis_rows = axis_priority.get("axis_rows") if isinstance(axis_priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    candidate_specs = [
        {
            "axis_id": "trend_axis",
            "candidate_field_family": "trend_direction_and_quality_facts",
            "candidate_field_examples": [
                "market_trend_direction",
                "market_trend_strength",
                "semantic_proxy_mismatch_rate_by_window",
            ],
            "business_use_if_promoted": "帮助 RL 区分上行、下行、震荡，不再只读单一 market_environment。",
        },
        {
            "axis_id": "volatility_axis",
            "candidate_field_family": "volatility_state_facts",
            "candidate_field_examples": [
                "market_volatility_state",
                "volatility_percentile",
                "low_medium_high_volatility_boundary_read",
            ],
            "business_use_if_promoted": "帮助 RL 区分低波、中波、高波，避免把趋势风险误读成波动风险。",
        },
        {
            "axis_id": "location_axis",
            "candidate_field_family": "market_position_facts",
            "candidate_field_examples": [
                "drawdown_from_60d_high",
                "rally_from_60d_low",
            ],
            "business_use_if_promoted": "帮助 RL 判断高位、低位、回撤、反弹位置。",
        },
        {
            "axis_id": "transition_axis",
            "candidate_field_family": "transition_risk_facts",
            "candidate_field_examples": [
                "transition_risk_readonly",
                "recommended_policy_false_positive_profile",
                "probability_top1_turn_capture_rate",
            ],
            "business_use_if_promoted": "帮助 RL 识别临近变盘，但当前高误报未修前不得接线。",
        },
        {
            "axis_id": "confidence_stability_axis",
            "candidate_field_family": "confidence_and_stability_facts",
            "candidate_field_examples": [
                "market_env_confidence",
                "confidence_ece_proxy",
                "short_run_instability",
            ],
            "business_use_if_promoted": "帮助 RL 识别不确定状态，避免低置信样本冒充确定环境。",
        },
    ]
    candidate_axis_rows: list[dict[str, Any]] = []
    blockers: list[str] = []
    for spec in candidate_specs:
        axis_id = str(spec["axis_id"])
        source_row = axis_by_id.get(axis_id, {})
        readiness = str(source_row.get("rl_candidate_readiness") or "research_only_evidence_gap")
        gap_score = _safe_float(source_row.get("gap_score"))
        blockers_for_axis = list(source_row.get("main_blockers") or [])
        if readiness != "candidate_observing":
            blockers.append(f"{axis_id}:{readiness}")
        candidate_axis_rows.append(
            {
                **spec,
                "source_axis_readiness": readiness,
                "source_gap_score": gap_score,
                "main_blockers": blockers_for_axis,
                "observation_candidate_status": "blocked_research_only",
                "ready_for_rl_observation": False,
                "minimum_evidence_before_promotion": [
                    "stable_history_window_accuracy",
                    "by_index_and_year_no_major_reversal",
                    "feature_contract_and_observation_space_version",
                    "offline_rl_ablation_no_harm",
                ],
            }
        )
    semantic_ready = bool(semantic_boundary.get("ready_for_formal_promotion") is True)
    if not semantic_ready:
        blockers.append("market_environment_semantic_boundary_not_promoted")
    if str(mainline.get("status") or "") not in {"candidate_input_watchlist_only"}:
        blockers.append(f"trend_transition_mainline_status:{mainline.get('status')}")
    if str(transition_profile.get("status") or "") in {
        "miss_and_false_positive_need_repair",
        "false_positive_need_repair",
        "missed_turn_need_repair",
    }:
        blockers.append(f"transition_profile_status:{transition_profile.get('status')}")
    return {
        "review_version": "axis_observation_candidate_spec_review_v1",
        "status": "blocked_research_only" if blockers else "candidate_watchlist_only",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "未来 RL 如果要读 MarketEnv 五轴，候选字段、证据缺口和禁止接线条件是什么。",
        "source_reviews": {
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
            "market_env_trend_transition_mainline_review": mainline.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get(
                "review_version"
            ),
        },
        "candidate_axis_rows": candidate_axis_rows,
        "promotion_blockers": sorted(set(blockers)),
        "required_contracts_before_rl": [
            "PROJECT_CONTRACTS_observation_contract_update",
            "RL_MAINLINE_GUIDE_observation_feature_names_update",
            "observation_space_shape_and_feature_names_version",
            "latest_history_manifest_and_rollback_policy",
            "offline_training_ablation_and_no_trade_write_verification",
        ],
        "rl_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_training_schedule_change": False,
            "ready_for_reward_or_action_change": False,
            "reason": "五轴仍是 research-only；本字段只列候选规格，不改变 RL 输入。",
        },
        "recommended_next_step": (
            "先保留为 axis observation 候选清单；只有当五轴准确率、稳定性、转折误报和置信来源都通过历史验证后，"
            "才能另起 RL observation 契约变更。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_location_axis_rl_observation_contract_precheck_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    stability = (
        location_review.get("stability_read")
        if isinstance(location_review.get("stability_read"), dict)
        else {}
    )
    axis_rows = axis_priority.get("axis_rows") if isinstance(axis_priority.get("axis_rows"), list) else []
    location_axis_row = next(
        (
            row
            for row in axis_rows
            if isinstance(row, dict) and str(row.get("axis_id") or "") == "location_axis"
        ),
        {},
    )
    candidate_axis_rows = (
        observation_spec.get("candidate_axis_rows")
        if isinstance(observation_spec.get("candidate_axis_rows"), list)
        else []
    )
    observation_location_row = next(
        (
            row
            for row in candidate_axis_rows
            if isinstance(row, dict) and str(row.get("axis_id") or "") == "location_axis"
        ),
        {},
    )
    stable_across_index = bool(stability.get("stable_across_index") is True)
    stable_across_year = bool(stability.get("stable_across_year") is True)
    observed = stable_across_index and stable_across_year
    blockers = set(str(item) for item in stability.get("blocker_reasons") or [] if str(item or ""))
    blockers.add("offline_rl_ablation_missing")
    blockers.add("observation_contract_not_defined")
    blockers.add("formal_feature_set_version_not_defined")
    if not observed:
        blockers.add("location_axis_cross_index_or_year_stability_not_proven")
    status = (
        "precheck_ready_but_blocked_research_only"
        if observed
        else "precheck_blocked_research_only"
    )
    candidate_fields = [
        {
            "field_name": "drawdown_from_60d_high",
            "field_role": "past_fact_numeric",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "same_day_or_past_market_facts_only",
        },
        {
            "field_name": "rally_from_60d_low",
            "field_role": "past_fact_numeric",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "same_day_or_past_market_facts_only",
        },
        {
            "field_name": "location_axis_bucket_onehot_or_ordinal_draft",
            "field_role": "derived_past_fact_bucket",
            "observation_policy": "draft_encoding_choice_required",
            "source_policy": "derived_only_from_drawdown_and_rally_facts",
        },
        {
            "field_name": "deep_drawdown_flag",
            "field_role": "derived_past_fact_binary",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "derived_only_from_drawdown_from_60d_high",
        },
    ]
    return {
        "review_version": "location_axis_rl_observation_contract_precheck_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "location_axis",
        "business_question": "位置轴未来进入 RL observation 前，候选字段、契约缺口和离线消融要求是什么。",
        "source_reviews": {
            "location_axis_standalone_validation_review": location_review.get("review_version"),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "source_readiness": {
            "location_review_status": location_review.get("status"),
            "location_axis_rl_candidate_readiness": location_axis_row.get(
                "rl_candidate_readiness"
            ),
            "axis_observation_candidate_status": observation_location_row.get(
                "observation_candidate_status"
            ),
            "stable_across_index": stable_across_index,
            "stable_across_year": stable_across_year,
            "sample_count_total": location_review.get("sample_count_total"),
        },
        "candidate_observation_fields": candidate_fields,
        "field_policy": {
            "classification_uses_future_data": False,
            "allowed_observation_source": "same_day_or_past_facts_only",
            "validation_only_fields": [
                "future_20d_return",
                "future_20d_max_drawdown",
            ],
            "future_fields_must_not_enter_observation": True,
        },
        "proposed_contract_draft": {
            "observation_schema_version": "market_env_location_axis_observation_draft_v1",
            "feature_set_id": "market_env_location_axis_feature_delta_draft_v1",
            "feature_names_delta": [
                "drawdown_from_60d_high",
                "rally_from_60d_low",
                "location_axis_bucket_onehot_or_ordinal_draft",
                "deep_drawdown_flag",
            ],
            "observation_space_shape_delta": "not_applied",
            "training_schedule_delta": "not_applied",
            "latest_history_manifest_delta": "not_applied",
        },
        "offline_ablation_plan": {
            "required_before_any_rl_observation_change": True,
            "mode": "paired_control_no_trade_write",
            "baseline": "current_rl_observation_contract",
            "candidate": "current_contract_plus_location_axis_draft_fields",
            "minimum_checks": [
                "same_training_window_and_seed_policy",
                "no_trade_write_no_position_write",
                "return_drawdown_turnover_and_action_distribution_compare",
                "per_trader_and_market_regime_no_harm_read",
            ],
        },
        "rollback_policy": {
            "not_needed_for_this_readonly_precheck": True,
            "required_if_promoted_later": [
                "feature_set_id_can_revert_to_incumbent",
                "observation_schema_version_can_revert_to_incumbent",
                "previous_incumbent_manifest_kept",
                "serving_fallback_must_be_explicit_block_or_previous_incumbent",
            ],
        },
        "promotion_blockers": sorted(blockers),
        "rl_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_training_schedule_change": False,
            "ready_for_reward_or_action_change": False,
            "ready_for_formal_promotion": False,
            "reason": "本轮只做契约预评审；位置轴未完成离线 RL 消融和正式 observation 契约变更。",
        },
        "recommended_next_step": (
            "先做 paired-control 离线 RL 消融设计；只有消融证明收益/回撤/动作分布无伤害，"
            "再另起正式 observation contract 变更。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_transition_axis_miss_false_positive_profile_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    mainline = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    denoise = (
        transition.get("denoise_policy_review")
        if isinstance(transition.get("denoise_policy_review"), dict)
        else {}
    )
    policies = denoise.get("policies") if isinstance(denoise.get("policies"), list) else []
    recommended_policy_id = str(denoise.get("recommended_readonly_policy") or "")
    recommended_policy = next(
        (
            policy
            for policy in policies
            if isinstance(policy, dict) and str(policy.get("policy_id") or "") == recommended_policy_id
        ),
        {},
    )
    raw_policy = next(
        (
            policy
            for policy in policies
            if isinstance(policy, dict) and str(policy.get("policy_id") or "") == "raw_or_v1"
        ),
        {},
    )
    false_positive_profile = (
        denoise.get("false_positive_profile")
        if isinstance(denoise.get("false_positive_profile"), dict)
        else {}
    )
    fp_by_index = {
        str(row.get("index_symbol") or ""): row
        for row in false_positive_profile.get("by_index") or []
        if isinstance(row, dict)
    }
    by_index_rows: list[dict[str, Any]] = []
    for row in transition.get("by_index") or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("index_symbol") or "")
        denoise_row = (
            row.get("denoise_policy_review")
            if isinstance(row.get("denoise_policy_review"), dict)
            else {}
        )
        index_policy = next(
            (
                policy
                for policy in denoise_row.get("policies") or []
                if isinstance(policy, dict)
                and str(policy.get("policy_id") or "") == recommended_policy_id
            ),
            {},
        )
        by_index_rows.append(
            {
                "index_symbol": symbol,
                "raw_turn_capture_rate": row.get("turn_capture_rate"),
                "raw_turn_false_positive_rate": row.get("turn_false_positive_rate"),
                "recommended_policy_id": recommended_policy_id,
                "recommended_turn_capture_rate": index_policy.get("turn_capture_rate"),
                "recommended_turn_false_positive_rate": index_policy.get(
                    "turn_false_positive_rate"
                ),
                "recommended_missed_count": index_policy.get("missed_count"),
                "recommended_false_positive_count": index_policy.get("false_positive_count"),
                "false_positive_profile": fp_by_index.get(symbol, {}),
            }
        )
    formal_turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    transition_radar_capture = _safe_float(transition.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    status = "no_data"
    if transition:
        status = "transition_axis_watchlist_only"
    if (formal_turn_capture is not None and formal_turn_capture < 0.30) and (
        turn_false_positive is not None and turn_false_positive > 0.60
    ):
        status = "miss_and_false_positive_need_repair"
    elif formal_turn_capture is not None and formal_turn_capture < 0.30:
        status = "missed_turn_need_repair"
    elif turn_false_positive is not None and turn_false_positive > 0.60:
        status = "false_positive_need_repair"
    raw_missed_count = int(raw_policy.get("missed_count_total") or 0)
    recommended_missed_count = int(recommended_policy.get("missed_count_total") or 0)
    recommended_capture = _safe_float(recommended_policy.get("turn_capture_rate_mean"))
    capture_gap_active = bool(formal_turn_capture is not None and formal_turn_capture < 0.30)
    radar_still_misses = bool(
        transition_radar_capture is not None and transition_radar_capture < 0.80
    )
    denoise_miss_cost = bool(recommended_missed_count > raw_missed_count)
    missed_rootcause_candidates = [
        item
        for item, active in (
            ("probability_top1_state_change_lags_actual_turn", capture_gap_active),
            ("transition_radar_still_misses_actual_turn", radar_still_misses),
            ("denoise_policy_trades_false_positive_for_missed_turn", denoise_miss_cost),
        )
        if active
    ]
    missed_business_status = (
        "potential_late_reaction_risk"
        if capture_gap_active or radar_still_misses
        else "observe_only"
    )
    business_missed_turn_read = {
        "status": missed_business_status,
        "business_question": "漏报会不会让系统在真实变盘后仍按旧市场状态理解，导致反应慢。",
        "probability_top1_turn_capture_rate_mean": formal_turn_capture,
        "transition_radar_turn_capture_rate_mean": transition_radar_capture,
        "recommended_turn_capture_rate_mean": recommended_capture,
        "raw_missed_count_total": raw_missed_count,
        "recommended_missed_count_total": recommended_missed_count,
        "rootcause_candidates": missed_rootcause_candidates,
        "potential_late_reaction_risk": bool(missed_business_status == "potential_late_reaction_risk"),
        "business_cost_read": (
            "真实转折捕获偏弱；如果接交易，容易在市场已经转向后仍按旧状态行动，"
            "造成止损慢、再入场慢或仓位节奏慢半拍。"
            if missed_business_status == "potential_late_reaction_risk"
            else "当前漏报证据不足以说明明确交易伤害，继续观察。"
        ),
        "recommended_business_policy": (
            "repair_missed_turn_read_before_any_trade_connection"
            if missed_business_status == "potential_late_reaction_risk"
            else "keep_watchlist_only"
        ),
        "must_not_do": [
            "do_not_change_training_target_from_this_read",
            "do_not_change_trading_or_position_from_this_read",
            "do_not_hide_missed_turn_by_over_smoothing",
        ],
    }
    fp_rate = _safe_float(false_positive_profile.get("false_positive_rate_within_policy_mean"))
    no_strong_rate = _safe_float(false_positive_profile.get("no_strong_component_rate_mean"))
    ma_gap_only_rate = _safe_float(false_positive_profile.get("ma_gap_only_rate_mean"))
    rsi_only_rate = _safe_float(false_positive_profile.get("rsi_shock_only_rate_mean"))
    fp_low_confidence_rate = _safe_float(false_positive_profile.get("low_confidence_rate_mean"))
    noise_score_values = [
        value
        for value in (
            no_strong_rate,
            ma_gap_only_rate,
            rsi_only_rate,
        )
        if value is not None
    ]
    noise_signal_score = float(max(noise_score_values)) if noise_score_values else None
    over_de_risk = bool(
        fp_rate is not None
        and fp_rate > 0.60
        and (noise_signal_score is None or noise_signal_score >= 0.20)
    )
    reasonable_watch = bool(
        fp_rate is not None
        and fp_rate > 0.60
        and fp_low_confidence_rate is not None
        and fp_low_confidence_rate >= 0.50
        and not over_de_risk
    )
    business_status = (
        "potential_over_de_risk_from_noisy_turn_alerts"
        if over_de_risk
        else "reasonable_watch_but_not_trade_signal"
        if reasonable_watch
        else "observe_only"
    )
    business_false_positive_read = {
        "status": business_status,
        "business_question": "误报会不会让真实交易过早降仓、错过趋势，还是只应作为观察提醒。",
        "false_positive_rate_within_policy_mean": fp_rate,
        "no_strong_component_rate_mean": no_strong_rate,
        "ma_gap_only_rate_mean": ma_gap_only_rate,
        "rsi_shock_only_rate_mean": rsi_only_rate,
        "low_confidence_rate_mean": fp_low_confidence_rate,
        "noise_signal_score": noise_signal_score,
        "potential_over_de_risk": over_de_risk,
        "reasonable_uncertainty_watch_possible": reasonable_watch,
        "business_cost_read": (
            "误报率高且噪音组件占比不低；如果接交易，容易把正常趋势中的小波动误当变盘，"
            "造成过早降仓或错过趋势。"
            if over_de_risk
            else "误报更多像低置信观察提醒；只能用于人工复核，不能自动降仓。"
            if reasonable_watch
            else "当前证据不足以说明误报会造成明确交易伤害，继续观察。"
        ),
        "recommended_business_policy": (
            "keep_watchlist_only_and_require_stronger_confirmation"
            if over_de_risk
            else "keep_watchlist_only"
        ),
        "must_not_do": [
            "do_not_reduce_position_from_this_read",
            "do_not_block_orders_from_this_read",
            "do_not_train_rl_or_model_from_this_read",
        ],
    }
    return {
        "review_version": "transition_axis_miss_false_positive_profile_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": mainline.get("review_version"),
        "business_question": "转折轴漏报多少真实拐点、误报主要来自哪些组件和环境分布。",
        "missed_turn_summary": {
            "probability_top1_turn_capture_rate_mean": summary.get("turn_capture_rate_mean"),
            "transition_radar_turn_capture_rate_mean": transition.get("turn_capture_rate_mean"),
            "recommended_policy_id": recommended_policy_id,
            "recommended_turn_capture_rate_mean": recommended_policy.get(
                "turn_capture_rate_mean"
            ),
            "probability_top1_capture_read": (
                "概率 Top1 单标签读法自身转折捕获偏弱；transition 雷达只能作为只读补充，不能替代正式消费者。"
                if formal_turn_capture is not None and formal_turn_capture < 0.30
                else "概率 Top1 单标签转折捕获未触发本轮弱项阈值。"
            ),
            "transition_radar_capture_read": (
                "只读 transition 雷达覆盖真实转折，但必须同时治理高误报。"
                if transition_radar_capture is not None and transition_radar_capture >= 0.80
                else "只读 transition 雷达仍需同时检查漏报。"
            ),
            "raw_missed_count_total": raw_missed_count,
            "recommended_missed_count_total": recommended_missed_count,
            "business_missed_turn_read": business_missed_turn_read,
        },
        "false_positive_summary": {
            "raw_turn_false_positive_rate_mean": transition.get(
                "turn_false_positive_rate_mean"
            ),
            "recommended_policy_id": recommended_policy_id,
            "recommended_turn_false_positive_rate_mean": recommended_policy.get(
                "turn_false_positive_rate_mean"
            ),
            "raw_false_positive_count_total": raw_policy.get("false_positive_count_total"),
            "recommended_false_positive_count_total": recommended_policy.get(
                "false_positive_count_total"
            ),
            "false_positive_profile": {
                "profile_version": false_positive_profile.get("profile_version"),
                "profile_policy_id": false_positive_profile.get("profile_policy_id"),
                "false_positive_count_total": false_positive_profile.get(
                    "false_positive_count_total"
                ),
                "false_positive_rate_within_policy_mean": false_positive_profile.get(
                    "false_positive_rate_within_policy_mean"
                ),
                "top_component_combinations": false_positive_profile.get(
                    "top_component_combinations"
                ),
                "component_counts": false_positive_profile.get("component_counts"),
                "probability_top1_label_distribution": false_positive_profile.get(
                    "probability_top1_label_distribution"
                ),
                "semantic_proxy_environment_distribution": false_positive_profile.get(
                    "semantic_proxy_environment_distribution"
                ),
                "low_confidence_rate_mean": false_positive_profile.get(
                    "low_confidence_rate_mean"
                ),
                "ma_gap_only_rate_mean": false_positive_profile.get(
                    "ma_gap_only_rate_mean"
                ),
                "rsi_shock_only_rate_mean": false_positive_profile.get(
                    "rsi_shock_only_rate_mean"
                ),
                "no_strong_component_rate_mean": false_positive_profile.get(
                    "no_strong_component_rate_mean"
                ),
            },
            "business_false_positive_read": business_false_positive_read,
        },
        "by_index": by_index_rows,
        "recommended_next_step": (
            "若漏报仍高，先查真实 MA 转折附近是否被 neutral/low_volatility 吸收；"
            "若误报仍高，优先检查推荐策略的 component 组合是否缺少强趋势确认。"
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


def _build_market_env_four_axis_repair_focus_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    trend_transition = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    market_sector = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    axis_rows = priority.get("axis_rows") if isinstance(priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    flat_label_pairs = (
        flatness.get("top_flat_label_pair_rows")
        if isinstance(flatness.get("top_flat_label_pair_rows"), list)
        else []
    )
    top_pairs = [row for row in flat_label_pairs[:3] if isinstance(row, dict)]
    focus_specs = [
        {
            "axis_id": "trend_axis",
            "repair_question": "low_volatility / trend_down / neutral 混淆中，趋势方向是否被单标签吞掉。",
            "repair_method": "复核趋势语义错配窗口和趋势/震荡代理，不改正式 market_environment。",
            "source_review": trend_transition.get("review_version"),
        },
        {
            "axis_id": "volatility_axis",
            "repair_question": "低波、中波、高波事实是否被 low_volatility 过宽吸收。",
            "repair_method": "把 low_volatility 只作为波动轴问题拆解，不继续当单一交易状态。",
            "source_review": flatness.get("review_version"),
        },
        {
            "axis_id": "transition_axis",
            "repair_question": "边界混淆是否集中在临近变盘、拐点漏报或误报窗口。",
            "repair_method": "用漏报/误报画像复核边界样本，不把变盘雷达接成交易开关。",
            "source_review": transition_profile.get("review_version"),
        },
        {
            "axis_id": "confidence_stability_axis",
            "repair_question": "概率过平、低置信和短状态段是否来自同一批边界样本。",
            "repair_method": "先做概率校准与状态稳定只读复核，不调模型阈值或交易阈值。",
            "source_review": flatness.get("review_version"),
        },
    ]
    focus_axis_rows: list[dict[str, Any]] = []
    for spec in focus_specs:
        axis = axis_by_id.get(str(spec["axis_id"]), {})
        focus_axis_rows.append(
            {
                **spec,
                "axis_name": axis.get("axis_name"),
                "priority_level": axis.get("priority_level"),
                "gap_score": axis.get("gap_score"),
                "main_blockers": axis.get("main_blockers") or [],
                "current_primary_metric": {
                    "metric": axis.get("primary_metric"),
                    "value": axis.get("primary_metric_value"),
                    "target_reference": axis.get("target_reference"),
                },
                "candidate_data_policy": "validation_only_existing_facts",
                "formal_ready": False,
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    boundary_pair_to_axis_map: list[dict[str, Any]] = []
    for row in top_pairs:
        pair = str(row.get("pair") or "")
        mapped_axes = ["confidence_stability_axis"]
        if "trend_down" in pair or "trend_up" in pair or "neutral" in pair:
            mapped_axes.append("trend_axis")
        if "low_volatility" in pair or "high_volatility" in pair:
            mapped_axes.append("volatility_axis")
        if "neutral" in pair:
            mapped_axes.append("transition_axis")
        boundary_pair_to_axis_map.append(
            {
                "pair": pair,
                "sample_count": row.get("sample_count"),
                "sample_share_within_listed_flat_pairs": row.get(
                    "sample_share_within_listed_flat_pairs"
                ),
                "mapped_axis_ids": sorted(set(mapped_axes)),
                "human_read": "该边界样本必须回到多个轴解释，不能继续当单一 low_volatility 子桶治理。",
            }
        )
    excluded_axis_rows = [
        {
            "axis_id": "location_axis",
            "reason": "位置轴已有 standalone validation，当前不是概率偏平的第一主因；保持观察，不作为本轮主攻。",
            "source_review": (
                report.get("location_axis_standalone_validation_review", {}).get("review_version")
                if isinstance(report.get("location_axis_standalone_validation_review"), dict)
                else None
            ),
        }
    ]
    status = "four_axis_focus_ready" if focus_axis_rows and boundary_pair_to_axis_map else "no_data"
    return {
        "review_version": "market_env_four_axis_repair_focus_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "当前概率混淆如何同时推动趋势、波动、转折、置信稳定 4 个较差轴，避免继续钻单个子桶。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "market_env_trend_transition_mainline_review": trend_transition.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "focus_axis_rows": focus_axis_rows,
        "boundary_pair_to_axis_map": boundary_pair_to_axis_map,
        "excluded_axis_rows": excluded_axis_rows,
        "anti_tunnel_policy": {
            "single_bucket_deep_dive_allowed": False,
            "required_next_work_shape": "bounded_four_axis_boundary_candidate_design_readonly",
            "human_read": "后续必须让一个边界样本同时回答趋势、波动、转折、置信稳定，不再只围绕 low_volatility 命名扩写。",
        },
        "recommended_next_step": (
            "围绕 top 边界样本设计四轴只读候选实验：趋势语义、波动事实、转折上下文、置信稳定必须同表验收。"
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


def _four_axis_boundary_candidate_profile(rows: list[dict[str, Any]]) -> dict[str, Any]:
    profile = _boundary_fact_profile(rows)
    if not rows:
        return {
            **profile,
            "trend_axis_read": {
                "semantic_match_rate": None,
                "semantic_mismatch_rate": None,
                "market_trend_direction_distribution": {},
                "market_trend_strength_mean": None,
            },
            "volatility_axis_read": {
                "market_volatility_state_distribution": {},
                "volatility_percentile_mean": None,
                "volatility_ratio_mean": None,
            },
            "transition_axis_read": {
                "turn_overlap_rate": None,
                "neutral_boundary_share": None,
            },
            "confidence_stability_axis_read": {
                "low_confidence_rate": None,
                "short_state_run_rate": None,
                "top2_margin_mean": None,
                "market_env_confidence_mean": None,
                "prediction_source_distribution": {},
            },
        }
    frame = pd.DataFrame(rows)

    semantic_mismatch_rate = _safe_float(profile.get("semantic_mismatch_rate"))
    neutral_count = int(
        frame["boundary_pair"].astype(str).str.contains("neutral", regex=False).sum()
    ) if "boundary_pair" in frame.columns else 0
    return {
        **profile,
        "trend_axis_read": {
            "semantic_match_rate": (
                float(1.0 - semantic_mismatch_rate) if semantic_mismatch_rate is not None else None
            ),
            "semantic_mismatch_rate": semantic_mismatch_rate,
            "probability_top1_label_distribution": profile.get(
                "probability_top1_label_distribution"
            ),
            "semantic_proxy_distribution": profile.get("semantic_proxy_distribution"),
            "market_trend_direction_distribution": profile.get("market_trend_direction_distribution"),
            "market_trend_strength_mean": profile.get("market_trend_strength_mean"),
        },
        "volatility_axis_read": {
            "market_volatility_state_distribution": profile.get("market_volatility_state_distribution"),
            "volatility_percentile_mean": profile.get("volatility_percentile_mean"),
            "volatility_ratio_mean": profile.get("volatility_ratio_mean"),
        },
        "transition_axis_read": {
            "turn_overlap_rate": float(frame["turn_overlap"].astype(bool).mean())
            if "turn_overlap" in frame.columns
            else None,
            "neutral_boundary_share": float(neutral_count / len(frame)) if len(frame) else None,
        },
        "confidence_stability_axis_read": {
            "low_confidence_rate": profile.get("low_confidence_rate"),
            "short_state_run_rate": profile.get("short_run_context_rate"),
            "top2_margin_mean": profile.get("top2_margin_mean"),
            "market_env_confidence_mean": profile.get("market_env_confidence_mean"),
            "prediction_source_distribution": profile.get("prediction_source_distribution"),
        },
        "future_validation_only_read": {
            "future_20d_return_validation_only_mean": _frame_numeric_mean(
                frame, "future_20d_return"
            ),
            "future_20d_max_drawdown_validation_only_mean": _frame_numeric_mean(
                frame, "future_20d_max_drawdown"
            ),
            "must_not_use_for_classification": True,
        },
    }


def _build_four_axis_candidate_rule_row(
    *,
    rule_id: str,
    human_read: str,
    source_rows: list[dict[str, Any]],
    selected_rows: list[dict[str, Any]],
    rule: str,
    axis_ids: list[str],
) -> dict[str, Any]:
    source_count = int(len(source_rows))
    selected_count = int(len(selected_rows))
    return {
        "rule_id": rule_id,
        "status": "candidate_observing" if selected_rows else "no_matching_rows",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "classification_uses_future_data": False,
        "rule": rule,
        "mapped_axis_ids": axis_ids,
        "sample_count": selected_count,
        "sample_share_within_boundary_scope": (
            float(selected_count / source_count) if source_count > 0 else None
        ),
        "four_axis_profile": _four_axis_boundary_candidate_profile(selected_rows),
        "human_read": human_read,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_minimal_four_axis_candidate_rule_draft(
    *,
    rows: list[dict[str, Any]],
    required_axes_represented: bool,
) -> dict[str, Any]:
    medium_semantic_low_conf = [
        row
        for row in rows
        if str(row.get("market_volatility_state") or "").strip().lower() == "medium"
        and bool(row.get("semantic_mismatch"))
        and bool(row.get("low_confidence"))
    ]
    downward_boundary = [
        row
        for row in rows
        if "trend_down" in _normalize_boundary_pair_text(row.get("boundary_pair"))
        and str(row.get("market_trend_direction") or "").strip().lower() == "downward"
    ]
    neutral_transition_watch = [
        row
        for row in rows
        if "neutral" in _normalize_boundary_pair_text(row.get("boundary_pair"))
        and (
            bool(row.get("turn_overlap"))
            or str(row.get("market_trend_direction") or "").strip().lower() == "sideways"
            or (_safe_float(row.get("top2_margin")) is not None and float(row.get("top2_margin") or 0.0) < 0.05)
        )
    ]
    rule_rows = [
        _build_four_axis_candidate_rule_row(
            rule_id="medium_volatility_semantic_mismatch_low_confidence_boundary",
            human_read=(
                "边界样本同时具备中波事实、语义错配和低置信；优先作为波动轴与置信稳定轴的只读修复候选。"
            ),
            source_rows=rows,
            selected_rows=medium_semantic_low_conf,
            rule=(
                "market_volatility_state == medium and semantic_mismatch == true "
                "and low_confidence == true"
            ),
            axis_ids=["volatility_axis", "confidence_stability_axis", "trend_axis"],
        ),
        _build_four_axis_candidate_rule_row(
            rule_id="downward_trend_probability_boundary",
            human_read=(
                "低波/下跌边界且 K 线趋势方向向下；优先作为趋势轴语义边界的只读修复候选。"
            ),
            source_rows=rows,
            selected_rows=downward_boundary,
            rule="boundary_pair contains trend_down and market_trend_direction == downward",
            axis_ids=["trend_axis", "volatility_axis", "confidence_stability_axis"],
        ),
        _build_four_axis_candidate_rule_row(
            rule_id="neutral_transition_watch_boundary",
            human_read=(
                "低波/震荡边界且接近转折、横盘或概率间隔极小；优先作为转折轴观察候选。"
            ),
            source_rows=rows,
            selected_rows=neutral_transition_watch,
            rule=(
                "boundary_pair contains neutral and "
                "(turn_overlap == true or market_trend_direction == sideways or top2_margin < 0.05)"
            ),
            axis_ids=["transition_axis", "trend_axis", "confidence_stability_axis"],
        ),
    ]
    sample_count = int(len(rows))
    active_rule_count = sum(1 for row in rule_rows if int(row.get("sample_count") or 0) > 0)
    medium_rule_share = (
        _safe_float(rule_rows[0].get("sample_share_within_boundary_scope")) if rule_rows else None
    )
    return {
        "status": "draft_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "draft_version": "market_env_four_axis_minimal_candidate_rule_draft_v1",
        "business_question": "是否存在足够小、可解释、只读的四轴候选规则，用于下一轮验证边界表达是否改善。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "candidate_rule_rows": rule_rows,
        "support_conditions": [
            {
                "condition_id": "boundary_scope_has_samples",
                "rule": "target boundary sample_count_total >= 100",
                "current_status": "pass" if sample_count >= 100 else "fail",
                "current_value": sample_count,
            },
            {
                "condition_id": "four_required_axes_represented",
                "rule": "trend/volatility/transition/confidence_stability axes are all represented",
                "current_status": "pass" if required_axes_represented else "fail",
            },
            {
                "condition_id": "minimal_rules_have_matching_rows",
                "rule": "at least two candidate rules have matching rows",
                "current_status": "pass" if active_rule_count >= 2 else "fail",
                "current_value": active_rule_count,
            },
            {
                "condition_id": "medium_volatility_boundary_is_material",
                "rule": "medium-volatility semantic-mismatch low-confidence rule covers at least 30% of boundary rows",
                "current_status": (
                    "pass" if medium_rule_share is not None and medium_rule_share >= 0.30 else "fail"
                ),
                "current_value": medium_rule_share,
            },
            {
                "condition_id": "formal_promotion_forbidden",
                "rule": "this draft cannot change labels, training target, RL, trading, position sizing, or Team Gate",
                "current_status": "observe_only",
            },
        ],
        "next_validation_metrics": [
            "semantic_mismatch_rate_delta",
            "medium_volatility_misclassification_share_delta",
            "turn_overlap_rate_delta",
            "low_confidence_rate_delta",
            "top2_margin_mean_delta",
            "short_state_run_rate_delta",
        ],
        "stop_conditions": [
            "如果候选规则只能降低一个指标、却让趋势/波动/转折/置信稳定任一轴明显变差，停止推进。",
            "如果需要用未来收益或回撤定义当天环境，停止推进。",
            "如果需要改变正式标签、训练 target、RL observation、reward、action、label、交易、仓位或 Team Gate，停止并进入设计评审。",
        ],
        "recommended_next_step": (
            "下一轮只做只读 shadow replay：用这些最小规则对同一批边界样本做前后四轴指标对照。"
            if rows
            else "没有边界样本，不推进候选规则。"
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


def _four_axis_boundary_row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("index_symbol") or ""),
        str(row.get("trade_date") or ""),
        _normalize_boundary_pair_text(row.get("boundary_pair")),
    )


def _four_axis_minimal_rule_matches(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    return {
        "medium_volatility_semantic_mismatch_low_confidence_boundary": [
            row
            for row in rows
            if str(row.get("market_volatility_state") or "").strip().lower() == "medium"
            and bool(row.get("semantic_mismatch"))
            and bool(row.get("low_confidence"))
        ],
        "downward_trend_probability_boundary": [
            row
            for row in rows
            if "trend_down" in _normalize_boundary_pair_text(row.get("boundary_pair"))
            and str(row.get("market_trend_direction") or "").strip().lower() == "downward"
        ],
        "neutral_transition_watch_boundary": [
            row
            for row in rows
            if "neutral" in _normalize_boundary_pair_text(row.get("boundary_pair"))
            and (
                bool(row.get("turn_overlap"))
                or str(row.get("market_trend_direction") or "").strip().lower() == "sideways"
                or (_safe_float(row.get("top2_margin")) is not None and float(row.get("top2_margin") or 0.0) < 0.05)
            )
        ],
    }


def _build_minimal_four_axis_candidate_shadow_replay_review(
    *,
    rows: list[dict[str, Any]],
    rule_draft: dict[str, Any],
) -> dict[str, Any]:
    rule_matches = _four_axis_minimal_rule_matches(rows)
    explained_keys = {
        _four_axis_boundary_row_key(row)
        for matched_rows in rule_matches.values()
        for row in matched_rows
    }
    explained_rows = [
        row for row in rows if _four_axis_boundary_row_key(row) in explained_keys
    ]
    residual_rows = [
        row for row in rows if _four_axis_boundary_row_key(row) not in explained_keys
    ]
    baseline_profile = _four_axis_boundary_candidate_profile(rows)
    explained_profile = _four_axis_boundary_candidate_profile(explained_rows)
    residual_profile = _four_axis_boundary_candidate_profile(residual_rows)
    metric_rows: list[dict[str, Any]] = []
    metric_definitions = [
        (
            "semantic_mismatch_rate",
            "trend_axis",
            "lower_residual_is_clearer",
        ),
        (
            "medium_volatility_boundary_share",
            "volatility_axis",
            "lower_residual_is_clearer",
        ),
        (
            "turn_overlap_rate",
            "transition_axis",
            "lower_residual_is_clearer",
        ),
        (
            "low_confidence_rate",
            "confidence_stability_axis",
            "lower_residual_is_clearer",
        ),
        (
            "top2_margin_mean",
            "confidence_stability_axis",
            "higher_residual_is_clearer",
        ),
        (
            "short_state_run_rate",
            "confidence_stability_axis",
            "lower_residual_is_clearer",
        ),
    ]
    for metric_id, axis_id, expected_direction in metric_definitions:
        before = _profile_metric_value(baseline_profile, metric_id)
        after = _profile_metric_value(residual_profile, metric_id)
        delta = float(after - before) if before is not None and after is not None else None
        if delta is None:
            current_status = "no_data"
        elif expected_direction == "higher_residual_is_clearer":
            current_status = "improved" if delta > 0 else "not_improved"
        else:
            current_status = "improved" if delta < 0 else "not_improved"
        metric_rows.append(
            {
                "metric_id": metric_id,
                "axis_id": axis_id,
                "before_boundary_scope": before,
                "after_residual_ambiguous_scope": after,
                "delta_after_minus_before": delta,
                "expected_direction": expected_direction,
                "current_status": current_status,
            }
        )
    rule_replay_rows = []
    for rule_row in rule_draft.get("candidate_rule_rows") or []:
        if not isinstance(rule_row, dict):
            continue
        rule_id = str(rule_row.get("rule_id") or "")
        matched_rows = rule_matches.get(rule_id, [])
        rule_replay_rows.append(
            {
                "rule_id": rule_id,
                "status": "matched" if matched_rows else "no_matching_rows",
                "sample_count": int(len(matched_rows)),
                "sample_share_within_boundary_scope": (
                    float(len(matched_rows) / len(rows)) if rows else None
                ),
                "four_axis_profile": _four_axis_boundary_candidate_profile(matched_rows),
                "classification_uses_future_data": False,
            }
        )
    explained_share = float(len(explained_rows) / len(rows)) if rows else None
    improved_metric_count = sum(1 for row in metric_rows if row.get("current_status") == "improved")
    return {
        "review_version": "market_env_four_axis_minimal_candidate_shadow_replay_review_v1",
        "status": "shadow_replay_ready" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_rule_draft_version": rule_draft.get("draft_version"),
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "baseline_boundary_profile": baseline_profile,
        "explained_candidate_profile": explained_profile,
        "residual_ambiguous_profile": residual_profile,
        "rule_replay_rows": rule_replay_rows,
        "before_after_metric_rows": metric_rows,
        "shadow_replay_read": {
            "boundary_sample_count": int(len(rows)),
            "explained_sample_count": int(len(explained_rows)),
            "residual_ambiguous_sample_count": int(len(residual_rows)),
            "explained_sample_share": explained_share,
            "improved_metric_count": int(improved_metric_count),
            "metric_count": int(len(metric_rows)),
            "formal_ready": False,
            "human_read": (
                "只读 shadow replay 只说明最小规则能解释多少边界模糊样本，以及剩余模糊样本的四轴指标是否变清楚；"
                "不能读作正式标签或交易信号。"
            ),
        },
        "recommended_next_step": (
            "如果改善指标足够集中，下一轮再讨论是否做更小范围的候选标签/特征设计评审；否则停止规则扩展。"
            if rows
            else "没有边界样本，不推进 shadow replay。"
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


def _build_boundary_exclusion_or_split_review(
    *,
    rows: list[dict[str, Any]],
    rule_draft: dict[str, Any],
    shadow_replay: dict[str, Any],
    medium_design_review: dict[str, Any],
    flatness_review: dict[str, Any],
    report_summary: dict[str, Any],
) -> dict[str, Any]:
    rule_matches = _four_axis_minimal_rule_matches(rows)
    rule_rows_by_id = {
        str(row.get("rule_id") or ""): row
        for row in (rule_draft.get("candidate_rule_rows") or [])
        if isinstance(row, dict)
    }
    failed_shadow_negative_control = {
        "source": "market_env_shadow_candidate_failure_rootcause_review_v1",
        "failed_candidate": "probability_flatness_penalty_v1",
        "failed_implementation": "shadow_only_boundary_resampling_proxy",
        "rootcause": "boundary_resampling_improves_label_alignment_but_compresses_probability_calibration",
        "must_not_repeat": [
            "do_not_increase_boundary_sample_weight_without_split",
            "do_not_treat_semantic_agreement_improvement_as_sufficient",
        ],
    }
    decision_specs = [
        {
            "rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "recommended_action": "split_before_any_weighting",
            "split_axis_ids": ["volatility_axis", "confidence_stability_axis", "trend_axis"],
            "exclude_from_resampling": True,
            "human_read": "中波 + 语义错配 + 低置信是失败重采样最容易放大的模糊区；先拆波动/置信/趋势责任，不再整体加权。",
        },
        {
            "rule_id": "downward_trend_probability_boundary",
            "recommended_action": "split_trend_down_subgroup_before_weighting",
            "split_axis_ids": ["trend_axis", "volatility_axis"],
            "exclude_from_resampling": False,
            "human_read": "下跌边界有趋势事实支撑，可先拆出 trend_down 子层；是否加权必须等概率校准旁证。",
        },
        {
            "rule_id": "neutral_transition_watch_boundary",
            "recommended_action": "observe_only_or_exclude_from_weighting",
            "split_axis_ids": ["transition_axis", "confidence_stability_axis"],
            "exclude_from_resampling": True,
            "human_read": "震荡/转折观察样本天然低间隔，继续加权可能压平概率；只做观察或排除出重采样。",
        },
    ]
    decision_rows: list[dict[str, Any]] = []
    for spec in decision_specs:
        rule_id = str(spec["rule_id"])
        matched_rows = rule_matches.get(rule_id, [])
        rule_row = rule_rows_by_id.get(rule_id, {})
        profile = _four_axis_boundary_candidate_profile(matched_rows)
        decision_rows.append(
            {
                "rule_id": rule_id,
                "status": "ready" if matched_rows else "no_matching_rows",
                "sample_count": int(len(matched_rows)),
                "sample_share_within_boundary_scope": rule_row.get(
                    "sample_share_within_boundary_scope"
                ),
                "recommended_action": spec["recommended_action"],
                "exclude_from_resampling": bool(spec["exclude_from_resampling"]),
                "split_axis_ids": list(spec["split_axis_ids"]),
                "four_axis_profile": profile,
                "decision_basis": [
                    "same_boundary_rows_as_market_env_four_axis_boundary_candidate_review",
                    "minimal_four_axis_candidate_shadow_replay_review",
                    "failed_probability_flatness_penalty_v1_negative_control",
                ],
                "human_read": spec["human_read"],
            }
        )
    exclusion_count = sum(
        int(row.get("sample_count") or 0)
        for row in decision_rows
        if bool(row.get("exclude_from_resampling"))
    )
    medium_rows = rule_matches.get(
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        [],
    )
    medium_keys = {_four_axis_boundary_row_key(row) for row in medium_rows}
    remaining_after_medium_exclusion = [
        row for row in rows if _four_axis_boundary_row_key(row) not in medium_keys
    ]
    baseline_profile = _four_axis_boundary_candidate_profile(rows)
    remaining_profile = _four_axis_boundary_candidate_profile(remaining_after_medium_exclusion)
    excluded_profile = _four_axis_boundary_candidate_profile(medium_rows)
    metric_definitions = [
        ("medium_volatility_boundary_share", "lower_is_clearer"),
        ("semantic_mismatch_rate", "lower_is_clearer"),
        ("low_confidence_rate", "lower_is_clearer"),
        ("top2_margin_mean", "higher_is_clearer"),
        ("short_state_run_rate", "lower_is_clearer"),
        ("turn_overlap_rate", "lower_is_clearer"),
    ]
    exclusion_metric_rows: list[dict[str, Any]] = []
    for metric_id, expected_direction in metric_definitions:
        before = _profile_metric_value(baseline_profile, metric_id)
        after = _profile_metric_value(remaining_profile, metric_id)
        delta = float(after - before) if before is not None and after is not None else None
        if delta is None:
            status = "no_data"
        elif expected_direction == "higher_is_clearer":
            status = "improved" if delta > 0 else "not_improved"
        else:
            status = "improved" if delta < 0 else "not_improved"
        exclusion_metric_rows.append(
            {
                "metric_id": metric_id,
                "before_boundary_scope": before,
                "after_exclusion_scope": after,
                "delta_after_minus_before": delta,
                "expected_direction": expected_direction,
                "current_status": status,
            }
        )
    improved_exclusion_metric_count = sum(
        1 for row in exclusion_metric_rows if row.get("current_status") == "improved"
    )
    excluded_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if bool(row.get("exclude_from_resampling"))
    ]
    split_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if str(row.get("recommended_action") or "").startswith("split")
    ]
    observe_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if "observe" in str(row.get("recommended_action") or "")
    ]
    validation_only_before_after_design_rows = [
        {
            "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
            "candidate_action": "exclude_from_future_resampling_design_only",
            "source_rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "comparison_scope": "boundary_scope_minus_medium_low_confidence_rows",
            "expected_direction_by_metric": {
                "probability_flat_distribution_rate": "not_worse",
                "confidence_ece_proxy": "not_worse",
                "top2_margin_mean": "higher_or_not_worse",
                "low_confidence_rate": "lower_or_not_worse",
                "semantic_mismatch_rate": "lower_or_not_worse",
                "turn_capture_rate": "not_worse",
            },
            "full_model_no_write_design": {
                "candidate_input_policy": (
                    "在隔离 no-write 候选指针中排除中波、语义错配、低置信边界的未来重采样/加权影响；"
                    "不得改正式 latest/history/manifest。"
                ),
                "primary_objective": [
                    "probability_flat_distribution_rate_mean_lower",
                    "probability_top2_margin_mean_higher",
                ],
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_empty",
                ],
                "required_report": "generate_market_env_validation_report(write=false, pointer_path=<candidate_tmp_pointer>)",
            },
            "pass_read": (
                "全模型 no-write 中 flat rate 下降或 top2 margin 上升，且 ECE/turn capture 安全底线未破，"
                "才允许进入 shadow spec 评审。"
            ),
            "stop_read": "若主目标未达成、ECE 或转折捕获明显恶化，停止；不得用收益回撤定义当天边界。",
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
        },
        {
            "candidate_id": "split_downward_trend_boundary_before_weighting",
            "candidate_action": "split_before_future_weighting_design_only",
            "source_rule_id": "downward_trend_probability_boundary",
            "comparison_scope": "downward_trend_boundary_vs_remaining_boundary_scope",
            "expected_direction_by_metric": {
                "trend_axis_semantic_match_rate": "higher_or_not_worse",
                "semantic_mismatch_rate": "lower_or_not_worse",
                "top2_margin_mean": "higher_or_not_worse",
                "low_confidence_rate": "lower_or_not_worse",
                "turn_capture_rate": "not_worse",
                "probability_flat_distribution_rate": "not_worse",
            },
            "full_model_no_write_design": {
                "candidate_input_policy": (
                    "在隔离 no-write 候选指针中先拆 downward trend 边界再评估趋势语义；"
                    "不得把拆层直接写成正式标签或训练 target。"
                ),
                "primary_objective": [
                    "probability_top2_margin_mean_higher",
                    "probability_flat_distribution_rate_mean_lower_or_not_worse",
                ],
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_empty",
                ],
                "required_report": "generate_market_env_validation_report(write=false, pointer_path=<candidate_tmp_pointer>)",
            },
            "pass_read": (
                "全模型 no-write 中趋势边界更清楚，并且 flat rate/top2 margin 主目标达成、"
                "ECE/turn capture 安全底线未破，才允许讨论拆层后的 shadow spec。"
            ),
            "stop_read": "若只是语义一致率改善但概率更平、ECE 变差或转折捕获下降，停止重复上轮失败重采样路径。",
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
        },
    ]
    sample_count_total = int(len(rows))
    medium_read = (
        medium_design_review.get("design_read")
        if isinstance(medium_design_review.get("design_read"), dict)
        else {}
    )
    replay_read = (
        shadow_replay.get("shadow_replay_read")
        if isinstance(shadow_replay.get("shadow_replay_read"), dict)
        else {}
    )
    return {
        "review_version": "market_env_boundary_exclusion_or_split_review_v1",
        "status": "design_ready" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "哪些概率边界样本未来应排除、拆层或仅观察，而不是继续整体加权。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "source_reviews": {
            "minimal_four_axis_candidate_rule_draft": rule_draft.get("draft_version"),
            "minimal_four_axis_candidate_shadow_replay_review": shadow_replay.get(
                "review_version"
            ),
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": (
                medium_design_review.get("review_version")
            ),
            "failed_shadow_negative_control": failed_shadow_negative_control.get("source"),
        },
        "candidate_scope": {
            "sample_count_total": sample_count_total,
            "exclude_from_resampling_sample_count": int(exclusion_count),
            "exclude_from_resampling_sample_share": (
                float(exclusion_count / sample_count_total) if sample_count_total else None
            ),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "decision_rows": decision_rows,
        "validation_only_before_after_design_rows": validation_only_before_after_design_rows,
        "validation_only_exclusion_candidate_readout": {
            "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
            "status": "readout_ready" if rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
            "baseline_boundary_profile": baseline_profile,
            "excluded_boundary_profile": excluded_profile,
            "remaining_after_exclusion_profile": remaining_profile,
            "metric_delta_rows": exclusion_metric_rows,
            "readout_summary": {
                "boundary_sample_count": sample_count_total,
                "excluded_sample_count": int(len(medium_rows)),
                "remaining_sample_count": int(len(remaining_after_medium_exclusion)),
                "excluded_sample_share": (
                    float(len(medium_rows) / sample_count_total) if sample_count_total else None
                ),
                "improved_metric_count": int(improved_exclusion_metric_count),
                "metric_count": int(len(exclusion_metric_rows)),
                "flat_rate_ece_available": False,
                "ready_for_shadow_spec": False,
                "ready_for_formal_promotion": False,
            },
            "readout_limit": (
                "本 readout 只比较同批边界样本排除前/后画像；"
                "不能证明全模型 probability_flat_distribution_rate 或 confidence_ece_proxy 会改善。"
            ),
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "training_sample_filter",
                "training_sample_weight_change",
                "market_env_training_target_change",
                "model_parameter_change",
                "candidate_artifact_written",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        },
        "shadow_spec_entry_gate_read": {
            "status": (
                "ready_for_shadow_spec_review_with_training_blockers"
                if rows
                else "no_data"
            ),
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "local_boundary_evidence_ready": bool(
                exclusion_metric_rows
                and improved_exclusion_metric_count == len(exclusion_metric_rows)
            ),
            "full_model_validation_ready": bool(rows),
            "ready_for_shadow_spec": bool(rows),
            "ready_for_shadow_spec_review": bool(rows),
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "recommended_policy": "split_or_exclude_before_any_future_weighting",
            "primary_do_not_repeat": "boundary_resampling_proxy",
            "exclude_from_resampling_rule_ids": excluded_rule_ids,
            "split_before_weighting_rule_ids": split_rule_ids,
            "observe_only_rule_ids": observe_rule_ids,
            "blocked_from_shadow_spec_reason": (
                "none_shadow_spec_review_ready_training_still_blocked"
                if rows
                else "no_boundary_rows"
            ),
            "training_blockers": [
                "000300_SH_local_ece_proxy_still_worse_than_baseline",
                "candidate_is_validation_only_tmp_pointer_proxy",
                "no_shadow_training_artifact_or_manifest_written",
            ]
            if rows
            else ["no_boundary_rows"],
            "candidate_no_write_evidence_read": {
                "candidate_id": "split_downward_trend_boundary_before_weighting",
                "narrowing_policy": "low_confidence_and_top2_margin_lt_0_05",
                "confidence_calibration_proxy": (
                    "raise_selected_low_confidence_rows_to_low_confidence_threshold_plus_0_05_capped_0_42"
                ),
                "primary_objective_read": "flat_rate_lower_and_top2_margin_higher_in_latest_no_write_probe",
                "safety_floor_read": (
                    "turn_capture_unchanged_and_global_ece_nearly_flat; "
                    "000300_SH_local_ece_remains_training_blocker"
                ),
                "formal_latest_written": False,
                "formal_consumers": [],
            },
            "required_full_model_metrics": [
                "probability_flat_distribution_rate_mean",
                "confidence_ece_proxy_mean",
                "probability_top2_margin_mean",
                "turn_capture_rate_mean",
            ],
            "acceptance_policy": {
                "policy_version": "full_model_no_write_main_goal_plus_safety_floor_v1",
                "stage": "validation_only_before_shadow_spec",
                "primary_objective": {
                    "any_of": [
                        "probability_flat_distribution_rate_mean_lower",
                        "probability_top2_margin_mean_higher",
                    ],
                    "human_read": "先证明全模型概率边界更清楚：概率别那么平，或第一/第二概率差距变大。",
                },
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_must_remain_empty",
                ],
                "explicitly_not_required": [
                    "all_metrics_improve_in_same_run",
                    "flat_rate_ece_turn_capture_all_improve_at_once",
                ],
            },
            "pass_conditions": [
                "primary_objective_met_flat_rate_lower_or_top2_margin_higher",
                "confidence_ece_proxy_mean_not_meaningfully_worse",
                "turn_capture_rate_mean_not_meaningfully_lower",
                "formal_consumers_empty",
            ],
            "stop_conditions": [
                "do_not_repeat_boundary_resampling_proxy",
                "stop_if_primary_objective_not_met",
                "stop_if_confidence_ece_or_turn_capture_safety_floor_breaks",
                "stop_if_formal_consumer_appears",
            ],
            "human_read": (
                "拆下跌边界 + 极窄置信校准的最新 no-write 证据已足够进入只读 shadow spec 评审；"
                "但 000300.SH 局部 ECE 仍未完全稳住，所以不能进入训练或生产接线。"
            ),
            "formal_consumers": [],
            "must_not_read_as": [
                "training_sample_filter",
                "training_sample_weight_change",
                "market_env_training_target_change",
                "model_parameter_change",
                "candidate_artifact_written",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        },
        "failed_shadow_negative_control": failed_shadow_negative_control,
        "design_read": {
            "recommended_policy": "split_or_exclude_before_any_future_weighting",
            "primary_split_axes_from_medium_design": medium_read.get(
                "primary_axis_candidates"
            ),
            "shadow_replay_explained_sample_share": replay_read.get(
                "explained_sample_share"
            ),
            "exclude_from_resampling_rule_ids": excluded_rule_ids,
            "split_before_weighting_rule_ids": split_rule_ids,
            "observe_only_rule_ids": observe_rule_ids,
            "ready_for_training_change": False,
            "ready_for_candidate_artifact_write": False,
            "ready_for_formal_promotion": False,
            "human_read": (
                "上轮失败说明不能把边界模糊样本整体加权；下一轮若继续，只能先把边界样本拆层或排除，"
                "再做 validation-only 评估。"
            ),
        },
        "next_validation_only_candidates": [
            {
                "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
                "role": "只读评估排除最强低置信中波边界后，flat rate/ECE 是否不再恶化。",
                "allowed_stage": "validation_only_design",
            },
            {
                "candidate_id": "split_downward_trend_boundary_before_weighting",
                "role": "只读评估先拆趋势下行边界，再决定是否需要候选训练。",
                "allowed_stage": "validation_only_design",
            },
        ],
        "stop_conditions": [
            "如果需要直接改变训练样本权重，停止并单独做 shadow spec。",
            "如果需要使用未来收益/回撤定义当天边界归属，停止。",
            "如果任何结果要进入正式训练、RL、交易、仓位或 Team Gate，停止并重新做契约评审。",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "training_sample_filter",
            "training_sample_weight_change",
            "market_env_training_target_change",
            "model_parameter_change",
            "candidate_artifact_written",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_market_env_four_axis_boundary_candidate_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
    sector_env_validation: dict[str, Any] | None = None,
    sector_env_validation_source_path: str | None = None,
) -> dict[str, Any]:
    focus = (
        report.get("market_env_four_axis_repair_focus_review")
        if isinstance(report.get("market_env_four_axis_repair_focus_review"), dict)
        else {}
    )
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    boundary_map = focus.get("boundary_pair_to_axis_map") if isinstance(focus.get("boundary_pair_to_axis_map"), list) else []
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
    all_rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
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
    boundary_candidate_rows: list[dict[str, Any]] = []
    for pair in sorted(target_pairs):
        pair_rows = [
            row
            for row in all_rows
            if _normalize_boundary_pair_text(row.get("boundary_pair")) == pair
        ]
        mapped = next(
            (
                row.get("mapped_axis_ids")
                for row in boundary_map
                if isinstance(row, dict)
                and _normalize_boundary_pair_text(row.get("pair")) == pair
            ),
            [],
        )
        boundary_candidate_rows.append(
            {
                "boundary_pair": pair,
                "mapped_axis_ids": list(mapped or []),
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
        for axis in (row.get("mapped_axis_ids") or [])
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
            market_breadth_confirmation=report.get("market_breadth_confirmation")
            if isinstance(report.get("market_breadth_confirmation"), dict)
            else {},
            market_sector_state_framework_review=report.get("market_sector_state_framework_review")
            if isinstance(report.get("market_sector_state_framework_review"), dict)
            else {},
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
        report_summary=report.get("summary") if isinstance(report.get("summary"), dict) else {},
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


def _boundary_fact_profile(rows: list[dict[str, Any]]) -> dict[str, Any]:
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
        if all(value is not None for value in (close_value, short_value, mid_value, long_value)):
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
    out.loc[up_mask] = ret_values.loc[up_mask] > float(neutral_abs_return)
    out.loc[down_mask] = ret_values.loc[down_mask] < -float(neutral_abs_return)
    out.loc[neutral_mask] = ret_values.loc[neutral_mask].abs() <= float(neutral_abs_return)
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
) -> dict[str, Any]:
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

    rows_by_label: list[dict[str, Any]] = []
    for label in ("trend_up", "trend_down", "neutral"):
        subset = work.loc[labels.eq(label)]
        if subset.empty:
            continue
        item: dict[str, Any] = {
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
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    rows: list[pd.DataFrame] = []
    by_index: list[dict[str, Any]] = []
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
    formal_future_20 = (
        formal_overall.get("future_direction_match_rates_validation_only") or {}
    ).get("future_20d_direction_match_rate")
    candidate_future_20 = (
        candidate_overall.get("future_direction_match_rates_validation_only") or {}
    ).get("future_20d_direction_match_rate")
    future_20_delta = (
        float(candidate_future_20) - float(formal_future_20)
        if _safe_float(candidate_future_20) is not None and _safe_float(formal_future_20) is not None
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
            "market_env_axis_accuracy_priority_review": (
                report.get("market_env_axis_accuracy_priority_review") or {}
            ).get("review_version"),
            "trend_axis_semantic_mismatch_window_review": (
                report.get("trend_axis_semantic_mismatch_window_review") or {}
            ).get("review_version"),
        },
    }


def _build_confidence_improvement_feasibility_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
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

    def _bucket_rows(column: str, bins: list[float]) -> list[dict[str, Any]]:
        if column not in merged.columns:
            return []
        work = merged.copy()
        work["_bucket"] = pd.cut(work[column], bins=bins, right=False, include_lowest=True).astype(str)
        out: list[dict[str, Any]] = []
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
    direction_shadow = (
        report.get("direction_axis_shadow_candidate_review")
        if isinstance(report.get("direction_axis_shadow_candidate_review"), dict)
        else {}
    )
    shadow_delta = (
        direction_shadow.get("candidate_minus_formal")
        if isinstance(direction_shadow.get("candidate_minus_formal"), dict)
        else {}
    )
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


def _boundary_shadow_rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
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
) -> dict[str, Any]:
    if frame.empty:
        return {
            "window_id": str(window_id),
            "window_type": str(window_type),
            "sample_count": 0,
            "candidate_metrics": [],
        }
    rows: list[dict[str, Any]] = []
    for candidate_id, group in frame.groupby("shadow_candidate_id", dropna=False):
        ret_20 = pd.to_numeric(
            group.get("future_20d_return_validation_only"),
            errors="coerce",
        ).dropna()
        dd_20 = pd.to_numeric(
            group.get("future_20d_max_drawdown_validation_only"),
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
            key=lambda row: int(row.get("sample_count") or 0),
            reverse=True,
        ),
    }
'''


def install_validation_report_multi_index_axis(target_globals: dict[str, Any]) -> None:
    """Install mechanically extracted functions into the legacy module namespace."""
    exec(compile(_SOURCE, __file__, "exec"), target_globals)
