"""
文件路径：zservices/trading/named_seat_order_execution.py
文件名：named_seat_order_execution.py
文件职责：正式/研究共用 named-seat 撮合适配器；调用方决定账本边界，并返回可复放成交事实。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date, datetime, time
from typing import Protocol, cast
from zoneinfo import ZoneInfo

import pandas as pd

from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from share.utils.tradability_snapshot_loaders import (
    NO_PRICE_LIMIT_UPPER_SENTINEL,
    load_stk_limit_snapshot,
    load_suspend_snapshot,
)
from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingVenue
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
NAMED_SEAT_EXECUTION_SEMANTICS = "named_seat_t1_open_paper_venue_v1"
NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION = "named_seat_execution_market_snapshot_v1"
NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1 = "named_seat_execution_input_sha256_v1"
NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2 = "named_seat_execution_input_sha256_v2"
# New executions use the order-scoped projection.  V1 remains a read-only
# compatibility scope for historical receipts and replay artifacts.
NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE = NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2
SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES = frozenset(
    {
        NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
        NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
    }
)


class NamedSeatExecutionMarketSnapshotProvider(Protocol):
    """Provide one immutable market snapshot that may be shared across research lanes."""

    def __call__(
        self,
        *,
        symbols: Sequence[str],
        plan_date: str,
        execution_date: str,
    ) -> Mapping[str, object]: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_of_dicts(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [dict(row) for row in value if isinstance(row, dict)]


def _list_of_strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _float_or_zero(value: object) -> float:
    try:
        return float(cast(str | int | float, value)) if value is not None else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalise_iso_date(value: object, *, field: str) -> str:
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError(f"named_seat_execution_market_snapshot_{field}_invalid") from exc


def _finite_float(value: object, *, field: str, allow_zero: bool) -> float:
    if isinstance(value, bool):
        raise ValueError(f"named_seat_execution_market_snapshot_{field}_invalid")
    try:
        parsed = float(cast(str | int | float, value))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"named_seat_execution_market_snapshot_{field}_invalid") from exc
    if not math.isfinite(parsed) or parsed < 0.0 or (not allow_zero and parsed <= 0.0):
        raise ValueError(f"named_seat_execution_market_snapshot_{field}_invalid")
    return float(parsed)


def _normalise_execution_market_snapshot(
    snapshot: Mapping[str, object],
    *,
    required_symbols: Sequence[str],
    plan_date: str,
    execution_date: str,
    require_consistent_suspension: bool = False,
) -> JsonDict:
    schema_version = str(snapshot.get("schema_version") or "").strip()
    if schema_version != NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION:
        raise ValueError("named_seat_execution_market_snapshot_schema_version_invalid")
    snapshot_plan_date = _normalise_iso_date(snapshot.get("plan_date"), field="plan_date")
    snapshot_execution_date = _normalise_iso_date(snapshot.get("execution_date"), field="execution_date")
    if snapshot_plan_date != str(plan_date):
        raise ValueError("named_seat_execution_market_snapshot_plan_date_mismatch")
    if snapshot_execution_date != str(execution_date):
        raise ValueError("named_seat_execution_market_snapshot_execution_date_mismatch")

    daily_raw = snapshot.get("daily_by_symbol")
    if not isinstance(daily_raw, Mapping):
        raise ValueError("named_seat_execution_market_snapshot_daily_invalid")
    daily_by_symbol: dict[str, JsonDict] = {}
    for symbol_raw, context_raw in daily_raw.items():
        symbol = str(symbol_raw).strip()
        if not symbol or not isinstance(context_raw, Mapping):
            raise ValueError("named_seat_execution_market_snapshot_daily_invalid")
        context = dict(context_raw)
        context_symbol = str(context.get("symbol") or symbol).strip()
        if context_symbol != symbol:
            raise ValueError(f"named_seat_execution_market_snapshot_symbol_mismatch:{symbol}")
        daily_by_symbol[symbol] = {
            "symbol": symbol,
            "open": _finite_float(context.get("open"), field=f"daily_open:{symbol}", allow_zero=False),
            "high": _finite_float(context.get("high"), field=f"daily_high:{symbol}", allow_zero=False),
            "low": _finite_float(context.get("low"), field=f"daily_low:{symbol}", allow_zero=False),
            "close": _finite_float(context.get("close"), field=f"daily_close:{symbol}", allow_zero=False),
            "volume": _finite_float(context.get("volume"), field=f"daily_volume:{symbol}", allow_zero=True),
            "previous_close": _finite_float(
                context.get("previous_close"),
                field=f"daily_previous_close:{symbol}",
                allow_zero=True,
            ),
            "suspended_without_bar": bool(context.get("suspended_without_bar", False)),
        }
    missing_symbols = sorted({str(symbol).strip() for symbol in required_symbols if str(symbol).strip()} - set(daily_by_symbol))
    if missing_symbols:
        raise ValueError("named_seat_execution_market_snapshot_symbol_coverage_missing:" + ",".join(missing_symbols))

    limits_raw = snapshot.get("limits")
    if not isinstance(limits_raw, Mapping):
        raise ValueError("named_seat_execution_market_snapshot_limits_invalid")
    limits: dict[str, JsonDict] = {}
    for symbol_raw, limit_raw in limits_raw.items():
        symbol = str(symbol_raw).strip()
        if not symbol or not isinstance(limit_raw, Mapping):
            raise ValueError("named_seat_execution_market_snapshot_limits_invalid")
        up_limit = _finite_float(limit_raw.get("up_limit"), field=f"up_limit:{symbol}", allow_zero=False)
        down_limit = _finite_float(limit_raw.get("down_limit"), field=f"down_limit:{symbol}", allow_zero=True)
        if down_limit == 0.0 and up_limit < NO_PRICE_LIMIT_UPPER_SENTINEL:
            raise ValueError(f"named_seat_execution_market_snapshot_down_limit:{symbol}_invalid")
        limits[symbol] = {"up_limit": up_limit, "down_limit": down_limit}

    suspended_raw = snapshot.get("suspended_symbols")
    if not isinstance(suspended_raw, Sequence) or isinstance(suspended_raw, (str, bytes)):
        raise ValueError("named_seat_execution_market_snapshot_suspended_invalid")
    suspended_symbols = sorted({str(symbol).strip() for symbol in suspended_raw if str(symbol).strip()})
    if require_consistent_suspension:
        unconfirmed = daily_by_symbol.keys() - set(suspended_symbols)
        for symbol in sorted(unconfirmed):
            if daily_by_symbol[symbol]["suspended_without_bar"] is True:
                raise ValueError(f"named_seat_execution_suspension_unconfirmed:{symbol}:{execution_date}")

    calendar_raw = snapshot.get("calendar")
    if not isinstance(calendar_raw, Mapping):
        raise ValueError("named_seat_execution_market_snapshot_calendar_invalid")
    trading_days_raw = calendar_raw.get("trading_days")
    if not isinstance(trading_days_raw, Sequence) or isinstance(trading_days_raw, (str, bytes)):
        raise ValueError("named_seat_execution_market_snapshot_calendar_invalid")
    trading_days = sorted({_normalise_iso_date(value, field="calendar_date") for value in trading_days_raw})
    if snapshot_plan_date not in trading_days or snapshot_execution_date not in trading_days:
        raise ValueError("named_seat_execution_market_snapshot_calendar_coverage_missing")
    plan_index = trading_days.index(snapshot_plan_date)
    if plan_index + 1 >= len(trading_days) or trading_days[plan_index + 1] != snapshot_execution_date:
        raise ValueError("named_seat_execution_market_snapshot_calendar_not_next_trading_day")

    return {
        "schema_version": NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
        "plan_date": snapshot_plan_date,
        "execution_date": snapshot_execution_date,
        "daily_by_symbol": daily_by_symbol,
        "limits": limits,
        "suspended_symbols": suspended_symbols,
        "calendar": {"trading_days": trading_days},
    }


def frozen_suspension_valuation_close(
    *, symbol: str, row: Mapping[str, object], suspended_symbols: Collection[str],
) -> float | None:
    """Read the verified prior close of a suspended row, never its OHLC placeholder."""
    if symbol not in suspended_symbols or row.get("suspended_without_bar") is not True:
        return None
    value = row.get("previous_close")
    if isinstance(value, bool):
        return None
    close = _float_or_zero(value)
    return close if math.isfinite(close) and close > 0.0 else None

def _normalise_market_frame(frame: pd.DataFrame) -> pd.DataFrame:
    data = frame.copy()
    if "date" in data.columns:
        data["date"] = pd.to_datetime(data["date"], errors="coerce")
        data = data.dropna(subset=["date"]).set_index("date")
    elif "trade_date" in data.columns:
        data["trade_date"] = pd.to_datetime(data["trade_date"], errors="coerce")
        data = data.dropna(subset=["trade_date"]).set_index("trade_date")
    elif not isinstance(data.index, pd.DatetimeIndex):
        raise ValueError("named_seat_execution_market_date_missing")
    data.index = pd.to_datetime(data.index, errors="coerce").normalize()
    return data.loc[data.index.notna()].sort_index()


def _scalar_float(row: pd.Series, key: str, *, default: float = 0.0) -> float:
    value = row.get(key, default)
    if isinstance(value, pd.Series):
        value = value.iloc[0] if not value.empty else default
    parsed = _float_or_zero(value)
    return float(parsed if parsed > 0.0 else default)


def _load_execution_market_context(
    *,
    symbols: Sequence[str],
    plan_date: str,
    execution_date: str,
    suspended_symbols: set[str] | None = None,
) -> dict[str, JsonDict]:
    manager = get_local_unified_data_manager()
    execution_ts = pd.Timestamp(str(execution_date)).normalize()
    plan_ts = pd.Timestamp(str(plan_date)).normalize()
    suspended = {str(symbol).strip() for symbol in (suspended_symbols or set()) if str(symbol).strip()}
    contexts: dict[str, JsonDict] = {}
    for symbol in sorted({str(value).strip() for value in symbols if str(value).strip()}):
        frame = manager.get_stock_data(
            symbol=symbol,
            start_date=str(plan_date),
            end_date=str(execution_date),
            with_indicators=False,
        )
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            if symbol in suspended:
                contexts[symbol] = {
                    "symbol": symbol,
                    "open": 1.0,
                    "high": 1.0,
                    "low": 1.0,
                    "close": 1.0,
                    "volume": 0.0,
                    "previous_close": 0.0,
                    "suspended_without_bar": True,
                }
                continue
            raise ValueError(f"named_seat_execution_market_data_missing:{symbol}:{execution_date}")
        data = _normalise_market_frame(frame)
        if execution_ts not in data.index:
            if symbol in suspended:
                previous_close = 0.0
                if plan_ts in data.index:
                    plan_row = data.loc[plan_ts]
                    if isinstance(plan_row, pd.DataFrame):
                        plan_row = plan_row.iloc[-1]
                    previous_close = _scalar_float(plan_row, "close")
                placeholder_price = float(previous_close if previous_close > 0.0 else 1.0)
                contexts[symbol] = {
                    "symbol": symbol,
                    "open": placeholder_price,
                    "high": placeholder_price,
                    "low": placeholder_price,
                    "close": placeholder_price,
                    "volume": 0.0,
                    "previous_close": float(previous_close),
                    "suspended_without_bar": True,
                }
                continue
            raise ValueError(f"named_seat_execution_open_missing:{symbol}:{execution_date}")
        execution_row = data.loc[execution_ts]
        if isinstance(execution_row, pd.DataFrame):
            execution_row = execution_row.iloc[0]
        open_price = _scalar_float(execution_row, "open")
        if open_price <= 0.0:
            raise ValueError(f"named_seat_execution_open_invalid:{symbol}:{execution_date}")
        previous_close = _scalar_float(execution_row, "pre_close")
        if previous_close <= 0.0 and plan_ts in data.index:
            plan_row = data.loc[plan_ts]
            if isinstance(plan_row, pd.DataFrame):
                plan_row = plan_row.iloc[-1]
            previous_close = _scalar_float(plan_row, "close")
        contexts[symbol] = {
            "symbol": symbol,
            "open": float(open_price),
            "high": _scalar_float(execution_row, "high", default=open_price),
            "low": _scalar_float(execution_row, "low", default=open_price),
            "close": _scalar_float(execution_row, "close", default=open_price),
            "volume": _scalar_float(execution_row, "volume", default=0.0),
            "previous_close": float(previous_close),
        }
    return contexts


def build_named_seat_execution_market_snapshot(
    *,
    symbols: Sequence[str],
    plan_date: str,
    execution_date: str,
    require_valid_suspension: bool = False,
) -> JsonDict:
    """Freeze all market facts used by named-seat execution for one T+1 transition."""
    normalised_plan_date = _normalise_iso_date(plan_date, field="plan_date")
    normalised_execution_date = _normalise_iso_date(execution_date, field="execution_date")
    yyyymmdd = normalised_execution_date.replace("-", "")
    limits = load_stk_limit_snapshot(yyyymmdd)
    suspended = (
        load_suspend_snapshot(yyyymmdd, require_valid=True)
        if require_valid_suspension else load_suspend_snapshot(yyyymmdd)
    )
    daily_by_symbol = _load_execution_market_context(
        symbols=symbols,
        plan_date=normalised_plan_date,
        execution_date=normalised_execution_date,
        suspended_symbols=set(suspended),
    )
    return _normalise_execution_market_snapshot(
        {
            "schema_version": NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
            "plan_date": normalised_plan_date,
            "execution_date": normalised_execution_date,
            "daily_by_symbol": daily_by_symbol,
            "limits": limits,
            "suspended_symbols": sorted(suspended),
            # The caller already resolved this exact T -> T+1 pair. Keeping the pair here
            # avoids adding a new calendar dependency to the existing formal execution path.
            "calendar": {
                "trading_days": [normalised_plan_date, normalised_execution_date],
            },
        },
        required_symbols=symbols,
        plan_date=normalised_plan_date,
        execution_date=normalised_execution_date,
    )


def _plan_set_digest(parsed_orders: Sequence[Mapping[str, object]]) -> str:
    return _canonical_sha256([
        {
            "source_index": int(_float_or_zero(row.get("source_index"))),
            "symbol": str(row.get("symbol") or ""),
            "side": str(row.get("side") or ""),
            "seat_id": str(row.get("seat_id") or ""),
            "owner_trader": str(row.get("owner_trader") or ""),
            "quantity": float(_float_or_zero(row.get("quantity"))),
            "planned_price": float(_float_or_zero(row.get("price"))),
        }
        for row in parsed_orders
    ])


def build_named_seat_plan_set_digest(orders: Sequence[Mapping[str, object]]) -> str:
    """Compute the same order identity as the executor without loading market data."""
    return _plan_set_digest(_parse_execution_orders(orders))


def _build_execution_input_identity(
    *,
    market_snapshot: Mapping[str, object],
    parsed_orders: Sequence[Mapping[str, object]],
    plan_date: str,
    execution_date: str,
    commission: float,
    slippage: float,
    buy_quantity_contract_version: str = BUY_QUANTITY_CONTRACT_VERSION,
    identity_scope: str = NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE,
) -> JsonDict:
    # An explicit empty version reconstructs the historical identity shape for
    # receipt validation only; execution always uses the current default.
    if buy_quantity_contract_version not in {"", BUY_QUANTITY_CONTRACT_VERSION}:
        raise ValueError("named_seat_buy_quantity_contract_version_invalid")
    if identity_scope not in SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES:
        raise ValueError("named_seat_execution_input_identity_scope_invalid")
    daily_by_symbol = _dict_or_empty(market_snapshot.get("daily_by_symbol"))
    limits = _dict_or_empty(market_snapshot.get("limits"))
    suspended_symbols = _list_of_strings(market_snapshot.get("suspended_symbols"))
    calendar = _dict_or_empty(market_snapshot.get("calendar"))
    ordered_symbols = sorted(
        {
            str(row.get("symbol") or "").strip()
            for row in parsed_orders
            if str(row.get("symbol") or "").strip()
        }
    )
    ordered_daily_by_symbol = {
        symbol: daily_by_symbol[symbol]
        for symbol in ordered_symbols
        if symbol in daily_by_symbol
    }
    identity: JsonDict = {
        "identity_scope": identity_scope,
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "market_snapshot_schema_version": str(market_snapshot.get("schema_version") or ""),
        "plan_date": str(plan_date),
        "execution_date": str(execution_date),
        "commission": float(commission),
        "slippage": float(slippage),
        "daily_digest": _canonical_sha256(daily_by_symbol),
        "limit_digest": _canonical_sha256(limits),
        "suspend_digest": _canonical_sha256(suspended_symbols),
        "calendar_digest": _canonical_sha256(calendar),
        "market_snapshot_digest": _canonical_sha256(market_snapshot),
        "plan_set_digest": _plan_set_digest(parsed_orders),
    }
    if identity_scope == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2:
        identity["order_daily_digest"] = _canonical_sha256(ordered_daily_by_symbol)
    if buy_quantity_contract_version:
        identity["buy_quantity_contract_version"] = buy_quantity_contract_version
    identity["digest"] = _canonical_sha256(identity)
    return identity


def interpret_execution_input_identity(
    identity: Mapping[str, object],
    *,
    expected_plan_date: str | None = None,
    expected_execution_date: str | None = None,
    market_snapshot: Mapping[str, object] | None = None,
    ordered_symbols: Sequence[str] = (),
) -> JsonDict:
    """Interpret one identity without rewriting its historical representation.

    The adapter centralizes scope, digest, date, and V1/V2 daily-scope checks.
    V1 remains read-only: an unclassifiable daily digest is reported as unknown
    so callers can keep their existing fail-closed policy.
    """
    raw = dict(identity)
    scope = str(raw.get("identity_scope") or "").strip()
    if scope not in SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES:
        return {"status": "invalid", "reason": "identity_scope_invalid", "scope": scope}
    required: tuple[str, ...] = (
        "digest",
        "daily_digest",
        "limit_digest",
        "suspend_digest",
        "calendar_digest",
        "plan_set_digest",
    )
    if scope == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2:
        required = (*required, "order_daily_digest")
    for field in required:
        value = raw.get(field)
        if not isinstance(value, str) or len(value) != 64 or any(
            character not in "0123456789abcdef" for character in value
        ):
            return {
                "status": "invalid",
                "reason": f"identity_field_invalid:{field}",
                "scope": scope,
            }
    optional_digest = raw.get("market_snapshot_digest")
    if optional_digest is not None and (
        not isinstance(optional_digest, str)
        or len(optional_digest) != 64
        or any(character not in "0123456789abcdef" for character in optional_digest)
    ):
        return {
            "status": "invalid",
            "reason": "identity_field_invalid:market_snapshot_digest",
            "scope": scope,
        }
    actual_digest = str(raw.pop("digest"))
    if _canonical_sha256(raw) != actual_digest:
        return {"status": "invalid", "reason": "identity_digest_mismatch", "scope": scope}
    if expected_plan_date is not None and str(raw.get("plan_date") or "") != str(expected_plan_date):
        return {"status": "invalid", "reason": "identity_plan_date_mismatch", "scope": scope}
    if expected_execution_date is not None and str(raw.get("execution_date") or "") != str(expected_execution_date):
        return {"status": "invalid", "reason": "identity_execution_date_mismatch", "scope": scope}
    if raw.get("execution_semantics") != NAMED_SEAT_EXECUTION_SEMANTICS:
        return {"status": "invalid", "reason": "identity_execution_semantics_invalid", "scope": scope}

    daily_scope = "unknown"
    if market_snapshot is not None:
        daily_by_symbol = _dict_or_empty(market_snapshot.get("daily_by_symbol"))
        full_daily_digest = _canonical_sha256(daily_by_symbol)
        symbols = sorted({str(symbol).strip() for symbol in ordered_symbols if str(symbol).strip()})
        if any(symbol not in daily_by_symbol for symbol in symbols):
            return {"status": "invalid", "reason": "identity_order_symbol_coverage_missing", "scope": scope}
        order_daily_digest = _canonical_sha256(
            {symbol: daily_by_symbol[symbol] for symbol in symbols}
        )
        if scope == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2:
            if str(identity.get("order_daily_digest") or "") != order_daily_digest:
                return {"status": "invalid", "reason": "identity_order_daily_digest_mismatch", "scope": scope}
            if str(identity.get("daily_digest") or "") != full_daily_digest:
                return {"status": "invalid", "reason": "identity_daily_digest_mismatch", "scope": scope}
            daily_scope = "full"
        else:
            observed_daily_digest = str(identity.get("daily_digest") or "")
            if observed_daily_digest == full_daily_digest:
                daily_scope = "full"
            elif observed_daily_digest == order_daily_digest:
                daily_scope = "order_projection"
            else:
                daily_scope = "unknown"
    return {
        "status": "ok",
        "scope": scope,
        "daily_scope": daily_scope,
        "identity": dict(identity),
    }


def _seed_venue_from_snapshot(
    *,
    seat_id: str,
    snapshot: Mapping[str, object],
    commission: float,
    slippage: float,
) -> PaperTradingVenue:
    seat_cash = _dict_or_empty(snapshot.get("seat_cash_by_id"))
    cash = _float_or_zero(seat_cash.get(str(seat_id)))
    venue = PaperTradingVenue(
        name=f"named_seat_replay:{seat_id}",
        config={
            "initial_capital": float(cash),
            "fee": {"model": "ConstantFeeModel", "params": {"fee_rate": float(commission)}},
            "slippage": {
                "model": "ConstantSlippageModel",
                "params": {"slippage_bps": float(slippage) * 10000.0},
            },
        },
    )
    venue.portfolio.set_cash(float(cash))
    for symbol, position_raw in _dict_or_empty(snapshot.get("positions")).items():
        position = _dict_or_empty(position_raw)
        for holding in _list_of_dicts(position.get("seat_holdings")):
            holding_seat = str(holding.get("seat_id") or holding.get("owner_trader") or "").strip()
            if holding_seat != str(seat_id):
                continue
            lots = _list_of_dicts(holding.get("purchase_lots"))
            shares_total = _float_or_zero(holding.get("shares_total"))
            if shares_total > 0.0 and not lots:
                raise ValueError(f"named_seat_execution_purchase_lots_missing:{seat_id}:{symbol}")
            seeded = 0.0
            for lot in lots:
                quantity = _float_or_zero(lot.get("quantity"))
                cost_price = _float_or_zero(lot.get("cost_price"))
                buy_date_text = str(lot.get("buy_date") or "").strip()
                if quantity <= 0.0 or cost_price <= 0.0 or not buy_date_text:
                    raise ValueError(f"named_seat_execution_purchase_lot_invalid:{seat_id}:{symbol}")
                try:
                    purchase_date = date.fromisoformat(buy_date_text[:10])
                except ValueError as exc:
                    raise ValueError(
                        f"named_seat_execution_purchase_lot_date_invalid:{seat_id}:{symbol}"
                    ) from exc
                venue.portfolio.add_position_lot(
                    asset_id=str(symbol),
                    quantity=float(quantity),
                    cost_price=float(cost_price),
                    purchase_date=purchase_date,
                )
                seeded += float(quantity)
            if abs(float(seeded) - float(shares_total)) > 1e-6:
                raise ValueError(f"named_seat_execution_purchase_lot_quantity_mismatch:{seat_id}:{symbol}")
    return venue


def _build_account_state(
    *,
    venues: Mapping[str, PaperTradingVenue],
    execution_date: str,
) -> JsonDict:
    positions: JsonDict = {}
    seat_cash_by_id: dict[str, float] = {}
    for seat_id, venue in sorted(venues.items()):
        seat_cash_by_id[str(seat_id)] = float(venue.portfolio.get_cash())
        for symbol, lots in sorted(venue.portfolio.positions.items()):
            purchase_lots: JsonRows = []
            total_quantity = 0.0
            total_cost = 0.0
            sellable = 0.0
            locked = 0.0
            for lot in lots:
                quantity = float(lot.quantity)
                if quantity <= 0.0:
                    continue
                total_quantity += quantity
                total_cost += quantity * float(lot.cost_price)
                if lot.purchase_date < date.fromisoformat(str(execution_date)):
                    sellable += quantity
                else:
                    locked += quantity
                purchase_lots.append(
                    {
                        "owner_trader": str(seat_id),
                        "seat_id": str(seat_id),
                        "quantity": float(quantity),
                        "cost_price": float(lot.cost_price),
                        "buy_date": str(lot.purchase_date.isoformat()),
                    }
                )
            if total_quantity <= 0.0:
                continue
            position = _dict_or_empty(positions.get(str(symbol)))
            holdings = _list_of_dicts(position.get("seat_holdings"))
            holdings.append(
                {
                    "owner_trader": str(seat_id),
                    "seat_id": str(seat_id),
                    "shares_total": float(total_quantity),
                    "sellable_shares": float(sellable),
                    "locked_shares_today": float(locked),
                    "avg_cost": float(total_cost / total_quantity),
                    "purchase_lots": purchase_lots,
                }
            )
            aggregate_shares = _float_or_zero(position.get("shares")) + total_quantity
            aggregate_cost = _float_or_zero(position.get("cost_price")) * _float_or_zero(
                position.get("shares")
            ) + total_cost
            positions[str(symbol)] = {
                "shares": float(aggregate_shares),
                "cost_price": float(aggregate_cost / aggregate_shares),
                "seat_holdings": holdings,
            }
    return {
        "as_of_date": str(execution_date),
        "seat_cash_by_id": seat_cash_by_id,
        "positions": positions,
    }


def _parse_execution_orders(orders: Sequence[Mapping[str, object]]) -> JsonRows:
    parsed_orders: JsonRows = []
    for index, row_raw in enumerate(orders):
        row = dict(row_raw)
        symbol = str(row.get("symbol") or row.get("asset_id") or "").strip()
        side = str(row.get("action") or row.get("action_type") or row.get("side") or "").strip().lower()
        seat_id = str(row.get("seat_id") or row.get("owner_trader") or "").strip()
        quantity = _float_or_zero(row.get("quantity"))
        if not symbol or side not in {"buy", "sell"} or not seat_id or quantity <= 0.0:
            continue
        parsed_orders.append(
            {
                **row,
                "symbol": symbol,
                "side": side,
                "seat_id": seat_id,
                "owner_trader": str(row.get("owner_trader") or seat_id),
                "quantity": float(quantity),
                "source_index": int(index),
            }
        )
    return parsed_orders


def missing_execution_order_limits(
    *, order_symbols: Iterable[str], market_snapshot: Mapping[str, object],
) -> list[str]:
    """List ordered symbols without a same-day limit or confirmed suspension."""
    return sorted(set(order_symbols).difference(
        _dict_or_empty(market_snapshot.get("limits")),
        _list_of_strings(market_snapshot.get("suspended_symbols")),
    ))


def formal_open_timing_reason(*, plan: Mapping[str, object], execution_date: str) -> str:
    """Check the formal F plan cutoff without settling or matching any orders."""
    metadata = _dict_or_empty(plan.get("plan_metadata"))
    try:
        generated_at = datetime.fromisoformat(str(metadata.get("generated_at") or ""))
        market_open = datetime.combine(date.fromisoformat(execution_date), time(9, 30), ZoneInfo("Asia/Shanghai"))
        if generated_at.utcoffset() is None:
            return "plan_generation_time_unavailable"
    except (ValueError, OverflowError):
        return "plan_generation_time_unavailable"
    return "plan_not_ready_before_open" if generated_at >= market_open else ""


def validate_formal_settlement_only_receipt(
    *, receipt: Mapping[str, object], timing_reason: str, has_plan_orders: bool,
) -> None:
    """Validate the formal F receipt for a nonempty plan that missed the cutoff."""
    if (
        not timing_reason or not has_plan_orders
        or receipt.get("settlement_only_reason") != timing_reason
        or any(type(receipt.get(key)) is not int or receipt.get(key) != 0
               for key in ("order_count", "fill_count", "rejected_count"))
    ):
        raise RuntimeError("formal_daily_execution_settlement_receipt_invalid")


def execute_named_seat_orders_at_open(
    *,
    prior_snapshot: Mapping[str, object],
    orders: Sequence[Mapping[str, object]],
    plan_date: str,
    execution_date: str,
    commission: float,
    slippage: float,
    execution_market_snapshot: Mapping[str, object] | None = None,
    execution_market_snapshot_provider: NamedSeatExecutionMarketSnapshotProvider | None = None,
    require_research_provenance: bool = False,
    require_order_limit_coverage: bool = False,
    require_consistent_suspension: bool = False,
) -> JsonDict:
    """Execute plan-day quantities at the next trading day's real open via PaperTradingVenue.

    ``require_research_provenance`` is used by replay callers to fail before
    execution when an order does not carry the six source fields required for
    attributable research accounting.  Formal execution keeps its existing
    input contract and supplies official provenance when ledger events are
    materialized.
    """
    parsed_orders = _parse_execution_orders(orders)

    if require_research_provenance:
        required = (
            "source_scope",
            "source_epoch_id",
            "source_plan_date",
            "source_execution_date",
            "source_plan_path",
            "source_plan_sha256",
        )
        for row in parsed_orders:
            if str(row.get("source_scope") or "") != "research_track_plan":
                raise ValueError("research_order_source_scope_invalid")
            if any(not str(row.get(field) or "").strip() for field in required[1:]):
                raise ValueError("research_order_provenance_missing")

    if execution_market_snapshot is not None and execution_market_snapshot_provider is not None:
        raise ValueError("named_seat_execution_market_snapshot_source_ambiguous")

    execution_symbols = [str(row.get("symbol") or "") for row in parsed_orders]
    market_snapshot_raw: Mapping[str, object]
    if execution_market_snapshot is not None:
        market_snapshot_raw = execution_market_snapshot
    elif execution_market_snapshot_provider is not None:
        market_snapshot_raw = execution_market_snapshot_provider(
            symbols=execution_symbols,
            plan_date=str(plan_date),
            execution_date=str(execution_date),
        )
    else:
        market_snapshot_raw = build_named_seat_execution_market_snapshot(
            symbols=execution_symbols,
            plan_date=str(plan_date),
            execution_date=str(execution_date),
        )
    market_snapshot = _normalise_execution_market_snapshot(
        market_snapshot_raw,
        required_symbols=execution_symbols,
        plan_date=str(plan_date),
        execution_date=str(execution_date),
        require_consistent_suspension=require_consistent_suspension,
    )
    if require_order_limit_coverage:
        missing = missing_execution_order_limits(order_symbols=execution_symbols, market_snapshot=market_snapshot)
        if missing:
            raise ValueError(f"named_seat_execution_order_limits_missing:{execution_date}:{','.join(missing)}")

    seat_cash = _dict_or_empty(prior_snapshot.get("seat_cash_by_id"))
    seat_ids = sorted(
        {str(value).strip() for value in seat_cash if str(value).strip()}
        | {str(row.get("seat_id") or "").strip() for row in parsed_orders}
    )
    venues = {
        seat_id: _seed_venue_from_snapshot(
            seat_id=seat_id,
            snapshot=prior_snapshot,
            commission=float(commission),
            slippage=float(slippage),
        )
        for seat_id in seat_ids
    }
    limits: dict[str, dict[str, float]] = {}
    for symbol, value in _dict_or_empty(market_snapshot.get("limits")).items():
        limit_row = _dict_or_empty(value)
        limits[symbol] = {
            "up_limit": _float_or_zero(limit_row.get("up_limit")),
            "down_limit": _float_or_zero(limit_row.get("down_limit")),
        }
    suspended = {
        str(symbol)
        for symbol in _list_of_strings(market_snapshot.get("suspended_symbols"))
        if str(symbol)
    }
    market_context = {
        symbol: _dict_or_empty(value)
        for symbol, value in _dict_or_empty(market_snapshot.get("daily_by_symbol")).items()
    }
    execution_input_identity = _build_execution_input_identity(
        market_snapshot=market_snapshot,
        parsed_orders=parsed_orders,
        plan_date=str(plan_date),
        execution_date=str(execution_date),
        commission=float(commission),
        slippage=float(slippage),
    )
    execution_time = datetime.fromisoformat(f"{execution_date}T09:30:00")
    fills: JsonRows = []
    order_results: JsonRows = []

    for seat_id, venue in venues.items():
        venue.set_time(execution_time)
        venue.set_previous_close_prices(
            {
                symbol: _float_or_zero(context.get("previous_close"))
                for symbol, context in market_context.items()
                if _float_or_zero(context.get("previous_close")) > 0.0
            }
        )
        venue.update_price_limits(limits)
        venue.update_suspended_stocks(suspended)
        for row in [item for item in parsed_orders if str(item.get("seat_id")) == seat_id]:
            symbol = str(row.get("symbol"))
            context = _dict_or_empty(market_context.get(symbol))
            venue.update_market_data(context)
            source_index = int(_float_or_zero(row.get("source_index")))
            order_id = f"named_seat_{execution_date}_{seat_id}_{source_index}_{symbol}_{row.get('side')}"
            order = PaperTradingOrder(
                asset_id=symbol,
                quantity=_float_or_zero(row.get("quantity")),
                limit_price=_float_or_zero(context.get("open")),
                order_type="limit",
                side=str(row.get("side")),
                timestamp=execution_time,
                order_id=order_id,
                tags={
                    "source": "named_seat_t1_open_execution_v1",
                    "plan_date": str(plan_date),
                    "execution_date": str(execution_date),
                    "planned_price": _float_or_zero(row.get("price")),
                    "owner_trader": str(row.get("owner_trader") or seat_id),
                    "seat_id": str(seat_id),
                },
            )
            venue.send_order(order)
            order_row = order.to_dict()
            order_row["owner_trader"] = str(row.get("owner_trader") or seat_id)
            order_row["seat_id"] = str(seat_id)
            order_results.append(order_row)
            if order.executed_quantity <= 0.0:
                continue
            trade = venue.trades[-1]
            if trade.slippage is None:
                raise RuntimeError(f"named_seat_execution_trade_slippage_missing:{order_id}")
            fills.append(
                {
                    "event_id": str(order_id),
                    "symbol": symbol,
                    "side": str(row.get("side")),
                    "quantity": float(order.executed_quantity),
                    "price": float(order.executed_price),
                    "fees_total": float(order.fee),
                    "slippage": float(trade.slippage),
                    "owner_trader": str(row.get("owner_trader") or seat_id),
                    "seat_id": str(seat_id),
                    "policy_scope": "seat",
                    "source_scope": str(row.get("source_scope") or ""),
                    "source_epoch_id": str(row.get("source_epoch_id") or ""),
                    "source_plan_date": str(row.get("source_plan_date") or ""),
                    "source_execution_date": str(row.get("source_execution_date") or ""),
                    "source_plan_path": str(row.get("source_plan_path") or ""),
                    "source_plan_sha256": str(row.get("source_plan_sha256") or ""),
                    "execution_time": execution_time.isoformat(),
                    "planned_price": _float_or_zero(row.get("price")),
                }
            )

    return {
        "status": "ok",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "plan_date": str(plan_date),
        "execution_date": str(execution_date),
        "commission": float(commission),
        "slippage": float(slippage),
        "execution_input_identity": execution_input_identity,
        "fills": fills,
        "orders": order_results,
        "account_state": _build_account_state(venues=venues, execution_date=str(execution_date)),
        "facts_only": True,
    }


__all__ = [
    "NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE",
    "NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1",
    "NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2",
    "NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION",
    "NAMED_SEAT_EXECUTION_SEMANTICS",
    "SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES",
    "NamedSeatExecutionMarketSnapshotProvider",
    "build_named_seat_execution_market_snapshot",
    "execute_named_seat_orders_at_open",
    "interpret_execution_input_identity",
    "missing_execution_order_limits",
]
