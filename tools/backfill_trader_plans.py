"""
文件路径：tools/backfill_trader_plans.py
文件名：backfill_trader_plans.py
主要功能/职责：回填缺失的 trader plan SSOT 文件（reports/trader_plans/<date>/trading_plan_{trader}.json）。

设计原则（长期/干净/可回滚）：
- 只补缺口：已存在的计划文件不覆盖，避免破坏历史产物；
- 不引入未来数据：对每个 as_of_date 只读取 <= as_of_date 的本地 OHLCV；
- 依赖输入 SSOT：优先使用 runtime_data/stock_selection_history/<date>_stock_selection_by_trader.json；
- 纯本地：不访问外网。

运行建议：
- 为避免生成 __pycache__，请使用：PYTHONDONTWRITEBYTECODE=1 python tools/backfill_trader_plans.py ...
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date


def _parse_iso_date(s: str) -> date:
    return date.fromisoformat(str(s))


def _detect_latest_day_under(plan_root: Path) -> date:
    if not plan_root.exists():
        raise RuntimeError(f"plan_root not found: {plan_root}")
    latest: date | None = None
    for p in plan_root.iterdir():
        if not p.is_dir():
            continue
        try:
            d = _parse_iso_date(p.name)
        except Exception:
            continue
        if latest is None or d > latest:
            latest = d
    if latest is None:
        raise RuntimeError(f"no day directories found under: {plan_root}")
    return latest


def _plan_path_for(*, plan_root: Path, as_of: date, trader_type: str) -> Path:
    dirname = plan_root / as_of.isoformat()
    if trader_type == "default":
        return dirname / "trading_plan_default.json"
    return dirname / f"trading_plan_{trader_type}.json"


def _snapshot_path_for(*, snapshot_root: Path, as_of: date) -> Path:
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
    # trading_plan_generation_service.py expects:
    # payload["candidate_pool"]["stock_selection_snapshot_paths"]["runtime_history"]
    payload = {
        "candidate_pool": {
            "stock_selection_snapshot_paths": {
                "runtime_history": str(snapshot_path).replace("\\", "/")
            }
        }
    }
    return {str(t): dict(payload) for t in trader_types}


def backfill_missing_trader_plans(
    *,
    plan_root: str,
    snapshot_root: str,
    end_date: str | None,
    horizon_trading_days: int,
    trader_types: list[str],
    dry_run: bool,
    rewrite_no_signals_reason: str | None = None,
) -> BackfillResult:
    plan_root_path = Path(plan_root)
    snapshot_root_path = Path(snapshot_root)

    end_day = _parse_iso_date(end_date) if end_date else _detect_latest_day_under(plan_root_path)
    end_iso = end_day.isoformat()

    hz = int(horizon_trading_days)
    if hz <= 0:
        hz = 60

    cal = get_calendar_service()
    start_guess = (end_day - timedelta(days=400)).isoformat()
    cal_result = cal.get_trading_days(start_date=start_guess, end_date=end_iso)
    trading_days = [str(x) for x in (cal_result.trading_days or []) if str(x)]
    days2 = [d for d in trading_days if d <= end_iso]
    if not days2:
        raise RuntimeError("calendar_empty_for_end_date")
    days2 = days2[-hz:] if len(days2) > hz else list(days2)

    files_written = 0
    missing_snapshot_days = 0
    missing_files_total = 0
    missing_by_trader: dict[str, int] = {str(t): 0 for t in trader_types}
    errors = 0

    for d in days2:
        day = _parse_iso_date(d)
        plan_dir = plan_root_path / day.isoformat()
        plan_dir.mkdir(parents=True, exist_ok=True)

        # Determine which trader plans are missing for this day.
        missing_traders: list[str] = []
        for tr in trader_types:
            plan_path = _plan_path_for(plan_root=plan_root_path, as_of=day, trader_type=str(tr))
            if not plan_path.exists():
                missing_traders.append(str(tr))
                continue
            if rewrite_no_signals_reason:
                try:
                    payload = json.loads(plan_path.read_text("utf-8"))
                    tp = payload.get("trading_plan") if isinstance(payload, dict) else None
                    status = (tp or {}).get("status") if isinstance(tp, dict) else None
                    reason = (tp or {}).get("reason") if isinstance(tp, dict) else None
                    if str(status or "") == "no_signals" and str(reason or "").startswith(
                        str(rewrite_no_signals_reason)
                    ):
                        missing_traders.append(str(tr))
                except Exception:
                    # If we cannot parse an existing plan file, do not overwrite it.
                    pass
        if not missing_traders:
            continue
        missing_files_total += int(len(missing_traders))
        for tr in missing_traders:
            missing_by_trader[str(tr)] = int(missing_by_trader.get(str(tr), 0)) + 1

        snapshot_path = _snapshot_path_for(snapshot_root=snapshot_root_path, as_of=day)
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
                output_dir=str(plan_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                prefer_governed_output=False,
            )
            # Count successfully written files.
            for tr in missing_traders:
                if _plan_path_for(plan_root=plan_root_path, as_of=day, trader_type=str(tr)).exists():
                    files_written += 1
        except Exception as exc:
            errors += 1
            print(
                f"[ERROR] backfill failed: day={day.isoformat()} traders={missing_traders} err={exc}",
                file=sys.stderr,
            )

    return BackfillResult(
        total_days=int(len(trading_days)),
        considered_days=int(len(days2)),
        days_with_missing_snapshot=int(missing_snapshot_days),
        missing_files_total=int(missing_files_total),
        missing_files_by_trader=dict(missing_by_trader),
        files_written=int(files_written),
        errors=int(errors),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD (default: latest day under plan_root)")
    parser.add_argument("--horizon-trading-days", type=int, default=60)
    parser.add_argument(
        "--traders",
        default="stable,trend,opportunistic,explorer",
        help="comma-separated trader types to backfill",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--rewrite-no-signals-reason",
        default=None,
        help="If set, rewrite existing plan files whose trading_plan.status=no_signals "
        "and reason startswith this prefix (e.g. 'no_positive_scores').",
    )
    args = parser.parse_args()

    traders = [x.strip() for x in str(args.traders).split(",") if x.strip()]
    started_at = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    res = backfill_missing_trader_plans(
        plan_root=str(args.plan_root),
        snapshot_root=str(args.snapshot_root),
        end_date=str(args.end_date) if args.end_date else None,
        horizon_trading_days=int(args.horizon_trading_days),
        trader_types=traders,
        dry_run=bool(args.dry_run),
        rewrite_no_signals_reason=str(args.rewrite_no_signals_reason)
        if args.rewrite_no_signals_reason
        else None,
    )
    finished_at = datetime.utcnow().isoformat(timespec="seconds") + "Z"

    mode = "dry_run" if args.dry_run else "write"
    print(
        "backfill_trader_plans",
        {
            "mode": mode,
            "started_at": started_at,
            "finished_at": finished_at,
            "plan_root": str(args.plan_root),
            "snapshot_root": str(args.snapshot_root),
            "considered_days": res.considered_days,
            "days_with_missing_snapshot": res.days_with_missing_snapshot,
            "missing_files_total": res.missing_files_total,
            "missing_files_by_trader": dict(res.missing_files_by_trader),
            "files_written": res.files_written,
            "errors": res.errors,
            "facts_only": True,
        },
    )


if __name__ == "__main__":
    main()
