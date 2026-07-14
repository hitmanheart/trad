"""
文件路径：tests/unit/zservices/market_env/validation_report_service_extracted_tests.py
文件名：validation_report_service_extracted_tests.py
文件职责：承接 MarketEnv validation report 的高级只读验证与 shadow artifact 长测试簇，降低主测试文件体积。
"""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.unit.zservices.market_env.validation_report_test_helpers import (
    _build_axis_probability_frame,
    _build_confidence_improvement_feasibility_frame,
    _build_confidence_traceability_frame,
    _build_direction_axis_shadow_candidate_frame,
    _build_flat_probability_distribution_shape_frame,
    _build_location_axis_rl_observation_contract_precheck_report,
    _build_location_axis_stability_frame,
    _build_location_axis_standalone_validation_frame,
    _build_low_volatility_boundary_feature_expression_report,
    _build_low_volatility_downtrend_annual_reversal_rootcause_report,
    _build_low_volatility_downtrend_boundary_shadow_replay_frame,
    _build_low_volatility_downtrend_boundary_shadow_replay_report,
    _build_low_volatility_shadow_candidate_daily_rows_frame,
    _build_low_volatility_shadow_candidate_daily_rows_report,
    _build_low_volatility_shadow_candidate_history_rows,
    _build_low_volatility_shadow_candidate_research_report,
    _build_low_volatility_trend_down_neutral_boundary_frame,
    _build_low_volatility_trend_label_boundary_repair_plan_report,
    _build_market_env_shadow_training_manifest_report,
    _build_rl_observation_probability_ablation_design_report,
    _build_rl_observation_probability_ablation_readout_report,
    _build_rl_observation_probability_candidate_export_report,
    _build_semantic_mismatch_fact_profile_inputs,
    _prepare_custom_pointer_copy,
    _prepare_low_confidence_boundary_candidate_pointer,
    _prepare_single_index_demo_pointer,
    _write_invalid_ohlcv_daily_csv,
)
from zservices.market_env.validation_report_low_volatility import (
    _build_low_volatility_boundary_feature_expression_review,
    _build_low_volatility_downtrend_annual_reversal_rootcause_review,
    _build_low_volatility_downtrend_boundary_shadow_replay_review,
    _build_low_volatility_shadow_candidate_daily_rows_review,
    _build_low_volatility_shadow_candidate_history_validation_review,
    _build_low_volatility_trend_down_neutral_boundary_review,
    _build_low_volatility_trend_label_boundary_repair_plan_review,
)
from zservices.market_env.validation_report_multi_index_axis import (
    _build_confidence_improvement_feasibility_review,
    _build_direction_axis_shadow_candidate_review,
    write_market_env_boundary_candidate_pointer_artifact,
)
from zservices.market_env.validation_report_multi_index_axis_contract_helpers import (
    _build_location_axis_rl_observation_contract_precheck_review,
)
from zservices.market_env.validation_report_multi_index_axis_location_helpers import (
    _build_location_axis_standalone_validation_review,
)
from zservices.market_env.validation_report_probability_confidence import (
    _build_axis_probability_combination_review,
    _build_axis_probability_formal_migration_precheck,
    _build_confidence_traceability_review,
    _build_low_confidence_high_position_detail,
    _build_low_confidence_neutral_boundary_detail,
    _build_probability_distribution_shape_review,
)
from zservices.market_env.validation_report_probability_confidence_migration_helpers import (
    _build_rl_observation_probability_schema_precheck,
    _build_rl_observation_probability_vs_legacy_offline_ablation_design_review,
    _build_rl_observation_probability_vs_legacy_offline_ablation_readout_review,
)
from zservices.market_env.validation_report_probability_confidence_review_helpers import (
    build_low_confidence_high_position_detail,
    build_low_confidence_neutral_boundary_detail,
)
from zservices.market_env.validation_report_semantic import _build_semantic_mismatch_fact_profile
from zservices.market_env.validation_report_service import ValidationConfig
from zservices.market_env.validation_report_utils import _load_index_daily_frame


