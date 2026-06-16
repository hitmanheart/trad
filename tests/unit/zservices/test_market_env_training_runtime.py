from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from share.types import ValidationIssue, ValidationReport, ValidationSeverity
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW,
    MARKET_ENV_MODEL_FEATURE_NAMES,
    MARKET_ENV_MODEL_FEATURE_NAMES_V5_NO_RSI_5D_CHANGE_SHADOW,
)

_MARKET_ENV_PROBABILITY_JSON = (
    '{"high_volatility":0.05,"low_volatility":0.15,'
    '"trend_up":0.65,"trend_down":0.05,"neutral":0.10}'
)


def test_market_env_training_runtime_writes_artifacts(tmp_path: Path, monkeypatch) -> None:
    # Arrange: run in isolated cwd so we don't pollute repo runtime_data/models
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    # Act
    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )

    # Assert
    assert res["success"] is True
    version_id = res["version_id"]
    assert isinstance(version_id, str) and version_id

    manifest_path = Path(res["manifest_path"])
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["model_version_id"] == version_id
    assert "label_mapping" in manifest and isinstance(manifest["label_mapping"], dict)

    model_path = tmp_path / "models" / "registry" / "models" / f"{version_id}.pkl"
    assert model_path.exists()

    versions_path = tmp_path / "models" / "registry" / "versions.json"
    assert versions_path.exists()
    versions = json.loads(versions_path.read_text(encoding="utf-8"))
    assert version_id in versions
    version_meta = (versions[version_id] or {}).get("metadata") if isinstance(versions[version_id], dict) else {}
    assert str((version_meta or {}).get("trigger_source") or "") == "pytest"
    assert "effective_as_of_date" not in (version_meta or {})
    assert "historical_backfill" not in (version_meta or {})
    assert "backfill_batch_id" not in (version_meta or {})
    facts_last_path = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    assert facts_last_path.exists()
    facts_last = json.loads(facts_last_path.read_text(encoding="utf-8"))
    assert str(facts_last.get("status") or "") == "ready"
    assert str(facts_last.get("model_version_id") or "") == str(version_id)
    assert str(facts_last.get("model_feature_profile") or "") == str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    assert int(facts_last.get("model_feature_count") or 0) == int(len(MARKET_ENV_MODEL_FEATURE_NAMES))
    assert int(facts_last.get("lookback_days") or 0) == 120
    files_by_index_symbol = facts_last.get("files_by_index_symbol") if isinstance(facts_last.get("files_by_index_symbol"), dict) else {}
    symbol_payload = files_by_index_symbol.get("000300.SH") if isinstance(files_by_index_symbol, dict) else None
    assert isinstance(symbol_payload, dict)
    facts_csv = tmp_path / str(symbol_payload.get("path") or "")
    assert facts_csv.exists()
    facts_df = pd.read_csv(facts_csv)
    assert "market_environment" not in facts_df.columns
    assert "market_risk_level" not in facts_df.columns
    assert "market_trend_direction" in facts_df.columns
    assert "market_volatility_state" in facts_df.columns
    assert "market_env_confidence_semantics" in facts_df.columns
    assert "market_env_legacy_cross_axis_confidence" in facts_df.columns
    assert "market_env_axis_combined_confidence" in facts_df.columns
    assert "market_env_axis_combined_margin" in facts_df.columns
    assert "market_env_prediction_source" in facts_df.columns
    assert "market_env_probability_distribution_json" in facts_df.columns
    assert set(facts_df["market_env_prediction_source"].dropna().unique()) <= {
        "model_predict_proba",
        "insufficient_lookback_no_prediction",
    }
    first_probability = json.loads(str(facts_df["market_env_probability_distribution_json"].dropna().iloc[0]))
    assert isinstance(first_probability, dict)
    model_rows = facts_df[facts_df["market_env_prediction_source"] == "model_predict_proba"]
    if not model_rows.empty:
        first_model_row = model_rows.iloc[0]
        assert first_model_row["market_env_confidence_semantics"] == "direction_volatility_axis_combined"
        assert float(first_model_row["market_env_confidence"]) == pytest.approx(
            float(first_model_row["market_env_axis_combined_confidence"])
        )


def test_market_env_shadow_training_dry_run_writes_tmp_only(tmp_path: Path, monkeypatch) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    from zservices.market_env.training_runtime import run_market_env_shadow_training_dry_run

    res = run_market_env_shadow_training_dry_run(
        window_days=180,
        index_universe=["000300.SH"],
        output_root=Path("runtime_data") / "tmp" / "market_env_shadow_training",
        trigger_source="pytest_shadow",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )

    assert res["success"] is True
    assert res["formal_latest_written"] is False
    assert res["formal_history_written"] is False
    assert res["active_pointer_updated"] is False
    assert res["daily_facts_written"] is False
    model_path = Path(str(res["model_path"] or ""))
    assert model_path.exists()
    assert str(model_path).replace("\\", "/").startswith(
        "runtime_data/tmp/market_env_shadow_training/models/"
    )

    manifest_path = Path(str(res["manifest_path"] or ""))
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["shadow_training_mode"] == "dry_run_isolated"
    assert manifest["training_executed"] is True
    assert manifest["model_artifact_written"] is True
    assert manifest["formal_latest_written"] is False
    assert manifest["formal_history_written"] is False
    assert manifest["active_pointer_updated"] is False
    assert manifest["formal_consumers"] == []


