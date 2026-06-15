"""
文件路径：zservices/trading/trading_plan_backfill_service.py
文件名：trading_plan_backfill_service.py
文件职责：
- 复用正式交易计划主链，为离线评估/周度证据补齐缺失的 trader plan SSOT；
- 只补缺口，不覆盖既有历史计划，避免破坏真实证据。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date

DEFAULT_BACKFILL_TRADER_TYPES: tuple[str, ...] = (
    "default",
    "stable",
    "trend",
    "opportunistic",
    "explorer",
)


def _parse_iso_date(value: str) -> date:
    return date.fromisoformat(str(value))


def _detect_latest_day_under(plan_root: Path) -> date:
    if not plan_root.exists():
        raise RuntimeError(f"plan_root not found: {plan_root}")
    latest: date | None = None
    for child in plan_root.iterdir():
        if not child.is_dir():
            continue
        try:
            day = _parse_iso_date(child.name)
        except ValueError:
            continue
        if latest is None or day > latest:
            latest = day
    if latest is None:
        raise RuntimeError(f"no day directories found under: {plan_root}")
    return latest


def plan_path_for(*, plan_root: Path, as_of: date, trader_type: str) -> Path:
    day_dir = plan_root / as_of.isoformat()
    if str(trader_type) == "default":
        return day_dir / "trading_plan_default.json"
    return day_dir / f"trading_plan_{trader_type}.json"


def snapshot_path_for(*, snapshot_root: Path, as_of: date) -> Path:
    return snapshot_root / f"{as_of.isoformat()}_stock_selection_by_trader.json"


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        if not path.exists():
            return {}
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, TypeError, ValueError):
        return {}


def _snapshot_has_effective_account_context(snapshot: dict[str, Any]) -> bool:
    cash = float(_to_float(snapshot.get("cash"), 0.0))
    total_value = float(_to_float(snapshot.get("current_portfolio_value"), 0.0))
    positions = snapshot.get("positions") if isinstance(snapshot.get("positions"), dict) else {}
    has_position = False
    for row in positions.values():
        if isinstance(row, dict):
            qty = max(
                _to_float(row.get("shares"), 0.0),
                _to_float(row.get("shares_total"), 0.0),
            )
        else:
            qty = _to_float(row, 0.0)
        if qty > 0.0:
            has_position = True
            break
    return bool(cash > 0.0 or total_value > 0.0 or has_position)


def _build_historical_account_config_for_replay_day(
    *,
    as_of_date: str,
    account_snapshot_root: str | None,
) -> dict[str, Any] | None:
    if not str(account_snapshot_root or "").strip():
        return None
    accounting_dir = Path(str(account_snapshot_root))
    snapshot_history_dir = accounting_dir / "account_snapshot_history"
    snapshot_path = snapshot_history_dir / f"{as_of_date}_account_snapshot.json"
    snapshot = _read_json_dict(snapshot_path)
    if str(snapshot.get("status") or "").strip().lower() != "ok":
        return None
    if not _snapshot_has_effective_account_context(snapshot):
        return None

    positions_raw = snapshot.get("positions") if isinstance(snapshot.get("positions"), dict) else {}
    positions: dict[str, Any] = {}
    for symbol, row in positions_raw.items():
        symbol_text = str(symbol or "").strip()
        if not symbol_text:
            continue
        if isinstance(row, dict):
            positions[symbol_text] = dict(row)
            continue
        qty = _to_float(row, 0.0)
        if qty <= 0.0:
            continue
        positions[symbol_text] = {"shares": float(qty), "cost_price": 0.0}

    account_config: dict[str, Any] = {
        "as_of_date": str(as_of_date),
        "timezone": str(snapshot.get("timezone") or "Asia/Shanghai"),
        "source": f"ssot({accounting_dir.as_posix()}/account_snapshot_history)",
        "positions_schema_version": "account_positions_v1",
        "total_value": float(_to_float(snapshot.get("current_portfolio_value"), 0.0)),
        "cash": float(_to_float(snapshot.get("cash"), 0.0)),
        "available_cash": float(_to_float(snapshot.get("cash"), 0.0)),
        "positions": dict(positions),
        "risk_inputs": {
            "current_portfolio_value": float(_to_float(snapshot.get("current_portfolio_value"), 0.0)),
            "peak_portfolio_value": float(_to_float(snapshot.get("peak_portfolio_value"), 0.0)),
            "day_start_portfolio_value": float(_to_float(snapshot.get("day_start_portfolio_value"), 0.0)),
            "intraday_peak_portfolio_value": float(
                _to_float(snapshot.get("intraday_peak_portfolio_value"), 0.0)
            ),
        },
    }

    seat_ledger_path = accounting_dir / "seat_ledger_history" / f"{as_of_date}_seat_ledger.json"
    seat_ledger = _read_json_dict(seat_ledger_path)
    if seat_ledger:
        summary = dict(seat_ledger.get("summary") or {})
        account_config["seat_ledger"] = {
            "path": str(seat_ledger_path).replace("\\", "/"),
            "summary": summary,
        }
        if summary:
            account_config["seat_ownership_summary"] = summary
    return account_config


@dataclass(frozen=True)
class BackfillResult:
    total_days: int
    considered_days: int
    days_with_missing_snapshot: int
    missing_files_total: int
    missing_files_by_trader: dict[str, int]
    files_written: int
    errors: int


def _build_plan_inputs_for_snapshot(snapshot_path: Path, trader_types: list[str]) -> dict[str, Any]:
    payload = {
        "candidate_pool": {
            "stock_selection_snapshot_paths": {
                "runtime_history": str(snapshot_path).replace("\\", "/")
            }
        }
    }
    return {str(trader_type): dict(payload) for trader_type in trader_types}


def backfill_missing_trader_plans(
    *,
    plan_root: str,
    snapshot_root: str,
    account_snapshot_root: str | None,
    start_date: str | None,
    end_date: str | None,
    horizon_trading_days: int,
    trader_types: list[str] | None = None,
    dry_run: bool,
    rewrite_no_signals_reason: str | None = None,
) -> BackfillResult:
    plan_root_path = Path(plan_root)
    snapshot_root_path = Path(snapshot_root)
    effective_traders = [
        str(trader_type).strip()
        for trader_type in (trader_types or list(DEFAULT_BACKFILL_TRADER_TYPES))
        if str(trader_type).strip()
    ]
    end_day = _parse_iso_date(end_date) if end_date else _detect_latest_day_under(plan_root_path)
    end_iso = end_day.isoformat()
    start_day = _parse_iso_date(start_date) if start_date else None

    horizon = int(horizon_trading_days or 0)
    if horizon <= 0:
        horizon = 60

    calendar = get_calendar_service()
    start_guess = (
        start_day.isoformat()
        if start_day is not None
        else (end_day - timedelta(days=400)).isoformat()
    )
    cal_result = calendar.get_trading_days(start_date=start_guess, end_date=end_iso)
    trading_days = [str(item) for item in (cal_result.trading_days or []) if str(item)]
    filtered_days = [day for day in trading_days if day <= end_iso]
    if start_day is not None:
        start_iso = start_day.isoformat()
        filtered_days = [day for day in filtered_days if day >= start_iso]
    if not filtered_days:
        raise RuntimeError("calendar_empty_for_end_date")
    if start_day is not None:
        considered_days = list(filtered_days)
    else:
        considered_days = filtered_days[-horizon:] if len(filtered_days) > horizon else list(filtered_days)

    files_written = 0
    missing_snapshot_days = 0
    missing_files_total = 0
    missing_by_trader: dict[str, int] = {str(trader): 0 for trader in effective_traders}
    errors = 0
    _ = rewrite_no_signals_reason  # deprecated: backfill is strictly missing-only

    for trading_day in considered_days:
        day = _parse_iso_date(trading_day)
        day_dir = plan_root_path / day.isoformat()
        day_dir.mkdir(parents=True, exist_ok=True)

        missing_traders: list[str] = []
        for trader_type in effective_traders:
            plan_path = plan_path_for(plan_root=plan_root_path, as_of=day, trader_type=trader_type)
            if not plan_path.exists():
                missing_traders.append(trader_type)
                continue

        if not missing_traders:
            continue

        missing_files_total += int(len(missing_traders))
        for trader_type in missing_traders:
            missing_by_trader[str(trader_type)] = int(missing_by_trader.get(str(trader_type), 0) or 0) + 1

        snapshot_path = snapshot_path_for(snapshot_root=snapshot_root_path, as_of=day)
        if not snapshot_path.exists():
            missing_snapshot_days += 1
            continue

        if dry_run:
            continue

        try:
            plan_inputs = _build_plan_inputs_for_snapshot(snapshot_path, missing_traders)
            account_config = _build_historical_account_config_for_replay_day(
                as_of_date=day.isoformat(),
                account_snapshot_root=account_snapshot_root,
            )
            generate_trading_plan_for_date(
                as_of_date=day.isoformat(),
                trader_types=list(missing_traders),
                account_config=account_config,
                output_dir=str(day_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                prefer_governed_output=False,
            )
            for trader_type in missing_traders:
                written_path = plan_path_for(plan_root=plan_root_path, as_of=day, trader_type=trader_type)
                if written_path.exists():
                    files_written += 1
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
            errors += 1

    return BackfillResult(
        total_days=int(len(trading_days)),
        considered_days=int(len(considered_days)),
        days_with_missing_snapshot=int(missing_snapshot_days),
        missing_files_total=int(missing_files_total),
        missing_files_by_trader=dict(missing_by_trader),
        files_written=int(files_written),
        errors=int(errors),
    )
