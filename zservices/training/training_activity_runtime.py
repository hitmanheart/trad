"""
文件路径：zservices/training/training_activity_runtime.py
文件名：training_activity_runtime.py
文件职责：
- 统一维护"当前正在运行的训练任务"事实文件，供 UI / CLI / 调度器只读消费。
- 只写 runtime_data/tmp 下的运行期文件，不改变业务 SSOT 与训练语义。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from time import sleep

from zinfra.logging import get_logger
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.process_lock import try_acquire_process_lock
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.training.rl_training_runtime_schedule import resolve_canonical_repeat_result

_ACTIVE_TASKS_PATH = Path("runtime_data/tmp/active_training_tasks.json")
_CANONICAL_TRAINING_RUNS_ROOT = Path("runtime_data/training_runs")
_OPTUNA_RESEARCH_ROOT = Path("runtime_data/research/optuna")
_RL_BATCH_JOB_KEYS = {
    "rl_formal_training",
    "rl_smoke_training",
    "rl_regression_training",
    "rl_manual_compat_training",
}
_RL_TERMINAL_STATUSES = {"finished", "failed", "blocked", "success", "completed"}
_STALE_RUNNING_GRACE_SECONDS = 15 * 60
_LOGGER = get_logger(__name__)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _read_json_dict(path: Path) -> JsonDict:
    try:
        if not path.exists():
            return {}
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def _write_json_dict(path: Path, payload: JsonDict) -> None:
    # facts-only runtime state: tracking write failures must not abort training.
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    try:
        AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)
        return
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        pass

    last_exc: OSError | None = None
    for _ in range(3):
        try:
            path.write_text(content, encoding="utf-8", newline="\n")
            return
        except PermissionError as exc:
            last_exc = exc
            sleep(0.05)
        except OSError as exc:
            last_exc = exc
            break
    if last_exc is not None:
        _LOGGER.warning(
            "training_activity_runtime_write_best_effort_failed path=%s error=%s",
            path,
            last_exc,
        )


def _parse_utc_timestamp(raw: object) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _task_activity_timestamp(item: JsonDict) -> datetime | None:
    return _parse_utc_timestamp(item.get("updated_at_utc")) or _parse_utc_timestamp(item.get("started_at_utc"))


def _read_result_runtime_status(path_s: str) -> JsonDict:
    raw = str(path_s or "").strip()
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {
        "status": str(payload.get("status") or "").strip().lower(),
        "finished_at_utc": str(payload.get("finished_at_utc") or "").strip(),
    }


def _read_training_run_runtime_status(path_s: str) -> JsonDict:
    payload = _read_json_dict(Path(str(path_s or "").strip()))
    if not payload:
        return {}
    return {
        "status": str(payload.get("status") or "").strip().lower(),
        "finished_at_utc": str(payload.get("finished_at_utc") or "").strip(),
    }


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _read_batch_child_runtime_statuses(path_s: str) -> JsonRows:
    payload = _read_json_dict(Path(str(path_s or "").strip()))
    results_by_trader_value = payload.get("results_by_trader_type")
    results_by_trader: JsonDict = (
        results_by_trader_value if isinstance(results_by_trader_value, dict) else {}
    )
    out: JsonRows = []
    for node in results_by_trader.values():
        if not isinstance(node, dict):
            continue
        result = resolve_canonical_repeat_result(batch_node=node)
        manifest_path = str(result.get("manifest_path") or "").strip()
        if not manifest_path:
            continue
        runtime_status = _read_training_run_runtime_status(manifest_path)
        if runtime_status:
            out.append(runtime_status)
    return out


def _build_rl_trader_lock_paths(targets: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in targets:
        trader = str(item or "").strip()
        if not trader or trader in seen:
            continue
        seen.add(trader)
        out.append(f"runtime_data/tmp/locks/rl_training_batch__{trader}.lock")
    return out


def _are_all_rl_batch_locks_free(targets: list[str]) -> bool:
    locks = []
    try:
        for path in _build_rl_trader_lock_paths(targets):
            lock = try_acquire_process_lock(path=path)
            if lock is None:
                return False
            locks.append(lock)
        return True
    finally:
        for lock in reversed(locks):
            try:
                lock.release()
            except (RuntimeError, OSError):
                pass


def _load_active_tasks_payload(path: Path = _ACTIVE_TASKS_PATH) -> JsonDict:
    payload = _read_json_dict(path)
    payload.setdefault("schema_version", 1)
    payload.setdefault("updated_at_utc", "")
    payload.setdefault("tasks", {})
    tasks = payload.get("tasks")
    payload["tasks"] = dict(tasks) if isinstance(tasks, dict) else {}
    return payload


def prune_stale_active_training_tasks(
    *,
    path: Path = _ACTIVE_TASKS_PATH,
    stale_running_grace_seconds: int = _STALE_RUNNING_GRACE_SECONDS,
) -> JsonDict:
    state = _load_active_tasks_payload(path)
    tasks_value = state.get("tasks")
    tasks: JsonDict = tasks_value if isinstance(tasks_value, dict) else {}
    now = datetime.now(tz=timezone.utc)
    kept: dict[str, JsonDict] = {}
    removed: JsonRows = []
    running_rl_batches: list[tuple[str, JsonDict]] = []

    for key, node in tasks.items():
        item = dict(node) if isinstance(node, dict) else {}
        job_key = str(item.get("job_key") or "").strip()
        task_status = str(item.get("status") or "").strip().lower()
        if job_key in _RL_BATCH_JOB_KEYS and task_status == "running":
            running_rl_batches.append((str(key), item))

    for key, node in tasks.items():
        item = dict(node) if isinstance(node, dict) else {}
        job_key = str(item.get("job_key") or "").strip()
        task_status = str(item.get("status") or "").strip().lower()
        result_status = _read_result_runtime_status(str(item.get("result_path") or ""))
        result_terminal = str(result_status.get("status") or "").strip().lower() in _RL_TERMINAL_STATUSES
        finished_at_utc = str(result_status.get("finished_at_utc") or "").strip()
        child_statuses = _read_batch_child_runtime_statuses(str(item.get("result_path") or ""))
        child_terminal = bool(child_statuses) and all(
            str(node.get("status") or "").strip().lower() in _RL_TERMINAL_STATUSES
            or str(node.get("finished_at_utc") or "").strip()
            for node in child_statuses
        )
        remove_reason = ""
        if not remove_reason and job_key in _RL_BATCH_JOB_KEYS and task_status == "running":
            targets = [str(x).strip() for x in _list_or_empty(item.get("targets")) if str(x).strip()]
            current_ts = _task_activity_timestamp(item)
            if targets and current_ts is not None:
                for other_key, other_item in running_rl_batches:
                    if other_key == str(key):
                        continue
                    if str(other_item.get("job_key") or "").strip() != job_key:
                        continue
                    other_targets = [
                        str(x).strip()
                        for x in _list_or_empty(other_item.get("targets"))
                        if str(x).strip()
                    ]
                    if not (set(targets) & set(other_targets)):
                        continue
                    other_ts = _task_activity_timestamp(other_item)
                    if other_ts is None:
                        continue
                    if other_ts > current_ts:
                        remove_reason = "superseded_by_newer_overlapping_batch"
                        break

        if task_status and task_status != "running":
            remove_reason = f"task_status_{task_status}"
        elif result_terminal or finished_at_utc:
            remove_reason = f"result_status_{str(result_status.get('status') or 'finished')}"
        elif child_terminal:
            remove_reason = "child_training_runs_terminal"
        elif job_key in _RL_BATCH_JOB_KEYS:
            targets = [str(x).strip() for x in _list_or_empty(item.get("targets")) if str(x).strip()]
            started_at = _parse_utc_timestamp(item.get("started_at_utc")) or _parse_utc_timestamp(item.get("updated_at_utc"))
            age_seconds = (now - started_at).total_seconds() if started_at is not None else None
            if targets and age_seconds is not None and age_seconds >= float(stale_running_grace_seconds):
                if _are_all_rl_batch_locks_free(targets):
                    remove_reason = "rl_batch_orphan_without_lock"

        if remove_reason:
            removed.append(
                {
                    "task_key": str(key),
                    "job_key": str(job_key),
                    "task_id": str(item.get("task_id") or ""),
                    "reason": str(remove_reason),
                }
            )
            continue
        kept[str(key)] = dict(item)

    changed = kept != tasks
    if changed:
        state["tasks"] = dict(kept)
        state["updated_at_utc"] = _utc_now_iso()
        _write_json_dict(path, state)
    return {
        "changed": bool(changed),
        "removed_count": int(len(removed)),
        "removed": list(removed),
    }


def _normalize_task_payload(
    *,
    job_key: str,
    task_id: str,
    payload: JsonDict,
) -> JsonDict:
    out = dict(payload or {})
    out["job_key"] = str(job_key)
    out["task_id"] = str(task_id)
    out.setdefault("status", "running")
    out.setdefault("updated_at_utc", _utc_now_iso())
    return out


def upsert_active_training_task(
    *,
    job_key: str,
    task_id: str,
    payload: JsonDict,
    path: Path = _ACTIVE_TASKS_PATH,
) -> JsonDict:
    prune_stale_active_training_tasks(path=path)
    state = _load_active_tasks_payload(path)
    tasks_value = state.get("tasks")
    tasks: JsonDict = tasks_value if isinstance(tasks_value, dict) else {}
    normalized = _normalize_task_payload(job_key=job_key, task_id=task_id, payload=payload)
    tasks[f"{job_key}:{task_id}"] = normalized
    state["tasks"] = dict(tasks)
    state["updated_at_utc"] = _utc_now_iso()
    _write_json_dict(path, state)
    return normalized


def remove_active_training_task(
    *,
    job_key: str,
    task_id: str,
    path: Path = _ACTIVE_TASKS_PATH,
) -> None:
    prune_stale_active_training_tasks(path=path)
    state = _load_active_tasks_payload(path)
    tasks_value = state.get("tasks")
    tasks: JsonDict = tasks_value if isinstance(tasks_value, dict) else {}
    tasks.pop(f"{job_key}:{task_id}", None)
    state["tasks"] = dict(tasks)
    state["updated_at_utc"] = _utc_now_iso()
    _write_json_dict(path, state)


def list_active_training_tasks(*, path: Path = _ACTIVE_TASKS_PATH) -> JsonRows:
    prune_stale_active_training_tasks(path=path)
    state = _load_active_tasks_payload(path)
    tasks_value = state.get("tasks")
    tasks: JsonDict = tasks_value if isinstance(tasks_value, dict) else {}
    rows = [dict(node) for node in tasks.values() if isinstance(node, dict)]
    rows.sort(
        key=lambda item: (
            str(item.get("started_at_utc") or ""),
            str(item.get("job_key") or ""),
            str(item.get("task_id") or ""),
        ),
        reverse=True,
    )
    return rows


def reconcile_orphan_training_run_manifests(
    *,
    training_runs_root: Path = _CANONICAL_TRAINING_RUNS_ROOT,
    training_runs_roots: Sequence[Path] | None = None,
    active_tasks_path: Path = _ACTIVE_TASKS_PATH,
    registry_path: Path = Path("runtime_data/trader_rl_incumbent_registry.json"),
    progress_root: Path = Path("runtime_data/tmp/rl_training_progress"),
    stale_running_grace_seconds: int = _STALE_RUNNING_GRACE_SECONDS,
    now: datetime | None = None,
) -> JsonDict:
    """Close orphaned RL manifests without changing business state.

    A manifest is recoverable only when it is old enough, absent from active
    task facts, not referenced by the current registry, and its trader lock is
    free. Ambiguous cases stay untouched for a later audit.
    """
    roots = tuple(training_runs_roots or (training_runs_root,))
    manifest_paths: list[Path] = []
    seen_paths: set[Path] = set()
    for root in roots:
        if root.is_file() and root.name == "manifest.json":
            manifest_paths.append(root)
        elif root.is_dir():
            canonical = root in (_CANONICAL_TRAINING_RUNS_ROOT, _CANONICAL_TRAINING_RUNS_ROOT.absolute())
            optuna_root = root in (_OPTUNA_RESEARCH_ROOT, _OPTUNA_RESEARCH_ROOT.absolute())
            # The canonical writer puts its manifest directly under each run.
            paths = root.glob("*/manifest.json") if canonical else root.rglob("manifest.json")
            for manifest_path in paths:
                if canonical and manifest_path.parent.is_symlink():
                    # The recursive scan did not descend through symlinked run directories.
                    continue
                if optuna_root and manifest_path.parent.parent == root and manifest_path.parent.name.startswith("s_"):
                    # The Optuna entry point owns the study manifest above the trial runtimes.
                    continue
                resolved = manifest_path.resolve()
                if resolved in seen_paths:
                    continue
                seen_paths.add(resolved)
                manifest_paths.append(manifest_path)
    current = now or datetime.now(tz=timezone.utc)
    active_rows = list_active_training_tasks(path=active_tasks_path)
    active_text = json.dumps(active_rows, ensure_ascii=False, sort_keys=True)
    registry = _read_json_dict(registry_path)
    current_manifest_paths: set[str] = set()
    current_run_ids: set[str] = set()
    incumbents = registry.get("incumbents")
    if isinstance(incumbents, dict):
        for node in incumbents.values():
            if not isinstance(node, dict):
                continue
            raw = str(node.get("manifest_path") or "").strip().replace("\\", "/")
            if raw.startswith("/app/"):
                raw = raw[5:]
            if raw:
                current_manifest_paths.add(raw.lstrip("./"))
                current_run_ids.add(Path(raw).parent.name)

    manifest_run_ids: set[str] = set()
    for manifest_path in manifest_paths:
        manifest_run_ids.add(manifest_path.parent.name)
        run_id = str(_read_json_dict(manifest_path).get("run_id") or "").strip()
        if run_id:
            manifest_run_ids.add(run_id)

    recovered: JsonRows = []
    skipped: JsonRows = []
    for manifest_path in sorted(manifest_paths):
        payload = _read_json_dict(manifest_path)
        if str(payload.get("status") or "").strip().lower() != "running":
            continue
        run_id = str(payload.get("run_id") or manifest_path.parent.name).strip()
        trader_type = str(payload.get("trader_type") or "").strip()
        rel_manifest = manifest_path.as_posix().lstrip("./")
        created_at = _parse_utc_timestamp(payload.get("created_at_utc"))
        if created_at is None:
            try:
                created_at = datetime.fromtimestamp(manifest_path.stat().st_mtime, tz=timezone.utc)
            except OSError:
                skipped.append({"run_id": run_id, "reason": "manifest_stat_failed"})
                continue
        age_seconds = (current - created_at).total_seconds()
        if age_seconds < float(max(0, int(stale_running_grace_seconds))):
            skipped.append({"run_id": run_id, "reason": "within_running_grace"})
            continue
        if run_id and run_id in active_text:
            skipped.append({"run_id": run_id, "reason": "active_task_reference"})
            continue
        if rel_manifest in current_manifest_paths:
            skipped.append({"run_id": run_id, "reason": "current_registry_reference"})
            continue
        if trader_type and not _are_all_rl_batch_locks_free([trader_type]):
            skipped.append({"run_id": run_id, "reason": "training_lock_held"})
            continue

        recovered_at = current.isoformat().replace("+00:00", "Z")
        reason = "training_interrupted:orphaned_runtime_manifest"
        metadata = payload.get("metadata")
        metadata_dict = dict(metadata) if isinstance(metadata, dict) else {}
        metadata_dict["runtime_recovery"] = {
            "status": "interrupted",
            "reason": reason,
            "recovered_at_utc": recovered_at,
            "active_task_reference": False,
            "training_lock_free": True,
        }
        payload["metadata"] = metadata_dict
        payload["status"] = "failed"
        payload["finished_at_utc"] = recovered_at
        payload["error"] = reason
        _write_json_dict(manifest_path, payload)
        if str(_read_json_dict(manifest_path).get("status") or "").strip().lower() != "failed":
            skipped.append({"run_id": run_id, "reason": "manifest_write_unverified"})
            continue

        progress_path = progress_root / f"{run_id}.json"
        progress = _read_json_dict(progress_path)
        if str(progress.get("status") or "").strip().lower() == "running":
            progress.update({"status": "failed", "stage": "interrupted", "error": reason, "finished_at_utc": recovered_at})
            _write_json_dict(progress_path, progress)
        receipt_path = best_effort_write_run_receipt(
            tool="training_activity_runtime",
            kind="rl_training_run",
            stage="exception",
            receipt_id=f"orphaned_{run_id}",
            payload={"run_id": run_id, "trader_type": trader_type, "reason": reason, "recovered_at_utc": recovered_at},
        )
        recovered.append({"run_id": run_id, "manifest_path": rel_manifest, "receipt_path": receipt_path})

    progress_paths = sorted(progress_root.glob("*.json")) if progress_root.is_dir() else []
    for progress_path in progress_paths:
        progress = _read_json_dict(progress_path)
        if str(progress.get("status") or "").strip().lower() != "running":
            continue
        run_id = str(progress.get("run_id") or progress_path.stem).strip()
        if not run_id or run_id != progress_path.stem:
            skipped.append({"run_id": run_id or progress_path.stem, "reason": "progress_run_id_invalid"})
            continue
        if run_id in manifest_run_ids:
            continue
        trader_type = str(progress.get("trader_type") or "").strip()
        if trader_type not in {"stable", "trend", "opportunistic", "explorer"}:
            skipped.append({"run_id": run_id, "reason": "progress_trader_type_invalid"})
            continue
        declared_manifest = str(progress.get("manifest_path") or "").strip()
        if declared_manifest and Path(declared_manifest).exists():
            skipped.append({"run_id": run_id, "reason": "manifest_exists_outside_scanned_roots"})
            continue
        started_at = _task_activity_timestamp(progress)
        if started_at is None:
            try:
                started_at = datetime.fromtimestamp(progress_path.stat().st_mtime, tz=timezone.utc)
            except OSError:
                skipped.append({"run_id": run_id, "reason": "progress_stat_failed"})
                continue
        if (current - started_at).total_seconds() < float(max(0, int(stale_running_grace_seconds))):
            skipped.append({"run_id": run_id, "reason": "within_running_grace"})
            continue
        if run_id in active_text:
            skipped.append({"run_id": run_id, "reason": "active_task_reference"})
            continue
        manifest_rel = str(Path(declared_manifest).as_posix()).lstrip("./") if declared_manifest else ""
        if run_id in current_run_ids or (manifest_rel and manifest_rel in current_manifest_paths):
            skipped.append({"run_id": run_id, "reason": "current_registry_reference"})
            continue
        if not _are_all_rl_batch_locks_free([trader_type]):
            skipped.append({"run_id": run_id, "reason": "training_lock_held"})
            continue

        recovered_at = current.isoformat().replace("+00:00", "Z")
        reason = "training_interrupted:orphaned_runtime_progress_without_manifest"
        progress.update({
            "status": "failed",
            "stage": "interrupted",
            "error": reason,
            "finished_at_utc": recovered_at,
        })
        _write_json_dict(progress_path, progress)
        if str(_read_json_dict(progress_path).get("status") or "").strip().lower() != "failed":
            skipped.append({"run_id": run_id, "reason": "progress_write_unverified"})
            continue
        receipt_path = best_effort_write_run_receipt(
            tool="training_activity_runtime",
            kind="rl_training_run",
            stage="exception",
            receipt_id=f"orphaned_progress_{run_id}",
            payload={
                "run_id": run_id,
                "trader_type": trader_type,
                "reason": reason,
                "recovered_at_utc": recovered_at,
                "manifest_present": False,
            },
        )
        recovered.append({"run_id": run_id, "progress_path": progress_path.as_posix(), "receipt_path": receipt_path})

    return {
        "status": "ok",
        "recovered_count": len(recovered),
        "skipped_count": len(skipped),
        "recovered": recovered,
        "skipped": skipped,
    }


__all__ = [
    "list_active_training_tasks",
    "prune_stale_active_training_tasks",
    "reconcile_orphan_training_run_manifests",
    "remove_active_training_task",
    "upsert_active_training_task",
]
