"""
文件路径：tools/recover_ai_trading_decision_epoch.py
文件名：recover_ai_trading_decision_epoch.py
文件职责：提供A轨研究账户纪元恢复的只读计划和一次性执行入口。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from zservices.preflight.ai_trading_decision_epoch_recovery_service import (
    execute_ai_trading_decision_epoch_recovery,
    plan_ai_trading_decision_epoch_recovery,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Recover the isolated A-track research account epoch")
    parser.add_argument("command", choices=("plan", "apply"))
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--research-root", default="ai_trading/runtime")
    parser.add_argument("--formal-account-root", default="runtime_data/accounting")
    parser.add_argument("--seed-date", required=True)
    parser.add_argument("--execution-date", required=True)
    parser.add_argument("--recovery-id", required=True)
    args = parser.parse_args()
    project_root = Path(str(args.project_root))
    research_root = Path(str(args.research_root))
    formal_account_root = Path(str(args.formal_account_root))
    seed_date = str(args.seed_date)
    execution_date = str(args.execution_date)
    recovery_id = str(args.recovery_id)
    if args.command == "plan":
        result = plan_ai_trading_decision_epoch_recovery(
            project_root=project_root,
            research_root=research_root,
            formal_account_root=formal_account_root,
            seed_date=seed_date,
            execution_date=execution_date,
            recovery_id=recovery_id,
        )
    else:
        result = execute_ai_trading_decision_epoch_recovery(
            project_root=project_root,
            research_root=research_root,
            formal_account_root=formal_account_root,
            seed_date=seed_date,
            execution_date=execution_date,
            recovery_id=recovery_id,
        )
    sys.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
    return 0 if str(result.get("status") or "") in {"ready", "completed", "busy"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
