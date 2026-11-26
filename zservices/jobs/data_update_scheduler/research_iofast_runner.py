"""
文件路径：zservices/jobs/data_update_scheduler/research_iofast_runner.py
文件名：research_iofast_runner.py
文件职责：持久化并显式执行 scheduler 已创建的 research_iofast 任务，避免 formal scheduler 重复延后写历史。
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

from share.types import TaskStatus
from zinfra.utils.process_lock import acquire_process_lock
from zservices.trading.calendar_service import get_calendar_service

from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType, TaskPriority

JsonDict = dict[str, object]

_JOB_SCHEMA_VERSION = 1
_DEFAULT_ROOT = Path("runtime_data/research_runner/jobs")
_LEASE_SECONDS = 6 * 60 * 60
_LEASE_TIMEOUT_BUFFER_SECONDS = 15 * 60
_MAX_RETRY_ATTEMPTS = 3
_RETRY_DELAYS_SECONDS = (5 * 60, 15 * 60, 60 * 60)
_PENDING_RESEARCH_STATUSES = {"ready", "leased", "retry_wait"}
_SUPERSEDEABLE_SCHEDULED_STATUSES = {"ready", "retry_wait"}
_SCHEDULER_TIMEZONE = ZoneInfo("Asia/Shanghai")
_IDEMPOTENCY_EXCLUDED_METADATA_KEYS = {
    "request_id",
    "request_source",
    "scheduler_boot_id",
    "scheduler_started_at_utc",
    "lane_guard_status",
    "lane_guard_reason",
    "lane_guard_required",
    "lane_guard_current",
    "lane_guard_preferred_container",
    "lane_guard_checked_at",
    "research_runner",
    "research_run_id",
    "research_job_id",
    "research_runner_id",
}


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc_iso(value: datetime | None = None) -> str:
    return (value or _utc_now()).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_utc(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def is_research_iofast_task(metadata: Mapping[str, object] | None) -> bool:
    return str((metadata or {}).get("execution_lane") or "").strip() == "research_iofast"


def _json_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _int_or_default(value: object, default: int) -> int:
    if isinstance(value, bool):
        return default
    if not isinstance(value, int | float | str):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _lease_seconds_for_payload(payload: Mapping[str, object]) -> int:
    task_payload = _json_dict(payload.get("task"))
    metadata = _json_dict(task_payload.get("metadata"))
    timeout_seconds = max(_int_or_default(metadata.get("task_timeout_seconds"), 0), 0)
    return max(_LEASE_SECONDS, timeout_seconds + _LEASE_TIMEOUT_BUFFER_SECONDS)


def _task_metadata_for_key(metadata: Mapping[str, object]) -> JsonDict:
    keyed = {
        str(key): value
        for key, value in metadata.items()
        if str(key) not in _IDEMPOTENCY_EXCLUDED_METADATA_KEYS
    }
    # Legacy research jobs receive a generated run id only for traceability;
    # retaining it in their key would break semantic deduplication. Explicit
    # research-only OOS requests use the run id as part of their frozen input
    # identity, so distinct runs must not collapse into one job.
    if bool(metadata.get("research_only_oos")):
        research_run_id = str(metadata.get("research_run_id") or "").strip()
        if research_run_id:
            keyed["research_run_id"] = research_run_id
    if bool(metadata.get("force_rerun")):
        request_id = str(metadata.get("request_id") or "").strip()
        if request_id:
            keyed["force_rerun_request_id"] = request_id
    return keyed


def _is_scheduled_fair25d(metadata: Mapping[str, object]) -> bool:
    return (
        str(metadata.get("schedule_job_id") or "") == "trading_plan_fair25d_baseline_refresh"
        and not any(metadata.get(key) for key in ("request_id", "request_source", "force_rerun", "research_rerun_nonce"))
    )


def _set_scheduled_fair25d_cutoff(metadata: JsonDict, *, now: datetime) -> None:
    if not _is_scheduled_fair25d(metadata) or metadata.get("as_of_date"):
        return
    local_day = now.astimezone(_SCHEDULER_TIMEZONE).date() if now.tzinfo is not None else now.date()
    metadata["as_of_date"] = (local_day - timedelta(days=1)).isoformat()


def _scheduled_local_date_from_payload(payload: Mapping[str, object]) -> str | None:
    """Return the scheduler-local creation date embedded in a research job."""

    task_payload = _json_dict(payload.get("task"))
    raw_created_at = str(task_payload.get("created_at") or "").strip()
    raw_date = raw_created_at[:10]
    try:
        return date.fromisoformat(raw_date).isoformat()
    except ValueError:
        return None


def _scheduled_fair25d_stale_info(
    payload: Mapping[str, object],
    *,
    now: datetime,
) -> JsonDict:
    """Return facts for the scheduled fair25d stale guard.

    The guard intentionally uses the canonical trading calendar rather than
    natural-day arithmetic.  If the calendar cannot be read, the result is
    ``status=unknown`` and the job is left untouched; a missing calendar must
    not silently discard research work.
    """

    task_payload = _json_dict(payload.get("task"))
    metadata = _json_dict(task_payload.get("metadata"))
    if not _is_scheduled_fair25d(metadata):
        return {"status": "not_applicable"}

    created_local_date = _scheduled_local_date_from_payload(payload)
    if created_local_date is None:
        return {"status": "unknown", "reason": "scheduled_created_date_missing"}

    current_local_date = (
        now.astimezone(_SCHEDULER_TIMEZONE).date()
        if now.tzinfo is not None
        else now.date()
    )
    if current_local_date.isoformat() <= created_local_date:
        return {
            "status": "fresh",
            "created_local_date": created_local_date,
            "current_local_date": current_local_date.isoformat(),
            "trading_day_age": 0,
        }

    max_stale = max(_int_or_default(metadata.get("max_stale_trading_days"), 3), 0)
    try:
        calendar = get_calendar_service()
        trading_days = calendar.get_trading_dates(
            (date.fromisoformat(created_local_date) + timedelta(days=1)).isoformat(),
            current_local_date.isoformat(),
        )
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        return {
            "status": "unknown",
            "reason": "trading_calendar_unavailable",
            "error": str(exc),
            "created_local_date": created_local_date,
            "current_local_date": current_local_date.isoformat(),
        }

    trading_day_age = len({str(day)[:10] for day in trading_days if str(day).strip()})
    return {
        "status": "stale" if trading_day_age > max_stale else "fresh",
        "created_local_date": created_local_date,
        "current_local_date": current_local_date.isoformat(),
        "trading_day_age": trading_day_age,
        "max_stale_trading_days": max_stale,
    }


def build_research_idempotency_key(task: DataUpdateTask) -> str:
    payload = {
        "task_type": str(task.task_type.value),
        "metadata": _task_metadata_for_key(task.metadata),
    }
    if _is_scheduled_fair25d(task.metadata):
        payload["scheduled_local_date"] = task.created_at.date().isoformat()
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _task_to_payload(task: DataUpdateTask) -> JsonDict:
    return {
        "task_id": str(task.task_id),
        "task_type": str(task.task_type.value),
        "priority": str(task.priority.value),
        "created_at": task.created_at.isoformat(),
        "metadata": dict(task.metadata),
        "depends_on": list(task.depends_on),
        "dependent_tasks": list(task.dependent_tasks),
        "max_retries": int(task.max_retries),
    }


def task_from_research_job(payload: Mapping[str, object]) -> DataUpdateTask:
    task_payload = _json_dict(payload.get("task"))
    created_at = _parse_utc(task_payload.get("created_at")) or _utc_now()
    task_type = DataUpdateTaskType(str(task_payload.get("task_type") or ""))
    priority = TaskPriority(str(task_payload.get("priority") or TaskPriority.LOW.value))
    return DataUpdateTask(
        task_id=str(task_payload.get("task_id") or payload.get("job_id") or ""),
        task_type=task_type,
        priority=priority,
        created_at=created_at.replace(tzinfo=None),
        metadata=_json_dict(task_payload.get("metadata")),
        depends_on=_string_list(task_payload.get("depends_on")),
        dependent_tasks=_string_list(task_payload.get("dependent_tasks")),
        max_retries=_int_or_default(task_payload.get("max_retries"), _MAX_RETRY_ATTEMPTS),
    )


def _build_research_scheduler() -> object:
    """Use the same composition root as the long-lived formal scheduler."""
    from bootstrap_app_services import build_data_update_scheduler

    return build_data_update_scheduler()


class ResearchJobStore:
    """Durable state for explicit research runners, never a formal request inbox."""

    def __init__(self, root: Path = _DEFAULT_ROOT) -> None:
        self._root = Path(root)

    @contextmanager
    def _store_lock(self) -> Iterator[None]:
        """Serialize claim and terminal state transitions across runner processes."""

        self._root.mkdir(parents=True, exist_ok=True)
        lock_path = self._root / ".store.lock"
        lock = acquire_process_lock(path=str(lock_path), timeout_seconds=30.0)
        try:
            yield
        finally:
            lock.release()

    def _path(self, job_id: str) -> Path:
        return self._root / f"{job_id}.json"

    def _read(self, job_id: str) -> JsonDict | None:
        try:
            payload = json.loads(self._path(job_id).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    def _write(self, payload: Mapping[str, object]) -> None:
        job_id = str(payload.get("job_id") or "").strip()
        if not job_id:
            raise ValueError("research_job_missing_job_id")
        path = self._path(job_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        os.replace(temporary, path)

    def _terminalize_prequential_oos_checkpoints(
        self,
        *,
        task: DataUpdateTask,
        reason: str,
        now: datetime | None = None,
    ) -> JsonDict:
        """Close run-local OOS checkpoints when their research job is terminal.

        A killed worker cannot execute the training runtime's normal finally
        block.  The job store is the only reliable terminal boundary, so it
        marks the same run's still-running checkpoints as blocked here.
        """

        metadata = task.metadata
        if not bool(metadata.get("research_only_oos")):
            return {
                "status": "not_applicable",
                "inspected_count": 0,
                "terminalized_paths": [],
                "write_failed_paths": [],
            }
        research_run_id = str(metadata.get("research_run_id") or "").strip()
        if (
            not research_run_id
            or Path(research_run_id).name != research_run_id
            or research_run_id in {".", ".."}
        ):
            return {
                "status": "not_applicable",
                "inspected_count": 0,
                "terminalized_paths": [],
                "write_failed_paths": [],
            }
        runtime_root = self._root.parent.parent / "stock_selector_prequential_oos"
        if not runtime_root.is_dir():
            return {
                "status": "not_applicable",
                "inspected_count": 0,
                "terminalized_paths": [],
                "write_failed_paths": [],
            }
        evidence_roots = sorted(
            path
            for path in runtime_root.glob(f"{research_run_id}__prequential_oos*")
            if path.is_dir()
        )
        terminalized: list[str] = []
        write_failed: list[str] = []
        inspected_count = 0
        terminalized_at = _utc_iso(now)
        for evidence_root in evidence_roots:
            for checkpoint_path in sorted(evidence_root.glob("run_state__snapshot_*.json")):
                try:
                    payload = json.loads(checkpoint_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError, TypeError, ValueError):
                    continue
                if not isinstance(payload, dict) or str(payload.get("status") or "").lower() != "running":
                    continue
                inspected_count += 1
                payload["status"] = "blocked"
                payload["terminal_reason"] = str(reason or "research_job_failed")
                payload["terminalized_at_utc"] = terminalized_at
                payload["terminal_source"] = "research_iofast_job_store"
                temporary = checkpoint_path.with_name(f".{checkpoint_path.name}.tmp")
                try:
                    temporary.write_text(
                        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    os.replace(temporary, checkpoint_path)
                except OSError:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError:
                        pass
                    write_failed.append(checkpoint_path.as_posix())
                    continue
                terminalized.append(checkpoint_path.as_posix())
        return {
            "status": "partial" if write_failed else "ready",
            "inspected_count": int(inspected_count),
            "terminalized_paths": terminalized,
            "write_failed_paths": write_failed,
        }

    def _find_by_key(
        self,
        key: str,
        *,
        scheduled_fair25d: bool = False,
        scheduled_local_date: str | None = None,
    ) -> JsonDict | None:
        try:
            paths = sorted(self._root.glob("*.json"))
        except OSError:
            return None
        exact_match: JsonDict | None = None
        for path in paths:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            status = str(payload.get("status") or "")
            if status not in _PENDING_RESEARCH_STATUSES | {"succeeded"}:
                continue
            if scheduled_fair25d and status in _PENDING_RESEARCH_STATUSES:
                task_payload = _json_dict(payload.get("task"))
                metadata = _json_dict(task_payload.get("metadata"))
                if _is_scheduled_fair25d(metadata):
                    existing_local_date = _scheduled_local_date_from_payload(payload)
                    if existing_local_date == scheduled_local_date or status == "leased":
                        return payload
                    # An older unclaimed scheduled refresh must not block the
                    # current day's refresh. submit() will preserve it as an
                    # audit record with status=superseded.
                    continue
            if str(payload.get("idempotency_key") or "") == key:
                exact_match = payload
                if not scheduled_fair25d:
                    return exact_match
        return exact_match

    def _find_stale_scheduled_fair25d_jobs(self, *, scheduled_local_date: str) -> list[JsonDict]:
        """Find older unclaimed scheduled fair25d jobs for safe supersession."""

        try:
            paths = sorted(self._root.glob("*.json"))
        except OSError:
            return []
        stale: list[JsonDict] = []
        for path in paths:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            if str(payload.get("status") or "") not in _SUPERSEDEABLE_SCHEDULED_STATUSES:
                continue
            metadata = _json_dict(_json_dict(payload.get("task")).get("metadata"))
            if not _is_scheduled_fair25d(metadata):
                continue
            existing_local_date = _scheduled_local_date_from_payload(payload)
            if existing_local_date is not None and existing_local_date < scheduled_local_date:
                stale.append(payload)
        return stale

    def _supersede_scheduled_job(
        self,
        payload: Mapping[str, object],
        *,
        replacement_job_id: str,
        now: str,
    ) -> None:
        superseded = dict(payload)
        superseded["status"] = "superseded"
        superseded["updated_at_utc"] = now
        superseded["superseded_at_utc"] = now
        superseded["superseded_by_job_id"] = replacement_job_id
        superseded["supersede_reason"] = "newer_scheduled_fair25d_job"
        self._write(superseded)

    def _supersede_stale_scheduled_job(
        self,
        payload: Mapping[str, object],
        *,
        stale_info: Mapping[str, object],
        now: datetime,
    ) -> None:
        superseded = dict(payload)
        superseded["status"] = "superseded"
        superseded["updated_at_utc"] = _utc_iso(now)
        superseded["superseded_at_utc"] = _utc_iso(now)
        superseded["superseded_by_job_id"] = ""
        superseded["supersede_reason"] = (
            "scheduled_fair25d_stale_beyond_max_trading_days"
        )
        superseded["stale_guard"] = dict(stale_info)
        self._write(superseded)

    def submit(self, task: DataUpdateTask) -> JsonDict:
        with self._store_lock():
            return self._submit_unlocked(task)

    def get_job(self, *, job_id: str) -> JsonDict | None:
        """Read one queued job without changing its lease or status."""
        with self._store_lock():
            return self._read(job_id)

    def list_jobs_for_request(self, *, request_id: str) -> list[JsonDict]:
        """Read all jobs carrying a request identity, including explicit reruns."""
        rid = str(request_id or "").strip()
        if not rid:
            return []
        matches: list[JsonDict] = []
        with self._store_lock():
            try:
                paths = sorted(self._root.glob("*.json"))
            except OSError:
                return []
            for path in paths:
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError, TypeError, ValueError):
                    continue
                if not isinstance(payload, dict):
                    continue
                task_payload = _json_dict(payload.get("task"))
                metadata = _json_dict(task_payload.get("metadata"))
                if str(metadata.get("request_id") or "").strip() == rid:
                    matches.append(payload)
        return sorted(
            matches,
            key=lambda payload: (
                str(payload.get("created_at_utc") or ""),
                str(payload.get("job_id") or ""),
            ),
        )

    def _submit_unlocked(self, task: DataUpdateTask) -> JsonDict:
        if not is_research_iofast_task(task.metadata):
            raise ValueError("research_job_requires_research_iofast_lane")
        # A manual rerun gets a new queue/job identity, but it must retain the
        # same research run identity so run-local OOS checkpoints can resume.
        # Input identity validation remains the authority for rejecting drift.
        if bool(task.metadata.get("research_only_oos")) or _is_scheduled_fair25d(task.metadata):
            task.metadata.setdefault("research_run_id", str(task.task_id or "").strip())
        key = build_research_idempotency_key(task)
        scheduled_fair25d = _is_scheduled_fair25d(task.metadata)
        scheduled_local_date = task.created_at.date().isoformat() if scheduled_fair25d else None
        matched = self._find_by_key(
            key,
            scheduled_fair25d=scheduled_fair25d,
            scheduled_local_date=scheduled_local_date,
        )
        if matched is not None:
            return {
                "job_id": str(matched.get("job_id") or ""),
                "created": False,
                "status": str(matched.get("status") or ""),
                "idempotency_key": str(matched.get("idempotency_key") or key),
            }
        job_id = str(task.task_id or uuid.uuid4().hex)
        now = _utc_iso()
        if scheduled_fair25d and scheduled_local_date is not None:
            for stale_payload in self._find_stale_scheduled_fair25d_jobs(
                scheduled_local_date=scheduled_local_date
            ):
                self._supersede_scheduled_job(
                    stale_payload,
                    replacement_job_id=job_id,
                    now=now,
                )
        payload: JsonDict = {
            "schema_version": _JOB_SCHEMA_VERSION,
            "job_id": job_id,
            "status": "ready",
            "idempotency_key": key,
            "task": _task_to_payload(task),
            "attempt_count": 0,
            "created_at_utc": now,
            "updated_at_utc": now,
            "next_attempt_at_utc": now,
        }
        self._write(payload)
        return {"job_id": job_id, "created": True, "status": "ready", "idempotency_key": key}

    def claim(self, *, job_id: str, runner_id: str, now: datetime | None = None) -> JsonDict | None:
        with self._store_lock():
            return self._claim_unlocked(job_id=job_id, runner_id=runner_id, now=now)

    def update_claimed_task_metadata(
        self,
        *,
        job_id: str,
        runner_id: str,
        updates: Mapping[str, object],
    ) -> JsonDict:
        """Atomically persist a metadata patch under the current research lease."""

        with self._store_lock():
            payload = self._read(job_id)
            if payload is None:
                raise ValueError("research_job_not_found")
            if (
                str(payload.get("status") or "") != "leased"
                or str(payload.get("lease_owner") or "") != str(runner_id)
            ):
                return {
                    "job_id": str(job_id),
                    "status": "stale_claim",
                    "reason": "research_job_lease_owner_mismatch",
                }
            task_payload = _json_dict(payload.get("task"))
            metadata = _json_dict(task_payload.get("metadata"))
            metadata.update(dict(updates))
            task_payload["metadata"] = metadata
            payload["task"] = task_payload
            payload["updated_at_utc"] = _utc_iso()
            self._write(payload)
            return payload

    def _claim_unlocked(self, *, job_id: str, runner_id: str, now: datetime | None = None) -> JsonDict | None:
        payload = self._read(job_id)
        if payload is None:
            return None
        current = now or _utc_now()
        status = str(payload.get("status") or "")
        stale_info = _scheduled_fair25d_stale_info(payload, now=current)
        if status in _SUPERSEDEABLE_SCHEDULED_STATUSES and stale_info.get("status") == "stale":
            self._supersede_stale_scheduled_job(payload, stale_info=stale_info, now=current)
            return None
        if status == "leased":
            lease_expires = _parse_utc(payload.get("lease_expires_at_utc"))
            if lease_expires is not None and lease_expires > current:
                return None
            payload["status"] = "retry_wait"
            payload["lease_recovered_at_utc"] = _utc_iso(current)
            payload["next_attempt_at_utc"] = _utc_iso(current)
            status = "retry_wait"
        if status == "retry_wait":
            next_attempt = _parse_utc(payload.get("next_attempt_at_utc"))
            if next_attempt is not None and next_attempt > current:
                return None
        elif status != "ready":
            return None
        task_payload = _json_dict(payload.get("task"))
        metadata = _json_dict(task_payload.get("metadata"))
        if _is_scheduled_fair25d(metadata):
            _set_scheduled_fair25d_cutoff(metadata, now=current)
            task_payload["metadata"] = metadata
            payload["task"] = task_payload
        payload["status"] = "leased"
        payload["attempt_count"] = _int_or_default(payload.get("attempt_count"), 0) + 1
        payload["lease_owner"] = str(runner_id)
        payload["leased_at_utc"] = _utc_iso(current)
        payload["lease_expires_at_utc"] = _utc_iso(
            current + timedelta(seconds=_lease_seconds_for_payload(payload))
        )
        payload["updated_at_utc"] = _utc_iso(current)
        self._write(payload)
        return payload

    def next_claimable_job_id(self, *, now: datetime | None = None) -> str | None:
        with self._store_lock():
            return self._next_claimable_job_id_unlocked(now=now)

    def _next_claimable_job_id_unlocked(self, *, now: datetime | None = None) -> str | None:
        current = now or _utc_now()
        try:
            paths = sorted(self._root.glob("*.json"))
        except OSError:
            return None
        for path in paths:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            status = str(payload.get("status") or "")
            stale_info = _scheduled_fair25d_stale_info(payload, now=current)
            if status in _SUPERSEDEABLE_SCHEDULED_STATUSES and stale_info.get("status") == "stale":
                self._supersede_stale_scheduled_job(payload, stale_info=stale_info, now=current)
                continue
            if status == "ready":
                return str(payload.get("job_id") or "") or None
            if status == "retry_wait":
                next_attempt = _parse_utc(payload.get("next_attempt_at_utc"))
                if next_attempt is None or next_attempt <= current:
                    return str(payload.get("job_id") or "") or None
            if status == "leased":
                lease_expires = _parse_utc(payload.get("lease_expires_at_utc"))
                if lease_expires is not None and lease_expires <= current:
                    return str(payload.get("job_id") or "") or None
        return None

    def finish(
        self,
        *,
        job_id: str,
        task: DataUpdateTask,
        runner_id: str,
        now: datetime | None = None,
    ) -> JsonDict:
        with self._store_lock():
            return self._finish_unlocked(job_id=job_id, task=task, runner_id=runner_id, now=now)

    def fail_claim_after_worker_exit(
        self,
        *,
        job_id: str,
        runner_id: str,
        error_message: str,
        timeout_seconds: int | None = None,
        now: datetime | None = None,
    ) -> JsonDict:
        """Close only this worker's lease after its isolated process has exited."""
        with self._store_lock():
            payload = self._read(job_id)
            if payload is None:
                raise ValueError("research_job_not_found")
            if (
                str(payload.get("status") or "") != "leased"
                or str(payload.get("lease_owner") or "") != str(runner_id)
            ):
                return {
                    "job_id": str(job_id),
                    "status": "stale_claim",
                    "reason": "research_job_lease_owner_mismatch",
                }
            task = task_from_research_job(payload)
            task.status = TaskStatus.FAILED
            task.completed_at = datetime.now()
            task.error_message = str(error_message)
            task.metadata["research_retryable_failure"] = False
            if timeout_seconds is not None:
                task.metadata["research_worker_timeout"] = {
                    "timed_out": True,
                    "timeout_seconds": int(timeout_seconds),
                    "policy": "process_group_terminated_and_claim_closed",
                }
            return self._finish_unlocked(
                job_id=job_id,
                task=task,
                runner_id=runner_id,
                now=now,
            )

    def _finish_unlocked(
        self,
        *,
        job_id: str,
        task: DataUpdateTask,
        runner_id: str | None = None,
        now: datetime | None = None,
    ) -> JsonDict:
        payload = self._read(job_id)
        if payload is None:
            raise ValueError("research_job_not_found")
        # Worker exit paths may submit a reduced task object. Preserve the
        # persisted research identity so terminal cleanup still reaches the
        # run-local checkpoints.
        persisted_task = task_from_research_job(payload)
        persisted_metadata = dict(persisted_task.metadata or {})
        persisted_metadata.update(dict(task.metadata or {}))
        task.metadata = persisted_metadata
        if (
            str(payload.get("status") or "") != "leased"
            or str(payload.get("lease_owner") or "") != str(runner_id)
        ):
            return {
                "job_id": str(job_id),
                "status": "stale_claim",
                "reason": "research_job_lease_owner_mismatch",
            }
        current = now or _utc_now()
        completed = task.status == TaskStatus.COMPLETED
        task_payload = _task_to_payload(task)
        task_payload["status"] = str(task.status.value)
        task_payload["error_message"] = str(task.error_message or "")
        payload["task"] = task_payload
        payload["updated_at_utc"] = _utc_iso(current)
        payload.pop("lease_owner", None)
        payload.pop("lease_expires_at_utc", None)
        if completed:
            payload["status"] = "succeeded"
            payload["completed_at_utc"] = _utc_iso(current)
        elif bool(task.metadata.get("research_retryable_failure")) and _int_or_default(payload.get("attempt_count"), 0) < _MAX_RETRY_ATTEMPTS:
            attempt = max(_int_or_default(payload.get("attempt_count"), 1), 1)
            delay = _RETRY_DELAYS_SECONDS[min(attempt - 1, len(_RETRY_DELAYS_SECONDS) - 1)]
            payload["status"] = "retry_wait"
            payload["next_attempt_at_utc"] = _utc_iso(current + timedelta(seconds=delay))
            payload["retry_reason"] = str(task.error_message or "retryable_research_failure")
        else:
            payload["status"] = "failed"
            payload["completed_at_utc"] = _utc_iso(current)
        if (
            task.status == TaskStatus.FAILED
            and not bool(task.metadata.get("research_retryable_failure"))
        ):
            terminalization = self._terminalize_prequential_oos_checkpoints(
                task=task,
                reason=str(task.error_message or "research_job_failed"),
                now=current,
            )
            task.metadata["research_oos_checkpoint_terminalization"] = terminalization
            raw_failed_paths = terminalization.get("write_failed_paths")
            failed_paths = (
                [str(path) for path in raw_failed_paths]
                if isinstance(raw_failed_paths, list)
                else []
            )
            if failed_paths:
                task.error_message = (
                    f"{str(task.error_message or 'research_job_failed')};"
                    f"research_oos_checkpoint_terminalization_failed:{len(failed_paths)}"
                )
            task_payload = _task_to_payload(task)
            task_payload["status"] = str(task.status.value)
            task_payload["error_message"] = str(task.error_message or "")
            payload["task"] = task_payload
        self._write(payload)
        return payload

    def rerun(self, *, job_id: str) -> JsonDict:
        payload = self._read(job_id)
        if payload is None:
            raise ValueError("research_job_not_found")
        task = task_from_research_job(payload)
        if bool(task.metadata.get("research_only_oos")):
            task_payload = _json_dict(payload.get("task"))
            timeout_metadata = _json_dict(task.metadata.get("research_worker_timeout"))
            if task.metadata.get("allow_timeout_continuation") is not True:
                raise ValueError("research_oos_timeout_continuation_not_authorized")
            if (
                str(payload.get("status") or "") != "failed"
                or str(task_payload.get("status") or "") != TaskStatus.FAILED.value
                or timeout_metadata.get("timed_out") is not True
            ):
                raise ValueError("research_oos_timeout_continuation_requires_timeout")
        task.task_id = uuid.uuid4().hex
        task.metadata.pop("research_worker_timeout", None)
        task.metadata.pop("research_retryable_failure", None)
        task.metadata["research_rerun_nonce"] = uuid.uuid4().hex
        return self.submit(task)


