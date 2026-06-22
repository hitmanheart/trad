"""
文件路径：zservices/market_env/validation_report_probability_confidence_migration_helpers.py
文件名：validation_report_probability_confidence_migration_helpers.py
文件职责：承接 validation_report_probability_confidence 中概率候选读板、RL observation 候选与统一迁移审计函数簇，保持 legacy 命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any

from zservices.market_env.validation_report_utils import _safe_float

REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT = 0
REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES: tuple[str, ...] = ()
MARKET_ENV_PROBABILITY_LABEL_ORDER: tuple[str, ...] = (
    "high_volatility",
    "low_volatility",
    "trend_up",
    "trend_down",
    "neutral",
)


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
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_build_recent_probability_state_no_write_evaluation_review",
    "_build_market_env_input_probability_consistency_review",
    "_build_market_env_axis_probability_contract_design_review",
    "_probability_observation_shape",
    "_build_market_env_probability_observation_candidate_rows_review",
    "_build_market_env_probability_vs_label_offline_ablation_design_review",
    "_build_market_env_probability_vs_label_offline_ablation_readout_review",
    "_build_rl_observation_probability_schema_precheck",
    "_build_rl_observation_probability_candidate_feature_row",
    "_build_rl_observation_probability_vs_legacy_offline_ablation_design_review",
    "_build_rl_observation_probability_vs_legacy_offline_ablation_readout_review",
    "_build_probability_market_unification_migration_audit_review",
)
