"""候选预收敛服务（SSOT）。"""

from __future__ import annotations

import json
import os
from typing import Any, Sequence

from share.contracts.candidate_generation_contracts import (
    CandidateGenerationRequest,
    CandidateGenerationResult,
    CandidateScoreDict,
)


def _rank_symbols(*, universe: Sequence[str], stock_pool: Any | None) -> tuple[list[str], str | None]:
    symbols = [str(s).strip() for s in universe if str(s).strip()]
    if not symbols:
        return [], None
    if stock_pool is None:
        return list(symbols), None

    preferred_cols = [
        "amount",
        "turnover",
        "turnover_rate",
        "float_mv",
        "total_mv",
        "market_cap",
        "circulating_market_cap",
    ]
    try:
        cols = list(getattr(stock_pool, "columns", []))
        col = next((c for c in preferred_cols if c in cols), None)
        if col and "symbol" in cols:
            tmp = stock_pool[["symbol", col]].copy()
            tmp["symbol"] = tmp["symbol"].astype(str)
            tmp = tmp[tmp["symbol"].isin(symbols)]
            tmp[col] = tmp[col].astype(float)
            tmp = tmp.sort_values(col, ascending=False)
            ranked = [str(x) for x in tmp["symbol"].tolist()]
            seen = set(ranked)
            for s in symbols:
                if s not in seen:
                    ranked.append(s)
            return ranked, col
    except Exception:
        pass
    return list(symbols), None


def generate_candidates_by_trader(
    request: CandidateGenerationRequest,
    *,
    stock_pool: Any | None = None,
    config: dict[str, Any] | None = None,
) -> CandidateGenerationResult:
    config = config or {}
    ranked, sort_col = _rank_symbols(universe=request.universe_symbols, stock_pool=stock_pool)

    by_trader: dict[str, list[str]] = {}
    scores_by_trader: dict[str, list[CandidateScoreDict]] = {}

    for tt in [str(t).lower() for t in request.trader_types]:
        limit = int(request.max_candidates_by_trader.get(tt, len(ranked)) or 0)
        limit = max(0, min(limit, len(ranked)))
        picks = ranked[:limit]
        by_trader[tt] = picks
        scores_by_trader[tt] = [{"symbol": sym, "rank": i, "score": float(limit - i + 1)} for i, sym in enumerate(picks, 1)]

    diagnostics = {
        "universe_size": len(request.universe_symbols),
        "rank_method": "stock_pool_column" if sort_col else "input_order",
        "rank_column": sort_col,
        "config": dict(config),
    }
    return CandidateGenerationResult(
        request=request,
        base_trade_date=request.as_of_date,
        candidate_symbols_by_trader=by_trader,
        candidate_scores_by_trader=scores_by_trader,
        diagnostics=diagnostics,
    )


def write_candidate_generation_snapshot(result: CandidateGenerationResult, path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)


__all__ = ["generate_candidates_by_trader", "write_candidate_generation_snapshot"]
