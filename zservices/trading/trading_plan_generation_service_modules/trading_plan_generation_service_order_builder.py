"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py
文件名：trading_plan_generation_service_order_builder.py
文件职责：
- 从 trading_plan_generation_service.py 拆分：可执行订单构建（signals -> orders）实现；
- 主文件保留稳定入口（thin wrapper），本模块仅被主文件调用/导入。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import floor, isclose, isfinite
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

from share.contracts.trading_signal_contracts import (
    BUY_QUANTITY_CONTRACT_VERSION,
    MarketSnapshot,
    OrderRequest,
    OrderSide,
    get_buy_quantity_rule,
)
from share.utils.utc_time import utc_now

if TYPE_CHECKING:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

_ORDER_MIN_TRADE_VALUE = 200.0

_RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)

JsonDict = dict[str, object]


class _SignalConverterLike(Protocol):
    min_trade_value: float

    def _get_decision_value(self, portfolio: object, latest_market_data: MarketSnapshot) -> float: ...

    def _get_latest_price(self, symbol: str, latest_market_data: MarketSnapshot) -> float | None: ...

    def _get_current_position(self, portfolio: object, symbol: str) -> int: ...

    def _get_available_cash(self, portfolio: object) -> float: ...

    def _create_order_request_for_signal(
        self,
        signal: object,
        portfolio: object,
        latest_market_data: MarketSnapshot,
        decision_value: float,
    ) -> object | None: ...


class _OrderRequestLike(Protocol):
    asset_id: str
    quantity: int
    side: object


@dataclass(frozen=True, slots=True)
class _OrderAttribution:
    owner_trader: str
    seat_id: str
    policy_scope: str
    override_reason: str
    budget_seat_id: str | None


@dataclass(frozen=True, slots=True)
class SharedSeatExit:
    """In-memory handoff of a team seat exit on the planning valuation."""

    orders: tuple[tuple[str, int], ...]
    price: float
    exit_weight: float
    reduce_bounds: tuple[tuple[str, int], ...] = ()
    account_shares: float = 0.0
    account_nav: float = 0.0
    seat_targets: tuple[tuple[str, float], ...] = ()

    def orders_for_target(self, target: float, lot_size: int) -> tuple[tuple[str, int], ...]:
        if not self.reduce_bounds or self.price <= 0.0:
            return self.orders
        retained = target * self.account_nav / self.price
        forced_quantity = sum(quantity for _, quantity in self.orders)
        room = max(0, floor((self.account_shares - forced_quantity - retained) / lot_size + 1e-12)) * lot_size
        if sum(quantity for _, quantity in self.reduce_bounds) <= room:
            return self.orders + self.reduce_bounds
        if len(self.reduce_bounds) == 1 and room > 0 and room * self.price >= _ORDER_MIN_TRADE_VALUE:
            return self.orders + ((self.reduce_bounds[0][0], room),)
        # Several seats request more lots than policy allows. No seat priority is defined.
        return self.orders


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_value(value: object) -> list[object]:
    if isinstance(value, (str, bytes)):
        return []
    return list(value) if isinstance(value, Sequence) else []


def _safe_float_default(value: object, default: float = 0.0) -> float:
    if value is None:
        return float(default)
    if not isinstance(value, (str, int, float)):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _safe_int_default(value: object, default: int = 0) -> int:
    if value is None:
        return int(default)
    if not isinstance(value, (str, int, float)):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


class SeatBudgetDiagnosticsRow(TypedDict, total=False):
    owner_trader: str | None
    status: str
    initial_budget: float
    source: str
    approved_buying_power: float | None
    cash: float | None
    negative_cash_offset: float
    deployable_cash: float | None
    reserved_cash: float | None
    constraints_applied: list[object]


class SeatBudgetStateDiagnostics(TypedDict, total=False):
    enabled: bool
    seats: dict[str, SeatBudgetDiagnosticsRow]
    facts_only: bool
    constraint_role: str
    consumer: str
    boundary_read: str
    reason: str
    remaining_by_seat: dict[str, float]
    negative_cash_offset_by_seat: dict[str, float]


class RiskTradePermissions(TypedDict):
    allow_new_buy: bool
    allow_reduce_sell: bool
    allow_hold: bool
    permission_mode: str


class ExecutableOrdersSummary(TypedDict, total=False):
    status: str
    reason_code: str
    reason: str
    order_count: int
    missing_price_count: int
    cash_before: float | None
    cash_after: float | None
    decision_value: float | None
    buy_qty_blocked_count: int
    buy_lot_size_blocked_count: int
    buy_order_count: int
    sell_order_count: int
    buy_value_total: float
    sell_value_total: float
    transaction_cost_estimate_total: float
    buy_value_ratio_of_decision_value: float | None
    gross_turnover_ratio_of_decision_value: float | None
    facts_only: bool


class ExecutableOrderRow(TypedDict, total=False):
    symbol: str
    action: str
    action_type: str
    quantity: int
    price: float | None
    value: float
    lot_size: int
    transaction_cost_estimate: float
    source: str
    owner_trader: str
    seat_id: str
    policy_scope: str
    override_reason: str


class ExecutableOrdersDiagnostics(TypedDict, total=False):
    status: str
    reason: str
    buy_quantity_contract_version: str
    signal_count: int
    order_count: int
    data_manager: dict[str, object]
    missing_price_count: int
    missing_price_preview: list[str]
    risk_trade_permissions: RiskTradePermissions
    seat_budget_guard: SeatBudgetStateDiagnostics
    summary: ExecutableOrdersSummary
    cash_before: float | None
    cash_after: float | None
    decision_value: float
    decision_value_source: str
    decision_value_seat_id: str
    buy_qty_blocked_count: int
    buy_lot_size_blocked_count: int
    buy_lot_size_blocked_preview: list[dict[str, object]]
    buy_order_count: int
    sell_order_count: int
    buy_value_total: float
    sell_value_total: float
    transaction_cost_estimate_total: float


class _ExplicitSeatPlanningContext(TypedDict):
    seat_id: str
    decision_value: float
    deployable_cash: float


