"""
文件路径：tests/unit/test_style_fit_shadow_report_service.py
文件名：test_style_fit_shadow_report_service.py
文件职责：保护 style_fit 影子读板服务的最小契约，避免误接入正式排序或丢失 trader 风格差异证据。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.style_fit_shadow_report_service import generate_style_fit_shadow_report


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_style_fit_shadow_report_reads_latest_snapshot_and_writes_history(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root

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
                    "style_fit_source_mode": "heuristic",
                    "style_fit_shadow_version_id": "heuristic_shadow::selector_v20260416",
                    "style_fit_shadow_label_version": "style_fit_shadow_label_heuristic_v0",
                    "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
                    "style_fit_shadow_trained_at": "2026-04-16T21:31:16+00:00",
                    "style_fit_shadow_status": "heuristic_shadow_bound",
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
        input_root / "stock_selection_history" / "2026-04-15_stock_selection_by_trader.json",
        {
            "as_of_date": "2026-04-15",
            "stock_selection_by_trader": {
                "stable": {"diagnostics": {"top_candidate_diagnostics": [{"symbol": "600001.SH", "score_style_fit": 0.51, "score_composite": 0.2}]}}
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
                            {"symbol": "600001.SH", "score_style_fit": 0.82, "score_composite": 0.91},
                            {"symbol": "600002.SH", "score_style_fit": 0.74, "score_composite": 0.88},
                        ]
                    },
                },
                "trend": {
                    "selected_symbols": ["300001.SZ"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {"symbol": "300001.SZ", "score_style_fit": 0.68, "score_composite": 0.95}
                        ]
                    },
                },
                "opportunistic": {
                    "selected_symbols": ["300002.SZ"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {"symbol": "300002.SZ", "score_style_fit": 0.33, "score_composite": 0.99}
                        ]
                    },
                },
                "explorer": {
                    "selected_symbols": ["300003.SZ"],
                    "diagnostics": {
                        "top_candidate_diagnostics": [
                            {"symbol": "300003.SZ", "score_style_fit": 0.47, "score_composite": 0.76}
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
    assert out["style_fit_source_mode"] == "heuristic"
    assert out["style_fit_shadow_version_id"] == "heuristic_shadow::selector_v20260416"
    assert out["style_fit_shadow_label_version"] == "style_fit_shadow_label_heuristic_v0"
    assert out["style_fit_shadow_artifact_path"] == "runtime_data/tmp/style_fit_shadow_report_last.json"
    assert out["style_fit_shadow_status"] == "heuristic_shadow_bound"
    assert out["style_fit_shadow_refreshed_at"] == "2026-04-16T21:35:00+00:00"
    assert out["stock_selector_version_id"] == "selector_v20260416"
    assert out["source_manifest_path"] == "runtime_data/stock_selection_lgbm_ranker/2026-04-16_lgbm_ranker_manifest__job_shadow.json"
    assert out["producer_task_type"] == "style_fit_shadow_report_refresh"
    assert out["producer_trace_id"] == "style_fit_shadow_report_refresh::2026-04-16::selector_v20260416"
    assert out["summary"]["fit_trader_count"] == 2
    assert out["summary"]["mismatch_trader_count"] == 1
    assert out["summary"]["selector_version_id"] == "selector_v20260416"
    assert out["summary"]["style_fit_source_mode"] == "heuristic"
    assert out["summary"]["style_fit_shadow_version_id"] == "heuristic_shadow::selector_v20260416"
    assert out["source_refs"]["selector_manifest"] == "runtime_data/stock_selection_lgbm_ranker/2026-04-16_lgbm_ranker_manifest__job_shadow.json"
    stable = out["per_trader"]["stable"]
    assert stable["status"] == "ok"
    assert stable["feature_scope_by_trader_ref"] == "shared_scope_all_traders"
    assert stable["style_fit_bucket"] == "fit"
    assert stable["formal_use_allowed"] is False
    assert stable["top_candidates"][0]["style_fit_bucket"] == "fit"
    assert stable["top_candidates"][0]["source_refs"]["stock_selection_snapshot"].endswith("2026-04-16_stock_selection_by_trader.json")
    assert stable["top_candidates"][0]["formal_use_allowed"] is False
    trend = out["per_trader"]["trend"]
    assert trend["feature_scope_by_trader_ref"] == "trend_scope_v2"
    assert trend["style_fit_bucket"] == "fit"
    assert out["per_trader"]["opportunistic"]["style_fit_bucket"] == "mismatch"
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
    assert out["style_fit_source_mode"] == "heuristic"
    assert out["style_fit_shadow_version_id"] == "heuristic_shadow::unknown_selector"
    assert out["summary"]["available_trader_count"] == 0
    assert out["per_trader"]["stable"]["status"] == "missing_style_fit_diag"
