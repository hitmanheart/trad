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
from zservices.accounting.seat_ledger_service import SeatLedgerPaths, SeatLedgerService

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
    if output_root.exists():
        existing_snapshot_path = _snapshot_history_dir(output_root) / f"{first_day}_account_snapshot.json"
        existing_snapshot = _read_json_dict(existing_snapshot_path)
        existing_evidence = _dict_or_empty(existing_snapshot.get("evidence"))
        expected_seed_path = str(source_path).replace("\\", "/")
        existing_seed_path = str(existing_evidence.get("seed_account_snapshot_path") or "").replace("\\", "/")
        seat_ledger_path = output_root / "seat_ledger_history" / f"{first_day}_seat_ledger.json"
        is_matching_seed = (
            str(existing_snapshot.get("status") or "").strip().lower() == "ok"
            and str(existing_evidence.get("source") or "")
            == "production_aligned_replay.rolling_research_initial_seed_v1"
            and existing_seed_path == expected_seed_path
            and _float_or_zero(existing_snapshot.get("cash")) == initial_cash
            and _float_or_zero(existing_snapshot.get("current_portfolio_value")) == initial_value
            and seat_ledger_path.exists()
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
    seed_snapshot["evidence"] = evidence
    _write_json_atomic(history_dir / f"{first_day}_account_snapshot.json", seed_snapshot)
    _write_json_atomic(
        output_root / "account_epoch.json",
        {
            "schema_version": 1,
            "epoch_id": f"research_formal_current_{str(first_day).replace('-', '')}",
            "reset_at": f"{first_day}T00:00:00+08:00",
            "initial_capital": float(initial_value),
            "source": "production_aligned_replay.rolling_research_initial_seed_v1",
            "research_only": True,
        },
    )
    seat_ledger_service = SeatLedgerService(paths=SeatLedgerPaths(base_dir=output_root))
    seat_ledger = seat_ledger_service.build_and_persist_from_snapshot(
        as_of_date=str(first_day),
        snapshot=seed_snapshot,
    )
    seed_snapshot["seat_ledger_path"] = str(
        seat_ledger_service.paths.history_path(as_of_date=str(first_day)).as_posix()
    )
    seed_snapshot["seat_ownership_summary"] = _dict_or_empty(seat_ledger.get("summary"))
    _write_json_atomic(history_dir / f"{first_day}_account_snapshot.json", seed_snapshot)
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
    ledger_path = account_root / "seat_ledger_history" / f"{as_of_date}_seat_ledger.json"
    ledger = _read_json_dict(ledger_path)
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
        "seat_ledger": {
            "path": str(ledger_path).replace("\\", "/"),
            "summary": _dict_or_empty(ledger.get("summary")),
        },
        "seat_ownership_summary": _dict_or_empty(ledger.get("summary")),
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
    seat_cash = {
        str(seat_id): _float_or_zero(value)
        for seat_id, value in _dict_or_empty(prior_snapshot.get("seat_cash_by_id")).items()
    }
    positions = {
        str(symbol): _float_or_zero(_dict_or_empty(row).get("shares"))
        for symbol, row in _dict_or_empty(prior_snapshot.get("positions")).items()
    }
    seat_positions: dict[str, dict[str, float]] = {}
    for symbol, row in _dict_or_empty(prior_snapshot.get("positions")).items():
        position_row = _dict_or_empty(row)
        for holding_raw in position_row.get("seat_holdings", []):
            holding = _dict_or_empty(holding_raw)
            seat_id = str(holding.get("seat_id") or holding.get("owner_trader") or "").strip()
            shares = _float_or_zero(holding.get("shares_total"))
            if seat_id and shares > 0.0:
                seat_positions.setdefault(seat_id, {})[str(symbol)] = float(shares)
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=account_root))
    appended = 0
    blocked_buy = 0
    skipped_sell = 0
    for trader_type in trader_types:
        if str(trader_type) == "default":
            continue
        plan_payload = _read_json_dict(prior_plan_day_root / f"trading_plan_{trader_type}.json")
        trading_plan = _dict_or_empty(plan_payload.get("trading_plan"))
        orders = trading_plan.get("orders")
        if not isinstance(orders, list):
            continue
        for index, row in enumerate(orders):
            if not isinstance(row, dict):
                continue
            symbol = str(row.get("symbol") or "").strip()
            side = str(row.get("action") or row.get("action_type") or "").strip().lower()
            seat_id = str(row.get("seat_id") or row.get("owner_trader") or trader_type).strip()
            quantity = _float_or_zero(row.get("quantity"))
            price = _float_or_zero(row.get("price"))
            fees = _float_or_zero(row.get("transaction_cost_estimate") or row.get("fees"))
            if not symbol or side not in {"buy", "sell"} or quantity <= 0.0 or price <= 0.0:
                continue
            gross = float(quantity * price)
            if side == "buy":
                if seat_cash.get(seat_id, 0.0) + 1e-6 < gross + fees:
                    blocked_buy += 1
                    continue
                seat_cash[seat_id] = float(seat_cash.get(seat_id, 0.0) - gross - fees)
                positions[symbol] = float(positions.get(symbol, 0.0) + quantity)
                seat_positions.setdefault(seat_id, {})[symbol] = float(
                    seat_positions.get(seat_id, {}).get(symbol, 0.0) + quantity
                )
            else:
                seat_held = float(seat_positions.get(seat_id, {}).get(symbol, 0.0))
                executed_quantity = min(float(quantity), max(0.0, seat_held))
                if executed_quantity <= 0.0:
                    skipped_sell += 1
                    continue
                quantity = float(executed_quantity)
                gross = float(quantity * price)
                positions[symbol] = float(max(0.0, float(positions.get(symbol, 0.0)) - quantity))
                seat_positions.setdefault(seat_id, {})[symbol] = float(
                    max(0.0, seat_held - quantity)
                )
                seat_cash[seat_id] = float(seat_cash.get(seat_id, 0.0) + gross - fees)
            ledger.append_event(
                {
                    "event_id": f"rolling_replay_{execution_date}_{trader_type}_{index}_{symbol}_{side}",
                    "event_time": f"{execution_date}T09:30:00+08:00",
                    "type": "fill",
                    "payload": {
                        "symbol": symbol,
                        "side": side,
                        "quantity": float(quantity),
                        "price": float(price),
                        "fees_total": float(fees),
                        "owner_trader": seat_id,
                        "seat_id": seat_id,
                        "policy_scope": "seat",
                    },
                }
            )
            appended += 1

    snapshot_service = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=account_root),
        seat_ledger_paths=SeatLedgerPaths(base_dir=account_root),
    )
    account_config = snapshot_service.try_build_account_config(as_of_date=str(execution_date))
    if not isinstance(account_config, dict):
        raise ValueError("rolling_research_account_next_snapshot_not_ready")
    next_account_config = dict(account_config)
    # The snapshot service owns balance/position facts, while this replay lane owns
    # the recovery-history boundary consumed by reentry governance.
    next_account_config["account_recovery_evidence_history_dir"] = str(
        _snapshot_history_dir(account_root)
    ).replace("\\", "/")
    return next_account_config, {
        "execution_date": str(execution_date),
        "appended_fill_count": int(appended),
        "blocked_buy_count": int(blocked_buy),
        "skipped_sell_count": int(skipped_sell),
        "facts_only": True,
    }


__all__ = [
    "append_prior_plan_fills_and_build_next_account_config",
    "build_account_config_from_rolling_snapshot",
    "inspect_static_research_seed_account_root",
    "prepare_rolling_research_account",
]
