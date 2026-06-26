#!/usr/bin/env python3
"""
文件路径：tools/checks/accounting_health_check.py
文件名：accounting_health_check.py
文件职责：只读检查正式 accounting 账本、账户快照与 reset 初始资金的一致性，防止现金/总资产/持仓市值再次异常。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

JsonObject = dict[str, Any]
TOLERANCE = 0.05


def _read_json(path: Path) -> JsonObject:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _read_jsonl(path: Path) -> list[JsonObject]:
    rows: list[JsonObject] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            rows.append({"_invalid_jsonl": True})
            continue
        rows.append(raw if isinstance(raw, dict) else {"_invalid_jsonl": True})
    return rows


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        if not isinstance(value, (str, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _parse_date_text(value: object) -> str:
    return str(value or "").strip()[:10]


def _official_physical_signature(event: JsonObject) -> str:
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    return "|".join(
        [
            str(payload.get("source_scope") or ""),
            str(payload.get("source_epoch_id") or ""),
            str(event.get("event_time") or ""),
            str(payload.get("symbol") or ""),
            str(payload.get("side") or ""),
            f"{_to_float(payload.get('quantity')):.8f}",
            f"{_to_float(payload.get('price')):.8f}",
            str(payload.get("owner_trader") or ""),
            str(payload.get("seat_id") or ""),
        ]
    )


def _find_duplicate_official_fills(events: list[JsonObject]) -> list[JsonObject]:
    seen: dict[str, JsonObject] = {}
    duplicates: list[JsonObject] = []
    for event in events:
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if str(payload.get("source_scope") or "") != "official_team_plan":
            continue
        signature = _official_physical_signature(event)
        if signature in seen:
            duplicates.append(
                {
                    "event_id": event.get("event_id"),
                    "first_event_id": seen[signature].get("event_id"),
                    "event_time": event.get("event_time"),
                    "symbol": payload.get("symbol"),
                    "side": payload.get("side"),
                    "quantity": payload.get("quantity"),
                    "price": payload.get("price"),
                    "source_plan_identity": payload.get("source_plan_identity"),
                }
            )
        else:
            seen[signature] = event
    return duplicates


def _holding_value_from_snapshot(snapshot: JsonObject) -> float:
    positions = snapshot.get("positions") if isinstance(snapshot.get("positions"), dict) else {}
    evidence = snapshot.get("evidence") if isinstance(snapshot.get("evidence"), dict) else {}
    prices = evidence.get("prices_used") if isinstance(evidence.get("prices_used"), dict) else {}
    holding_value = 0.0
    for symbol, row in positions.items():
        if not isinstance(row, dict):
            continue
        shares = _to_float(row.get("shares"))
        price = _to_float(prices.get(str(symbol)))
        if shares > 0.0 and price > 0.0:
            holding_value += shares * price
    return float(holding_value)


def build_accounting_health_report(root: Path) -> JsonObject:
    accounting_dir = root / "runtime_data" / "accounting"
    snapshot_path = accounting_dir / "account_snapshot_last.json"
    epoch_path = accounting_dir / "account_epoch.json"
    events_path = accounting_dir / "account_events.jsonl"
    seat_ledger_path = accounting_dir / "seat_ledger_last.json"

    snapshot = _read_json(snapshot_path)
    epoch = _read_json(epoch_path)
    events = _read_jsonl(events_path)
    seat_ledger = _read_json(seat_ledger_path)

    failures: list[str] = []
    warnings: list[str] = []
    status = str(snapshot.get("status") or "").strip().lower()
    cash = _to_float(snapshot.get("cash"))
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    derived_holding = float(total_value - cash)
    priced_holding = _holding_value_from_snapshot(snapshot)
    duplicates = _find_duplicate_official_fills(events)

    if not snapshot:
        failures.append("account_snapshot_last_missing_or_invalid")
    elif status != "ok":
        failures.append(f"account_snapshot_status_not_ok:{status or 'missing'}")

    if events and any(bool(row.get("_invalid_jsonl")) for row in events):
        failures.append("account_events_jsonl_invalid")

    if cash < -TOLERANCE:
        failures.append("cash_negative")

    if total_value < -TOLERANCE:
        failures.append("current_portfolio_value_negative")

    if abs(float(derived_holding - priced_holding)) > TOLERANCE:
        failures.append("holding_value_mismatch")

    if duplicates:
        failures.append("duplicate_official_physical_fills")

    seats = seat_ledger.get("seats") if isinstance(seat_ledger.get("seats"), dict) else {}
    missing_formal_seats = [
        str(seat_id)
        for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        if str(seat_id) not in seats
    ]
    if missing_formal_seats:
        failures.append("seat_ledger_formal_named_seats_missing:" + ",".join(missing_formal_seats))

    epoch_initial_capital = _to_float(epoch.get("initial_capital"))
    epoch_reset_at = _parse_date_text(epoch.get("reset_at"))
    snapshot_as_of = _parse_date_text(snapshot.get("as_of_date"))
    evidence = snapshot.get("evidence") if isinstance(snapshot.get("evidence"), dict) else {}
    seed = evidence.get("account_epoch_initial_capital_seed") if isinstance(evidence.get("account_epoch_initial_capital_seed"), dict) else {}
    if epoch_initial_capital > 0.0 and epoch_reset_at and snapshot_as_of >= epoch_reset_at:
        if not isinstance(seed, dict) or _to_float(seed.get("initial_capital")) <= 0.0:
            failures.append("account_epoch_initial_capital_seed_missing")
        elif abs(_to_float(seed.get("initial_capital")) - epoch_initial_capital) > TOLERANCE:
            failures.append("account_epoch_initial_capital_seed_mismatch")
        seat_cash_by_id = snapshot.get("seat_cash_by_id")
        if total_value > TOLERANCE and not isinstance(seat_cash_by_id, dict):
            failures.append("account_snapshot_seat_cash_by_id_missing")

    if not events:
        warnings.append("account_events_empty")

    return {
        "status": "ok" if not failures else "fail",
        "failures": failures,
        "warnings": warnings,
        "paths": {
            "snapshot": snapshot_path.as_posix(),
            "epoch": epoch_path.as_posix(),
            "events": events_path.as_posix(),
            "seat_ledger": seat_ledger_path.as_posix(),
        },
        "summary": {
            "as_of_date": snapshot.get("as_of_date"),
            "cash": cash,
            "current_portfolio_value": total_value,
            "derived_holding_value": derived_holding,
            "priced_holding_value": priced_holding,
            "event_count": len([row for row in events if not row.get("_invalid_jsonl")]),
            "duplicate_official_physical_fill_count": len(duplicates),
            "epoch_initial_capital": epoch_initial_capital,
            "seat_ledger_seat_count": len(seats),
            "seat_ledger_formal_missing_count": len(missing_formal_seats),
            "account_snapshot_has_seat_cash_by_id": isinstance(snapshot.get("seat_cash_by_id"), dict),
        },
        "duplicates": duplicates[:20],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only accounting health check")
    parser.add_argument("--root", default=".", help="Repository root")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    args = parser.parse_args(argv)

    report = build_accounting_health_report(Path(str(args.root)))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        summary = report["summary"]
        print(
            "status={status} cash={cash:.2f} total={total:.2f} holding={holding:.2f} "
            "duplicates={duplicates}".format(
                status=report["status"],
                cash=float(summary["cash"]),
                total=float(summary["current_portfolio_value"]),
                holding=float(summary["derived_holding_value"]),
                duplicates=int(summary["duplicate_official_physical_fill_count"]),
            )
        )
        if report["failures"]:
            print("failures=" + ",".join(str(item) for item in report["failures"]))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
