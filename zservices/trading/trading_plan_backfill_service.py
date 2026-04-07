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
        except Exception:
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

    horizon = int(horizon_trading_days or 0)
    if horizon <= 0:
        horizon = 60

    calendar = get_calendar_service()
    start_guess = (end_day - timedelta(days=400)).isoformat()
    cal_result = calendar.get_trading_days(start_date=start_guess, end_date=end_iso)
    trading_days = [str(item) for item in (cal_result.trading_days or []) if str(item)]
    filtered_days = [day for day in trading_days if day <= end_iso]
    if not filtered_days:
        raise RuntimeError("calendar_empty_for_end_date")
    considered_days = filtered_days[-horizon:] if len(filtered_days) > horizon else list(filtered_days)

    files_written = 0
    missing_snapshot_days = 0
    missing_files_total = 0
    missing_by_trader: dict[str, int] = {str(trader): 0 for trader in effective_traders}
    errors = 0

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
            if not rewrite_no_signals_reason:
                continue
            try:
                payload = json.loads(plan_path.read_text("utf-8"))
            except Exception:
                continue
            trading_plan = payload.get("trading_plan") if isinstance(payload, dict) else None
            status = (trading_plan or {}).get("status") if isinstance(trading_plan, dict) else None
            reason = (trading_plan or {}).get("reason") if isinstance(trading_plan, dict) else None
            if str(status or "") == "no_signals" and str(reason or "").startswith(str(rewrite_no_signals_reason)):
                missing_traders.append(trader_type)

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
            generate_trading_plan_for_date(
                as_of_date=day.isoformat(),
                trader_types=list(missing_traders),
                account_config=None,
                output_dir=str(day_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                prefer_governed_output=False,
            )
            for trader_type in missing_traders:
                written_path = plan_path_for(plan_root=plan_root_path, as_of=day, trader_type=trader_type)
                if written_path.exists():
                    files_written += 1
        except Exception:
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
