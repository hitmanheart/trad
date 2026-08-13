"""
文件路径：zservices/training/rl_training_runtime_state_helpers.py
文件名：rl_training_runtime_state_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 symbol views 收集、seat summary 构建与只读状态汇总逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import SupportsFloat, SupportsIndex

import numpy as np
import pandas as pd

JsonDict = dict[str, object]
SymbolEnvGetter = Callable[[str], object]
StateCallback = Callable[..., object]
SymbolBlockBuilder = Callable[..., np.ndarray]
JsonPayloadBuilder = Callable[..., Mapping[str, object]]
SymbolViewsCollector = Callable[..., list[JsonDict]]
RiskPressureSummaryBuilder = Callable[[list[JsonDict]], Mapping[str, object]]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _float_or_zero(value: object) -> float:
    raw = value or 0.0
    try:
        if not isinstance(raw, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            raise TypeError(f"expected numeric state view value, got {type(value).__name__}")
        return float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        if isinstance(raw, (str, bytes, bytearray)):
            raise
        raise TypeError(f"expected numeric state view value, got {type(value).__name__}") from exc


def _timestamp_or_none(value: object) -> pd.Timestamp | None:
    if value is None:
        return None
    if not isinstance(value, (str, int, float, date, datetime, np.datetime64, pd.Timestamp)):
        return None
    try:
        return pd.Timestamp(value)
    except (TypeError, ValueError):
        return None


def collect_state_symbol_views(
    *,
    current_step: int,
    for_trade: bool,
    step_symbol_views_cache: dict[tuple[int, bool], tuple[float, list[JsonDict]]],
    live_balance: float,
    seat_symbol_count: int,
    active_symbols: list[str],
    get_total_portfolio_value_fn: StateCallback,
    get_or_create_symbol_env_fn: SymbolEnvGetter,
    get_step_price_fn: StateCallback,
    get_step_date_fn: StateCallback,
    positions: dict[str, float],
    avg_costs: dict[str, float],
    extract_runtime_risk_meta_from_env_fn: StateCallback,
    get_sellable_shares_fn: StateCallback,
    risk_manager: object,
    resolve_symbol_risk_threshold_fn: StateCallback,
    resolve_risk_signal_fn: StateCallback | None = None,
    get_holding_age_ratio_fn: StateCallback | None = None,
) -> list[JsonDict]:
    cache_key = (int(current_step), bool(for_trade))
    cached = step_symbol_views_cache.get(cache_key)
    if cached is not None:
        cached_balance, cached_views = cached
        if abs(float(cached_balance) - float(live_balance)) <= 1e-9:
            return [dict(view) for view in cached_views]
    total_pv = _float_or_zero(get_total_portfolio_value_fn(current_step=int(current_step), for_trade=bool(for_trade)))
    views: list[JsonDict] = []
    for sym in active_symbols[: int(seat_symbol_count)]:
        env = get_or_create_symbol_env_fn(sym)
        current_price = _float_or_zero(get_step_price_fn(env=env, current_step=int(current_step), for_trade=bool(for_trade)))
        current_date = get_step_date_fn(env=env, current_step=int(current_step), for_trade=bool(for_trade))
        shares = float(positions.get(sym, 0.0) or 0.0)
        avg_cost = float(avg_costs.get(sym, 0.0) or 0.0)
        runtime_risk_meta = _dict_or_empty(extract_runtime_risk_meta_from_env_fn(env))
        current_position_value = float(max(0.0, shares * current_price)) if current_price > 0.0 else 0.0
        sellable_shares = 0.0
        locked_shares = 0.0
        signal = "hold"
        pnl_ratio = 0.0
        stop_loss_progress_ratio = 0.0
        take_profit_progress_ratio = 0.0
        formal_stop_loss: JsonDict = {}
        risk_pressure_semantics = ""
        suppress_take_profit_pressure = False
        holding_age_ratio_20d = 0.0
        if shares > 0.0 and current_price > 0.0:
            sellable_shares = _float_or_zero(
                get_sellable_shares_fn(
                    symbol=str(sym),
                    current_date=_timestamp_or_none(current_date),
                )
            )
            locked_shares = float(max(0.0, shares - sellable_shares))
        if shares > 0.0 and avg_cost > 0.0 and current_price > 0.0:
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
                formal_stop_loss = _dict_or_empty(resolved_signal.get("formal_stop_loss"))
                risk_pressure_semantics = str(resolved_signal.get("risk_pressure_semantics") or "")
                suppress_take_profit_pressure = str(risk_pressure_semantics) == "formal_trading_policy_v1"
            elif str(resolved_signal or "").strip():
                signal = str(resolved_signal or "hold")
            else:
                signal = "hold"
            pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost))
            env_risk_params = _dict_or_empty(getattr(env, "risk_params", {}))
            stop_loss_threshold = _float_or_zero(
                resolve_symbol_risk_threshold_fn(
                    symbol=str(sym),
                    env_risk_params=env_risk_params,
                    key="stop_loss_threshold",
                    default=0.06,
                )
            )
            if stop_loss_threshold > 0.0:
                stop_loss_progress_ratio = float(
                    max(0.0, min(2.0, max(0.0, -float(pnl_ratio)) / float(stop_loss_threshold)))
                )
            take_profit_threshold = (
                0.0
                if bool(suppress_take_profit_pressure)
                else _float_or_zero(
                    resolve_symbol_risk_threshold_fn(
                        symbol=str(sym),
                        env_risk_params=env_risk_params,
                        key="take_profit_threshold",
                        default=0.15,
                    )
                )
            )
            if take_profit_threshold > 0.0:
                take_profit_progress_ratio = float(
                    max(0.0, min(2.0, max(0.0, float(pnl_ratio)) / float(take_profit_threshold)))
                )
        if shares > 0.0 and callable(get_holding_age_ratio_fn):
            holding_age_ratio_20d = _float_or_zero(
                get_holding_age_ratio_fn(
                    symbol=str(sym),
                    current_date=_timestamp_or_none(current_date),
                )
            )
        views.append(
            {
                "symbol": str(sym),
                "env": env,
                "current_step": int(current_step),
                "for_trade": bool(for_trade),
                "total_portfolio_value": float(total_pv),
                "current_price": float(current_price),
                "current_date": current_date,
                "shares": float(shares),
                "avg_cost": float(avg_cost),
                "current_position_value": float(current_position_value),
                "sellable_shares": float(sellable_shares),
                "locked_shares": float(locked_shares),
                "signal": str(signal),
                "pnl_ratio": float(pnl_ratio),
                "stop_loss_progress_ratio": float(stop_loss_progress_ratio),
                "take_profit_progress_ratio": float(take_profit_progress_ratio),
                "runtime_risk_meta": dict(runtime_risk_meta),
                "formal_stop_loss": dict(formal_stop_loss),
                "risk_pressure_semantics": str(risk_pressure_semantics),
                "holding_age_ratio_20d": float(
                    max(0.0, min(1.0, holding_age_ratio_20d))
                ),
            }
        )
    step_symbol_views_cache[cache_key] = (
        float(live_balance),
        [dict(view) for view in views],
    )
    return views


def build_state_vector(
    *,
    symbol_views: list[JsonDict],
    current_step: int,
    cash_balance: float,
    per_symbol_obs_dim: int,
    seat_symbol_count: int,
    build_symbol_block_fn: SymbolBlockBuilder,
    build_live_risk_pressure_summary_from_symbol_views_fn: RiskPressureSummaryBuilder,
    build_buy_side_risk_controls_fn: JsonPayloadBuilder,
    seat_global_observation: np.ndarray | None = None,
) -> np.ndarray:
    total_pv = _float_or_zero(symbol_views[0].get("total_portfolio_value")) if symbol_views else 0.0
    blocks: list[np.ndarray] = []
    for view in symbol_views:
        sym = str(view.get("symbol") or "")
        env = view.get("env")
        blocks.append(
            build_symbol_block_fn(
                symbol=sym,
                env=env,
                current_step=int(current_step),
                cash=float(cash_balance),
                total_portfolio_value=float(total_pv),
                symbol_view=view,
            )
        )
    zero_block = np.zeros(int(per_symbol_obs_dim), dtype=np.float32)
    while len(blocks) < int(seat_symbol_count):
        blocks.append(zero_block.copy())
    position_value = float(max(0.0, total_pv - float(cash_balance)))
    cash_ratio = float(cash_balance / total_pv) if total_pv > 0.0 else 1.0
    total_position_ratio = float(position_value / total_pv) if total_pv > 0.0 else 0.0
    holding_count = int(sum(1 for view in symbol_views if _float_or_zero(view.get("shares")) > 0.0))
    tradable_slots = int(sum(1 for view in symbol_views if _float_or_zero(view.get("current_price")) > 0.0))
    seat_sellable_value = 0.0
    seat_locked_value = 0.0
    seat_position_values = [
        _float_or_zero(view.get("current_position_value"))
        for view in symbol_views
        if _float_or_zero(view.get("current_position_value")) > 0.0
    ]
    for view in symbol_views:
        current_price = _float_or_zero(view.get("current_price"))
        if current_price <= 0.0:
            continue
        seat_sellable_value += float(max(0.0, _float_or_zero(view.get("sellable_shares")) * current_price))
        seat_locked_value += float(max(0.0, _float_or_zero(view.get("locked_shares")) * current_price))
    seat_sellable_position_ratio = float(seat_sellable_value / total_pv) if total_pv > 0.0 else 0.0
    seat_locked_position_ratio = float(seat_locked_value / total_pv) if total_pv > 0.0 else 0.0
    seat_top_position_ratio = (
        float(max(seat_position_values) / total_pv) if total_pv > 0.0 and seat_position_values else 0.0
    )
    if position_value > 0.0 and seat_position_values:
        seat_position_concentration_hhi = float(
            sum((float(v) / float(position_value)) ** 2 for v in seat_position_values if float(v) > 0.0)
        )
    else:
        seat_position_concentration_hhi = 0.0
    live_risk_pressure_summary = build_live_risk_pressure_summary_from_symbol_views_fn(symbol_views)
    live_buy_side_risk_controls = build_buy_side_risk_controls_fn(
        risk_pressure_summary=dict(live_risk_pressure_summary),
        buy_request_count=int(seat_symbol_count),
    )
    stop_loss_pressure_ratio = float(
        min(1.0, _float_or_zero(live_risk_pressure_summary.get("stop_loss_count")) / float(max(1, seat_symbol_count)))
    )
    take_profit_pressure_ratio = float(
        min(
            1.0,
            _float_or_zero(live_risk_pressure_summary.get("take_profit_count")) / float(max(1, seat_symbol_count)),
        )
    )
    cash_reserve_hint_ratio = float(
        min(1.0, max(0.0, _float_or_zero(live_buy_side_risk_controls.get("cash_reserve_ratio"))))
    )
    cash_reserve_surplus_ratio = float(max(0.0, min(1.0, cash_ratio - cash_reserve_hint_ratio)))
    cash_reserve_gap_ratio = float(max(0.0, min(1.0, cash_reserve_hint_ratio - cash_ratio)))
    seat_summary = np.asarray(
        [
            float(max(0.0, min(1.0, cash_ratio))),
            float(max(0.0, min(1.0, total_position_ratio))),
            float(max(0.0, min(1.0, float(holding_count) / float(max(1, seat_symbol_count))))),
            float(max(0.0, min(1.0, float(tradable_slots) / float(max(1, seat_symbol_count))))),
            float(max(0.0, min(1.0, seat_sellable_position_ratio))),
            float(max(0.0, min(1.0, seat_locked_position_ratio))),
            float(max(0.0, min(1.0, seat_top_position_ratio))),
            float(max(0.0, min(1.0, seat_position_concentration_hhi))),
            float(stop_loss_pressure_ratio),
            float(take_profit_pressure_ratio),
            float(cash_reserve_hint_ratio),
            float(cash_reserve_surplus_ratio),
            float(cash_reserve_gap_ratio),
        ],
        dtype=np.float32,
    )
    global_observation = (
        np.asarray(seat_global_observation, dtype=np.float32).reshape(-1)
        if seat_global_observation is not None
        else np.zeros(0, dtype=np.float32)
    )
    return np.concatenate([*blocks, global_observation, seat_summary]).astype(np.float32)


def build_holding_style_summary_from_symbol_views(
    *,
    symbol_views: list[JsonDict],
    preferred_holding_count_min: int | None,
    preferred_holding_count_max: int | None,
    holding_count_penalty_coef: float,
    seat_symbol_count: int,
    build_payload_fn: JsonPayloadBuilder,
) -> JsonDict:
    result = build_payload_fn(
        symbol_views=symbol_views,
        preferred_holding_count_min=preferred_holding_count_min,
        preferred_holding_count_max=preferred_holding_count_max,
        holding_count_penalty_coef=float(holding_count_penalty_coef),
        seat_symbol_count=int(seat_symbol_count),
    )
    return _dict_or_empty(result)


def build_live_risk_pressure_summary(
    *,
    current_step: int,
    for_trade: bool,
    collect_state_symbol_views_fn: SymbolViewsCollector,
    build_live_risk_pressure_summary_from_symbol_views_fn: RiskPressureSummaryBuilder,
) -> JsonDict:
    result = build_live_risk_pressure_summary_from_symbol_views_fn(
        collect_state_symbol_views_fn(
            current_step=int(current_step),
            for_trade=bool(for_trade),
        )
    )
    return _dict_or_empty(result)
