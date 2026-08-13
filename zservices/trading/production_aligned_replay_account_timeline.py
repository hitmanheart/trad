"""
文件路径：zservices/trading/production_aligned_replay_account_timeline.py
文件名：production_aligned_replay_account_timeline.py
文件职责：为 research formal-current replay 构建逐日滚动的隔离账户快照，复用正式账本、账户快照与 seat 账本语义。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
from zservices.trading.named_seat_order_execution import execute_named_seat_orders_at_open

JsonDict = dict[str, object]

STATIC_RESEARCH_SEED_SOURCE = "max_position_size_offline_compare.research_initial_cash"


def _read_json_dict(path: Path) -> JsonDict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _float_or_zero(value: object) -> float:
    if not isinstance(value, (int, float, str)):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _snapshot_seats(snapshot: Mapping[str, object]) -> JsonDict:
    seats = _dict_or_empty(snapshot.get("seats"))
    if not seats:
        raise ValueError("account_snapshot_seats_missing")
    return seats


def build_replay_account_seats(snapshot: Mapping[str, object]) -> JsonDict:
    """Project canonical snapshot cash maps into the replay seat view."""
    seats = _dict_or_empty(snapshot.get("seats"))
    if not seats:
        return {}
    seat_cash = _dict_or_empty(snapshot.get("seat_cash_by_id"))
    seat_reserved_cash = _dict_or_empty(snapshot.get("seat_reserved_cash_by_id"))
    seat_deployable_cash = _dict_or_empty(snapshot.get("seat_deployable_cash_by_id"))
    out: JsonDict = {}
    for seat_id, raw_seat in seats.items():
        seat = _dict_or_empty(raw_seat)
        cash = _float_or_zero(seat.get("cash"))
        if "cash" not in seat:
            cash = _float_or_zero(seat_cash.get(str(seat_id)))
        reserved_cash = _float_or_zero(
            seat.get("reserved_cash", seat_reserved_cash.get(str(seat_id)))
        )
        deployable_cash = _float_or_zero(
            seat.get("deployable_cash", seat_deployable_cash.get(str(seat_id)))
        )
        if "deployable_cash" not in seat and str(seat_id) not in seat_deployable_cash:
            deployable_cash = max(0.0, cash - reserved_cash)
        seat["cash"] = float(cash)
        seat["reserved_cash"] = float(reserved_cash)
        seat["deployable_cash"] = float(deployable_cash)
        out[str(seat_id)] = seat
    return out


def _resolve_plan_cost_model(plan_payloads: Sequence[Mapping[str, object]]) -> tuple[float, float]:
    observed: set[tuple[float, float]] = set()
    for payload in plan_payloads:
        metadata = _dict_or_empty(payload.get("plan_metadata"))
        cost_model = _dict_or_empty(metadata.get("cost_model"))
        commission = _float_or_zero(cost_model.get("commission"))
        slippage = _float_or_zero(cost_model.get("slippage"))
        if commission >= 0.0 and slippage >= 0.0 and cost_model:
            observed.add((float(commission), float(slippage)))
    if len(observed) > 1:
        raise ValueError("rolling_research_account_plan_cost_model_mismatch")
    if observed:
        return next(iter(observed))
    from config.unified_config_v2 import get_backtest_config

    config = get_backtest_config()
    return float(config.commission), float(config.slippage)


def _snapshot_history_dir(account_root: Path) -> Path:
    return (
        account_root
        if account_root.name == "account_snapshot_history"
        else account_root / "account_snapshot_history"
    )


def inspect_static_research_seed_account_root(*, account_root: Path) -> JsonDict:
    """Identify a root whose every account snapshot is an empty initial-cash seed."""
    history_dir = _snapshot_history_dir(account_root)
    inspected = 0
    static_seed_count = 0
    for snapshot_path in history_dir.glob("*_account_snapshot.json"):
        snapshot = _read_json_dict(snapshot_path)
        if not snapshot:
            continue
        inspected += 1
        evidence = _dict_or_empty(snapshot.get("evidence"))
        if (
            str(evidence.get("source") or "").strip() == STATIC_RESEARCH_SEED_SOURCE
            and bool(evidence.get("research_only"))
            and bool(evidence.get("not_governed_safe"))
        ):
            static_seed_count += 1
    static_seed_only = inspected > 0 and static_seed_count == inspected
    return {
        "status": "requires_rolling_reconstruction" if static_seed_only else "ok",
        "reason": "static_research_initial_cash_snapshots" if static_seed_only else "ok",
        "account_snapshot_root": str(account_root).replace("\\", "/"),
        "snapshot_history_dir": str(history_dir).replace("\\", "/"),
        "inspected_snapshot_count": int(inspected),
        "static_research_seed_snapshot_count": int(static_seed_count),
        "facts_only": True,
    }


def prepare_rolling_research_account(
    *,
    seed_account_root: Path,
    output_root: Path,
    first_day: str,
) -> JsonDict:
    """Create or safely resume the one-time seed used in a replay lane."""
    source_path = _snapshot_history_dir(seed_account_root) / f"{first_day}_account_snapshot.json"
    source_snapshot = _read_json_dict(source_path)
    if str(source_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_initial_snapshot_missing")
    initial_cash = _float_or_zero(source_snapshot.get("cash"))
    initial_value = _float_or_zero(source_snapshot.get("current_portfolio_value"))
    if initial_cash <= 0.0 or initial_value <= 0.0:
        raise ValueError("rolling_research_account_initial_cash_invalid")
    epoch_id = f"research_formal_current_{str(first_day).replace('-', '')}"
    if output_root.exists():
        existing_snapshot_path = _snapshot_history_dir(output_root) / f"{first_day}_account_snapshot.json"
        existing_snapshot = _read_json_dict(existing_snapshot_path)
        existing_evidence = _dict_or_empty(existing_snapshot.get("evidence"))
        existing_epoch = _read_json_dict(output_root / "account_epoch.json")
        expected_seed_path = str(source_path).replace("\\", "/")
        existing_seed_path = str(existing_evidence.get("seed_account_snapshot_path") or "").replace("\\", "/")
        is_matching_seed = (
            str(existing_snapshot.get("status") or "").strip().lower() == "ok"
            and str(existing_evidence.get("source") or "")
            == "production_aligned_replay.rolling_research_initial_seed_v1"
            and existing_seed_path == expected_seed_path
            and _float_or_zero(existing_snapshot.get("cash")) == initial_cash
            and _float_or_zero(existing_snapshot.get("current_portfolio_value")) == initial_value
            and str(existing_snapshot.get("epoch_id") or "") == epoch_id
            and str(existing_epoch.get("epoch_id") or "") == epoch_id
            and bool(_snapshot_seats(existing_snapshot))
        )
        if not is_matching_seed:
            raise ValueError("rolling_research_account_output_root_incompatible")
        return {
            "status": "ok",
            "account_snapshot_root": str(output_root).replace("\\", "/"),
            "seed_snapshot_path": str(existing_snapshot_path).replace("\\", "/"),
            "initial_cash": float(initial_cash),
            "initial_value": float(initial_value),
            "resumed": True,
            "facts_only": True,
        }

    history_dir = output_root / "account_snapshot_history"
    evidence = _dict_or_empty(source_snapshot.get("evidence"))
    evidence["source"] = "production_aligned_replay.rolling_research_initial_seed_v1"
    evidence["seed_account_snapshot_path"] = str(source_path).replace("\\", "/")
    evidence["seed_account_snapshot_source"] = str(
        _dict_or_empty(source_snapshot.get("evidence")).get("source") or ""
    )
    evidence["research_only"] = True
    evidence["not_governed_safe"] = True
    seed_snapshot = dict(source_snapshot)
    seed_snapshot["as_of_date"] = str(first_day)
    seed_snapshot["epoch_id"] = epoch_id
    seed_snapshot["evidence"] = evidence
    seed_snapshot["seats"] = build_replay_account_seats(source_snapshot)
    if not seed_snapshot["seats"]:
        raise ValueError("account_snapshot_seats_missing")
    _write_json_atomic(history_dir / f"{first_day}_account_snapshot.json", seed_snapshot)
    _write_json_atomic(
        output_root / "account_epoch.json",
        {
            "schema_version": 1,
            "epoch_id": epoch_id,
            "reset_at": f"{first_day}T00:00:00+08:00",
            "initial_capital": float(initial_value),
            "source": "production_aligned_replay.rolling_research_initial_seed_v1",
            "research_only": True,
        },
    )
    return {
        "status": "ok",
        "account_snapshot_root": str(output_root).replace("\\", "/"),
        "seed_snapshot_path": str(history_dir / f"{first_day}_account_snapshot.json").replace("\\", "/"),
        "initial_cash": float(initial_cash),
        "initial_value": float(initial_value),
        "facts_only": True,
    }


def build_account_config_from_rolling_snapshot(*, account_root: Path, as_of_date: str) -> JsonDict:
    """Return the first-day account config without reinterpreting the seed as an event ledger."""
    snapshot_path = _snapshot_history_dir(account_root) / f"{as_of_date}_account_snapshot.json"
    snapshot = _read_json_dict(snapshot_path)
    if str(snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_snapshot_not_ready")
    positions_raw = _dict_or_empty(snapshot.get("positions"))
    positions: JsonDict = {}
    for symbol, row in positions_raw.items():
        if isinstance(row, dict):
            positions[str(symbol)] = dict(row)
    total_value = _float_or_zero(snapshot.get("current_portfolio_value"))
    cash = _float_or_zero(snapshot.get("cash"))
    if total_value <= 0.0 or cash < 0.0:
        raise ValueError("rolling_research_account_snapshot_values_invalid")
    seats = build_replay_account_seats(snapshot)
    if not seats:
        raise ValueError("rolling_research_account_snapshot_seats_missing")
    return {
        "as_of_date": str(as_of_date),
        "timezone": str(snapshot.get("timezone") or "Asia/Shanghai"),
        "source": f"ssot({account_root.as_posix()})",
        "account_recovery_evidence_history_dir": str(_snapshot_history_dir(account_root)).replace("\\", "/"),
        "positions_schema_version": "account_positions_v1",
        "total_value": float(total_value),
        "cash": float(cash),
        "available_cash": float(cash),
        "positions": positions,
        "risk_inputs": {
            "current_portfolio_value": float(total_value),
            "peak_portfolio_value": _float_or_zero(snapshot.get("peak_portfolio_value")),
            "day_start_portfolio_value": _float_or_zero(snapshot.get("day_start_portfolio_value")),
            "intraday_peak_portfolio_value": _float_or_zero(
                snapshot.get("intraday_peak_portfolio_value")
            ),
        },
        "seats": seats,
    }


def append_prior_plan_fills_and_build_next_account_config(
    *,
    account_root: Path,
    prior_plan_day_root: Path,
    prior_snapshot_date: str,
    execution_date: str,
    trader_types: Sequence[str],
) -> tuple[JsonDict, JsonDict]:
    """Apply named-seat canonical orders at T+1 and derive the T+1 account snapshot."""
    prior_snapshot = _read_json_dict(
        _snapshot_history_dir(account_root) / f"{prior_snapshot_date}_account_snapshot.json"
    )
    if str(prior_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_prior_snapshot_missing")
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=account_root))
    plan_payloads: list[JsonDict] = []
    canonical_orders: list[JsonDict] = []
    for trader_type in trader_types:
        if str(trader_type) == "default":
            continue
        plan_payload = _read_json_dict(prior_plan_day_root / f"trading_plan_{trader_type}.json")
        if not plan_payload:
            continue
        plan_payloads.append(plan_payload)
        trading_plan = _dict_or_empty(plan_payload.get("trading_plan"))
        orders = trading_plan.get("orders")
        if not isinstance(orders, list):
            continue
        for row in orders:
            if not isinstance(row, dict):
                continue
            canonical_orders.append(
                {
                    **dict(row),
                    "owner_trader": str(row.get("owner_trader") or trader_type),
                    "seat_id": str(row.get("seat_id") or row.get("owner_trader") or trader_type),
                }
            )

    commission, slippage = _resolve_plan_cost_model(plan_payloads)
    execution = execute_named_seat_orders_at_open(
        prior_snapshot=prior_snapshot,
        orders=canonical_orders,
        plan_date=str(prior_snapshot_date),
        execution_date=str(execution_date),
        commission=float(commission),
        slippage=float(slippage),
    )
    raw_fills = execution.get("fills")
    raw_order_results = execution.get("orders")
    fills = [dict(row) for row in raw_fills if isinstance(row, dict)] if isinstance(raw_fills, list) else []
    order_results = (
        [dict(row) for row in raw_order_results if isinstance(row, dict)]
        if isinstance(raw_order_results, list)
        else []
    )
    for fill in fills:
        ledger.append_event(
            {
                "event_id": str(fill.get("event_id") or ""),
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
                },
            }
        )

    snapshot_service = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=account_root),
    )
    account_config = snapshot_service.try_build_account_config(as_of_date=str(execution_date))
    if not isinstance(account_config, dict):
        raise ValueError("rolling_research_account_next_snapshot_not_ready")
    next_account_config = dict(account_config)
    next_account_config["seats"] = build_replay_account_seats(account_config)
    if not next_account_config["seats"]:
        raise ValueError("rolling_research_account_next_snapshot_seats_missing")
    next_account_config["source"] = f"ssot({account_root.as_posix()})"
    account_snapshot = _dict_or_empty(next_account_config.get("account_snapshot"))
    account_snapshot["source"] = f"ssot({account_root.as_posix()})"
    next_account_config["account_snapshot"] = account_snapshot
    # The canonical snapshot service intentionally keeps deployable cash in its
    # top-level cash maps.  This research lane also needs the enriched per-seat
    # projection on the persisted rolling snapshot so the next day reads the
    # same seat-level contract as the current account config.
    persisted_snapshot_path = _snapshot_history_dir(account_root) / (
        f"{execution_date}_account_snapshot.json"
    )
    persisted_snapshot = _read_json_dict(persisted_snapshot_path)
    if str(persisted_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_next_snapshot_not_persisted")
    persisted_snapshot["seats"] = build_replay_account_seats(account_config)
    _write_json_atomic(persisted_snapshot_path, persisted_snapshot)
    # The snapshot service owns balance/position facts, while this replay lane owns
    # the recovery-history boundary consumed by reentry governance.
    next_account_config["account_recovery_evidence_history_dir"] = str(
        _snapshot_history_dir(account_root)
    ).replace("\\", "/")
    return next_account_config, {
        "execution_date": str(execution_date),
        "execution_semantics": str(execution.get("execution_semantics") or ""),
        "appended_fill_count": int(len(fills)),
        "blocked_buy_count": int(
            sum(
                1
                for row in order_results
                if str(row.get("side") or "").lower() == "buy"
                and str(row.get("status") or "").upper() == "REJECTED"
            )
        ),
        "skipped_sell_count": int(
            sum(
                1
                for row in order_results
                if str(row.get("side") or "").lower() == "sell"
                and str(row.get("status") or "").upper() == "REJECTED"
            )
        ),
        "partial_fill_count": int(
            sum(1 for row in order_results if str(row.get("status") or "").upper() == "PARTIALLY_FILLED")
        ),
        "rejected_order_count": int(
            sum(1 for row in order_results if str(row.get("status") or "").upper() == "REJECTED")
        ),
        "facts_only": True,
    }


__all__ = [
    "append_prior_plan_fills_and_build_next_account_config",
    "build_account_config_from_rolling_snapshot",
    "inspect_static_research_seed_account_root",
    "prepare_rolling_research_account",
]
