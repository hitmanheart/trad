from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
import pytest

from share.types.market_environment_types import MarketStateFeatures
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


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _sequence_or_empty(value: object) -> Sequence[object]:
    return value if isinstance(value, Sequence) and not isinstance(value, (str, bytes)) else ()


def _path_or_none(value: object) -> Path | None:
    return Path(value) if isinstance(value, (str, Path)) else None


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (str, int, float)):
        return int(value)
    return 0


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

    manifest_path = _path_or_none(res.get("manifest_path"))
    assert manifest_path is not None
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
    assert str((version_meta or {}).get("registration_mode") or "") == "single_active_model"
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


def test_market_env_shadow_training_manifest_feeds_run_scoped_oos_facts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"
    source_dates = pd.read_csv(src, usecols=["date"])["date"]
    as_of_date = str(pd.to_datetime(source_dates, errors="coerce").max().date())

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    from zservices.market_env.daily_facts_runtime import (
        build_market_env_daily_facts_frame_for_shadow_manifest,
    )
    from zservices.market_env.training_runtime import run_market_env_shadow_training_dry_run

    evidence_id = "shadow_oos_test__prequential_oos"
    shadow_root = (
        Path("runtime_data")
        / "stock_selector_prequential_oos"
        / evidence_id
        / "market_env_shadow"
    )
    res = run_market_env_shadow_training_dry_run(
        window_days=180,
        index_universe=["000300.SH"],
        as_of_date=as_of_date,
        output_root=shadow_root,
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
        f"runtime_data/stock_selector_prequential_oos/{evidence_id}/market_env_shadow/models/"
    )

    manifest_path = Path(str(res["manifest_path"] or ""))
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["shadow_training_mode"] == "dry_run_isolated"
    assert manifest["shadow_training"] is True
    assert manifest["model_source_scope"] == "research_only_shadow"
    assert manifest["training_executed"] is True
    assert manifest["model_artifact_written"] is True
    assert manifest["formal_latest_written"] is False
    assert manifest["formal_history_written"] is False
    assert manifest["active_pointer_updated"] is False
    assert manifest["daily_facts_written"] is False
    assert manifest["formal_consumers"] == []

    frame, facts_meta = build_market_env_daily_facts_frame_for_shadow_manifest(
        evidence_id=evidence_id,
        manifest_path=manifest_path,
        expected_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        expected_model_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
        expected_index_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
        pit_cutoff_date=str(manifest["data_end_date"]),
        index_symbol="000300.SH",
        as_of_date=str(manifest["data_end_date"]),
        lookback_days=120,
    )
    assert facts_meta["status"] == "ready"
    assert facts_meta["model_source_scope"] == "research_only_shadow"
    assert not frame.empty

    later_pit_cutoff = (
        pd.Timestamp(manifest["data_end_date"]) + pd.Timedelta(days=7)
    ).date().isoformat()
    later_frame, later_facts_meta = build_market_env_daily_facts_frame_for_shadow_manifest(
        evidence_id=evidence_id,
        manifest_path=manifest_path,
        expected_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        expected_model_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
        expected_index_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
        pit_cutoff_date=later_pit_cutoff,
        index_symbol="000300.SH",
        as_of_date=str(manifest["data_end_date"]),
        lookback_days=120,
    )
    assert later_facts_meta["status"] == "ready"
    assert later_facts_meta["pit_cutoff_date"] == later_pit_cutoff
    assert not later_frame.empty

    earlier_pit_cutoff = (
        pd.Timestamp(manifest["data_end_date"]) - pd.Timedelta(days=1)
    ).date().isoformat()
    rejected_frame, rejected_facts_meta = build_market_env_daily_facts_frame_for_shadow_manifest(
        evidence_id=evidence_id,
        manifest_path=manifest_path,
        expected_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        expected_model_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
        expected_index_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
        pit_cutoff_date=earlier_pit_cutoff,
        index_symbol="000300.SH",
        as_of_date=str(manifest["data_end_date"]),
        lookback_days=120,
    )
    assert rejected_facts_meta["status"] == "shadow_manifest_contract_invalid"
    assert rejected_frame.empty


