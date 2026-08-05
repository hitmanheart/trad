"""
文件路径：tests/unit/zservices/accounting/test_seat_ledger_service.py
文件名：test_seat_ledger_service.py
主要职责：保护 Phase A 最小席位账本语义：legacy_unassigned、T+1 可卖/锁定、同票多席位分账。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.accounting.seat_ledger_service import (
    LEGACY_UNASSIGNED_SEAT,
    SeatLedgerPaths,
    SeatLedgerService,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_number(value: object) -> int | float:
    assert isinstance(value, (int, float))
    return value


def test_build_seat_ledger_from_plain_snapshot_defaults_to_legacy_unassigned(tmp_path: Path) -> None:
    paths = SeatLedgerPaths(base_dir=tmp_path / "accounting")
    svc = SeatLedgerService(paths=paths)

    ledger = svc.build_and_persist_from_snapshot(
        as_of_date="2025-01-03",
        snapshot={
            "status": "ok",
            "cash": 100000.0,
            "positions": {
                "AAA": {"shares": 100.0, "cost_price": 10.0},
            },
        },
    )

    assert paths.last_path.exists()
    last = json.loads(paths.last_path.read_text(encoding="utf-8"))
    legacy = (last.get("seats") or {}).get(LEGACY_UNASSIGNED_SEAT) or {}
    pos = (legacy.get("positions") or {}).get("AAA") or {}
    summary = last.get("summary") or {}

    assert float(legacy.get("cash") or 0.0) == 100000.0
    assert float(legacy.get("deployable_cash") or 0.0) == 100000.0
    assert float(pos.get("shares_total") or 0.0) == 100.0
    assert float(pos.get("sellable_shares") or 0.0) == 100.0
    assert float(pos.get("locked_shares_today") or 0.0) == 0.0
    assert summary.get("legacy_unassigned_symbols") == ["AAA"]
    assert summary.get("shared_symbols") == []
    assert summary.get("owned_symbols") == []
    assert ledger.get("summary") == summary


def test_build_seat_ledger_preserves_t1_and_multi_seat_symbol(tmp_path: Path) -> None:
    paths = SeatLedgerPaths(base_dir=tmp_path / "accounting")
    svc = SeatLedgerService(paths=paths)

    ledger = svc.build_from_snapshot(
        as_of_date="2025-01-03",
        snapshot={
            "status": "ok",
            "cash": 20000.0,
            "seat_cash_by_id": {"stable": 12000.0, "trend": 8000.0},
            "evidence": {"prices_used": {"AAA": 12.0, "BBB": 15.0}},
            "positions": {
                "AAA": {
                    "seat_holdings": [
                        {
                            "owner_trader": "stable",
                            "seat_id": "stable",
                            "shares_total": 100.0,
                            "sellable_shares": 0.0,
                            "locked_shares_today": 100.0,
                            "avg_cost": 10.0,
                        },
                        {
                            "owner_trader": "trend",
                            "seat_id": "trend",
                            "shares_total": 200.0,
                            "sellable_shares": 200.0,
                            "locked_shares_today": 0.0,
                            "avg_cost": 11.0,
                        },
                    ]
                },
                "BBB": {
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "shares": 50.0,
                    "sellable_shares": 30.0,
                    "locked_shares_today": 20.0,
                    "cost_price": 12.0,
                },
            },
        },
    )

    seats = _require_object(ledger.get("seats"))
    stable = _require_object(seats.get("stable"))
    trend = _require_object(seats.get("trend"))
    summary = _require_object(ledger.get("summary"))
    symbol_ownership = _require_object(ledger.get("symbol_ownership"))
    stable_positions = _require_object(stable.get("positions"))
    trend_positions = _require_object(trend.get("positions"))
    stable_aaa = _require_object(stable_positions.get("AAA"))
    trend_aaa = _require_object(trend_positions.get("AAA"))
    stable_bbb = _require_object(stable_positions.get("BBB"))
    symbol_ownership_aaa = _require_object(symbol_ownership.get("AAA"))

    assert float(_require_number(stable.get("cash"))) == 12000.0
    assert float(_require_number(trend.get("cash"))) == 8000.0
    assert float(_require_number(stable_aaa.get("locked_shares_today"))) == 100.0
    assert float(_require_number(trend_aaa.get("sellable_shares"))) == 200.0
    assert float(_require_number(stable_bbb.get("sellable_shares"))) == 30.0
    assert float(_require_number(stable_bbb.get("locked_shares_today"))) == 20.0
    assert summary.get("shared_symbols") == ["AAA"]
    assert summary.get("owned_symbols") == ["BBB"]
    assert summary.get("legacy_unassigned_symbols") == []
    assert set(symbol_ownership_aaa) == {"stable", "trend"}
    assert float(_require_number(stable_aaa.get("market_value"))) == 1200.0
    assert float(_require_number(trend_aaa.get("market_value"))) == 2400.0
    assert float(_require_number(stable.get("position_market_value"))) == 1950.0
    assert stable.get("position_market_value_status") == "ok"


def test_seat_position_order_is_independent_from_other_seats_and_uses_open_lot_age(
    tmp_path: Path,
) -> None:
    svc = SeatLedgerService(paths=SeatLedgerPaths(base_dir=tmp_path / "accounting"))

    def _build(position_symbols: list[str]) -> list[str]:
        rows = {
            "OLD": {
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares": 100.0,
                "purchase_lots": [
                    {"buy_date": "2026-07-01", "quantity": 100.0, "cost_price": 10.0}
                ],
            },
            "NEW": {
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares": 100.0,
                "purchase_lots": [
                    {"buy_date": "2026-07-20", "quantity": 100.0, "cost_price": 11.0}
                ],
            },
            "UNKNOWN": {
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares": 100.0,
            },
            "TREND": {
                "owner_trader": "trend",
                "seat_id": "trend",
                "shares": 100.0,
                "purchase_lots": [
                    {"buy_date": "2026-06-01", "quantity": 100.0, "cost_price": 9.0}
                ],
            },
        }
        snapshot_positions = {symbol: rows[symbol] for symbol in position_symbols}
        ledger = svc.build_from_snapshot(
            as_of_date="2026-08-04",
            snapshot={"cash": 0.0, "positions": snapshot_positions},
        )
        seats = _require_object(ledger.get("seats"))
        stable = _require_object(seats.get("stable"))
        return list(_require_object(stable.get("positions")))

    assert _build(["TREND", "UNKNOWN", "NEW", "OLD"]) == ["OLD", "NEW", "UNKNOWN"]
    assert _build(["OLD", "NEW", "UNKNOWN", "TREND"]) == ["OLD", "NEW", "UNKNOWN"]


def test_build_seat_ledger_ignores_sub_precision_unassigned_cash_residue(tmp_path: Path) -> None:
    svc = SeatLedgerService(paths=SeatLedgerPaths(base_dir=tmp_path / "accounting"))

    ledger = svc.build_from_snapshot(
        as_of_date="2026-08-03",
        snapshot={
            "cash": 200000.00000000003,
            "positions": {},
            "seat_cash_by_id": {
                "stable": 50000.0,
                "trend": 50000.0,
                "opportunistic": 50000.0,
                "explorer": 50000.0,
            },
        },
    )

    seats = _require_object(ledger.get("seats"))
    summary = _require_object(ledger.get("summary"))
    assert set(seats) == {"stable", "trend", "opportunistic", "explorer"}
    assert LEGACY_UNASSIGNED_SEAT not in seats
    assert summary.get("seat_count") == 4


def test_build_seat_ledger_preserves_material_unassigned_cash(tmp_path: Path) -> None:
    svc = SeatLedgerService(paths=SeatLedgerPaths(base_dir=tmp_path / "accounting"))

    ledger = svc.build_from_snapshot(
        as_of_date="2026-08-03",
        snapshot={
            "cash": 200000.01,
            "positions": {},
            "seat_cash_by_id": {
                "stable": 50000.0,
                "trend": 50000.0,
                "opportunistic": 50000.0,
                "explorer": 50000.0,
            },
        },
    )

    seats = _require_object(ledger.get("seats"))
    legacy = _require_object(seats.get(LEGACY_UNASSIGNED_SEAT))
    summary = _require_object(ledger.get("summary"))
    assert abs(float(_require_number(legacy.get("cash"))) - 0.01) < 1e-9
    assert summary.get("seat_count") == 5


def test_build_seat_ledger_marks_missing_market_price_instead_of_using_cost(tmp_path: Path) -> None:
    svc = SeatLedgerService(paths=SeatLedgerPaths(base_dir=tmp_path / "accounting"))

    ledger = svc.build_from_snapshot(
        as_of_date="2025-01-03",
        snapshot={
            "status": "ok",
            "cash": 10000.0,
            "seat_cash_by_id": {"stable": 10000.0},
            "positions": {
                "AAA": {
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "shares": 100.0,
                    "cost_price": 10.0,
                }
            },
        },
    )

    stable = _require_object(_require_object(ledger.get("seats")).get("stable"))
    position = _require_object(_require_object(stable.get("positions")).get("AAA"))
    assert position.get("market_value") is None
    assert position.get("market_value_status") == "missing_price"
    assert stable.get("position_market_value") is None
    assert stable.get("position_market_value_status") == "missing_price"


def test_build_and_persist_does_not_overwrite_newer_seat_ledger_last_with_older_day(tmp_path: Path) -> None:
    paths = SeatLedgerPaths(base_dir=tmp_path / "accounting")
    svc = SeatLedgerService(paths=paths)

    newer = {
        "schema_version": 1,
        "as_of_date": "2026-06-26",
        "status": "ok",
        "seats": {"stable": {"cash": 1.0, "reserved_cash": 0.0, "deployable_cash": 1.0, "positions": {}}},
        "symbol_ownership": {},
        "summary": {
            "facts_only": True,
            "seat_count": 1,
            "owned_symbols": [],
            "shared_symbols": [],
            "legacy_unassigned_symbols": [],
            "owner_assignment_method": "snapshot_position_rows_v1",
        },
    }
    paths.last_path.parent.mkdir(parents=True, exist_ok=True)
    paths.last_path.write_text(json.dumps(newer, ensure_ascii=False, indent=2), encoding="utf-8")

    older = svc.build_and_persist_from_snapshot(
        as_of_date="2026-06-08",
        snapshot={
            "status": "ok",
            "cash": 100000.0,
            "positions": {},
            "seat_cash_by_id": {"stable": 45000.0, "trend": 45000.0, "opportunistic": 45000.0, "explorer": 45000.0},
        },
    )

    last = json.loads(paths.last_path.read_text(encoding="utf-8"))
    history = json.loads(paths.history_path(as_of_date="2026-06-08").read_text(encoding="utf-8"))

    assert last["as_of_date"] == "2026-06-26"
    assert history["as_of_date"] == "2026-06-08"
    assert older["as_of_date"] == "2026-06-08"
