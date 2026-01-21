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
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

CALENDAR_SSOT = Path("trad_data/unified/trading_calendar.csv")
OUT_LAST = Path("runtime_data/raw_snapshot_coverage_last.json")


@dataclass(frozen=True)
class DatasetSpec:
    key: str
    rel_dir: str
    filename_regex: str
    required_each_open_day: bool
    note: str


DATASETS: list[DatasetSpec] = [
    DatasetSpec(
        key="stock_daily_snapshot",
        rel_dir="trad_data/unified/raw/stock/stock_daily/daily",
        filename_regex=r"^(\d{8})_stock_daily\.csv$",
        required_each_open_day=True,
        note="Tushare daily 批量快照（交易日应有）",
    ),
    DatasetSpec(
        key="stock_fundamental_snapshot",
        rel_dir="trad_data/unified/raw/stock/fundamental/daily",
        filename_regex=r"^(\d{8})_fundamental\.csv$",
        required_each_open_day=True,
        note="Tushare daily_basic 快照（交易日应有）",
    ),
    DatasetSpec(
        key="share_capital_snapshot",
        rel_dir="trad_data/unified/raw/stock/share_capital/daily",
        filename_regex=r"^(\d{8})_share_capital\.csv$",
        required_each_open_day=True,
        note="由 fundamental snapshot 派生（交易日应有）",
    ),
    DatasetSpec(
        key="index_daily_snapshot",
        rel_dir="trad_data/unified/raw/index/daily",
        filename_regex=r"^(\d{8})_index_daily\.csv$",
        required_each_open_day=True,
        note="指数日线快照（交易日应有；按日聚合多 ts_code）",
    ),
    DatasetSpec(
        key="fund_flow_snapshot",
        rel_dir="trad_data/unified/raw/fund/flow",
        filename_regex=r"^fund_flow_(\d{8})\.csv$",
        required_each_open_day=True,
        note="资金流向 moneyflow（交易日应有）",
    ),
    DatasetSpec(
        key="enhanced_moneyflow_snapshot",
        rel_dir="trad_data/unified/raw/fund/moneyflow",
        filename_regex=r"^(\d{8})_moneyflow\.csv$",
        required_each_open_day=True,
        note="增强资金流快照（交易日应有；用于后处理派生 symbol 文件）",
    ),
    DatasetSpec(
        key="dragon_tiger_snapshot",
        rel_dir="trad_data/unified/raw/dragon_tiger",
        filename_regex=r"^(\d{8})_dragon_tiger\.csv$",
        required_each_open_day=False,
        note="龙虎榜 top_list（并非每个交易日必然有上榜；缺失可视作 no_data）",
    ),
    DatasetSpec(
        key="institutional_flow_snapshot",
        rel_dir="trad_data/unified/raw/fund/institutional_flow/daily",
        filename_regex=r"^(\d{8})_institutional_flow\.csv$",
        required_each_open_day=False,
        note="大宗交易 block_trade（并非每个交易日必然有记录；缺失可视作 no_data）",
    ),
]


def _read_open_days_upto(*, end_day: str) -> list[str]:
    if not CALENDAR_SSOT.exists():
        return []
    raw = CALENDAR_SSOT.read_text(encoding="utf-8").splitlines()
    open_days: list[str] = []
    for line in raw:
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        day = parts[0].replace("-", "")[:8]
        try:
            is_open = int(parts[1])
        except Exception:
            continue
        if is_open != 1:
            continue
        if day <= end_day:
            open_days.append(day)
    return sorted(set(open_days))


def _resolve_end_day(arg_end: str | None) -> str:
    if arg_end:
        return arg_end.replace("-", "")[:8]
    # 默认：昨天（避免把“今天未收盘/未落盘”误判为缺口）
    return (datetime.now() - timedelta(days=1)).strftime("%Y%m%d")


