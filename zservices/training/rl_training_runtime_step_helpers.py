"""
文件路径：zservices/training/rl_training_runtime_step_helpers.py
文件名：rl_training_runtime_step_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv.step 的卖出执行、买入执行与 info 汇总逻辑。
"""

from __future__ import annotations

from typing import Any, TypedDict

JsonDict = dict[str, object]


class BuyExecutionResult(TypedDict):
    invalid_count: int
    turnover_value: float
    allocation_scale: float
    base_allocation_scale: float
    risk_cash_reserve_ratio: float
    risk_buy_scale_cap_hint: float
    reserved_cash_target: float
    pre_buy_balance: float
    buy_side_risk_controls: dict[str, float]


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def build_sell_priority_sort_key(
    *,
    signal: str,
    pnl_ratio: float,
    desired_sell_value: float,
) -> tuple[int, float, float]:
    signal0 = str(signal or "hold")
    if signal0 == "stop_loss":
        return (0, float(pnl_ratio), -float(desired_sell_value))
    if signal0 == "take_profit":
        return (1, -float(pnl_ratio), -float(desired_sell_value))
    return (2, -abs(float(pnl_ratio)), -float(desired_sell_value))


def build_buy_side_risk_controls(
    *,
    seat_symbol_count: int,
    risk_pressure_summary: dict[str, Any],
    buy_request_count: int,
) -> dict[str, float]:
    if int(buy_request_count) <= 0:
        return {
            "stop_loss_count": float(int((risk_pressure_summary or {}).get("stop_loss_count") or 0)),
            "take_profit_count": float(int((risk_pressure_summary or {}).get("take_profit_count") or 0)),
            "cash_reserve_ratio": 0.0,
            "buy_scale_cap_hint": 1.0,
        }
    seat_n = float(max(1, int(seat_symbol_count)))
    stop_loss_count = float(int((risk_pressure_summary or {}).get("stop_loss_count") or 0))
    take_profit_count = float(int((risk_pressure_summary or {}).get("take_profit_count") or 0))
    stop_loss_ratio = float(stop_loss_count / seat_n)
    take_profit_ratio = float(take_profit_count / seat_n)
    cash_reserve_ratio = float(min(0.75, 0.50 * stop_loss_ratio + 0.20 * take_profit_ratio))
    if stop_loss_count > 0.0:
        cash_reserve_ratio = float(max(cash_reserve_ratio, 0.20))
    elif take_profit_count > 0.0:
        cash_reserve_ratio = float(max(cash_reserve_ratio, 0.05))
    return {
        "stop_loss_count": float(stop_loss_count),
        "take_profit_count": float(take_profit_count),
        "cash_reserve_ratio": float(cash_reserve_ratio),
        "buy_scale_cap_hint": float(max(0.0, 1.0 - cash_reserve_ratio)),
    }


def prune_continuous_weak_buy_requests(
    *,
    buy_requests: list[dict[str, Any]],
    lot_size: int,
) -> list[dict[str, Any]]:
    requests = list(buy_requests)
    if len(requests) <= 1:
        return requests

    lot = int(max(1, int(lot_size)))

    def _original_requested_value(item: dict[str, Any]) -> float:
        return float(
            item.get("requested_value_before_min_trade_guard")
            or item.get("requested_value")
            or 0.0
        )

    def _guarded_requested_value(item: dict[str, Any]) -> float:
        return float(item.get("requested_value") or 0.0)

    def _is_guarded_sub_lot_request(item: dict[str, Any]) -> bool:
        current_price = float(item.get("current_price") or 0.0)
        lot_value = float(max(0.0, current_price * float(lot)))
        if current_price <= 0.0 or lot_value <= 0.0:
            return False
        original_requested_value = _original_requested_value(item)
        guarded_requested_value = _guarded_requested_value(item)
        return bool(
            original_requested_value + 1e-9 < lot_value
            and guarded_requested_value + 1e-9 >= lot_value
        )

    weak_requests = [item for item in requests if _is_guarded_sub_lot_request(item)]
    if not weak_requests:
        return requests

    if any(not _is_guarded_sub_lot_request(item) for item in requests):
        return [item for item in requests if not _is_guarded_sub_lot_request(item)]

    strongest_weak_request = max(
        weak_requests,
        key=lambda item: (
            _original_requested_value(item),
            _guarded_requested_value(item),
            -int(item.get("slot_index") or 0),
            str(item.get("symbol") or ""),
        ),
    )
    return [item for item in requests if (item is strongest_weak_request or not _is_guarded_sub_lot_request(item))]


