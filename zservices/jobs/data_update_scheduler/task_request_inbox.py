"""
文件路径：zservices/jobs/data_update_scheduler/task_request_inbox.py
文件名：task_request_inbox.py
主要功能/职责：
- 提供跨进程“任务请求 SSOT inbox/outbox”机制：Web/UI 写入请求事实（inbox），scheduler 原子取得 processing claim 后创建 DataUpdateTask 并写回执事实（receipts）。
- 设计目标：保持单调度器（scheduler 容器）为唯一执行者，避免 UI 内嵌启动调度器或直接落盘生成计划/下载数据导致的 SSOT 污染。

重要约束：
- 本模块只做“请求解析/验证/claim 恢复/幂等/回执落盘”，不得发明新的业务规则。
- 所有执行逻辑仍复用 DataUpdateScheduler 的 canonical handlers（DataUpdateTaskType）。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from zinfra.utils.atomic_file_writer import AtomicFileWriter

from .task_defs import DataUpdateTaskType, TaskPriority


@dataclass(frozen=True)
class TaskRequestPaths:
    """Task request SSOT directories (shared volume between app/scheduler containers)."""

    base_dir: Path

    @staticmethod
    def default() -> TaskRequestPaths:
        return TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")

    @property
    def inbox_dir(self) -> Path:
        return self.base_dir / "inbox"

    @property
    def processing_dir(self) -> Path:
        return self.base_dir / "processing"

    @property
    def receipts_dir(self) -> Path:
        return self.base_dir / "receipts"

    @property
    def processed_dir(self) -> Path:
        return self.base_dir / "processed"

    @property
    def failed_dir(self) -> Path:
        return self.base_dir / "failed"


@dataclass(frozen=True)
class SchedulerRuntimeIdentity:
    """Fixed in-memory identity for filtering active scheduler task snapshots."""

    boot_id: str
    started_at_utc: datetime | None


_ALLOWED_REQUEST_TYPES: set[str] = {
    "data_download",
    "daily_workflow",
    "weekly_lgbm_training_workflow",
    "research_only_lgbm_oos",
    "research_only_policy_raw_oos",
    "trader_plan_export",
    "trading_plan_fair25d_baseline_refresh",
    "trade_gate_offline_compare",
    "position_sizing_mode_offline_compare",
    "max_position_size_offline_compare",
    "exit_policy_offline_compare",
    "phase0_offline_compare",
    "trading_policy_tuning_batch",
    "weekly_governance_review",
    "trading_account_reset",
    "trading_account_cash_event",
}

_REQUEST_DATA_DOWNLOAD_MODES: set[str] = {
    "daily",
    "initial_download",
    "weekly_redownload",
    "quarterly_repair",
    "required_snapshot_repair",
}
_SCHEDULER_DATA_DOWNLOAD_MODES: set[str] = {
    *_REQUEST_DATA_DOWNLOAD_MODES,
    "sector_snapshot",
    "global_snapshot",
}
_RESET_CONFIRM_TEXT = "确认重置"
_RESET_PASSWORD_ENV = "TRADING_ACCOUNT_RESET_PASSWORD"
# One maturity group has historically been allowed one 7200-second worker
# deadline.  A multi-group prequential request runs those groups serially, so
# its total deadline must scale with the frozen lookahead scope.
_RESEARCH_OOS_PER_LOOKAHEAD_TIMEOUT_SECONDS = 7200
_RESEARCH_OOS_PER_LOOKAHEAD_ESTIMATED_MINUTES = 120
TASK_REQUEST_INBOX_PROCESS_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(k): v for k, v in value.items()}


def _int_or_default(value: object, default: int) -> int:
    if value is None or value == "":
        return int(default)
    if isinstance(value, (str, int, float)):
        return int(value)
    raise TypeError(f"invalid_int_value:{type(value).__name__}")


def _float_or_default(value: object, default: float) -> float:
    if value is None or value == "":
        return float(default)
    if isinstance(value, (str, int, float)):
        return float(value)
    raise TypeError(f"invalid_float_value:{type(value).__name__}")


def _int_or_none(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, (str, int, float)):
        return int(value)
    return None


def _resolve_research_oos_budget(
    *,
    label_lookahead_by_trader: Mapping[str, object],
    requested_estimated_minutes: object = None,
    requested_timeout_seconds: object = None,
) -> tuple[int, int, int]:
    """Return an explicit total budget for serial maturity-group evaluation.

    The producer executes one shared OOS run serially by distinct label
    lookahead.  Reusing the existing per-worker deadline as a per-group floor
    prevents a multi-group request from silently inheriting a single-group
    timeout.  Caller-provided budgets may be larger, but never smaller.
    """

    lookaheads = {
        _int_or_default(value, 0)
        for value in label_lookahead_by_trader.values()
        if _int_or_default(value, 0) > 0
    }
    group_count = len(lookaheads)
    if group_count <= 0:
        raise RuntimeError("research_only_lgbm_oos_requires_positive_lookahead_scope")
    minimum_timeout_seconds = _RESEARCH_OOS_PER_LOOKAHEAD_TIMEOUT_SECONDS * group_count
    minimum_estimated_minutes = _RESEARCH_OOS_PER_LOOKAHEAD_ESTIMATED_MINUTES * group_count
    estimated_minutes = _int_or_default(requested_estimated_minutes, minimum_estimated_minutes)
    timeout_seconds = _int_or_default(requested_timeout_seconds, minimum_timeout_seconds)
    if estimated_minutes < minimum_estimated_minutes:
        raise RuntimeError("research_only_lgbm_oos_estimated_budget_insufficient")
    if timeout_seconds < minimum_timeout_seconds or timeout_seconds < estimated_minutes * 60:
        raise RuntimeError("research_only_lgbm_oos_timeout_budget_insufficient")
    return group_count, estimated_minutes, timeout_seconds


class _TaskRequestScheduler(Protocol):
    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] | None = None,
        metadata: dict[str, object] | None = None,
        **kwargs: object,
    ) -> str: ...

    def _create_daily_workflow(
        self,
        *,
        as_of_date: str | None = None,
        workflow_id: str | None = None,
        force: bool = False,
    ) -> str: ...

    def _create_weekly_lgbm_training_workflow(
        self,
        *,
        workflow_id: str | None = None,
        lgbm_training_metadata: Mapping[str, object] | None = None,
    ) -> str: ...


def _create_daily_workflow(
    scheduler: _TaskRequestScheduler,
    *,
    as_of_date: str | None,
    workflow_id: str,
    force: bool = False,
) -> str:
    create_workflow = getattr(scheduler, "create_daily_workflow", None)
    if callable(create_workflow):
        if force:
            return str(
                create_workflow(
                    as_of_date=as_of_date,
                    workflow_id=workflow_id,
                    force=True,
                )
            )
        return str(create_workflow(as_of_date=as_of_date, workflow_id=workflow_id))
    if force:
        return str(
            scheduler._create_daily_workflow(
                as_of_date=as_of_date,
                workflow_id=workflow_id,
                force=True,
            )
        )  # noqa: SLF001 - compatibility with existing scheduler fakes
    return str(
        scheduler._create_daily_workflow(as_of_date=as_of_date, workflow_id=workflow_id)
    )  # noqa: SLF001 - compatibility with existing scheduler fakes


def _create_weekly_lgbm_training_workflow(
    scheduler: _TaskRequestScheduler,
    *,
    workflow_id: str,
    lgbm_training_metadata: Mapping[str, object] | None = None,
) -> str:
    """Create the existing formal weekly selector workflow in the scheduler process."""

    create_workflow = getattr(scheduler, "create_weekly_lgbm_training_workflow", None)
    if callable(create_workflow):
        if lgbm_training_metadata:
            return str(
                create_workflow(
                    workflow_id=workflow_id,
                    lgbm_training_metadata=dict(lgbm_training_metadata),
                )
            )
        return str(create_workflow(workflow_id=workflow_id))
    if not lgbm_training_metadata:
        return str(
            scheduler._create_weekly_lgbm_training_workflow(workflow_id=workflow_id)  # noqa: SLF001 - compatibility with existing scheduler fakes
        )
    return str(
        scheduler._create_weekly_lgbm_training_workflow(  # noqa: SLF001 - compatibility with existing scheduler fakes
            workflow_id=workflow_id,
            lgbm_training_metadata=dict(lgbm_training_metadata),
        )
    )


def _read_env_file_value(key: str, *, env_path: Path = Path(".env")) -> str:
    try:
        if not env_path.exists():
            return ""
        prefix = f"{key}="
        for line in env_path.read_text(encoding="utf-8").splitlines():
            raw = line.strip()
            if not raw or raw.startswith("#") or not raw.startswith(prefix):
                continue
            return raw[len(prefix) :].strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def _read_trading_account_reset_password() -> str:
    return str(os.environ.get(_RESET_PASSWORD_ENV) or "").strip() or _read_env_file_value(_RESET_PASSWORD_ENV)


def _build_trading_account_reset_auth_proof(
    *,
    request_id: str,
    reset_at: str,
    initial_capital: float,
    confirm_text: str,
    secret: str,
) -> str:
    payload = {
        "confirm_text": str(confirm_text),
        "initial_capital": float(initial_capital),
        "request_id": str(request_id),
        "reset_at": str(reset_at),
    }
    raw = _json_dumps_stable(payload).encode("utf-8")
    return hmac.new(str(secret).encode("utf-8"), raw, hashlib.sha256).hexdigest()


def submit_task_request(
    *,
    request_type: str,
    payload: Mapping[str, object] | None = None,
    source: str = "unknown",
    request_id: str | None = None,
    requested_at: str | None = None,
    not_before: str | None = None,
    paths: TaskRequestPaths | None = None,
) -> JsonDict:
    """Write a task request fact into the inbox directory.

    This is a cross-process interface between the UI/app container and the scheduler
    container. It must stay facts-only and contract-first.
    """

    p = paths or TaskRequestPaths.default()
    _ensure_dirs(p)

    rid = str(request_id or "").strip() or uuid.uuid4().hex
    rtype = str(request_type or "").strip()
    src = str(source or "").strip() or "unknown"

    body = _dict_or_empty(payload)
    req: JsonDict = {
        "request_id": rid,
        "request_type": rtype,
        "source": src,
        "requested_at": str(requested_at or "").strip() or _utc_now_iso(),
        "payload": dict(body),
    }
    if str(not_before or "").strip():
        req["not_before"] = str(not_before).strip()
    req["payload_hash"] = _compute_payload_hash({"request_type": rtype, "payload": dict(body)})

    out = p.inbox_dir / f"{rid}.json"
    if out.exists() or (p.processing_dir / out.name).exists():
        raise FileExistsError(f"request already exists: {out}")

    AtomicFileWriter.write_text(
        out,
        json.dumps(req, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        backup=False,
    )
    return req


def try_read_task_request_receipt(
    *,
    request_id: str,
    paths: TaskRequestPaths | None = None,
) -> JsonDict | None:
    p = paths or TaskRequestPaths.default()
    rid = str(request_id or "").strip()
    if not rid:
        return None
    return _safe_read_json_dict(_receipt_path(p, rid))


def _collect_path_references(value: object) -> list[str]:
    """Collect recorded local artifact paths without interpreting their business meaning."""

    refs: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key).lower()
            if key_text.endswith(("path", "paths", "root", "roots")):
                refs.extend(_collect_path_references(item))
    elif isinstance(value, list):
        for item in value:
            refs.extend(_collect_path_references(item))
    elif isinstance(value, str):
        text = value.strip()
        if text:
            refs.append(text.replace("\\", "/"))
    return sorted(set(refs))


def _resolve_task_history_dir() -> Path:
    from .defaults import resolve_history_dir

    return Path(resolve_history_dir())


def _read_research_runner_task_state(task_id: str) -> JsonDict | None:
    """Read terminal research task state from its runner-owned job record."""
    try:
        from .research_iofast_runner import ResearchJobStore

        job = ResearchJobStore().get_job(job_id=str(task_id))
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return None
    if not isinstance(job, Mapping):
        return None
    task = job.get("task")
    task_payload = dict(task) if isinstance(task, Mapping) else {}
    task_status = str(task_payload.get("status") or "").strip().lower()
    job_status = str(job.get("status") or "").strip().lower()
    if task_status not in {"pending", "running", "completed", "failed", "cancelled"}:
        task_status = {
            "ready": "pending",
            "retry_wait": "pending",
            "leased": "running",
            "succeeded": "completed",
            "superseded": "cancelled",
        }.get(job_status, job_status)
    return {
        "status": task_status or "unknown",
        "error_message": str(task_payload.get("error_message") or ""),
        "artifact_paths": _collect_path_references(task_payload.get("metadata")),
    }


def get_task_request_execution_status(
    *,
    request_id: str,
    paths: TaskRequestPaths | None = None,
) -> JsonDict | None:
    """Return the read-only request, receipt, task-state, and artifact reference view."""

    p = paths or TaskRequestPaths.default()
    rid = str(request_id or "").strip()
    if not rid:
        return None

    request_locations = (
        ("inbox", p.inbox_dir / f"{rid}.json"),
        ("processing", p.processing_dir / f"{rid}.json"),
        ("failed", _failed_marker_path(p, rid)),
        ("processed", _processed_marker_path(p, rid)),
    )
    request_payload: JsonDict | None = None
    location = "missing"
    for candidate_location, candidate_path in request_locations:
        payload = _safe_read_json_dict(candidate_path)
        if payload is not None:
            request_payload = payload
            location = candidate_location
            break

    receipt = try_read_task_request_receipt(request_id=rid, paths=p)
    if request_payload is None and receipt is None:
        return None

    created_task_ids_raw = receipt.get("created_task_ids") if receipt else []
    created_task_ids = [str(item).strip() for item in created_task_ids_raw if str(item).strip()] if isinstance(created_task_ids_raw, list) else []
    runner_jobs: list[JsonDict] = []
    try:
        from .research_iofast_runner import ResearchJobStore

        runner_jobs = ResearchJobStore().list_jobs_for_request(request_id=rid)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        runner_jobs = []
    runner_job_ids = [
        str(job.get("job_id") or "").strip()
        for job in runner_jobs
        if str(job.get("job_id") or "").strip()
    ]
    for task_id in runner_job_ids:
        if task_id not in created_task_ids:
            created_task_ids.append(task_id)
    task_rows: JsonRows = []
    artifact_paths = _collect_path_references(request_payload or {}) + _collect_path_references(receipt or {})
    history_dir = _resolve_task_history_dir()
    for task_id in created_task_ids:
        runner_state = _read_research_runner_task_state(task_id)
        if runner_state is not None:
            artifact_paths.extend(_collect_path_references(runner_state.get("artifact_paths")))
            history_payload = _safe_read_json_dict(history_dir / f"{task_id}.json")
            if history_payload is not None:
                artifact_paths.extend(_collect_path_references(history_payload.get("metadata")))
            task_rows.append(
                {
                    "task_id": task_id,
                    "status": str(runner_state.get("status") or "unknown"),
                    "error_message": str(runner_state.get("error_message") or ""),
                }
            )
            continue
        task_payload = _safe_read_json_dict(history_dir / f"{task_id}.json")
        if task_payload is None:
            task_rows.append({"task_id": task_id, "status": "not_found"})
            continue
        task_row: JsonDict = {
            "task_id": task_id,
            "status": str(task_payload.get("status") or "unknown"),
            "error_message": str(task_payload.get("error_message") or ""),
        }
        metadata = _dict_or_empty(task_payload.get("metadata"))
        quarterly_repair = _dict_or_empty(metadata.get("quarterly_repair"))
        if task_row["status"] == "failed" and quarterly_repair.get("retryable") is False:
            task_row["retryable"] = False
        task_rows.append(task_row)
        artifact_paths.extend(_collect_path_references(task_payload.get("metadata")))

    receipt_status = str((receipt or {}).get("status") or "").strip()
    task_statuses = {str(row.get("status") or "") for row in task_rows}
    terminal = receipt_status in {"rejected", "skipped"} or (
        bool(task_statuses) and task_statuses.issubset({"completed", "failed", "cancelled"})
    )
    return {
        "request_id": rid,
        "request_location": location,
        "request_type": str((request_payload or receipt or {}).get("request_type") or ""),
        "receipt_status": receipt_status or None,
        "created_task_ids": created_task_ids,
        "tasks": task_rows,
        "terminal": terminal,
        "artifact_paths": sorted(set(artifact_paths)),
        "facts_only": True,
    }


def _parse_iso_datetime(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        raw = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _read_scheduler_started_at_utc() -> datetime | None:
    data = _safe_read_json_dict(Path("runtime_data") / "background_services" / "scheduler.json")
    if not isinstance(data, dict):
        return None
    return _parse_iso_datetime(data.get("started_at_utc"))


def _read_scheduler_runtime_identity() -> SchedulerRuntimeIdentity:
    data = _safe_read_json_dict(Path("runtime_data") / "background_services" / "scheduler.json")
    if not isinstance(data, dict):
        return SchedulerRuntimeIdentity(boot_id="", started_at_utc=None)
    return SchedulerRuntimeIdentity(
        boot_id=str(data.get("boot_id") or "").strip(),
        started_at_utc=_parse_iso_datetime(data.get("started_at_utc")),
    )


def _parse_active_snapshot_timestamp(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    normalized = raw.replace("Z", "+00:00")
    has_explicit_tz = normalized.endswith("+00:00") or ("T" in normalized and "+" in normalized[10:]) or ("T" in normalized and "-" in normalized[10:])
    if not has_explicit_tz:
        return None
    return _parse_iso_datetime(raw)


def _normalize_data_type_values(data_types: object) -> set[str] | None:
    if not isinstance(data_types, list) or not data_types:
        return None
    values = {
        str(item).strip()
        for item in data_types
        if isinstance(item, str) and str(item).strip()
    }
    return values or None


def _has_data_type_overlap(
    requested: set[str] | None,
    active: set[str] | None,
) -> bool:
    if requested is None or active is None:
        return True
    return bool(requested & active)


def list_active_data_download_tasks(
    *,
    history_dir: str | None = None,
    limit: int = 50,
    stale_running_seconds: int | None = None,
) -> JsonRows:
    """读取当前 scheduler 的活跃下载快照，任务时限优先于默认时限。"""

    from .defaults import DEFAULT_TASK_TIMEOUT, resolve_history_dir, resolve_task_timeout_seconds

    if history_dir == "":
        return []
    history_path = Path(resolve_history_dir(history_dir=history_dir))
    if not history_path.exists():
        return []

    runtime_identity = _read_scheduler_runtime_identity()
    scheduler_started_at = runtime_identity.started_at_utc
    scheduler_boot_id = runtime_identity.boot_id
    now_utc = datetime.now(timezone.utc)
    default_timeout = stale_running_seconds if stale_running_seconds is not None else DEFAULT_TASK_TIMEOUT
    snapshots: JsonRows = []

    for file in sorted(history_path.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        data = _safe_read_json_dict(file)
        if not isinstance(data, dict):
            continue

        if str(data.get("task_type") or "").strip() != "stock_price":
            continue

        status = str(data.get("status") or "").strip().lower()
        if status not in {"pending", "running"}:
            continue

        metadata = _dict_or_empty(data.get("metadata"))
        timeout_seconds = resolve_task_timeout_seconds(metadata, default_timeout=default_timeout)
        mode = str(metadata.get("download_mode") or "").strip()
        if mode not in _SCHEDULER_DATA_DOWNLOAD_MODES:
            continue
        snapshot_boot_id = str(metadata.get("scheduler_boot_id") or "").strip()

        snapshot_time = (
            _parse_active_snapshot_timestamp(data.get("started_at"))
            or _parse_active_snapshot_timestamp(data.get("created_at"))
        )
        snapshot_seen_at = snapshot_time or datetime.fromtimestamp(
            file.stat().st_mtime, tz=timezone.utc
        )
        if scheduler_boot_id and snapshot_boot_id and snapshot_boot_id != scheduler_boot_id:
            continue
        if (
            scheduler_started_at is not None
            and snapshot_seen_at is not None
            and snapshot_seen_at < scheduler_started_at
        ):
            continue
        if (
            status == "running"
            and timeout_seconds > 0
            and (now_utc - snapshot_seen_at).total_seconds() > float(timeout_seconds)
        ):
            continue

        item = dict(data)
        item["metadata"] = metadata
        item["snapshot_file"] = str(file).replace("\\", "/")
        snapshots.append(item)
        if limit > 0 and len(snapshots) >= int(limit):
            break

    return snapshots


def _list_active_downloads_for_scheduler(
    scheduler: object,
    *,
    limit: int = 50,
) -> JsonRows:
    """Read active downloads from the scheduler's own history root only."""
    config = getattr(scheduler, "config", None)
    history_dir = str(getattr(config, "history_dir", "") or "").strip()
    default_timeout = getattr(config, "task_timeout", None)
    return list_active_data_download_tasks(
        history_dir=history_dir,
        limit=limit,
        stale_running_seconds=default_timeout if isinstance(default_timeout, int) else None,
    )