def _present_days_for_dataset(spec: DatasetSpec) -> set[str]:
    root = Path(spec.rel_dir)
    if not root.exists():
        return set()
    pat = re.compile(spec.filename_regex)
    out: set[str] = set()
    for p in root.glob("*.csv"):
        m = pat.match(p.name)
        if m:
            out.add(m.group(1))
    return out


def _audit_one(
    spec: DatasetSpec,
    *,
    open_days: list[str],
    start_day: str,
) -> dict[str, Any]:
    present = _present_days_for_dataset(spec)
    window = [d for d in open_days if d >= start_day]
    missing = [d for d in window if d not in present]
    latest = max(present) if present else None
    return {
        "key": spec.key,
        "dir": spec.rel_dir,
        "required_each_open_day": bool(spec.required_each_open_day),
        "note": spec.note,
        "latest_present_day": latest,
        "open_days_in_window": len(window),
        "present_in_window": len([d for d in window if d in present]),
        "missing_in_window": len(missing),
        "missing_sample": missing[:10],
        "missing_tail_sample": missing[-10:] if len(missing) > 10 else missing,
    }


def _audit_macro(*, end_day: str) -> dict[str, Any]:
    macro_dir = Path("trad_data/unified/raw/macro")
    pat = re.compile(r"^(\d{8})_macro\.csv$")
    versions: list[str] = []
    if macro_dir.exists():
        for p in macro_dir.glob("*.csv"):
            m = pat.match(p.name)
            if m:
                versions.append(m.group(1))
    versions = sorted(set(versions))
    latest = versions[-1] if versions else None
    lag_days: int | None = None
    if latest:
        try:
            lag_days = (datetime.strptime(end_day, "%Y%m%d") - datetime.strptime(latest, "%Y%m%d")).days
        except Exception:
            lag_days = None
    return {
        "key": "macro_global_versioned",
        "dir": macro_dir.as_posix(),
        "note": "宏观数据（global_versioned）；关注“最近版本日期”与滞后天数",
        "latest_version_day": latest,
        "versions_total": len(versions),
        "lag_days_vs_end_day": lag_days,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--end-day", default=None, help="YYYYMMDD/YYYY-MM-DD；默认昨天")
    ap.add_argument("--lookback-years", type=float, default=3.0, help="默认近3年")
    ap.add_argument("--write", action="store_true", help="写入 runtime_data/raw_snapshot_coverage_last.json")
    args = ap.parse_args()

    end_day = _resolve_end_day(args.end_day)
    open_days = _read_open_days_upto(end_day=end_day)
    if not open_days:
        cal_path = CALENDAR_SSOT.as_posix()
        payload = {
            "status": "error",
            "error": f"calendar SSOT unavailable: {cal_path}",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "facts_only": True,
        }
        if args.write:
            OUT_LAST.parent.mkdir(parents=True, exist_ok=True)
            OUT_LAST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2

    start_day = (datetime.strptime(end_day, "%Y%m%d") - timedelta(days=int(args.lookback_years * 365.25))).strftime(
        "%Y%m%d"
    )

    results = [_audit_one(spec, open_days=open_days, start_day=start_day) for spec in DATASETS]
    macro = _audit_macro(end_day=end_day)

    payload: dict[str, Any] = {
        "status": "success",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "inputs": {
            "end_day": end_day,
            "lookback_years": float(args.lookback_years),
            "start_day": start_day,
            "calendar_path": CALENDAR_SSOT.as_posix(),
        },
        "datasets": results,
        "macro": macro,
    }

    # 简明控制台输出（便于人工查看）
    print(f"end_day={end_day} start_day={start_day} open_days_in_window={len([d for d in open_days if d >= start_day])}")
    for r in results:
        print(
            f"{r['key']}: missing={r['missing_in_window']} latest={r['latest_present_day']} dir={r['dir']} required={r['required_each_open_day']}"
        )
    print(f"macro: latest={macro.get('latest_version_day')} lag_days={macro.get('lag_days_vs_end_day')}")

    if args.write:
        OUT_LAST.parent.mkdir(parents=True, exist_ok=True)
        OUT_LAST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote: {OUT_LAST.as_posix()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
