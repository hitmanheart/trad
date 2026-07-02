#!/usr/bin/env python3
"""
文件路径：tools/watch_rl_optuna_batch_to_challenger.py
文件名：watch_rl_optuna_batch_to_challenger.py
文件职责：
- 轮询 RL Optuna batch summary，等待较重的 4-trader research batch 完成；
- 在 scheduler_iofast 空闲且无冲突长跑时，自动启动 formal periodic scratch challenger；
- 避免对同一个 batch 重复开跑 challenger，并可选继续等待 challenger 完成后自动收口最终 formal 4-trader batch。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.watch_rl_periodic_scratch_challenger_finish import watch_challenger_finish

_DEFAULT_SERVICE = "scheduler_iofast"
_DEFAULT_LAST_CHALLENGER_REPORT_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
_DEFAULT_FINISH_SUMMARY_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "challenger_finish_summary.txt"
_DEFAULT_FINISH_LOG_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "challenger_finish_watch.log"
_DEFAULT_LAUNCH_CLAIM_STALE_SEC = 900
_CONFLICT_PATTERNS = (
    "run_optuna_research_batch.py",
    "run_optuna_research_once.py",
    "run_rl_training_from_schedule.py",
    "run_rl_manual_compat_training.py",
    "run_rl_high_budget_training.py",
    "run_rl_periodic_scratch_challenger.py",
)


def _extract_best_params_snapshot(summary_payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in list(summary_payload.get("trader_runs") or []):
        if not isinstance(item, dict):
            continue
        trader_type = str(item.get("trader_type") or "").strip()
        if not trader_type:
            continue
        rows.append(
            {
                "trader_type": trader_type,
                "study_id": str(item.get("study_id") or ""),
                "best_value": item.get("best_value"),
                "param_target": str(item.get("param_target") or ""),
                "best_params": dict(item.get("best_params") or {}),
                "best_algo_overrides": dict(item.get("best_algo_overrides") or {}),
                "best_schedule_overrides": dict(item.get("best_schedule_overrides") or {}),
                "objective_mode": str(item.get("objective_mode") or ""),
                "secondary_acceptance_mode": str(item.get("secondary_acceptance_mode") or ""),
                "holding_alignment_status": str(item.get("holding_alignment_status") or ""),
                "holding_alignment_band": str(item.get("holding_alignment_band") or ""),
                "best_trial_selection_reason": str(item.get("best_trial_selection_reason") or ""),
                "completed_trial_count": int(item.get("completed_trial_count") or 0),
                "failed_trial_count": int(item.get("failed_trial_count") or 0),
                "summary_path": str(item.get("summary_path") or ""),
                "manifest_path": str(item.get("manifest_path") or ""),
            }
        )
    return rows


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().replace(microsecond=0).isoformat()


def _parse_utc(raw: Any) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_log(path: Path | None, message: str) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(line)


def _resolve_repo_path(repo_root: Path, raw_path: str) -> Path | None:
    text = str(raw_path or "").strip()
    if not text:
        return None
    normalized = text.replace("\\", "/")
    candidate = Path(normalized)
    if normalized.startswith("/app/"):
        relative = normalized[len("/app/") :]
        return (repo_root / relative).resolve()
    if normalized.startswith("runtime_data/") or normalized.startswith("reports/") or normalized.startswith("config/"):
        return (repo_root / normalized).resolve()
    if candidate.is_absolute():
        return candidate.resolve()
    return (repo_root / candidate).resolve()


def _normalize_path_key(repo_root: Path, raw_path: str) -> str:
    resolved = _resolve_repo_path(repo_root, raw_path)
    return resolved.as_posix() if isinstance(resolved, Path) else ""


def _sanitize_lock_label(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in str(value).strip().lower()).strip("_")
    return cleaned[:48] or "batch"


def _build_launch_claim_path(*, repo_root: Path, batch_summary_path: Path) -> Path:
    resolved_key = batch_summary_path.resolve().as_posix()
    lock_suffix = hashlib.sha1(resolved_key.encode("utf-8")).hexdigest()[:12]
    lock_label = _sanitize_lock_label(batch_summary_path.parent.name or batch_summary_path.stem)
    return repo_root / "runtime_data" / "tmp" / "locks" / (
        f"rl_optuna_batch_to_challenger__{lock_label}__{lock_suffix}.json"
    )


def _try_acquire_launch_claim(
    *,
    repo_root: Path,
    batch_summary_path: Path,
    stale_after_sec: int = _DEFAULT_LAUNCH_CLAIM_STALE_SEC,
) -> dict[str, Any]:
    claim_path = _build_launch_claim_path(repo_root=repo_root, batch_summary_path=batch_summary_path)
    claim_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at_utc": _utc_now_iso(),
        "batch_summary_path": str(batch_summary_path.resolve().as_posix()),
        "pid": int(os.getpid()),
    }
    for attempt in range(2):
        try:
            with claim_path.open("x", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.write("\n")
            return {
                "status": "acquired",
                "path": claim_path.resolve(),
                "payload": payload,
            }
        except FileExistsError:
            existing = _read_json_if_exists(claim_path)
            age_sec: int | None = None
            created_at = _parse_utc(existing.get("created_at_utc")) if existing else None
            if created_at is not None:
                age_sec = max(0, int((_utc_now() - created_at).total_seconds()))
            else:
                try:
                    age_sec = max(0, int(_utc_now().timestamp() - claim_path.stat().st_mtime))
                except OSError:
                    age_sec = None
            if attempt == 0 and age_sec is not None and age_sec >= max(60, int(stale_after_sec or 0)):
                try:
                    claim_path.unlink()
                except OSError:
                    pass
                continue
            return {
                "status": "busy",
                "path": claim_path.resolve(),
                "payload": existing,
                "age_sec": age_sec,
            }
    return {
        "status": "busy",
        "path": claim_path.resolve(),
        "payload": {},
        "age_sec": None,
    }


def _release_launch_claim(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink()
    except OSError:
        pass


def _trader_count(payload: dict[str, Any]) -> int:
    trader_types = payload.get("trader_types")
    if isinstance(trader_types, list):
        return len([item for item in trader_types if str(item or "").strip()])
    results = payload.get("results_by_trader_type")
    if isinstance(results, dict):
        return len([key for key in results if str(key or "").strip()])
    return 0


def _scan_scheduler_iofast_conflicts(repo_root: Path, service: str) -> dict[str, Any]:
    shell_script = (
        "for d in /proc/[0-9]*; do "
        "if [ -r \"$d/cmdline\" ]; then tr \"\\000\" \" \" < \"$d/cmdline\"; echo; fi; "
        "done"
    )
    try:
        proc = subprocess.run(
            ["docker", "compose", "exec", "-T", str(service), "sh", "-lc", shell_script],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return {
            "status": "scan_failed",
            "returncode": -1,
            "conflicting_processes": [],
            "stderr": f"docker_compose_exec_unavailable:{exc}",
        }
    stdout_lines = [str(line).strip() for line in str(proc.stdout or "").splitlines() if str(line).strip()]
    matches = [
        line
        for line in stdout_lines
        if any(pattern in line for pattern in _CONFLICT_PATTERNS)
    ]
    if int(proc.returncode or 0) != 0:
        return {
            "status": "scan_failed",
            "returncode": int(proc.returncode or 0),
            "conflicting_processes": [],
            "stderr": str(proc.stderr or "").strip() or f"docker_compose_exec_failed:{proc.returncode}",
        }
    return {
        "status": "busy" if matches else "ok",
        "returncode": int(proc.returncode or 0),
        "conflicting_processes": matches,
        "stderr": "",
    }


def _read_matching_challenger_report(
    *,
    repo_root: Path,
    batch_summary_path: Path,
    not_before_utc: datetime | None = None,
) -> dict[str, Any] | None:
    report_dir = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    if not report_dir.exists():
        return None
    target_key = batch_summary_path.resolve().as_posix()
    candidates = sorted(report_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for candidate in candidates:
        payload = _read_json_if_exists(candidate)
        profile_raw = payload.get("profile")
        profile = profile_raw if isinstance(profile_raw, dict) else {}
        summary_key = _normalize_path_key(repo_root, str(profile.get("optuna_batch_summary_path") or ""))
        if summary_key != target_key:
            continue
        generated_at = _parse_utc(payload.get("generated_at_utc"))
        if isinstance(not_before_utc, datetime) and isinstance(generated_at, datetime) and generated_at < not_before_utc:
            continue
        return {
            "path": candidate.resolve(),
            "payload": payload,
            "status": str(payload.get("status") or "").strip(),
            "generated_at_utc": generated_at,
            "generated_schedule_path": str(payload.get("generated_schedule_path") or "").strip(),
        }
    return None


def _build_launch_readiness(
    summary_payload: dict[str, Any],
    conflicting_processes: list[str],
    existing_report: dict[str, Any] | None,
    *,
    scan_status: str = "ok",
) -> dict[str, Any]:
    summary_status = str(summary_payload.get("status") or "").strip()
    if not summary_payload:
        return {
            "status": "summary_missing",
            "blockers": ["optuna_batch_summary_missing"],
        }
    challenger_allowed = bool(summary_payload.get("challenger_allowed", True))
    notes = [str(item or "").strip() for item in list(summary_payload.get("notes") or []) if str(item or "").strip()]
    if (
        not challenger_allowed
        or summary_status.startswith("aborted")
        or "do_not_run_challenger" in notes
    ):
        return {
            "status": "terminal_no_challenger",
            "blockers": [f"challenger_disabled_for_batch:{summary_status or 'unknown'}"],
        }
    if existing_report is not None:
        report_status = str(existing_report.get("status") or "").strip()
        if report_status in {"planned", "running"}:
            return {
                "status": "challenger_already_running",
                "blockers": ["challenger_already_running_for_batch"],
            }
        if report_status == "finished":
            return {
                "status": "challenger_already_finished",
                "blockers": ["challenger_already_finished_for_batch"],
            }
    if summary_status != "completed":
        return {
            "status": "waiting_batch_completion",
            "blockers": [f"optuna_batch_not_completed:{summary_status or 'unknown'}"],
        }
    if scan_status == "scan_failed":
        return {
            "status": "container_scan_failed",
            "blockers": ["scheduler_iofast_scan_failed"],
        }
    if conflicting_processes:
        return {
            "status": "waiting_container_idle",
            "blockers": ["scheduler_iofast_busy_with_conflicting_tasks"],
        }
    return {
        "status": "ready",
        "blockers": [],
    }


def _summary_to_container_rel_path(repo_root: Path, summary_path: Path) -> str:
    try:
        relative = summary_path.resolve().relative_to(repo_root.resolve())
    except ValueError as exc:
        raise ValueError(f"summary_path_outside_repo:{summary_path}") from exc
    return str(relative).replace("\\", "/")


def _launch_challenger(
    *,
    repo_root: Path,
    batch_summary_path: Path,
    service: str,
    launch_log_path: Path,
) -> dict[str, Any]:
    summary_rel = _summary_to_container_rel_path(repo_root, batch_summary_path)
    launch_log_rel = _summary_to_container_rel_path(repo_root, launch_log_path)
    shell_command = (
        "cd /app && python tools/run_rl_periodic_scratch_challenger.py "
        f"--optuna-batch-summary-path {shlex.quote(summary_rel)} "
        f"--expected-container {shlex.quote(service)} "
        f"> /app/{shlex.quote(launch_log_rel)} 2>&1"
    )
    proc = subprocess.run(
        ["docker", "compose", "exec", "-d", str(service), "sh", "-lc", shell_command],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "status": "launch_ok" if int(proc.returncode or 0) == 0 else "launch_failed",
        "returncode": int(proc.returncode or 0),
        "stdout": str(proc.stdout or "").strip(),
        "stderr": str(proc.stderr or "").strip(),
        "launch_log_path": str(launch_log_path.resolve()),
    }


def _wait_for_challenger_report_path(
    *,
    repo_root: Path,
    batch_summary_path: Path,
    launched_not_before_utc: datetime,
    poll_sec: int,
    max_wait_sec: int,
    log_path: Path | None,
) -> dict[str, Any] | None:
    deadline = launched_not_before_utc + timedelta(seconds=max_wait_sec) if int(max_wait_sec or 0) > 0 else None
    while True:
        matched = _read_matching_challenger_report(
            repo_root=repo_root,
            batch_summary_path=batch_summary_path,
            not_before_utc=launched_not_before_utc,
        )
        if matched is not None:
            _write_log(log_path, f"matched challenger report={matched['path']}")
            return matched
        last_payload = _read_json_if_exists(_DEFAULT_LAST_CHALLENGER_REPORT_PATH)
        if last_payload:
            _write_log(log_path, f"last challenger status={last_payload.get('status') or '-'}")
        if deadline is not None and _utc_now() >= deadline:
            return None
        time.sleep(max(1, int(poll_sec)))


def watch_rl_optuna_batch_to_challenger(
    *,
    repo_root: Path,
    batch_summary_path: Path,
    service: str,
    poll_sec: int,
    max_wait_sec: int,
    report_wait_sec: int,
    launch_log_path: Path,
    log_path: Path | None,
    wait_challenger_finish: bool,
    finish_summary_out_path: Path,
    finish_log_path: Path | None,
) -> dict[str, Any]:
    started_at = _utc_now()
    deadline = started_at + timedelta(seconds=max_wait_sec) if int(max_wait_sec or 0) > 0 else None
    _write_log(log_path, f"watcher started summary={batch_summary_path}")

    while True:
        summary_payload = _read_json_if_exists(batch_summary_path)
        existing_report = _read_matching_challenger_report(repo_root=repo_root, batch_summary_path=batch_summary_path)
        scan = _scan_scheduler_iofast_conflicts(repo_root, service)
        readiness = _build_launch_readiness(
            summary_payload,
            list(scan.get("conflicting_processes") or []),
            existing_report,
            scan_status=str(scan.get("status") or "ok"),
        )
        _write_log(
            log_path,
            "readiness="
            + str(readiness.get("status") or "unknown")
            + f" batch_status={summary_payload.get('status') or '-'}"
            + f" conflicts={len(list(scan.get('conflicting_processes') or []))}",
        )

        if str(readiness.get("status") or "") == "ready":
            best_params_snapshot = _extract_best_params_snapshot(summary_payload)
            if best_params_snapshot:
                _write_log(
                    log_path,
                    "completed batch best params="
                    + json.dumps(best_params_snapshot, ensure_ascii=False, sort_keys=True),
                )
            claim = _try_acquire_launch_claim(repo_root=repo_root, batch_summary_path=batch_summary_path)
            claim_status = str(claim.get("status") or "")
            claim_path = Path(str(claim.get("path") or "")) if str(claim.get("path") or "").strip() else None
            if claim_status != "acquired":
                _write_log(
                    log_path,
                    "launch claim busy path="
                    + str(claim.get("path") or "")
                    + f" age_sec={claim.get('age_sec')}",
                )
                return {
                    "status": "challenger_already_running",
                    "generated_at_utc": _utc_now_iso(),
                    "batch_summary_path": str(batch_summary_path.resolve()),
                    "best_params_snapshot": best_params_snapshot,
                    "launch_claim_path": str(claim.get("path") or ""),
                    "launch_claim_age_sec": claim.get("age_sec"),
                }
            launch_started_at = _utc_now()
            matched_report: dict[str, Any] | None = None
            release_claim = False
            try:
                launch = _launch_challenger(
                    repo_root=repo_root,
                    batch_summary_path=batch_summary_path,
                    service=service,
                    launch_log_path=launch_log_path,
                )
                _write_log(
                    log_path,
                    f"launch status={launch.get('status')} rc={launch.get('returncode')}",
                )
                if str(launch.get("status") or "") != "launch_ok":
                    release_claim = True
                    return {
                        "status": "launch_failed",
                        "generated_at_utc": _utc_now_iso(),
                        "batch_summary_path": str(batch_summary_path.resolve()),
                        "launch": launch,
                        "launch_claim_path": str(claim_path or ""),
                    }
                matched_report = _wait_for_challenger_report_path(
                    repo_root=repo_root,
                    batch_summary_path=batch_summary_path,
                    launched_not_before_utc=launch_started_at,
                    poll_sec=poll_sec,
                    max_wait_sec=report_wait_sec,
                    log_path=log_path,
                )
                if matched_report is None:
                    return {
                        "status": "challenger_launched_report_pending",
                        "generated_at_utc": _utc_now_iso(),
                        "batch_summary_path": str(batch_summary_path.resolve()),
                        "launch": launch,
                        "launch_claim_path": str(claim_path or ""),
                    }
                release_claim = True
                out = {
                    "status": "challenger_launched",
                    "generated_at_utc": _utc_now_iso(),
                    "batch_summary_path": str(batch_summary_path.resolve()),
                    "best_params_snapshot": best_params_snapshot,
                    "launch": launch,
                    "launch_claim_path": str(claim_path or ""),
                    "challenger_report_path": str(matched_report["path"]),
                    "challenger_schedule_path": str(matched_report.get("generated_schedule_path") or ""),
                    "challenger_report_status": str(matched_report.get("status") or ""),
                }
                if wait_challenger_finish:
                    finish = watch_challenger_finish(
                        repo_root=repo_root,
                        report_path=Path(str(matched_report["path"])),
                        expected_batch_id=str(matched_report.get("payload", {}).get("batch_id") or "").strip() or None,
                        summary_out_path=finish_summary_out_path,
                        log_path=finish_log_path,
                        poll_sec=poll_sec,
                        max_wait_sec=0,
                    )
                    out["finish_watch"] = finish
                return out
            finally:
                if release_claim:
                    _release_launch_claim(claim_path)

        if str(readiness.get("status") or "") == "terminal_no_challenger":
            return {
                "status": "terminal_no_challenger",
                "generated_at_utc": _utc_now_iso(),
                "batch_summary_path": str(batch_summary_path.resolve()),
                "best_params_snapshot": _extract_best_params_snapshot(summary_payload),
                "last_summary_status": str(summary_payload.get("status") or ""),
                "readiness": readiness,
            }

        if str(readiness.get("status") or "") in {"challenger_already_running", "challenger_already_finished"}:
            matched_report = existing_report or {}
            out = {
                "status": str(readiness.get("status") or ""),
                "generated_at_utc": _utc_now_iso(),
                "batch_summary_path": str(batch_summary_path.resolve()),
                "best_params_snapshot": _extract_best_params_snapshot(summary_payload),
                "challenger_report_path": str(matched_report.get("path") or ""),
                "challenger_schedule_path": str(matched_report.get("generated_schedule_path") or ""),
                "challenger_report_status": str(matched_report.get("status") or ""),
            }
            if wait_challenger_finish and matched_report.get("path"):
                finish = watch_challenger_finish(
                    repo_root=repo_root,
                    report_path=Path(str(matched_report["path"])),
                    expected_batch_id=str(matched_report.get("payload", {}).get("batch_id") or "").strip() or None,
                    summary_out_path=finish_summary_out_path,
                    log_path=finish_log_path,
                    poll_sec=poll_sec,
                    max_wait_sec=0,
                )
                out["finish_watch"] = finish
            return out

        if deadline is not None and _utc_now() >= deadline:
            return {
                "status": "timeout",
                "generated_at_utc": _utc_now_iso(),
                "batch_summary_path": str(batch_summary_path.resolve()),
                "last_summary_status": str(summary_payload.get("status") or ""),
                "conflicting_processes": list(scan.get("conflicting_processes") or []),
                "readiness": readiness,
            }
        time.sleep(max(1, int(poll_sec)))


def main() -> int:
    parser = argparse.ArgumentParser(description="等待 RL Optuna batch 完成，并自动启动/收口 formal challenger")
    parser.add_argument("--batch-summary-path", required=True)
    parser.add_argument("--repo-root", default=str(_REPO_ROOT))
    parser.add_argument("--service", default=_DEFAULT_SERVICE)
    parser.add_argument("--poll-sec", type=int, default=60)
    parser.add_argument("--max-wait-sec", type=int, default=0, help="0 表示一直等")
    parser.add_argument("--report-wait-sec", type=int, default=180, help="challenger 启动后等待 report 出现的秒数")
    parser.add_argument("--launch-log-path", default="", help="默认写 runtime_data/tmp/rl_periodic_scratch_challenger_from_<batch_id>.log")
    parser.add_argument("--log-path", default="", help="默认写 runtime_data/tmp/optuna_batch_to_challenger_watch.log")
    parser.add_argument("--wait-challenger-finish", action="store_true")
    parser.add_argument("--finish-summary-out-path", default=str(_DEFAULT_FINISH_SUMMARY_PATH))
    parser.add_argument("--finish-log-path", default=str(_DEFAULT_FINISH_LOG_PATH))
    args = parser.parse_args()

    repo_root = Path(str(args.repo_root)).resolve()
    batch_summary_path = _resolve_repo_path(repo_root, str(args.batch_summary_path or ""))
    if batch_summary_path is None:
        raise SystemExit("invalid_batch_summary_path")
    summary_payload = _read_json_if_exists(batch_summary_path)
    batch_id = str(summary_payload.get("batch_id") or batch_summary_path.parent.name or "optuna_batch")
    launch_log_path = (
        Path(str(args.launch_log_path)).resolve()
        if str(args.launch_log_path or "").strip()
        else (repo_root / "runtime_data" / "tmp" / f"rl_periodic_scratch_challenger_from_{batch_id}.log").resolve()
    )
    log_path = (
        Path(str(args.log_path)).resolve()
        if str(args.log_path or "").strip()
        else (repo_root / "runtime_data" / "tmp" / "optuna_batch_to_challenger_watch.log").resolve()
    )
    finish_summary_out_path = Path(str(args.finish_summary_out_path)).resolve()
    finish_log_path = Path(str(args.finish_log_path)).resolve() if str(args.finish_log_path or "").strip() else None

    out = watch_rl_optuna_batch_to_challenger(
        repo_root=repo_root,
        batch_summary_path=batch_summary_path,
        service=str(args.service),
        poll_sec=int(args.poll_sec),
        max_wait_sec=int(args.max_wait_sec),
        report_wait_sec=int(args.report_wait_sec),
        launch_log_path=launch_log_path,
        log_path=log_path,
        wait_challenger_finish=bool(args.wait_challenger_finish),
        finish_summary_out_path=finish_summary_out_path,
        finish_log_path=finish_log_path,
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if str(out.get("status") or "") in {
        "challenger_launched",
        "challenger_launched_report_pending",
        "challenger_already_running",
        "challenger_already_finished",
        "terminal_no_challenger",
    } else 1


if __name__ == "__main__":
    raise SystemExit(main())
