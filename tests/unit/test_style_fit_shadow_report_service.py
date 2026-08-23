"""
文件路径：tests/unit/test_style_fit_shadow_report_service.py
文件名：test_style_fit_shadow_report_service.py
文件职责：保护 style_fit 影子读板服务的最小契约，避免误接入正式排序或丢失 trader 风格差异证据。
"""

from __future__ import annotations

import json
import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight import style_fit_shadow_report_service
from zservices.preflight.style_fit_shadow_report_service import (
    _load_supervised_shadow_models,
    generate_style_fit_shadow_report,
)

JsonObject = dict[str, object]


def _require_object(value: object) -> JsonObject:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[JsonObject]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_style_fit_model(path: Path, **overrides: object) -> None:
    payload: dict[str, object] = {
        "pipeline": object(),
        "feature_cols": ["feature_a"],
        "trader_type": "stable",
        "selector_version_id": "selector_v3_demo",
        "design_version": "style_fit_shadow_supervised_v3",
        "label_version": "style_fit_shadow_label_trader_aligned_v1",
        "score_calibration": {},
    }
    payload.update(overrides)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as file_obj:
        pickle.dump(payload, file_obj)


def _write_style_fit_manifest(path: Path, *, model_path: Path, **overrides: object) -> None:
    version_id = "supervised_shadow::style_fit_shadow_supervised_v3::selector_v3_demo::job_demo"
    payload: dict[str, object] = {
        "source_mode": "supervised",
        "design_version": "style_fit_shadow_supervised_v3",
        "style_fit_shadow_design_version": "style_fit_shadow_supervised_v3",
        "style_fit_shadow_version_id": version_id,
        "label_version": "style_fit_shadow_label_trader_aligned_v1",
        "selector_version_id": "selector_v3_demo",
        "models": [
            {
                "success": True,
                "trader_type": "stable",
                "model_path": model_path.as_posix(),
                "label_version": "style_fit_shadow_label_trader_aligned_v1",
            }
        ],
    }
    payload.update(overrides)
    _write_json(path, payload)


def _v3_registry_metadata(manifest_path: Path, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_design_version": "style_fit_shadow_supervised_v3",
        "style_fit_shadow_version_id": (
            "supervised_shadow::style_fit_shadow_supervised_v3::selector_v3_demo::job_demo"
        ),
        "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
        "style_fit_shadow_artifact_path": manifest_path.as_posix(),
    }
    payload.update(overrides)
    return payload


def _supervised_model_loader(
    *,
    models: dict[str, object],
    manifest_path: str,
) -> Callable[..., dict[str, Any]]:
    def _loader(**_kwargs: object) -> dict[str, Any]:
        return {
            "status": "ok",
            "manifest_path": manifest_path,
            "models": models,
            "errors": {},
        }

    return _loader


def _score_by_symbol_loader(score_by_symbol: dict[str, float]) -> Callable[..., dict[str, Any]]:
    def _loader(**kwargs: object) -> dict[str, Any]:
        score = score_by_symbol[str(kwargs["symbol"])]
        return {
            "score": score,
            "raw_score": score,
            "raw_percentile": score,
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "model_path": f"models/style_fit_shadow_supervised/{kwargs['trader_type']}.pkl",
            "label_version": "style_fit_shadow_label_trader_aligned_v1",
        }

    return _loader


def _constant_supervised_score_loader(
    *,
    score: float,
    raw_score: float,
    raw_percentile: float,
    model_path: str,
) -> Callable[..., dict[str, Any]]:
    def _loader(**_kwargs: object) -> dict[str, Any]:
        return {
            "score": score,
            "raw_score": raw_score,
            "raw_percentile": raw_percentile,
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "model_path": model_path,
            "label_version": "style_fit_shadow_label_trader_aligned_v1",
        }

    return _loader


