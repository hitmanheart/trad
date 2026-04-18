"""
文件路径：tests/unit/test_trading_plan_briefing_service.py
文件名：test_trading_plan_briefing_service.py
文件职责：验证每日简报只读复用正式计划/选股快照，且不会把 signals 误当 orders。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_trading_plan_briefing_report_uses_orders_and_selection_snapshot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.2}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            },
            "signals": [{"symbol": "999999.SH"}],
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "market_env_trader_suggestion": {"suggestions": {"stable": {"bias": "up"}, "trend": {"bias": "up"}}},
                "team_seat_budget": {
                    "seats": {
                        "stable": {"nav_target_ratio": 0.4, "max_gross_exposure": 0.6, "max_new_risk_this_cycle": 0.1},
                        "trend": {"nav_target_ratio": 0.3, "max_gross_exposure": 0.5, "max_new_risk_this_cycle": 0.1},
                    }
                },
                "team_gate": {
                    "facts_only": True,
                    "scope": "default_team_only",
                    "weights_by_trader": {"stable": 0.55, "trend": 0.45},
                    "weights_source_mode": "offline_eval_applied_market_env_policy",
                    "market_env_bias": {"mode": "shadow", "status": "ok", "reason": "policy_has_effect_under_gates"},
                },
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json",
        {
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["600001.SH", "600002.SH"]},
                "trend": {"selected_symbols": ["600001.SH", "600003.SH"]},
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": as_of,
            "similar_days": [{"trade_date": "2026-02-25", "market_environment": "bull"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "low_conviction_or_no_valid_order",
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "market_environment=bull",
                    "source_lane": "real",
                    "hit_count": 2,
                    "last_hit_date": "2026-03-02",
                }
            ],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "position_sizing_posterior_last.json",
        {
            "generated_at": "2026-03-03T01:00:00+00:00",
            "governed": {
                "window_end_latest": as_of,
                "trader_credibility_summary": {
                    "schema_version": "trader_credibility_summary_v0",
                    "status": "ready",
                    "by_trader": {
                        "stable": {
                            "sample_count": 12,
                            "ready_horizons": 1,
                            "credibility_bucket": "credible_positive",
                        }
                    },
                },
                "regime_conditional_credibility": {
                    "status": "ready",
                    "policy": "readonly_reference_only",
                    "by_regime": {"bull": {}},
                },
                "rebalance_evidence_thresholds": {
                    "status": "readonly_diagnostic",
                    "threshold_source": "edge_lcb_positive_v0",
                    "policy": "只读诊断，不直接触发换仓、不替代 reentry/seat_budget/promotion_evidence",
                },
            },
            "diagnostics": {
                "status": "success",
                "reason": "ok",
                "ready_for_governed_enforce": True,
            },
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=True)

    assert out["status"] == "ok"
    assert out["orders_summary"]["order_count"] == 1
    assert out["orders_summary"]["symbols_preview"] == ["600001.SH"]
    assert out["governance_applied"]["status"] == "missing"
    assert out["top_picks"][0]["symbol"] == "600001.SH"
    stable_weight_source = out["team_weights"]["stable"]["weight_source_summary"]
    assert stable_weight_source["scope"] == "default_team_only"
    assert stable_weight_source["weights_source_mode"] == "offline_eval_applied_market_env_policy"
    assert stable_weight_source["team_gate_weight"] == 0.55
    assert stable_weight_source["market_env_bias_mode"] == "shadow"
    assert out["active_experience_warnings"][0]["code"] == "low_conviction_or_no_valid_order"
    assert out["active_experience_warnings"][0]["responsibility_layer"] == "upstream_selection"
    assert out["active_experience_warnings"][0]["owner_module"] == "zservices/training/stock_selection_quality_service.py"
    assert out["active_experience_warnings"][0]["evidence_mode"] == "formal_candidate"
    assert out["posterior_evidence"]["trader_credibility_summary"]["by_trader"]["stable"]["credibility_bucket"] == "credible_positive"
    assert out["posterior_evidence"]["regime_conditional_credibility"]["regime_count"] == 1
    assert out["posterior_evidence"]["rebalance_evidence_thresholds"]["threshold_source"] == "edge_lcb_positive_v0"
    assert (tmp_path / "runtime_data" / "test" / "trading_plan_brief_last.json").exists()
    assert not (tmp_path / "runtime_data" / "trading_plan_brief_last.json").exists()


def test_trading_plan_briefing_prefers_matching_history_artifacts_for_as_of_date(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {"orders": [], "total_value": 0, "status": "ok", "reason": "ready"},
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "market_env_trader_suggestion": {"suggestions": {}},
                "team_seat_budget": {"seats": {}},
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-03-05",
            "similar_days": [{"trade_date": "2026-03-04", "market_environment": "wrong_latest"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_history" / f"{as_of}__000001.SH__demo.json",
        {
            "status": "ok",
            "as_of_date": as_of,
            "similar_days": [{"trade_date": "2026-02-25", "market_environment": "history_match"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "active_experience_warnings": [{"code": "wrong_latest", "summary": "不应读取 latest"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_history" / f"{as_of}__demo.json",
        {
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "history_match",
                    "summary": "应该优先读取同日 history。",
                    "scope": "market_environment=bull",
                    "source_lane": "real",
                    "hit_count": 1,
                    "last_hit_date": as_of,
                }
            ],
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    assert out["regime_similarity_hint"]["top_similar_days"][0]["market_environment"] == "history_match"
    assert out["active_experience_warnings"][0]["code"] == "history_match"
    assert out["active_experience_warnings"][0]["responsibility_layer"] == "cognitive_review"
    assert "market_env_regime_similarity_history" in str(out["input_sources"]["market_env_regime_similarity"])
    assert "review_memory_history" in str(out["input_sources"]["review_memory_last"])


def test_trading_plan_briefing_falls_back_to_latest_artifacts_when_history_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {"orders": [], "total_value": 0, "status": "ok", "reason": "ready"},
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "market_env_trader_suggestion": {"suggestions": {}},
                "team_seat_budget": {"seats": {}},
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-03-05",
            "similar_days": [{"trade_date": "2026-03-04", "market_environment": "latest_only"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "latest_only",
                    "summary": "没有同日 history 时应回退到 latest。",
                    "scope": "market_environment=bull",
                    "source_lane": "real",
                    "hit_count": 1,
                    "last_hit_date": "2026-03-05",
                }
            ],
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    assert out["regime_similarity_hint"]["top_similar_days"][0]["market_environment"] == "latest_only"
    assert out["active_experience_warnings"][0]["code"] == "latest_only"
    assert out["active_experience_warnings"][0]["evidence_mode"] == "formal_candidate"
    assert str(out["input_sources"]["market_env_regime_similarity"]).endswith("market_env_regime_similarity_last.json")
    assert str(out["input_sources"]["review_memory_last"]).endswith("review_memory_last.json")
