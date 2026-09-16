"""
文件路径：tools/run_ai_trading_decision_shadow.py
文件名：run_ai_trading_decision_shadow.py
文件职责：提供隔离 A AI 业务轨/R 对照轨日级 prepare/finalize Docker CLI，不调用主机模型。
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from contextlib import redirect_stdout
from pathlib import Path

from zinfra.di.bootstrap import initialize_services
from zservices.preflight.ai_trading_decision_exchange_service import (
    DEFAULT_POLICY_PATH,
    DEFAULT_RESEARCH_ROOT,
)
from zservices.preflight.ai_trading_decision_shadow_service import (
    ensure_current_ai_trading_decision_outbox,
    finalize_ai_trading_decision_shadow_plan,
    finalize_pending_ai_trading_decision_shadow_plans,
    prepare_ai_trading_decision_shadow_day,
    prepare_ai_trading_decision_validation_rerun,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI trading-decision isolated business track")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--policy-path", default=str(DEFAULT_POLICY_PATH))
    parser.add_argument("--research-root", default=str(DEFAULT_RESEARCH_ROOT))
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser("prepare")
    prepare.add_argument("--as-of-date", required=True)
    prepare.add_argument("--selector-snapshot", required=True)
    prepare.add_argument("--seed-account-root", default="runtime_data/accounting")
    prepare.add_argument("--formal-plan")
    prepare.add_argument("--market-breadth")
    prepare.add_argument("--previous-as-of-date")
    prepare.add_argument("--rl-serving-registry")
    prepare.add_argument("--authorized-rerun-incident-id", dest="incident_recovery_id")

    validation_rerun = subparsers.add_parser("prepare-validation-rerun")
    validation_rerun.add_argument("--original-request-id", required=True)
    validation_rerun.add_argument("--failure-reason", required=True)
    validation_rerun.add_argument(
        "--source",
        default="operator_authorized_validation_recovery",
    )

    ensure = subparsers.add_parser("ensure-current-outbox")
    ensure.add_argument("--execution-date", required=True)
    ensure.add_argument("--seed-account-root", default="runtime_data/accounting")
    ensure.add_argument("--rl-serving-registry")

    finalize = subparsers.add_parser("finalize")
    finalize.add_argument("--request-id", required=True)
    finalize.add_argument("--rl-serving-registry")

    pending = subparsers.add_parser("finalize-pending")
    pending.add_argument("--max-requests", type=int, default=20)
    pending.add_argument("--rl-serving-registry")
    return parser


def _redirect_console_logs_to_stderr() -> None:
    """Keep diagnostic logging off the CLI's machine-readable stdout."""
    loggers = [logging.getLogger()]
    loggers.extend(
        logger
        for logger in logging.Logger.manager.loggerDict.values()
        if isinstance(logger, logging.Logger)
    )
    for logger in loggers:
        for handler in logger.handlers:
            if (
                bool(getattr(handler, "_trad_managed_handler", False))
                and isinstance(handler, logging.StreamHandler)
                and not isinstance(handler, logging.FileHandler)
            ):
                handler.setStream(sys.stderr)


def main() -> int:
    args = _parser().parse_args()
    project_root = Path(str(args.project_root))
    policy_path = Path(str(args.policy_path))
    research_root = Path(str(args.research_root))
    # This CLI is consumed by the Windows host runner as a one-line JSON
    # protocol.  Service bootstrap logs are diagnostic output and must not
    # corrupt that stdout contract.
    with redirect_stdout(sys.stderr):
        _redirect_console_logs_to_stderr()
        initialize_services()
        _redirect_console_logs_to_stderr()
        if args.command == "prepare":
            result = prepare_ai_trading_decision_shadow_day(
                as_of_date=str(args.as_of_date),
                selector_snapshot_path=Path(str(args.selector_snapshot)),
                seed_account_root=Path(str(args.seed_account_root)),
                previous_as_of_date=(str(args.previous_as_of_date) if str(args.previous_as_of_date or "").strip() else None),
                formal_plan_path=(Path(str(args.formal_plan)) if str(args.formal_plan or "").strip() else None),
                market_breadth_path=(Path(str(args.market_breadth)) if str(args.market_breadth or "").strip() else None),
                trader_rl_serving_registry_path=(str(args.rl_serving_registry) if str(args.rl_serving_registry or "").strip() else None),
                incident_recovery_id=(str(args.incident_recovery_id) if str(args.incident_recovery_id or "").strip() else None),
                project_root=project_root,
                policy_path=policy_path,
                research_root=research_root,
            )
        elif args.command == "prepare-validation-rerun":
            result = prepare_ai_trading_decision_validation_rerun(
                original_request_id=str(args.original_request_id),
                error=RuntimeError(str(args.failure_reason)),
                source=str(args.source),
                project_root=project_root,
                policy_path=policy_path,
                research_root=research_root,
            )
        elif args.command == "ensure-current-outbox":
            result = ensure_current_ai_trading_decision_outbox(
                execution_date=str(args.execution_date),
                seed_account_root=Path(str(args.seed_account_root)),
                trader_rl_serving_registry_path=(str(args.rl_serving_registry) if str(args.rl_serving_registry or "").strip() else None),
                project_root=project_root,
                policy_path=policy_path,
                research_root=research_root,
            )
        elif args.command == "finalize":
            result = finalize_ai_trading_decision_shadow_plan(
                request_id=str(args.request_id),
                trader_rl_serving_registry_path=(str(args.rl_serving_registry) if str(args.rl_serving_registry or "").strip() else None),
                project_root=project_root,
                policy_path=policy_path,
                research_root=research_root,
            )
        else:
            result = finalize_pending_ai_trading_decision_shadow_plans(
                max_requests=int(args.max_requests),
                trader_rl_serving_registry_path=(str(args.rl_serving_registry) if str(args.rl_serving_registry or "").strip() else None),
                project_root=project_root,
                policy_path=policy_path,
                research_root=research_root,
            )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    failure_statuses = {"busy", "failed", "input_unavailable"}
    return 2 if str(result.get("status") or "") in failure_statuses else 0


if __name__ == "__main__":
    raise SystemExit(main())
