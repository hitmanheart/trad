"""
文件路径：tests/unit/test_formal_fallback_inventory_service.py
文件名：test_formal_fallback_inventory_service.py
文件职责：验证正式链 fallback 只读清单只保留当前仍需治理或保留的面。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_type_hints

from zservices.preflight.formal_fallback_inventory_service import (
    _SURFACES,
    _scan_plan_runtime,
    _scan_source_refs,
    generate_formal_fallback_inventory,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(row) for row in value]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    return [_require_text(item) for item in value]


def test_formal_fallback_inventory_internal_contracts_are_typed() -> None:
    source_hints = get_type_hints(_scan_source_refs)
    plan_hints = get_type_hints(_scan_plan_runtime)

    assert _SURFACES[0]["surface_id"] == "account_epoch_cold_start_seed"
    assert isinstance(_SURFACES[0]["patterns"], tuple)
    assert source_hints["return"].__args__[1].__args__[0].__name__ == "SourceRefRow"
    assert plan_hints["evidence"].__args__[1].__args__[0].__name__ == "RuntimeEvidenceRow"
    assert plan_hints["return"].__name__ == "PlanRuntimeScanSummary"


def test_formal_fallback_inventory_only_emits_current_surfaces(tmp_path: Path) -> None:
    report = generate_formal_fallback_inventory(repo_root=tmp_path, scan_roots=("zservices",), write=False)

    surface_ids = {_require_text(row["surface_id"]) for row in _require_object_rows(report["surfaces"])}
    summary = _require_object(report["summary"])
    policy_counts = _require_object(summary["policy_counts"])

    assert report["facts_only"] is True
    assert surface_ids == {
        "account_epoch_cold_start_seed",
        "rl_serving_rule_fallback_blocked",
        "style_fit_missing_degraded_ranker_result_retained",
        "rl_promotion_degraded_read_metrics",
    }
    assert summary["surface_count"] == 4
    assert set(policy_counts) == {
        "not_fallback_reset_seed",
        "keep_fail_closed",
        "retired_current_epoch_missing_on_weak_evidence",
    }
    assert not (tmp_path / "runtime_data" / "formal_fallback_inventory_last.json").exists()


def test_formal_fallback_inventory_marks_rl_block_as_protective(tmp_path: Path) -> None:
    root = tmp_path
    _write_json(
        root / "reports" / "trader_plans" / "2026-06-09" / "trading_plan_stable.json",
        {
            "diagnostics": {
                "trader": {
                    "rl_serving_summary": {
                        "fallback_blocked": True,
                        "decision_source": "rl_error",
                    }
                }
            }
        },
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("zservices",), write=False)

    by_id = {_require_text(row["surface_id"]): row for row in _require_object_rows(report["surfaces"])}
    assert by_id["rl_serving_rule_fallback_blocked"]["current_runtime_triggered"] is True
    assert by_id["rl_serving_rule_fallback_blocked"]["status"] == "protective_triggered"
    assert by_id["rl_serving_rule_fallback_blocked"]["business_harm"] == "protective"


def test_formal_fallback_inventory_marks_style_fit_failfast_as_protective(tmp_path: Path) -> None:
    root = tmp_path
    _write_json(
        root / "runtime_data" / "stock_selection_by_trader.json",
        {
            "stock_selection_by_trader": {
                "stable": {
                    "diagnostics": {
                        "style_fit_formal_blend_missing_count": 3,
                        "style_fit_missing_policy": "style_fit_missing_fail_fast_for_formal_blend",
                    }
                }
            }
        },
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("zservices",), write=False)

    by_id = {_require_text(row["surface_id"]): row for row in _require_object_rows(report["surfaces"])}
    summary = _require_object(report["summary"])
    style_fit = by_id["style_fit_missing_degraded_ranker_result_retained"]
    assert style_fit["current_runtime_triggered"] is True
    assert style_fit["status"] == "protective_triggered"
    assert style_fit["business_harm"] == "protective"
    assert "style_fit_missing_degraded_ranker_result_retained" not in _require_texts(
        summary["active_triggered_surface_ids"]
    )


def test_formal_fallback_inventory_does_not_count_reset_seed_as_active_fallback(tmp_path: Path) -> None:
    root = tmp_path
    _write_json(
        root / "runtime_data" / "paper_trading_last.json",
        {
            "status": "ok",
            "run_id": "trading_reset_20260610_103732_initial_account",
            "purpose": "formal_account_epoch_initial_state",
            "window_end": "2026-06-10",
            "result": {
                "account_source": "account_epoch_initial_state",
                "portfolio_history": [
                    {
                        "date": "2026-06-10",
                        "cash": 200000.0,
                        "portfolio_value": 200000.0,
                        "positions": {},
                    }
                ],
            },
            "reasons": [],
        },
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("zservices",), write=False)

    by_id = {_require_text(row["surface_id"]): row for row in _require_object_rows(report["surfaces"])}
    summary = _require_object(report["summary"])
    seed = by_id["account_epoch_cold_start_seed"]
    assert seed["current_runtime_triggered"] is False
    assert seed["current_policy"] == "not_fallback_reset_seed"
    assert seed["status"] == "reset_seed_not_observed"
    assert "account_epoch_cold_start_seed" not in _require_texts(summary["active_triggered_surface_ids"])
    assert "account_epoch_cold_start_seed" not in _require_texts(summary["retire_first_surface_ids"])


def test_formal_fallback_inventory_flags_only_current_registry_degraded_read(tmp_path: Path) -> None:
    root = tmp_path
    _write_json(
        root / "runtime_data" / "trader_rl_incumbent_registry.json",
        {
            "schema_version": 1,
            "incumbents": {
                "stable": {
                    "summary": {
                        "approx_window_profitability_after_fee_20d_source": (
                            "trader_window_band_eval_summaries.band_20d.profitability_mean_degraded_read"
                        )
                    }
                }
            },
        },
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("zservices",), write=False)

    by_id = {_require_text(row["surface_id"]): row for row in _require_object_rows(report["surfaces"])}
    summary = _require_object(report["summary"])
    rl = by_id["rl_promotion_degraded_read_metrics"]
    assert rl["current_runtime_triggered"] is True
    assert rl["status"] == "active_triggered"
    assert "rl_promotion_degraded_read_metrics" in _require_texts(summary["active_triggered_surface_ids"])
    assert "rl_promotion_degraded_read_metrics" not in _require_texts(summary["retire_first_surface_ids"])
    evidence_samples = _require_object_rows(rl["current_runtime_evidence_samples"])
    assert evidence_samples
    sample = evidence_samples[0]
    assert sample["degraded_read_occurrences"] == 1
    assert sample["degraded_read_refs_preview"] == [
        "stable.approx_window_profitability_after_fee_20d_source="
        "trader_window_band_eval_summaries.band_20d.profitability_mean_degraded_read"
    ]
