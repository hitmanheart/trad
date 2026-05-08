#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/raw_snapshot_coverage_audit.py
文件名：raw_snapshot_coverage_audit.py
主要功能/职责：
- 仅基于本地落盘文件，对关键“按交易日落盘”的 raw snapshot 数据做覆盖率审计（facts-only）。
- 不触发任何下载，不依赖数据库，不修改业务行为；用于定位“数据缺口/链路损坏/落盘漂移”。

输出：
- 默认打印简明摘要；
- 可选写入 `runtime_data/raw_snapshot_coverage_last.json`（facts-only SSOT）。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from zservices.preflight.raw_snapshot_coverage_audit_service import (
    OUT_LAST_DEFAULT,
    generate_raw_snapshot_coverage_audit_report,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--end-day", default=None, help="YYYYMMDD/YYYY-MM-DD；默认昨天")
    ap.add_argument("--lookback-years", type=float, default=3.0, help="默认近3年")
    ap.add_argument("--write", action="store_true", help="写入 runtime_data/raw_snapshot_coverage_last.json")
    args = ap.parse_args()

    payload: dict[str, Any] = generate_raw_snapshot_coverage_audit_report(
        end_day=str(args.end_day).strip() if args.end_day else None,
        lookback_years=float(args.lookback_years),
        write=bool(args.write),
    )
    if str(payload.get("status") or "") != "success":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2

    # 简明控制台输出（便于人工查看）
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    end_day = str(inputs.get("end_day") or "")
    start_day = str(inputs.get("start_day") or "")
    datasets = payload.get("datasets") if isinstance(payload.get("datasets"), list) else []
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
    macro = payload.get("macro") if isinstance(payload.get("macro"), dict) else {}
    print(f"macro: latest={macro.get('latest_version_day')} lag_days={macro.get('lag_days_vs_end_day')}")
    breadth = payload.get("market_breadth_history") if isinstance(payload.get("market_breadth_history"), dict) else {}
    print(
        "market_breadth_history: "
        f"status={breadth.get('status')} present={breadth.get('present_in_window')}/"
        f"{breadth.get('open_days_in_window')} latest={breadth.get('latest_history_day')}"
    )
    sector_global = payload.get("sector_global_snapshots") if isinstance(payload.get("sector_global_snapshots"), dict) else {}
    print(f"sector_global_snapshots: status={sector_global.get('status')} missing={sector_global.get('missing')}")
    readiness = payload.get("rl_raw_env_facts_readiness") if isinstance(payload.get("rl_raw_env_facts_readiness"), dict) else {}
    print(f"rl_raw_env_facts_readiness: status={readiness.get('status')} blockers={readiness.get('blockers')}")

    if args.write:
        print(f"wrote: {OUT_LAST_DEFAULT.as_posix()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
