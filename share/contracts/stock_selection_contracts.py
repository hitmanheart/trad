"""Stock Selection（选股）契约。

目的：
- 固化 Layer-2（候选集合 -> 最终选股）输入/输出结构；
- 让调度器/训练/回放使用统一的数据结构，而不是散落的 dict。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict


class StockSelectionRequestDict(TypedDict, total=False):
    trader_type: str
    as_of_date: str
    risk_profile: str
    universe: list[str]
    market_context: dict[str, Any] | None
    symbol_config: dict[str, Any] | None
    trace_id: str | None


class StockSelectionResultDict(TypedDict, total=False):
    request: StockSelectionRequestDict
    selected_symbols: list[str]
    scores: list[float]
    used_moe: bool
    trace_id: str | None
    diagnostics: dict[str, Any]


@dataclass
class StockSelectionRequest:
    trader_type: str
    as_of_date: str
    risk_profile: str = "neutral"
    universe: list[str] = field(default_factory=list)
    market_context: dict[str, Any] | None = None
    symbol_config: dict[str, Any] | None = None
    trace_id: str | None = None

    def to_dict(self) -> StockSelectionRequestDict:
        data: StockSelectionRequestDict = {
            "trader_type": str(self.trader_type),
            "as_of_date": str(self.as_of_date),
            "risk_profile": str(self.risk_profile),
            "universe": list(self.universe),
        }
        if self.market_context is not None:
            data["market_context"] = dict(self.market_context)
        if self.symbol_config is not None:
            data["symbol_config"] = dict(self.symbol_config)
        if self.trace_id is not None:
            data["trace_id"] = str(self.trace_id)
        return data


@dataclass
class StockSelectionResult:
    request: StockSelectionRequest
    selected_symbols: list[str] = field(default_factory=list)
    scores: list[float] = field(default_factory=list)
    used_moe: bool = False
    trace_id: str | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> StockSelectionResultDict:
        return {
            "request": self.request.to_dict(),
            "selected_symbols": list(self.selected_symbols),
            "scores": list(self.scores),
            "used_moe": bool(self.used_moe),
            "trace_id": self.trace_id,
            "diagnostics": dict(self.diagnostics),
        }


__all__ = [
    "StockSelectionRequest",
    "StockSelectionRequestDict",
    "StockSelectionResult",
    "StockSelectionResultDict",
]
