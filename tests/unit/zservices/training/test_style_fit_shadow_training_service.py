"""
文件路径：tests/unit/zservices/training/test_style_fit_shadow_training_service.py
文件名：test_style_fit_shadow_training_service.py
文件职责：
- 验证监督式 `style_fit shadow` 能复用现有样本与特征工具产出影子模型；
- 验证重训失败时会保留上一版成功 shadow 元数据，避免消费者读到空白状态。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from zservices.training.style_fit_shadow_training_service import (
    _build_style_fit_feature_row,
    _resolve_style_fit_training_context,
    train_style_fit_shadow_supervised,
)


class _BacktestCfg:
    commission = 0.001
    slippage = 0.001


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


def _require_string_rows(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _require_string(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def test_train_style_fit_shadow_supervised_trains_models_and_writes_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    samples = [
        SimpleNamespace(as_of_date=f"2026-03-{day:02d}", trader_type="stable", symbol=f"6000{day:02d}.SH")
        for day in range(1, 15)
    ] + [
        SimpleNamespace(as_of_date=f"2026-03-{day:02d}", trader_type="trend", symbol=f"3000{day:02d}.SZ")
        for day in range(1, 15)
    ]

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        lambda **kwargs: (
            samples,
            {"selection_record_count": len(samples), "unique_symbols": len(samples), "by_trader_counts": {"stable": 14, "trend": 14}},
        ),
    )

    def _fake_build(**kwargs: object) -> tuple[dict[str, float], float, dict[str, str]]:
        seq = float(int(str(kwargs["as_of_date"]).split("-")[-1]))
        return (
            {
                "avg_amount_60d": 100.0 + seq,
                "avg_volume_60d": 200.0 + seq,
                "volatility_20d": 0.02 + seq * 0.001,
                "return_20d": 0.01 + seq * 0.002,
            },
            0.03 if seq % 2 == 0 else -0.01,
            {
                "label_family": "quality_guard_v2" if kwargs["trader_type"] == "stable" else "trend_retention_v2",
                "label_version": "demo_label",
            },
        )

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._build_style_fit_features_and_label",
        _fake_build,
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.get_backtest_config",
        lambda: _BacktestCfg(),
    )

    result = train_style_fit_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        selector_manifest={
            "as_of_date": "2026-03-31",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "trader_types": ["stable", "trend"],
            "horizon_days_by_trader": {"stable": 20, "trend": 10},
        },
        selector_version_id="lgbm_ranker__2026-03-31__job_demo",
        job_id="job_demo",
    )

    assert result["success"] is True
    assert result["status"] == "supervised_shadow_trained"
    shadow_meta = _require_mapping(result["resolved_shadow_metadata"])
    models = _require_mapping_rows(result["models"])
    first_model = models[0]
    score_calibration = _require_mapping(first_model["score_calibration"])
    sample_weight_summary = _require_mapping(first_model["sample_weight_summary"])
    assert shadow_meta["style_fit_source_mode"] == "supervised"
    assert shadow_meta["style_fit_shadow_version_id"] == "supervised_shadow::lgbm_ranker__2026-03-31__job_demo"
    artifact_path = runtime_dir / _require_string(shadow_meta["style_fit_shadow_artifact_path"]).replace(
        "runtime_data/", "", 1
    )
    assert artifact_path.exists()
    assert any(item["trader_type"] == "stable" and item["success"] for item in models)
    assert any(item["trader_type"] == "trend" and item["success"] for item in models)
    assert first_model["label_version"] == "style_fit_shadow_label_trader_aligned_v1"
    assert score_calibration["method"] == "empirical_quantile_v1"
    assert first_model["sample_weight_policy"] == "uniform_v1"
    assert sample_weight_summary["mean"] == 1.0
    artifact_payload = _require_mapping(json.loads(artifact_path.read_text(encoding="utf-8")))
    score_calibration_by_trader = _require_mapping(artifact_payload["score_calibration_by_trader"])
    stable_score_calibration = _require_mapping(score_calibration_by_trader["stable"])
    sample_weight_policy_by_trader = _require_mapping(artifact_payload["sample_weight_policy_by_trader"])
    assert stable_score_calibration["method"] == "empirical_quantile_v1"
    assert sample_weight_policy_by_trader["stable"] == "uniform_v1"


def test_train_style_fit_shadow_supervised_keeps_previous_metadata_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        lambda **kwargs: (
            [SimpleNamespace(as_of_date="2026-03-01", trader_type="stable", symbol="600001.SH")],
            {"selection_record_count": 1, "unique_symbols": 1, "by_trader_counts": {"stable": 1}},
        ),
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._build_style_fit_features_and_label",
        lambda **kwargs: None,
    )

    result = train_style_fit_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        selector_manifest={
            "as_of_date": "2026-03-31",
            "trader_types": ["stable"],
        },
        selector_version_id="lgbm_ranker__2026-03-31__job_demo",
        job_id="job_demo",
        previous_registry_metadata={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::selector_prev",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/prev.json",
            "style_fit_shadow_trained_at": "2026-03-30T09:00:00+08:00",
        },
    )

    assert result["success"] is False
    assert result["status"] == "stale_previous_version_kept"
    shadow_meta = _require_mapping(result["resolved_shadow_metadata"])
    assert shadow_meta["style_fit_source_mode"] == "supervised"
    assert shadow_meta["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    assert shadow_meta["style_fit_shadow_status"] == "stale_previous_version_kept"


def test_train_style_fit_shadow_supervised_caps_explorer_daily_samples(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    samples = [
        SimpleNamespace(as_of_date="2026-03-01", trader_type="explorer", symbol=f"300{i:03d}.SZ")
        for i in range(50)
    ]

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        lambda **kwargs: (
            samples,
            {"selection_record_count": len(samples), "unique_symbols": len(samples), "by_trader_counts": {"explorer": 50}},
        ),
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._build_style_fit_features_and_label",
        lambda **kwargs: (
            {
                "avg_amount_60d": 100.0,
                "avg_volume_60d": 200.0,
                "volatility_20d": 0.03,
                "return_20d": -0.02,
                "amplitude_mean_20d": 0.05,
                "crash_tail_ratio_20d": 0.10,
                "return_skew_20d": -0.20,
                "pullback_from_20d_high": -0.08,
                "trend_persistence_10d": 0.4,
                "return_5d": 0.02,
                "return_10d": 0.01,
                "rebound_from_10d_low": 0.04,
                "volume_recovery_ratio_5d": 0.15,
                "repair_zone_score_20d": 0.85,
                "repair_overheat_excess_20d": 0.0,
                "repair_falling_knife_excess_20d": 0.0,
                "volatility_contraction_ratio_5d_20d": 0.20,
            },
            0.01,
            {"label_family": "structural_repair_v1", "label_version": "demo_explorer_label"},
        ),
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.get_backtest_config",
        lambda: _BacktestCfg(),
    )

    result = train_style_fit_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        selector_manifest={
            "as_of_date": "2026-03-31",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "trader_types": ["explorer"],
            "horizon_days_by_trader": {"explorer": 5},
        },
        selector_version_id="lgbm_ranker__2026-03-31__job_demo",
        job_id="job_demo",
    )

    assert result["success"] is True
    model_row = _require_mapping_rows(result["models"])[0]
    sample_cap = _require_mapping(model_row["sample_cap"])
    score_calibration = _require_mapping(model_row["score_calibration"])
    sample_weight_summary = _require_mapping(model_row["sample_weight_summary"])
    feature_cols = _require_string_rows(model_row["feature_cols"])
    assert model_row["trader_type"] == "explorer"
    assert sample_cap["cap_per_day"] == 30
    assert sample_cap["dropped_samples"] == 20
    assert model_row["row_count"] == 30
    assert score_calibration["sample_count"] == 30
    assert model_row["sample_weight_policy"] == "explorer_repair_focus_v1"
    assert 0.15 <= _require_float(sample_weight_summary["min"]) <= _require_float(
        sample_weight_summary["max"]
    ) <= 2.5
    assert "return_5d" in feature_cols
    assert "return_10d" in feature_cols
    assert "rebound_from_10d_low" in feature_cols
    assert "volume_recovery_ratio_5d" in feature_cols
    assert "repair_zone_score_20d" in feature_cols
    assert "repair_overheat_excess_20d" in feature_cols
    assert "repair_falling_knife_excess_20d" in feature_cols
    assert "volatility_contraction_ratio_5d_20d" in feature_cols


def test_resolve_style_fit_training_context_uses_mixed_registry_current() -> None:
    context = _resolve_style_fit_training_context(
        selector_manifest={
            "trader_types": ["stable"],
            "horizon_days_by_trader": {"stable": 20},
        },
        previous_registry_metadata={
            "label_version_by_trader": {
                "stable": "label_v7_industry_neutral_stable_compounding_quality_floor_v1_h12",
                "trend": "label_v7_trend_retention_v2_h10",
                "opportunistic": "label_v7_industry_neutral_asymmetric_offense_v2_h5",
                "explorer": "label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5",
            },
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1",
                "explorer": "explorer_v11_1_structure_plus_energy_v1",
            },
            "selector_model_matrix_by_trader": {
                "stable": {"model_path": "stable.pkl"},
                "trend": {"model_path": "trend.pkl"},
                "opportunistic": {"model_path": "opportunistic.pkl"},
                "explorer": {"model_path": "explorer.pkl"},
            },
            "targeted_adopt_trader_types": ["stable"],
        },
    )

    assert context["context_source"] == "previous_registry_metadata_mixed_current"
    assert context["is_mixed_formal_current"] is True
    assert context["trader_types"] == ["stable", "trend", "opportunistic", "explorer"]
    assert context["horizon_days_by_trader"] == {
        "stable": 20,
        "trend": 10,
        "opportunistic": 5,
        "explorer": 5,
    }


def test_train_style_fit_shadow_supervised_uses_mixed_registry_current_even_if_manifest_is_single_trader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    trader_types = ["stable", "trend", "opportunistic", "explorer"]
    samples = []
    for trader_type in trader_types:
        for day in range(1, 15):
            samples.append(
                SimpleNamespace(
                    as_of_date=f"2026-03-{day:02d}",
                    trader_type=trader_type,
                    symbol=f"{trader_type[:2]}{day:04d}.SZ",
                )
            )

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        lambda **kwargs: (
            samples,
            {
                "selection_record_count": len(samples),
                "unique_symbols": len(samples),
                "by_trader_counts": {trader_type: 14 for trader_type in trader_types},
            },
        ),
    )

    captured_horizons: dict[str, int] = {}

    def _fake_build(**kwargs: object) -> tuple[dict[str, float], float, dict[str, str]]:
        trader_type = str(kwargs["trader_type"])
        captured_horizons[trader_type] = _require_int(kwargs["horizon_days"])
        seq = float(int(str(kwargs["as_of_date"]).split("-")[-1]))
        return (
            {
                "avg_amount_60d": 100.0 + seq,
                "avg_volume_60d": 200.0 + seq,
                "volatility_20d": 0.02 + seq * 0.001,
                "return_20d": 0.01 + seq * 0.002,
                "turnover_spike_freq_20d": 0.2,
                "gap_up_freq_20d": 0.1,
                "amplitude_mean_20d": 0.04,
                "return_skew_20d": 0.0,
                "trend_persistence_10d": 0.5,
                "crash_tail_ratio_20d": 0.05,
                "pullback_from_20d_high": -0.05,
                "return_5d": 0.03,
                "return_10d": 0.04,
                "rebound_from_10d_low": 0.04,
                "volume_recovery_ratio_5d": 0.1,
                "repair_zone_score_20d": 0.7,
                "repair_overheat_excess_20d": 0.0,
                "repair_falling_knife_excess_20d": 0.0,
                "volatility_contraction_ratio_5d_20d": 0.1,
            },
            0.03 if seq % 2 == 0 else -0.01,
            {
                "label_family": f"{trader_type}_demo",
                "label_version": "demo_label",
            },
        )

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._build_style_fit_features_and_label",
        _fake_build,
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.get_backtest_config",
        lambda: _BacktestCfg(),
    )

    result = train_style_fit_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        selector_manifest={
            "as_of_date": "2026-03-31",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "trader_types": ["stable"],
            "horizon_days_by_trader": {"stable": 20},
        },
        selector_version_id="lgbm_ranker__2026-03-31__job_demo",
        job_id="job_demo",
        previous_registry_metadata={
            "label_version_by_trader": {
                "stable": "label_v7_industry_neutral_stable_compounding_quality_floor_v1_h12",
                "trend": "label_v7_trend_retention_v2_h10",
                "opportunistic": "label_v7_industry_neutral_asymmetric_offense_v2_h5",
                "explorer": "label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5",
            },
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1",
                "explorer": "explorer_v11_1_structure_plus_energy_v1",
            },
            "selector_model_matrix_by_trader": {
                "stable": {"model_path": "stable.pkl"},
                "trend": {"model_path": "trend.pkl"},
                "opportunistic": {"model_path": "opportunistic.pkl"},
                "explorer": {"model_path": "explorer.pkl"},
            },
            "targeted_adopt_trader_types": ["stable"],
        },
    )

    assert result["success"] is True
    maintenance = _require_mapping(result["maintenance"])
    models = _require_mapping_rows(result["models"])
    assert maintenance["training_context_source"] == "previous_registry_metadata_mixed_current"
    assert _require_string_rows(maintenance["training_trader_types"]) == trader_types
    assert captured_horizons == {
        "stable": 20,
        "trend": 10,
        "opportunistic": 5,
        "explorer": 5,
    }
    trained_traders = [item["trader_type"] for item in models if item.get("success")]
    assert trained_traders == trader_types
    artifact_path = runtime_dir / _require_string(result["artifact_manifest_path"]).replace(
        "runtime_data/", "", 1
    )
    artifact_payload = _require_mapping(json.loads(artifact_path.read_text(encoding="utf-8")))
    training_context = _require_mapping(artifact_payload["training_context"])
    assert training_context["context_source"] == "previous_registry_metadata_mixed_current"
    assert _require_string_rows(training_context["trader_types"]) == trader_types


def test_build_style_fit_feature_row_adds_explorer_repair_features() -> None:
    dates = [f"2026-03-{day:02d}" for day in range(1, 26)]
    close = [10.0 + day * 0.1 for day in range(25)]
    frame = {
        "date": dates,
        "open": close,
        "high": [value * 1.02 for value in close],
        "low": [value * 0.98 for value in close],
        "close": close,
        "volume": [1000 + day * 10 for day in range(25)],
    }

    features = _build_style_fit_feature_row(ohlcv_df=pd.DataFrame(frame), as_of_date="2026-03-25")

    assert features is not None
    assert features["return_5d"] > 0.0
    assert features["return_10d"] > 0.0
    assert features["rebound_from_10d_low"] > 0.0
    assert features["volume_recovery_ratio_5d"] > 0.0
    assert 0.0 <= features["repair_zone_score_20d"] <= 1.0
    assert features["repair_overheat_excess_20d"] > 0.0
    assert features["repair_falling_knife_excess_20d"] == 0.0
    assert features["volatility_contraction_ratio_5d_20d"] <= 1.0