def _dict_or_empty(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return value if isinstance(value, list) else []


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


def _optional_dict_rows(value: object) -> list[dict[str, object]]:
    return [] if value is None else _required_dict_rows(value)


def _required_float(value: object) -> float:
    assert isinstance(value, (int, float, str))
    return float(value)


def _assert_no_team_gate_or_position_signal(review: dict[str, object]) -> None:
    assert "team_gate_or_position_sizing_signal" in _list_or_empty(
        review.get("must_not_read_as")
    )


def test_retired_validation_report_zero_consumer_helpers_stay_removed() -> None:
    root = Path(__file__).resolve().parents[4]
    path = root / "zservices" / "market_env" / "validation_report_service.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.as_posix())

    retired_names = {"_rate_for_mask"}
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name in retired_names:
                violations.append(f"{path.as_posix()}:{node.lineno}: definition {node.name}")
        elif isinstance(node, ast.Constant) and node.value in retired_names:
            violations.append(f"{path.as_posix()}:{node.lineno}: retired helper name {node.value}")

    assert violations == []


def _build_low_volatility_shadow_candidate_daily_review() -> dict[str, object]:
    return _build_low_volatility_shadow_candidate_daily_rows_review(
        frames_by_symbol={"000300.SH": _build_low_volatility_shadow_candidate_daily_rows_frame()},
        report=_build_low_volatility_shadow_candidate_daily_rows_report(),
        config=ValidationConfig(
            trend_short_ma=2,
            trend_mid_ma=3,
            trend_long_ma=4,
            trend_slope_days=2,
            volatility_window=2,
            volatility_rank_window=4,
            volatility_rank_min_periods=2,
        ),
    )


def _build_low_volatility_shadow_candidate_history_review() -> dict[str, object]:
    return _build_low_volatility_shadow_candidate_history_validation_review(
        {
            "candidate_label_version": "market_env_low_volatility_rebuild_candidate_v1_readonly",
            "confidence_calibration_version": "market_env_confidence_calibration_candidate_v1_readonly",
            "rows": _build_low_volatility_shadow_candidate_history_rows(),
        }
    )


def test_low_volatility_shadow_candidate_daily_rows_classifies_three_readonly_labels() -> None:
    review = _build_low_volatility_shadow_candidate_daily_review()

    assert review.get("review_version") == "low_volatility_shadow_candidate_daily_rows_review_v1"
    assert review.get("formal_latest_written") is False
    assert review.get("classification_uses_future_data") is False
    assert review.get("row_count_total") == 6
    distribution = _dict_or_empty(review.get("candidate_label_distribution"))
    assert distribution.get("true_low_volatility_readonly_candidate") == 2
    assert distribution.get("low_volatility_trend_context_readonly_candidate") == 2
    assert distribution.get("low_volatility_boundary_uncertain_readonly_candidate") == 2
    rows = _list_or_empty(review.get("rows"))
    assert rows
    first_row = _dict_or_empty(rows[0])
    assert first_row.get("classification_uses_future_data") is False
    assert "current_market_environment_compatibility_alias_of" not in first_row
    assert "current_market_environment" not in first_row
    assert "future_20d_return_validation_only" in first_row
    assert "formal_latest_history_manifest_written" in _list_or_empty(
        review.get("must_not_read_as")
    )


def test_low_volatility_shadow_candidate_history_validation_summarizes_windows() -> None:
    review = _build_low_volatility_shadow_candidate_history_review()

    assert (
        review.get("review_version")
        == "low_volatility_shadow_candidate_history_validation_review_v1"
    )
    assert review.get("formal_latest_written") is False
    assert review.get("classification_uses_future_data") is False
    assert review.get("source_row_count_total") == 3
    windows = _list_or_empty(review.get("windows"))
    assert windows
    full_window = _dict_or_empty(windows[0])
    assert full_window.get("window_id") == "full_available_history"
    assert full_window.get("sample_count") == 3
    assert isinstance(full_window.get("candidate_metrics"), list)
    delta = _dict_or_empty(review.get("candidate_label_delta_summary"))
    assert delta.get("true_vs_boundary_future_20d_return_mean_delta") == 0.05
    assert delta.get("true_vs_boundary_future_20d_max_drawdown_mean_delta") == 0.039999999999999994
    verdict = _dict_or_empty(review.get("validation_verdict"))
    assert verdict.get("ready_for_formal_promotion") is False
    assert "formal_latest_history_manifest_written" in _list_or_empty(
        review.get("must_not_read_as")
    )


def test_low_volatility_shadow_candidate_research_artifact_writes_tmp_only(tmp_path: Path) -> None:
    import zservices.market_env.validation_report_service as svc

    report = _build_low_volatility_shadow_candidate_research_report()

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
    summary = _required_dict(payload.get("summary"))
    assert summary.get("ready_for_formal_promotion") is False
    assert isinstance(payload.get("representative_rows"), list)
    annual_case = _required_dict(payload.get("annual_stability_and_representative_case_review"))
    assert annual_case.get("review_version") == "low_volatility_shadow_annual_case_review_v1"
    assert isinstance(annual_case.get("annual_failure_scenarios"), list)
    assert annual_case.get("annual_failure_scenarios")
    assert isinstance(annual_case.get("representative_case_review"), list)
    assert isinstance(annual_case.get("failed_support_conditions"), list)
    assert "formal_latest_history_manifest_written" in _required_list(
        annual_case.get("must_not_read_as")
    )
    rootcause = _required_dict(payload.get("annual_failure_rootcause_review"))
    assert (
        rootcause.get("review_version")
        == "low_volatility_shadow_annual_failure_rootcause_v1"
    )
    assert "2025" in _required_list(rootcause.get("target_periods"))
    assert isinstance(rootcause.get("rootcause_by_period"), list)
    assert rootcause.get("rootcause_counts")
    assert "boundary_uncertain_return_better_than_true_low" in (
        _required_dict(rootcause.get("rootcause_counts"))
    )
    assert isinstance(rootcause.get("recommended_rule_adjustment_candidates"), list)
    assert "formal_latest_history_manifest_written" in _required_list(
        rootcause.get("must_not_read_as")
    )
    repair_context = _required_dict(payload.get("boundary_uncertain_repair_context_review"))
    assert (
        repair_context.get("review_version")
        == "low_volatility_boundary_uncertain_repair_context_review_v1"
    )
    assert repair_context.get("apply_path") == "readonly_or_zero_behavior"
    assert repair_context.get("facts_only") is True
    assert repair_context.get("diagnostic_only") is True
    rule = _required_dict(repair_context.get("repair_context_rule"))
    assert rule.get("classification_uses_future_data") is False
    repair_summary = _required_dict(repair_context.get("repair_context_summary"))
    non_repair_summary = _required_dict(repair_context.get("non_repair_boundary_summary"))
    assert repair_summary.get("sample_count") == 1
    assert non_repair_summary.get("sample_count") == 1
    assert isinstance(repair_context.get("by_period"), list)
    validation_read = _required_dict(repair_context.get("validation_read"))
    assert validation_read.get("ready_for_formal_promotion") is False
    assert isinstance(validation_read.get("support_conditions"), list)
    assert "formal_latest_history_manifest_written" in (
        _required_list(repair_context.get("must_not_read_as"))
    )
    assert "formal_latest_history_manifest_written" in _required_list(payload.get("must_not_read_as"))


def test_market_env_shadow_training_manifest_artifact_writes_tmp_only(tmp_path: Path) -> None:
    import zservices.market_env.validation_report_service as svc

    report = _build_market_env_shadow_training_manifest_report()

    payload = svc.write_market_env_shadow_training_manifest_artifact(
        report,
        output_root=tmp_path,
    )

    last_path = (
        tmp_path
        / "market_env_shadow_training"
        / "market_env_shadow_training_manifest_last.json"
    )
    history_dir = tmp_path / "market_env_shadow_training" / "history"
    assert last_path.exists()
    assert any(history_dir.glob("*_market_env_shadow_training_manifest.json"))
    assert payload.get("manifest_version") == "market_env_shadow_training_manifest_v1"
    assert payload.get("training_executed") is False
    assert payload.get("model_artifact_written") is False
    assert payload.get("formal_latest_written") is False
    assert payload.get("formal_consumers") == []
    candidate_versions = _required_dict(payload.get("candidate_versions"))
    assert candidate_versions.get("candidate_feature_profile") == (
        "market_env_axis_repair_profile_v1_readonly"
    )
    artifacts = _required_dict(payload.get("artifacts"))
    assert "market_env_shadow_training" in str(artifacts.get("last") or "")
    data_policy = _required_dict(payload.get("data_isolation_policy"))
    assert "runtime_data/market_env_training_history.json" in (
        _required_list(data_policy.get("must_not_write_paths"))
    )
    payload_must_not_read_as = _required_list(payload.get("must_not_read_as"))
    assert "active_pointer_change" in payload_must_not_read_as
    assert "model_training_run" in payload_must_not_read_as


def test_semantic_mismatch_fact_profile_classifies_low_volatility_neutral_boundary() -> None:
    frame, labels, proxy, low_confidence, guard_mask = (
        _build_semantic_mismatch_fact_profile_inputs()
    )

    profile = _build_semantic_mismatch_fact_profile(
        frame=frame,
        labels=labels,
        proxy=proxy,
        low_confidence=low_confidence,
        guard_mask=guard_mask,
    )

    pair = _required_dict_rows(profile.get("pairs"))[0]
    classification = _required_dict(pair.get("neutral_boundary_fact_classification"))
    counts = _required_dict(classification.get("classification_counts"))
    detail = _required_dict(classification.get("low_confidence_detail"))
    detail_counts = _required_dict(detail.get("breakdown_counts"))
    medium_detail = _required_dict(classification.get("medium_volatility_detail"))
    medium_detail_counts = _required_dict(medium_detail.get("breakdown_counts"))
    high_position_detail = _required_dict(medium_detail.get("high_position_medium_neutral_detail"))
    high_position_counts = _required_dict(high_position_detail.get("breakdown_counts"))
    high_position_expressions = _required_dict(high_position_detail.get("candidate_expression_counts"))
    low_confidence_high_position_detail = (
        _required_dict(high_position_detail.get("low_confidence_high_position_detail"))
    )
    low_confidence_high_position_counts = (
        _required_dict(low_confidence_high_position_detail.get("breakdown_counts"))
    )
    low_confidence_high_position_reads = (
        _required_dict(low_confidence_high_position_detail.get("candidate_read_counts"))
    )

    assert pair.get("predicted") == "low_volatility"
    assert pair.get("proxy") == "neutral"
    assert pair.get("probability_top1_label_distribution") == {"low_volatility": 4}
    assert "market_environment_distribution" not in pair
    assert "market_environment_distribution_compatibility_alias_of" not in pair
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
    assert "team_gate_or_position_sizing_signal" in _required_list(detail.get("must_not_read_as"))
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
        _required_list(low_confidence_high_position_detail.get("must_not_read_as"))
    )
    assert "trading_decision_change" in _required_list(high_position_detail.get("must_not_read_as"))


