from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    MARKET_ENV_MODEL_FEATURE_NAMES,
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
    assert "market_environment" in facts_df.columns
    assert "market_risk_level" in facts_df.columns
    assert "market_trend_direction" in facts_df.columns
    assert "market_volatility_state" in facts_df.columns
    assert "market_env_prediction_source" in facts_df.columns
    assert "market_env_probability_distribution_json" in facts_df.columns
    assert set(facts_df["market_env_prediction_source"].dropna().unique()) <= {
        "model_predict_proba",
        "insufficient_lookback_no_prediction",
    }
    first_probability = json.loads(str(facts_df["market_env_probability_distribution_json"].dropna().iloc[0]))
    assert isinstance(first_probability, dict)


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
                "market_environment": ["bull", "bull"],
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
                "market_environment": ["neutral", "trend_up"],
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
            "market_environment": ["neutral", "neutral"],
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
                "market_environment": ["low_volatility", "low_volatility"],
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
    assert str(ctx.get("source") or "") == "registry_latest_fallback"
