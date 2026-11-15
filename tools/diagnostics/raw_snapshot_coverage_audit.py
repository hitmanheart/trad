#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/raw_snapshot_coverage_audit.py
文件名：raw_snapshot_coverage_audit.py
主要功能/职责：
- 仅基于本地落盘文件，对关键"按交易日落盘"的 raw snapshot 数据做覆盖率审计（facts-only）。
- 不触发任何下载，不依赖数据库，不修改业务行为；用于定位"数据缺口/链路损坏/落盘漂移"。

输出：
- 默认打印简明摘要；
- 可选写入 `runtime_data/raw_snapshot_coverage_last.json`（facts-only SSOT）。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from zservices.preflight.governance_inventory.index_service import (
    RAW_SNAPSHOT_OUT_LAST_DEFAULT,
    RawSnapshotCoveragePayload,
    generate_raw_snapshot_coverage_audit_report,
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--end-day", default=None, help="YYYYMMDD/YYYY-MM-DD；默认昨天")
    ap.add_argument("--lookback-years", type=float, default=3.0, help="默认近3年")
    ap.add_argument("--write", action="store_true", help="写入 runtime_data/raw_snapshot_coverage_last.json")
    args = ap.parse_args()

    payload: RawSnapshotCoveragePayload = generate_raw_snapshot_coverage_audit_report(
        end_day=str(args.end_day).strip() if args.end_day else None,
        lookback_years=float(args.lookback_years),
        write=bool(args.write),
    )
    if str(payload.get("status") or "") != "success":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2

    # 简明控制台输出（便于人工查看）
    inputs = _as_dict(payload.get("inputs"))
    end_day = str(inputs.get("end_day") or "")
    start_day = str(inputs.get("start_day") or "")
    datasets = _as_list(payload.get("datasets"))
    open_days_in_window = None
    if datasets and isinstance(datasets[0], dict):
        open_days_in_window = datasets[0].get("open_days_in_window")
    print(f"end_day={end_day} start_day={start_day} open_days_in_window={open_days_in_window}")
    for r in datasets:
        if not isinstance(r, dict):
            continue
        print(
            f"{r['key']}: missing={r['missing_in_window']} latest={r['latest_present_day']} dir={r['dir']} required={r['required_each_open_day']}"
        )
    macro = _as_dict(payload.get("macro"))
    print(f"macro: latest={macro.get('latest_version_day')} lag_days={macro.get('lag_days_vs_end_day')}")
    breadth = _as_dict(payload.get("market_breadth_history"))
    print(
        "market_breadth_history: "
        f"status={breadth.get('status')} present={breadth.get('present_in_window')}/"
        f"{breadth.get('open_days_in_window')} latest={breadth.get('latest_history_day')}"
    )
    sector_global = _as_dict(payload.get("sector_global_snapshots"))
    print(f"sector_global_snapshots: status={sector_global.get('status')} missing={sector_global.get('missing')}")
    readiness = _as_dict(payload.get("rl_raw_env_facts_readiness"))
    print(
        "rl_raw_env_facts_readiness: "
        f"status={readiness.get('status')} scope={readiness.get('assessment_scope')} "
        f"window_days={readiness.get('research_window_calendar_days')} "
        f"blockers={readiness.get('blockers')} historical_limitations={readiness.get('historical_limitations')}"
    )

    if args.write:
        publication_status = str(payload.get("publication_status") or "")
        if publication_status == "written":
            print(f"wrote: {RAW_SNAPSHOT_OUT_LAST_DEFAULT.as_posix()}")
        elif publication_status == "skipped_older_as_of":
            print(f"preserved newer latest: {RAW_SNAPSHOT_OUT_LAST_DEFAULT.as_posix()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
