"""
文件路径：tools/show_ai_trading_decision_forward_evaluation.py
文件名：show_ai_trading_decision_forward_evaluation.py
文件职责：在 Docker 内只读输出 AI 组合决策 F/A 账户结果与 R RAW 动作归因前瞻评价。
"""

from __future__ import annotations

import argparse
import json
import sys

from zservices.preflight.ai_trading_decision_forward_evaluation_service import (
    build_ai_trading_decision_forward_evaluation,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Show research-only F/R/A forward evaluation")
    parser.add_argument("--project-root", default=".")
    parser.add_argument(
        "--research-root",
        default="ai_trading/runtime",
    )
    parser.add_argument("--formal-account-root", default="runtime_data/accounting")
    parser.add_argument(
        "--outcome-end-date",
        default=None,
        help="可选的结果截止交易日（YYYY-MM-DD），用于只读定位单个前瞻窗口",
    )
    args = parser.parse_args()
    payload = build_ai_trading_decision_forward_evaluation(
        project_root=args.project_root,
        research_root=args.research_root,
        formal_account_root=args.formal_account_root,
        outcome_end_date=args.outcome_end_date,
    )
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0 if str(payload.get("status") or "") != "unavailable" else 2


if __name__ == "__main__":
    raise SystemExit(main())
