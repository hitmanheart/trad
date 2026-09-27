#!/usr/bin/env python3
"""
文件路径：tools/run_research_iofast_runner.py
文件名：run_research_iofast_runner.py
文件职责：在 scheduler_iofast 中显式领取并执行一个已由正式 scheduler 创建的 research job。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys

from zservices.jobs.data_update_scheduler.research_iofast_runner import (
    ResearchJobStore,
    run_research_job_once,
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one explicit research_iofast job")
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--job-id")
    selector.add_argument("--next", action="store_true")
    selector.add_argument("--rerun-job-id")
    return parser.parse_args()


def _bootstrap_calendar_facades() -> None:
    """Initialize the existing DI-owned calendar facade before claim checks."""

    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())


def main() -> int:
    args = _parse_args()
    if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() != "research_iofast":
        print(json.dumps({"status": "error", "reason": "research_iofast_lane_required"}, ensure_ascii=False))
        return 2
    store = ResearchJobStore()
    if args.rerun_job_id:
        result = store.rerun(job_id=str(args.rerun_job_id))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    _bootstrap_calendar_facades()
    job_id = str(args.job_id or "")
    if args.next:
        job_id = str(store.next_claimable_job_id() or "")
    if not job_id:
        print(json.dumps({"status": "skipped", "reason": "no_claimable_research_job"}, ensure_ascii=False))
        return 0
    result = run_research_job_once(job_id=job_id, runner_id=f"{socket.gethostname()}:{os.getpid()}", store=store)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if str(result.get("status") or "") in {"succeeded", "skipped"} else 1


if __name__ == "__main__":
    sys.exit(main())
