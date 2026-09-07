"""
文件路径：tests/unit/test_trading_plan_page_market_env_display.py
文件名：test_trading_plan_page_market_env_display.py
主要功能/职责：验证 TradingPlanPage 对 diagnostics.market_env 的展示转换：
- neutral/震荡不是"缺数据"
- 概率分布字段能透传（用于 UI 解释，而不是交易逻辑）
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from zui.pages.trading_plan_page import (
    TradingPlanPage,
    _build_sector_env_status_readout,
    _load_market_breadth_crosscheck_for_display,
    _load_sector_env_validation_for_display,
    _load_stable_env_shadow_summary_for_display,
    _market_env_display_from_diagnostics,
    _trading_policy_display_from_diagnostics,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_market_env_display_neutral_is_not_missing_and_keeps_probabilities() -> None:
    diagnostics: dict[str, object] = {
        "market_env": {
            "status": "success",
            "environment": "neutral",
            "volatility_state": "medium",
            "trend_direction": "sideways",
            "confidence": 0.33,
            "risk_level": "medium",
            "index_symbol": "000001.SH",
            "input_rows": 120,
            "probability_distribution": {"neutral": 0.33, "trend_up": 0.25, "trend_down": 0.2},
        }
    }
    out = _market_env_display_from_diagnostics(diagnostics)
    assert out.get("status") == "success"
    assert out.get("environment") == "震荡（无明显趋势）"
    prob = out.get("probability_distribution")
    assert isinstance(prob, dict)
    assert prob.get("neutral") == 0.33


def test_market_env_display_missing_is_unknown() -> None:
    diagnostics: dict[str, object] = {"market_env": {"status": "failed", "reason": "index_data_missing"}}
    out = _market_env_display_from_diagnostics(diagnostics)
    assert out.get("status") == "failed"
    assert out.get("environment") == "未知"


def test_trading_policy_display_reads_historical_legacy_continuation_alias() -> None:
    diagnostics: dict[str, object] = {
        "trading_policy": {
            "status": "success",
            "risk_level": "low",
            "budgets": {
                "target_cash_ratio": 0.1,
                "max_daily_turnover_buy": 0.5,
                "max_daily_turnover_sell": 0.5,
            },
            "thresholds": {"entry_delta_score": 0.0, "take_profit_ladder": []},
            "effects": {
                "take_profit_slowdown_applied_symbols": 1,
                "take_profit_slowdown_symbol_list": ["AAA"],
            },
            "continuation_shadow_v1": {
                "summary": {
                    "held_symbol_count": 3,
                    "strong_confirmed_count": 1,
                    "candidate_watch_count": 0,
                }
            },
        }
    }

    out = _trading_policy_display_from_diagnostics(diagnostics)

    assert out.get("status") == "success"
    assert out.get("risk_level_raw") == "low"
    continuation_summary = _require_object(out.get("continuation_summary"))
    assert continuation_summary.get("strong_confirmed_count") == 1
    assert out.get("continuation_summary_line") == (
        "v3.2续航摘要：held=3｜strong=1｜watch=0｜slowdown_applied=1｜symbols=AAA"
    )


def test_trading_policy_display_prefers_continuation_policy_v1_over_legacy_alias_when_both_exist() -> None:
    diagnostics: dict[str, object] = {
        "trading_policy": {
            "status": "success",
            "risk_level": "low",
            "budgets": {
                "target_cash_ratio": 0.1,
                "max_daily_turnover_buy": 0.5,
                "max_daily_turnover_sell": 0.5,
            },
            "thresholds": {"entry_delta_score": 0.0, "take_profit_ladder": []},
            "effects": {
                "take_profit_slowdown_applied_symbols": 1,
                "take_profit_slowdown_symbol_list": ["AAA"],
            },
            "continuation_policy_v1": {
                "summary": {
                    "held_symbol_count": 5,
                    "strong_confirmed_count": 2,
                    "candidate_watch_count": 1,
                }
            },
            "continuation_shadow_v1": {
                "summary": {
                    "held_symbol_count": 99,
                    "strong_confirmed_count": 98,
                    "candidate_watch_count": 97,
                }
            },
        }
    }

    out = _trading_policy_display_from_diagnostics(diagnostics)

    assert out.get("status") == "success"
    continuation_summary = _require_object(out.get("continuation_summary"))
    assert continuation_summary.get("held_symbol_count") == 5
    assert continuation_summary.get("strong_confirmed_count") == 2
    assert continuation_summary.get("candidate_watch_count") == 1
    assert out.get("continuation_summary_line") == (
        "v3.2续航摘要：held=5｜strong=2｜watch=1｜slowdown_applied=1｜symbols=AAA"
    )


def test_market_breadth_display_prefers_brief_then_falls_back_to_latest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    brief_path = tmp_path / "runtime_data" / "trading_plan_brief_last.json"
    brief_path.parent.mkdir(parents=True, exist_ok=True)
    brief_path.write_text(
        json.dumps(
            {
                "market_breadth_crosscheck": {
                    "crosscheck_signal": "YELLOW",
                    "index_direction": "up",
                    "sector_direction": "up",
                    "stock_direction": "flat",
                    "breadth": 0.527,
                    "no_behavior_change": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out = _load_market_breadth_crosscheck_for_display()

    assert out["crosscheck_signal"] == "YELLOW"
    assert out["stock_direction"] == "flat"

    brief_path.unlink()
    (tmp_path / "runtime_data" / "market_breadth_daily_last.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "as_of_date": "2026-04-30",
                "breadth": 0.42,
                "health_state": "weak",
                "no_behavior_change": True,
                "market_state_crosscheck": {
                    "status": "ready",
                    "signal": "RED",
                    "index_direction": "up",
                    "sector_direction": "down",
                    "stock_direction": "down",
                    "no_behavior_change": True,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    fallback = _load_market_breadth_crosscheck_for_display()

    assert fallback["crosscheck_signal"] == "RED"
    assert fallback["source_path"] == "runtime_data/market_breadth_daily_last.json"


def test_stable_env_shadow_display_prefers_brief_then_weekly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    brief_path = tmp_path / "runtime_data" / "trading_plan_brief_last.json"
    brief_path.parent.mkdir(parents=True, exist_ok=True)
    brief_path.write_text(
        json.dumps(
            {
                "stable_env_shadow_summary": {
                    "schema_version": "stable_env_shadow_summary_v1",
                    "stable_env_shadow_hint": "mixed_or_divergent",
                    "no_behavior_change": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out = _load_stable_env_shadow_summary_for_display()

    assert out["stable_env_shadow_hint"] == "mixed_or_divergent"
    assert out["source_path"] == "runtime_data/trading_plan_brief_last.json"

    brief_path.unlink()
    (tmp_path / "runtime_data" / "weekly_governance_review_last.json").write_text(
        json.dumps(
            {
                "results": {
                    "stable_env_shadow_summary": {
                        "schema_version": "stable_env_shadow_summary_v1",
                        "stable_env_shadow_hint": "risk_off_confirmed",
                        "no_behavior_change": True,
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    fallback = _load_stable_env_shadow_summary_for_display()

    assert fallback["stable_env_shadow_hint"] == "risk_off_confirmed"
    assert fallback["source_path"] == "runtime_data/weekly_governance_review_last.json"


def test_sector_env_validation_display_reads_research_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "runtime_data" / "sector_env_validation_last.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "status": "research_only",
                "facts_only": True,
                "summary": {
                    "ready_for_governed_reference": False,
                    "claim_boundary": "research_only_member_snapshot_proxy",
                    "member_snapshot_effective_date": "20260503",
                    "member_snapshot_proxy_window_used": True,
                },
                "resonance_shadow_summary": {
                    "status": "ready",
                    "latest": {
                        "sector_heat_resonance_score": 0.65,
                    },
                    "no_behavior_change": True,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = _load_sector_env_validation_for_display()
    out = _build_sector_env_status_readout(payload)

    assert payload["source_path"] == "runtime_data/sector_env_validation_last.json"
    assert out["status"] == "research_only"
    assert out["ready_for_governed_reference"] is False
    assert out["claim_boundary"] == "research_only_member_snapshot_proxy"
    assert out["member_snapshot_effective_date"] == "20260503"
    assert out["member_snapshot_proxy_window_used"] is True
    assert out["sector_heat_resonance_score"] == "0.65"
    assert out["sector_resonance_read_as"] == "continuous_fact_only"
    assert out["legacy_state_fields_display"] == "retired"
    assert "sector_heat_level_code" not in out
    assert "sector_heat_resonance_level_code" not in out
    assert "sector_heat_trend_phase_code" not in out
    assert "resonance_switch_count" not in out
    assert out["no_behavior_change"] is True


def test_render_plan_places_trader_candidates_after_holdings_section() -> None:
    page = TradingPlanPage()
    calls: list[str] = []

    with (
        patch("zui.pages.trading_plan_page.st.subheader"),
        patch("zui.pages.trading_plan_page.st.caption"),
        patch("zui.pages.trading_plan_page.st.markdown"),
        patch("zui.pages.trading_plan_page.st.checkbox", return_value=True),
        patch.object(page, "_render_current_holdings_vs_plan_section", side_effect=lambda _full_plan: calls.append("holdings")),
        patch.object(page, "_render_team_gate_weight_strategy", side_effect=lambda _full_plan: calls.append("fair25d")),
        patch.object(page, "_render_ai_trading_decision_comparison", side_effect=lambda _full_plan: calls.append("ai")),
        patch.object(page, "_render_trader_top3_candidates_summary", side_effect=lambda **_kwargs: calls.append("candidates")),
        patch.object(page, "_render_opening_overview", side_effect=lambda **_kwargs: calls.append("overview")),
        patch.object(page, "_render_distribution_plan_adjustment_summary", side_effect=lambda **_kwargs: calls.append("adjustment")),
        patch.object(page, "_render_pending_research_sections", side_effect=lambda **_kwargs: calls.append("research")),
        patch.object(page, "_render_plan_detail_sections", side_effect=lambda _full_plan: calls.append("details")),
        patch("zui.pages.trading_plan_page._load_market_breadth_crosscheck_for_display", return_value={}),
        patch("zui.pages.trading_plan_page._load_stable_env_shadow_summary_for_display", return_value={}),
        patch("zui.pages.trading_plan_page._load_sector_env_validation_for_display", return_value={}),
    ):
        page._render_plan({"date": "2026-06-26", "display_date": "2026-06-29", "generated_at": "2026-06-29T04:45:46+00:00"})

    # 候选摘要现在由持仓/计划区在正式成交之前渲染；该测试替换了整个持仓区，
    # 因而这里只验证低优先级区的主页面调用顺序。
    assert calls == ["holdings", "fair25d", "ai", "overview", "adjustment", "research", "details"]