def execute_sell_requests(
    *,
    env: Any,
    sell_requests_sorted: list[dict[str, Any]],
    trades: list[dict[str, Any]],
    turnover_value: float,
) -> float:
    updated_turnover_value = float(turnover_value)
    for sell_rank, req in enumerate(sell_requests_sorted):
        sym = str(req.get("symbol") or "")
        current_price = float(req.get("current_price") or 0.0)
        shares = float(env._positions.get(sym, 0.0) or 0.0)
        sellable_shares = float(req.get("sellable_shares") or 0.0)
        current_date = req.get("current_date")
        trade_value = float(
            min(
                float(req.get("trade_value") or 0.0),
                float(shares * current_price),
                float(sellable_shares * current_price),
            )
        )
        if current_price <= 0.0 or shares <= 0.0 or trade_value <= 0.0 or sellable_shares <= 0.0:
            continue
        requested_shares_to_sell = float(min(shares, sellable_shares, trade_value / current_price))
        shares_to_sell = env._consume_sellable_lots(
            symbol=str(sym),
            shares_to_sell=float(requested_shares_to_sell),
            current_date=current_date,
        )
        if shares_to_sell <= 0.0:
            continue
        trade_value = float(shares_to_sell * current_price)
        env._balance += trade_value
        updated_turnover_value += abs(trade_value)
        env._positions[sym] = float(max(0.0, shares - shares_to_sell))
        if float(env._positions.get(sym, 0.0) or 0.0) <= 1e-12:
            env._positions[sym] = 0.0
            env._avg_costs[sym] = 0.0
            env._purchase_dates[sym] = []
        env._record_trade(
            trades=trades,
            side="sell",
            symbol=sym,
            executed=True,
            shares=float(shares_to_sell),
            price=float(current_price),
            value=float(trade_value),
            slot_index=int(req.get("slot_index") or 0),
            target_bucket_id=req.get("target_bucket_id"),
            target_position_ratio=float(req.get("target_position_ratio") or 0.0),
            sellable_shares=float(sellable_shares),
            sell_priority_signal=str(req.get("signal") or "hold"),
            sell_priority_rank=int(sell_rank),
            sell_priority_key=list(req.get("priority_key") or []),
            realized_pnl_ratio=float(req.get("pnl_ratio") or 0.0),
        )
        env._record_sell_execution_diagnostic(
            signal=str(req.get("signal") or "hold"),
            pnl_ratio=float(req.get("pnl_ratio") or 0.0),
        )
    return float(updated_turnover_value)


