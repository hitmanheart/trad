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
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from zservices.jobs.data_update_scheduler.research_iofast_runner import (
    ResearchJobStore,
    run_research_job_once,
)

_MAX_OOS_TIMEOUT_CONTINUATIONS = 4


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one explicit research_iofast job")
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--job-id")
    selector.add_argument("--next", action="store_true")
    selector.add_argument("--rerun-job-id")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--runner-id", default="")
    return parser.parse_args()


def _bootstrap_calendar_facades() -> None:
    """Initialize the existing DI-owned calendar facade before claim checks."""

    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())


class _WorkerSignal(Exception):
    def __init__(self, signum: int) -> None:
        self.signum = signum


def _wait_for_worker(process: subprocess.Popen[bytes], timeout_seconds: int) -> int:
    previous_handlers: dict[signal.Signals, object] = {}

    def interrupt(signum: int, _frame: object) -> None:
        raise _WorkerSignal(signum)

    for signum in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[signum] = signal.signal(signum, interrupt)
    try:
        return int(process.wait(timeout=timeout_seconds) or 0)
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)  # type: ignore[arg-type]


def _terminate_worker_process_group(
    process: subprocess.Popen[bytes], *, grace_seconds: float = 10.0
) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        process.wait()
        return

    deadline = time.monotonic() + max(grace_seconds, 0.0)
    while True:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            break
        if time.monotonic() >= deadline:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            break
        time.sleep(0.1)
    process.wait()


def _run_worker_with_deadline(
    *,
    job_id: str,
    runner_id: str,
    timeout_seconds: int,
    store: ResearchJobStore,
    popen_factory: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
) -> int:
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--job-id",
        job_id,
        "--runner-id",
        runner_id,
        "--worker",
    ]
    process = popen_factory(command, start_new_session=True)
    try:
        return_code = _wait_for_worker(process, timeout_seconds)
        if return_code < 0:
            raise _WorkerSignal(-return_code)
    except subprocess.TimeoutExpired:
        _terminate_worker_process_group(process)
        result = store.fail_claim_after_worker_exit(
            job_id=job_id,
            runner_id=runner_id,
            error_message=f"research_worker_hard_timeout:{timeout_seconds}s",
            timeout_seconds=timeout_seconds,
        )
        if str(result.get("status") or "") == "stale_claim":
            latest = store.get_job(job_id=job_id) or {}
            return 0 if str(latest.get("status") or "") == "succeeded" else 1
        print(
            json.dumps(
                {
                    "status": str(result.get("status") or "failed"),
                    "reason": "research_worker_hard_timeout",
                    "job_id": job_id,
                    "timeout_seconds": timeout_seconds,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 124
    except _WorkerSignal as exc:
        _terminate_worker_process_group(process)
        result = store.fail_claim_after_worker_exit(
            job_id=job_id,
            runner_id=runner_id,
            error_message=f"research_worker_interrupted:signal_{exc.signum}",
        )
        print(
            json.dumps(
                {
                    "status": str(result.get("status") or "failed"),
                    "reason": "research_worker_interrupted",
                    "job_id": job_id,
                    "signal": exc.signum,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 128 + exc.signum
    return int(return_code or 0)


def _run_oos_worker_with_continuations(
    *,
    job_id: str,
    runner_id: str,
    timeout_seconds: int,
    store: ResearchJobStore,
    allow_continuation: bool = False,
    popen_factory: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
) -> int:
    """Optionally resume the same research run after bounded worker timeouts.

    Each child keeps the existing hard deadline.  ``ResearchJobStore.rerun``
    creates a new queue identity while preserving the frozen research run id,
    so completed lookahead checkpoints remain reusable and no second OOS chain
    is introduced. Continuation is opt-in because the declared task timeout is
    otherwise the total budget.
    """

    active_job_id = str(job_id)
    if not allow_continuation:
        return _run_worker_with_deadline(
            job_id=active_job_id,
            runner_id=runner_id,
            timeout_seconds=timeout_seconds,
            store=store,
            popen_factory=popen_factory,
        )
    for continuation in range(_MAX_OOS_TIMEOUT_CONTINUATIONS + 1):
        result = _run_worker_with_deadline(
            job_id=active_job_id,
            runner_id=runner_id,
            timeout_seconds=timeout_seconds,
            store=store,
            popen_factory=popen_factory,
        )
        if result != 124 or continuation >= _MAX_OOS_TIMEOUT_CONTINUATIONS:
            return result
        rerun = store.rerun(job_id=active_job_id)
        next_job_id = str(rerun.get("job_id") or "").strip()
        if not bool(rerun.get("created")) or not next_job_id:
            print(
                json.dumps(
                    {
                        "status": "failed",
                        "reason": "research_oos_timeout_continuation_unavailable",
                        "job_id": active_job_id,
                        "continuation": continuation + 1,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            return 124
        active_job_id = next_job_id
        print(
            json.dumps(
                {
                    "status": "continuing",
                    "reason": "research_oos_timeout_resume_from_checkpoint",
                    "previous_job_id": job_id,
                    "job_id": active_job_id,
                    "continuation": continuation + 1,
                    "max_continuations": _MAX_OOS_TIMEOUT_CONTINUATIONS,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
    return 124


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
    runner_id = str(args.runner_id or f"{socket.gethostname()}:{os.getpid()}")
    _bootstrap_calendar_facades()
    if args.worker:
        result = run_research_job_once(job_id=str(args.job_id or ""), runner_id=runner_id, store=store)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0 if str(result.get("status") or "") in {"succeeded", "skipped"} else 1
    job_id = str(args.job_id or "")
    if args.next:
        job_id = str(store.next_claimable_job_id() or "")
    if not job_id:
        print(json.dumps({"status": "skipped", "reason": "no_claimable_research_job"}, ensure_ascii=False))
        return 0
    payload = store.get_job(job_id=job_id) or {}
    task_payload = payload.get("task") if isinstance(payload.get("task"), dict) else {}
    metadata = task_payload.get("metadata") if isinstance(task_payload, dict) else {}
    if isinstance(metadata, dict) and bool(metadata.get("research_only_oos")):
        try:
            timeout_seconds = int(metadata.get("task_timeout_seconds") or 0)
        except (TypeError, ValueError, OverflowError):
            timeout_seconds = 0
        if timeout_seconds <= 0:
            print(json.dumps({"status": "error", "reason": "research_oos_hard_timeout_missing", "job_id": job_id}, ensure_ascii=False))
            return 2
        return _run_oos_worker_with_continuations(
            job_id=job_id,
            runner_id=runner_id,
            timeout_seconds=timeout_seconds,
            store=store,
            allow_continuation=bool(metadata.get("allow_timeout_continuation")),
        )
    try:
        timeout_seconds = int(metadata.get("task_timeout_seconds") or 0) if isinstance(metadata, dict) else 0
    except (TypeError, ValueError, OverflowError):
        timeout_seconds = 0
    if timeout_seconds > 0:
        return _run_worker_with_deadline(
            job_id=job_id,
            runner_id=runner_id,
            timeout_seconds=timeout_seconds,
            store=store,
        )
    result = run_research_job_once(job_id=job_id, runner_id=runner_id, store=store)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if str(result.get("status") or "") in {"succeeded", "skipped"} else 1


if __name__ == "__main__":
    sys.exit(main())
