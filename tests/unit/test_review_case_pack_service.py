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
    _write_json(
        tmp_path / "runtime_data" / "weekly_governance_review_last.json",
        {
            "results": {
                "action_items": ["keep_guard"],
                "trader_style_snapshot": {"stable": "defensive"},
                "market_env_validation": {
                    "summary": {
                        "as_of_date_max": as_of,
                        "semantic_agreement_rate_mean": 0.31,
                        "turn_capture_rate_mean": 0.22,
                        "low_confidence_rate_mean": 0.61,
                        "low_confidence_harmful_rate_mean": 0.28,
                        "calibrated_low_confidence_rate_mean": 0.19,
                        "confidence_ece_proxy_mean": 0.07,
                        "confidence_overconfidence_rate_mean": 0.02,
                        "confidence_underconfidence_rate_mean": 0.11,
                        "multi_index_divergence_rate_mean": 0.13,
                    }
                },
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "market_env_validation_last.json",
        {
            "generated_at_utc": "2026-03-03T10:00:00+00:00",
            "inputs": {
                "daily_facts_pointer_path": "runtime_data/market_env_daily_facts_last.json",
                "daily_facts_model_version_id": "market_env_demo_v5",
                "feature_contract": {
                    "feature_profile": "index_core_v5",
                    "model_feature_count": 16,
                    "model_version_id": "market_env_demo_v5",
                },
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "paper_trading_last.json", {"window_end": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json", {"batch_as_of_date": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "tmp" / "rl_learning_fields_shadow_report_last.json", {"as_of_date": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "tmp" / "style_fit_shadow_report_last.json", {"as_of_date": as_of, "status": "ok"})
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_action_score_report_last.json",
        {
            "as_of_date": as_of,
            "status": "ok",
            "formal_use_allowed": False,
            "summary": {"held_action_count": 3},
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "held_action_count": 3,
                    "action_hint_counts": {"reduce": 1, "exit": 1, "keep": 0, "add_candidate": 0},
                }
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "as_of_date": as_of,
            "status": "ok",
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "summary": {"headline": "扫描 10 个交易日，held 动作 3 条，同向候选 1 条"},
        },
    )
    _write_json(tmp_path / "runtime_data" / "score_return_calibration_last.json", {"window_end": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "position_sizing_posterior_last.json", {"as_of_date": as_of, "status": "ok"})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="paper", write=True)

    assert out["status"] == "ok"
    assert out["case_meta"]["source_lane"] == "paper"
    assert "market_plan_summary" in out
    assert "selected_targets_summary" in out
    assert "realized_outcome_summary" in out
    assert any(item["code"] == "trade_gate_blocked" for item in out["local_hypothesis_candidates"])
    assert any(item["code"] == "held_positions_reduce_exit_pressure" for item in out["local_hypothesis_candidates"])
    appendix = out["governance_summary"]["analysis_appendix_references"]
    appendix_keys = {str(item["key"]) for item in appendix}
    assert appendix_keys == {
        "paper_trading_last",
        "rl_training_homogeneity",
        "rl_learning_fields_shadow_report",
        "style_fit_shadow_report",
        "held_action_score_report",
        "held_action_formal_candidate_evidence",
        "score_return_calibration",
        "position_sizing_posterior",
    }
    assert out["governance_summary"]["cloud_review_focus_order"] == [
        "formal_evaluation",
        "upstream_selection",
        "posterior_sizing",
        "team_gate",
        "execution_constraints",
        "cognitive_review",
    ]
    assert out["governance_summary"]["responsibility_split_summary"][0]["responsibility_layer"] == "formal_evaluation"
    appendix_meta = {str(item["key"]): item for item in appendix}
    assert appendix_meta["position_sizing_posterior"]["owner_layer"] == "posterior_sizing"
    assert appendix_meta["position_sizing_posterior"]["owner_module"] == "zservices/trading/position_sizing_posterior_service.py"
    assert appendix_meta["position_sizing_posterior"]["rl_feedback_policy"] == "readonly_reference_only"
    assert appendix_meta["style_fit_shadow_report"]["owner_layer"] == "upstream_selection"
    assert appendix_meta["style_fit_shadow_report"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["held_action_score_report"]["owner_module"] == "zservices/preflight/held_action_score_report_service.py"
    assert appendix_meta["held_action_score_report"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["held_action_formal_candidate_evidence"]["owner_module"] == "zservices/preflight/held_action_formal_candidate_evidence_service.py"
    assert appendix_meta["held_action_formal_candidate_evidence"]["rl_feedback_policy"] == "forbid_direct_feedback"
    current_market_env_governance = out["governance_summary"]["current_market_env_governance_summary"]
    assert current_market_env_governance["scope"] == "current_governance_fact"
    assert current_market_env_governance["feature_profile"] == "index_core_v5"
    assert current_market_env_governance["model_feature_count"] == 16
    assert current_market_env_governance["model_version_id"] == "market_env_demo_v5"
    assert current_market_env_governance["metrics"]["semantic_agreement_rate_mean"] == 0.31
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

    assert out["governance_summary"]["current_market_env_governance_summary"] == {}
    assert out["governance_summary"]["cloud_review_focus_order"][-1] == "cognitive_review"
    assert out["governance_summary"]["analysis_appendix_references"] == []
    assert out["governance_summary"]["analysis_appendix_missing"] == [
        "paper_trading_last",
        "rl_training_homogeneity",
        "rl_learning_fields_shadow_report",
        "style_fit_shadow_report",
        "held_action_score_report",
        "held_action_formal_candidate_evidence",
        "score_return_calibration",
        "position_sizing_posterior",
    ]


def test_review_case_pack_report_distinguishes_risk_blocked_no_order_from_low_conviction(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-04-10"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {"orders": [], "status": "no_signals", "reason": "no_trader_signals"},
            "trade_gate": {"trade_enabled": True, "reason": ""},
            "diagnostics": {
                "risk_hard_limits": {"status": "risk_blocked"},
            },
            "trader_evidence": {
                "team_seat_budget_feedback_by_trader": {
                    "stable": {
                        "constraints_applied": ["global_risk_blocked", "no_owned_signals_today"],
                        "evidence_source_summary": {"risk_hard_limits_status": "risk_blocked"},
                    }
                }
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 3}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {}})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    codes = [str(item.get("code") or "") for item in out["local_hypothesis_candidates"]]
    assert "risk_hard_limits_blocked_no_order" in codes
    assert "low_conviction_or_no_valid_order" not in codes
