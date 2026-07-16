#!/usr/bin/env python3
"""
文件路径：tools/replay_weekly_stock_selection_history.py
文件名：replay_weekly_stock_selection_history.py
文件职责：
- 为 fix-rl-1 的 A1-严格版（ReplayWeekly 证据）补齐 `每周 window_end` 的选股快照 SSOT：
  runtime_data/stock_selection_history/<as_of_date>_stock_selection_by_trader.json
  （人话：把历史每周的 `当时会选哪些票、分数多少` 落盘，后续才能稳定回放生成 trading_plan）
  - 也支持按 `每日 trading_day` 补齐（用于 DataQuality：提高计划覆盖率，避免离线评估因 coverage 过低而无效）。

关键约束（贴近赚钱，防 `偷看未来/挑窗口`）：
- 强制离线（禁止隐式下载）；缺数据会体现在失败统计里，避免 `悄悄用未来数据`。
- 以 trading calendar 为准：按 ISO week 聚合，选择每周 `最后一个交易日` 作为 window_end 快照日。
- 默认不覆盖已有快照（overwrite=off），避免误伤已验证过的历史事实。
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


def _require_trading_days(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise TypeError("trading calendar must return list[str]")
    return list(value)


def _pick_weekly_window_ends_from_trading_days(trading_days: list[str]) -> list[str]:
    # Group by ISO week and pick the latest (last trading day) in each week.
    by_week: dict[tuple[int, int], list[str]] = {}
    for d in [str(x).strip() for x in (trading_days or []) if str(x).strip()]:
        try:
            dt = date.fromisoformat(d)
        except ValueError:
            continue
        iso = dt.isocalendar()
        by_week.setdefault((int(iso.year), int(iso.week)), []).append(d)

    out: list[str] = []
    for _k, ds in sorted(by_week.items(), key=lambda x: x[0]):
        out.append(sorted(ds)[-1])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-day", required=True, help="Start day inclusive (YYYY-MM-DD)")
    ap.add_argument("--end-day", required=True, help="End day inclusive (YYYY-MM-DD)")
    ap.add_argument(
        "--granularity",
        default="weekly",
        choices=["weekly", "daily"],
        help="weekly=每周最后一个交易日；daily=范围内每个交易日都补齐（default: weekly）",
    )
    ap.add_argument(
        "--trader-types",
        default="stable,trend,opportunistic,explorer",
        help="Comma-separated trader types used to generate snapshots (default: stable,trend,opportunistic,explorer)",
    )
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing snapshot files (default: off)")
    ap.add_argument("--dry-run", action="store_true", help="Only print weekly window_ends; do not write")
    ap.add_argument(
        "--alignment-mode",
        default="formal-current",
        choices=["formal-current", "historical-baseline", "research-compare"],
        help="默认按当前正式系统口径补快照；只有做历史归因时才允许 historical-baseline",
    )
    args = ap.parse_args()

    sd = date.fromisoformat(str(args.start_day).strip())
    ed = date.fromisoformat(str(args.end_day).strip())
    if ed < sd:
        raise SystemExit("end_day_must_be_gte_start_day")

    trader_types = [str(x).strip().lower() for x in str(args.trader_types or "").split(",") if str(x).strip()]
    trader_types = trader_types or ["stable"]

    # --- Calendar (offline) ---
    from zinfra.utils.offline_mode import enforce_offline_env
    from zservices.preflight.coverage_readiness.index_service import ensure_coverage_readiness

    with enforce_offline_env(reason="replay_weekly_stock_selection_history_calendar", enabled=True):
        trading_days = ensure_coverage_readiness(
            kind="trading_calendar",
            start_date=sd.isoformat(),
            end_date=ed.isoformat(),
            context={"tool": "replay_weekly_stock_selection_history", "start_day": sd.isoformat(), "end_day": ed.isoformat()},
        )

    calendar_days = _require_trading_days(trading_days)
    weekly_window_ends = _pick_weekly_window_ends_from_trading_days(calendar_days)
    if str(args.granularity) == "daily":
        picked = list(calendar_days)
    else:
        picked = list(weekly_window_ends)

    print(
        f"calendar_days={len(calendar_days)} picked_days={len(picked)} granularity={args.granularity} "
        f"range={sd.isoformat()}..{ed.isoformat()} overwrite={bool(args.overwrite)} alignment_mode={args.alignment_mode}"
    )
    for d in picked:
        print(f"as_of_date={d}")

    if bool(args.dry_run):
        return 0

    # --- Snapshot replay (offline) ---
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services
    from zservices.data.unified_symbol_service import get_unified_symbol_service
    from zservices.trading.team_gate_long_window_compare_service import _replay_stock_selection_history_for_days

    bootstrap_services(get_container())

    res: dict[str, Any] = _replay_stock_selection_history_for_days(
        trading_days=list(picked),
        trader_types=list(trader_types),
        snapshot_out_dir=Path("runtime_data") / "stock_selection_history",
        overwrite=bool(args.overwrite),
        progress_path=None,
        symbol_service_provider=get_unified_symbol_service,
    )
    ok = bool(res.get("success", False))
    failed = int(res.get("failed_days") or 0)
    written = (res.get("written") or {}) if isinstance(res.get("written"), dict) else {}
    summary = {
        "tool": "replay_weekly_stock_selection_history",
        "alignment_mode": str(args.alignment_mode),
        "granularity": str(args.granularity),
        "picked_days": int(len(picked)),
        "success": bool(ok),
        "failed_days": int(failed),
        "written_sl": written.get("sl"),
    }
    print("replay_done " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if ok and failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
