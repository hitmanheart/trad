#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_research_account_snapshots.py
文件名：build_research_account_snapshots.py
文件职责：基于历史 stock_selection 日期集合，生成隔离研究账户快照与 seat ledger，供 raw vs formal 隔离分析复用。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.trading.max_position_size_offline_compare_service import (
    _build_research_account_snapshots,
)


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _collect_days(*, snapshot_root: Path, start_date: str, end_date: str) -> list[str]:
    out: list[str] = []
    for path in sorted(snapshot_root.glob("*_stock_selection_by_trader.json")):
        day = path.name[:10]
        if len(day) != 10:
            continue
        if day < str(start_date) or day > str(end_date):
            continue
        out.append(day)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="生成隔离研究账户快照（基于 stock_selection 日期集合）")
    parser.add_argument("--start-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument("--initial-cash", type=float, default=100000.0)
    parser.add_argument("--output-root", default="temp/research_accounts")
    parser.add_argument("--tag", default="research_2024")
    args = parser.parse_args()

    snapshot_root = Path(str(args.snapshot_root))
    if not snapshot_root.exists():
        raise SystemExit(f"snapshot_root_not_found:{snapshot_root.as_posix()}")

    days = _collect_days(
        snapshot_root=snapshot_root,
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )
    if not days:
        raise SystemExit("research_account_snapshot_days_empty")

    payload = _build_research_account_snapshots(
        days=list(days),
        initial_cash=float(args.initial_cash),
        fp_sha12=str(args.tag),
    )
    out = {
        "status": "ok",
        "inputs": {
            "start_date": str(args.start_date),
            "end_date": str(args.end_date),
            "snapshot_root": snapshot_root.as_posix(),
            "initial_cash": float(args.initial_cash),
            "tag": str(args.tag),
        },
        "days": {
            "count": int(len(days)),
            "first_day": str(days[0]),
            "last_day": str(days[-1]),
        },
        "research_account": payload,
        "facts_only": True,
    }

    output_root = Path(str(args.output_root))
    _safe_write_json(output_root / f"{str(args.tag)}_research_account_last.json", out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
