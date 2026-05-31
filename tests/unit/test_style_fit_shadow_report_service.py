"""
文件路径：tests/unit/test_style_fit_shadow_report_service.py
文件名：test_style_fit_shadow_report_service.py
文件职责：保护 style_fit 影子读板服务的最小契约，避免误接入正式排序或丢失 trader 风格差异证据。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight import style_fit_shadow_report_service
from zservices.preflight.style_fit_shadow_report_service import generate_style_fit_shadow_report


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
        input_root / "tmp" / "structure_intent_report_last.json",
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
                        "sample_rows_preview": [
                            {
                                "trade_date": "2026-04-16",
                                "symbol": "600001.SH",
                                "structure_label": "pullback_continuation",
                                "risk_flags": [],
                                "context_tags": ["trend_resume"],
                                "label_confidence": 0.81,
                                "score_confidence": 0.76,
                                "rule_support_count": 3,
                                "rule_conflict_count": 0,
                                "structure_scores": {
                                    "pullback_quality": 0.72,
                                    "startup_strength": 0.41,
                                    "distribution_risk_score": 0.18,
                                    "breakdown_risk_score": 0.09,
                                },
                            },
                            {
                                "trade_date": "2026-04-16",
                                "symbol": "300002.SZ",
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
                        ],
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
    assert out["summary"]["fit_trader_count"] == 2
    assert out["summary"]["mismatch_trader_count"] == 1
    assert out["summary"]["selector_version_id"] == "selector_v20260416"
    assert out["summary"]["style_fit_source_mode"] == "supervised"
    assert out["summary"]["style_fit_shadow_version_id"] == "supervised_shadow::selector_v20260416"
    assert out["source_refs"]["selector_manifest"] == "runtime_data/stock_selection_lgbm_ranker/2026-04-16_lgbm_ranker_manifest__job_shadow.json"
    stable = out["per_trader"]["stable"]
    assert stable["status"] == "ok"
    assert stable["feature_scope_by_trader_ref"] == "shared_scope_all_traders"
    assert stable["feature_scope_signature_by_trader_ref"] == "shared_scope_all_traders"
    assert stable["effective_feature_cols"] == ["feat_stable", "feat_shared"]
    assert stable["style_fit_bucket"] == "fit"
    assert stable["formal_use_allowed"] is False
    assert stable["top_candidates"][0]["style_fit_bucket"] == "fit"
    assert stable["top_candidates"][0]["source_refs"]["feature_scope_signature_by_trader_ref"] == "shared_scope_all_traders"
    assert "structure_intent_label" not in stable["top_candidates"][0]
    assert stable["top_candidates"][1]["structure_intent_label"] == "pullback_continuation"
    assert stable["top_candidates"][1]["structure_intent_pullback_quality"] == 0.66
    assert stable["top_candidates"][0]["structure_intent_candidate_readout"] == "insufficient_structure_evidence"
    assert stable["top_candidates"][1]["structure_intent_candidate_readout"] == "pullback_confirmed"
    assert stable["top_candidates"][1]["structure_intent_research_only"] is True
    assert stable["top_candidates"][1]["structure_intent_formal_use_allowed"] is False
    assert "structure_intent_available" in stable["top_candidates"][1]["reason_codes"]
    assert "structure_pullback_quality_high" in stable["top_candidates"][1]["reason_codes"]
    assert "structure_candidate_readout_pullback_confirmed" in stable["top_candidates"][1]["reason_codes"]
    assert stable["top_candidates"][0]["source_refs"]["stock_selection_snapshot"].endswith("2026-04-16_stock_selection_by_trader.json")
    assert stable["top_candidates"][0]["formal_use_allowed"] is False
    assert stable["structure_candidate_readout_counts"]["pullback_confirmed"] == 1
    assert stable["structure_candidate_readout_counts"]["insufficient_structure_evidence"] == 1
    trend = out["per_trader"]["trend"]
    assert trend["feature_scope_by_trader_ref"] == "trend_scope_v2"
    assert trend["feature_scope_signature_by_trader_ref"] == "trend_scope_v2_sig"
    assert trend["effective_feature_cols"] == ["feat_trend", "feat_shared"]
    assert trend["style_fit_bucket"] == "fit"
    assert out["per_trader"]["opportunistic"]["style_fit_bucket"] == "mismatch"
    assert out["per_trader"]["opportunistic"]["top_candidates"][0]["structure_intent_distribution_risk_score"] == 0.69
    assert out["per_trader"]["opportunistic"]["top_candidates"][0]["structure_intent_candidate_readout"] == "mixed_structure"
    assert "structure_distribution_risk_high" in out["per_trader"]["opportunistic"]["top_candidates"][0]["reason_codes"]
    assert "structure_candidate_readout_mixed_structure" in out["per_trader"]["opportunistic"]["top_candidates"][0]["reason_codes"]
    assert out["per_trader"]["explorer"]["style_fit_bucket"] == "neutral"
    assert out["recent_history_summary"]["per_trader"]["stable"]["sample_count"] == 2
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
    assert out["summary"]["available_trader_count"] == 0
    assert out["per_trader"]["stable"]["status"] == "missing_style_fit_diag"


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
    assert out["style_fit_shadow_version_id"] == "supervised_shadow::selector_v20260418"
    assert out["style_fit_shadow_label_version"] == "style_fit_shadow_label_trader_aligned_v1"
    assert out["style_fit_shadow_artifact_path"] == "runtime_data/style_fit_shadow_supervised/2026-04-18_style_fit_shadow_manifest__job123.json"
    assert out["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert out["summary"]["style_fit_source_mode"] == "supervised"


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

    candidate = out["per_trader"]["opportunistic"]["top_candidates"][0]
    assert out["style_fit_source_mode"] == "supervised"
    assert out["summary"]["style_fit_shadow_model_load_status"] == "ok"
    assert out["summary"]["style_fit_shadow_loaded_trader_count"] == 1
    assert candidate["style_fit_score_0_1"] == 0.81
    assert candidate["style_fit_raw_model_score"] == 0.07
    assert candidate["style_fit_raw_percentile"] == 0.81
    assert candidate["style_fit_bucket"] == "fit"
    assert candidate["style_fit_score_source"] == "supervised_shadow_model"
    assert candidate["style_fit_score_calibration_mode"] == "empirical_quantile_v1"
    assert "style_fit_supervised_inference" in candidate["reason_codes"]
    assert out["per_trader"]["opportunistic"]["style_fit_score_calibration_modes"]["empirical_quantile_v1"] == 1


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
