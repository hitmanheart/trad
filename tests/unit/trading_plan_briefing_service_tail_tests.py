"""
文件路径：tests/unit/trading_plan_briefing_service_tail_tests.py
文件名：trading_plan_briefing_service_tail_tests.py
文件职责：承接 trading_plan_briefing_service 的历史选择与 T 轨调整尾部场景测试，降低主测试文件长度。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.trading_plan_briefing_test_helpers import (
    write_distribution_adjustment_calendar,
    write_distribution_adjustment_default_plan,
    write_distribution_adjustment_dragon_tiger,
    write_distribution_adjustment_fact,
    write_json,
)
from zservices.preflight.distribution_t_track_plan_adjustment_service import (
    generate_distribution_t_track_plan_adjustment,
)
from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _require_json_dict(value: object) -> JsonDict:
    assert isinstance(value, dict)
    result: JsonDict = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


def _require_json_rows(value: object) -> JsonRows:
    assert isinstance(value, list)
    return [_require_json_dict(item) for item in value]


def test_trading_plan_briefing_prefers_matching_history_artifacts_for_as_of_date(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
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
    write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-03-05",
            "similar_days": [{"trade_date": "2026-03-04", "probability_market_top1": "wrong_latest"}],
        },
    )
    write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_history" / f"{as_of}__000001.SH__demo.json",
        {
            "status": "ok",
            "as_of_date": as_of,
            "similar_days": [{"trade_date": "2026-02-25", "probability_market_top1": "history_match"}],
        },
    )
    write_json(
        tmp_path / "runtime_data" / "test" / "market_breadth_daily_last.json",
        {
            "status": "ready",
            "as_of_date": "2026-03-05",
            "market_state_crosscheck": {"signal": "wrong_latest"},
            "no_behavior_change": True,
        },
    )
    write_json(
        tmp_path / "runtime_data" / "test" / "market_breadth_daily_history" / f"{as_of}_demo_market_breadth_daily.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "source_trade_date": as_of,
            "breadth": 0.41,
            "health_state": "weak",
            "no_behavior_change": True,
            "market_state_crosscheck": {
                "status": "ready",
                "signal": "RED",
                "risk_note": "index_up_but_sector_and_stock_down",
                "index_direction": "up",
                "sector_direction": "down",
                "stock_direction": "down",
                "no_behavior_change": True,
            },
        },
    )
    write_json(
        tmp_path / "runtime_data" / "test" / "sector_env_validation_history" / f"{as_of}_demo_sector_env_validation.json",
        {
            "status": "research_only",
            "resonance_shadow_summary": {
                "status": "ready",
                "latest": {
                    "sector_heat_resonance_score": -0.7,
                },
                "no_behavior_change": True,
            },
        },
    )
    write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "active_experience_warnings": [{"code": "wrong_latest", "summary": "不应读取 latest"}],
        },
    )
    write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_history" / f"{as_of}__demo.json",
        {
            "status": "ok",
            "as_of_date": as_of,
            "active_experience_warnings": [
                {
                    "code": "history_match",
                    "summary": "应该优先读取同日 history。",
                    "scope": "probability_market_top1=trend_up",
                    "source_lane": "real",
                    "hit_count": 1,
                    "last_hit_date": as_of,
                }
            ],
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)
    regime_similarity_hint = _require_json_dict(out["regime_similarity_hint"])
    top_similar_days = _require_json_rows(regime_similarity_hint["top_similar_days"])
    market_breadth_crosscheck = _require_json_dict(out["market_breadth_crosscheck"])
    stable_env_shadow_summary = _require_json_dict(out["stable_env_shadow_summary"])
    active_experience_warnings = _require_json_rows(out["active_experience_warnings"])
    input_sources = _require_json_dict(out["input_sources"])
    structure_intent_research_summary = _require_json_dict(out["structure_intent_research_summary"])
    theme_structure_brief = _require_json_dict(out["theme_structure_brief"])

    assert top_similar_days[0]["probability_market_top1"] == "history_match"
    assert market_breadth_crosscheck["crosscheck_signal"] == "RED"
    assert market_breadth_crosscheck["health_state"] == "weak"
    assert stable_env_shadow_summary["stable_env_shadow_hint"] == "risk_off_confirmed"
    assert active_experience_warnings[0]["code"] == "history_match"
    assert active_experience_warnings[0]["responsibility_layer"] == "cognitive_review"
    assert "market_env_regime_similarity_history" in str(input_sources["market_env_regime_similarity"])
    assert "market_breadth_daily_history" in str(input_sources["market_breadth_daily"])
    assert "review_memory_history" in str(input_sources["review_memory_last"])
    assert structure_intent_research_summary["status"] == "missing"
    assert theme_structure_brief["status"] == "missing"


def test_trading_plan_briefing_falls_back_to_latest_artifacts_when_history_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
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
    write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-03-05",
            "similar_days": [{"trade_date": "2026-03-04", "probability_market_top1": "latest_only"}],
        },
    )
    write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "as_of_date": as_of,
            "active_experience_warnings": [
                {
                    "code": "latest_only",
                    "summary": "没有同日 history 时可使用内容同日的 latest。",
                    "scope": "probability_market_top1=trend_up",
                    "source_lane": "real",
                    "hit_count": 1,
                    "last_hit_date": "2026-02-05",
                }
            ],
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)
    regime_similarity_hint = _require_json_dict(out["regime_similarity_hint"])
    top_similar_days = _require_json_rows(regime_similarity_hint["top_similar_days"])
    active_experience_warnings = _require_json_rows(out["active_experience_warnings"])
    input_sources = _require_json_dict(out["input_sources"])
    structure_intent_research_summary = _require_json_dict(out["structure_intent_research_summary"])
    theme_structure_brief = _require_json_dict(out["theme_structure_brief"])

    assert top_similar_days[0]["probability_market_top1"] == "latest_only"
    assert active_experience_warnings[0]["code"] == "latest_only"
    assert active_experience_warnings[0]["evidence_mode"] == "formal_candidate"
    assert str(input_sources["market_env_regime_similarity"]).endswith("market_env_regime_similarity_last.json")
    assert str(input_sources["review_memory_last"]).endswith("review_memory_last.json")
    assert structure_intent_research_summary["status"] == "missing"
    assert theme_structure_brief["status"] == "missing"


def test_trading_plan_briefing_reads_formal_active_default_after_t_track_adjustment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-05-30"
    plan_root = tmp_path / "reports" / "trader_plans"
    runtime_root = tmp_path / "runtime_data"

    write_distribution_adjustment_calendar(tmp_path)
    write_distribution_adjustment_dragon_tiger(tmp_path)
    write_distribution_adjustment_fact(runtime_root)
    write_distribution_adjustment_default_plan(plan_root / as_of)

    adjusted = generate_distribution_t_track_plan_adjustment(
        as_of_date=as_of,
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=tmp_path,
        usage_boundary="formal_active",
        write=True,
    )
    distribution_plan_adjustment = _require_json_dict(adjusted["distribution_plan_adjustment"])
    assert distribution_plan_adjustment["adjustment_status"] == "final_applied_formal"

    out = generate_trading_plan_briefing_report(
        as_of_date=as_of,
        write=False,
        plan_root=plan_root,
        output_root=runtime_root / "test",
    )

    assert out["status"] == "ok"
    input_sources = _require_json_dict(out["input_sources"])
    orders_summary = _require_json_dict(out["orders_summary"])
    assert str(input_sources["formal_team_plan"]).endswith(
        "reports/trader_plans/2026-05-30/trading_plan_final.json"
    )
    assert orders_summary["order_count"] == 1
    assert orders_summary["symbols_preview"] == ["300001.SZ"]