def test_shadow_index_identity_is_scoped_to_frozen_cutoff(tmp_path: Path) -> None:
    from zservices.market_env.daily_facts_runtime import _index_daily_prefix_sha256

    original = (
        b"ts_code,date,open,high,low,close,pre_close,change,pct_chg,vol,amount\n"
        b"000001.SH,2026-10-24,1,1,1,1,,,0,1,1\n"
        b"000001.SH,2026-10-26,2,2,2,2,,,0,2,2\n"
    )
    source = tmp_path / "000001.SH_daily.csv"
    source.write_bytes(original)
    expected = hashlib.sha256(original).hexdigest()

    source.write_bytes(
        original
        + b"000001.SH,2026-10-29,3,3,3,3,,,0,3,3\n"
    )
    assert _index_daily_prefix_sha256(path=source, as_of_date="2026-10-26") == expected

    source.write_bytes(
        original.replace(b",2026-10-26,2,", b",2026-10-26,9,")
        + b"000001.SH,2026-10-29,3,3,3,3,,,0,3,3\n"
    )
    assert _index_daily_prefix_sha256(path=source, as_of_date="2026-10-26") != expected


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
    compare = _mapping_or_empty(out.get("compare_read"))
    assert compare.get("same_feature_profile") is True
    assert compare.get("same_feature_count") is True
    assert compare.get("formal_side_effects_absent") is True
    assert out.get("formal_consumers") == []
    assert "active_pointer_change" in _sequence_or_empty(out.get("must_not_read_as"))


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
    compare = _mapping_or_empty(out.get("compare_read"))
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
    assert "active_pointer_change" in _sequence_or_empty(out.get("must_not_read_as"))

    shadow_pointer_path = _path_or_none(out.get("shadow_pointer_path"))
    assert shadow_pointer_path is not None
    pointer_path = tmp_path / shadow_pointer_path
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
    metric_rows = _sequence_or_empty(out.get("metric_rows"))
    assert any(
        _mapping_or_empty(row).get("metric_id") == "semantic_agreement_rate_mean"
        and _mapping_or_empty(row).get("delta_shadow_minus_formal") == 0.019999999999999907
        for row in metric_rows
    )
    metric_ids = {_mapping_or_empty(row).get("metric_id") for row in metric_rows}
    assert {
        "turn_capture_rate_mean",
        "confidence_ece_proxy_mean",
        "probability_top2_margin_mean",
        "probability_flat_distribution_rate_mean",
    } <= metric_ids
    flat_row = next(
        _mapping_or_empty(row)
        for row in metric_rows
        if _mapping_or_empty(row).get("metric_id") == "probability_flat_distribution_rate_mean"
    )
    assert flat_row.get("formal_value") == 0.58
    assert flat_row.get("shadow_value") == 0.55
    top2_row = next(
        _mapping_or_empty(row)
        for row in metric_rows
        if _mapping_or_empty(row).get("metric_id") == "probability_top2_margin_mean"
    )
    assert top2_row.get("formal_value") == 0.18
    assert top2_row.get("shadow_value") == 0.2
    diagnosis = _mapping_or_empty(out.get("confidence_split_diagnosis"))
    assert diagnosis.get("review_version") == "market_env_shadow_validation_confidence_split_diagnosis_v1"
    assert diagnosis.get("status") == "ready"
    assert diagnosis.get("ready_for_formal_promotion") is False
    assert diagnosis.get("formal_consumers") == []
    assert "active_pointer_change" in _sequence_or_empty(diagnosis.get("must_not_read_as"))
    by_index_delta_rows = _sequence_or_empty(diagnosis.get("by_index_delta_rows"))
    assert by_index_delta_rows
    assert _mapping_or_empty(by_index_delta_rows[0]).get("index_symbol") == "000300.SH"
    rootcause = _mapping_or_empty(out.get("shadow_candidate_failure_rootcause_review"))
    assert (
        rootcause.get("review_version")
        == "market_env_shadow_candidate_failure_rootcause_review_v1"
    )
    assert rootcause.get("apply_path") == "readonly_or_zero_behavior"
    assert rootcause.get("facts_only") is True
    assert rootcause.get("ready_for_formal_promotion") is False
    assert rootcause.get("formal_consumers") == []
    candidate_read = _mapping_or_empty(rootcause.get("candidate_read"))
    assert candidate_read.get("candidate_objective") == "probability_flatness_penalty_v1"
    assert (
        candidate_read.get("implementation_kind")
        == "shadow_only_boundary_resampling_proxy"
    )
    assert candidate_read.get("emphasized_sample_share") == 0.25
    assert rootcause.get("recommendation")
    assert "active_pointer_change" in _sequence_or_empty(rootcause.get("must_not_read_as"))
    result_record = _mapping_or_empty(out.get("result_record"))
    assert result_record.get("record_version") == "market_env_shadow_validation_result_record_v1"
    record_summary = _mapping_or_empty(result_record.get("summary"))
    assert record_summary.get("ready_for_formal_promotion") is False
    assert record_summary.get("promotion_recommendation") in {
        "continue_validation_only_review",
        "stop_current_candidate",
    }
    artifacts = _mapping_or_empty(out.get("artifacts"))
    last_artifact_path = _path_or_none(artifacts.get("last"))
    history_artifact_path = _path_or_none(artifacts.get("history"))
    assert last_artifact_path is not None
    assert history_artifact_path is not None
    last_path = tmp_path / last_artifact_path
    history_path = tmp_path / history_artifact_path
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
    from zservices.market_env.daily_facts_runtime import _MarketEnvDailyFactsServiceProtocol

    class _DummyMarketEnvService:
        _is_model_loaded = False
        config = object()

        def is_model_trained(self) -> bool:
            return False

        def extract_market_features(
            self,
            *,
            index_data: pd.DataFrame,
            timestamp: datetime,
        ) -> MarketStateFeatures:
            del index_data, timestamp
            return MarketStateFeatures()

        def _predict_with_model(self, features: MarketStateFeatures) -> object:
            del features
            return {}

        def _normalize_probability_distribution(
            self,
            probability_distribution: object,
            *,
            preferred_env: object | None = None,
        ) -> dict[object, float]:
            del probability_distribution, preferred_env
            return {}

    with pytest.raises(RuntimeError, match="market_env_model_not_ready_for_daily_facts"):
        runtime._predict_market_env_daily_fact_row(
            market_env_service=cast(_MarketEnvDailyFactsServiceProtocol, _DummyMarketEnvService()),
            index_window=pd.DataFrame({"trade_date": ["2026-01-01"], "close": [100.0]}),
            timestamp=datetime(2026, 1, 1),
        )


