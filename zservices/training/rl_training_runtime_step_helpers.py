"""
文件路径：zservices/training/rl_training_runtime_step_helpers.py
文件名：rl_training_runtime_step_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv.step 的卖出执行、买入执行与 info 汇总逻辑。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, datetime
from typing import Protocol, SupportsFloat, SupportsIndex, TypedDict

import numpy as np
import pandas as pd

from share.contracts.cost_assumptions_contract import estimate_a_share_trade_fee_reward
from share.contracts.trading_signal_contracts import get_buy_quantity_rule

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
PurchaseLot = tuple[pd.Timestamp, float]

BUY_EXECUTION_PROJECTION_TRAINING_CASH_ONLY_V1 = "training_cash_only_v1"
BUY_EXECUTION_PROJECTION_RISK_RESERVE_SHARED_CANDIDATE_V1 = "risk_reserve_shared_projection_candidate_v1"
BUY_EXECUTION_PROJECTION_RESEARCH_LOT_FLOOR_CANDIDATE_V1 = (
    "research_lot_floor_projection_candidate_v1"
)
BUY_EXECUTION_PROJECTION_RESEARCH_BUDGET_LOT_PRIORITY_CANDIDATE_V1 = (
    "research_budget_lot_priority_projection_candidate_v1"
)


def normalize_buy_execution_projection_mode(value: object) -> str:
    """Keep the established training cash behavior unless an explicit candidate is requested."""
    raw = str(value or "").strip().lower()
    if raw in {
        BUY_EXECUTION_PROJECTION_RISK_RESERVE_SHARED_CANDIDATE_V1,
        BUY_EXECUTION_PROJECTION_RESEARCH_LOT_FLOOR_CANDIDATE_V1,
        BUY_EXECUTION_PROJECTION_RESEARCH_BUDGET_LOT_PRIORITY_CANDIDATE_V1,
    }:
        return raw
    return BUY_EXECUTION_PROJECTION_TRAINING_CASH_ONLY_V1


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


class _StepExecutionEnvLike(Protocol):
    _positions: dict[str, float]
    _avg_costs: dict[str, float]
    _purchase_dates: dict[str, list[PurchaseLot]]
    _balance: float
    _episode_buy_diagnostics: JsonDict
    _seat_symbol_count: int
    _active_symbols: list[str]
    _action_space_family: str
    _risk_pressure_reward_scale: float
    _buy_execution_projection_mode: str
    _reward_mode: str

    def _consume_sellable_lots(
        self,
        *,
        symbol: str,
        shares_to_sell: float,
        current_date: pd.Timestamp | None,
    ) -> float: ...

    def _record_trade(self, *, trades: JsonRows, side: str, symbol: str, executed: bool, **kwargs: object) -> None: ...
    def _record_sell_execution_diagnostic(self, *, signal: str, pnl_ratio: float) -> None: ...
    def _build_risk_pressure_summary(self, *, slot_action_plans: JsonRows) -> tuple[JsonDict, float]: ...
    def _build_buy_side_risk_controls(
        self,
        *,
        risk_pressure_summary: JsonDict,
        buy_request_count: int,
    ) -> dict[str, float]: ...
    def _record_cash_reserve_diagnostic(self, controls: JsonDict | None) -> None: ...
    def _record_buy_execution_first_pass(
        self,
        *,
        request_index: int,
        requested_shares: float,
        executed_shares: float,
        executed_value: float,
        symbol: str,
    ) -> None: ...
    def _round_down_buy_shares_to_lot_size(self, raw_shares: float, *, symbol: str) -> float: ...
    def _record_buy_execution_reallocation(
        self,
        *,
        request_index: int,
        executed_shares: float,
        executed_value: float,
    ) -> None: ...
    def _build_buy_execution_summary(self) -> JsonDict: ...
    def _build_sell_execution_summary(self) -> JsonDict: ...
    def _build_risk_response_summary(self) -> JsonDict: ...
    def _build_runtime_risk_manager_state_summary(self) -> JsonDict: ...
    def _build_bucket_action_summary(self) -> JsonDict: ...
    def _uses_bucket_action_space(self) -> bool: ...


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _float_or_default(value: object, default: float = 0.0) -> float:
    if not value:
        return float(default)
    # Hot path: RL steps pass native/Pandas numeric scalars far more often than
    # generic numeric-compatible objects. Avoid runtime Protocol checks for them.
    if isinstance(value, int | float | np.integer | np.floating | str | bytes | bytearray):
        return float(value)
    if isinstance(value, SupportsFloat | SupportsIndex):
        return float(value)
    raise TypeError(f"expected numeric-compatible value, got {type(value).__name__}")


def _int_or_default(value: object, default: int = 0) -> int:
    if not value:
        return int(default)
    # See _float_or_default: retain the generic fallback for compatibility.
    if isinstance(value, int | float | np.integer | np.floating | str | bytes | bytearray):
        return int(value)
    if isinstance(value, SupportsIndex):
        return int(value)
    if isinstance(value, SupportsFloat):
        return int(float(value))
    raise TypeError(f"expected integer-compatible value, got {type(value).__name__}")


def _timestamp_or_none(value: object) -> pd.Timestamp | None:
    if value is None:
        return None
    if not isinstance(value, str | int | float | date | datetime | np.datetime64 | pd.Timestamp):
        return None
    try:
        return pd.Timestamp(value)
    except (TypeError, ValueError):
        return None


def _cash_fee_accounting_enabled(env: _StepExecutionEnvLike) -> bool:
    return str(env._reward_mode or "").strip().lower() == "log_return_net_fee"


def _trade_fee(
    *,
    env: _StepExecutionEnvLike,
    symbol: str,
    side: str,
    trade_value: float,
) -> float:
    if not _cash_fee_accounting_enabled(env):
        return 0.0
    return float(
        estimate_a_share_trade_fee_reward(
            symbol=str(symbol),
            side=str(side),
            trade_value=float(trade_value),
        )
    )


def _fit_affordable_buy(
    *,
    env: _StepExecutionEnvLike,
    symbol: str,
    current_price: float,
    raw_shares: float,
    available_cash: float,
) -> tuple[float, float, float]:
    rule = get_buy_quantity_rule(symbol)
    shares = float(env._round_down_buy_shares_to_lot_size(float(raw_shares), symbol=symbol))
    while shares > 0.0:
        trade_value = float(shares * float(current_price))
        fee = _trade_fee(env=env, symbol=str(symbol), side="buy", trade_value=float(trade_value))
        if trade_value + fee <= float(available_cash) + 1e-9:
            return float(shares), float(trade_value), float(fee)
        shares = float(rule.floor(shares - rule.increment))
    return 0.0, 0.0, 0.0


def _fit_buy_reallocation_increment(
    *, env: _StepExecutionEnvLike, symbol: str, current_price: float,
    executed_value: float, remaining_value: float, available_cash: float, existing_fee: float,
) -> int:
    """Fit a bounded scheduling increment within cumulative fees and cash."""
    low = 1
    high = max(0, math.floor(min(remaining_value, available_cash) / current_price))
    affordable = 0
    while low <= high:
        shares = (low + high) // 2
        value = float(shares * current_price)
        fee = _trade_fee(env=env, symbol=symbol, side="buy", trade_value=executed_value + value)
        if value + max(0.0, fee - existing_fee) <= available_cash + 1e-9:
            affordable = shares
            low = shares + 1
        else:
            high = shares - 1
    return affordable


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
    risk_pressure_summary: Mapping[str, object],
    buy_request_count: int,
) -> dict[str, float]:
    if int(buy_request_count) <= 0:
        return {
            "stop_loss_count": float(_int_or_default(risk_pressure_summary.get("stop_loss_count"))),
            "take_profit_count": float(_int_or_default(risk_pressure_summary.get("take_profit_count"))),
            "cash_reserve_ratio": 0.0,
            "buy_scale_cap_hint": 1.0,
        }
    seat_n = float(max(1, int(seat_symbol_count)))
    stop_loss_count = float(_int_or_default(risk_pressure_summary.get("stop_loss_count")))
    take_profit_count = float(_int_or_default(risk_pressure_summary.get("take_profit_count")))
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


def execute_sell_requests(
    *,
    env: _StepExecutionEnvLike,
    sell_requests_sorted: JsonRows,
    trades: JsonRows,
    turnover_value: float,
    lot_size: int,
) -> float:
    updated_turnover_value = float(turnover_value)
    for sell_rank, req in enumerate(sell_requests_sorted):
        sym = str(req.get("symbol") or "")
        current_price = _float_or_default(req.get("current_price"))
        shares = float(env._positions.get(sym, 0.0) or 0.0)
        sellable_shares = _float_or_default(req.get("sellable_shares"))
        current_date = _timestamp_or_none(req.get("current_date"))
        trade_value = float(
            min(
                _float_or_default(req.get("trade_value")),
                float(shares * current_price),
                float(sellable_shares * current_price),
            )
        )
        if current_price <= 0.0 or shares <= 0.0 or trade_value <= 0.0 or sellable_shares <= 0.0:
            continue
        max_sellable_shares = float(min(shares, sellable_shares))
        requested_shares_to_sell = float(min(max_sellable_shares, trade_value / current_price))
        target_position_ratio = _float_or_default(req.get("target_position_ratio"))
        full_liquidation = bool(
            target_position_ratio <= 1e-9
            and sellable_shares >= shares - 1e-9
            and requested_shares_to_sell >= shares - 1e-9
        )
        if full_liquidation:
            requested_shares_to_sell = float(max(0, int(np.floor(requested_shares_to_sell + 1e-9))))
        else:
            lot = float(max(1, int(lot_size)))
            requested_shares_to_sell = float(np.floor(requested_shares_to_sell / lot) * lot)
        if requested_shares_to_sell <= 0.0:
            env._record_trade(
                trades=trades,
                side="sell",
                symbol=sym,
                executed=False,
                reason="sell_lot_size_blocked",
                target_position_ratio=float(target_position_ratio),
                requested_sell_shares=float(min(max_sellable_shares, trade_value / current_price)),
                sell_lot_size=int(lot_size),
            )
            continue
        shares_to_sell = env._consume_sellable_lots(
            symbol=str(sym),
            shares_to_sell=float(requested_shares_to_sell),
            current_date=current_date,
        )
        if shares_to_sell <= 0.0:
            continue
        trade_value = float(shares_to_sell * current_price)
        transaction_fee = _trade_fee(
            env=env,
            symbol=str(sym),
            side="sell",
            trade_value=float(trade_value),
        )
        env._balance += float(trade_value - transaction_fee)
        avg_cost = _float_or_default(env._avg_costs.get(sym))
        net_proceeds_per_share = float((trade_value - transaction_fee) / shares_to_sell)
        realized_pnl_ratio = (
            float((net_proceeds_per_share - avg_cost) / avg_cost)
            if avg_cost > 0.0
            else 0.0
        )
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
            **(
                {"transaction_fee": float(transaction_fee)}
                if _cash_fee_accounting_enabled(env)
                else {}
            ),
            slot_index=_int_or_default(req.get("slot_index")),
            target_bucket_id=req.get("target_bucket_id"),
            target_position_ratio=float(target_position_ratio),
            sellable_shares=float(sellable_shares),
            sell_priority_signal=str(req.get("signal") or "hold"),
            sell_priority_rank=int(sell_rank),
            sell_priority_key=list(_as_list(req.get("priority_key"))),
            realized_pnl_ratio=float(realized_pnl_ratio),
        )
        env._record_sell_execution_diagnostic(
            signal=str(req.get("signal") or "hold"),
            pnl_ratio=float(realized_pnl_ratio),
        )
    return float(updated_turnover_value)


def execute_buy_requests(
    *,
    env: _StepExecutionEnvLike,
    buy_requests: JsonRows,
    slot_action_plans: JsonRows,
    trades: JsonRows,
    invalid_count: int,
    turnover_value: float,
    lot_size: int,
) -> BuyExecutionResult:
    buy_requests_list = list(buy_requests)
    total_requested_buy_value = float(
        sum(_float_or_default(item.get("requested_value")) for item in buy_requests_list)
    )
    pre_buy_risk_pressure_summary, _pre_buy_reward_adjustment = env._build_risk_pressure_summary(
        slot_action_plans=list(slot_action_plans),
    )
    buy_side_risk_controls = env._build_buy_side_risk_controls(
        risk_pressure_summary=dict(pre_buy_risk_pressure_summary),
        buy_request_count=int(len(buy_requests)),
    )
    pre_buy_balance = float(env._balance)
    pre_buy_balance_for_trace = float(pre_buy_balance)
    risk_cash_reserve_ratio = float(buy_side_risk_controls.get("cash_reserve_ratio") or 0.0)
    reserved_cash_target = float(pre_buy_balance * risk_cash_reserve_ratio)
    cash_reserve_controls: JsonDict = {
        str(key): float(value)
        for key, value in buy_side_risk_controls.items()
    }
    cash_reserve_controls["reserved_cash_target"] = float(reserved_cash_target)
    cash_reserve_controls["deployable_cash_target_hint"] = float(
        max(0.0, pre_buy_balance - reserved_cash_target)
    )
    env._record_cash_reserve_diagnostic(cash_reserve_controls)
    risk_buy_scale_cap_hint = float(buy_side_risk_controls.get("buy_scale_cap_hint") or 1.0)
    projection_mode = normalize_buy_execution_projection_mode(
        getattr(env, "_buy_execution_projection_mode", BUY_EXECUTION_PROJECTION_TRAINING_CASH_ONLY_V1)
    )
    max_buy_cash = float(pre_buy_balance)
    if projection_mode == BUY_EXECUTION_PROJECTION_RISK_RESERVE_SHARED_CANDIDATE_V1:
        max_buy_cash = float(max(0.0, pre_buy_balance - reserved_cash_target))
    base_allocation_scale = (
        float(min(1.0, max_buy_cash / total_requested_buy_value))
        if total_requested_buy_value > 0.0
        else 0.0
    )
    if projection_mode == BUY_EXECUTION_PROJECTION_RESEARCH_BUDGET_LOT_PRIORITY_CANDIDATE_V1:
        def _budget_lot_priority_key(item: JsonDict) -> tuple[int, float, float, int, str]:
            requested_value = _float_or_default(item.get("requested_value"))
            current_price = _float_or_default(item.get("current_price"))
            lot_value = float(max(0.0, current_price) * get_buy_quantity_rule(str(item.get("symbol") or "")).minimum)
            scaled_value = float(requested_value * base_allocation_scale)
            below_lot_after_scaling = bool(
                scaled_value > 0.0 and scaled_value < lot_value
            )
            return (
                0 if below_lot_after_scaling else 1,
                lot_value if below_lot_after_scaling else -requested_value,
                -requested_value,
                _int_or_default(item.get("slot_index")),
                str(item.get("symbol") or ""),
            )

        buy_requests_sorted = sorted(buy_requests_list, key=_budget_lot_priority_key)
    else:
        buy_requests_sorted = sorted(
            buy_requests_list,
            key=lambda item: (
                -_float_or_default(item.get("requested_value")),
                _int_or_default(item.get("slot_index")),
                str(item.get("symbol") or ""),
            ),
        )
    allocation_scale = float(base_allocation_scale)
    updated_invalid_count = int(invalid_count)
    updated_turnover_value = float(turnover_value)
    cumulative_buy_fee_by_request: dict[int, float] = {}

    def _remaining_buy_cash() -> float:
        if projection_mode != BUY_EXECUTION_PROJECTION_RISK_RESERVE_SHARED_CANDIDATE_V1:
            return float(max(0.0, env._balance))
        return float(max(0.0, env._balance - reserved_cash_target))

    for req in buy_requests_sorted:
        sym = str(req.get("symbol") or "")
        buy_minimum = get_buy_quantity_rule(sym).minimum
        current_price = _float_or_default(req.get("current_price"))
        current_date = _timestamp_or_none(req.get("current_date"))
        requested_value = _float_or_default(req.get("requested_value"))
        raw_requested_shares = (
            float(requested_value / current_price) if current_price > 0.0 else 0.0
        )
        buy_diag_index = _int_or_default(req.get("buy_diag_index"))
        available_cash_before_request = float(_remaining_buy_cash())
        buy_lot_value = float(max(0.0, current_price) * buy_minimum)
        value_to_buy = float(min(available_cash_before_request, requested_value * allocation_scale))
        buy_execution_projection_applied = False
        if (
            projection_mode
            in {
                BUY_EXECUTION_PROJECTION_RESEARCH_LOT_FLOOR_CANDIDATE_V1,
                BUY_EXECUTION_PROJECTION_RESEARCH_BUDGET_LOT_PRIORITY_CANDIDATE_V1,
            }
            and requested_value > 0.0
            and value_to_buy > 0.0
            and buy_lot_value > value_to_buy
        ):
            lot_fee = _trade_fee(
                env=env,
                symbol=str(sym),
                side="buy",
                trade_value=float(buy_lot_value),
            )
            if buy_lot_value + lot_fee <= available_cash_before_request + 1e-9:
                value_to_buy = float(buy_lot_value)
                buy_execution_projection_applied = True
        requested_shares = float(value_to_buy / current_price) if current_price > 0.0 else 0.0
        shares_to_buy, executed_buy_value, transaction_fee = _fit_affordable_buy(
            env=env,
            symbol=str(sym),
            current_price=float(current_price),
            raw_shares=float(requested_shares),
            available_cash=float(_remaining_buy_cash()),
        )
        if current_price <= 0.0 or value_to_buy <= 0.0:
            env._record_buy_execution_first_pass(
                request_index=int(buy_diag_index),
                requested_shares=float(requested_shares),
                executed_shares=0.0,
                executed_value=0.0,
                symbol=sym,
            )
            updated_invalid_count += 1
            env._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=False,
                reason="no_cash" if value_to_buy <= 0.0 else "invalid_price",
                slot_index=_int_or_default(req.get("slot_index")),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=_float_or_default(req.get("target_position_ratio")),
                current_price=float(current_price) if current_price > 0.0 else None,
                trade_date=current_date.strftime("%Y-%m-%d") if current_date is not None else None,
                pre_buy_balance=float(pre_buy_balance_for_trace),
                available_cash_before_request=float(available_cash_before_request),
                buy_lot_value=float(buy_lot_value),
                requested_buy_value=float(requested_value),
                requested_buy_shares=float(raw_requested_shares),
                projected_buy_value=float(value_to_buy),
                buy_execution_projection_applied=bool(buy_execution_projection_applied),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            )
            continue
        if shares_to_buy <= 0.0 or executed_buy_value <= 0.0:
            block_reason = (
                "insufficient_cash_with_fee"
                if requested_shares >= float(buy_minimum) and _cash_fee_accounting_enabled(env)
                else "lot_size_blocked"
            )
            env._record_buy_execution_first_pass(
                request_index=int(buy_diag_index),
                requested_shares=float(requested_shares),
                executed_shares=0.0,
                executed_value=0.0,
                symbol=sym,
            )
            if block_reason != "lot_size_blocked":
                updated_invalid_count += 1
            env._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=False,
                reason=block_reason,
                slot_index=_int_or_default(req.get("slot_index")),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=_float_or_default(req.get("target_position_ratio")),
                current_price=float(current_price) if current_price > 0.0 else None,
                trade_date=current_date.strftime("%Y-%m-%d") if current_date is not None else None,
                pre_buy_balance=float(pre_buy_balance_for_trace),
                available_cash_before_request=float(available_cash_before_request),
                buy_lot_value=float(buy_lot_value),
                requested_buy_value=float(requested_value),
                requested_buy_shares=float(raw_requested_shares),
                projected_buy_value=float(value_to_buy),
                buy_execution_projection_applied=bool(buy_execution_projection_applied),
                buy_lot_size=int(buy_minimum),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            )
            continue
        shares = float(env._positions.get(sym, 0.0) or 0.0)
        env._balance -= float(executed_buy_value + transaction_fee)
        env._balance = float(max(0.0, env._balance))
        old_position_value = float(shares * float(env._avg_costs.get(sym, 0.0) or 0.0))
        env._positions[sym] = float(shares + shares_to_buy)
        total_shares = float(env._positions[sym] or 0.0)
        if total_shares > 0.0:
            env._avg_costs[sym] = float(
                (old_position_value + float(executed_buy_value) + float(transaction_fee)) / total_shares
            )
        cumulative_buy_fee_by_request[int(buy_diag_index)] = float(transaction_fee)
        if current_date is not None:
            env._purchase_dates.setdefault(sym, []).append((current_date, float(shares_to_buy)))
        updated_turnover_value += abs(float(executed_buy_value))
        env._record_buy_execution_first_pass(
            request_index=int(buy_diag_index),
            requested_shares=float(requested_shares),
            executed_shares=float(shares_to_buy),
            executed_value=float(executed_buy_value),
            symbol=sym,
        )
        env._record_trade(
            trades=trades,
            side="buy",
            symbol=sym,
            executed=True,
            shares=float(shares_to_buy),
            price=float(current_price),
            value=float(executed_buy_value),
            **(
                {"transaction_fee": float(transaction_fee)}
                if _cash_fee_accounting_enabled(env)
                else {}
            ),
            slot_index=_int_or_default(req.get("slot_index")),
            target_bucket_id=req.get("target_bucket_id"),
            target_position_ratio=_float_or_default(req.get("target_position_ratio")),
            current_price=float(current_price),
            trade_date=current_date.strftime("%Y-%m-%d") if current_date is not None else None,
            pre_buy_balance=float(pre_buy_balance_for_trace),
            available_cash_before_request=float(available_cash_before_request),
            buy_lot_value=float(buy_lot_value),
            requested_buy_value=float(requested_value),
            requested_buy_shares=float(raw_requested_shares),
            projected_buy_value=float(value_to_buy),
            buy_execution_projection_applied=bool(buy_execution_projection_applied),
            buy_lot_size=int(buy_minimum),
            base_allocation_scale=float(base_allocation_scale),
            allocation_scale=float(allocation_scale),
            risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
        )

    buy_reallocation_rank = 0
    while _remaining_buy_cash() > 0.0 and buy_requests:
        candidates: JsonRows = []
        for req in buy_requests:
            current_price = _float_or_default(req.get("current_price"))
            requested_value = _float_or_default(req.get("requested_value"))
            buy_diag_index = _int_or_default(req.get("buy_diag_index"))
            if current_price <= 0.0:
                continue
            stats = _as_dict(env._episode_buy_diagnostics)
            rows = _as_list(stats.get("requests"))
            row = _as_dict(rows[buy_diag_index]) if 0 <= buy_diag_index < len(rows) else {}
            executed_value = _float_or_default(row.get("executed_value"))
            rule = get_buy_quantity_rule(str(req.get("symbol") or ""))
            # Reallocation completes this request, not a new submitted order.
            # Existing holdings and other requests cannot satisfy its minimum.
            additional_shares = rule.increment if executed_value > 0.0 else rule.minimum
            existing_fee = float(cumulative_buy_fee_by_request.get(int(buy_diag_index), 0.0))
            remaining_value = float(max(0.0, requested_value - executed_value))
            if rule.increment == 1 and executed_value > 0.0:
                # Keep the established 100-share cash scheduling batch. The
                # exchange increment permits a smaller final integer fill;
                # it does not require a new per-share allocation policy.
                additional_shares = _fit_buy_reallocation_increment(
                    env=env, symbol=str(req.get("symbol") or ""), current_price=current_price,
                    executed_value=executed_value,
                    remaining_value=min(remaining_value, current_price * max(1, int(lot_size))),
                    available_cash=_remaining_buy_cash(), existing_fee=existing_fee,
                )
            lot_value = float(current_price * additional_shares)
            new_total_fee = _trade_fee(
                env=env,
                symbol=str(req.get("symbol") or ""),
                side="buy",
                trade_value=float(executed_value + lot_value),
            )
            incremental_fee = float(max(0.0, new_total_fee - existing_fee))
            if lot_value <= 0.0 or lot_value + incremental_fee > _remaining_buy_cash() + 1e-9:
                continue
            if remaining_value + 1e-9 < lot_value:
                continue
            candidates.append(
                {
                    "request": req,
                    "lot_value": float(lot_value),
                    "remaining_value": float(remaining_value),
                    "buy_diag_index": int(buy_diag_index),
                    "incremental_fee": float(incremental_fee),
                    "new_total_fee": float(new_total_fee),
                    "additional_shares": int(additional_shares),
                }
            )
        if not candidates:
            break
        chosen = sorted(
            candidates,
            key=lambda item: (
                -_float_or_default(item.get("remaining_value")),
                -_float_or_default(item.get("lot_value")),
                _int_or_default(_as_dict(item.get("request")).get("slot_index")),
                str(_as_dict(item.get("request")).get("symbol") or ""),
            ),
        )[0]
        req = _as_dict(chosen.get("request"))
        sym = str(req.get("symbol") or "")
        current_price = _float_or_default(req.get("current_price"))
        current_date = _timestamp_or_none(req.get("current_date"))
        available_cash_before_request = float(_remaining_buy_cash())
        buy_minimum = get_buy_quantity_rule(sym).minimum
        buy_lot_value = float(max(0.0, current_price) * buy_minimum)
        lot_value = _float_or_default(chosen.get("lot_value"))
        incremental_fee = _float_or_default(chosen.get("incremental_fee"))
        if (
            not sym
            or current_price <= 0.0
            or lot_value <= 0.0
            or lot_value + incremental_fee > _remaining_buy_cash() + 1e-9
        ):
            break
        shares = float(env._positions.get(sym, 0.0) or 0.0)
        shares_to_buy = float(_int_or_default(chosen.get("additional_shares")))
        env._balance -= float(lot_value + incremental_fee)
        env._balance = float(max(0.0, env._balance))
        old_position_value = float(shares * float(env._avg_costs.get(sym, 0.0) or 0.0))
        env._positions[sym] = float(shares + shares_to_buy)
        total_shares = float(env._positions[sym] or 0.0)
        if total_shares > 0.0:
            env._avg_costs[sym] = float(
                (old_position_value + float(lot_value) + float(incremental_fee)) / total_shares
            )
        cumulative_buy_fee_by_request[_int_or_default(chosen.get("buy_diag_index"))] = _float_or_default(
            chosen.get("new_total_fee")
        )
        if current_date is not None:
            env._purchase_dates.setdefault(sym, []).append((current_date, float(shares_to_buy)))
        updated_turnover_value += abs(float(lot_value))
        env._record_buy_execution_reallocation(
            request_index=_int_or_default(chosen.get("buy_diag_index")),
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
            **(
                {"transaction_fee": float(incremental_fee)}
                if _cash_fee_accounting_enabled(env)
                else {}
            ),
            slot_index=_int_or_default(req.get("slot_index")),
            target_bucket_id=req.get("target_bucket_id"),
            target_position_ratio=_float_or_default(req.get("target_position_ratio")),
            current_price=float(current_price),
            trade_date=current_date.strftime("%Y-%m-%d") if current_date is not None else None,
            pre_buy_balance=float(pre_buy_balance_for_trace),
            available_cash_before_request=float(available_cash_before_request),
            buy_lot_value=float(buy_lot_value),
            requested_buy_value=_float_or_default(req.get("requested_value")),
            requested_buy_shares=float(_float_or_default(req.get("requested_value")) / float(current_price)),
            projected_buy_value=float(lot_value),
            buy_execution_projection_applied=False,
            buy_lot_size=int(buy_minimum),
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
    env: _StepExecutionEnvLike,
    env_family: str,
    trades: JsonRows,
    invalid_count: int,
    turnover_value: float,
    estimated_fee_value: float,
    estimated_fee_ratio: float,
    fee_reward_model: str,
    market_return_reward: float,
    fee_reward_penalty: float,
    turnover_reward_penalty: float,
    invalid_action_reward_penalty: float,
    slot_action_plans: JsonRows,
    allocation_scale: float,
    base_allocation_scale: float,
    buy_requests: JsonRows,
    risk_cash_reserve_ratio: float,
    risk_buy_scale_cap_hint: float,
    reserved_cash_target: float,
    pre_buy_balance: float,
    buy_side_risk_controls: Mapping[str, object],
    sell_requests_sorted: JsonRows,
    risk_pressure_summary: JsonDict,
    risk_pressure_reward_adjustment_raw: float,
    risk_pressure_reward_adjustment: float,
    holding_style_summary: JsonDict,
    holding_count_penalty: float,
    done: bool,
    episode_metrics_payload: JsonDict,
) -> JsonDict:
    # Model slots stay fixed; diagnostics describe only actual active symbols.
    slot_plans = slot_action_plans[: min(int(env._seat_symbol_count), len(env._active_symbols))]
    info: JsonDict = {
        "symbols": list(env._active_symbols),
        "trades": list(trades),
        "trade_count": int(len(trades)),
        "invalid_action_count": int(invalid_count),
        "turnover_value": float(turnover_value),
        "estimated_fee_value": float(estimated_fee_value),
        "estimated_fee_ratio": float(estimated_fee_ratio),
        "fee_reward_model": str(fee_reward_model),
        "market_return_reward": float(market_return_reward),
        "fee_reward_penalty": float(fee_reward_penalty),
        "turnover_reward_penalty": float(turnover_reward_penalty),
        "invalid_action_reward_penalty": float(invalid_action_reward_penalty),
        "env_family": str(env_family),
        "action_space_family": str(env._action_space_family),
        "slot_action_kinds": [
            str(_as_dict(item).get("slot_action_kind") or "hold")
            for item in slot_plans
        ],
        "slot_target_bucket_ids": (
            [
                _int_or_default(bucket_id)
                for item in slot_plans
                for bucket_id in [_as_dict(item).get("target_bucket_id")]
                if bucket_id is not None
            ]
            if env._uses_bucket_action_space()
            else []
        ),
        "slot_target_position_ratios": [
            _float_or_default(_as_dict(item).get("target_position_ratio"))
            for item in slot_plans
        ],
        "slot_target_position_ratio_raws": [
            _float_or_default(_as_dict(item).get("target_position_ratio_raw"))
            for item in slot_plans
        ],
        "slot_current_position_ratios": [
            _float_or_default(_as_dict(item).get("current_position_ratio"))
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
            "stop_loss_count": _int_or_default(buy_side_risk_controls.get("stop_loss_count")),
            "take_profit_count": _int_or_default(buy_side_risk_controls.get("take_profit_count")),
            "projection_mode": str(env._buy_execution_projection_mode),
            "mode": (
                "risk_reserve_shared_projection"
                if str(env._buy_execution_projection_mode)
                == BUY_EXECUTION_PROJECTION_RISK_RESERVE_SHARED_CANDIDATE_V1
                else "diagnostic_only"
            ),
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
        "holding_style_summary": dict(holding_style_summary),
        "holding_count_penalty": float(holding_count_penalty),
    }
    bucket_action_summary = env._build_bucket_action_summary()
    if isinstance(bucket_action_summary, dict) and bucket_action_summary:
        info["bucket_action_summary"] = dict(bucket_action_summary)
    if done:
        info["episode_metrics"] = dict(episode_metrics_payload)
    return info
