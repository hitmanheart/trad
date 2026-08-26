"""
文件路径：tests/unit/zservices/training/test_style_fit_shadow_training_service.py
文件名：test_style_fit_shadow_training_service.py
文件职责：
- 验证监督式 `style_fit shadow` 能复用现有样本与特征工具产出影子模型；
- 验证重训失败时会保留上一版成功 shadow 元数据，避免消费者读到空白状态。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from zservices.training.lgbm_training_runtime import _load_selection_samples
from zservices.training.style_fit_shadow_training_service import (
    _build_style_fit_feature_row,
    _build_style_fit_features_and_label,
    _resolve_style_fit_training_context,
    _split_style_fit_train_validation_by_date,
    _StyleFitLabelDrop,
    train_style_fit_shadow_supervised,
)


class _BacktestCfg:
    commission = 0.001
    slippage = 0.001


class _CapturingPipeline:
    last_fit: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None
    fit_calls: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []

    def __init__(self, *, steps: object) -> None:
        self.steps = steps

    def fit(
        self,
        X: np.ndarray,
        y: np.ndarray,
        *,
        model__sample_weight: np.ndarray,
    ) -> _CapturingPipeline:
        type(self).last_fit = (X.copy(), y.copy(), model__sample_weight.copy())
        type(self).fit_calls.append(type(self).last_fit)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.zeros(len(X), dtype=float)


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
    research_root = runtime_dir / "research" / "stylefit_v3_smoke"
    model_dir = research_root / "models"
    artifact_dir = research_root / "manifests"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    samples = [SimpleNamespace(as_of_date=f"2026-03-{day:02d}", trader_type="stable", symbol=f"6000{day:02d}.SH") for day in range(1, 21)] + [
        SimpleNamespace(as_of_date=f"2026-03-{day:02d}", trader_type="trend", symbol=f"3000{day:02d}.SZ") for day in range(1, 21)
    ]

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        lambda **kwargs: (
            samples,
            {
                "selection_record_count": len(samples),
                "unique_symbols": len(samples),
                "by_trader_counts": {"stable": 20, "trend": 20},
                "selection_snapshot_file_count": 20,
                "selection_snapshot_content_sha256": "a" * 64,
                "selection_snapshot_content_hash_strategy": ("sha256_v1_sorted_filename_len_u32be_content_len_u64be_raw_bytes"),
            },
        ),
    )

    def _fake_build(**kwargs: object) -> tuple[dict[str, float], float, dict[str, str], str]:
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
            str(kwargs["as_of_date"]),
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
        artifact_dir=artifact_dir,
        training_as_of_date="2026-03-31",
    )

    assert result["success"] is True
    assert result["status"] == "supervised_shadow_trained"
    shadow_meta = _require_mapping(result["resolved_shadow_metadata"])
    models = _require_mapping_rows(result["models"])
    first_model = models[0]
    score_calibration = _require_mapping(first_model["score_calibration"])
    sample_weight_summary = _require_mapping(first_model["sample_weight_summary"])
    assert shadow_meta["style_fit_source_mode"] == "supervised"
    assert shadow_meta["style_fit_shadow_version_id"] == ("supervised_shadow::style_fit_shadow_supervised_v3::lgbm_ranker__2026-03-31__job_demo::job_demo")
    assert shadow_meta["style_fit_shadow_design_version"] == "style_fit_shadow_supervised_v3"
    artifact_path = runtime_dir / _require_string(shadow_meta["style_fit_shadow_artifact_path"]).replace("runtime_data/", "", 1)
    assert artifact_path.exists()
    assert any(item["trader_type"] == "stable" and item["success"] for item in models)
    assert any(item["trader_type"] == "trend" and item["success"] for item in models)
    assert first_model["label_version"] == "style_fit_shadow_label_trader_aligned_v1"
    assert score_calibration["method"] == "empirical_quantile_v1"
    assert first_model["sample_weight_policy"] == "uniform_v1"
    assert sample_weight_summary["mean"] == 1.0
    artifact_payload = _require_mapping(json.loads(artifact_path.read_text(encoding="utf-8")))
    selection_sample_stats = _require_mapping(artifact_payload["selection_sample_stats"])
    assert selection_sample_stats["selection_snapshot_file_count"] == 20
    assert selection_sample_stats["selection_snapshot_content_sha256"] == "a" * 64
    assert artifact_payload["design_version"] == "style_fit_shadow_supervised_v3"
    assert artifact_payload["selector_as_of_date"] == "2026-03-31"
    assert first_model["selector_as_of_date"] == "2026-03-31"
    for key in (
        "style_fit_source_mode",
        "style_fit_shadow_version_id",
        "style_fit_shadow_design_version",
        "style_fit_shadow_label_version",
        "style_fit_shadow_artifact_path",
        "style_fit_shadow_trained_at",
        "style_fit_shadow_status",
    ):
        assert artifact_payload[key] == shadow_meta[key]
    score_calibration_by_trader = _require_mapping(artifact_payload["score_calibration_by_trader"])
    stable_score_calibration = _require_mapping(score_calibration_by_trader["stable"])
    sample_weight_policy_by_trader = _require_mapping(artifact_payload["sample_weight_policy_by_trader"])
    assert stable_score_calibration["method"] == "empirical_quantile_v1"
    assert sample_weight_policy_by_trader["stable"] == "uniform_v1"


def test_train_style_fit_shadow_rejects_missing_selector_manifest_identity(
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = runtime_dir / "research" / "stylefit_missing_identity" / "models"
    artifact_dir = runtime_dir / "research" / "stylefit_missing_identity" / "manifests"

    result = train_style_fit_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        selector_manifest={"as_of_date": "2026-03-31", "trader_types": ["stable"]},
        selector_version_id="selector_missing_manifest_path",
        job_id="missing_manifest_path",
        artifact_dir=artifact_dir,
        training_as_of_date="2026-03-31",
        previous_registry_metadata={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::previous",
            "style_fit_shadow_artifact_path": "runtime_data/research/stylefit_previous.json",
            "style_fit_shadow_trained_at": "2026-03-30T09:00:00+08:00",
        },
    )

    assert result["success"] is False
    assert result["status"] == "stale_previous_version_kept"
    assert result["error"] == "style_fit_requires_selector_manifest_path"
    maintenance = _require_mapping(result["maintenance"])
    assert maintenance["formal_use_allowed"] is False
    assert not artifact_dir.exists()


def test_train_style_fit_shadow_supervised_keeps_features_labels_and_weights_aligned_after_sort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = runtime_dir / "research" / "stylefit_alignment_v3" / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir = runtime_dir / "research" / "stylefit_alignment_v3" / "manifests"
    samples = [SimpleNamespace(as_of_date=f"2026-03-{day:02d}", trader_type="stable", symbol=symbol) for day in range(1, 11) for symbol in ["B", "A", "D", "C", "E"]]
    value_by_symbol = {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0, "E": 5.0}

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        lambda **kwargs: (
            samples,
            {"selection_record_count": len(samples), "unique_symbols": len(samples), "by_trader_counts": {"stable": 5}},
        ),
    )

    def _fake_build(**kwargs: object) -> tuple[dict[str, float], float, dict[str, str], str]:
        value = value_by_symbol[str(kwargs["symbol"])]
        return (
            {
                "avg_amount_60d": value,
                "avg_volume_60d": 100.0 + value,
                "volatility_20d": 0.01 + value / 100.0,
                "return_20d": value / 10.0,
            },
            value * 10.0,
            {"label_family": "alignment_test", "label_version": "alignment_test_v1"},
            str(kwargs["as_of_date"]),
        )

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._build_style_fit_features_and_label",
        _fake_build,
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._compute_style_fit_sample_weight",
        lambda **kwargs: (float(kwargs["features"]["avg_amount_60d"]) * 100.0, {"policy": "alignment_test"}),
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.get_backtest_config",
        lambda: _BacktestCfg(),
    )
    monkeypatch.setattr("sklearn.pipeline.Pipeline", _CapturingPipeline)
    _CapturingPipeline.last_fit = None
    _CapturingPipeline.fit_calls = []

    result = train_style_fit_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        selector_manifest={
            "as_of_date": "2026-03-31",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/alignment.json",
            "trader_types": ["stable"],
            "horizon_days_by_trader": {"stable": 20},
        },
        selector_version_id="lgbm_ranker__2026-03-31__alignment_test",
        job_id="alignment_test",
        artifact_dir=artifact_dir,
        training_as_of_date="2026-03-31",
        min_train_rows_per_trader=5,
    )

    assert result["success"] is True
    assert result["artifact_manifest_path"] == ("runtime_data/research/stylefit_alignment_v3/manifests/2026-03-31_style_fit_shadow_manifest__alignment_test.json")
    assert artifact_dir.is_dir()
    assert not (runtime_dir / "style_fit_shadow_supervised").exists()
    assert len(_CapturingPipeline.fit_calls) == 2
    X_train, y_train, w_train = _CapturingPipeline.fit_calls[0]
    X_deployment, y_deployment, w_deployment = _CapturingPipeline.fit_calls[1]
    assert X_train[:5, 0].tolist() == [1.0, 2.0, 3.0, 4.0, 5.0]
    assert y_train[:5].tolist() == [10.0, 20.0, 30.0, 40.0, 50.0]
    assert w_train[:5].tolist() == [100.0, 200.0, 300.0, 400.0, 500.0]
    assert len(X_train) == 40
    assert len(X_deployment) == len(y_deployment) == len(w_deployment) == 50


def test_split_style_fit_validation_keeps_dates_whole_and_purges_label_overlap() -> None:
    rows = []
    for day in range(1, 11):
        for symbol in ("A", "B"):
            label_exit = "2026-03-09" if day == 7 else f"2026-03-{day:02d}"
            rows.append(
                {
                    "as_of_date": f"2026-03-{day:02d}",
                    "symbol": symbol,
                    "__label_exit_date": label_exit,
                }
            )

    train, validation, summary = _split_style_fit_train_validation_by_date(pd.DataFrame(rows))

    assert set(train["as_of_date"]) == {
        "2026-03-01",
        "2026-03-02",
        "2026-03-03",
        "2026-03-04",
        "2026-03-05",
        "2026-03-06",
        "2026-03-08",
    }
    assert set(validation["as_of_date"]) == {"2026-03-09", "2026-03-10"}
    assert summary["validation_start_date"] == "2026-03-09"
    assert summary["purged_train_row_count"] == 2
    assert summary["purged_train_date_count"] == 1
    assert summary["validation_metric_scope"] == "internal_time_holdout_not_promotion_evidence"


def test_split_style_fit_validation_rejects_single_date_even_with_many_rows() -> None:
    frame = pd.DataFrame(
        [
            {
                "as_of_date": "2026-03-01",
                "symbol": f"S{index}",
                "__label_exit_date": "2026-03-01",
            }
            for index in range(100)
        ]
    )

    with pytest.raises(ValueError, match="insufficient_unique_dates_for_temporal_validation"):
        _split_style_fit_train_validation_by_date(frame)


def test_train_style_fit_shadow_supervised_anchors_window_and_records_label_maturity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = runtime_dir / "research" / "stylefit_alignment_v2" / "models"
    artifact_dir = runtime_dir / "research" / "stylefit_alignment_v2" / "manifests"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    samples = [
        SimpleNamespace(
            as_of_date=f"2026-07-{day:02d}",
            trader_type="stable",
            symbol=f"6000{day:02d}.SH",
        )
        for day in range(1, 11)
    ]
    captured_load_args: dict[str, object] = {}

    def _fake_load(**kwargs: object) -> tuple[list[SimpleNamespace], dict[str, object]]:
        captured_load_args.update(kwargs)
        return samples, {
            "selection_record_count": len(samples),
            "unique_symbols": len(samples),
            "by_trader_counts": {"stable": len(samples)},
        }

    def _fake_build(
        **kwargs: object,
    ) -> tuple[dict[str, float], float, dict[str, str], str] | _StyleFitLabelDrop:
        day = int(str(kwargs["as_of_date"]).split("-")[-1])
        if day == 10:
            return _StyleFitLabelDrop(
                reason="label_exit_after_training_as_of_date",
                label_exit_date="2026-07-21",
            )
        value = float(day)
        return (
            {
                "avg_amount_60d": 100.0 + value,
                "avg_volume_60d": 200.0 + value,
                "volatility_20d": 0.02 + value / 1000.0,
                "return_20d": value / 100.0,
            },
            value / 100.0,
            {"label_family": "maturity_test", "label_version": "maturity_test_v1"},
            str(kwargs["as_of_date"]),
        )

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        _fake_load,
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
            "as_of_date": "2026-08-19",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/maturity.json",
            "trader_types": ["stable"],
            "horizon_days_by_trader": {"stable": 12},
        },
        selector_version_id="maturity_test",
        job_id="maturity_test",
        artifact_dir=artifact_dir,
        training_as_of_date="2026-07-20",
        window_days=365,
        min_train_rows_per_trader=5,
    )

    assert captured_load_args["as_of_date"] == date(2026, 7, 20)
    assert result["training_as_of_date"] == "2026-07-20"
    assert result["window_start_date"] == "2025-07-20"
    assert result["label_maturity_policy"] == ("label_exit_trading_date_lte_training_as_of_date_v1")
    assert result["label_maturity_drop_counts_by_trader"] == {"stable": 1}
    assert result["artifact_manifest_path"] == ("runtime_data/research/stylefit_alignment_v2/manifests/2026-07-20_style_fit_shadow_manifest__maturity_test.json")
    artifact_path = runtime_dir / _require_string(result["artifact_manifest_path"]).replace("runtime_data/", "", 1)
    artifact = _require_mapping(json.loads(artifact_path.read_text(encoding="utf-8")))
    assert artifact["training_as_of_date"] == "2026-07-20"
    assert artifact["selector_as_of_date"] == "2026-08-19"
    assert artifact["window_start_date"] == "2025-07-20"
    assert artifact["label_maturity_drop_counts_by_trader"] == {"stable": 1}
    model = _require_mapping_rows(artifact["models"])[0]
    assert model["drop_reasons"] == {"label_exit_after_training_as_of_date": 1}
    assert model["label_exit_date_max"] == "2026-07-09"


@pytest.mark.parametrize(
    ("model_dir_kind", "artifact_dir_kind", "error"),
    [
        (
            "research",
            "missing",
            "style_fit_v3_training_requires_explicit_artifact_dir",
        ),
        (
            "formal",
            "research",
            "style_fit_v3_training_model_dir_must_be_research_isolated",
        ),
        (
            "research",
            "formal",
            "style_fit_v3_training_artifact_dir_must_be_research_isolated",
        ),
    ],
)
def test_historical_style_fit_training_requires_research_isolated_outputs(
    tmp_path: Path,
    model_dir_kind: str,
    artifact_dir_kind: str,
    error: str,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    research_root = runtime_dir / "research" / "stylefit_alignment_v2"
    model_dir = research_root / "models" if model_dir_kind == "research" else tmp_path / "models"
    artifact_dir = None if artifact_dir_kind == "missing" else research_root / "manifests" if artifact_dir_kind == "research" else runtime_dir / "style_fit_shadow_supervised"

    with pytest.raises(ValueError, match=error):
        train_style_fit_shadow_supervised(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            selector_manifest={},
            selector_version_id="historical_research_guard_test",
            job_id="historical_research_guard_test",
            artifact_dir=artifact_dir,
            training_as_of_date="2026-07-20",
        )


def test_build_style_fit_label_maturity_uses_actual_trading_exit_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = pd.bdate_range("2026-03-02", periods=80)
    close = np.linspace(10.0, 18.0, len(dates))
    frame = pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": np.linspace(1000.0, 2000.0, len(dates)),
        }
    )

    class _Manager:
        def get_stock_data(self, **_kwargs: object) -> pd.DataFrame:
            return frame.copy()

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.get_local_unified_data_manager",
        lambda: _Manager(),
    )
    base_date = dates[60].date().isoformat()
    exit_date = dates[63].date()
    before_exit = dates[62].date()

    immature = _build_style_fit_features_and_label(
        symbol="600001.SH",
        as_of_date=base_date,
        trader_type="stable",
        horizon_days=2,
        lookback_days=90,
        commission=0.001,
        slippage=0.001,
        label_maturity_cutoff_date=before_exit,
    )
    assert isinstance(immature, _StyleFitLabelDrop)
    assert immature.reason == "label_exit_after_training_as_of_date"
    assert immature.label_exit_date == exit_date.isoformat()

    mature = _build_style_fit_features_and_label(
        symbol="600001.SH",
        as_of_date=base_date,
        trader_type="stable",
        horizon_days=2,
        lookback_days=90,
        commission=0.001,
        slippage=0.001,
        label_maturity_cutoff_date=exit_date,
    )
    assert isinstance(mature, tuple)
    assert mature[3] == exit_date.isoformat()


def test_load_selection_samples_anchors_both_window_bounds_to_as_of_date(
    tmp_path: Path,
) -> None:
    history_dir = tmp_path / "runtime_data" / "stock_selection_history"
    history_dir.mkdir(parents=True)
    for snapshot_date, symbol in (
        ("2025-07-19", "TOO_EARLY"),
        ("2025-07-20", "WINDOW_START"),
        ("2026-07-20", "WINDOW_END"),
        ("2026-07-21", "TOO_LATE"),
    ):
        payload = {"stock_selection_by_trader": {"stable": {"selected_symbols": [symbol], "used_moe": False}}}
        (history_dir / f"{snapshot_date}_stock_selection_by_trader.json").write_text(
            json.dumps(payload),
            encoding="utf-8",
        )

    samples, stats = _load_selection_samples(
        runtime_dir=tmp_path / "runtime_data",
        window_days=365,
        as_of_date=date(2026, 7, 20),
    )

    assert [sample.symbol for sample in samples] == ["WINDOW_START", "WINDOW_END"]
    assert stats["window_start_date"] == "2025-07-20"
    assert stats["window_end_date"] == "2026-07-20"
    assert stats["selection_snapshot_file_count"] == 2
    assert stats["selection_snapshot_content_hash_strategy"] == ("sha256_v1_sorted_filename_len_u32be_content_len_u64be_raw_bytes")


def test_load_selection_samples_content_hash_changes_when_included_snapshot_changes(
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_history"
    history_dir.mkdir(parents=True)
    snapshot_path = history_dir / "2026-07-20_stock_selection_by_trader.json"

    def _write_snapshot(symbol: str) -> None:
        snapshot_path.write_text(
            json.dumps(
                {
                    "stock_selection_by_trader": {
                        "stable": {
                            "selected_symbols": [symbol],
                            "used_moe": False,
                        }
                    }
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )

    _write_snapshot("600001.SH")
    _, before = _load_selection_samples(
        runtime_dir=runtime_dir,
        window_days=365,
        as_of_date=date(2026, 7, 20),
    )
    _, repeated = _load_selection_samples(
        runtime_dir=runtime_dir,
        window_days=365,
        as_of_date=date(2026, 7, 20),
    )
    _write_snapshot("600002.SH")
    _, after = _load_selection_samples(
        runtime_dir=runtime_dir,
        window_days=365,
        as_of_date=date(2026, 7, 20),
    )

    assert before["selection_snapshot_file_count"] == 1
    assert after["selection_snapshot_file_count"] == 1
    assert before["selection_record_count"] == after["selection_record_count"] == 1
    assert before["selection_snapshot_content_sha256"] == repeated["selection_snapshot_content_sha256"]
    assert before["selection_snapshot_content_sha256"] != after["selection_snapshot_content_sha256"]


def test_train_style_fit_shadow_supervised_keeps_previous_metadata_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    research_root = runtime_dir / "research" / "stylefit_failure"
    model_dir = research_root / "models"
    artifact_dir = research_root / "manifests"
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
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/previous.json",
            "trader_types": ["stable"],
        },
        selector_version_id="lgbm_ranker__2026-03-31__job_demo",
        job_id="job_demo",
        artifact_dir=artifact_dir,
        training_as_of_date="2026-03-31",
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


def test_train_style_fit_shadow_supervised_rejects_partial_trader_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    research_root = runtime_dir / "research" / "stylefit_partial"
    model_dir = research_root / "models"
    artifact_dir = research_root / "manifests"
    model_dir.mkdir(parents=True, exist_ok=True)

    samples = [
        SimpleNamespace(
            as_of_date=f"2026-03-{day:02d}",
            trader_type=trader_type,
            symbol=f"{day:02d}{index:04d}.SZ",
        )
        for trader_type, index in (("stable", 1), ("trend", 2))
        for day in range(1, 21)
    ]
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._load_selection_samples",
        lambda **kwargs: (
            samples,
            {
                "selection_record_count": len(samples),
                "unique_symbols": len(samples),
                "by_trader_counts": {"stable": 20, "trend": 20},
            },
        ),
    )

    def _fake_build(**kwargs: object) -> tuple[dict[str, float], float, dict[str, str], str] | None:
        if kwargs["trader_type"] == "trend":
            return None
        day = int(str(kwargs["as_of_date"])[-2:])
        return (
            {
                "avg_amount_60d": 100.0 + day,
                "avg_volume_60d": 200.0 + day,
                "volatility_20d": 0.01 + day / 1000.0,
                "return_20d": day / 100.0,
            },
            day / 100.0,
            {"label_family": "stable_demo", "label_version": "stable_demo_h12"},
            str(kwargs["as_of_date"]),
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
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/partial.json",
            "trader_types": ["stable", "trend"],
        },
        selector_version_id="selector_partial",
        job_id="partial",
        artifact_dir=artifact_dir,
        training_as_of_date="2026-03-31",
    )

    assert result["success"] is False
    assert result["error"] == "incomplete_style_fit_shadow_trader_scope"
    maintenance = _require_mapping(result["maintenance"])
    assert _require_string_rows(maintenance["successful_traders"]) == ["stable"]
    assert _require_string_rows(maintenance["failed_traders"]) == ["trend"]
    assert "artifact_manifest_path" not in result


def test_train_style_fit_shadow_supervised_caps_explorer_daily_samples(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    research_root = runtime_dir / "research" / "stylefit_explorer"
    model_dir = research_root / "models"
    artifact_dir = research_root / "manifests"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    samples = [
        SimpleNamespace(
            as_of_date=f"2026-03-{day:02d}",
            trader_type="explorer",
            symbol=f"{day:02d}{i:04d}.SZ",
        )
        for day in range(1, 11)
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
            str(kwargs["as_of_date"]),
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
        artifact_dir=artifact_dir,
        training_as_of_date="2026-03-31",
    )

    assert result["success"] is True
    model_row = _require_mapping_rows(result["models"])[0]
    sample_cap = _require_mapping(model_row["sample_cap"])
    score_calibration = _require_mapping(model_row["score_calibration"])
    sample_weight_summary = _require_mapping(model_row["sample_weight_summary"])
    feature_cols = _require_string_rows(model_row["feature_cols"])
    assert model_row["trader_type"] == "explorer"
    assert sample_cap["cap_per_day"] == 30
    assert sample_cap["dropped_samples"] == 200
    assert model_row["row_count"] == 300
    assert score_calibration["sample_count"] == 300
    assert model_row["sample_weight_policy"] == "explorer_repair_focus_v1"
    assert 0.15 <= _require_float(sample_weight_summary["min"]) <= _require_float(sample_weight_summary["max"]) <= 2.5
    assert "return_5d" in feature_cols
    assert "return_10d" in feature_cols
    assert "rebound_from_10d_low" in feature_cols
    assert "volume_recovery_ratio_5d" in feature_cols
    assert "repair_zone_score_20d" in feature_cols
    assert "repair_overheat_excess_20d" in feature_cols
    assert "repair_falling_knife_excess_20d" in feature_cols
    assert "volatility_contraction_ratio_5d_20d" in feature_cols


@pytest.mark.parametrize(
    "selector_manifest",
    [
        {
            "trader_types": ["stable"],
            "horizon_days_by_trader": {"stable": 20},
        },
        {
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "horizon_days_by_trader": {
                "stable": 12,
                "trend": 10,
                "opportunistic": 5,
            },
            "label_version_by_trader": {
                "stable": "candidate_stable_h12",
                "trend": "candidate_trend_h10",
                "opportunistic": "candidate_opportunistic_h5",
                "explorer": "candidate_explorer_h5",
            },
            "feature_scope_by_trader": {
                "stable": "candidate_stable_scope",
                "trend": "candidate_trend_scope",
                "opportunistic": "candidate_opportunistic_scope",
                "explorer": "candidate_explorer_scope",
            },
        },
    ],
    ids=["single_trader", "partial_four_trader"],
)
def test_resolve_style_fit_training_context_uses_mixed_registry_current_when_manifest_incomplete(
    selector_manifest: dict[str, object],
) -> None:
    context = _resolve_style_fit_training_context(
        selector_manifest=selector_manifest,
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
        "stable": 12,
        "trend": 10,
        "opportunistic": 5,
        "explorer": 5,
    }


def test_resolve_style_fit_training_context_prefers_complete_full_scope_manifest() -> None:
    manifest_labels = {
        "stable": "candidate_stable_h15",
        "trend": "candidate_trend_h11",
        "opportunistic": "candidate_opportunistic_h6",
        "explorer": "candidate_explorer_h7",
    }
    manifest_feature_scopes = {
        "stable": "candidate_stable_scope",
        "trend": "candidate_trend_scope",
        "opportunistic": "candidate_opportunistic_scope",
        "explorer": "candidate_explorer_scope",
    }
    manifest_horizons = {
        "stable": 15,
        "trend": 11,
        "opportunistic": 6,
        "explorer": 7,
    }

    context = _resolve_style_fit_training_context(
        selector_manifest={
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "horizon_days_by_trader": manifest_horizons,
            "label_version_by_trader": manifest_labels,
            "feature_scope_by_trader": manifest_feature_scopes,
        },
        previous_registry_metadata={
            "label_version_by_trader": {
                "stable": "incumbent_stable_h12",
                "trend": "incumbent_trend_h10",
                "opportunistic": "incumbent_opportunistic_h5",
                "explorer": "incumbent_explorer_h5",
            },
            "feature_scope_by_trader": {
                "stable": "incumbent_stable_scope",
                "trend": "incumbent_trend_scope",
                "opportunistic": "incumbent_opportunistic_scope",
                "explorer": "incumbent_explorer_scope",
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

    assert context == {
        "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        "horizon_days_by_trader": manifest_horizons,
        "label_version_by_trader": manifest_labels,
        "feature_scope_by_trader": manifest_feature_scopes,
        "context_source": "selector_manifest",
        "is_mixed_formal_current": False,
    }


def test_resolve_style_fit_training_context_preserves_manifest_lineage_without_registry() -> None:
    context = _resolve_style_fit_training_context(
        selector_manifest={
            "trader_types": ["stable", "trend"],
            "horizon_days_by_trader": {"stable": 12},
            "label_version_by_trader": {
                "stable": "label_v7_industry_neutral_quality_guard_v2_h12",
                "trend": "label_v7_industry_neutral_trend_retention_v2_h10",
            },
            "feature_scope_by_trader": {
                "stable": "stable_v11_1_structure_plus_market_heat_no_energy_v1",
                "trend": "trend_v11_1_structure_plus_energy_v1",
            },
        },
        previous_registry_metadata=None,
    )

    assert context == {
        "trader_types": ["stable", "trend"],
        "horizon_days_by_trader": {"stable": 12, "trend": 10},
        "label_version_by_trader": {
            "stable": "label_v7_industry_neutral_quality_guard_v2_h12",
            "trend": "label_v7_industry_neutral_trend_retention_v2_h10",
        },
        "feature_scope_by_trader": {
            "stable": "stable_v11_1_structure_plus_market_heat_no_energy_v1",
            "trend": "trend_v11_1_structure_plus_energy_v1",
        },
        "context_source": "selector_manifest",
        "is_mixed_formal_current": False,
    }


def test_train_style_fit_shadow_supervised_uses_mixed_registry_current_even_if_manifest_is_single_trader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    research_root = runtime_dir / "research" / "stylefit_mixed"
    model_dir = research_root / "models"
    artifact_dir = research_root / "manifests"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    trader_types = ["stable", "trend", "opportunistic", "explorer"]
    samples = []
    for trader_type in trader_types:
        for day in range(1, 21):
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
                "by_trader_counts": {trader_type: 20 for trader_type in trader_types},
            },
        ),
    )

    captured_horizons: dict[str, int] = {}

    def _fake_build(**kwargs: object) -> tuple[dict[str, float], float, dict[str, str], str]:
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
            str(kwargs["as_of_date"]),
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
        artifact_dir=artifact_dir,
        training_as_of_date="2026-03-31",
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
        "stable": 12,
        "trend": 10,
        "opportunistic": 5,
        "explorer": 5,
    }
    trained_traders = [item["trader_type"] for item in models if item.get("success")]
    assert trained_traders == trader_types
    artifact_path = runtime_dir / _require_string(result["artifact_manifest_path"]).replace("runtime_data/", "", 1)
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
