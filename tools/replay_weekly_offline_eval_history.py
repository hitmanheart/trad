#!/usr/bin/env python3
"""
文件路径：tools/replay_weekly_offline_eval_history.py
文件名：replay_weekly_offline_eval_history.py
文件职责：
- A1 严格版：用历史 trading plan（reports/trader_plans/*）做“严格周度重放”，生成 governed-safe 的 offline_eval_history。

核心约束（贴近赚钱，防挑窗口）：
- 连续周：在给定 start/end 范围内，按“交易周”（有交易日的 ISO week）覆盖所有周；缺任何一周默认 fail（禁止“挑好看的周”）。
- 证据标记：写入 inputs.evidence_mode=replay_weekly（与 backfill 区分；governed-safe）。
- 不造假：仍使用 RealDailyBacktestEngine（T+1 open）生成离线评估，不合成指标。
- 默认不覆盖 trading_plan_offline_eval_last.json，仅追加 history（append-only），避免误伤生产可见报表。
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Any


def _refresh_derived_reports() -> None:
    """Refresh facts-only derived SSOTs after replay writes new history windows."""

    from zservices.preflight.readout.index_service import generate_weekly_evidence_progress_report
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


def _plan_path_for(*, plan_dir: Path, trader_type: str) -> Path:
    if str(trader_type) == "default":
        from zservices.trading.trading_plan_generation_shared import (
            resolve_current_formal_team_plan_path,
        )

        return resolve_current_formal_team_plan_path(plan_dir) or (plan_dir / "trading_plan_final.json")
    return plan_dir / f"trading_plan_{str(trader_type)}.json"


def _list_plan_days(*, plan_root: Path, trader_types: list[str]) -> list[date]:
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
        # Ignore empty directories: require all requested plan files to exist.
        # This prevents backfill tools from creating "plan day dirs" that later break replay.
        ok = True
        for tt in trader_types:
            if not _plan_path_for(plan_dir=p, trader_type=str(tt)).exists():
                ok = False
                break
        if not ok:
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


def _iter_iso_weeks_between(sd: date, ed: date) -> list[tuple[int, int]]:
    """Return the list of ISO (year,week) between sd..ed inclusive, stepping by 7 days."""
    cur = sd
    seen: set[tuple[int, int]] = set()
    out: list[tuple[int, int]] = []
    while cur <= ed:
        iso = cur.isocalendar()
        k = (int(iso.year), int(iso.week))
        if k not in seen:
            seen.add(k)
            out.append(k)
        cur = date.fromordinal(cur.toordinal() + 7)
    return out


def _iter_iso_weeks_with_trading_days(sd: date, ed: date) -> list[tuple[int, int]]:
    """Return ISO (year,week) that actually have >=1 trading day within sd..ed.

    Rationale: some ISO weeks may have zero trading days (e.g., long holidays). Requiring such a week would
    make "strict weekly replay" impossible and does not provide anti-cherry-pick value.
    """
    try:
        from zinfra.utils.offline_mode import enforce_offline_env
        from zservices.preflight.coverage_readiness.index_service import ensure_coverage_readiness

        with enforce_offline_env(reason="replay_weekly_offline_eval_calendar", enabled=True):
            cal_days = ensure_coverage_readiness(
                kind="trading_calendar",
                start_date=sd.isoformat(),
                end_date=ed.isoformat(),
                context={"tool": "replay_weekly_offline_eval_history", "start_day": sd.isoformat(), "end_day": ed.isoformat()},
            )
        seen: set[tuple[int, int]] = set()
        out: list[tuple[int, int]] = []
        for d in [str(x).strip() for x in (cal_days or []) if str(x).strip()]:
            try:
                dt = date.fromisoformat(d)
            except ValueError:
                continue
            iso = dt.isocalendar()
            k = (int(iso.year), int(iso.week))
            if k in seen:
                continue
            seen.add(k)
            out.append(k)
        return out
    except (ImportError, RuntimeError, ValueError):
        # Best-effort fallback: if calendar cannot be loaded offline, keep original strictness.
        return _iter_iso_weeks_between(sd, ed)


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-root", default="reports/trader_plans", help="Plan root directory (default: reports/trader_plans)")
    ap.add_argument("--start-day", required=True, help="Start day inclusive (YYYY-MM-DD)")
    ap.add_argument("--end-day", required=True, help="End day inclusive (YYYY-MM-DD)")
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
    ap.add_argument("--write-last", action="store_true", help="Also overwrite trading_plan_offline_eval_last.json (NOT recommended for replay)")
    ap.add_argument("--cleanup-history", action="store_true", help="Enable history cleanup (default: off for replay)")
    ap.add_argument(
        "--alignment-mode",
        default="formal-current",
        choices=["formal-current", "historical-baseline", "research-compare"],
        help="默认按当前正式系统口径刷新 replay_weekly 证据；历史归因时才允许 historical-baseline",
    )
    ap.add_argument(
        "--refresh-derived",
        action="store_true",
        help=(
            "After replay: refresh weekly_evidence_progress / market_env policy / "
            "score_return_calibration / position_sizing_posterior / promotion_evidence (writes *_last.json)"
        ),
    )
    ap.add_argument(
        "--allow-missing-weeks",
        action="store_true",
        help="Allow missing trading ISO weeks within start/end (NOT recommended; may introduce cherry-pick bias)",
    )
    return ap.parse_args()


def _split_csv(s: str) -> list[str]:
    return [x.strip() for x in str(s or "").split(",") if str(x).strip()]


def main() -> int:
    args = _parse_args()

    plan_root = Path(str(args.plan_root))
    sd = date.fromisoformat(str(args.start_day))
    ed = date.fromisoformat(str(args.end_day))
    if sd > ed:
        raise SystemExit("--start-day must be <= --end-day")

    trader_types = _split_csv(str(args.trader_types)) or ["stable", "trend", "opportunistic", "explorer"]
    horizons: list[int] = []
    for x in _split_csv(str(args.horizons)):
        try:
            horizons.append(int(x))
        except ValueError:
            continue
    horizons = [h for h in horizons if int(h) > 0]
    if not horizons:
        raise SystemExit("--horizons must contain positive ints")

    days_all = _list_plan_days(plan_root=plan_root, trader_types=list(trader_types))
    if not days_all:
        raise SystemExit(f"No plan day directories found under: {plan_root}")

    # Restrict to date range and only keep trading days (avoid weekend dirs silently becoming window_end).
    trading_day_set: set[str] | None = None
    try:
        from zinfra.utils.offline_mode import enforce_offline_env
        from zservices.preflight.coverage_readiness.index_service import ensure_coverage_readiness

        with enforce_offline_env(reason="replay_weekly_offline_eval_calendar_filter", enabled=True):
            trading_days = ensure_coverage_readiness(
                kind="trading_calendar",
                start_date=sd.isoformat(),
                end_date=ed.isoformat(),
                context={"tool": "replay_weekly_offline_eval_history", "start_day": sd.isoformat(), "end_day": ed.isoformat()},
            )
        trading_day_set = set([str(x).strip() for x in (trading_days or []) if str(x).strip()])
    except (ImportError, RuntimeError, ValueError):
        trading_day_set = None

    days = [d for d in days_all if sd <= d <= ed and (trading_day_set is None or d.isoformat() in trading_day_set)]
    if not days:
        raise SystemExit(f"No plan days within range: {sd.isoformat()}..{ed.isoformat()} under {plan_root}")

    # Pick weekly ends from available plan days.
    window_ends = _pick_weekly_window_ends(days)

    # Strict continuity check (prevents cherry-picking).
    have_weeks = sorted({(int(d.isocalendar().year), int(d.isocalendar().week)) for d in window_ends})
    # Strictness is defined by "trading weeks" (ISO weeks that have >=1 trading day).
    # This avoids false failures on long-holiday weeks with zero trading days.
    want_weeks = _iter_iso_weeks_with_trading_days(sd, ed)
    missing = [k for k in want_weeks if k not in set(have_weeks)]
    if missing and not bool(args.allow_missing_weeks):
        print(f"ERROR missing_trading_iso_weeks_count={len(missing)} (refuse to run to avoid cherry-pick bias)")
        print("missing_iso_weeks_preview=" + str(missing[:10]))
        print("hint: widen date range, generate missing weekly plans, or pass --allow-missing-weeks (not recommended)")
        return 2

    print(
        f"plan_root={plan_root.as_posix()} range={sd.isoformat()}..{ed.isoformat()} "
        f"selected_window_ends={len(window_ends)} trader_types={','.join(trader_types)} horizons={','.join([str(h) for h in horizons])} "
        f"allow_missing_weeks={bool(args.allow_missing_weeks)} alignment_mode={args.alignment_mode}"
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
                evidence_mode=(
                    "replay_weekly"
                    if str(args.alignment_mode) == "formal-current"
                    else f"replay_weekly__{str(args.alignment_mode).replace('-', '_')}"
                ),
            )
            status = str(rep.get("summary") or "")
            print(f"ok window_end={d.isoformat()} summary={status}")
            ok += 1
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
            print(f"fail window_end={d.isoformat()} error={exc}")
            fail += 1
            failed.append({"window_end": d.isoformat(), "error": str(exc)})

    print(f"replay_done ok={ok} fail={fail}")
    if failed:
        print("failed_preview=" + str(failed[:3]))

    if bool(args.refresh_derived):
        # These are facts-only SSOT refreshes; they do not change production trading behavior.
        _refresh_derived_reports()
        print("refresh_derived_done")

    return 0 if fail == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
