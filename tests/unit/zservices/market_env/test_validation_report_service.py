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
    assert "fallback_prediction" in str(source_review.get("runtime_source") or "")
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
    }
    assert "market_environment" in (state_axes.get("trend_direction_axis") or {})
    assert "turn_risk_nearby" in (state_axes.get("turn_risk_axis") or {})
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
