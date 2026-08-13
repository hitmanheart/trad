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
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.named_seat_order_execution import execute_named_seat_orders_at_open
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


def _slot(signature: tuple[str, str, str, float, float, str]) -> tuple[str, str, str, str]:
    return signature[0], signature[1], signature[2], signature[5]


def _plan_proof(plan_path: Path, events: Sequence[Mapping[str, object]]) -> dict[str, object]:
    sha256 = _sha(plan_path)
    bound_hashes = {
        str(_obj(event.get("payload")).get("source_plan_sha256") or "")
        for event in events
        if str(_obj(event.get("payload")).get("source_plan_sha256") or "")
    }
    bound_hashes.discard("")
    if sha256 in bound_hashes:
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
        "reason": "legacy_events_have_no_plan_hash",
        "plan_mtime": plan_path.stat().st_mtime,
    }


def audit(*, start_date: str, end_date: str, plan_root: Path, account_root: Path) -> dict[str, object]:
    epoch = _read(account_root / "account_epoch.json")
    events_path = account_root / "account_events.jsonl"
    events: list[dict[str, object]] = []
    if events_path.exists():
        for raw in events_path.read_text(encoding="utf-8").splitlines():
            if raw.strip():
                value = json.loads(raw)
                if isinstance(value, dict):
                    events.append(dict(value))
    by_day: dict[str, list[dict[str, object]]] = {}
    for event in events:
        by_day.setdefault(str(event.get("event_time") or "")[:10], []).append(event)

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
        snapshot_path = account_root / "account_snapshot_history" / f"{plan_date}_account_snapshot.json"
        try:
            snapshot = _read(snapshot_path)
            if str(snapshot.get("status") or "").lower() != "ok":
                raise RuntimeError("snapshot_not_ok")
            commission, slippage = _cost(plan)
            execution = execute_named_seat_orders_at_open(
                prior_snapshot=snapshot,
                orders=[dict(item) for item in orders if isinstance(item, dict)],
                plan_date=plan_date,
                execution_date=execution_date,
                commission=commission,
                slippage=slippage,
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
        fills_raw = execution.get("fills")
        fills = fills_raw if isinstance(fills_raw, list) else []
        expected = [
            _event_signature(
                {"event_time": f"{execution_date}T09:30:00", "payload": fill}
            )
            for fill in fills
            if isinstance(fill, dict)
        ]
        actual = [_event_signature(event) for event in by_day.get(execution_date, []) if str(event.get("type") or "") == "fill"]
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
        proof = _plan_proof(plan_path, by_day.get(execution_date, []))
        repair_eligible = bool(differences) and bool(proof.get("repair_safe"))
        row.update({
            "status": "matched" if not differences else "mismatch",
            "plan_path": plan_path.as_posix(),
            "plan_sha256": _sha(plan_path),
            "expected_fill_count": len(expected),
            "actual_fill_count": len(actual),
            "missing_fill": [list(sig) for sig in missing],
            "unexpected_fill": [list(sig) for sig in unexpected],
            "exact_match_count": len(exact_matches),
            "same_order_value_mismatch": same_slot_value_mismatches,
            "difference_types": differences,
            "plan_proof": proof,
            "repair_eligible": repair_eligible,
            "repair_eligibility_reason": (
                "plan_identity_proven_and_difference_reproducible"
                if repair_eligible
                else str(proof.get("reason") or "no_difference")
            ),
            "order_count": len(orders),
        })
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
