from __future__ import annotations

from zservices.trading.trade_gate_service import TradeGateService, TradeGateServiceFactory


def test_trade_gate_factory_creates_isolated_versioned_instances() -> None:
    factory = TradeGateServiceFactory()

    preview = factory.create(gate_version_id="gate_v1_preview")
    enforce = factory.create(gate_version_id="gate_v1_enforce")

    assert preview is not enforce
    assert preview.gate_version_id == "gate_v1_preview"
    assert enforce.gate_version_id == "gate_v1_enforce"


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_trade_gate_v0_emits_facts_only() -> None:
    svc = TradeGateService()
    res = svc.decide(as_of_date="2025-01-01", trader_type="stable", selected_symbols=["A", "B"])
    evidence = _require_object(res["evidence"])
    assert res["decision"] == "PASS"
    assert res["trade_enabled"] is True
    assert res["gate_version_id"] == "gate_v0"
    assert evidence["selected_count"] == 2
    assert "signals_summary" not in evidence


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
    evidence = _require_object(res["evidence"])
    signals_summary = _require_object(evidence["signals_summary"])
    assert res["gate_version_id"] == "gate_v1_preview"
    assert evidence["trace_id"] == "t1"
    assert evidence["workflow_id"] == "wf1"
    assert signals_summary["signal_count"] == 1


def test_trade_gate_preview_emits_recommendation_when_plan_is_risk_blocked() -> None:
    svc = TradeGateService(gate_version_id="gate_v1_preview")
    res = svc.decide(
        as_of_date="2025-01-01",
        trader_type="stable",
        selected_symbols=["A"],
        plan_summary={"risk_blocked_count": 1, "plan_status_invalid": False},
    )
    evidence = _require_object(res["evidence"])
    recommendation = _require_object(evidence["recommendation"])
    assert res["decision"] == "PASS"
    assert res["trade_enabled"] is True
    assert recommendation["recommended_trade_enabled"] is False
    assert recommendation["recommended_decision"] == "BLOCK"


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
