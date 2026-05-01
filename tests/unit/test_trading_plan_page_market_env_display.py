"""
文件路径：tests/unit/test_trading_plan_page_market_env_display.py
文件名：test_trading_plan_page_market_env_display.py
主要功能/职责：验证 TradingPlanPage 对 diagnostics.market_env 的展示转换：
- neutral/震荡不是“缺数据”
- 概率分布字段能透传（用于 UI 解释，而不是交易逻辑）
"""

from __future__ import annotations

import json
from pathlib import Path

from zui.pages.trading_plan_page import (
    _load_market_breadth_crosscheck_for_display,
    _load_stable_env_shadow_summary_for_display,
    _market_env_display_from_diagnostics,
)


def test_market_env_display_neutral_is_not_missing_and_keeps_probabilities() -> None:
    diagnostics = {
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
    diagnostics = {"market_env": {"status": "failed", "reason": "index_data_missing"}}
    out = _market_env_display_from_diagnostics(diagnostics)
    assert out.get("status") == "failed"
    assert out.get("environment") == "未知"


def test_market_breadth_display_prefers_brief_then_falls_back_to_latest(tmp_path: Path, monkeypatch) -> None:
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


def test_stable_env_shadow_display_prefers_brief_then_weekly(tmp_path: Path, monkeypatch) -> None:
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
