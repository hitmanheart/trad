#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_structure_intent_phase1a_probe.py
文件名：build_structure_intent_phase1a_probe.py
文件职责：命令行生成 fix-learn-1 Phase 1a/1b/1c 结构意图 research-only 摘要或 tmp 产物。
"""

from __future__ import annotations

import argparse
import json

from zservices.preflight.research_replay_sandbox.index_service import (
    STRUCTURE_INTENT_PHASE1A_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    STRUCTURE_INTENT_PHASE1A_SYMBOL_SCOPE_SNAPSHOT_CANDIDATES as SYMBOL_SCOPE_SNAPSHOT_CANDIDATES,
    STRUCTURE_INTENT_PHASE1A_SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS as SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS,
    generate_structure_intent_phase1a_probe_report,
)


def _parse_csv_ints(value: str) -> list[int]:
    out: list[int] = []
    for part in str(value or "").split(","):
        item = part.strip()
        if not item:
            continue
        out.append(int(item))
    return out


def _parse_csv_strings(value: str | None) -> list[str] | None:
    if value is None:
        return None
    out = [part.strip() for part in str(value).split(",") if part.strip()]
    return out or None


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    ap.add_argument("--stock-daily-root", default="trad_data/unified/raw/stock/stock_daily/daily")
    ap.add_argument("--stock-behavior-root", default="trad_data/unified/derived/stock_behavior/daily")
    ap.add_argument("--mode", default="phase1a_labels", choices=["phase1a_labels", "phase1b_scores"])
    ap.add_argument("--window-ends", default=None, help="逗号分隔 YYYY-MM-DD；为空时读取最近 latest-n 个快照")
    ap.add_argument("--latest-n", type=int, default=3)
    ap.add_argument("--horizons", default="5,10", help="逗号分隔未来交易日长度，例如 5,10")
    ap.add_argument(
        "--symbol-scope",
        default=SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS,
        choices=[SYMBOL_SCOPE_SNAPSHOT_CANDIDATES, SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS],
        help="结构意图打分股票范围；stock_daily_symbols 用于 LGBM research-only 覆盖率补齐。",
    )
    ap.add_argument(
        "--output-root",
        default=str(DEFAULT_OUTPUT_ROOT),
        help="research-only 写盘输出根目录",
    )
    ap.add_argument("--no-write", action="store_true", help="Phase 1a 固定 no-write；该参数用于显式声明边界")
    ap.add_argument("--write", action="store_true", help="Phase 1c research-only tmp 写盘")
    return ap.parse_args()


def main() -> int:
    args = _parse_args()
    report = generate_structure_intent_phase1a_probe_report(
        snapshot_root=str(args.snapshot_root),
        stock_daily_root=str(args.stock_daily_root),
        stock_behavior_root=str(args.stock_behavior_root),
        window_ends=_parse_csv_strings(args.window_ends),
        latest_n=int(args.latest_n),
        horizons=_parse_csv_ints(args.horizons),
        mode=str(args.mode),
        symbol_scope=str(args.symbol_scope),
        output_root=str(args.output_root),
        write=bool(args.write and not args.no_write),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