def test_load_supervised_shadow_models_keeps_legacy_v1_compatible(tmp_path: Path) -> None:
    model_path = tmp_path / "models" / "stable_v1.pkl"
    manifest_path = tmp_path / "runtime_data" / "style_fit_v1_manifest.json"
    _write_style_fit_model(
        model_path,
        design_version="style_fit_shadow_supervised_v1",
        selector_version_id="selector_v1_demo",
    )
    _write_json(
        manifest_path,
        {
            "source_mode": "supervised",
            "design_version": "style_fit_shadow_supervised_v1",
            "label_version": "style_fit_shadow_label_trader_aligned_v1",
            "selector_version_id": "selector_v1_demo",
            "models": [
                {
                    "success": True,
                    "trader_type": "stable",
                    "model_path": model_path.as_posix(),
                    "label_version": "style_fit_shadow_label_trader_aligned_v1",
                }
            ],
        },
    )

    loaded = _load_supervised_shadow_models(
        input_root=tmp_path / "runtime_data",
        registry_meta={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::selector_v1_demo",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": manifest_path.as_posix(),
        },
    )

    assert loaded["status"] == "ok"
    assert set(loaded["models"]) == {"stable"}


def test_load_supervised_shadow_models_accepts_self_consistent_v3(tmp_path: Path) -> None:
    model_path = tmp_path / "models" / "stable_v3.pkl"
    manifest_path = tmp_path / "runtime_data" / "style_fit_v3_manifest.json"
    _write_style_fit_model(model_path)
    _write_style_fit_manifest(manifest_path, model_path=model_path)

    loaded = _load_supervised_shadow_models(
        input_root=tmp_path / "runtime_data",
        registry_meta=_v3_registry_metadata(manifest_path),
    )

    assert loaded["status"] == "ok"
    assert set(loaded["models"]) == {"stable"}


@pytest.mark.parametrize(
    ("mutation", "expected_error"),
    [
        ("registry_design", "registry_style_fit_shadow_design_version_mismatch"),
        ("manifest_design", "manifest_style_fit_shadow_design_version_mismatch"),
        ("manifest_version", "manifest_registry_style_fit_shadow_version_id_mismatch"),
        ("model_design", "model_design_version_mismatch"),
        ("model_selector", "model_selector_version_id_mismatch"),
        ("model_label", "model_label_version_mismatch"),
        ("model_pipeline", "missing_pipeline_or_feature_cols"),
    ],
)
def test_load_supervised_shadow_models_rejects_inconsistent_v3(
    tmp_path: Path,
    mutation: str,
    expected_error: str,
) -> None:
    model_path = tmp_path / "models" / "stable_v3.pkl"
    manifest_path = tmp_path / "runtime_data" / "style_fit_v3_manifest.json"
    model_overrides: dict[str, object] = {}
    manifest_overrides: dict[str, object] = {}
    registry_overrides: dict[str, object] = {}
    if mutation == "registry_design":
        registry_overrides["style_fit_shadow_design_version"] = ""
    elif mutation == "manifest_design":
        manifest_overrides["style_fit_shadow_design_version"] = "style_fit_shadow_supervised_v2"
    elif mutation == "manifest_version":
        manifest_overrides["style_fit_shadow_version_id"] = "supervised_shadow::style_fit_shadow_supervised_v3::other"
    elif mutation == "model_design":
        model_overrides["design_version"] = "style_fit_shadow_supervised_v2"
    elif mutation == "model_selector":
        model_overrides["selector_version_id"] = "other_selector"
    elif mutation == "model_label":
        model_overrides["label_version"] = "other_label"
    elif mutation == "model_pipeline":
        model_overrides["pipeline"] = None
    _write_style_fit_model(model_path, **model_overrides)
    _write_style_fit_manifest(manifest_path, model_path=model_path, **manifest_overrides)

    loaded = _load_supervised_shadow_models(
        input_root=tmp_path / "runtime_data",
        registry_meta=_v3_registry_metadata(manifest_path, **registry_overrides),
    )

    assert loaded["status"] == "supervised_shadow_v3_contract_mismatch"
    assert loaded["models"] == {}
    assert expected_error in set(loaded["errors"].values())