def test_generate_market_env_validation_report_handles_single_index_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _prepare_single_index_demo_pointer(
        tmp_path,
        symbol="000001.SH",
        turn_offset=1.0,
    )

    out = svc.generate_market_env_validation_report(index_symbols=["000001.SH"], write=False)

    assert out.get("status") == "ok"
    divergence = _required_dict(out.get("multi_index_divergence"))
    assert divergence.get("status") == "not_enough_indices"
    by_index_symbol = _required_dict(out.get("by_index_symbol"))
    report = _required_dict(by_index_symbol.get("000001.SH"))
    assert report.get("status") == "ok"
    semantic_proxy = _required_dict(report.get("semantic_proxy"))
    assert semantic_proxy.get("agreement_rate") is not None


def test_generate_market_env_validation_report_reads_custom_pointer_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _prepare_single_index_demo_pointer(
        tmp_path,
        symbol="000001.SH",
        turn_offset=1.0,
        feature_profile="index_core_v4",
        feature_count=19,
    )
    custom_pointer = _prepare_custom_pointer_copy(tmp_path)

    out = svc.generate_market_env_validation_report(
        index_symbols=["000001.SH"],
        write=False,
        pointer_path=custom_pointer,
    )

    assert out.get("status") == "ok"
    inputs = _required_dict(out.get("inputs"))
    assert inputs.get("daily_facts_pointer_path") == str(custom_pointer).replace("\\", "/")
    feature_contract = _required_dict(inputs.get("feature_contract"))
    assert feature_contract.get("feature_profile") == "index_core_v4"


def test_write_market_env_boundary_candidate_pointer_artifact_is_tmp_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_low_confidence_boundary_candidate_pointer(
        tmp_path,
        keep_single_narrowable_row=False,
    )
    formal_pointer = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    formal_before = formal_pointer.read_text(encoding="utf-8")

    payload = write_market_env_boundary_candidate_pointer_artifact(
        candidate_id="exclude_medium_low_confidence_boundary_from_resampling",
        output_root=tmp_path / "runtime_data" / "tmp",
    )

    assert formal_pointer.read_text(encoding="utf-8") == formal_before
    assert payload.get("formal_latest_written") is False
    assert payload.get("formal_consumers") == []
    assert payload.get("validation_only") is True
    assert payload.get("proxy_transform_validation_only") is True
    artifacts = _required_dict(payload.get("artifacts"))
    pointer_path = tmp_path / str(artifacts.get("pointer") or "")
    assert pointer_path.exists()
    files_by_index_symbol = _required_dict(payload.get("files_by_index_symbol"))
    symbol_payload = _required_dict(files_by_index_symbol.get("000300.SH"))
    assert symbol_payload.get("candidate_removed_row_count") == 8
    assert symbol_payload.get("row_count") == 0
    assert "formal_latest_history_manifest_written" in _required_list(payload.get("must_not_read_as"))