def test_market_env_shadow_training_dry_run_candidate_resampling_proxy(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    from zservices.market_env.training_runtime import run_market_env_shadow_training_dry_run

    res = run_market_env_shadow_training_dry_run(
        window_days=240,
        index_universe=["000300.SH"],
        output_root=Path("runtime_data") / "tmp" / "market_env_shadow_training",
        trigger_source="pytest_shadow_candidate",
        extra_metadata={
            "num_epochs": 1,
            "early_stopping_patience": 1,
            "candidate_objective": "probability_flatness_penalty_v1",
            "candidate_boundary_repeat": 1,
        },
    )

    assert res["success"] is True
    assert res["formal_latest_written"] is False
    assert res["formal_history_written"] is False
    assert res["active_pointer_updated"] is False
    assert res["daily_facts_written"] is False

    manifest_path = Path(str(res["manifest_path"] or ""))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    impl = (manifest.get("metadata") or {}).get("candidate_implementation_readiness") or {}
    assert impl.get("candidate_objective") == "probability_flatness_penalty_v1"
    assert impl.get("implementation_kind") == "shadow_only_boundary_resampling_proxy"
    assert impl.get("candidate_implementation_ready") is True
    proxy = impl.get("resampling_proxy") or {}
    assert proxy.get("status") == "applied"
    assert int(proxy.get("resampled_sample_count") or 0) > int(
        proxy.get("original_sample_count") or 0
    )
    assert int(manifest.get("training_sample_count") or 0) == int(
        proxy.get("resampled_sample_count") or 0
    )
    assert manifest.get("formal_consumers") == []
    assert "runtime_data/market_env_training_history.json" in (
        manifest.get("must_not_write_paths") or []
    )
    assert "active_pointer_change" in (manifest.get("must_not_read_as") or [])
    assert not (tmp_path / "runtime_data" / "market_env_training_history.json").exists()
    assert not (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").exists()
    assert not (tmp_path / "models" / "registry" / "versions.json").exists()


def test_market_env_shadow_training_dry_run_rsi_feature_slimming_profile(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    from zservices.market_env.training_runtime import run_market_env_shadow_training_dry_run

    res = run_market_env_shadow_training_dry_run(
        window_days=240,
        index_universe=["000300.SH"],
        output_root=Path("runtime_data") / "tmp" / "market_env_shadow_training",
        trigger_source="pytest_shadow_rsi_slimming_candidate",
        extra_metadata={
            "num_epochs": 1,
            "early_stopping_patience": 1,
            "model_feature_profile": "index_core_v5_no_rsi_5d_change_shadow",
            "candidate_objective": "rsi_5d_change_feature_slimming_v1",
        },
    )

    assert res["success"] is True
    assert res["formal_latest_written"] is False
    assert res["formal_history_written"] is False
    assert res["active_pointer_updated"] is False
    assert res["daily_facts_written"] is False

    manifest_path = Path(str(res["manifest_path"] or ""))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    contract = ((manifest.get("metadata") or {}).get("model_feature_contract") or {})
    assert contract.get("profile") == "index_core_v5_no_rsi_5d_change_shadow"
    assert "rsi_5d_change" not in (contract.get("feature_names") or [])
    impl = (manifest.get("metadata") or {}).get("candidate_implementation_readiness") or {}
    assert impl.get("candidate_objective") == "rsi_5d_change_feature_slimming_v1"
    assert impl.get("implementation_kind") == "shadow_only_feature_profile_slimming"
    assert impl.get("candidate_implementation_ready") is True
    assert impl.get("excluded_features") == ["rsi_5d_change"]
    assert manifest.get("formal_consumers") == []
    assert not (tmp_path / "runtime_data" / "market_env_training_history.json").exists()
    assert not (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").exists()
    assert not (tmp_path / "models" / "registry" / "versions.json").exists()


def test_market_env_shadow_training_dry_run_direction_axis_label_mapping_candidate(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    from zservices.market_env.training_runtime import run_market_env_shadow_training_dry_run

    res = run_market_env_shadow_training_dry_run(
        window_days=240,
        index_universe=["000300.SH"],
        output_root=Path("runtime_data") / "tmp" / "market_env_shadow_training",
        trigger_source="pytest_shadow_direction_axis_candidate",
        extra_metadata={
            "num_epochs": 1,
            "early_stopping_patience": 1,
            "candidate_objective": "direction_axis_kline_label_mapping_v1",
        },
    )

    assert res["success"] is True
    assert res["formal_latest_written"] is False
    assert res["formal_history_written"] is False
    assert res["active_pointer_updated"] is False
    assert res["daily_facts_written"] is False

    manifest_path = Path(str(res["manifest_path"] or ""))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    impl = (manifest.get("metadata") or {}).get("candidate_implementation_readiness") or {}
    assert impl.get("candidate_objective") == "direction_axis_kline_label_mapping_v1"
    assert impl.get("implementation_kind") == "shadow_only_direction_axis_label_mapping"
    assert impl.get("candidate_implementation_ready") is True
    assert impl.get("status") == "applied"
    assert impl.get("classification_uses_future_data") is False
    assert int(impl.get("proxy_label_count") or 0) == int(manifest.get("training_sample_count") or 0)
    assert set((impl.get("candidate_assigned") or {}).values()) == {
        "high_volatility",
        "low_volatility",
        "trend_up",
        "trend_down",
        "neutral",
    }
    cluster_stats = manifest.get("cluster_stats") or {}
    assert cluster_stats.get("assignment_policy") == (
        "volatility_extremes_by_vol20_then_remaining_direction_labels_by_same_or_past_kline_proxy"
    )
    assert manifest.get("formal_consumers") == []
    assert not (tmp_path / "runtime_data" / "market_env_training_history.json").exists()
    assert not (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").exists()
    assert not (tmp_path / "models" / "registry" / "versions.json").exists()


def test_market_env_shadow_training_readout_compares_active_context(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    model_path = tmp_path / "runtime_data" / "tmp" / "market_env_shadow_training" / "models" / "demo" / "model.pkl"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"demo")
    manifest_path = tmp_path / "runtime_data" / "tmp" / "market_env_shadow_training" / "market_env_shadow_training_manifest_last.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "job_id": "shadow_demo",
                "model_version_id": "shadow_v1",
                "model_path": str(model_path.relative_to(tmp_path)).replace("\\", "/"),
                "training_executed": True,
                "formal_latest_written": False,
                "formal_history_written": False,
                "active_pointer_updated": False,
                "training_sample_count": 123,
                "label_mapping": {
                    "0": "high_volatility",
                    "1": "low_volatility",
                    "2": "trend_up",
                    "3": "trend_down",
                    "4": "neutral",
                },
                "metadata": {
                    "model_feature_contract": {
                        "profile": "index_core_v5",
                        "feature_count": len(MARKET_ENV_MODEL_FEATURE_NAMES),
                    },
                    "shadow_training_contract": {
                        "model_feature_profile": "index_core_v5",
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    import zservices.market_env.training_runtime as runtime

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {
            "status": "ready",
            "model_version_id": "formal_v1",
            "model_path": "models/registry/models/formal_v1.pkl",
            "model_feature_profile": "index_core_v5",
            "model_feature_count": len(MARKET_ENV_MODEL_FEATURE_NAMES),
            "source": "pytest",
        },
    )

    out = runtime.build_market_env_shadow_training_readout(manifest_path=manifest_path)

    assert out.get("readout_version") == "market_env_shadow_training_readout_v1"
    assert out.get("status") == "ready_for_shadow_validation"
    assert out.get("ready_for_shadow_validation") is True
    compare = out.get("compare_read") or {}
    assert compare.get("same_feature_profile") is True
    assert compare.get("same_feature_count") is True
    assert compare.get("formal_side_effects_absent") is True
    assert out.get("formal_consumers") == []
    assert "active_pointer_change" in (out.get("must_not_read_as") or [])


def test_market_env_shadow_training_readout_allows_explicit_rsi_slimming_candidate(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    model_path = (
        tmp_path
        / "runtime_data"
        / "tmp"
        / "market_env_shadow_training"
        / "models"
        / "demo"
        / "model.pkl"
    )
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"demo")
    manifest_path = (
        tmp_path
        / "runtime_data"
        / "tmp"
        / "market_env_shadow_training"
        / "market_env_shadow_training_manifest_last.json"
    )
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "job_id": "shadow_demo",
                "model_version_id": "shadow_v1",
                "model_path": str(model_path.relative_to(tmp_path)).replace("\\", "/"),
                "training_executed": True,
                "formal_latest_written": False,
                "formal_history_written": False,
                "active_pointer_updated": False,
                "training_sample_count": 123,
                "label_mapping": {
                    "0": "high_volatility",
                    "1": "low_volatility",
                    "2": "trend_up",
                    "3": "trend_down",
                    "4": "neutral",
                },
                "metadata": {
                    "model_feature_contract": {
                        "profile": MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW,
                        "feature_count": len(MARKET_ENV_MODEL_FEATURE_NAMES_V5_NO_RSI_5D_CHANGE_SHADOW),
                    },
                    "shadow_training_contract": {
                        "model_feature_profile": (
                            MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW
                        ),
                    },
                    "candidate_implementation_readiness": {
                        "candidate_objective": "rsi_5d_change_feature_slimming_v1",
                        "candidate_implementation_ready": True,
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    import zservices.market_env.training_runtime as runtime

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {
            "status": "ready",
            "model_version_id": "formal_v1",
            "model_path": "models/registry/models/formal_v1.pkl",
            "model_feature_profile": "index_core_v5",
            "model_feature_count": len(MARKET_ENV_MODEL_FEATURE_NAMES),
            "source": "pytest",
        },
    )

    out = runtime.build_market_env_shadow_training_readout(manifest_path=manifest_path)

    assert out.get("status") == "ready_for_shadow_validation"
    compare = out.get("compare_read") or {}
    assert compare.get("same_feature_profile") is False
    assert compare.get("same_feature_count") is False
    assert compare.get("allowed_shadow_feature_slimming_profile") is True
    assert out.get("ready_for_shadow_validation") is True
    assert out.get("ready_for_formal_promotion") is False
    assert out.get("formal_consumers") == []


def test_market_env_shadow_validation_report_writes_tmp_pointer_and_compares_no_write(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.training_runtime as runtime

    model_path = tmp_path / "runtime_data" / "tmp" / "market_env_shadow_training" / "models" / "demo" / "model.pkl"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"demo")

    monkeypatch.setattr(
        runtime,
        "build_market_env_shadow_training_readout",
        lambda *, manifest_path: {
            "status": "ready_for_shadow_validation",
            "ready_for_shadow_validation": True,
            "manifest_path": str(
                Path("runtime_data")
                / "tmp"
                / "market_env_shadow_training"
                / "market_env_shadow_training_manifest_last.json"
            ),
            "shadow_model": {
                "model_version_id": "shadow_v1",
                "model_path": str(model_path.relative_to(tmp_path)).replace("\\", "/"),
                "feature_profile": "index_core_v5",
                "feature_count": len(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            "formal_consumers": [],
        },
    )
    manifest_last = (
        tmp_path
        / "runtime_data"
        / "tmp"
        / "market_env_shadow_training"
        / "market_env_shadow_training_manifest_last.json"
    )
    manifest_last.parent.mkdir(parents=True, exist_ok=True)
    manifest_last.write_text(
        json.dumps(
            {
                "metadata": {
                    "candidate_implementation_readiness": {
                        "candidate_objective": "probability_flatness_penalty_v1",
                        "candidate_implementation_ready": True,
                        "implementation_kind": "shadow_only_boundary_resampling_proxy",
                        "resampling_proxy": {
                            "status": "applied",
                            "original_sample_count": 100,
                            "resampled_sample_count": 125,
                            "emphasized_sample_count": 25,
                            "selection_policy": (
                                "medium_volatility_quantile_band_and_near_zero_20d_return_boundary"
                            ),
                        },
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        runtime,
        "_load_index_daily_csv",
        lambda symbol: pd.DataFrame(
            {
                "date": pd.to_datetime(["2026-01-01", "2026-01-02"]),
                "open": [100.0, 101.0],
                "high": [101.0, 102.0],
                "low": [99.0, 100.0],
                "close": [100.5, 101.5],
                "volume": [1_000_000, 1_100_000],
            }
        ),
    )

    class _DummyMarketEnvJudgeService:
        def __init__(self, config):  # noqa: ANN001
            self.config = config

        def load_model(self, model_path_arg, *, version):  # noqa: ANN001
            assert str(model_path_arg).endswith("model.pkl")
            assert str(version) == "shadow_v1"
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _DummyMarketEnvJudgeService,
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-01-01", "2026-01-02"],
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 2,
                "market_env_confidence": [0.55, 0.62],
            }
        ),
    )

    captured_calls: list[dict[str, object]] = []

    def _fake_generate_market_env_validation_report(*, index_symbols, write, pointer_path=None):
        captured_calls.append(
            {
                "index_symbols": list(index_symbols or []),
                "write": write,
                "pointer_path": str(pointer_path).replace("\\", "/") if pointer_path else None,
            }
        )
        is_shadow = pointer_path is not None
        return {
            "summary": {
                "semantic_agreement_rate_mean": 0.82 if is_shadow else 0.8,
                "turn_capture_rate_mean": 0.7 if is_shadow else 0.72,
                "low_confidence_rate_mean": 0.4 if is_shadow else 0.45,
                "calibrated_low_confidence_rate_mean": 0.35 if is_shadow else 0.38,
                "confidence_ece_proxy_mean": 0.12 if is_shadow else 0.13,
                "probability_top2_margin_mean": 0.2 if is_shadow else 0.18,
                "probability_flat_distribution_rate_mean": 0.55 if is_shadow else 0.58,
            },
            "confidence_system_review": {
                "lt_validation_threshold_rate_mean": 0.4 if is_shadow else 0.45,
                "calibrated_low_confidence_rate_mean": 0.35 if is_shadow else 0.38,
                "confidence_ece_proxy_mean": 0.12 if is_shadow else 0.13,
                "probability_top2_margin_mean": 0.2 if is_shadow else 0.18,
                "probability_normalized_entropy_mean": 0.8 if is_shadow else 0.82,
                "probability_flat_distribution_rate_mean": 0.55 if is_shadow else 0.58,
                "driver_counts": {"mixed_or_weak_separation": 1},
                "probability_compression_driver_counts": {"model_predict_proba_dominates_low_confidence": 1},
                "by_index": [
                    {
                        "index_symbol": "000300.SH",
                        "lt_validation_threshold_rate": 0.4 if is_shadow else 0.45,
                        "calibrated_low_confidence_rate": 0.35 if is_shadow else 0.38,
                        "ece_proxy": 0.12 if is_shadow else 0.13,
                        "probability_top2_margin_mean": 0.2 if is_shadow else 0.18,
                        "probability_normalized_entropy_mean": 0.8 if is_shadow else 0.82,
                        "probability_flat_distribution_rate": 0.55 if is_shadow else 0.58,
                        "main_driver": "mixed_or_weak_separation",
                        "probability_compression_driver": "model_predict_proba_dominates_low_confidence",
                    }
                ],
            },
        }

    monkeypatch.setattr(
        "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        _fake_generate_market_env_validation_report,
    )

    out = runtime.build_market_env_shadow_validation_report(
        manifest_path="runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json",
        output_root=Path("runtime_data") / "tmp" / "market_env_shadow_training" / "validation",
        index_symbols=["000300.SH"],
        lookback_days=30,
    )

    assert out.get("validation_version") == "market_env_shadow_validation_no_write_v1"
    assert out.get("status") == "shadow_validation_no_write_ready"
    assert out.get("formal_latest_written") is False
    assert out.get("formal_history_written") is False
    assert out.get("active_pointer_updated") is False
    assert out.get("formal_consumers") == []
    assert out.get("ready_for_formal_promotion") is False
    assert "active_pointer_change" in (out.get("must_not_read_as") or [])

    pointer_path = tmp_path / str(out.get("shadow_pointer_path") or "")
    assert pointer_path.exists()
    pointer_payload = json.loads(pointer_path.read_text(encoding="utf-8"))
    assert pointer_payload.get("formal_latest_written") is False
    assert pointer_payload.get("formal_consumers") == []
    assert "000300.SH" in (pointer_payload.get("files_by_index_symbol") or {})
    assert not (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").exists()

    assert len(captured_calls) == 2
    assert captured_calls[0]["write"] is False
    assert captured_calls[0]["pointer_path"] is None
    assert captured_calls[1]["write"] is False
    assert str(captured_calls[1]["pointer_path"]).endswith(
        "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_daily_facts_last.json"
    )
    metric_rows = out.get("metric_rows") or []
    assert any(
        row.get("metric_id") == "semantic_agreement_rate_mean"
        and row.get("delta_shadow_minus_formal") == 0.019999999999999907
        for row in metric_rows
    )
    metric_ids = {row.get("metric_id") for row in metric_rows if isinstance(row, dict)}
    assert {
        "turn_capture_rate_mean",
        "confidence_ece_proxy_mean",
        "probability_top2_margin_mean",
        "probability_flat_distribution_rate_mean",
    } <= metric_ids
    flat_row = next(
        row
        for row in metric_rows
        if row.get("metric_id") == "probability_flat_distribution_rate_mean"
    )
    assert flat_row.get("formal_value") == 0.58
    assert flat_row.get("shadow_value") == 0.55
    top2_row = next(
        row for row in metric_rows if row.get("metric_id") == "probability_top2_margin_mean"
    )
    assert top2_row.get("formal_value") == 0.18
    assert top2_row.get("shadow_value") == 0.2
    diagnosis = out.get("confidence_split_diagnosis") or {}
    assert diagnosis.get("review_version") == "market_env_shadow_validation_confidence_split_diagnosis_v1"
    assert diagnosis.get("status") == "ready"
    assert diagnosis.get("ready_for_formal_promotion") is False
    assert diagnosis.get("formal_consumers") == []
    assert "active_pointer_change" in (diagnosis.get("must_not_read_as") or [])
    assert (diagnosis.get("by_index_delta_rows") or [])[0]["index_symbol"] == "000300.SH"
    rootcause = out.get("shadow_candidate_failure_rootcause_review") or {}
    assert (
        rootcause.get("review_version")
        == "market_env_shadow_candidate_failure_rootcause_review_v1"
    )
    assert rootcause.get("apply_path") == "readonly_or_zero_behavior"
    assert rootcause.get("facts_only") is True
    assert rootcause.get("ready_for_formal_promotion") is False
    assert rootcause.get("formal_consumers") == []
    candidate_read = rootcause.get("candidate_read") or {}
    assert candidate_read.get("candidate_objective") == "probability_flatness_penalty_v1"
    assert (
        candidate_read.get("implementation_kind")
        == "shadow_only_boundary_resampling_proxy"
    )
    assert candidate_read.get("emphasized_sample_share") == 0.25
    assert rootcause.get("recommendation")
    assert "active_pointer_change" in (rootcause.get("must_not_read_as") or [])
    result_record = out.get("result_record") or {}
    assert result_record.get("record_version") == "market_env_shadow_validation_result_record_v1"
    record_summary = result_record.get("summary") or {}
    assert record_summary.get("ready_for_formal_promotion") is False
    assert record_summary.get("promotion_recommendation") in {
        "continue_validation_only_review",
        "stop_current_candidate",
    }
    artifacts = out.get("artifacts") or {}
    last_path = tmp_path / str(artifacts.get("last") or "")
    history_path = tmp_path / str(artifacts.get("history") or "")
    assert last_path.exists()
    assert history_path.exists()
    persisted_last = json.loads(last_path.read_text(encoding="utf-8"))
    persisted_history = json.loads(history_path.read_text(encoding="utf-8"))
    assert (persisted_last.get("artifacts") or {}).get("last") == artifacts.get("last")
    assert (persisted_history.get("artifacts") or {}).get("history") == artifacts.get("history")
    assert (persisted_last.get("result_record") or {}).get("record_version") == (
        "market_env_shadow_validation_result_record_v1"
    )


def test_market_env_daily_fact_prediction_fails_closed_without_loaded_model() -> None:
    from datetime import datetime

    import pytest

    from zservices.market_env import daily_facts_runtime as runtime

    class _DummyMarketEnvService:
        _is_model_loaded = False

        def is_model_trained(self) -> bool:
            return False

        def extract_market_features(self, **_kwargs):  # noqa: ANN202
            return object()

    with pytest.raises(RuntimeError, match="market_env_model_not_ready_for_daily_facts"):
        runtime._predict_market_env_daily_fact_row(
            market_env_service=_DummyMarketEnvService(),
            index_window=pd.DataFrame({"trade_date": ["2026-01-01"], "close": [100.0]}),
            timestamp=datetime(2026, 1, 1),
        )


def test_market_env_training_runtime_sanitizes_nonfinite_feature_values(tmp_path: Path, monkeypatch) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(src)
    df.to_csv(dest / src.name, index=False)

    monkeypatch.chdir(tmp_path)

    import zservices.market_env.training_runtime as runtime

    original_vector_builder = runtime.market_state_features_to_vector
    call_state = {"count": 0}

    def _patched_vector_builder(fs, profile):  # noqa: ANN001
        vec = np.asarray(original_vector_builder(fs, profile=profile), dtype=float).reshape(-1)
        out = np.array(vec, copy=True)
        call_state["count"] += 1
        if out.size >= 1 and call_state["count"] == 1:
            out[0] = np.nan
        if out.size >= 2 and call_state["count"] == 2:
            out[1] = np.inf
        return out

    monkeypatch.setattr(runtime, "market_state_features_to_vector", _patched_vector_builder)

    res = runtime.run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )

    assert res["success"] is True
    manifest = json.loads(Path(res["manifest_path"]).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    sanitization = meta.get("training_matrix_sanitization") if isinstance(meta, dict) else {}
    assert isinstance(sanitization, dict)
    assert int(sanitization.get("nonfinite_total_before") or 0) > 0
    assert int(sanitization.get("nonfinite_total_after") or 0) == 0


def test_training_runtime_load_index_daily_csv_drops_invalid_ohlcv_rows(tmp_path: Path, monkeypatch) -> None:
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

    import zservices.market_env.training_runtime as runtime

    frame = runtime._load_index_daily_csv("000300.SH")

    assert frame["date"].dt.strftime("%Y-%m-%d").tolist() == ["2025-01-02", "2025-01-03"]
    assert np.isfinite(frame[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float)).all()


def test_sector_env_training_runtime_writes_artifacts(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.sector_env_training_runtime import run_scheduled_sector_env_training_job
    from zservices.sector.sector_feature_provider import SectorFeatureProvider

    def _fake_summary_frame(self, *, start_date, end_date, member_date):  # noqa: ANN001
        _ = self, start_date, end_date, member_date
        idx = pd.to_datetime(["2026-03-10", "2026-03-11", "2026-03-12"])
        return pd.DataFrame(
            {
                "sector_heat_strength": [0.1, 0.3, 0.5],
                "sector_breadth_ratio": [0.4, 0.55, 0.7],
                "sector_concentration_hhi": [0.11, 0.18, 0.24],
                "industry_moneyflow_strength": [0.2, 0.4, 0.6],
                "concept_moneyflow_strength": [0.15, 0.35, 0.55],
            },
            index=idx,
        )

    monkeypatch.setattr(
        SectorFeatureProvider,
        "build_global_sector_summary_feature_frame",
        _fake_summary_frame,
    )

    res = run_scheduled_sector_env_training_job(
        window_days=180,
        as_of_date="2026-03-18",
        trigger_source="pytest",
        extra_metadata={"cadence_weeks": 2},
    )

    assert res["success"] is True
    model_version_id = str(res["model_version_id"] or "")
    assert model_version_id
    assert int(res["summary_rows"] or 0) == 3

    artifact_path = tmp_path / str(res["artifact_path"])
    assert artifact_path.exists()
    manifest = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["trigger_source"] == "pytest"
    assert int(manifest["summary_rows"]) == 3
    assert isinstance(manifest.get("calibration"), dict)
    assert "heat_strength_high" in manifest["calibration"]

    last_payload = json.loads((tmp_path / "runtime_data" / "sector_env_model_last.json").read_text(encoding="utf-8"))
    assert last_payload["model_version_id"] == model_version_id
    assert last_payload["artifact_path"] == str(res["artifact_path"])
    assert bool(last_payload["ready"]) is True
    assert last_payload["status"] == "ready"

    history_payload = json.loads((tmp_path / "runtime_data" / "sector_env_training_history.json").read_text(encoding="utf-8"))
    assert isinstance(history_payload, list)
    assert history_payload
    assert history_payload[-1]["model_version_id"] == model_version_id


def test_ensure_active_market_env_daily_facts_ready_refreshes_missing_pointer(tmp_path: Path, monkeypatch) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )
    assert res["success"] is True
    facts_last = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    facts_last.unlink()

    diag = ensure_active_market_env_daily_facts_ready(
        index_symbols=["000300.SH"],
        as_of_date=None,
        lookback_days=120,
        allow_refresh=True,
    )

    assert diag["success"] is True
    assert diag["source"] == "refreshed_cache"
    assert facts_last.exists()


def test_ensure_active_market_env_daily_facts_ready_keeps_attention_when_refresh_disabled(monkeypatch) -> None:
    from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {
            "status": "ready",
            "model_version_id": "market_env_v_test",
            "model_path": "models/registry/models/market_env_v_test.pkl",
            "model_feature_profile": "index_core_v2",
            "model_feature_count": 12,
        },
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        lambda **kwargs: (
            pd.DataFrame(),
            {"status": "missing_pointer"},
        ),
    )

    diag = ensure_active_market_env_daily_facts_ready(
        index_symbols=["000300.SH"],
        as_of_date="2026-04-03",
        lookback_days=120,
        allow_refresh=False,
    )

    assert diag["status"] == "attention"
    assert diag["success"] is False
    assert diag["source"] == "cache_not_ready_and_refresh_disabled"


def test_refresh_market_env_daily_facts_marks_attention_when_output_lags_target_date(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.daily_facts_runtime as mod

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02", "2026-04-03"],
                "close": [1.0, 1.1, 1.2],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 2,
            }
        ),
    )

    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-03",
        lookback_days=120,
        model_feature_profile="index_core_v2",
        model_feature_count=12,
    )

    assert out["status"] == "attention"
    assert out["success"] is False
    file_node = dict((out.get("files_by_index_symbol") or {}).get("000001.SH") or {})
    assert file_node["status"] == "attention"
    assert file_node["coverage_ready"] is False
    assert file_node["trade_date_max"] == "2026-04-02"
    assert file_node["target_trade_date_max"] == "2026-04-03"


def test_refresh_market_env_daily_facts_can_write_custom_pointer_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.daily_facts_runtime as mod

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02"],
                "open": [1.0, 1.1],
                "high": [1.1, 1.2],
                "low": [0.9, 1.0],
                "close": [1.0, 1.1],
                "volume": [1000.0, 1100.0],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 2,
            }
        ),
    )

    custom_pointer = tmp_path / "runtime_data" / "test" / "market_env_daily_facts_last__v5.json"
    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-02",
        lookback_days=120,
        model_feature_profile="index_core_v5",
        model_feature_count=16,
        pointer_path=custom_pointer,
    )

    assert out["success"] is True
    assert Path(str(out["pointer_path"])) == custom_pointer
    assert custom_pointer.exists()
    assert not (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").exists()


def test_refresh_market_env_daily_facts_preserves_other_indices_for_same_model(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.market_env import daily_facts_runtime as mod

    raw_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    raw_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=25, freq="D"),
            "open": [10.0] * 25,
            "high": [11.0] * 25,
            "low": [9.0] * 25,
            "close": [10.0 + i * 0.1 for i in range(25)],
            "volume": [1000.0] * 25,
        }
    ).to_csv(raw_dir / "000001.SH_daily.csv", index=False)

    existing_dir = tmp_path / "runtime_data" / "market_env_daily_facts"
    existing_dir.mkdir(parents=True, exist_ok=True)
    existing_path = existing_dir / "market_env_daily_facts__000300.SH__demo_model.csv"
    pd.DataFrame(
        {
            "trade_date": ["2026-01-24", "2026-01-25"],
            "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 2,
        }
    ).to_csv(existing_path, index=False)

    pointer_path = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    pointer_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "model_version_id": "demo_model",
                "lookback_days": 120,
                "files_by_index_symbol": {
                    "000300.SH": {
                        "status": "ready",
                        "coverage_ready": True,
                        "path": str(existing_path.relative_to(tmp_path)).replace("\\", "/"),
                        "row_count": 2,
                        "trade_date_min": "2026-01-24",
                        "trade_date_max": "2026-01-25",
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService.load_model",
        lambda self, model_path, version=None: True,
    )

    def _fake_build_frame(**kwargs):  # noqa: ANN003
        del kwargs
        return pd.DataFrame(
            {
                "trade_date": ["2026-01-24", "2026-01-25"],
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 2,
                "market_env_confidence": [0.3, 0.3],
            }
        )

    monkeypatch.setattr(mod, "build_market_env_daily_facts_frame", _fake_build_frame)

    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="demo_model",
        model_path="models/registry/models/demo_model.pkl",
        index_symbols=["000001.SH"],
        as_of_date=None,
        lookback_days=120,
        model_feature_profile=str(MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        model_feature_count=int(len(MARKET_ENV_MODEL_FEATURE_NAMES)),
        pointer_path=pointer_path,
    )

    assert out["success"] is True
    assert out["preserved_index_symbols"] == ["000300.SH"]
    refreshed = json.loads(pointer_path.read_text(encoding="utf-8"))
    files_by_symbol = refreshed["files_by_index_symbol"]
    assert sorted(files_by_symbol.keys()) == ["000001.SH", "000300.SH"]
    assert files_by_symbol["000300.SH"]["path"] == str(existing_path.relative_to(tmp_path)).replace("\\", "/")
    assert files_by_symbol["000001.SH"]["status"] == "ready"


def test_market_env_daily_facts_parses_mixed_timestamp_like_index_dates() -> None:
    from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

    frame = pd.DataFrame(
        {
            "date": ["2026-04-17", "2026-04-29 00:00:00", "2026-04-30"],
            "open": [1.0, 2.0, 3.0],
            "high": [1.1, 2.1, 3.1],
            "low": [0.9, 1.9, 2.9],
            "close": [1.0, 2.0, 3.0],
            "volume": [100.0, 200.0, 300.0],
        }
    )

    out = _sanitize_index_daily_ohlcv_frame(frame, date_column="date")

    assert out["date"].dt.strftime("%Y-%m-%d").tolist() == [
        "2026-04-17",
        "2026-04-29",
        "2026-04-30",
    ]


def test_market_env_daily_facts_pandera_validation_is_readonly_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

    frame = pd.DataFrame(
        {
            "date": ["2026-04-17", "2026-04-18"],
            "open": [1.0, 2.0],
            "high": [1.1, 2.1],
            "low": [0.9, 1.9],
            "close": [1.0, 2.0],
            "volume": [100.0, 200.0],
        }
    )

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：close",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level("WARNING")
    out = _sanitize_index_daily_ohlcv_frame(frame, date_column="date")

    assert len(out) == 2
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_market_env_daily_facts_can_disable_pandera_validation_per_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

    frame = pd.DataFrame(
        {
            "date": ["2026-04-17", "2026-04-18"],
            "open": [1.0, 2.0],
            "high": [1.1, 2.1],
            "low": [0.9, 1.9],
            "close": [1.0, 2.0],
            "volume": [100.0, 200.0],
        }
    )

    calls: list[bool | None] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        calls.append(enabled)
        return None

    monkeypatch.setattr("zservices.market_env.daily_facts_runtime.validate_dataframe_contract", _fake_validate)

    out = _sanitize_index_daily_ohlcv_frame(
        frame,
        date_column="date",
        pandera_enabled=False,
    )

    assert len(out) == 2
    assert calls == [False]


def test_market_env_daily_facts_output_pandera_validation_is_readonly_warning(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import zservices.market_env.daily_facts_runtime as mod

    monkeypatch.chdir(tmp_path)

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02"],
                "open": [1.0, 1.1],
                "high": [1.1, 1.2],
                "low": [0.9, 1.0],
                "close": [1.0, 1.1],
                "volume": [1000.0, 1100.0],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_model_version_id": ["demo", "demo"],
                "market_env_confidence": [0.6, 0.7],
                "market_env_confidence_semantics": ["direction_volatility_axis_combined"] * 2,
                "market_env_legacy_cross_axis_confidence": [0.6, 0.7],
                "market_env_direction_confidence": [0.5, 0.6],
                "market_env_direction_top2_margin": [0.3, 0.4],
                "market_env_volatility_confidence": [0.5, 0.6],
                "market_env_volatility_top2_margin": [0.2, 0.3],
                "market_env_axis_combined_state": ["trend_up+low_volatility"] * 2,
                "market_env_axis_combined_confidence": [0.6, 0.7],
                "market_env_axis_combined_margin": [0.2, 0.3],
                "market_env_axis_uncertain_flag": [0.0, 0.0],
                "market_env_prediction_source": ["model_predict_proba"] * 2,
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 2,
                "market_trend_direction": ["trend_up"] * 2,
                "market_trend_strength": [0.4, 0.5],
                "market_volatility_state": ["low_volatility"] * 2,
            }
        ),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：market_env_probability_distribution_json",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level("WARNING")
    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-02",
        lookback_days=120,
        model_feature_profile="index_core_v5",
        model_feature_count=16,
    )

    assert out["status"] == "ready"
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_market_env_daily_facts_output_can_disable_pandera_validation_per_call(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zservices.market_env.daily_facts_runtime as mod

    monkeypatch.chdir(tmp_path)

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02"],
                "open": [1.0, 1.1],
                "high": [1.1, 1.2],
                "low": [0.9, 1.0],
                "close": [1.0, 1.1],
                "volume": [1000.0, 1100.0],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_model_version_id": ["demo", "demo"],
                "market_env_confidence": [0.6, 0.7],
                "market_env_confidence_semantics": ["direction_volatility_axis_combined"] * 2,
                "market_env_legacy_cross_axis_confidence": [0.6, 0.7],
                "market_env_direction_confidence": [0.5, 0.6],
                "market_env_direction_top2_margin": [0.3, 0.4],
                "market_env_volatility_confidence": [0.5, 0.6],
                "market_env_volatility_top2_margin": [0.2, 0.3],
                "market_env_axis_combined_state": ["trend_up+low_volatility"] * 2,
                "market_env_axis_combined_confidence": [0.6, 0.7],
                "market_env_axis_combined_margin": [0.2, 0.3],
                "market_env_axis_uncertain_flag": [0.0, 0.0],
                "market_env_prediction_source": ["model_predict_proba"] * 2,
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 2,
                "market_trend_direction": ["trend_up"] * 2,
                "market_trend_strength": [0.4, 0.5],
                "market_volatility_state": ["low_volatility"] * 2,
            }
        ),
    )

    calls: list[bool | None] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        calls.append(enabled)
        return None

    monkeypatch.setattr("zservices.market_env.daily_facts_runtime.validate_dataframe_contract", _fake_validate)

    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-02",
        lookback_days=120,
        model_feature_profile="index_core_v5",
        model_feature_count=16,
        pandera_enabled=False,
    )

    assert out["status"] == "ready"
    assert calls[-1] is False