def test_generate_style_fit_shadow_report_reads_latest_snapshot_and_writes_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root

    score_by_symbol = {
        "600001.SH": 0.82,
        "600002.SH": 0.74,
        "300001.SZ": 0.68,
        "300002.SZ": 0.33,
        "300003.SZ": 0.47,
    }
    monkeypatch.setattr(
        style_fit_shadow_report_service,
        "_load_supervised_shadow_models",
        _supervised_model_loader(
            models={"stable": object(), "trend": object(), "opportunistic": object(), "explorer": object()},
            manifest_path="runtime_data/style_fit_shadow_supervised/selector_v20260416.json",
        ),
    )
    monkeypatch.setattr(
        style_fit_shadow_report_service,
        "_predict_supervised_style_fit_score",
        _score_by_symbol_loader(score_by_symbol),
    )

    _write_json(
        input_root / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "selector_v20260416",
                "updated_at": "2026-04-16T21:31:16+00:00",
                "metadata": {
                    "manifest_path": "runtime_data/stock_selection_lgbm_ranker/2026-04-16_lgbm_ranker_manifest__job_shadow.json",
                    "feature_scope_by_trader": {
                        "stable": "shared_scope_all_traders",
                        "trend": "trend_scope_v2",
                        "opportunistic": "shared_scope_all_traders",
                        "explorer": "shared_scope_all_traders",
                    },
                    "feature_scope_signature_by_trader": {
                        "stable": "shared_scope_all_traders",
                        "trend": "trend_scope_v2_sig",
                        "opportunistic": "fx_relative_strength_20d_volume_ratio_10d",
                        "explorer": "shared_scope_all_traders",
                    },
                    "effective_feature_cols_by_trader": {
                        "stable": ["feat_stable", "feat_shared"],
                        "trend": ["feat_trend", "feat_shared"],
                        "opportunistic": ["feat_energy", "feat_shared"],
                        "explorer": ["feat_repair", "feat_shared"],
                    },
                    "style_fit_source_mode": "supervised",
                    "style_fit_shadow_version_id": "supervised_shadow::selector_v20260416",
                    "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                    "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/selector_v20260416.json",
                    "style_fit_shadow_trained_at": "2026-04-16T21:31:16+00:00",
                    "style_fit_shadow_status": "supervised_shadow_trained",
                    "style_fit_shadow_refreshed_at": "2026-04-16T21:35:00+00:00",
                },
            }
        },
    )
    _write_json(
        input_root / "stock_selection_quality_last.json",
        {"as_of_date": "2026-04-16", "generated_at": "2026-04-16T22:00:00+00:00", "status": "ok"},
    )
    _write_json(
        input_root / "tmp" / "structure_intent_fullscope" / "structure_intent_report_last.json",
        {
            "status": "ready",
            "mode": "phase1b_scores",
            "formal_use_allowed": False,
            "results": {
                "windows": [
                    {
                        "window_trade_date": "2026-04-16",
                        "symbol_readout_map": {
                            "600002.SH": {
                                "trade_date": "2026-04-16",
                                "structure_label": "pullback_continuation",
                                "risk_flags": [],
                                "context_tags": ["trend_resume"],
                                "label_confidence": 0.79,
                                "score_confidence": 0.73,
                                "rule_support_count": 2,
                                "rule_conflict_count": 0,
                                "structure_scores": {
                                    "pullback_quality": 0.66,
                                    "startup_strength": 0.37,
                                    "distribution_risk_score": 0.21,
                                    "breakdown_risk_score": 0.11,
                                },
                            },
                            "300002.SZ": {
                                "trade_date": "2026-04-16",
                                "structure_label": "distribution_risk",
                                "risk_flags": ["distribution_risk"],
                                "context_tags": ["high_position"],
                                "label_confidence": 0.74,
                                "score_confidence": 0.71,
                                "rule_support_count": 2,
                                "rule_conflict_count": 1,
                                "structure_scores": {
                                    "pullback_quality": 0.22,
                                    "startup_strength": 0.16,
                                    "distribution_risk_score": 0.69,
                                    "breakdown_risk_score": 0.33,
                                },
                            },
                        },
                    }
                ]
            },
        },
    )
    _write_json(
        input_root / "stock_selection_history" / "2026-04-15_stock_selection_by_trader.json",
        {
            "as_of_date": "2026-04-15",
            "stock_selection_by_trader": {
                "stable": {
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {
                                "symbol": "600001.SH",
                                "score_style_fit": 0.51,
                                "score_style_fit_source": "supervised_shadow_model",
                                "score_composite": 0.2,
                            }
                        ]
                    }
                }
            },
        },
    )
    _write_json(
        input_root / "stock_selection_history" / "2026-04-16_stock_selection_by_trader.json",
        {
            "as_of_date": "2026-04-16",
            "stock_selection_by_trader": {
                "stable": {
                    "selected_symbols": ["600001.SH", "600002.SH"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {
                                "symbol": "600001.SH",
                                "score_style_fit": 0.82,
                                "score_style_fit_source": "supervised_shadow_model",
                                "score_composite": 0.91,
                            },
                            {
                                "symbol": "600002.SH",
                                "score_style_fit": 0.74,
                                "score_style_fit_source": "supervised_shadow_model",
                                "score_composite": 0.88,
                            },
                        ]
                    },
                },
                "trend": {
                    "selected_symbols": ["300001.SZ"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {
                                "symbol": "300001.SZ",
                                "score_style_fit": 0.68,
                                "score_style_fit_source": "supervised_shadow_model",
                                "score_composite": 0.95,
                            }
                        ]
                    },
                },
                "opportunistic": {
                    "selected_symbols": ["300002.SZ"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {
                                "symbol": "300002.SZ",
                                "score_style_fit": 0.33,
                                "score_style_fit_source": "supervised_shadow_model",
                                "score_composite": 0.99,
                            }
                        ]
                    },
                },
                "explorer": {
                    "selected_symbols": ["300003.SZ"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {
                                "symbol": "300003.SZ",
                                "score_style_fit": 0.47,
                                "score_style_fit_source": "supervised_shadow_model",
                                "score_composite": 0.76,
                            }
                        ]
                    },
                },
            },
        },
    )

    out = generate_style_fit_shadow_report(
        input_root=input_root,
        output_root=output_root,
        write=True,
        history_keep=3,
        scan_limit=4,
    )

    assert out["status"] == "ok"
    assert out["schema_version"] == "style_fit_shadow_score_v0"
    assert out["evidence_mode"] == "shadow"
    assert out["formal_use_allowed"] is False
    assert out["as_of_date"] == "2026-04-16"
    assert out["style_fit_source_mode"] == "supervised"
    assert out["style_fit_shadow_version_id"] == "supervised_shadow::selector_v20260416"
    assert out["style_fit_shadow_label_version"] == "style_fit_shadow_label_trader_aligned_v1"
    assert out["style_fit_shadow_artifact_path"] == "runtime_data/style_fit_shadow_supervised/selector_v20260416.json"
    assert out["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert out["style_fit_shadow_refreshed_at"] == "2026-04-16T21:35:00+00:00"
    assert out["stock_selector_version_id"] == "selector_v20260416"
    assert out["source_manifest_path"] == "runtime_data/stock_selection_lgbm_ranker/2026-04-16_lgbm_ranker_manifest__job_shadow.json"
    assert out["producer_task_type"] == "style_fit_shadow_report_refresh"
    assert out["producer_trace_id"] == "style_fit_shadow_report_refresh::2026-04-16::selector_v20260416"
    summary = _require_object(out["summary"])
    source_refs = _require_object(out["source_refs"])
    per_trader = _require_object(out["per_trader"])
    assert summary["fit_trader_count"] == 2
    assert summary["mismatch_trader_count"] == 1
    assert summary["selector_version_id"] == "selector_v20260416"
    assert summary["style_fit_source_mode"] == "supervised"
    assert summary["style_fit_shadow_version_id"] == "supervised_shadow::selector_v20260416"
    assert source_refs["selector_manifest"] == "runtime_data/stock_selection_lgbm_ranker/2026-04-16_lgbm_ranker_manifest__job_shadow.json"
    stable = _require_object(per_trader["stable"])
    stable_top_candidates = _require_object_rows(stable["top_candidates"])
    stable_first_candidate = stable_top_candidates[0]
    stable_second_candidate = stable_top_candidates[1]
    assert stable["status"] == "ok"
    assert stable["feature_scope_by_trader_ref"] == "shared_scope_all_traders"
    assert stable["feature_scope_signature_by_trader_ref"] == "shared_scope_all_traders"
    assert stable["effective_feature_cols"] == ["feat_stable", "feat_shared"]
    assert stable["style_fit_bucket"] == "fit"
    assert stable["formal_use_allowed"] is False
    assert stable_first_candidate["style_fit_bucket"] == "fit"
    assert _require_object(stable_first_candidate["source_refs"])["feature_scope_signature_by_trader_ref"] == "shared_scope_all_traders"
    assert "structure_intent_label" not in stable_first_candidate
    assert stable_second_candidate["structure_intent_label"] == "pullback_continuation"
    assert stable_second_candidate["structure_intent_pullback_quality"] == 0.66
    assert stable_first_candidate["structure_intent_candidate_readout"] == "insufficient_structure_evidence"
    assert stable_second_candidate["structure_intent_candidate_readout"] == "pullback_confirmed"
    assert stable_second_candidate["structure_intent_research_only"] is True
    assert stable_second_candidate["structure_intent_formal_use_allowed"] is False
    stable_second_reason_codes = _require_texts(stable_second_candidate["reason_codes"])
    assert "structure_intent_available" in stable_second_reason_codes
    assert "structure_pullback_quality_high" in stable_second_reason_codes
    assert "structure_candidate_readout_pullback_confirmed" in stable_second_reason_codes
    assert _require_text(_require_object(stable_first_candidate["source_refs"])["stock_selection_snapshot"]).endswith(
        "2026-04-16_stock_selection_by_trader.json"
    )
    assert stable_first_candidate["formal_use_allowed"] is False
    stable_structure_candidate_readout_counts = _require_object(stable["structure_candidate_readout_counts"])
    assert stable_structure_candidate_readout_counts["pullback_confirmed"] == 1
    assert stable_structure_candidate_readout_counts["insufficient_structure_evidence"] == 1
    trend = _require_object(per_trader["trend"])
    assert trend["feature_scope_by_trader_ref"] == "trend_scope_v2"
    assert trend["feature_scope_signature_by_trader_ref"] == "trend_scope_v2_sig"
    assert trend["effective_feature_cols"] == ["feat_trend", "feat_shared"]
    assert trend["style_fit_bucket"] == "fit"
    opportunistic = _require_object(per_trader["opportunistic"])
    opportunistic_candidate = _require_object_rows(opportunistic["top_candidates"])[0]
    assert opportunistic["style_fit_bucket"] == "mismatch"
    assert opportunistic_candidate["structure_intent_distribution_risk_score"] == 0.69
    assert opportunistic_candidate["structure_intent_candidate_readout"] == "mixed_structure"
    opportunistic_reason_codes = _require_texts(opportunistic_candidate["reason_codes"])
    assert "structure_distribution_risk_high" in opportunistic_reason_codes
    assert "structure_candidate_readout_mixed_structure" in opportunistic_reason_codes
    assert _require_object(per_trader["explorer"])["style_fit_bucket"] == "neutral"
    recent_history_summary = _require_object(out["recent_history_summary"])
    recent_history_per_trader = _require_object(recent_history_summary["per_trader"])
    assert _require_object(recent_history_per_trader["stable"])["sample_count"] == 2
    assert (output_root / "tmp" / "style_fit_shadow_report_last.json").exists()
    history_files = list((output_root / "tmp" / "style_fit_shadow_report_history").glob("2026-04-16_*.json"))
    assert history_files


def test_generate_style_fit_shadow_report_marks_missing_inputs(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"

    out = generate_style_fit_shadow_report(input_root=input_root, output_root=input_root, write=False)

    assert out["status"] == "missing_style_fit_shadow_inputs"
    assert out["formal_use_allowed"] is False
    assert out["style_fit_source_mode"] == "supervised"
    assert out["style_fit_shadow_version_id"] == "supervised_shadow::lgbm_ranker_formal_default"
    assert _require_object(out["summary"])["available_trader_count"] == 0
    assert _require_object(_require_object(out["per_trader"])["stable"])["status"] == "missing_style_fit_diag"


def test_generate_style_fit_shadow_report_auto_binds_matching_supervised_shadow_metadata(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root

    _write_json(
        input_root / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "selector_v20260418",
                "updated_at": "2026-04-18T09:00:00+08:00",
                "metadata": {
                    "manifest_path": "runtime_data/stock_selection_lgbm_ranker/selector_manifest.json",
                    "feature_scope_by_trader": {
                        "stable": "shared_scope_all_traders",
                        "trend": "shared_scope_all_traders",
                        "opportunistic": "shared_scope_all_traders",
                        "explorer": "shared_scope_all_traders",
                    },
                    "style_fit_source_mode": "legacy",
                    "style_fit_shadow_version_id": "legacy_shadow::selector_v20260418",
                    "style_fit_shadow_label_version": "legacy_shadow_label_v0",
                    "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
                    "style_fit_shadow_trained_at": "2026-04-18T09:00:00+08:00",
                    "style_fit_shadow_status": "legacy_shadow_bound",
                    "style_fit_shadow_refreshed_at": "2026-04-18T09:00:00+08:00",
                },
            }
        },
    )
    _write_json(
        input_root / "stock_selection_lgbm_ranker" / "selector_manifest.json",
        {"timestamp": "2026-04-18T09:00:00+08:00"},
    )
    _write_json(
        input_root / "style_fit_shadow_supervised" / "2026-04-18_style_fit_shadow_manifest__job123.json",
        {
            "timestamp": "2026-04-18T10:31:00+08:00",
            "selector_version_id": "selector_v20260418",
            "source_mode": "supervised",
            "design_version": "style_fit_shadow_supervised_v3",
            "style_fit_shadow_design_version": "style_fit_shadow_supervised_v3",
            "style_fit_shadow_version_id": (
                "supervised_shadow::style_fit_shadow_supervised_v3::selector_v20260418::job123"
            ),
            "label_version": "style_fit_shadow_label_trader_aligned_v1",
        },
    )
    _write_json(
        input_root / "stock_selection_quality_last.json",
        {"as_of_date": "2026-04-18", "generated_at": "2026-04-18T10:40:00+08:00", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_history" / "2026-04-18_stock_selection_by_trader.json",
        {
            "as_of_date": "2026-04-18",
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["600001.SH"], "diagnostics": {"top_candidate_diagnostics": [{"symbol": "600001.SH", "score_style_fit": 0.82, "score_composite": 0.91}]}},
                "trend": {"selected_symbols": ["300001.SZ"], "diagnostics": {"top_candidate_diagnostics": [{"symbol": "300001.SZ", "score_style_fit": 0.68, "score_composite": 0.95}]}},
                "opportunistic": {"selected_symbols": ["300002.SZ"], "diagnostics": {"top_candidate_diagnostics": [{"symbol": "300002.SZ", "score_style_fit": 0.33, "score_composite": 0.99}]}},
                "explorer": {"selected_symbols": ["300003.SZ"], "diagnostics": {"top_candidate_diagnostics": [{"symbol": "300003.SZ", "score_style_fit": 0.47, "score_composite": 0.76}]}}
            },
        },
    )

    out = generate_style_fit_shadow_report(
        input_root=input_root,
        output_root=output_root,
        write=False,
    )

    assert out["style_fit_source_mode"] == "supervised"
    assert out["style_fit_shadow_version_id"] == (
        "supervised_shadow::style_fit_shadow_supervised_v3::selector_v20260418::job123"
    )
    assert out["style_fit_shadow_label_version"] == "style_fit_shadow_label_trader_aligned_v1"
    assert out["style_fit_shadow_artifact_path"] == "runtime_data/style_fit_shadow_supervised/2026-04-18_style_fit_shadow_manifest__job123.json"
    assert out["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert _require_object(out["summary"])["style_fit_source_mode"] == "supervised"


def test_generate_style_fit_shadow_report_prefers_supervised_model_scores(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root

    _write_json(
        input_root / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "selector_v20260418",
                "updated_at": "2026-04-18T09:00:00+08:00",
                "metadata": {
                    "manifest_path": "runtime_data/stock_selection_lgbm_ranker/selector_manifest.json",
                    "feature_scope_by_trader": {"opportunistic": "shared_scope_all_traders"},
                    "style_fit_source_mode": "supervised",
                    "style_fit_shadow_version_id": "supervised_shadow::selector_v20260418",
                    "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                    "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/2026-04-18_style_fit_shadow_manifest__job123.json",
                    "style_fit_shadow_trained_at": "2026-04-18T10:31:00+08:00",
                    "style_fit_shadow_status": "supervised_shadow_trained",
                    "style_fit_shadow_refreshed_at": "2026-04-18T10:31:00+08:00",
                },
            }
        },
    )
    _write_json(input_root / "stock_selection_lgbm_ranker" / "selector_manifest.json", {"timestamp": "2026-04-18T09:00:00+08:00"})
    _write_json(input_root / "style_fit_shadow_supervised" / "2026-04-18_style_fit_shadow_manifest__job123.json", {"models": []})
    _write_json(input_root / "stock_selection_quality_last.json", {"as_of_date": "2026-04-18", "generated_at": "2026-04-18T10:40:00+08:00", "status": "ok"})
    _write_json(
        input_root / "stock_selection_history" / "2026-04-18_stock_selection_by_trader.json",
        {
            "as_of_date": "2026-04-18",
            "stock_selection_by_trader": {
                "opportunistic": {
                    "selected_symbols": ["300002.SZ"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {"symbol": "300002.SZ", "score_style_fit": 0.10, "score_composite": 0.99}
                        ]
                    },
                }
            },
        },
    )

    monkeypatch.setattr(
        style_fit_shadow_report_service,
        "_load_supervised_shadow_models",
        _supervised_model_loader(
            models={"opportunistic": object()},
            manifest_path="runtime_data/style_fit_shadow_supervised/2026-04-18_style_fit_shadow_manifest__job123.json",
        ),
    )
    monkeypatch.setattr(
        style_fit_shadow_report_service,
        "_predict_supervised_style_fit_score",
        _constant_supervised_score_loader(
            score=0.81,
            raw_score=0.07,
            raw_percentile=0.81,
            model_path="models/style_fit_shadow_supervised/opportunistic.pkl",
        ),
    )

    out = generate_style_fit_shadow_report(input_root=input_root, output_root=output_root, write=False)

    opportunistic = _require_object(_require_object(out["per_trader"])["opportunistic"])
    candidate = _require_object_rows(opportunistic["top_candidates"])[0]
    assert out["style_fit_source_mode"] == "supervised"
    summary = _require_object(out["summary"])
    assert summary["style_fit_shadow_model_load_status"] == "ok"
    assert summary["style_fit_shadow_loaded_trader_count"] == 1
    assert candidate["style_fit_score_0_1"] == 0.81
    assert candidate["style_fit_raw_model_score"] == 0.07
    assert candidate["style_fit_raw_percentile"] == 0.81
    assert candidate["style_fit_bucket"] == "fit"
    assert candidate["style_fit_score_source"] == "supervised_shadow_model"
    assert candidate["style_fit_score_calibration_mode"] == "empirical_quantile_v1"
    assert "style_fit_supervised_inference" in _require_texts(candidate["reason_codes"])
    assert _require_object(opportunistic["style_fit_score_calibration_modes"])["empirical_quantile_v1"] == 1


def test_normalise_supervised_prediction_uses_trader_quantile_calibration() -> None:
    payload = style_fit_shadow_report_service._normalise_supervised_prediction_with_calibration(
        -0.10,
        score_calibration={
            "method": "empirical_quantile_v1",
            "quantiles": [0.0, 0.5, 1.0],
            "raw_scores": [-0.50, -0.20, 0.10],
        },
    )

    assert payload is not None
    assert payload["calibration_mode"] == "empirical_quantile_v1"
    assert 0.60 < float(payload["score"]) < 0.90
    assert float(payload["raw_percentile"]) == float(payload["score"])
