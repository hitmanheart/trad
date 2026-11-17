"""
文件路径：zservices/training/rl_training_runtime_observation_helpers.py
文件名：rl_training_runtime_observation_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 symbol block 与 slot position context 观察构建逻辑。
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import SupportsFloat, SupportsIndex

import numpy as np
import pandas as pd

from share.contracts.trading_signal_contracts import get_buy_quantity_rule

JsonDict = dict[str, object]
SymbolEnvGetter = Callable[[str], object]
ObservationCallback = Callable[..., object]
MarketObservationViewBuilder = Callable[..., Mapping[str, object]]
PortfolioFeatureBuilder = Callable[..., object]
SlotPositionContextBuilder = Callable[..., np.ndarray]


def order_held_symbols_by_open_lots(
    *,
    held_symbols: list[str],
    purchase_lots_by_symbol: Mapping[str, object],
) -> list[str]:
    """Order holdings by earliest open lot, with symbol as the stable fallback."""

    def _sort_key(symbol: str) -> tuple[bool, pd.Timestamp, str]:
        lot_dates: list[pd.Timestamp] = []
        raw_lots = purchase_lots_by_symbol.get(symbol)
        if isinstance(raw_lots, list | tuple):
            for raw_lot in raw_lots:
                raw_date: object | None = None
                raw_shares: object | None = None
                if isinstance(raw_lot, Mapping):
                    raw_date = raw_lot.get("buy_date")
                    raw_shares = raw_lot.get("quantity")
                elif isinstance(raw_lot, list | tuple) and len(raw_lot) >= 2:
                    raw_date = raw_lot[0]
                    raw_shares = raw_lot[1]
                try:
                    shares = _float_or_zero(raw_shares)
                except (TypeError, ValueError, OverflowError):
                    continue
                if shares <= 0.0:
                    continue
                parsed = _timestamp_or_none(raw_date)
                if parsed is not None and not pd.isna(parsed):
                    lot_dates.append(parsed.normalize())
        return not bool(lot_dates), min(lot_dates) if lot_dates else pd.Timestamp.max, symbol

    normalized = list(dict.fromkeys(str(symbol) for symbol in held_symbols if str(symbol)))
    return sorted(normalized, key=_sort_key)


def project_held_first_active_symbols(
    *,
    ranked_symbols: list[str],
    held_symbols: list[str],
    available_symbols: set[str],
    seat_symbol_count: int,
) -> tuple[list[str], JsonDict]:
    """Project ordered holdings first, then fill remaining slots by selector rank."""
    held = list(
        dict.fromkeys(
            str(symbol)
            for symbol in held_symbols
            if str(symbol) in available_symbols
        )
    )
    ranked_available: list[str] = []
    seen_ranked: set[str] = set()
    for symbol in ranked_symbols:
        symbol0 = str(symbol)
        if symbol0 in seen_ranked or symbol0 not in available_symbols or symbol0 in held:
            continue
        seen_ranked.add(symbol0)
        ranked_available.append(symbol0)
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

    projected = list(held)
    selected_ranked: list[str] = []
    for symbol in ranked_available:
        projected.append(symbol)
        selected_ranked.append(symbol)
        if len(projected) >= int(seat_symbol_count):
            break
    selected_ranked_set = set(selected_ranked)
    dropped_ranked = [symbol for symbol in ranked_available if symbol not in selected_ranked_set]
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


def _float_or_zero(value: object) -> float:
    raw = value or 0.0
    if not isinstance(raw, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        raise TypeError(f"expected numeric observation value, got {type(value).__name__}")
    try:
        return float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        if isinstance(raw, (str, bytes, bytearray)):
            raise
        raise TypeError(f"expected numeric observation value, got {type(value).__name__}") from exc


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _timestamp_or_none(value: object) -> pd.Timestamp | None:
    if value is None:
        return None
    if not isinstance(value, (str, int, float, date, datetime, np.datetime64, pd.Timestamp)):
        return None
    try:
        return pd.Timestamp(value)
    except (TypeError, ValueError):
        return None


def build_slot_position_context_features_from_view(
    *,
    symbol_view: Mapping[str, object],
    total_portfolio_value: float,
    slot_position_context_feature_count: int,
    include_holding_age_context: bool = False,
) -> np.ndarray:
    view = dict(symbol_view or {})
    shares = _float_or_zero(view.get("shares"))
    if shares <= 0.0:
        return np.zeros(int(slot_position_context_feature_count), dtype=np.float32)
    current_price = _float_or_zero(view.get("current_price"))
    if current_price <= 0.0:
        return np.zeros(int(slot_position_context_feature_count), dtype=np.float32)
    sellable_shares = _float_or_zero(view.get("sellable_shares"))
    locked_shares = _float_or_zero(view.get("locked_shares"))
    pv = float(max(0.0, float(total_portfolio_value or 0.0)))
    sellable_position_ratio = float((sellable_shares * current_price) / pv) if pv > 0.0 else 0.0
    locked_position_ratio = float((locked_shares * current_price) / pv) if pv > 0.0 else 0.0
    unrealized_pnl_ratio = _float_or_zero(view.get("pnl_ratio"))
    signal = str(view.get("signal") or "hold")
    stop_loss_progress_ratio = _float_or_zero(view.get("stop_loss_progress_ratio"))
    take_profit_progress_ratio = _float_or_zero(view.get("take_profit_progress_ratio"))
    values = [
        float(max(0.0, min(1.0, sellable_position_ratio))),
        float(max(0.0, min(1.0, locked_position_ratio))),
        float(unrealized_pnl_ratio),
        float(1.0 if str(signal) == "stop_loss" else 0.0),
        float(1.0 if str(signal) == "take_profit" else 0.0),
        float(stop_loss_progress_ratio),
        float(take_profit_progress_ratio),
    ]
    if bool(include_holding_age_context):
        values.append(
            float(
                max(
                    0.0,
                    min(1.0, _float_or_zero(view.get("holding_age_ratio_20d"))),
                )
            )
        )
    return np.asarray(values, dtype=np.float32)


def build_slot_position_context_features(
    *,
    symbol: str,
    current_step: int,
    total_portfolio_value: float,
    for_trade: bool,
    positions: dict[str, float],
    avg_costs: dict[str, float],
    get_or_create_symbol_env_fn: SymbolEnvGetter,
    get_step_price_fn: ObservationCallback,
    get_step_date_fn: ObservationCallback,
    get_sellable_shares_fn: ObservationCallback,
    risk_manager: object,
    resolve_symbol_risk_threshold_fn: ObservationCallback,
    resolve_risk_signal_fn: ObservationCallback | None = None,
    slot_position_context_feature_count: int,
    include_holding_age_context: bool = False,
    get_holding_age_ratio_fn: ObservationCallback | None = None,
) -> np.ndarray:
    sym = str(symbol)
    shares = float(positions.get(sym, 0.0) or 0.0)
    if shares <= 0.0:
        return np.zeros(int(slot_position_context_feature_count), dtype=np.float32)
    env = get_or_create_symbol_env_fn(sym)
    current_price = _float_or_zero(get_step_price_fn(env=env, current_step=int(current_step), for_trade=bool(for_trade)))
    current_date = get_step_date_fn(env=env, current_step=int(current_step), for_trade=bool(for_trade))
    if current_price <= 0.0:
        return np.zeros(int(slot_position_context_feature_count), dtype=np.float32)
    sellable_shares = _float_or_zero(
        get_sellable_shares_fn(
            symbol=sym,
            current_date=_timestamp_or_none(current_date),
        )
    )
    locked_shares = float(max(0.0, shares - sellable_shares))
    pv = float(max(0.0, float(total_portfolio_value or 0.0)))
    sellable_position_ratio = float((sellable_shares * current_price) / pv) if pv > 0.0 else 0.0
    locked_position_ratio = float((locked_shares * current_price) / pv) if pv > 0.0 else 0.0
    avg_cost = float(avg_costs.get(sym, 0.0) or 0.0)
    unrealized_pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
    signal = "hold"
    stop_loss_progress_ratio = 0.0
    take_profit_progress_ratio = 0.0
    if avg_cost > 0.0:
        risk_pressure_semantics = ""
        resolved_signal = (
            resolve_risk_signal_fn(
                symbol=str(sym),
                env=env,
                current_step=int(current_step),
                for_trade=bool(for_trade),
                avg_cost=float(avg_cost),
                current_price=float(current_price),
            )
            if callable(resolve_risk_signal_fn)
            else None
        )
        if isinstance(resolved_signal, Mapping):
            signal = str(resolved_signal.get("signal") or "hold")
            risk_pressure_semantics = str(resolved_signal.get("risk_pressure_semantics") or "")
        elif str(resolved_signal or "").strip():
            signal = str(resolved_signal or "hold")
        if not signal:
            signal = "hold"
        env_risk_params = _mapping_or_empty(getattr(env, "risk_params", {}))
        stop_loss_threshold = _float_or_zero(
            resolve_symbol_risk_threshold_fn(
                symbol=str(sym),
                env_risk_params=dict(env_risk_params),
                key="stop_loss_threshold",
                default=0.06,
            )
        )
        take_profit_threshold = (
            0.0
            if str(risk_pressure_semantics) == "formal_trading_policy_v1"
            else _float_or_zero(
                resolve_symbol_risk_threshold_fn(
                    symbol=str(sym),
                    env_risk_params=dict(env_risk_params),
                    key="take_profit_threshold",
                    default=0.15,
                )
            )
        )
        if stop_loss_threshold > 0.0:
            stop_loss_progress_ratio = float(
                max(0.0, min(2.0, max(0.0, -float(unrealized_pnl_ratio)) / float(stop_loss_threshold)))
            )
        if take_profit_threshold > 0.0:
            take_profit_progress_ratio = float(
                max(0.0, min(2.0, max(0.0, float(unrealized_pnl_ratio)) / float(take_profit_threshold)))
            )
    values = [
        float(max(0.0, min(1.0, sellable_position_ratio))),
        float(max(0.0, min(1.0, locked_position_ratio))),
        float(unrealized_pnl_ratio),
        float(1.0 if str(signal) == "stop_loss" else 0.0),
        float(1.0 if str(signal) == "take_profit" else 0.0),
        float(stop_loss_progress_ratio),
        float(take_profit_progress_ratio),
    ]
    if bool(include_holding_age_context):
        holding_age_ratio = (
            _float_or_zero(
                get_holding_age_ratio_fn(
                    symbol=str(sym),
                    current_date=_timestamp_or_none(current_date),
                )
            )
            if callable(get_holding_age_ratio_fn)
            else 0.0
        )
        values.append(float(max(0.0, min(1.0, holding_age_ratio))))
    return np.asarray(values, dtype=np.float32)


def build_reference_buy_lot_nav_ratio(
    *, current_price: float, total_portfolio_value: float, lot_size: int,
) -> float:
    """Return the known close's buy-lot scale without promising future execution."""
    if (
        not math.isfinite(current_price) or current_price <= 0.0
        or not math.isfinite(total_portfolio_value) or total_portfolio_value <= 0.0
        or lot_size <= 0
    ):
        raise ValueError("execution_lot_context_invalid_price_nav_or_lot_size")
    ratio = current_price * lot_size / total_portfolio_value
    if (
        not math.isfinite(ratio) or ratio > np.finfo(np.float32).max
        or np.float32(ratio) <= 0.0
    ):
        raise ValueError("execution_lot_context_ratio_not_representable")
    return ratio


