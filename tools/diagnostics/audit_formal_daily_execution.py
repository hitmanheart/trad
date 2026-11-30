"""
文件路径：tools/diagnostics/audit_formal_daily_execution.py
文件名：audit_formal_daily_execution.py
文件职责：只读逐日审计正式 final 计划、正式账户快照与正式事件账本的一致性。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

from zservices.accounting.account_ledger import AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
    NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
    _build_execution_input_identity,
    _normalise_execution_market_snapshot,
    _parse_execution_orders,
    execute_named_seat_orders_at_open,
    formal_open_timing_reason,
    interpret_execution_input_identity,
    validate_formal_settlement_only_receipt,
)
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path


def _obj(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, dict) else {}


def _read(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid_json:{path.as_posix()}") from exc
    if not isinstance(value, dict):
        raise RuntimeError(f"json_not_object:{path.as_posix()}")
    return dict(value)


def _f(value: object) -> float:
    if not isinstance(value, (str, int, float)):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _previous_day(day: str) -> str:
    target = date.fromisoformat(day)
    result = get_calendar_service().get_trading_days(
        (target - timedelta(days=20)).isoformat(), target.isoformat()
    )
    days = sorted(str(item) for item in result.trading_days if str(item) < day)
    if not days:
        raise RuntimeError(f"previous_trading_day_missing:{day}")
    return days[-1]


def _cost(plan: Mapping[str, object]) -> tuple[float, float]:
    model = _obj(_obj(plan.get("plan_metadata")).get("cost_model"))
    model_id = str(model.get("model_id") or "").strip()
    if not model_id:
        raise ValueError("formal_daily_execution_cost_model_id_missing")
    commission_raw = model.get("commission")
    slippage_raw = model.get("slippage")
    if not isinstance(commission_raw, (str, int, float)) or not isinstance(
        slippage_raw, (str, int, float)
    ):
        raise ValueError("formal_daily_execution_cost_model_values_invalid")
    try:
        commission = float(commission_raw)
        slippage = float(slippage_raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("formal_daily_execution_cost_model_values_invalid") from exc
    if not all(value >= 0.0 and math.isfinite(value) for value in (commission, slippage)):
        raise ValueError("formal_daily_execution_cost_model_values_invalid")
    return commission, slippage


def _is_pending_market_data_error(*, error: str, execution_date: str) -> bool:
    today = datetime.now().astimezone().date().isoformat()
    return execution_date >= today and (
        "named_seat_execution_open_missing:" in error
        or "named_seat_execution_market_snapshot_missing:" in error
    )


def _event_signature(event: Mapping[str, object]) -> tuple[str, str, str, float, float, str]:
    p = _obj(event.get("payload"))
    return (
        str(event.get("event_time") or "")[:10],
        str(p.get("symbol") or ""),
        str(p.get("side") or "").lower(),
        _f(p.get("quantity")),
        _f(p.get("price")),
        str(p.get("seat_id") or p.get("owner_trader") or ""),
    )


def _event_fee(event: Mapping[str, object]) -> float | None:
    value = _obj(event.get("payload")).get("fees_total")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        fee = float(value)
    except OverflowError:
        return None
    return fee if math.isfinite(fee) and fee >= 0.0 else None


def _slot(signature: tuple[str, str, str, float, float, str]) -> tuple[str, str, str, str]:
    return signature[0], signature[1], signature[2], signature[5]


def _plan_proof(plan_path: Path, events: Sequence[Mapping[str, object]]) -> dict[str, object]:
    sha256 = _sha(plan_path)
    bound_hashes = {
        str(_obj(event.get("payload")).get("source_plan_sha256") or "")
        for event in events
        if str(_obj(event.get("payload")).get("source_plan_sha256") or "")
    }
    if bound_hashes == {sha256}:
        return {"status": "hash_bound", "repair_safe": True, "reason": "event_plan_hash_matches"}
    if bound_hashes:
        return {
            "status": "hash_conflict",
            "repair_safe": False,
            "reason": "event_plan_hash_differs",
            "event_plan_hashes": sorted(bound_hashes),
        }
    return {
        "status": "unproven_current_file",
        "repair_safe": False,
        "reason": "legacy_events_have_no_plan_hash" if events else "no_execution_events",
        "plan_mtime": plan_path.stat().st_mtime,
    }


def _execution_receipts(
    events: Sequence[Mapping[str, object]], *, epoch_id: str, plan_date: str, execution_date: str,
) -> list[dict[str, object]]:
    if not epoch_id:
        return []
    receipts: list[dict[str, object]] = []
    for event in events:
        if event.get("type") != "execution_receipt":
            continue
        payload = _obj(event.get("payload"))
        if (
            payload.get("source_scope") == "official_team_plan"
            and payload.get("source_epoch_id") == epoch_id
            and payload.get("source_plan_date") == plan_date
            and payload.get("source_execution_date") == execution_date
        ):
            receipts.append(payload)
    return receipts


def _receipt_counts_match(
    receipt: Mapping[str, object], replay_orders: Sequence[object], *, fill_count: int,
) -> bool:
    counts = {
        "fill_count": fill_count,
        "order_count": len(replay_orders),
        "rejected_count": sum(
            str(_obj(order).get("status") or "").upper() == "REJECTED" for order in replay_orders
        ),
    }
    return all(type(receipt.get(key)) is int and receipt.get(key) == count for key, count in counts.items())


def _receipt_identity_valid(
    receipt: Mapping[str, object], *, plan_date: str, execution_date: str,
) -> bool:
    if "execution_input_identity" not in receipt and "execution_market_snapshot" not in receipt:
        return True  # Historical receipt from before frozen execution inputs.
    identity = _obj(receipt.get("execution_input_identity"))
    interpreted = interpret_execution_input_identity(
        identity, expected_plan_date=plan_date, expected_execution_date=execution_date,
    )
    return interpreted.get("status") == "ok" and (
        "order_daily_digest" not in identity
        or interpreted.get("scope") == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2
    )


def _ledger_fill_matches_frozen_receipt(
    event: Mapping[str, object], receipt: Mapping[str, object],
) -> bool:
    payload = _obj(event.get("payload"))
    source = {
        key: receipt.get(key)
        for key in (
            "source_scope",
            "source_epoch_id",
            "source_plan_date",
            "source_execution_date",
            "source_plan_path",
            "source_plan_sha256",
        )
    }
    source["execution_input_digest"] = _obj(receipt.get("execution_input_identity")).get("digest")
    return all(
        isinstance(value, str) and bool(value.strip()) and payload.get(key) == value
        for key, value in source.items()
    )


def _zero_fill_receipt_gap(
    *,
    receipts: Sequence[Mapping[str, object]],
    plan_sha256: str,
    replay_orders: object,
) -> str:
    """Require the append-only completion fact when fills cannot prove execution."""
    if not receipts:
        return "zero_fill_execution_receipt_missing"
    if len(receipts) != 1:
        return "zero_fill_execution_receipt_ambiguous"
    receipt = receipts[0]
    if receipt.get("source_plan_sha256") != plan_sha256:
        return "zero_fill_execution_receipt_plan_mismatch"
    if not isinstance(replay_orders, list):
        return "zero_fill_execution_order_results_missing"
    if not _receipt_counts_match(receipt, replay_orders, fill_count=0):
        return "zero_fill_execution_receipt_count_mismatch"
    return ""


def _execution_lots(snapshot: Mapping[str, object]) -> dict[str, object]:
    lots_by_symbol: dict[str, object] = {}
    for symbol, position in _obj(snapshot.get("positions")).items():
        holdings = _obj(position).get("seat_holdings")
        if not isinstance(holdings, list):
            continue
        lots_by_symbol[symbol] = [
            (holding.get("seat_id"), holding.get("shares_total"), holding.get("purchase_lots"))
            for holding in holdings
            if isinstance(holding, dict)
        ]
    return lots_by_symbol


def _v2_account_inputs_match(
    service: AccountSnapshotService,
    snapshot: Mapping[str, object],
    *,
    plan_date: str,
    epoch_id: str,
) -> bool:
    # An explicit empty price map preserves ledger cash and lots without consulting market data.
    rebuilt = service._try_build_snapshot(as_of_date=plan_date, valuation_prices_by_symbol={})
    has_ledger_state = rebuilt.get("status") == "ok" or rebuilt.get("reasons") == ["missing_local_prices"]
    return (
        has_ledger_state
        and bool(epoch_id)
        and rebuilt.get("epoch_id") == epoch_id
        and snapshot.get("as_of_date") == plan_date
        and all(
            rebuilt.get(key) == snapshot.get(key)
            for key in ("epoch_id", "source_event_count", "source_events_sha256", "seat_cash_by_id")
        )
        and _execution_lots(rebuilt) == _execution_lots(snapshot)
    )


def audit(*, start_date: str, end_date: str, plan_root: Path, account_root: Path) -> dict[str, object]:
    epoch = _read(account_root / "account_epoch.json")
    snapshot_service = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=account_root),
        snapshot_paths=AccountSnapshotPaths(base_dir=account_root),
        timezone="Asia/Shanghai",
    )
    events_path = account_root / "account_events.jsonl"
    events: list[dict[str, object]] = []
    if events_path.exists():
        for raw in events_path.read_text(encoding="utf-8").splitlines():
            if raw.strip():
                value = json.loads(raw)
                if isinstance(value, dict):
                    events.append(dict(value))
    by_day: dict[str, list[dict[str, object]]] = {}
    conflicting_execution_days: set[str] = set()
    for event in events:
        event_day = str(event.get("event_time") or "")[:10]
        by_day.setdefault(event_day, []).append(event)
        if event.get("type") not in {"fill", "execution_receipt"}:
            continue
        payload = _obj(event.get("payload"))
        source_day = payload.get("source_execution_date")
        if (
            payload.get("source_scope") == "official_team_plan"
            and isinstance(source_day, str)
            and source_day
            and source_day != event_day
        ):
            conflicting_execution_days.update((event_day, source_day))

    days = get_calendar_service().get_trading_days(start_date, end_date).trading_days
    daily: list[dict[str, object]] = []
    for execution_date in [str(item) for item in days if start_date <= str(item) <= end_date]:
        plan_date = _previous_day(execution_date)
        plan_dir = plan_root / plan_date
        plan_path = resolve_current_formal_team_plan_path(plan_dir)
        row: dict[str, object] = {
            "plan_date": plan_date,
            "execution_date": execution_date,
            "no_write": True,
            "events_path": events_path.as_posix(),
        }
        if execution_date in conflicting_execution_days:
            row.update({
                "status": "unverifiable",
                "difference_types": ["execution_ledger_event_date_mismatch"],
                "repair_eligible": False,
            })
            daily.append(row)
            continue
        if plan_path is None:
            row.update({"status": "unverifiable", "difference_types": ["plan_missing_or_not_final"]})
            daily.append(row)
            continue
        plan = _read(plan_path)
        orders = _obj(plan.get("trading_plan")).get("orders")
        if not isinstance(orders, list):
            row.update({"status": "unverifiable", "difference_types": ["orders_missing"]})
            daily.append(row)
            continue
        day_events = by_day.get(execution_date, [])
        fill_events = [event for event in day_events if event.get("type") == "fill"]
        plan_sha256 = _sha(plan_path)
        receipts = _execution_receipts(
            day_events,
            epoch_id=str(epoch.get("epoch_id") or ""),
            plan_date=plan_date,
            execution_date=execution_date,
        )
        if any(
            not _receipt_identity_valid(receipt, plan_date=plan_date, execution_date=execution_date)
            for receipt in receipts
        ):
            row.update({
                "status": "unverifiable",
                "difference_types": ["execution_receipt_identity_invalid"],
                "repair_eligible": False,
            })
            daily.append(row)
            continue
        has_frozen_input_fill = any(
            "execution_input_digest" in _obj(event.get("payload")) for event in fill_events
        )
        if has_frozen_input_fill and (
            len(receipts) != 1
            or not _obj(receipts[0].get("execution_input_identity"))
            or not _obj(receipts[0].get("execution_market_snapshot"))
        ):
            # A fill bound to frozen inputs cannot be audited using live data as legacy history.
            row.update({
                "status": "unverifiable",
                "difference_types": ["execution_receipt_frozen_input_unproven"],
                "repair_eligible": False,
            })
            daily.append(row)
            continue
        frozen_receipt = next((receipt for receipt in receipts if "execution_input_identity" in receipt), None)
        receipt_identity = _obj(frozen_receipt.get("execution_input_identity")) if frozen_receipt else {}
        identity_scope = receipt_identity.get("identity_scope")
        v2_receipt = frozen_receipt if identity_scope == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2 else None
        frozen_market = None
        if frozen_receipt is not None:
            frozen_market = _obj(frozen_receipt.get("execution_market_snapshot"))
            if len(receipts) != 1 or frozen_receipt.get("source_plan_sha256") != plan_sha256 or not frozen_market:
                row.update({
                    "status": "unverifiable",
                    "difference_types": ["execution_receipt_frozen_input_unproven"],
                    "repair_eligible": False,
                })
                daily.append(row)
                continue
        snapshot_path = account_root / "account_snapshot_history" / f"{plan_date}_account_snapshot.json"
        v1_reconstructed_identity = None
        settlement_reason = ""
        try:
            if frozen_receipt is not None and "settlement_only_reason" in frozen_receipt:
                settlement_reason = formal_open_timing_reason(plan=plan, execution_date=execution_date)
                validate_formal_settlement_only_receipt(
                    receipt=frozen_receipt, timing_reason=settlement_reason, has_plan_orders=bool(orders),
                )
                if fill_events or v2_receipt is None:
                    raise RuntimeError("formal_daily_execution_settlement_receipt_invalid")
            snapshot = _read(snapshot_path)
            if str(snapshot.get("status") or "").lower() != "ok":
                raise RuntimeError("snapshot_not_ok")
            if v2_receipt is not None and orders and not _v2_account_inputs_match(
                snapshot_service,
                snapshot,
                plan_date=plan_date,
                epoch_id=str(epoch.get("epoch_id") or ""),
            ):
                row.update({
                    "status": "unverifiable",
                    "difference_types": ["execution_prior_account_inputs_mismatch"],
                    "repair_eligible": False,
                })
                daily.append(row)
                continue
            commission, slippage = _cost(plan)
            order_rows = [] if settlement_reason else [dict(item) for item in orders if isinstance(item, dict)]
            if identity_scope == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1 and frozen_market is not None:
                parsed_orders = _parse_execution_orders(order_rows)
                frozen_market = _normalise_execution_market_snapshot(
                    frozen_market,
                    required_symbols=[str(order["symbol"]) for order in parsed_orders],
                    plan_date=plan_date,
                    execution_date=execution_date,
                )
                v1_reconstructed_identity = _build_execution_input_identity(
                    market_snapshot=frozen_market,
                    parsed_orders=parsed_orders,
                    plan_date=plan_date,
                    execution_date=execution_date,
                    commission=commission,
                    slippage=slippage,
                    buy_quantity_contract_version=str(receipt_identity.get("buy_quantity_contract_version") or ""),
                    identity_scope=NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
                )
            execution = execute_named_seat_orders_at_open(
                prior_snapshot=snapshot,
                orders=order_rows,
                plan_date=plan_date,
                execution_date=execution_date,
                commission=commission,
                slippage=slippage,
                execution_market_snapshot=frozen_market,
            )
        except Exception as exc:  # noqa: BLE001 - audit must classify evidence gaps
            error = str(exc)
            if _is_pending_market_data_error(error=error, execution_date=execution_date):
                row.update(
                    {
                        "status": "pending_market_data",
                        "difference_types": ["execution_market_data_not_ready"],
                        "error": error,
                    }
                )
            elif error.startswith("formal_daily_execution_cost_model_"):
                row.update(
                    {
                        "status": "unverifiable",
                        "difference_types": ["plan_cost_model_invalid"],
                        "error": error,
                    }
                )
            else:
                row.update({"status": "blocked", "difference_types": ["execution_replay_error"], "error": error})
            daily.append(row)
            continue
        replay_identity = v1_reconstructed_identity or execution.get("execution_input_identity")
        if frozen_receipt is not None and replay_identity != receipt_identity:
            row.update({
                "status": "unverifiable",
                "difference_types": ["execution_receipt_market_identity_mismatch"],
                "repair_eligible": False,
            })
            daily.append(row)
            continue
        fills_raw = execution.get("fills")
        fills = fills_raw if isinstance(fills_raw, list) else []
        replay_orders = execution.get("orders")
        if frozen_receipt is not None and (
            not isinstance(replay_orders, list)
            or not isinstance(fills_raw, list)
            or not _receipt_counts_match(frozen_receipt, replay_orders, fill_count=len(fills))
        ):
            row.update({
                "status": "unverifiable",
                "difference_types": ["execution_receipt_count_mismatch"],
                "repair_eligible": False,
            })
            daily.append(row)
            continue
        if frozen_receipt is not None and any(
            not _ledger_fill_matches_frozen_receipt(event, frozen_receipt) for event in fill_events
        ):
            row.update({
                "status": "unverifiable",
                "difference_types": ["ledger_fill_identity_mismatch"],
                "repair_eligible": False,
            })
            daily.append(row)
            continue
        expected_events = [
            {"event_time": f"{execution_date}T09:30:00", "payload": fill}
            for fill in fills
            if isinstance(fill, dict)
        ]
        expected = [_event_signature(event) for event in expected_events]
        actual = [_event_signature(event) for event in fill_events]
        fee_drift = False
        exact_with_fee: int | None = None
        if v2_receipt is not None:
            expected_fees = [_event_fee(event) for event in expected_events]
            actual_fees = [_event_fee(event) for event in fill_events]
            if None in expected_fees or None in actual_fees:
                row.update({
                    "status": "unverifiable",
                    "difference_types": ["execution_fill_fee_invalid"],
                    "repair_eligible": False,
                })
                daily.append(row)
                continue
            # Compare individual fills even when two fills share an economic signature.
            exact_before_fees = sum((Counter(expected) & Counter(actual)).values())
            expected_with_fees = Counter(zip(expected, expected_fees, strict=True))
            actual_with_fees = Counter(zip(actual, actual_fees, strict=True))
            exact_with_fee = sum((expected_with_fees & actual_with_fees).values())
            fee_drift = exact_with_fee < exact_before_fees
        actual_remaining = list(actual)
        exact_matches: list[tuple[str, str, str, float, float, str]] = []
        same_slot_value_mismatches: list[dict[str, object]] = []
        missing: list[tuple[str, str, str, float, float, str]] = []
        for expected_sig in expected:
            if expected_sig in actual_remaining:
                actual_remaining.remove(expected_sig)
                exact_matches.append(expected_sig)
                continue
            same_slot = next((sig for sig in actual_remaining if _slot(sig) == _slot(expected_sig)), None)
            if same_slot is not None:
                actual_remaining.remove(same_slot)
                same_slot_value_mismatches.append(
                    {
                        "slot": list(_slot(expected_sig)),
                        "expected_quantity": expected_sig[3],
                        "actual_quantity": same_slot[3],
                        "expected_price": expected_sig[4],
                        "actual_price": same_slot[4],
                    }
                )
                continue
            missing.append(expected_sig)
        unexpected = actual_remaining
        differences: list[str] = []
        if missing:
            differences.append("missing_fill")
        if unexpected:
            differences.append("unexpected_fill")
        if same_slot_value_mismatches:
            quantities_differ = any(
                item["expected_quantity"] != item["actual_quantity"]
                for item in same_slot_value_mismatches
            )
            differences.append(
                "wrong_fill_price_or_quantity" if quantities_differ else "same_order_price_drift"
            )
        if fee_drift:
            differences.append("same_order_fee_drift")
        proof = _plan_proof(plan_path, day_events)
        repair_eligible = (
            bool(differences) and bool(proof.get("repair_safe")) and v2_receipt is not None and not fee_drift
        )
        receipt_gap = ""
        if not differences and not expected:
            receipt_gap = _zero_fill_receipt_gap(
                receipts=receipts,
                plan_sha256=plan_sha256,
                replay_orders=replay_orders,
            )
        repair_reason = receipt_gap or str(proof.get("reason") or "no_difference")
        if repair_eligible:
            repair_reason = "plan_identity_proven_and_difference_reproducible"
        elif fee_drift:
            repair_reason = "same_order_fee_drift_requires_cash_reconciliation"
        elif differences and proof.get("repair_safe"):
            repair_reason = "execution_receipt_frozen_input_unproven"
        status = "unverifiable" if receipt_gap else "mismatch" if differences else "matched"
        row.update({
            "status": status,
            "plan_path": plan_path.as_posix(),
            "plan_sha256": plan_sha256,
            "expected_fill_count": len(expected),
            "actual_fill_count": len(actual),
            "missing_fill": [list(sig) for sig in missing],
            "unexpected_fill": [list(sig) for sig in unexpected],
            "exact_match_count": len(exact_matches) if exact_with_fee is None else exact_with_fee,
            "same_order_value_mismatch": same_slot_value_mismatches,
            "difference_types": [receipt_gap] if receipt_gap else differences,
            "plan_proof": proof,
            "repair_eligible": repair_eligible,
            "repair_eligibility_reason": repair_reason,
            "order_count": len(orders),
        })
        if status == "matched" and settlement_reason:
            row["status"] = "settled_without_execution"
            row["settlement_only_reason"] = settlement_reason
        if status == "matched" and v2_receipt is not None and isinstance(replay_orders, list):
            replayed_rejections = [
                {
                    "order_id": order.get("order_id"),
                    "symbol": order.get("asset_id"),
                    "seat_id": order.get("seat_id"),
                    "side": order.get("side"),
                    "quantity": order.get("quantity"),
                    "reason": _obj(order.get("tags")).get("rejection_reason"),
                }
                for order in replay_orders
                if isinstance(order, dict) and str(order.get("status") or "").upper() == "REJECTED"
            ]
            if replayed_rejections:
                row["replayed_rejections"] = replayed_rejections
        daily.append(row)
    return {
        "audit_version": "formal_daily_execution_audit_v2",
        "generated_at": datetime.now().astimezone().isoformat(),
        "script_path": Path(__file__).as_posix(),
        "script_sha256": _sha(Path(__file__)),
        "no_write": True,
        "epoch": epoch,
        "window": {"start": start_date, "end": end_date},
        "daily": daily,
        "summary": {
            "matched": sum(row.get("status") == "matched" for row in daily),
            "settled_without_execution": sum(row.get("status") == "settled_without_execution" for row in daily),
            "mismatch": sum(row.get("status") == "mismatch" for row in daily),
            "unverifiable": sum(row.get("status") == "unverifiable" for row in daily),
            "blocked": sum(row.get("status") == "blocked" for row in daily),
            "pending_market_data": sum(row.get("status") == "pending_market_data" for row in daily),
            "repair_eligible": sum(bool(row.get("repair_eligible")) for row in daily),
            "plan_identity_unproven": sum(
                _obj(row.get("plan_proof")).get("status") == "unproven_current_file"
                for row in daily
            ),
        },
        "forbidden_writes": {
            "account_events": False,
            "account_snapshot": False,
            "plans_latest_history": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only formal daily execution audit")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--account-root", default="runtime_data/accounting")
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--no-write", action="store_true", required=True)
    args = parser.parse_args()
    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.bootstrap import get_container

    register_di_lifecycle_services(get_container())
    report = audit(
        start_date=args.start_date,
        end_date=args.end_date,
        plan_root=Path(args.plan_root),
        account_root=Path(args.account_root),
    )
    output = Path(args.output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