def test_write_market_env_boundary_candidate_pointer_narrows_downward_split_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_low_confidence_boundary_candidate_pointer(
        tmp_path,
        keep_single_narrowable_row=True,
    )

    payload = write_market_env_boundary_candidate_pointer_artifact(
        candidate_id="split_downward_trend_boundary_before_weighting",
        output_root=tmp_path / "runtime_data" / "tmp",
    )

    summary = _required_dict(payload.get("candidate_transform_summary"))
    assert summary.get("narrowing_policy") == "low_confidence_and_top2_margin_lt_0_05"
    assert summary.get("rows_matched_before_narrowing") == 8
    assert summary.get("rows_selected_after_narrowing") == 1
    assert summary.get("rows_transformed") == 1
    assert summary.get("confidence_rows_adjusted") == 1
    assert summary.get("confidence_calibration_proxy") == (
        "raise_selected_low_confidence_rows_to_low_confidence_threshold_plus_0_05_capped_0_42"
    )
    files_by_index_symbol = _required_dict(payload.get("files_by_index_symbol"))
    symbol_payload = _required_dict(files_by_index_symbol.get("000300.SH"))
    assert symbol_payload.get("candidate_matched_row_count") == 1
    assert symbol_payload.get("candidate_narrowing_policy") == (
        "low_confidence_and_top2_margin_lt_0_05"
    )


def test_generate_market_env_validation_report_exposes_harmful_low_confidence_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _prepare_single_index_demo_pointer(
        tmp_path,
        symbol="000300.SH",
        variant="low_conf_mixed",
    )

    out = svc.generate_market_env_validation_report(index_symbols=["000300.SH"], write=False)

    by_index_symbol = _required_dict(out.get("by_index_symbol"))
    report_300 = _required_dict(by_index_symbol.get("000300.SH"))
    low_conf = _required_dict(report_300.get("low_confidence"))
    summary = _required_dict(out.get("summary"))
    confidence_calibration = _required_dict(report_300.get("confidence_calibration"))

    assert low_conf.get("rate") is not None
    assert low_conf.get("harmful_rate") is not None
    assert low_conf.get("harmful_share_within_low_confidence") is not None
    assert low_conf.get("turn_overlap_rate") is not None
    assert confidence_calibration.get("ece_proxy") is not None
    assert confidence_calibration.get("calibrated_low_confidence_rate") is not None
    assert _required_float(low_conf.get("harmful_rate")) <= _required_float(low_conf.get("rate"))
    assert _required_float(summary.get("low_confidence_harmful_rate_mean")) <= _required_float(
        summary.get("low_confidence_rate_mean")
    )
    assert _required_float(summary.get("confidence_ece_proxy_mean")) >= 0.0


def test_generate_market_env_validation_report_avoids_stale_v4_feature_advice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _prepare_single_index_demo_pointer(
        tmp_path,
        symbol="000300.SH",
        feature_profile="index_core_v4",
        feature_count=19,
    )

    out = svc.generate_market_env_validation_report(
        index_symbols=["000300.SH"],
        write=False,
        config=ValidationConfig(
            recommendation_semantic_agreement_floor=1.0,
            recommendation_turn_capture_floor=1.0,
        ),
    )

    recommendations = _required_dict_rows(out.get("recommendations"))
    assert recommendations
    joined_reasons = " ".join(str(item.get("reason") or "") for item in recommendations)
    assert "环境持续天数 / 最近切换距离 / RSI 5 日变化" not in joined_reasons
    assert "标签映射" in joined_reasons or "低置信度口径" in joined_reasons


def test_load_index_daily_frame_drops_invalid_ohlcv_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_invalid_ohlcv_daily_csv(tmp_path, "000300.SH")

    frame = _load_index_daily_frame("000300.SH")

    assert frame["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2025-01-02", "2025-01-03"]
    assert np.isfinite(frame[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float)).all()


def test_confidence_traceability_review_recognizes_daily_facts_provenance_columns() -> None:

    frame = _build_confidence_traceability_frame()

    review = _build_confidence_traceability_review(frame)

    assert review.get("status") == "complete"
    assert review.get("present_source_columns") == ["market_env_prediction_source"]
    assert review.get("present_probability_columns") == [
        "market_env_probability_distribution_json"
    ]
    assert review.get("missing_trace_columns") == []
    assert review.get("probability_distribution_available_rate") == 1.0
    assert "rl_observation_change" in _required_list(review.get("must_not_read_as"))


def test_probability_distribution_shape_review_flags_flat_model_probabilities() -> None:

    frame = _build_flat_probability_distribution_shape_frame()

    review = _build_probability_distribution_shape_review(
        frame,
        config=ValidationConfig(),
    )

    assert review.get("status") == "complete"
    assert review.get("parsed_probability_count") == 4
    assert review.get("compression_driver") == "model_probability_flat_or_ambiguous"
    assert abs(_required_float(review.get("empty_probability_distribution_rate")) - 0.2) < 1e-9
    overall = _required_dict(review.get("overall_shape"))
    assert overall.get("flat_distribution_rate") == 1.0
    assert _required_float(overall.get("normalized_entropy_mean")) > 0.99
    boundary = _required_dict(review.get("flat_probability_label_boundary_review"))
    assert boundary.get("status") == "candidate_observing"
    assert boundary.get("sample_count") == 4
    assert boundary.get("semantic_mismatch_rate") == 0.75
    label_pairs = _required_dict_rows(boundary.get("top_probability_label_pairs"))
    assert label_pairs[0].get("top_label") == "neutral"
    assert label_pairs[0].get("second_label") == "trend_up"
    semantic_pairs = _optional_dict_rows(boundary.get("market_env_semantic_proxy_pairs"))
    probability_pairs = _required_dict_rows(boundary.get("probability_top1_semantic_proxy_pairs"))
    assert probability_pairs
    assert probability_pairs[0].get("probability_top1_label") == "low_volatility"
    assert probability_pairs[0].get("semantic_proxy_environment") == "neutral"
    assert not semantic_pairs