def test_market_env_daily_fact_default_row_marks_probability_state_missing() -> None:
    from zservices.market_env import daily_facts_runtime as runtime

    row = runtime._build_market_env_default_semantic_row()

    assert row["market_env_prediction_source"] == "insufficient_lookback_no_prediction"
    assert row["market_env_probability_distribution_json"] == "{}"
    assert row["market_env_axis_combined_state"] == "probability_distribution_missing"


def test_market_env_daily_fact_loader_normalizes_legacy_missing_probability_state(
    tmp_path: Path,
) -> None:
    from zservices.market_env import daily_facts_runtime as runtime

    path = tmp_path / "daily_facts.csv"
    pd.DataFrame(
        {
            "trade_date": ["2026-01-01", "2026-01-02"],
            "market_env_axis_combined_state": [None, "trend_up+low_volatility"],
        }
    ).to_csv(path, index=False)

    frame = runtime._load_daily_facts_csv(path)

    assert frame["market_env_axis_combined_state"].tolist() == [
        "probability_distribution_missing",
        "trend_up+low_volatility",
    ]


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
    manifest_path = _path_or_none(res.get("manifest_path"))
    assert manifest_path is not None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = _mapping_or_empty(manifest.get("metadata") if isinstance(manifest, Mapping) else {})
    sanitization = _mapping_or_empty(meta.get("training_matrix_sanitization"))
    assert _int_or_zero(sanitization.get("nonfinite_total_before")) > 0
    assert _int_or_zero(sanitization.get("nonfinite_total_after")) == 0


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
    assert _int_or_zero(res.get("summary_rows")) == 3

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
