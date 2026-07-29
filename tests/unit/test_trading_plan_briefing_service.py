"""
文件路径：tests/unit/test_trading_plan_briefing_service.py
文件名：test_trading_plan_briefing_service.py
文件职责：验证每日简报只读复用正式计划/选股快照，且不会把 signals 误当 orders。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from share.utils.structure_intent_runtime_resolver import FULLSCOPE_RELATIVE_PATH
from tests.unit.trading_plan_briefing_test_helpers import (
    effective_scores_bounded_transfer_review_payload,
    write_json,
)
from zservices.preflight.structure_intent_phase1a_probe_service import OUT_MANIFEST_LAST
from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report


def _required_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _required_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _required_dict_rows(value: object) -> list[dict[str, object]]:
    rows = _required_list(value)
    assert all(isinstance(row, dict) for row in rows)
    return [row for row in rows if isinstance(row, dict)]




def test_trading_plan_briefing_input_sources_expose_governed_final_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.2}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            }
        },
    )
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_governed_final.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.18}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            }
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    input_sources = _required_dict(out["input_sources"])
    assert str(input_sources["trading_plan_governed_final"]).endswith(
        f"reports/trader_plans/{as_of}/trading_plan_governed_final.json"
    )
    assert "trading_plan_governed_default" not in input_sources


def test_trading_plan_briefing_report_reads_current_final_only_formal_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-06-18"
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.2}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            },
            "signals": [],
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
                "position_sizing": {
                    "mode_effective": "market_regime_position_overlay_v1",
                    "apply_mode_effective": "enforce",
                    "status": "success",
                    "reason": "ok",
                    "formal_boundary": {
                        "status": "active",
                        "behavior_scope_effective": "cap_shrink_fail_closed_only",
                        "no_amplify_above_baseline": True,
                    },
                },
                "exit_policy": {
                    "apply_mode_effective": "off",
                    "status": "off",
                    "effects": {"changed_symbols_count": 0},
                },
            },
        },
    )
    write_json(
        tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json",
        {"stock_selection_by_trader": {}},
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    assert out["status"] == "ok"
    input_sources = _required_dict(out["input_sources"])
    assert str(input_sources["formal_team_plan"]).endswith(f"reports/trader_plans/{as_of}/trading_plan_final.json")
    assert input_sources["formal_team_plan_role"] == "final"
    assert "当前正式计划" in str(input_sources["formal_team_plan_label"] or "")