def test_axis_probability_combination_review_splits_direction_and_volatility_axes() -> None:

    frame = _build_axis_probability_frame(variant="combination")

    review = _build_axis_probability_combination_review(
        frame,
        config=ValidationConfig(),
    )

    assert review.get("review_version") == "market_env_axis_probability_combination_review_v1"
    assert review.get("status") == "complete"
    assert review.get("apply_path") == "readonly_or_zero_behavior"
    assert review.get("facts_only") is True
    assert review.get("parsed_probability_count") == 3
    direction_axis = _required_dict(review.get("direction_axis"))
    volatility_axis = _required_dict(review.get("volatility_axis"))
    legacy_axis = _required_dict(review.get("legacy_cross_axis"))
    assert direction_axis.get("sample_count") == 3
    assert volatility_axis.get("sample_count") == 3
    assert _required_float(legacy_axis.get("flat_rate_lt_0_10")) == 1.0
    assert _required_float(volatility_axis.get("unclear_rate_lt_0_10")) == 0.0
    assert _required_float(direction_axis.get("unclear_rate_lt_0_10")) > 0.0
    combinations = {
        str(item.get("label") or "")
        for item in _required_dict_rows(review.get("top_combination_distribution"))
    }
    assert "trend_up+high_volatility" in combinations
    assert "trend_down+low_volatility" in combinations
    assert review.get("formal_consumers") == []
    assert review.get("ready_for_formal_promotion") is False
    assert "model_training_change" in _required_list(review.get("must_not_read_as"))


def test_axis_probability_formal_migration_precheck_compares_legacy_and_axis_gate() -> None:

    frame = _build_axis_probability_frame(variant="formal_migration")

    review = _build_axis_probability_formal_migration_precheck(
        frame,
        config=ValidationConfig(),
    )

    assert review.get("review_version") == "market_env_axis_probability_formal_migration_precheck_v1"
    assert review.get("status") == "candidate_observing"
    assert review.get("parsed_probability_count") == 3
    coverage = _required_dict(review.get("coverage_read"))
    assert coverage.get("combined_state_available_rate") == 1.0
    uncertainty = _required_dict(review.get("uncertainty_read"))
    assert _required_float(uncertainty.get("two_axis_uncertain_rate")) > 0.0
    retirement = _required_dict(review.get("legacy_retirement_safety_read"))
    assert _required_float(retirement.get("legacy_allows_axis_blocks_rate")) > 0.0
    assert retirement.get("safe_to_retire_legacy_now") is False
    timing = _required_dict(review.get("timing_read"))
    assert timing.get("uses_future_data") is False
    assert review.get("ready_for_formal_promotion") is False


def test_direction_axis_shadow_candidate_review_stays_validation_only() -> None:
    frame = _build_direction_axis_shadow_candidate_frame()

    review = _build_direction_axis_shadow_candidate_review(
        frames_by_symbol={"000300.SH": frame},
        report={
            "market_env_axis_accuracy_priority_review": {
                "review_version": "market_env_axis_accuracy_priority_review_v1"
            },
            "trend_axis_semantic_mismatch_window_review": {
                "review_version": "trend_axis_semantic_mismatch_window_review_v1"
            },
        },
        config=ValidationConfig(
            future_horizons=(5,),
            trend_short_ma=2,
            trend_mid_ma=3,
            trend_long_ma=4,
            trend_slope_days=1,
        ),
    )

    assert review.get("review_version") == "direction_axis_shadow_candidate_review_v1"
    assert review.get("apply_path") == "readonly_or_zero_behavior"
    assert review.get("facts_only") is True
    assert review.get("candidate_id") == "direction_axis_kline_proxy_shadow_v1"
    candidate_definition = _required_dict(review.get("candidate_definition"))
    assert candidate_definition.get("uses_future_data_for_label") is False
    assert review.get("future_fields_usage") == "validation_only_not_same_day_classification"
    assert review.get("formal_consumers") == []
    assert review.get("ready_for_formal_promotion") is False
    assert "model_training_change" in _required_list(review.get("must_not_read_as"))
    baseline = _required_dict(review.get("baseline_formal_direction_read"))
    candidate = _required_dict(review.get("shadow_candidate_read"))
    assert baseline.get("sample_count") == 8
    assert candidate.get("sample_count") == 8
    assert review.get("by_index")


def test_confidence_improvement_feasibility_review_blocks_confidence_only_route() -> None:
    frame = _build_confidence_improvement_feasibility_frame()

    review = _build_confidence_improvement_feasibility_review(
        frames_by_symbol={"000300.SH": frame},
        report={
            "direction_axis_shadow_candidate_review": {
                "candidate_minus_formal": {
                    "future_20d_direction_match_rate_delta_validation_only": 0.02
                }
            }
        },
        config=ValidationConfig(
            future_horizons=(20,),
            trend_short_ma=2,
            trend_mid_ma=3,
            trend_long_ma=4,
            trend_slope_days=1,
        ),
    )

    assert review.get("review_version") == "confidence_improvement_feasibility_review_v1"
    assert review.get("status") == "confidence_only_path_not_supported"
    assert review.get("apply_path") == "readonly_or_zero_behavior"
    assert review.get("facts_only") is True
    assert review.get("formal_consumers") == []
    assert review.get("ready_for_formal_promotion") is False
    assert review.get("verdict") == "do_not_raise_confidence_without_label_or_model_repair"
    current_read = _required_dict(review.get("current_read"))
    assert current_read.get("gate_0_65_combined_conf_and_0_10_direction_margin_count") == 0
    assert current_read.get("future_20d_direction_match_rate_validation_only") == 0.0
    route_by_name = {
        str(row.get("route")): row
        for row in _required_dict_rows(review.get("route_assessment"))
    }
    assert route_by_name["probability_sharpening_or_temperature_only"].get("verdict") == "not_recommended"
    assert route_by_name["label_or_model_repair_then_calibration"].get("verdict") == "recommended"
    must_not_read_as = _required_list(review.get("must_not_read_as"))
    assert "behavior_gate_relaxation" in must_not_read_as
    assert "trading_decision_change" in must_not_read_as


