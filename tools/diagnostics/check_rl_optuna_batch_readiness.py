#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/check_rl_optuna_batch_readiness.py
文件名：check_rl_optuna_batch_readiness.py
文件职责：
- 只读检查 RL Optuna 较重 4-trader research-only 批次的历史兼容性证据与当前冲突资源；
- 不替代具体训练 schedule 的输入、日期、PIT 或候选数据 preflight，也不授予启动许可；
- 汇总训练相关容器冲突进程、最近一次 RL Optuna batch 对齐结果与阻塞项；
- 可选把 readiness 摘要写入 runtime_data/tmp，供新人、新 AI 与 UI 直接读取。
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.diagnostics.show_rl_optuna_batch_progress import build_rl_optuna_batch_progress
from zservices.training.training_activity_runtime import list_active_training_tasks
from zui.services.optional_capabilities_data_service import build_optional_capabilities_view_model

_STATUS_ARTIFACT_NAME = "rl_optuna_batch_readiness.json"
_FORMAL_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_CONFLICT_CONTAINERS = ("scheduler_iofast", "app")
_CONFLICT_PATTERNS = (
    "run_fair25d_local_intent_shadow_attribution",
    "run_optuna_research",
    "run_rl_training_from_schedule",
    "run_rl_manual_compat_training",
    "run_optuna_research_batch",
)
_RUNNING_RUNTIME_STATUSES = {"running", "starting", "started", "in_progress", "pending"}
_NON_BLOCKING_ALIGNMENT_STATUSES = {
    "aligned_to_registry",
    "research_isolated_signature_aligned",
}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def get_readiness_artifact_path(*, runtime_root: Path | None = None) -> Path:
    root = Path(runtime_root) if runtime_root is not None else (_REPO_ROOT / "runtime_data")
    return root / "tmp" / _STATUS_ARTIFACT_NAME


def _scan_local_proc_conflicts() -> list[str]:
    proc_root = Path("/proc")
    if not proc_root.exists():
        return []
    matches: list[str] = []
    for cmdline_path in proc_root.glob("[0-9]*/cmdline"):
        try:
            cmdline = cmdline_path.read_bytes().replace(b"\0", b" ").decode("utf-8", errors="ignore").strip()
        except OSError:
            continue
        if not cmdline:
            continue
        if _is_conflicting_python_command(cmdline):
            matches.append(f"local_proc:{cmdline}")
    return matches


def _is_conflicting_python_command(command_line: str) -> bool:
    """只把真实 Python 训练进程视为冲突，忽略 shell 包装命令中的文本。

    `/proc/*/cmdline` 同时包含可执行文件和参数。若只做关键词子串匹配，
    `sh -lc 'python ...run_optuna...'`、诊断命令自身或日志包装器都可能被误报为
    正在训练。这里要求 argv[0] 是 Python 解释器，并在其参数中查找项目脚本/模块。
    """
    try:
        argv = shlex.split(str(command_line or ""))
    except ValueError:
        return False
    if not argv:
        return False
    executable = Path(argv[0]).name.lower()
    if executable not in {"python", "python3", "python3.11", "python3.12"}:
        return False
    return any(pattern in token for token in argv[1:] for pattern in _CONFLICT_PATTERNS)


def _scan_scheduler_iofast_conflicts_from_runtime(repo_root: Path) -> dict[str, Any]:
    runtime_root = repo_root / "runtime_data"
    conflicts: list[str] = []

    progress_payload = build_rl_optuna_batch_progress(repo_root=repo_root, runtime_root=runtime_root)
    progress_status = str(progress_payload.get("status") or "").strip().lower()
    progress_batch = _dict_or_empty(progress_payload.get("batch"))
    progress_batch_id = str(progress_batch.get("batch_id") or "").strip()
    if progress_status in _RUNNING_RUNTIME_STATUSES:
        conflicts.append(
            f"runtime_progress:rl_optuna_batch:{progress_batch_id or 'unknown_batch'}:status={progress_status}"
        )

    active_rows = list_active_training_tasks(path=runtime_root / "tmp" / "active_training_tasks.json")
    for item in active_rows:
        if not isinstance(item, dict):
            continue
        task_status = str(item.get("status") or "").strip().lower()
        if task_status and task_status not in _RUNNING_RUNTIME_STATUSES:
            continue
        job_key = str(item.get("job_key") or "").strip()
        task_id = str(item.get("task_id") or "").strip()
        if job_key:
            conflicts.append(f"runtime_active_training:{job_key}:{task_id or '-'}")

    replay_runtime_path = runtime_root / "production_aligned_replay_runtime.json"
    replay_payload = _read_json_dict(replay_runtime_path)
    replay_status = str(replay_payload.get("status") or "").strip().lower()
    replay_channel = str(replay_payload.get("channel") or replay_payload.get("request_channel") or "").strip()
    if replay_status in _RUNNING_RUNTIME_STATUSES:
        conflicts.append(
            f"runtime_replay:production_aligned_replay:{replay_channel or 'default'}:status={replay_status}"
        )

    conflicts.extend(_scan_local_proc_conflicts())

    return {
        "status": "busy" if conflicts else "ok",
        "returncode": 0,
        "conflicting_processes": conflicts,
        "stderr": "",
        "scan_mode": "runtime_fallback",
        "fallback_reason": "docker_binary_unavailable_or_host_scan_unavailable",
    }


