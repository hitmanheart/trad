"""
文件路径：tools/run_ai_trading_decision_historical_replay.py
文件名：run_ai_trading_decision_historical_replay.py
文件职责：执行 AI 历史回放的 PIT 输入预检并写入隔离 replay 根。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from zinfra.di.bootstrap import initialize_services
from zservices.preflight.ai_trading_decision_historical_replay_service import (
    audit_ai_historical_replay_run,
    build_ai_historical_replay_preflight,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="AI historical replay PIT preflight")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--replay-id", required=True)
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--days", default="", help="逗号分隔的明确决策日；用于跳过已审计的不合格日期")
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument(
        "--audit",
        action="store_true",
        help="只读审计 replay 根 manifest、validator 和逐日历史阶段一致性",
    )
    args = parser.parse_args()
    initialize_services()
    if args.audit:
        result = audit_ai_historical_replay_run(
            replay_id=str(args.replay_id),
            project_root=Path(str(args.project_root)),
        )
    else:
        if not str(args.start_date).strip() or not str(args.end_date).strip():
            parser.error("--start-date 与 --end-date 在非 --audit 模式下必填")
        result = build_ai_historical_replay_preflight(
            replay_id=str(args.replay_id),
            start_date=str(args.start_date),
            end_date=str(args.end_date),
            project_root=Path(str(args.project_root)),
            write_manifest=not bool(args.no_write),
            requested_days=[x.strip() for x in str(args.days).split(",") if x.strip()] or None,
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if str(result.get("status") or "") in {"valid", "partial"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
