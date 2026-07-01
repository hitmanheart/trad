#!/usr/bin/env python3
"""
文件路径: tools/diagnostics/d1d2_evidence_chain_report.py
文件名: d1d2_evidence_chain_report.py
主要功能/职责: 生成 D1/D2 "证据链完整性"facts-only 报告（不跑回测、不下载数据）。
说明：该脚本是 CLI 包装层，核心逻辑位于 zservices/preflight/d1d2_evidence_chain_service.py
（供调度器/服务复用，避免脑裂）。

输出:
- runtime_data/d1d2_evidence_chain_last.json
- runtime_data/d1d2_evidence_chain_history/d1d2_evidence_chain_<ts>_<run_id>.json

报告聚合的 SSOT 证据包括:
- 选股快照: runtime_data/stock_selection_history/<as_of>_stock_selection_by_trader.json（含 universe_exclusions）
- 交易计划: reports/trader_plans/<as_of>/trading_plan_final.json（通过 current formal helper 解析；含 diagnostics.universe_exclusions / executable_orders.summary）
- 离线评估: runtime_data/trading_plan_offline_eval_last.json（含 inputs.plan_diagnostics_window_end）
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.readout.index_service import (
    D1D2_EVIDENCE_CHAIN_OUT_LAST as OUT_LAST,
    generate_d1d2_evidence_chain_report,
    summarize_d1d2_evidence_chain_issues,
)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="D1/D2 evidence chain facts-only report")
    p.add_argument(
        "--plan-root",
        default="reports/trader_plans",
        help="Plan root directory containing YYYY-MM-DD subdirs (default: reports/trader_plans)",
    )
    p.add_argument(
        "--offline-eval-last",
        default=str((Path("runtime_data") / "trading_plan_offline_eval_last.json").as_posix()),
        help="Offline-eval last json path (default: runtime_data/trading_plan_offline_eval_last.json)",
    )
    p.add_argument(
        "--as-of-date",
        default="",
        help="Explicit as_of_date (YYYY-MM-DD). If omitted, resolve from plan-root dirs and trading calendar.",
    )
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    report = generate_d1d2_evidence_chain_report(
        plan_root=str(args.plan_root),
        offline_eval_last=str(args.offline_eval_last),
        as_of_date=str(args.as_of_date or "").strip() or None,
        write=True,
    )
    issues = summarize_d1d2_evidence_chain_issues(report if isinstance(report, dict) else {})

    hard_failed = bool(issues.get("hard_failed"))
    print("d1d2_evidence_chain_report ok" if not hard_failed else "d1d2_evidence_chain_report HARD_FAILED")
    print(f"as_of_date {issues.get('as_of_date')}")
    print(f"wrote {OUT_LAST}")
    if hard_failed:
        print(f"hard_missing={issues.get('hard_missing')}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