def test_low_volatility_trend_down_neutral_boundary_review_profiles_flat_pairs() -> None:
    frame = _build_low_volatility_trend_down_neutral_boundary_frame()

    review = _build_low_volatility_trend_down_neutral_boundary_review(
        frames_by_symbol={"000300.SH": frame},
        report={"source_traceability_gap_review": {"status": "complete"}},
        config=ValidationConfig(),
    )

    assert review.get("status") == "candidate_observing"
    assert review.get("source_traceability_status") == "complete"
    overall = _required_dict(review.get("overall_profile"))
    assert overall.get("sample_count") == 2
    assert overall.get("low_confidence_rate") == 1.0
    assert "model_predict_proba" in _required_dict(overall.get("prediction_source_distribution"))
    family_rows = _required_dict_rows(review.get("boundary_rows"))
    family_ids = {str(row.get("boundary_family") or "") for row in family_rows}
    assert "low_volatility_vs_trend_down" in family_ids
    non_model_read = _required_dict(review.get("non_model_prediction_source_policy_read"))
    assert "非模型预测来源" in str(non_model_read.get("business_position") or "")
    assert "rl_observation_change" in _required_list(review.get("must_not_read_as"))


def test_low_volatility_boundary_feature_expression_review_compares_boundary_families() -> None:
    report = _build_low_volatility_boundary_feature_expression_report()

    review = _build_low_volatility_boundary_feature_expression_review(report)

    assert review.get("status") == "candidate_observing"
    assert review.get("source_traceability_status") == "complete"
    assert review.get("recommended_expression_focus") in {"location_axis", "trend_axis"}
    rows = _required_dict_rows(review.get("feature_separation_rows"))
    names = {str(row.get("feature_name") or "") for row in rows}
    assert "drawdown_from_60d_high_mean" in names
    assert "rally_from_60d_low_mean" in names
    assert "new_training_feature_contract" in _required_list(review.get("must_not_read_as"))


def test_low_volatility_trend_label_boundary_repair_plan_review_builds_readonly_plan() -> None:
    report = _build_low_volatility_trend_label_boundary_repair_plan_report()

    review = _build_low_volatility_trend_label_boundary_repair_plan_review(report)

    assert review.get("status") == "candidate_plan_ready"
    assert review.get("recommended_boundary_action") == "prioritize_downtrend_low_volatility_boundary"
    rows = _required_dict_rows(review.get("repair_candidate_rows"))
    candidate_ids = {str(row.get("candidate_id") or "") for row in rows}
    assert "downtrend_low_volatility_boundary_readonly" in candidate_ids
    assert "rebound_or_calm_neutral_low_volatility_boundary_readonly" in candidate_ids
    degraded_read = _required_dict(review.get("degraded_read_policy"))
    assert degraded_read.get("can_remove_as_normal_judgment") is True
    assert degraded_read.get("runtime_change_in_this_review") is False
    assert "degraded read" in str(degraded_read.get("business_read") or "")
    assert degraded_read.get("business_read_semantics") == "readback_only_unreliable_capability_signal"
    assert "不能把它当成可交易环境标签" in str(degraded_read.get("business_read_human_read") or "")
    assert "new_training_label_contract" in _required_list(review.get("must_not_read_as"))


def test_low_volatility_downtrend_boundary_shadow_replay_summarizes_candidate_risk() -> None:
    frame = _build_low_volatility_downtrend_boundary_shadow_replay_frame()
    report = _build_low_volatility_downtrend_boundary_shadow_replay_report()

    review = _build_low_volatility_downtrend_boundary_shadow_replay_review(
        frames_by_symbol={"000300.SH": frame},
        report=report,
        config=ValidationConfig(),
    )

    assert review.get("status") == "shadow_replay_ready"
    assert review.get("row_count_total") == 4
    metrics = {
        str(row.get("shadow_candidate_id") or ""): row
        for row in _required_dict_rows(review.get("candidate_metrics"))
    }
    assert metrics["downtrend_low_volatility_boundary_readonly"].get("sample_count") == 2
    assert (
        metrics["rebound_or_calm_neutral_low_volatility_boundary_readonly"].get(
            "sample_count"
        )
        == 2
    )
    delta = _dict_or_empty(review.get("delta_summary"))
    assert (
        abs(_required_float(delta.get("downtrend_minus_neutral_future_20d_return_mean_delta")) + 0.07)
        < 1e-9
    )
    assert (
        abs(
            _required_float(delta.get("downtrend_minus_neutral_future_20d_max_drawdown_mean_delta"))
            + 0.05
        )
        < 1e-9
    )
    assert review.get("classification_uses_future_data") is False
    _assert_no_team_gate_or_position_signal(review)


