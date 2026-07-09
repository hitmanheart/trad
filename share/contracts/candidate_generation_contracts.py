"""Candidate Generation（候选预收敛）契约。

目的：
- 稳定化 Layer-1（Universe → 候选集）的输入/输出结构；
- 支持按 trader_type 生成不同候选集合，并携带诊断信息。

注意：
- 该文件仅定义数据结构契约，不包含业务计算。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TypedDict

JsonDict = dict[str, object]


def _json_dict(value: Mapping[str, object]) -> JsonDict:
    return {str(key): item for key, item in value.items()}


class CandidateGenerationRequestDict(TypedDict, total=False):
    as_of_date: str
    universe_symbols: list[str]
    trader_types: list[str]
    market_env: JsonDict | None
    max_candidates_by_trader: dict[str, int]
    trace_id: str | None


class CandidateScoreDict(TypedDict, total=False):
    symbol: str
    score: float
    rank: int
    factors: dict[str, float]
    meta: JsonDict


class CandidateGenerationResultDict(TypedDict, total=False):
    request: CandidateGenerationRequestDict
    base_trade_date: str | None
    candidate_symbols_by_trader: dict[str, list[str]]
    candidate_scores_by_trader: dict[str, list[CandidateScoreDict]]
    diagnostics: JsonDict


@dataclass
class CandidateGenerationRequest:
    as_of_date: str
    universe_symbols: list[str]
    trader_types: list[str]
    max_candidates_by_trader: dict[str, int] = field(default_factory=dict)
    market_env: Mapping[str, object] | None = None
    trace_id: str | None = None

    def to_dict(self) -> CandidateGenerationRequestDict:
        data: CandidateGenerationRequestDict = {
            "as_of_date": self.as_of_date,
            "universe_symbols": list(self.universe_symbols),
            "trader_types": list(self.trader_types),
            "max_candidates_by_trader": dict(self.max_candidates_by_trader),
        }
        if self.market_env is not None:
            data["market_env"] = _json_dict(self.market_env)
        if self.trace_id is not None:
            data["trace_id"] = self.trace_id
        return data


@dataclass
class CandidateGenerationResult:
    request: CandidateGenerationRequest
    base_trade_date: str | None
    candidate_symbols_by_trader: dict[str, list[str]] = field(default_factory=dict)
    candidate_scores_by_trader: dict[str, list[CandidateScoreDict]] = field(default_factory=dict)
    diagnostics: Mapping[str, object] = field(default_factory=dict)

    def to_dict(self) -> CandidateGenerationResultDict:
        return {
            "request": self.request.to_dict(),
            "base_trade_date": self.base_trade_date,
            "candidate_symbols_by_trader": self.candidate_symbols_by_trader,
            "candidate_scores_by_trader": self.candidate_scores_by_trader,
            "diagnostics": _json_dict(self.diagnostics),
        }


__all__ = [
    "CandidateGenerationRequest",
    "CandidateGenerationRequestDict",
    "CandidateGenerationResult",
    "CandidateGenerationResultDict",
    "CandidateScoreDict",
]
