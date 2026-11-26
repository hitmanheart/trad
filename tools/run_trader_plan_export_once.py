#!/usr/bin/env python3
"""
文件路径：tools/run_trader_plan_export_once.py
文件名：run_trader_plan_export_once.py
文件职责：向正式 scheduler 提交一次计划导出请求，并输出可查回执的 request ID。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="提交计划导出请求，返回 request ID。")
    ap.add_argument("--as-of-date", help="YYYY-MM-DD，省略时使用最新选股快照")
    ap.add_argument(
        "--plan-mode",
        default="generate_if_missing",
        choices=("generate_if_missing", "force_regenerate", "read_only"),
        help="计划生成模式",
    )
    args = ap.parse_args()

    payload: dict[str, object] = {
        "as_of_date_mode": "latest_snapshot",
        "plan_generation": {"mode": args.plan_mode},
    }
    if args.as_of_date:
        try:
            as_of_date = date.fromisoformat(args.as_of_date).isoformat()
        except ValueError:
            ap.error("--as-of-date 必须是有效日期，格式 YYYY-MM-DD")
        snapshot_path = (
            Path("runtime_data/stock_selection_history")
            / f"{as_of_date}_stock_selection_by_trader.json"
        )
        from zservices.preflight.local_data_coverage_service import (
            resolve_effective_as_of_date_from_snapshot_paths,
        )

        snapshot_day, _ = resolve_effective_as_of_date_from_snapshot_paths(
            snapshot_paths={"runtime_history": snapshot_path.as_posix()},
        )
        if snapshot_day != as_of_date:
            ap.error(f"未找到内容日期一致的选股快照 {snapshot_path.as_posix()}")
        payload.update(
            as_of_date_mode="explicit",
            as_of_date=as_of_date,
            stock_selection_snapshot_path=snapshot_path.as_posix(),
        )

    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request

    request = submit_task_request(
        request_type="trader_plan_export",
        payload=payload,
        source="cli:trader_plan_export_once",
    )
    sys.stdout.write(json.dumps({"status": "submitted", "request_id": request["request_id"]}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
