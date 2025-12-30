"""TradeGate service (门禁事实输出，最小实现).

注意：该实现只输出“可回放的门禁决策事实”，不直接改变生产交易行为。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TradeGateDecision:
    trade_enabled: bool
    decision: str
    reason: str
    evidence: dict[str, Any]
    gate_version_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "trade_enabled": bool(self.trade_enabled),
            "decision": str(self.decision),
            "reason": str(self.reason),
            "evidence": dict(self.evidence),
            "gate_version_id": str(self.gate_version_id),
        }


class TradeGateService:
    def __init__(self, *, gate_version_id: str = "gate_v0") -> None:
        self.gate_version_id = str(gate_version_id)

    def decide(
        self,
        *,
        as_of_date: str,
        trader_type: str,
        selected_symbols: list[str],
        signals_summary: dict[str, Any] | None = None,
        trace_id: str | None = None,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        if not as_of_date:
            raise ValueError("as_of_date is required")
        if not trader_type:
            raise ValueError("trader_type is required")
        if not isinstance(selected_symbols, list):
            raise ValueError("selected_symbols must be a list")
        if signals_summary is not None and not isinstance(signals_summary, dict):
            raise ValueError("signals_summary must be a dict if provided")

        evidence: dict[str, Any] = {
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "selected_count": len(selected_symbols),
        }
        if trace_id:
            evidence["trace_id"] = str(trace_id)
        if workflow_id:
            evidence["workflow_id"] = str(workflow_id)
        if signals_summary is not None:
            evidence["signals_summary"] = dict(signals_summary)

        decision = TradeGateDecision(
            trade_enabled=True,
            decision="PASS",
            reason="gate_v0 emits decision facts only (no behavior change)",
            evidence=evidence,
            gate_version_id=self.gate_version_id,
        )
        return decision.to_dict()


__all__ = ["TradeGateDecision", "TradeGateService"]