def _safe_float(value: object) -> float | None:
    if value is None or not isinstance(value, (str, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _resolve_explicit_seat_planning_context(
    *,
    signals: Mapping[str, Mapping[str, object]],
    seat_state_snapshot: Mapping[str, object] | None,
) -> _ExplicitSeatPlanningContext | None:
    snapshot = seat_state_snapshot if isinstance(seat_state_snapshot, Mapping) else {}
    seats = _dict_or_empty(snapshot.get("seats"))
    signal_seat_ids = {
        str(row.get("seat_id") or row.get("owner_trader") or "").strip()
        for row in signals.values()
        if isinstance(row, Mapping)
        and str(row.get("seat_id") or row.get("owner_trader") or "").strip()
    }
    if len(signal_seat_ids) != 1:
        return None
    seat_id = next(iter(signal_seat_ids))
    seat = _dict_or_empty(seats.get(seat_id))
    scale = _safe_float(seat.get("seat_to_account_position_scale"))
    feature_snapshot = _dict_or_empty(seat.get("feature_snapshot"))
    seat_capital = _safe_float(feature_snapshot.get("total_capital_estimate"))
    deployable_cash = _safe_float(seat.get("deployable_cash"))
    if (
        scale is None
        or not 0.0 < scale <= 1.0
        or seat_capital is None
        or seat_capital <= 0.0
        or deployable_cash is None
        or deployable_cash < 0.0
    ):
        return None
    return {
        "seat_id": str(seat_id),
        "decision_value": float(seat_capital / scale),
        "deployable_cash": float(deployable_cash),
    }


def _build_seat_budget_state(
    seat_state_snapshot: Mapping[str, object] | None,
) -> tuple[dict[str, float], dict[str, float], dict[str, str], dict[str, str], dict[str, SeatBudgetDiagnosticsRow]]:
    snapshot = seat_state_snapshot if isinstance(seat_state_snapshot, Mapping) else {}
    raw_seats = _dict_or_empty(snapshot.get("seats"))
    budgets: dict[str, float] = {}
    negative_offsets: dict[str, float] = {}
    sources: dict[str, str] = {}
    owner_alias: dict[str, str] = {}
    diag: dict[str, SeatBudgetDiagnosticsRow] = {}

    for seat_id_raw, row_raw in raw_seats.items():
        seat_id = str(seat_id_raw or "").strip()
        row = _dict_or_empty(row_raw)
        if not seat_id:
            continue
        owner_trader = str(row.get("owner_trader") or "").strip()
        status = str(row.get("status") or "missing").strip().lower()
        approved = _safe_float(row.get("approved_buying_power"))
        deployable = _safe_float(row.get("deployable_cash"))
        reserved = _safe_float(row.get("reserved_cash"))
        cash = _safe_float(row.get("cash"))

        if owner_trader:
            owner_alias[owner_trader] = seat_id

        if status and status != "active":
            budget = 0.0
            source = "inactive_seat"
        else:
            candidates = [value for value in (approved, deployable) if value is not None and value >= 0.0]
            if not candidates:
                budget = 0.0
                source = "missing_budget"
            elif len(candidates) >= 2:
                budget = float(min(candidates))
                source = "min(approved_buying_power,deployable_cash)"
            elif approved is not None and approved >= 0.0:
                budget = float(approved)
                source = "approved_buying_power"
            else:
                budget = float(deployable or 0.0)
                source = "deployable_cash"

        budgets[seat_id] = float(max(0.0, budget))
        negative_offsets[seat_id] = float(max(0.0, -(cash or 0.0)))
        sources[seat_id] = str(source)
        diag[seat_id] = {
            "owner_trader": owner_trader or None,
            "status": status or "missing",
            "initial_budget": float(max(0.0, budget)),
            "source": str(source),
            "approved_buying_power": approved,
            "cash": cash,
            "negative_cash_offset": float(max(0.0, -(cash or 0.0))),
            "deployable_cash": deployable,
            "reserved_cash": reserved,
            "constraints_applied": _list_value(row.get("constraints_applied")),
        }

    return budgets, negative_offsets, sources, owner_alias, diag


def _resolve_signal_seat_id(
    *,
    signal_meta: Mapping[str, object] | None,
    seat_budget_remaining: dict[str, float],
    seat_owner_alias: dict[str, str],
) -> str | None:
    meta = signal_meta if isinstance(signal_meta, Mapping) else {}
    direct = str(meta.get("seat_id") or "").strip()
    if direct and direct in seat_budget_remaining:
        return direct
    owner_trader = str(meta.get("owner_trader") or "").strip()
    if owner_trader and owner_trader in seat_budget_remaining:
        return owner_trader
    if owner_trader and owner_trader in seat_owner_alias:
        return str(seat_owner_alias.get(owner_trader) or "") or None
    return None


def _extract_risk_trade_permissions(risk_hard_limits: Mapping[str, object] | None) -> RiskTradePermissions:
    if not isinstance(risk_hard_limits, Mapping) or not risk_hard_limits:
        return {
            "allow_new_buy": True,
            "allow_reduce_sell": True,
            "allow_hold": True,
            "permission_mode": "normal",
        }
    risk = risk_hard_limits
    status = str(risk.get("status") or "").strip().lower()
    raw = _dict_or_empty(risk.get("trade_permissions"))
    permission_mode = str(raw.get("permission_mode") or "").strip().lower()
    allow_new_buy = raw.get("allow_new_buy")
    allow_reduce_sell = raw.get("allow_reduce_sell")
    allow_hold = raw.get("allow_hold")

    if allow_new_buy is None:
        allow_new_buy = status in {"ok", "risk_capped"}
    if allow_reduce_sell is None:
        allow_reduce_sell = status in {"ok", "risk_blocked", "risk_capped"}
    if allow_hold is None:
        allow_hold = status in {"ok", "risk_blocked", "risk_capped"}
    if not permission_mode:
        if status == "risk_blocked":
            permission_mode = "sell_only"
        elif status == "risk_capped":
            permission_mode = "capped_reentry"
        elif status == "ok":
            permission_mode = "normal"
        else:
            permission_mode = "halted"

    return {
        "allow_new_buy": bool(allow_new_buy),
        "allow_reduce_sell": bool(allow_reduce_sell),
        "allow_hold": bool(allow_hold),
        "permission_mode": str(permission_mode),
    }


def _build_executable_orders_summary(diag: Mapping[str, object]) -> ExecutableOrdersSummary:
    """Build a stable, facts-only summary for executable order conversion diagnostics.

    This is intended for UI display and quick debugging. It MUST NOT affect behavior.
    """
    status = str(diag.get("status") or "")
    reason = str(diag.get("reason") or "")

    def _as_int(v: object) -> int:
        return _safe_int_default(v, 0)

    def _as_float(v: object) -> float | None:
        return _safe_float(v)

    order_count = _as_int(diag.get("order_count"))
    missing_price_count = _as_int(diag.get("missing_price_count"))
    buy_qty_blocked_count = _as_int(diag.get("buy_qty_blocked_count"))
    buy_lot_size_blocked_count = _as_int(diag.get("buy_lot_size_blocked_count"))

    cash_before = _as_float(diag.get("cash_before"))
    cash_after = _as_float(diag.get("cash_after"))
    decision_value = _as_float(diag.get("decision_value"))

    buy_order_count = _as_int(diag.get("buy_order_count"))
    sell_order_count = _as_int(diag.get("sell_order_count"))
    buy_value_total = _as_float(diag.get("buy_value_total")) or 0.0
    sell_value_total = _as_float(diag.get("sell_value_total")) or 0.0
    tc_total = _as_float(diag.get("transaction_cost_estimate_total")) or 0.0

    reason_code: str
    if status != "success":
        # Keep a stable reason prefix for import/data issues.
        reason_code = reason.split(":", 1)[0] if reason else (status or "unknown")
    elif order_count <= 0:
        if missing_price_count > 0:
            reason_code = "no_orders_missing_price"
        elif buy_lot_size_blocked_count > 0:
            reason_code = "no_orders_lot_size_blocked"
        elif buy_qty_blocked_count > 0 and cash_before is not None and cash_before <= 0.0:
            reason_code = "no_orders_no_cash"
        elif buy_qty_blocked_count > 0:
            reason_code = "no_orders_buy_qty_blocked"
        else:
            reason_code = "no_orders"
    else:
        if buy_order_count > 0 and sell_order_count > 0:
            reason_code = "buy_and_sell"
        elif buy_order_count > 0:
            reason_code = "buy_only"
        elif sell_order_count > 0:
            reason_code = "sell_only"
        else:
            reason_code = "orders_unknown_mix"

    buy_ratio: float | None = None
    turnover_ratio: float | None = None
    if decision_value is not None and decision_value > 0.0:
        buy_ratio = float(buy_value_total) / float(decision_value)
        turnover_ratio = float(buy_value_total + sell_value_total) / float(decision_value)

    return {
        "status": status,
        "reason_code": reason_code,
        "reason": reason,
        "order_count": int(order_count),
        "missing_price_count": int(missing_price_count),
        "cash_before": cash_before,
        "cash_after": cash_after,
        "decision_value": decision_value,
        "buy_qty_blocked_count": int(buy_qty_blocked_count),
        "buy_lot_size_blocked_count": int(buy_lot_size_blocked_count),
        "buy_order_count": int(buy_order_count),
        "sell_order_count": int(sell_order_count),
        "buy_value_total": float(buy_value_total),
        "sell_value_total": float(sell_value_total),
        "transaction_cost_estimate_total": float(tc_total),
        "buy_value_ratio_of_decision_value": buy_ratio,
        "gross_turnover_ratio_of_decision_value": turnover_ratio,
        "facts_only": True,
    }


def _shared_sell_sizes(
    *,
    targets: Mapping[str, object],
    holdings: Sequence[JsonDict],
    account_shares: float,
    plan_date: date,
) -> list[tuple[str, int, int, float]]:
    seats = [str(row.get("seat_id") or "") for row in holdings]
    if "" in seats or len(set(seats)) != len(seats):
        return []
    if not isclose(sum(_safe_float_default(row.get("shares_total")) for row in holdings), account_shares):
        return []

    sizes: list[tuple[str, int, int, float]] = []
    for seat, holding in zip(seats, holdings, strict=True):
        target = _safe_float(targets.get(seat))
        if target is None or not isfinite(target) or target < 0.0:
            continue
        total = _safe_int_default(holding.get("shares_total"))
        eligible = 0
        accounted = 0
        for raw_lot in _list_value(holding.get("purchase_lots")):
            lot = _dict_or_empty(raw_lot)
            quantity = _safe_float(lot.get("quantity"))
            if quantity is None or not isfinite(quantity) or quantity <= 0 or not quantity.is_integer():
                return []
            try:
                purchased = date.fromisoformat(str(lot.get("buy_date") or ""))
            except ValueError:
                return []
            accounted += int(quantity)
            if purchased <= plan_date:
                eligible += int(quantity)
        if total <= 0 or accounted != total:
            return []
        sizes.append((seat, total, eligible, target))
    return sizes


def project_shared_seat_exits(
    *,
    as_of_date: str,
    signals: Mapping[str, JsonDict],
    account_positions: Mapping[str, object],
    portfolio: Mapping[str, object],
    shares_by_symbol: Mapping[str, float],
    get_plan_date_close: Callable[[str], float | None],
    risk_hard_limits: Mapping[str, object] | None = None,
) -> tuple[dict[str, JsonDict], dict[str, SharedSeatExit]]:
    """Hand policy an account target and retain the executable seat sell bounds."""
    from zcore.signal_to_order import SignalConverter

    result: dict[str, JsonDict] = {}
    shared_exits: dict[str, SharedSeatExit] = {}
    current_weights = _dict_or_empty(portfolio.get("positions"))
    total_value = _safe_float_default(portfolio.get("total_value"))
    allow_sell = _extract_risk_trade_permissions(risk_hard_limits)["allow_reduce_sell"]
    plan_date = date.fromisoformat(as_of_date)
    lot_size = SignalConverter.A_SHARE_LOT_SIZE
    for symbol, row in signals.items():
        retained_row = dict(row)
        targets = _dict_or_empty(retained_row.pop("seat_sell_targets", None))
        result[symbol] = retained_row
        if not targets or str(row.get("policy_scope") or "seat") != "seat":
            continue
        account_shares = shares_by_symbol.get(symbol, 0.0)
        position = _dict_or_empty(account_positions.get(symbol))
        holdings = [_dict_or_empty(raw) for raw in _list_value(position.get("seat_holdings"))]
        if len(holdings) < 2:
            continue
        sizes = _shared_sell_sizes(
            targets=targets, holdings=holdings, account_shares=account_shares, plan_date=plan_date,
        )
        seat_targets = tuple((seat, target) for seat, _, _, target in sizes)
        weight = _safe_float_default(current_weights.get(symbol))
        price = get_plan_date_close(symbol) if sizes and allow_sell else None
        if (
            price is None or not isfinite(price) or price <= 0.0 or not isfinite(total_value) or total_value <= 0.0
            or weight <= 0.0 or not isclose(weight * total_value, account_shares * price)
        ):
            shared_exits[symbol] = SharedSeatExit((), 0.0, 0.0, seat_targets=seat_targets)
            retained_row.update(signal_action="hold", target_position=weight)
            continue

        exit_orders: list[tuple[str, int]] = []
        reduce_bounds: list[tuple[str, int]] = []
        for seat, total, eligible, target in sizes:
            desired = total if target == 0.0 else total - target * total_value / price
            quantity = max(0, floor(min(eligible, desired) / lot_size + 1e-12)) * lot_size
            if quantity > 0 and quantity * price >= _ORDER_MIN_TRADE_VALUE:
                destination = exit_orders if target == 0.0 else reduce_bounds
                destination.append((seat, quantity))
        forced_quantity = sum(quantity for _, quantity in exit_orders)
        reduce_quantity = sum(quantity for _, quantity in reduce_bounds)
        exit_weight = forced_quantity * price / total_value
        sell_quantity = forced_quantity + reduce_quantity
        if forced_quantity < account_shares:
            retained_row.update(
                signal_action="reduce" if sell_quantity else "hold",
                target_position=max(0.0, (account_shares - sell_quantity) * price / total_value),
            )
        shared_exits[symbol] = SharedSeatExit(
            tuple(exit_orders), price, exit_weight, tuple(reduce_bounds), account_shares, total_value,
            seat_targets=seat_targets,
        )
    return result, shared_exits



def _build_executable_orders_from_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    portfolio: Mapping[str, object],
    shares_by_symbol: dict[str, float],
    signals: Mapping[str, Mapping[str, object]],
    seat_state_snapshot: Mapping[str, object] | None = None,
    risk_hard_limits: Mapping[str, object] | None = None,
    enable_rebalance: bool = False,
    frozen_price_by_symbol: Mapping[str, object] | None = None,
    shared_seat_exits: Mapping[str, SharedSeatExit] | None = None,
    policy_gross_exposure_cap: float | None = None,
) -> tuple[list[ExecutableOrderRow], ExecutableOrdersDiagnostics]:
    """Build executable A-share orders using symbol-specific buy submissions.

    Contract:
    - local SSOT only (UnifiedDataManager)
    - deterministic given the same inputs (signals/portfolio/as_of_date)
    - output orders MUST include: {symbol, action, value}
      (scheduler_trader_plan_export aggregates by these fields)

    Rebalance semantics (default/team plan only):
    - Order builder does not invent sell intent for holdings that are absent from `signals`.
      Sell-to-zero must arrive as an explicit upstream target_position=0.0 / sell signal;
      those explicit sells may fund subsequent buys in the same planning pass.
    - Orders are generated sequentially in a sell-then-buy manner and we simulate fills on a
      PaperTradingPortfolio so buy-side cash can include proceeds from sells.
    """
    # NOTE: runtime-bind helpers from the canonical module so tests can monkeypatch without drift.
    import zservices.trading.trading_plan_generation_service as svc

    get_unified_data_manager = svc.get_unified_data_manager
    try_get_last_close_price = cast(Callable[..., float | None], svc.try_get_last_close_price)
    dedup_keep_order = cast(Callable[[list[str]], list[str]], svc.dedup_keep_order)
    build_executable_orders_summary = svc.build_executable_orders_summary

    diag: JsonDict = {
        "status": "skipped",
        "reason": "",
        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "signal_count": int(len(signals or {})),
        "order_count": 0,
    }
    if not signals:
        diag["reason"] = "no_signals"
        return [], cast(ExecutableOrdersDiagnostics, diag)

    try:
        from datetime import date as _date, datetime as _dt, timedelta as _timedelta, timezone as _timezone

        from share.contracts.trading_signal_contracts import Signal
        from zcore.execution.paper_trading import PaperTradingPortfolio
        from zcore.signal_to_order import SignalConverter
    except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS as exc:
        diag["reason"] = f"import_error: {exc}"
        return [], cast(ExecutableOrdersDiagnostics, diag)

    dm = None
    if frozen_price_by_symbol is not None:
        dm_reason = "frozen_price_by_symbol"
    else:
        try:
            dm = get_unified_data_manager()
            dm_reason = "ok"
        except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS as exc:
            dm_reason = f"data_manager_load_error: {exc}"
    diag["data_manager"] = {"reason": dm_reason}
    if dm is None and frozen_price_by_symbol is None:
        diag["reason"] = "data_manager_missing"
        return [], cast(ExecutableOrdersDiagnostics, diag)
    explicit_seat_context = _resolve_explicit_seat_planning_context(
        signals=signals,
        seat_state_snapshot=seat_state_snapshot,
    )

    # Build latest market snapshot for symbols we may trade (signals + current holdings).
    syms: list[str] = dedup_keep_order(
        [str(s) for s in list((signals or {}).keys()) + list((shares_by_symbol or {}).keys()) if str(s)]
    )
    latest_market_data: MarketSnapshot = {}
    missing_price: list[str] = []
    shared_exits = shared_seat_exits or {}
    for sym in syms:
        partial = shared_exits.get(sym)
        p: float | None
        if partial is not None and partial.price > 0.0:
            p = partial.price
        elif frozen_price_by_symbol is not None:
            p = _safe_float(frozen_price_by_symbol.get(sym))
        else:
            p = try_get_last_close_price(
                data_manager=dm,
                symbol=str(sym),
                as_of_date=str(as_of_date),
            )
        if p is None or p <= 0.0:
            missing_price.append(str(sym))
            continue
        latest_market_data[str(sym)] = {"last_price": float(p), "close": float(p)}
    diag["missing_price_count"] = int(len(missing_price))
    # Keep list bounded (facts-only). Helps explain "no_orders" without dumping huge payloads.
    diag["missing_price_preview"] = list(missing_price[:10])

    # Portfolio adapter: shares-based holdings, used for sell/buy difference.
    # IMPORTANT: do not use truthiness-based defaults for numeric cash/total_value.
    # `0.0` is a valid state and must not be replaced by cfg.total_value_default.
    init_total_value = (
        explicit_seat_context["decision_value"]
        if explicit_seat_context is not None
        else portfolio.get("total_value")
    )
    if init_total_value is None:
        init_total_value = cfg.total_value_default
    pt = PaperTradingPortfolio(
        initial_capital=_safe_float_default(init_total_value, float(cfg.total_value_default))
    )
    cash_value = (
        explicit_seat_context["deployable_cash"]
        if explicit_seat_context is not None
        else portfolio.get("cash")
    )
    if cash_value is None:
        cash_value = cfg.total_value_default
    try:
        pt.set_cash(_safe_float_default(cash_value, float(cfg.total_value_default)))
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        as_of = _date.fromisoformat(str(as_of_date))
    except ValueError:
        as_of = _date.today()
    for sym, shares in (shares_by_symbol or {}).items():
        try:
            qty = float(shares or 0.0)
        except (TypeError, ValueError, OverflowError):
            qty = 0.0
        if qty <= 0.0:
            continue
        md = latest_market_data.get(str(sym))
        if not isinstance(md, dict):
            continue
        price = _safe_float(md.get("last_price")) or 0.0
        if price <= 0.0:
            continue
        # purchase_date 设为 as_of-1，确保“可卖”，避免 T+1 规则在计划阶段误伤。
        try:
            pt.add_position_lot(str(sym), float(qty), float(price), as_of - _timedelta(days=1))
        except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
            continue

    # Default/team plan rebalance must not invent sell intent.
    # Holdings not present in `signals` are carried forward unless upstream emits an explicit
    # sell/reduce target. This keeps Scheduler as an execution pacer, not a stock replacement judge.
    signals_for_orders: dict[str, JsonDict] = {
        str(sym): dict(row) for sym, row in (signals or {}).items()
    }
    auto_sell_added = 0
    auto_sell_skipped = 0
    if bool(enable_rebalance):
        try:
            for sym, shares in (shares_by_symbol or {}).items():
                s = str(sym).strip()
                if not s:
                    continue
                try:
                    qty = float(shares or 0.0)
                except (TypeError, ValueError, OverflowError):
                    qty = 0.0
                if qty <= 0.0:
                    continue
                if s in signals_for_orders:
                    continue
                auto_sell_skipped += 1
        except (AttributeError, TypeError, ValueError, OverflowError):
            auto_sell_skipped = 0

    per_name_cap: float | None = None
    risk_trade_permissions = _extract_risk_trade_permissions(risk_hard_limits)
    if isinstance(risk_hard_limits, Mapping):
        # Evidence-only snapshot for debugging/offline compare.
        try:
            evidence_obj = risk_hard_limits.get("evidence")
            evidence: JsonDict = _dict_or_empty(evidence_obj)
            thresholds_obj = evidence.get("thresholds")
            thresholds: JsonDict = _dict_or_empty(thresholds_obj)
            diag["risk_hard_limits"] = {
                "status": str(risk_hard_limits.get("status") or ""),
                "effective_position_limit": _safe_float_default(
                    risk_hard_limits.get("effective_position_limit"),
                    0.0,
                ),
                "max_position_size": _safe_float_default(risk_hard_limits.get("max_position_size"), 0.0),
                "reasons": _list_value(risk_hard_limits.get("reasons")),
                # Keep evidence small but useful: it explains why a limit was derived.
                "evidence": {
                    "peak_drawdown": _safe_float_default(evidence.get("peak_drawdown"), 0.0),
                    "daily_drawdown": _safe_float_default(evidence.get("daily_drawdown"), 0.0),
                    "daily_loss": _safe_float_default(evidence.get("daily_loss"), 0.0),
                    "thresholds": dict(thresholds),
                },
            }
        except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
            diag["risk_hard_limits"] = {"status": "error", "reason": "non_jsonable"}

        if bool(risk_trade_permissions.get("allow_new_buy")):
            per_name_cap = _safe_float(risk_hard_limits.get("effective_position_limit"))
            if per_name_cap is not None and per_name_cap < 0.0:
                per_name_cap = 0.0
    diag["risk_trade_permissions"] = dict(risk_trade_permissions)

    # Phase 0: RebalanceScheduler（分批执行器）
    # - 目的：把“最终目标仓位”转换为“今天先推进多少”（减少换手/手续费冲击）
    # - 位置：订单构建前（signals -> scheduled_signals -> orders）
    # - 默认先 shadow（只落盘 diagnostics），避免一上来就改变生产行为
    try:
        from config.unified_config_v2 import get_config_value

        def _get_cfg(key_path: str, default: object) -> object:
            kp = str(key_path or "").strip()
            if kp == "rebalance_scheduler.mode_requested":
                v = getattr(cfg, "rebalance_scheduler_mode_requested_override", None)
                if v is not None and str(v).strip() != "":
                    return str(v).strip()
            if kp == "rebalance_scheduler.apply_mode_requested":
                v = getattr(cfg, "rebalance_scheduler_apply_mode_requested_override", None)
                if v is not None and str(v).strip() != "":
                    return str(v).strip()
            if kp == "rebalance_scheduler.max_trade_fraction_per_day":
                v = getattr(cfg, "rebalance_scheduler_max_trade_fraction_per_day_override", None)
                if v is not None:
                    return float(v)

            v = get_config_value(key_path, None)
            if v is not None:
                return v
            return get_config_value(f"trading_plan_generation.{key_path}", default)

        rs_mode_req = str(_get_cfg("rebalance_scheduler.mode_requested", "static_urgency_v1") or "").strip()
        # 默认 enforce（避免“能力做了但没人打开”）；约束不满足会在模块内自动回落到 shadow 并显式提示
        rs_apply_req = str(_get_cfg("rebalance_scheduler.apply_mode_requested", "enforce") or "").strip()
        try:
            raw_rs_max_frac = _get_cfg("rebalance_scheduler.max_trade_fraction_per_day", 0.5)
            rs_max_frac = float(raw_rs_max_frac) if isinstance(raw_rs_max_frac, (str, int, float)) else 0.5
        except (TypeError, ValueError, OverflowError):
            rs_max_frac = 0.5
    except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
        rs_mode_req = "off"
        rs_apply_req = "shadow"
        rs_max_frac = 0.0

    # Apply scheduler only when requested (mode != off) AND signals look like team/default fused signals.
    # (Per-trader artifacts should not churn unless explicitly opted in later.)
    if str(rs_mode_req or "").strip().lower() != "off":
        try:
            from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
                apply_rebalance_scheduler,
            )
        except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS as exc:  # pragma: no cover
            diag["rebalance_scheduler"] = {
                "status": "error",
                "reason": f"import_error:{exc}",
                "mode_requested": str(rs_mode_req),
                "apply_mode_requested": str(rs_apply_req),
                "facts_only": True,
            }
        else:
            # Use a conservative decision value for position fraction estimation.
            dv = portfolio.get("total_value")
            if dv is None:
                dv = cfg.total_value_default
            try:
                decision_value_for_sched = _safe_float_default(dv, 0.0)
            except (TypeError, ValueError, OverflowError):
                decision_value_for_sched = 0.0
            if decision_value_for_sched <= 0.0:
                decision_value_for_sched = float(cfg.total_value_default)

            # Build current position weights for symbols we may act on.
            cur_pos_w: dict[str, float] = {}
            if decision_value_for_sched > 0.0:
                for sym in list((signals_for_orders or {}).keys()):
                    s = str(sym)
                    if not s:
                        continue
                    try:
                        shares = float((shares_by_symbol or {}).get(s, 0.0) or 0.0)
                    except (TypeError, ValueError, OverflowError):
                        shares = 0.0
                    if shares <= 0.0:
                        continue
                    md = latest_market_data.get(s)
                    if not isinstance(md, dict):
                        continue
                    price = _safe_float(md.get("last_price")) or 0.0
                    if price <= 0.0:
                        continue
                    partial = shared_exits.get(s)
                    shares_after_exit = shares - sum(q for _, q in partial.orders) if partial else shares
                    cur_pos_w[s] = float(shares_after_exit) * float(price) / float(decision_value_for_sched)

            # Scheduling should operate on already-capped targets (cfg + risk hard limits).
            capped_for_sched: dict[str, JsonDict] = {}
            for sym, signal_row in (signals_for_orders or {}).items():
                if not isinstance(signal_row, dict):
                    continue
                row: JsonDict = dict(signal_row)
                w = _safe_float_default(row.get("target_position"), 0.0)
                if w < 0.0:
                    w = 0.0
                try:
                    w = min(float(w), float(cfg.max_position_size))
                except (TypeError, ValueError, OverflowError):
                    w = float(w)
                if per_name_cap is not None:
                    w = min(float(w), float(per_name_cap))
                row["target_position"] = float(max(0.0, w))
                capped_for_sched[str(sym)] = row

            try:
                scheduled_signals, rs_diag = apply_rebalance_scheduler(
                    as_of_date=str(as_of_date),
                    signals=dict(capped_for_sched or {}),
                    current_position_by_symbol=dict(cur_pos_w or {}),
                    mode_requested=str(rs_mode_req),
                    apply_mode_requested=str(rs_apply_req),
                    candidate_behavior_allowed=bool(
                        getattr(cfg, "rebalance_scheduler_candidate_behavior_allowed_override", False)
                    ),
                    max_trade_fraction_per_day=float(rs_max_frac),
                )
            except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS as exc:  # pragma: no cover
                rs_diag = {
                    "status": "error",
                    "reason": f"rebalance_scheduler_error:{exc}",
                    "mode_requested": str(rs_mode_req),
                    "apply_mode_requested": str(rs_apply_req),
                    "facts_only": True,
                }
                scheduled_signals = dict(capped_for_sched or {})

            # Attach diagnostics (facts-only).
            rebalance_scheduler_diag = _dict_or_empty(rs_diag)
            diag["rebalance_scheduler"] = rebalance_scheduler_diag
            try:
                portfolio_diag = _dict_or_empty(rebalance_scheduler_diag.get("portfolio"))
                portfolio_diag.update(
                    {
                        "decision_value_for_sched": float(decision_value_for_sched),
                        "current_position_symbol_count": int(len(cur_pos_w)),
                    }
                )
                rebalance_scheduler_diag["portfolio"] = portfolio_diag
            except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
                pass

            # Apply scheduled targets only when enforce is effective.
            try:
                if (
                    isinstance(rs_diag, dict)
                    and str(rs_diag.get("apply_mode_effective") or "") == "enforce"
                    and isinstance(scheduled_signals, dict)
                    and scheduled_signals
                ):
                    signals_for_orders = {
                        str(sym): _dict_or_empty(row) for sym, row in scheduled_signals.items()
                    }
            except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
                pass

    sig_objs: list[Signal] = []
    for sym, sig in (signals_for_orders or {}).items():
        w = _safe_float_default((sig or {}).get("target_position"), 0.0)
        if w < 0.0:
            # A 股 long-only：不生成负权重订单。
            continue
        # Apply hard caps (risk + cfg) before converting to lot-based orders.
        try:
            w = min(float(w), float(cfg.max_position_size))
        except (TypeError, ValueError, OverflowError):
            w = float(w)
        if per_name_cap is not None:
            w = min(float(w), float(per_name_cap))
        if w <= 0.0:
            # Rebalance support: keep zero-weight signals only for symbols we actually hold,
            # so the converter can generate sell-to-zero orders.
            try:
                held = float((shares_by_symbol or {}).get(str(sym), 0.0) or 0.0) > 0.0
            except (TypeError, ValueError, OverflowError):
                held = False
            if not held:
                continue
        sig_objs.append(
            Signal(
                symbol=str(sym),
                target_position=float(w),
                signal_source="tp_v2_team_pipeline",
            )
        )

    if not sig_objs:
        diag["reason"] = "no_valid_signals"
        return [], cast(ExecutableOrdersDiagnostics, diag)

    converter = cast(_SignalConverterLike, SignalConverter(min_trade_value=_ORDER_MIN_TRADE_VALUE))

    # Generate orders sequentially (sell then buy), simulating fills so buys can use cash
    # released from sells. This avoids "signals exist but zero orders" when cash is low
    # but holdings are available to rotate.
    if explicit_seat_context is not None:
        decision_value = float(explicit_seat_context["decision_value"])
        diag["decision_value_source"] = "explicit_equal_seat_capital_div_position_scale"
        diag["decision_value_seat_id"] = str(explicit_seat_context["seat_id"])
    else:
        try:
            decision_value = float(converter._get_decision_value(pt, latest_market_data))  # noqa: SLF001
        except (AttributeError, TypeError, ValueError, OverflowError):
            decision_value = 0.0
        diag["decision_value_source"] = "portfolio_cash_plus_visible_holdings"
    if decision_value <= 0.0:
        # Fallback: still allow sell-to-zero orders based on current holdings.
        try:
            decision_value = _safe_float_default(portfolio.get("total_value"), 0.0)
        except (TypeError, ValueError, OverflowError):
            decision_value = 0.0

    diag["rebalance_enabled"] = bool(enable_rebalance)
    diag["auto_sell_added"] = int(auto_sell_added)
    diag["auto_sell_skipped_unmentioned_holdings"] = int(auto_sell_skipped)
    diag["auto_sell_unmentioned_holdings_policy"] = "disabled_requires_explicit_sell_signal"
    try:
        diag["cash_before"] = float(getattr(pt, "get_cash", lambda: 0.0)())
    except (TypeError, ValueError, OverflowError):
        diag["cash_before"] = None
    diag["decision_value"] = float(decision_value)

    # Deterministic execution timestamp for replayable planning diagnostics.
    try:
        exec_time = _dt.fromisoformat(f"{as_of_date}T00:00:00").replace(tzinfo=_timezone.utc)
    except ValueError:
        exec_time = utc_now()

    resolved_seat_orders = {
        signal.symbol: shared_exits[signal.symbol].orders_for_target(
            signal.target_position, SignalConverter.A_SHARE_LOT_SIZE,
        )
        for signal in sig_objs
        if signal.symbol in shared_exits
    }

    def _is_sell_target(signal: Signal) -> bool:
        sym = str(getattr(signal, "symbol", "") or "")
        partial = shared_exits.get(sym)
        if partial is not None:
            return bool(resolved_seat_orders[sym])
        if not sym:
            return False
        price = converter._get_latest_price(sym, latest_market_data)  # noqa: SLF001
        if not price or float(price) <= 0.0:
            return False
        try:
            target_qty = int(float(decision_value) * float(signal.target_position) / float(price))
        except (TypeError, ValueError, OverflowError, ZeroDivisionError):
            target_qty = 0
        try:
            cur = int(converter._get_current_position(pt, sym))  # noqa: SLF001
        except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
            cur = int(getattr(pt, "get_total_position", lambda _s: 0.0)(sym) or 0.0)
        return int(target_qty) < int(cur)

    sorted_signals = sorted(sig_objs, key=_is_sell_target, reverse=True)

    # The account target may ask for reductions the named seats did not authorize.
    # Use their retained exposure here; never release capacity for an unbuilt sell.
    account_equity = _safe_float_default(portfolio.get("total_value"))
    account_weights = _dict_or_empty(portfolio.get("positions"))
    gross_cap_value: float | None = None
    gross_value = 0.0
    if policy_gross_exposure_cap is not None and isfinite(account_equity) and account_equity > 0.0 and any(
        _safe_float_default(account_weights.get(symbol)) - (exit_plan.exit_weight if symbol in signals else 0.0)
        > _safe_float_default(_dict_or_empty(signals.get(symbol)).get("target_position")) + 1e-12
        for symbol, exit_plan in shared_exits.items()
    ):
        gross_cap_value = policy_gross_exposure_cap * account_equity
        held_weights = {
            symbol: _safe_float_default(account_weights.get(symbol))
            for symbol, shares in shares_by_symbol.items()
            if shares > 0.0
        }
        if all(isfinite(weight) and weight > 0.0 for weight in held_weights.values()):
            gross_value = sum(held_weights.values()) * account_equity
        else:
            # An unmarked position cannot release buy capacity.
            gross_value = float("inf")

    reqs: list[tuple[_OrderRequestLike, _OrderAttribution]] = []
    cost_rate = float(cfg.transaction_cost_rate())
    diag["transaction_cost_rate"] = float(cost_rate)
    try:
        from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingTrade
    except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS as exc:
        diag["reason"] = f"import_error: {exc}"
        return [], cast(ExecutableOrdersDiagnostics, diag)

    # Facts-only: order sizing should be cash-feasible under the configured cost model.
    # SignalConverter uses a 1% cash buffer for buys; here we additionally ensure that
    # fees (and the combined commission+slippage proxy) cannot push cash negative.
    diag.setdefault("buy_qty_adjusted_count", 0)
    diag.setdefault("buy_qty_blocked_count", 0)
    diag.setdefault("buy_lot_size_blocked_count", 0)
    diag.setdefault("buy_lot_size_blocked_preview", [])
    diag.setdefault("risk_permission_buy_blocked_count", 0)
    diag.setdefault("risk_permission_sell_blocked_count", 0)
    diag.setdefault("buy_qty_adjusted_preview", [])
    diag.setdefault("seat_budget_buy_qty_adjusted_count", 0)
    diag.setdefault("seat_budget_buy_qty_blocked_count", 0)
    diag.setdefault("seat_budget_buy_qty_adjusted_preview", [])
    (
        seat_budget_remaining,
        seat_negative_cash_offset,
        seat_budget_sources,
        seat_owner_alias,
        seat_budget_diag,
    ) = _build_seat_budget_state(seat_state_snapshot)
    if seat_budget_diag:
        diag["seat_budget_guard"] = {
            "enabled": True,
            "seats": dict(seat_budget_diag),
            "facts_only": True,
            "constraint_role": "execution_constraint_input",
            "consumer": "order_builder",
            "boundary_read": (
                "team_seat_budget remains facts_only until seat_state_snapshot is consumed here"
            ),
        }
    else:
        diag["seat_budget_guard"] = {
            "enabled": False,
            "reason": "missing_seat_state_snapshot",
            "facts_only": True,
            "constraint_role": "missing_execution_constraint_input",
            "consumer": "order_builder",
        }

    order_inputs: list[tuple[Signal, _OrderAttribution, int | None]] = []
    for signal_obj in sorted_signals:
        symbol = signal_obj.symbol
        signal_meta = _dict_or_empty(signals_for_orders.get(symbol))
        scope = str(signal_meta.get("policy_scope") or "").strip()
        reason = str(signal_meta.get("override_reason") or "").strip()
        partial = shared_exits.get(symbol)
        if partial is not None:
            for seat, quantity in resolved_seat_orders[symbol]:
                attribution = _OrderAttribution(seat, seat, "seat", "", seat)
                order_inputs.append((signal_obj, attribution, quantity))
            continue
        attribution = _OrderAttribution(
            owner_trader=str(signal_meta.get("owner_trader") or "").strip(),
            seat_id=str(signal_meta.get("seat_id") or "").strip(),
            policy_scope=scope,
            override_reason=reason,
            budget_seat_id=_resolve_signal_seat_id(
                signal_meta=signal_meta,
                seat_budget_remaining=seat_budget_remaining,
                seat_owner_alias=seat_owner_alias,
            ),
        )
        order_inputs.append((signal_obj, attribution, None))

    for signal_obj, attribution, exit_quantity in order_inputs:
        signal_seat_id = attribution.budget_seat_id
        # SignalConverter intentionally returns None for a positive target whose
        # share delta is below one A-share lot.  Count that known execution fact
        # here so the existing facts-only diagnostic does not report a silent
        # zero-order plan when one-lot cash was available.
        if exit_quantity is None and bool(risk_trade_permissions.get("allow_new_buy")):
            try:
                symbol = str(getattr(signal_obj, "symbol", "") or "")
                signal_price = converter._get_latest_price(symbol, latest_market_data)  # noqa: SLF001
                target_position = float(getattr(signal_obj, "target_position", 0.0) or 0.0)
                target_qty = (
                    int(float(decision_value) * target_position / float(signal_price))
                    if signal_price and signal_price > 0
                    else 0
                )
                current_qty = int(converter._get_current_position(pt, symbol))  # noqa: SLF001
                buy_delta = int(target_qty - current_qty)
                minimum_buy_quantity = get_buy_quantity_rule(symbol).minimum
                if 0 < buy_delta < minimum_buy_quantity:
                    cash_now = float(getattr(pt, "get_cash", lambda: 0.0)() or 0.0)
                    max_cash = float(cash_now) * 0.99
                    if signal_seat_id and signal_seat_id in seat_budget_remaining:
                        max_cash = min(max_cash, float(seat_budget_remaining.get(signal_seat_id) or 0.0))
                    one_lot_value = float(signal_price or 0.0) * float(minimum_buy_quantity)
                    one_lot_cost = one_lot_value * (1.0 + float(cost_rate))
                    min_trade_value = float(getattr(converter, "min_trade_value", 200.0) or 0.0)
                    if max_cash + 1e-9 >= one_lot_cost and one_lot_value >= min_trade_value:
                        diag["buy_qty_blocked_count"] = (
                            _safe_int_default(diag.get("buy_qty_blocked_count")) + 1
                        )
                        diag["buy_lot_size_blocked_count"] = (
                            _safe_int_default(diag.get("buy_lot_size_blocked_count")) + 1
                        )
                        blocked_preview = diag.get("buy_lot_size_blocked_preview")
                        if isinstance(blocked_preview, list) and len(blocked_preview) < 10:
                            blocked_preview.append(
                                {
                                    "symbol": symbol,
                                    "price": float(signal_price or 0.0),
                                    "lot_size": minimum_buy_quantity,
                                    "requested_target_position": float(target_position),
                                    "requested_target_value": float(decision_value) * float(target_position),
                                    "requested_target_quantity": int(target_qty),
                                    "current_quantity": int(current_qty),
                                    "requested_buy_quantity": int(buy_delta),
                                    "one_lot_notional": float(one_lot_value),
                                    "one_lot_cost_with_fees": float(one_lot_cost),
                                    "cash_before": float(cash_now),
                                    "cash_available_for_buy": float(max_cash),
                                    "min_trade_value": float(min_trade_value),
                                    "seat_id": str(signal_seat_id or ""),
                                    "reason": "target_delta_below_one_lot",
                                }
                            )
            except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
                pass
        if exit_quantity is None:
            req_obj = converter._create_order_request_for_signal(  # noqa: SLF001
                signal_obj,
                pt,
                latest_market_data,
                float(decision_value),
            )
        else:
            req_obj = OrderRequest(asset_id=signal_obj.symbol, side=OrderSide.SELL, quantity=exit_quantity)
        if req_obj is None:
            # The converter can exhaust account cash before the later fee/seat
            # checks run. Count this actual early return without changing it.
            if bool(risk_trade_permissions.get("allow_new_buy")):
                try:
                    symbol = str(getattr(signal_obj, "symbol", "") or "")
                    signal_price = converter._get_latest_price(symbol, latest_market_data)  # noqa: SLF001
                    if signal_price is not None and signal_price > 0.0:
                        target_qty = int(float(decision_value) * float(signal_obj.target_position) / signal_price)
                        current_qty = converter._get_current_position(pt, symbol)  # noqa: SLF001
                        buy_rule = get_buy_quantity_rule(symbol)
                        cash_qty = int(converter._get_available_cash(pt) * 0.99 / signal_price)  # noqa: SLF001
                        if target_qty - current_qty >= buy_rule.minimum and buy_rule.floor(cash_qty) == 0:
                            diag["buy_qty_blocked_count"] = _safe_int_default(diag.get("buy_qty_blocked_count")) + 1
                except (AttributeError, TypeError, ValueError, OverflowError):
                    pass
            continue
        req = cast(_OrderRequestLike, req_obj)

        # Best-effort fill simulation for cash availability (facts-only).
        try:
            sym = str(getattr(req, "asset_id", "") or "")
            qty = _safe_float_default(getattr(req, "quantity", 0.0))
            if not sym or qty <= 0.0:
                continue
            order_price = converter._get_latest_price(sym, latest_market_data)  # noqa: SLF001
            if order_price is None or order_price <= 0.0:
                continue
            price_value = float(order_price)
            side = getattr(req, "side", None)
            side_v = getattr(side, "value", None) or str(side)
            side_s = "buy" if str(side_v).lower() in {"buy", "order_side.buy"} else "sell"

            if side_s == "buy" and not bool(risk_trade_permissions.get("allow_new_buy")):
                diag["risk_permission_buy_blocked_count"] = _safe_int_default(
                    diag.get("risk_permission_buy_blocked_count")
                ) + 1
                continue
            if side_s == "sell" and not bool(risk_trade_permissions.get("allow_reduce_sell")):
                diag["risk_permission_sell_blocked_count"] = _safe_int_default(
                    diag.get("risk_permission_sell_blocked_count")
                ) + 1
                continue

            if side_s == "buy":
                # Make quantity cash-feasible under (price + transaction_cost_rate).
                # required ~= qty * price * (1 + cost_rate) <= cash * 0.99
                cash_now = 0.0
                try:
                    cash_now = float(getattr(pt, "get_cash", lambda: 0.0)() or 0.0)
                except (TypeError, ValueError):
                    cash_now = 0.0
                max_cash = float(cash_now) * 0.99
                seat_budget_cash_cap: float | None = None
                if signal_seat_id and signal_seat_id in seat_budget_remaining:
                    seat_budget_cash_cap = float(max(0.0, float(seat_budget_remaining.get(signal_seat_id) or 0.0)))
                    max_cash = float(min(max_cash, seat_budget_cash_cap))
                seat_budget_binding = bool(
                    seat_budget_cash_cap is not None and seat_budget_cash_cap + 1e-9 < float(cash_now) * 0.99
                )
                denom = price_value * (1.0 + float(cost_rate))
                if denom > 0.0 and max_cash > 0.0:
                    max_qty = int(max_cash / denom)
                    max_qty = get_buy_quantity_rule(sym).floor(float(max_qty))
                else:
                    max_qty = 0
                gross_bound = False
                if gross_cap_value is not None:
                    gross_qty = get_buy_quantity_rule(sym).floor(max(0.0, gross_cap_value - gross_value) / price_value)
                    if gross_qty < min(max_qty, qty):
                        gross_bound = True
                        seat_budget_binding = False
                        max_qty = gross_qty
                        gross_preview = diag.get("buy_qty_adjusted_preview")
                        if isinstance(gross_preview, list) and len(gross_preview) < 10:
                            gross_preview.append(
                                {
                                    "symbol": sym,
                                    "price": price_value,
                                    "qty_before": int(qty),
                                    "qty_after": max_qty,
                                    "reason": "unallocated_shared_exit_gross_cap",
                                }
                            )

                if max_qty <= 0:
                    diag["buy_qty_blocked_count"] = _safe_int_default(diag.get("buy_qty_blocked_count")) + 1
                    if signal_seat_id and seat_budget_binding:
                        diag["seat_budget_buy_qty_blocked_count"] = _safe_int_default(
                            diag.get("seat_budget_buy_qty_blocked_count")
                        ) + 1
                    continue

                if max_qty < int(qty):
                    orig_qty = int(qty)
                    qty = float(max_qty)
                    try:
                        req.quantity = int(max_qty)
                    except (AttributeError, TypeError, ValueError, OverflowError):
                        pass
                    diag["buy_qty_adjusted_count"] = _safe_int_default(diag.get("buy_qty_adjusted_count")) + 1
                    prev = diag.get("buy_qty_adjusted_preview")
                    if not gross_bound and isinstance(prev, list) and len(prev) < 10:
                        prev.append(
                                {
                                    "symbol": str(sym),
                                    "price": float(price_value),
                                    "qty_before": int(orig_qty),
                                    "qty_after": int(max_qty),
                                    "cash_before": float(cash_now),
                            }
                        )
                    if signal_seat_id and seat_budget_binding:
                        diag["seat_budget_buy_qty_adjusted_count"] = _safe_int_default(
                            diag.get("seat_budget_buy_qty_adjusted_count")
                        ) + 1
                        seat_prev = diag.get("seat_budget_buy_qty_adjusted_preview")
                        if isinstance(seat_prev, list) and len(seat_prev) < 10:
                            seat_prev.append(
                                {
                                    "symbol": str(sym),
                                    "seat_id": str(signal_seat_id),
                                    "budget_source": str(seat_budget_sources.get(signal_seat_id) or "unknown"),
                                    "qty_before": int(orig_qty),
                                    "qty_after": int(max_qty),
                                    "seat_budget_remaining_before": float(
                                        seat_budget_remaining.get(signal_seat_id) or 0.0
                                    ),
                                }
                            )

                # Re-check minimum trade value after adjustment.
                try:
                    min_trade_value = float(getattr(converter, "min_trade_value", 200.0) or 0.0)
                except (TypeError, ValueError):
                    min_trade_value = 200.0
                if float(qty) * float(price_value) < float(min_trade_value):
                    diag["buy_qty_blocked_count"] = _safe_int_default(diag.get("buy_qty_blocked_count")) + 1
                    continue

            # Keep each accepted request bound to the attribution used for its budget.
            reqs.append((req, attribution))

            value = float(qty) * price_value
            if gross_cap_value is not None:
                if side_s == "buy":
                    gross_value += value
                else:
                    held_shares = _safe_float_default(shares_by_symbol.get(sym))
                    holding_value = max(0.0, _safe_float_default(account_weights.get(sym))) * account_equity
                    if held_shares > 0.0:
                        gross_value -= holding_value * min(1.0, qty / held_shares)
            fee = float(value) * float(cost_rate)
            order = PaperTradingOrder(
                asset_id=str(sym),
                quantity=float(qty),
                limit_price=float(price_value),
                order_type="market",
                side=str(side_s),
                timestamp=exec_time,
                tags={"source": "signal_converter", "planning": True},
            )
            trade = PaperTradingTrade(
                order=order,
                executed_quantity=float(qty),
                executed_price=float(price_value),
                execution_time=exec_time,
                fees=float(fee),
                tags={"planning": True},
            )
            pt.update_on_fill(trade)
            if signal_seat_id and signal_seat_id in seat_budget_remaining:
                if side_s == "buy":
                    net_cash_flow = float(value) + float(fee)
                    seat_budget_remaining[signal_seat_id] = float(
                        max(0.0, float(seat_budget_remaining.get(signal_seat_id) or 0.0) - net_cash_flow)
                    )
                else:
                    sell_proceeds = float(max(0.0, float(value) - float(fee)))
                    offset_before = float(seat_negative_cash_offset.get(signal_seat_id) or 0.0)
                    offset_after = float(max(0.0, offset_before - sell_proceeds))
                    seat_negative_cash_offset[signal_seat_id] = offset_after
                    released_budget = float(max(0.0, sell_proceeds - offset_before))
                    if released_budget > 0.0:
                        seat_budget_remaining[signal_seat_id] = float(
                            max(0.0, float(seat_budget_remaining.get(signal_seat_id) or 0.0) + released_budget)
                        )
        except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
            continue

    try:
        diag["cash_after"] = float(getattr(pt, "get_cash", lambda: 0.0)())
    except (AttributeError, TypeError, ValueError, OverflowError):
        diag["cash_after"] = None
    orders: list[ExecutableOrderRow] = []
    for r, attribution in reqs:
        try:
            sym = str(getattr(r, "asset_id", "") or "")
            if not sym:
                continue
            qty = _safe_int_default(getattr(r, "quantity", 0))
            if qty <= 0:
                continue
            side = getattr(r, "side", None)
            side_v = getattr(side, "value", None) or str(side)
            action = "buy" if str(side_v).lower() in {"buy", "order_side.buy"} else "sell"
            market_row = _dict_or_empty(latest_market_data.get(sym))
            price = _safe_float_default(
                market_row.get("last_price") or market_row.get("close"),
                0.0,
            )
            value = float(qty) * float(price) if price > 0 else 0.0
            order_row: dict[str, object] = {
                "symbol": sym,
                "action": action,
                "action_type": action,
                "quantity": int(qty),
                "price": float(price) if price > 0 else None,
                "value": float(value),
                "lot_size": get_buy_quantity_rule(sym).increment if action == "buy" else 100,
                "transaction_cost_estimate": float(value) * float(cfg.transaction_cost_rate()),
                "source": "signal_converter",
            }
            if attribution.owner_trader:
                order_row["owner_trader"] = attribution.owner_trader
            if attribution.seat_id:
                order_row["seat_id"] = attribution.seat_id
            if attribution.owner_trader or attribution.seat_id or attribution.policy_scope:
                order_row["policy_scope"] = attribution.policy_scope or "seat"
            if attribution.override_reason:
                order_row["override_reason"] = attribution.override_reason
            orders.append(cast(ExecutableOrderRow, order_row))
        except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
            continue

    # Facts-only summary for UI/debugging: helps explain cash usage and churn.
    # IMPORTANT: this does not change order semantics.
    try:
        buy_orders = [o for o in orders if isinstance(o, dict) and str(o.get("action") or "") == "buy"]
        sell_orders = [o for o in orders if isinstance(o, dict) and str(o.get("action") or "") == "sell"]
        buy_value_total = float(sum(float(o.get("value") or 0.0) for o in buy_orders))
        sell_value_total = float(sum(float(o.get("value") or 0.0) for o in sell_orders))
        tc_total = float(sum(float(o.get("transaction_cost_estimate") or 0.0) for o in orders))
        diag["buy_order_count"] = int(len(buy_orders))
        diag["sell_order_count"] = int(len(sell_orders))
        diag["buy_value_total"] = float(buy_value_total)
        diag["sell_value_total"] = float(sell_value_total)
        diag["gross_turnover_value_total"] = float(buy_value_total + sell_value_total)
        diag["transaction_cost_estimate_total"] = float(tc_total)
        diag["net_cash_flow_estimate"] = float(sell_value_total - buy_value_total - tc_total)
    except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
        pass
    if seat_budget_diag:
        seat_budget_guard = _dict_or_empty(diag.get("seat_budget_guard"))
        seat_budget_guard["remaining_by_seat"] = {
            str(seat_id): float(remaining) for seat_id, remaining in seat_budget_remaining.items()
        }
        seat_budget_guard["negative_cash_offset_by_seat"] = {
            str(seat_id): float(offset) for seat_id, offset in seat_negative_cash_offset.items()
        }
        diag["seat_budget_guard"] = seat_budget_guard

    diag["status"] = "success"
    diag["order_count"] = int(len(orders))
    # Final, stable summary bucket for UI/debugging (facts-only).
    try:
        diag["summary"] = build_executable_orders_summary(diag)
    except _RECOVERABLE_ORDER_BUILDER_DIAGNOSTIC_EXCEPTIONS:
        pass
    return orders, cast(ExecutableOrdersDiagnostics, diag)
