"""
文件路径：tests/unit/zservices/preflight/test_rl_attribution_service.py
文件名：test_rl_attribution_service.py
文件职责：保护 RL 归因对 formal-current 与 policy_raw 研究证据通道的明确分离。
"""

from __future__ import annotations

import json
from pathlib import Path

import zservices.preflight.rl_attribution_service as service


def test_rejected_formal_channel_does_not_turn_stale_blockers_into_rl_cause() -> None:
    summary = service._build_risk_control_summary(
        formal_channel={
            "target_source": "formal_current",
            "status": "rejected",
            "facts_only": True,
        },
        raw_channel={
            "target_source": "policy_raw_seat_local",
            "status": "ok",
            "facts_only": True,
        },
        trader_type="trend",
    )

    assert summary["status"] == "unavailable"
    assert "不能判断下游兑现差异" in summary["headline"]
    assert summary["cand_minus_eq_ret"] is None
    assert summary["recommendation_decision"] == ""


def test_research_offline_eval_channel_is_used_without_becoming_formal(
    tmp_path: Path,
    monkeypatch,
) -> None:
    report_path = tmp_path / "policy_raw_offline_eval.json"
    report_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-09-18T22:20:16+00:00",
                "window_end": "2026-09-18",
                "summary": "research fair25d",
                "results": {
                    "trend__25": {
                        "trader_type": "trend",
                        "horizon": 25,
                        "window_start": "2026-08-17",
                        "window_end": "2026-09-18",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {"total_return": -0.1},
                            "execution_diagnostics": {
                                "orders": {
                                    "total": 10,
                                    "rejected": 1,
                                    "cash_constrained_partial_fill": 0,
                                }
                            },
                        },
                        "baselines": {},
                        "candidate_governed": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    def fake_channel(*, input_root: Path, target_source: str):
        del input_root
        if target_source == "policy_raw_seat_local":
            return {
                "target_source": target_source,
                "status": "ok",
                "facts_only": True,
                "offline_eval_report_path": report_path.as_posix(),
            }
        return {
            "target_source": target_source,
            "status": "rejected",
            "facts_only": True,
            "reason": "formal_current_unavailable",
        }

    monkeypatch.setattr(service, "_resolve_evidence_channel", fake_channel)
    monkeypatch.setattr(
        service,
        "build_formal_evidence_summary",
        lambda *, input_root: (
            {
                "offline_eval": None,
                "promotion_evidence": {},
                "stock_selection_quality": {},
            },
            {},
        ),
    )

    payload = service.generate_rl_attribution(
        input_root=tmp_path,
        output_root=tmp_path / "out",
        write=False,
    )

    assert payload["status"] == "partial_missing_inputs"
    assert payload["missing_inputs"] == ["stock_selection_quality"]
    assert payload["window_end"] == "2026-09-18"
    research = payload["research_evidence_summary"]
    assert research["status"] == "ok"
    assert research["source_channel"] == "policy_raw_seat_local"
    assert research["offline_eval"]["window_end"] == "2026-09-18"
    assert payload["evidence_channels"]["formal_current"]["status"] == "rejected"
    trend = payload["by_trader"]["trend"]
    assert trend["root_cause_code"] == "evidence_still_incomplete"
    assert trend["execution_quality_summary"]["status"] == "facts_only"
    assert (
        trend["execution_quality_summary"]["reason"]
        == "research_execution_facts_available"
    )
    assert (
        trend["execution_quality_summary"]["evidence_source"]
        == "research_policy_raw_seat_local"
    )
    assert "正式赚钱证据仍不足" in trend["current_claim_boundary"]
    assert "当前正式建议仍为" not in trend["current_claim_boundary"]
    assert payload["root_cause_priority"][0]["code"] == "evidence_still_incomplete"


def test_research_execution_quality_remains_facts_only(tmp_path: Path) -> None:
    report_path = tmp_path / "policy_raw_offline_eval.json"
    report_path.write_text(
        json.dumps(
            {
                "window_end": "2026-09-18",
                "results": {
                    "trend__25": {
                        "candidate": {
                            "execution_diagnostics": {
                                "orders": {
                                    "total": 10,
                                    "rejected": 2,
                                    "cash_constrained_partial_fill": 0,
                                }
                            }
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    summary = service._build_research_execution_quality_summary(
        channel={
            "target_source": "policy_raw_seat_local",
            "status": "ok",
            "facts_only": True,
            "offline_eval_report_path": report_path.as_posix(),
        },
        trader_type="trend",
    )

    assert summary["status"] == "facts_only"
    assert summary["reason"] == "research_execution_facts_available"
    assert summary["rejected_ratio"] == 0.2


def test_research_execution_quality_requires_orders_total(tmp_path: Path) -> None:
    report_path = tmp_path / "policy_raw_offline_eval.json"
    report_path.write_text(
        json.dumps(
            {
                "window_end": "2026-09-18",
                "results": {
                    "trend__25": {
                        "candidate": {
                            "execution_diagnostics": {
                                "orders": {
                                    "rejected": 0,
                                    "cash_constrained_partial_fill": 0,
                                }
                            }
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    summary = service._build_research_execution_quality_summary(
        channel={
            "target_source": "policy_raw_seat_local",
            "status": "ok",
            "facts_only": True,
            "offline_eval_report_path": report_path.as_posix(),
        },
        trader_type="trend",
    )

    assert summary["status"] == "insufficient_data"
    assert summary["reason"] == "research_orders_total_missing"


def test_current_fair25d_facts_ignore_ineligible_quality_and_stale_promotion(
    tmp_path: Path,
    monkeypatch,
) -> None:
    formal_path = tmp_path / "formal_current.json"
    raw_path = tmp_path / "policy_raw.json"
    for path, total_return, rejected in (
        (formal_path, 0.01, 0),
        (raw_path, -0.04, 1),
    ):
        path.write_text(
            json.dumps(
                {
                    "window_end": "2026-09-18",
                    "results": {
                        "trend__25": {
                            "candidate": {
                                "metrics": {"success": True, "total_return": total_return},
                                "execution_diagnostics": {
                                    "orders": {
                                        "total": 20,
                                        "rejected": rejected,
                                        "cash_constrained_partial_fill": 0,
                                    }
                                },
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    def fake_channel(*, input_root: Path, target_source: str):
        del input_root
        path = raw_path if target_source == "policy_raw_seat_local" else formal_path
        return {
            "target_source": target_source,
            "status": "ok",
            "facts_only": True,
            "offline_eval_report_path": path.as_posix(),
            "window_end": "2026-09-18",
        }

    monkeypatch.setattr(service, "_resolve_evidence_channel", fake_channel)
    monkeypatch.setattr(
        service,
        "build_formal_evidence_summary",
        lambda *, input_root: (
            {
                "offline_eval": {"window_end": "2026-09-18", "by_trader": {}},
                "promotion_evidence": {
                    "generated_at": "2026-08-15T18:40:26+00:00",
                    "recommendation": {
                        "decision": "propose_pause_and_investigate",
                        "blockers": ["paper_plan_chain_gap"],
                    },
                },
            },
            {},
        ),
    )
    (tmp_path / "stock_selection_quality_last.json").write_text(
        json.dumps(
            {
                "window_end": "2026-08-20",
                "source": "ineligible_quality",
                "metadata": {
                    "derived_readout_eligible": False,
                    "all_requested_traders_mature": False,
                    "rank_ic_unavailable_reason": "selected_top_slice_only",
                },
                "by_trader": {
                    "trend": {
                        "rank_ic_by_horizon": {
                            "20d": {"ic_ir": -0.8, "rank_ic_mean": -0.2}
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "stock_selection_quality_regime_slice_last.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-08-20",
                "slice_rows": [],
            }
        ),
        encoding="utf-8",
    )

    payload = service.generate_rl_attribution(
        input_root=tmp_path,
        output_root=tmp_path / "out",
        write=False,
    )

    trend = payload["by_trader"]["trend"]
    assert trend["selection_quality_summary"]["status"] == "missing"
    assert "落后当前窗口" in trend["selection_quality_summary"]["headline"]
    assert trend["execution_quality_summary"]["status"] == "facts_only"
    assert trend["execution_quality_summary"]["evidence_source"] == "formal_current_offline_eval"
    assert trend["execution_quality_summary"]["rejected_ratio"] == 0.0
    assert trend["risk_control_summary"]["status"] == "facts_only"
    assert "+5.00pp" in trend["risk_control_summary"]["headline"]
    assert trend["regime_slice_summary"]["status"] == "missing"
    assert trend["root_cause_code"] == "evidence_still_incomplete"
    assert "propose_pause_and_investigate" not in trend["current_claim_boundary"]


def test_regime_slice_accepts_mature_lag_instead_of_requiring_same_window_end() -> None:
    summary = service._build_regime_slice_summary(
        {
            "as_of_date": "2026-08-20",
            "slice_rows": [
                {
                    "trader_type": "trend",
                    "horizon": "20d",
                    "slice_kind": "market_env",
                    "slice_value": "up",
                    "ic_ir": 0.8,
                },
                {
                    "trader_type": "trend",
                    "horizon": "20d",
                    "slice_kind": "market_env",
                    "slice_value": "down",
                    "ic_ir": -0.8,
                },
            ],
        },
        "trend",
    )

    assert summary["status"] == "mixed"
    assert summary["best_slice"]["slice_value"] == "up"
