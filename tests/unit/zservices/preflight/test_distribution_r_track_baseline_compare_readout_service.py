"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_baseline_compare_readout_service.py
文件名：test_distribution_r_track_baseline_compare_readout_service.py
文件职责：验证 R轨 baseline vs candidate 同窗对比读板的 research-only 生成与比较口径。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_r_track_baseline_compare_readout_service import (
    BASELINE_REGISTRY_PATH,
    generate_distribution_r_track_baseline_compare_readout,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _candidate_payload() -> dict[str, Any]:
    return {
        "schema_version": "distribution_r_track_isolated_training_result_readout_v1",
        "producer_version": "distribution_r_track_isolated_training_result_readout_service_v1",
        "generated_at": "2026-06-01T08:00:00Z",
        "status": "ready_for_manual_multi_trader_review",
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only/result_readout",
        "claim_boundary": "isolated_training_result_readout_only",
        "as_of_date": "2026-05-28",
        "review_summary": {
            "review_status": "ready_for_manual_multi_trader_review",
            "ready_for_manual_result_review": True,
            "ready_for_expansion_discussion": False,
            "ready_for_formal_promotion": False,
            "summary_line": "R轨首轮隔离训练已完成。",
            "blocking_reasons": [],
        },
        "first_pass_result_summary": {
            "requested_traders": ["stable", "trend"],
            "completed_traders": ["stable", "trend"],
            "failed_traders": [],
            "minimum_pass_traders": ["stable"],
            "isolation_breach_traders": [],
            "completed_trader_count": 2,
            "failed_trader_count": 0,
            "minimum_pass_trader_count": 1,
        },
        "by_trader": {
            "stable": {
                "success": True,
                "manifest_status": "completed",
                "isolation_boundary_preserved": True,
                "minimum_pass_conditions_met": True,
                "quality_gate_passed": True,
                "compare_quality_gate_passed": True,
                "promotion_decision": {"decision": "keep_incumbent"},
                "registry_write_skip_reason": "registry_write_disabled",
                "serving_model_snapshots": {"status": "skipped"},
                "seed_list": [42],
                "metrics": {
                    "profitability_after_fee": 0.20,
                    "risk_adjusted_return_mean": 0.80,
                    "max_drawdown_mean": -0.10,
                    "win_rate_mean": 0.60,
                    "turnover_cost_ratio": 0.0040,
                    "recent_horizon_window_days": 120,
                },
            },
            "trend": {
                "success": True,
                "manifest_status": "completed",
                "isolation_boundary_preserved": True,
                "minimum_pass_conditions_met": False,
                "quality_gate_passed": True,
                "compare_quality_gate_passed": False,
                "promotion_decision": {"decision": "keep_incumbent"},
                "registry_write_skip_reason": "registry_write_disabled",
                "serving_model_snapshots": {"status": "skipped"},
                "seed_list": [42],
                "metrics": {
                    "profitability_after_fee": 0.05,
                    "risk_adjusted_return_mean": 0.60,
                    "max_drawdown_mean": -0.20,
                    "win_rate_mean": 0.51,
                    "turnover_cost_ratio": 0.0070,
                    "recent_horizon_window_days": 120,
                },
            },
        },
        "must_not_read_as": ["formal_rl_promotion_decision", "formal_rl_cutover"],
        "next_actions": ["先人工看 compare_rows，再判断是否推进正式链。"],
    }


def test_generate_distribution_r_track_baseline_compare_readout_summarizes_baseline_vs_candidate(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_isolated_training_result_readout_last.json",
        _candidate_payload(),
    )
    _write_json(
        runtime_root / BASELINE_REGISTRY_PATH.name,
        {
            "schema_version": 1,
            "updated_at_utc": "2026-05-30T21:17:59.593843Z",
            "incumbents": {
                "stable": {
                    "artifact_id": "stable_incumbent",
                    "trader_type": "stable",
                    "as_of_date": "2026-05-28",
                    "summary": {
                        "profitability_after_fee": 0.10,
                        "risk_adjusted_return_mean": 0.70,
                        "max_drawdown_mean": -0.15,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0050,
                    },
                },
                "trend": {
                    "artifact_id": "trend_incumbent",
                    "trader_type": "trend",
                    "as_of_date": "2026-05-28",
                    "summary": {
                        "profitability_after_fee": 0.08,
                        "risk_adjusted_return_mean": 0.65,
                        "max_drawdown_mean": -0.18,
                        "win_rate_mean": 0.53,
                        "turnover_cost_ratio": 0.0060,
                    },
                },
            },
        },
    )

    out = generate_distribution_r_track_baseline_compare_readout(
        runtime_root=runtime_root,
        output_root=runtime_root,
        write=False,
    )

    assert out["status"] == "ready_for_manual_baseline_compare_review"
    assert out["review_summary"]["ready_for_manual_review"] is True
    assert out["summary"]["candidate_better_count"] == 1
    assert out["summary"]["candidate_worse_count"] == 1
    assert out["summary"]["all_baseline_available"] is True
    assert out["candidate_evidence_summary"]["all_four_traders_completed"] is False
    assert out["candidate_evidence_summary"]["multi_seed_ready"] is False
    assert out["candidate_evidence_summary"]["long_window_ready"] is True
    assert "candidate_multi_seed_insufficient" in out["review_summary"]["evidence_gaps"]
    assert len(out["compare_rows"]) == 2
    stable_row = out["compare_rows"][0]
    assert stable_row["trader_type"] == "stable"
    assert stable_row["verdict"] == "candidate_better"
    assert stable_row["delta_metrics"]["profitability_after_fee"] == 0.10
    trend_row = out["compare_rows"][1]
    assert trend_row["trader_type"] == "trend"
    assert trend_row["verdict"] == "candidate_worse"
    assert trend_row["baseline_source"] == BASELINE_REGISTRY_PATH.as_posix()