def build_symbol_block(
    *,
    symbol: str,
    env: object,
    current_step: int,
    cash: float,
    total_portfolio_value: float,
    symbol_view: Mapping[str, object] | None,
    market_state_cache: dict[tuple[str, int], np.ndarray],
    window_size: int,
    symbol_to_df: dict[str, pd.DataFrame],
    get_symbol_env_fundamental_values_fn: ObservationCallback,
    build_symbol_market_observation_view_fn: MarketObservationViewBuilder,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool,
    enable_sector_raw_facts: bool,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool,
    state_standardization_mode: str,
    extract_runtime_risk_meta_from_env_fn: ObservationCallback,
    build_portfolio_observation_features_fn: PortfolioFeatureBuilder,
    build_slot_position_context_features_from_view_fn: SlotPositionContextBuilder,
    build_slot_position_context_features_fn: SlotPositionContextBuilder,
    positions: dict[str, float],
    get_step_price_fn: ObservationCallback,
    execution_lot_size: int | None = None,
    execution_quantity_rule: bool = False,
) -> np.ndarray:
    cache_key = (str(symbol), int(max(0, current_step)))
    market_state = market_state_cache.get(cache_key)
    if market_state is None:
        try:
            fundamental_features = list(getattr(env, "fundamental_features", []) or [])
            precomputed_market_state_matrix = getattr(env, "_seat_cached_market_state_matrix", None)
            if (
                isinstance(precomputed_market_state_matrix, np.ndarray)
                and len(precomputed_market_state_matrix) > 0
                and not fundamental_features
            ):
                row_idx = int(max(0, current_step)) + int(window_size) - 1
                matrix_row_idx = int(max(0, min(row_idx, len(precomputed_market_state_matrix) - 1)))
                # The generic builder reads this exact row when no fundamentals are appended.
                market_state = np.asarray(
                    np.nan_to_num(
                        np.asarray(precomputed_market_state_matrix[matrix_row_idx], dtype=float),
                        nan=0.0,
                        posinf=0.0,
                        neginf=0.0,
                    ),
                    dtype=np.float32,
                )
            else:
                row_idx = int(max(0, current_step)) + int(window_size) - 1
                fundamental_values = get_symbol_env_fundamental_values_fn(env, row_idx)
                market_view = build_symbol_market_observation_view_fn(
                    data=getattr(env, "data", symbol_to_df.get(str(symbol), pd.DataFrame())),
                    current_step=int(max(0, current_step)),
                    window_size=int(window_size),
                    fundamental_features=fundamental_features,
                    fundamental_values=fundamental_values,
                    enable_sector_features=bool(enable_sector_features),
                    enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
                    enable_sector_raw_facts=bool(enable_sector_raw_facts),
                    enable_cyq_features=bool(enable_cyq_features),
                    enable_market_env_features=bool(enable_market_env_features),
                    enable_market_env_probe_features=bool(enable_market_env_probe_features),
                    enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                    enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
                    enable_stock_behavior_features=bool(enable_stock_behavior_features),
                    enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
                    state_standardization_mode=str(state_standardization_mode),
                    precomputed_market_state_matrix=precomputed_market_state_matrix,
                )
                market_state = np.asarray(market_view.get("market_state"), dtype=np.float32)
        except diagnostic_exceptions as exc:
            raise RuntimeError(f"rl_market_observation_build_failed:{symbol}:{exc}") from exc
        market_state_cache[cache_key] = market_state.copy()
    view = dict(symbol_view or {})
    close0 = (
        _float_or_zero(view.get("current_price"))
        if view
        else _float_or_zero(get_step_price_fn(env=env, current_step=int(current_step), for_trade=False))
    )
    shares = _float_or_zero(view.get("shares")) if view else float(positions.get(str(symbol), 0.0) or 0.0)
    runtime_risk_meta = (
        _mapping_or_empty(view.get("runtime_risk_meta"))
        if view
        else _mapping_or_empty(extract_runtime_risk_meta_from_env_fn(env))
    )
    max_position_size = _float_or_zero(runtime_risk_meta.get("max_position_size") or 0.8)
    portfolio_state = build_portfolio_observation_features_fn(
        cash=float(cash),
        shares_held=float(shares),
        close0=float(close0),
        max_position_size=float(max_position_size),
        total_portfolio_value=float(total_portfolio_value),
    )
    slot_position_context = (
        build_slot_position_context_features_from_view_fn(
            symbol_view=view,
            total_portfolio_value=float(total_portfolio_value),
        )
        if view
        else build_slot_position_context_features_fn(
            symbol=str(symbol),
            current_step=int(current_step),
            total_portfolio_value=float(total_portfolio_value),
            for_trade=False,
        )
    )
    blocks = [market_state, np.asarray(portfolio_state, dtype=np.float32),
              np.asarray(slot_position_context, dtype=np.float32)]
    if execution_lot_size is not None or execution_quantity_rule:
        reference_lot_size = (
            get_buy_quantity_rule(str(symbol)).minimum
            if execution_quantity_rule
            else int(execution_lot_size or 0)
        )
        blocks.append(np.asarray([build_reference_buy_lot_nav_ratio(
            current_price=close0, total_portfolio_value=total_portfolio_value,
            lot_size=reference_lot_size,
        )], dtype=np.float32))
    return np.concatenate(blocks).astype(np.float32)
