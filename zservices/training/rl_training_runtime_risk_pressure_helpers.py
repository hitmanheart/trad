"""
文件路径：zservices/training/rl_training_runtime_risk_pressure_helpers.py
文件名：rl_training_runtime_risk_pressure_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 risk pressure 汇总计算逻辑。
"""

from __future__ import annotations

from typing import Any


def build_risk_pressure_summary(
    *,
    active_symbols: list[str],
    seat_symbol_count: int,
    positions: dict[str, float],
    avg_costs: dict[str, float],
    current_step: int,
    slot_action_plans: list[dict[str, Any]],
    get_or_create_symbol_env_fn: Any,
    get_step_price_fn: Any,
    risk_manager: Any,
) -> tuple[dict[str, Any], float]:
    per_symbol: dict[str, Any] = {}
    stop_loss_count = 0
    take_profit_count = 0
    reward_adjustment = 0.0
    for slot_idx, sym in enumerate(active_symbols[: int(seat_symbol_count)]):
        shares = float(positions.get(sym, 0.0) or 0.0)
        avg_cost = float(avg_costs.get(sym, 0.0) or 0.0)
        if shares <= 0.0 or avg_cost <= 0.0:
            continue
        env = get_or_create_symbol_env_fn(sym)
        current_price = get_step_price_fn(env=env, current_step=int(current_step), for_trade=True)
        if current_price <= 0.0:
            continue
        signal, _signal_price = risk_manager.check_stop_loss_take_profit(
            asset_id=str(sym),
            entry_price=float(avg_cost),
            current_price=float(current_price),
        )
        pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
        action_plan = dict(slot_action_plans[slot_idx] or {}) if slot_idx < len(slot_action_plans) else {}
        slot_kind = str(action_plan.get("slot_action_kind") or "hold")
        current_position_ratio_raw = action_plan.get("current_position_ratio")
        current_position_ratio = float(0.0 if current_position_ratio_raw is None else current_position_ratio_raw)
        target_position_ratio_raw = action_plan.get("target_position_ratio")
        target_position_ratio = float(
            current_position_ratio if target_position_ratio_raw is None else target_position_ratio_raw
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
        per_symbol[str(sym)] = {
            "signal": str(signal),
            "avg_cost": float(avg_cost),
            "current_price": float(current_price),
            "pnl_ratio": float(pnl_ratio),
            "slot_action_kind": str(slot_kind),
            "current_position_ratio": float(current_position_ratio),
            "target_position_ratio": float(target_position_ratio),
            "de_risk_ratio": float(de_risk_ratio),
            "response_quality": str(response_quality),
        }
        if str(signal) == "stop_loss":
            stop_loss_count += 1
            if slot_kind == "sell":
                reward_adjustment += float(0.0004 + 0.0011 * de_risk_ratio)
            elif slot_kind == "hold":
                reward_adjustment -= 0.0012
            else:
                reward_adjustment -= 0.0018
        elif str(signal) == "take_profit":
            take_profit_count += 1
            if slot_kind == "sell":
                reward_adjustment += float(0.0001 + 0.00035 * de_risk_ratio)
            elif slot_kind == "hold":
                reward_adjustment -= 0.00015
            else:
                reward_adjustment -= 0.00035
    return (
        {
            "stop_loss_count": int(stop_loss_count),
            "take_profit_count": int(take_profit_count),
            "per_symbol": dict(per_symbol),
        },
        float(reward_adjustment),
    )
