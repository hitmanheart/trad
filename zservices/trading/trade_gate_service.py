"""TradeGate service (门禁事实输出，最小实现).

注意：该实现只输出“可回放的门禁决策事实”，不直接改变生产交易行为。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import SupportsInt

JsonDict = dict[str, object]


def _json_dict(raw: Mapping[str, object]) -> JsonDict:
    return {str(key): value for key, value in raw.items()}


def _int_value(raw: object) -> int:
    if raw is None:
        return 0
    if isinstance(raw, str | bytes | bytearray):
        return int(raw or 0)
    if isinstance(raw, SupportsInt):
        return int(raw)
    raise TypeError("value must be int-compatible")


@dataclass(frozen=True)
class TradeGateDecision:
    trade_enabled: bool
    decision: str
    reason: str
    evidence: JsonDict
    gate_version_id: str

    def to_dict(self) -> JsonDict:
        return {
            "trade_enabled": bool(self.trade_enabled),
            "decision": str(self.decision),
            "reason": str(self.reason),
            "evidence": _json_dict(self.evidence),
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
        signals_summary: Mapping[str, object] | None = None,
        plan_summary: Mapping[str, object] | None = None,
        trace_id: str | None = None,
        workflow_id: str | None = None,
    ) -> JsonDict:
        if not as_of_date:
            raise ValueError("as_of_date is required")
        if not trader_type:
            raise ValueError("trader_type is required")
        if not isinstance(selected_symbols, list):
            raise ValueError("selected_symbols must be a list")
        if signals_summary is not None and not isinstance(signals_summary, dict):
            raise ValueError("signals_summary must be a dict if provided")
        if plan_summary is not None and not isinstance(plan_summary, dict):
            raise ValueError("plan_summary must be a dict if provided")

        evidence: JsonDict = {
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "selected_count": len(selected_symbols),
        }
        if trace_id:
            evidence["trace_id"] = str(trace_id)
        if workflow_id:
            evidence["workflow_id"] = str(workflow_id)
        if signals_summary is not None:
            evidence["signals_summary"] = _json_dict(signals_summary)
        if plan_summary is not None:
            evidence["plan_summary"] = _json_dict(plan_summary)

        # gate_v1_preview / gate_v1_governed_artifacts: keep behavior unchanged,
        # but provide explicit recommendation for downstream evidence/AB compare.
        if (
            self.gate_version_id in {"gate_v1_preview", "gate_v1_governed_artifacts"}
            and plan_summary is not None
        ):
            invalid = bool(plan_summary.get("plan_status_invalid") is True)
            risk_blocked_count = _int_value(plan_summary.get("risk_blocked_count", 0))
            if invalid or risk_blocked_count > 0:
                evidence["recommendation"] = {
                    "recommended_trade_enabled": False,
                    "recommended_decision": "BLOCK",
                    "reason": "plan indicates risk_blocked or invalid status",
                }

        # gate_v1_enforce: minimal enforcement rule, only active when explicitly called
        if self.gate_version_id == "gate_v1_enforce" and plan_summary is not None:
            invalid = bool(plan_summary.get("plan_status_invalid") is True)
            risk_blocked_count = _int_value(plan_summary.get("risk_blocked_count", 0))
            if invalid or risk_blocked_count > 0:
                decision = TradeGateDecision(
                    trade_enabled=False,
                    decision="BLOCK",
                    reason="gate_v1_enforce blocks when plan status is invalid or risk_blocked",
                    evidence=evidence,
                    gate_version_id=self.gate_version_id,
                )
                return decision.to_dict()

        decision = TradeGateDecision(
            trade_enabled=True,
            decision="PASS",
            reason=f"{self.gate_version_id} emits decision facts only (no behavior change)",
            evidence=evidence,
            gate_version_id=self.gate_version_id,
        )
        return decision.to_dict()


__all__ = ["TradeGateDecision", "TradeGateService"]