def _scan_container_conflicts(repo_root: Path, container_name: str, shell_script: str) -> dict[str, Any]:
    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", container_name, "sh", "-lc", shell_script],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    stdout_lines = [str(line).strip() for line in str(proc.stdout or "").splitlines() if str(line).strip()]
    matches = [
        f"{container_name}:{line}"
        for line in stdout_lines
        if _is_conflicting_python_command(line)
    ]
    status = "ok"
    error = ""
    if int(proc.returncode or 0) != 0:
        status = "scan_failed"
        error = str(proc.stderr or "").strip() or f"docker_compose_exec_failed:{container_name}:{proc.returncode}"
    elif matches:
        status = "busy"
    return {
        "container": str(container_name),
        "status": status,
        "returncode": int(proc.returncode or 0),
        "conflicting_processes": matches,
        "stderr": error,
        "scan_mode": "docker_compose_exec",
    }


def _scan_scheduler_iofast_conflicts(repo_root: Path) -> dict[str, Any]:
    shell_script = (
        "for d in /proc/[0-9]*; do "
        "if [ -r \"$d/cmdline\" ]; then tr \"\\000\" \" \" < \"$d/cmdline\"; echo; fi; "
        "done"
    )
    container_scans: list[dict[str, Any]] = []
    try:
        for container_name in _CONFLICT_CONTAINERS:
            container_scans.append(_scan_container_conflicts(repo_root, container_name, shell_script))
    except (FileNotFoundError, OSError):
        return _scan_scheduler_iofast_conflicts_from_runtime(repo_root)
    matches = [
        str(item)
        for scan in container_scans
        for item in list(scan.get("conflicting_processes") or [])
        if str(item).strip()
    ]
    scan_errors = [
        str(scan.get("stderr") or "")
        for scan in container_scans
        if str(scan.get("status") or "") == "scan_failed" and str(scan.get("stderr") or "").strip()
    ]
    status = "ok"
    error = ""
    if scan_errors:
        status = "scan_failed"
        error = " | ".join(scan_errors)
    elif matches:
        status = "busy"
    return {
        "status": status,
        "returncode": 0 if not scan_errors else 1,
        "conflicting_processes": matches,
        "stderr": error,
        "scan_mode": "docker_compose_exec",
        "containers": container_scans,
    }


def _build_alignment_blockers(alignment_rows: list[dict[str, Any]]) -> list[str]:
    blockers: list[str] = []
    for row in alignment_rows:
        trader = str(row.get("trader_type") or "").strip()
        status = str(row.get("status") or "").strip()
        mismatch_keys = [str(x) for x in list(row.get("mismatch_keys") or []) if str(x).strip()]
        root_cause_hints = [str(x) for x in list(row.get("root_cause_hints") or []) if str(x).strip()]
        if status in _NON_BLOCKING_ALIGNMENT_STATUSES:
            continue
        detail = (
            f"rl_optuna_alignment_not_ready:{trader}:status={status or 'unknown'}"
            f":mismatch_keys={','.join(mismatch_keys) if mismatch_keys else '-'}"
        )
        if root_cause_hints:
            detail += f":root_cause_hints={','.join(root_cause_hints)}"
        blockers.append(detail)
    return blockers


