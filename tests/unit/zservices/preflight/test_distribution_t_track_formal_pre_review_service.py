"""
文件路径：tests/unit/zservices/preflight/test_distribution_t_track_formal_pre_review_service.py
文件名：test_distribution_t_track_formal_pre_review_service.py
文件职责：验证 `P3-M1` 的 T轨 formal pre-review 只读聚合逻辑与边界。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

from zservices.preflight import distribution_t_track_formal_pre_review_service
from zservices.preflight.distribution_t_track_formal_pre_review_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    build_distribution_t_track_formal_pre_review_summary,
    generate_distribution_t_track_formal_pre_review,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_distribution_t_track_formal_pre_review_keeps_typed_readout_boundaries() -> None:
    generate_hints = get_type_hints(generate_distribution_t_track_formal_pre_review)
    summary_hints = get_type_hints(build_distribution_t_track_formal_pre_review_summary)
    assert (
        generate_hints["return"]
        is distribution_t_track_formal_pre_review_service.DistributionTTrackFormalPreReviewPayload
    )
    assert (
        summary_hints["return"]
        is distribution_t_track_formal_pre_review_service.DistributionTTrackPreReviewSummary
    )


def _baseline_plan() -> dict[str, Any]:
    return {
        "plan_metadata": {
            "as_of_date": "2026-05-30",
            "trader_type": "default",
            "generated_at": "2026-05-29T17:30:00+08:00",
            "generator_id": "demo:baseline",
            "plan_type": "official",
        },
        "trading_plan": {
            "orders": [
                {
                    "symbol": "002407.SZ",
                    "action": "buy",
                    "action_type": "buy",
                    "quantity": 100,
                    "price": 20.0,
                    "value": 2000.0,
                    "owner_trader": "trend",
                    "seat_id": "trend",
                    "policy_scope": "seat",
                }
            ],
            "status": "success",
            "total_value": 2000.0,
            "source": "signal_converter",
        },
        "signals": [
            {
                "symbol": "688347.SH",
                "target_position": 0.5,
                "current_position": 0.5,
                "delta_target_position": 0.0,
                "local_intended_target_position_before_position_sizing": 0.5,
                "reasoning": "baseline held",
                "has_position": True,
                "owner_trader": "trend",
                "seat_id": "trend",
                "seat_action_mode": "held_keep",
                "cash_reserve_ratio_hint": 0.05,
                "current_symbol_position": {
                    "symbol": "688347.SH",
                    "owner_trader": "trend",
                    "seat_id": "trend",
                    "shares_total": 100.0,
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 50.0,
                    "has_position": True,
                },
            },
            {
                "symbol": "002407.SZ",
                "target_position": 0.3,
                "current_position": 0.0,
                "delta_target_position": 0.3,
                "local_intended_target_position_before_position_sizing": 0.3,
                "reasoning": "baseline candidate",
                "has_position": False,
                "owner_trader": "trend",
                "seat_id": "trend",
                "seat_action_mode": "active_buy",
                "cash_reserve_ratio_hint": 0.05,
            },
        ],
    }


def _fact_payload() -> dict[str, Any]:
    return {
        "schema_version": "distribution_risk_fact_report_v1",
        "producer_version": "distribution_risk_fact_service_v1",
        "generated_at": "2026-05-30T00:30:00Z",
        "status": "ready",
        "as_of_date": "2026-05-29",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "fact_map": {
            "688347.SH": {
                "schema_version": "distribution_risk_fact_v1",
                "as_of_date": "2026-05-29",
                "ts_code": "688347.SH",
                "risk_score": 78.0,
                "risk_level": "high",
                "confidence_score": 0.8,
                "confidence_level": "high",
                "structure_distribution_risk_score": 78.0,
                "dragon_tiger_sell_pressure_score": None,
                "market_confirmation_score": None,
                "hit_reasons": ["structure_distribution_risk_high"],
                "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                "data_freshness": 0,
                "usage_boundary": "research_only",
                "metadata": {},
            },
            "002407.SZ": {
                "schema_version": "distribution_risk_fact_v1",
                "as_of_date": "2026-05-29",
                "ts_code": "002407.SZ",
                "risk_score": 92.0,
                "risk_level": "critical",
                "confidence_score": 0.9,
                "confidence_level": "high",
                "structure_distribution_risk_score": 92.0,
                "dragon_tiger_sell_pressure_score": None,
                "market_confirmation_score": None,
                "hit_reasons": ["structure_distribution_risk_critical"],
                "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                "data_freshness": 0,
                "usage_boundary": "research_only",
                "metadata": {},
            },
        },
    }


def _write_calendar(repo_root: Path) -> None:
    _write_text(
        repo_root / "trad_data" / "unified" / "trading_calendar.csv",
        "cal_date,is_open\n20260529,1\n20260530,1\n",
    )


def _write_dragon_tiger_snapshot(repo_root: Path) -> None:
    header = "trade_date,ts_code,name,close,pct_change,turnover_rate,amount,l_sell,l_buy,l_amount,net_amount,net_rate,amount_rate,float_values,reason\n"
    row = "2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n"
    _write_text(
        repo_root / "trad_data" / "unified" / "raw" / "dragon_tiger" / "20260529_dragon_tiger.csv",
        header + row,
    )


def test_generate_distribution_t_track_formal_pre_review_marks_manual_formal_candidate_ready(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    as_of = "2026-05-30"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(repo_root)
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / as_of / "trading_plan_baseline.json", _baseline_plan())
    _write_json(
        runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "track_reviews": {
                "t_track": {
                    "promotion_view": "long_window_positive_but_still_research_only",
                    "summary_line": "T轨已具备 120 窗以上的正向长窗 research-only 证据，可进入正式化前复核。",
                    "key_metrics": {
                        "replayed_window_count": 120,
                        "actionable_window_count": 15,
                        "delta_plan_return_5d_proxy_mean": 0.01,
                    },
                }
            },
        },
    )

    out = generate_distribution_t_track_formal_pre_review(
        as_of_date=as_of,
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        output_root=runtime_root / "research" / "distribution_t_track",
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["review_summary"]["review_status"] == "ready_for_manual_formal_candidate_review"
    assert out["review_summary"]["recommended_usage_boundary"] == "formal_candidate"
    assert out["review_summary"]["formal_candidate_ready"] is True
    assert out["review_summary"]["formal_active_ready"] is False
    assert "09:00 scheduler-only formal_active 自动入口已固定接线" in out["review_summary"]["summary_line"]
    assert out["readiness_checks"]["formal_candidate_preview"]["baseline_kept_as_adopted_formal"] is True
    assert out["readiness_checks"]["formal_candidate_preview"]["distribution_risk_fact_path"].endswith(
        "runtime_data/distribution_risk_fact_last.json"
    )
    assert out["readiness_checks"]["formal_candidate_preview"]["distribution_risk_fact_snapshot_path"] == ""
    assert out["readiness_checks"]["formal_active_preview"]["status"] == "ready"
    assert out["readiness_checks"]["formal_active_scheduler_path"]["status"] == "wired_scheduler_only_formal_active"
    assert out["readiness_checks"]["formal_active_scheduler_path"]["job_id"] == "distribution_t_track_pre_open_adjustment"
    assert (runtime_root / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json").exists()
    assert any((runtime_root / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_history").glob("*.json"))


def test_generate_distribution_t_track_formal_pre_review_stays_research_only_when_phase5_not_positive(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    as_of = "2026-05-30"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(repo_root)
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / as_of / "trading_plan_baseline.json", _baseline_plan())
    _write_json(
        runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "track_reviews": {
                "t_track": {
                    "promotion_view": "positive_research_signal_but_sample_thin",
                    "summary_line": "T轨方向为正，但样本仍薄。",
                    "key_metrics": {
                        "replayed_window_count": 20,
                        "actionable_window_count": 3,
                        "delta_plan_return_5d_proxy_mean": 0.01,
                    },
                }
            },
        },
    )

    out = generate_distribution_t_track_formal_pre_review(
        as_of_date=as_of,
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        output_root=runtime_root / "research" / "distribution_t_track",
        write=False,
    )

    assert out["review_summary"]["review_status"] == "stay_research_only"
    assert out["review_summary"]["recommended_usage_boundary"] == "research_only"
    blockers = set(out["review_summary"]["blocking_reasons"])
    assert "t_track_long_window_not_positive" in blockers
    assert "t_track_replayed_window_count_below_threshold" in blockers
    assert "t_track_actionable_window_count_below_threshold" in blockers
