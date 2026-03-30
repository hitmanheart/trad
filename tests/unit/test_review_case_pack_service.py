"""
文件路径：tests/unit/test_review_case_pack_service.py
文件名：test_review_case_pack_service.py
文件职责：验证统一复盘案卷只读聚合多份 SSOT，并把结论收口到固定 7 大区块。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.review_case_pack_service import generate_review_case_pack_report


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_review_case_pack_report_aggregates_existing_ssot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {"orders": [], "status": "ok", "reason": "no_signal"},
            "trade_gate": {"trade_enabled": False, "reason": "risk_blocked"},
            "diagnostics": {
                "market_env": {"environment": "bear"},
                "executable_orders": {"status": "skipped"},
                "team_account_exposure": {"status": "warn"},
                "contract_validation": {"status": "ok"},
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_brief_last.json", {"team_weights": {"stable": {"nav_target_ratio": 0.4}}, "orders_summary": {"order_count": 0}, "top_picks": []})
    _write_json(tmp_path / "runtime_data" / "market_env_regime_similarity_last.json", {"similar_days": [{"trade_date": "2026-02-01", "market_risk_level": "high", "market_environment": "bear"}]})
    _write_json(
        tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json",
        {
            "window_end": as_of,
            "summary": "offline_eval_ready",
            "results": {
                "stable__20": {
                    "trader_type": "stable",
                    "plan_coverage_ratio": 0.9,
                    "candidate": {"total_return": -0.01, "max_drawdown": -0.05},
                    "candidate_governed": {"total_return": -0.02, "max_drawdown": -0.03},
                }
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold", "status": "warn"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "warn", "reason": "coverage_low", "summary": {"portfolio_days": 10}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {"action_items": ["keep_guard"], "trader_style_snapshot": {"stable": "defensive"}}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_last.json", {"window_end": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json", {"batch_as_of_date": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "tmp" / "rl_learning_fields_shadow_report_last.json", {"as_of_date": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "score_return_calibration_last.json", {"window_end": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "position_sizing_posterior_last.json", {"as_of_date": as_of, "status": "ok"})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="paper", write=True)

    assert out["status"] == "ok"
    assert out["case_meta"]["source_lane"] == "paper"
    assert "market_plan_summary" in out
    assert "selected_targets_summary" in out
    assert "realized_outcome_summary" in out
    assert any(item["code"] == "trade_gate_blocked" for item in out["local_hypothesis_candidates"])
    appendix = out["governance_summary"]["analysis_appendix_references"]
    appendix_keys = {str(item["key"]) for item in appendix}
    assert appendix_keys == {
        "paper_trading_last",
        "rl_training_homogeneity",
        "rl_learning_fields_shadow_report",
        "score_return_calibration",
        "position_sizing_posterior",
    }
    assert out["governance_summary"]["analysis_appendix_missing"] == []
    assert (tmp_path / "runtime_data" / "test" / "review" / "review_case_pack_last.json").exists()


def test_review_case_pack_report_marks_missing_analysis_appendix_assets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-04"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {"orders": [], "status": "ok", "reason": "no_signal"},
            "trade_gate": {"trade_enabled": True, "reason": ""},
            "diagnostics": {
                "market_env": {"environment": "bull"},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
                "contract_validation": {"status": "ok"},
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 3}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {}})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    assert out["governance_summary"]["analysis_appendix_references"] == []
    assert out["governance_summary"]["analysis_appendix_missing"] == [
        "paper_trading_last",
        "rl_training_homogeneity",
        "rl_learning_fields_shadow_report",
        "score_return_calibration",
        "position_sizing_posterior",
    ]