def build_rl_optuna_batch_readiness(
    *,
    repo_root: Path | None = None,
    runtime_root: Path | None = None,
) -> dict[str, Any]:
    resolved_repo_root = Path(repo_root) if repo_root is not None else _REPO_ROOT
    resolved_runtime_root = Path(runtime_root) if runtime_root is not None else (resolved_repo_root / "runtime_data")
    # readiness 只消费 Optuna pointer 与对齐摘要；完整 capability audit 会递归扫描源码，
    # 在 Docker 挂载盘上会把一次只读检查拖成长任务，且与 readiness 语义无关。
    view = build_optional_capabilities_view_model(
        repo_root=resolved_repo_root,
        runtime_root=resolved_runtime_root,
        include_capability_status=False,
    )
    latest_batch = _dict_or_empty(view.get("optuna_batch_latest"))
    last_completed_batch = _dict_or_empty(view.get("optuna_batch_last_completed"))
    batch = (
        dict(last_completed_batch)
        if str(last_completed_batch.get("status") or "").strip() == "completed"
        else dict(latest_batch)
    )
    readiness_batch_source = (
        "last_completed_batch"
        if batch is last_completed_batch or (
            str(last_completed_batch.get("status") or "").strip() == "completed"
        )
        else "latest_batch_fallback"
    )
    diagnostics = _dict_or_empty(batch.get("diagnostics"))
    alignment_rows = [
        dict(item)
        for item in list(diagnostics.get("incumbent_alignment_rows") or [])
        if isinstance(item, dict)
    ]
    process_scan = _scan_scheduler_iofast_conflicts(resolved_repo_root)
    progress_payload = build_rl_optuna_batch_progress(
        repo_root=resolved_repo_root,
        runtime_root=resolved_runtime_root,
        batch_id=str(batch.get("batch_id") or ""),
    )
    blockers: list[str] = []
    warnings: list[str] = []

    batch_status = str(batch.get("status") or "").strip()
    if not batch:
        blockers.append("rl_optuna_batch_missing")
    elif batch_status != "completed":
        blockers.append(f"rl_optuna_batch_not_completed:{batch_status or 'unknown'}")

    trader_types = [str(item) for item in list(batch.get("trader_types") or []) if str(item).strip()]
    if batch and trader_types != list(_FORMAL_TRADERS):
        blockers.append(
            "rl_optuna_batch_trader_set_mismatch:"
            + ",".join(trader_types or ["-"])
        )
    if batch and not alignment_rows:
        blockers.append("rl_optuna_batch_alignment_rows_missing")
    else:
        blockers.extend(_build_alignment_blockers(alignment_rows))

    progress_batch = _dict_or_empty(progress_payload.get("batch"))
    progress_diagnostics = _dict_or_empty(progress_payload.get("diagnostics"))
    if (
        str(progress_payload.get("status") or "") == "artifact_missing"
        and str(progress_batch.get("batch_id") or "") == str(batch.get("batch_id") or "")
        and bool(progress_batch.get("summary_exists"))
    ):
        missing_studies = [
            str(_dict_or_empty(item).get("study_id") or "unknown")
            for item in list(progress_payload.get("studies") or [])
            if str(_dict_or_empty(item).get("artifact_status") or "") == "missing"
        ]
        blockers.append(
            "rl_optuna_batch_child_artifact_missing:"
            + ",".join(missing_studies or ["unknown"])
        )

    if str(process_scan.get("status") or "") == "busy":
        blockers.append("training_container_busy_with_conflicting_tasks")
    elif str(process_scan.get("status") or "") == "scan_failed":
        warnings.append(f"training_container_scan_failed:{process_scan.get('stderr') or 'unknown'}")

    readiness_status = "ready" if not blockers else "not_ready"
    return {
        "status": readiness_status,
        "generated_at_utc": _utc_now_iso(),
        "repo_root": _normalize_path(resolved_repo_root),
        "runtime_root": _normalize_path(resolved_runtime_root),
        "readiness_artifact_path": _normalize_path(get_readiness_artifact_path(runtime_root=resolved_runtime_root)),
        "required_traders": list(_FORMAL_TRADERS),
        "readiness_batch_source": str(readiness_batch_source),
        "latest_optuna_batch": {
            "pointer_kind": str(latest_batch.get("pointer_kind") or ""),
            "status": str(latest_batch.get("status") or "missing"),
            "batch_id": str(latest_batch.get("batch_id") or ""),
            "study_tag": str(latest_batch.get("study_tag") or ""),
            "headline": str(latest_batch.get("headline") or ""),
            "trader_types": [str(item) for item in list(latest_batch.get("trader_types") or []) if str(item).strip()],
            "completed_trader_count": int(latest_batch.get("completed_trader_count") or 0),
            "failed_trader_count": int(latest_batch.get("failed_trader_count") or 0),
            "summary_path": str(latest_batch.get("summary_path") or ""),
            "manifest_path": str(latest_batch.get("manifest_path") or ""),
        },
        "last_completed_optuna_batch": {
            "pointer_kind": str(last_completed_batch.get("pointer_kind") or ""),
            "status": str(last_completed_batch.get("status") or "missing"),
            "batch_id": str(last_completed_batch.get("batch_id") or ""),
            "study_tag": str(last_completed_batch.get("study_tag") or ""),
            "headline": str(last_completed_batch.get("headline") or ""),
            "trader_types": [str(item) for item in list(last_completed_batch.get("trader_types") or []) if str(item).strip()],
            "completed_trader_count": int(last_completed_batch.get("completed_trader_count") or 0),
            "failed_trader_count": int(last_completed_batch.get("failed_trader_count") or 0),
            "summary_path": str(last_completed_batch.get("summary_path") or ""),
            "manifest_path": str(last_completed_batch.get("manifest_path") or ""),
        },
        "batch_used_for_readiness": {
            "pointer_kind": str(batch.get("pointer_kind") or ""),
            "status": batch_status or "missing",
            "batch_id": str(batch.get("batch_id") or ""),
            "study_tag": str(batch.get("study_tag") or ""),
            "headline": str(batch.get("headline") or ""),
            "trader_types": trader_types,
            "completed_trader_count": int(batch.get("completed_trader_count") or 0),
            "failed_trader_count": int(batch.get("failed_trader_count") or 0),
            "summary_path": str(batch.get("summary_path") or ""),
            "manifest_path": str(batch.get("manifest_path") or ""),
            "diagnostics": {
                "objective_mode": str(diagnostics.get("objective_mode") or ""),
                "secondary_acceptance_mode": str(diagnostics.get("secondary_acceptance_mode") or ""),
                "schedule_mode": str(diagnostics.get("schedule_mode") or ""),
                "n_trials_requested": int(diagnostics.get("n_trials_requested") or 0),
                "stage1_timesteps": int(diagnostics.get("stage1_timesteps") or 0),
                "stage2_timesteps": int(diagnostics.get("stage2_timesteps") or 0),
                "eval_episodes": int(diagnostics.get("eval_episodes") or 0),
                "requested_max_parallel_traders": int(diagnostics.get("requested_max_parallel_traders") or 0),
                "effective_max_parallel_traders": int(diagnostics.get("effective_max_parallel_traders") or 0),
                "progress_status": str(progress_payload.get("status") or "missing"),
                "progress_missing_artifact_count": int(
                    progress_diagnostics.get("missing_artifact_study_count") or 0
                ),
            },
            "incumbent_alignment_rows": alignment_rows,
        },
        "scheduler_iofast_scan": process_scan,
        "blockers": blockers,
        "warnings": warnings,
        "guidance": (
            "ready 表示：用于本次只读检查的最近已完成批次是四席完整批次、与 incumbent 签名兼容对齐，"
            "且 scheduler_iofast / app 当前没有冲突长跑；这只是历史兼容性和资源参考，"
            "不替代具体训练 schedule 的输入、日期、PIT、候选数据检查，也不授予启动许可。"
        ),
    }