def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _safe_read_json_dict(path: Path) -> JsonDict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return _dict_or_empty(data) if isinstance(data, Mapping) else None
    except (OSError, json.JSONDecodeError):
        return None


def _json_dumps_stable(payload: Mapping[str, object]) -> str:
    return json.dumps(dict(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _compute_payload_hash(payload: Mapping[str, object]) -> str:
    raw = _json_dumps_stable(payload).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _ensure_dirs(paths: TaskRequestPaths) -> None:
    for d in [
        paths.base_dir,
        paths.inbox_dir,
        paths.processing_dir,
        paths.receipts_dir,
        paths.processed_dir,
        paths.failed_dir,
    ]:
        d.mkdir(parents=True, exist_ok=True)


def _receipt_path(paths: TaskRequestPaths, request_id: str) -> Path:
    return paths.receipts_dir / f"{request_id}.json"


def _processed_marker_path(paths: TaskRequestPaths, request_id: str) -> Path:
    return paths.processed_dir / f"{request_id}.json"


def _failed_marker_path(paths: TaskRequestPaths, request_id: str) -> Path:
    return paths.failed_dir / f"{request_id}.json"


def _write_receipt(paths: TaskRequestPaths, request_id: str, receipt: Mapping[str, object]) -> None:
    _ensure_dirs(paths)
    AtomicFileWriter.write_text(
        _receipt_path(paths, request_id),
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        backup=False,
    )


def _move_file_best_effort(src: Path, dst: Path) -> bool:
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.replace(dst)
        return True
    except OSError:
        return False


def _try_claim_inbox_request(*, paths: TaskRequestPaths, inbox_path: Path) -> Path | None:
    """Atomically move one request into the single-consumer processing area."""

    claim_path = paths.processing_dir / inbox_path.name
    try:
        if claim_path.exists():
            return None
        inbox_path.replace(claim_path)
    except OSError:
        return None
    return claim_path


def _recover_stale_task_request_claims(
    *,
    paths: TaskRequestPaths,
    now_ts: float,
    claim_ttl_seconds: int,
) -> tuple[int, int]:
    """Return stale claims to inbox, unless a receipt proves they were already handled."""

    recovered = 0
    settled = 0
    ttl_seconds = max(int(claim_ttl_seconds), 0)
    for claim_path in sorted(paths.processing_dir.glob("*.json")):
        try:
            age_seconds = now_ts - float(claim_path.stat().st_mtime)
        except OSError:
            continue
        if age_seconds < float(ttl_seconds):
            continue

        raw = _safe_read_json_dict(claim_path)
        request_id = str(raw.get("request_id") or "").strip() if raw else ""
        request_id = request_id or claim_path.stem
        terminal_path = _failed_marker_path(paths, request_id)
        if not terminal_path.exists():
            terminal_path = _processed_marker_path(paths, request_id)
        if _receipt_path(paths, request_id).exists() or terminal_path.exists():
            if _move_file_best_effort(claim_path, terminal_path):
                settled += 1
            continue

        inbox_path = paths.inbox_dir / claim_path.name
        if inbox_path.exists():
            continue
        if _move_file_best_effort(claim_path, inbox_path):
            recovered += 1
    return recovered, settled


def _resolve_latest_stock_selection_snapshot(*, snapshot_dir: Path) -> tuple[str | None, str | None]:
    """Return (as_of_date, snapshot_path) for the latest stock_selection_history snapshot.

    Expected filename pattern: YYYY-MM-DD_stock_selection_by_trader.json
    """

    try:
        if not snapshot_dir.exists():
            return None, None
        candidates = sorted(snapshot_dir.glob("*_stock_selection_by_trader.json"))
        if not candidates:
            return None, None
        latest = candidates[-1]
        name = latest.name
        if len(name) < 10:
            return None, None
        as_of = name[:10]
        return as_of, str(latest).replace("\\", "/")
    except (OSError, ValueError):
        return None, None


def _normalize_request(payload: Mapping[str, object]) -> tuple[JsonDict, list[str]]:
    issues: list[str] = []

    req_type = str(payload.get("request_type") or "").strip()
    if req_type not in _ALLOWED_REQUEST_TYPES:
        issues.append(f"unsupported_request_type:{req_type or '(missing)'}")

    request_id = str(payload.get("request_id") or "").strip() or uuid.uuid4().hex
    source = str(payload.get("source") or "").strip() or "unknown"

    body_raw = payload.get("payload")
    body = _dict_or_empty(body_raw)
    if body_raw is not None and not isinstance(body_raw, Mapping):
        issues.append("payload_not_a_dict")

    normalized: JsonDict = {
        "request_id": request_id,
        "request_type": req_type,
        "source": source,
        "requested_at": str(payload.get("requested_at") or "").strip() or _utc_now_iso(),
        "payload": dict(body),
    }
    not_before = str(payload.get("not_before") or "").strip()
    if not_before:
        if _parse_iso_datetime(not_before) is None:
            issues.append("invalid_not_before")
        else:
            normalized["not_before"] = not_before
    normalized["payload_hash"] = _compute_payload_hash(
        {"request_type": req_type, "payload": dict(body)}
    )

    return normalized, issues


def _margin_retry_identity(request_type: str, payload: Mapping[str, object]) -> tuple[str, int] | None:
    if request_type != "data_download" or str(payload.get("download_mode") or "daily") != "daily":
        return None
    data_types = payload.get("data_types")
    if not isinstance(data_types, list) or "margin" not in {
        str(item).strip().lower() for item in data_types
    }:
        return None
    extra = _dict_or_empty(payload.get("extra_metadata"))
    attempt = _int_or_none(extra.get("margin_retry_attempt"))
    if attempt is None or attempt <= 0:
        return None
    raw_day = str(payload.get("date") or "").strip() or str(extra.get("date") or "").strip()
    for date_format in ("%Y-%m-%d", "%Y%m%d"):
        try:
            day = datetime.strptime(raw_day, date_format).date().isoformat()
            return day, attempt
        except ValueError:
            continue
    return None


def process_task_request_inbox(
    *,
    scheduler: _TaskRequestScheduler,
    paths: TaskRequestPaths | None = None,
    max_per_tick: int = 20,
    dedupe_ttl_seconds: int = 600,
    claim_ttl_seconds: int = 120,
) -> JsonDict:
    """Consume inbox requests and create DataUpdateScheduler tasks.

    Returns a facts-only summary dict for logging/diagnostics.
    """

    from .task_defs import (
        RESEARCH_IOFAST_TASK_METADATA,
        DataUpdateTaskType,
        TaskPriority,
    )

    p = paths or TaskRequestPaths.default()
    _ensure_dirs(p)

    processed = 0
    accepted = 0
    rejected = 0
    skipped = 0
    deferred = 0

    now_ts = time.time()
    recovered_claims, settled_claims = _recover_stale_task_request_claims(
        paths=p,
        now_ts=now_ts,
        claim_ttl_seconds=claim_ttl_seconds,
    )
    inbox = sorted(p.inbox_dir.glob("*.json"))

    recent_hashes: dict[str, float] = {}
    accepted_margin_retries: dict[tuple[str, int], str] = {}
    try:
        for rp in p.receipts_dir.glob("*.json"):
            data = _safe_read_json_dict(rp)
            if not isinstance(data, dict):
                continue
            if str(data.get("status") or "").strip().lower() != "accepted":
                continue
            accepted_payload = _dict_or_empty(data.get("payload"))
            margin_retry = _margin_retry_identity(
                str(data.get("request_type") or ""), accepted_payload
            )
            if margin_retry is not None:
                accepted_margin_retries.setdefault(
                    margin_retry, str(data.get("request_id") or rp.stem)
                )
            h = str(data.get("payload_hash") or "").strip()
            processed_at_ts = data.get("processed_at_ts")
            try:
                t = float(processed_at_ts) if isinstance(processed_at_ts, (str, int, float)) else 0.0
            except (TypeError, ValueError, OverflowError):
                t = 0.0
            if h:
                recent_hashes[h] = max(recent_hashes.get(h, 0.0), t)
    except OSError:
        recent_hashes = {}

    for inbox_path in inbox[: max(0, int(max_per_tick))]:
        req_path = _try_claim_inbox_request(paths=p, inbox_path=inbox_path)
        if req_path is None:
            continue
        processed += 1
        raw = _safe_read_json_dict(req_path)
        if raw is None:
            rejected += 1
            rid = uuid.uuid4().hex
            _write_receipt(
                p,
                rid,
                {
                    "request_id": rid,
                    "status": "rejected",
                    "reasons": ["invalid_json"],
                    "processed_at": _utc_now_iso(),
                    "processed_at_ts": now_ts,
                },
            )
            _move_file_best_effort(req_path, _failed_marker_path(p, rid))
            continue

        norm, issues = _normalize_request(raw)
        rid = str(norm["request_id"])
        rtype = str(norm["request_type"])
        payload_raw = norm.get("payload")
        payload = _dict_or_empty(payload_raw)
        payload_hash = str(norm.get("payload_hash") or "")
        not_before_dt = _parse_iso_datetime(norm.get("not_before"))

        if not_before_dt is not None and not_before_dt > datetime.now(timezone.utc):
            deferred += 1
            _move_file_best_effort(req_path, p.inbox_dir / req_path.name)
            continue

        margin_retry = _margin_retry_identity(rtype, payload)
        accepted_request_id = accepted_margin_retries.get(margin_retry) if margin_retry is not None else None
        if margin_retry is not None and accepted_request_id is not None:
            skipped += 1
            _write_receipt(
                p,
                rid,
                {
                    **norm,
                    "status": "skipped",
                    "reasons": ["duplicate_margin_retry_attempt"],
                    "resolved": {
                        "date": margin_retry[0],
                        "margin_retry_attempt": margin_retry[1],
                        "accepted_request_id": accepted_request_id,
                    },
                    "processed_at": _utc_now_iso(),
                    "processed_at_ts": now_ts,
                },
            )
            _move_file_best_effort(req_path, _processed_marker_path(p, rid))
            continue

        if _receipt_path(p, rid).exists() or _processed_marker_path(p, rid).exists():
            skipped += 1
            _move_file_best_effort(req_path, _processed_marker_path(p, rid))
            continue

        last_seen = float(recent_hashes.get(payload_hash, 0.0) or 0.0)
        if (
            not bool(payload.get("force_rerun"))
            and payload_hash
            and dedupe_ttl_seconds > 0
            and (now_ts - last_seen) < float(dedupe_ttl_seconds)
        ):
            skipped += 1
            _write_receipt(
                p,
                rid,
                {
                    **norm,
                    "status": "skipped",
                    "reasons": ["deduped_recent_payload"],
                    "processed_at": _utc_now_iso(),
                    "processed_at_ts": now_ts,
                },
            )
            _move_file_best_effort(req_path, _processed_marker_path(p, rid))
            continue

        if issues:
            rejected += 1
            _write_receipt(
                p,
                rid,
                {
                    **norm,
                    "status": "rejected",
                    "reasons": issues,
                    "processed_at": _utc_now_iso(),
                    "processed_at_ts": now_ts,
                },
            )
            _move_file_best_effort(req_path, _failed_marker_path(p, rid))
            continue

        created_task_ids: list[str] = []
        resolved: JsonDict = {}

        try:
            if rtype == "data_download":
                if "download_mode" not in payload:
                    mode = "daily"
                else:
                    raw_mode = payload.get("download_mode")
                    if not isinstance(raw_mode, str) or not raw_mode.strip():
                        raise RuntimeError("data_download_mode_must_be_non_empty_string")
                    mode = raw_mode.strip()
                    if mode not in _REQUEST_DATA_DOWNLOAD_MODES:
                        raise RuntimeError(f"unsupported_data_download_mode:{mode}")
                years = payload.get("years")
                target_date = margin_retry[0] if margin_retry else str(payload.get("date") or "").strip()
                data_types = payload.get("data_types")
                extra_metadata = payload.get("extra_metadata")
                if "data_types" in payload and not isinstance(data_types, list):
                    raise RuntimeError("data_download_data_types_must_be_non_empty_list")
                mode_label_map = {
                    "daily": "当日增量（交易日；非交易日将跳过）",
                    "initial_download": "初始/历史下载（后台长任务）",
                    # NOTE: weekly_redownload 的自动 cron 已默认关闭；此模式用于应急回填或被 daily handler 自动触发。
                    "weekly_redownload": "应急回填：最近N个交易日 force 重拉（无 cron）",
                    "quarterly_repair": "单季度财务指标有界修复（仅 FINA_INDICATOR）",
                    "required_snapshot_repair": "按覆盖审计补齐近期必需快照",
                }
                md: JsonDict = {
                    "download_mode": mode,
                    "download_mode_label": mode_label_map.get(mode, "unknown"),
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                }
                if years is not None:
                    md["years"] = years
                if isinstance(data_types, list):
                    md["data_types"] = data_types
                if isinstance(extra_metadata, dict):
                    md.update(dict(extra_metadata))
                if target_date:
                    md["date"] = target_date
                md.update(
                    {
                        "download_mode": mode,
                        "download_mode_label": mode_label_map[mode],
                        "request_id": rid,
                        "request_source": str(norm.get("source") or ""),
                    }
                )

                if "data_types" in md:
                    explicit_data_types = md.get("data_types")
                    if not isinstance(explicit_data_types, list) or not explicit_data_types:
                        raise RuntimeError("data_download_data_types_must_be_non_empty_list")
                    if any(
                        not isinstance(item, str) or not item.strip()
                        for item in explicit_data_types
                    ):
                        raise RuntimeError(
                            "data_download_data_types_must_contain_non_empty_strings"
                        )
                    data_types = [str(item).strip() for item in explicit_data_types]
                    md["data_types"] = data_types

                if mode == "quarterly_repair":
                    period = str(payload.get("period") or "").replace("-", "").strip()
                    if (
                        len(period) != 8
                        or not period.isdigit()
                        or period[4:] not in {"0331", "0630", "0930", "1231"}
                    ):
                        raise RuntimeError("quarterly_repair_requires_period_yyyymmdd")
                    try:
                        datetime.strptime(period, "%Y%m%d")
                    except ValueError as exc:
                        raise RuntimeError("quarterly_repair_requires_period_yyyymmdd") from exc
                    raw_types = data_types if isinstance(data_types, list) else []
                    normalized_types = {
                        str(item).strip().lower()
                        for item in raw_types
                        if isinstance(item, str) and str(item).strip()
                    }
                    if normalized_types and normalized_types != {"fina_indicator"}:
                        raise RuntimeError("quarterly_repair_only_supports_fina_indicator")
                    md["period"] = period
                    md["data_types"] = ["fina_indicator"]

                if mode == "required_snapshot_repair":
                    if set(payload) != {"download_mode", "date", "max_repair_days", "health_request_attempt"}:
                        raise RuntimeError("invalid_required_snapshot_repair_scope")
                    try:
                        day = datetime.strptime(target_date, "%Y-%m-%d").date()
                    except ValueError as exc:
                        raise RuntimeError("invalid_required_snapshot_repair_date") from exc
                    if day.isoformat() != target_date or day > datetime.now().date():
                        raise RuntimeError("invalid_required_snapshot_repair_date")
                    max_days = payload.get("max_repair_days")
                    if isinstance(max_days, bool) or not isinstance(max_days, int) or not 1 <= max_days <= 5:
                        raise RuntimeError("invalid_required_snapshot_repair_max_days")
                    attempt = payload.get("health_request_attempt")
                    if isinstance(attempt, bool) or not isinstance(attempt, int) or not 1 <= attempt <= 3:
                        raise RuntimeError("invalid_required_snapshot_repair_attempt")
                    md["max_repair_days"] = max_days
                    if attempt > 1:
                        compact = target_date.replace("-", "")
                        base_id = f"ai-data-health-required-{compact}-{max_days}d"
                        previous_id = base_id if attempt == 2 else f"{base_id}-retry{attempt - 1}"
                        if rid != f"{base_id}-retry{attempt}":
                            raise RuntimeError("invalid_required_snapshot_retry_identity")
                        previous = get_task_request_execution_status(request_id=previous_id, paths=p)
                        previous_rows = previous.get("tasks") if previous is not None else None
                        if not isinstance(previous_rows, list) or len(previous_rows) != 1:
                            raise RuntimeError("required_snapshot_retry_predecessor_unavailable")
                        previous_task = _dict_or_empty(previous_rows[0])
                        if previous_task.get("status") != "failed":
                            raise RuntimeError("required_snapshot_retry_predecessor_not_failed")
                        previous_task_id = str(previous_task.get("task_id") or "")
                        earlier = _safe_read_json_dict(_resolve_task_history_dir() / f"{previous_task_id}.json")
                        earlier_meta = _dict_or_empty(_dict_or_empty(earlier).get("metadata"))
                        if (
                            earlier_meta.get("request_id") != previous_id
                            or earlier_meta.get("download_mode") != mode
                            or earlier_meta.get("date") != target_date
                            or earlier_meta.get("max_repair_days") != max_days
                        ):
                            raise RuntimeError("required_snapshot_retry_predecessor_mismatch")
                        plan = earlier_meta.get("required_snapshot_repair_plan")
                        if isinstance(plan, list):
                            md["required_snapshot_repair_plan"] = plan

                requested_types = _normalize_data_type_values(md.get("data_types"))
                active_downloads = _list_active_downloads_for_scheduler(scheduler, limit=50)
                conflicting_downloads: JsonRows = []
                for active in active_downloads:
                    active_md = active.get("metadata")
                    if not isinstance(active_md, dict):
                        active_md = {}
                    active_types = _normalize_data_type_values(active_md.get("data_types"))
                    if not _has_data_type_overlap(requested_types, active_types):
                        continue
                    conflicting_downloads.append(
                        {
                            "task_id": str(active.get("task_id") or ""),
                            "status": str(active.get("status") or ""),
                            "download_mode": str(active_md.get("download_mode") or ""),
                            "data_types": sorted(active_types) if active_types is not None else None,
                            "request_id": str(active_md.get("request_id") or ""),
                        }
                    )

                # Allow bounded repair to queue behind other downloads. Dispatch serializes STOCK_PRICE workers.
                if conflicting_downloads and mode != "required_snapshot_repair":
                    # Provider-empty follow-ups are transient recovery requests.  Do not
                    # consume them as permanently skipped merely because the daily batch
                    # currently owns the same data type; defer the same request and let
                    # the next inbox tick retry after the conflict has cleared.
                    retry_attempt = extra_metadata.get("margin_retry_attempt") if isinstance(extra_metadata, dict) else None
                    if isinstance(retry_attempt, int) and retry_attempt > 0:
                        retry_at = datetime.now(timezone.utc) + timedelta(minutes=5)
                        deferred_payload = dict(norm)
                        deferred_payload["not_before"] = retry_at.isoformat().replace("+00:00", "Z")
                        AtomicFileWriter.write_text(
                            req_path,
                            json.dumps(deferred_payload, ensure_ascii=False, indent=2),
                            encoding="utf-8",
                            backup=False,
                        )
                        deferred += 1
                        _move_file_best_effort(req_path, p.inbox_dir / req_path.name)
                        continue
                    skipped += 1
                    _write_receipt(
                        p,
                        rid,
                        {
                            **norm,
                            "status": "skipped",
                            "reasons": ["active_data_download_conflict"],
                            "resolved": {
                                "requested_download_mode": mode,
                                "requested_data_types": sorted(requested_types) if requested_types is not None else None,
                                "active_conflicts": conflicting_downloads,
                            },
                            "processed_at": _utc_now_iso(),
                            "processed_at_ts": now_ts,
                        },
                    )
                    _move_file_best_effort(req_path, _processed_marker_path(p, rid))
                    continue

                created_task_id = str(
                    scheduler.create_task(
                        DataUpdateTaskType.STOCK_PRICE,
                        priority=TaskPriority.NORMAL if mode == "required_snapshot_repair" else TaskPriority.HIGH,
                        metadata=md,
                    )
                )
                created_task_ids.append(created_task_id)
                resolved.update(
                    {
                        "download_mode": mode,
                        "requested_data_types": (
                            sorted(requested_types) if requested_types is not None else None
                        ),
                        "task_type": DataUpdateTaskType.STOCK_PRICE.value,
                        "task_id": created_task_id,
                    }
                )
                if target_date:
                    resolved["date"] = target_date
                if years is not None:
                    resolved["years"] = years
                if mode == "quarterly_repair":
                    resolved["period"] = str(md.get("period") or "")

            elif rtype == "daily_workflow":
                as_of_date = str(payload.get("as_of_date") or payload.get("date") or "").strip()
                if not as_of_date:
                    as_of_date = datetime.now().date().isoformat()
                try:
                    parsed_day = datetime.strptime(as_of_date, "%Y-%m-%d").date()
                except ValueError as exc:
                    raise RuntimeError(f"invalid_as_of_date:{as_of_date}") from exc

                workflow_id = str(payload.get("workflow_id") or "").strip()
                if not workflow_id:
                    workflow_id = (
                        f"daily_workflow_{parsed_day.strftime('%Y%m%d')}_"
                        f"manual_{rid[:8]}"
                    )
                force_workflow = payload.get("force") is True

                active_downloads = _list_active_downloads_for_scheduler(scheduler, limit=50)
                daily_conflicting_downloads: JsonRows = []
                for active in active_downloads:
                    active_md = active.get("metadata")
                    if not isinstance(active_md, dict):
                        active_md = {}
                    daily_conflicting_downloads.append(
                        {
                            "task_id": str(active.get("task_id") or ""),
                            "status": str(active.get("status") or ""),
                            "download_mode": str(active_md.get("download_mode") or ""),
                            "request_id": str(active_md.get("request_id") or ""),
                        }
                    )

                if daily_conflicting_downloads:
                    skipped += 1
                    _write_receipt(
                        p,
                        rid,
                        {
                            **norm,
                            "status": "skipped",
                            "reasons": ["active_data_download_conflict"],
                            "resolved": {
                                "as_of_date": as_of_date,
                                "active_conflicts": daily_conflicting_downloads,
                            },
                            "processed_at": _utc_now_iso(),
                            "processed_at_ts": now_ts,
                        },
                    )
                    _move_file_best_effort(req_path, _processed_marker_path(p, rid))
                    continue

                created_workflow_id = _create_daily_workflow(
                    scheduler,
                    as_of_date=as_of_date,
                    workflow_id=workflow_id,
                    force=force_workflow,
                )
                created_task_ids.append(str(created_workflow_id or workflow_id))
                resolved["as_of_date"] = as_of_date
                resolved["workflow_id"] = str(created_workflow_id or workflow_id)
                resolved["force"] = force_workflow

            elif rtype == "weekly_lgbm_training_workflow":
                workflow_id = str(payload.get("workflow_id") or "").strip()
                if not workflow_id:
                    workflow_id = f"weekly_lgbm_training_manual_{rid[:8]}"
                raw_training_metadata = _dict_or_empty(payload.get("lgbm_training_metadata"))
                evidence_path = str(raw_training_metadata.get("prequential_oos_evidence_path") or "").strip()
                lgbm_training_metadata = {}
                if evidence_path:
                    lgbm_training_metadata["prequential_oos_evidence_path"] = evidence_path
                    for key in (
                        "prequential_oos_evidence_request_id",
                        "prequential_oos_evidence_research_run_id",
                    ):
                        binding_value = str(raw_training_metadata.get(key) or "").strip()
                        if binding_value:
                            lgbm_training_metadata[key] = binding_value
                created_workflow_id = _create_weekly_lgbm_training_workflow(
                    scheduler,
                    workflow_id=workflow_id,
                    lgbm_training_metadata=lgbm_training_metadata,
                )
                created_task_ids.append(str(created_workflow_id or workflow_id))
                resolved["workflow_id"] = str(created_workflow_id or workflow_id)
                resolved["training_chain_source"] = "stock_selection_lgbm_weekly_workflow"

            elif rtype == "research_only_lgbm_oos":
                as_of_date = str(payload.get("as_of_date") or "").strip()
                try:
                    parsed_as_of = datetime.strptime(as_of_date, "%Y-%m-%d")
                except ValueError as exc:
                    raise RuntimeError("research_only_lgbm_oos_requires_as_of_date") from exc
                if parsed_as_of.date().isoformat() != as_of_date:
                    raise RuntimeError("research_only_lgbm_oos_invalid_as_of_date")
                raw_traders = payload.get("trader_types")
                trader_types = (
                    [str(item).strip().lower() for item in raw_traders if str(item).strip()]
                    if isinstance(raw_traders, list)
                    else []
                )
                if sorted(set(trader_types)) != ["explorer", "opportunistic", "stable", "trend"]:
                    raise RuntimeError("research_only_lgbm_oos_requires_complete_trader_scope")
                research_run_id = str(payload.get("research_run_id") or "").strip()
                if not research_run_id:
                    raise RuntimeError("research_only_lgbm_oos_requires_research_run_id")
                candidate_recipe = payload.get("candidate_recipe")
                incumbent_recipe = payload.get("incumbent_recipe")
                lookahead_by_trader = payload.get("label_lookahead_by_trader")
                if not isinstance(candidate_recipe, dict) or not isinstance(incumbent_recipe, dict):
                    raise RuntimeError("research_only_lgbm_oos_requires_frozen_recipes")
                if not isinstance(lookahead_by_trader, dict) or any(
                    int(lookahead_by_trader.get(trader) or 0) <= 0 for trader in trader_types
                ):
                    raise RuntimeError("research_only_lgbm_oos_requires_frozen_label_lookahead")
                lookahead_group_count, estimated_duration_minutes, task_timeout_seconds = (
                    _resolve_research_oos_budget(
                        label_lookahead_by_trader=lookahead_by_trader,
                        requested_estimated_minutes=payload.get("estimated_duration_minutes"),
                        requested_timeout_seconds=payload.get("task_timeout_seconds"),
                    )
                )
                comparison_mode = str(payload.get("comparison_mode") or "recipe_delta_paired_v1").strip()
                if comparison_mode not in {"recipe_delta_paired_v1", "weekly_refresh_vs_prior_week_hold_v1"}:
                    raise RuntimeError("research_only_lgbm_oos_invalid_comparison_mode")
                market_env_source_scope = str(payload.get("market_env_source_scope") or "formal_registry").strip()
                if market_env_source_scope not in {"formal_registry", "research_only_shadow"}:
                    raise RuntimeError("research_only_lgbm_oos_invalid_market_env_source_scope")
                raw_shadow_binding = payload.get("market_env_shadow_binding")
                market_env_shadow_binding = dict(raw_shadow_binding) if isinstance(raw_shadow_binding, dict) else {}
                if market_env_source_scope == "research_only_shadow":
                    manifest_path = str(market_env_shadow_binding.get("manifest_path") or "").strip()
                    evidence_id = f"{research_run_id}__prequential_oos"
                    expected_root = (
                        Path("runtime_data")
                        / "stock_selector_prequential_oos"
                        / evidence_id
                        / "market_env_shadow"
                    ).resolve()
                    resolved_manifest = Path(manifest_path).resolve()
                    digest_values = [
                        str(market_env_shadow_binding.get(key) or "").strip().lower()
                        for key in ("manifest_sha256", "model_sha256", "index_sha256")
                    ]
                    try:
                        valid_digests = all(
                            len(value) == 64 and int(value, 16) >= 0
                            for value in digest_values
                        )
                    except ValueError:
                        valid_digests = False
                    if (
                        not manifest_path
                        or not resolved_manifest.is_relative_to(expected_root)
                        or not valid_digests
                    ):
                        raise RuntimeError("research_only_lgbm_oos_invalid_market_env_shadow_binding")
                elif market_env_shadow_binding:
                    raise RuntimeError("formal_oos_shadow_binding_forbidden")
                task_id = str(
                    scheduler.create_task(
                        DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
                        priority=TaskPriority.NORMAL,
                        max_retries=0,
                        metadata={
                            **RESEARCH_IOFAST_TASK_METADATA,
                            "request_id": rid,
                            "research_run_id": research_run_id,
                            "research_only_oos": True,
                            "training_release_lane": "research_only",
                            "registry_write_enabled": False,
                            "no_promotion": True,
                            "as_of_date": as_of_date,
                            "frozen_as_of_date": as_of_date,
                            "trader_types": list(trader_types),
                            "candidate_recipe": dict(candidate_recipe),
                            "incumbent_recipe": dict(incumbent_recipe),
                            "label_lookahead_by_trader": dict(lookahead_by_trader),
                            "comparison_mode": comparison_mode,
                            "market_env_source_scope": market_env_source_scope,
                            "market_env_shadow_binding": market_env_shadow_binding,
                            "market_env_model_version_id": str(payload.get("market_env_model_version_id") or "").strip(),
                            "training_chain_source": "research_only_lgbm_oos_request",
                            "lookahead_group_count": lookahead_group_count,
                            "estimated_duration_minutes": estimated_duration_minutes,
                            "task_timeout_seconds": task_timeout_seconds,
                            "allow_timeout_continuation": payload.get("allow_timeout_continuation") is True,
                        },
                    )
                )
                created_task_ids.append(task_id)
                resolved.update(
                    {
                        "task_id": task_id,
                        "task_type": DataUpdateTaskType.LGBM_WEEKLY_TRAINING.value,
                        "execution_lane": "research_iofast",
                        "research_run_id": research_run_id,
                    }
                )

            elif rtype == "research_only_policy_raw_oos":
                run_id = str(payload.get("run_id") or "").strip()
                evaluation_end_date = str(payload.get("evaluation_end_date") or "").strip()
                safe_run_id = bool(run_id) and all(
                    char.isascii() and (char.isalnum() or char in "._-") for char in run_id
                )
                if (
                    not safe_run_id
                    or Path(run_id).name != run_id
                    or run_id in {".", ".."}
                ):
                    raise RuntimeError("policy_raw_oos_requires_safe_run_id")
                try:
                    parsed_end = datetime.strptime(evaluation_end_date, "%Y-%m-%d")
                except ValueError as exc:
                    raise RuntimeError("policy_raw_oos_requires_evaluation_end_date") from exc
                if parsed_end.date().isoformat() != evaluation_end_date:
                    raise RuntimeError("policy_raw_oos_invalid_evaluation_end_date")
                if (
                    payload.get("research_only") is not True
                    or payload.get("no_promotion") is not True
                    or payload.get("registry_write_enabled") is not False
                ):
                    raise RuntimeError("policy_raw_oos_requires_research_only_flags")

                run_dir = Path("runtime_data") / "training_runs" / run_id
                manifest = _safe_read_json_dict(run_dir / "manifest.json")
                manifest_payload = manifest or {}
                metadata = _dict_or_empty(manifest_payload.get("metadata"))
                repeat_index = _int_or_none(metadata.get("repeat_index")) or 0
                repeat_total = _int_or_none(metadata.get("repeat_total")) or 0
                trader_type = str(manifest_payload.get("trader_type") or "").strip().lower()
                artifact_id = str(
                    _dict_or_empty(_dict_or_empty(manifest_payload.get("stages")).get("artifact")).get("artifact_id")
                    or metadata.get("artifact_id")
                    or ""
                ).strip()
                monitoring_only = payload.get("post_training_oos_monitoring") is True
                current_registry = _safe_read_json_dict(Path("runtime_data") / "trader_rl_incumbent_registry.json") or {}
                current_artifact_id = str(
                    _dict_or_empty(
                        _dict_or_empty(current_registry.get("incumbents")).get(trader_type)
                    ).get("artifact_id")
                    or ""
                ).strip()
                common_valid = (
                    bool(manifest_payload)
                    and str(manifest_payload.get("status") or "").strip().lower() == "completed"
                    and str(manifest_payload.get("run_id") or "").strip() == run_id
                    and trader_type in {"stable", "trend", "opportunistic", "explorer"}
                    and str(metadata.get("schedule_mode") or metadata.get("mode") or "").strip().lower() == "formal"
                    and str(metadata.get("training_release_lane") or "").strip().lower() == "formal_challenger"
                    and not bool(metadata.get("research_only"))
                    and not bool(metadata.get("diagnostic_only"))
                )
                valid_seed1 = common_valid and repeat_index == 1 and repeat_total == 2 and not bool(metadata.get("registry_write_applied"))
                valid_monitor = (
                    common_valid
                    and bool(artifact_id)
                    and repeat_index == 2
                    and repeat_total == 2
                    and bool(metadata.get("registry_write_applied"))
                    and bool(metadata.get("formal_repeat_promotion_final"))
                    and current_artifact_id == artifact_id
                )
                if not (valid_monitor if monitoring_only else valid_seed1):
                    raise RuntimeError("policy_raw_oos_requires_completed_formal_seed1")

                stable_research_id = f"{run_id}__policy_raw_oos__{evaluation_end_date.replace('-', '')}"
                task_id = str(
                    scheduler.create_task(
                        DataUpdateTaskType.RL_POLICY_RAW_OOS_RECHECK,
                        priority=TaskPriority.NORMAL,
                        max_retries=0,
                        metadata={
                            **RESEARCH_IOFAST_TASK_METADATA,
                            "request_id": rid,
                            "request_payload_hash": payload_hash,
                            "training_run_id": run_id,
                            "run_dir": str(run_dir.as_posix()),
                            "trader_type": trader_type,
                            "evaluation_end_date": evaluation_end_date,
                            "research_run_id": stable_research_id,
                            "research_only_oos": True,
                            "research_only": True,
                            "no_promotion": True,
                            "registry_write_enabled": False,
                            "post_training_oos_monitoring": monitoring_only,
                            "task_timeout_seconds": 7200,
                            "training_chain_source": "research_only_policy_raw_oos_request",
                        },
                    )
                )
                created_task_ids.append(task_id)
                resolved.update(
                    {
                        "task_id": task_id,
                        "task_type": DataUpdateTaskType.RL_POLICY_RAW_OOS_RECHECK.value,
                        "execution_lane": "research_iofast",
                        "research_run_id": stable_research_id,
                    }
                )

            elif rtype == "trader_plan_export":
                as_of_mode = str(payload.get("as_of_date_mode") or "latest_snapshot").strip()
                as_of_date = (
                    str(payload.get("as_of_date") or "").strip()
                    if as_of_mode == "explicit"
                    else ""
                )

                # Production contract:
                # - A "trader_plan_export" request should normally generate per-trader plans so
                #   downstream offline-eval/promotion evidence can find `trader_evidence`.
                # - Allow callers to override explicitly, but never silently fall back to default-only.
                raw_trader_types = payload.get("trader_types")
                if isinstance(raw_trader_types, list):
                    trader_types_norm = [str(x).strip() for x in raw_trader_types if str(x).strip()]
                else:
                    trader_types_norm = ["stable", "trend", "opportunistic", "explorer"]
                allowed_trader_types = {"stable", "trend", "opportunistic", "explorer"}
                trader_types_norm = [tt for tt in trader_types_norm if tt in allowed_trader_types]
                if not trader_types_norm:
                    trader_types_norm = ["stable", "trend", "opportunistic", "explorer"]

                snap_dir = Path("runtime_data") / "stock_selection_history"
                latest_day, latest_path = _resolve_latest_stock_selection_snapshot(
                    snapshot_dir=snap_dir
                )
                if as_of_mode != "explicit":
                    as_of_date = str(latest_day or "").strip()

                if not as_of_date:
                    raise RuntimeError("no_as_of_date (missing_stock_selection_snapshot)")

                snapshot_path = (
                    str(payload.get("stock_selection_snapshot_path") or "").strip()
                    or str(latest_path or "")
                )

                plan_generation = payload.get("plan_generation")
                if not isinstance(plan_generation, dict):
                    plan_generation = {}

                plan_mode = str(plan_generation.get("mode") or "generate_if_missing")
                if plan_mode not in {"generate_if_missing", "force_regenerate", "read_only"}:
                    plan_mode = "generate_if_missing"

                gate_version_id = str(payload.get("gate_version_id") or "gate_v1_preview")
                prefer_governed_output = bool(payload.get("prefer_governed_output", False))
                distribution_t_track_adjustment_enabled = bool(
                    payload.get("distribution_t_track_adjustment_enabled", False)
                )
                distribution_t_track_usage_boundary = str(
                    payload.get("distribution_t_track_usage_boundary") or "research_only"
                ).strip()
                if distribution_t_track_usage_boundary not in {"research_only", "formal_candidate", "formal_active"}:
                    distribution_t_track_usage_boundary = "research_only"
                refresh_trading_plan_brief = bool(
                    payload.get("distribution_t_track_refresh_trading_plan_brief", payload.get("refresh_trading_plan_brief", False))
                )
                refresh_daily_signals = bool(
                    payload.get("distribution_t_track_refresh_daily_signals", payload.get("refresh_daily_signals", False))
                )

                md2: JsonDict = {
                    "as_of_date": as_of_date,
                    "gate_version_id": gate_version_id,
                    "prefer_governed_output": prefer_governed_output,
                    "plan_output_root": "reports/trader_plans",
                    "plan_generation": {"mode": plan_mode},
                    "trader_types": list(trader_types_norm),
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                }
                if distribution_t_track_adjustment_enabled:
                    md2["distribution_t_track_adjustment_enabled"] = True
                    md2["distribution_t_track_usage_boundary"] = distribution_t_track_usage_boundary
                    md2["distribution_t_track_refresh_trading_plan_brief"] = refresh_trading_plan_brief
                    md2["distribution_t_track_refresh_daily_signals"] = refresh_daily_signals
                    md2["distribution_t_track_formal_active_manual_signoff_approved"] = bool(
                        payload.get("distribution_t_track_formal_active_manual_signoff_approved", False)
                    )

                if snapshot_path:
                    md2["stock_selection_snapshot_paths"] = {"runtime_history": snapshot_path}
                    resolved["stock_selection_snapshot_paths"] = {"runtime_history": snapshot_path}

                resolved["as_of_date"] = as_of_date
                resolved["plan_generation_mode"] = plan_mode
                resolved["trader_types"] = list(trader_types_norm)
                if distribution_t_track_adjustment_enabled:
                    resolved["distribution_t_track_adjustment_enabled"] = True
                    resolved["distribution_t_track_usage_boundary"] = distribution_t_track_usage_boundary
                    resolved["distribution_t_track_refresh_trading_plan_brief"] = refresh_trading_plan_brief
                    resolved["distribution_t_track_refresh_daily_signals"] = refresh_daily_signals
                    resolved["distribution_t_track_formal_active_manual_signoff_approved"] = bool(
                        payload.get("distribution_t_track_formal_active_manual_signoff_approved", False)
                    )

                # Idempotency: if a plan already exists and the request does not ask for
                # force regeneration, do not create a duplicate scheduler task.
                if plan_mode == "generate_if_missing":
                    plan_dir = Path("reports") / "trader_plans" / str(as_of_date)
                    needed = ["trading_plan_final.json", "trading_plan_baseline.json"] + [
                        f"trading_plan_{tt}.json" for tt in trader_types_norm
                    ]
                    missing = [name for name in needed if not (plan_dir / name).exists()]

                    if not missing:
                        resolved["already_satisfied"] = True
                        resolved["already_satisfied_reason"] = "plans_exist"
                    else:
                        resolved["already_satisfied"] = False
                        resolved["missing_plan_files"] = missing
                        created_task_ids.append(
                            scheduler.create_task(
                                DataUpdateTaskType.TRADER_PLAN_EXPORT,
                                priority=TaskPriority.LOW,
                                metadata=md2,
                            )
                        )
                else:
                    created_task_ids.append(
                        scheduler.create_task(
                            DataUpdateTaskType.TRADER_PLAN_EXPORT,
                            priority=TaskPriority.LOW,
                            metadata=md2,
                        )
                    )

            elif rtype == "trading_plan_fair25d_baseline_refresh":
                md_fair25d: JsonDict = {
                    **RESEARCH_IOFAST_TASK_METADATA,
                    "schedule_job_id": "trading_plan_fair25d_baseline_refresh",
                    "horizons": [25],
                    "max_stale_trading_days": 3,
                    "research_initial_cash": 200000.0,
                    "runtime_channel_prefix": "research_current_incumbents_policy_raw_fair25d",
                    "task_timeout_seconds": 7200,
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                }
                if bool(payload.get("force_rerun", False)):
                    md_fair25d["force_rerun"] = True
                as_of_date = str(payload.get("as_of_date") or "").strip()
                if as_of_date:
                    md_fair25d["as_of_date"] = as_of_date
                runtime_channel = str(payload.get("runtime_channel") or "").strip()
                if runtime_channel:
                    md_fair25d["runtime_channel"] = runtime_channel
                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
                        priority=TaskPriority.NORMAL,
                        metadata=md_fair25d,
                    )
                )

            elif rtype == "trade_gate_offline_compare":
                force = bool(payload.get("force_rerun", False))
                md4: JsonDict = {
                    "force_rerun": force,
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                }
                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE,
                        priority=TaskPriority.LOW,
                        metadata=md4,
                    )
                )

            elif rtype == "position_sizing_mode_offline_compare":
                position_sizing_metadata: JsonDict = {
                    **RESEARCH_IOFAST_TASK_METADATA,
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                    "eval_horizon_trading_days": _int_or_default(payload.get("eval_horizon_trading_days"), 60),
                    "snapshot_root": str(payload.get("snapshot_root") or "runtime_data/stock_selection_history"),
                    "calibration_path": str(payload.get("calibration_path") or "").strip(),
                    "posterior_path": str(payload.get("posterior_path") or "").strip(),
                    "account_snapshot_root": str(payload.get("account_snapshot_root") or "").strip(),
                    "plan_root_a": str(payload.get("plan_root_a") or "reports/position_sizing_mode_compare/plans_a"),
                    "plan_root_b": str(payload.get("plan_root_b") or "reports/position_sizing_mode_compare/plans_b"),
                    "mode_a": str(payload.get("mode_a") or "kelly_cap_only"),
                    "mode_b": str(payload.get("mode_b") or "bayes_kelly"),
                    "apply_mode": str(payload.get("apply_mode") or "enforce"),
                    "overwrite_plans": bool(payload.get("overwrite_plans", False)),
                    "skip_plan_generation": bool(payload.get("skip_plan_generation", False)),
                    "allow_long_plan_rebuild": bool(payload.get("allow_long_plan_rebuild", False)),
                    "max_plan_build_count": _int_or_default(payload.get("max_plan_build_count"), 40),
                    "resume": bool(payload.get("resume", False)),
                    "continue_on_error": bool(payload.get("continue_on_error", False)),
                    "max_trade_fraction_per_day": _float_or_default(payload.get("max_trade_fraction_per_day"), 0.5),
                    "require_evidence": bool(payload.get("require_evidence", False)),
                }
                window_end = payload.get("window_end")
                window_ends = payload.get("window_ends")
                window_ends_file = payload.get("window_ends_file")
                if window_end is not None and str(window_end).strip():
                    position_sizing_metadata["window_end"] = str(window_end).strip()
                if window_ends is not None and str(window_ends).strip():
                    position_sizing_metadata["window_ends"] = str(window_ends).strip()
                if window_ends_file is not None and str(window_ends_file).strip():
                    position_sizing_metadata["window_ends_file"] = str(window_ends_file).strip()
                if not any(
                    position_sizing_metadata.get(k)
                    for k in ("window_end", "window_ends", "window_ends_file")
                ):
                    raise RuntimeError("position_sizing_mode_offline_compare_requires_window_selector")

                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE,
                        priority=TaskPriority.LOW,
                        metadata=position_sizing_metadata,
                    )
                )

            elif rtype == "max_position_size_offline_compare":
                raw_sizes = payload.get("position_sizes")
                if isinstance(raw_sizes, (list, tuple)):
                    position_sizes = [str(x).strip() for x in raw_sizes if str(x).strip()]
                elif str(raw_sizes or "").strip():
                    position_sizes = [str(raw_sizes).strip()]
                else:
                    position_sizes = ["0.10", "0.15", "0.20", "0.25", "0.30"]

                max_position_metadata: JsonDict = {
                    **RESEARCH_IOFAST_TASK_METADATA,
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                    "eval_horizon_trading_days": _int_or_default(payload.get("eval_horizon_trading_days"), 60),
                    "snapshot_root": str(payload.get("snapshot_root") or "runtime_data/stock_selection_history"),
                    "plan_root_prefix": str(payload.get("plan_root_prefix") or "reports/max_position_size_compare"),
                    "calibration_path": str(payload.get("calibration_path") or "").strip(),
                    "posterior_path": str(payload.get("posterior_path") or "").strip(),
                    "position_sizes": list(position_sizes),
                    "position_sizing_mode_requested": str(payload.get("position_sizing_mode_requested") or "auto"),
                    "apply_mode": str(payload.get("apply_mode") or "enforce"),
                    "overwrite_plans": bool(payload.get("overwrite_plans", False)),
                    "skip_plan_generation": bool(payload.get("skip_plan_generation", False)),
                    "resume": bool(payload.get("resume", False)),
                    "continue_on_error": bool(payload.get("continue_on_error", False)),
                    "max_trade_fraction_per_day": _float_or_default(payload.get("max_trade_fraction_per_day"), 0.5),
                    "plan_generation_workers": _int_or_default(payload.get("plan_generation_workers"), 1),
                    "require_evidence": bool(payload.get("require_evidence", False)),
                }
                account_snapshot_root = payload.get("account_snapshot_root")
                if account_snapshot_root is not None and str(account_snapshot_root).strip():
                    max_position_metadata["account_snapshot_root"] = str(account_snapshot_root).strip()
                research_initial_cash = payload.get("research_initial_cash")
                if research_initial_cash is not None and str(research_initial_cash).strip():
                    max_position_metadata["research_initial_cash"] = _float_or_default(research_initial_cash, 0.0)
                window_end = payload.get("window_end")
                if window_end is not None and str(window_end).strip():
                    max_position_metadata["window_end"] = str(window_end).strip()
                window_ends = payload.get("window_ends")
                if window_ends is not None and str(window_ends).strip():
                    max_position_metadata["window_ends"] = str(window_ends).strip()
                window_ends_file = payload.get("window_ends_file")
                if window_ends_file is not None and str(window_ends_file).strip():
                    max_position_metadata["window_ends_file"] = str(window_ends_file).strip()
                if not any(
                    max_position_metadata.get(k)
                    for k in ("window_end", "window_ends", "window_ends_file")
                ):
                    raise RuntimeError("max_position_size_offline_compare_requires_window_selector")

                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.MAX_POSITION_SIZE_OFFLINE_COMPARE,
                        priority=TaskPriority.LOW,
                        metadata=max_position_metadata,
                    )
                )

            elif rtype == "exit_policy_offline_compare":
                exit_policy_metadata: JsonDict = {
                    **RESEARCH_IOFAST_TASK_METADATA,
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                    "eval_horizon_trading_days": _int_or_default(payload.get("eval_horizon_trading_days"), 60),
                    "exit_policy_horizon_days": _int_or_default(payload.get("exit_policy_horizon_days"), 5),
                    "calib_min_samples_per_bucket": _int_or_default(payload.get("calib_min_samples_per_bucket"), 20),
                    "offline_eval_history_dir": str(
                        payload.get("offline_eval_history_dir") or ""
                    ).strip(),
                    "snapshot_root": str(payload.get("snapshot_root") or "runtime_data/stock_selection_history"),
                    "account_snapshot_root": str(payload.get("account_snapshot_root") or "").strip(),
                    "position_sizing_mode_requested": str(
                        payload.get("position_sizing_mode_requested") or "kelly_cap_only"
                    ).strip(),
                    "plan_root_off": str(payload.get("plan_root_off") or "reports/exit_policy_compare/plans_off"),
                    "plan_root_on": str(payload.get("plan_root_on") or "reports/exit_policy_compare/plans_on"),
                    "overwrite_plans": bool(payload.get("overwrite_plans", False)),
                    "resume": bool(payload.get("resume", False)),
                    "continue_on_error": bool(payload.get("continue_on_error", False)),
                }
                if not exit_policy_metadata["offline_eval_history_dir"]:
                    raise RuntimeError(
                        "exit_policy_offline_compare_requires_isolated_offline_eval_history_dir"
                    )
                window_end = payload.get("window_end")
                window_ends = payload.get("window_ends")
                window_ends_file = payload.get("window_ends_file")
                if window_end is not None and str(window_end).strip():
                    exit_policy_metadata["window_end"] = str(window_end).strip()
                if window_ends is not None and str(window_ends).strip():
                    exit_policy_metadata["window_ends"] = str(window_ends).strip()
                if window_ends_file is not None and str(window_ends_file).strip():
                    exit_policy_metadata["window_ends_file"] = str(window_ends_file).strip()
                if not any(
                    exit_policy_metadata.get(k)
                    for k in ("window_end", "window_ends", "window_ends_file")
                ):
                    raise RuntimeError("exit_policy_offline_compare_requires_window_selector")

                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE,
                        priority=TaskPriority.LOW,
                        metadata=exit_policy_metadata,
                    )
                )

            elif rtype == "phase0_offline_compare":
                phase0_metadata: JsonDict = {
                    **RESEARCH_IOFAST_TASK_METADATA,
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                    "window_end": str(payload.get("window_end") or "").strip(),
                    "eval_horizon_trading_days": _int_or_default(payload.get("eval_horizon_trading_days"), 60),
                    "snapshot_root": str(payload.get("snapshot_root") or "runtime_data/stock_selection_history"),
                    "account_snapshot_root": str(payload.get("account_snapshot_root") or "").strip(),
                    "plan_root_off": str(payload.get("plan_root_off") or "reports/phase0_compare/plans_off"),
                    "plan_root_on": str(payload.get("plan_root_on") or "reports/phase0_compare/plans_on"),
                    "overwrite_plans": bool(payload.get("overwrite_plans", False)),
                    "skip_plan_generation": bool(payload.get("skip_plan_generation", False)),
                    "max_plan_build_count": _int_or_default(payload.get("max_plan_build_count"), 40),
                    "allow_long_plan_rebuild": bool(payload.get("allow_long_plan_rebuild", False)),
                    "max_trade_fraction_per_day": _float_or_default(payload.get("max_trade_fraction_per_day"), 0.5),
                }
                for key in (
                    "position_sizing_mode_off",
                    "position_sizing_mode_on",
                    "position_sizing_apply_mode_off",
                    "position_sizing_apply_mode_on",
                    "rebalance_scheduler_mode_off",
                    "rebalance_scheduler_mode_on",
                    "rebalance_scheduler_apply_mode_off",
                    "rebalance_scheduler_apply_mode_on",
                ):
                    value = payload.get(key)
                    if value is not None and str(value).strip():
                        phase0_metadata[key] = str(value).strip()
                for key in ("target_gross_exposure_off", "target_gross_exposure_on"):
                    value = payload.get(key)
                    if value is not None and str(value).strip():
                        phase0_metadata[key] = float(str(value).strip())
                if not phase0_metadata["window_end"]:
                    raise RuntimeError("phase0_offline_compare_requires_window_end")
                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.PHASE0_OFFLINE_COMPARE,
                        priority=TaskPriority.LOW,
                        metadata=phase0_metadata,
                    )
                )

            elif rtype == "trading_policy_tuning_batch":
                policy_tuning_metadata: JsonDict = {
                    **RESEARCH_IOFAST_TASK_METADATA,
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                    "plan_root": str(payload.get("plan_root") or "reports/position_sizing_mode_compare/plans_b"),
                    "window_ends_file": str(payload.get("window_ends_file") or "").strip(),
                    "horizon_trading_days": _int_or_default(payload.get("horizon_trading_days"), 60),
                    "cash_shift_options": str(payload.get("cash_shift_options") or "-0.05,0.0,0.05"),
                    "turnover_scale_options": str(payload.get("turnover_scale_options") or "0.8,1.0,1.2"),
                    "entry_delta_shift_options": str(payload.get("entry_delta_shift_options") or "-0.03,0.0,0.03"),
                    "max_candidates": _int_or_default(payload.get("max_candidates"), 27),
                    "out_last": str(payload.get("out_last") or "runtime_data/trading_policy_tuning_batch_last.json"),
                    "out_hist_dir": str(payload.get("out_hist_dir") or "runtime_data/trading_policy_tuning_batch_history"),
                    "out_one_dir": str(payload.get("out_one_dir") or "runtime_data/trading_policy_tuning_one_history"),
                    "resume": bool(payload.get("resume", False)),
                    "continue_on_error": bool(payload.get("continue_on_error", False)),
                }
                if not policy_tuning_metadata["window_ends_file"]:
                    raise RuntimeError("trading_policy_tuning_batch_requires_window_ends_file")
                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH,
                        priority=TaskPriority.LOW,
                        metadata=policy_tuning_metadata,
                    )
                )

            elif rtype == "weekly_governance_review":
                hz = payload.get("policy_tuning_horizon_trading_days")
                max_files = payload.get("walk_forward_max_files")
                weekly_governance_metadata: JsonDict = {
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                }
                try:
                    if hz is not None:
                        parsed_hz = _int_or_none(hz)
                        if parsed_hz is not None:
                            weekly_governance_metadata["policy_tuning_horizon_trading_days"] = parsed_hz
                except (TypeError, ValueError, OverflowError):
                    pass
                try:
                    if max_files is not None:
                        parsed_max_files = _int_or_none(max_files)
                        if parsed_max_files is not None:
                            weekly_governance_metadata["walk_forward_max_files"] = parsed_max_files
                except (TypeError, ValueError, OverflowError):
                    pass

                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.WEEKLY_GOVERNANCE_REVIEW,
                        priority=TaskPriority.LOW,
                        metadata=weekly_governance_metadata,
                    )
                )

            elif rtype == "trading_account_reset":
                reset_at = str(payload.get("reset_at") or "").strip()
                confirm_text = str(payload.get("confirm_text") or "").strip()
                if confirm_text != _RESET_CONFIRM_TEXT:
                    raise RuntimeError("trading_account_reset_requires_confirm_text")
                if not reset_at:
                    raise RuntimeError("trading_account_reset_requires_reset_at")
                initial_capital = _float_or_default(payload.get("initial_capital"), 200000.0)
                if initial_capital <= 0:
                    raise RuntimeError("trading_account_reset_initial_capital_must_be_positive")
                reset_secret = _read_trading_account_reset_password()
                if not reset_secret:
                    raise RuntimeError("trading_account_reset_password_not_configured")
                auth_proof = str(payload.get("auth_proof") or "").strip()
                expected_proof = _build_trading_account_reset_auth_proof(
                    request_id=rid,
                    reset_at=reset_at,
                    initial_capital=initial_capital,
                    confirm_text=confirm_text,
                    secret=reset_secret,
                )
                if not auth_proof or not hmac.compare_digest(auth_proof, expected_proof):
                    raise RuntimeError("trading_account_reset_auth_failed")
                md6: JsonDict = {
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                    "reset_at": reset_at,
                    "initial_capital": initial_capital,
                    "reason": str(payload.get("reason") or "").strip(),
                    "confirm_text_verified": True,
                }
                resolved.update(
                    {
                        "reset_at": reset_at,
                        "initial_capital": initial_capital,
                        "confirm_text_verified": True,
                    }
                )
                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.TRADING_ACCOUNT_RESET,
                        priority=TaskPriority.EMERGENCY,
                        metadata=md6,
                    )
                )

            elif rtype == "trading_account_cash_event":
                cash_event_type = str(payload.get("event_type") or "").strip().lower()
                if cash_event_type not in {"deposit", "withdraw"}:
                    raise RuntimeError("trading_account_cash_event_type_invalid")
                amount = _float_or_default(payload.get("amount"), 0.0)
                if amount <= 0.0:
                    raise RuntimeError("trading_account_cash_event_amount_must_be_positive")
                event_time = str(payload.get("event_time") or "").strip()
                try:
                    event_at = datetime.fromisoformat(event_time.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise RuntimeError("trading_account_cash_event_time_invalid") from exc
                if event_at.tzinfo is None:
                    raise RuntimeError("trading_account_cash_event_time_timezone_missing")
                timezone_name = str(payload.get("timezone") or "").strip()
                if not timezone_name:
                    raise RuntimeError("trading_account_cash_event_timezone_missing")
                submission_nonce = str(payload.get("submission_nonce") or "").strip()
                if submission_nonce != rid:
                    raise RuntimeError("trading_account_cash_event_nonce_mismatch")

                cash_event_metadata: JsonDict = {
                    "request_id": rid,
                    "request_source": str(norm.get("source") or ""),
                    "event_type": cash_event_type,
                    "amount": amount,
                    "event_time": event_time,
                    "timezone": timezone_name,
                }
                resolved.update(
                    {
                        "event_id": f"manual_cash:{rid}",
                        "event_type": cash_event_type,
                        "event_time": event_time,
                    }
                )
                created_task_ids.append(
                    scheduler.create_task(
                        DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT,
                        priority=TaskPriority.HIGH,
                        metadata=cash_event_metadata,
                    )
                )

            else:
                raise RuntimeError(f"unhandled_request_type:{rtype}")

            accepted += 1
            receipt = {
                **norm,
                "status": "accepted",
                "created_task_ids": created_task_ids,
                "resolved": resolved,
                "processed_at": _utc_now_iso(),
                "processed_at_ts": now_ts,
            }
            _write_receipt(p, rid, receipt)
            recent_hashes[payload_hash] = now_ts
            if margin_retry is not None:
                accepted_margin_retries.setdefault(margin_retry, rid)
            _move_file_best_effort(req_path, _processed_marker_path(p, rid))

        except TASK_REQUEST_INBOX_PROCESS_EXCEPTIONS as exc:
            rejected += 1
            receipt = {
                **norm,
                "status": "rejected",
                "reasons": [f"error:{exc}"],
                "created_task_ids": created_task_ids,
                "resolved": resolved,
                "processed_at": _utc_now_iso(),
                "processed_at_ts": now_ts,
            }
            _write_receipt(p, rid, receipt)
            _move_file_best_effort(req_path, _failed_marker_path(p, rid))

    return {
        "facts_only": True,
        "inbox_seen": int(len(inbox)),
        "processed": int(processed),
        "accepted": int(accepted),
        "rejected": int(rejected),
        "skipped": int(skipped),
        "deferred": int(deferred),
        "recovered_claims": int(recovered_claims),
        "settled_claims": int(settled_claims),
        "paths": {
            "base_dir": str(p.base_dir).replace("\\", "/"),
            "inbox_dir": str(p.inbox_dir).replace("\\", "/"),
        },
    }
