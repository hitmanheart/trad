"""选股服务（SSOT）。

为 `DataUpdateScheduler` 提供稳定的 build/run 接口，避免上层直接依赖具体 StockSelector 的实现细节。
"""

from __future__ import annotations

from typing import Any, Sequence

from share.contracts.stock_selection_contracts import StockSelectionRequest, StockSelectionResult


def _dedup_keep_order(values: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        s = str(v).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def _load_universe_from_stock_pool() -> list[str]:
    try:
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        stock_pool = spm.get_stock_pool()
        if stock_pool is None:
            return []
        if hasattr(stock_pool, "empty") and stock_pool.empty:
            return []
        if hasattr(stock_pool, "columns") and "symbol" in getattr(stock_pool, "columns"):
            return _dedup_keep_order([str(x) for x in stock_pool["symbol"].astype(str).tolist()])
        if hasattr(stock_pool, "index"):
            return _dedup_keep_order([str(x) for x in list(stock_pool.index)])
        return []
    except Exception:
        return []


def build_stock_selection_request(
    *,
    trader_type: str,
    as_of_date: str,
    risk_profile: str = "neutral",
    market_context: dict[str, Any] | None,
    symbol_config: dict[str, Any] | None,
    universe: Sequence[str] | None,
    trace_id: str | None = None,
) -> StockSelectionRequest:
    if universe is None:
        resolved_universe = _load_universe_from_stock_pool()
    else:
        resolved_universe = _dedup_keep_order([str(s) for s in universe])

    return StockSelectionRequest(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile=str(risk_profile),
        universe=resolved_universe,
        market_context=market_context,
        symbol_config=symbol_config,
        trace_id=trace_id,
    )


def run_stock_selection(selector: Any, request: StockSelectionRequest, market_data: Any) -> StockSelectionResult:
    universe = list(request.universe or [])
    if hasattr(selector, "set_stock_pool"):
        selector.set_stock_pool(universe)
    elif hasattr(selector, "stock_pool"):
        selector.stock_pool = universe

    if hasattr(selector, "select_stocks"):
        selected = selector.select_stocks(market_data, trader_type=str(request.trader_type))
    elif hasattr(selector, "select_with_contract"):
        tmp = selector.select_with_contract(request, market_data)
        selected = list(getattr(tmp, "selected_symbols", []) or [])
    else:
        raise TypeError("selector does not provide select_stocks/select_with_contract")

    selected = [str(s) for s in selected if str(s).strip()]
    used_moe = bool(getattr(selector, "_last_used_moe", False))
    scores: list[float] = [float(len(selected) - i) for i in range(len(selected))] if selected else []

    return StockSelectionResult(
        request=request,
        selected_symbols=selected,
        scores=scores,
        used_moe=used_moe,
        trace_id=request.trace_id,
        diagnostics={},
    )


__all__ = ["build_stock_selection_request", "run_stock_selection"]
