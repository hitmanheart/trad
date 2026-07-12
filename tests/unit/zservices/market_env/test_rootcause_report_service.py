"""
文件路径：tests/unit/zservices/market_env/test_rootcause_report_service.py
文件名：test_rootcause_report_service.py
文件职责：验证 MarketEnv 根因诊断报告能稳定选中 `V2/V4` 报告、汇总关键对照，并写出最新产物。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from zservices.market_env.market_env_rootcause_report_service import (
    RootcauseConfig,
    _build_feature_ablation_comparison,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_number(value: object) -> int | float:
    assert isinstance(value, (int, float))
    return value


def _write_validation_report(
    root: Path,
    *,
    name: str,
    profile: str,
    version_id: str,
    semantic: float,
    turn: float,
    low_conf: float,
    div: float,
) -> Path:
    payload = {
        "generated_at_utc": "2026-04-06T10:00:00+00:00",
        "run_id": name.split("_")[0],
        "status": "ok",
        "inputs": {
            "daily_facts_lookback_days": 120,
            "feature_contract": {
                "feature_profile": profile,
                "feature_names": (
                    ["rsi", "macd"] if profile == "index_core_v2" else ["rsi", "macd", "ma20_ma60_cross"]
                ),
                "model_version_id": version_id,
                "scaler_source": str((root / "models" / "registry" / "models" / f"{version_id}.pkl").as_posix()),
            },
        },
        "summary": {
            "semantic_agreement_rate_mean": semantic,
            "turn_capture_rate_mean": turn,
            "low_confidence_rate_mean": low_conf,
            "multi_index_divergence_rate_mean": div,
        },
        "by_index_symbol": {
            "000300.SH": {
                "trade_date_min": "2026-01-01",
                "trade_date_max": "2026-01-31",
                "semantic_proxy": {"agreement_rate": semantic},
                "turning_points": {"capture_rate": turn},
                "low_confidence": {"rate": low_conf},
                "stability": {"flip_rate": 0.2},
                "future_performance_by_environment": {
                    "trend_up": {
                        "count": 10,
                        "future_5d_return_mean": 0.01,
                        "future_5d_max_drawdown_mean": -0.02,
                        "future_5d_volatility_mean": 0.1,
                        "future_10d_return_mean": 0.02,
                        "future_10d_max_drawdown_mean": -0.03,
                        "future_10d_volatility_mean": 0.12,
                        "future_20d_return_mean": 0.03,
                        "future_20d_max_drawdown_mean": -0.04,
                        "future_20d_volatility_mean": 0.14,
                    }
                },
            }
        },
    }
    out = root / "runtime_data" / "market_env_validation_history" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def test_generate_market_env_rootcause_report_writes_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.market_env.market_env_rootcause_report_service as svc

    monkeypatch.chdir(tmp_path)

    v2_path = _write_validation_report(
        tmp_path,
        name="2026-04-06_v2_market_env_validation.json",
        profile="index_core_v2",
        version_id="v2_model",
        semantic=0.15,
        turn=0.06,
        low_conf=0.60,
        div=0.20,
    )
    _write_validation_report(
        tmp_path,
        name="2026-04-06_v4_market_env_validation.json",
        profile="index_core_v4",
        version_id="v4_model",
        semantic=0.14,
        turn=0.06,
        low_conf=0.92,
        div=0.16,
    )
    (tmp_path / "runtime_data" / "market_env_validation_last.json").write_text(
        v2_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    model_dir = tmp_path / "models" / "registry" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    for version_id in ("v2_model", "v4_model"):
        (model_dir / f"{version_id}.pkl").write_bytes(b"placeholder")

    versions_payload = {
        "v2_model": {
            "created_at": "2026-04-06T10:00:00",
            "model_size_mb": 1.0,
            "performance_metrics": {
                "metrics": {
                    "silhouette_score": 0.21,
                    "calinski_harabasz_score": 11.0,
                    "accuracy": 0.55,
                    "transformer_loss": 1.1,
                },
                "cluster_stats": {"assigned": {"0": "trend_up"}},
            },
        },
        "v4_model": {
            "created_at": "2026-04-06T10:01:00",
            "model_size_mb": 1.2,
            "performance_metrics": {
                "metrics": {
                    "silhouette_score": 0.18,
                    "calinski_harabasz_score": 9.5,
                    "accuracy": 0.41,
                    "transformer_loss": 1.4,
                },
                "cluster_stats": {"assigned": {"0": "trend_up"}},
            },
        },
    }
    versions_path = tmp_path / "models" / "registry" / "versions.json"
    versions_path.parent.mkdir(parents=True, exist_ok=True)
    versions_path.write_text(json.dumps(versions_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _fake_feature_ablation(payload: object, config: RootcauseConfig) -> dict[str, object]:
        _ = (payload, config)
        return {
            "status": "ok",
            "top_suspects": [{"feature_name": "rally_from_60d_low"}],
            "items": [],
            "facts_only": True,
        }

    monkeypatch.setattr(svc, "_build_feature_ablation_comparison", _fake_feature_ablation)

    out = svc.generate_market_env_rootcause_report(write=True)

    assert out.get("status") == "ok"
    compare_profiles = _require_object(out.get("compare_profiles"))
    assert compare_profiles.get("left_profile") == "index_core_v2"
    assert compare_profiles.get("right_profile") == "index_core_v4"
    per_index_comparison = _require_object(out.get("per_index_comparison"))
    assert per_index_comparison.get("shared_symbols") == ["000300.SH"]
    cluster = _require_object(out.get("cluster_quality_comparison"))
    left_profile = _require_object(cluster.get("left_profile"))
    right_profile = _require_object(cluster.get("right_profile"))
    assert left_profile.get("version_id") == "v2_model"
    assert right_profile.get("version_id") == "v4_model"
    feature_ablation = _require_object(out.get("feature_ablation_comparison"))
    assert feature_ablation.get("top_suspects")
    assert (tmp_path / "runtime_data" / "market_env_rootcause_last.json").exists()
    assert any((tmp_path / "runtime_data" / "market_env_rootcause_history").glob("*_market_env_rootcause.json"))


def test_build_feature_ablation_comparison_sanitizes_nonfinite_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.market_env.market_env_rootcause_report_service as svc

    monkeypatch.chdir(tmp_path)
    seen_vectors: list[np.ndarray] = []

    class _FakeModel:
        def __init__(self) -> None:
            self.label_mapping = {0: "trend_up"}

        def load_model(self, path: str) -> None:
            _ = path

        def predict(self, features: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            seen_vectors.append(np.asarray(features, dtype=float))
            return np.asarray([0], dtype=int), np.asarray([[1.0]], dtype=float)

    monkeypatch.setattr(svc, "KMeansTransformerModel", _FakeModel)
    monkeypatch.setattr(
        svc,
        "_build_feature_rows_for_symbol",
        lambda **kwargs: pd.DataFrame(
            [
                {
                    "trade_date": "2026-01-20",
                    "rsi": np.nan,
                    "macd": 1.0,
                    "bollinger_position": 0.1,
                    "historical_volatility": 0.2,
                    "parkinson_volatility": 0.3,
                    "realized_volatility": 0.4,
                    "volume_ratio": 1.2,
                    "volume_trend": np.inf,
                    "volatility_ratio": 0.8,
                    "volatility_trend": 0.5,
                    "volatility_percentile": 0.6,
                    "price_volume_correlation": -0.2,
                    "ma20_ma60_cross": 1.0,
                    "ma60_slope_20d": -0.1,
                    "drawdown_from_60d_high": -0.05,
                    "rally_from_60d_low": 0.08,
                    "rsi_5d_change": -0.03,
                    "ma20_ma60_persistence_days": 3.0,
                    "ma20_ma60_cross_recency": np.nan,
                },
                {
                    "trade_date": "2026-01-21",
                    "rsi": 55.0,
                    "macd": 0.8,
                    "bollinger_position": 0.2,
                    "historical_volatility": 0.25,
                    "parkinson_volatility": 0.35,
                    "realized_volatility": 0.45,
                    "volume_ratio": 1.1,
                    "volume_trend": 0.2,
                    "volatility_ratio": 0.85,
                    "volatility_trend": 0.55,
                    "volatility_percentile": 0.65,
                    "price_volume_correlation": -0.1,
                    "ma20_ma60_cross": 0.0,
                    "ma60_slope_20d": -0.08,
                    "drawdown_from_60d_high": -0.04,
                    "rally_from_60d_low": 0.09,
                    "rsi_5d_change": -0.01,
                    "ma20_ma60_persistence_days": 4.0,
                    "ma20_ma60_cross_recency": 2.0,
                },
            ]
        ),
    )
    monkeypatch.setattr(
        svc,
        "_load_index_daily_frame",
        lambda symbol: pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2026-01-20", "2026-01-21"]),
                "close": [100.0, 101.0],
            }
        ),
    )
    monkeypatch.setattr(
        svc,
        "_build_semantic_proxy",
        lambda frame, cfg: pd.Series(["trend_up"] * len(frame)),
    )

    right_payload = {
        "inputs": {
            "daily_facts_lookback_days": 120,
            "feature_contract": {
                "model_version_id": "demo_v4",
                "scaler_source": "models/registry/models/demo_v4.pkl",
            },
        },
        "by_index_symbol": {
            "000300.SH": {
                "trade_date_min": "2026-01-20",
                "trade_date_max": "2026-01-21",
            }
        },
    }
    Path("models/registry/models").mkdir(parents=True, exist_ok=True)
    Path("models/registry/models/demo_v4.pkl").write_bytes(b"placeholder")

    out = _build_feature_ablation_comparison(
        right_payload,
        config=RootcauseConfig(),
    )

    assert out.get("status") == "ok"
    sanitization = _require_object(out.get("sanitization"))
    assert _require_number(sanitization.get("nonfinite_total_before")) > 0
    assert sanitization.get("nonfinite_total_after") == 0
    assert seen_vectors
    assert all(np.isfinite(vector).all() for vector in seen_vectors)
