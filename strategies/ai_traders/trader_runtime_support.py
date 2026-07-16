"""
文件路径：strategies/ai_traders/trader_runtime_support.py
文件名：trader_runtime_support.py
文件职责：为交易计划信号快照提供席位状态读取和持仓比例计算。
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

JsonDict = dict[str, object]

TRADER_RUNTIME_NUMERIC_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
)


def _seat_safe_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, bytes, int, float, np.integer, np.floating)):
        return float(default)
    try:
        if value in {None, ""}:
            return float(default)
        return float(value)
    except TRADER_RUNTIME_NUMERIC_EXCEPTIONS:
        return float(default)


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def extract_named_seat_state(portfolio_context: Mapping[str, object] | None, seat_id: str) -> JsonDict:
    payload = portfolio_context if isinstance(portfolio_context, Mapping) else {}
    snapshot = _dict_or_empty(payload.get("seat_state_snapshot"))
    seats = _dict_or_empty(snapshot.get("seats"))
    return _dict_or_empty(seats.get(str(seat_id)))


def compute_named_seat_current_position_ratio(
    *,
    current_symbol_position: Mapping[str, object] | None,
    seat_state: Mapping[str, object] | None,
    last_price: float,
) -> float:
    position = current_symbol_position if isinstance(current_symbol_position, Mapping) else {}
    seat = seat_state if isinstance(seat_state, Mapping) else {}
    shares_total = float(max(0.0, _seat_safe_float(position.get("shares_total"), 0.0)))
    deployable_cash = float(max(0.0, _seat_safe_float(seat.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _seat_safe_float(seat.get("reserved_cash"), 0.0)))
    committed_capital = float(max(0.0, _seat_safe_float(seat.get("committed_capital"), 0.0)))
    approved_buying_power = float(max(0.0, _seat_safe_float(seat.get("approved_buying_power"), 0.0)))
    current_market_value = float(max(0.0, shares_total * max(0.0, float(last_price or 0.0))))
    total_seat_capital = float(
        max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value)
    )
    return float(min(1.0, max(0.0, current_market_value / total_seat_capital)))
