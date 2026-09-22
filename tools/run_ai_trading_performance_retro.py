"""
文件路径：tools/run_ai_trading_performance_retro.py
文件名：run_ai_trading_performance_retro.py
文件职责：在 Docker 内准备或验证 AI 周/月 performance-retro 研究产物。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from zservices.preflight.ai_trading_performance_retro_service import (
    prepare_ai_trading_performance_retro,
    validate_ai_trading_performance_retro,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare or validate AI performance retro")
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare")
    prepare.add_argument("--period-kind", choices=("weekly", "monthly"), required=True)
    prepare.add_argument("--reference-date", default=date.today().isoformat())
    prepare.add_argument("--project-root", default=".")
    prepare.add_argument("--research-root", default="ai_trading/runtime")
    prepare.add_argument("--formal-account-root", default="runtime_data/accounting")
    prepare.add_argument("--calendar-path", default="trad_data/unified/trading_calendar.csv")
    validate = subparsers.add_parser("validate")
    validate.add_argument("--period-root", required=True)
    validate.add_argument("--raw-review-path", required=True)
    validate.add_argument("--project-root", default=".")
    validate.add_argument(
        "--review-schema-path",
        default="config/schemas/ai_trading_performance_retro_v1.schema.json",
    )
    args = parser.parse_args()
    if args.command == "prepare":
        payload = prepare_ai_trading_performance_retro(
            period_kind=args.period_kind,
            reference_date=args.reference_date,
            project_root=args.project_root,
            research_root=args.research_root,
            formal_account_root=args.formal_account_root,
            calendar_path=args.calendar_path,
        )
    else:
        payload = validate_ai_trading_performance_retro(
            period_root=args.period_root,
            raw_review_path=args.raw_review_path,
            project_root=args.project_root,
            review_schema_path=args.review_schema_path,
        )
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    return 0 if str(payload.get("status") or "") in {"ready", "partial", "skipped"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
