from __future__ import annotations

from zservices.trading.trade_gate_service import TradeGateService


def test_trade_gate_v0_emits_facts_only() -> None:
    svc = TradeGateService()
    res = svc.decide(as_of_date="2025-01-01", trader_type="stable", selected_symbols=["A", "B"])
    assert res["decision"] == "PASS"
    assert res["trade_enabled"] is True
    assert res["gate_version_id"] == "gate_v0"
    assert res["evidence"]["selected_count"] == 2
    assert "signals_summary" not in res["evidence"]


def test_trade_gate_accepts_signals_summary_for_preview_evidence() -> None:
    svc = TradeGateService(gate_version_id="gate_v1_preview")
    res = svc.decide(
        as_of_date="2025-01-01",
        trader_type="stable",
        selected_symbols=["A"],
        signals_summary={"signal_count": 1, "gross_exposure": 0.1},
        trace_id="t1",
        workflow_id="wf1",
    )
    assert res["gate_version_id"] == "gate_v1_preview"
    assert res["evidence"]["trace_id"] == "t1"
    assert res["evidence"]["workflow_id"] == "wf1"
    assert res["evidence"]["signals_summary"]["signal_count"] == 1


def test_trade_gate_preview_emits_recommendation_when_plan_is_risk_blocked() -> None:
    svc = TradeGateService(gate_version_id="gate_v1_preview")
    res = svc.decide(
        as_of_date="2025-01-01",
        trader_type="stable",
        selected_symbols=["A"],
        plan_summary={"risk_blocked_count": 1, "plan_status_invalid": False},
    )
    assert res["decision"] == "PASS"
    assert res["trade_enabled"] is True
    rec = res["evidence"]["recommendation"]
    assert rec["recommended_trade_enabled"] is False
    assert rec["recommended_decision"] == "BLOCK"


def test_trade_gate_enforce_blocks_when_plan_is_risk_blocked() -> None:
    svc = TradeGateService(gate_version_id="gate_v1_enforce")
    res = svc.decide(
        as_of_date="2025-01-01",
        trader_type="stable",
        selected_symbols=["A"],
        plan_summary={"risk_blocked_count": 1, "plan_status_invalid": False},
    )
    assert res["decision"] == "BLOCK"
    assert res["trade_enabled"] is False