def _fair25d_snapshot_wait(pending: Mapping[str, object], *, now: datetime) -> JsonDict:
    from zservices.data.trad_data_snapshot_runtime import (
        HOST_UNIFIED_ROOT,
        build_snapshot_status,
        published_snapshot_covers,
    )

    from .scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _build_fair25d_baseline_refresh_plan,
    )

    task = task_from_research_job(pending)
    if task.task_type != DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL:
        return {}
    _set_scheduled_fair25d_cutoff(task.metadata, now=now)
    plan = _build_fair25d_baseline_refresh_plan(task=task)
    end_date = str(plan.get("window_end") or "")
    if not plan.get("should_generate") or not end_date:
        return {}
    snapshot = build_snapshot_status(
        host_root=HOST_UNIFIED_ROOT,
        snapshot_root=HOST_UNIFIED_ROOT,
        required_end_date=end_date,
        refresh_reason="research_fair25d_before_claim",
    )
    if published_snapshot_covers(snapshot_root=HOST_UNIFIED_ROOT, status=snapshot):
        return {}
    return {
        "status": "waiting",
        "reason": "research_fair25d_snapshot_not_ready",
        "job_id": str(pending.get("job_id") or ""),
        "required_end_date": end_date,
    }


def run_research_job_once(
    *,
    job_id: str,
    runner_id: str,
    store: ResearchJobStore | None = None,
    scheduler_factory: Callable[[], object] | None = None,
) -> JsonDict:
    active_store = store or ResearchJobStore()
    claim_time = _utc_now()
    if os.environ.get("SCHEDULER_EXECUTION_LANE") == "research_iofast":
        pending = active_store.get_job(job_id=job_id)
        if pending is not None and pending.get("status") == "ready":
            task_payload = _json_dict(pending.get("task"))
            metadata = _json_dict(task_payload.get("metadata"))
            if _is_scheduled_fair25d(metadata) and _scheduled_fair25d_stale_info(
                pending, now=claim_time,
            ).get("status") != "stale":
                waiting = _fair25d_snapshot_wait(pending, now=claim_time)
                if waiting:
                    return waiting
    claimed = active_store.claim(job_id=job_id, runner_id=runner_id, now=claim_time)
    if claimed is None:
        return {"status": "skipped", "reason": "job_not_claimable", "job_id": str(job_id)}
    if scheduler_factory is None:
        scheduler_factory = _build_research_scheduler
    task = task_from_research_job(claimed)
    task.metadata["research_job_id"] = str(job_id)
    task.metadata["research_runner_id"] = str(runner_id)
    task.metadata_persistor = lambda updates: active_store.update_claimed_task_metadata(
        job_id=job_id,
        runner_id=runner_id,
        updates=updates,
    )
    try:
        scheduler = scheduler_factory()
    except Exception as exc:
        # The handler has not started; close only this claim through its store.
        task.status = TaskStatus.FAILED
        task.completed_at = datetime.now()
        task.error_message = f"research_scheduler_initialization_failed:{type(exc).__name__}"
        task.metadata["research_retryable_failure"] = False
        result = active_store.finish(job_id=job_id, task=task, runner_id=runner_id)
        if str(result.get("status") or "") == "stale_claim":
            return {
                "status": "skipped",
                "reason": "research_job_lease_lost",
                "job_id": str(job_id),
            }
        return {"status": str(result.get("status") or "failed"), "job_id": str(job_id)}
    try:
        config = getattr(scheduler, "config", None)
        if config is not None:
            config.enable_retry = False
        task.status = TaskStatus.RUNNING
        task.started_at = datetime.now()
        running = getattr(scheduler, "running_tasks", None)
        if isinstance(running, dict):
            running[task.task_id] = task
        from .runner import _LegacySchedulerRunnerHost, execute_task

        execute_task(cast(_LegacySchedulerRunnerHost, scheduler), task)
    finally:
        executor = getattr(scheduler, "executor", None)
        shutdown = getattr(executor, "shutdown", None)
        if callable(shutdown):
            shutdown(wait=True)
    # A research job is terminal only after every scheduler-owned worker exits.
    # Finishing the claim first can expose a terminal job while a child worker
    # still holds its inputs and keeps the runner alive.
    result = active_store.finish(job_id=job_id, task=task, runner_id=runner_id)
    if str(result.get("status") or "") == "stale_claim":
        return {
            "status": "skipped",
            "reason": "research_job_lease_lost",
            "job_id": str(job_id),
        }
    return {"status": str(result.get("status") or "failed"), "job_id": str(job_id)}


__all__ = [
    "ResearchJobStore",
    "build_research_idempotency_key",
    "is_research_iofast_task",
    "run_research_job_once",
    "task_from_research_job",
]
