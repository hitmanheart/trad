"""
文件路径：zservices/trading/trading_plan_backfill_service.py
文件名：trading_plan_backfill_service.py
文件职责：
- 复用交易计划生成器补齐隔离研究计划，正式计划仅供只读盘点；
- 只补缺口，不覆盖既有历史计划，避免破坏真实证据。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from config.path_manager import get_path_manager
from share.utils.json_mapping import as_json_dict as _json_dict
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    generate_trading_plan_for_date,
)
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path

JsonDict = dict[str, object]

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
        resolved = resolve_current_formal_team_plan_path(day_dir)
        return resolved if resolved is not None else (day_dir / "trading_plan_final.json")
    return day_dir / f"trading_plan_{trader_type}.json"


def snapshot_path_for(*, snapshot_root: Path, as_of: date) -> Path:
    return snapshot_root / f"{as_of.isoformat()}_stock_selection_by_trader.json"


def build_historical_account_config_for_backfill_day(
    *,
    as_of_date: str,
    account_snapshot_root: str | None,
    research_root: Path | None = None,
) -> JsonDict | None:
    if not str(account_snapshot_root or "").strip():
        return None
    from zservices.trading.production_aligned_replay_service import (
        build_historical_account_config_for_replay_day,
    )

    raw = build_historical_account_config_for_replay_day(
        as_of_date=str(as_of_date),
        account_snapshot_root=Path(str(account_snapshot_root)),
        research_root=research_root,
        research_lane_id="plan_backfill",
    )
    return _json_dict(raw) if isinstance(raw, dict) else None


@dataclass(frozen=True)
class BackfillResult:
    total_days: int
    considered_days: int
    days_with_missing_snapshot: int
    missing_files_total: int
    missing_files_by_trader: dict[str, int]
    files_written: int
    errors: int


def build_plan_inputs_for_backfill_snapshot(snapshot_path: Path, trader_types: list[str]) -> JsonDict:
    from zservices.trading.production_aligned_replay_service import build_plan_inputs_for_snapshot

    raw = build_plan_inputs_for_snapshot(snapshot_path, trader_types)
    return _json_dict(raw) if isinstance(raw, dict) else {}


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
    plan_generation_config: TradingPlanGenerationConfig | None = None,
) -> BackfillResult:
    plan_root_path = Path(plan_root)
    formal_path = Path("reports/trader_plans")
    formal_roots = (
        formal_path.resolve(),
        (get_path_manager().project_root / formal_path).resolve(),
    )

    def require_isolated_write(path: Path) -> None:
        if dry_run:
            return
        resolved = path.resolve()
        if any(resolved.is_relative_to(root) for root in formal_roots):
            raise ValueError("formal_plan_backfill_requires_scheduler: use --dry-run or an isolated plan root")

    require_isolated_write(plan_root_path)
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
        require_isolated_write(day_dir)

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
            plan_inputs = build_plan_inputs_for_backfill_snapshot(snapshot_path, missing_traders)
            account_config = build_historical_account_config_for_backfill_day(
                as_of_date=day.isoformat(),
                account_snapshot_root=account_snapshot_root,
                research_root=plan_root_path,
            )
            generate_trading_plan_for_date(
                as_of_date=day.isoformat(),
                trader_types=list(missing_traders),
                account_config=account_config,
                output_dir=str(day_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                prefer_governed_output=False,
                config=plan_generation_config,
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