def execute_buy_requests(
    *,
    env: Any,
    buy_requests: list[dict[str, Any]],
    slot_action_plans: list[dict[str, Any]],
    trades: list[dict[str, Any]],
    invalid_count: int,
    turnover_value: float,
    lot_size: int,
) -> BuyExecutionResult:
    buy_requests_sorted = sorted(
        list(buy_requests),
        key=lambda item: (
            -float(
                item.get("requested_value_before_min_trade_guard")
                or item.get("requested_value")
                or 0.0
            ),
            -float(item.get("requested_value") or 0.0),
            int(item.get("slot_index") or 0),
            str(item.get("symbol") or ""),
        ),
    )
    total_requested_buy_value = float(
        sum(float(item.get("requested_value") or 0.0) for item in buy_requests_sorted)
    )
    base_allocation_scale = (
        float(min(1.0, float(env._balance) / total_requested_buy_value))
        if total_requested_buy_value > 0.0
        else 0.0
    )
    pre_buy_risk_pressure_summary, _pre_buy_reward_adjustment = env._build_risk_pressure_summary(
        slot_action_plans=list(slot_action_plans),
    )
    buy_side_risk_controls = env._build_buy_side_risk_controls(
        risk_pressure_summary=dict(pre_buy_risk_pressure_summary),
        buy_request_count=int(len(buy_requests)),
    )
    env._record_cash_reserve_diagnostic(
        buy_side_risk_controls if isinstance(buy_side_risk_controls, dict) else {}
    )
    risk_cash_reserve_ratio = float(buy_side_risk_controls.get("cash_reserve_ratio") or 0.0)
    risk_buy_scale_cap_hint = float(buy_side_risk_controls.get("buy_scale_cap_hint") or 1.0)
    allocation_scale = float(base_allocation_scale)
    pre_buy_balance = float(env._balance)
    reserved_cash_target = float(pre_buy_balance * risk_cash_reserve_ratio)
    updated_invalid_count = int(invalid_count)
    updated_turnover_value = float(turnover_value)

    for req in buy_requests_sorted:
        sym = str(req.get("symbol") or "")
        current_price = float(req.get("current_price") or 0.0)
        requested_value = float(req.get("requested_value") or 0.0)
        requested_value_before_min_trade_guard = float(
            req.get("requested_value_before_min_trade_guard")
            or requested_value
            or 0.0
        )
        buy_diag_index = int(req.get("buy_diag_index") or 0)
        value_to_buy = float(min(env._balance, requested_value * allocation_scale))
        lot_value = float(max(0.0, float(current_price) * float(lot_size)))
        if (
            current_price > 0.0
            and lot_value > 0.0
            and requested_value_before_min_trade_guard + 1e-9 < requested_value
            and value_to_buy + 1e-9 < lot_value
            and float(env._balance) + 1e-9 >= lot_value
        ):
            value_to_buy = float(lot_value)
        requested_shares = float(value_to_buy / current_price) if current_price > 0.0 else 0.0
        shares_to_buy = env._round_down_buy_shares_to_lot_size(requested_shares)
        executed_buy_value = (
            float(shares_to_buy * current_price)
            if shares_to_buy > 0.0 and current_price > 0.0
            else 0.0
        )
        if current_price <= 0.0 or value_to_buy <= 0.0:
            env._record_buy_execution_first_pass(
                request_index=int(buy_diag_index),
                requested_shares=float(requested_shares),
                executed_shares=0.0,
                executed_value=0.0,
            )
            updated_invalid_count += 1
            env._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=False,
                reason="no_cash" if value_to_buy <= 0.0 else "invalid_price",
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                requested_buy_value=float(requested_value),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            )
            continue
        if shares_to_buy <= 0.0 or executed_buy_value <= 0.0:
            env._record_buy_execution_first_pass(
                request_index=int(buy_diag_index),
                requested_shares=float(requested_shares),
                executed_shares=0.0,
                executed_value=0.0,
            )
            updated_invalid_count += 1
            env._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=False,
                reason="lot_size_blocked",
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                requested_buy_value=float(requested_value),
                requested_buy_shares=float(requested_shares),
                buy_lot_size=int(lot_size),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            )
            continue
        shares = float(env._positions.get(sym, 0.0) or 0.0)
        env._balance -= float(executed_buy_value)
        old_position_value = float(shares * float(env._avg_costs.get(sym, 0.0) or 0.0))
        env._positions[sym] = float(shares + shares_to_buy)
        total_shares = float(env._positions[sym] or 0.0)
        if total_shares > 0.0:
            env._avg_costs[sym] = float((old_position_value + float(executed_buy_value)) / total_shares)
        current_date = req.get("current_date")
        if current_date is not None:
            env._purchase_dates.setdefault(sym, []).append((current_date, float(shares_to_buy)))
        updated_turnover_value += abs(float(executed_buy_value))
        env._record_buy_execution_first_pass(
            request_index=int(buy_diag_index),
            requested_shares=float(requested_shares),
            executed_shares=float(shares_to_buy),
            executed_value=float(executed_buy_value),
        )
        env._record_trade(
            trades=trades,
            side="buy",
            symbol=sym,
            executed=True,
            shares=float(shares_to_buy),
            price=float(current_price),
            value=float(executed_buy_value),
            slot_index=int(req.get("slot_index") or 0),
            target_bucket_id=req.get("target_bucket_id"),
            target_position_ratio=float(req.get("target_position_ratio") or 0.0),
            requested_buy_value=float(requested_value),
            requested_buy_shares=float(requested_shares),
            buy_lot_size=int(lot_size),
            base_allocation_scale=float(base_allocation_scale),
            allocation_scale=float(allocation_scale),
            risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
        )

    buy_reallocation_rank = 0
    while env._balance > 0.0 and buy_requests:
        candidates: list[dict[str, Any]] = []
        for req in buy_requests:
            current_price = float(req.get("current_price") or 0.0)
            requested_value = float(req.get("requested_value") or 0.0)
            buy_diag_index = int(req.get("buy_diag_index") or 0)
            if current_price <= 0.0:
                continue
            lot_value = float(current_price * float(lot_size))
            if lot_value <= 0.0 or lot_value > float(env._balance) + 1e-9:
                continue
            stats = _as_dict(env._episode_buy_diagnostics)
            rows = _as_list(stats.get("requests"))
            row = _as_dict(rows[buy_diag_index]) if 0 <= buy_diag_index < len(rows) else {}
            executed_value = float(row.get("executed_value") or 0.0)
            remaining_value = float(max(0.0, requested_value - executed_value))
            if remaining_value + 1e-9 < lot_value:
                continue
            candidates.append(
                {
                    "request": req,
                    "lot_value": float(lot_value),
                    "remaining_value": float(remaining_value),
                    "requested_value_before_min_trade_guard": float(
                        req.get("requested_value_before_min_trade_guard")
                        or req.get("requested_value")
                        or 0.0
                    ),
                    "buy_diag_index": int(buy_diag_index),
                }
            )
        if not candidates:
            break
        chosen = sorted(
            candidates,
            key=lambda item: (
                -float(item.get("requested_value_before_min_trade_guard") or 0.0),
                -float(item.get("remaining_value") or 0.0),
                -float(item.get("lot_value") or 0.0),
                int(_as_dict(item.get("request")).get("slot_index") or 0),
                str(_as_dict(item.get("request")).get("symbol") or ""),
            ),
        )[0]
        req = _as_dict(chosen.get("request"))
        sym = str(req.get("symbol") or "")
        current_price = float(req.get("current_price") or 0.0)
        lot_value = float(chosen.get("lot_value") or 0.0)
        if not sym or current_price <= 0.0 or lot_value <= 0.0 or lot_value > float(env._balance) + 1e-9:
            break
        shares = float(env._positions.get(sym, 0.0) or 0.0)
        shares_to_buy = float(lot_size)
        env._balance -= float(lot_value)
        old_position_value = float(shares * float(env._avg_costs.get(sym, 0.0) or 0.0))
        env._positions[sym] = float(shares + shares_to_buy)
        total_shares = float(env._positions[sym] or 0.0)
        if total_shares > 0.0:
            env._avg_costs[sym] = float((old_position_value + float(lot_value)) / total_shares)
        current_date = req.get("current_date")
        if current_date is not None:
            env._purchase_dates.setdefault(sym, []).append((current_date, float(shares_to_buy)))
        updated_turnover_value += abs(float(lot_value))
        env._record_buy_execution_reallocation(
            request_index=int(chosen.get("buy_diag_index") or 0),
            executed_shares=float(shares_to_buy),
            executed_value=float(lot_value),
        )
        env._record_trade(
            trades=trades,
            side="buy",
            symbol=sym,
            executed=True,
            shares=float(shares_to_buy),
            price=float(current_price),
            value=float(lot_value),
            slot_index=int(req.get("slot_index") or 0),
            target_bucket_id=req.get("target_bucket_id"),
            target_position_ratio=float(req.get("target_position_ratio") or 0.0),
            requested_buy_value=float(req.get("requested_value") or 0.0),
            requested_buy_shares=float(float(req.get("requested_value") or 0.0) / float(current_price)),
            buy_lot_size=int(lot_size),
            base_allocation_scale=float(base_allocation_scale),
            allocation_scale=float(allocation_scale),
            risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            buy_reallocation_fill=True,
            buy_reallocation_rank=int(buy_reallocation_rank),
        )
        buy_reallocation_rank += 1

    return {
        "invalid_count": int(updated_invalid_count),
        "turnover_value": float(updated_turnover_value),
        "allocation_scale": float(allocation_scale),
        "base_allocation_scale": float(base_allocation_scale),
        "risk_cash_reserve_ratio": float(risk_cash_reserve_ratio),
        "risk_buy_scale_cap_hint": float(risk_buy_scale_cap_hint),
        "reserved_cash_target": float(reserved_cash_target),
        "pre_buy_balance": float(pre_buy_balance),
        "buy_side_risk_controls": dict(buy_side_risk_controls),
    }


