"""
文件路径：zservices/accounting/account_snapshot_service.py
文件名：account_snapshot_service.py
主要功能/职责：从 account_epoch 与 account_events 唯一派生正式账户快照，并输出 account_config 供计划链路消费。

设计约束：
- 耐久事实只认 account_epoch.json + account_events.jsonl；snapshot 是唯一正式派生读板。
- paper_trading_last.json 仅是执行/回放监控报告，禁止用其末态初始化、恢复或修补正式账户。
- UI 只负责录入“初始资金/出入金/成交回执”，禁止手填仓位/可用现金/总资产。
- fail-fast：关键字段缺失（如 fees/价格）时，快照应显式 status=no_data/error。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import RLock
from typing import SupportsFloat, SupportsIndex
from uuid import uuid4
from zoneinfo import ZoneInfo

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

from .account_ledger import AccountLedger, AccountLedgerPaths

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
SeatLotsBySymbol = dict[str, dict[str, JsonRows]]
SeatHoldingsBySymbol = dict[str, JsonRows]
ACCOUNT_EVENT_ORDERING_SEMANTICS = "event_time_stable_ledger_order_v1"
ACCOUNT_VALUATION_SEMANTICS = "local_close_as_of_date_inclusive_v1"
SEAT_POSITION_ORDERING_SEMANTICS = "earliest_open_lot_date_then_symbol_v1"
ACCOUNT_SNAPSHOT_SCHEMA_VERSION = 2

_ACCOUNT_SNAPSHOT_SERVICE_LOCK = RLock()
_configured_account_snapshot_service_provider: Callable[[], AccountSnapshotService] | None = None


def _event_datetime(event: Mapping[str, object], *, timezone: str = "Asia/Shanghai") -> datetime:
    event_time_text = str(event.get("event_time") or "")
    try:
        event_time = datetime.fromisoformat(event_time_text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid_event_time") from exc
    target_timezone = ZoneInfo(str(timezone))
    if event_time.tzinfo is None:
        event_time = event_time.replace(tzinfo=target_timezone)
    return event_time.astimezone(target_timezone)


def _event_sort_key(event: Mapping[str, object]) -> datetime:
    try:
        return _event_datetime(event)
    except ValueError:
        return datetime.max.replace(tzinfo=ZoneInfo("Asia/Shanghai"))


def _events_in_time_order(events: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    # Python's sort is stable: the append-only ledger line order is the canonical
    # tie-breaker for fills sharing one exchange timestamp.
    return sorted(list(events or []), key=_event_sort_key)


def _events_sha256(events: Sequence[Mapping[str, object]]) -> str:
    canonical = json.dumps(list(events), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AccountSnapshotPaths:
    base_dir: Path

    @staticmethod
    def default() -> AccountSnapshotPaths:
        return AccountSnapshotPaths(base_dir=Path("runtime_data") / "accounting")

    @property
    def snapshot_last_path(self) -> Path:
        return self.base_dir / "account_snapshot_last.json"

    @property
    def snapshot_history_dir(self) -> Path:
        return self.base_dir / "account_snapshot_history"

    def snapshot_history_path(self, *, as_of_date: str) -> Path:
        return self.snapshot_history_dir / f"{as_of_date}_account_snapshot.json"


def _json_load(path: Path) -> object | None:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    stream = tmp.open("x", encoding="utf-8")
    try:
        with stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _load_account_epoch(base_dir: Path) -> JsonDict | None:
    try:
        path = base_dir / "account_epoch.json"
        raw = _json_load(path)
        return raw if isinstance(raw, dict) else None
    except (OSError, TypeError, ValueError, AttributeError):
        return None


def _to_float(v: object, default: float = 0.0) -> float:
    try:
        if v is None:
            return float(default)
        if not isinstance(v, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(default)
        return float(v)
    except (TypeError, ValueError):
        return float(default)


def _to_optional_positive_float(value: object) -> float | None:
    parsed = _to_float(value, math.nan)
    return float(parsed) if math.isfinite(parsed) and parsed > 0.0 else None


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _build_reset_formal_seat_cash_seed(*, total_value: float) -> tuple[dict[str, float], JsonDict]:
    formal_traders = [str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES if str(item)]
    if total_value <= 0.0 or not formal_traders:
        return {}, {}

    seat_count = len(formal_traders)
    per_seat_cash = float(total_value) / float(seat_count)
    per_seat_cash = max(0.0, float(per_seat_cash))
    if per_seat_cash <= 0.0:
        return {}, {}

    seat_cash = {seat_id: float(per_seat_cash) for seat_id in formal_traders}
    allocated_cash = sum(float(v) for v in seat_cash.values())
    evidence = {
        "source": "account_epoch_reset_initial_capital",
        "trader_types": list(formal_traders),
        "mode": "equal_capital_sleeves_v1",
        "per_seat_cash": float(per_seat_cash),
        "allocated_cash": float(allocated_cash),
        "unassigned_cash": float(max(0.0, float(total_value) - allocated_cash)),
    }
    return seat_cash, evidence


def _resolve_fill_seat_fields(
    payload: Mapping[str, object],
    *,
    allowed_seat_ids: Sequence[str] | None = None,
    aggregate_to_seat_id: str | None = None,
) -> tuple[str, str]:
    owner_trader = str(payload.get("owner_trader") or "").strip()
    seat_id = str(payload.get("seat_id") or "").strip()
    formal_seats = set(allowed_seat_ids or _formal_seat_ids())
    if not owner_trader or not seat_id:
        raise ValueError("account_fill_seat_identity_missing")
    if owner_trader != seat_id:
        raise ValueError(f"account_fill_seat_identity_mismatch:{owner_trader}:{seat_id}")
    if seat_id not in formal_seats:
        raise ValueError(f"account_fill_seat_invalid:{seat_id}")
    aggregate = str(aggregate_to_seat_id or "").strip()
    if aggregate:
        if aggregate not in formal_seats:
            raise ValueError(f"account_fill_aggregate_seat_invalid:{aggregate}")
        return aggregate, aggregate
    return owner_trader, seat_id


def _append_seat_buy_lot(
    seat_lots: SeatLotsBySymbol,
    *,
    symbol: str,
    owner_trader: str,
    seat_id: str,
    quantity: float,
    price: float,
    buy_date: date,
) -> None:
    if quantity <= 0.0:
        return
    sym_map = seat_lots.setdefault(str(symbol), {})
    lots = sym_map.setdefault(str(seat_id), [])
    lots.append(
        {
            "owner_trader": str(owner_trader),
            "seat_id": str(seat_id),
            "quantity": float(quantity),
            "cost_price": float(price),
            "buy_date": str(buy_date.isoformat()),
        }
    )


def _consume_seat_sell_lots(
    seat_lots: SeatLotsBySymbol,
    *,
    symbol: str,
    seat_id: str,
    quantity: float,
    sell_date: date,
) -> None:
    remaining = float(quantity)
    sym_map = _dict_or_empty(seat_lots.get(str(symbol)))
    candidate_seats = [str(seat_id)]

    for sid in candidate_seats:
        lots = [lot for lot in _list_or_empty(sym_map.get(str(sid))) if isinstance(lot, dict)]
        for lot in lots:
            if remaining <= 1e-9:
                break
            qty = _to_float(lot.get("quantity"))
            if qty <= 1e-9:
                continue
            buy_date = _try_parse_date(str(lot.get("buy_date") or ""))
            if buy_date is None:
                raise ValueError(f"seat_purchase_lot_date_invalid:{symbol}:{sid}")
            # A-share T+1 is an accounting invariant, not only an execution-layer
            # guard. A malformed/manual fill must not consume a same-day lot.
            if buy_date >= sell_date:
                continue
            consumed = min(float(qty), float(remaining))
            lot["quantity"] = float(max(0.0, qty - consumed))
            remaining -= float(consumed)
        sym_map[str(sid)] = [lot for lot in lots if _to_float(lot.get("quantity")) > 1e-9]
    if remaining > 1e-9:
        raise ValueError(f"seat_t1_oversell_fill:{symbol}:{seat_id}")


def _build_seat_holdings_from_lots(
    *,
    lots_by_symbol: SeatLotsBySymbol,
    as_of_date: date,
    allowed_seat_ids: Sequence[str] | None = None,
) -> SeatHoldingsBySymbol:
    out: SeatHoldingsBySymbol = {}
    for symbol, seat_map in (lots_by_symbol or {}).items():
        rows: JsonRows = []
        for seat_id, lots in (seat_map or {}).items():
            if not isinstance(lots, list) or not lots:
                continue
            total_shares = 0.0
            total_cost = 0.0
            sellable = 0.0
            locked = 0.0
            owner_trader = str(seat_id)
            for lot in lots:
                qty = _to_float(lot.get("quantity"))
                cost = _to_float(lot.get("cost_price"))
                if qty <= 0.0:
                    continue
                total_shares += qty
                total_cost += qty * cost
                owner_trader = str(lot.get("owner_trader") or owner_trader)
                buy_date = _try_parse_date(str(lot.get("buy_date") or ""))
                if buy_date is not None and buy_date >= as_of_date:
                    locked += qty
                else:
                    sellable += qty
            if total_shares <= 0.0:
                continue
            normalized_owner = str(owner_trader).strip()
            normalized_seat = str(seat_id).strip()
            if not normalized_owner or not normalized_seat or normalized_owner != normalized_seat:
                raise ValueError(f"seat_holding_identity_invalid:{symbol}")
            if normalized_seat not in set(allowed_seat_ids or _formal_seat_ids()):
                raise ValueError(f"seat_holding_identity_unknown:{symbol}:{normalized_seat}")
            rows.append(
                {
                    "owner_trader": normalized_owner,
                    "seat_id": normalized_seat,
                    "shares_total": float(total_shares),
                    "sellable_shares": float(sellable),
                    "locked_shares_today": float(locked),
                    "avg_cost": float(total_cost / total_shares) if total_shares > 0 else 0.0,
                    # Keep remaining event-ledger lots available to the existing
                    # T+1 and holding-age consumers.
                    "purchase_lots": [dict(lot) for lot in lots if _to_float(lot.get("quantity")) > 0.0],
                }
            )
        if rows:
            rows.sort(key=lambda row: (str(row.get("seat_id") or ""), str(row.get("owner_trader") or "")))
            out[str(symbol)] = rows
    return out


def _seat_position_sort_key(item: tuple[str, object]) -> tuple[bool, date, str]:
    symbol, raw_position = item
    position = _dict_or_empty(raw_position)
    lot_days = [
        parsed
        for lot in _list_or_empty(position.get("purchase_lots"))
        if isinstance(lot, dict)
        and _to_float(lot.get("quantity")) > 0.0
        and (parsed := _try_parse_date(str(lot.get("buy_date") or ""))) is not None
    ]
    earliest_open_lot_day = min(lot_days) if lot_days else date.max
    return not bool(lot_days), earliest_open_lot_day, str(symbol)


def _build_unified_seats(
    *,
    seat_cash_by_id: Mapping[str, object],
    holdings_by_symbol: Mapping[str, object],
    prices: Mapping[str, float] | None = None,
    allowed_seat_ids: Sequence[str] | None = None,
) -> JsonDict:
    """Build the single in-snapshot seat view from replayed cash and lots."""
    prices_by_symbol = dict(prices or {})
    seat_ids = set(allowed_seat_ids or _formal_seat_ids()) | {str(key) for key in seat_cash_by_id}
    seats: JsonDict = {
        seat_id: {"cash": float(_to_float(seat_cash_by_id.get(seat_id))), "positions": {}}
        for seat_id in sorted(seat_ids)
        if seat_id
    }
    for symbol, raw_holdings in holdings_by_symbol.items():
        for raw_holding in _list_or_empty(raw_holdings):
            if not isinstance(raw_holding, dict):
                continue
            holding = dict(raw_holding)
            seat_id = str(holding.get("seat_id") or "").strip()
            if not seat_id:
                raise ValueError(f"seat_holding_identity_missing:{symbol}")
            seat = _dict_or_empty(seats.setdefault(seat_id, {"cash": 0.0, "positions": {}}))
            positions = _dict_or_empty(seat.get("positions"))
            price = float(prices_by_symbol.get(str(symbol), 0.0))
            shares = float(_to_float(holding.get("shares_total")))
            holding["last_price"] = float(price) if price > 0.0 else None
            holding["market_value"] = float(shares * price) if price > 0.0 else None
            holding["market_value_status"] = "ok" if price > 0.0 else "missing_price"
            positions[str(symbol)] = holding
            seat["positions"] = positions
            seats[seat_id] = seat

    for seat_id, raw_seat in list(seats.items()):
        seat = _dict_or_empty(raw_seat)
        seat["positions"] = dict(
            sorted(_dict_or_empty(seat.get("positions")).items(), key=_seat_position_sort_key)
        )
        seats[seat_id] = seat
    return seats


def _aggregate_positions_from_seats(seats: Mapping[str, object]) -> JsonDict:
    """Aggregate total positions only from the canonical per-seat lots view."""
    totals: dict[str, JsonDict] = {}
    for raw_seat in seats.values():
        seat = _dict_or_empty(raw_seat)
        for symbol, raw_position in _dict_or_empty(seat.get("positions")).items():
            position = _dict_or_empty(raw_position)
            shares = float(_to_float(position.get("shares_total")))
            if shares <= 0.0:
                continue
            row = totals.setdefault(
                str(symbol),
                {
                    "shares": 0.0,
                    "cost_price": 0.0,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "seat_holdings": [],
                },
            )
            previous_shares = float(_to_float(row.get("shares")))
            new_shares = previous_shares + shares
            weighted_cost = previous_shares * float(_to_float(row.get("cost_price")))
            weighted_cost += shares * float(_to_float(position.get("avg_cost")))
            row["shares"] = float(new_shares)
            row["cost_price"] = float(weighted_cost / new_shares)
            row["sellable_shares"] = float(
                _to_float(row.get("sellable_shares")) + _to_float(position.get("sellable_shares"))
            )
            row["locked_shares_today"] = float(
                _to_float(row.get("locked_shares_today"))
                + _to_float(position.get("locked_shares_today"))
            )
            holdings = _list_or_empty(row.get("seat_holdings"))
            holdings.append(dict(position))
            row["seat_holdings"] = holdings
            if position.get("last_price") is not None:
                row["market_price"] = position.get("last_price")
                row["market_value"] = float(new_shares * _to_float(position.get("last_price")))
    return dict(sorted(totals.items()))


def _build_seat_holdings_from_events(
    *,
    events: Sequence[Mapping[str, object]],
    as_of_date: date,
    reset_day: date | None = None,
    allowed_seat_ids: Sequence[str] | None = None,
    aggregate_to_seat_id: str | None = None,
    initial_lots: SeatLotsBySymbol | None = None,
) -> tuple[SeatHoldingsBySymbol, list[str]]:
    seat_lots_by_symbol: SeatLotsBySymbol = {
        symbol: {seat: [dict(lot) for lot in lots] for seat, lots in seats.items()}
        for symbol, seats in (initial_lots or {}).items()
    }
    missing_fees_event_ids: list[str] = []
    for ev in _events_in_time_order(events or []):
        if not isinstance(ev, dict):
            continue
        try:
            dt = _event_datetime(ev)
        except ValueError as exc:
            raise ValueError("invalid_event_time") from exc
        if reset_day is not None and dt.date() < reset_day:
            continue
        if dt.date() > as_of_date:
            continue
        if str(ev.get("type") or "") != "fill":
            continue
        payload = _dict_or_empty(ev.get("payload"))
        if payload.get("fees_total") is None:
            missing_fees_event_ids.append(str(ev.get("event_id") or ""))
            continue
        sym = str(payload.get("symbol") or "")
        side = str(payload.get("side") or "").lower()
        qty = _to_float(payload.get("quantity"))
        px = _to_float(payload.get("price"))
        if not sym or side not in {"buy", "sell"} or qty <= 0.0 or px <= 0.0:
            continue
        owner_trader, seat_id = _resolve_fill_seat_fields(
            payload,
            allowed_seat_ids=allowed_seat_ids,
            aggregate_to_seat_id=aggregate_to_seat_id,
        )
        if side == "buy":
            _append_seat_buy_lot(
                seat_lots_by_symbol,
                symbol=str(sym),
                owner_trader=str(owner_trader),
                seat_id=str(seat_id),
                quantity=float(qty),
                price=float(px),
                buy_date=dt.date(),
            )
        else:
            _consume_seat_sell_lots(
                seat_lots_by_symbol,
                symbol=str(sym),
                seat_id=str(seat_id),
                quantity=float(qty),
                sell_date=dt.date(),
            )
    return _build_seat_holdings_from_lots(
        lots_by_symbol=seat_lots_by_symbol,
        as_of_date=as_of_date,
        allowed_seat_ids=allowed_seat_ids,
    ), list(missing_fees_event_ids)


def _apply_fill_to_seat_cash(
    seat_cash_by_id: dict[str, float],
    *,
    owner_trader: str,
    side: str,
    quantity: float,
    price: float,
    fees_total: float,
    allowed_seat_ids: Sequence[str] | None = None,
    aggregate_to_seat_id: str | None = None,
) -> None:
    seat_id = str(owner_trader).strip()
    valid_seats = set(allowed_seat_ids or _formal_seat_ids())
    aggregate = str(aggregate_to_seat_id or "").strip()
    if aggregate:
        if aggregate not in valid_seats:
            raise ValueError(f"formal_aggregate_seat_invalid:{aggregate}")
        # Legacy fills may still identify one of the historical formal seats.
        # Aggregate them at this accounting boundary so the unified account
        # receives exactly one cash mutation per fill.
        if seat_id in set(_formal_seat_ids()) and seat_id != aggregate:
            seat_id = aggregate
    if seat_id not in valid_seats:
        raise ValueError(f"formal_seat_identity_invalid:{seat_id or 'missing'}")
    current = float(seat_cash_by_id.get(seat_id, 0.0))
    gross = float(quantity) * float(price)
    if str(side).lower() == "buy":
        seat_cash_by_id[seat_id] = float(current - gross - float(fees_total))
    elif str(side).lower() == "sell":
        seat_cash_by_id[seat_id] = float(current + gross - float(fees_total))


def _try_parse_date(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s))
    except ValueError:
        return None


def _extract_snapshot_as_of_day(snapshot: Mapping[str, object] | None) -> date | None:
    if not isinstance(snapshot, Mapping):
        return None
    return _try_parse_date(str(snapshot.get("as_of_date") or ""))


def _formal_seat_ids() -> list[str]:
    return [str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES if str(item)]


class AccountSnapshotService:
    def __init__(
        self,
        *,
        ledger: AccountLedger | None = None,
        ledger_paths: AccountLedgerPaths | None = None,
        snapshot_paths: AccountSnapshotPaths | None = None,
        timezone: str | None = None,
        seat_ids: Sequence[str] | None = None,
        aggregate_to_seat_id: str | None = None,
    ) -> None:
        self.ledger = ledger or AccountLedger(paths=ledger_paths)
        self.paths = snapshot_paths or AccountSnapshotPaths.default()
        configured_seats = [str(value).strip() for value in (seat_ids or _formal_seat_ids()) if str(value).strip()]
        if not configured_seats:
            raise ValueError("account_snapshot_seat_ids_missing")
        self.seat_ids = tuple(dict.fromkeys(configured_seats))
        aggregate = str(aggregate_to_seat_id or "").strip()
        if aggregate and aggregate not in self.seat_ids:
            raise ValueError("account_snapshot_aggregate_seat_invalid")
        self.aggregate_to_seat_id = aggregate or None
        if timezone:
            self.timezone = str(timezone)
        else:
            from config.unified_config_v2 import get_system_config

            self.timezone = str(get_system_config().timezone)

    def _seat_ids(self) -> list[str]:
        return list(self.seat_ids)

    def _event_seat_ids(self) -> list[str]:
        return list(dict.fromkeys([*_formal_seat_ids(), *self._seat_ids()]))

    def _resolve_epoch_reset_day(self) -> date | None:
        raw = _load_account_epoch(self.paths.base_dir)
        if not isinstance(raw, dict):
            return None
        reset_at = str(raw.get("reset_at") or "").strip()
        if not reset_at:
            return None
        reset_day = _try_parse_date(reset_at[:10])
        return reset_day

    def _load_snapshot_seed(
        self, *, as_of_day: date,
    ) -> tuple[dict[str, float], SeatLotsBySymbol] | None:
        """Read initial facts frozen in a research epoch, never a mutable last snapshot."""
        epoch = _load_account_epoch(self.paths.base_dir) or {}
        if epoch.get("seed_mode") != "snapshot_v1":
            if "initial_state" in epoch:
                raise ValueError("account_snapshot_seed_mode_missing")
            return None
        if epoch.get("research_only") is not True or str(epoch.get("lane_id")) != "A":
            raise ValueError("account_snapshot_seed_formal_forbidden")
        if self.paths.base_dir.resolve() == AccountSnapshotPaths.default().base_dir.resolve():
            raise ValueError("account_snapshot_seed_formal_forbidden")
        seed = _dict_or_empty(epoch.get("initial_state"))
        digest = hashlib.sha256(
            json.dumps(seed, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if not seed or digest != str(epoch.get("initial_state_digest") or ""):
            raise ValueError("account_snapshot_seed_digest_mismatch")
        seed_day = _try_parse_date(str(seed.get("as_of_date") or ""))
        if (
            seed_day is None or seed_day > as_of_day
            or seed_day.isoformat() != str(epoch.get("seed_as_of_date") or "")
            or seed_day.isoformat() != str(epoch.get("reset_at") or "")[:10]
        ):
            raise ValueError("account_snapshot_seed_date_invalid")
        source = _dict_or_empty(epoch.get("initial_state_source"))
        if (
            not str(source.get("snapshot_path") or "")
            or not str(source.get("snapshot_sha256") or "")
            or not str(source.get("events_sha256") or "")
            or str(source.get("epoch_id") or "") != str(epoch.get("seed_source_epoch_id") or "")
            or not str(epoch.get("seed_source_epoch_id") or "")
        ):
            raise ValueError("account_snapshot_seed_source_invalid")

        def number(value: object) -> float:
            if isinstance(value, bool) or not isinstance(value, (float, int)):
                raise ValueError("account_snapshot_seed_number_invalid")
            result = float(value)
            if not math.isfinite(result) or result < 0.0:
                raise ValueError("account_snapshot_seed_number_invalid")
            return result

        cash: dict[str, float] = {}
        lots: SeatLotsBySymbol = {}
        seats = _dict_or_empty(seed.get("seats"))
        if set(seats) != set(_formal_seat_ids()):
            raise ValueError("account_snapshot_seed_seats_invalid")
        for seat_id, raw_seat in seats.items():
            seat = _dict_or_empty(raw_seat)
            target_seat = self.aggregate_to_seat_id or seat_id
            if target_seat not in self._seat_ids():
                raise ValueError("account_snapshot_seed_seat_invalid")
            cash[target_seat] = cash.get(target_seat, 0.0) + number(seat.get("cash"))
            for symbol, raw_position in _dict_or_empty(seat.get("positions")).items():
                position = _dict_or_empty(raw_position)
                raw_lots = _list_or_empty(position.get("purchase_lots"))
                if not raw_lots:
                    raise ValueError("account_snapshot_seed_lots_missing")
                total, locked, cost = 0.0, 0.0, 0.0
                for raw_lot in raw_lots:
                    lot = _dict_or_empty(raw_lot)
                    day = _try_parse_date(str(lot.get("buy_date") or ""))
                    quantity, price = number(lot.get("quantity")), number(lot.get("cost_price"))
                    if (
                        day is None or day > seed_day or quantity <= 0 or price <= 0
                        or str(lot.get("seat_id")) != seat_id
                        or str(lot.get("owner_trader")) != seat_id
                    ):
                        raise ValueError("account_snapshot_seed_lot_invalid")
                    _append_seat_buy_lot(
                        lots, symbol=symbol, owner_trader=target_seat, seat_id=target_seat,
                        quantity=quantity, price=price, buy_date=day,
                    )
                    total += quantity
                    locked += quantity if day == seed_day else 0.0
                    cost += quantity * price
                if (
                    abs(total - number(position.get("shares_total"))) > 1e-6
                    or abs(locked - number(position.get("locked_shares_today"))) > 1e-6
                    or abs(total - locked - number(position.get("sellable_shares"))) > 1e-6
                    or abs(cost / total - number(position.get("avg_cost"))) > 1e-6
                ):
                    raise ValueError("account_snapshot_seed_lot_totals_mismatch")
        if abs(sum(cash.values()) - number(seed.get("cash"))) > 1e-6:
            raise ValueError("account_snapshot_seed_cash_mismatch")
        if abs(number(seed.get("current_portfolio_value")) - number(epoch.get("initial_capital"))) > 1e-6:
            raise ValueError("account_snapshot_seed_capital_mismatch")
        return cash, lots

    def _ssot_source(self, path: Path) -> str:
        """Identify the ledger or account root actually owned by this service."""
        try:
            display_path = path.resolve().relative_to(Path.cwd().resolve()).as_posix()
        except (OSError, ValueError):
            display_path = path.as_posix()
        return f"ssot({display_path})"

    def _resolve_epoch_seed_for_events(self, *, as_of_day: date) -> tuple[float, date | None, JsonDict]:
        raw = _load_account_epoch(self.paths.base_dir)
        if not isinstance(raw, dict):
            return 0.0, None, {}
        reset_at = str(raw.get("reset_at") or "").strip()
        reset_day = _try_parse_date(reset_at[:10]) if reset_at else None
        if reset_day is None or as_of_day < reset_day:
            return 0.0, reset_day, {}
        initial_capital = _to_float(raw.get("initial_capital"), 0.0)
        if initial_capital <= 0.0:
            return 0.0, reset_day, {}
        evidence: JsonDict = {
            "source": self._ssot_source(self.paths.base_dir / "account_epoch.json"),
            "epoch_id": str(raw.get("epoch_id") or ""),
            "reset_at": reset_day.isoformat(),
            "initial_capital": float(initial_capital),
        }
        # A rolling research account may contain an immutable prefix copied
        # from the formal ledger. Keep that source epoch explicit so
        # provenance is preserved without rewriting copied events.
        if bool(raw.get("research_only")):
            evidence["research_only"] = True
            evidence["lane_id"] = str(raw.get("lane_id") or "")
            evidence["seed_state_digest"] = str(raw.get("seed_state_digest") or "")
            evidence["seed_source_epoch_id"] = str(
                raw.get("seed_source_epoch_id") or ""
            )
            evidence["seed_as_of_date"] = str(raw.get("seed_as_of_date") or "")
        return float(initial_capital), reset_day, evidence

    def _resolve_daily_risk_baselines(
        self,
        *,
        as_of_day: date,
        current_value: float,
        reset_day: date | None,
        epoch_id: str,
        initial_capital: float,
    ) -> tuple[float | None, float]:
        """Resolve daily risk baselines from trusted prior daily closes only.

        Historical snapshots are never used to restore cash, positions, or seats.
        They are read here only for same-epoch daily risk baselines.
        """
        prior_closes: list[tuple[date, float]] = []
        if epoch_id:
            for path in self.paths.snapshot_history_dir.glob("*_account_snapshot.json"):
                raw = _json_load(path)
                if not isinstance(raw, dict):
                    continue
                snapshot_day = _extract_snapshot_as_of_day(raw)
                if snapshot_day is None or snapshot_day >= as_of_day:
                    continue
                if str(raw.get("status") or "").strip().lower() != "ok":
                    continue
                if str(raw.get("epoch_id") or "").strip() != str(epoch_id):
                    continue
                value = _to_float(raw.get("current_portfolio_value"), math.nan)
                if math.isfinite(value) and value > 0.0:
                    prior_closes.append((snapshot_day, float(value)))

        prior_closes.sort(key=lambda item: item[0])
        day_start = prior_closes[-1][1] if prior_closes else None
        if day_start is None and reset_day is not None and as_of_day == reset_day:
            if math.isfinite(initial_capital) and initial_capital > 0.0:
                day_start = float(initial_capital)

        peak = max([float(current_value), *(value for _, value in prior_closes)])
        return day_start, float(peak)

    def _missing_formal_seat_cash_ids(self, *, snapshot: Mapping[str, object] | None) -> list[str]:
        raw = _dict_or_empty(snapshot.get("seat_cash_by_id")) if isinstance(snapshot, Mapping) else {}
        return [
            str(seat_id)
            for seat_id in self._seat_ids()
            if str(seat_id) and str(seat_id) not in raw
        ]

    def _formal_seat_cash_required(self, *, snapshot: Mapping[str, object] | None) -> bool:
        if not isinstance(snapshot, Mapping):
            return False
        snapshot_day = _extract_snapshot_as_of_day(snapshot)
        reset_day = self._resolve_epoch_reset_day()
        if snapshot_day is None or reset_day is None or snapshot_day < reset_day:
            return False
        return float(_to_float(snapshot.get("current_portfolio_value"), 0.0)) > 0.0

    def _fail_closed_when_formal_seat_cash_missing(
        self,
        *,
        snapshot: JsonDict | None,
    ) -> JsonDict | None:
        if not isinstance(snapshot, dict):
            return snapshot
        if str(snapshot.get("status") or "").strip().lower() != "ok":
            return snapshot
        if not self._formal_seat_cash_required(snapshot=snapshot):
            return snapshot

        missing_ids = self._missing_formal_seat_cash_ids(snapshot=snapshot)
        if not missing_ids:
            return snapshot

        failed = dict(snapshot)
        failed["status"] = "no_data"
        reasons = [
            str(item)
            for item in _list_or_empty(failed.get("reasons"))
            if str(item)
        ]
        reason_text = "formal_seat_cash_missing:" + ",".join(missing_ids)
        if reason_text not in reasons:
            reasons.append(reason_text)
        failed["reasons"] = reasons
        evidence = _dict_or_empty(failed.get("evidence"))
        evidence["formal_seat_cash_missing"] = {
            "source": "account_snapshot_rebuild_guard",
            "required_after_epoch_reset": True,
            "missing_formal_seat_ids": list(missing_ids),
        }
        failed["evidence"] = evidence
        return failed

    def _fail_closed_when_formal_seat_cash_negative(
        self,
        *,
        snapshot: JsonDict | None,
    ) -> JsonDict | None:
        if not isinstance(snapshot, dict):
            return snapshot
        if str(snapshot.get("status") or "").strip().lower() != "ok":
            return snapshot
        if not self._formal_seat_cash_required(snapshot=snapshot):
            return snapshot

        seat_cash_by_id_raw = snapshot.get("seat_cash_by_id")
        if not isinstance(seat_cash_by_id_raw, dict) or not seat_cash_by_id_raw:
            return snapshot

        formal_seat_ids = self._seat_ids()
        if not formal_seat_ids:
            return snapshot

        seat_cash_by_id = {
            str(seat_id): float(_to_float(seat_cash_by_id_raw.get(str(seat_id)), 0.0))
            for seat_id in formal_seat_ids
        }
        negative_map = {
            seat_id: float(cash_v)
            for seat_id, cash_v in seat_cash_by_id.items()
            if float(cash_v) < 0.0
        }
        if not negative_map:
            return snapshot

        failed = dict(snapshot)
        failed["status"] = "no_data"
        reasons = [str(item) for item in _list_or_empty(failed.get("reasons")) if str(item)]
        reasons.append("formal_seat_cash_negative:" + ",".join(sorted(negative_map)))
        failed["reasons"] = reasons
        return failed

    def publish_latest_snapshot(self, *, snapshot: Mapping[str, object]) -> None:
        """Publish an already validated snapshot without moving the latest date backward."""
        current_last = _json_load(self.paths.snapshot_last_path)
        if current_last == snapshot:
            return
        candidate_day = _extract_snapshot_as_of_day(snapshot)
        current_day = _extract_snapshot_as_of_day(current_last if isinstance(current_last, dict) else None)
        if candidate_day is not None and current_day is not None and candidate_day < current_day:
            return
        _write_json_atomic(self.paths.snapshot_last_path, snapshot)

    def validate_snapshot_provenance(
        self,
        *,
        snapshot: Mapping[str, object],
        as_of_date: str,
        require_provenance: bool = False,
    ) -> str | None:
        """Validate a persisted snapshot against this reducer's ledger prefix.

        This is intentionally a read-only guard for health checks and formal
        execution. Event filtering, ordering, and hashing stay owned here so
        callers cannot create incompatible freshness rules.
        """
        target_day = _try_parse_date(str(as_of_date))
        if target_day is None or _extract_snapshot_as_of_day(snapshot) != target_day:
            return "account_snapshot_as_of_date_mismatch"
        keys = ("epoch_id", "source_event_count", "source_events_sha256")
        if not any(key in snapshot for key in keys):
            return "account_snapshot_provenance_missing" if require_provenance else None
        _initial_capital, reset_day, epoch_evidence = self._resolve_epoch_seed_for_events(
            as_of_day=target_day
        )
        expected_epoch_id = str(epoch_evidence.get("epoch_id") or "")
        try:
            snapshot_seed = self._load_snapshot_seed(as_of_day=target_day)
        except ValueError as exc:
            return str(exc)
        if require_provenance and (
            not expected_epoch_id
            or reset_day is None
            or _to_float(epoch_evidence.get("initial_capital"), 0.0) <= 0.0
        ):
            return "account_epoch_missing_or_invalid"
        if expected_epoch_id and str(snapshot.get("epoch_id") or "") != expected_epoch_id:
            return "account_snapshot_epoch_mismatch"
        active_events: list[Mapping[str, object]] = []
        for event in _events_in_time_order(self.ledger.load_events()):
            try:
                event_day = _event_datetime(event, timezone=self.timezone).date()
            except ValueError:
                return "account_snapshot_ledger_event_time_invalid"
            if reset_day is not None and event_day < reset_day:
                continue
            if event_day <= target_day:
                active_events.append(event)
        raw_count = snapshot.get("source_event_count")
        if not isinstance(raw_count, (str, int, float)):
            return "account_snapshot_source_event_count_invalid"
        try:
            actual_count = int(raw_count)
        except (TypeError, ValueError, OverflowError):
            return "account_snapshot_source_event_count_invalid"
        if actual_count != len(active_events):
            return "account_snapshot_source_event_count_mismatch"
        if (
            not active_events and snapshot_seed is None
            and epoch_evidence.get("research_only") is True
            and bool(_dict_or_empty(snapshot.get("positions")))
        ):
            return "account_snapshot_initial_state_missing"
        if str(snapshot.get("source_events_sha256") or "") != _events_sha256(active_events):
            return "account_snapshot_source_events_sha256_mismatch"
        return None

    def ensure_history_snapshot_current(self, *, as_of_date: str) -> JsonDict:
        """Return a provenance-verified historical read model for formal use.

        A snapshot is derived data. If an older or interrupted materialization
        is found, rebuild only that date from the append-only ledger and verify
        it again before a formal execution consumes it.
        """
        history_path = self.paths.snapshot_history_path(as_of_date=str(as_of_date))
        existing = _json_load(history_path)
        if isinstance(existing, dict):
            failure = self.validate_snapshot_provenance(
                snapshot=existing,
                as_of_date=str(as_of_date),
                require_provenance=True,
            )
            if failure is None:
                return existing
        if self.try_build_account_config(as_of_date=str(as_of_date)) is None:
            raise RuntimeError(f"account_snapshot_history_materialization_failed:{as_of_date}")
        rebuilt = _json_load(history_path)
        if not isinstance(rebuilt, dict):
            raise RuntimeError(f"account_snapshot_history_missing_after_materialization:{as_of_date}")
        failure = self.validate_snapshot_provenance(
            snapshot=rebuilt,
            as_of_date=str(as_of_date),
            require_provenance=True,
        )
        if failure:
            raise RuntimeError(f"account_snapshot_history_provenance_invalid:{failure}:{as_of_date}")
        return rebuilt

    def try_build_account_config(
        self, *, as_of_date: str, valuation_prices_by_symbol: Mapping[str, float] | None = None,
    ) -> JsonDict | None:
        """Build and persist snapshot; return account_config if status ok."""
        target_day = _try_parse_date(str(as_of_date))
        reset_day = self._resolve_epoch_reset_day()
        if target_day is not None and reset_day is not None and target_day < reset_day:
            return None

        snap = self._try_build_snapshot(as_of_date=str(as_of_date), valuation_prices_by_symbol=valuation_prices_by_symbol)
        if not isinstance(snap, dict):
            return None
        checked_snap = self._fail_closed_when_formal_seat_cash_negative(snapshot=snap)
        if not isinstance(checked_snap, dict):
            return None
        snap = checked_snap
        failed_closed_snap = self._fail_closed_when_formal_seat_cash_missing(snapshot=snap)
        if not isinstance(failed_closed_snap, dict):
            return None
        snap = failed_closed_snap

        if str(snap.get("status") or "").lower() != "ok":
            return None

        _write_json_atomic(self.paths.snapshot_history_path(as_of_date=str(as_of_date)), snap)
        self.publish_latest_snapshot(snapshot=snap)

        return self.build_account_config_from_snapshot(snapshot=snap, as_of_date=str(as_of_date))

    def build_account_config_from_snapshot(
        self, *, snapshot: Mapping[str, object], as_of_date: str,
    ) -> JsonDict:
        """Project an already validated snapshot without reading prices or writing files."""
        snap = dict(snapshot)
        cash = _to_float(snap.get("cash"), 0.0)
        total_value = _to_float(snap.get("current_portfolio_value"), 0.0)
        positions = _dict_or_empty(snap.get("positions"))
        seats = _dict_or_empty(snap.get("seats"))

        account_config: JsonDict = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "source": self._ssot_source(self.paths.base_dir),
            "positions_schema_version": "account_positions_v1",
            "total_value": float(total_value),
            "cash": float(cash),
            "available_cash": float(cash),
            "positions": dict(positions),
            "seats": dict(seats),
            "account_snapshot": {
                "schema_version": snap.get("schema_version"),
                "path": self.paths.snapshot_history_path(as_of_date=str(as_of_date)).as_posix(),
                "epoch_id": snap.get("epoch_id"),
                "source_event_count": snap.get("source_event_count"),
                "source_events_sha256": snap.get("source_events_sha256"),
                "seat_position_ordering_semantics": snap.get("seat_position_ordering_semantics"),
                "account_valuation_semantics": snap.get("account_valuation_semantics"),
            },
            "risk_inputs": {
                "current_portfolio_value": _to_float(snap.get("current_portfolio_value"), 0.0),
                "peak_portfolio_value": _to_float(snap.get("peak_portfolio_value"), 0.0),
                **(
                    {"day_start_portfolio_value": float(day_start)}
                    if (day_start := _to_optional_positive_float(snap.get("day_start_portfolio_value")))
                    is not None
                    else {}
                ),
                **(
                    {"intraday_peak_portfolio_value": float(intraday_peak)}
                    if (
                        intraday_peak := _to_optional_positive_float(
                            snap.get("intraday_peak_portfolio_value")
                        )
                    )
                    is not None
                    else {}
                ),
            },
        }
        return account_config

    def _try_build_snapshot(
        self, *, as_of_date: str, valuation_prices_by_symbol: Mapping[str, float] | None = None,
    ) -> JsonDict:
        reasons: list[str] = []
        evidence: JsonDict = {
            "source": self._ssot_source(self.paths.base_dir / "account_events.jsonl"),
        }
        out: JsonDict = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "status": "no_data",
            "reasons": reasons,
            "cash": 0.0,
            "positions": {},
            "current_portfolio_value": 0.0,
            "evidence": evidence,
        }

        d = _try_parse_date(str(as_of_date))
        if d is None:
            out["status"] = "error"
            reasons.append("invalid_as_of_date")
            return out

        events = self.ledger.load_events()

        initial_capital, reset_day, epoch_seed_evidence = self._resolve_epoch_seed_for_events(as_of_day=d)
        if tuple(self._seat_ids()) == tuple(_formal_seat_ids()):
            seat_cash_by_id, seat_seed_evidence = _build_reset_formal_seat_cash_seed(
                total_value=float(initial_capital)
            )
        else:
            seat_count = len(self._seat_ids())
            per_seat_cash = float(initial_capital) / float(seat_count) if seat_count else 0.0
            seat_cash_by_id = {seat_id: float(per_seat_cash) for seat_id in self._seat_ids()}
            seat_seed_evidence = {
                "source": "account_epoch_reset_initial_capital",
                "trader_types": list(self._seat_ids()),
                "mode": "explicit_account_sleeve_v1",
                "per_seat_cash": float(per_seat_cash),
                "allocated_cash": float(per_seat_cash * seat_count),
                "unassigned_cash": float(max(0.0, float(initial_capital) - per_seat_cash * seat_count)),
            }
        missing_fees: list[str] = []
        initial_lots: SeatLotsBySymbol = {}
        try:
            snapshot_seed = self._load_snapshot_seed(as_of_day=d)
        except ValueError as exc:
            out["status"] = "error"
            reasons.append(str(exc))
            return out
        if snapshot_seed is not None:
            seat_cash_by_id, initial_lots = snapshot_seed
            seat_seed_evidence["source"] = "research_epoch_snapshot_seed_v1"
        processed_event_count = 0
        active_events: list[Mapping[str, object]] = []

        for ev in _events_in_time_order(events):
            try:
                dt = _event_datetime(ev, timezone=self.timezone)
            except ValueError:
                out["status"] = "error"
                reasons.append("invalid_event_time")
                return out
            if reset_day is not None and dt.date() < reset_day:
                continue
            if dt.date() > d:
                continue
            if snapshot_seed is not None and reset_day is not None and dt.date() <= reset_day:
                out["status"] = "error"
                reasons.append("account_snapshot_seed_event_before_cutover")
                return out
            active_events.append(ev)

            typ = str(ev.get("type") or "")
            payload = _dict_or_empty(ev.get("payload"))
            event_epoch = str(payload.get("source_epoch_id") or "")
            seed_source_epoch = str(epoch_seed_evidence.get("seed_source_epoch_id") or "")
            seed_as_of_date = _try_parse_date(
                str(epoch_seed_evidence.get("seed_as_of_date") or "")[:10]
            )
            allowed_seed_epoch = (
                bool(epoch_seed_evidence.get("research_only"))
                and bool(seed_source_epoch)
                and event_epoch == seed_source_epoch
                and seed_as_of_date is not None
                and dt.date() <= seed_as_of_date
            )
            if (
                typ in {"fill", "execution_receipt"}
                and str(payload.get("source_scope") or "") == "official_team_plan"
                and event_epoch != str(epoch_seed_evidence.get("epoch_id") or "")
                and not allowed_seed_epoch
            ):
                out["status"] = "error"
                reasons.append("official_event_epoch_mismatch")
                evidence["invalid_event_id"] = str(ev.get("event_id") or "")
                return out
            if typ == "deposit":
                processed_event_count += 1
                amount = _to_float(payload.get("amount"), 0.0)
                formal_seats = self._seat_ids()
                per_seat = amount / len(formal_seats) if formal_seats else 0.0
                for seat_id in formal_seats:
                    seat_cash_by_id[seat_id] = float(seat_cash_by_id.get(seat_id, 0.0) + per_seat)
            elif typ == "withdraw":
                processed_event_count += 1
                amount = _to_float(payload.get("amount"), 0.0)
                formal_seats = self._seat_ids()
                available = sum(max(0.0, seat_cash_by_id.get(seat_id, 0.0)) for seat_id in formal_seats)
                if amount > available + 1e-6:
                    out["status"] = "no_data"
                    reasons.append("withdraw_exceeds_formal_seat_cash")
                    return out
                remaining = amount
                for index, seat_id in enumerate(formal_seats):
                    current = max(0.0, seat_cash_by_id.get(seat_id, 0.0))
                    deduction = remaining if index == len(formal_seats) - 1 else amount * current / available
                    deduction = min(current, deduction)
                    seat_cash_by_id[seat_id] = float(current - deduction)
                    remaining -= deduction
            elif typ == "execution_receipt":
                processed_event_count += 1
            elif typ == "fill":
                processed_event_count += 1
                sym = str(payload.get("symbol") or "")
                side = str(payload.get("side") or "").lower()
                qty = _to_float(payload.get("quantity"), 0.0)
                px = _to_float(payload.get("price"), 0.0)
                fees = payload.get("fees_total")
                if fees is None:
                    missing_fees.append(str(ev.get("event_id") or ""))
                    continue
                fee_v = _to_float(fees, 0.0)
                owner_trader, _seat_id = _resolve_fill_seat_fields(
                    payload if isinstance(payload, dict) else {},
                    allowed_seat_ids=self._event_seat_ids(),
                    aggregate_to_seat_id=self.aggregate_to_seat_id,
                )
                _apply_fill_to_seat_cash(
                    seat_cash_by_id,
                    owner_trader=str(owner_trader),
                    side=str(side),
                    quantity=float(qty),
                    price=float(px),
                    fees_total=float(fee_v),
                    allowed_seat_ids=self._event_seat_ids(),
                    aggregate_to_seat_id=self.aggregate_to_seat_id,
                )


        if missing_fees:
            out["status"] = "no_data"
            reasons.append("missing_fees_total")
            evidence["missing_fees_event_ids"] = missing_fees[:50]
            return out

        if processed_event_count <= 0 and initial_capital <= 0.0:
            out["status"] = "no_data"
            reasons.append("account_epoch_missing_or_invalid")
            return out

        # The named-seat lots are the canonical account state. Total cash and
        # positions are aggregated from seats instead of being calculated by a
        # second portfolio representation.
        try:
            seat_holdings_by_symbol, _ = _build_seat_holdings_from_events(
                events=events,
                as_of_date=d,
                reset_day=reset_day,
                allowed_seat_ids=self._event_seat_ids(),
                aggregate_to_seat_id=self.aggregate_to_seat_id,
                initial_lots=initial_lots,
            )
        except ValueError as exc:
            out["status"] = "no_data"
            reasons.append(str(exc))
            return out
        seats = _build_unified_seats(
            seat_cash_by_id=seat_cash_by_id,
            holdings_by_symbol=seat_holdings_by_symbol,
            allowed_seat_ids=self._seat_ids(),
        )
        positions = _aggregate_positions_from_seats(seats)
        holding_symbols = list(positions)
        cash_from_seats = sum(
            _to_float(_dict_or_empty(raw_seat).get("cash")) for raw_seat in seats.values()
        )

        # Cash, quantities, and named-seat ownership are fully replayable from
        # the ledger even when the optional market-data valuation step fails.
        # Preserve those facts in no_data diagnostics for read-only integrity
        # checks; current/peak valuation remains unavailable until prices load.
        out["cash"] = float(cash_from_seats)
        out["positions"] = dict(positions)
        out["seats"] = dict(seats)
        out["schema_version"] = ACCOUNT_SNAPSHOT_SCHEMA_VERSION
        out["epoch_id"] = str(epoch_seed_evidence.get("epoch_id") or "")
        out["source_event_count"] = len(active_events)
        out["source_events_sha256"] = _events_sha256(active_events)
        out["seat_position_ordering_semantics"] = SEAT_POSITION_ORDERING_SEMANTICS
        out["account_valuation_semantics"] = ACCOUNT_VALUATION_SEMANTICS
        if epoch_seed_evidence:
            evidence["account_epoch_initial_capital_seed"] = dict(epoch_seed_evidence)
        if seat_cash_by_id:
            out["seat_cash_by_id"] = dict(seat_cash_by_id)
            out["seat_deployable_cash_by_id"] = {
                str(seat_id): float(max(0.0, cash_v))
                for seat_id, cash_v in seat_cash_by_id.items()
                if str(seat_id) in self._seat_ids()
            }
            evidence["formal_seat_cash_from_events"] = {
                "source": self._ssot_source(self.paths.base_dir / "account_events.jsonl"),
                "mode": "event_ledger_named_seat_cash_v1",
                "seed": dict(seat_seed_evidence),
            }

        # Fast path: cash-only portfolio does not require market data.
        # This keeps the UI/manual-ledger workflow usable even when local OHLCV
        # data is not available yet.
        if not holding_symbols:
            current_value = float(cash_from_seats)

            day_start, peak = self._resolve_daily_risk_baselines(
                as_of_day=d,
                current_value=current_value,
                reset_day=reset_day,
                epoch_id=str(epoch_seed_evidence.get("epoch_id") or ""),
                initial_capital=float(initial_capital),
            )

            out["status"] = "ok"
            out["current_portfolio_value"] = float(current_value)
            if day_start is not None:
                out["day_start_portfolio_value"] = float(day_start)
            out["peak_portfolio_value"] = float(peak)
            evidence["prices_used"] = {}
            evidence["holding_symbols"] = []
            return out

        # Price snapshot for valuation (local SSOT only).
        prices: dict[str, float] = {}
        missing_price: list[str] = []
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

            # Account valuation is a historical SSOT read.  The default
            # manager may fall back to remote providers when local bars are
            # missing; that would make a snapshot depend on network state and
            # violate the local-only PIT contract.
            dm = get_local_unified_data_manager() if valuation_prices_by_symbol is None else None
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            dm = None
            out["status"] = "no_data"
            reasons.append(f"data_manager_missing:{exc}")
            return out

        def try_last_close(symbol: str) -> float | None:
            if valuation_prices_by_symbol is not None:
                value = valuation_prices_by_symbol.get(symbol)
                if isinstance(value, bool):
                    return None
                return _to_optional_positive_float(value)
            if dm is None:
                return None
            start = (d - timedelta(days=30)).isoformat()
            try:
                # Local UnifiedDataManager includes end_date. Advancing it
                # admits a future close when rebuilding historical snapshots.
                df = dm.get_stock_data(
                    symbol,
                    start_date=start,
                    end_date=d.isoformat(),
                    with_indicators=False,
                )
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                return None
            if df is None or getattr(df, "empty", True):
                return None
            try:
                if "close" in df.columns:
                    v = df["close"].iloc[-1]
                    p = float(v)
                    return p if p > 0 else None
            except (TypeError, ValueError):
                return None
            return None

        for sym in holding_symbols:
            p = try_last_close(str(sym))
            if p is None:
                missing_price.append(str(sym))
            else:
                prices[str(sym)] = float(p)

        if missing_price:
            out["status"] = "no_data"
            reasons.append("missing_local_prices")
            evidence["missing_price_symbols"] = missing_price[:50]
            out["cash"] = float(cash_from_seats)
            out["positions"] = dict(positions)
            return out

        seats = _build_unified_seats(
            seat_cash_by_id=seat_cash_by_id,
            holdings_by_symbol=seat_holdings_by_symbol,
            prices=prices,
        )
        positions = _aggregate_positions_from_seats(seats)
        cash = sum(_to_float(_dict_or_empty(raw_seat).get("cash")) for raw_seat in seats.values())
        holdings_value = 0.0
        for sym, row in positions.items():
            sh = _to_float(_dict_or_empty(row).get("shares"), 0.0)
            px = float(prices.get(sym) or 0.0)
            if sh > 0 and px > 0:
                holdings_value += sh * px

        current_value = cash + float(holdings_value)

        day_start, peak = self._resolve_daily_risk_baselines(
            as_of_day=d,
            current_value=current_value,
            reset_day=reset_day,
            epoch_id=str(epoch_seed_evidence.get("epoch_id") or ""),
            initial_capital=float(initial_capital),
        )

        out["status"] = "ok"
        out["cash"] = float(cash)
        out["positions"] = dict(positions)
        out["seats"] = dict(seats)
        out["current_portfolio_value"] = float(current_value)
        if day_start is not None:
            out["day_start_portfolio_value"] = float(day_start)
        out["peak_portfolio_value"] = float(peak)
        evidence["prices_used"] = dict(prices)
        evidence["holding_symbols"] = list(holding_symbols)
        if epoch_seed_evidence:
            evidence["account_epoch_initial_capital_seed"] = dict(epoch_seed_evidence)
        if seat_cash_by_id:
            out["seat_cash_by_id"] = dict(seat_cash_by_id)
            out["seat_deployable_cash_by_id"] = {
                str(seat_id): float(max(0.0, cash_v))
                for seat_id, cash_v in seat_cash_by_id.items()
                if str(seat_id) in self._seat_ids()
            }
            evidence["formal_seat_cash_from_events"] = {
                "source": self._ssot_source(self.paths.base_dir / "account_events.jsonl"),
                "mode": "event_ledger_named_seat_cash_v1",
                "seed": dict(seat_seed_evidence),
            }
        return out


def configure_account_snapshot_service(provider: Callable[[], AccountSnapshotService]) -> None:
    """由组合根配置默认账户 SSOT 的唯一 snapshot provider。"""
    global _configured_account_snapshot_service_provider
    with _ACCOUNT_SNAPSHOT_SERVICE_LOCK:
        _configured_account_snapshot_service_provider = provider


def clear_configured_account_snapshot_service_for_tests() -> None:
    """仅供测试隔离默认账户 snapshot facade。"""
    global _configured_account_snapshot_service_provider
    with _ACCOUNT_SNAPSHOT_SERVICE_LOCK:
        _configured_account_snapshot_service_provider = None


def get_account_snapshot_service() -> AccountSnapshotService:
    """返回组合根配置的默认账户 snapshot，不构造或缓存实例。"""
    with _ACCOUNT_SNAPSHOT_SERVICE_LOCK:
        provider = _configured_account_snapshot_service_provider
    if provider is None:
        raise RuntimeError("AccountSnapshotService 尚未由组合根配置")
    return provider()


__all__ = [
    "AccountSnapshotService",
    "AccountSnapshotPaths",
    "configure_account_snapshot_service",
    "clear_configured_account_snapshot_service_for_tests",
    "get_account_snapshot_service",
]
