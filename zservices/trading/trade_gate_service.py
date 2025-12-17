"""TradeGate（交易门禁）服务（最小实现）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence


@dataclass
class TradeGateService:
    gate_version_id: str = "v0_allow_all"

    def decide(
        self,
        *,
        as_of_date: str,
        trader_type: str,
        selected_symbols: Sequence[str],
    ) -> dict[str, Any]:
        symbols = [str(s).strip() for s in selected_symbols if str(s).strip()]
        return {
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "decision": "allow_all",
            "allowed_symbols": symbols,
            "blocked_symbols": [],
            "reasons": [],
            "gate_version_id": self.gate_version_id,
        }


__all__ = ["TradeGateService"]