def test_location_axis_standalone_validation_summarizes_position_buckets() -> None:
    frame = _build_location_axis_standalone_validation_frame()

    review = _build_location_axis_standalone_validation_review(
        frames_by_symbol={"000300.SH": frame}
    )

    assert review.get("review_version") == "location_axis_standalone_validation_review_v1"
    assert review.get("status") == "candidate_observing"
    assert review.get("future_fields_usage") == "validation_only"
    assert review.get("classification_uses_future_data") is False
    rows = {
        str(row.get("bucket_id") or ""): row
        for row in _required_dict_rows(review.get("bucket_rows"))
    }
    assert rows["near_high"].get("sample_count") == 1
    assert rows["deep_drawdown"].get("sample_count") == 1
    assert rows["strong_rebound"].get("sample_count") == 1
    assert rows["near_low"].get("sample_count") == 1
    assert rows["middle_position"].get("sample_count") == 1
    assert rows["near_high"].get("future_20d_negative_return_validation_only_rate") == 1.0
    assert rows["strong_rebound"].get("future_20d_return_validation_only_mean") == 0.05
    assert "probability_top1_label_distribution" in rows["strong_rebound"]
    assert "market_environment_distribution" not in rows["strong_rebound"]
    assert "market_environment_distribution_compatibility_alias_of" not in rows["strong_rebound"]
    stability = _required_dict(review.get("stability_read"))
    assert stability.get("stable_enough_for_rl_observation") is False
    assert stability.get("target_bucket_id") == "deep_drawdown"
    assert len(_required_list(stability.get("cross_index_rows"))) == 1
    assert len(_required_list(stability.get("calendar_year_rows"))) == 1
    assert "cross_index_stability_not_proven" in _required_list(stability.get("blocker_reasons"))
    assert "rl_observation_change" in _required_list(review.get("must_not_read_as"))


def test_location_axis_stability_read_requires_cross_index_and_year_support() -> None:
    frame_a = _build_location_axis_stability_frame("000300.SH", year=2024, target_return=0.05)
    frame_b = _build_location_axis_stability_frame("000905.SH", year=2025, target_return=-0.02)
    review = _build_location_axis_standalone_validation_review(
        frames_by_symbol={"000300.SH": frame_a, "000905.SH": frame_b}
    )

    stability = _required_dict(review.get("stability_read"))
    assert stability.get("supported_index_count") == 2
    assert stability.get("supported_year_count") == 2
    assert stability.get("deep_drawdown_positive_delta_index_count") == 1
    assert stability.get("deep_drawdown_positive_delta_year_count") == 1
    assert stability.get("stable_across_index") is False
    assert stability.get("stable_across_year") is False
    assert "calendar_year_stability_not_proven" in _required_list(stability.get("blocker_reasons"))
    assert review.get("ready_for_formal_promotion") is False
    _assert_no_team_gate_or_position_signal(review)


def test_location_axis_rl_observation_contract_precheck_stays_readonly() -> None:

    report = _build_location_axis_rl_observation_contract_precheck_report()

    review = _build_location_axis_rl_observation_contract_precheck_review(report)

    assert (
        review.get("review_version")
        == "location_axis_rl_observation_contract_precheck_review_v1"
    )
    assert review.get("status") == "precheck_ready_but_blocked_research_only"
    assert review.get("formal_consumers") == []
    assert review.get("ready_for_formal_promotion") is False
    readiness = _required_dict(review.get("rl_readiness"))
    assert readiness.get("ready_for_rl_observation") is False
    promotion_blockers = _required_list(review.get("promotion_blockers"))
    assert "offline_rl_ablation_missing" in promotion_blockers
    assert "observation_contract_not_defined" in promotion_blockers
    fields = {
        str(row.get("field_name") or "")
        for row in _required_dict_rows(review.get("candidate_observation_fields"))
    }
    assert {
        "drawdown_from_60d_high",
        "rally_from_60d_low",
        "location_axis_bucket_onehot_or_ordinal_draft",
        "deep_drawdown_flag",
    }.issubset(fields)
    assert "future_20d_return" not in fields
    assert "future_20d_max_drawdown" not in fields
    field_policy = _required_dict(review.get("field_policy"))
    assert field_policy.get("classification_uses_future_data") is False
    assert field_policy.get("future_fields_must_not_enter_observation") is True
    assert "future_20d_return" in _required_list(field_policy.get("validation_only_fields"))
    contract = _required_dict(review.get("proposed_contract_draft"))
    assert contract.get("observation_space_shape_delta") == "not_applied"
    assert contract.get("latest_history_manifest_delta") == "not_applied"
    assert "rl_observation_space_change" in _required_list(review.get("must_not_read_as"))
    _assert_no_team_gate_or_position_signal(review)


def test_rl_observation_probability_candidate_export_stays_tmp_only(tmp_path: Path) -> None:
    import zservices.market_env.validation_report_service as svc

    report = _build_rl_observation_probability_candidate_export_report(
        _build_rl_observation_probability_schema_precheck()
    )

    payload = svc.build_rl_observation_probability_candidate_export_payload(report)

    assert payload.get("export_version") == "rl_observation_probability_candidate_export_v1"
    assert payload.get("candidate_observation_schema_version") == (
        "d1_observation_v10_marketprob5_axisfacts_candidate"
    )
    assert payload.get("rollback_observation_schema_version") == "d1_observation_v9_sector13"
    assert payload.get("feature_count") == 14
    feature_names = _required_list(payload.get("feature_names"))
    assert "market_env_prob_high_volatility" in feature_names
    assert "market_env_probability_top2_margin" in feature_names
    assert "market_env_transition_axis_score_candidate" in feature_names
    rows = _required_dict_rows(payload.get("feature_rows"))
    assert len(rows) == 1
    first_values = _required_dict(rows[0].get("feature_values"))
    assert first_values.get("market_env_prob_trend_up") == 0.40
    assert first_values.get("market_env_probability_missing_flag") == 0.0
    assert payload.get("formal_consumers") == []
    assert payload.get("ready_for_runtime_profile") is False
    assert payload.get("ready_for_training_run") is False
    write_policy = _required_dict(payload.get("write_policy"))
    assert write_policy.get("formal_latest_written") is False
    assert "training_dataset" in _required_list(payload.get("must_not_read_as"))

    written = svc.write_rl_observation_probability_candidate_export_artifact(
        report,
        output_root=tmp_path,
    )

    artifacts = _required_dict(written.get("artifacts"))
    assert str(artifacts.get("last") or "").endswith(
        "rl_observation_probability_candidate/rl_observation_probability_candidate_export_last.json"
    )
    assert (tmp_path / "rl_observation_probability_candidate").exists()
    assert written.get("ready_for_training_run") is False


