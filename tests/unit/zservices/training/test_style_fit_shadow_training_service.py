"""
文件路径：tests/unit/zservices/training/test_style_fit_shadow_training_service.py
文件名：test_style_fit_shadow_training_service.py
文件职责：
- 验证监督式 `style_fit shadow` 能复用现有样本与特征工具产出影子模型；
- 验证重训失败时会保留上一版成功 shadow 元数据，避免消费者读到空白状态。
"""

from __future__ import annotations

from types import SimpleNamespace

from zservices.training.style_fit_shadow_training_service import (
    train_style_fit_shadow_supervised,
)


class _BacktestCfg:
    commission = 0.001
    slippage = 0.001


def test_train_style_fit_shadow_supervised_trains_models_and_writes_manifest(tmp_path, monkeypatch) -> None:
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

    def _fake_build(**kwargs):  # noqa: ANN003
        seq = float(int(str(kwargs["as_of_date"]).split("-")[-1]))
        return (
            {
                "avg_amount_60d": 100.0 + seq,
                "avg_volume_60d": 200.0 + seq,
                "volatility_20d": 0.02 + seq * 0.001,
                "return_20d": 0.01 + seq * 0.002,
            },
            0.03 if seq % 2 == 0 else -0.01,
        )

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service._build_features_and_label",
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
    shadow_meta = result["resolved_shadow_metadata"]
    assert shadow_meta["style_fit_source_mode"] == "supervised"
    assert shadow_meta["style_fit_shadow_version_id"] == "supervised_shadow::lgbm_ranker__2026-03-31__job_demo"
    artifact_path = runtime_dir / shadow_meta["style_fit_shadow_artifact_path"].replace("runtime_data/", "", 1)
    assert artifact_path.exists()
    assert any(item["trader_type"] == "stable" and item["success"] for item in result["models"])
    assert any(item["trader_type"] == "trend" and item["success"] for item in result["models"])


def test_train_style_fit_shadow_supervised_keeps_previous_metadata_on_failure(tmp_path, monkeypatch) -> None:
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
        "zservices.training.style_fit_shadow_training_service._build_features_and_label",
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
            "style_fit_shadow_label_version": "style_fit_shadow_label_open_open_return_v1",
            "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/prev.json",
            "style_fit_shadow_trained_at": "2026-03-30T09:00:00+08:00",
        },
    )

    assert result["success"] is False
    assert result["status"] == "stale_previous_version_kept"
    shadow_meta = result["resolved_shadow_metadata"]
    assert shadow_meta["style_fit_source_mode"] == "supervised"
    assert shadow_meta["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    assert shadow_meta["style_fit_shadow_status"] == "stale_previous_version_kept"
