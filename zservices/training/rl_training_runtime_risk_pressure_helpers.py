"""
文件路径：zservices/training/rl_training_runtime_risk_pressure_helpers.py
文件名：rl_training_runtime_risk_pressure_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 risk pressure 汇总计算逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import SupportsFloat, SupportsIndex

RISK_PRESSURE_SEMANTICS_FORMAL_TRADING_POLICY = "formal_trading_policy_v1"

JsonDict = dict[str, object]
SymbolEnvGetter = Callable[[str], object]
RiskPressureCallback = Callable[..., object]
StopLossSignalEvaluator = Callable[..., Mapping[str, object]]
CloseSeriesGetter = Callable[..., list[float]]
MarketEnvLabelGetter = Callable[..., object]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _float_or_zero(value: object) -> float:
    raw = value or 0.0
    try:
        if not isinstance(raw, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            raise TypeError(f"expected numeric risk pressure value, got {type(value).__name__}")
        return float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        if isinstance(raw, (str, bytes, bytearray)):
            raise
        raise TypeError(f"expected numeric risk pressure value, got {type(value).__name__}") from exc


def normalize_risk_pressure_semantics(value: object) -> str:
    text = str(value or "").strip().lower()
    if text in {"risk_manager_fixed_threshold_v1", "legacy", "fixed_threshold", "risk_manager"}:
        raise ValueError(f"retired risk_pressure_semantics is not allowed: {text}")
    if text in {
        "",
        "formal_trading_policy_v1",
        "formal_trading_policy",
        "trading_policy",
        "trading_policy_stop_loss",
    }:
        return RISK_PRESSURE_SEMANTICS_FORMAL_TRADING_POLICY
    raise ValueError(f"unsupported risk_pressure_semantics: {text}")


def build_risk_pressure_summary(
    *,
    active_symbols: list[str],
    seat_symbol_count: int,
    positions: dict[str, float],
    avg_costs: dict[str, float],
    current_step: int,
    slot_action_plans: Sequence[Mapping[str, object]],
    get_or_create_symbol_env_fn: SymbolEnvGetter,
    get_step_price_fn: RiskPressureCallback,
    risk_pressure_semantics: str = RISK_PRESSURE_SEMANTICS_FORMAL_TRADING_POLICY,
    evaluate_stop_loss_signal_fn: StopLossSignalEvaluator | None = None,
    get_close_series_fn: CloseSeriesGetter | None = None,
    get_market_env_label_fn: MarketEnvLabelGetter | None = None,
    policy_config_override: Mapping[str, object] | None = None,
    resolve_risk_signal_fn: RiskPressureCallback | None = None,
) -> tuple[JsonDict, float]:
    semantics = normalize_risk_pressure_semantics(risk_pressure_semantics)
    per_symbol: JsonDict = {}
    stop_loss_count = 0
    take_profit_count = 0
    reward_adjustment = 0.0
    for slot_idx, sym in enumerate(active_symbols[: int(seat_symbol_count)]):
        shares = float(positions.get(sym, 0.0) or 0.0)
        avg_cost = float(avg_costs.get(sym, 0.0) or 0.0)
        if shares <= 0.0 or avg_cost <= 0.0:
            continue
        env = get_or_create_symbol_env_fn(sym)
        current_price = _float_or_zero(get_step_price_fn(env=env, current_step=int(current_step), for_trade=True))
        if current_price <= 0.0:
            continue
        formal_stop_loss: JsonDict = {}
        if callable(resolve_risk_signal_fn):
            resolved_signal = _dict_or_empty(
                resolve_risk_signal_fn(
                    symbol=str(sym),
                    env=env,
                    current_step=int(current_step),
                    for_trade=True,
                    avg_cost=float(avg_cost),
                    current_price=float(current_price),
                )
            )
            formal_stop_loss = _dict_or_empty(resolved_signal.get("formal_stop_loss"))
            signal = str(resolved_signal.get("signal") or "hold")
        elif evaluate_stop_loss_signal_fn is not None:
            closes = (
                get_close_series_fn(env=env, current_step=int(current_step), for_trade=True, lookback_days=60)
                if get_close_series_fn is not None
                else None
            )
            market_env = (
                get_market_env_label_fn(env=env, current_step=int(current_step), for_trade=True)
                if get_market_env_label_fn is not None
                else "unknown"
            )
            formal_stop_loss = _dict_or_empty(
                evaluate_stop_loss_signal_fn(
                    symbol=str(sym),
                    cost_price=float(avg_cost),
                    current_price=float(current_price),
                    market_env=str(market_env or "unknown"),
                    closes=closes,
                    plan_context="team",
                    policy_config_override=policy_config_override,
                )
            )
            signal = "stop_loss" if str(formal_stop_loss.get("signal") or "") == "stop_loss" else "hold"
        else:
            signal = "hold"
        pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
        action_plan = _dict_or_empty(slot_action_plans[slot_idx]) if slot_idx < len(slot_action_plans) else {}
        slot_kind = str(action_plan.get("slot_action_kind") or "hold")
        current_position_ratio_raw = action_plan.get("current_position_ratio")
        current_position_ratio = _float_or_zero(current_position_ratio_raw)
        target_position_ratio_raw = action_plan.get("target_position_ratio")
        target_position_ratio = (
            current_position_ratio if target_position_ratio_raw is None else _float_or_zero(target_position_ratio_raw)
        )
        if current_position_ratio > 0.0:
            de_risk_ratio = float(
                max(
                    0.0,
                    min(
                        1.0,
                        (float(current_position_ratio) - float(target_position_ratio))
                        / float(current_position_ratio),
                    ),
                )
            )
        else:
            de_risk_ratio = 0.0
        if slot_kind == "sell":
            response_quality = "de_risking"
        elif slot_kind == "hold":
            response_quality = "holding_risk"
        else:
            response_quality = "adding_risk"
        symbol_summary: JsonDict = {
            "signal": str(signal),
            "avg_cost": float(avg_cost),
            "current_price": float(current_price),
            "pnl_ratio": float(pnl_ratio),
            "slot_action_kind": str(slot_kind),
            "current_position_ratio": float(current_position_ratio),
            "target_position_ratio": float(target_position_ratio),
            "de_risk_ratio": float(de_risk_ratio),
            "response_quality": str(response_quality),
            "risk_pressure_semantics": str(semantics),
        }
        if formal_stop_loss:
            symbol_summary["formal_stop_loss"] = dict(formal_stop_loss)
        per_symbol[str(sym)] = symbol_summary
        if str(signal) == "stop_loss":
            stop_loss_count += 1
            if slot_kind == "sell":
                reward_adjustment += float(0.0004 + 0.0011 * de_risk_ratio)
            elif slot_kind == "hold":
                reward_adjustment -= 0.0012
            else:
                reward_adjustment -= 0.0018
    return (
        {
            "stop_loss_count": int(stop_loss_count),
            "take_profit_count": int(take_profit_count),
            "per_symbol": dict(per_symbol),
            "risk_pressure_semantics": str(semantics),
        },
        float(reward_adjustment),
    )
