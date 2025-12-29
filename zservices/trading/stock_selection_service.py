"""Stock selection service wrapper (Layer-2 选股，最小实现)."""

from __future__ import annotations

from typing import Any

from share.contracts.stock_selection_contracts import StockSelectionRequest, StockSelectionResult


def build_stock_selection_request(
    *,
    trader_type: str,
    as_of_date: str,
    risk_profile: str = "neutral",
    universe: list[str] | None = None,
    market_context: dict[str, Any] | None = None,
    symbol_config: dict[str, Any] | None = None,
    trace_id: str | None = None,
) -> StockSelectionRequest:
    return StockSelectionRequest(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile=str(risk_profile),
        universe=[str(s) for s in list(universe or [])],
        market_context=dict(market_context) if market_context else None,
        symbol_config=dict(symbol_config) if symbol_config else None,
        trace_id=str(trace_id) if trace_id is not None else None,
    )


def run_stock_selection(
    selector: Any, request: StockSelectionRequest, market_data: Any
) -> StockSelectionResult:
    if selector is None:
        raise ValueError("selector is required")
    if request is None:
        raise ValueError("request is required")

    if hasattr(selector, "set_stock_pool"):
        selector.set_stock_pool(list(request.universe))

    selected_symbols: list[str] = []
    if hasattr(selector, "select_stocks"):
        selected_symbols = (
            selector.select_stocks(market_data, trader_type=str(request.trader_type)) or []
        )

    used_moe = bool(getattr(selector, "use_moe", False))
    return StockSelectionResult(
        request=request,
        selected_symbols=[str(s) for s in selected_symbols],
        scores=[],
        used_moe=used_moe,
        trace_id=request.trace_id,
        diagnostics={},
    )


__all__ = ["build_stock_selection_request", "run_stock_selection"]
