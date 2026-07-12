"""
文件路径：tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py
文件名：test_validation_report_service_summary_tail_tests.py
文件职责：承接 market env validation report 的总成摘要与只读边界长测试，缩小主测试文件体积。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.zservices.market_env import validation_report_service_extracted_tests as extracted_tests
from tests.unit.zservices.market_env.validation_report_test_helpers import (
    _build_facts_csv,
    _build_index_daily,
    _build_index_minute_30m,
    _write_pointer,
    _write_probability_top1_only_facts_csv,
)
from zservices.market_env.validation_report_utils import _load_facts_frame


def _assert_no_team_gate_or_position_signal(review: dict[str, object]) -> None:
    must_not_read_as = review.get("must_not_read_as")
    assert isinstance(must_not_read_as, list)
    assert "team_gate_or_position_sizing_signal" in must_not_read_as


def _str_values_from_dict_rows(rows: object, key: str) -> set[str]:
    return {
        value
        for row in rows
        if isinstance(row, dict) and isinstance((value := row.get(key)), str)
    } if isinstance(rows, list) else set()


def _required_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _required_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _required_dict_rows(value: object) -> list[dict[str, object]]:
    rows = _required_list(value)
    assert all(isinstance(row, dict) for row in rows)
    return [row for row in rows if isinstance(row, dict)]


globals().update(
    {name: getattr(extracted_tests, name) for name in dir(extracted_tests) if name.startswith("test_")}
)


def test_load_facts_frame_uses_probability_top1_label_without_text_label(tmp_path: Path) -> None:
    facts_path = _write_probability_top1_only_facts_csv(tmp_path)

    frame = _load_facts_frame(facts_path)

    assert frame.loc[0, "probability_top1_label"] == "trend_up"
    assert frame.loc[0, "probability_top1_label_validation_source"] == "probability_distribution_top1"
    assert frame.loc[1, "probability_top1_label"] == "probability_distribution_missing"
    assert frame.loc[1, "probability_top1_label_validation_source"] == "probability_distribution_missing"
    assert "market_environment" not in frame.columns
    assert "market_environment_legacy_text_label" not in frame.columns
    assert "market_environment_validation_source" not in frame.columns

def test_generate_market_env_validation_report_writes_artifacts_and_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000300.SH", tmp_path, turn_offset=0.0)
    _build_index_daily("000905.SH", tmp_path, turn_offset=3.0)
    for minute_symbol in ("000300.SH", "000905.SH", "000852.SH", "399006.SZ"):
        _build_index_minute_30m(minute_symbol, tmp_path)
    facts_300 = _build_facts_csv("000300.SH", tmp_path, variant="base")
    facts_905 = _build_facts_csv("000905.SH", tmp_path, variant="divergent")
    _write_pointer(tmp_path, {"000300.SH": facts_300, "000905.SH": facts_905})

    out = svc.generate_market_env_validation_report(write=True)

    assert out.get("status") == "ok"
    summary = _required_dict(out.get("summary"))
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
    assert summary.get("probability_top2_margin_mean") is not None
    assert summary.get("probability_flat_distribution_rate_mean") is not None
    assert "axis_direction_unclear_rate_lt_0_10_mean" in summary
    assert "axis_volatility_unclear_rate_lt_0_10_mean" in summary
    assert "axis_legacy_cross_axis_flat_rate_lt_0_10_mean" in summary
    assert "axis_formal_two_axis_uncertain_rate_mean" in summary
    assert "axis_formal_legacy_allows_axis_blocks_rate_mean" in summary
    assert "axis_formal_legacy_blocks_axis_allows_rate_mean" in summary
    assert "label_quality_low_volatility_absorption_mismatch_rate_mean" in summary
    assert summary.get("label_quality_short_run_le_2d_rate_mean") is not None
    assert summary.get("label_quality_smoothing_semantic_delta_mean") is not None
    assert summary.get("label_quality_smoothing_flip_rate_delta_mean") is not None
    assert summary.get("index_minute_30m_validation_status") == "retired"
    assert summary.get("index_minute_30m_ready_count") == 0
    assert summary.get("index_minute_30m_required_count") == 0
    inputs = _required_dict(out.get("inputs"))
    feature_contract = _required_dict(inputs.get("feature_contract"))
    assert feature_contract.get("feature_profile") == "index_core_v2"
    assert feature_contract.get("model_feature_count") == 12
    assert feature_contract.get("feature_source_version") == "market_env_daily_facts_model_features_v1"
    minute_validation = _required_dict(out.get("index_minute_30m_validation_read"))
    assert minute_validation.get("review_version") == "index_minute_30m_validation_read_v1"
    assert minute_validation.get("status") == "retired"
    assert minute_validation.get("reason") == "idx_mins_permission_unavailable_retired"
    assert minute_validation.get("apply_path") == "readonly_or_zero_behavior"
    assert minute_validation.get("facts_only") is True
    assert minute_validation.get("no_behavior_change") is True
    assert minute_validation.get("formal_consumers") == []
    assert minute_validation.get("ready_for_formal_promotion") is False
    sample_gate = _required_dict(minute_validation.get("sample_gate"))
    assert sample_gate.get("minimum_trade_days") == 60
    assert sample_gate.get("ready_for_incremental_power_conclusion") is False
    assert "market_env_model_feature" in _required_list(
        minute_validation.get("must_not_read_as")
    )
    current_signals = _required_dict(minute_validation.get("current_incremental_signals"))
    assert current_signals.get("status") == "retired"
    retired_continuous_fields = _required_list(
        current_signals.get("retired_continuous_fields")
    )
    assert "late_session_return_30m" in retired_continuous_fields
    assert "cyb_vs_hs300_late_return_spread" in retired_continuous_fields
    assert "late_session_return_30m_by_index" not in current_signals
    assert "cyb_vs_hs300_late_return_spread" not in current_signals
    metric_definitions = _required_list(minute_validation.get("minimum_metric_definitions"))
    metric_ids = {
        str(item.get("metric_id") or "")
        for item in metric_definitions
        if isinstance(item, dict)
    }
    assert {
        "intraday_panic_flush_rebound_candidate_precision",
        "intraday_panic_flush_rebound_fixed_threshold_stability",
    } <= metric_ids
    assert out.get("artifacts")
    assert (tmp_path / "runtime_data" / "market_env_validation_last.json").exists()
    history_dir = tmp_path / "runtime_data" / "market_env_validation_history"
    assert any(history_dir.glob("*_market_env_validation.json"))

    by_index_symbol = _required_dict(out.get("by_index_symbol"))
    report_300 = _required_dict(by_index_symbol.get("000300.SH"))
    turning_points = _required_dict(report_300.get("turning_points"))
    actual_count = turning_points.get("actual_count", 0)
    assert isinstance(actual_count, (int, float))
    assert actual_count >= 1
    low_confidence = _required_dict(report_300.get("low_confidence"))
    assert low_confidence.get("rate") is not None
    confidence_summary = _required_dict(report_300.get("confidence_summary"))
    assert confidence_summary.get("threshold") == 0.35
    assert confidence_summary.get("p50") is not None
    confidence_calibration = _required_dict(report_300.get("confidence_calibration"))
    assert confidence_calibration.get("target_definition") == "semantic_match_or_turn_overlap"
    assert confidence_calibration.get("ece_proxy") is not None
    assert confidence_calibration.get("calibrated_low_confidence_rate") is not None
    assert isinstance(confidence_calibration.get("bins"), list)
    confidence_system = _required_dict(report_300.get("confidence_system_review"))
    assert confidence_system.get("status") == "candidate_observing"
    assert confidence_system.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_system.get("facts_only") is True
    axis_probability_review = _required_dict(
        confidence_system.get("axis_probability_combination_review")
    )
    assert axis_probability_review.get("review_version") == "market_env_axis_probability_combination_review_v1"
    assert axis_probability_review.get("formal_consumers") == []
    assert axis_probability_review.get("ready_for_formal_promotion") is False
    assert "rl_observation_change" in _required_list(
        axis_probability_review.get("must_not_read_as")
    )
    axis_formal_precheck = _required_dict(
        confidence_system.get("axis_probability_formal_migration_precheck")
    )
    assert (
        axis_formal_precheck.get("review_version")
        == "market_env_axis_probability_formal_migration_precheck_v1"
    )
    assert axis_formal_precheck.get("apply_path") == "readonly_or_zero_behavior"
    assert axis_formal_precheck.get("formal_consumers") == []
    assert "lgbm_feature_schema_change" in _required_list(
        axis_formal_precheck.get("must_not_read_as")
    )
    source_review = _required_dict(confidence_system.get("confidence_source_review"))
    assert "predict_with_model" in str(source_review.get("runtime_source") or "")
    assert "fail-closed" in str(source_review.get("runtime_source") or "")
    assert (
        source_review.get("non_model_prediction_confidence_source")
        == "disabled_for_market_env_daily_facts_mainline"
    )
    assert source_review.get("traceability_status") == "source_trace_missing"
    traceability_review = _required_dict(
        confidence_system.get("confidence_traceability_review")
    )
    assert traceability_review.get("status") == "source_trace_missing"
    assert traceability_review.get("persisted_confidence_column") is True
    missing_trace_columns = _required_list(traceability_review.get("missing_trace_columns"))
    assert "per_row_prediction_source" in missing_trace_columns
    assert "per_row_probability_distribution" not in missing_trace_columns
    assert (
        traceability_review.get("present_probability_columns")
        == ["market_env_probability_distribution_json"]
    )
    assert "rl_observation_change" in _required_list(
        traceability_review.get("must_not_read_as")
    )
    threshold_review = _required_dict(confidence_system.get("threshold_review"))
    assert threshold_review.get("validation_low_confidence_threshold") == 0.35
    assert "practice_threshold" in str(threshold_review.get("threshold_interpretation") or "")
    bucket_review = _required_list(confidence_system.get("bucket_review"))
    assert {str(item.get("bucket") or "") for item in bucket_review if isinstance(item, dict)} >= {
        "very_low",
        "low",
        "medium",
        "high",
        "very_high",
    }
    for bucket in bucket_review:
        assert isinstance(bucket, dict)
        assert "probability_top1_label_distribution" in bucket
        assert "market_environment_distribution" not in bucket
        assert "market_environment_distribution_compatibility_alias_of" not in bucket
    low_confidence_profile = _required_dict(confidence_system.get("low_confidence_profile"))
    assert "semantic_mismatch_rate" in low_confidence_profile
    assert "medium_volatility_rate" in low_confidence_profile
    assert "isolated_low_confidence_rate" in low_confidence_profile
    assert "probability_top1_label_distribution" in low_confidence_profile
    assert "market_environment_distribution" not in low_confidence_profile
    assert "market_environment_distribution_compatibility_alias_of" not in low_confidence_profile
    diagnosis = _required_dict(confidence_system.get("diagnosis"))
    assert diagnosis.get("main_driver")
    assert "rl_observation_change" in _required_list(
        confidence_system.get("must_not_read_as")
    )
    assert "harmful_rate" in low_confidence
    assert "harmful_share_within_low_confidence" in low_confidence
    assert "missed_turn_samples" in turning_points
    primary_review = _required_dict(report_300.get("primary_judgment_review"))
    assert primary_review.get("status") == "candidate_observing"
    assert primary_review.get("apply_path") == "readonly_or_zero_behavior"
    assert primary_review.get("primary_role") == "judge_market_environment_accuracy_clarity_stability"
    assert "future_return" in _required_list(primary_review.get("auxiliary_metrics_only"))
    assert "rl_observation_change" in _required_list(primary_review.get("must_not_read_as"))
    _required_list(primary_review.get("main_blockers"))
    weak_review = _required_dict(report_300.get("weak_supervision_label_candidate_review"))
    assert weak_review.get("candidate_version") == "market_env_weak_supervision_kline_rules_v1"
    assert weak_review.get("apply_path") == "readonly_or_zero_behavior"
    assert weak_review.get("facts_only") is True
    assert weak_review.get("formal_consumers") == []
    assert weak_review.get("ready_for_formal_promotion") is False
    assert weak_review.get("label_source") == "semantic_proxy_environment_trailing_kline_rules"
    assert "probability_top1_label_agreement_rate" in weak_review
    assert "current_label_compatibility_alias_of" not in weak_review
    assert "current_label_metrics_compatibility_alias_of" not in weak_review
    assert "current_label_agreement_rate" not in weak_review
    assert "current_label_mismatch_rate" not in weak_review
    assert "current_label_top_mismatches" not in weak_review
    assert "market_env_training_target_change" in _required_list(
        weak_review.get("must_not_read_as")
    )
    weak_candidate = _required_dict(weak_review.get("candidate_summary"))
    assert weak_candidate.get("candidate_id") == "first_principles_kline_weak_label_readonly"
    assert weak_candidate.get("label_source") == "semantic_proxy_environment_trailing_kline_rules"
    assert "future_performance_by_environment" in weak_candidate
    alignment_check = _required_dict(weak_review.get("training_alignment_check"))
    assert alignment_check.get("status") == "candidate_only_not_training_input"
    paired_review = _required_dict(report_300.get("market_env_label_candidate_paired_review"))
    assert paired_review.get("review_version") == "market_env_label_candidate_paired_review_v1"
    assert paired_review.get("apply_path") == "readonly_or_zero_behavior"
    assert paired_review.get("facts_only") is True
    assert paired_review.get("formal_consumers") == []
    assert paired_review.get("ready_for_formal_promotion") is False
    paired_candidates = _required_list(paired_review.get("candidates"))
    paired_candidate_ids = {
        str(item.get("candidate_id") or "")
        for item in paired_candidates
        if isinstance(item, dict)
    }
    assert {
        "probability_top1_label_current_readonly",
        "current_market_env_label",
        "first_principles_kline_weak_label_readonly",
        "first_principles_kline_weak_label_turn_guarded_smoothing_readonly",
    }.issubset(paired_candidate_ids)
    compatibility_aliases = _required_dict(paired_review.get("compatibility_candidate_aliases"))
    assert (
        compatibility_aliases.get("probability_top1_label_current_readonly")
        == "current_market_env_label"
    )
    metric_delta = _required_dict(paired_review.get("metric_delta_vs_current"))
    assert "weak_label_minus_current" in metric_delta
    turning_delta = _required_dict(paired_review.get("turning_delta_vs_current"))
    assert "weak_turn_guarded_minus_current" in turning_delta
    rootcause_review = _required_dict(paired_review.get("weak_label_turn_miss_rootcause_review"))
    assert rootcause_review.get("review_version") == "weak_label_turn_miss_rootcause_v1"
    assert rootcause_review.get("apply_path") == "readonly_or_zero_behavior"
    assert rootcause_review.get("facts_only") is True
    assert "rootcause_counts" in rootcause_review
    _required_list(rootcause_review.get("turn_rows"))
    assert "market_env_training_target_change" in _required_list(
        rootcause_review.get("must_not_read_as")
    )
    weak_guard = _required_dict(paired_review.get("weak_turn_guarded_smoothing_summary"))
    assert weak_guard.get("base_candidate") == "first_principles_kline_weak_label_readonly"
    assert "market_env_training_target_change" in _required_list(
        paired_review.get("must_not_read_as")
    )
    state_axis_review = _required_dict(report_300.get("market_state_axis_review"))
    assert state_axis_review.get("apply_path") == "readonly_or_zero_behavior"
    assert state_axis_review.get("facts_only") is True
    assert state_axis_review.get("formal_consumers") == []
    assert state_axis_review.get("ready_for_formal_promotion") is False
    state_axes = _required_dict(state_axis_review.get("state_axes"))
    assert set(state_axes) >= {
        "trend_direction_axis",
        "trend_quality_axis",
        "volatility_axis",
        "location_axis",
        "turn_risk_axis",
        "confidence_axis",
        "transition_axis",
    }
    trend_direction = _required_dict(state_axes.get("trend_direction_axis"))
    assert "probability_top1_label" in trend_direction
    assert "market_environment" not in trend_direction
    assert "probability_top1_label_run_length_days" in trend_direction
    assert "current_label_run_length_days" not in trend_direction
    assert "current_label_run_length_days_compatibility_alias_of" not in trend_direction
    recent_probability = _required_dict(state_axis_review.get("recent_probability_state_read"))
    assert recent_probability.get("apply_path") == "readonly_or_zero_behavior"
    assert recent_probability.get("facts_only") is True
    assert (
        recent_probability.get("canonical_market_state_expression")
        == "probability_distribution"
    )
    assert recent_probability.get("does_not_create_second_market_state_expression") is True
    assert "latest_probability_read" in recent_probability
    assert "trailing_3d_probability_read" in recent_probability
    assert "trailing_20d_probability_read" in recent_probability
    assert "trailing_60d_probability_read" in recent_probability
    assert "state_persistence_read" in recent_probability
    assert "turn_risk_1_3d_read" in recent_probability
    assert "uncertainty_read" in recent_probability
    latest_probability = _required_dict(recent_probability.get("latest_probability_read"))
    assert "probability_distribution" in latest_probability
    assert "probability_top1_label" in latest_probability
    turn_risk_1_3d = _required_dict(recent_probability.get("turn_risk_1_3d_read"))
    assert "latest_turn_risk_active" in turn_risk_1_3d
    assert "trailing_3d_turn_risk_active" in turn_risk_1_3d
    assert recent_probability.get("formal_consumers") == []
    assert recent_probability.get("ready_for_formal_promotion") is False
    recent_probability_must_not_read_as = _required_list(
        recent_probability.get("must_not_read_as")
    )
    assert "new_market_state_expression" in recent_probability_must_not_read_as
    assert "trading_decision_change" in recent_probability_must_not_read_as
    assert "recent_probability_state_read" in _required_list(
        state_axis_review.get("recommended_reading_order")
    )
    responsibility_read = _required_dict(
        state_axis_review.get("probability_state_transition_responsibility_read")
    )
    assert responsibility_read.get("apply_path") == "readonly_or_zero_behavior"
    assert responsibility_read.get("facts_only") is True
    assert (
        responsibility_read.get("canonical_market_state_expression")
        == "probability_distribution"
    )
    assert (
        responsibility_read.get("main_state_owner")
        == "probability_distribution_with_probability_top1_label_readonly_summary"
    )
    assert responsibility_read.get("transition_risk_owner") == "transition_axis_weak_label_readonly"
    assert responsibility_read.get("formal_consumers") == []
    assert responsibility_read.get("ready_for_formal_promotion") is False
    responsibility_must_not_read_as = _required_list(
        responsibility_read.get("must_not_read_as")
    )
    assert "probability_top1_as_turning_signal" in responsibility_must_not_read_as
    assert "transition_axis_as_main_market_state" in responsibility_must_not_read_as
    trend_quality = _required_dict(state_axes.get("trend_quality_axis"))
    assert "semantic_proxy_matches_probability_top1_label" in trend_quality
    assert "semantic_proxy_matches_current_label" not in trend_quality
    assert "semantic_proxy_matches_current_label_compatibility_alias_of" not in trend_quality
    turn_risk_axis = _required_dict(state_axes.get("turn_risk_axis"))
    assert "turn_risk_nearby" in turn_risk_axis
    transition_axis = _required_dict(state_axes.get("transition_axis"))
    assert transition_axis.get("axis_id") == "transition_axis_weak_label_readonly"
    assert transition_axis.get("axis_version") == "transition_axis_weak_label_v1"
    assert transition_axis.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_axis.get("facts_only") is True
    assert "transition_risk_rate" in transition_axis
    _required_dict(transition_axis.get("component_counts"))
    assert "turning_points" in transition_axis
    denoise_review = _required_dict(transition_axis.get("denoise_policy_review"))
    assert denoise_review.get("review_version") == "transition_axis_denoise_policy_review_v1"
    assert denoise_review.get("apply_path") == "readonly_or_zero_behavior"
    assert denoise_review.get("facts_only") is True
    assert denoise_review.get("recommended_readonly_policy")
    assert "false_positive_rate_delta_vs_raw" in denoise_review
    false_positive_profile = _required_dict(denoise_review.get("false_positive_profile"))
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
    assert "probability_top1_label_distribution" in false_positive_profile
    assert "market_environment_distribution" not in false_positive_profile
    assert "market_environment_distribution_compatibility_alias_of" not in false_positive_profile
    assert "low_confidence_rate" in false_positive_profile
    assert "no_strong_component_rate" in false_positive_profile
    assert "market_env_training_target_change" in _required_list(
        false_positive_profile.get("must_not_read_as")
    )
    low_vol_boundary = _required_dict(
        denoise_review.get("low_volatility_low_confidence_boundary_review")
    )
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
    assert "probability_top1_label_distribution_within_boundary" in low_vol_boundary
    assert "market_environment_distribution_within_boundary" not in low_vol_boundary
    assert "market_environment_distribution_within_boundary_compatibility_alias_of" not in low_vol_boundary
    assert "component_counts_within_boundary" in low_vol_boundary
    assert "recommended_next_step" in low_vol_boundary
    axis_routing = _required_dict(low_vol_boundary.get("axis_routing_read"))
    assert axis_routing.get("apply_path") == "readonly_or_zero_behavior"
    assert axis_routing.get("facts_only") is True
    assert axis_routing.get("recommended_owner_axis") in {
        "confidence_stability_axis",
        "volatility_axis",
        "trend_axis",
        "transition_axis",
    }
    _required_list(axis_routing.get("candidate_axis_rows"))
    assert axis_routing.get("formal_consumers") == []
    assert axis_routing.get("ready_for_formal_promotion") is False
    assert "trading_decision_change" in _required_list(axis_routing.get("must_not_read_as"))
    assert "market_env_training_target_change" in _required_list(
        low_vol_boundary.get("must_not_read_as")
    )
    confirmation_read = _required_dict(
        denoise_review.get("transition_confirmation_condition_read")
    )
    assert (
        confirmation_read.get("read_version")
        == "transition_confirmation_condition_read_v1"
    )
    assert confirmation_read.get("apply_path") == "readonly_or_zero_behavior"
    assert confirmation_read.get("facts_only") is True
    assert confirmation_read.get("early_warning_policy_id") == "raw_or_v1"
    assert confirmation_read.get("recommended_confirmation_policy_id")
    _required_list(confirmation_read.get("policy_candidate_rows"))
    assert confirmation_read.get("formal_consumers") == []
    assert confirmation_read.get("ready_for_formal_promotion") is False
    confirmation_tradeoff = _required_dict(confirmation_read.get("business_tradeoff_read"))
    assert "false_positive_rate_delta_vs_raw" in confirmation_tradeoff
    assert confirmation_tradeoff.get("keeps_early_warning_as_watchlist_only") is True
    assert confirmation_tradeoff.get("do_not_reduce_position_from_this_read") is True
    formal_blocker = _required_dict(confirmation_read.get("formal_blocker_read"))
    assert formal_blocker.get("status") in {"blocked", "evidence_gap"}
    _required_list(formal_blocker.get("active_blockers"))
    blocker_rows = _required_list(formal_blocker.get("blocker_rows"))
    blocker_ids = {
        str(item.get("blocker_id") or "")
        for item in blocker_rows
        if isinstance(item, dict)
    }
    assert {
        "turn_false_positive_still_high",
        "turn_capture_would_be_too_low",
        "low_volatility_low_confidence_boundary",
        "single_component_noise",
    } <= blocker_ids
    assert "turn_false_positive_rate_not_high" in _required_list(
        formal_blocker.get("minimum_business_condition_before_formal")
    )
    assert "trading_decision_change" in _required_list(
        confirmation_read.get("must_not_read_as")
    )
    policies = _required_list(denoise_review.get("policies"))
    policy_ids = {
        str(item.get("policy_id") or "")
        for item in policies
        if isinstance(item, dict)
    }
    assert {
        "raw_or_v1",
        "quorum_2_components",
        "strong_or_confirmed_v1",
        "strict_3_components",
        "trend_cross_or_quorum_3_v1",
    }.issubset(policy_ids)
    assert "market_env_training_target_change" in _required_list(
        denoise_review.get("must_not_read_as")
    )
    assert "low_confidence_overlap" in transition_axis
    assert "future_risk_probe" in transition_axis
    assert "market_env_training_target_change" in _required_list(
        transition_axis.get("must_not_read_as")
    )
    historical_window_stability = _required_dict(
        state_axis_review.get("historical_window_stability")
    )
    axis_windows = _required_list(historical_window_stability.get("windows"))
    assert axis_windows
    assert {
        int(item.get("lookback_trade_days") or 0)
        for item in axis_windows
        if isinstance(item, dict)
    } >= {60, 120}
    for window in axis_windows:
        assert isinstance(window, dict)
        assert "low_confidence_rate" in window
        assert "semantic_proxy_mismatch_rate" in window
        assert "turn_context_guard_rate" in window
        assert "probability_top1_label_distribution" in window
        assert "market_environment_distribution" not in window
        assert "market_environment_distribution_compatibility_alias_of" not in window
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
        assert "probability_top1_label_distribution_when_conflict" in conflict_review
        assert "market_environment_distribution_when_conflict" not in conflict_review
        assert "market_environment_distribution_when_conflict_compatibility_alias_of" not in conflict_review
        future_use_boundary = axis_driver.get("candidate_future_use_boundary") or {}
        assert "uncertainty_reason_breakdown" in (
            future_use_boundary.get("bounded_responsibility_transfer_candidate") or []
        )
        _assert_no_team_gate_or_position_signal(axis_driver)
        _assert_no_team_gate_or_position_signal(window)
    historical_window_stability = _required_dict(
        state_axis_review.get("historical_window_stability")
    )
    multi_window_axis = _required_dict(
        historical_window_stability.get("multi_window_axis_driver_summary")
    )
    assert multi_window_axis.get("apply_path") == "readonly_or_zero_behavior"
    assert multi_window_axis.get("facts_only") is True
    assert isinstance(multi_window_axis.get("top_driver_axis_counts"), dict)
    assert isinstance(multi_window_axis.get("axis_mean_rates"), dict)
    assert isinstance(multi_window_axis.get("persistent_high_or_severe_axes"), list)
    assert isinstance(multi_window_axis.get("window_top_drivers"), list)
    assert isinstance(multi_window_axis.get("semantic_mismatch_breakdown_by_window"), list)
    assert isinstance(multi_window_axis.get("semantic_mismatch_window_rows"), list)
    semantic_mismatch_pair_rows = _required_dict_rows(
        multi_window_axis.get("semantic_mismatch_pair_summary")
    )
    if semantic_mismatch_pair_rows:
        pair = semantic_mismatch_pair_rows[0]
        assert {"predicted", "proxy", "total_count", "window_count", "lookback_trade_days"}.issubset(pair)
    _assert_no_team_gate_or_position_signal(multi_window_axis)
    mismatch_fact_profile = _required_dict(
        historical_window_stability.get("semantic_mismatch_fact_profile")
    )
    assert mismatch_fact_profile.get("apply_path") == "readonly_or_zero_behavior"
    assert mismatch_fact_profile.get("facts_only") is True
    mismatch_fact_profile_pairs = _required_dict_rows(mismatch_fact_profile.get("pairs"))
    if mismatch_fact_profile_pairs:
        profile_pair = mismatch_fact_profile_pairs[0]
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
    _assert_no_team_gate_or_position_signal(mismatch_fact_profile)
    label_review = _required_dict(report_300.get("label_quality_candidate_review"))
    assert label_review.get("status") == "candidate_observing"
    assert label_review.get("apply_path") == "readonly_or_zero_behavior"
    assert label_review.get("facts_only") is True
    low_vol_absorption = _required_dict(label_review.get("low_volatility_absorption"))
    assert "proxy_mismatch_rate_within_predicted_low_volatility" in low_vol_absorption
    low_vol_mapping = _required_dict(label_review.get("low_volatility_mapping_review"))
    assert low_vol_mapping.get("apply_path") == "readonly_or_zero_behavior"
    assert low_vol_mapping.get("facts_only") is True
    assert "absorbed_non_low_volatility_rate" in low_vol_mapping
    _required_list(low_vol_mapping.get("by_semantic_proxy"))
    assert "不能直接作为正式标签规则" in str(low_vol_mapping.get("candidate_interpretation") or "")
    taxonomy = _required_dict(low_vol_mapping.get("low_volatility_bucket_taxonomy_review"))
    assert taxonomy.get("taxonomy_version") == "low_volatility_bucket_taxonomy_v1"
    assert taxonomy.get("apply_path") == "readonly_or_zero_behavior"
    assert taxonomy.get("facts_only") is True
    taxonomy_classes = _required_list(taxonomy.get("classes"))
    assert "downtrend_low_volatility" in _required_dict(taxonomy.get("class_rules"))
    if taxonomy_classes:
        first_taxonomy_class = taxonomy_classes[0]
        assert isinstance(first_taxonomy_class, dict)
        assert "turn_overlap_rate" in first_taxonomy_class
    taxonomy_future = _required_dict(taxonomy.get("future_performance_by_taxonomy_class"))
    if taxonomy_future:
        first_future = next(iter(taxonomy_future.values()))
        assert isinstance(first_future, dict)
        assert "future_5d_return_mean" in first_future
        assert "future_20d_max_drawdown_mean" in first_future
    boundary_confidence = _required_dict(
        low_vol_mapping.get("low_volatility_boundary_confidence_review")
    )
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
    assert "market_env_training_target_change" in _required_list(
        boundary_confidence.get("must_not_read_as")
    )
    neutral_boundary = _required_dict(
        low_vol_mapping.get("low_volatility_vs_neutral_boundary_review")
    )
    assert neutral_boundary.get("apply_path") == "readonly_or_zero_behavior"
    assert neutral_boundary.get("facts_only") is True
    assert "neutral_absorption_profile" in neutral_boundary
    assert "true_low_volatility_profile" in neutral_boundary
    assert "neutral_vs_true_low_volatility_delta" in neutral_boundary
    candidate_expressions = _required_list(neutral_boundary.get("candidate_expression_options"))
    assert {
        str(item.get("candidate_expression") or "")
        for item in candidate_expressions
        if isinstance(item, dict)
    } >= {
        "calm_neutral",
        "low_volatility_trend_up",
        "low_volatility_trend_down",
        "low_volatility_range",
    }
    assert "rl_observation_change" in _required_list(neutral_boundary.get("must_not_read_as"))
    state_persistence = _required_dict(label_review.get("state_persistence"))
    assert state_persistence.get("short_run_le_2d_rate") is not None
    smoothing_candidate = _required_dict(label_review.get("smoothing_candidate"))
    assert smoothing_candidate.get("apply_path") == "readonly_or_zero_behavior"
    assert smoothing_candidate.get("facts_only") is True
    assert smoothing_candidate.get("method") == "trailing_3_day_majority_without_lookahead"
    assert "rl_observation_change" in _required_list(
        smoothing_candidate.get("must_not_read_as")
    )
    comparison = _required_dict(label_review.get("candidate_comparison"))
    assert comparison.get("apply_path") == "readonly_or_zero_behavior"
    assert comparison.get("facts_only") is True
    boundary_turning_delta = _required_dict(
        comparison.get("boundary_expression_trailing_3d_turning_delta_vs_boundary_expression")
    )
    assert boundary_turning_delta.get("apply_path") == "readonly_or_zero_behavior"
    assert "capture_rate_delta" in boundary_turning_delta
    assert "missed_count_delta" in boundary_turning_delta
    _required_list(boundary_turning_delta.get("newly_missed_turn_samples"))
    assert "rl_observation_change" in _required_list(
        boundary_turning_delta.get("must_not_read_as")
    )
    guarded_delta = _required_dict(
        comparison.get("boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression")
    )
    assert guarded_delta.get("apply_path") == "readonly_or_zero_behavior"
    assert "capture_rate_delta" in guarded_delta
    assert "newly_missed_turn_samples" in guarded_delta
    turn_guarded_summary = _required_dict(comparison.get("turn_guarded_smoothing_summary"))
    assert turn_guarded_summary.get("apply_path") == "readonly_or_zero_behavior"
    assert turn_guarded_summary.get("facts_only") is True
    assert turn_guarded_summary.get("method") == "trailing_3_day_majority_with_turn_guard_without_lookahead"
    assert "guarded_sample_count" in turn_guarded_summary
    assert "prevented_smoothing_count" in turn_guarded_summary
    historical_windows = _required_dict(label_review.get("historical_window_comparison"))
    assert historical_windows.get("apply_path") == "readonly_or_zero_behavior"
    assert historical_windows.get("facts_only") is True
    windows = _required_list(historical_windows.get("windows"))
    assert windows
    assert {
        int(item.get("lookback_trade_days") or 0)
        for item in windows
        if isinstance(item, dict)
    } >= {60, 120}
    for window in windows:
        assert isinstance(window, dict)
        assert window.get("apply_path") == "readonly_or_zero_behavior"
        assert window.get("facts_only") is True
        delta = _required_dict(window.get("smoothing_delta_vs_current"))
        assert "flip_rate_delta" in delta
        assert "short_run_le_2d_rate_delta" in delta
        boundary_delta = _required_dict(
            window.get("boundary_expression_trailing_3d_delta_vs_boundary_expression")
        )
        assert "semantic_agreement_delta" in boundary_delta
        assert "flip_rate_delta" in boundary_delta
        assert "short_run_le_2d_rate_delta" in boundary_delta
        assert "low_volatility_absorption_mismatch_rate_delta" in boundary_delta
        guarded_window_delta = _required_dict(
            window.get("boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression")
        )
        assert "semantic_agreement_delta" in guarded_window_delta
        assert "flip_rate_delta" in guarded_window_delta
        assert "short_run_le_2d_rate_delta" in guarded_window_delta
        assert "low_volatility_absorption_mismatch_rate_delta" in guarded_window_delta
    candidates = _required_list(comparison.get("candidates"))
    candidate_ids = {
        str(item.get("candidate_id") or "") for item in candidates if isinstance(item, dict)
    }
    assert {
        "probability_top1_label_current_readonly",
        "current_market_env_label",
        "trailing_3_day_majority_without_lookahead",
        "low_volatility_proxy_remap_readonly",
        "low_volatility_boundary_expression_readonly",
        "low_volatility_boundary_expression_trailing_3d_readonly",
        "low_volatility_boundary_expression_turn_guarded_smoothing_readonly",
    }.issubset(candidate_ids)
    probability_candidate = _required_dict(next(
        item
        for item in candidates
        if isinstance(item, dict)
        and item.get("candidate_id") == "probability_top1_label_current_readonly"
    ))
    assert probability_candidate.get("legacy_compatibility_alias") == "current_market_env_label"
    for candidate in candidates:
        assert isinstance(candidate, dict)
        assert candidate.get("apply_path") == "readonly_or_zero_behavior"
        assert candidate.get("facts_only") is True
        assert candidate.get("semantic_agreement_rate") is not None
        assert candidate.get("flip_rate") is not None
        assert "low_volatility_absorption_mismatch_rate" in candidate
        _required_dict(candidate.get("candidate_expression_distribution"))
        run_lengths = _required_dict(candidate.get("run_lengths"))
        assert run_lengths.get("short_run_le_2d_rate") is not None
        candidate_turning = _required_dict(candidate.get("turning_points"))
        assert "capture_rate" in candidate_turning
        assert "false_positive_rate" in candidate_turning
        candidate_low_confidence = _required_dict(candidate.get("low_confidence_boundary_review"))
        assert candidate_low_confidence.get("threshold") == 0.35
        assert "proxy_mismatch_rate" in candidate_low_confidence
        assert "harmful_rate" in candidate_low_confidence
        future = _required_dict(candidate.get("future_performance_by_environment"))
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
        assert "order_or_position_change" in _required_list(candidate.get("must_not_read_as"))
    assert any(
        str(item.get("candidate_id") or "") == "low_volatility_boundary_expression_readonly"
        and item.get("label_source") == "diagnostic_boundary_expression_candidate"
        for item in candidates
        if isinstance(item, dict)
    )
    assert any(
        str(item.get("candidate_id") or "") == "low_volatility_boundary_expression_trailing_3d_readonly"
        and item.get("label_source") == "diagnostic_boundary_expression_trailing_3d_candidate"
        for item in candidates
        if isinstance(item, dict)
    )
    assert any(
        str(item.get("candidate_id") or "")
        == "low_volatility_boundary_expression_turn_guarded_smoothing_readonly"
        and item.get("label_source") == "diagnostic_boundary_expression_turn_guarded_smoothing_candidate"
        for item in candidates
        if isinstance(item, dict)
    )
    symbol_contract = _required_dict(report_300.get("feature_contract"))
    assert symbol_contract.get("feature_profile") == "index_core_v2"
    assert symbol_contract.get("model_feature_count") == 12
    _required_list(symbol_contract.get("feature_names"))
    assert symbol_contract.get("feature_columns_ready") is False

    divergence = _required_dict(out.get("multi_index_divergence"))
    assert divergence.get("status") == "ok"
    assert divergence.get("daily_divergence_rate_mean") is not None
    framework = _required_dict(out.get("market_sector_state_framework_review"))
    assert framework.get("apply_path") == "readonly_or_zero_behavior"
    assert framework.get("facts_only") is True
    market_state_axes_by_index = _required_list(framework.get("market_state_axes_by_index"))
    if market_state_axes_by_index:
        first_axis = market_state_axes_by_index[0]
        assert isinstance(first_axis, dict)
        assert "probability_top1_label" in first_axis
        assert "market_environment" not in first_axis
    assert "sector_breadth_crosscheck" in framework
    _assert_no_team_gate_or_position_signal(framework)
    consensus = _required_dict(out.get("multi_index_axis_consensus_review"))
    assert consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert consensus.get("facts_only") is True
    assert "consensus_top_driver_axis" in consensus
    _required_dict(consensus.get("dominant_axis_index_counts"))
    _required_dict(consensus.get("top_driver_axis_window_counts"))
    semantic_mismatch_pair_consensus = _required_list(
        consensus.get("semantic_mismatch_pair_consensus")
    )
    consensus_fact_profile = _required_dict(consensus.get("semantic_mismatch_fact_profile"))
    assert consensus_fact_profile.get("apply_path") == "readonly_or_zero_behavior"
    assert consensus_fact_profile.get("facts_only") is True
    assert "probability_top1_label_distribution" in consensus_fact_profile
    assert "market_environment_distribution" not in consensus_fact_profile
    assert "market_environment_distribution_compatibility_alias_of" not in consensus_fact_profile
    consensus_pair_summary = _required_list(consensus_fact_profile.get("pair_summary"))
    if consensus_pair_summary:
        summary_pair = consensus_pair_summary[0]
        assert isinstance(summary_pair, dict)
        assert {
            "predicted",
            "proxy",
            "sample_count",
            "index_count",
            "index_symbols",
            "market_env_confidence_mean",
            "low_confidence_rate",
            "probability_top1_label_distribution",
            "market_volatility_state_distribution",
            "turn_context_guard_rate",
            "short_run_context_rate",
            "neutral_boundary_fact_classification",
        }.issubset(summary_pair)
        assert "market_environment_distribution" not in summary_pair
        assert "market_environment_distribution_compatibility_alias_of" not in summary_pair
    _required_list(consensus_fact_profile.get("pairs"))
    _required_list(consensus.get("by_index"))
    if semantic_mismatch_pair_consensus:
        consensus_pair = semantic_mismatch_pair_consensus[0]
        assert isinstance(consensus_pair, dict)
        assert {
            "predicted", "proxy", "total_count", "index_count", "index_symbols"
        }.issubset(consensus_pair)
    _assert_no_team_gate_or_position_signal(consensus)
    confidence_consensus = _required_dict(out.get("confidence_system_review"))
    assert confidence_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_consensus.get("facts_only") is True
    assert confidence_consensus.get("index_count") == 2
    _required_list(confidence_consensus.get("by_index"))
    _required_dict(confidence_consensus.get("driver_counts"))
    _assert_no_team_gate_or_position_signal(confidence_consensus)
    weak_consensus = _required_dict(out.get("weak_supervision_label_candidate_review"))
    assert weak_consensus.get("review_version") == "market_env_weak_supervision_multi_index_review_v1"
    assert weak_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert weak_consensus.get("facts_only") is True
    assert weak_consensus.get("index_count") == 2
    assert weak_consensus.get("formal_consumers") == []
    assert weak_consensus.get("ready_for_formal_promotion") is False
    assert "probability_top1_label_agreement_rate_mean" in weak_consensus
    assert "current_label_metrics_compatibility_alias_of" not in weak_consensus
    assert "current_label_agreement_rate_mean" not in weak_consensus
    assert "current_label_mismatch_rate_mean" not in weak_consensus
    assert "top_current_vs_weak_label_mismatches" not in weak_consensus
    assert "top_current_vs_weak_label_mismatches_compatibility_alias_of" not in weak_consensus
    weak_consensus_by_index = _required_list(weak_consensus.get("by_index"))
    if weak_consensus_by_index:
        weak_index_row = weak_consensus_by_index[0]
        assert isinstance(weak_index_row, dict)
        assert "current_label_metrics_compatibility_alias_of" not in weak_index_row
        assert "current_label_agreement_rate" not in weak_index_row
    assert "market_env_training_target_change" in _required_list(
        weak_consensus.get("must_not_read_as")
    )
    paired_consensus = _required_dict(out.get("market_env_label_candidate_paired_review"))
    assert paired_consensus.get("review_version") == "market_env_label_candidate_paired_multi_index_review_v1"
    assert paired_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert paired_consensus.get("facts_only") is True
    assert paired_consensus.get("formal_consumers") == []
    assert paired_consensus.get("ready_for_formal_promotion") is False
    candidate_consensus = _required_list(paired_consensus.get("candidate_consensus"))
    rootcause_consensus = _required_dict(
        paired_consensus.get("weak_label_turn_miss_rootcause_consensus")
    )
    assert "rootcause_counts" in rootcause_consensus
    assert "recommended_next_step" in rootcause_consensus
    consensus_candidate_ids = {
        str(item.get("candidate_id") or "")
        for item in candidate_consensus
        if isinstance(item, dict)
    }
    assert "probability_top1_label_current_readonly" in consensus_candidate_ids
    assert "first_principles_kline_weak_label_turn_guarded_smoothing_readonly" in consensus_candidate_ids
    assert "market_env_training_target_change" in _required_list(
        paired_consensus.get("must_not_read_as")
    )
    transition_consensus = _required_dict(out.get("transition_axis_weak_label_review"))
    assert transition_consensus.get("axis_id") == "transition_axis_weak_label_readonly"
    assert transition_consensus.get("axis_version") == "transition_axis_weak_label_v1"
    assert transition_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_consensus.get("facts_only") is True
    assert transition_consensus.get("index_count") == 2
    assert "transition_risk_rate_mean" in transition_consensus
    assert "turn_capture_rate_mean" in transition_consensus
    assert "turn_false_positive_rate_mean" in transition_consensus
    assert "low_confidence_rate_within_transition_mean" in transition_consensus
    _required_dict(transition_consensus.get("component_counts"))
    axis_priority = _required_dict(out.get("market_env_axis_accuracy_priority_review"))
    assert axis_priority.get("review_version") == "market_env_axis_accuracy_priority_review_v1"
    assert axis_priority.get("apply_path") == "readonly_or_zero_behavior"
    assert axis_priority.get("facts_only") is True
    assert axis_priority.get("ready_for_formal_promotion") is False
    assert axis_priority.get("formal_consumers") == []
    axis_rows = _required_list(axis_priority.get("axis_rows"))
    assert len(axis_rows) == 5
    axis_ids = {str(row.get("axis_id") or "") for row in axis_rows if isinstance(row, dict)}
    assert {
        "trend_axis",
        "volatility_axis",
        "location_axis",
        "transition_axis",
        "confidence_stability_axis",
    } == axis_ids
    location_axis = _required_dict(next(
        row for row in axis_rows if isinstance(row, dict) and row.get("axis_id") == "location_axis"
    ))
    assert location_axis.get("has_kline_validation") is True
    assert location_axis.get("rl_candidate_readiness") in {
        "candidate_observing",
        "research_only_missing_standalone_validation",
        "research_only_needs_stability_validation",
    }
    _required_list(axis_priority.get("priority_order"))
    assert axis_priority.get("recommended_next_axis") in axis_ids
    _assert_no_team_gate_or_position_signal(axis_priority)
    location_review = _required_dict(out.get("location_axis_standalone_validation_review"))
    assert location_review.get("review_version") == "location_axis_standalone_validation_review_v1"
    assert location_review.get("apply_path") == "readonly_or_zero_behavior"
    assert location_review.get("facts_only") is True
    assert location_review.get("axis_id") == "location_axis"
    assert location_review.get("status") == "candidate_observing"
    assert location_review.get("future_fields_usage") == "validation_only"
    assert location_review.get("classification_uses_future_data") is False
    assert location_review.get("formal_consumers") == []
    assert location_review.get("ready_for_formal_promotion") is False
    assert location_review.get("bucket_rows")
    _required_dict(location_review.get("missing_required_columns_by_index"))
    stability_read = _required_dict(location_review.get("stability_read"))
    assert stability_read.get("stable_enough_for_rl_observation") is False
    _required_list(stability_read.get("cross_index_rows"))
    _required_list(stability_read.get("calendar_year_rows"))
    assert "rl_observation_change" in _required_list(location_review.get("must_not_read_as"))
    _assert_no_team_gate_or_position_signal(location_review)
    trend_transition = _required_dict(out.get("market_env_trend_transition_mainline_review"))
    assert (
        trend_transition.get("review_version")
        == "market_env_trend_transition_mainline_review_v1"
    )
    assert trend_transition.get("apply_path") == "readonly_or_zero_behavior"
    assert trend_transition.get("facts_only") is True
    assert trend_transition.get("formal_consumers") == []
    assert trend_transition.get("ready_for_formal_promotion") is False
    focus_axis_rows = _required_list(trend_transition.get("focus_axis_rows"))
    assert len(focus_axis_rows) == 2
    focus_axis_ids = {
        str(row.get("axis_id") or "") for row in focus_axis_rows if isinstance(row, dict)
    }
    assert {"trend_axis", "transition_axis"} == focus_axis_ids
    readiness = _required_dict(trend_transition.get("rl_trade_readiness"))
    assert readiness.get("ready_for_rl_observation") is False
    assert readiness.get("ready_for_trading_or_position_signal") is False
    assert "rl_observation_change" in _required_list(trend_transition.get("must_not_read_as"))
    _assert_no_team_gate_or_position_signal(trend_transition)
    trend_mismatch = _required_dict(out.get("trend_axis_semantic_mismatch_window_review"))
    assert trend_mismatch.get("review_version") == "trend_axis_semantic_mismatch_window_review_v1"
    assert trend_mismatch.get("apply_path") == "readonly_or_zero_behavior"
    assert trend_mismatch.get("facts_only") is True
    assert trend_mismatch.get("formal_consumers") == []
    assert trend_mismatch.get("ready_for_formal_promotion") is False
    window_focus_rows = _required_list(trend_mismatch.get("window_focus_rows"))
    if window_focus_rows:
        window_row = window_focus_rows[0]
        assert isinstance(window_row, dict)
        assert "probability_top1_label_distribution" in window_row
        assert "market_environment_distribution" not in window_row
        assert "market_environment_distribution_compatibility_alias_of" not in window_row
    _required_list(trend_mismatch.get("top_mismatch_pairs"))
    _required_list(trend_mismatch.get("by_index"))
    assert "rl_observation_change" in _required_list(trend_mismatch.get("must_not_read_as"))
    _assert_no_team_gate_or_position_signal(trend_mismatch)
    trend_sample = _required_dict(out.get("trend_axis_top_mismatch_window_sample_review"))
    assert (
        trend_sample.get("review_version")
        == "trend_axis_top_mismatch_window_sample_review_v1"
    )
    assert trend_sample.get("apply_path") == "readonly_or_zero_behavior"
    assert trend_sample.get("facts_only") is True
    assert trend_sample.get("formal_consumers") == []
    assert trend_sample.get("ready_for_formal_promotion") is False
    focus_pair_rows = _required_list(trend_sample.get("focus_pair_rows"))
    sample_rows = _required_list(trend_sample.get("sample_rows"))
    if focus_pair_rows:
        focus_pair = focus_pair_rows[0]
        assert isinstance(focus_pair, dict)
        assert "probability_top1_label" in focus_pair
        assert "market_environment" not in focus_pair
    if sample_rows:
        sample_row = sample_rows[0]
        assert isinstance(sample_row, dict)
        assert "probability_top1_label" in sample_row
        assert "market_environment" not in sample_row
    assert "rl_observation_change" in _required_list(trend_sample.get("must_not_read_as"))
    _assert_no_team_gate_or_position_signal(trend_sample)
    semantic_boundary = _required_dict(
        out.get("probability_top1_label_semantic_boundary_candidate_review")
    )
    assert (
        semantic_boundary.get("review_version")
        == "probability_top1_label_semantic_boundary_candidate_review_v1"
    )
    assert semantic_boundary.get("apply_path") == "readonly_or_zero_behavior"
    assert semantic_boundary.get("facts_only") is True
    assert semantic_boundary.get("formal_consumers") == []
    assert semantic_boundary.get("ready_for_formal_promotion") is False
    boundary_rows = _required_list(semantic_boundary.get("boundary_candidate_rows"))
    if boundary_rows:
        first_boundary_row = boundary_rows[0]
        assert isinstance(first_boundary_row, dict)
        assert "current_probability_top1_label" in first_boundary_row
        assert "current_market_environment_compatibility_alias_of" not in first_boundary_row
        assert "current_market_environment" not in first_boundary_row
    axis_split = _required_dict(semantic_boundary.get("axis_responsibility_split"))
    assert "probability_top1_label_current_read" in axis_split
    assert "market_environment_current_label" not in axis_split
    assert "market_environment_current_label_compatibility_alias_of" not in axis_split
    _required_list(semantic_boundary.get("acceptance_checks_before_any_label_change"))
    semantic_boundary_must_not_read_as = _required_list(
        semantic_boundary.get("must_not_read_as")
    )
    assert "new_training_label_contract" in semantic_boundary_must_not_read_as
    assert "rl_observation_change" in semantic_boundary_must_not_read_as
    _assert_no_team_gate_or_position_signal(semantic_boundary)
    transition_profile = _required_dict(
        out.get("transition_axis_miss_false_positive_profile_review")
    )
    assert (
        transition_profile.get("review_version")
        == "transition_axis_miss_false_positive_profile_review_v1"
    )
    assert transition_profile.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_profile.get("facts_only") is True
    assert transition_profile.get("formal_consumers") == []
    assert transition_profile.get("ready_for_formal_promotion") is False
    missed_turn_summary = _required_dict(transition_profile.get("missed_turn_summary"))
    assert "probability_top1_turn_capture_rate_mean" in missed_turn_summary
    assert "formal_label_turn_capture_rate_mean" not in missed_turn_summary
    assert "formal_label_turn_capture_rate_mean_compatibility_alias_of" not in missed_turn_summary
    assert "probability_top1_capture_read" in missed_turn_summary
    assert "formal_label_capture_read" not in missed_turn_summary
    assert "formal_label_capture_read_compatibility_alias_of" not in missed_turn_summary
    business_missed = _required_dict(missed_turn_summary.get("business_missed_turn_read"))
    assert "business_question" in business_missed
    assert "business_cost_read" in business_missed
    assert "potential_late_reaction_risk" in business_missed
    assert "rootcause_candidates" in business_missed
    assert "recommended_business_policy" in business_missed
    assert "do_not_change_trading_or_position_from_this_read" in _required_list(
        business_missed.get("must_not_do")
    )
    false_positive_summary = _required_dict(transition_profile.get("false_positive_summary"))
    business_fp = _required_dict(false_positive_summary.get("business_false_positive_read"))
    assert "business_question" in business_fp
    assert "business_cost_read" in business_fp
    assert "potential_over_de_risk" in business_fp
    assert "recommended_business_policy" in business_fp
    assert "do_not_reduce_position_from_this_read" in _required_list(
        business_fp.get("must_not_do")
    )
    transition_fp_summary = _required_dict(false_positive_summary.get("false_positive_profile"))
    assert "probability_top1_label_distribution" in transition_fp_summary
    assert "ma_gap_only_rate_mean" in transition_fp_summary
    assert "rsi_shock_only_rate_mean" in transition_fp_summary
    assert "no_strong_component_rate_mean" in transition_fp_summary
    assert "market_environment_distribution" not in transition_fp_summary
    assert "market_environment_distribution_compatibility_alias_of" not in transition_fp_summary
    _required_list(transition_profile.get("by_index"))
    assert "rl_observation_change" in _required_list(
        transition_profile.get("must_not_read_as")
    )
    _assert_no_team_gate_or_position_signal(transition_profile)
    observation_spec = _required_dict(out.get("axis_observation_candidate_spec_review"))
    assert observation_spec.get("review_version") == "axis_observation_candidate_spec_review_v1"
    assert observation_spec.get("apply_path") == "readonly_or_zero_behavior"
    assert observation_spec.get("facts_only") is True
    assert observation_spec.get("formal_consumers") == []
    assert observation_spec.get("ready_for_formal_promotion") is False
    candidate_axis_rows = _required_list(observation_spec.get("candidate_axis_rows"))
    assert len(candidate_axis_rows) == 5
    _required_list(observation_spec.get("promotion_blockers"))
    readiness = _required_dict(observation_spec.get("rl_readiness"))
    assert readiness.get("ready_for_rl_observation") is False
    assert readiness.get("ready_for_training_schedule_change") is False
    observation_spec_must_not_read_as = _required_list(observation_spec.get("must_not_read_as"))
    assert "rl_observation_space_change" in observation_spec_must_not_read_as
    assert "rl_feature_names_change" in observation_spec_must_not_read_as
    _assert_no_team_gate_or_position_signal(observation_spec)
    location_precheck = _required_dict(
        out.get("location_axis_rl_observation_contract_precheck_review")
    )
    assert (
        location_precheck.get("review_version")
        == "location_axis_rl_observation_contract_precheck_review_v1"
    )
    assert location_precheck.get("apply_path") == "readonly_or_zero_behavior"
    assert location_precheck.get("facts_only") is True
    assert location_precheck.get("formal_consumers") == []
    assert location_precheck.get("ready_for_formal_promotion") is False
    _required_list(location_precheck.get("candidate_observation_fields"))
    precheck_readiness = _required_dict(location_precheck.get("rl_readiness"))
    assert precheck_readiness.get("ready_for_rl_observation") is False
    assert precheck_readiness.get("ready_for_training_schedule_change") is False
    field_policy = _required_dict(location_precheck.get("field_policy"))
    assert field_policy.get("classification_uses_future_data") is False
    assert field_policy.get("future_fields_must_not_enter_observation") is True
    assert "future_20d_return" in _required_list(field_policy.get("validation_only_fields"))
    location_precheck_must_not_read_as = _required_list(
        location_precheck.get("must_not_read_as")
    )
    assert "rl_observation_space_change" in location_precheck_must_not_read_as
    assert "rl_feature_names_change" in location_precheck_must_not_read_as
    assert "formal_latest_history_manifest_written" in location_precheck_must_not_read_as
    confidence_funnel = _required_dict(out.get("confidence_stability_axis_funnel_review"))
    assert confidence_funnel.get("review_version") == "confidence_stability_axis_funnel_review_v1"
    assert confidence_funnel.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_funnel.get("facts_only") is True
    assert confidence_funnel.get("source_axis") == "confidence_stability_axis"
    assert confidence_funnel.get("formal_consumers") == []
    assert confidence_funnel.get("ready_for_formal_promotion") is False
    driver_rows = _required_dict_rows(confidence_funnel.get("driver_rows"))
    driver_ids = {
        str(row.get("driver_id") or "") for row in driver_rows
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
    _required_list(confidence_funnel.get("priority_order"))
    assert confidence_funnel.get("recommended_next_probe") in driver_ids
    _required_list(confidence_funnel.get("by_index"))
    assert "team_gate_or_position_sizing_signal" in _required_list(
        confidence_funnel.get("must_not_read_as")
    )
    five_axis_acceptance = _required_dict(out.get("market_env_five_axis_acceptance_review"))
    assert (
        five_axis_acceptance.get("review_version")
        == "market_env_five_axis_acceptance_review_v1"
    )
    assert five_axis_acceptance.get("apply_path") == "readonly_or_zero_behavior"
    assert five_axis_acceptance.get("facts_only") is True
    assert five_axis_acceptance.get("formal_consumers") == []
    assert five_axis_acceptance.get("ready_for_formal_promotion") is False
    acceptance_summary = _required_dict(five_axis_acceptance.get("acceptance_summary"))
    assert acceptance_summary.get("axis_count") == 5
    assert acceptance_summary.get("ready_for_rl_observation") is False
    assert acceptance_summary.get("ready_for_trading_or_position_signal") is False
    acceptance_rows = _required_dict_rows(five_axis_acceptance.get("acceptance_axis_rows"))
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
    for acceptance_row in acceptance_rows:
        axis_value_read = _required_dict(acceptance_row.get("axis_value_read"))
        assert str(axis_value_read.get("reliability_level") or "")
    assert (
        acceptance_summary.get("formal_consumption_policy")
        == "五轴候选字段已降级为诊断专用；可靠性未通过前，正式消费者必须保持为 0。"
    )
    assert all(
        row.get("future_return_or_drawdown_usage")
        in {"auxiliary_validation_only", "not_primary_acceptance_metric"}
        for row in acceptance_rows
    )
    sector_boundary = _required_dict(five_axis_acceptance.get("sector_env_boundary"))
    assert sector_boundary.get("touches_sector_env_code") is False
    five_axis_must_not_read_as = _required_list(five_axis_acceptance.get("must_not_read_as"))
    assert "rl_observation_space_change" in five_axis_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in five_axis_must_not_read_as
    recent_probability_eval = _required_dict(
        out.get("recent_probability_state_no_write_evaluation_review")
    )
    assert (
        recent_probability_eval.get("review_version")
        == "recent_probability_state_no_write_evaluation_v1"
    )
    assert recent_probability_eval.get("apply_path") == "readonly_or_zero_behavior"
    assert recent_probability_eval.get("facts_only") is True
    assert recent_probability_eval.get("formal_consumers") == []
    assert recent_probability_eval.get("ready_for_formal_promotion") is False
    metric_read = _required_dict(recent_probability_eval.get("metric_read"))
    assert "label_quality_short_run_le_2d_rate_mean" in metric_read
    assert "turn_capture_rate_mean" in metric_read
    assert "turn_false_positive_rate_mean" in metric_read
    assert "confidence_ece_proxy_mean" in metric_read
    _required_list(recent_probability_eval.get("by_index"))
    usefulness = _required_dict(recent_probability_eval.get("usefulness_read"))
    assert usefulness.get("ready_for_training_change") is False
    assert usefulness.get("ready_for_formal_promotion") is False
    recent_probability_must_not_read_as = _required_list(
        recent_probability_eval.get("must_not_read_as")
    )
    assert "new_market_state_expression" in recent_probability_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in recent_probability_must_not_read_as
    source_trace_gap = _required_dict(out.get("source_traceability_gap_review"))
    assert source_trace_gap.get("review_version") == "source_traceability_gap_review_v1"
    assert source_trace_gap.get("apply_path") == "readonly_or_zero_behavior"
    assert source_trace_gap.get("facts_only") is True
    assert source_trace_gap.get("index_count") == 2
    assert source_trace_gap.get("formal_consumers") == []
    assert source_trace_gap.get("ready_for_formal_promotion") is False
    _required_list(source_trace_gap.get("by_index"))
    assert source_trace_gap.get("recommended_next_step")
    assert "team_gate_or_position_sizing_signal" in _required_list(
        source_trace_gap.get("must_not_read_as")
    )
    confidence_repair = _required_dict(
        out.get("confidence_stability_axis_repair_strategy_review")
    )
    assert (
        confidence_repair.get("review_version")
        == "confidence_stability_axis_repair_strategy_review_v1"
    )
    assert confidence_repair.get("apply_path") == "readonly_or_zero_behavior"
    assert confidence_repair.get("facts_only") is True
    assert confidence_repair.get("formal_consumers") == []
    assert confidence_repair.get("ready_for_formal_promotion") is False
    repair_rows = _required_dict_rows(confidence_repair.get("repair_dimension_rows"))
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
    _required_list(confidence_repair.get("recommended_repair_sequence"))
    auxiliary_policy = _required_dict(confidence_repair.get("auxiliary_data_policy"))
    assert auxiliary_policy.get("validation_only") is True
    assert auxiliary_policy.get("direct_model_feature_change_now") is False
    assert auxiliary_policy.get("direct_rl_observation_change_now") is False
    model_policy = _required_dict(confidence_repair.get("model_change_policy"))
    assert model_policy.get("current_model_change_allowed") is False
    assert model_policy.get("current_parameter_tuning_allowed") is False
    assert "degraded read" in str(model_policy.get("fallback_read") or "")
    assert model_policy.get("fallback_read_semantics") == "readback_only_unreliable_capability_signal"
    assert "只读告警" in str(model_policy.get("fallback_read_human_read") or "")
    confidence_repair_must_not_read_as = _required_list(
        confidence_repair.get("must_not_read_as")
    )
    assert "rl_observation_space_change" in confidence_repair_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in confidence_repair_must_not_read_as
    trace_precheck = _required_dict(out.get("confidence_probability_trace_precheck_review"))
    assert (
        trace_precheck.get("review_version")
        == "confidence_probability_trace_precheck_review_v1"
    )
    assert trace_precheck.get("apply_path") == "readonly_or_zero_behavior"
    assert trace_precheck.get("facts_only") is True
    assert trace_precheck.get("formal_consumers") == []
    assert trace_precheck.get("ready_for_formal_promotion") is False
    trace_gate = _required_dict(trace_precheck.get("trace_gate"))
    assert "trace_complete_enough_for_probability_review" in trace_gate
    probability_read = _required_dict(trace_precheck.get("probability_calibration_read"))
    assert probability_read.get("model_change_allowed_now") is False
    assert probability_read.get("threshold_change_allowed_now") is False
    non_model_policy = _required_dict(
        trace_precheck.get("non_model_prediction_source_policy_read")
    )
    assert non_model_policy.get("non_model_source_counts_as_model_confidence") is False
    assert "非模型预测来源" in str(non_model_policy.get("business_position") or "")
    _required_list(trace_precheck.get("by_index"))
    trace_precheck_must_not_read_as = _required_list(trace_precheck.get("must_not_read_as"))
    assert "model_parameter_change" in trace_precheck_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in trace_precheck_must_not_read_as
    flatness_calibration = _required_dict(
        out.get("confidence_probability_flatness_calibration_review")
    )
    assert (
        flatness_calibration.get("review_version")
        == "confidence_probability_flatness_calibration_review_v1"
    )
    assert flatness_calibration.get("apply_path") == "readonly_or_zero_behavior"
    assert flatness_calibration.get("facts_only") is True
    assert flatness_calibration.get("formal_consumers") == []
    assert flatness_calibration.get("ready_for_formal_promotion") is False
    calibration_axis = _required_dict(flatness_calibration.get("calibration_axis_read"))
    assert calibration_axis.get("model_change_allowed_now") is False
    assert calibration_axis.get("threshold_change_allowed_now") is False
    assert calibration_axis.get("training_target_change_allowed_now") is False
    driver_ids = _str_values_from_dict_rows(flatness_calibration.get("dominant_flatness_drivers"), "driver_id")
    assert {
        "trace_gap",
        "non_model_prediction_source_reliability",
        "model_probability_flatness",
        "label_pair_boundary_mixture",
        "semantic_proxy_mismatch",
        "calibration_error_proxy",
    } <= driver_ids
    _required_list(flatness_calibration.get("top_flat_label_pair_rows"))
    _required_list(flatness_calibration.get("top_flat_semantic_pair_rows"))
    _required_list(
        flatness_calibration.get("flat_probability_top1_semantic_proxy_pair_consensus")
    )
    transition_probability_boundary = _required_dict(
        flatness_calibration.get("transition_false_positive_probability_boundary_read")
    )
    assert transition_probability_boundary.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_probability_boundary.get("facts_only") is True
    assert transition_probability_boundary.get("status") in {
        "probability_boundary_likely_rootcause",
        "transition_boundary_not_explained_by_probability_flatness",
        "no_transition_boundary_routing",
    }
    assert "transition_boundary_read" in transition_probability_boundary
    assert "probability_shape_read" in transition_probability_boundary
    assert transition_probability_boundary.get("formal_consumers") == []
    assert transition_probability_boundary.get("ready_for_formal_promotion") is False
    transition_boundary_must_not_read_as = _required_list(
        transition_probability_boundary.get("must_not_read_as")
    )
    assert "model_parameter_change" in transition_boundary_must_not_read_as
    assert "trading_decision_change" in transition_boundary_must_not_read_as
    assert "flat_probability_top1_semantic_proxy_pair_consensus" in flatness_calibration
    assert "flat_probability_market_env_semantic_proxy_pair_consensus" not in flatness_calibration
    flatness_by_index = _required_dict_rows(flatness_calibration.get("by_index"))
    if flatness_by_index:
        first_flatness_row = flatness_by_index[0]
        assert "flat_probability_top1_semantic_proxy_pairs" in first_flatness_row
        assert "flat_probability_market_env_semantic_proxy_pairs" not in first_flatness_row
    flatness_must_not_read_as = _required_list(flatness_calibration.get("must_not_read_as"))
    assert "model_parameter_change" in flatness_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in flatness_must_not_read_as
    four_axis_focus = _required_dict(out.get("market_env_four_axis_repair_focus_review"))
    assert (
        four_axis_focus.get("review_version")
        == "market_env_four_axis_repair_focus_review_v1"
    )
    assert four_axis_focus.get("apply_path") == "readonly_or_zero_behavior"
    assert four_axis_focus.get("facts_only") is True
    assert four_axis_focus.get("formal_consumers") == []
    assert four_axis_focus.get("ready_for_formal_promotion") is False
    focus_axis_ids = _str_values_from_dict_rows(four_axis_focus.get("focus_axis_rows"), "axis_id")
    assert {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    } <= focus_axis_ids
    excluded_axis_rows = _required_dict_rows(four_axis_focus.get("excluded_axis_rows"))
    excluded_axis_ids = {row.get("axis_id") for row in excluded_axis_rows}
    assert "location_axis" in excluded_axis_ids
    anti_tunnel = _required_dict(four_axis_focus.get("anti_tunnel_policy"))
    assert anti_tunnel.get("single_bucket_deep_dive_allowed") is False
    _required_list(four_axis_focus.get("boundary_pair_to_axis_map"))
    four_axis_focus_must_not_read_as = _required_list(four_axis_focus.get("must_not_read_as"))
    assert "model_parameter_change" in four_axis_focus_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in four_axis_focus_must_not_read_as
    four_axis_candidate = _required_dict(
        out.get("market_env_four_axis_boundary_candidate_review")
    )
    assert (
        four_axis_candidate.get("review_version")
        == "market_env_four_axis_boundary_candidate_review_v1"
    )
    assert four_axis_candidate.get("apply_path") == "readonly_or_zero_behavior"
    assert four_axis_candidate.get("facts_only") is True
    assert four_axis_candidate.get("formal_consumers") == []
    assert four_axis_candidate.get("ready_for_formal_promotion") is False
    scope = _required_dict(four_axis_candidate.get("candidate_scope"))
    assert scope.get("classification_uses_future_data") is False
    assert scope.get("future_fields_usage") == "validation_only"
    _required_list(four_axis_candidate.get("boundary_candidate_rows"))
    acceptance = _required_dict(four_axis_candidate.get("four_axis_acceptance_read"))
    assert acceptance.get("formal_ready") is False
    assert {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    } <= set(_required_list(acceptance.get("required_axis_ids")))
    overall_profile = _required_dict(acceptance.get("overall_profile"))
    assert "trend_axis_read" in overall_profile
    assert "volatility_axis_read" in overall_profile
    assert "transition_axis_read" in overall_profile
    assert "confidence_stability_axis_read" in overall_profile
    minimal_rule = _required_dict(
        four_axis_candidate.get("minimal_four_axis_candidate_rule_draft")
    )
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
    rule_rows = _required_dict_rows(minimal_rule.get("candidate_rule_rows"))
    assert {
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        "downward_trend_probability_boundary",
        "neutral_transition_watch_boundary",
    } <= {row.get("rule_id") for row in rule_rows if isinstance(row, dict)}
    support_conditions = _required_dict_rows(minimal_rule.get("support_conditions"))
    assert {
        "boundary_scope_has_samples",
        "four_required_axes_represented",
        "formal_promotion_forbidden",
    } <= {row.get("condition_id") for row in support_conditions if isinstance(row, dict)}
    minimal_rule_must_not_read_as = _required_list(minimal_rule.get("must_not_read_as"))
    assert "market_env_training_target_change" in minimal_rule_must_not_read_as
    assert "rl_observation_space_change" in minimal_rule_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in minimal_rule_must_not_read_as
    shadow_replay = _required_dict(
        four_axis_candidate.get("minimal_four_axis_candidate_shadow_replay_review")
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
    _required_list(shadow_replay.get("rule_replay_rows"))
    metric_rows = _required_dict_rows(shadow_replay.get("before_after_metric_rows"))
    assert {
        "semantic_mismatch_rate",
        "medium_volatility_boundary_share",
        "turn_overlap_rate",
        "low_confidence_rate",
        "top2_margin_mean",
        "short_state_run_rate",
    } <= {row.get("metric_id") for row in metric_rows if isinstance(row, dict)}
    replay_read = _required_dict(shadow_replay.get("shadow_replay_read"))
    assert replay_read.get("formal_ready") is False
    shadow_replay_must_not_read_as = _required_list(shadow_replay.get("must_not_read_as"))
    assert "market_env_training_target_change" in shadow_replay_must_not_read_as
    assert "rl_observation_space_change" in shadow_replay_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in shadow_replay_must_not_read_as
    medium_design = _required_dict(
        four_axis_candidate.get(
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review"
        )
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
    design_scope = _required_dict(medium_design.get("candidate_scope"))
    assert (
        design_scope.get("rule_id")
        == "medium_volatility_semantic_mismatch_low_confidence_boundary"
    )
    assert design_scope.get("classification_uses_future_data") is False
    assert design_scope.get("future_fields_usage") == "validation_only"
    _required_list(medium_design.get("by_index"))
    axis_assignment_rows = _required_dict_rows(medium_design.get("axis_assignment_rows"))
    assert {
        "volatility_axis",
        "confidence_stability_axis",
        "trend_axis",
    } <= {
        row.get("axis_id")
        for row in axis_assignment_rows
    }
    bounded_rows = _required_dict_rows(medium_design.get("bounded_axis_candidate_read_rows"))
    assert {
        "medium_volatility_boundary_readonly",
        "flat_low_confidence_boundary_readonly",
        "semantic_trend_boundary_readonly",
    } <= {row.get("candidate_id") for row in bounded_rows if isinstance(row, dict)}
    assert {
        "volatility_axis",
        "confidence_stability_axis",
        "trend_axis",
    } <= {row.get("axis_id") for row in bounded_rows if isinstance(row, dict)}
    assert all(isinstance(row.get("formal_consumers"), list) for row in bounded_rows)
    assert all(row.get("ready_for_formal_promotion") is False for row in bounded_rows)
    assert all(
        isinstance(row.get("next_no_write_validation_metrics"), list)
        for row in bounded_rows
    )
    design_read = _required_dict(medium_design.get("design_read"))
    assert design_read.get("formal_ready") is False
    auxiliary = _required_dict(medium_design.get("auxiliary_crosscheck_read"))
    assert auxiliary.get("apply_path") == "readonly_or_zero_behavior"
    assert auxiliary.get("facts_only") is True
    assert auxiliary.get("classification_uses_future_data") is False
    assert auxiliary.get("future_fields_usage") == "validation_only"
    assert auxiliary.get("formal_consumers") == []
    assert auxiliary.get("ready_for_formal_promotion") is False
    _required_dict(auxiliary.get("market_breadth_crosscheck"))
    _required_dict(auxiliary.get("market_sector_state_framework"))
    sector_boundary = _required_dict(auxiliary.get("sector_env_validation_boundary"))
    assert "ready_for_governed_reference" in sector_boundary
    assert "sector_heat_resonance_score" in sector_boundary
    assert "sector_heat_resonance_level_code" not in sector_boundary
    assert "sector_heat_trend_phase_code" not in sector_boundary
    crosscheck_read = _required_dict(auxiliary.get("crosscheck_read"))
    assert "sector_env_can_be_used_as_historical_truth" in crosscheck_read
    assert "sector_env_historical_truth_join" in _required_list(auxiliary.get("must_not_read_as"))
    exclusion_review = _required_dict(
        four_axis_candidate.get("boundary_exclusion_or_split_review")
    )
    assert (
        exclusion_review.get("review_version")
        == "market_env_boundary_exclusion_or_split_review_v1"
    )
    assert exclusion_review.get("apply_path") == "readonly_or_zero_behavior"
    assert exclusion_review.get("facts_only") is True
    assert exclusion_review.get("classification_uses_future_data") is False
    assert exclusion_review.get("future_fields_usage") == "validation_only"
    assert exclusion_review.get("formal_consumers") == []
    assert exclusion_review.get("ready_for_formal_promotion") is False
    exclusion_scope = _required_dict(exclusion_review.get("candidate_scope"))
    assert "exclude_from_resampling_sample_count" in exclusion_scope
    decision_rows = _required_dict_rows(exclusion_review.get("decision_rows"))
    assert {
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        "downward_trend_probability_boundary",
        "neutral_transition_watch_boundary",
    } <= {row.get("rule_id") for row in decision_rows if isinstance(row, dict)}
    before_after_design_rows = _required_dict_rows(
        exclusion_review.get("validation_only_before_after_design_rows")
    )
    assert {
        "exclude_medium_low_confidence_boundary_from_resampling",
        "split_downward_trend_boundary_before_weighting",
    } <= {
        row.get("candidate_id")
        for row in before_after_design_rows
        if isinstance(row, dict)
    }
    before_after_by_id = {row.get("candidate_id"): row for row in before_after_design_rows}
    exclude_candidate = _required_dict(
        before_after_by_id.get("exclude_medium_low_confidence_boundary_from_resampling")
    )
    exclude_design = _required_dict(exclude_candidate.get("full_model_no_write_design"))
    split_candidate = _required_dict(
        before_after_by_id.get("split_downward_trend_boundary_before_weighting")
    )
    split_design = _required_dict(split_candidate.get("full_model_no_write_design"))
    assert "candidate_tmp_pointer" in str(exclude_design.get("required_report") or "")
    assert "candidate_tmp_pointer" in str(split_design.get("required_report") or "")
    assert "probability_flat_distribution_rate_mean_lower" in (
        _required_list(exclude_design.get("primary_objective"))
    )
    assert "probability_top2_margin_mean_higher" in (
        _required_list(split_design.get("primary_objective"))
    )
    assert "confidence_ece_proxy_mean_not_meaningfully_worse" in (
        _required_list(exclude_design.get("safety_floor"))
    )
    assert "turn_capture_rate_mean_not_meaningfully_lower" in (
        _required_list(split_design.get("safety_floor"))
    )
    assert all(
        (row.get("formal_consumers") or []) == []
        for row in before_after_design_rows
        if isinstance(row, dict)
    )
    assert all(
        row.get("ready_for_shadow_spec") is False
        for row in before_after_design_rows
        if isinstance(row, dict)
    )
    assert all(
        row.get("ready_for_formal_promotion") is False
        for row in before_after_design_rows
        if isinstance(row, dict)
    )
    exclusion_readout = _required_dict(
        exclusion_review.get("validation_only_exclusion_candidate_readout")
    )
    assert (
        exclusion_readout.get("candidate_id")
        == "exclude_medium_low_confidence_boundary_from_resampling"
    )
    assert exclusion_readout.get("apply_path") == "readonly_or_zero_behavior"
    assert exclusion_readout.get("facts_only") is True
    assert exclusion_readout.get("classification_uses_future_data") is False
    assert exclusion_readout.get("future_fields_usage") == "validation_only"
    assert exclusion_readout.get("formal_consumers") == []
    assert exclusion_readout.get("ready_for_shadow_spec") is False
    assert exclusion_readout.get("ready_for_formal_promotion") is False
    readout_summary = _required_dict(exclusion_readout.get("readout_summary"))
    assert readout_summary.get("flat_rate_ece_available") is False
    assert readout_summary.get("ready_for_shadow_spec") is False
    metric_delta_rows = _required_dict_rows(exclusion_readout.get("metric_delta_rows"))
    assert {
        "medium_volatility_boundary_share",
        "semantic_mismatch_rate",
        "low_confidence_rate",
        "top2_margin_mean",
        "short_state_run_rate",
        "turn_overlap_rate",
    } <= {row.get("metric_id") for row in metric_delta_rows if isinstance(row, dict)}
    assert "training_sample_filter" in _required_list(exclusion_readout.get("must_not_read_as"))
    shadow_entry_gate = _required_dict(exclusion_review.get("shadow_spec_entry_gate_read"))
    assert shadow_entry_gate.get("status") in {
        "ready_for_shadow_spec_review_with_training_blockers",
        "no_data",
    }
    assert shadow_entry_gate.get("apply_path") == "readonly_or_zero_behavior"
    assert shadow_entry_gate.get("facts_only") is True
    assert isinstance(shadow_entry_gate.get("local_boundary_evidence_ready"), bool)
    assert isinstance(shadow_entry_gate.get("full_model_validation_ready"), bool)
    assert shadow_entry_gate.get("recommended_policy") == (
        "split_or_exclude_before_any_future_weighting"
    )
    assert shadow_entry_gate.get("primary_do_not_repeat") == "boundary_resampling_proxy"
    assert (
        "medium_volatility_semantic_mismatch_low_confidence_boundary"
        in _required_list(shadow_entry_gate.get("exclude_from_resampling_rule_ids"))
    )
    assert (
        "downward_trend_probability_boundary"
        in _required_list(shadow_entry_gate.get("split_before_weighting_rule_ids"))
    )
    assert shadow_entry_gate.get("blocked_from_shadow_spec_reason") in {
        "none_shadow_spec_review_ready_training_still_blocked",
        "no_boundary_rows",
    }
    assert isinstance(shadow_entry_gate.get("ready_for_shadow_spec"), bool)
    assert isinstance(shadow_entry_gate.get("ready_for_shadow_spec_review"), bool)
    assert shadow_entry_gate.get("ready_for_training_run") is False
    assert shadow_entry_gate.get("ready_for_formal_promotion") is False
    assert shadow_entry_gate.get("formal_consumers") == []
    evidence_read = _required_dict(shadow_entry_gate.get("candidate_no_write_evidence_read"))
    assert evidence_read.get("candidate_id") == "split_downward_trend_boundary_before_weighting"
    assert evidence_read.get("formal_latest_written") is False
    assert evidence_read.get("formal_consumers") == []
    training_blockers = _required_list(shadow_entry_gate.get("training_blockers"))
    if shadow_entry_gate.get("status") == "no_data":
        assert "no_boundary_rows" in training_blockers
    else:
        assert "000300_SH_local_ece_proxy_still_worse_than_baseline" in training_blockers
    required_metrics = set(_required_list(shadow_entry_gate.get("required_full_model_metrics")))
    assert {
        "probability_flat_distribution_rate_mean",
        "confidence_ece_proxy_mean",
        "probability_top2_margin_mean",
        "turn_capture_rate_mean",
    } <= required_metrics
    gate_acceptance = _required_dict(shadow_entry_gate.get("acceptance_policy"))
    assert (
        gate_acceptance.get("policy_version")
        == "full_model_no_write_main_goal_plus_safety_floor_v1"
    )
    primary_objective = _required_dict(gate_acceptance.get("primary_objective"))
    assert "probability_flat_distribution_rate_mean_lower" in (
        _required_list(primary_objective.get("any_of"))
    )
    assert "probability_top2_margin_mean_higher" in (
        _required_list(primary_objective.get("any_of"))
    )
    assert "confidence_ece_proxy_mean_not_meaningfully_worse" in (
        _required_list(gate_acceptance.get("safety_floor"))
    )
    assert "turn_capture_rate_mean_not_meaningfully_lower" in (
        _required_list(gate_acceptance.get("safety_floor"))
    )
    assert "all_metrics_improve_in_same_run" in (
        _required_list(gate_acceptance.get("explicitly_not_required"))
    )
    pass_conditions = set(_required_list(shadow_entry_gate.get("pass_conditions")))
    assert "primary_objective_met_flat_rate_lower_or_top2_margin_higher" in pass_conditions
    assert "confidence_ece_proxy_mean_not_meaningfully_worse" in pass_conditions
    assert "turn_capture_rate_mean_not_meaningfully_lower" in pass_conditions
    shadow_entry_gate_must_not_read_as = _required_list(
        shadow_entry_gate.get("must_not_read_as")
    )
    assert "training_sample_filter" in shadow_entry_gate_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in shadow_entry_gate_must_not_read_as
    negative = _required_dict(exclusion_review.get("failed_shadow_negative_control"))
    assert negative.get("failed_candidate") == "probability_flatness_penalty_v1"
    exclusion_design_read = _required_dict(exclusion_review.get("design_read"))
    assert exclusion_design_read.get("recommended_policy") == "split_or_exclude_before_any_future_weighting"
    assert (
        "medium_volatility_semantic_mismatch_low_confidence_boundary"
        in _required_list(exclusion_design_read.get("exclude_from_resampling_rule_ids"))
    )
    assert exclusion_design_read.get("ready_for_training_change") is False
    assert exclusion_design_read.get("ready_for_candidate_artifact_write") is False
    exclusion_review_must_not_read_as = _required_list(exclusion_review.get("must_not_read_as"))
    assert "training_sample_weight_change" in exclusion_review_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in exclusion_review_must_not_read_as
    method_review = _required_dict(out.get("four_weak_axis_evaluation_method_review"))
    assert (
        method_review.get("review_version")
        == "market_env_four_weak_axis_evaluation_method_review_v1"
    )
    assert method_review.get("apply_path") == "readonly_or_zero_behavior"
    assert method_review.get("facts_only") is True
    assert method_review.get("formal_consumers") == []
    assert method_review.get("ready_for_formal_promotion") is False
    method_axis_ids = {
        row.get("axis_id")
        for row in _required_dict_rows(method_review.get("axis_method_rows"))
    }
    assert {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    } <= method_axis_ids
    uncertainty = _required_dict(method_review.get("confidence_uncertainty_read"))
    assert uncertainty.get("low_confidence_can_be_correct") is True
    assert method_review.get("partial_redesign_supported") is True
    assert "rl_observation_change" in _required_list(method_review.get("must_not_read_as"))
    model_label_design = _required_dict(out.get("market_env_model_label_repair_design_review"))
    assert (
        model_label_design.get("review_version")
        == "market_env_model_label_repair_design_review_v1"
    )
    assert model_label_design.get("apply_path") == "readonly_or_zero_behavior"
    assert model_label_design.get("facts_only") is True
    assert model_label_design.get("formal_consumers") == []
    assert model_label_design.get("ready_for_formal_promotion") is False
    source_reviews = _required_dict(model_label_design.get("source_reviews"))
    assert (
        source_reviews.get("market_env_four_axis_boundary_candidate_review")
        == "market_env_four_axis_boundary_candidate_review_v1"
    )
    governance = _required_dict(model_label_design.get("model_governance_read"))
    assert governance.get("model_family_current") == "market_env_kmeans_transformer_v1"
    assert governance.get("active_profile_current") == "index_core_v5"
    assert governance.get("current_formal_consumers_changed") is False
    assert "new_candidate_label_version" in (
        _required_list(governance.get("version_tracking_required_before_any_training"))
    )
    problem = _required_dict(model_label_design.get("current_problem_statement"))
    assert problem.get("non_model_prediction_source_is_rootcause") is False
    assert problem.get("trace_missing_is_rootcause") is False
    candidate_design = _required_dict(model_label_design.get("candidate_design"))
    assert candidate_design.get("training_change_allowed_now") is False
    assert candidate_design.get("legacy_label_change_allowed_now") is False
    assert (
        candidate_design.get("confidence_calibration_version_draft")
        == "market_env_confidence_calibration_candidate_v1_readonly"
    )
    small_repair = _required_dict(
        model_label_design.get("probability_flatness_confidence_small_repair_candidate")
    )
    assert (
        small_repair.get("candidate_version")
        == "market_env_probability_flatness_confidence_small_repair_candidate_v1_readonly"
    )
    assert small_repair.get("apply_path") == "readonly_or_zero_behavior"
    assert small_repair.get("facts_only") is True
    failed_shadow = _required_dict(small_repair.get("current_failed_shadow_candidate_read"))
    assert failed_shadow.get("must_use_as_negative_control") is True
    assert failed_shadow.get("last_promotion_recommendation") == "stop_current_candidate"
    repair_scope = _required_dict(small_repair.get("small_repair_scope"))
    assert repair_scope.get("training_run_allowed_now") is False
    assert repair_scope.get("legacy_label_change_allowed_now") is False
    assert repair_scope.get("feature_profile_change_allowed_now") is False
    transition_alignment = _required_dict(
        small_repair.get("transition_false_positive_target_alignment_read")
    )
    assert transition_alignment.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_alignment.get("facts_only") is True
    assert transition_alignment.get("status") in {
        "aligned_with_probability_boundary_rootcause",
        "waiting_for_transition_probability_boundary_evidence",
    }
    _required_list(transition_alignment.get("target_alignment_rows"))
    assert transition_alignment.get("formal_consumers") == []
    assert transition_alignment.get("ready_for_training_run") is False
    assert transition_alignment.get("ready_for_formal_promotion") is False
    transition_alignment_must_not_read_as = _required_list(
        transition_alignment.get("must_not_read_as")
    )
    assert "model_training_run" in transition_alignment_must_not_read_as
    assert "trading_decision_change" in transition_alignment_must_not_read_as
    acceptance_policy = _required_dict(small_repair.get("acceptance_policy"))
    assert acceptance_policy.get("policy_version") == "small_repair_tradeoff_policy_v1_readonly"
    primary_objective = _required_dict(acceptance_policy.get("primary_objective"))
    assert primary_objective.get("metric_id") == "probability_flat_distribution_rate_mean"
    assert primary_objective.get("direction") == "decrease_preferred"
    safety_metric_ids = {
        row.get("metric_id")
        for row in _required_dict_rows(acceptance_policy.get("safety_guardrails"))
    }
    assert "confidence_ece_proxy_mean" in safety_metric_ids
    assert "turn_capture_rate_mean" in safety_metric_ids
    assert acceptance_policy.get("allowed_tradeoffs")
    assert acceptance_policy.get("stop_conditions")
    absorbed = _required_dict(acceptance_policy.get("absorbed_prior_results"))
    assert "positive_signal_from_four_axis_shadow_replay" in absorbed
    assert "negative_control_from_shadow_validation" in absorbed
    objective_terms = {
        row.get("term_id")
        for row in _required_dict_rows(acceptance_policy.get("candidate_objective_terms"))
    }
    assert "flat_distribution_penalty" in objective_terms
    assert "top2_margin_floor_reward" in objective_terms
    assert "ece_safety_penalty" in objective_terms
    assert "all_metrics_improve_in_same_run" not in (
        _required_list(acceptance_policy.get("stop_conditions"))
    )
    future_gate = _required_dict(acceptance_policy.get("future_shadow_run_gate"))
    assert future_gate.get("ready_for_training_run") is False
    assert (
        acceptance_policy.get("thresholds_are")
        == "soft_design_thresholds_not_formal_promotion_gates"
    )
    flat_band = _required_dict(acceptance_policy.get("noise_band_for_flat_rate_delta"))
    assert flat_band.get("noise_band_abs") == 0.01
    assert flat_band.get("clear_improvement_delta_lte") == -0.02
    worsening = _required_dict(
        acceptance_policy.get("large_worsening_threshold_for_ece_and_turn_capture")
    )
    ece_threshold = _required_dict(worsening.get("confidence_ece_proxy_mean"))
    turn_threshold = _required_dict(worsening.get("turn_capture_rate_mean"))
    assert ece_threshold.get("large_worsening_delta_gte") == 0.02
    assert turn_threshold.get("large_worsening_delta_lte") == -0.02
    assert "probability_flatness_penalty_design_readonly" not in small_repair
    assert "threshold_policy_readonly" not in acceptance_policy
    assert small_repair.get("formal_consumers") == []
    assert small_repair.get("ready_for_training_run") is False
    assert small_repair.get("ready_for_formal_promotion") is False
    small_repair_must_not_read_as = _required_list(small_repair.get("must_not_read_as"))
    assert "model_training_run" in small_repair_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in small_repair_must_not_read_as
    artifact_contract = _required_dict(model_label_design.get("artifact_contract_draft"))
    assert artifact_contract.get("write_policy") == "no_write_design_only"
    assert artifact_contract.get("formal_latest_written") is False
    assert artifact_contract.get("formal_history_written") is False
    assert artifact_contract.get("formal_manifest_written") is False
    model_readiness = _required_dict(model_label_design.get("readiness"))
    assert model_readiness.get("ready_for_training_run") is False
    assert model_readiness.get("ready_for_formal_promotion") is False
    model_label_must_not_read_as = _required_list(model_label_design.get("must_not_read_as"))
    assert "model_training_run" in model_label_must_not_read_as
    assert "formal_latest_history_manifest_written" in model_label_must_not_read_as
    assert "rl_observation_space_change" in model_label_must_not_read_as
    assert "team_gate_or_position_sizing_signal" in model_label_must_not_read_as
    shadow_training_spec = _required_dict(out.get("market_env_shadow_training_spec_review"))
    assert (
        shadow_training_spec.get("review_version")
        == "market_env_shadow_training_spec_review_v1"
    )
    assert shadow_training_spec.get("apply_path") == "readonly_or_zero_behavior"
    assert shadow_training_spec.get("facts_only") is True
    assert shadow_training_spec.get("formal_consumers") == []
    assert shadow_training_spec.get("ready_for_formal_promotion") is False
    shadow_spec = _required_dict(shadow_training_spec.get("shadow_training_spec"))
    assert shadow_spec.get("training_run_allowed_now") is False
    assert shadow_spec.get("trigger_policy") == "manual_explicit_approval_required"
    candidate_versions = _required_dict(shadow_spec.get("candidate_versions"))
    assert (
        candidate_versions.get("candidate_label_version")
        == "market_env_low_volatility_rebuild_candidate_v1_readonly"
    )
    assert (
        candidate_versions.get("candidate_manifest_schema_version")
        == "market_env_shadow_training_manifest_v1_readonly"
    )
    data_policy = _required_dict(shadow_training_spec.get("data_isolation_policy"))
    assert data_policy.get("write_policy") == "no_write_in_spec_review"
    assert "runtime_data/market_env_model_active_pointer.json" in (
        _required_list(data_policy.get("must_not_write_paths"))
    )
    candidate_artifact = _required_dict(shadow_training_spec.get("candidate_artifact_contract"))
    assert candidate_artifact.get("formal_latest_written") is False
    assert candidate_artifact.get("formal_history_written") is False
    assert candidate_artifact.get("formal_manifest_written") is False
    assert candidate_artifact.get("candidate_artifact_written_now") is False
    shadow_validation = _required_dict(shadow_training_spec.get("shadow_validation_plan"))
    assert "active_pointer_unchanged" in (
        _required_list(shadow_validation.get("safety_metrics"))
    )
    preflight = _required_dict(shadow_training_spec.get("shadow_run_preflight_readiness"))
    assert (
        preflight.get("review_version")
        == "market_env_shadow_run_preflight_readiness_v1"
    )
    assert preflight.get("apply_path") == "readonly_or_zero_behavior"
    assert preflight.get("facts_only") is True
    preflight_check_rows = _required_dict_rows(preflight.get("checks"))
    preflight_checks = {
        row.get("check_id"): row.get("passed")
        for row in preflight_check_rows
    }
    assert isinstance(preflight_checks.get("flatness_acceptance_policy_ready"), bool)
    assert preflight_checks.get("soft_threshold_policy_defined") is True
    assert preflight_checks.get("failed_shadow_negative_control_locked") is True
    transition_alignment_check = _required_dict(next(
        row
        for row in preflight_check_rows
        if row.get("check_id") == "transition_false_positive_rootcause_aligned"
    ))
    assert isinstance(transition_alignment_check.get("passed"), bool)
    assert isinstance(
        transition_alignment_check.get("candidate_targets_cover_rootcause"),
        bool,
    )
    assert preflight_checks.get("training_still_blocked") is True
    assert isinstance(preflight_checks.get("boundary_shadow_spec_gate_review_ready"), bool)
    assert isinstance(
        preflight_checks.get("boundary_gate_training_blockers_preserved"),
        bool,
    )
    assert preflight_checks.get("candidate_implementation_ready") is True
    assert "transition_rootcause_alignment_check" not in preflight
    boundary_gate_read = _required_dict(preflight.get("boundary_shadow_spec_gate_read"))
    assert isinstance(boundary_gate_read.get("ready_for_shadow_spec_review"), bool)
    assert boundary_gate_read.get("ready_for_training_run") is False
    _required_list(boundary_gate_read.get("training_blockers"))
    evidence_read = _required_dict(boundary_gate_read.get("candidate_no_write_evidence_read"))
    assert evidence_read.get("formal_latest_written") is False
    assert evidence_read.get("formal_consumers") == []
    candidate_impl = _required_dict(preflight.get("candidate_implementation_readiness"))
    assert candidate_impl.get("candidate_implementation_ready") is True
    assert candidate_impl.get("candidate_objective") == "direction_axis_kline_label_mapping_v1"
    assert (
        candidate_impl.get("implementation_kind")
        == "shadow_only_direction_axis_label_mapping"
    )
    assert (
        candidate_impl.get("blocking_reason") == "manual_shadow_run_not_started"
    )
    assert "candidate_label_mapping_policy" in (
        _required_list(candidate_impl.get("implemented_change_surfaces"))
    )
    if preflight.get("design_prereqs_ready") is True:
        assert preflight.get("status") == "manual_shadow_run_approval_prereqs_ready"
    else:
        assert preflight.get("status") == "blocked_before_manual_shadow_run_approval"
    assert preflight.get("design_ready_for_manual_shadow_run_approval") is bool(
        preflight.get("design_prereqs_ready") is True
    )
    assert preflight.get("ready_for_training_run") is False
    assert preflight.get("ready_for_candidate_artifact_write") is False
    assert preflight.get("ready_for_formal_promotion") is False
    assert preflight.get("formal_consumers") == []
    command_draft = _required_dict(preflight.get("manual_shadow_run_command_draft"))
    assert command_draft.get("container") == "scheduler_iofast"
    assert "direction_axis_kline_label_mapping_v1" in str(command_draft.get("cmd") or "")
    assert "user_explicit_approval" in (
        _required_list(preflight.get("required_before_any_shadow_run"))
    )
    assert "explicit_candidate_objective_direction_axis_kline_label_mapping_v1" in (
        _required_list(preflight.get("required_before_any_shadow_run"))
    )
    assert "model_training_run" in _required_list(preflight.get("must_not_read_as"))
    shadow_readiness = _required_dict(shadow_training_spec.get("readiness"))
    assert shadow_readiness.get("ready_for_training_run") is False
    assert shadow_readiness.get("ready_for_candidate_artifact_write") is False
    assert "candidate_artifact_written" in _required_list(
        shadow_training_spec.get("must_not_read_as")
    )
    consistency = _required_dict(out.get("market_env_input_probability_consistency_review"))
    assert (
        consistency.get("review_version")
        == "market_env_input_probability_consistency_review_v1"
    )
    assert consistency.get("apply_path") == "readonly_or_zero_behavior"
    assert consistency.get("facts_only") is True
    assert consistency.get("formal_consumers") == []
    assert consistency.get("ready_for_formal_promotion") is False
    lineage = _required_dict(consistency.get("input_data_lineage"))
    assert lineage.get("raw_data_type") == "local_index_daily_ohlcv"
    assert lineage.get("model_input_type") == "engineered_features_from_ohlcv"
    probability_contract = _required_dict(consistency.get("probability_state_contract_read"))
    assert probability_contract.get("model_outputs_probability_distribution") is True
    downstream = _required_dict(consistency.get("downstream_consumption_read"))
    assert downstream.get("formal_rl_reads_full_probability_vector") is True
    formal_d1_market_env_features = _required_list(
        downstream.get("formal_d1_market_env_features")
    )
    assert "market_env_prob_trend_up" in formal_d1_market_env_features
    assert "removed_legacy_market_env_numeric_field" not in formal_d1_market_env_features
    assert "formal_probability_vector_observation_added" in _required_list(
        consistency.get("must_not_read_as")
    )
    axis_probability_contract = _required_dict(
        out.get("market_env_axis_probability_contract_design_review")
    )
    assert (
        axis_probability_contract.get("review_version")
        == "market_env_axis_probability_contract_design_review_v1"
    )
    assert axis_probability_contract.get("apply_path") == "readonly_or_zero_behavior"
    assert axis_probability_contract.get("facts_only") is True
    assert axis_probability_contract.get("formal_consumers") == []
    assert axis_probability_contract.get("ready_for_formal_promotion") is False
    dual_read = _required_dict(axis_probability_contract.get("current_dual_expression_read"))
    assert dual_read.get("has_two_expressions") is True
    assert dual_read.get("same_model_family") is True
    canonical = _required_dict(axis_probability_contract.get("canonical_contract_direction"))
    assert (
        canonical.get("recommended_canonical_state")
        == "probability_distribution_plus_five_axis_facts"
    )
    assert (
        canonical.get("derived_compatibility_view")
        == "probability_top1_label_single_label_summary"
    )
    assert canonical.get("legacy_compatibility_alias") == "market_environment_single_label_summary"
    impact = _required_dict(axis_probability_contract.get("migration_impact_read"))
    assert impact.get("impact_level") == "high"
    assert "removed_legacy_market_env_numeric_contract" in (
        _required_list(impact.get("directly_impacted_contracts"))
    )
    assert "formal_rl_observation_space" in (
        _required_list(impact.get("must_keep_unchanged_now"))
    )
    axis_probability_must_not_read_as = _required_list(
        axis_probability_contract.get("must_not_read_as")
    )
    assert "rl_observation_space_change" in axis_probability_must_not_read_as
    assert "daily_facts_schema_change" in axis_probability_must_not_read_as
    assert "lgbm_feature_schema_change" in axis_probability_must_not_read_as
    probability_rows = _required_dict(
        out.get("market_env_probability_observation_candidate_rows_review")
    )
    assert (
        probability_rows.get("review_version")
        == "market_env_probability_observation_candidate_rows_review_v1"
    )
    assert probability_rows.get("apply_path") == "readonly_or_zero_behavior"
    assert probability_rows.get("facts_only") is True
    assert probability_rows.get("formal_consumers") == []
    assert probability_rows.get("ready_for_formal_promotion") is False
    candidate_contract = _required_dict(probability_rows.get("candidate_contract"))
    assert candidate_contract.get("primary_input_family") == "probability_market_state"
    assert candidate_contract.get("formal_schema_change") is False
    coverage = _required_dict(probability_rows.get("coverage_read"))
    assert coverage.get("parsed_probability_count") == coverage.get("row_count_total")
    rows = _required_dict_rows(probability_rows.get("sample_rows"))
    assert rows
    first_row = rows[0]
    assert "probability_distribution" in first_row
    assert "five_axis_candidate_facts" in first_row
    legacy = _required_dict(first_row.get("legacy_label_for_comparison_only"))
    assert "market_environment" not in legacy
    assert legacy.get("legacy_label_must_not_be_primary_input") is True
    legacy_usage = _required_dict(probability_rows.get("legacy_label_usage"))
    assert legacy_usage.get("probability_top1_label_used_for_validation_comparison") is True
    assert "market_environment_kept_for_comparison_only" not in legacy_usage
    assert legacy_usage.get("legacy_label_kept_for_comparison_only") is True
    probability_rows_must_not_read_as = _required_list(probability_rows.get("must_not_read_as"))
    assert "rl_observation_space_change" in probability_rows_must_not_read_as
    assert "lgbm_feature_schema_change" in probability_rows_must_not_read_as
    ablation_design = _required_dict(
        out.get("market_env_probability_vs_label_offline_ablation_design_review")
    )
    assert (
        ablation_design.get("review_version")
        == "market_env_probability_vs_label_offline_ablation_design_review_v1"
    )
    assert ablation_design.get("apply_path") == "readonly_or_zero_behavior"
    assert ablation_design.get("facts_only") is True
    assert ablation_design.get("formal_consumers") == []
    assert ablation_design.get("ready_for_formal_promotion") is False
    contracts = _required_dict(ablation_design.get("comparison_contracts"))
    assert contracts.get("baseline_contract_id") == "current_d1_market_env_6_field_label_contract"
    assert contracts.get("candidate_contract_id") == "probability_distribution_plus_five_axis_facts_candidate"
    assert "removed_legacy_market_env_numeric_field" in _required_list(
        contracts.get("baseline_fields")
    )
    assert "market_env_probability_distribution" in (
        _required_list(contracts.get("candidate_field_families"))
    )
    main_goal = _required_dict(ablation_design.get("main_axis_goal"))
    assert main_goal.get("not_a_profit_gate") is True
    assert set(_required_list(main_goal.get("target_axes"))) == {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    }
    safety = _required_dict(ablation_design.get("safety_floor"))
    assert safety.get("must_not_require_all_metrics_improve_at_once") is True
    ablation_readiness = _required_dict(ablation_design.get("data_readiness"))
    assert ablation_readiness.get("ready_for_offline_ablation_design") is True
    promotion = _required_dict(ablation_design.get("promotion_gate_read"))
    assert promotion.get("ready_to_run_training") is False
    assert promotion.get("ready_to_change_formal_schema") is False
    ablation_design_must_not_read_as = _required_list(ablation_design.get("must_not_read_as"))
    assert "offline_training_run_started" in ablation_design_must_not_read_as
    assert "candidate_dataset_written" in ablation_design_must_not_read_as
    assert "rl_observation_space_change" in ablation_design_must_not_read_as
    ablation_readout = _required_dict(
        out.get("market_env_probability_vs_label_offline_ablation_readout_review")
    )
    assert (
        ablation_readout.get("review_version")
        == "market_env_probability_vs_label_offline_ablation_readout_review_v1"
    )
    assert ablation_readout.get("apply_path") == "readonly_or_zero_behavior"
    assert ablation_readout.get("facts_only") is True
    assert ablation_readout.get("formal_consumers") == []
    assert ablation_readout.get("ready_for_formal_promotion") is False
    baseline_metrics = _required_dict(ablation_readout.get("baseline_probability_top1_metrics"))
    assert baseline_metrics == _required_dict(ablation_readout.get("baseline_label_metrics"))
    candidate_metrics = _required_dict(ablation_readout.get("candidate_probability_metrics"))
    assert baseline_metrics.get("sample_count")
    assert candidate_metrics.get("sample_count")
    assert "semantic_mismatch_rate" in baseline_metrics
    assert "semantic_mismatch_rate" in candidate_metrics
    assert "top2_margin_mean" in candidate_metrics
    delta_rows = _required_dict_rows(ablation_readout.get("metric_delta_rows"))
    assert delta_rows
    assert {
        "semantic_mismatch_rate",
        "medium_volatility_mismatch_rate",
        "short_run_le_2d_rate",
        "flip_rate",
    } <= {str(row.get("metric_id") or "") for row in delta_rows}
    verdict = _required_dict(ablation_readout.get("verdict"))
    assert verdict.get("readout_is_formal_ablation_result") is False
    ablation_readout_must_not_read_as = _required_list(ablation_readout.get("must_not_read_as"))
    assert "formal_ablation_result" in ablation_readout_must_not_read_as
    assert "candidate_dataset_written" in ablation_readout_must_not_read_as
    assert "rl_observation_space_change" in ablation_readout_must_not_read_as
    migration_audit = _required_dict(
        out.get("probability_market_unification_migration_audit_review")
    )
    assert (
        migration_audit.get("review_version")
        == "probability_market_unification_migration_audit_review_v1"
    )
    assert migration_audit.get("apply_path") == "readonly_or_zero_behavior"
    assert migration_audit.get("facts_only") is True
    assert migration_audit.get("formal_consumers") == []
    assert migration_audit.get("ready_for_formal_promotion") is False
    target_contract = _required_dict(migration_audit.get("target_contract"))
    assert target_contract.get("canonical_market_state") == "probability_distribution"
    assert target_contract.get("legacy_label_role") == "rollback_history_validation_compatibility_after_formal_consumers_migrated"
    legacy_label_consumers = _required_list(migration_audit.get("active_legacy_label_consumers"))
    assert legacy_label_consumers == []
    batches = _required_dict_rows(migration_audit.get("deletion_batches"))
    assert any(
        item.get("batch_id") == "batch_0_wording_cleanup_only"
        and item.get("can_start_now") is True
        for item in batches
    )
    assert any(
        item.get("batch_id") == "batch_4_physical_delete_label_contracts"
        and item.get("can_start_now") is True
        for item in batches
    )
    blockers = _required_dict(migration_audit.get("migration_blockers"))
    assert blockers.get("can_delete_label_contracts_now") is True
    assert blockers.get("can_remove_removed_legacy_market_env_numeric_field_now") is True
    assert blockers.get("can_remove_market_environment_text_from_daily_facts_now") is True
    closure = _required_dict(migration_audit.get("unification_closure_audit"))
    assert (
        closure.get("status")
        == "probability_expression_contract_unified_label_text_deletion_ready"
    )
    assert closure.get("expression_contract_unified") is True
    assert closure.get("formal_consumers_migrated") is True
    assert closure.get("physical_label_fields_deleted") is True
    assert closure.get("legacy_numeric_fields_deleted") is True
    assert closure.get("formal_text_readouts_migrated") is True
    assert closure.get("validation_history_comparators_migrated") is True
    alias_closure = _required_dict(
        closure.get("validation_only_legacy_alias_closure_checklist")
    )
    assert alias_closure.get("status") == "passed"
    assert alias_closure.get("all_checks_passed") is True
    alias_closure_rows = _required_dict_rows(alias_closure.get("check_rows"))
    alias_closure_ids = {str(row.get("check_id") or "") for row in alias_closure_rows}
    assert {
        "canonical_probability_top1_read_defined",
        "legacy_market_environment_fields_physically_deleted",
        "formal_consumers_not_using_legacy_text_label",
        "no_behavior_or_training_change",
        "physical_deletion_executed",
    }.issubset(alias_closure_ids)
    assert all(row.get("passed") is True for row in alias_closure_rows)
    assert "continue deleting remaining validation-only alias payloads" in (
        str(alias_closure.get("recommended_next_step") or "")
    )
    alias_policy = _required_dict(closure.get("validation_internal_label_alias_policy"))
    assert alias_policy.get("canonical_internal_column") == "probability_top1_label"
    assert alias_policy.get("compatibility_alias_column") is None
    assert alias_policy.get("legacy_text_copy_column") is None
    assert alias_policy.get("upstream_market_environment_required") is False
    assert "formal_consumer_input" in _required_list(alias_policy.get("must_not_read_as"))
    assert closure.get("ready_to_resume_five_axis_improvement") is True
    assert closure.get("ready_to_migrate_formal_consumers") is False
    assert closure.get("ready_to_delete_label_fields") is True
    production = _required_dict(closure.get("probability_production_readiness"))
    assert production.get("daily_facts_probability_column") == "market_env_probability_distribution_json"
    assert production.get("must_reuse_existing_daily_facts") is True
    assert production.get("must_not_recompute_second_market_env") is True
    label_order = _required_dict(closure.get("probability_label_order_contract"))
    assert label_order.get("status") == "contract_defined_readonly"
    assert label_order.get("label_order") == [
        "high_volatility",
        "low_volatility",
        "trend_up",
        "trend_down",
        "neutral",
    ]
    assert label_order.get("manifest_field") == "market_env_probability_label_order"
    missing_policy = _required_dict(closure.get("probability_missing_policy_contract"))
    assert missing_policy.get("status") == "contract_defined_readonly"
    assert missing_policy.get("silent_label_fallback_allowed") is False
    assert missing_policy.get("explicit_missing_status") == "probability_distribution_missing"
    assert "probability_missing_policy_id" in (
        _required_list(missing_policy.get("minimum_required_consumer_trace_fields"))
    )
    trace_contract = _required_dict(closure.get("probability_manifest_readout_trace_contract"))
    assert trace_contract.get("status") == "contract_defined_readonly"
    assert trace_contract.get("contract_id") == "market_env_probability_manifest_readout_trace_v1"
    assert trace_contract.get("formal_manifest_written_now") is False
    assert trace_contract.get("formal_readout_written_now") is False
    assert "probability_distribution_source_column" in (
        _required_list(trace_contract.get("required_trace_fields"))
    )
    assert "market_env_probability_label_order" in (
        _required_list(trace_contract.get("required_trace_fields"))
    )
    assert "probability_label_order_contract_defined_readonly" in (
        _required_list(closure.get("closed_contract_items"))
    )
    assert "probability_manifest_readout_trace_contract_defined_readonly" in (
        _required_list(closure.get("closed_contract_items"))
    )
    consumer_audit = _required_dict(closure.get("legacy_consumer_migration_audit"))
    assert (
        consumer_audit.get("status")
        == "legacy_numeric_formal_text_and_validation_consumers_migrated"
    )
    consumer_rows = _required_dict_rows(consumer_audit.get("consumer_rows"))
    assert len(consumer_rows) == 5
    assert all(row.get("can_mark_legacy_now") is True for row in consumer_rows)
    assert all(row.get("can_migrate_now") is True for row in consumer_rows)
    assert all(
        row.get("legacy_marking_status") == "legacy_compatibility_marked_readonly"
        for row in consumer_rows
    )
    assert any(row.get("consumer_id") == "d1_rl_observation_contract" for row in consumer_rows)
    assert any(row.get("consumer_id") == "lgbm_training_feature_columns" for row in consumer_rows)
    consumer_summary = _required_dict(consumer_audit.get("summary"))
    assert consumer_summary.get("can_mark_legacy_count") == 5
    assert consumer_summary.get("legacy_marked_count") == 5
    assert consumer_summary.get("can_migrate_now_count") == 5
    assert (
        consumer_summary.get("current_action")
        == "legacy_numeric_and_text_label_deletion_ready_after_docker_verification"
    )
    legacy_marking = _required_dict(closure.get("legacy_compatibility_marking_contract"))
    assert legacy_marking.get("status") == "legacy_compatibility_marked_readonly"
    assert legacy_marking.get("behavior_change") is False
    assert legacy_marking.get("formal_consumer_migration") is True
    assert legacy_marking.get("field_deletion_allowed") is True
    assert "d1_rl_observation_contract" in (
        _required_list(legacy_marking.get("marked_consumer_ids"))
    )
    assert "legacy_compatibility_marking_contract_defined_readonly" in (
        _required_list(closure.get("closed_contract_items"))
    )
    assert closure.get("next_unification_action") == (
        "physically remove remaining market_environment text label output after Docker boundary verification"
    )
    migration_design = _required_dict(
        closure.get("formal_consumer_migration_and_label_deletion_design")
    )
    assert (
        migration_design.get("status")
        == "formal_consumer_code_migration_completed_label_text_deletion_ready"
    )
    assert (
        migration_design.get("design_version")
        == "market_env_probability_formal_consumer_migration_and_label_deletion_design_v1"
    )
    assert migration_design.get("ready_to_execute_consumer_migration") is False
    assert migration_design.get("ready_to_delete_label_fields") is True
    target = _required_dict(migration_design.get("target_structure"))
    assert target.get("canonical_market_state") == "probability_distribution"
    assert target.get("required_rollback_target") == "d1_observation_v9_sector13"
    assert "market_env_probability_label_order" in (
        _required_list(target.get("minimum_manifest_fields"))
    )
    sequence = _required_dict_rows(migration_design.get("migration_sequence"))
    assert [row.get("batch_id") for row in sequence] == [
        "batch_2a_rl_observation_probability_schema",
        "batch_2b_lgbm_stock_selection_probability_features",
        "batch_2c_quality_slice_probability_bucket_readout",
        "batch_2d_trading_plan_probability_summary_readout",
        "batch_2e_tests_docs_contract_switch",
    ]
    assert all(row.get("can_execute_now") is False for row in sequence)
    batch_2a = sequence[0]
    assert batch_2a.get("precheck_status") == "schema_design_ready_not_connected"
    assert (
        batch_2a.get("precheck_review_version")
        == "market_env_rl_observation_probability_schema_precheck_v1"
    )
    rl_precheck = _required_dict(
        migration_design.get("rl_observation_probability_schema_precheck")
    )
    assert (
        rl_precheck.get("review_version")
        == "market_env_rl_observation_probability_schema_precheck_v1"
    )
    assert rl_precheck.get("status") == "schema_design_ready_not_connected"
    assert rl_precheck.get("formal_consumers") == []
    assert rl_precheck.get("ready_for_formal_promotion") is False
    current_contract = _required_dict(rl_precheck.get("current_formal_contract"))
    assert current_contract.get("observation_schema_version") == "d1_observation_v9_sector13"
    assert current_contract.get("market_env_feature_count") == 0
    assert current_contract.get("market_env_fields") == []
    candidate_contract = _required_dict(rl_precheck.get("candidate_contract"))
    assert (
        candidate_contract.get("candidate_observation_schema_version")
        == "d1_observation_v10_marketprob5_axisfacts_candidate"
    )
    assert candidate_contract.get("probability_label_order") == [
        "high_volatility",
        "low_volatility",
        "trend_up",
        "trend_down",
        "neutral",
    ]
    assert "market_env_prob_high_volatility" in (
        _required_list(candidate_contract.get("probability_fields"))
    )
    assert "market_env_probability_top2_margin" in (
        _required_list(candidate_contract.get("probability_diagnostic_fields"))
    )
    assert "market_env_confidence_stability_axis_score_candidate" in (
        _required_list(candidate_contract.get("candidate_axis_fact_fields"))
    )
    assert candidate_contract.get("classification_uses_future_data") is False
    manifest_contract = _required_dict(rl_precheck.get("manifest_contract"))
    assert manifest_contract.get("silent_label_fallback_allowed") is False
    assert "rollback_observation_schema_version" in (
        _required_list(manifest_contract.get("required_fields"))
    )
    rollback_policy = _required_dict(rl_precheck.get("rollback_policy"))
    assert rollback_policy.get("rollback_observation_schema_version") == (
        "d1_observation_v9_sector13"
    )
    execution = _required_dict(rl_precheck.get("execution_readiness"))
    assert execution.get("ready_to_add_runtime_profile") is False
    assert execution.get("ready_to_train_candidate") is False
    assert execution.get("ready_to_switch_formal_rl") is False
    assert "rl_observation_space_changed" in _required_list(rl_precheck.get("must_not_read_as"))
    rl_ablation = _required_dict(
        out.get("rl_observation_probability_vs_legacy_offline_ablation_design_review")
    )
    assert (
        rl_ablation.get("review_version")
        == "rl_observation_probability_vs_legacy_offline_ablation_design_review_v1"
    )
    assert rl_ablation.get("status") == "design_ready_validation_only"
    assert rl_ablation.get("source_export_version") == "rl_observation_probability_candidate_export_v1"
    baseline_contract = _required_dict(rl_ablation.get("baseline_contract"))
    assert baseline_contract.get("observation_schema_version") == "d1_observation_v9_sector13"
    assert baseline_contract.get("market_env_feature_contract") == "removed_legacy_market_env_numeric_contract"
    candidate_contract = _required_dict(rl_ablation.get("candidate_contract"))
    assert candidate_contract.get("observation_schema_version") == (
        "d1_observation_v10_marketprob5_axisfacts_candidate"
    )
    assert candidate_contract.get("feature_count") == 14
    comparison_metrics = _required_dict(rl_ablation.get("comparison_metrics"))
    assert comparison_metrics.get("feature_count_delta") == 14
    assert comparison_metrics.get("probability_label_order_ok") is True
    assert comparison_metrics.get("rollback_ready") is True
    assert {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    } == {
        str(row.get("axis_id"))
        for row in _required_dict_rows(comparison_metrics.get("four_weak_axis_expected_read"))
    }
    safety_floor = _required_dict(rl_ablation.get("safety_floor"))
    assert safety_floor.get("no_runtime_profile") is True
    assert safety_floor.get("no_training_run") is True
    assert safety_floor.get("rollback_observation_schema_version") == "d1_observation_v9_sector13"
    assert rl_ablation.get("formal_consumers") == []
    assert rl_ablation.get("ready_for_runtime_profile") is False
    assert rl_ablation.get("ready_for_training_run") is False
    rl_ablation_must_not_read_as = _required_list(rl_ablation.get("must_not_read_as"))
    assert "training_dataset" in rl_ablation_must_not_read_as
    assert "formal_rl_cutover" in rl_ablation_must_not_read_as
    rl_ablation_readout = _required_dict(
        out.get("rl_observation_probability_vs_legacy_offline_ablation_readout_review")
    )
    assert (
        rl_ablation_readout.get("review_version")
        == "rl_observation_probability_vs_legacy_offline_ablation_readout_review_v1"
    )
    assert rl_ablation_readout.get("status") == "readout_ready_validation_only"
    proxy_metrics = _required_dict(rl_ablation_readout.get("observation_proxy_metrics"))
    assert proxy_metrics.get("coverage_rate") == comparison_metrics.get("coverage_rate")
    assert proxy_metrics.get("feature_count_delta") == 14
    assert proxy_metrics.get("probability_label_order_ok") is True
    assert proxy_metrics.get("rollback_ready") is True
    assert proxy_metrics.get("baseline_sample_count")
    assert proxy_metrics.get("candidate_sample_count")
    assert "candidate_semantic_mismatch_rate" in proxy_metrics
    assert "candidate_top2_margin_mean" in proxy_metrics
    proxy_delta_rows = _required_dict_rows(rl_ablation_readout.get("proxy_metric_delta_rows"))
    assert {
        "semantic_mismatch_rate",
        "medium_volatility_mismatch_rate",
        "short_run_le_2d_rate",
        "flip_rate",
    } <= {str(row.get("metric_id") or "") for row in proxy_delta_rows}
    verdict = _required_dict(rl_ablation_readout.get("verdict"))
    assert verdict.get("readout_is_formal_ablation_result") is False
    assert verdict.get("readout_is_training_dataset") is False
    safety_floor = _required_dict(rl_ablation_readout.get("safety_floor"))
    assert safety_floor.get("no_runtime_profile") is True
    assert safety_floor.get("no_training_run") is True
    assert safety_floor.get("rollback_observation_schema_version") == "d1_observation_v9_sector13"
    assert rl_ablation_readout.get("formal_consumers") == []
    assert rl_ablation_readout.get("ready_for_runtime_profile") is False
    assert rl_ablation_readout.get("ready_for_training_run") is False
    rl_ablation_readout_must_not_read_as = _required_list(
        rl_ablation_readout.get("must_not_read_as")
    )
    assert "formal_ablation_result" in rl_ablation_readout_must_not_read_as
    assert "training_dataset" in rl_ablation_readout_must_not_read_as
    deletion_plan = _required_dict(migration_design.get("physical_deletion_plan"))
    assert (
        deletion_plan.get("status")
        == "legacy_numeric_and_text_label_deletion_ready"
    )
    top_level_migration_design = _required_dict(
        migration_audit.get("formal_consumer_migration_and_label_deletion_design")
    )
    assert top_level_migration_design.get("design_version") == migration_design.get(
        "design_version"
    )
    assert "label_field_deleted" in _required_list(migration_design.get("must_not_read_as"))
    gaps = _required_dict_rows(closure.get("contract_gaps_before_unified_expression"))
    gap_ids = {item.get("gap_id") for item in gaps}
    assert "probability_label_order_not_formalized" not in gap_ids
    assert "probability_missing_policy_not_formalized_for_consumers" not in gap_ids
    assert "market_environment_text_label_still_used_for_validation_history_comparison" not in gap_ids
    assert "manifest_probability_trace_not_required_for_consumers" not in gap_ids
    assert "removed_legacy_market_env_numeric_field" not in (
        _required_list(closure.get("label_fields_to_keep_until_migration"))
    )
    assert "market_environment" not in _required_list(closure.get("label_fields_to_keep_until_migration"))
    assert "five_axis_accuracy_improvement" not in (
        _required_list(closure.get("what_is_deferred_after_unification"))
    )
    assert "five_axis_accuracy_improvement" in (
        _required_list(closure.get("what_can_resume_after_expression_contract_unified"))
    )
    assert "label_contract_deleted" in (
        _required_list(migration_audit.get("must_not_read_as"))
    )
    assert "market_environment_text_label_removed" in (
        _required_list(migration_audit.get("must_not_read_as"))
    )
    assert "active_pointer_change" in (
        _required_list(shadow_training_spec.get("must_not_read_as"))
    )
    assert "team_gate_or_position_sizing_signal" in (
        _required_list(shadow_training_spec.get("must_not_read_as"))
    )
    assert "market_env_training_target_change" in (
        _required_list(medium_design.get("must_not_read_as"))
    )
    assert "rl_observation_space_change" in (
        _required_list(medium_design.get("must_not_read_as"))
    )
    assert "team_gate_or_position_sizing_signal" in (
        _required_list(medium_design.get("must_not_read_as"))
    )
    assert "model_parameter_change" in (
        _required_list(four_axis_candidate.get("must_not_read_as"))
    )
    assert "team_gate_or_position_sizing_signal" in (
        _required_list(four_axis_candidate.get("must_not_read_as"))
    )
    low_vol_tdn = _required_dict(out.get("low_volatility_trend_down_neutral_boundary_review"))
    assert (
        low_vol_tdn.get("review_version")
        == "low_volatility_trend_down_neutral_boundary_review_v1"
    )
    assert low_vol_tdn.get("apply_path") == "readonly_or_zero_behavior"
    assert low_vol_tdn.get("facts_only") is True
    assert low_vol_tdn.get("formal_consumers") == []
    assert low_vol_tdn.get("ready_for_formal_promotion") is False
    assert isinstance(low_vol_tdn.get("by_index"), list)
    low_vol_tdn_profile = _required_dict(low_vol_tdn.get("overall_profile"))
    assert "probability_top1_label_distribution" in low_vol_tdn_profile
    assert "market_environment_distribution" not in low_vol_tdn_profile
    assert "market_environment_distribution_compatibility_alias_of" not in low_vol_tdn_profile
    assert isinstance(low_vol_tdn.get("non_model_prediction_source_policy_read"), dict)
    assert "team_gate_or_position_sizing_signal" in (
        _required_list(low_vol_tdn.get("must_not_read_as"))
    )
    feature_expression = _required_dict(
        out.get("low_volatility_boundary_feature_expression_review")
    )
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
        _required_list(feature_expression.get("must_not_read_as"))
    )
    repair_plan = _required_dict(out.get("low_volatility_trend_label_boundary_repair_plan_review"))
    assert (
        repair_plan.get("review_version")
        == "low_volatility_trend_label_boundary_repair_plan_review_v1"
    )
    assert repair_plan.get("apply_path") == "readonly_or_zero_behavior"
    assert repair_plan.get("facts_only") is True
    assert repair_plan.get("formal_consumers") == []
    assert repair_plan.get("ready_for_formal_promotion") is False
    assert isinstance(repair_plan.get("repair_candidate_rows"), list)
    assert "new_training_label_contract" in _required_list(repair_plan.get("must_not_read_as"))
    downtrend_shadow = _required_dict(
        out.get("low_volatility_downtrend_boundary_shadow_replay_review")
    )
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
        _required_list(downtrend_shadow.get("must_not_read_as"))
    )
    downtrend_rootcause = _required_dict(
        out.get("low_volatility_downtrend_annual_reversal_rootcause_review")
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
        _required_list(downtrend_rootcause.get("must_not_read_as"))
    )
    transition_denoise_consensus = _required_dict(
        transition_consensus.get("denoise_policy_review")
    )
    assert (
        transition_denoise_consensus.get("review_version")
        == "transition_axis_denoise_policy_multi_index_review_v1"
    )
    assert transition_denoise_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert transition_denoise_consensus.get("facts_only") is True
    assert transition_denoise_consensus.get("recommended_readonly_policy")
    assert isinstance(transition_denoise_consensus.get("policies"), list)
    assert "false_positive_rate_delta_vs_raw" in transition_denoise_consensus
    fp_profile_consensus = _required_dict(transition_denoise_consensus.get("false_positive_profile"))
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
    assert "probability_top1_label_distribution" in fp_profile_consensus
    assert "market_environment_distribution" not in fp_profile_consensus
    assert "market_environment_distribution_compatibility_alias_of" not in fp_profile_consensus
    assert "low_confidence_rate_mean" in fp_profile_consensus
    assert isinstance(fp_profile_consensus.get("by_index"), list)
    assert "rl_observation_change" in _required_list(fp_profile_consensus.get("must_not_read_as"))
    low_vol_boundary_consensus = _required_dict(
        transition_denoise_consensus.get("low_volatility_low_confidence_boundary_review")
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
    assert "probability_top1_label_distribution_within_boundary" in low_vol_boundary_consensus
    assert "market_environment_distribution_within_boundary" not in low_vol_boundary_consensus
    assert (
        "market_environment_distribution_within_boundary_compatibility_alias_of"
        not in low_vol_boundary_consensus
    )
    assert "component_counts_within_boundary" in low_vol_boundary_consensus
    assert isinstance(low_vol_boundary_consensus.get("by_index"), list)
    axis_routing_consensus = _required_dict(low_vol_boundary_consensus.get("axis_routing_read"))
    assert axis_routing_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert axis_routing_consensus.get("facts_only") is True
    assert axis_routing_consensus.get("recommended_owner_axis") in {
        "confidence_stability_axis",
        "volatility_axis",
        "trend_axis",
        "transition_axis",
    }
    assert isinstance(axis_routing_consensus.get("candidate_axis_rows"), list)
    assert axis_routing_consensus.get("formal_consumers") == []
    assert axis_routing_consensus.get("ready_for_formal_promotion") is False
    assert "team_gate_or_position_sizing_signal" in (
        _required_list(axis_routing_consensus.get("must_not_read_as"))
    )
    assert "rl_observation_change" in _required_list(low_vol_boundary_consensus.get("must_not_read_as"))
    confirmation_consensus = _required_dict(
        transition_denoise_consensus.get("transition_confirmation_condition_read")
    )
    assert (
        confirmation_consensus.get("read_version")
        == "transition_confirmation_condition_multi_index_read_v1"
    )
    assert confirmation_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert confirmation_consensus.get("facts_only") is True
    assert confirmation_consensus.get("early_warning_policy_id") == "raw_or_v1"
    assert confirmation_consensus.get("recommended_confirmation_policy_id")
    assert isinstance(confirmation_consensus.get("policy_candidate_rows"), list)
    assert confirmation_consensus.get("formal_consumers") == []
    assert confirmation_consensus.get("ready_for_formal_promotion") is False
    confirmation_consensus_tradeoff = _required_dict(
        confirmation_consensus.get("business_tradeoff_read")
    )
    assert "false_positive_rate_delta_vs_raw" in confirmation_consensus_tradeoff
    assert (
        confirmation_consensus_tradeoff.get("keeps_early_warning_as_watchlist_only")
        is True
    )
    assert (
        confirmation_consensus_tradeoff.get("do_not_reduce_position_from_this_read")
        is True
    )
    formal_blocker_consensus = _required_dict(confirmation_consensus.get("formal_blocker_read"))
    assert formal_blocker_consensus.get("status") in {"blocked", "evidence_gap"}
    assert isinstance(formal_blocker_consensus.get("active_blockers"), list)
    assert isinstance(formal_blocker_consensus.get("blocker_rows"), list)
    blocker_consensus_ids = {
        str(item.get("blocker_id") or "")
        for item in _required_dict_rows(formal_blocker_consensus.get("blocker_rows"))
    }
    assert {
        "turn_false_positive_still_high",
        "turn_capture_would_be_too_low",
        "low_volatility_low_confidence_boundary",
        "single_component_noise",
    } <= blocker_consensus_ids
    assert "turn_capture_rate_not_lost" in (
        _required_list(formal_blocker_consensus.get("minimum_business_condition_before_formal"))
    )
    assert "team_gate_or_position_sizing_signal" in (
        _required_list(confirmation_consensus.get("must_not_read_as"))
    )
    assert "rl_observation_change" in _required_list(transition_denoise_consensus.get("must_not_read_as"))
    assert isinstance(transition_consensus.get("by_index"), list)
    assert "rl_observation_change" in _required_list(transition_consensus.get("must_not_read_as"))
    assert "market_env_training_target_change" in _required_list(transition_consensus.get("must_not_read_as"))
    low_vol_boundary_confidence_consensus = _required_dict(
        out.get("low_volatility_boundary_confidence_review")
    )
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
        _required_list(low_vol_boundary_confidence_consensus.get("must_not_read_as"))
    )
    taxonomy_consensus = _required_dict(out.get("low_volatility_taxonomy_consensus_review"))
    assert taxonomy_consensus.get("apply_path") == "readonly_or_zero_behavior"
    assert taxonomy_consensus.get("facts_only") is True
    assert taxonomy_consensus.get("taxonomy_version") == "low_volatility_bucket_taxonomy_v1"
    assert isinstance(taxonomy_consensus.get("class_consensus"), list)
    assert isinstance(taxonomy_consensus.get("by_index"), list)
    assert "uptrend_vs_downtrend_delta" in taxonomy_consensus
    candidate_review = _required_dict(taxonomy_consensus.get("candidate_expression_review"))
    assert candidate_review.get("review_version") == "low_volatility_boundary_candidate_expression_review_v1"
    assert candidate_review.get("apply_path") == "readonly_or_zero_behavior"
    assert candidate_review.get("facts_only") is True
    candidate_ids = {
        str(item.get("candidate_id") or "")
        for item in _required_dict_rows(candidate_review.get("candidates"))
    }
    assert "low_volatility_uptrend_boundary_readonly" in candidate_ids
    assert "low_volatility_downtrend_boundary_readonly" in candidate_ids
    period_stability = _required_dict(candidate_review.get("period_stability_review"))
    assert period_stability.get("period_type") == "calendar_year"
    assert period_stability.get("apply_path") == "readonly_or_zero_behavior"
    assert period_stability.get("facts_only") is True
    assert isinstance(period_stability.get("period_rows"), list)
    period_rows = _required_dict_rows(period_stability.get("period_rows"))
    if period_rows:
        period_row = period_rows[0]
        assert {
            "period",
            "class_name",
            "sample_count",
            "future_20d_return_mean",
            "future_20d_max_drawdown_mean",
        }.issubset(period_row)
    rule_draft = _required_dict(candidate_review.get("minimal_candidate_rule_draft"))
    assert rule_draft.get("draft_version") == "low_volatility_boundary_minimal_candidate_rule_v1"
    assert rule_draft.get("status") == "draft_observing"
    assert rule_draft.get("apply_path") == "readonly_or_zero_behavior"
    assert rule_draft.get("facts_only") is True
    assert isinstance(rule_draft.get("support_conditions"), list)
    assert isinstance(rule_draft.get("stop_conditions"), list)
    taxonomy_rows = _required_dict_rows(taxonomy_consensus.get("class_consensus"))
    if taxonomy_rows:
        taxonomy_row = taxonomy_rows[0]
        assert {
            "class_name",
            "sample_count",
            "index_count",
            "future_20d_return_mean",
            "future_20d_max_drawdown_mean",
            "turn_overlap_rate_mean",
        }.issubset(taxonomy_row)
    assert "team_gate_or_position_sizing_signal" in (
        _required_list(taxonomy_consensus.get("must_not_read_as"))
    )
    governance_review = _required_dict(out.get("low_volatility_label_governance_review"))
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
        for item in _required_dict_rows(governance_review.get("options"))
    }
    assert "keep_legacy_label_add_uncertainty_readonly" in option_ids
    assert "rebuild_label_and_confidence_calibration_readonly" in option_ids
    assert "freeze_low_volatility_as_weak_signal_readonly" in option_ids
    assert isinstance(governance_review.get("promotion_blockers"), list)
    assert "market_env_training_target_change" in (
        _required_list(governance_review.get("must_not_read_as"))
    )
    assert "rl_observation_change" in _required_list(governance_review.get("must_not_read_as"))
    rebuild_spec = _required_dict(out.get("low_volatility_rebuild_candidate_spec_review"))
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
        for item in _required_dict_rows(rebuild_spec.get("candidate_labels"))
    }
    assert "true_low_volatility_readonly_candidate" in label_ids
    assert "low_volatility_boundary_uncertain_readonly_candidate" in label_ids
    assert "low_volatility_trend_context_readonly_candidate" in label_ids
    confidence_rules = _required_dict(rebuild_spec.get("candidate_confidence_rules"))
    assert confidence_rules.get("target_definition") == "semantic_match_or_turn_overlap"
    validation_plan = _required_dict(rebuild_spec.get("validation_plan"))
    assert "semantic_agreement_rate_delta_vs_current" in (
        _required_list(validation_plan.get("primary_metrics"))
    )
    artifact_contract = _required_dict(rebuild_spec.get("artifact_contract_draft"))
    assert artifact_contract.get("write_policy") == "no_write_in_p11"
    readiness = _required_dict(rebuild_spec.get("readiness"))
    assert readiness.get("ready_for_formal_promotion") is False
    assert "formal_latest_history_manifest_written" in (
        _required_list(rebuild_spec.get("must_not_read_as"))
    )
    shadow_rows = _required_dict(out.get("low_volatility_shadow_candidate_daily_rows_review"))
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
    readiness = _required_dict(shadow_rows.get("readiness"))
    assert readiness.get("ready_for_formal_promotion") is False
    assert "future_performance_by_candidate_label" in shadow_rows
    assert "formal_latest_history_manifest_written" in (
        _required_list(shadow_rows.get("must_not_read_as"))
    )
    history_validation = _required_dict(
        out.get("low_volatility_shadow_candidate_history_validation_review")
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
    verdict = _required_dict(history_validation.get("validation_verdict"))
    assert verdict.get("ready_for_formal_promotion") is False
    assert isinstance(verdict.get("support_conditions"), list)
    assert "formal_latest_history_manifest_written" in (
        _required_list(history_validation.get("must_not_read_as"))
    )
