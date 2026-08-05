"""
文件路径：zservices/accounting/seat_ledger_service.py
文件名：seat_ledger_service.py
主要功能/职责：最小席位账本（seat ledger）SSOT 服务；负责由账户快照派生席位持仓、legacy_unassigned、T+1 可卖/锁定数量与同票多席位分账事实。

设计约束：
- 只做 accounting facts-only 账务整理；禁止在此做交易决策、团队信号融合或 owner 猜测。
- owner/seat 仅来自已有字段；缺失时统一落到 legacy_unassigned。
- 兼容期允许总账户快照仍保持原结构；seat ledger 作为旁路 SSOT 增量落地。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

LEGACY_UNASSIGNED_SEAT = "legacy_unassigned"
SEAT_POSITION_ORDERING_SEMANTICS = "earliest_open_lot_date_then_symbol_v1"
# Amounts below this level are binary floating-point residue, not usable cash.
UNASSIGNED_CASH_TOLERANCE = 1e-6
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


@dataclass(frozen=True)
class SeatLedgerPaths:
    base_dir: Path

    @staticmethod
    def default() -> SeatLedgerPaths:
        return SeatLedgerPaths(base_dir=Path("runtime_data") / "accounting")

    @property
    def last_path(self) -> Path:
        return self.base_dir / "seat_ledger_last.json"

    @property
    def history_dir(self) -> Path:
        return self.base_dir / "seat_ledger_history"

    def history_path(self, *, as_of_date: str) -> Path:
        return self.history_dir / f"{as_of_date}_seat_ledger.json"


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def _json_load(path: Path) -> object | None:
    try:
        with path.open("r", encoding="utf-8") as f:
            raw: object = json.load(f)
            return raw
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _to_float(v: object, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return float(default)
        if not isinstance(v, (str, int, float)):
            return float(default)
        return float(v)
    except (TypeError, ValueError):
        return float(default)


def _try_parse_date(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s or "").strip())
    except ValueError:
        return None


def _extract_ledger_as_of_day(ledger: Mapping[str, object] | None) -> date | None:
    if not isinstance(ledger, dict):
        return None
    return _try_parse_date(str(ledger.get("as_of_date") or ""))


def _seat_position_sort_key(item: tuple[str, object]) -> tuple[bool, date, str]:
    symbol, raw_position = item
    position = _as_dict(raw_position)
    lot_days = [
        parsed
        for lot in _as_list(position.get("purchase_lots"))
        if isinstance(lot, dict)
        and _to_float(lot.get("quantity")) > 0.0
        and (parsed := _try_parse_date(str(lot.get("buy_date") or ""))) is not None
    ]
    earliest_open_lot_day = min(lot_days) if lot_days else date.max
    return not bool(lot_days), earliest_open_lot_day, str(symbol)


class SeatLedgerService:
    def __init__(self, *, paths: SeatLedgerPaths | None = None) -> None:
        self.paths = paths or SeatLedgerPaths.default()

    def load_last(self) -> JsonDict | None:
        raw = _json_load(self.paths.last_path)
        return dict(raw) if isinstance(raw, dict) else None

    def build_from_snapshot(self, *, as_of_date: str, snapshot: Mapping[str, object]) -> JsonDict:
        cash = _to_float(snapshot.get("cash"))
        positions_raw = _as_dict(snapshot.get("positions"))
        snapshot_evidence = _as_dict(snapshot.get("evidence"))
        prices_used = _as_dict(snapshot_evidence.get("prices_used"))
        seat_cash_by_id = _as_dict(snapshot.get("seat_cash_by_id"))
        seat_reserved_cash_by_id = _as_dict(snapshot.get("seat_reserved_cash_by_id"))
        seat_deployable_cash_by_id = _as_dict(snapshot.get("seat_deployable_cash_by_id"))

        seats: dict[str, JsonDict] = {}
        symbol_ownership: dict[str, JsonDict] = {}

        for sym, row in positions_raw.items():
            symbol = str(sym)
            last_price = _to_float(prices_used.get(symbol), 0.0)
            for holding in self._expand_position_holding_rows(symbol=symbol, row=row):
                seat_id = str(holding.get("seat_id") or LEGACY_UNASSIGNED_SEAT)
                owner_trader = str(holding.get("owner_trader") or seat_id)
                shares_total = _to_float(holding.get("shares_total"))
                sellable_shares = _to_float(holding.get("sellable_shares"), shares_total)
                locked_shares_today = _to_float(
                    holding.get("locked_shares_today"),
                    max(0.0, shares_total - sellable_shares),
                )
                avg_cost = _to_float(holding.get("avg_cost"))
                if shares_total <= 0.0:
                    continue

                seat_row = self._ensure_seat(seats, seat_id=seat_id)
                positions = _as_dict(seat_row.get("positions"))
                seat_row["positions"] = positions
                pos_row = _as_dict(positions.get(symbol))
                if not pos_row:
                    pos_row = {
                        "owner_trader": str(owner_trader),
                        "shares_total": 0.0,
                        "sellable_shares": 0.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 0.0,
                        "purchase_lots": [],
                    }
                    positions[symbol] = pos_row
                prev_shares = _to_float(pos_row.get("shares_total"))
                new_total_shares = float(prev_shares + shares_total)
                prev_cost = _to_float(pos_row.get("avg_cost"))
                weighted_cost = float(prev_shares * prev_cost + shares_total * avg_cost)
                pos_row["shares_total"] = float(new_total_shares)
                pos_row["sellable_shares"] = float(_to_float(pos_row.get("sellable_shares")) + sellable_shares)
                pos_row["locked_shares_today"] = float(
                    _to_float(pos_row.get("locked_shares_today")) + locked_shares_today
                )
                pos_row["avg_cost"] = float(weighted_cost / new_total_shares) if new_total_shares > 0 else 0.0
                if last_price > 0.0:
                    pos_row["last_price"] = float(last_price)
                    pos_row["market_value"] = float(new_total_shares * last_price)
                    pos_row["market_value_status"] = "ok"
                else:
                    pos_row["last_price"] = None
                    pos_row["market_value"] = None
                    pos_row["market_value_status"] = "missing_price"
                purchase_lots = holding.get("purchase_lots")
                if isinstance(purchase_lots, list) and purchase_lots:
                    existing_lots = _as_list(pos_row.get("purchase_lots"))
                    for lot in purchase_lots:
                        if not isinstance(lot, dict):
                            continue
                        qty = _to_float(lot.get("quantity"))
                        if qty <= 0.0:
                            continue
                        existing_lots.append(
                            {
                                "buy_date": str(lot.get("buy_date") or ""),
                                "quantity": float(qty),
                                "cost_price": float(_to_float(lot.get("cost_price"), avg_cost)),
                            }
                        )
                    if existing_lots:
                        pos_row["purchase_lots"] = existing_lots

                symbol_ownership_row = _as_dict(symbol_ownership.get(symbol))
                symbol_ownership[symbol] = symbol_ownership_row
                symbol_ownership_row[seat_id] = {
                    "owner_trader": str(owner_trader),
                    "shares_total": float(_to_float(pos_row.get("shares_total"))),
                    "sellable_shares": float(_to_float(pos_row.get("sellable_shares"))),
                    "locked_shares_today": float(_to_float(pos_row.get("locked_shares_today"))),
                    "market_value": pos_row.get("market_value"),
                    "market_value_status": pos_row.get("market_value_status"),
                }

        all_cash_seats = {str(k) for k in seat_cash_by_id.keys()} | {str(k) for k in seat_reserved_cash_by_id.keys()} | {str(k) for k in seat_deployable_cash_by_id.keys()}
        explicit_cash_total = 0.0
        for seat_id in sorted(all_cash_seats):
            seat_row = self._ensure_seat(seats, seat_id=seat_id)
            if seat_id in seat_cash_by_id:
                seat_row["cash"] = float(_to_float(seat_cash_by_id.get(seat_id)))
            if seat_id in seat_reserved_cash_by_id:
                seat_row["reserved_cash"] = float(_to_float(seat_reserved_cash_by_id.get(seat_id)))
            if seat_id in seat_deployable_cash_by_id:
                seat_row["deployable_cash"] = float(_to_float(seat_deployable_cash_by_id.get(seat_id)))
            explicit_cash_total += float(_to_float(seat_row.get("cash")))

        raw_remaining_cash = float(cash - explicit_cash_total)
        remaining_cash = (
            float(raw_remaining_cash)
            if raw_remaining_cash > float(UNASSIGNED_CASH_TOLERANCE)
            else 0.0
        )
        if remaining_cash > 0.0 or not seats:
            legacy_row = self._ensure_seat(seats, seat_id=LEGACY_UNASSIGNED_SEAT)
            legacy_row["cash"] = float(_to_float(legacy_row.get("cash")) + remaining_cash)
            if _to_float(legacy_row.get("deployable_cash")) <= 0.0:
                legacy_row["deployable_cash"] = float(_to_float(legacy_row.get("cash")))

        for _seat_id, seat_row in seats.items():
            if _to_float(seat_row.get("deployable_cash")) <= 0.0 and _to_float(seat_row.get("cash")) > 0.0:
                seat_row["deployable_cash"] = float(_to_float(seat_row.get("cash")) - _to_float(seat_row.get("reserved_cash")))
            if _to_float(seat_row.get("deployable_cash")) < 0.0:
                seat_row["deployable_cash"] = 0.0
            seat_positions = dict(
                sorted(
                    _as_dict(seat_row.get("positions")).items(),
                    key=_seat_position_sort_key,
                )
            )
            seat_row["positions"] = seat_positions
            position_market_value = 0.0
            missing_market_value_symbols: list[str] = []
            for symbol, position_row in seat_positions.items():
                position = _as_dict(position_row)
                value = position.get("market_value")
                if not isinstance(value, (int, float)) or float(value) < 0.0:
                    missing_market_value_symbols.append(str(symbol))
                    continue
                position_market_value += float(value)
            seat_row["position_market_value"] = (
                float(position_market_value) if not missing_market_value_symbols else None
            )
            seat_row["position_market_value_status"] = (
                "ok" if not missing_market_value_symbols else "missing_price"
            )
            seat_row["position_market_value_missing_symbols"] = missing_market_value_symbols

        for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            seat_id_s = str(seat_id or "").strip()
            if seat_id_s:
                self._ensure_seat(seats, seat_id=seat_id_s)

        ledger = {
            "schema_version": 1,
            "as_of_date": str(as_of_date),
            "status": "ok",
            "seats": seats,
            "symbol_ownership": symbol_ownership,
        }
        ledger["summary"] = self.build_summary(ledger)
        return ledger

    def build_and_persist_from_snapshot(self, *, as_of_date: str, snapshot: Mapping[str, object]) -> JsonDict:
        ledger = self.build_from_snapshot(as_of_date=str(as_of_date), snapshot=dict(snapshot or {}))
        if self._should_update_last(candidate_ledger=ledger):
            _write_json_atomic(self.paths.last_path, ledger)
        _write_json_atomic(self.paths.history_path(as_of_date=str(as_of_date)), ledger)
        return ledger

    def build_summary(self, ledger: Mapping[str, object]) -> JsonDict:
        symbol_ownership = _as_dict(ledger.get("symbol_ownership"))
        owned_symbols: list[str] = []
        shared_symbols: list[str] = []
        legacy_symbols: list[str] = []
        for symbol, ownership in symbol_ownership.items():
            if not isinstance(ownership, dict) or not ownership:
                continue
            active_seats = [str(seat_id) for seat_id, row in ownership.items() if isinstance(row, dict) and _to_float(row.get("shares_total")) > 0.0]
            if not active_seats:
                continue
            if LEGACY_UNASSIGNED_SEAT in active_seats:
                legacy_symbols.append(str(symbol))
            elif len(active_seats) > 1:
                shared_symbols.append(str(symbol))
            else:
                owned_symbols.append(str(symbol))
        seats = _as_dict(ledger.get("seats"))
        return {
            "facts_only": True,
            "seat_count": int(len(seats)),
            "owned_symbols": list(dict.fromkeys(owned_symbols)),
            "shared_symbols": list(dict.fromkeys(shared_symbols)),
            "legacy_unassigned_symbols": list(dict.fromkeys(legacy_symbols)),
            "owner_assignment_method": "snapshot_position_rows_v1",
        }

    def _ensure_seat(self, seats: dict[str, JsonDict], *, seat_id: str) -> JsonDict:
        row = seats.setdefault(
            str(seat_id),
            {
                "cash": 0.0,
                "reserved_cash": 0.0,
                "deployable_cash": 0.0,
                "positions": {},
            },
        )
        return _as_dict(row)

    def _expand_position_holding_rows(self, *, symbol: str, row: object) -> JsonRows:
        if isinstance(row, dict):
            seat_holdings = row.get("seat_holdings")
            if isinstance(seat_holdings, list) and seat_holdings:
                out: JsonRows = []
                for item in seat_holdings:
                    if not isinstance(item, dict):
                        continue
                    normalized = self._normalize_holding_row(row=item)
                    if normalized is not None:
                        out.append(normalized)
                return out
            normalized = self._normalize_holding_row(row=row)
            return [normalized] if normalized is not None else []
        if isinstance(row, (int, float)):
            return [
                {
                    "symbol": str(symbol),
                    "owner_trader": LEGACY_UNASSIGNED_SEAT,
                    "seat_id": LEGACY_UNASSIGNED_SEAT,
                    "shares_total": float(row),
                    "sellable_shares": float(row),
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                }
            ]
        return []

    def _normalize_holding_row(self, *, row: Mapping[str, object]) -> JsonDict | None:
        shares_total = _to_float(row.get("shares_total"), _to_float(row.get("shares")))
        if shares_total <= 0.0:
            return None
        owner_trader = str(row.get("owner_trader") or row.get("seat_id") or LEGACY_UNASSIGNED_SEAT)
        seat_id = str(row.get("seat_id") or owner_trader or LEGACY_UNASSIGNED_SEAT)
        sellable_shares = _to_float(row.get("sellable_shares"), shares_total)
        locked_default = max(0.0, shares_total - sellable_shares)
        locked_shares_today = _to_float(row.get("locked_shares_today"), locked_default)
        avg_cost = _to_float(row.get("avg_cost"), _to_float(row.get("cost_price")))
        return {
            "owner_trader": str(owner_trader or LEGACY_UNASSIGNED_SEAT),
            "seat_id": str(seat_id or LEGACY_UNASSIGNED_SEAT),
            "shares_total": float(shares_total),
            "sellable_shares": float(max(0.0, min(shares_total, sellable_shares))),
            "locked_shares_today": float(max(0.0, locked_shares_today)),
            "avg_cost": float(avg_cost),
            "purchase_lots": list(_as_list(row.get("purchase_lots"))),
        }

    def _should_update_last(self, *, candidate_ledger: Mapping[str, object] | None) -> bool:
        candidate_day = _extract_ledger_as_of_day(candidate_ledger)
        if candidate_day is None:
            return True

        current_last = _json_load(self.paths.last_path)
        current_day = _extract_ledger_as_of_day(current_last if isinstance(current_last, dict) else None)
        if current_day is None:
            return True
        return candidate_day >= current_day


__all__ = [
    "LEGACY_UNASSIGNED_SEAT",
    "SEAT_POSITION_ORDERING_SEMANTICS",
    "UNASSIGNED_CASH_TOLERANCE",
    "SeatLedgerPaths",
    "SeatLedgerService",
]
