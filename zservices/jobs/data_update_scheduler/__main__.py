"""
文件路径：zservices/jobs/data_update_scheduler/__main__.py
文件名：__main__.py
主要功能/职责：为 DataUpdateScheduler 提供稳定的模块级启动入口（容器常驻/阻塞运行）。

说明：
- 这是对历史 scripts 启动入口的 canonical 收敛替代；
- 通过 `python -m zservices.jobs.data_update_scheduler` 启动，避免出现第二入口。
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import os
import socket
import threading
import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

from share.types import TaskStatus
from zinfra.logging import configure_logging, get_logger, purge_log_artifacts
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.governance.alerting.alert_ssot import purge_alerts_older_than, write_alert_fact
from zservices.governance.version_control import (
    PYTHON_RELEASE_TREE_FINGERPRINT_ALGORITHM,
    fingerprint_python_release_tree,
)
from zservices.training.training_activity_runtime import reconcile_orphan_training_run_manifests

from . import DataUpdateSchedulerConfig
from .defaults import resolve_history_dir
from .runner import _LegacySchedulerRunnerHost, _retry_task
from .scheduler import DataUpdateScheduler
from .scheduler_workflow_factory import DailyWorkflowResumeHistoryInvalid
from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType, TaskPriority


def _parse_cli_args(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Run the canonical DataUpdateScheduler process.",
    )
    parser.parse_args(argv)


configure_logging()
logger = get_logger(__name__)

SCHEDULER_TCP_PROBE_EXCEPTIONS = (OSError,)
SCHEDULER_HEARTBEAT_EXCEPTIONS = (OSError, TypeError, ValueError, RuntimeError)
SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS = (OSError, TypeError, ValueError, RuntimeError)
# The formal process imports the complete immutable release tree.  The
# heartbeat must fingerprint that same tree (and the complete workspace
# candidate tree), otherwise changes in data, training, or preflight modules
# can be silently reported as already released merely because the scheduler
# package itself is unchanged.
_SCHEDULER_SOURCE_ROOT = Path("/opt/trad_release")
_SCHEDULER_WORKSPACE_SOURCE_ROOT = Path("/app")
_ORPHAN_RL_MANIFEST_RECONCILIATION_INTERVAL_SECONDS = 300.0
_RL_TRAINING_MANIFEST_ROOTS = (
    Path("runtime_data/training_runs"),
    Path("runtime_data/research/rl_training_batches"),
    Path("runtime_data/research/optuna"),
    Path("runtime_data/model_snapshots/rl_trader"),
)

_SCHEDULER_IMPORT_CONTRACT: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "zservices.market_env.daily_facts_runtime",
        ("load_bound_market_env_daily_facts_frame",),
    ),
    (
        "zservices.training.rl_training_runtime_market_env",
        ("_build_market_env_preflight_summary",),
    ),
    (
        "zservices.training.rl_serving_runtime",
        ("predict_trader_rl_target_rows",),
    ),
    (
        "zservices.preflight.scheduler_preflight_guard.index_service",
        ("run_data_update_task_preflight",),
    ),
)


def _iso_utc_now() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _scheduler_source_fingerprint(*, source_root: Path = _SCHEDULER_SOURCE_ROOT) -> tuple[str, int]:
    return fingerprint_python_release_tree(source_root=source_root)


def _has_active_workflow_tasks(*, scheduler: object, workflow_id: str) -> bool:
    """Return whether the current scheduler still owns live tasks for a workflow.

    A restart drops in-memory queues while task history remains on disk.  Startup
    recovery must distinguish that case from a recovery workflow that is still
    active, otherwise it either silently leaves a gap or creates duplicate DAGs.
    This helper only inspects the scheduler's existing in-memory task maps/queues;
    it does not read or write business artifacts.
    """

    target = str(workflow_id or "").strip()
    if not target:
        return False

    candidates: list[object] = []
    for attr_name in ("running_tasks", "pending_workflow_tasks"):
        value = getattr(scheduler, attr_name, None)
        if isinstance(value, dict):
            candidates.extend(value.values())
    queues = getattr(scheduler, "task_queues", None)
    if isinstance(queues, dict):
        for queue in queues.values():
            if isinstance(queue, list):
                candidates.extend(queue)

    for task in candidates:
        metadata = getattr(task, "metadata", None)
        if isinstance(metadata, dict) and str(metadata.get("workflow_id") or "").strip() == target:
            return True
    return False


def _reconcile_orphan_training_manifests_if_due(
    *,
    last_run_monotonic: float,
    now_monotonic: float,
) -> float:
    """Periodically close safe RL runtime remnants without touching business state."""

    if now_monotonic - last_run_monotonic < _ORPHAN_RL_MANIFEST_RECONCILIATION_INTERVAL_SECONDS:
        return last_run_monotonic
    try:
        orphan_recovery = reconcile_orphan_training_run_manifests(
            training_runs_roots=_RL_TRAINING_MANIFEST_ROOTS
        )
        raw_recovered_count = orphan_recovery.get("recovered_count", 0)
        recovered_count = (
            int(raw_recovered_count)
            if isinstance(raw_recovered_count, (int, float, str))
            else 0
        )
        if recovered_count > 0:
            logger.warning(
                "scheduler heartbeat recovered orphaned RL manifests: count=%d",
                recovered_count,
            )
    except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS as exc:
        logger.error(
            "scheduler heartbeat RL manifest recovery failed: %s",
            exc,
            exc_info=True,
        )
    return now_monotonic


def _read_calendar_latest_day(*, calendar_path: Path) -> str | None:
    """Read the latest valid date from the canonical calendar without inference."""

    try:
        with calendar_path.open("r", encoding="utf-8", newline="") as handle:
            rows = csv.DictReader(handle)
            fieldnames = {str(name or "").strip() for name in rows.fieldnames or []}
            date_field = next(
                (name for name in ("cal_date", "trade_date", "date") if name in fieldnames),
                None,
            )
            if date_field is None:
                return None
            dates: list[str] = []
            for row in rows:
                raw = str(row.get(date_field) or "").strip().replace("-", "")
                if len(raw) != 8 or not raw.isdigit():
                    continue
                try:
                    datetime.strptime(raw, "%Y%m%d")
                except ValueError:
                    continue
                dates.append(raw)
            return max(dates) if dates else None
    except (OSError, UnicodeError, csv.Error, TypeError, ValueError):
        return None


def _has_calendar_startup_recovery_attempt(*, history_dir: Path, recovery_key: str) -> bool:
    """Keep one explicit calendar recovery attempt per scheduler-local day."""

    if not history_dir.is_dir():
        return False
    for path in history_dir.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        metadata = payload.get("metadata")
        if not isinstance(metadata, dict):
            continue
        if (
            str(metadata.get("startup_recovery_kind") or "") == "trading_calendar"
            and str(metadata.get("recovery_key") or "") == recovery_key
        ):
            return True
    return False


def _recover_missed_trading_calendar_update(
    *,
    scheduler: DataUpdateScheduler,
    history_dir: Path,
    now: datetime | None = None,
    calendar_path: Path = Path("trad_data") / "unified" / "trading_calendar.csv",
) -> str | None:
    """Queue the existing calendar handler when a scheduled refresh was missed.

    This is a startup repair for the single calendar SSOT.  It never infers open
    days or writes a parallel calendar and is idempotent for the local day.
    """

    config = getattr(scheduler, "config", None)
    schedule = getattr(config, "schedule_config", {})
    if not isinstance(schedule, dict) or not str(schedule.get("weekly_trading_calendar_update") or "").strip():
        return None

    current = now or datetime.now(tz=ZoneInfo("Asia/Shanghai"))
    if current.tzinfo is None:
        current = current.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    # Do not pre-empt the scheduled Sunday refresh before its 03:50 slot.
    if current.weekday() == 6 and (current.hour, current.minute) < (3, 50):
        return None

    today = current.strftime("%Y%m%d")
    latest = _read_calendar_latest_day(calendar_path=calendar_path)
    if latest is not None and latest >= today:
        return None

    recovery_key = f"trading_calendar_startup_{today}"
    if _has_calendar_startup_recovery_attempt(history_dir=history_dir, recovery_key=recovery_key):
        return None

    from .task_defs import DataUpdateTaskType, TaskPriority

    task_id = scheduler.create_task(
        DataUpdateTaskType.TRADING_CALENDAR,
        priority=TaskPriority.HIGH,
        metadata={
            "schedule_job_id": "weekly_trading_calendar_update",
            "startup_recovery": True,
            "startup_recovery_kind": "trading_calendar",
            "recovery_key": recovery_key,
            "calendar_ssot_path": calendar_path.as_posix(),
            "calendar_latest_before": latest,
            "calendar_recovery_reason": "scheduled_refresh_missed_or_calendar_behind_startup_day",
        },
    )
    logger.warning(
        "scheduler startup queued trading-calendar recovery: task=%s latest=%s today=%s",
        task_id,
        latest or "missing",
        today,
    )
    return str(task_id)


def _validate_scheduler_import_contract() -> None:
    """Fail before scheduling if the formal plan import graph is incomplete."""
    missing: list[str] = []
    for module_name, required_symbols in _SCHEDULER_IMPORT_CONTRACT:
        try:
            module = importlib.import_module(module_name)
        except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
            missing.append(f"{module_name}: {type(exc).__name__}: {exc}")
            continue
        for symbol in required_symbols:
            if not callable(getattr(module, symbol, None)):
                missing.append(f"{module_name}.{symbol}: missing_or_not_callable")
    if missing:
        detail = "; ".join(missing)
        logger.critical("scheduler import contract failed; refusing to start: %s", detail)
        raise RuntimeError(f"scheduler_import_contract_failed: {detail}")


def _write_scheduler_heartbeat(
    *,
    started_at_utc: str,
    boot_id: str,
    loaded_source_fingerprint: str,
    source_root: Path | None = None,
    heartbeat_root: Path | None = None,
) -> None:
    """落盘后台调度器心跳 SSOT（供 UI 读取，避免"看起来在跑但无证据"）。"""
    root = heartbeat_root or Path("/app/runtime_data/background_services")
    root.mkdir(parents=True, exist_ok=True)
    observed_source_root = source_root or (
        _SCHEDULER_WORKSPACE_SOURCE_ROOT
        if _SCHEDULER_WORKSPACE_SOURCE_ROOT.is_dir()
        else _SCHEDULER_SOURCE_ROOT
    )
    current_source_fingerprint, source_file_count = _scheduler_source_fingerprint(
        source_root=observed_source_root,
    )
    reload_required = current_source_fingerprint != str(loaded_source_fingerprint)
    payload = {
        "service_id": "scheduler",
        "display_name": "调度器（scheduler 容器）",
        "status": "reload_required" if reload_required else "running",
        "pid": os.getpid(),
        "boot_id": str(boot_id or ""),
        "started_at_utc": started_at_utc,
        "last_heartbeat_utc": _iso_utc_now(),
        "component": "zservices.jobs.data_update_scheduler",
        "source_fingerprint_algorithm": PYTHON_RELEASE_TREE_FINGERPRINT_ALGORITHM,
        "loaded_source_root": str(_SCHEDULER_SOURCE_ROOT),
        "observed_source_root": str(observed_source_root),
        "loaded_source_fingerprint": str(loaded_source_fingerprint),
        "current_source_fingerprint": current_source_fingerprint,
        "source_file_count": source_file_count,
        "reload_required": reload_required,
    }
    AtomicFileWriter.write_text(
        root / "scheduler.json",
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
        backup=False,
    )


def _probe_tcp(*, host: str, port: int, timeout_seconds: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=float(timeout_seconds)):
            return True
    except SCHEDULER_TCP_PROBE_EXCEPTIONS:
        return False


def _emit_service_probe_alerts(*, day: str) -> None:
    # Note: this runs inside the scheduler container. Keep it lightweight and best-effort.
    probes = [
        ("api", 8000),
        ("mongo", 27017),
        ("redis", 6379),
    ]
    for host, port in probes:
        ok = _probe_tcp(host=host, port=port, timeout_seconds=1.0)
        if ok:
            continue
        write_alert_fact(
            level="error",
            source="background_services.probe",
            title="\u540e\u53f0\u670d\u52a1\u63a2\u6d3b\u5931\u8d25",
            message=f"host={host}; port={port}; status=connect_failed",
            dedupe_key=f"probe_error:{host}:{day}",
            evidence={"host": host, "port": port, "probe": "tcp_connect"},
          )


def _purge_workspace_artifacts(*, retention_days: int) -> None:
    """Best-effort workspace artifact cleanup (non-business, facts-only).

    Targets:
    - 统一日志治理负责的正式/临时日志产物
    - reports/governance/governance_report_*.json (regeneratable reports)
    """
    if retention_days <= 0:
        return
    cutoff = time.time() - float(retention_days) * 86400.0
    try:
        log_stats = purge_log_artifacts(Path("/app"))
        if int(log_stats.get("removed_files", 0) or 0) > 0:
            logger.info(
                "log artifacts purged: removed=%d reclaimed_bytes=%d",
                int(log_stats.get("removed_files", 0) or 0),
                int(log_stats.get("reclaimed_bytes", 0) or 0),
            )
    except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS:
        pass
    targets: list[tuple[Path, str]] = [
        (Path("/app/reports/governance"), "governance_report_*.json"),
    ]
    removed = 0
    for root, pattern in targets:
        try:
            if not root.exists():
                continue
            for p in root.glob(pattern):
                try:
                    if not p.is_file():
                        continue
                    if p.stat().st_mtime >= cutoff:
                        continue
                    p.unlink()
                    removed += 1
                except OSError:
                    continue
        except OSError:
            continue
    if removed:
        logger.info("workspace artifacts purged: removed=%d retention_days=%d", removed, retention_days)


def _recover_interrupted_task_histories(*, history_dir: Path, recovered_at_utc: str) -> int:
    """Close interrupted workers and unstarted required snapshot requests at boot."""
    if not history_dir.is_dir():
        return 0
    recovered = 0
    for path in history_dir.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                continue
            status = payload.get("status")
            metadata = payload.get("metadata")
            metadata_dict = dict(metadata) if isinstance(metadata, dict) else {}
            request_id = metadata_dict.get("request_id")
            pending_required_repair = (
                status == "pending"
                and payload.get("task_type") == DataUpdateTaskType.STOCK_PRICE.value
                and metadata_dict.get("download_mode") == "required_snapshot_repair"
                and isinstance(request_id, str)
                and bool(request_id.strip())
            )
            if status != "running" and not pending_required_repair:
                continue
            if str(metadata_dict.get("execution_lane") or "").strip() == "research_iofast":
                # This task is owned by the independent scheduler_iofast runner.
                continue
            metadata_dict["scheduler_restart_recovery"] = {
                "status": "interrupted",
                "recovered_at_utc": str(recovered_at_utc),
            }
            payload["metadata"] = metadata_dict
            payload["status"] = "failed"
            payload["completed_at"] = str(recovered_at_utc)
            payload["error_message"] = (
                "scheduler_interrupted_before_required_snapshot_repair_dispatch"
                if pending_required_repair
                else "scheduler_interrupted_before_task_completion"
            )
            AtomicFileWriter.write_text(
                path,
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                backup=False,
            )
            recovered += 1
        except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS:
            continue
    return recovered


def _parse_task_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _string_list(value: object) -> list[str] | None:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        return None
    return list(value)


def _recover_scheduled_task_retries(
    *,
    scheduler: DataUpdateScheduler,
    history_dir: Path,
    now: datetime | None = None,
) -> int:
    """Restore only tasks whose persisted history proves a retry was scheduled."""
    if not history_dir.is_dir():
        return 0
    current = now or datetime.now(tz=timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    else:
        current = current.astimezone(timezone.utc)

    business_day = current.astimezone(ZoneInfo("Asia/Shanghai")).date()
    daily_prefix = f"daily_workflow_{business_day:%Y%m%d}"
    recovered = 0
    for path in sorted(history_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError):
            continue
        if not isinstance(payload, Mapping) or str(payload.get("status") or "") != "pending":
            continue
        metadata_raw = payload.get("metadata")
        if not isinstance(metadata_raw, Mapping):
            continue
        metadata = dict(metadata_raw)
        retry_scheduled = metadata.get("retry_scheduled")
        retry_count = payload.get("retry_count")
        retry_ready_after_timer = (
            retry_scheduled is False
            and type(retry_count) is int
            and retry_count > 0
            and "next_retry_at" not in metadata
        )
        if retry_scheduled is not True and not retry_ready_after_timer:
            continue
        if str(metadata.get("execution_lane") or "").strip() == "research_iofast":
            continue

        task_id = payload.get("task_id")
        task_type_raw = payload.get("task_type")
        priority_raw = payload.get("priority")
        retry_at = (
            _parse_task_datetime(metadata.get("next_retry_at"))
            if retry_scheduled is True
            else current
        )
        created_at = _parse_task_datetime(payload.get("created_at"))
        max_retries = payload.get("max_retries")
        depends_on = _string_list(payload.get("depends_on"))
        dependent_tasks = _string_list(payload.get("dependent_tasks"))
        if (
            not isinstance(task_id, str)
            or task_id != path.stem
            or not isinstance(task_type_raw, str)
            or not isinstance(priority_raw, str)
            or retry_at is None
            or created_at is None
            or type(retry_count) is not int
            or type(max_retries) is not int
            or retry_count < 0
            or max_retries <= 0
            # The runner increments the count when it schedules the retry.
            or retry_count > max_retries
            or depends_on is None
            or dependent_tasks is None
        ):
            logger.warning("scheduler retry recovery skipped malformed task history: %s", path.name)
            continue
        try:
            task_type = DataUpdateTaskType(task_type_raw)
            priority = TaskPriority(priority_raw)
        except ValueError:
            logger.warning("scheduler retry recovery skipped unknown task type or priority: %s", path.name)
            continue
        if (
            task_id in scheduler.running_tasks
            or task_id in scheduler.completed_tasks
            or task_id in scheduler.pending_workflow_tasks
            or any(
                queued.task_id == task_id
                for queue in scheduler.task_queues.values()
                for queued in queue
            )
        ):
            continue

        started_at = _parse_task_datetime(payload.get("started_at"))
        scheduled_at = _parse_task_datetime(payload.get("scheduled_at"))
        error_message_raw = payload.get("error_message")
        task = DataUpdateTask(
            task_id=task_id,
            task_type=task_type,
            priority=priority,
            status=scheduler.TaskStatus.PENDING,
            created_at=created_at,
            started_at=started_at,
            scheduled_at=scheduled_at,
            metadata=metadata,
            error_message=error_message_raw if isinstance(error_message_raw, str) else None,
            retry_count=retry_count,
            max_retries=max_retries,
            depends_on=depends_on,
            dependent_tasks=dependent_tasks,
        )
        workflow_id = str(metadata.get("workflow_id") or "")
        if (
            task_type == DataUpdateTaskType.STOCK_PRICE
            and workflow_id in (daily_prefix, f"{daily_prefix}_startup_recovery")
            and task_id == f"{workflow_id}_data_collection"
        ):
            if (
                retry_count == 0 or metadata.get("date") != business_day.isoformat()
                or metadata.get("download_mode") != "daily"
            ):
                logger.warning("scheduler retry recovery skipped invalid daily collection history: %s", path.name)
                continue
            if f"{workflow_id}_market_env_daily_facts" in scheduler.pending_workflow_tasks:
                continue
            try:
                restored_workflow_id = scheduler._get_workflow_factory().create_daily_workflow(
                    as_of_date=business_day.isoformat(), workflow_id=workflow_id,
                    force=True, retry_collection=task,
                )
            except DailyWorkflowResumeHistoryInvalid:
                logger.warning("scheduler retry recovery skipped inconsistent daily dependencies: %s", path.name)
                continue
            if restored_workflow_id != workflow_id:
                continue
        is_daily_downstream_retry = (
            task_type == DataUpdateTaskType.TRADER_PLAN_EXPORT
            and task_id == f"{workflow_id}_trader_plan_export"
        ) or (
            task_type == DataUpdateTaskType.MARKET_ENV_TRAINING
            and task_id == f"{workflow_id}_market_env_daily_facts"
        )
        if is_daily_downstream_retry and workflow_id in (daily_prefix, f"{daily_prefix}_startup_recovery"):
            _recover_missed_daily_workflow(
                scheduler=scheduler, history_dir=history_dir,
                now=current.astimezone(ZoneInfo("Asia/Shanghai")), retry_downstream=task,
            )
            if scheduler.pending_workflow_tasks.get(task_id) is not task:
                continue
        delay_seconds = max(0.0, (retry_at - current).total_seconds())
        if delay_seconds == 0:
            _retry_task(cast(_LegacySchedulerRunnerHost, scheduler), task)
        else:
            threading.Timer(
                delay_seconds,
                _retry_task,
                args=[cast(_LegacySchedulerRunnerHost, scheduler), task],
            ).start()
        recovered += 1
    return recovered


def _read_completed_daily_collection(
    *, payload: dict[str, object], workflow_id: str, day: str,
) -> DataUpdateTask | None:
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        return None
    collection = metadata.get("data_collection")
    if (
        payload.get("task_id") != f"{workflow_id}_data_collection"
        or payload.get("task_type") != "stock_price"
        or payload.get("status") != "completed"
        or payload.get("error_message")
        or metadata.get("workflow_id") != workflow_id
        or metadata.get("date") != day
        or metadata.get("download_mode") != "daily"
        or metadata.get("skip_downstream")
        or not isinstance(collection, dict)
        or collection.get("success") is not True
        or collection.get("date") != day
        or collection.get("skipped")
    ):
        return None
    timestamps: dict[str, datetime | None] = {}
    try:
        for field in ("created_at", "started_at", "completed_at", "scheduled_at"):
            value = payload.get(field)
            if value is None and field == "scheduled_at":
                timestamps[field] = None
            elif isinstance(value, str):
                timestamps[field] = datetime.fromisoformat(value)
            else:
                return None
        priority = TaskPriority(str(payload.get("priority") or ""))
    except ValueError:
        return None

    created_at = timestamps["created_at"]
    retry_count = payload.get("retry_count")
    max_retries = payload.get("max_retries")
    dependent_tasks = _string_list(payload.get("dependent_tasks"))
    if (
        created_at is None
        or type(retry_count) is not int
        or type(max_retries) is not int
        or payload.get("depends_on") != []
        or dependent_tasks != [f"{workflow_id}_market_env_daily_facts"]
    ):
        return None

    return DataUpdateTask(
        task_id=f"{workflow_id}_data_collection",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=priority,
        status=TaskStatus.COMPLETED,
        created_at=created_at,
        started_at=timestamps["started_at"],
        completed_at=timestamps["completed_at"],
        scheduled_at=timestamps["scheduled_at"],
        metadata=dict(metadata),
        retry_count=retry_count,
        max_retries=max_retries,
        dependent_tasks=dependent_tasks,
    )


def _daily_collection_inputs_still_ready(day: str) -> bool:
    from zservices.data.stock_behavior_runtime import ensure_stock_behavior_ready
    from zservices.preflight.raw_snapshot_coverage_audit_service import has_required_snapshot_coverage_for_day

    try:
        return (
            has_required_snapshot_coverage_for_day(trade_date=day)
            and ensure_stock_behavior_ready(required_end_date=day, allow_refresh=False).get("success") is True
        )
    except (OSError, UnicodeError, ValueError):
        return False


def _recover_missed_daily_workflow(
    *,
    scheduler: DataUpdateScheduler,
    history_dir: Path,
    now: datetime | None = None,
    retry_downstream: DataUpdateTask | None = None,
) -> str | None:
    """Create one deterministic same-day workflow when startup missed 17:30.

    APScheduler's misfire grace period intentionally stays short for ordinary
    cron jitter.  A container restart can nevertheless happen hours later;
    in that case the daily workflow must not silently disappear.  This helper
    only acts after the normal 17:30 slot on weekdays. After a completed
    export, recovery is limited to the corresponding snapshot publication.
    The deterministic recovery id makes repeated restarts idempotent.
    """
    schedule = getattr(getattr(scheduler, "config", None), "schedule_config", {})
    if not isinstance(schedule, dict) or not str(schedule.get("daily_workflow") or "").strip():
        return None
    current = now or datetime.now(tz=ZoneInfo("Asia/Shanghai"))
    if current.tzinfo is None:
        current = current.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    if current.weekday() >= 5 or (current.hour, current.minute) < (17, 30):
        return None
    day = current.date().isoformat()
    prefix = f"daily_workflow_{current:%Y%m%d}"
    recovery_id = f"{prefix}_startup_recovery"
    completed_export = False
    matched_exports: set[str] = set()
    recovery_already_created = False
    completed_collections: dict[str, DataUpdateTask] = {}
    has_other_daily_history = False
    downstream_history: dict[str, dict[str, dict[str, object]]] = {prefix: {}, recovery_id: {}}
    if history_dir.is_dir():
        for path in history_dir.glob("*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            metadata = payload.get("metadata")
            metadata_dict = metadata if isinstance(metadata, dict) else {}
            workflow_id = str(metadata_dict.get("workflow_id") or "").strip()
            if workflow_id == recovery_id:
                recovery_already_created = True
            if not workflow_id.startswith(prefix):
                continue
            task_id = str(payload.get("task_id") or "")
            if workflow_id in downstream_history and path.stem == task_id:
                if task_id == f"{workflow_id}_data_collection":
                    collection = _read_completed_daily_collection(payload=payload, workflow_id=workflow_id, day=day)
                    if collection is not None:
                        completed_collections[workflow_id] = collection
                else:
                    downstream_history[workflow_id][task_id] = payload
            else:
                has_other_daily_history = True
            if (
                path.stem == task_id == f"{workflow_id}_trader_plan_export"
                and payload.get("task_type") == "trader_plan_export"
                and payload.get("status") == "completed"
                and metadata_dict.get("as_of_date") == day
            ):
                completed_export = True
                if workflow_id in downstream_history:
                    matched_exports.add(workflow_id)
    if completed_export:
        if retry_downstream is not None:
            return None
        collection = next(
            (completed_collections[key] for key in (prefix, recovery_id)
             if key in matched_exports and key in completed_collections),
            None,
        )
        if collection is not None:
            sync = collection.metadata.get("trad_data_snapshot_sync")
            finished = (
                isinstance(sync, dict)
                and sync.get("status") in ("ready", "ready_after_refresh", "ready_after_wait")
                and sync.get("required_end_date") == day
            )
            if finished:
                from zservices.data.trad_data_snapshot_runtime import (
                    SNAPSHOT_UNIFIED_ROOT,
                    build_snapshot_status,
                    published_snapshot_covers,
                )

                finished = published_snapshot_covers(
                    snapshot_root=SNAPSHOT_UNIFIED_ROOT,
                    status=build_snapshot_status(
                        required_end_date=day, refresh_reason="daily_workflow_startup_recovery",
                    ),
                )
            if (
                not finished
                and collection.task_id not in scheduler.completed_tasks
                and _daily_collection_inputs_still_ready(day)
            ):
                with scheduler.lock:
                    dispatch = collection.task_id not in scheduler.completed_tasks
                    if dispatch:
                        scheduler.completed_tasks[collection.task_id] = collection
                if dispatch:
                    scheduler._schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update(
                        task=collection, today=day,
                    )
        return None
    if recovery_already_created and _has_active_workflow_tasks(
        scheduler=scheduler,
        workflow_id=recovery_id,
    ):
        logger.info(
            "scheduler startup recovery already active; keep existing workflow: workflow_id=%s",
            recovery_id,
        )
        return None
    resume_id = recovery_id if recovery_already_created else prefix
    if retry_downstream is not None and retry_downstream.metadata.get("workflow_id") != resume_id:
        return None
    collection = completed_collections.get(resume_id)
    if collection is not None and not has_other_daily_history and _daily_collection_inputs_still_ready(day):
        try:
            history = downstream_history[resume_id]
            if retry_downstream is not None:
                if history.get(retry_downstream.task_id, {}).get("status") != TaskStatus.PENDING.value:
                    return None
                history = {
                    task_id: record for task_id, record in history.items() if task_id != retry_downstream.task_id
                }
            return scheduler._get_workflow_factory().create_daily_workflow(
                as_of_date=day, workflow_id=resume_id, force=True,
                completed_collection=collection, downstream_history=history, retry_downstream=retry_downstream,
            )
        except DailyWorkflowResumeHistoryInvalid as exc:
            logger.warning("daily workflow resume history invalid: %s", exc)
    if retry_downstream is not None:
        return None  # The ordinary startup recovery can rebuild from scratch.
    created = scheduler.create_daily_workflow(
        as_of_date=day,
        workflow_id=recovery_id,
        force=True,
    )
    logger.warning(
        "scheduler startup recovery created or resumed daily workflow: workflow_id=%s",
        created,
    )
    return str(created)


def main(argv: Sequence[str] | None = None) -> int:
    _parse_cli_args(argv)
    if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() == "research_iofast":
        logger.error("scheduler_formal_entrypoint_unavailable_on_research_iofast")
        return 2
    loaded_source_fingerprint, _ = _scheduler_source_fingerprint()
    _validate_scheduler_import_contract()
    from bootstrap_app_services import build_data_update_scheduler

    config = DataUpdateSchedulerConfig()
    recovered = _recover_interrupted_task_histories(
        history_dir=Path(resolve_history_dir(history_dir=config.history_dir)),
        recovered_at_utc=_iso_utc_now(),
    )
    if recovered:
        logger.warning("scheduler restart recovered interrupted task histories: count=%d", recovered)
    try:
        orphan_recovery = reconcile_orphan_training_run_manifests(
            training_runs_roots=_RL_TRAINING_MANIFEST_ROOTS
        )
        raw_recovered_count = orphan_recovery.get("recovered_count", 0)
        recovered_count = (
            int(raw_recovered_count)
            if isinstance(raw_recovered_count, (int, float, str))
            else 0
        )
        if recovered_count > 0:
            logger.warning(
                "scheduler startup recovered orphaned RL manifests: count=%d",
                recovered_count,
            )
    except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS as exc:
        logger.error("scheduler startup RL manifest recovery failed: %s", exc, exc_info=True)
    scheduler = cast(
        DataUpdateScheduler,
        build_data_update_scheduler(config=config),
    )
    scheduler.initialize()
    try:
        recovered_retries = _recover_scheduled_task_retries(
            scheduler=scheduler,
            history_dir=Path(resolve_history_dir(history_dir=config.history_dir)),
        )
        if recovered_retries:
            logger.warning("scheduler restart restored scheduled retries: count=%d", recovered_retries)
    except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS as exc:
        logger.error("scheduler scheduled retry recovery failed: %s", exc, exc_info=True)
    try:
        _recover_missed_trading_calendar_update(
            scheduler=scheduler,
            history_dir=Path(resolve_history_dir(history_dir=config.history_dir)),
        )
    except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS as exc:
        logger.error("scheduler startup trading-calendar recovery failed: %s", exc, exc_info=True)
    try:
        _recover_missed_daily_workflow(
            scheduler=scheduler,
            history_dir=Path(resolve_history_dir(history_dir=config.history_dir)),
        )
    except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS as exc:
        logger.error("scheduler startup daily workflow recovery failed: %s", exc, exc_info=True)

    # DataUpdateScheduler 会自行启动 APScheduler + 队列监控线程；
    # 这里保持主线程阻塞，避免容器进程退出。
    try:
        started = _iso_utc_now()
        last_purge_day: str | None = None
        last_orphan_reconciliation_monotonic = time.monotonic()
        while True:
            # 心跳用于 UI "后台服务状态"页面；不代表任务执行成功，仅代表进程存活。
            try:
                _write_scheduler_heartbeat(
                    started_at_utc=str(getattr(scheduler, "scheduler_started_at_utc", started) or started),
                    boot_id=str(getattr(scheduler, "scheduler_boot_id", "") or ""),
                    loaded_source_fingerprint=loaded_source_fingerprint,
                )
            except SCHEDULER_HEARTBEAT_EXCEPTIONS:
                # 只影响可观测性，不影响调度器主语义
                pass
            last_orphan_reconciliation_monotonic = _reconcile_orphan_training_manifests_if_due(
                last_run_monotonic=last_orphan_reconciliation_monotonic,
                now_monotonic=time.monotonic(),
            )
            # Plan B: emit probe alerts + purge old alert SSOT (best-effort; must not block).
            try:
                  day = _iso_utc_now()[:10]
                  _emit_service_probe_alerts(day=day)
                  if day != last_purge_day:
                      purge_alerts_older_than(retention_days=90)
                      _purge_workspace_artifacts(
                          retention_days=int(
                              os.getenv("ZSERVICES_ARTIFACT_RETENTION_DAYS", "7")
                          )
                      )
                      last_purge_day = day
            except SCHEDULER_WORKSPACE_PURGE_EXCEPTIONS:
                  pass

            time.sleep(20)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