def build_step_info_payload(
    *,
    env: Any,
    env_family: str,
    trades: list[dict[str, Any]],
    invalid_count: int,
    turnover_value: float,
    estimated_fee_value: float,
    estimated_fee_ratio: float,
    fee_reward_model: str,
    slot_action_plans: list[dict[str, Any]],
    allocation_scale: float,
    base_allocation_scale: float,
    buy_requests: list[dict[str, Any]],
    risk_cash_reserve_ratio: float,
    risk_buy_scale_cap_hint: float,
    reserved_cash_target: float,
    pre_buy_balance: float,
    buy_side_risk_controls: dict[str, Any],
    sell_requests_sorted: list[dict[str, Any]],
    risk_pressure_summary: dict[str, Any],
    risk_pressure_reward_adjustment_raw: float,
    risk_pressure_reward_adjustment: float,
    reward_candidate_shaping: dict[str, Any],
    reward_candidate_adjustment: float,
    holding_style_summary: dict[str, Any],
    holding_count_penalty: float,
    done: bool,
    episode_metrics_payload: dict[str, Any],
) -> JsonDict:
    slot_plans = slot_action_plans[: int(env._seat_symbol_count)]
    info: JsonDict = {
        "symbols": list(env._active_symbols),
        "trades": list(trades),
        "trade_count": int(len(trades)),
        "invalid_action_count": int(invalid_count),
        "turnover_value": float(turnover_value),
        "estimated_fee_value": float(estimated_fee_value),
        "estimated_fee_ratio": float(estimated_fee_ratio),
        "fee_reward_model": str(fee_reward_model),
        "env_family": str(env_family),
        "action_space_family": str(env._action_space_family),
        "slot_action_kinds": [
            str(_as_dict(item).get("slot_action_kind") or "hold")
            for item in slot_plans
        ],
        "slot_target_bucket_ids": (
            [
                int(bucket_id)
                for item in slot_plans
                for bucket_id in [_as_dict(item).get("target_bucket_id")]
                if bucket_id is not None
            ]
            if env._uses_bucket_action_space()
            else []
        ),
        "slot_target_position_ratios": [
            float(_as_dict(item).get("target_position_ratio") or 0.0)
            for item in slot_plans
        ],
        "slot_target_position_ratio_raws": [
            float(_as_dict(item).get("target_position_ratio_raw") or 0.0)
            for item in slot_plans
        ],
        "slot_current_position_ratios": [
            float(_as_dict(item).get("current_position_ratio") or 0.0)
            for item in slot_plans
        ],
        "buy_allocation_scale": float(allocation_scale),
        "buy_base_allocation_scale": float(base_allocation_scale),
        "buy_request_count": int(len(buy_requests)),
        "buy_execution_summary": dict(env._build_buy_execution_summary()),
        "buy_side_risk_controls": {
            "cash_reserve_ratio": float(risk_cash_reserve_ratio),
            "buy_scale_cap_hint": float(risk_buy_scale_cap_hint),
            "reserved_cash_target": float(reserved_cash_target),
            "deployable_cash_target_hint": float(max(0.0, pre_buy_balance - reserved_cash_target)),
            "stop_loss_count": int(buy_side_risk_controls.get("stop_loss_count") or 0.0),
            "take_profit_count": int(buy_side_risk_controls.get("take_profit_count") or 0.0),
            "mode": "diagnostic_only",
        },
        "sell_priority_summary": {
            "sell_request_count": int(len(sell_requests_sorted)),
            "ordered_symbols": [str(item.get("symbol") or "") for item in sell_requests_sorted],
            "ordered_signals": [str(item.get("signal") or "hold") for item in sell_requests_sorted],
        },
        "sell_execution_summary": dict(env._build_sell_execution_summary()),
        "risk_pressure_summary": dict(risk_pressure_summary),
        "risk_response_summary": dict(env._build_risk_response_summary()),
        "risk_manager_runtime_state": dict(env._build_runtime_risk_manager_state_summary()),
        "risk_pressure_reward_scale": float(env._risk_pressure_reward_scale),
        "risk_pressure_reward_adjustment_raw": float(risk_pressure_reward_adjustment_raw),
        "risk_pressure_reward_adjustment": float(risk_pressure_reward_adjustment),
        "reward_candidate_shaping": dict(reward_candidate_shaping),
        "reward_candidate_reward_adjustment": float(reward_candidate_adjustment),
        "holding_style_summary": dict(holding_style_summary),
        "holding_count_penalty": float(holding_count_penalty),
    }
    bucket_action_summary = env._build_bucket_action_summary()
    if isinstance(bucket_action_summary, dict) and bucket_action_summary:
        info["bucket_action_summary"] = dict(bucket_action_summary)
    if done:
        info["episode_metrics"] = dict(episode_metrics_payload)
    return info
