#!/usr/bin/env python3
"""
文件路径：tools/backfill_weekly_offline_eval_history.py
文件名：backfill_weekly_offline_eval_history.py
文件职责：
- 使用历史 trading plan 目录（reports/trader_plans/*）快速“回填”周度离线评估 history，
  以缩短 Step-1 周度证据积累等待时间（开发/验证用途）。

设计约束（DESIGN.md / PROJECT_CONTRACTS）：
- 不造假：回填必须真实运行 RealDailyBacktestEngine 的离线评估（不合成指标）。
- 不改写生产语义：默认不覆盖 trading_plan_offline_eval_last.json，仅追加 history。
- 可回放：每个 window_end 生成一份 history 文件（append-only）并标记 inputs.evidence_mode=backfill。
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Any


def _refresh_derived_reports() -> None:
    """Refresh facts-only derived SSOTs after backfill writes new history windows."""

    from zservices.preflight.weekly_evidence_progress_service import generate_weekly_evidence_progress_report
    from zservices.trading.market_env_trader_weight_calibration_service import (
        generate_market_env_trader_weight_policy_report,
    )
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report
    from zservices.trading.score_return_calibration_service import generate_score_return_calibration_report

    generate_weekly_evidence_progress_report(write=True)
    generate_market_env_trader_weight_policy_report(write=True)
    generate_score_return_calibration_report(write=True)
    generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            max_windows=52,
            retention_days=400,
            horizons_days=[5, 20, 60],
        ),
        write=True,
    )
    generate_promotion_evidence_report(write=True)


def _list_plan_days(plan_root: Path) -> list[date]:
    days: list[date] = []
    if not plan_root.exists() or not plan_root.is_dir():
        return []
    for p in sorted(plan_root.iterdir()):
        if not p.is_dir():
            continue
        try:
            d = date.fromisoformat(str(p.name))
        except ValueError:
            continue
        days.append(d)
    return sorted(days)


def _pick_weekly_window_ends(days: list[date]) -> list[date]:
    """Group by ISO week and pick the latest available day in each week."""
    by_week: dict[tuple[int, int], list[date]] = {}
    for d in days:
        iso = d.isocalendar()
        by_week.setdefault((int(iso.year), int(iso.week)), []).append(d)
    out: list[date] = []
    for _k, ds in sorted(by_week.items(), key=lambda x: x[0]):
        out.append(sorted(ds)[-1])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-root", default="reports/trader_plans", help="Plan root directory (default: reports/trader_plans)")
    ap.add_argument("--start-day", default=None, help="Start day inclusive (YYYY-MM-DD)")
    ap.add_argument("--end-day", default=None, help="End day inclusive (YYYY-MM-DD)")
    ap.add_argument("--weeks", type=int, default=12, help="Backfill latest N weeks (default: 12); ignored if start/end provided")
    ap.add_argument(
        "--trader-types",
        default="stable,trend,opportunistic,explorer",
        help="Comma-separated trader types for offline eval (default: stable,trend,opportunistic,explorer)",
    )
    ap.add_argument(
        "--horizons",
        default="5,20,60",
        help="Comma-separated horizons (trading days) for offline eval (default: 5,20,60)",
    )
    ap.add_argument("--retention-days", type=int, default=365, help="Retention window for cleanup (default: 365)")
    ap.add_argument("--dry-run", action="store_true", help="Only print planned window_ends; do not write")
    ap.add_argument("--write-last", action="store_true", help="Also overwrite trading_plan_offline_eval_last.json (NOT recommended for backfill)")
    ap.add_argument("--cleanup-history", action="store_true", help="Enable history cleanup (default: off for backfill)")
    ap.add_argument(
        "--refresh-derived",
        action="store_true",
        help=(
            "After backfill: refresh weekly_evidence_progress / market_env policy / "
            "score_return_calibration / position_sizing_posterior / promotion_evidence (writes *_last.json)"
        ),
    )
    args = ap.parse_args()

    trader_types = [x.strip() for x in str(args.trader_types).split(",") if str(x).strip()]
    if not trader_types:
        raise SystemExit("--trader-types must not be empty")
    horizons: list[int] = []
    for x in str(args.horizons).split(","):
        x2 = str(x).strip()
        if not x2:
            continue
        horizons.append(int(x2))
    horizons = [h for h in horizons if int(h) > 0]
    if not horizons:
        raise SystemExit("--horizons must contain positive ints")

    plan_root = Path(str(args.plan_root))
    days_all = _list_plan_days(plan_root)
    if not days_all:
        raise SystemExit(f"No plan day directories found under: {plan_root}")

    days = list(days_all)
    if args.start_day or args.end_day:
        if not (args.start_day and args.end_day):
            raise SystemExit("Both --start-day and --end-day must be provided together.")
        sd = date.fromisoformat(str(args.start_day))
        ed = date.fromisoformat(str(args.end_day))
        if sd > ed:
            raise SystemExit("--start-day must be <= --end-day")
        days = [d for d in days if sd <= d <= ed]
    else:
        weeks = int(args.weeks)
        if weeks <= 0:
            raise SystemExit("--weeks must be > 0")
        # pick week-ends for all, then take the last N weeks
        week_ends_all = _pick_weekly_window_ends(days)
        days = week_ends_all[-weeks:] if len(week_ends_all) > weeks else week_ends_all

    window_ends = _pick_weekly_window_ends(days)
    # If user passed start/end, the grouping already respects that range; otherwise we already cut by weeks.

    print(
        f"plan_root={plan_root.as_posix()} total_days={len(days_all)} selected_window_ends={len(window_ends)} "
        f"trader_types={','.join(trader_types)} horizons={','.join([str(h) for h in horizons])}"
    )
    for d in window_ends:
        print(f"window_end={d.isoformat()}")

    if bool(args.dry_run):
        return 0

    from zservices.trading.trading_plan_offline_evaluation_service import generate_trading_plan_offline_evaluation_report

    ok = 0
    fail = 0
    failed: list[dict[str, Any]] = []
    for d in window_ends:
        try:
            rep = generate_trading_plan_offline_evaluation_report(
                plan_root=str(plan_root).replace("\\", "/"),
                window_end=d.isoformat(),
                trader_types=list(trader_types),
                horizons=list(horizons),
                retention_days=int(args.retention_days),
                write=True,
                write_last=bool(args.write_last),
                write_history=True,
                cleanup_history=bool(args.cleanup_history),
                evidence_mode="backfill",
            )
            status = str(rep.get("summary") or "")
            print(f"ok window_end={d.isoformat()} summary={status}")
            ok += 1
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
            print(f"fail window_end={d.isoformat()} error={exc}")
            fail += 1
            failed.append({"window_end": d.isoformat(), "error": str(exc)})

    print(f"backfill_done ok={ok} fail={fail}")
    if failed:
        print("failed_preview=" + str(failed[:3]))

    if bool(args.refresh_derived):
        # These are facts-only SSOT refreshes; they do not change production trading behavior.
        _refresh_derived_reports()
        print("refresh_derived_done")

    return 0 if fail == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