def test_market_env_training_runtime_forwards_candidate_pointer_path(tmp_path: Path, monkeypatch) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.training_runtime as runtime

    captured: dict[str, object] = {}
    original_write = runtime.write_market_env_daily_facts_artifacts

    def _wrapped_write(**kwargs):
        captured["pointer_path"] = kwargs.get("pointer_path")
        return original_write(**kwargs)

    monkeypatch.setattr(runtime, "write_market_env_daily_facts_artifacts", _wrapped_write)

    candidate_pointer = "runtime_data/test/market_env_daily_facts_last__v5.json"
    res = runtime.run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={
            "num_epochs": 1,
            "early_stopping_patience": 1,
            "model_feature_profile": "index_core_v5",
            "market_env_daily_facts_pointer_path": candidate_pointer,
        },
    )

    assert res["success"] is True
    assert captured["pointer_path"] == candidate_pointer
    assert (tmp_path / candidate_pointer).exists()


def test_refresh_market_env_daily_facts_rebuilds_when_existing_csv_missing_model_features(tmp_path: Path, monkeypatch) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.daily_facts_runtime import refresh_market_env_daily_facts_for_model
    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )
    assert res["success"] is True

    facts_last = json.loads((tmp_path / "runtime_data" / "market_env_daily_facts_last.json").read_text(encoding="utf-8"))
    csv_path = tmp_path / str(facts_last["files_by_index_symbol"]["000300.SH"]["path"])
    old_df = pd.read_csv(csv_path)
    old_columns = [c for c in old_df.columns if c not in set(MARKET_ENV_MODEL_FEATURE_NAMES)]
    pd.DataFrame(old_df[old_columns]).to_csv(csv_path, index=False)

    rebuilt = refresh_market_env_daily_facts_for_model(
        model_version_id=str(res["version_id"]),
        model_path=str(tmp_path / "models" / "registry" / "models" / f"{res['version_id']}.pkl"),
        index_symbols=["000300.SH"],
        as_of_date=None,
        lookback_days=120,
        model_feature_profile=str(MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        model_feature_count=int(len(MARKET_ENV_MODEL_FEATURE_NAMES)),
    )

    assert rebuilt["success"] is True
    assert rebuilt["files_by_index_symbol"]["000300.SH"]["refresh_mode"] == "full_rebuild_missing_feature_columns"
    new_df = pd.read_csv(csv_path)
    for col in MARKET_ENV_MODEL_FEATURE_NAMES:
        assert col in new_df.columns


def test_refresh_market_env_daily_facts_rebuilds_when_existing_csv_missing_provenance_columns(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.daily_facts_runtime import refresh_market_env_daily_facts_for_model
    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )
    assert res["success"] is True

    facts_last = json.loads((tmp_path / "runtime_data" / "market_env_daily_facts_last.json").read_text(encoding="utf-8"))
    csv_path = tmp_path / str(facts_last["files_by_index_symbol"]["000300.SH"]["path"])
    old_df = pd.read_csv(csv_path).drop(
        columns=["market_env_prediction_source", "market_env_probability_distribution_json"]
    )
    old_df.to_csv(csv_path, index=False)

    rebuilt = refresh_market_env_daily_facts_for_model(
        model_version_id=str(res["version_id"]),
        model_path=str(tmp_path / "models" / "registry" / "models" / f"{res['version_id']}.pkl"),
        index_symbols=["000300.SH"],
        as_of_date=None,
        lookback_days=120,
        model_feature_profile=str(MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        model_feature_count=int(len(MARKET_ENV_MODEL_FEATURE_NAMES)),
    )

    assert rebuilt["success"] is True
    assert rebuilt["files_by_index_symbol"]["000300.SH"]["refresh_mode"] == (
        "full_rebuild_missing_provenance_columns"
    )
    new_df = pd.read_csv(csv_path)
    assert "market_env_prediction_source" in new_df.columns
    assert "market_env_probability_distribution_json" in new_df.columns


def test_resolve_active_market_env_model_context_prefers_formal_pointer(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    models_dir = tmp_path / "models" / "registry" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "market_env_active.pkl").write_bytes(b"active")
    (models_dir / "market_env_newer.pkl").write_bytes(b"newer")

    versions = {
        "market_env_active": {
            "version_id": "market_env_active",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg1",
            "created_at": "2026-04-06T10:17:05",
            "training_data_hash": "hash1",
            "performance_metrics": {
                "model_feature_profile": "index_core_v5",
                "feature_names": list(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            "model_size_mb": 1.0,
            "description": "active",
            "tags": ["market_env", "index_only"],
            "metadata": {},
        },
        "market_env_newer": {
            "version_id": "market_env_newer",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg2",
            "created_at": "2026-04-07T10:17:05",
            "training_data_hash": "hash2",
            "performance_metrics": {
                "model_feature_profile": "index_core_v5",
                "feature_names": list(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            "model_size_mb": 1.0,
            "description": "newer",
            "tags": ["market_env", "index_only"],
            "metadata": {},
        },
    }
    versions_path = tmp_path / "models" / "registry" / "versions.json"
    versions_path.parent.mkdir(parents=True, exist_ok=True)
    versions_path.write_text(json.dumps(versions, ensure_ascii=False, indent=2), encoding="utf-8")

    pointer_path = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    pointer_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "model_version_id": "market_env_active",
                "model_feature_profile": "index_core_v5",
                "model_feature_count": len(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    from zservices.market_env.daily_facts_runtime import resolve_active_market_env_model_context

    ctx = resolve_active_market_env_model_context()

    assert str(ctx.get("model_version_id") or "") == "market_env_active"
    assert str(ctx.get("source") or "") == "formal_pointer"


def test_resolve_active_market_env_model_context_falls_back_to_registry_latest_when_pointer_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    models_dir = tmp_path / "models" / "registry" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "market_env_latest.pkl").write_bytes(b"latest")

    versions = {
        "market_env_latest": {
            "version_id": "market_env_latest",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg2",
            "created_at": "2026-04-07T10:17:05",
            "training_data_hash": "hash2",
            "performance_metrics": {
                "model_feature_profile": "index_core_v5",
                "feature_names": list(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            "model_size_mb": 1.0,
            "description": "latest",
            "tags": ["market_env", "index_only"],
            "metadata": {},
        }
    }
    versions_path = tmp_path / "models" / "registry" / "versions.json"
    versions_path.parent.mkdir(parents=True, exist_ok=True)
    versions_path.write_text(json.dumps(versions, ensure_ascii=False, indent=2), encoding="utf-8")

    from zservices.market_env.daily_facts_runtime import resolve_active_market_env_model_context

    ctx = resolve_active_market_env_model_context()

    assert str(ctx.get("model_version_id") or "") == "market_env_latest"
    assert str(ctx.get("source") or "") == "registry_latest_degraded_read"
    assert str(ctx.get("source_semantics") or "") == "registry_latest_readback_only"
    assert "只回读 registry 最新 market_env 模型上下文" in str(ctx.get("source_human_read") or "")
