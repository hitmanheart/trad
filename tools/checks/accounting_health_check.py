#!/usr/bin/env python3
"""
文件路径：tools/checks/accounting_health_check.py
文件名：accounting_health_check.py
文件职责：只读检查正式 accounting 账本、账户快照与 reset 初始资金的一致性，防止现金/总资产/持仓市值再次异常。
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotPaths,
    AccountSnapshotService,
)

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


def _as_json_object(value: object) -> JsonObject:
    return value if isinstance(value, dict) else {}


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
    payload = _as_json_object(event.get("payload"))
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
        payload = _as_json_object(event.get("payload"))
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


def _find_official_fill_oversells(events: list[JsonObject]) -> list[JsonObject]:
    holdings_by_seat_symbol: dict[tuple[str, str], float] = {}
    oversells: list[JsonObject] = []
    ordered = sorted(
        [event for event in events if isinstance(event, dict)],
        key=lambda event: str(event.get("event_time") or ""),
    )
    for event in ordered:
        payload = _as_json_object(event.get("payload"))
        if str(payload.get("source_scope") or "") != "official_team_plan":
            continue
        seat_id = str(payload.get("seat_id") or payload.get("owner_trader") or "").strip()
        symbol = str(payload.get("symbol") or "").strip()
        side = str(payload.get("side") or "").strip().lower()
        quantity = _to_float(payload.get("quantity"))
        if not seat_id or not symbol or side not in {"buy", "sell"} or quantity <= 0.0:
            continue
        key = (seat_id, symbol)
        current_qty = float(holdings_by_seat_symbol.get(key, 0.0))
        if side == "buy":
            holdings_by_seat_symbol[key] = float(current_qty + quantity)
            continue
        if current_qty + TOLERANCE < quantity:
            oversells.append(
                {
                    "event_id": event.get("event_id"),
                    "event_time": event.get("event_time"),
                    "seat_id": seat_id,
                    "symbol": symbol,
                    "sell_quantity": quantity,
                    "available_before_sell": current_qty,
                    "source_plan_identity": payload.get("source_plan_identity"),
                }
            )
            holdings_by_seat_symbol[key] = 0.0
        else:
            holdings_by_seat_symbol[key] = float(max(0.0, current_qty - quantity))
    return oversells


def _holding_value_from_snapshot(snapshot: JsonObject) -> float:
    positions = _as_json_object(snapshot.get("positions"))
    evidence = _as_json_object(snapshot.get("evidence"))
    prices = _as_json_object(evidence.get("prices_used"))
    holding_value = 0.0
    for symbol, row in positions.items():
        if not isinstance(row, dict):
            continue
        shares = _to_float(row.get("shares"))
        price = _to_float(prices.get(str(symbol)))
        if shares > 0.0 and price > 0.0:
            holding_value += shares * price
    return float(holding_value)


def _recent_snapshot_rows(accounting_dir: Path, *, latest_snapshot: JsonObject, limit: int = 5) -> list[JsonObject]:
    rows: list[JsonObject] = []
    seen_as_of_dates: set[str] = set()

    def _append(row: JsonObject) -> None:
        as_of_date = _parse_date_text(row.get("as_of_date"))
        if not as_of_date or as_of_date in seen_as_of_dates:
            return
        seen_as_of_dates.add(as_of_date)
        rows.append(row)

    if latest_snapshot:
        _append(latest_snapshot)

    history_dir = accounting_dir / "account_snapshot_history"
    if history_dir.exists():
        for path in sorted(history_dir.glob("*_account_snapshot.json"), reverse=True):
            _append(_read_json(path))
            if len(rows) >= limit:
                break
    return rows


def _formal_seat_negative_cash_streaks(
    *,
    accounting_dir: Path,
    latest_snapshot: JsonObject,
) -> dict[str, int]:
    rows = _recent_snapshot_rows(accounting_dir, latest_snapshot=latest_snapshot, limit=5)
    if not rows:
        return {}

    streaks: dict[str, int] = {}
    for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        streak = 0
        for row in rows:
            seat_cash_by_id = _as_json_object(row.get("seat_cash_by_id"))
            if str(seat_id) not in seat_cash_by_id:
                break
            if _to_float(seat_cash_by_id.get(str(seat_id))) < -TOLERANCE:
                streak += 1
                continue
            break
        if streak > 0:
            streaks[str(seat_id)] = int(streak)
    return streaks


def _position_shares(snapshot: JsonObject) -> dict[str, float]:
    positions = _as_json_object(snapshot.get("positions"))
    return {
        str(symbol): _to_float(_as_json_object(row).get("shares"))
        for symbol, row in positions.items()
        if _to_float(_as_json_object(row).get("shares")) > TOLERANCE
    }


def _seat_position_shares(snapshot: JsonObject) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    for seat_id, raw_seat in _as_json_object(snapshot.get("seats")).items():
        positions = _as_json_object(_as_json_object(raw_seat).get("positions"))
        shares = {
            str(symbol): _to_float(_as_json_object(row).get("shares_total"))
            for symbol, row in positions.items()
            if _to_float(_as_json_object(row).get("shares_total")) > TOLERANCE
        }
        if shares:
            result[str(seat_id)] = shares
    return result


def _float_map_differences(
    actual: dict[str, float],
    expected: dict[str, float],
) -> list[JsonObject]:
    differences: list[JsonObject] = []
    for key in sorted(set(actual) | set(expected)):
        actual_value = float(actual.get(key, 0.0))
        expected_value = float(expected.get(key, 0.0))
        if abs(actual_value - expected_value) <= TOLERANCE:
            continue
        differences.append(
            {
                "key": key,
                "actual": actual_value,
                "expected": expected_value,
            }
        )
    return differences


def _nested_float_map_differences(
    actual: dict[str, dict[str, float]],
    expected: dict[str, dict[str, float]],
) -> list[JsonObject]:
    differences: list[JsonObject] = []
    for outer_key in sorted(set(actual) | set(expected)):
        for difference in _float_map_differences(
            actual.get(outer_key, {}),
            expected.get(outer_key, {}),
        ):
            differences.append({"seat_id": outer_key, **difference})
    return differences


def _history_replay_consistency(
    *,
    accounting_dir: Path,
    epoch: JsonObject,
    events: list[JsonObject],
) -> JsonObject:
    history_dir = accounting_dir / "account_snapshot_history"
    reset_at = _parse_date_text(epoch.get("reset_at"))
    initial_capital = _to_float(epoch.get("initial_capital"))
    if not history_dir.exists() or not reset_at or initial_capital <= 0.0:
        return {
            "status": "not_checked",
            "checked_date_count": 0,
            "mismatch_date_count": 0,
            "unverifiable_date_count": 0,
            "mismatches": [],
            "unverifiable": [],
        }

    ledger_paths = AccountLedgerPaths(base_dir=accounting_dir)
    snapshot_paths = AccountSnapshotPaths(base_dir=accounting_dir)
    snapshot_service = AccountSnapshotService(
        ledger=AccountLedger(paths=ledger_paths),
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    effective_event_dates = sorted(
        event_date
        for event in events
        if (event_date := _parse_date_text(event.get("event_time"))) >= reset_at
    )
    first_event_date = effective_event_dates[0] if effective_event_dates else ""

    checked_date_count = 0
    mismatches: list[JsonObject] = []
    unverifiable: list[JsonObject] = []
    for snapshot_path in sorted(history_dir.glob("*_account_snapshot.json")):
        historical = _read_json(snapshot_path)
        as_of_date = _parse_date_text(historical.get("as_of_date"))
        if not as_of_date or as_of_date < reset_at:
            continue

        is_pre_event_seed_day = not first_event_date or as_of_date < first_event_date
        if is_pre_event_seed_day:
            per_seat_cash = float(initial_capital) / float(
                len(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
            )
            replayed: JsonObject = {
                "as_of_date": as_of_date,
                "status": "ok",
                "cash": float(initial_capital),
                "current_portfolio_value": float(initial_capital),
                "positions": {},
                "seat_cash_by_id": {
                    str(seat_id): per_seat_cash
                    for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
                },
                "seat_deployable_cash_by_id": {
                    str(seat_id): per_seat_cash
                    for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
                },
                "evidence": {"prices_used": {}},
            }
            replay_status = "ok"
            replay_reasons: list[str] = []
            replay_is_verifiable = True
        else:
            # Reuse the formal producer's read-only replay path. It may consult
            # local prices, but only cash/quantity/seat facts are compared.
            try:
                replayed = snapshot_service._try_build_snapshot(as_of_date=as_of_date)
            except (KeyError, TypeError, ValueError, OSError) as exc:
                # Legacy archived ledgers may not satisfy the current event
                # schema. Keep the health report read-only and explicit about
                # the missing recovery evidence instead of aborting the audit.
                unverifiable.append(
                    {
                        "as_of_date": as_of_date,
                        "snapshot_path": snapshot_path.as_posix(),
                        "replay_status": "error",
                        "replay_reasons": [
                            "legacy_event_schema_unverifiable",
                            f"{type(exc).__name__}:{exc}",
                        ],
                    }
                )
                continue
            replay_reasons_raw = replayed.get("reasons")
            replay_reasons = (
                [str(item) for item in replay_reasons_raw if str(item)]
                if isinstance(replay_reasons_raw, list)
                else []
            )
            replay_status = str(replayed.get("status") or "").strip().lower()
            valuation_only_reasons = (
                replay_reasons == ["missing_local_prices"]
                or (
                    len(replay_reasons) == 1
                    and replay_reasons[0].startswith("data_manager_missing:")
                )
            )
            replay_is_verifiable = replay_status == "ok" or (
                replay_status == "no_data" and valuation_only_reasons
            )
        if not replay_is_verifiable:
            unverifiable.append(
                {
                    "as_of_date": as_of_date,
                    "snapshot_path": snapshot_path.as_posix(),
                    "replay_status": replay_status or "missing",
                    "replay_reasons": replay_reasons,
                }
            )
            continue

        checked_date_count += 1
        difference: JsonObject = {
            "as_of_date": as_of_date,
            "snapshot_path": snapshot_path.as_posix(),
        }
        if str(historical.get("status") or "").strip().lower() != "ok":
            difference["snapshot_status"] = {
                "actual": str(historical.get("status") or "missing"),
                "expected": "ok",
            }
        if abs(_to_float(historical.get("cash")) - _to_float(replayed.get("cash"))) > TOLERANCE:
            difference["cash"] = {
                "actual": _to_float(historical.get("cash")),
                "expected": _to_float(replayed.get("cash")),
            }
        if is_pre_event_seed_day and abs(
            _to_float(historical.get("current_portfolio_value"))
            - _to_float(replayed.get("current_portfolio_value"))
        ) > TOLERANCE:
            difference["current_portfolio_value"] = {
                "actual": _to_float(historical.get("current_portfolio_value")),
                "expected": _to_float(replayed.get("current_portfolio_value")),
            }
        position_differences = _float_map_differences(
            _position_shares(historical),
            _position_shares(replayed),
        )
        if position_differences:
            difference["position_shares"] = position_differences
        seat_cash_differences = _float_map_differences(
            {
                str(seat_id): _to_float(value)
                for seat_id, value in _as_json_object(
                    historical.get("seat_cash_by_id")
                ).items()
            },
            {
                str(seat_id): _to_float(value)
                for seat_id, value in _as_json_object(
                    replayed.get("seat_cash_by_id")
                ).items()
            },
        )
        if seat_cash_differences:
            difference["seat_cash_by_id"] = seat_cash_differences
        seat_position_differences = _nested_float_map_differences(
            _seat_position_shares(historical),
            _seat_position_shares(replayed),
        )
        if seat_position_differences:
            difference["seat_position_shares"] = seat_position_differences

        if len(difference) > 2:
            mismatches.append(difference)

    return {
        "status": "fail" if mismatches else "ok",
        "checked_date_count": checked_date_count,
        "mismatch_date_count": len(mismatches),
        "unverifiable_date_count": len(unverifiable),
        "mismatches": mismatches[:50],
        "unverifiable": unverifiable[:50],
    }


def build_accounting_health_report(root: Path) -> JsonObject:
    accounting_dir = root / "runtime_data" / "accounting"
    snapshot_path = accounting_dir / "account_snapshot_last.json"
    epoch_path = accounting_dir / "account_epoch.json"
    events_path = accounting_dir / "account_events.jsonl"

    snapshot = _read_json(snapshot_path)
    epoch = _read_json(epoch_path)
    events = _read_jsonl(events_path)

    failures: list[str] = []
    warnings: list[str] = []
    status = str(snapshot.get("status") or "").strip().lower()
    cash = _to_float(snapshot.get("cash"))
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    derived_holding = float(total_value - cash)
    priced_holding = _holding_value_from_snapshot(snapshot)
    duplicates = _find_duplicate_official_fills(events)
    oversells = _find_official_fill_oversells(events)
    event_ids = [str(event.get("event_id") or "").strip() for event in events]
    missing_event_id_count = sum(1 for event_id in event_ids if not event_id)
    duplicate_event_id_count = sum(
        int(count) - 1 for count in Counter(event_id for event_id in event_ids if event_id).values() if count > 1
    )
    snapshot_seat_cash_by_id = _as_json_object(snapshot.get("seat_cash_by_id"))
    formal_seat_cash_total = sum(
        _to_float(snapshot_seat_cash_by_id.get(str(seat_id)))
        for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        if str(seat_id) in snapshot_seat_cash_by_id
    )
    legacy_unassigned_cash = _to_float(snapshot_seat_cash_by_id.get("legacy_unassigned"))
    negative_formal_seat_cash_streaks = _formal_seat_negative_cash_streaks(
        accounting_dir=accounting_dir,
        latest_snapshot=snapshot,
    )
    persistently_negative_formal_seats = {
        str(seat_id): int(streak)
        for seat_id, streak in negative_formal_seat_cash_streaks.items()
        if int(streak) >= 2
    }
    currently_negative_formal_seats = [
        str(seat_id)
        for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        if _to_float(snapshot_seat_cash_by_id.get(str(seat_id))) < -TOLERANCE
    ]
    history_consistency = _history_replay_consistency(
        accounting_dir=accounting_dir,
        epoch=epoch,
        events=events,
    )
    if int(history_consistency.get("unverifiable_date_count") or 0) > 0:
        warnings.append(
            "accounting_history_replay_unverifiable:"
            + str(history_consistency.get("unverifiable_date_count") or 0)
        )
    snapshot_service = AccountSnapshotService(
        ledger=AccountLedger(paths=AccountLedgerPaths(base_dir=accounting_dir)),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    snapshot_provenance_failure = snapshot_service.validate_snapshot_provenance(
        snapshot=snapshot,
        as_of_date=_parse_date_text(snapshot.get("as_of_date")),
        require_provenance=_to_float(snapshot.get("schema_version")) >= 2.0,
    )
    history_provenance_failures: list[str] = []
    history_dir = accounting_dir / "account_snapshot_history"
    if history_dir.exists():
        for history_path in sorted(history_dir.glob("*_account_snapshot.json")):
            historical = _read_json(history_path)
            as_of_date = _parse_date_text(historical.get("as_of_date"))
            failure = snapshot_service.validate_snapshot_provenance(
                snapshot=historical,
                as_of_date=as_of_date,
                require_provenance=_to_float(historical.get("schema_version")) >= 2.0,
            )
            if failure:
                history_provenance_failures.append(f"{as_of_date}:{failure}")

    if not snapshot:
        failures.append("account_snapshot_last_missing_or_invalid")
    elif status != "ok":
        failures.append(f"account_snapshot_status_not_ok:{status or 'missing'}")

    if events and any(bool(row.get("_invalid_jsonl")) for row in events):
        failures.append("account_events_jsonl_invalid")
    if missing_event_id_count:
        failures.append("account_events_event_id_missing")
    if duplicate_event_id_count:
        failures.append("account_events_event_id_duplicate")

    if cash < -TOLERANCE:
        failures.append("cash_negative")

    numeric_values = [cash, total_value, *snapshot_seat_cash_by_id.values()]
    if any(not math.isfinite(_to_float(value)) for value in numeric_values):
        failures.append("account_numeric_non_finite")

    if snapshot_seat_cash_by_id and abs(formal_seat_cash_total + legacy_unassigned_cash - cash) > TOLERANCE:
        failures.append("formal_seat_cash_total_mismatch")

    if total_value < -TOLERANCE:
        failures.append("current_portfolio_value_negative")

    if abs(float(derived_holding - priced_holding)) > TOLERANCE:
        failures.append("holding_value_mismatch")

    if duplicates:
        failures.append("duplicate_official_physical_fills")
    if oversells:
        failures.append("official_fill_oversell_detected")
    if int(history_consistency.get("mismatch_date_count") or 0) > 0:
        failures.append(
            "accounting_history_replay_mismatch:"
            + str(history_consistency.get("mismatch_date_count") or 0)
        )
    if snapshot_provenance_failure:
        failures.append(snapshot_provenance_failure)
    if history_provenance_failures:
        failures.append("accounting_history_snapshot_provenance_mismatch:" + str(len(history_provenance_failures)))

    seats = _as_json_object(snapshot.get("seats"))
    missing_formal_seats = [
        str(seat_id)
        for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        if str(seat_id) not in seats
    ]
    if missing_formal_seats:
        failures.append("account_snapshot_formal_named_seats_missing:" + ",".join(missing_formal_seats))

    if persistently_negative_formal_seats:
        failures.append(
            "formal_seat_cash_persistently_negative:"
            + ",".join(
                f"{seat_id}={streak}"
                for seat_id, streak in sorted(persistently_negative_formal_seats.items())
            )
        )
    elif currently_negative_formal_seats:
        warnings.append(
            "formal_seat_cash_negative:" + ",".join(sorted(currently_negative_formal_seats))
        )

    epoch_initial_capital = _to_float(epoch.get("initial_capital"))
    epoch_reset_at = _parse_date_text(epoch.get("reset_at"))
    snapshot_as_of = _parse_date_text(snapshot.get("as_of_date"))
    evidence = _as_json_object(snapshot.get("evidence"))
    seed = _as_json_object(evidence.get("account_epoch_initial_capital_seed"))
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
        },
        "summary": {
            "as_of_date": snapshot.get("as_of_date"),
            "cash": cash,
            "current_portfolio_value": total_value,
            "derived_holding_value": derived_holding,
            "priced_holding_value": priced_holding,
            "event_count": len([row for row in events if not row.get("_invalid_jsonl")]),
            "missing_event_id_count": missing_event_id_count,
            "duplicate_event_id_count": duplicate_event_id_count,
            "duplicate_official_physical_fill_count": len(duplicates),
            "official_fill_oversell_count": len(oversells),
            "epoch_initial_capital": epoch_initial_capital,
            "account_snapshot_seat_count": len(seats),
            "account_snapshot_formal_missing_count": len(missing_formal_seats),
            "account_snapshot_has_seat_cash_by_id": isinstance(snapshot.get("seat_cash_by_id"), dict),
            "formal_seat_cash_total": formal_seat_cash_total,
            "legacy_unassigned_cash": legacy_unassigned_cash,
            "formal_seat_negative_cash_count": len(currently_negative_formal_seats),
            "formal_seat_persistently_negative_cash_count": len(persistently_negative_formal_seats),
            "history_replay_checked_date_count": int(
                history_consistency.get("checked_date_count") or 0
            ),
            "history_replay_mismatch_date_count": int(
                history_consistency.get("mismatch_date_count") or 0
            ),
            "history_replay_unverifiable_date_count": int(
                history_consistency.get("unverifiable_date_count") or 0
            ),
            "snapshot_provenance_failure": snapshot_provenance_failure,
            "history_snapshot_provenance_failure_count": len(history_provenance_failures),
        },
        "duplicates": duplicates[:20],
        "oversells": oversells[:20],
        "formal_seat_negative_cash_streaks": negative_formal_seat_cash_streaks,
        "history_replay_consistency": history_consistency,
        "history_snapshot_provenance_failures": history_provenance_failures[:50],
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
            "duplicates={duplicates} oversells={oversells}".format(
                status=report["status"],
                cash=float(summary["cash"]),
                total=float(summary["current_portfolio_value"]),
                holding=float(summary["derived_holding_value"]),
                duplicates=int(summary["duplicate_official_physical_fill_count"]),
                oversells=int(summary["official_fill_oversell_count"]),
            )
        )
        if report["failures"]:
            print("failures=" + ",".join(str(item) for item in report["failures"]))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
