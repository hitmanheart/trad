"""
文件路径：zservices/trading/formal_daily_execution_service.py
文件名：formal_daily_execution_service.py
文件职责：以前一交易日正式账户和 final-only 团队计划执行单日 T+1 模拟交易，并幂等写入正式账户事件账本。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION, get_buy_quantity_rule
from zservices.accounting.account_ledger import AccountLedger
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotPaths,
    get_account_snapshot_service,
)
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE,
    NAMED_SEAT_EXECUTION_SEMANTICS,
    _build_execution_input_identity,
    _normalise_execution_market_snapshot,
    build_named_seat_execution_market_snapshot,
    execute_named_seat_orders_at_open,
    formal_open_timing_reason,
    missing_execution_order_limits,
    validate_formal_settlement_only_receipt,
)
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _read_json(path: Path) -> JsonDict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"formal_daily_execution_json_invalid:{path.as_posix()}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"formal_daily_execution_json_not_object:{path.as_posix()}")
    return dict(payload)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _float_or_zero(value: object) -> float:
    if not isinstance(value, (str, int, float)):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _validate_formal_orders(
    *, plan: Mapping[str, object], plan_date: str,
    buy_quantity_contract_version: str = BUY_QUANTITY_CONTRACT_VERSION,
) -> JsonRows:
    if buy_quantity_contract_version not in {"", BUY_QUANTITY_CONTRACT_VERSION}:
        raise ValueError("formal_daily_execution_buy_quantity_contract_unknown")
    metadata = _dict_or_empty(plan.get("plan_metadata"))
    if str(metadata.get("as_of_date") or "") != plan_date:
        raise ValueError(f"formal_daily_execution_plan_date_mismatch:{plan_date}")
    trading_plan = _dict_or_empty(plan.get("trading_plan"))
    orders_raw = trading_plan.get("orders")
    if not isinstance(orders_raw, list):
        raise ValueError(f"formal_daily_execution_orders_missing:{plan_date}")
    formal_seats = {str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}
    orders: JsonRows = []
    for index, raw in enumerate(orders_raw):
        if not isinstance(raw, dict):
            raise ValueError(f"formal_daily_execution_order_not_object:{plan_date}:{index}")
        row = dict(raw)
        symbol = str(row.get("symbol") or row.get("asset_id") or "").strip()
        side = str(row.get("action") or row.get("side") or "").strip().lower()
        owner = str(row.get("owner_trader") or "").strip()
        seat_id = str(row.get("seat_id") or "").strip()
        quantity_raw = row.get("quantity")
        if not isinstance(quantity_raw, (str, int, float)):
            raise ValueError(f"formal_daily_execution_order_quantity_invalid:{plan_date}:{index}")
        try:
            quantity = float(quantity_raw)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"formal_daily_execution_order_quantity_invalid:{plan_date}:{index}") from exc
        if not symbol or side not in {"buy", "sell"}:
            raise ValueError(f"formal_daily_execution_order_identity_invalid:{plan_date}:{index}")
        if not math.isfinite(quantity) or quantity <= 0.0:
            raise ValueError(f"formal_daily_execution_order_quantity_invalid:{plan_date}:{index}")
        if side == "buy":
            valid_buy = (
                get_buy_quantity_rule(symbol).is_valid(quantity)
                if buy_quantity_contract_version else quantity % 100 == 0
            )
            if not valid_buy:
                raise ValueError(f"formal_daily_execution_buy_lot_invalid:{plan_date}:{index}")
        if owner not in formal_seats or seat_id not in formal_seats or owner != seat_id:
            raise ValueError(f"formal_daily_execution_order_seat_invalid:{plan_date}:{index}")
        if row.get("price") is not None:
            price_raw = row.get("price")
            if not isinstance(price_raw, (str, int, float)):
                raise ValueError(f"formal_daily_execution_order_price_invalid:{plan_date}:{index}")
            try:
                planned_price = float(price_raw)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"formal_daily_execution_order_price_invalid:{plan_date}:{index}") from exc
            if not math.isfinite(planned_price) or planned_price <= 0.0:
                raise ValueError(f"formal_daily_execution_order_price_invalid:{plan_date}:{index}")
        row["symbol"] = symbol
        row["side"] = side
        row["quantity"] = quantity
        orders.append(row)
    return orders


def _resolve_previous_trading_day(execution_date: str) -> str:
    execution_day = date.fromisoformat(str(execution_date))
    start = (execution_day - timedelta(days=20)).isoformat()
    result = get_calendar_service().get_trading_days(start, execution_day.isoformat())
    candidates = sorted(
        str(day).strip()
        for day in result.trading_days
        if str(day).strip() and str(day).strip() < execution_day.isoformat()
    )
    if not candidates:
        raise ValueError(f"formal_daily_execution_previous_trading_day_missing:{execution_date}")
    return candidates[-1]


def _resolve_cost_model(plan: Mapping[str, object]) -> tuple[float, float]:
    metadata = _dict_or_empty(plan.get("plan_metadata"))
    cost_model = _dict_or_empty(metadata.get("cost_model"))
    model_id = str(cost_model.get("model_id") or "").strip()
    if not model_id:
        raise ValueError("formal_daily_execution_cost_model_id_missing")
    commission_raw = cost_model.get("commission")
    slippage_raw = cost_model.get("slippage")
    if not isinstance(commission_raw, (str, int, float)) or not isinstance(
        slippage_raw, (str, int, float)
    ):
        raise ValueError("formal_daily_execution_cost_model_values_invalid")
    try:
        commission = float(commission_raw)
        slippage = float(slippage_raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("formal_daily_execution_cost_model_values_invalid") from exc
    if not math.isfinite(commission) or not math.isfinite(slippage) or commission < 0.0 or slippage < 0.0:
        raise ValueError("formal_daily_execution_cost_model_values_invalid")
    return commission, slippage


def _load_epoch() -> JsonDict:
    return _read_json(Path("runtime_data") / "accounting" / "account_epoch.json")


def _assert_ledger_ready_for_incremental_execution(*, ledger: AccountLedger) -> None:
    legacy_official = 0
    for event in ledger.load_events():
        payload = _dict_or_empty(event.get("payload"))
        if str(payload.get("source_scope") or "") != "official_team_plan":
            continue
        if not str(payload.get("source_plan_sha256") or "").strip():
            legacy_official += 1
    if legacy_official:
        raise RuntimeError(
            "formal_daily_execution_history_reconciliation_required:"
            f"legacy_official_fill_count={legacy_official}"
        )


def _assert_plan_identity_is_unchanged(
    *,
    ledger: AccountLedger,
    epoch_id: str,
    plan_date: str,
    execution_date: str,
    plan_sha256: str,
) -> None:
    """Reject a rewritten plan even when its changed hash would create new IDs."""
    hashes: set[str] = set()
    for event in ledger.load_events():
        payload = _dict_or_empty(event.get("payload"))
        if str(payload.get("source_scope") or "") != "official_team_plan":
            continue
        if (
            str(payload.get("source_epoch_id") or "") == epoch_id
            and str(payload.get("source_plan_date") or "") == plan_date
            and str(payload.get("source_execution_date") or "") == execution_date
        ):
            value = str(payload.get("source_plan_sha256") or "").strip()
            if value:
                hashes.add(value)
    if hashes and hashes != {plan_sha256}:
        raise RuntimeError(
            "formal_daily_execution_plan_hash_conflict:"
            f"epoch={epoch_id}:plan_date={plan_date}:execution_date={execution_date}"
        )


def _load_completed_execution_receipt(
    *,
    ledger: AccountLedger,
    epoch_id: str,
    plan_date: str,
    execution_date: str,
    plan_sha256: str,
) -> JsonDict | None:
    found: JsonDict | None = None
    slot_fills: JsonRows = []
    for event in ledger.load_events():
        payload = _dict_or_empty(event.get("payload"))
        if (
            str(payload.get("source_scope") or "") == "official_team_plan"
            and str(payload.get("source_epoch_id") or "") == epoch_id
            and str(payload.get("source_plan_date") or "") == plan_date
            and str(payload.get("source_execution_date") or "") == execution_date
            and str(payload.get("source_plan_sha256") or "") == plan_sha256
        ):
            if event.get("type") == "fill":
                slot_fills.append(payload)
            elif event.get("type") == "execution_receipt":
                if found is not None:
                    raise RuntimeError("formal_daily_execution_receipt_ambiguous")
                found = payload
    if found is None and slot_fills:
        raise RuntimeError("formal_daily_execution_incomplete_slot")
    if found is not None:
        if found.get("fill_count") != len(slot_fills):
            raise RuntimeError("formal_daily_execution_receipt_fill_count_mismatch")
        if "execution_market_snapshot" in found:
            identity = _dict_or_empty(found.get("execution_input_identity"))
            digest = identity.get("digest")
            if not isinstance(digest, str) or not digest or any(
                row.get("execution_input_digest") != digest for row in slot_fills
            ):
                raise RuntimeError("formal_daily_execution_receipt_fill_identity_mismatch")
    return found


def _has_completed_execution_receipt(
    *, ledger: AccountLedger, epoch_id: str, plan_date: str,
    execution_date: str, plan_sha256: str,
) -> bool:
    return _load_completed_execution_receipt(
        ledger=ledger, epoch_id=epoch_id, plan_date=plan_date,
        execution_date=execution_date, plan_sha256=plan_sha256,
    ) is not None


def _frozen_valuation_prices(
    *, market: Mapping[str, object], required_symbols: set[str],
) -> dict[str, float]:
    prices: dict[str, float] = {}
    for symbol, raw in _dict_or_empty(market.get("daily_by_symbol")).items():
        row = _dict_or_empty(raw)
        price = _float_or_zero(row.get("close"))
        if row.get("suspended_without_bar"):
            price = _float_or_zero(row.get("previous_close"))
        if not math.isfinite(price) or price <= 0.0:
            if symbol in required_symbols:
                raise ValueError(f"formal_daily_execution_frozen_valuation_price_missing:{symbol}")
            continue
        prices[symbol] = price
    if required_symbols - prices.keys():
        raise ValueError("formal_daily_execution_frozen_valuation_coverage_missing")
    return prices


def _assert_no_earlier_unexecuted_formal_plan(
    *, ledger: AccountLedger, epoch_id: str, reset_at: str, current_plan_date: str
) -> None:
    completed_plan_dates = {
        str(payload.get("source_plan_date") or "")
        for event in ledger.load_events()
        if event.get("type") == "execution_receipt"
        and isinstance((payload := event.get("payload")), dict)
        and str(payload.get("source_scope") or "") == "official_team_plan"
        and str(payload.get("source_epoch_id") or "") == epoch_id
    }
    plan_root = Path("reports") / "trader_plans"
    missing: list[str] = []
    if plan_root.exists():
        for plan_dir in sorted(path for path in plan_root.iterdir() if path.is_dir()):
            candidate_date = plan_dir.name
            if not (reset_at <= candidate_date < current_plan_date):
                continue
            if resolve_current_formal_team_plan_path(plan_dir) is not None and candidate_date not in completed_plan_dates:
                missing.append(candidate_date)
    if missing:
        raise RuntimeError("formal_daily_execution_earlier_slot_missing:" + ",".join(missing))


def execute_formal_plan_for_date(*, execution_date: str) -> JsonDict:
    """Execute exactly one prior-day final plan against the prior formal snapshot.

    The function is fail-closed. It never reads paper/research account state and
    refuses cutover while legacy official fills have not been reconciled.
    """
    epoch = _load_epoch()
    reset_at = str(epoch.get("reset_at") or "")[:10]
    if reset_at and str(execution_date) <= reset_at:
        return {
            "status": "skipped",
            "reason": "execution_date_not_after_account_epoch",
            "execution_date": str(execution_date),
            "account_epoch_reset_at": reset_at,
        }
    plan_date = _resolve_previous_trading_day(str(execution_date))
    if reset_at and plan_date < reset_at:
        return {
            "status": "skipped",
            "reason": "plan_before_account_epoch",
            "plan_date": plan_date,
            "execution_date": str(execution_date),
        }

    plan_dir = Path("reports") / "trader_plans" / plan_date
    plan_path = resolve_current_formal_team_plan_path(plan_dir)
    if plan_path is None:
        raise RuntimeError(f"formal_daily_execution_final_plan_missing:{plan_date}")
    plan_bytes = plan_path.read_bytes()
    plan_sha256 = hashlib.sha256(plan_bytes).hexdigest()
    try:
        plan_raw = json.loads(plan_bytes)
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"formal_daily_execution_json_invalid:{plan_path.as_posix()}") from exc
    if not isinstance(plan_raw, dict):
        raise ValueError(f"formal_daily_execution_json_not_object:{plan_path.as_posix()}")
    plan: JsonDict = plan_raw
    ledger = AccountLedger()
    epoch_id = str(epoch.get("epoch_id") or "")
    if not epoch_id:
        raise RuntimeError("formal_daily_execution_epoch_id_missing")
    receipt = _load_completed_execution_receipt(
        ledger=ledger, epoch_id=epoch_id, plan_date=plan_date,
        execution_date=str(execution_date), plan_sha256=plan_sha256,
    )
    prior_execution_identity = _dict_or_empty(receipt.get("execution_input_identity")) if receipt is not None else {}
    quantity_version = (
        str(prior_execution_identity.get("buy_quantity_contract_version", ""))
        if receipt is not None else BUY_QUANTITY_CONTRACT_VERSION
    )
    orders = _validate_formal_orders(
        plan=plan, plan_date=plan_date, buy_quantity_contract_version=quantity_version,
    )
    settlement_reason = ""
    if receipt is not None and "settlement_only_reason" in receipt:
        settlement_reason = formal_open_timing_reason(plan=plan, execution_date=str(execution_date))
        validate_formal_settlement_only_receipt(
            receipt=receipt, timing_reason=settlement_reason, has_plan_orders=bool(orders),
        )
    elif receipt is None and orders:
        settlement_reason = formal_open_timing_reason(plan=plan, execution_date=str(execution_date))
    if settlement_reason:
        orders = []
    settlement_fields = {"settlement_only_reason": settlement_reason} if settlement_reason else {}
    snapshot_paths = AccountSnapshotPaths.default()
    if snapshot_paths.snapshot_last_path.exists():
        latest_snapshot = _read_json(snapshot_paths.snapshot_last_path)
        latest_date = str(latest_snapshot.get("as_of_date") or "")
        if latest_date and latest_date > str(execution_date):
            if _has_completed_execution_receipt(
                ledger=ledger,
                epoch_id=epoch_id,
                plan_date=plan_date,
                execution_date=str(execution_date),
                plan_sha256=plan_sha256,
            ):
                return {
                    "status": "skipped",
                    "reason": "formal_execution_slot_already_completed",
                    "plan_date": plan_date,
                    "execution_date": str(execution_date),
                    "latest_account_date": latest_date,
                }
            raise RuntimeError(
                "formal_daily_execution_account_ahead_without_receipt:"
                f"execution_date={execution_date}:latest_account_date={latest_date}"
            )

    _assert_ledger_ready_for_incremental_execution(ledger=ledger)
    _assert_plan_identity_is_unchanged(
        ledger=ledger, epoch_id=epoch_id, plan_date=plan_date,
        execution_date=str(execution_date), plan_sha256=plan_sha256,
    )
    snapshot_service = get_account_snapshot_service()
    if receipt is not None:
        complete_path = snapshot_paths.snapshot_history_path(as_of_date=str(execution_date))
        completed = _read_json(complete_path) if complete_path.is_file() else {}
        if (completed.get("status") == "ok" and snapshot_service.validate_snapshot_provenance(
            snapshot=completed, as_of_date=str(execution_date), require_provenance=True,
        ) is None):
            snapshot_service.publish_latest_snapshot(snapshot=completed)
            return {
                "status": "ok", "plan_date": plan_date,
                "execution_date": str(execution_date), "plan_path": plan_path.as_posix(),
                "plan_sha256": plan_sha256,
                "order_count": receipt["order_count"], "fill_count": receipt["fill_count"],
                "rejected_count": receipt["rejected_count"],
                "account_config": snapshot_service.build_account_config_from_snapshot(
                    snapshot=completed, as_of_date=str(execution_date),
                ),
                **settlement_fields,
                "facts_only": True,
            }
        if not isinstance(receipt.get("execution_market_snapshot"), dict):
            raise RuntimeError("formal_daily_execution_receipt_market_snapshot_missing")
    prior_snapshot = snapshot_service.ensure_history_snapshot_current(as_of_date=plan_date)
    if str(prior_snapshot.get("status") or "").lower() != "ok":
        raise RuntimeError(f"formal_daily_execution_prior_snapshot_not_ready:{plan_date}")
    if not isinstance(prior_snapshot.get("seat_cash_by_id"), dict):
        raise RuntimeError(f"formal_daily_execution_prior_seat_cash_missing:{plan_date}")
    provenance_failure = snapshot_service.validate_snapshot_provenance(
        snapshot=prior_snapshot,
        as_of_date=plan_date,
        require_provenance=True,
    )
    if provenance_failure:
        raise RuntimeError(f"formal_daily_execution_prior_snapshot_{provenance_failure}:{plan_date}")

    _assert_no_earlier_unexecuted_formal_plan(
        ledger=ledger,
        epoch_id=epoch_id,
        reset_at=reset_at,
        current_plan_date=plan_date,
    )
    commission, slippage = _resolve_cost_model(plan)
    holding_symbols = {
        symbol for symbol, raw in _dict_or_empty(prior_snapshot.get("positions")).items()
        if _float_or_zero(_dict_or_empty(raw).get("shares")) > 0.0
    }
    order_symbols = {str(row["symbol"]) for row in orders}
    execution_symbols = sorted(holding_symbols | order_symbols)
    market = _normalise_execution_market_snapshot(
        _dict_or_empty(receipt.get("execution_market_snapshot")) if receipt is not None
        else build_named_seat_execution_market_snapshot(
            symbols=execution_symbols, plan_date=plan_date, execution_date=str(execution_date),
        ),
        required_symbols=execution_symbols, plan_date=plan_date, execution_date=str(execution_date),
    )
    if receipt is None:
        missing_limits = missing_execution_order_limits(order_symbols=order_symbols, market_snapshot=market)
        if missing_limits:
            symbols = ",".join(missing_limits)
            raise RuntimeError(f"formal_daily_execution_order_limits_missing:{execution_date}:{symbols}")

    input_identity = _build_execution_input_identity(
        market_snapshot=market,
        parsed_orders=[{**row, "source_index": index} for index, row in enumerate(orders)],
        plan_date=plan_date, execution_date=str(execution_date),
        commission=commission, slippage=slippage,
        buy_quantity_contract_version=quantity_version,
        identity_scope=(
            str(prior_execution_identity.get("identity_scope") or "")
            if receipt is not None
            else NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE
        ),
    )
    if receipt is not None:
        if (receipt.get("execution_input_identity") != input_identity
                or receipt.get("execution_semantics") != NAMED_SEAT_EXECUTION_SEMANTICS):
            raise RuntimeError("formal_daily_execution_receipt_market_identity_mismatch")
        prices = _frozen_valuation_prices(market=market, required_symbols=holding_symbols)
        restored = snapshot_service.try_build_account_config(
            as_of_date=str(execution_date), valuation_prices_by_symbol=prices,
        )
        if restored is None:
            raise RuntimeError(f"formal_daily_execution_snapshot_materialization_failed:{execution_date}")
        return {
            "status": "ok", "plan_date": plan_date, "execution_date": str(execution_date),
            "plan_path": plan_path.as_posix(), "plan_sha256": plan_sha256,
            "order_count": receipt["order_count"], "fill_count": receipt["fill_count"],
            "rejected_count": receipt["rejected_count"], "account_config": restored,
            **settlement_fields,
            "facts_only": True,
        }
    if settlement_reason:
        execution: JsonDict = {"execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "fills": [], "orders": []}
    else:
        execution = execute_named_seat_orders_at_open(
            prior_snapshot=prior_snapshot,
            orders=orders,
            plan_date=plan_date,
            execution_date=str(execution_date),
            commission=commission,
            slippage=slippage,
            execution_market_snapshot=market,
        )
    fills_raw = execution.get("fills")
    order_results_raw = execution.get("orders")
    fills = [dict(row) for row in fills_raw if isinstance(row, dict)] if isinstance(fills_raw, list) else []
    valuation_prices = _frozen_valuation_prices(
        market=market, required_symbols=holding_symbols | {str(row["symbol"]) for row in fills},
    )
    order_results = (
        [dict(row) for row in order_results_raw if isinstance(row, dict)]
        if isinstance(order_results_raw, list)
        else []
    )
    _assert_plan_identity_is_unchanged(
        ledger=ledger,
        epoch_id=epoch_id,
        plan_date=plan_date,
        execution_date=str(execution_date),
        plan_sha256=plan_sha256,
    )

    ledger_events: list[JsonDict] = []
    for index, fill in enumerate(fills):
        stable_identity = "|".join(
            [epoch_id, plan_date, str(execution_date), plan_sha256, str(fill.get("event_id") or index)]
        )
        event_id = "formal_daily_fill:" + hashlib.sha256(stable_identity.encode()).hexdigest()[:32]
        ledger_events.append(
            {
                "event_id": event_id,
                "event_time": f"{execution_date}T09:30:00+08:00",
                "type": "fill",
                "payload": {
                    "symbol": str(fill.get("symbol") or ""),
                    "side": str(fill.get("side") or ""),
                    "quantity": _float_or_zero(fill.get("quantity")),
                    "price": _float_or_zero(fill.get("price")),
                    "fees_total": _float_or_zero(fill.get("fees_total")),
                    "owner_trader": str(fill.get("owner_trader") or ""),
                    "seat_id": str(fill.get("seat_id") or ""),
                    "policy_scope": "seat",
                    "execution_semantics": str(execution.get("execution_semantics") or ""),
                    "planned_price": _float_or_zero(fill.get("planned_price")),
                    "source_scope": "official_team_plan",
                    "source_epoch_id": epoch_id,
                    "source_plan_date": plan_date,
                    "source_execution_date": str(execution_date),
                    "source_plan_path": plan_path.as_posix(),
                    "source_plan_sha256": plan_sha256,
                    "execution_input_digest": input_identity["digest"],
                },
            }
        )

    receipt_identity = "|".join([epoch_id, plan_date, str(execution_date)])
    receipt_event_id = "formal_daily_execution_receipt:" + hashlib.sha256(
        receipt_identity.encode()
    ).hexdigest()[:32]
    rejected_count = sum(
        1 for row in order_results if str(row.get("status") or "").upper() == "REJECTED"
    )
    ledger_events.append(
        {
            "event_id": receipt_event_id,
            "event_time": f"{execution_date}T09:30:00+08:00",
            "type": "execution_receipt",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": epoch_id,
                "source_plan_date": plan_date,
                "source_execution_date": str(execution_date),
                "source_plan_path": plan_path.as_posix(),
                "source_plan_sha256": plan_sha256,
                "execution_semantics": str(execution.get("execution_semantics") or ""),
                "execution_input_identity": input_identity,
                "execution_market_snapshot": market,
                "order_count": len(order_results),
                "fill_count": len(fills),
                "rejected_count": rejected_count,
                **settlement_fields,
            },
        }
    )
    if hashlib.sha256(plan_path.read_bytes()).hexdigest() != plan_sha256:
        raise RuntimeError("formal_daily_execution_final_plan_changed")
    ledger.append_events_atomically(ledger_events)

    account_config = get_account_snapshot_service().try_build_account_config(
        as_of_date=str(execution_date),
        valuation_prices_by_symbol=valuation_prices,
    )
    if not isinstance(account_config, dict):
        raise RuntimeError(f"formal_daily_execution_snapshot_materialization_failed:{execution_date}")
    return {
        "status": "ok",
        "plan_date": plan_date,
        "execution_date": str(execution_date),
        "plan_path": plan_path.as_posix(),
        "plan_sha256": plan_sha256,
        "order_count": len(order_results),
        "fill_count": len(fills),
        "rejected_count": rejected_count,
        "account_config": account_config,
        **settlement_fields,
        "facts_only": True,
    }


__all__ = ["execute_formal_plan_for_date"]
