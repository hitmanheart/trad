#!/usr/bin/env python3
"""
文件路径：tools/run_trader_plan_export_once.py
文件名：run_trader_plan_export_once.py
主要功能/职责：以"scheduler 的 TRADER_PLAN_EXPORT handler"同路径手动触发一次计划导出，用于补齐/自检产物。

说明：
- 该脚本通过正式组合根构造调度器后调用 handler（进程内），不会启动 APScheduler 常驻线程；
- 会写入 reports/ 与 runtime_data/（SSOT/产物），不应被提交到 git；
- 默认导出 4 个 trader 的计划文件 + team/final 正式计划文件，便于离线评估/晋升证据链消费。
- 成功补计划后，默认同步刷新 `runtime_data/trading_plan_brief_last.json`，避免计划已恢复但简报 latest 仍停留旧日期。
"""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path


def _resolve_stock_selection_snapshot_path_for_as_of_date(as_of_date: str) -> str:
    """Prefer the snapshot that matches `as_of_date` to avoid accidental date shifts."""
    snap_dir = Path("runtime_data") / "stock_selection_history"
    if not snap_dir.exists():
        return ""
    as_of = str(as_of_date or "").strip()
    if as_of:
        exact = snap_dir / f"{as_of}_stock_selection_by_trader.json"
        if exact.exists():
            return str(exact).replace("\\", "/")

    # Fallback: latest snapshot.
    paths = sorted(snap_dir.glob("*_stock_selection_by_trader.json"))
    return str(paths[-1]).replace("\\", "/") if paths else ""


def main() -> int:
    from bootstrap_app_services import build_data_update_scheduler
    from share.types.business.data_types import DataUpdateTaskType
    from zinfra.base.audit import generate_trace_id
    from zservices.jobs.data_update_scheduler import (
        DataUpdateScheduler,
        DataUpdateTask,
        TaskPriority,
    )

    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of-date", dest="as_of_date", default="", help="YYYY-MM-DD; default=latest stock-selection snapshot day")
    ap.add_argument(
        "--plan-mode",
        dest="plan_mode",
        default="force_regenerate",
        choices=["force_regenerate", "generate_if_missing", "read_only"],
        help="plan_generation.mode",
    )
    ap.add_argument(
        "--skip-refresh-brief",
        action="store_true",
        help="成功补计划后不刷新 runtime_data/trading_plan_brief_last.json",
    )
    args = ap.parse_args()

    trace_id = generate_trace_id()
    task_id = f"manual_trader_plan_export_{uuid.uuid4().hex[:10]}"

    snapshot_path = _resolve_stock_selection_snapshot_path_for_as_of_date(str(args.as_of_date or "").strip())
    as_of_date = str(args.as_of_date or "").strip()
    if not as_of_date and snapshot_path:
        as_of_date = Path(snapshot_path).name[:10]
    if not as_of_date:
        raise SystemExit("no_as_of_date (missing snapshot & missing --as-of-date)")

    task = DataUpdateTask(
        task_id=task_id,
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={
            "as_of_date": as_of_date,
            "plan_output_root": "reports/trader_plans",
            "plan_generation": {"mode": str(args.plan_mode)},
            "gate_version_id": "gate_v1_preview",
            "prefer_governed_output": False,
            "accounting_health_gate_enabled": True,
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "stock_selection_snapshot_paths": (
                {"runtime_history": snapshot_path} if snapshot_path else {}
            ),
        },
    )

    sched = build_data_update_scheduler()
    if not isinstance(sched, DataUpdateScheduler):
        raise RuntimeError("data_update_scheduler_composition_root_invalid")
    print(f"task.metadata.trader_types={task.metadata.get('trader_types')}")
    print(f"task.metadata.plan_generation={task.metadata.get('plan_generation')}")
    print(f"task.metadata.stock_selection_snapshot_paths={task.metadata.get('stock_selection_snapshot_paths')}")
    ok = bool(sched._execute_trader_plan_export(task, trace_id))  # noqa: SLF001 (intentional debug entry)
    effective_as_of_date = str(task.metadata.get("as_of_date") or as_of_date)
    print(
        f"handler_ok={ok} trace_id={trace_id} task_id={task_id} "
        f"requested_as_of_date={as_of_date} effective_as_of_date={effective_as_of_date}"
    )

    if ok and not bool(args.skip_refresh_brief):
        from zservices.preflight.trading_plan_briefing_service import (
            generate_trading_plan_briefing_report,
        )

        brief = generate_trading_plan_briefing_report(
            as_of_date=effective_as_of_date,
            write=True,
        )
        print(
            "artifact.trading_plan_brief.status="
            f"{brief.get('status')} path=runtime_data/trading_plan_brief_last.json"
        )

    out_dir = Path("reports") / "trader_plans" / effective_as_of_date
    expected = ["trading_plan_baseline.json", "trading_plan_final.json"] + [
        f"trading_plan_{tt}.json" for tt in ["stable", "trend", "opportunistic", "explorer"]
    ]
    for name in expected:
        p = out_dir / name
        path_s = str(p).replace("\\", "/")
        print(f"artifact.plan.exists={p.exists()} path={path_s}")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
