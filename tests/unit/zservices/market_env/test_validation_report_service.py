"""
文件路径：tests/unit/zservices/market_env/test_validation_report_service.py
文件名：test_validation_report_service.py
文件职责：
- 验证 MarketEnv 验证闭环报告服务能稳定生成 latest/history；
- 验证多指数分歧、转折点捕获与低置信度统计的核心回归口径。
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import FunctionType, ModuleType

import pandas as pd
import pytest

import zservices.market_env.validation_report_service as svc
from tests.unit.zservices.market_env.validation_report_test_helpers import (
    _prepare_single_index_demo_pointer,
)
from zservices.market_env import validation_report_market_env_core as market_env_core, validation_report_multi_index_axis as multi_index_axis, validation_report_utils as validation_utils


def test_validation_report_service_public_facade_exports_current_contract() -> None:
    expected_exports = {
        "MARKET_ENV_VALIDATION_HISTORY_DIR",
        "MARKET_ENV_VALIDATION_LAST_PATH",
        "MARKET_ENV_VALIDATION_SCHEMA_VERSION",
        "ValidationConfig",
        "build_rl_observation_probability_candidate_export_payload",
        "build_market_env_shadow_training_manifest_payload",
        "build_low_volatility_shadow_candidate_research_payload",
        "generate_market_env_validation_report",
        "write_rl_observation_probability_candidate_export_artifact",
        "write_market_env_shadow_training_manifest_artifact",
        "write_low_volatility_shadow_candidate_research_artifact",
    }

    assert set(svc.__all__) == expected_exports
    for name in expected_exports:
        assert hasattr(svc, name), f"{name} should remain available from validation_report_service"
    assert svc.MARKET_ENV_VALIDATION_SCHEMA_VERSION == "market_env_validation_v1"


def test_validation_report_facade_shadowed_exports_have_reviewed_execution_order() -> None:
    source_path = Path(svc.__file__ or "")
    source_tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
    installer_line = next(
        node.lineno
        for node in ast.walk(source_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_install_service_exports"
    )
    facade_definition_lines = {
        node.name: node.lineno
        for node in source_tree.body
        if isinstance(node, ast.FunctionDef)
    }
    installer_call = next(
        node.value
        for node in source_tree.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "_install_service_exports"
    )
    final_exporters: dict[str, ModuleType] = {}
    for argument in installer_call.args:
        assert isinstance(argument, ast.Name)
        module = getattr(svc, argument.id)
        assert isinstance(module, ModuleType)
        for name in module.SERVICE_EXPORT_NAMES:
            final_exporters[name] = module
    shadowed_exports = [
        (module, name, facade_definition_lines[name])
        for name, module in final_exporters.items()
        if name in facade_definition_lines
    ]

    assert {name for _, name, _ in shadowed_exports} == {
        "_build_turning_delta",
        "_candidate_metric_delta",
        "_candidate_metric_from_summary",
        "_dict_or_empty",
        "_list_or_empty",
        "_summarize_shadow_candidate_validation_window",
    }
    for module, name, facade_line in shadowed_exports:
        assert facade_line > installer_line, f"{module.__name__}.{name} must remain explicitly reviewed"
        assert isinstance(getattr(svc, name), FunctionType)
        assert isinstance(getattr(module, name), FunctionType)
        assert getattr(svc, name).__code__ is not getattr(module, name).__code__


def test_validation_report_container_provider_fixture_exposes_list_alias_difference() -> None:
    raw_dict = {"nested": {"value": 1}}
    raw_list = [{"candidate_id": "shadow_a"}]

    assert multi_index_axis._dict_or_empty(raw_dict) == svc._dict_or_empty(raw_dict)
    assert multi_index_axis._list_or_empty(raw_list) == svc._list_or_empty(raw_list)
    assert multi_index_axis._dict_or_empty(raw_dict) is not raw_dict
    assert multi_index_axis._list_or_empty(raw_list) is raw_list
    assert svc._list_or_empty(raw_list) is not raw_list


def test_validation_report_defensive_numeric_providers_match_complete_fixture_but_handle_missing_columns() -> None:
    left = {
        "candidate_id": "formal",
        "turning_points": {
            "capture_rate": "0.25",
            "captured_count": "1",
            "missed_count": 3,
            "predicted_count": 2,
            "false_positive_rate": 0.5,
            "missed_turn_samples": [{"actual_turn_date": "2024-01-03"}],
        },
        "run_lengths": {"short_run_le_2d_rate": 0.5},
        "semantic_agreement_rate": 0.6,
        "flip_rate": 0.4,
        "low_volatility_absorption_mismatch_rate": 0.2,
    }
    right = {
        "candidate_id": "shadow",
        "turning_points": {
            "capture_rate": 0.75,
            "captured_count": 3,
            "missed_count": 1,
            "predicted_count": 4,
            "false_positive_rate": 0.25,
            "missed_turn_samples": [{"actual_turn_date": "2024-01-10"}],
        },
        "run_lengths": {"short_run_le_2d_rate": 0.25},
        "semantic_agreement_rate": 0.8,
        "flip_rate": 0.2,
        "low_volatility_absorption_mismatch_rate": 0.1,
    }
    summary: dict[str, object] = {
        "candidate_metrics": [
            {"shadow_candidate_id": "formal", "sample_count": 2},
            {"shadow_candidate_id": "shadow", "sample_count": 3},
            "invalid",
        ]
    }
    complete_frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "shadow_candidate_label": ["formal", "shadow", "shadow"],
            "future_5d_return_validation_only": [0.01, 0.02, None],
            "future_20d_return_validation_only": [0.03, None, 0.01],
            "future_20d_max_drawdown_validation_only": [-0.02, -0.03, None],
            "turn_overlap": [True, False, True],
            "low_confidence": [False, True, False],
            "market_volatility_state": ["low", "high", "high"],
        }
    )

    assert market_env_core._build_turning_delta(left, right) == svc._build_turning_delta(left, right)
    assert market_env_core._candidate_metric_delta(left, right) == svc._candidate_metric_delta(left, right)
    assert validation_utils._candidate_metric_from_summary(summary, "shadow") == svc._candidate_metric_from_summary(
        summary,
        "shadow",
    )
    assert validation_utils._summarize_shadow_candidate_validation_window(
        frame=complete_frame,
        window_id="complete",
        window_type="fixture",
    ) == svc._summarize_shadow_candidate_validation_window(
        frame=complete_frame,
        window_id="complete",
        window_type="fixture",
    )

    missing_numeric_column = complete_frame.drop(columns=["future_5d_return_validation_only"])
    provider_result = validation_utils._summarize_shadow_candidate_validation_window(
        frame=missing_numeric_column,
        window_id="missing_column",
        window_type="fixture",
    )
    candidate_metrics = provider_result["candidate_metrics"]
    assert isinstance(candidate_metrics, list)
    assert candidate_metrics
    first_metric = candidate_metrics[0]
    assert isinstance(first_metric, dict)
    assert first_metric["future_5d_return_mean"] is None
    with pytest.raises(KeyError, match="future_5d_return_validation_only"):
        svc._summarize_shadow_candidate_validation_window(
            frame=missing_numeric_column,
            window_id="missing_column",
            window_type="fixture",
        )


def test_validation_report_turning_provider_matches_facade_on_ambiguous_fixture() -> None:
    actual_dates = [pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-10")]
    predicted_dates = [pd.Timestamp("2024-01-04"), pd.Timestamp("2024-01-20")]

    expected = {
        "actual_count": 2,
        "predicted_count": 2,
        "captured_count": 1,
        "missed_count": 1,
        "false_positive_count": 1,
        "capture_rate": 0.5,
        "false_positive_rate": 0.5,
        "tolerance_days": 2,
        "actual_dates_sample": ["2024-01-03", "2024-01-10"],
        "predicted_dates_sample": ["2024-01-04", "2024-01-20"],
        "missed_turn_samples": [
            {
                "actual_turn_date": "2024-01-10",
                "nearest_predicted_turn_date": "2024-01-04",
                "nearest_delta_days": 6,
            }
        ],
    }

    assert market_env_core._evaluate_turn_points(
        actual_dates,
        predicted_dates,
        tolerance_days=2,
    ) == expected
    assert svc._evaluate_turn_points(actual_dates, predicted_dates, tolerance_days=2) == expected
    assert svc._evaluate_turn_points.__code__ is market_env_core._evaluate_turn_points.__code__


def test_validation_report_write_mode_preserves_fixed_fixture_payload_and_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_single_index_demo_pointer(tmp_path, symbol="000300.SH")

    no_write = svc.generate_market_env_validation_report(write=False)
    assert "artifacts" not in no_write
    assert not (tmp_path / svc.MARKET_ENV_VALIDATION_LAST_PATH).exists()

    written = svc.generate_market_env_validation_report(write=True)
    comparable_no_write = {
        key: value
        for key, value in no_write.items()
        if key not in {"generated_at_utc", "run_id", "artifacts"}
    }
    comparable_written = {
        key: value
        for key, value in written.items()
        if key not in {"generated_at_utc", "run_id", "artifacts"}
    }
    assert comparable_written == comparable_no_write
    assert set(svc.__all__) == {
        "MARKET_ENV_VALIDATION_HISTORY_DIR",
        "MARKET_ENV_VALIDATION_LAST_PATH",
        "MARKET_ENV_VALIDATION_SCHEMA_VERSION",
        "ValidationConfig",
        "build_rl_observation_probability_candidate_export_payload",
        "build_market_env_shadow_training_manifest_payload",
        "build_low_volatility_shadow_candidate_research_payload",
        "generate_market_env_validation_report",
        "write_rl_observation_probability_candidate_export_artifact",
        "write_market_env_shadow_training_manifest_artifact",
        "write_low_volatility_shadow_candidate_research_artifact",
    }

    artifacts = written.get("artifacts")
    assert isinstance(artifacts, dict)
    last_path = tmp_path / str(artifacts["last"])
    history_path = tmp_path / str(artifacts["history"])
    assert last_path == tmp_path / svc.MARKET_ENV_VALIDATION_LAST_PATH
    assert history_path.parent == tmp_path / svc.MARKET_ENV_VALIDATION_HISTORY_DIR
    expected_persisted_payload = json.loads(json.dumps(written, ensure_ascii=False))
    assert json.loads(last_path.read_text(encoding="utf-8")) == expected_persisted_payload
    assert json.loads(history_path.read_text(encoding="utf-8")) == expected_persisted_payload


def test_generate_market_env_validation_report_no_write_empty_pointer_is_readonly(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    pointer_path = tmp_path / "runtime_data" / "missing_market_env_daily_facts_last.json"

    out = svc.generate_market_env_validation_report(write=False, pointer_path=pointer_path)

    assert out["schema_version"] == "market_env_validation_v1"
    assert out["status"] == "no_data"
    assert out["by_index_symbol"] == {}
    assert out["summary"] == {}
    assert out["recommendations"] == []
    inputs = out["inputs"]
    assert isinstance(inputs, dict)
    assert all(isinstance(key, str) for key in inputs)
    assert inputs["daily_facts_pointer_path"] == str(pointer_path).replace("\\", "/")
    assert "artifacts" not in out
    assert not (tmp_path / "runtime_data" / "market_env_validation_last.json").exists()


def test_index_minute_30m_validation_read_missing_date_stays_readonly_skip() -> None:
    out = svc._build_index_minute_30m_validation_read(as_of_date="")

    assert out == {
        "status": "skipped",
        "reason": "as_of_date_missing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "no_behavior_change": True,
    }
