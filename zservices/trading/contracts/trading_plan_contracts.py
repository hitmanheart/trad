"""
文件路径：zservices/trading/contracts/trading_plan_contracts.py
文件名：trading_plan_contracts.py
主要功能/职责：TradingPlan/Signals/Diagnostics 的最小稳定契约（Contract-First）。

设计约束（来自 DESIGN.md）：
- 这里只定义“稳定的 I/O 结构”和“dict<->dataclass 的映射/校验”。
- 禁止在此处引入任何业务规则、门禁规则、或网络取数。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TradingPlanArtifact:
    """落盘交易计划工件（SSOT + evidence）。"""

    plan_metadata: dict[str, Any]
    trading_plan: dict[str, Any]
    signals: list[dict[str, Any]]
    trade_gate: dict[str, Any] | None = None
    diagnostics: dict[str, Any] | None = None
    plan_inputs: dict[str, Any] | None = None

    @staticmethod
    def from_dict(payload: dict[str, Any]) -> TradingPlanArtifact:
        if not isinstance(payload, dict):
            raise TypeError("TradingPlanArtifact.from_dict expects a dict payload")
        pm = payload.get("plan_metadata") or {}
        tp = payload.get("trading_plan") or {}
        sigs = payload.get("signals") or []
        if not isinstance(pm, dict):
            pm = {}
        if not isinstance(tp, dict):
            tp = {}
        if not isinstance(sigs, list):
            sigs = []
        tg = payload.get("trade_gate")
        if tg is not None and not isinstance(tg, dict):
            tg = None
        diag = payload.get("diagnostics")
        if diag is not None and not isinstance(diag, dict):
            diag = None
        pi = payload.get("plan_inputs")
        if pi is not None and not isinstance(pi, dict):
            pi = None
        return TradingPlanArtifact(
            plan_metadata=dict(pm),
            trading_plan=dict(tp),
            signals=[x for x in sigs if isinstance(x, dict)],
            trade_gate=dict(tg) if isinstance(tg, dict) else None,
            diagnostics=dict(diag) if isinstance(diag, dict) else None,
            plan_inputs=dict(pi) if isinstance(pi, dict) else None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_metadata": dict(self.plan_metadata),
            "trading_plan": dict(self.trading_plan),
            "signals": [dict(x) for x in (self.signals or [])],
            "trade_gate": dict(self.trade_gate) if isinstance(self.trade_gate, dict) else self.trade_gate,
            "diagnostics": dict(self.diagnostics) if isinstance(self.diagnostics, dict) else self.diagnostics,
            "plan_inputs": dict(self.plan_inputs) if isinstance(self.plan_inputs, dict) else self.plan_inputs,
        }

    def validate_minimal(self) -> list[str]:
        """返回问题列表；为空表示通过最小契约检查。"""
        issues: list[str] = []
        if not self.plan_metadata:
            issues.append("missing_plan_metadata")
        else:
            for key in ("as_of_date", "trader_type", "generator_id"):
                if not self.plan_metadata.get(key):
                    issues.append(f"plan_metadata_missing:{key}")

        if not isinstance(self.trading_plan, dict):
            issues.append("trading_plan_not_dict")
        else:
            if "orders" not in self.trading_plan:
                issues.append("trading_plan_missing:orders")
            if "status" not in self.trading_plan:
                issues.append("trading_plan_missing:status")

        if not isinstance(self.signals, list):
            issues.append("signals_not_list")
        else:
            for i, row in enumerate(self.signals[:10]):
                if not isinstance(row, dict):
                    issues.append(f"signals_row_not_dict:{i}")
                    continue
                if not row.get("symbol"):
                    issues.append(f"signals_missing:symbol:{i}")
                if "target_position" not in row:
                    issues.append(f"signals_missing:target_position:{i}")

        return issues


__all__ = ["TradingPlanArtifact"]