def test_rl_observation_probability_vs_legacy_ablation_design_is_validation_only() -> None:

    report = _build_rl_observation_probability_ablation_design_report(
        _build_rl_observation_probability_schema_precheck()
    )

    review = _build_rl_observation_probability_vs_legacy_offline_ablation_design_review(
        report
    )

    assert review.get("status") == "design_ready_validation_only"
    assert review.get("source_export_version") == "rl_observation_probability_candidate_export_v1"
    baseline_contract = _required_dict(review.get("baseline_contract"))
    assert baseline_contract.get("observation_schema_version") == (
        "d1_observation_v9_sector13"
    )
    candidate_contract = _required_dict(review.get("candidate_contract"))
    assert candidate_contract.get("observation_schema_version") == (
        "d1_observation_v10_marketprob5_axisfacts_candidate"
    )
    metrics = _required_dict(review.get("comparison_metrics"))
    assert metrics.get("coverage_rate") == 0.98
    assert metrics.get("missing_rate") == 0.02
    assert metrics.get("feature_count_delta") == 14
    assert metrics.get("probability_label_order_ok") is True
    assert metrics.get("rollback_ready") is True
    safety = _required_dict(review.get("safety_floor"))
    assert safety.get("no_runtime_profile") is True
    assert safety.get("no_formal_cutover") is True
    assert review.get("formal_consumers") == []
    assert review.get("ready_for_runtime_profile") is False
    assert review.get("ready_for_training_run") is False
    assert {
        "training_dataset",
        "runtime_profile_registered",
        "formal_rl_cutover",
        "legacy_market_env_fields_deleted",
        "team_gate_or_position_sizing_signal",
    } <= set(_required_list(review.get("must_not_read_as")))


def test_rl_observation_probability_vs_legacy_ablation_readout_reuses_proxy_metrics() -> None:

    design = _build_rl_observation_probability_vs_legacy_offline_ablation_design_review(
        _build_rl_observation_probability_ablation_design_report(
            _build_rl_observation_probability_schema_precheck()
        )
    )
    report = _build_rl_observation_probability_ablation_readout_report(design)

    readout = _build_rl_observation_probability_vs_legacy_offline_ablation_readout_review(
        report
    )

    assert readout.get("status") == "readout_ready_validation_only"
    metrics = _required_dict(readout.get("observation_proxy_metrics"))
    assert metrics.get("coverage_rate") == 0.98
    assert metrics.get("missing_rate") == 0.02
    assert metrics.get("baseline_sample_count") == 100
    assert metrics.get("candidate_sample_count") == 98
    assert metrics.get("candidate_top2_margin_mean") == 0.12
    readiness = _required_dict(readout.get("by_index_readiness"))
    assert readiness.get("readout_ready_index_count") == 1
    verdict = _required_dict(readout.get("verdict"))
    assert verdict.get("proceed_to_isolated_offline_experiment") is True
    assert verdict.get("readout_is_formal_ablation_result") is False
    assert verdict.get("readout_is_training_dataset") is False
    assert readout.get("ready_for_runtime_profile") is False
    assert readout.get("ready_for_training_run") is False
    readout_must_not_read_as = _required_list(readout.get("must_not_read_as"))
    assert "runtime_profile_registered" in readout_must_not_read_as
    assert "formal_rl_cutover" in readout_must_not_read_as


def test_low_volatility_downtrend_annual_reversal_rootcause_review_flags_instability() -> None:
    report = _build_low_volatility_downtrend_annual_reversal_rootcause_report()

    review = _build_low_volatility_downtrend_annual_reversal_rootcause_review(report)

    assert review.get("status") == "annual_reversal_rootcause_observed"
    counts = _required_dict(review.get("rootcause_counts"))
    assert counts.get("downtrend_mean_return_not_worse") == 2
    assert counts.get("positive_mean_negative_median_extreme_tail") == 1
    assert counts.get("downtrend_sample_too_sparse") == 1
    stability = _required_dict(review.get("stability_read"))
    assert stability.get("stable_for_legacy_label") is False
    assert "new_training_label_contract" in _required_list(review.get("must_not_read_as"))


def test_low_confidence_detail_legacy_wrappers_preserve_readout_payloads() -> None:
    group = pd.DataFrame(
        {
            "market_env_confidence": [0.21, 0.31, 0.82],
            "rsi_5d_change": [1.5, -0.5, 0.1],
            "drawdown_from_60d_high": [-0.02, -0.08, -0.30],
        }
    )
    low_confidence_high_position = pd.Series([True, True, False], index=group.index)
    turn_context = pd.Series([True, False, False], index=group.index)
    short_run_context = pd.Series([False, True, False], index=group.index)
    rsi_move = pd.Series([False, True, False], index=group.index)
    volatility_state = pd.Series(["medium", "low", "low"], index=group.index)

    legacy_high_position = _build_low_confidence_high_position_detail(
        group=group,
        low_confidence_high_position=low_confidence_high_position,
        turn_context=turn_context,
        short_run_context=short_run_context,
        rsi_move=rsi_move,
    )
    helper_high_position = build_low_confidence_high_position_detail(
        group=group,
        low_confidence_high_position=low_confidence_high_position,
        turn_context=turn_context,
        short_run_context=short_run_context,
        rsi_move=rsi_move,
    )
    legacy_neutral = _build_low_confidence_neutral_boundary_detail(
        group=group,
        volatility_state=volatility_state,
        low_confidence=low_confidence_high_position,
        turn_context=turn_context,
        short_run_context=short_run_context,
    )
    helper_neutral = build_low_confidence_neutral_boundary_detail(
        group=group,
        volatility_state=volatility_state,
        low_confidence=low_confidence_high_position,
        turn_context=turn_context,
        short_run_context=short_run_context,
    )

    assert legacy_high_position == helper_high_position
    assert legacy_neutral == helper_neutral
    assert legacy_high_position["low_confidence_high_position_count"] == 2
    assert legacy_neutral["low_confidence_count"] == 2
