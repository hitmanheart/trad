"""
文件路径：tests/unit/zservices/market_env/test_validation_report_service.py
文件名：test_validation_report_service.py
文件职责：
- 验证 MarketEnv 验证闭环报告服务能稳定生成 latest/history；
- 验证多指数分歧、转折点捕获与低置信度统计的核心回归口径。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


def _build_index_daily(symbol: str, root: Path, *, turn_offset: float = 0.0) -> None:
    dates = pd.bdate_range("2025-01-02", periods=180)
    up = np.linspace(100.0 + turn_offset, 150.0 + turn_offset, 100)
    down = np.linspace(149.0 + turn_offset, 95.0 + turn_offset, 80)
    close = np.concatenate([up, down])
    frame = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "open": close * 0.995,
            "high": close * 1.005,
            "low": close * 0.99,
            "close": close,
            "volume": np.linspace(1_000_000, 1_500_000, len(close)),
        }
    )
    out_dir = root / "trad_data" / "unified" / "raw" / "index" / "daily"
    out_dir.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out_dir / f"{symbol}_daily.csv", index=False, encoding="utf-8")


def _build_facts_csv(symbol: str, root: Path, *, variant: str = "base") -> str:
    dates = pd.bdate_range("2025-01-02", periods=180)
    envs: list[str] = []
    trend_dirs: list[str] = []
    confidence: list[float] = []
    for idx, _ in enumerate(dates):
        if idx < 96:
            env = "trend_up"
            trend = "upward"
            conf = 0.88
        elif idx < 108:
            env = "neutral"
            trend = "sideways"
            conf = 0.42
        else:
            env = "trend_down"
            trend = "downward"
            conf = 0.84
        if variant == "divergent" and idx % 9 == 0:
            env = "high_volatility"
            trend = "sideways"
            conf = 0.51
        if variant == "low_conf_mixed":
            if idx in {20, 140}:
                env = "neutral"
                trend = "sideways"
                conf = 0.20
            elif 96 <= idx <= 108:
                conf = 0.20
        envs.append(env)
        trend_dirs.append(trend)
        confidence.append(conf)

    frame = pd.DataFrame(
        {
            "trade_date": dates.strftime("%Y-%m-%d"),
            "market_environment": envs,
            "market_trend_direction": trend_dirs,
            "market_env_confidence": confidence,
        }
    )
    out_dir = root / "runtime_data" / "market_env_daily_facts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"market_env_daily_facts__{symbol}__demo.csv"
    frame.to_csv(out_path, index=False, encoding="utf-8")
    return str(out_path).replace("\\", "/")


def _write_pointer(
    root: Path,
    files_by_symbol: dict[str, str],
    *,
    feature_profile: str = "index_core_v2",
    feature_count: int = 12,
) -> None:
    payload = {
        "status": "ready",
        "model_version_id": "demo_market_env_model",
        "lookback_days": 120,
        "model_feature_profile": feature_profile,
        "model_feature_count": feature_count,
        "files_by_index_symbol": {
            symbol: {
                "status": "ready",
                "coverage_ready": True,
                "path": path,
                "trade_date_min": "2025-01-02",
                "trade_date_max": "2025-09-10",
                "row_count": 180,
            }
            for symbol, path in files_by_symbol.items()
        },
    }
    pointer = root / "runtime_data" / "market_env_daily_facts_last.json"
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_market_env_validation_report_writes_artifacts_and_summary(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000300.SH", tmp_path, turn_offset=0.0)
    _build_index_daily("000905.SH", tmp_path, turn_offset=3.0)
    facts_300 = _build_facts_csv("000300.SH", tmp_path, variant="base")
    facts_905 = _build_facts_csv("000905.SH", tmp_path, variant="divergent")
    _write_pointer(tmp_path, {"000300.SH": facts_300, "000905.SH": facts_905})

    out = svc.generate_market_env_validation_report(write=True)

    assert out.get("status") == "ok"
    summary = out.get("summary") or {}
    assert summary.get("index_count_ready") == 2
    assert summary.get("semantic_agreement_rate_mean") is not None
    assert summary.get("turn_capture_rate_mean") is not None
    assert summary.get("low_confidence_harmful_rate_mean") is not None
    assert summary.get("low_confidence_turn_overlap_rate_mean") is None
    assert summary.get("low_confidence_proxy_mismatch_rate_mean") is None
    assert summary.get("calibrated_low_confidence_rate_mean") is not None
    assert summary.get("confidence_ece_proxy_mean") is not None
    assert summary.get("confidence_overconfidence_rate_mean") is not None
    assert summary.get("confidence_underconfidence_rate_mean") is not None
    assert "label_quality_low_volatility_absorption_mismatch_rate_mean" in summary
    assert summary.get("label_quality_short_run_le_2d_rate_mean") is not None
    assert summary.get("label_quality_smoothing_semantic_delta_mean") is not None
    assert summary.get("label_quality_smoothing_flip_rate_delta_mean") is not None
    feature_contract = (out.get("inputs") or {}).get("feature_contract") or {}
    assert feature_contract.get("feature_profile") == "index_core_v2"
    assert feature_contract.get("model_feature_count") == 12
    assert feature_contract.get("feature_source_version") == "market_env_daily_facts_model_features_v1"
    assert out.get("artifacts")
    assert (tmp_path / "runtime_data" / "market_env_validation_last.json").exists()
    history_dir = tmp_path / "runtime_data" / "market_env_validation_history"
    assert any(history_dir.glob("*_market_env_validation.json"))

    report_300 = (out.get("by_index_symbol") or {}).get("000300.SH") or {}
    assert (report_300.get("turning_points") or {}).get("actual_count", 0) >= 1
    assert (report_300.get("low_confidence") or {}).get("rate") is not None
    confidence_summary = report_300.get("confidence_summary") or {}
    assert confidence_summary.get("threshold") == 0.35
    assert confidence_summary.get("p50") is not None
    confidence_calibration = report_300.get("confidence_calibration") or {}
    assert confidence_calibration.get("target_definition") == "semantic_match_or_turn_overlap"
    assert confidence_calibration.get("ece_proxy") is not None
    assert confidence_calibration.get("calibrated_low_confidence_rate") is not None
    assert isinstance(confidence_calibration.get("bins"), list)
    confidence_system = report_300.get("confidence_system_review") or {}
    assert confidence_system.get("status") == "candidate_observing"
    assert confidence_system.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_system.get("facts_only") is True
    source_review = confidence_system.get("confidence_source_review") or {}
    assert "predict_with_model" in str(source_review.get("runtime_source") or "")
    assert "fail-closed" in str(source_review.get("runtime_source") or "")
    assert source_review.get("fallback_confidence_source") == "disabled_for_market_env_daily_facts_mainline"
    assert source_review.get("traceability_status") == "source_trace_missing"
    traceability_review = confidence_system.get("confidence_traceability_review") or {}
    assert traceability_review.get("status") == "source_trace_missing"
    assert traceability_review.get("persisted_confidence_column") is True
    assert "per_row_prediction_source" in (traceability_review.get("missing_trace_columns") or [])
    assert "per_row_probability_distribution" in (
        traceability_review.get("missing_trace_columns") or []
    )
    assert "rl_observation_change" in (traceability_review.get("must_not_read_as") or [])
    threshold_review = confidence_system.get("threshold_review") or {}
    assert threshold_review.get("validation_low_confidence_threshold") == 0.35
    assert "practice_threshold" in str(threshold_review.get("threshold_interpretation") or "")
    assert isinstance(confidence_system.get("bucket_review"), list)
    assert {str(item.get("bucket") or "") for item in confidence_system.get("bucket_review") or []} >= {
        "very_low",
        "low",
        "medium",
        "high",
        "very_high",
    }
    low_confidence_profile = confidence_system.get("low_confidence_profile") or {}
    assert "semantic_mismatch_rate" in low_confidence_profile
    assert "medium_volatility_rate" in low_confidence_profile
    assert "isolated_low_confidence_rate" in low_confidence_profile
    diagnosis = confidence_system.get("diagnosis") or {}
    assert diagnosis.get("main_driver")
    assert "rl_observation_change" in (confidence_system.get("must_not_read_as") or [])
    low_confidence = report_300.get("low_confidence") or {}
    assert "harmful_rate" in low_confidence
    assert "harmful_share_within_low_confidence" in low_confidence
    turning_points = report_300.get("turning_points") or {}
    assert "missed_turn_samples" in turning_points
    primary_review = report_300.get("primary_judgment_review") or {}
    assert primary_review.get("status") == "candidate_observing"
    assert primary_review.get("apply_path") == "readonly_or_zero_behavior"
    assert primary_review.get("primary_role") == "judge_market_environment_accuracy_clarity_stability"
    assert "future_return" in (primary_review.get("auxiliary_metrics_only") or [])
    assert "rl_observation_change" in (primary_review.get("must_not_read_as") or [])
    assert isinstance(primary_review.get("main_blockers"), list)
    weak_review = report_300.get("weak_supervision_label_candidate_review") or {}
    assert weak_review.get("candidate_version") == "market_env_weak_supervision_kline_rules_v1"
    assert weak_review.get("apply_path") == "readonly_or_zero_behavior"
    assert weak_review.get("facts_only") is True
    assert weak_review.get("label_source") == "semantic_proxy_environment_trailing_kline_rules"
    assert "current_label_agreement_rate" in weak_review
    assert "formal_label_mapping_change" in (weak_review.get("must_not_read_as") or [])
    assert "market_env_training_target_change" in (weak_review.get("must_not_read_as") or [])
    weak_candidate = weak_review.get("candidate_summary") or {}
    assert weak_candidate.get("candidate_id") == "first_principles_kline_weak_label_readonly"
    assert weak_candidate.get("label_source") == "semantic_proxy_environment_trailing_kline_rules"
    assert "future_performance_by_environment" in weak_candidate
    alignment_check = weak_review.get("training_alignment_check") or {}
    assert alignment_check.get("status") == "candidate_only_not_training_input"
    paired_review = report_300.get("market_env_label_candidate_paired_review") or {}
    assert paired_review.get("review_version") == "market_env_label_candidate_paired_review_v1"
    assert paired_review.get("apply_path") == "readonly_or_zero_behavior"
    assert paired_review.get("facts_only") is True
    paired_candidate_ids = {
        str(item.get("candidate_id") or "")
        for item in (paired_review.get("candidates") or [])
        if isinstance(item, dict)
    }
    assert {
        "current_market_env_label",
        "first_principles_kline_weak_label_readonly",
        "first_principles_kline_weak_label_turn_guarded_smoothing_readonly",
    }.issubset(paired_candidate_ids)
    assert "weak_label_minus_current" in (paired_review.get("metric_delta_vs_current") or {})
    assert "weak_turn_guarded_minus_current" in (paired_review.get("turning_delta_vs_current") or {})
    rootcause_review = paired_review.get("weak_label_turn_miss_rootcause_review") or {}
    assert rootcause_review.get("review_version") == "weak_label_turn_miss_rootcause_v1"
    assert rootcause_review.get("apply_path") == "readonly_or_zero_behavior"
    assert rootcause_review.get("facts_only") is True
    assert "rootcause_counts" in rootcause_review
    assert isinstance(rootcause_review.get("turn_rows"), list)
    assert "market_env_training_target_change" in (rootcause_review.get("must_not_read_as") or [])
    weak_guard = paired_review.get("weak_turn_guarded_smoothing_summary") or {}
    assert weak_guard.get("base_candidate") == "first_principles_kline_weak_label_readonly"
    assert "market_env_training_target_change" in (paired_review.get("must_not_read_as") or [])
    state_axis_review = report_300.get("market_state_axis_review") or {}
    assert state_axis_review.get("apply_path") == "readonly_or_zero_behavior"
    assert state_axis_review.get("facts_only") is True
    state_axes = state_axis_review.get("state_axes") or {}
    assert set(state_axes) >= {
        "trend_direction_axis",
        "trend_quality_axis",
        "volatility_axis",
        "location_axis",
        "turn_risk_axis",
        "confidence_axis",
        "transition_axis",
    }
    assert "market_environment" in (state_axes.get("trend_direction_axis") or {})
    assert "turn_risk_nearby" in (state_axes.get("turn_risk_axis") or {})
    transition_axis = state_axes.get("transition_axis") or {}
    assert transition_axis.get("axis_id") == "transition_axis_weak_label_readonly"
    assert transition_axis.get("axis_version") == "transition_axis_weak_label_v1"
    assert transition_axis.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_axis.get("facts_only") is True
    assert "transition_risk_rate" in transition_axis
    assert isinstance(transition_axis.get("component_counts"), dict)
    assert "turning_points" in transition_axis
    denoise_review = transition_axis.get("denoise_policy_review") or {}
    assert denoise_review.get("review_version") == "transition_axis_denoise_policy_review_v1"
    assert denoise_review.get("apply_path") == "readonly_or_zero_behavior"
    assert denoise_review.get("facts_only") is True
    assert denoise_review.get("recommended_readonly_policy")
    assert "false_positive_rate_delta_vs_raw" in denoise_review
    false_positive_profile = denoise_review.get("false_positive_profile") or {}
    assert false_positive_profile.get("profile_version") == "transition_axis_false_positive_profile_v1"
    assert false_positive_profile.get("apply_path") == "readonly_or_zero_behavior"
    assert false_positive_profile.get("facts_only") is True
    assert (
        false_positive_profile.get("profile_false_positive_definition")
        == "predicted_transition_outside_actual_turn_tolerance_window"
    )
    assert "evaluation_false_positive_count" in false_positive_profile
    assert "outside_turn_window_false_positive_count" in false_positive_profile
    assert "false_positive_count" in false_positive_profile
    assert "top_component_combinations" in false_positive_profile
    assert "component_counts" in false_positive_profile
    assert "market_environment_distribution" in false_positive_profile
    assert "low_confidence_rate" in false_positive_profile
    assert "no_strong_component_rate" in false_positive_profile
    assert "market_env_training_target_change" in (
        false_positive_profile.get("must_not_read_as") or []
    )
    low_vol_boundary = denoise_review.get("low_volatility_low_confidence_boundary_review") or {}
    assert (
        low_vol_boundary.get("review_version")
        == "transition_axis_low_volatility_low_confidence_boundary_review_v1"
    )
    assert low_vol_boundary.get("apply_path") == "readonly_or_zero_behavior"
    assert low_vol_boundary.get("facts_only") is True
    assert low_vol_boundary.get("false_positive_scope") == (
        "predicted_transition_outside_actual_turn_tolerance_window"
    )
    assert "low_volatility_low_confidence_medium_count" in low_vol_boundary
    assert "low_volatility_low_confidence_medium_share" in low_vol_boundary
    assert "semantic_proxy_distribution_within_boundary" in low_vol_boundary
    assert "component_counts_within_boundary" in low_vol_boundary
    assert "recommended_next_step" in low_vol_boundary
    assert "market_env_training_target_change" in (low_vol_boundary.get("must_not_read_as") or [])
    policy_ids = {
        str(item.get("policy_id") or "")
        for item in (denoise_review.get("policies") or [])
        if isinstance(item, dict)
    }
    assert {
        "raw_or_v1",
        "quorum_2_components",
        "strong_or_confirmed_v1",
        "strict_3_components",
        "trend_cross_or_quorum_3_v1",
    }.issubset(policy_ids)
    assert "market_env_training_target_change" in (denoise_review.get("must_not_read_as") or [])
    assert "low_confidence_overlap" in transition_axis
    assert "future_risk_probe" in transition_axis
    assert "market_env_training_target_change" in (transition_axis.get("must_not_read_as") or [])
    axis_windows = (state_axis_review.get("historical_window_stability") or {}).get("windows") or []
    assert axis_windows
    assert {int(item.get("lookback_trade_days") or 0) for item in axis_windows} >= {60, 120}
    for window in axis_windows:
        assert "low_confidence_rate" in window
        assert "semantic_proxy_mismatch_rate" in window
        assert "turn_context_guard_rate" in window
        assert "market_environment_distribution" in window
        axis_driver = window.get("axis_driver_breakdown") or {}
        assert axis_driver.get("apply_path") == "readonly_or_zero_behavior"
        assert axis_driver.get("facts_only") is True
        assert axis_driver.get("top_driver_axis")
        driver_priorities = axis_driver.get("driver_priorities") or []
        assert driver_priorities
        assert {"axis", "rate", "severity", "meaning"}.issubset(driver_priorities[0])
        assert "low_confidence_count" in (axis_driver.get("uncertainty_reason_breakdown") or {})
        assert isinstance(axis_driver.get("semantic_mismatch_breakdown"), list)
        conflict_review = axis_driver.get("volatility_label_conflict_review") or {}
        assert "conflict_rate" in conflict_review
        future_use_boundary = axis_driver.get("candidate_future_use_boundary") or {}
        assert "uncertainty_reason_breakdown" in (
            future_use_boundary.get("bounded_responsibility_transfer_candidate") or []
        )
        assert "team_gate_or_position_sizing_signal" in (axis_driver.get("must_not_read_as") or [])
        assert "team_gate_or_position_sizing_signal" in (window.get("must_not_read_as") or [])
    multi_window_axis = (state_axis_review.get("historical_window_stability") or {}).get(
        "multi_window_axis_driver_summary"
    ) or {}
    assert multi_window_axis.get("apply_path") == "readonly_or_zero_behavior"
    assert multi_window_axis.get("facts_only") is True
    assert isinstance(multi_window_axis.get("top_driver_axis_counts"), dict)
    assert isinstance(multi_window_axis.get("axis_mean_rates"), dict)
    assert isinstance(multi_window_axis.get("persistent_high_or_severe_axes"), list)
    assert isinstance(multi_window_axis.get("window_top_drivers"), list)
    assert isinstance(multi_window_axis.get("semantic_mismatch_breakdown_by_window"), list)
    assert isinstance(multi_window_axis.get("semantic_mismatch_window_rows"), list)
    assert isinstance(multi_window_axis.get("semantic_mismatch_pair_summary"), list)
    if multi_window_axis.get("semantic_mismatch_pair_summary"):
        pair = (multi_window_axis.get("semantic_mismatch_pair_summary") or [])[0]
        assert {"predicted", "proxy", "total_count", "window_count", "lookback_trade_days"}.issubset(pair)
    assert "team_gate_or_position_sizing_signal" in (multi_window_axis.get("must_not_read_as") or [])
    mismatch_fact_profile = (state_axis_review.get("historical_window_stability") or {}).get(
        "semantic_mismatch_fact_profile"
    ) or {}
    assert mismatch_fact_profile.get("apply_path") == "readonly_or_zero_behavior"
    assert mismatch_fact_profile.get("facts_only") is True
    assert isinstance(mismatch_fact_profile.get("pairs"), list)
    if mismatch_fact_profile.get("pairs"):
        profile_pair = (mismatch_fact_profile.get("pairs") or [])[0]
        assert {
            "predicted",
            "proxy",
            "sample_count",
            "market_trend_strength_mean",
            "market_trend_strength_median",
            "market_env_confidence_mean",
            "market_env_confidence_median",
            "low_confidence_rate",
            "market_volatility_state_distribution",
            "drawdown_from_60d_high_mean",
            "drawdown_from_60d_high_median",
            "rally_from_60d_low_mean",
            "rally_from_60d_low_median",
            "turn_context_guard_rate",
            "short_run_context_rate",
            "neutral_boundary_fact_classification",
        }.issubset(profile_pair)
    assert "team_gate_or_position_sizing_signal" in (mismatch_fact_profile.get("must_not_read_as") or [])
    assert "formal_label_mapping_change" in (state_axis_review.get("must_not_read_as") or [])
    label_review = report_300.get("label_quality_candidate_review") or {}
    assert label_review.get("status") == "candidate_observing"
    assert label_review.get("apply_path") == "readonly_or_zero_behavior"
    assert label_review.get("facts_only") is True
    low_vol_absorption = label_review.get("low_volatility_absorption") or {}
    assert "proxy_mismatch_rate_within_predicted_low_volatility" in low_vol_absorption
    low_vol_mapping = label_review.get("low_volatility_mapping_review") or {}
    assert low_vol_mapping.get("apply_path") == "readonly_or_zero_behavior"
    assert low_vol_mapping.get("facts_only") is True
    assert "absorbed_non_low_volatility_rate" in low_vol_mapping
    assert isinstance(low_vol_mapping.get("by_semantic_proxy"), list)
    assert "formal_label_mapping_change" in (low_vol_mapping.get("must_not_read_as") or [])
    assert "不能直接作为正式标签规则" in str(low_vol_mapping.get("candidate_interpretation") or "")
    taxonomy = low_vol_mapping.get("low_volatility_bucket_taxonomy_review") or {}
    assert taxonomy.get("taxonomy_version") == "low_volatility_bucket_taxonomy_v1"
    assert taxonomy.get("apply_path") == "readonly_or_zero_behavior"
    assert taxonomy.get("facts_only") is True
    assert isinstance(taxonomy.get("classes"), list)
    assert "downtrend_low_volatility" in (taxonomy.get("class_rules") or {})
    if taxonomy.get("classes"):
        assert "turn_overlap_rate" in (taxonomy.get("classes") or [])[0]
    taxonomy_future = taxonomy.get("future_performance_by_taxonomy_class") or {}
    assert isinstance(taxonomy_future, dict)
    if taxonomy_future:
        first_future = next(iter(taxonomy_future.values()))
        assert "future_5d_return_mean" in first_future
        assert "future_20d_max_drawdown_mean" in first_future
    assert "formal_label_mapping_change" in (taxonomy.get("must_not_read_as") or [])
    boundary_confidence = low_vol_mapping.get("low_volatility_boundary_confidence_review") or {}
    assert boundary_confidence.get("review_version") == "low_volatility_boundary_confidence_review_v1"
    assert boundary_confidence.get("apply_path") == "readonly_or_zero_behavior"
    assert boundary_confidence.get("facts_only") is True
    assert "boundary_uncertain_count" in boundary_confidence
    assert "boundary_uncertain_share" in boundary_confidence
    assert "true_low_volatility_count" in boundary_confidence
    assert "low_confidence_share" in boundary_confidence
    assert "medium_volatility_share" in boundary_confidence
    assert "semantic_mismatch_share" in boundary_confidence
    assert "candidate_expression_options" in boundary_confidence
    assert "recommended_next_step" in boundary_confidence
    assert "market_env_training_target_change" in (boundary_confidence.get("must_not_read_as") or [])
    neutral_boundary = low_vol_mapping.get("low_volatility_vs_neutral_boundary_review") or {}
    assert neutral_boundary.get("apply_path") == "readonly_or_zero_behavior"
    assert neutral_boundary.get("facts_only") is True
    assert "neutral_absorption_profile" in neutral_boundary
    assert "true_low_volatility_profile" in neutral_boundary
    assert "neutral_vs_true_low_volatility_delta" in neutral_boundary
    candidate_expressions = neutral_boundary.get("candidate_expression_options") or []
    assert {str(item.get("candidate_expression") or "") for item in candidate_expressions} >= {
        "calm_neutral",
        "low_volatility_trend_up",
        "low_volatility_trend_down",
        "low_volatility_range",
    }
    assert "formal_label_mapping_change" in (neutral_boundary.get("must_not_read_as") or [])
    assert "rl_observation_change" in (neutral_boundary.get("must_not_read_as") or [])
    state_persistence = label_review.get("state_persistence") or {}
    assert state_persistence.get("short_run_le_2d_rate") is not None
    smoothing_candidate = label_review.get("smoothing_candidate") or {}
    assert smoothing_candidate.get("apply_path") == "readonly_or_zero_behavior"
    assert smoothing_candidate.get("facts_only") is True
    assert smoothing_candidate.get("method") == "trailing_3_day_majority_without_lookahead"
    assert "rl_observation_change" in (smoothing_candidate.get("must_not_read_as") or [])
    comparison = label_review.get("candidate_comparison") or {}
    assert comparison.get("apply_path") == "readonly_or_zero_behavior"
    assert comparison.get("facts_only") is True
    turning_delta = comparison.get(
        "boundary_expression_trailing_3d_turning_delta_vs_boundary_expression"
    ) or {}
    assert turning_delta.get("apply_path") == "readonly_or_zero_behavior"
    assert "capture_rate_delta" in turning_delta
    assert "missed_count_delta" in turning_delta
    assert isinstance(turning_delta.get("newly_missed_turn_samples"), list)
    assert "rl_observation_change" in (turning_delta.get("must_not_read_as") or [])
    guarded_delta = comparison.get(
        "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression"
    ) or {}
    assert guarded_delta.get("apply_path") == "readonly_or_zero_behavior"
    assert "capture_rate_delta" in guarded_delta
    assert "newly_missed_turn_samples" in guarded_delta
    turn_guarded_summary = comparison.get("turn_guarded_smoothing_summary") or {}
    assert turn_guarded_summary.get("apply_path") == "readonly_or_zero_behavior"
    assert turn_guarded_summary.get("facts_only") is True
    assert turn_guarded_summary.get("method") == "trailing_3_day_majority_with_turn_guard_without_lookahead"
    assert "guarded_sample_count" in turn_guarded_summary
    assert "prevented_smoothing_count" in turn_guarded_summary
    assert "formal_label_mapping_change" in (turn_guarded_summary.get("must_not_read_as") or [])
    historical_windows = label_review.get("historical_window_comparison") or {}
    assert historical_windows.get("apply_path") == "readonly_or_zero_behavior"
    assert historical_windows.get("facts_only") is True
    windows = historical_windows.get("windows") or []
    assert windows
    assert {int(item.get("lookback_trade_days") or 0) for item in windows} >= {60, 120}
    for window in windows:
        assert window.get("apply_path") == "readonly_or_zero_behavior"
        assert window.get("facts_only") is True
        delta = window.get("smoothing_delta_vs_current") or {}
        assert "flip_rate_delta" in delta
        assert "short_run_le_2d_rate_delta" in delta
        boundary_delta = window.get("boundary_expression_trailing_3d_delta_vs_boundary_expression") or {}
        assert "semantic_agreement_delta" in boundary_delta
        assert "flip_rate_delta" in boundary_delta
        assert "short_run_le_2d_rate_delta" in boundary_delta
        assert "low_volatility_absorption_mismatch_rate_delta" in boundary_delta
        guarded_window_delta = (
            window.get("boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression") or {}
        )
        assert "semantic_agreement_delta" in guarded_window_delta
        assert "flip_rate_delta" in guarded_window_delta
        assert "short_run_le_2d_rate_delta" in guarded_window_delta
        assert "low_volatility_absorption_mismatch_rate_delta" in guarded_window_delta
    candidates = comparison.get("candidates") or []
    candidate_ids = {str(item.get("candidate_id") or "") for item in candidates}
    assert {
        "current_market_env_label",
        "trailing_3_day_majority_without_lookahead",
        "low_volatility_proxy_remap_readonly",
        "low_volatility_boundary_expression_readonly",
        "low_volatility_boundary_expression_trailing_3d_readonly",
        "low_volatility_boundary_expression_turn_guarded_smoothing_readonly",
    }.issubset(candidate_ids)
    for candidate in candidates:
        assert candidate.get("apply_path") == "readonly_or_zero_behavior"
        assert candidate.get("facts_only") is True
        assert candidate.get("semantic_agreement_rate") is not None
        assert candidate.get("flip_rate") is not None
        assert "low_volatility_absorption_mismatch_rate" in candidate
        assert isinstance(candidate.get("candidate_expression_distribution"), dict)
        assert (candidate.get("run_lengths") or {}).get("short_run_le_2d_rate") is not None
        candidate_turning = candidate.get("turning_points") or {}
        assert "capture_rate" in candidate_turning
        assert "false_positive_rate" in candidate_turning
        candidate_low_confidence = candidate.get("low_confidence_boundary_review") or {}
        assert candidate_low_confidence.get("threshold") == 0.35
        assert "proxy_mismatch_rate" in candidate_low_confidence
        assert "harmful_rate" in candidate_low_confidence
        future = candidate.get("future_performance_by_environment") or {}
        assert future
        assert any(
            "future_5d_return_mean" in payload
            and "future_10d_return_mean" in payload
            and "future_20d_return_mean" in payload
            and "future_20d_max_drawdown_mean" in payload
            and "future_20d_volatility_mean" in payload
            for payload in future.values()
            if isinstance(payload, dict)
        )
        assert "order_or_position_change" in (candidate.get("must_not_read_as") or [])
    assert any(
        str(item.get("candidate_id") or "") == "low_volatility_boundary_expression_readonly"
        and item.get("label_source") == "diagnostic_boundary_expression_candidate"
        for item in candidates
    )
    assert any(
        str(item.get("candidate_id") or "") == "low_volatility_boundary_expression_trailing_3d_readonly"
        and item.get("label_source") == "diagnostic_boundary_expression_trailing_3d_candidate"
        for item in candidates
    )
    assert any(
        str(item.get("candidate_id") or "")
        == "low_volatility_boundary_expression_turn_guarded_smoothing_readonly"
        and item.get("label_source") == "diagnostic_boundary_expression_turn_guarded_smoothing_candidate"
        for item in candidates
    )
    symbol_contract = report_300.get("feature_contract") or {}
    assert symbol_contract.get("feature_profile") == "index_core_v2"
    assert symbol_contract.get("model_feature_count") == 12
    assert isinstance(symbol_contract.get("feature_names"), list)
    assert symbol_contract.get("feature_columns_ready") is False

    divergence = out.get("multi_index_divergence") or {}
    assert divergence.get("status") == "ok"
    assert divergence.get("daily_divergence_rate_mean") is not None
    framework = out.get("market_sector_state_framework_review") or {}
    assert framework.get("apply_path") == "readonly_or_zero_behavior"
    assert framework.get("facts_only") is True
    assert isinstance(framework.get("market_state_axes_by_index"), list)
    assert "sector_breadth_crosscheck" in framework
    assert "team_gate_or_position_sizing_signal" in (framework.get("must_not_read_as") or [])
    consensus = out.get("multi_index_axis_consensus_review") or {}
    assert consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert consensus.get("facts_only") is True
    assert "consensus_top_driver_axis" in consensus
    assert isinstance(consensus.get("dominant_axis_index_counts"), dict)
    assert isinstance(consensus.get("top_driver_axis_window_counts"), dict)
    assert isinstance(consensus.get("semantic_mismatch_pair_consensus"), list)
    consensus_fact_profile = consensus.get("semantic_mismatch_fact_profile") or {}
    assert consensus_fact_profile.get("apply_path") == "readonly_or_zero_behavior"
    assert consensus_fact_profile.get("facts_only") is True
    assert isinstance(consensus_fact_profile.get("pair_summary"), list)
    if consensus_fact_profile.get("pair_summary"):
        summary_pair = (consensus_fact_profile.get("pair_summary") or [])[0]
        assert {
            "predicted",
            "proxy",
            "sample_count",
            "index_count",
            "index_symbols",
            "market_env_confidence_mean",
            "low_confidence_rate",
            "market_volatility_state_distribution",
            "turn_context_guard_rate",
            "short_run_context_rate",
            "neutral_boundary_fact_classification",
        }.issubset(summary_pair)
    assert isinstance(consensus_fact_profile.get("pairs"), list)
    assert isinstance(consensus.get("by_index"), list)
    if consensus.get("semantic_mismatch_pair_consensus"):
        pair = (consensus.get("semantic_mismatch_pair_consensus") or [])[0]
        assert {"predicted", "proxy", "total_count", "index_count", "index_symbols"}.issubset(pair)
    assert "team_gate_or_position_sizing_signal" in (consensus.get("must_not_read_as") or [])
    confidence_consensus = out.get("confidence_system_review") or {}
    assert confidence_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_consensus.get("facts_only") is True
    assert confidence_consensus.get("index_count") == 2
    assert isinstance(confidence_consensus.get("by_index"), list)
    assert isinstance(confidence_consensus.get("driver_counts"), dict)
    assert "team_gate_or_position_sizing_signal" in (
        confidence_consensus.get("must_not_read_as") or []
    )
    weak_consensus = out.get("weak_supervision_label_candidate_review") or {}
    assert weak_consensus.get("review_version") == "market_env_weak_supervision_multi_index_review_v1"
    assert weak_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert weak_consensus.get("facts_only") is True
    assert weak_consensus.get("index_count") == 2
    assert isinstance(weak_consensus.get("by_index"), list)
    assert "market_env_training_target_change" in (weak_consensus.get("must_not_read_as") or [])
    paired_consensus = out.get("market_env_label_candidate_paired_review") or {}
    assert paired_consensus.get("review_version") == "market_env_label_candidate_paired_multi_index_review_v1"
    assert paired_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert paired_consensus.get("facts_only") is True
    assert isinstance(paired_consensus.get("candidate_consensus"), list)
    rootcause_consensus = paired_consensus.get("weak_label_turn_miss_rootcause_consensus") or {}
    assert "rootcause_counts" in rootcause_consensus
    assert "recommended_next_step" in rootcause_consensus
    consensus_candidate_ids = {
        str(item.get("candidate_id") or "")
        for item in (paired_consensus.get("candidate_consensus") or [])
        if isinstance(item, dict)
    }
    assert "first_principles_kline_weak_label_turn_guarded_smoothing_readonly" in consensus_candidate_ids
    assert "market_env_training_target_change" in (paired_consensus.get("must_not_read_as") or [])
    transition_consensus = out.get("transition_axis_weak_label_review") or {}
    assert transition_consensus.get("axis_id") == "transition_axis_weak_label_readonly"
    assert transition_consensus.get("axis_version") == "transition_axis_weak_label_v1"
    assert transition_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_consensus.get("facts_only") is True
    assert transition_consensus.get("index_count") == 2
    assert "transition_risk_rate_mean" in transition_consensus
    assert "turn_capture_rate_mean" in transition_consensus
    assert "turn_false_positive_rate_mean" in transition_consensus
    assert "low_confidence_rate_within_transition_mean" in transition_consensus
    assert isinstance(transition_consensus.get("component_counts"), dict)
    axis_priority = out.get("market_env_axis_accuracy_priority_review") or {}
    assert axis_priority.get("review_version") == "market_env_axis_accuracy_priority_review_v1"
    assert axis_priority.get("apply_path") == "readonly_or_zero_behavior"
    assert axis_priority.get("facts_only") is True
    assert axis_priority.get("ready_for_formal_promotion") is False
    assert axis_priority.get("formal_consumers") == []
    assert isinstance(axis_priority.get("axis_rows"), list)
    assert len(axis_priority.get("axis_rows") or []) == 5
    axis_ids = {str(row.get("axis_id") or "") for row in axis_priority.get("axis_rows") or []}
    assert {
        "trend_axis",
        "volatility_axis",
        "location_axis",
        "transition_axis",
        "confidence_stability_axis",
    } == axis_ids
    location_axis = next(
        row for row in axis_priority.get("axis_rows") or [] if row.get("axis_id") == "location_axis"
    )
    assert location_axis.get("has_kline_validation") is False
    assert location_axis.get("rl_candidate_readiness") == "research_only_missing_standalone_validation"
    assert isinstance(axis_priority.get("priority_order"), list)
    assert axis_priority.get("recommended_next_axis") in axis_ids
    assert "team_gate_or_position_sizing_signal" in (axis_priority.get("must_not_read_as") or [])
    location_review = out.get("location_axis_standalone_validation_review") or {}
    assert location_review.get("review_version") == "location_axis_standalone_validation_review_v1"
    assert location_review.get("apply_path") == "readonly_or_zero_behavior"
    assert location_review.get("facts_only") is True
    assert location_review.get("axis_id") == "location_axis"
    assert location_review.get("status") == "missing_required_columns"
    assert location_review.get("future_fields_usage") == "validation_only"
    assert location_review.get("classification_uses_future_data") is False
    assert location_review.get("formal_consumers") == []
    assert location_review.get("ready_for_formal_promotion") is False
    assert location_review.get("bucket_rows") == []
    assert isinstance(location_review.get("missing_required_columns_by_index"), dict)
    stability_read = location_review.get("stability_read") or {}
    assert stability_read.get("stable_enough_for_rl_observation") is False
    assert isinstance(stability_read.get("cross_index_rows"), list)
    assert isinstance(stability_read.get("calendar_year_rows"), list)
    assert "rl_observation_change" in (location_review.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        location_review.get("must_not_read_as") or []
    )
    trend_transition = out.get("market_env_trend_transition_mainline_review") or {}
    assert (
        trend_transition.get("review_version")
        == "market_env_trend_transition_mainline_review_v1"
    )
    assert trend_transition.get("apply_path") == "readonly_or_zero_behavior"
    assert trend_transition.get("facts_only") is True
    assert trend_transition.get("formal_consumers") == []
    assert trend_transition.get("ready_for_formal_promotion") is False
    assert isinstance(trend_transition.get("focus_axis_rows"), list)
    assert len(trend_transition.get("focus_axis_rows") or []) == 2
    focus_axis_ids = {
        str(row.get("axis_id") or "") for row in trend_transition.get("focus_axis_rows") or []
    }
    assert {"trend_axis", "transition_axis"} == focus_axis_ids
    readiness = trend_transition.get("rl_trade_readiness") or {}
    assert readiness.get("ready_for_rl_observation") is False
    assert readiness.get("ready_for_trading_or_position_signal") is False
    assert "rl_observation_change" in (trend_transition.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        trend_transition.get("must_not_read_as") or []
    )
    trend_mismatch = out.get("trend_axis_semantic_mismatch_window_review") or {}
    assert trend_mismatch.get("review_version") == "trend_axis_semantic_mismatch_window_review_v1"
    assert trend_mismatch.get("apply_path") == "readonly_or_zero_behavior"
    assert trend_mismatch.get("facts_only") is True
    assert trend_mismatch.get("formal_consumers") == []
    assert trend_mismatch.get("ready_for_formal_promotion") is False
    assert isinstance(trend_mismatch.get("window_focus_rows"), list)
    assert isinstance(trend_mismatch.get("top_mismatch_pairs"), list)
    assert isinstance(trend_mismatch.get("by_index"), list)
    assert "rl_observation_change" in (trend_mismatch.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        trend_mismatch.get("must_not_read_as") or []
    )
    trend_sample = out.get("trend_axis_top_mismatch_window_sample_review") or {}
    assert (
        trend_sample.get("review_version")
        == "trend_axis_top_mismatch_window_sample_review_v1"
    )
    assert trend_sample.get("apply_path") == "readonly_or_zero_behavior"
    assert trend_sample.get("facts_only") is True
    assert trend_sample.get("formal_consumers") == []
    assert trend_sample.get("ready_for_formal_promotion") is False
    assert isinstance(trend_sample.get("focus_pair_rows"), list)
    assert isinstance(trend_sample.get("sample_rows"), list)
    assert "rl_observation_change" in (trend_sample.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        trend_sample.get("must_not_read_as") or []
    )
    semantic_boundary = (
        out.get("market_environment_label_semantic_boundary_candidate_review") or {}
    )
    assert (
        semantic_boundary.get("review_version")
        == "market_environment_label_semantic_boundary_candidate_review_v1"
    )
    assert semantic_boundary.get("apply_path") == "readonly_or_zero_behavior"
    assert semantic_boundary.get("facts_only") is True
    assert semantic_boundary.get("formal_consumers") == []
    assert semantic_boundary.get("ready_for_formal_promotion") is False
    assert isinstance(semantic_boundary.get("boundary_candidate_rows"), list)
    assert isinstance(semantic_boundary.get("axis_responsibility_split"), dict)
    assert isinstance(semantic_boundary.get("acceptance_checks_before_any_label_change"), list)
    assert "new_training_label_contract" in (
        semantic_boundary.get("must_not_read_as") or []
    )
    assert "rl_observation_change" in (semantic_boundary.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        semantic_boundary.get("must_not_read_as") or []
    )
    transition_profile = out.get("transition_axis_miss_false_positive_profile_review") or {}
    assert (
        transition_profile.get("review_version")
        == "transition_axis_miss_false_positive_profile_review_v1"
    )
    assert transition_profile.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_profile.get("facts_only") is True
    assert transition_profile.get("formal_consumers") == []
    assert transition_profile.get("ready_for_formal_promotion") is False
    assert isinstance(transition_profile.get("missed_turn_summary"), dict)
    assert isinstance(transition_profile.get("false_positive_summary"), dict)
    assert isinstance(transition_profile.get("by_index"), list)
    assert "rl_observation_change" in (transition_profile.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        transition_profile.get("must_not_read_as") or []
    )
    observation_spec = out.get("axis_observation_candidate_spec_review") or {}
    assert observation_spec.get("review_version") == "axis_observation_candidate_spec_review_v1"
    assert observation_spec.get("apply_path") == "readonly_or_zero_behavior"
    assert observation_spec.get("facts_only") is True
    assert observation_spec.get("formal_consumers") == []
    assert observation_spec.get("ready_for_formal_promotion") is False
    assert isinstance(observation_spec.get("candidate_axis_rows"), list)
    assert len(observation_spec.get("candidate_axis_rows") or []) == 5
    assert isinstance(observation_spec.get("promotion_blockers"), list)
    readiness = observation_spec.get("rl_readiness") or {}
    assert readiness.get("ready_for_rl_observation") is False
    assert readiness.get("ready_for_training_schedule_change") is False
    assert "rl_observation_space_change" in (observation_spec.get("must_not_read_as") or [])
    assert "rl_feature_names_change" in (observation_spec.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        observation_spec.get("must_not_read_as") or []
    )
    location_precheck = out.get("location_axis_rl_observation_contract_precheck_review") or {}
    assert (
        location_precheck.get("review_version")
        == "location_axis_rl_observation_contract_precheck_review_v1"
    )
    assert location_precheck.get("apply_path") == "readonly_or_zero_behavior"
    assert location_precheck.get("facts_only") is True
    assert location_precheck.get("formal_consumers") == []
    assert location_precheck.get("ready_for_formal_promotion") is False
    assert isinstance(location_precheck.get("candidate_observation_fields"), list)
    precheck_readiness = location_precheck.get("rl_readiness") or {}
    assert precheck_readiness.get("ready_for_rl_observation") is False
    assert precheck_readiness.get("ready_for_training_schedule_change") is False
    field_policy = location_precheck.get("field_policy") or {}
    assert field_policy.get("classification_uses_future_data") is False
    assert field_policy.get("future_fields_must_not_enter_observation") is True
    assert "future_20d_return" in (field_policy.get("validation_only_fields") or [])
    assert "rl_observation_space_change" in (location_precheck.get("must_not_read_as") or [])
    assert "rl_feature_names_change" in (location_precheck.get("must_not_read_as") or [])
    assert "formal_latest_history_manifest_written" in (
        location_precheck.get("must_not_read_as") or []
    )
    confidence_funnel = out.get("confidence_stability_axis_funnel_review") or {}
    assert confidence_funnel.get("review_version") == "confidence_stability_axis_funnel_review_v1"
    assert confidence_funnel.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_funnel.get("facts_only") is True
    assert confidence_funnel.get("source_axis") == "confidence_stability_axis"
    assert confidence_funnel.get("formal_consumers") == []
    assert confidence_funnel.get("ready_for_formal_promotion") is False
    assert isinstance(confidence_funnel.get("driver_rows"), list)
    driver_ids = {
        str(row.get("driver_id") or "") for row in confidence_funnel.get("driver_rows") or []
    }
    assert {
        "source_traceability_gap",
        "compressed_confidence_distribution",
        "low_confidence_semantic_mismatch",
        "low_confidence_medium_volatility_boundary",
        "low_confidence_turn_context",
        "short_state_run_instability",
        "low_confidence_short_run_overlap",
        "isolated_low_confidence",
        "flat_probability_shape",
    }.issubset(driver_ids)
    assert isinstance(confidence_funnel.get("priority_order"), list)
    assert confidence_funnel.get("recommended_next_probe") in driver_ids
    assert isinstance(confidence_funnel.get("by_index"), list)
    assert "team_gate_or_position_sizing_signal" in (
        confidence_funnel.get("must_not_read_as") or []
    )
    five_axis_acceptance = out.get("market_env_five_axis_acceptance_review") or {}
    assert (
        five_axis_acceptance.get("review_version")
        == "market_env_five_axis_acceptance_review_v1"
    )
    assert five_axis_acceptance.get("apply_path") == "readonly_or_zero_behavior"
    assert five_axis_acceptance.get("facts_only") is True
    assert five_axis_acceptance.get("formal_consumers") == []
    assert five_axis_acceptance.get("ready_for_formal_promotion") is False
    acceptance_summary = five_axis_acceptance.get("acceptance_summary") or {}
    assert acceptance_summary.get("axis_count") == 5
    assert acceptance_summary.get("ready_for_rl_observation") is False
    assert acceptance_summary.get("ready_for_trading_or_position_signal") is False
    acceptance_rows = five_axis_acceptance.get("acceptance_axis_rows") or []
    assert len(acceptance_rows) == 5
    acceptance_axis_ids = {str(row.get("axis_id") or "") for row in acceptance_rows}
    assert {
        "trend_axis",
        "volatility_axis",
        "location_axis",
        "transition_axis",
        "confidence_stability_axis",
    } == acceptance_axis_ids
    assert all(row.get("ready_for_rl_observation") is False for row in acceptance_rows)
    assert all(
        row.get("future_return_or_drawdown_usage")
        in {"auxiliary_validation_only", "not_primary_acceptance_metric"}
        for row in acceptance_rows
    )
    sector_boundary = five_axis_acceptance.get("sector_env_boundary") or {}
    assert sector_boundary.get("touches_sector_env_code") is False
    assert "rl_observation_space_change" in (
        five_axis_acceptance.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        five_axis_acceptance.get("must_not_read_as") or []
    )
    source_trace_gap = out.get("source_traceability_gap_review") or {}
    assert source_trace_gap.get("review_version") == "source_traceability_gap_review_v1"
    assert source_trace_gap.get("apply_path") == "readonly_or_zero_behavior"
    assert source_trace_gap.get("facts_only") is True
    assert source_trace_gap.get("index_count") == 2
    assert source_trace_gap.get("formal_consumers") == []
    assert source_trace_gap.get("ready_for_formal_promotion") is False
    assert isinstance(source_trace_gap.get("by_index"), list)
    assert source_trace_gap.get("recommended_next_step")
    assert "team_gate_or_position_sizing_signal" in (
        source_trace_gap.get("must_not_read_as") or []
    )
    confidence_repair = out.get("confidence_stability_axis_repair_strategy_review") or {}
    assert (
        confidence_repair.get("review_version")
        == "confidence_stability_axis_repair_strategy_review_v1"
    )
    assert confidence_repair.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_repair.get("facts_only") is True
    assert confidence_repair.get("formal_consumers") == []
    assert confidence_repair.get("ready_for_formal_promotion") is False
    repair_rows = confidence_repair.get("repair_dimension_rows") or []
    assert len(repair_rows) == 7
    repair_dimension_ids = {str(row.get("dimension_id") or "") for row in repair_rows}
    assert {
        "data_traceability",
        "probability_calibration",
        "label_semantic_boundary",
        "volatility_boundary",
        "transition_context",
        "state_stability",
        "auxiliary_market_sector_moneyflow_evidence",
    } == repair_dimension_ids
    assert all(row.get("model_change_allowed_now") is False for row in repair_rows)
    assert all(row.get("formal_ready") is False for row in repair_rows)
    assert isinstance(confidence_repair.get("recommended_repair_sequence"), list)
    auxiliary_policy = confidence_repair.get("auxiliary_data_policy") or {}
    assert auxiliary_policy.get("validation_only") is True
    assert auxiliary_policy.get("direct_model_feature_change_now") is False
    assert auxiliary_policy.get("direct_rl_observation_change_now") is False
    model_policy = confidence_repair.get("model_change_policy") or {}
    assert model_policy.get("current_model_change_allowed") is False
    assert model_policy.get("current_parameter_tuning_allowed") is False
    assert "fallback" in str(model_policy.get("fallback_read") or "")
    assert "rl_observation_space_change" in (
        confidence_repair.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        confidence_repair.get("must_not_read_as") or []
    )
    trace_precheck = out.get("confidence_probability_trace_precheck_review") or {}
    assert (
        trace_precheck.get("review_version")
        == "confidence_probability_trace_precheck_review_v1"
    )
    assert trace_precheck.get("apply_path") == "readonly_or_zero_behavior"
    assert trace_precheck.get("facts_only") is True
    assert trace_precheck.get("formal_consumers") == []
    assert trace_precheck.get("ready_for_formal_promotion") is False
    trace_gate = trace_precheck.get("trace_gate") or {}
    assert "trace_complete_enough_for_probability_review" in trace_gate
    probability_read = trace_precheck.get("probability_calibration_read") or {}
    assert probability_read.get("model_change_allowed_now") is False
    assert probability_read.get("threshold_change_allowed_now") is False
    fallback_policy = trace_precheck.get("fallback_policy_read") or {}
    assert fallback_policy.get("fallback_counts_as_model_confidence") is False
    assert "fallback" in str(fallback_policy.get("business_position") or "")
    assert isinstance(trace_precheck.get("by_index"), list)
    assert "model_parameter_change" in (trace_precheck.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        trace_precheck.get("must_not_read_as") or []
    )
    flatness_calibration = (
        out.get("confidence_probability_flatness_calibration_review") or {}
    )
    assert (
        flatness_calibration.get("review_version")
        == "confidence_probability_flatness_calibration_review_v1"
    )
    assert flatness_calibration.get("apply_path") == "readonly_or_zero_behavior"
    assert flatness_calibration.get("facts_only") is True
    assert flatness_calibration.get("formal_consumers") == []
    assert flatness_calibration.get("ready_for_formal_promotion") is False
    calibration_axis = flatness_calibration.get("calibration_axis_read") or {}
    assert calibration_axis.get("model_change_allowed_now") is False
    assert calibration_axis.get("threshold_change_allowed_now") is False
    assert calibration_axis.get("training_target_change_allowed_now") is False
    driver_ids = {
        row.get("driver_id")
        for row in flatness_calibration.get("dominant_flatness_drivers") or []
        if isinstance(row, dict)
    }
    assert {
        "trace_gap",
        "fallback_reliability",
        "model_probability_flatness",
        "label_pair_boundary_mixture",
        "semantic_proxy_mismatch",
        "calibration_error_proxy",
    } <= driver_ids
    assert isinstance(flatness_calibration.get("top_flat_label_pair_rows"), list)
    assert isinstance(flatness_calibration.get("top_flat_semantic_pair_rows"), list)
    assert "model_parameter_change" in (
        flatness_calibration.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        flatness_calibration.get("must_not_read_as") or []
    )
    four_axis_focus = out.get("market_env_four_axis_repair_focus_review") or {}
    assert (
        four_axis_focus.get("review_version")
        == "market_env_four_axis_repair_focus_review_v1"
    )
    assert four_axis_focus.get("apply_path") == "readonly_or_zero_behavior"
    assert four_axis_focus.get("facts_only") is True
    assert four_axis_focus.get("formal_consumers") == []
    assert four_axis_focus.get("ready_for_formal_promotion") is False
    focus_axis_ids = {
        row.get("axis_id")
        for row in four_axis_focus.get("focus_axis_rows") or []
        if isinstance(row, dict)
    }
    assert {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    } <= focus_axis_ids
    excluded_axis_ids = {
        row.get("axis_id")
        for row in four_axis_focus.get("excluded_axis_rows") or []
        if isinstance(row, dict)
    }
    assert "location_axis" in excluded_axis_ids
    anti_tunnel = four_axis_focus.get("anti_tunnel_policy") or {}
    assert anti_tunnel.get("single_bucket_deep_dive_allowed") is False
    assert isinstance(four_axis_focus.get("boundary_pair_to_axis_map"), list)
    assert "model_parameter_change" in (four_axis_focus.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        four_axis_focus.get("must_not_read_as") or []
    )
    four_axis_candidate = out.get("market_env_four_axis_boundary_candidate_review") or {}
    assert (
        four_axis_candidate.get("review_version")
        == "market_env_four_axis_boundary_candidate_review_v1"
    )
    assert four_axis_candidate.get("apply_path") == "readonly_or_zero_behavior"
    assert four_axis_candidate.get("facts_only") is True
    assert four_axis_candidate.get("formal_consumers") == []
    assert four_axis_candidate.get("ready_for_formal_promotion") is False
    scope = four_axis_candidate.get("candidate_scope") or {}
    assert scope.get("classification_uses_future_data") is False
    assert scope.get("future_fields_usage") == "validation_only"
    assert isinstance(four_axis_candidate.get("boundary_candidate_rows"), list)
    acceptance = four_axis_candidate.get("four_axis_acceptance_read") or {}
    assert acceptance.get("formal_ready") is False
    assert {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    } <= set(acceptance.get("required_axis_ids") or [])
    overall_profile = acceptance.get("overall_profile") or {}
    assert "trend_axis_read" in overall_profile
    assert "volatility_axis_read" in overall_profile
    assert "transition_axis_read" in overall_profile
    assert "confidence_stability_axis_read" in overall_profile
    minimal_rule = four_axis_candidate.get("minimal_four_axis_candidate_rule_draft") or {}
    assert (
        minimal_rule.get("draft_version")
        == "market_env_four_axis_minimal_candidate_rule_draft_v1"
    )
    assert minimal_rule.get("apply_path") == "readonly_or_zero_behavior"
    assert minimal_rule.get("facts_only") is True
    assert minimal_rule.get("classification_uses_future_data") is False
    assert minimal_rule.get("future_fields_usage") == "validation_only"
    assert minimal_rule.get("formal_consumers") == []
    assert minimal_rule.get("ready_for_formal_promotion") is False
    rule_rows = minimal_rule.get("candidate_rule_rows") or []
    assert isinstance(rule_rows, list)
    assert {
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        "downward_trend_probability_boundary",
        "neutral_transition_watch_boundary",
    } <= {row.get("rule_id") for row in rule_rows if isinstance(row, dict)}
    support_conditions = minimal_rule.get("support_conditions") or []
    assert {
        "boundary_scope_has_samples",
        "four_required_axes_represented",
        "formal_promotion_forbidden",
    } <= {row.get("condition_id") for row in support_conditions if isinstance(row, dict)}
    assert "market_env_training_target_change" in (
        minimal_rule.get("must_not_read_as") or []
    )
    assert "rl_observation_space_change" in (minimal_rule.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (
        minimal_rule.get("must_not_read_as") or []
    )
    shadow_replay = (
        four_axis_candidate.get("minimal_four_axis_candidate_shadow_replay_review")
        or {}
    )
    assert (
        shadow_replay.get("review_version")
        == "market_env_four_axis_minimal_candidate_shadow_replay_review_v1"
    )
    assert shadow_replay.get("apply_path") == "readonly_or_zero_behavior"
    assert shadow_replay.get("facts_only") is True
    assert shadow_replay.get("classification_uses_future_data") is False
    assert shadow_replay.get("future_fields_usage") == "validation_only"
    assert shadow_replay.get("formal_consumers") == []
    assert shadow_replay.get("ready_for_formal_promotion") is False
    assert isinstance(shadow_replay.get("rule_replay_rows"), list)
    metric_rows = shadow_replay.get("before_after_metric_rows") or []
    assert isinstance(metric_rows, list)
    assert {
        "semantic_mismatch_rate",
        "medium_volatility_boundary_share",
        "turn_overlap_rate",
        "low_confidence_rate",
        "top2_margin_mean",
        "short_state_run_rate",
    } <= {row.get("metric_id") for row in metric_rows if isinstance(row, dict)}
    replay_read = shadow_replay.get("shadow_replay_read") or {}
    assert replay_read.get("formal_ready") is False
    assert "market_env_training_target_change" in (
        shadow_replay.get("must_not_read_as") or []
    )
    assert "rl_observation_space_change" in (
        shadow_replay.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        shadow_replay.get("must_not_read_as") or []
    )
    medium_design = (
        four_axis_candidate.get(
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review"
        )
        or {}
    )
    assert (
        medium_design.get("review_version")
        == "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review_v1"
    )
    assert medium_design.get("apply_path") == "readonly_or_zero_behavior"
    assert medium_design.get("facts_only") is True
    assert medium_design.get("classification_uses_future_data") is False
    assert medium_design.get("future_fields_usage") == "validation_only"
    assert medium_design.get("formal_consumers") == []
    assert medium_design.get("ready_for_formal_promotion") is False
    design_scope = medium_design.get("candidate_scope") or {}
    assert (
        design_scope.get("rule_id")
        == "medium_volatility_semantic_mismatch_low_confidence_boundary"
    )
    assert design_scope.get("classification_uses_future_data") is False
    assert design_scope.get("future_fields_usage") == "validation_only"
    assert isinstance(medium_design.get("by_index"), list)
    assert isinstance(medium_design.get("axis_assignment_rows"), list)
    assert {
        "volatility_axis",
        "confidence_stability_axis",
        "trend_axis",
    } <= {
        row.get("axis_id")
        for row in medium_design.get("axis_assignment_rows") or []
        if isinstance(row, dict)
    }
    design_read = medium_design.get("design_read") or {}
    assert design_read.get("formal_ready") is False
    auxiliary = medium_design.get("auxiliary_crosscheck_read") or {}
    assert auxiliary.get("apply_path") == "readonly_or_zero_behavior"
    assert auxiliary.get("facts_only") is True
    assert auxiliary.get("classification_uses_future_data") is False
    assert auxiliary.get("future_fields_usage") == "validation_only"
    assert auxiliary.get("formal_consumers") == []
    assert auxiliary.get("ready_for_formal_promotion") is False
    assert isinstance(auxiliary.get("market_breadth_crosscheck"), dict)
    assert isinstance(auxiliary.get("market_sector_state_framework"), dict)
    sector_boundary = auxiliary.get("sector_env_validation_boundary") or {}
    assert "ready_for_governed_reference" in sector_boundary
    crosscheck_read = auxiliary.get("crosscheck_read") or {}
    assert "sector_env_can_be_used_as_historical_truth" in crosscheck_read
    assert "sector_env_historical_truth_join" in (
        auxiliary.get("must_not_read_as") or []
    )
    model_label_design = out.get("market_env_model_label_repair_design_review") or {}
    assert (
        model_label_design.get("review_version")
        == "market_env_model_label_repair_design_review_v1"
    )
    assert model_label_design.get("apply_path") == "readonly_or_zero_behavior"
    assert model_label_design.get("facts_only") is True
    assert model_label_design.get("formal_consumers") == []
    assert model_label_design.get("ready_for_formal_promotion") is False
    source_reviews = model_label_design.get("source_reviews") or {}
    assert (
        source_reviews.get("market_env_four_axis_boundary_candidate_review")
        == "market_env_four_axis_boundary_candidate_review_v1"
    )
    governance = model_label_design.get("model_governance_read") or {}
    assert governance.get("model_family_current") == "market_env_kmeans_transformer_v1"
    assert governance.get("active_profile_current") == "index_core_v5"
    assert governance.get("current_formal_consumers_changed") is False
    assert "new_candidate_label_version" in (
        governance.get("version_tracking_required_before_any_training") or []
    )
    problem = model_label_design.get("current_problem_statement") or {}
    assert problem.get("fallback_is_rootcause") is False
    assert problem.get("trace_missing_is_rootcause") is False
    candidate_design = model_label_design.get("candidate_design") or {}
    assert candidate_design.get("training_change_allowed_now") is False
    assert candidate_design.get("formal_label_change_allowed_now") is False
    assert (
        candidate_design.get("confidence_calibration_version_draft")
        == "market_env_confidence_calibration_candidate_v1_readonly"
    )
    artifact_contract = model_label_design.get("artifact_contract_draft") or {}
    assert artifact_contract.get("write_policy") == "no_write_design_only"
    assert artifact_contract.get("formal_latest_written") is False
    assert artifact_contract.get("formal_history_written") is False
    assert artifact_contract.get("formal_manifest_written") is False
    readiness = model_label_design.get("readiness") or {}
    assert readiness.get("ready_for_training_run") is False
    assert readiness.get("ready_for_formal_promotion") is False
    assert "model_training_run" in (model_label_design.get("must_not_read_as") or [])
    assert "formal_latest_history_manifest_written" in (
        model_label_design.get("must_not_read_as") or []
    )
    assert "rl_observation_space_change" in (
        model_label_design.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        model_label_design.get("must_not_read_as") or []
    )
    shadow_training_spec = out.get("market_env_shadow_training_spec_review") or {}
    assert (
        shadow_training_spec.get("review_version")
        == "market_env_shadow_training_spec_review_v1"
    )
    assert shadow_training_spec.get("apply_path") == "readonly_or_zero_behavior"
    assert shadow_training_spec.get("facts_only") is True
    assert shadow_training_spec.get("formal_consumers") == []
    assert shadow_training_spec.get("ready_for_formal_promotion") is False
    shadow_spec = shadow_training_spec.get("shadow_training_spec") or {}
    assert shadow_spec.get("training_run_allowed_now") is False
    assert shadow_spec.get("trigger_policy") == "manual_explicit_approval_required"
    candidate_versions = shadow_spec.get("candidate_versions") or {}
    assert (
        candidate_versions.get("candidate_label_version")
        == "market_env_low_volatility_rebuild_candidate_v1_readonly"
    )
    assert (
        candidate_versions.get("candidate_manifest_schema_version")
        == "market_env_shadow_training_manifest_v1_readonly"
    )
    data_policy = shadow_training_spec.get("data_isolation_policy") or {}
    assert data_policy.get("write_policy") == "no_write_in_spec_review"
    assert "runtime_data/market_env_model_active_pointer.json" in (
        data_policy.get("must_not_write_paths") or []
    )
    candidate_artifact = shadow_training_spec.get("candidate_artifact_contract") or {}
    assert candidate_artifact.get("formal_latest_written") is False
    assert candidate_artifact.get("formal_history_written") is False
    assert candidate_artifact.get("formal_manifest_written") is False
    assert candidate_artifact.get("candidate_artifact_written_now") is False
    shadow_validation = shadow_training_spec.get("shadow_validation_plan") or {}
    assert "active_pointer_unchanged" in (
        shadow_validation.get("safety_metrics") or []
    )
    shadow_readiness = shadow_training_spec.get("readiness") or {}
    assert shadow_readiness.get("ready_for_training_run") is False
    assert shadow_readiness.get("ready_for_candidate_artifact_write") is False
    assert "candidate_artifact_written" in (
        shadow_training_spec.get("must_not_read_as") or []
    )
    assert "active_pointer_change" in (
        shadow_training_spec.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        shadow_training_spec.get("must_not_read_as") or []
    )
    assert "market_env_training_target_change" in (
        medium_design.get("must_not_read_as") or []
    )
    assert "rl_observation_space_change" in (
        medium_design.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        medium_design.get("must_not_read_as") or []
    )
    assert "model_parameter_change" in (
        four_axis_candidate.get("must_not_read_as") or []
    )
    assert "team_gate_or_position_sizing_signal" in (
        four_axis_candidate.get("must_not_read_as") or []
    )
    low_vol_tdn = out.get("low_volatility_trend_down_neutral_boundary_review") or {}
    assert (
        low_vol_tdn.get("review_version")
        == "low_volatility_trend_down_neutral_boundary_review_v1"
    )
    assert low_vol_tdn.get("apply_path") == "readonly_or_zero_behavior"
    assert low_vol_tdn.get("facts_only") is True
    assert low_vol_tdn.get("formal_consumers") == []
    assert low_vol_tdn.get("ready_for_formal_promotion") is False
    assert isinstance(low_vol_tdn.get("by_index"), list)
    assert isinstance(low_vol_tdn.get("fallback_policy_read"), dict)
    assert "team_gate_or_position_sizing_signal" in (
        low_vol_tdn.get("must_not_read_as") or []
    )
    feature_expression = out.get("low_volatility_boundary_feature_expression_review") or {}
    assert (
        feature_expression.get("review_version")
        == "low_volatility_boundary_feature_expression_review_v1"
    )
    assert feature_expression.get("apply_path") == "readonly_or_zero_behavior"
    assert feature_expression.get("facts_only") is True
    assert feature_expression.get("formal_consumers") == []
    assert feature_expression.get("ready_for_formal_promotion") is False
    assert isinstance(feature_expression.get("feature_separation_rows"), list)
    assert "new_training_feature_contract" in (
        feature_expression.get("must_not_read_as") or []
    )
    repair_plan = out.get("low_volatility_trend_label_boundary_repair_plan_review") or {}
    assert (
        repair_plan.get("review_version")
        == "low_volatility_trend_label_boundary_repair_plan_review_v1"
    )
    assert repair_plan.get("apply_path") == "readonly_or_zero_behavior"
    assert repair_plan.get("facts_only") is True
    assert repair_plan.get("formal_consumers") == []
    assert repair_plan.get("ready_for_formal_promotion") is False
    assert isinstance(repair_plan.get("repair_candidate_rows"), list)
    assert "new_training_label_contract" in (repair_plan.get("must_not_read_as") or [])
    downtrend_shadow = out.get("low_volatility_downtrend_boundary_shadow_replay_review") or {}
    assert (
        downtrend_shadow.get("review_version")
        == "low_volatility_downtrend_boundary_shadow_replay_review_v1"
    )
    assert downtrend_shadow.get("apply_path") == "readonly_or_zero_behavior"
    assert downtrend_shadow.get("facts_only") is True
    assert downtrend_shadow.get("classification_uses_future_data") is False
    assert downtrend_shadow.get("formal_consumers") == []
    assert downtrend_shadow.get("ready_for_formal_promotion") is False
    assert isinstance(downtrend_shadow.get("candidate_metrics"), list)
    assert "new_training_label_contract" in (
        downtrend_shadow.get("must_not_read_as") or []
    )
    downtrend_rootcause = (
        out.get("low_volatility_downtrend_annual_reversal_rootcause_review") or {}
    )
    assert (
        downtrend_rootcause.get("review_version")
        == "low_volatility_downtrend_annual_reversal_rootcause_review_v1"
    )
    assert downtrend_rootcause.get("apply_path") == "readonly_or_zero_behavior"
    assert downtrend_rootcause.get("facts_only") is True
    assert downtrend_rootcause.get("formal_consumers") == []
    assert downtrend_rootcause.get("ready_for_formal_promotion") is False
    assert isinstance(downtrend_rootcause.get("target_period_rows"), list)
    assert "team_gate_or_position_sizing_signal" in (
        downtrend_rootcause.get("must_not_read_as") or []
    )
    transition_denoise_consensus = transition_consensus.get("denoise_policy_review") or {}
    assert (
        transition_denoise_consensus.get("review_version")
        == "transition_axis_denoise_policy_multi_index_review_v1"
    )
    assert transition_denoise_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_denoise_consensus.get("facts_only") is True
    assert transition_denoise_consensus.get("recommended_readonly_policy")
    assert isinstance(transition_denoise_consensus.get("policies"), list)
    assert "false_positive_rate_delta_vs_raw" in transition_denoise_consensus
    fp_profile_consensus = transition_denoise_consensus.get("false_positive_profile") or {}
    assert (
        fp_profile_consensus.get("profile_version")
        == "transition_axis_false_positive_profile_multi_index_v1"
    )
    assert fp_profile_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert fp_profile_consensus.get("facts_only") is True
    assert (
        fp_profile_consensus.get("profile_false_positive_definition")
        == "predicted_transition_outside_actual_turn_tolerance_window"
    )
    assert "evaluation_false_positive_count_total" in fp_profile_consensus
    assert "outside_turn_window_false_positive_count_total" in fp_profile_consensus
    assert "false_positive_count_total" in fp_profile_consensus
    assert "top_component_combinations" in fp_profile_consensus
    assert "component_counts" in fp_profile_consensus
    assert "market_environment_distribution" in fp_profile_consensus
    assert "low_confidence_rate_mean" in fp_profile_consensus
    assert isinstance(fp_profile_consensus.get("by_index"), list)
    assert "rl_observation_change" in (fp_profile_consensus.get("must_not_read_as") or [])
    low_vol_boundary_consensus = (
        transition_denoise_consensus.get("low_volatility_low_confidence_boundary_review") or {}
    )
    assert (
        low_vol_boundary_consensus.get("review_version")
        == "transition_axis_low_volatility_low_confidence_boundary_multi_index_review_v1"
    )
    assert low_vol_boundary_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert low_vol_boundary_consensus.get("facts_only") is True
    assert low_vol_boundary_consensus.get("false_positive_scope") == (
        "predicted_transition_outside_actual_turn_tolerance_window"
    )
    assert "low_volatility_low_confidence_medium_count_total" in low_vol_boundary_consensus
    assert "low_volatility_low_confidence_medium_share" in low_vol_boundary_consensus
    assert "semantic_proxy_distribution_within_boundary" in low_vol_boundary_consensus
    assert "component_counts_within_boundary" in low_vol_boundary_consensus
    assert isinstance(low_vol_boundary_consensus.get("by_index"), list)
    assert "rl_observation_change" in (low_vol_boundary_consensus.get("must_not_read_as") or [])
    assert "rl_observation_change" in (transition_denoise_consensus.get("must_not_read_as") or [])
    assert isinstance(transition_consensus.get("by_index"), list)
    assert "rl_observation_change" in (transition_consensus.get("must_not_read_as") or [])
    assert "market_env_training_target_change" in (transition_consensus.get("must_not_read_as") or [])
    low_vol_boundary_confidence_consensus = out.get("low_volatility_boundary_confidence_review") or {}
    assert (
        low_vol_boundary_confidence_consensus.get("review_version")
        == "low_volatility_boundary_confidence_multi_index_review_v1"
    )
    assert low_vol_boundary_confidence_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert low_vol_boundary_confidence_consensus.get("facts_only") is True
    assert low_vol_boundary_confidence_consensus.get("index_count") == 2
    assert "sample_count_total" in low_vol_boundary_confidence_consensus
    assert "true_low_volatility_count_total" in low_vol_boundary_confidence_consensus
    assert "boundary_uncertain_count_total" in low_vol_boundary_confidence_consensus
    assert "boundary_uncertain_share" in low_vol_boundary_confidence_consensus
    assert "low_confidence_share" in low_vol_boundary_confidence_consensus
    assert "medium_volatility_share" in low_vol_boundary_confidence_consensus
    assert "semantic_mismatch_share" in low_vol_boundary_confidence_consensus
    assert isinstance(low_vol_boundary_confidence_consensus.get("by_index"), list)
    assert "rl_observation_change" in (
        low_vol_boundary_confidence_consensus.get("must_not_read_as") or []
    )
    taxonomy_consensus = out.get("low_volatility_taxonomy_consensus_review") or {}
    assert taxonomy_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert taxonomy_consensus.get("facts_only") is True
    assert taxonomy_consensus.get("taxonomy_version") == "low_volatility_bucket_taxonomy_v1"
    assert isinstance(taxonomy_consensus.get("class_consensus"), list)
    assert isinstance(taxonomy_consensus.get("by_index"), list)
    assert "uptrend_vs_downtrend_delta" in taxonomy_consensus
    candidate_review = taxonomy_consensus.get("candidate_expression_review") or {}
    assert candidate_review.get("review_version") == "low_volatility_boundary_candidate_expression_review_v1"
    assert candidate_review.get("apply_path") == "readonly_or_zero_behavior"
    assert candidate_review.get("facts_only") is True
    candidate_ids = {
        str(item.get("candidate_id") or "")
        for item in (candidate_review.get("candidates") or [])
        if isinstance(item, dict)
    }
    assert "low_volatility_uptrend_boundary_readonly" in candidate_ids
    assert "low_volatility_downtrend_boundary_readonly" in candidate_ids
    period_stability = candidate_review.get("period_stability_review") or {}
    assert period_stability.get("period_type") == "calendar_year"
    assert period_stability.get("apply_path") == "readonly_or_zero_behavior"
    assert period_stability.get("facts_only") is True
    assert isinstance(period_stability.get("period_rows"), list)
    if period_stability.get("period_rows"):
        period_row = (period_stability.get("period_rows") or [])[0]
        assert {
            "period",
            "class_name",
            "sample_count",
            "future_20d_return_mean",
            "future_20d_max_drawdown_mean",
        }.issubset(period_row)
    assert "formal_label_mapping_change" in (period_stability.get("must_not_read_as") or [])
    rule_draft = candidate_review.get("minimal_candidate_rule_draft") or {}
    assert rule_draft.get("draft_version") == "low_volatility_boundary_minimal_candidate_rule_v1"
    assert rule_draft.get("status") == "draft_observing"
    assert rule_draft.get("apply_path") == "readonly_or_zero_behavior"
    assert rule_draft.get("facts_only") is True
    assert isinstance(rule_draft.get("support_conditions"), list)
    assert isinstance(rule_draft.get("stop_conditions"), list)
    assert "formal_label_mapping_change" in (rule_draft.get("must_not_read_as") or [])
    assert "formal_label_mapping_change" in (candidate_review.get("must_not_read_as") or [])
    if taxonomy_consensus.get("class_consensus"):
        taxonomy_row = (taxonomy_consensus.get("class_consensus") or [])[0]
        assert {
            "class_name",
            "sample_count",
            "index_count",
            "future_20d_return_mean",
            "future_20d_max_drawdown_mean",
            "turn_overlap_rate_mean",
        }.issubset(taxonomy_row)
    assert "team_gate_or_position_sizing_signal" in (
        taxonomy_consensus.get("must_not_read_as") or []
    )
    governance_review = out.get("low_volatility_label_governance_review") or {}
    assert (
        governance_review.get("review_version")
        == "low_volatility_label_governance_review_v1"
    )
    assert governance_review.get("apply_path") == "readonly_or_zero_behavior"
    assert governance_review.get("facts_only") is True
    assert governance_review.get("recommended_readonly_option")
    assert isinstance(governance_review.get("source_evidence"), dict)
    assert isinstance(governance_review.get("options"), list)
    option_ids = {
        str(item.get("option_id") or "")
        for item in governance_review.get("options") or []
        if isinstance(item, dict)
    }
    assert "keep_formal_label_add_uncertainty_readonly" in option_ids
    assert "rebuild_label_and_confidence_calibration_readonly" in option_ids
    assert "freeze_low_volatility_as_weak_signal_readonly" in option_ids
    assert isinstance(governance_review.get("promotion_blockers"), list)
    assert "market_env_training_target_change" in (
        governance_review.get("must_not_read_as") or []
    )
    assert "rl_observation_change" in (governance_review.get("must_not_read_as") or [])
    rebuild_spec = out.get("low_volatility_rebuild_candidate_spec_review") or {}
    assert (
        rebuild_spec.get("review_version")
        == "low_volatility_rebuild_candidate_spec_review_v1"
    )
    assert rebuild_spec.get("apply_path") == "readonly_or_zero_behavior"
    assert rebuild_spec.get("facts_only") is True
    assert (
        rebuild_spec.get("candidate_label_version_draft")
        == "market_env_low_volatility_rebuild_candidate_v1_readonly"
    )
    assert (
        rebuild_spec.get("confidence_calibration_version_draft")
        == "market_env_confidence_calibration_candidate_v1_readonly"
    )
    label_ids = {
        str(item.get("label_id") or "")
        for item in rebuild_spec.get("candidate_labels") or []
        if isinstance(item, dict)
    }
    assert "true_low_volatility_readonly_candidate" in label_ids
    assert "low_volatility_boundary_uncertain_readonly_candidate" in label_ids
    assert "low_volatility_trend_context_readonly_candidate" in label_ids
    confidence_rules = rebuild_spec.get("candidate_confidence_rules") or {}
    assert confidence_rules.get("target_definition") == "semantic_match_or_turn_overlap"
    validation_plan = rebuild_spec.get("validation_plan") or {}
    assert "semantic_agreement_rate_delta_vs_current" in (
        validation_plan.get("primary_metrics") or []
    )
    artifact_contract = rebuild_spec.get("artifact_contract_draft") or {}
    assert artifact_contract.get("write_policy") == "no_write_in_p11"
    readiness = rebuild_spec.get("readiness") or {}
    assert readiness.get("ready_for_formal_promotion") is False
    assert "formal_latest_history_manifest_written" in (
        rebuild_spec.get("must_not_read_as") or []
    )
    shadow_rows = out.get("low_volatility_shadow_candidate_daily_rows_review") or {}
    assert (
        shadow_rows.get("review_version")
        == "low_volatility_shadow_candidate_daily_rows_review_v1"
    )
    assert shadow_rows.get("apply_path") == "readonly_or_zero_behavior"
    assert shadow_rows.get("facts_only") is True
    assert shadow_rows.get("formal_latest_written") is False
    assert shadow_rows.get("classification_uses_future_data") is False
    assert shadow_rows.get("diagnostic_write_policy") == (
        "embedded_in_market_env_validation_report_only"
    )
    assert "row_count_total" in shadow_rows
    assert isinstance(shadow_rows.get("candidate_label_distribution"), dict)
    assert isinstance(shadow_rows.get("by_index"), list)
    assert isinstance(shadow_rows.get("rows"), list)
    readiness = shadow_rows.get("readiness") or {}
    assert readiness.get("ready_for_formal_promotion") is False
    assert "future_performance_by_candidate_label" in shadow_rows
    assert "formal_latest_history_manifest_written" in (
        shadow_rows.get("must_not_read_as") or []
    )
    history_validation = (
        out.get("low_volatility_shadow_candidate_history_validation_review") or {}
    )
    assert (
        history_validation.get("review_version")
        == "low_volatility_shadow_candidate_history_validation_review_v1"
    )
    assert history_validation.get("apply_path") == "readonly_or_zero_behavior"
    assert history_validation.get("facts_only") is True
    assert history_validation.get("diagnostic_only") is True
    assert history_validation.get("formal_latest_written") is False
    assert history_validation.get("classification_uses_future_data") is False
    assert isinstance(history_validation.get("windows"), list)
    assert isinstance(history_validation.get("calendar_year_rows"), list)
    assert isinstance(history_validation.get("turn_window_rows"), list)
    assert "candidate_label_delta_summary" in history_validation
    verdict = history_validation.get("validation_verdict") or {}
    assert verdict.get("ready_for_formal_promotion") is False
    assert isinstance(verdict.get("support_conditions"), list)
    assert "formal_latest_history_manifest_written" in (
        history_validation.get("must_not_read_as") or []
    )


def test_low_volatility_shadow_candidate_daily_rows_classifies_three_readonly_labels() -> None:
    import zservices.market_env.validation_report_service as svc

    dates = pd.bdate_range("2025-01-02", periods=6)
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "close": [10.0, 10.1, 10.2, 10.15, 10.3, 10.25],
            "market_environment": ["low_volatility"] * 6,
            "semantic_proxy_environment": [
                "low_volatility",
                "trend_up",
                "neutral",
                "trend_down",
                "low_volatility",
                "high_volatility",
            ],
            "market_env_confidence": [0.80, 0.70, 0.20, 0.75, 0.82, 0.40],
            "market_volatility_state": ["low", "low", "medium", "low", "low", "high"],
            "market_trend_direction": [
                "sideways",
                "upward",
                "sideways",
                "downward",
                "sideways",
                "sideways",
            ],
            "future_5d_return": [0.01, 0.02, -0.01, -0.02, 0.0, -0.03],
            "future_10d_return": [0.01, 0.02, -0.01, -0.02, 0.0, -0.03],
            "future_20d_return": [0.01, 0.02, -0.01, -0.02, 0.0, -0.03],
            "future_5d_max_drawdown": [-0.01] * 6,
            "future_10d_max_drawdown": [-0.02] * 6,
            "future_20d_max_drawdown": [-0.03] * 6,
            "future_5d_volatility": [0.01] * 6,
            "future_10d_volatility": [0.01] * 6,
            "future_20d_volatility": [0.01] * 6,
        }
    )
    report = {
        "low_volatility_rebuild_candidate_spec_review": {
            "candidate_label_version_draft": "market_env_low_volatility_rebuild_candidate_v1_readonly",
            "confidence_calibration_version_draft": "market_env_confidence_calibration_candidate_v1_readonly",
        }
    }

    review = svc._build_low_volatility_shadow_candidate_daily_rows_review(
        frames_by_symbol={"000300.SH": frame},
        report=report,
        config=svc.ValidationConfig(
            trend_short_ma=2,
            trend_mid_ma=3,
            trend_long_ma=4,
            trend_slope_days=2,
            volatility_window=2,
            volatility_rank_window=4,
            volatility_rank_min_periods=2,
        ),
    )

    assert review.get("review_version") == "low_volatility_shadow_candidate_daily_rows_review_v1"
    assert review.get("formal_latest_written") is False
    assert review.get("classification_uses_future_data") is False
    assert review.get("row_count_total") == 6
    distribution = review.get("candidate_label_distribution") or {}
    assert distribution.get("true_low_volatility_readonly_candidate") == 2
    assert distribution.get("low_volatility_trend_context_readonly_candidate") == 2
    assert distribution.get("low_volatility_boundary_uncertain_readonly_candidate") == 2
    first_row = (review.get("rows") or [])[0]
    assert first_row.get("classification_uses_future_data") is False
    assert "future_20d_return_validation_only" in first_row
    assert "formal_latest_history_manifest_written" in (review.get("must_not_read_as") or [])


def test_low_volatility_shadow_candidate_history_validation_summarizes_windows() -> None:
    import zservices.market_env.validation_report_service as svc

    rows = [
        {
            "index_symbol": "000300.SH",
            "trade_date": "2025-01-02",
            "shadow_candidate_label": "true_low_volatility_readonly_candidate",
            "low_confidence": False,
            "market_volatility_state": "low",
            "turn_overlap": False,
            "future_5d_return_validation_only": 0.01,
            "future_20d_return_validation_only": 0.03,
            "future_20d_max_drawdown_validation_only": -0.02,
        },
        {
            "index_symbol": "000300.SH",
            "trade_date": "2025-01-03",
            "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
            "low_confidence": True,
            "market_volatility_state": "medium",
            "turn_overlap": True,
            "future_5d_return_validation_only": -0.01,
            "future_20d_return_validation_only": -0.02,
            "future_20d_max_drawdown_validation_only": -0.06,
        },
        {
            "index_symbol": "000300.SH",
            "trade_date": "2025-01-06",
            "shadow_candidate_label": "low_volatility_trend_context_readonly_candidate",
            "low_confidence": False,
            "market_volatility_state": "low",
            "turn_overlap": False,
            "future_5d_return_validation_only": 0.02,
            "future_20d_return_validation_only": 0.04,
            "future_20d_max_drawdown_validation_only": -0.03,
        },
    ]

    review = svc._build_low_volatility_shadow_candidate_history_validation_review(
        {
            "candidate_label_version": "market_env_low_volatility_rebuild_candidate_v1_readonly",
            "confidence_calibration_version": "market_env_confidence_calibration_candidate_v1_readonly",
            "rows": rows,
        }
    )

    assert (
        review.get("review_version")
        == "low_volatility_shadow_candidate_history_validation_review_v1"
    )
    assert review.get("formal_latest_written") is False
    assert review.get("classification_uses_future_data") is False
    assert review.get("source_row_count_total") == 3
    full_window = (review.get("windows") or [])[0]
    assert full_window.get("window_id") == "full_available_history"
    assert full_window.get("sample_count") == 3
    assert isinstance(full_window.get("candidate_metrics"), list)
    delta = review.get("candidate_label_delta_summary") or {}
    assert delta.get("true_vs_boundary_future_20d_return_mean_delta") == 0.05
    assert delta.get("true_vs_boundary_future_20d_max_drawdown_mean_delta") == 0.039999999999999994
    verdict = review.get("validation_verdict") or {}
    assert verdict.get("ready_for_formal_promotion") is False
    assert "formal_latest_history_manifest_written" in (review.get("must_not_read_as") or [])


def test_low_volatility_shadow_candidate_research_artifact_writes_tmp_only(tmp_path: Path) -> None:
    import zservices.market_env.validation_report_service as svc

    report = {
        "run_id": "demo_run",
        "status": "ok",
        "low_volatility_shadow_candidate_daily_rows_review": {
            "candidate_label_version": "market_env_low_volatility_rebuild_candidate_v1_readonly",
            "confidence_calibration_version": "market_env_confidence_calibration_candidate_v1_readonly",
            "row_count_total": 3,
            "candidate_label_distribution": {
                "true_low_volatility_readonly_candidate": 1,
                "low_volatility_boundary_uncertain_readonly_candidate": 1,
                "low_volatility_trend_context_readonly_candidate": 1,
            },
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only_not_classification",
            "rows": [
                {
                    "index_symbol": "000300.SH",
                    "trade_date": "2025-01-02",
                    "shadow_candidate_label": "true_low_volatility_readonly_candidate",
                    "semantic_proxy_environment": "low_volatility",
                    "taxonomy_class": "true_low_volatility_low_amplitude",
                    "market_env_confidence": 0.8,
                    "market_volatility_state": "low",
                    "market_trend_direction": "sideways",
                    "turn_overlap": False,
                    "reason_codes": ["true_low_volatility_rule"],
                    "future_20d_return_validation_only": 0.03,
                    "future_20d_max_drawdown_validation_only": -0.02,
                },
                {
                    "index_symbol": "000905.SH",
                    "trade_date": "2025-01-04",
                    "shadow_candidate_label": "true_low_volatility_readonly_candidate",
                    "semantic_proxy_environment": "low_volatility",
                    "taxonomy_class": "true_low_volatility_low_amplitude",
                    "market_env_confidence": 0.7,
                    "market_volatility_state": "low",
                    "market_trend_direction": "sideways",
                    "turn_overlap": False,
                    "low_confidence": False,
                    "reason_codes": ["true_low_volatility_rule"],
                    "future_20d_return_validation_only": -0.01,
                    "future_20d_max_drawdown_validation_only": -0.04,
                },
                {
                    "index_symbol": "000300.SH",
                    "trade_date": "2025-01-03",
                    "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
                    "semantic_proxy_environment": "neutral",
                    "taxonomy_class": "neutral_chop_boundary",
                    "market_env_confidence": 0.2,
                    "market_volatility_state": "medium",
                    "market_trend_direction": "sideways",
                    "turn_overlap": True,
                    "low_confidence": True,
                    "reason_codes": ["low_confidence", "medium_volatility"],
                    "future_20d_return_validation_only": -0.02,
                    "future_20d_max_drawdown_validation_only": -0.06,
                },
                {
                    "index_symbol": "000905.SH",
                    "trade_date": "2025-01-05",
                    "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
                    "semantic_proxy_environment": "neutral",
                    "taxonomy_class": "neutral_chop_boundary",
                    "market_env_confidence": 0.3,
                    "market_volatility_state": "medium",
                    "market_trend_direction": "sideways",
                    "turn_overlap": False,
                    "low_confidence": True,
                    "reason_codes": ["semantic_mismatch", "medium_volatility"],
                    "future_20d_return_validation_only": 0.06,
                    "future_20d_max_drawdown_validation_only": -0.03,
                },
            ],
        },
        "low_volatility_shadow_candidate_history_validation_review": {
            "status": "candidate_separation_observed_readonly",
            "candidate_label_delta_summary": {
                "true_vs_boundary_future_20d_return_mean_delta": 0.05,
            },
            "validation_verdict": {
                "ready_for_formal_promotion": False,
                "ready_for_next_shadow_artifact_review": True,
                "support_conditions": [
                    {
                        "condition_id": "boundary_uncertain_has_at_least_true_low_turn_overlap",
                        "current_status": "fail",
                    }
                ],
            },
            "windows": [],
            "calendar_year_rows": [
                {
                    "window_id": "2025",
                    "sample_count": 2,
                    "candidate_metrics": [
                        {
                            "shadow_candidate_label": "true_low_volatility_readonly_candidate",
                            "sample_count": 1,
                            "future_20d_return_mean": -0.01,
                            "future_20d_max_drawdown_mean": -0.04,
                        },
                        {
                            "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
                            "sample_count": 1,
                            "future_20d_return_mean": 0.02,
                            "future_20d_max_drawdown_mean": -0.03,
                        },
                    ],
                }
            ],
            "turn_window_rows": [],
        },
    }

    payload = svc.write_low_volatility_shadow_candidate_research_artifact(
        report,
        output_root=tmp_path,
    )

    last_path = tmp_path / "market_env_low_volatility_shadow_candidate_research_last.json"
    history_dir = tmp_path / "market_env_low_volatility_shadow_candidate_research_history"
    assert last_path.exists()
    assert any(history_dir.glob("*_low_vol_shadow_research.json"))
    assert payload.get("research_version") == "market_env_low_volatility_shadow_candidate_research_v1"
    assert payload.get("formal_latest_written") is False
    assert payload.get("formal_consumers") == []
    assert (payload.get("summary") or {}).get("ready_for_formal_promotion") is False
    assert isinstance(payload.get("representative_rows"), list)
    annual_case = payload.get("annual_stability_and_representative_case_review") or {}
    assert annual_case.get("review_version") == "low_volatility_shadow_annual_case_review_v1"
    assert isinstance(annual_case.get("annual_failure_scenarios"), list)
    assert annual_case.get("annual_failure_scenarios")
    assert isinstance(annual_case.get("representative_case_review"), list)
    assert isinstance(annual_case.get("failed_support_conditions"), list)
    assert "formal_latest_history_manifest_written" in (annual_case.get("must_not_read_as") or [])
    rootcause = payload.get("annual_failure_rootcause_review") or {}
    assert (
        rootcause.get("review_version")
        == "low_volatility_shadow_annual_failure_rootcause_v1"
    )
    assert "2025" in (rootcause.get("target_periods") or [])
    assert isinstance(rootcause.get("rootcause_by_period"), list)
    assert rootcause.get("rootcause_counts")
    assert "boundary_uncertain_return_better_than_true_low" in (
        rootcause.get("rootcause_counts") or {}
    )
    assert isinstance(rootcause.get("recommended_rule_adjustment_candidates"), list)
    assert "formal_latest_history_manifest_written" in (rootcause.get("must_not_read_as") or [])
    repair_context = payload.get("boundary_uncertain_repair_context_review") or {}
    assert (
        repair_context.get("review_version")
        == "low_volatility_boundary_uncertain_repair_context_review_v1"
    )
    assert repair_context.get("apply_path") == "readonly_or_zero_behavior"
    assert repair_context.get("facts_only") is True
    assert repair_context.get("diagnostic_only") is True
    rule = repair_context.get("repair_context_rule") or {}
    assert rule.get("classification_uses_future_data") is False
    repair_summary = repair_context.get("repair_context_summary") or {}
    non_repair_summary = repair_context.get("non_repair_boundary_summary") or {}
    assert repair_summary.get("sample_count") == 1
    assert non_repair_summary.get("sample_count") == 1
    assert isinstance(repair_context.get("by_period"), list)
    validation_read = repair_context.get("validation_read") or {}
    assert validation_read.get("ready_for_formal_promotion") is False
    assert isinstance(validation_read.get("support_conditions"), list)
    assert "formal_latest_history_manifest_written" in (
        repair_context.get("must_not_read_as") or []
    )
    assert "formal_latest_history_manifest_written" in (payload.get("must_not_read_as") or [])


def test_semantic_mismatch_fact_profile_classifies_low_volatility_neutral_boundary() -> None:
    import zservices.market_env.validation_report_service as svc

    frame = pd.DataFrame(
        {
            "market_trend_strength": [0.01, 0.02, 0.03, 0.04],
            "market_env_confidence": [0.20, 0.50, 0.25, 0.60],
            "market_volatility_state": ["medium", "medium", "low", "low"],
            "drawdown_from_60d_high": [-0.02, -0.025, -0.02, -0.01],
            "rally_from_60d_low": [0.08, 0.06, 0.03, 0.02],
            "rsi_5d_change": [9.0, 3.0, 10.0, 2.0],
        }
    )
    labels = pd.Series(["low_volatility"] * 4)
    proxy = pd.Series(["neutral"] * 4)
    low_confidence = pd.Series([True, False, True, False])
    guard_mask = pd.Series([False, True, False, False])

    profile = svc._build_semantic_mismatch_fact_profile(
        frame=frame,
        labels=labels,
        proxy=proxy,
        low_confidence=low_confidence,
        guard_mask=guard_mask,
    )

    pair = (profile.get("pairs") or [])[0]
    classification = pair.get("neutral_boundary_fact_classification") or {}
    counts = classification.get("classification_counts") or {}
    detail = classification.get("low_confidence_detail") or {}
    detail_counts = detail.get("breakdown_counts") or {}
    medium_detail = classification.get("medium_volatility_detail") or {}
    medium_detail_counts = medium_detail.get("breakdown_counts") or {}
    high_position_detail = medium_detail.get("high_position_medium_neutral_detail") or {}
    high_position_counts = high_position_detail.get("breakdown_counts") or {}
    high_position_expressions = high_position_detail.get("candidate_expression_counts") or {}
    low_confidence_high_position_detail = (
        high_position_detail.get("low_confidence_high_position_detail") or {}
    )
    low_confidence_high_position_counts = (
        low_confidence_high_position_detail.get("breakdown_counts") or {}
    )
    low_confidence_high_position_reads = (
        low_confidence_high_position_detail.get("candidate_read_counts") or {}
    )

    assert pair.get("predicted") == "low_volatility"
    assert pair.get("proxy") == "neutral"
    assert classification.get("apply_path") == "readonly_or_zero_behavior"
    assert classification.get("facts_only") is True
    assert classification.get("classification_mode") == "multi_label_not_exclusive"
    assert counts.get("medium_volatility_neutral_boundary") == 2
    assert counts.get("low_confidence_neutral_boundary") == 2
    assert counts.get("turn_context_neutral_boundary") == 1
    assert counts.get("calm_neutral_low_volatility_like") == 1
    assert detail.get("apply_path") == "readonly_or_zero_behavior"
    assert detail.get("facts_only") is True
    assert detail.get("low_confidence_count") == 2
    assert detail_counts.get("low_confidence_with_medium_volatility") == 1
    assert detail_counts.get("low_confidence_with_low_volatility_state") == 1
    assert detail_counts.get("low_confidence_with_turn_context") == 0
    assert detail_counts.get("isolated_low_confidence_without_medium_turn_or_short_run") == 1
    assert "team_gate_or_position_sizing_signal" in (detail.get("must_not_read_as") or [])
    assert medium_detail.get("apply_path") == "readonly_or_zero_behavior"
    assert medium_detail.get("facts_only") is True
    assert medium_detail.get("medium_volatility_count") == 2
    assert medium_detail_counts.get("medium_volatility_with_low_confidence") == 1
    assert medium_detail_counts.get("medium_volatility_with_turn_context") == 1
    assert medium_detail_counts.get("medium_volatility_with_rsi_move") == 1
    assert medium_detail_counts.get("isolated_medium_volatility_neutral") == 0
    assert high_position_detail.get("apply_path") == "readonly_or_zero_behavior"
    assert high_position_detail.get("facts_only") is True
    assert high_position_detail.get("high_position_medium_count") == 2
    assert high_position_counts.get("high_position_medium_with_low_confidence") == 1
    assert high_position_counts.get("high_position_medium_with_turn_context") == 1
    assert high_position_counts.get("high_position_medium_with_rsi_move") == 1
    assert high_position_expressions.get("low_confidence_high_position_boundary") == 1
    assert high_position_expressions.get("high_position_turn_risk_neutral") == 1
    assert high_position_expressions.get("high_position_rsi_move_neutral_boundary") == 1
    assert low_confidence_high_position_detail.get("apply_path") == "readonly_or_zero_behavior"
    assert low_confidence_high_position_detail.get("facts_only") is True
    assert low_confidence_high_position_detail.get("low_confidence_high_position_count") == 1
    assert low_confidence_high_position_counts.get("low_confidence_high_position_with_rsi_move") == 1
    assert (
        low_confidence_high_position_counts.get(
            "low_confidence_high_position_transition_risk_like"
        )
        == 1
    )
    assert (
        low_confidence_high_position_counts.get(
            "low_confidence_high_position_consolidation_like"
        )
        == 0
    )
    assert (
        low_confidence_high_position_reads.get(
            "low_confidence_high_position_transition_risk_neutral"
        )
        == 1
    )
    assert "rl_observation_change" in (
        low_confidence_high_position_detail.get("must_not_read_as") or []
    )
    assert "trading_decision_change" in (high_position_detail.get("must_not_read_as") or [])
    assert "formal_label_mapping_change" in (medium_detail.get("must_not_read_as") or [])
    assert "formal_label_mapping_change" in (classification.get("must_not_read_as") or [])


def test_confidence_traceability_review_recognizes_daily_facts_provenance_columns() -> None:
    import zservices.market_env.validation_report_service as svc

    frame = pd.DataFrame(
        {
            "market_env_confidence": [0.3, 0.8],
            "market_env_prediction_source": ["model_predict_proba", "fallback_prediction"],
            "market_env_probability_distribution_json": [
                '{"neutral": 0.3, "trend_up": 0.7}',
                '{"neutral": 1.0}',
            ],
        }
    )

    review = svc._build_confidence_traceability_review(frame)

    assert review.get("status") == "complete"
    assert review.get("present_source_columns") == ["market_env_prediction_source"]
    assert review.get("present_probability_columns") == [
        "market_env_probability_distribution_json"
    ]
    assert review.get("missing_trace_columns") == []
    assert review.get("probability_distribution_available_rate") == 1.0
    assert "rl_observation_change" in (review.get("must_not_read_as") or [])


def test_probability_distribution_shape_review_flags_flat_model_probabilities() -> None:
    import zservices.market_env.validation_report_service as svc

    frame = pd.DataFrame(
        {
            "market_env_confidence": [0.31, 0.32, 0.33, 0.34, 0.0],
            "market_env_prediction_source": [
                "model_predict_proba",
                "model_predict_proba",
                "model_predict_proba",
                "model_predict_proba",
                "fallback_error_default",
            ],
            "market_env_probability_distribution_json": [
                '{"neutral": 0.34, "trend_up": 0.33, "low_volatility": 0.33}',
                '{"neutral": 0.35, "trend_up": 0.33, "low_volatility": 0.32}',
                '{"neutral": 0.34, "trend_down": 0.33, "low_volatility": 0.33}',
                '{"neutral": 0.36, "trend_up": 0.32, "low_volatility": 0.32}',
                "{}",
            ],
            "market_environment": [
                "low_volatility",
                "low_volatility",
                "neutral",
                "low_volatility",
                "unknown",
            ],
            "semantic_proxy_environment": [
                "neutral",
                "neutral",
                "neutral",
                "trend_up",
                "unknown",
            ],
        }
    )

    review = svc._build_probability_distribution_shape_review(
        frame,
        config=svc.ValidationConfig(),
    )

    assert review.get("status") == "complete"
    assert review.get("parsed_probability_count") == 4
    assert review.get("compression_driver") == "model_probability_flat_or_ambiguous"
    assert abs(float(review.get("empty_probability_distribution_rate") or 0.0) - 0.2) < 1e-9
    overall = review.get("overall_shape") or {}
    assert overall.get("flat_distribution_rate") == 1.0
    assert float(overall.get("normalized_entropy_mean") or 0.0) > 0.99
    boundary = review.get("flat_probability_label_boundary_review") or {}
    assert boundary.get("status") == "candidate_observing"
    assert boundary.get("sample_count") == 4
    assert boundary.get("semantic_mismatch_rate") == 0.75
    label_pairs = boundary.get("top_probability_label_pairs") or []
    assert label_pairs[0].get("top_label") == "neutral"
    assert label_pairs[0].get("second_label") == "trend_up"
    semantic_pairs = boundary.get("market_env_semantic_proxy_pairs") or []
    assert semantic_pairs[0].get("market_environment") == "low_volatility"
    assert semantic_pairs[0].get("semantic_proxy_environment") == "neutral"
    assert "formal_label_mapping_change" in (review.get("must_not_read_as") or [])


def test_low_volatility_trend_down_neutral_boundary_review_profiles_flat_pairs() -> None:
    import zservices.market_env.validation_report_service as svc

    frame = pd.DataFrame(
        {
            "market_environment": ["low_volatility", "trend_down", "neutral"],
            "semantic_proxy_environment": ["neutral", "high_volatility", "neutral"],
            "market_env_confidence": [0.31, 0.32, 0.80],
            "market_env_prediction_source": [
                "model_predict_proba",
                "model_predict_proba",
                "model_predict_proba",
            ],
            "market_env_probability_distribution_json": [
                '{"low_volatility": 0.34, "trend_down": 0.33, "neutral": 0.33}',
                '{"trend_down": 0.35, "low_volatility": 0.34, "neutral": 0.31}',
                '{"trend_up": 0.7, "neutral": 0.2, "low_volatility": 0.1}',
            ],
            "market_volatility_state": ["medium", "high", "low"],
            "market_trend_direction": ["sideways", "downward", "sideways"],
            "drawdown_from_60d_high": [-0.08, -0.18, -0.02],
            "rally_from_60d_low": [0.04, 0.01, 0.08],
            "rsi_5d_change": [-3.0, -5.0, 1.0],
        }
    )

    review = svc._build_low_volatility_trend_down_neutral_boundary_review(
        frames_by_symbol={"000300.SH": frame},
        report={"source_traceability_gap_review": {"status": "complete"}},
        config=svc.ValidationConfig(),
    )

    assert review.get("status") == "candidate_observing"
    assert review.get("source_traceability_status") == "complete"
    overall = review.get("overall_profile") or {}
    assert overall.get("sample_count") == 2
    assert overall.get("low_confidence_rate") == 1.0
    assert "model_predict_proba" in (overall.get("prediction_source_distribution") or {})
    family_rows = review.get("boundary_rows") or []
    family_ids = {str(row.get("boundary_family") or "") for row in family_rows}
    assert "low_volatility_vs_trend_down" in family_ids
    fallback_read = review.get("fallback_policy_read") or {}
    assert "fallback" in str(fallback_read.get("business_position") or "")
    assert "rl_observation_change" in (review.get("must_not_read_as") or [])


def test_low_volatility_boundary_feature_expression_review_compares_boundary_families() -> None:
    import zservices.market_env.validation_report_service as svc

    report = {
        "low_volatility_trend_down_neutral_boundary_review": {
            "review_version": "low_volatility_trend_down_neutral_boundary_review_v1",
            "status": "candidate_observing",
            "source_traceability_status": "complete",
            "boundary_rows": [
                {
                    "boundary_family": "low_volatility_vs_trend_down",
                    "profile": {
                        "sample_count": 10,
                        "drawdown_from_60d_high_mean": -0.08,
                        "rally_from_60d_low_mean": 0.02,
                        "rsi_5d_change_mean": -1.2,
                        "market_trend_strength_mean": 0.36,
                        "volatility_percentile_mean": 0.47,
                        "volatility_ratio_mean": 0.88,
                        "top2_margin_mean": 0.04,
                    },
                },
                {
                    "boundary_family": "low_volatility_vs_neutral",
                    "profile": {
                        "sample_count": 8,
                        "drawdown_from_60d_high_mean": -0.02,
                        "rally_from_60d_low_mean": 0.11,
                        "rsi_5d_change_mean": 0.3,
                        "market_trend_strength_mean": 0.39,
                        "volatility_percentile_mean": 0.40,
                        "volatility_ratio_mean": 0.91,
                        "top2_margin_mean": 0.05,
                    },
                },
            ],
        }
    }

    review = svc._build_low_volatility_boundary_feature_expression_review(report)

    assert review.get("status") == "candidate_observing"
    assert review.get("source_traceability_status") == "complete"
    assert review.get("recommended_expression_focus") in {"location_axis", "trend_axis"}
    rows = review.get("feature_separation_rows") or []
    names = {str(row.get("feature_name") or "") for row in rows}
    assert "drawdown_from_60d_high_mean" in names
    assert "rally_from_60d_low_mean" in names
    assert "new_training_feature_contract" in (review.get("must_not_read_as") or [])


def test_low_volatility_trend_label_boundary_repair_plan_review_builds_readonly_plan() -> None:
    import zservices.market_env.validation_report_service as svc

    report = {
        "low_volatility_trend_down_neutral_boundary_review": {
            "review_version": "low_volatility_trend_down_neutral_boundary_review_v1",
            "status": "candidate_observing",
            "boundary_rows": [
                {
                    "boundary_family": "low_volatility_vs_trend_down",
                    "profile": {
                        "sample_count": 12,
                        "market_trend_direction_distribution": {"downward": 10, "sideways": 2},
                        "rsi_5d_change_mean": -1.4,
                        "drawdown_from_60d_high_mean": -0.07,
                        "semantic_mismatch_rate": 0.8,
                        "low_confidence_rate": 0.9,
                    },
                },
                {
                    "boundary_family": "low_volatility_vs_neutral",
                    "profile": {
                        "sample_count": 8,
                        "market_trend_direction_distribution": {"upward": 7, "sideways": 1},
                        "rally_from_60d_low_mean": 0.11,
                        "drawdown_from_60d_high_mean": -0.02,
                        "semantic_mismatch_rate": 0.75,
                        "low_confidence_rate": 0.88,
                    },
                },
            ],
        },
        "low_volatility_boundary_feature_expression_review": {
            "review_version": "low_volatility_boundary_feature_expression_review_v1",
            "status": "candidate_observing",
            "recommended_expression_focus": "trend_axis",
        },
    }

    review = svc._build_low_volatility_trend_label_boundary_repair_plan_review(report)

    assert review.get("status") == "candidate_plan_ready"
    assert review.get("recommended_boundary_action") == "prioritize_downtrend_low_volatility_boundary"
    rows = review.get("repair_candidate_rows") or []
    candidate_ids = {str(row.get("candidate_id") or "") for row in rows}
    assert "downtrend_low_volatility_boundary_readonly" in candidate_ids
    assert "rebound_or_calm_neutral_low_volatility_boundary_readonly" in candidate_ids
    fallback = review.get("fallback_policy") or {}
    assert fallback.get("can_remove_as_normal_judgment") is True
    assert fallback.get("runtime_change_in_this_review") is False
    assert "new_training_label_contract" in (review.get("must_not_read_as") or [])


def test_low_volatility_downtrend_boundary_shadow_replay_summarizes_candidate_risk() -> None:
    import zservices.market_env.validation_report_service as svc

    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
            ),
            "market_environment": [
                "low_volatility",
                "low_volatility",
                "low_volatility",
                "neutral",
            ],
            "semantic_proxy_environment": ["trend_down", "trend_down", "neutral", "neutral"],
            "market_env_confidence": [0.31, 0.32, 0.34, 0.35],
            "market_env_prediction_source": ["model_predict_proba"] * 4,
            "market_env_probability_distribution_json": [
                '{"low_volatility": 0.34, "trend_down": 0.33, "neutral": 0.33}',
                '{"trend_down": 0.35, "low_volatility": 0.34, "neutral": 0.31}',
                '{"low_volatility": 0.34, "neutral": 0.33, "trend_down": 0.33}',
                '{"neutral": 0.35, "low_volatility": 0.34, "trend_down": 0.31}',
            ],
            "market_volatility_state": ["medium", "medium", "low", "low"],
            "market_trend_direction": ["downward", "downward", "upward", "upward"],
            "future_20d_return": [-0.05, -0.03, 0.02, 0.04],
            "future_20d_max_drawdown": [-0.08, -0.07, -0.03, -0.02],
        }
    )
    report = {
        "low_volatility_trend_label_boundary_repair_plan_review": {
            "review_version": "low_volatility_trend_label_boundary_repair_plan_review_v1",
            "status": "candidate_plan_ready",
            "recommended_boundary_action": "prioritize_downtrend_low_volatility_boundary",
        }
    }

    review = svc._build_low_volatility_downtrend_boundary_shadow_replay_review(
        frames_by_symbol={"000300.SH": frame},
        report=report,
        config=svc.ValidationConfig(),
    )

    assert review.get("status") == "shadow_replay_ready"
    assert review.get("row_count_total") == 4
    metrics = {
        str(row.get("shadow_candidate_id") or ""): row
        for row in (review.get("candidate_metrics") or [])
    }
    assert metrics["downtrend_low_volatility_boundary_readonly"].get("sample_count") == 2
    assert (
        metrics["rebound_or_calm_neutral_low_volatility_boundary_readonly"].get(
            "sample_count"
        )
        == 2
    )
    delta = review.get("delta_summary") or {}
    assert abs(float(delta.get("downtrend_minus_neutral_future_20d_return_mean_delta")) + 0.07) < 1e-9
    assert abs(float(delta.get("downtrend_minus_neutral_future_20d_max_drawdown_mean_delta")) + 0.05) < 1e-9
    assert review.get("classification_uses_future_data") is False
    assert "team_gate_or_position_sizing_signal" in (review.get("must_not_read_as") or [])


def test_location_axis_standalone_validation_summarizes_position_buckets() -> None:
    import zservices.market_env.validation_report_service as svc

    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                [
                    "2025-01-02",
                    "2025-01-03",
                    "2025-01-06",
                    "2025-01-07",
                    "2025-01-08",
                ]
            ),
            "drawdown_from_60d_high": [-0.01, -0.10, -0.05, -0.04, -0.06],
            "rally_from_60d_low": [0.12, 0.05, 0.10, 0.01, 0.05],
            "future_20d_return": [-0.03, 0.04, 0.05, -0.02, 0.01],
            "future_20d_max_drawdown": [-0.07, -0.03, -0.02, -0.06, -0.04],
            "market_environment": [
                "trend_up",
                "trend_down",
                "neutral",
                "low_volatility",
                "neutral",
            ],
            "market_trend_direction": ["upward", "downward", "upward", "sideways", "sideways"],
            "market_volatility_state": ["medium", "high", "low", "low", "medium"],
        }
    )

    review = svc._build_location_axis_standalone_validation_review(
        frames_by_symbol={"000300.SH": frame}
    )

    assert review.get("review_version") == "location_axis_standalone_validation_review_v1"
    assert review.get("status") == "candidate_observing"
    assert review.get("future_fields_usage") == "validation_only"
    assert review.get("classification_uses_future_data") is False
    rows = {str(row.get("bucket_id") or ""): row for row in review.get("bucket_rows") or []}
    assert rows["near_high"].get("sample_count") == 1
    assert rows["deep_drawdown"].get("sample_count") == 1
    assert rows["strong_rebound"].get("sample_count") == 1
    assert rows["near_low"].get("sample_count") == 1
    assert rows["middle_position"].get("sample_count") == 1
    assert rows["near_high"].get("future_20d_negative_return_validation_only_rate") == 1.0
    assert rows["strong_rebound"].get("future_20d_return_validation_only_mean") == 0.05
    stability = review.get("stability_read") or {}
    assert stability.get("stable_enough_for_rl_observation") is False
    assert stability.get("target_bucket_id") == "deep_drawdown"
    assert len(stability.get("cross_index_rows") or []) == 1
    assert len(stability.get("calendar_year_rows") or []) == 1
    assert "cross_index_stability_not_proven" in (stability.get("blocker_reasons") or [])
    assert "rl_observation_change" in (review.get("must_not_read_as") or [])


def test_location_axis_stability_read_requires_cross_index_and_year_support() -> None:
    import zservices.market_env.validation_report_service as svc

    def _frame(symbol: str, *, year: int, target_return: float) -> pd.DataFrame:
        rows: list[dict[str, object]] = []
        dates = pd.bdate_range(f"{year}-01-02", periods=50)
        for idx, day in enumerate(dates):
            is_target = idx < 25
            rows.append(
                {
                    "trade_date": day,
                    "drawdown_from_60d_high": -0.10 if is_target else -0.02,
                    "rally_from_60d_low": 0.05 if is_target else 0.10,
                    "future_20d_return": target_return if is_target else 0.01,
                    "future_20d_max_drawdown": -0.06 if is_target else -0.04,
                    "market_environment": "trend_down" if is_target else "trend_up",
                    "market_trend_direction": "downward" if is_target else "upward",
                    "market_volatility_state": "medium",
                    "index_symbol": symbol,
                }
            )
        return pd.DataFrame(rows)

    frame_a = _frame("000300.SH", year=2024, target_return=0.05)
    frame_b = _frame("000905.SH", year=2025, target_return=-0.02)
    review = svc._build_location_axis_standalone_validation_review(
        frames_by_symbol={"000300.SH": frame_a, "000905.SH": frame_b}
    )

    stability = review.get("stability_read") or {}
    assert stability.get("supported_index_count") == 2
    assert stability.get("supported_year_count") == 2
    assert stability.get("deep_drawdown_positive_delta_index_count") == 1
    assert stability.get("deep_drawdown_positive_delta_year_count") == 1
    assert stability.get("stable_across_index") is False
    assert stability.get("stable_across_year") is False
    assert "calendar_year_stability_not_proven" in (stability.get("blocker_reasons") or [])
    assert review.get("ready_for_formal_promotion") is False
    assert "team_gate_or_position_sizing_signal" in (review.get("must_not_read_as") or [])


def test_location_axis_rl_observation_contract_precheck_stays_readonly() -> None:
    import zservices.market_env.validation_report_service as svc

    report = {
        "location_axis_standalone_validation_review": {
            "review_version": "location_axis_standalone_validation_review_v1",
            "status": "candidate_observing",
            "sample_count_total": 3346,
            "stability_read": {
                "stable_across_index": True,
                "stable_across_year": True,
                "blocker_reasons": [],
            },
        },
        "market_env_axis_accuracy_priority_review": {
            "review_version": "market_env_axis_accuracy_priority_review_v1",
            "axis_rows": [
                {
                    "axis_id": "location_axis",
                    "rl_candidate_readiness": "research_only_needs_rl_ablation_or_contract",
                }
            ],
        },
        "axis_observation_candidate_spec_review": {
            "review_version": "axis_observation_candidate_spec_review_v1",
            "candidate_axis_rows": [
                {
                    "axis_id": "location_axis",
                    "observation_candidate_status": "blocked_research_only",
                }
            ],
        },
    }

    review = svc._build_location_axis_rl_observation_contract_precheck_review(report)

    assert (
        review.get("review_version")
        == "location_axis_rl_observation_contract_precheck_review_v1"
    )
    assert review.get("status") == "precheck_ready_but_blocked_research_only"
    assert review.get("formal_consumers") == []
    assert review.get("ready_for_formal_promotion") is False
    readiness = review.get("rl_readiness") or {}
    assert readiness.get("ready_for_rl_observation") is False
    assert "offline_rl_ablation_missing" in (review.get("promotion_blockers") or [])
    assert "observation_contract_not_defined" in (review.get("promotion_blockers") or [])
    fields = {
        str(row.get("field_name") or "")
        for row in review.get("candidate_observation_fields") or []
    }
    assert {
        "drawdown_from_60d_high",
        "rally_from_60d_low",
        "location_axis_bucket_onehot_or_ordinal_draft",
        "deep_drawdown_flag",
    }.issubset(fields)
    assert "future_20d_return" not in fields
    assert "future_20d_max_drawdown" not in fields
    field_policy = review.get("field_policy") or {}
    assert field_policy.get("classification_uses_future_data") is False
    assert field_policy.get("future_fields_must_not_enter_observation") is True
    assert "future_20d_return" in (field_policy.get("validation_only_fields") or [])
    contract = review.get("proposed_contract_draft") or {}
    assert contract.get("observation_space_shape_delta") == "not_applied"
    assert contract.get("latest_history_manifest_delta") == "not_applied"
    assert "rl_observation_space_change" in (review.get("must_not_read_as") or [])
    assert "team_gate_or_position_sizing_signal" in (review.get("must_not_read_as") or [])


def test_low_volatility_downtrend_annual_reversal_rootcause_review_flags_instability() -> None:
    import zservices.market_env.validation_report_service as svc

    report = {
        "low_volatility_downtrend_boundary_shadow_replay_review": {
            "review_version": "low_volatility_downtrend_boundary_shadow_replay_review_v1",
            "status": "shadow_replay_ready",
            "calendar_year_rows": [
                {
                    "window_id": "2024",
                    "window_type": "calendar_year",
                    "candidate_metrics": [
                        {
                            "shadow_candidate_id": "downtrend_low_volatility_boundary_readonly",
                            "sample_count": 80,
                            "future_20d_return_mean": 0.03,
                            "future_20d_return_median": -0.01,
                            "future_20d_negative_return_rate": 0.60,
                            "future_20d_max_drawdown_mean": -0.08,
                        },
                        {
                            "shadow_candidate_id": "rebound_or_calm_neutral_low_volatility_boundary_readonly",
                            "sample_count": 60,
                            "future_20d_return_mean": -0.01,
                            "future_20d_return_median": -0.01,
                            "future_20d_negative_return_rate": 0.50,
                            "future_20d_max_drawdown_mean": -0.04,
                        },
                    ],
                }
            ],
            "recent_window_rows": [
                {
                    "window_id": "latest_120_boundary_rows",
                    "window_type": "row_count_window",
                    "candidate_metrics": [
                        {
                            "shadow_candidate_id": "downtrend_low_volatility_boundary_readonly",
                            "sample_count": 11,
                            "future_20d_return_mean": 0.05,
                            "future_20d_return_median": 0.04,
                            "future_20d_negative_return_rate": 0.09,
                            "future_20d_max_drawdown_mean": -0.03,
                        },
                        {
                            "shadow_candidate_id": "rebound_or_calm_neutral_low_volatility_boundary_readonly",
                            "sample_count": 109,
                            "future_20d_return_mean": 0.02,
                            "future_20d_return_median": 0.02,
                            "future_20d_negative_return_rate": 0.30,
                            "future_20d_max_drawdown_mean": -0.04,
                        },
                    ],
                }
            ],
        }
    }

    review = svc._build_low_volatility_downtrend_annual_reversal_rootcause_review(report)

    assert review.get("status") == "annual_reversal_rootcause_observed"
    counts = review.get("rootcause_counts") or {}
    assert counts.get("downtrend_mean_return_not_worse") == 2
    assert counts.get("positive_mean_negative_median_extreme_tail") == 1
    assert counts.get("downtrend_sample_too_sparse") == 1
    stability = review.get("stability_read") or {}
    assert stability.get("stable_for_formal_label") is False
    assert "new_training_label_contract" in (review.get("must_not_read_as") or [])


def test_generate_market_env_validation_report_handles_single_index_mode(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000001.SH", tmp_path, turn_offset=1.0)
    facts_001 = _build_facts_csv("000001.SH", tmp_path, variant="base")
    _write_pointer(tmp_path, {"000001.SH": facts_001})

    out = svc.generate_market_env_validation_report(index_symbols=["000001.SH"], write=False)

    assert out.get("status") == "ok"
    divergence = out.get("multi_index_divergence") or {}
    assert divergence.get("status") == "not_enough_indices"
    report = (out.get("by_index_symbol") or {}).get("000001.SH") or {}
    assert report.get("status") == "ok"
    assert (report.get("semantic_proxy") or {}).get("agreement_rate") is not None


def test_generate_market_env_validation_report_reads_custom_pointer_path(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000001.SH", tmp_path, turn_offset=1.0)
    facts_001 = _build_facts_csv("000001.SH", tmp_path, variant="base")
    _write_pointer(tmp_path, {"000001.SH": facts_001}, feature_profile="index_core_v4", feature_count=19)
    default_pointer = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    custom_pointer = tmp_path / "runtime_data" / "test" / "market_env_daily_facts_last__v5.json"
    custom_pointer.parent.mkdir(parents=True, exist_ok=True)
    custom_pointer.write_text(default_pointer.read_text(encoding="utf-8"), encoding="utf-8")
    default_pointer.write_text(json.dumps({"status": "ready", "files_by_index_symbol": {}}, ensure_ascii=False), encoding="utf-8")

    out = svc.generate_market_env_validation_report(
        index_symbols=["000001.SH"],
        write=False,
        pointer_path=custom_pointer,
    )

    assert out.get("status") == "ok"
    inputs = out.get("inputs") or {}
    assert inputs.get("daily_facts_pointer_path") == str(custom_pointer).replace("\\", "/")
    feature_contract = inputs.get("feature_contract") or {}
    assert feature_contract.get("feature_profile") == "index_core_v4"


def test_generate_market_env_validation_report_exposes_harmful_low_confidence_rate(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000300.SH", tmp_path, turn_offset=0.0)
    facts_300 = _build_facts_csv("000300.SH", tmp_path, variant="low_conf_mixed")
    _write_pointer(tmp_path, {"000300.SH": facts_300})

    out = svc.generate_market_env_validation_report(index_symbols=["000300.SH"], write=False)

    report_300 = (out.get("by_index_symbol") or {}).get("000300.SH") or {}
    low_conf = report_300.get("low_confidence") or {}
    summary = out.get("summary") or {}
    confidence_calibration = report_300.get("confidence_calibration") or {}

    assert low_conf.get("rate") is not None
    assert low_conf.get("harmful_rate") is not None
    assert low_conf.get("harmful_share_within_low_confidence") is not None
    assert low_conf.get("turn_overlap_rate") is not None
    assert confidence_calibration.get("ece_proxy") is not None
    assert confidence_calibration.get("calibrated_low_confidence_rate") is not None
    assert float(low_conf.get("harmful_rate") or 0.0) <= float(low_conf.get("rate") or 0.0)
    assert float(summary.get("low_confidence_harmful_rate_mean") or 0.0) <= float(
        summary.get("low_confidence_rate_mean") or 0.0
    )
    assert float(summary.get("confidence_ece_proxy_mean") or 0.0) >= 0.0


def test_generate_market_env_validation_report_avoids_stale_v4_feature_advice(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000300.SH", tmp_path, turn_offset=0.0)
    facts_300 = _build_facts_csv("000300.SH", tmp_path, variant="base")
    _write_pointer(
        tmp_path,
        {"000300.SH": facts_300},
        feature_profile="index_core_v4",
        feature_count=19,
    )

    out = svc.generate_market_env_validation_report(
        index_symbols=["000300.SH"],
        write=False,
        config=svc.ValidationConfig(
            recommendation_semantic_agreement_floor=1.0,
            recommendation_turn_capture_floor=1.0,
        ),
    )

    recommendations = out.get("recommendations") or []
    assert recommendations
    joined_reasons = " ".join(str(item.get("reason") or "") for item in recommendations)
    assert "环境持续天数 / 最近切换距离 / RSI 5 日变化" not in joined_reasons
    assert "标签映射" in joined_reasons or "低置信度口径" in joined_reasons


def test_load_index_daily_frame_drops_invalid_ohlcv_rows(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    out_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": ["2025-01-01", "2025-01-02", "2025-01-03"],
            "open": [np.nan, 100.0, 101.0],
            "high": [np.nan, 101.0, 102.0],
            "low": [np.nan, 99.0, 100.0],
            "close": [10.0, 100.5, 101.5],
            "volume": [np.nan, 1_000_000, 1_100_000],
        }
    ).to_csv(out_dir / "000300.SH_daily.csv", index=False, encoding="utf-8")

    frame = svc._load_index_daily_frame("000300.SH")

    assert frame["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2025-01-02", "2025-01-03"]
    assert np.isfinite(frame[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float)).all()
