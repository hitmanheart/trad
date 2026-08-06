"""
文件路径：zservices/accounting/account_snapshot_service.py
文件名：account_snapshot_service.py
主要功能/职责：从成交回执/出入金账本（SSOT）派生账户快照（SSOT），并输出 account_config 供计划链路消费。

设计约束：
- SSOT：runtime_data/accounting/*
- UI 只负责录入“初始资金/出入金/成交回执”，禁止手填仓位/可用现金/总资产。
- fail-fast：关键字段缺失（如 fees/价格）时，快照应显式 status=no_data/error。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import RLock
from typing import SupportsFloat, SupportsIndex

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

from .account_ledger import AccountLedger, AccountLedgerPaths
from .seat_ledger_service import LEGACY_UNASSIGNED_SEAT, SeatLedgerPaths, SeatLedgerService

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
SeatLotsBySymbol = dict[str, dict[str, JsonRows]]
SeatHoldingsBySymbol = dict[str, JsonRows]
ACCOUNT_EVENT_ORDERING_SEMANTICS = "event_time_stable_ledger_order_v1"

_ACCOUNT_SNAPSHOT_SERVICE_LOCK = RLock()
_configured_account_snapshot_service_provider: Callable[[], AccountSnapshotService] | None = None


def _event_sort_key(event: Mapping[str, object]) -> datetime:
    event_time_text = str(event.get("event_time") or "")
    try:
        event_time = datetime.fromisoformat(event_time_text.replace("Z", "+00:00"))
    except ValueError:
        event_time = datetime.max
    return event_time


def _events_in_time_order(events: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    # Python's sort is stable: the append-only ledger line order is the canonical
    # tie-breaker for fills sharing one exchange timestamp.
    return sorted(list(events or []), key=_event_sort_key)


def _has_terminal_snapshot_reason(snapshot: Mapping[str, object] | None) -> bool:
    if not isinstance(snapshot, Mapping):
        return False
    reasons = {str(item) for item in _list_or_empty(snapshot.get("reasons")) if str(item)}
    return bool(reasons & {"oversell_fill"})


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


def _is_empty_positions_payload(payload: object) -> bool:
    positions = payload if isinstance(payload, dict) else {}
    if not isinstance(positions, dict):
        return True
    for row in positions.values():
        if isinstance(row, dict):
            qty = max(_to_float(row.get("shares"), 0.0), _to_float(row.get("shares_total"), 0.0))
        else:
            qty = _to_float(row, 0.0)
        if qty > 0.0:
            return False
    return True


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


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


def _to_int(v: object, default: int = 0) -> int:
    try:
        if v is None or v == "":
            return int(default)
        if not isinstance(v, (str, bytes, bytearray, SupportsIndex)):
            return int(default)
        return int(v)
    except (TypeError, ValueError):
        return int(default)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _get_trading_plan_seed_value(path: str, default: object) -> object:
    try:
        from config.unified_config_v2 import get_config_value

        return get_config_value(path, default)
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return default


def _build_reset_formal_seat_cash_seed(*, total_value: float) -> tuple[dict[str, float], JsonDict]:
    formal_traders = [str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES if str(item)]
    if total_value <= 0.0 or not formal_traders:
        return {}, {}

    target_gross_exposure = max(
        0.0,
        _to_float(
            _get_trading_plan_seed_value("trading_plan_generation.target_gross_exposure", 1.0),
            1.0,
        ),
    )
    exposure_cap = max(
        0.0,
        _to_float(_get_trading_plan_seed_value("trading_plan_generation.exposure_cap", 0.9), 0.9),
    )
    max_position_size = max(
        0.0,
        _to_float(
            _get_trading_plan_seed_value("trading_plan_generation.max_position_size", 0.1),
            0.1,
        ),
    )
    max_orders_per_trader = max(
        1,
        _to_int(
            _get_trading_plan_seed_value("trading_plan_generation.max_orders_per_trader", 3),
            3,
        ),
    )

    seat_count = len(formal_traders)
    total_gross_budget = min(target_gross_exposure, exposure_cap)
    base_nav_target_ratio = float(total_gross_budget) / float(seat_count)
    per_seat_gross_cap = min(base_nav_target_ratio, max_position_size * float(max_orders_per_trader))
    # Capital ownership and investable exposure are different concerns. Each
    # formal seat owns one equal capital sleeve; the downstream seat budget
    # applies the 90% gross-exposure cap and keeps the remaining cash in-seat.
    per_seat_cash = float(total_value) / float(seat_count)
    per_seat_cash = max(0.0, float(per_seat_cash))
    if per_seat_cash <= 0.0:
        return {}, {}

    seat_cash = {seat_id: float(per_seat_cash) for seat_id in formal_traders}
    allocated_cash = sum(float(v) for v in seat_cash.values())
    evidence = {
        "source": "account_epoch_reset_initial_capital",
        "trader_types": list(formal_traders),
        "mode": "equal_capital_sleeves_with_downstream_exposure_cap_v1",
        "target_gross_exposure": float(target_gross_exposure),
        "exposure_cap": float(exposure_cap),
        "max_position_size": float(max_position_size),
        "max_orders_per_trader": int(max_orders_per_trader),
        "base_nav_target_ratio": float(base_nav_target_ratio),
        "per_seat_gross_cap": float(per_seat_gross_cap),
        "per_seat_cash": float(per_seat_cash),
        "allocated_cash": float(allocated_cash),
        "unassigned_cash": float(max(0.0, float(total_value) - allocated_cash)),
    }
    return seat_cash, evidence


def _resolve_fill_seat_fields(payload: Mapping[str, object]) -> tuple[str, str]:
    owner_trader = str(payload.get("owner_trader") or payload.get("seat_id") or LEGACY_UNASSIGNED_SEAT)
    seat_id = str(payload.get("seat_id") or owner_trader or LEGACY_UNASSIGNED_SEAT)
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
) -> None:
    remaining = float(quantity)
    sym_map = _dict_or_empty(seat_lots.get(str(symbol)))
    candidate_seats: list[str] = []
    if str(seat_id):
        candidate_seats.append(str(seat_id))
    if LEGACY_UNASSIGNED_SEAT not in candidate_seats:
        candidate_seats.append(LEGACY_UNASSIGNED_SEAT)
    for sid in sorted(sym_map.keys()):
        if sid not in candidate_seats:
            candidate_seats.append(str(sid))

    for sid in candidate_seats:
        lots = [lot for lot in _list_or_empty(sym_map.get(str(sid))) if isinstance(lot, dict)]
        idx = 0
        while remaining > 1e-9 and idx < len(lots):
            lot = lots[idx]
            qty = _to_float(lot.get("quantity"))
            if qty <= 1e-9:
                idx += 1
                continue
            consumed = min(float(qty), float(remaining))
            lot["quantity"] = float(max(0.0, qty - consumed))
            remaining -= float(consumed)
            if _to_float(lot.get("quantity")) <= 1e-9:
                idx += 1
        sym_map[str(sid)] = [lot for lot in lots if _to_float(lot.get("quantity")) > 1e-9]
        if remaining <= 1e-9:
            break


def _build_seat_holdings_from_lots(*, lots_by_symbol: SeatLotsBySymbol, as_of_date: date) -> SeatHoldingsBySymbol:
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
            rows.append(
                {
                    "owner_trader": str(owner_trader or seat_id or LEGACY_UNASSIGNED_SEAT),
                    "seat_id": str(seat_id or owner_trader or LEGACY_UNASSIGNED_SEAT),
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


def _build_seat_holdings_from_events(
    *,
    events: Sequence[Mapping[str, object]],
    as_of_date: date,
    reset_day: date | None = None,
) -> tuple[SeatHoldingsBySymbol, list[str]]:
    seat_lots_by_symbol: SeatLotsBySymbol = {}
    missing_fees_event_ids: list[str] = []
    for ev in _events_in_time_order(events or []):
        if not isinstance(ev, dict):
            continue
        try:
            dt = datetime.fromisoformat(str(ev.get("event_time")).replace("Z", "+00:00"))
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
        owner_trader, seat_id = _resolve_fill_seat_fields(payload)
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
            )
    return _build_seat_holdings_from_lots(lots_by_symbol=seat_lots_by_symbol, as_of_date=as_of_date), list(missing_fees_event_ids)


def _apply_fill_to_seat_cash(
    seat_cash_by_id: dict[str, float],
    *,
    owner_trader: str,
    side: str,
    quantity: float,
    price: float,
    fees_total: float,
) -> None:
    seat_id = str(owner_trader or LEGACY_UNASSIGNED_SEAT)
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
        seat_ledger_service: SeatLedgerService | None = None,
        seat_ledger_paths: SeatLedgerPaths | None = None,
        timezone: str | None = None,
    ) -> None:
        self.ledger = ledger or AccountLedger(paths=ledger_paths)
        self.paths = snapshot_paths or AccountSnapshotPaths.default()
        self.seat_ledger = seat_ledger_service or SeatLedgerService(
            paths=seat_ledger_paths or SeatLedgerPaths(base_dir=self.paths.base_dir)
        )
        if timezone:
            self.timezone = str(timezone)
        else:
            from config.unified_config_v2 import get_system_config

            self.timezone = str(get_system_config().timezone)

    def _resolve_epoch_reset_day(self) -> date | None:
        raw = _load_account_epoch(self.paths.base_dir)
        if not isinstance(raw, dict):
            return None
        reset_at = str(raw.get("reset_at") or "").strip()
        if not reset_at:
            return None
        reset_day = _try_parse_date(reset_at[:10])
        return reset_day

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
        return (
            float(initial_capital),
            reset_day,
            {
                "source": "ssot(runtime_data/accounting/account_epoch.json)",
                "epoch_id": str(raw.get("epoch_id") or ""),
                "reset_at": reset_day.isoformat(),
                "initial_capital": float(initial_capital),
            },
        )

    def _extract_formal_seat_cash_seed_from_ledger(
        self,
        *,
        raw: JsonDict,
    ) -> tuple[dict[str, float], dict[str, float]] | None:
        seats = _dict_or_empty(raw.get("seats"))
        seat_cash_by_id: dict[str, float] = {}
        seat_deployable_cash_by_id: dict[str, float] = {}
        for seat_id, seat_row in seats.items():
            seat_id_s = str(seat_id or "").strip()
            if not seat_id_s or seat_id_s == LEGACY_UNASSIGNED_SEAT or not isinstance(seat_row, dict):
                continue
            cash_v = float(_to_float(seat_row.get("cash"), 0.0))
            deployable_v = float(_to_float(seat_row.get("deployable_cash"), cash_v))
            if cash_v <= 0.0 and deployable_v <= 0.0:
                continue
            seat_cash_by_id[seat_id_s] = cash_v
            seat_deployable_cash_by_id[seat_id_s] = deployable_v
        if not seat_cash_by_id:
            return None
        return seat_cash_by_id, seat_deployable_cash_by_id

    def _load_prior_formal_seat_cash_seed(self) -> tuple[dict[str, float], dict[str, float]] | None:
        raw_last = self.seat_ledger.load_last()
        if isinstance(raw_last, dict):
            out = self._extract_formal_seat_cash_seed_from_ledger(raw=raw_last)
            if out is not None:
                return out

        candidates = sorted(self.seat_ledger.paths.history_dir.glob("*_seat_ledger.json"), reverse=True)
        for path in candidates:
            raw = _json_load(path)
            if not isinstance(raw, dict):
                continue
            out = self._extract_formal_seat_cash_seed_from_ledger(raw=raw)
            if out is not None:
                return out
        return None

    def _carry_forward_formal_seat_cash_for_empty_snapshot(
        self,
        *,
        snapshot: JsonDict,
    ) -> JsonDict:
        if not isinstance(snapshot, dict):
            return snapshot
        if not _is_empty_positions_payload(snapshot.get("positions")):
            return snapshot
        cash = float(_to_float(snapshot.get("cash"), 0.0))
        current_value = float(_to_float(snapshot.get("current_portfolio_value"), 0.0))
        if cash <= 0.0 or current_value <= 0.0:
            return snapshot
        if isinstance(snapshot.get("seat_cash_by_id"), dict) and snapshot.get("seat_cash_by_id"):
            return snapshot

        prior_seed = self._load_prior_formal_seat_cash_seed()
        if prior_seed is None:
            return snapshot

        seat_cash_by_id, seat_deployable_cash_by_id = prior_seed
        out = dict(snapshot)
        out["seat_cash_by_id"] = dict(seat_cash_by_id)
        out["seat_deployable_cash_by_id"] = dict(seat_deployable_cash_by_id)
        evidence = _dict_or_empty(out.get("evidence"))
        evidence["formal_seat_cash_carry_forward"] = {
            "source": "ssot(runtime_data/accounting/seat_ledger_last.json)",
            "mode": "empty_cash_only_snapshot_carry_forward_v1",
            "seat_ids": sorted([str(k) for k in seat_cash_by_id.keys() if str(k)]),
        }
        out["evidence"] = evidence
        return out

    def _try_build_snapshot_from_latest_cash_only_snapshot(self, *, as_of_date: str) -> JsonDict | None:
        target_day = _try_parse_date(str(as_of_date))
        if target_day is None:
            return None

        reset_day = self._resolve_epoch_reset_day()
        latest_path: Path | None = None
        latest_day: date | None = None
        for path in self.paths.snapshot_history_dir.glob("*_account_snapshot.json"):
            try:
                day = _try_parse_date(path.name[:10])
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                day = None
            if day is None or day >= target_day:
                continue
            if latest_day is None or day > latest_day:
                latest_day = day
                latest_path = path
        if latest_path is None or latest_day is None:
            return None
        if reset_day is not None and latest_day < reset_day:
            return None

        raw = _json_load(latest_path)
        if not isinstance(raw, dict):
            return None
        if str(raw.get("status") or "").strip().lower() != "ok":
            return None
        if not _is_empty_positions_payload(raw.get("positions")):
            return None

        evidence = _dict_or_empty(raw.get("evidence"))

        try:
            events = self.ledger.load_events()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            events = []
        for ev in _events_in_time_order(events):
            if not isinstance(ev, dict):
                continue
            try:
                dt = datetime.fromisoformat(str(ev.get("event_time")).replace("Z", "+00:00"))
            except ValueError:
                return None
            if latest_day < dt.date() <= target_day:
                return None

        out = dict(raw)
        out["as_of_date"] = str(as_of_date)
        out["timezone"] = str(self.timezone)
        out["reasons"] = []
        out_evidence = dict(evidence)
        out_evidence["carry_forward_from_latest_cash_only_snapshot"] = {
            "source_snapshot_path": str(latest_path).replace("\\", "/"),
            "source_as_of_date": latest_day.isoformat(),
            "mode": "no_new_account_events_empty_positions_v1",
        }
        out["evidence"] = out_evidence
        return self._carry_forward_formal_seat_cash_for_empty_snapshot(snapshot=out)

    def _try_build_snapshot_from_latest_snapshot(self, *, as_of_date: str) -> JsonDict | None:
        target_day = _try_parse_date(str(as_of_date))
        if target_day is None:
            return None

        reset_day = self._resolve_epoch_reset_day()
        latest_path: Path | None = None
        latest_day: date | None = None
        for path in self.paths.snapshot_history_dir.glob("*_account_snapshot.json"):
            try:
                day = _try_parse_date(path.name[:10])
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                day = None
            if day is None or day >= target_day:
                continue
            if latest_day is None or day > latest_day:
                latest_day = day
                latest_path = path
        if latest_path is None or latest_day is None:
            return None
        if reset_day is not None and latest_day < reset_day:
            return None

        raw = _json_load(latest_path)
        if not isinstance(raw, dict):
            return None
        if str(raw.get("status") or "").strip().lower() != "ok":
            return None

        evidence = _dict_or_empty(raw.get("evidence"))

        try:
            events = self.ledger.load_events()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            events = []
        for ev in _events_in_time_order(events):
            if not isinstance(ev, dict):
                continue
            try:
                dt = datetime.fromisoformat(str(ev.get("event_time")).replace("Z", "+00:00"))
            except ValueError:
                return None
            if latest_day < dt.date() <= target_day:
                return None

        out = dict(raw)
        out["as_of_date"] = str(as_of_date)
        out["timezone"] = str(self.timezone)
        out["reasons"] = []
        out_evidence = dict(evidence)
        out_evidence["carry_forward_from_latest_account_snapshot"] = {
            "source_snapshot_path": str(latest_path).replace("\\", "/"),
            "source_as_of_date": latest_day.isoformat(),
            "mode": "no_new_account_events_snapshot_carry_forward_v1",
        }
        out["evidence"] = out_evidence
        return self._carry_forward_formal_seat_cash_for_empty_snapshot(snapshot=out)

    def _missing_formal_seat_cash_ids(self, *, snapshot: Mapping[str, object] | None) -> list[str]:
        raw = _dict_or_empty(snapshot.get("seat_cash_by_id")) if isinstance(snapshot, Mapping) else {}
        return [
            str(seat_id)
            for seat_id in _formal_seat_ids()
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

    def _try_repair_snapshot_from_latest_snapshot_when_formal_seat_cash_missing(
        self,
        *,
        as_of_date: str,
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

        carried = self._try_build_snapshot_from_latest_snapshot(as_of_date=str(as_of_date))
        if not isinstance(carried, dict):
            return snapshot

        carried_missing_ids = self._missing_formal_seat_cash_ids(snapshot=carried)
        if carried_missing_ids:
            return snapshot

        repaired = dict(carried)
        evidence = _dict_or_empty(repaired.get("evidence"))
        evidence["formal_seat_cash_repair"] = {
            "source": "latest_account_snapshot_carry_forward",
            "mode": "reuse_latest_snapshot_when_rebuild_loses_formal_seat_cash_v1",
            "missing_formal_seat_ids_from_rebuild": list(missing_ids),
        }
        repaired["evidence"] = evidence
        return repaired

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

    def _rebalance_negative_formal_seat_cash(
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

        formal_seat_ids = _formal_seat_ids()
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

        total_cash = float(_to_float(snapshot.get("cash"), 0.0))
        if total_cash <= 0.0:
            return snapshot

        positive_total = float(sum(max(0.0, cash_v) for cash_v in seat_cash_by_id.values()))
        deficit_total = float(sum(-cash_v for cash_v in negative_map.values()))
        if positive_total <= 0.0 or deficit_total <= 0.0 or positive_total + 1e-9 < deficit_total:
            return snapshot

        adjusted = dict(seat_cash_by_id)
        transfers_out_by_seat = {seat_id: 0.0 for seat_id in formal_seat_ids}
        transfers_in_by_seat = {seat_id: 0.0 for seat_id in formal_seat_ids}

        for seat_id in formal_seat_ids:
            cash_v = float(adjusted.get(seat_id) or 0.0)
            if cash_v >= 0.0:
                continue
            deficit = float(-cash_v)
            adjusted[seat_id] = 0.0
            transfers_in_by_seat[seat_id] = float(deficit)
            donor_ids = [donor_id for donor_id in formal_seat_ids if float(adjusted.get(donor_id) or 0.0) > 0.0]
            donor_base_total = float(sum(float(adjusted.get(donor_id) or 0.0) for donor_id in donor_ids))
            for idx, donor_id in enumerate(donor_ids):
                donor_cash = float(adjusted.get(donor_id) or 0.0)
                if donor_cash <= 0.0 or deficit <= 1e-9:
                    continue
                donor_share = float(donor_cash / donor_base_total) if donor_base_total > 0.0 else 0.0
                transfer = float(min(donor_cash, deficit * donor_share))
                if idx == len(donor_ids) - 1:
                    transfer = float(min(donor_cash, deficit))
                if transfer <= 0.0:
                    continue
                adjusted[donor_id] = float(donor_cash - transfer)
                transfers_out_by_seat[donor_id] = float(transfers_out_by_seat.get(donor_id, 0.0) + transfer)
                deficit = float(max(0.0, deficit - transfer))
            if deficit > 1e-6:
                return snapshot

        repaired = dict(snapshot)
        repaired["seat_cash_by_id"] = dict(adjusted)
        repaired["seat_deployable_cash_by_id"] = {
            seat_id: float(max(0.0, adjusted.get(seat_id, 0.0)))
            for seat_id in formal_seat_ids
        }
        evidence = _dict_or_empty(repaired.get("evidence"))
        evidence["formal_seat_cash_rebalanced"] = {
            "source": "account_snapshot_rebuild_guard",
            "mode": "non_negative_formal_seat_cash_rebalance_v1",
            "negative_seat_ids": sorted(list(negative_map.keys())),
            "deficit_total": float(deficit_total),
            "transfers_in_by_seat": {
                seat_id: float(value) for seat_id, value in transfers_in_by_seat.items() if float(value) > 0.0
            },
            "transfers_out_by_seat": {
                seat_id: float(value) for seat_id, value in transfers_out_by_seat.items() if float(value) > 0.0
            },
        }
        repaired["evidence"] = evidence
        return repaired

    def _should_update_snapshot_last(
        self,
        *,
        candidate_snapshot: Mapping[str, object] | None,
    ) -> bool:
        candidate_day = _extract_snapshot_as_of_day(candidate_snapshot)
        if candidate_day is None:
            return True

        current_last = _json_load(self.paths.snapshot_last_path)
        current_day = _extract_snapshot_as_of_day(current_last if isinstance(current_last, dict) else None)
        if current_day is None:
            return True
        return candidate_day >= current_day

    def try_build_account_config(self, *, as_of_date: str) -> JsonDict | None:
        """Build and persist snapshot; return account_config if status ok."""
        target_day = _try_parse_date(str(as_of_date))
        reset_day = self._resolve_epoch_reset_day()
        if target_day is not None and reset_day is not None and target_day < reset_day:
            snap: JsonDict = {
                "as_of_date": str(as_of_date),
                "timezone": str(self.timezone),
                "status": "no_data",
                "reasons": [
                    f"before_account_epoch_reset_at:{reset_day.isoformat()}",
                    "skip_pre_reset_snapshot_generation",
                ],
                "cash": 0.0,
                "positions": {},
                "current_portfolio_value": 0.0,
                "peak_portfolio_value": 0.0,
                "day_start_portfolio_value": 0.0,
                "intraday_peak_portfolio_value": 0.0,
                "evidence": {
                    "account_epoch_reset_at": reset_day.isoformat(),
                    "source": "ssot(runtime_data/accounting/account_epoch.json)",
                },
            }
            if self._should_update_snapshot_last(candidate_snapshot=snap):
                _write_json_atomic(self.paths.snapshot_last_path, snap)
            _write_json_atomic(self.paths.snapshot_history_path(as_of_date=str(as_of_date)), snap)
            return None

        # Formal account SSOT priority:
        # 1. accounting ledger / existing accounting snapshots
        # 2. reset-day seed metadata from paper_trading_last (narrow, controlled use only)
        snap = self._try_build_snapshot(as_of_date=str(as_of_date))
        original_snap = snap if isinstance(snap, dict) else None
        if (
            isinstance(snap, dict)
            and str(snap.get("status") or "").strip().lower() != "ok"
        ):
            if not _has_terminal_snapshot_reason(snap):
                if str(snap.get("status") or "").strip().lower() == "no_data":
                    paper_seed_snapshot = self._try_build_snapshot_from_paper_trading(as_of_date=str(as_of_date))
                    if isinstance(paper_seed_snapshot, dict):
                        paper_status = str(paper_seed_snapshot.get("status") or "").strip().lower()
                        if paper_status == "ok":
                            snap = paper_seed_snapshot
                        elif "account_epoch_cold_start_seed_expired" in _list_or_empty(paper_seed_snapshot.get("reasons")):
                            snap = paper_seed_snapshot
                carried = self._try_build_snapshot_from_latest_snapshot(as_of_date=str(as_of_date))
                if isinstance(carried, dict):
                    snap = carried
                else:
                    carried = self._try_build_snapshot_from_latest_cash_only_snapshot(as_of_date=str(as_of_date))
                    if isinstance(carried, dict):
                        snap = carried
        elif not isinstance(snap, dict):
            snap = self._try_build_snapshot_from_latest_snapshot(as_of_date=str(as_of_date))
            if not isinstance(snap, dict):
                snap = self._try_build_snapshot_from_latest_cash_only_snapshot(as_of_date=str(as_of_date))
        if not isinstance(snap, dict):
            snap = original_snap
        if not isinstance(snap, dict):
            return None
        repaired_snap = self._try_repair_snapshot_from_latest_snapshot_when_formal_seat_cash_missing(
            as_of_date=str(as_of_date),
            snapshot=snap,
        )
        if not isinstance(repaired_snap, dict):
            return None
        snap = repaired_snap
        snap = self._carry_forward_formal_seat_cash_for_empty_snapshot(snapshot=snap)
        rebalanced_snap = self._rebalance_negative_formal_seat_cash(snapshot=snap)
        if not isinstance(rebalanced_snap, dict):
            return None
        snap = rebalanced_snap
        failed_closed_snap = self._fail_closed_when_formal_seat_cash_missing(snapshot=snap)
        if not isinstance(failed_closed_snap, dict):
            return None
        snap = failed_closed_snap

        seat_ledger: JsonDict | None = None
        if str(snap.get("status") or "").lower() == "ok":
            try:
                seat_ledger = self.seat_ledger.build_and_persist_from_snapshot(
                    as_of_date=str(as_of_date),
                    snapshot=dict(snap),
                )
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                seat_ledger = None
            if isinstance(seat_ledger, dict):
                snap = dict(snap)
                snap["seat_ledger_path"] = str(self.seat_ledger.paths.last_path.as_posix())
                snap["seat_ownership_summary"] = _dict_or_empty(seat_ledger.get("summary"))

        if self._should_update_snapshot_last(candidate_snapshot=snap):
            _write_json_atomic(self.paths.snapshot_last_path, snap)
        # Per-day history is append-only in concept; we overwrite the same date
        # deterministically to keep day_start stable.
        _write_json_atomic(self.paths.snapshot_history_path(as_of_date=str(as_of_date)), snap)

        if str(snap.get("status") or "").lower() != "ok":
            return None

        cash = _to_float(snap.get("cash"), 0.0)
        total_value = _to_float(snap.get("current_portfolio_value"), 0.0)
        positions = _dict_or_empty(snap.get("positions"))

        account_config: JsonDict = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "source": "ssot(runtime_data/accounting)",
            "positions_schema_version": "account_positions_v1",
            "total_value": float(total_value),
            "cash": float(cash),
            "available_cash": float(cash),
            "positions": dict(positions),
            "risk_inputs": {
                "current_portfolio_value": _to_float(snap.get("current_portfolio_value"), 0.0),
                "peak_portfolio_value": _to_float(snap.get("peak_portfolio_value"), 0.0),
                "day_start_portfolio_value": _to_float(snap.get("day_start_portfolio_value"), 0.0),
                # Optional (long-term): distinguish intraday drawdown vs day loss.
                "intraday_peak_portfolio_value": _to_float(snap.get("intraday_peak_portfolio_value"), 0.0),
            },
        }
        if isinstance(seat_ledger, dict):
            account_config["seat_ledger"] = {
                "path": str(self.seat_ledger.paths.last_path.as_posix()),
                "summary": _dict_or_empty(seat_ledger.get("summary")),
            }
            account_config["seat_ownership_summary"] = _dict_or_empty(seat_ledger.get("summary"))
        return account_config

    def _try_build_snapshot_from_paper_trading(self, *, as_of_date: str) -> JsonDict | None:
        """Derive an account snapshot from paper_trading_last.json (facts-only)."""
        d = _try_parse_date(str(as_of_date))
        if d is None:
            return None

        paper_path = Path("runtime_data") / "paper_trading_last.json"
        raw = _json_load(paper_path)
        if not isinstance(raw, dict):
            return None

        status = str(raw.get("status") or "").strip().lower()
        if status not in {"ok", "partial_data"}:
            return None

        result = _dict_or_empty(raw.get("result"))
        portfolio_history = _list_or_empty(result.get("portfolio_history"))
        if not portfolio_history:
            return None

        raw_reasons = _list_or_empty(raw.get("reasons"))
        seed_source = str(result.get("account_seed_source") or "").strip()
        account_source = str(result.get("account_source") or "").strip()
        purpose = str(raw.get("purpose") or "").strip()
        is_reset_seed = bool(
            purpose in {"trading_account_reset_seed", "formal_account_epoch_initial_state"}
            or str(raw.get("run_id") or "").endswith("_seed_paper")
            or str(raw.get("run_id") or "").endswith("_initial_account")
            or seed_source == "ssot(runtime_data/accounting/account_epoch.json)"
            or account_source == "account_epoch_initial_state"
            or "paper_window_too_short_after_epoch_reset" in {str(item) for item in raw_reasons}
        )
        reset_day = self._resolve_epoch_reset_day() if is_reset_seed else None
        if is_reset_seed and reset_day is not None and d > reset_day:
            return {
                "as_of_date": str(as_of_date),
                "timezone": str(self.timezone),
                "status": "no_data",
                "reasons": [
                    "account_epoch_cold_start_seed_expired",
                    f"account_epoch_reset_at:{reset_day.isoformat()}",
                ],
                "cash": 0.0,
                "positions": {},
                "current_portfolio_value": 0.0,
                "peak_portfolio_value": 0.0,
                "day_start_portfolio_value": 0.0,
                "intraday_peak_portfolio_value": 0.0,
                "evidence": {
                    "source": "ssot(runtime_data/paper_trading_last.json)",
                    "paper_trading_status": str(status),
                    "paper_run_id": raw.get("run_id"),
                    "paper_window_end": raw.get("window_end"),
                    "account_epoch_reset_at": reset_day.isoformat(),
                },
            }

        if not is_reset_seed:
            return None

        # Reset seed account state is date-specific. Missing exact day should
        # fall through to ledger SSOT or no_data, not reuse a stale portfolio row.
        picked: JsonDict | None = None
        for row in portfolio_history:
            if not isinstance(row, dict):
                continue
            if str(row.get("date") or "") == str(as_of_date):
                picked = _dict_or_empty(row)
                break
        if picked is None:
            return None

        cash = _to_float(picked.get("cash"), 0.0)
        current_value = _to_float(picked.get("portfolio_value"), 0.0)

        pos_raw = _dict_or_empty(picked.get("positions"))
        positions: JsonDict = {}
        for sym, qty in pos_raw.items():
            q = _to_float(qty, 0.0)
            if q <= 0.0:
                continue
            # cost_price is best-effort only; plan sizing uses local close prices.
            positions[str(sym)] = {"shares": float(q), "cost_price": 0.0}

        out_evidence: JsonDict = {}
        try:
            ledger_events = self.ledger.load_events()
        except (OSError, TypeError, ValueError, AttributeError):
            ledger_events = []
        try:
            seat_holdings_by_symbol, missing_fees_event_ids = _build_seat_holdings_from_events(
                events=ledger_events,
                as_of_date=d,
            )
        except (TypeError, ValueError, AttributeError):
            seat_holdings_by_symbol, missing_fees_event_ids = {}, []
        for sym, seat_rows in seat_holdings_by_symbol.items():
            row = positions.get(str(sym))
            if isinstance(row, dict) and seat_rows:
                row["seat_holdings"] = list(seat_rows)
        if seat_holdings_by_symbol:
            out_evidence["seat_holdings_source"] = "ssot(runtime_data/accounting/account_events.jsonl)"
            out_evidence["seat_holdings_symbols"] = sorted([str(x) for x in seat_holdings_by_symbol.keys()])
        if missing_fees_event_ids:
            out_evidence["seat_holdings_missing_fees_event_ids"] = list(missing_fees_event_ids[:50])

        # day_start / intraday_peak: keep stable within the same as_of_date.
        day_start = current_value
        intraday_peak = current_value
        existing = _json_load(self.paths.snapshot_history_path(as_of_date=str(as_of_date)))
        if isinstance(existing, dict) and existing.get("as_of_date") == str(as_of_date):
            try:
                day_start = float(existing.get("day_start_portfolio_value") or day_start)
            except (TypeError, ValueError):
                day_start = current_value
            try:
                prev_intraday = float(
                    existing.get("intraday_peak_portfolio_value")
                    or existing.get("current_portfolio_value")
                    or intraday_peak
                )
            except (TypeError, ValueError):
                prev_intraday = intraday_peak
            intraday_peak = max(float(prev_intraday), float(current_value))

        # all-time peak: keep monotonic via last snapshot.
        peak = current_value
        last = _json_load(self.paths.snapshot_last_path)
        if isinstance(last, dict):
            try:
                prev_peak = float(last.get("peak_portfolio_value") or 0.0)
            except (TypeError, ValueError):
                prev_peak = 0.0
            peak = max(prev_peak, current_value)

        out: JsonDict = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "status": "ok",
            "reasons": [],
            "cash": float(cash),
            "positions": dict(positions),
            "current_portfolio_value": float(current_value),
            "peak_portfolio_value": float(peak),
            "day_start_portfolio_value": float(day_start),
            "intraday_peak_portfolio_value": float(intraday_peak),
            "evidence": {
                "source": "ssot(runtime_data/paper_trading_last.json)",
                "paper_trading_status": str(status),
                "paper_run_id": raw.get("run_id"),
                "paper_window_end": raw.get("window_end"),
                "paper_inputs": raw.get("inputs"),
                "paper_path": str(paper_path).replace("\\", "/"),
            },
        }
        if is_reset_seed and not positions and cash > 0.0 and current_value > 0.0:
            seat_cash_by_id, seat_seed_evidence = _build_reset_formal_seat_cash_seed(
                total_value=float(current_value)
            )
            if seat_cash_by_id:
                out["seat_cash_by_id"] = dict(seat_cash_by_id)
                out["seat_deployable_cash_by_id"] = dict(seat_cash_by_id)
                evidence = _dict_or_empty(out.get("evidence"))
                evidence["formal_seat_cash_seed"] = dict(seat_seed_evidence)
                out["evidence"] = evidence
        if out_evidence:
            evidence = _dict_or_empty(out.get("evidence"))
            evidence.update(out_evidence)
            out["evidence"] = evidence
        return out

    def _try_build_snapshot(self, *, as_of_date: str) -> JsonDict:
        reasons: list[str] = []
        evidence: JsonDict = {
            "source": "ssot(runtime_data/accounting/account_events.jsonl)",
        }
        out: JsonDict = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "status": "no_data",
            "reasons": reasons,
            "cash": 0.0,
            "positions": {},
            "current_portfolio_value": 0.0,
            "peak_portfolio_value": 0.0,
            "day_start_portfolio_value": 0.0,
            "intraday_peak_portfolio_value": 0.0,
            "evidence": evidence,
        }

        d = _try_parse_date(str(as_of_date))
        if d is None:
            out["status"] = "error"
            reasons.append("invalid_as_of_date")
            return out

        events = self.ledger.load_events()
        if not events:
            reasons.append("ledger_empty")
            return out

        # Build portfolio state from events (up to as_of_date).
        try:
            from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingPortfolio, PaperTradingTrade
        except ImportError as exc:
            out["status"] = "error"
            reasons.append(f"import_error:{exc}")
            return out

        initial_capital, reset_day, epoch_seed_evidence = self._resolve_epoch_seed_for_events(as_of_day=d)
        pt = PaperTradingPortfolio(initial_capital=float(initial_capital))
        seat_cash_by_id, seat_seed_evidence = _build_reset_formal_seat_cash_seed(
            total_value=float(initial_capital)
        )
        missing_fees: list[str] = []
        processed_event_count = 0

        for ev in _events_in_time_order(events):
            try:
                dt = datetime.fromisoformat(str(ev.get("event_time")).replace("Z", "+00:00"))
            except ValueError:
                out["status"] = "error"
                reasons.append("invalid_event_time")
                return out
            if reset_day is not None and dt.date() < reset_day:
                continue
            if dt.date() > d:
                continue

            typ = str(ev.get("type") or "")
            payload = _dict_or_empty(ev.get("payload"))
            if typ == "deposit":
                processed_event_count += 1
                pt.cash += _to_float(payload.get("amount"), 0.0)
            elif typ == "withdraw":
                processed_event_count += 1
                pt.cash -= _to_float(payload.get("amount"), 0.0)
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
                if side == "sell":
                    held_before = float(pt.get_total_position(sym))
                    if qty > held_before + 1e-6:
                        out["status"] = "no_data"
                        reasons.append("oversell_fill")
                        evidence["oversell_events"] = [
                            {
                                "event_id": str(ev.get("event_id") or ""),
                                "symbol": str(sym),
                                "sell_quantity": float(qty),
                                "held_quantity_before": float(held_before),
                                "event_time": str(ev.get("event_time") or ""),
                            }
                        ]
                        return out
                owner_trader, _seat_id = _resolve_fill_seat_fields(
                    payload if isinstance(payload, dict) else {}
                )
                _apply_fill_to_seat_cash(
                    seat_cash_by_id,
                    owner_trader=str(owner_trader),
                    side=str(side),
                    quantity=float(qty),
                    price=float(px),
                    fees_total=float(fee_v),
                )

                order = PaperTradingOrder(
                    asset_id=sym,
                    quantity=qty,
                    limit_price=px,
                    order_type="limit",
                    side=side,
                    timestamp=dt,
                )
                trade = PaperTradingTrade(
                    order=order,
                    executed_quantity=qty,
                    executed_price=px,
                    execution_time=dt,
                    fees=fee_v,
                )
                pt.update_on_fill(trade)

        if missing_fees:
            out["status"] = "no_data"
            reasons.append("missing_fees_total")
            evidence["missing_fees_event_ids"] = missing_fees[:50]
            return out

        if processed_event_count <= 0:
            out["status"] = "no_data"
            reasons.append("no_effective_events_before_as_of_date")
            return out

        # Aggregate positions.
        positions: JsonDict = {}
        holding_symbols: list[str] = []
        for sym, lots in (pt.positions or {}).items():
            total_shares = 0.0
            total_cost = 0.0
            for lot in lots or []:
                q = float(getattr(lot, "quantity", 0.0) or 0.0)
                c = float(getattr(lot, "cost_price", 0.0) or 0.0)
                total_shares += q
                total_cost += q * c
            if total_shares <= 0:
                continue
            avg_cost = (total_cost / total_shares) if total_shares > 0 else 0.0
            positions[str(sym)] = {"shares": float(total_shares), "cost_price": float(avg_cost)}
            holding_symbols.append(str(sym))

        seat_holdings_by_symbol, _ = _build_seat_holdings_from_events(
            events=events,
            as_of_date=d,
            reset_day=reset_day,
        )
        for sym, seat_rows in seat_holdings_by_symbol.items():
            row = positions.setdefault(str(sym), {"shares": 0.0, "cost_price": 0.0})
            if isinstance(row, dict):
                row["seat_holdings"] = list(seat_rows)

        # Cash, quantities, and named-seat ownership are fully replayable from
        # the ledger even when the optional market-data valuation step fails.
        # Preserve those facts in no_data diagnostics for read-only integrity
        # checks; current/peak valuation remains unavailable until prices load.
        out["cash"] = float(pt.cash)
        out["positions"] = dict(positions)
        if epoch_seed_evidence:
            evidence["account_epoch_initial_capital_seed"] = dict(epoch_seed_evidence)
        if seat_cash_by_id:
            out["seat_cash_by_id"] = dict(seat_cash_by_id)
            out["seat_deployable_cash_by_id"] = {
                str(seat_id): float(max(0.0, cash_v))
                for seat_id, cash_v in seat_cash_by_id.items()
                if str(seat_id) != LEGACY_UNASSIGNED_SEAT
            }
            evidence["formal_seat_cash_from_events"] = {
                "source": "ssot(runtime_data/accounting/account_events.jsonl)",
                "mode": "event_ledger_named_seat_cash_v1",
                "seed": dict(seat_seed_evidence),
            }

        # Fast path: cash-only portfolio does not require market data.
        # This keeps the UI/manual-ledger workflow usable even when local OHLCV
        # data is not available yet.
        if not holding_symbols:
            current_value = float(pt.cash)

            # day_start policy (A): first snapshot generated for the day fixes it.
            day_start = current_value
            intraday_peak = current_value
            existing = _json_load(self.paths.snapshot_history_path(as_of_date=str(as_of_date)))
            if isinstance(existing, dict) and existing.get("as_of_date") == str(as_of_date):
                try:
                    day_start = float(existing.get("day_start_portfolio_value") or day_start)
                except (TypeError, ValueError):
                    day_start = current_value
                try:
                    prev_intraday = float(
                        existing.get("intraday_peak_portfolio_value")
                        or existing.get("current_portfolio_value")
                        or intraday_peak
                    )
                except (TypeError, ValueError):
                    prev_intraday = intraday_peak
                intraday_peak = max(float(prev_intraday), float(current_value))

            # peak policy (A): all-time peak-to-current, derived from last snapshot.
            peak = current_value
            last = _json_load(self.paths.snapshot_last_path)
            if isinstance(last, dict):
                try:
                    prev_peak = float(last.get("peak_portfolio_value") or 0.0)
                except (TypeError, ValueError):
                    prev_peak = 0.0
                peak = max(prev_peak, current_value)

            out["status"] = "ok"
            out["current_portfolio_value"] = float(current_value)
            out["day_start_portfolio_value"] = float(day_start)
            out["peak_portfolio_value"] = float(peak)
            out["intraday_peak_portfolio_value"] = float(intraday_peak)
            evidence["prices_used"] = {}
            evidence["holding_symbols"] = []
            return out

        # Price snapshot for valuation (local SSOT only).
        prices: dict[str, float] = {}
        missing_price: list[str] = []
        try:
            from zinfra.persistence.unified_data_manager import get_unified_data_manager

            dm = get_unified_data_manager()
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            dm = None
            out["status"] = "no_data"
            reasons.append(f"data_manager_missing:{exc}")
            return out

        def try_last_close(symbol: str) -> float | None:
            if dm is None:
                return None
            start = (d - timedelta(days=30)).isoformat()
            try:
                df = dm.get_stock_data(symbol, start_date=start, end_date=str(as_of_date), with_indicators=False)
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
            out["cash"] = float(pt.cash)
            out["positions"] = dict(positions)
            return out

        cash = float(pt.cash)
        holdings_value = 0.0
        for sym, row in positions.items():
            sh = _to_float(_dict_or_empty(row).get("shares"), 0.0)
            px = float(prices.get(sym) or 0.0)
            if sh > 0 and px > 0:
                holdings_value += sh * px

        current_value = cash + float(holdings_value)

        # day_start policy (A): first snapshot generated for the day fixes it.
        day_start = current_value
        intraday_peak = current_value
        existing = _json_load(self.paths.snapshot_history_path(as_of_date=str(as_of_date)))
        if isinstance(existing, dict) and existing.get("as_of_date") == str(as_of_date):
            try:
                day_start = float(existing.get("day_start_portfolio_value") or day_start)
            except (TypeError, ValueError):
                day_start = current_value
            try:
                prev_intraday = float(
                    existing.get("intraday_peak_portfolio_value")
                    or existing.get("current_portfolio_value")
                    or intraday_peak
                )
            except (TypeError, ValueError):
                prev_intraday = intraday_peak
            intraday_peak = max(float(prev_intraday), float(current_value))

        # peak policy (A): all-time peak-to-current, derived from last snapshot.
        peak = current_value
        last = _json_load(self.paths.snapshot_last_path)
        if isinstance(last, dict):
            try:
                prev_peak = float(last.get("peak_portfolio_value") or 0.0)
            except (TypeError, ValueError):
                prev_peak = 0.0
            peak = max(prev_peak, current_value)

        out["status"] = "ok"
        out["cash"] = float(cash)
        out["positions"] = dict(positions)
        out["current_portfolio_value"] = float(current_value)
        out["day_start_portfolio_value"] = float(day_start)
        out["peak_portfolio_value"] = float(peak)
        out["intraday_peak_portfolio_value"] = float(intraday_peak)
        evidence["prices_used"] = dict(prices)
        evidence["holding_symbols"] = list(holding_symbols)
        if epoch_seed_evidence:
            evidence["account_epoch_initial_capital_seed"] = dict(epoch_seed_evidence)
        if seat_cash_by_id:
            out["seat_cash_by_id"] = dict(seat_cash_by_id)
            out["seat_deployable_cash_by_id"] = {
                str(seat_id): float(max(0.0, cash_v))
                for seat_id, cash_v in seat_cash_by_id.items()
                if str(seat_id) != LEGACY_UNASSIGNED_SEAT
            }
            evidence["formal_seat_cash_from_events"] = {
                "source": "ssot(runtime_data/accounting/account_events.jsonl)",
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
