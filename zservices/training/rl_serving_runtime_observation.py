"""
文件路径：zservices/training/rl_serving_runtime_observation.py
文件名：rl_serving_runtime_observation.py
文件职责：
- 为 trader RL incumbent serving 提供 live seat state -> observation 注入 helper；
- 只处理席位状态投影、持仓/T+1 复原与 active symbols 选择；
- 不直接加载模型，不直接生成交易信号。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Protocol

import pandas as pd

from zservices.training.rl_training_runtime_observation import _DEFAULT_SEAT_SYMBOL_COUNT

READONLY_SERVING_OBSERVATION_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    KeyError,
    IndexError,
)
JsonDict = dict[str, object]


class _LiveStateSeatEnv(Protocol):
    def apply_live_runtime_state(
        self,
        *,
        balance_cash: float,
        positions: dict[str, float],
        avg_costs: dict[str, float],
        purchase_dates: dict[str, list[object]],
        purchase_date_evidence: dict[str, bool] | None,
        current_step: int,
    ) -> None: ...


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value in {None, ""}:
            return float(default)
        if isinstance(value, (int, float, str)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        pass
    return float(default)


def _build_position_row(
    *,
    symbol: str,
    row: Mapping[str, object] | None,
    last_price: float,
    total_capital_estimate: float,
) -> JsonDict:
    payload = _as_dict(row)
    shares_total = float(max(0.0, _safe_float(payload.get("shares_total"), 0.0)))
    sellable_shares = float(max(0.0, _safe_float(payload.get("sellable_shares"), shares_total)))
    sellable_shares = float(min(shares_total, sellable_shares))
    locked_shares_today = float(
        max(
            0.0,
            _safe_float(payload.get("locked_shares_today"), max(0.0, shares_total - sellable_shares)),
        )
    )
    avg_cost = float(max(0.0, _safe_float(payload.get("avg_cost"), 0.0)))
    market_value = float(max(0.0, shares_total * max(0.0, float(last_price or 0.0))))
    current_position_ratio = float(market_value / total_capital_estimate) if total_capital_estimate > 0.0 else 0.0
    purchase_lots_raw = payload.get("purchase_lots")
    purchase_lots = list(purchase_lots_raw) if isinstance(purchase_lots_raw, list) else []
    return {
        "symbol": str(symbol),
        "shares_total": float(shares_total),
        "sellable_shares": float(sellable_shares),
        "locked_shares_today": float(locked_shares_today),
        "avg_cost": float(avg_cost),
        "last_price": float(max(0.0, float(last_price or 0.0))),
        "market_value": float(market_value),
        "current_position_ratio": float(max(0.0, min(1.0, current_position_ratio))),
        "has_position": bool(shares_total > 0.0),
        "purchase_lots": purchase_lots,
    }


def _build_purchase_lots(
    *,
    as_of_date: str,
    purchase_lots: list[object] | None = None,
    sellable_shares: float,
    locked_shares_today: float,
) -> tuple[list[tuple[pd.Timestamp, float]], bool]:
    normalized_lots: list[tuple[pd.Timestamp, float]] = []
    if isinstance(purchase_lots, list) and purchase_lots:
        for lot in purchase_lots:
            if not isinstance(lot, Mapping):
                continue
            qty = float(max(0.0, _safe_float(lot.get("quantity"), 0.0)))
            if qty <= 0.0:
                continue
            try:
                buy_ts = pd.Timestamp(str(lot.get("buy_date") or ""))
            except (TypeError, ValueError, OverflowError):
                continue
            if pd.isna(buy_ts):
                continue
            normalized_lots.append((buy_ts.normalize(), float(qty)))
        if normalized_lots:
            return normalized_lots, True
    lots: list[tuple[pd.Timestamp, float]] = []
    base_ts = pd.Timestamp(str(as_of_date))
    sellable_qty = float(max(0.0, float(sellable_shares or 0.0)))
    locked_qty = float(max(0.0, float(locked_shares_today or 0.0)))
    if sellable_qty > 0.0:
        lots.append((pd.Timestamp(base_ts - timedelta(days=5)), float(sellable_qty)))
    if locked_qty > 0.0:
        lots.append((pd.Timestamp(base_ts), float(locked_qty)))
    return lots, False


def _project_active_symbols(
    *,
    ranked_symbols: list[str],
    held_symbols: list[str],
    available_symbols: set[str],
    seat_symbol_count: int,
) -> tuple[list[str], JsonDict]:
    held = [str(sym) for sym in held_symbols if str(sym) in available_symbols]
    ranked_available: list[str] = []
    seen_ranked: set[str] = set()
    for sym in ranked_symbols:
        sym0 = str(sym)
        if sym0 in seen_ranked or sym0 not in available_symbols or sym0 in held:
            continue
        seen_ranked.add(sym0)
        ranked_available.append(sym0)
    if len(held) > int(seat_symbol_count):
        return [], {
            "status": "error",
            "reason": "held_symbols_exceed_seat_capacity",
            "held_symbol_count": int(len(held)),
            "seat_symbol_count": int(seat_symbol_count),
            "held_symbols": list(held),
            "ranked_symbol_count": int(len(ranked_available)),
            "new_candidate_slots_available": 0,
            "dropped_ranked_symbol_count": int(len(ranked_available)),
            "dropped_ranked_symbols_sample": list(ranked_available[:5]),
            "projection_loss_status": "held_symbols_exceed_seat_capacity",
        }
    projected: list[str] = list(dict.fromkeys(held))
    selected_ranked: list[str] = []
    for sym in ranked_symbols:
        sym0 = str(sym)
        if sym0 not in available_symbols or sym0 in projected:
            continue
        projected.append(sym0)
        selected_ranked.append(sym0)
        if len(projected) >= int(seat_symbol_count):
            break
    dropped_ranked = [sym for sym in ranked_available if sym not in set(selected_ranked)]
    return projected[: int(seat_symbol_count)], {
        "status": "ready",
        "held_symbol_count": int(len(held)),
        "projected_symbol_count": int(min(len(projected), int(seat_symbol_count))),
        "seat_symbol_count": int(seat_symbol_count),
        "held_symbols": list(held),
        "ranked_symbol_count": int(len(ranked_available)),
        "new_candidate_slots_available": int(max(0, int(seat_symbol_count) - len(held))),
        "selected_ranked_symbol_count": int(len(selected_ranked)),
        "dropped_ranked_symbol_count": int(len(dropped_ranked)),
        "dropped_ranked_symbols": list(dropped_ranked),
        "dropped_ranked_symbols_sample": list(dropped_ranked[:5]),
        "projection_loss_status": "seat_blocking_new_candidates" if dropped_ranked else "no_ranked_projection_loss",
    }


def _extract_named_seat_state(portfolio_context: Mapping[str, object] | None, seat_id: str) -> JsonDict:
    payload = _as_dict(portfolio_context)
    snapshot = _as_dict(payload.get("seat_state_snapshot"))
    seats = _as_dict(snapshot.get("seats"))
    return _as_dict(seats.get(str(seat_id)))


def build_live_seat_runtime_state(
    *,
    trader_type: str,
    as_of_date: str,
    symbol_to_df: Mapping[str, pd.DataFrame] | None,
    ranked_symbols: list[str] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    portfolio_context: Mapping[str, object] | None,
    seat_symbol_count: int | None,
) -> JsonDict:
    frames = dict(symbol_to_df or {})
    seat_slots = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
    seat_state = _extract_named_seat_state(portfolio_context, str(trader_type))
    deployable_cash = float(max(0.0, _safe_float(seat_state.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _safe_float(seat_state.get("reserved_cash"), 0.0)))
    approved_buying_power = float(max(0.0, _safe_float(seat_state.get("approved_buying_power"), 0.0)))
    committed_capital = float(max(0.0, _safe_float(seat_state.get("committed_capital"), 0.0)))

    available_symbols = {str(sym) for sym in frames.keys() if str(sym)}
    position_rows_raw = {
        str(symbol): _as_dict(row)
        for symbol, row in (owned_symbol_positions or {}).items()
        if str(symbol) and isinstance(row, Mapping)
    }
    last_prices: dict[str, float] = {}
    for sym, df in frames.items():
        try:
            last_prices[str(sym)] = float(pd.to_numeric(df["close"], errors="coerce").dropna().iloc[-1])
        except READONLY_SERVING_OBSERVATION_EXCEPTIONS:
            last_prices[str(sym)] = 0.0

    held_market_value = 0.0
    for sym, row in position_rows_raw.items():
        shares_total = float(max(0.0, _safe_float((row or {}).get("shares_total"), 0.0)))
        held_market_value += float(shares_total * max(0.0, float(last_prices.get(str(sym), 0.0))))
    total_capital_estimate = float(
        max(
            1.0,
            committed_capital + deployable_cash + reserved_cash,
            approved_buying_power + held_market_value,
            held_market_value,
        )
    )

    normalized_positions: dict[str, JsonDict] = {}
    for sym, row in position_rows_raw.items():
        sym0 = str(sym)
        if sym0 not in available_symbols:
            continue
        normalized_positions[sym0] = _build_position_row(
            symbol=sym0,
            row=row,
            last_price=float(last_prices.get(sym0, 0.0)),
            total_capital_estimate=float(total_capital_estimate),
        )

    held_symbols = [str(sym) for sym, row in normalized_positions.items() if bool(row.get("has_position"))]
    active_symbols, projection_diag = _project_active_symbols(
        ranked_symbols=[str(sym) for sym in list(ranked_symbols or [])],
        held_symbols=list(held_symbols),
        available_symbols=set(available_symbols),
        seat_symbol_count=int(seat_slots),
    )
    if str(projection_diag.get("status") or "") != "ready":
        return {
            "status": "error",
            "reason": str(projection_diag.get("reason") or "projection_failed"),
            "projection": dict(projection_diag),
        }
    if not active_symbols:
        return {
            "status": "error",
            "reason": "no_active_symbols_for_rl_serving",
            "projection": dict(projection_diag),
        }

    balance_cash = float(max(0.0, deployable_cash + reserved_cash))
    purchase_lot_results = {
        str(sym): _build_purchase_lots(
            as_of_date=str(as_of_date),
            purchase_lots=(
                list(raw_lots)
                if isinstance(raw_lots := (normalized_positions.get(str(sym)) or {}).get("purchase_lots"), list)
                else None
            ),
            sellable_shares=_safe_float((normalized_positions.get(str(sym)) or {}).get("sellable_shares"), 0.0),
            locked_shares_today=_safe_float(
                (normalized_positions.get(str(sym)) or {}).get("locked_shares_today"),
                0.0,
            ),
        )
        for sym in active_symbols
    }
    purchase_dates = {
        str(sym): list(result[0])
        for sym, result in purchase_lot_results.items()
    }
    purchase_date_evidence = {
        str(sym): bool(result[1])
        for sym, result in purchase_lot_results.items()
    }
    return {
        "status": "ready",
        "seat_state": dict(seat_state or {}),
        "deployable_cash": float(deployable_cash),
        "reserved_cash": float(reserved_cash),
        "approved_buying_power": float(approved_buying_power),
        "committed_capital": float(committed_capital),
        "total_capital_estimate": float(total_capital_estimate),
        "balance_cash": float(balance_cash),
        "active_symbols": list(active_symbols),
        "projection": dict(projection_diag),
        "positions": {
            str(sym): _safe_float((normalized_positions.get(str(sym)) or {}).get("shares_total"), 0.0)
            for sym in active_symbols
        },
        "avg_costs": {
            str(sym): _safe_float((normalized_positions.get(str(sym)) or {}).get("avg_cost"), 0.0)
            for sym in active_symbols
        },
        "purchase_dates": dict(purchase_dates),
        "purchase_date_evidence": dict(purchase_date_evidence),
        "position_rows": {str(sym): dict(normalized_positions.get(str(sym)) or {}) for sym in active_symbols},
    }


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def apply_live_state_to_seat_env(*, env: _LiveStateSeatEnv, live_state: Mapping[str, object]) -> None:
    apply_runtime_state = getattr(env, "apply_live_runtime_state", None)
    if not callable(apply_runtime_state):
        raise AttributeError("env must provide apply_live_runtime_state")
    apply_runtime_state(
        balance_cash=float(max(0.0, _safe_float(live_state.get("balance_cash"), 0.0))),
        positions={
            str(sym): float(max(0.0, _safe_float(shares, 0.0)))
            for sym, shares in _as_dict(live_state.get("positions")).items()
        },
        avg_costs={
            str(sym): float(max(0.0, _safe_float(avg_cost, 0.0)))
            for sym, avg_cost in _as_dict(live_state.get("avg_costs")).items()
        },
        purchase_dates={
            str(sym): list(lots if isinstance(lots, list) else [])
            for sym, lots in _as_dict(live_state.get("purchase_dates")).items()
        },
        purchase_date_evidence={
            str(sym): bool(has_evidence)
            for sym, has_evidence in _as_dict(
                live_state.get("purchase_date_evidence")
            ).items()
        },
        current_step=0,
    )