def write_rl_optuna_batch_readiness_artifact(
    payload: dict[str, Any],
    *,
    runtime_root: Path | None = None,
) -> Path:
    artifact_path = get_readiness_artifact_path(runtime_root=runtime_root)
    _write_json(artifact_path, payload)
    return artifact_path


def _print_human_summary(payload: dict[str, Any]) -> None:
    print(f"status: {payload.get('status')}")
    latest = _dict_or_empty(payload.get("latest_optuna_batch"))
    print(f"latest_batch: {latest.get('batch_id') or '-'}")
    print(f"latest_batch_status: {latest.get('status') or '-'}")
    scan = _dict_or_empty(payload.get("scheduler_iofast_scan"))
    print(f"scheduler_iofast_scan: {scan.get('status') or '-'}")
    print("blockers:")
    for item in list(payload.get("blockers") or []):
        print(f"  - {item}")
    print("warnings:")
    for item in list(payload.get("warnings") or []):
        print(f"  - {item}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="检查 RL Optuna 较重 4-trader research-only batch 的历史兼容性证据与当前冲突资源"
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--write-json", action="store_true", help="写入 runtime_data/tmp/rl_optuna_batch_readiness.json")
    parser.add_argument("--repo-root", default="", help="默认使用仓库根目录")
    parser.add_argument("--runtime-root", default="", help="默认使用 <repo_root>/runtime_data")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve() if str(args.repo_root).strip() else _REPO_ROOT
    runtime_root = (
        Path(args.runtime_root).resolve()
        if str(args.runtime_root).strip()
        else (repo_root / "runtime_data")
    )
    payload = build_rl_optuna_batch_readiness(repo_root=repo_root, runtime_root=runtime_root)
    if bool(args.write_json):
        artifact_path = write_rl_optuna_batch_readiness_artifact(payload, runtime_root=runtime_root)
        payload["readiness_artifact_path"] = _normalize_path(artifact_path)
    if bool(args.json):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_human_summary(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
