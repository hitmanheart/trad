"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py
文件名：scheduler_handlers_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""
import os
import threading
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, cast

from share.tasks.task_scheduler import TaskContext
from share.types import DataType, TaskStatus
from zinfra.logging import get_logger

from .margin_retry_timing import (
    MARGIN_RETRY_MIN_DELAY,
    MARGIN_RETRY_SECOND_ATTEMPT_DELAY,
    MARGIN_RETRY_TZ,
    resolve_margin_publish_ready_local,
)
from .state_store import DataUpdateTask

logger = get_logger(__name__)

SCHEDULER_TRAD_DATA_ASSET_INDEX_REFRESH_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)
SCHEDULER_DATA_TYPE_PARSE_EXCEPTIONS = (ValueError,)
SCHEDULER_WRITE_DOWNLOAD_ENV_PREPARE_EXCEPTIONS = (OSError,)
SCHEDULER_TRACE_ID_EXCEPTIONS = (AttributeError, TypeError)
SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)
SCHEDULER_DATA_DOWNLOAD_MODES = {
    "daily",
    "initial_download",
    "weekly_redownload",
    "quarterly_repair",
    "required_snapshot_repair",
    "sector_snapshot",
    "global_snapshot",
}
NON_RETRYABLE_QUARTERLY_REPAIR_ERRORS = {
    "fina_indicator_conflicting_disclosure_identity",
}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _Closeable(Protocol):
    def close(self) -> object: ...


class _SchedulerCalendarLike(Protocol):
    def get_trading_dates(self, start_date: str, end_date: str) -> list[str]: ...

    def is_trading_day(self, check_date: str) -> bool: ...


class _DownloadPeriodSnapshotResultLike(Protocol):
    status: object
    error_message: object


class _DownloadCoreLike(Protocol):
    def download_period_snapshot(
        self,
        *,
        data_type: DataType,
        period: str,
        force: bool,
    ) -> _DownloadPeriodSnapshotResultLike: ...

    def repair_period_snapshot(
        self,
        *,
        data_type: DataType,
        period: str,
        min_coverage_ratio: float = 0.20,
    ) -> _DownloadPeriodSnapshotResultLike: ...


class _DownloadServiceLike(Protocol):
    core: _DownloadCoreLike


class _DownloadFacadeLike(Protocol):
    service: _DownloadServiceLike


class _SchedulerDataDownloadServiceLike(Protocol):
    calendar: _SchedulerCalendarLike
    facade: _DownloadFacadeLike

    def download_initial_data(
        self,
        years: float = 3.0,
        data_types: list[DataType] | None = None,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> JsonDict: ...

    def download_single_day(
        self,
        date: str,
        data_types: list[DataType] | None = None,
        force: bool = False,
        post_process_symbol: bool = True,
        *,
        post_process_daily: bool = True,
        retry_original_data_types: list[DataType] | None = None,
        check_cancelled: Callable[[], None] | None = None,
    ) -> JsonDict: ...

    def repair_recent_stock_daily_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_trading_days: int = 10,
        max_repair_days: int = 5,
        force: bool = False,
        trace_id: str | None = None,
        write_alerts: bool = True,
        check_cancelled: Callable[[], None] | None = None,
    ) -> JsonDict: ...

    def repair_recent_required_open_day_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_years: float = 0.2,
        max_repair_days: int = 5,
        force: bool = False,
        trace_id: str | None = None,
        write_alerts: bool = True,
        check_cancelled: Callable[[], None] | None = None,
        end_day_only: bool = False,
        resume_plan: JsonRows | None = None,
        record_plan: Callable[[JsonRows], None] | None = None,
    ) -> JsonDict: ...

    def refresh_trading_calendar(
        self,
        years_past: float = 5.0,
        months_future: int = 2,
    ) -> JsonDict: ...


def _get_data_download_web_service() -> _SchedulerDataDownloadServiceLike:
    from zservices.data.data_download_web_service import get_web_service

    return cast(_SchedulerDataDownloadServiceLike, get_web_service())


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_rows(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_as_dict(row) for row in value if isinstance(row, Mapping)]


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if value is None:
            return int(default)
        return int(cast(str | bytes | bytearray | SupportsInt | SupportsIndex, value))
    except (TypeError, ValueError):
        return int(default)


def _float_or_default(value: object, default: float) -> float:
    try:
        if value is None:
            return float(default)
        return float(cast(str | bytes | bytearray | SupportsFloat | SupportsIndex, value))
    except (TypeError, ValueError):
        return float(default)


def _string_set(value: object) -> set[str]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Iterable):
        return set()
    return {str(item) for item in value if str(item).strip()}


def _string_list(value: object) -> list[str]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Iterable):
        return []
    return [str(item) for item in value]


def _download_day_completed(result: Mapping[str, object]) -> bool:
    rows = _as_rows(result.get("results"))
    return (
        str(result.get("status") or "") == "completed"
        and bool(rows)
        and all(str(row.get("status") or "") == "success" for row in rows)
    )


def _parse_scheduler_data_types(raw_values: object, *, mode_label: str) -> list[DataType] | None:
    if raw_values is None:
        return None
    if not isinstance(raw_values, list) or not raw_values:
        raise ValueError(f"{mode_label} data_types must be a non-empty list[str]")
    parsed: list[DataType] = []
    for raw in raw_values:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"{mode_label} data_types must contain non-empty strings")
        try:
            parsed.append(DataType(raw.strip()))
        except SCHEDULER_DATA_TYPE_PARSE_EXCEPTIONS as exc:
            raise ValueError(f"unknown data type for {mode_label}: {raw!r}") from exc
    return parsed


def _ensure_scheduler_write_download_env() -> None:
    raw_root = Path("trad_data") / "unified" / "raw"
    try:
        raw_root.mkdir(parents=True, exist_ok=True)
    except SCHEDULER_WRITE_DOWNLOAD_ENV_PREPARE_EXCEPTIONS as exc:
        raise RuntimeError(
            "data_download_write_requires_writable_scheduler_container:"
            f"{raw_root.as_posix()} prepare failed: {exc}"
        ) from exc
    if not os.access(raw_root, os.W_OK):
        raise RuntimeError(
            "data_download_write_requires_writable_scheduler_container:"
            f"{raw_root.as_posix()} not writable; "
            "do not run formal write/download tasks in scheduler_iofast/heavy"
        )


def _extract_failed_rows(result: object) -> JsonRows:
    rows = _as_rows(_as_dict(result).get("results"))
    return [
        row for row in rows
        if str(row.get("status") or "").strip().lower() == "failed"
    ]


def _blocking_failed_rows(
    rows: JsonRows,
    *,
    non_blocking_values: set[str],
) -> JsonRows:
    # Keep the scheduler's terminal-status classification aligned with the
    # canonical web download service.  ``margin`` is configured as a
    # non-blocking data type only for supplier-lag/empty/partial-coverage
    # responses.  Permission, API, disk, or other provider failures must
    # remain blocking so a failed margin download cannot be reported as a
    # successful daily task.
    from zservices.data.data_download_web_service import (
        _is_non_blocking_margin_failure,
    )

    blocking: JsonRows = []
    for row in rows:
        data_type = str(row.get("data_type") or "").strip().lower()
        if data_type not in non_blocking_values:
            blocking.append(row)
            continue
        if data_type == DataType.MARGIN.value and not _is_non_blocking_margin_failure(row):
            blocking.append(row)
    return blocking


def _unrepaired_daily_download_failures(
    rows: JsonRows, *, today: str, repair: JsonDict,
) -> JsonRows:
    from zservices.data.data_download_web_service import _is_empty_provider_failure

    end_day = today.replace("-", "")
    missing = repair.get("missing_required_end_day_keys")
    audit_after = _as_dict(repair.get("audit_after"))
    if (
        repair.get("end_day") != end_day
        or audit_after.get("status") != "success"
        or not isinstance(missing, list)
    ):
        return rows

    repaired: set[str] = set()
    for attempt in _as_rows(repair.get("attempted_repairs")):
        if attempt.get("day") != end_day or attempt.get("status") != "completed":
            continue
        projection = _as_dict(attempt.get("symbol_store_update"))
        kind = attempt.get("data_type")
        key = attempt.get("dataset_key")
        if (
            kind == DataType.CYQ_PERF.value
            and key == "cyq_perf_snapshot"
            and key not in missing
            and projection.get("status") == "success"
            and projection.get("trade_date") == end_day
            and _int_or_default(projection.get("updated_symbols")) > 0
        ):
            repaired.add(DataType.CYQ_PERF.value)
        elif (
            kind == DataType.THS_DAILY.value
            and key == "ths_daily_snapshot"
            and key not in missing
            and projection.get("status") == "skipped"
            and projection.get("reason") == "not_dual_storage"
        ):
            repaired.add(DataType.THS_DAILY.value)

    return [
        row for row in rows
        if str(row.get("data_type")) not in repaired or not _is_empty_provider_failure(row)
    ]


def _find_retryable_margin_failure(result: object) -> JsonDict | None:
    from zservices.data.data_download_web_service import (
        _is_non_blocking_margin_failure,
    )

    for row in _extract_failed_rows(result):
        if _is_non_blocking_margin_failure(row):
            return dict(row)
    return None


def _metadata_section(task: DataUpdateTask, key: str) -> JsonDict:
    section = task.metadata.get(key)
    if not isinstance(section, dict):
        section = {}
    task.metadata[key] = section
    return section


def _mark_retired_data_task_skipped(task: DataUpdateTask, *, reason: str) -> None:
    """Keep legacy task types observable without reporting a no-op as completed."""
    task.status = TaskStatus.SKIPPED
    task.metadata["scheduler_skip_reason"] = reason
    task.metadata["skip_downstream"] = True
    logger.warning("跳过已停用的数据任务: %s, reason=%s", task.task_id, reason)


class DataUpdateSchedulerHandlersMixin:
    def _persist_task_history_best_effort(self, task: DataUpdateTask) -> None:
        persist = getattr(self, "persist_task_history", None)
        try:
            if callable(persist):
                persist(task)
                return
            fallback = getattr(self, "_persist_task_history", None)
            if callable(fallback):
                fallback(task)
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS:
            logger.debug("persist_task_history_best_effort_failed", exc_info=True)

    def _refresh_stock_behavior_after_stock_price_update(
        self,
        *,
        task: DataUpdateTask,
        today: str,
    ) -> JsonDict:
        from zservices.data.stock_behavior_runtime import ensure_stock_behavior_ready

        refresh_result = ensure_stock_behavior_ready(
            required_end_date=str(today),
            allow_refresh=True,
            refresh_reason="post_stock_price_update",
        )
        refresh_meta = _as_dict(refresh_result)
        if not refresh_meta:
            refresh_meta = {"status": "invalid_stock_behavior_refresh_result"}
        task.metadata["stock_behavior_refresh"] = refresh_meta
        status = str(refresh_meta.get("status") or "").strip()
        if status != "ready" or not bool(refresh_meta.get("success")):
            raise RuntimeError(
                f"stock_behavior not ready after stock price update for today={today}: {status or 'unknown'}"
            )
        return refresh_meta

    def _sync_trad_data_snapshot_after_stock_price_update(
        self,
        *,
        task: DataUpdateTask,
        today: str,
        strict: bool = True,
    ) -> JsonDict:
        from zservices.data.trad_data_snapshot_runtime import ensure_snapshot_ready

        sync_result = ensure_snapshot_ready(
            required_end_date=str(today),
            refresh_reason="post_stock_price_update",
            # The daily workflow owns the completed SSOT boundary.  Refresh
            # the research snapshot here so the scheduled research runner can
            # consume the same completed day without a manual CLI step.
            refresh_if_needed=True,
        )
        sync_meta = _as_dict(sync_result)
        if not sync_meta:
            sync_meta = {"status": "invalid_snapshot_sync_result"}
        status = str(sync_meta.get("status") or "").strip()
        is_ready = status in {"ready", "ready_after_refresh", "ready_after_wait"}
        sync_meta["blocking_scope"] = "daily_workflow_data_collection" if strict else "post_success_best_effort"
        sync_meta["non_blocking_for_downstream"] = not strict
        task.metadata["trad_data_snapshot_sync"] = sync_meta
        if strict and not is_ready:
            raise RuntimeError(
                f"trad_data snapshot not ready after stock price update for today={today}: {status or 'unknown'}"
            )
        return sync_meta

    def _schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update(
        self,
        *,
        task: DataUpdateTask,
        today: str,
    ) -> JsonDict:
        dispatch_meta: JsonDict = {
            "status": "scheduled",
            "blocking_scope": "post_success_best_effort",
            "non_blocking_for_downstream": True,
            "required_end_date": str(today),
            "refresh_reason": "post_stock_price_update",
        }
        task.metadata["trad_data_snapshot_sync_dispatch"] = dict(dispatch_meta)
        self._persist_task_history_best_effort(task)

        def _run() -> None:
            try:
                self._sync_trad_data_snapshot_after_stock_price_update(
                    task=task,
                    today=str(today),
                    strict=False,
                )
            except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
                task.metadata["trad_data_snapshot_sync"] = {
                    "status": "failed_non_blocking",
                    "blocking_scope": "post_success_best_effort",
                    "non_blocking_for_downstream": True,
                    "required_end_date": str(today),
                    "refresh_reason": "post_stock_price_update",
                    "error": f"{type(exc).__name__}:{exc}",
                }
            finally:
                self._persist_task_history_best_effort(task)

        try:
            threading.Thread(
                target=_run,
                daemon=True,
            ).start()
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
            dispatch_meta = {
                **dispatch_meta,
                "status": "thread_start_failed",
                "error": f"{type(exc).__name__}:{exc}",
            }
            task.metadata["trad_data_snapshot_sync_dispatch"] = dict(dispatch_meta)
            self._persist_task_history_best_effort(task)
        return dispatch_meta

    def _refresh_trad_data_asset_index_after_stock_price_update(
        self,
        *,
        task: DataUpdateTask,
        today: str,
    ) -> JsonDict:
        try:
            from zservices.data.trad_data_asset_index.index_service import (
                get_trad_data_asset_index_collection,
                upsert_trad_data_asset_index_for_trade_date,
            )

            client, collection = get_trad_data_asset_index_collection(server_selection_timeout_ms=1000)
            try:
                refresh_result = upsert_trad_data_asset_index_for_trade_date(
                    collection=collection,
                    trade_date=str(today),
                    unified_root=Path("trad_data") / "unified",
                    include_raw=True,
                    include_derived=True,
                )
            finally:
                cast(_Closeable, client).close()
            refresh_meta = _as_dict(refresh_result)
        except SCHEDULER_TRAD_DATA_ASSET_INDEX_REFRESH_EXCEPTIONS as exc:  # pragma: no cover - best-effort
            refresh_meta = {
                "status": "skipped",
                "trade_date": str(today).replace("-", ""),
                "upserted_count": 0,
                "indexed_files": 0,
                "error": f"{type(exc).__name__}:{exc}",
                "formal_consumer_changed": False,
            }
        task.metadata["trad_data_asset_index_refresh"] = refresh_meta
        return refresh_meta

    def _sync_trad_data_snapshot_after_trading_calendar_update(
        self,
        *,
        task: DataUpdateTask,
    ) -> JsonDict:
        from zservices.data.trad_data_snapshot_runtime import ensure_snapshot_ready

        sync_result = ensure_snapshot_ready(
            required_end_date=None,
            refresh_reason="post_trading_calendar_update",
            refresh_if_needed=False,
        )
        sync_meta = _as_dict(sync_result)
        if not sync_meta:
            sync_meta = {"status": "invalid_snapshot_sync_result"}
        task.metadata["trad_data_snapshot_sync"] = sync_meta
        return sync_meta

    def _schedule_margin_retry_request(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        trade_date: str,
        next_attempt: int,
        reason: str,
        trace_id: str | None,
    ) -> JsonDict:
        from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request

        retry_plan = self._resolve_margin_retry_plan(
            svc=svc,
            trade_date=str(trade_date),
            next_attempt=int(next_attempt),
        )
        not_before = str(retry_plan.get("not_before") or "").strip()
        if not not_before:
            return {
                "scheduled": False,
                "next_attempt": int(next_attempt),
                "reason": "trading_calendar_unavailable",
                "retry_reason": str(reason),
                "schedule_strategy": retry_plan.get("strategy"),
                "schedule_timezone": retry_plan.get("timezone"),
            }
        request_id = f"margin-retry-{str(trade_date).replace('-', '')}-attempt-{int(next_attempt)}"
        try:
            req = submit_task_request(
                request_type="data_download",
                payload={
                    "download_mode": "daily",
                    "data_types": [DataType.MARGIN.value],
                    "extra_metadata": {
                        "date": str(trade_date),
                        "margin_retry_attempt": int(next_attempt),
                        "margin_retry_reason": str(reason),
                        "margin_retry_parent_task_id": str(task.task_id),
                        "margin_retry_parent_trace_id": str(trace_id) if trace_id else None,
                    },
                },
                source="scheduler:margin_retry",
                request_id=request_id,
                not_before=not_before,
            )
        except FileExistsError:
            return {
                "scheduled": True,
                "next_attempt": int(next_attempt),
                "reason": str(reason),
                "request_id": request_id,
                "not_before": not_before,
                "status": "already_pending",
                "schedule_strategy": retry_plan.get("strategy"),
                "schedule_timezone": retry_plan.get("timezone"),
                "publish_ready_local_time": retry_plan.get("publish_ready_local_time"),
            }
        return {
            "scheduled": True,
            "next_attempt": int(next_attempt),
            "reason": str(reason),
            "request_id": str(req.get("request_id") or ""),
            "not_before": not_before,
            "delay_hours": retry_plan.get("delay_hours"),
            "schedule_strategy": retry_plan.get("strategy"),
            "schedule_timezone": retry_plan.get("timezone"),
            "publish_ready_local_time": retry_plan.get("publish_ready_local_time"),
        }

    def _resolve_margin_retry_plan(
        self,
        *,
        svc: _SchedulerDataDownloadServiceLike,
        trade_date: str,
        next_attempt: int,
    ) -> JsonDict:
        now_utc = datetime.now(timezone.utc)
        now_local = now_utc.astimezone(MARGIN_RETRY_TZ)
        publish_ready_local = self._resolve_margin_publish_ready_local(
            svc=svc,
            trade_date=str(trade_date),
        )
        if publish_ready_local is None:
            return {
                "not_before": None,
                "delay_hours": None,
                "strategy": "trading_calendar_unavailable",
                "timezone": "Asia/Shanghai",
                "publish_ready_local_time": None,
            }
        desired_local = publish_ready_local
        strategy = "next_trading_day_publish_window"
        if int(next_attempt) >= 2:
            desired_local = publish_ready_local + MARGIN_RETRY_SECOND_ATTEMPT_DELAY
            strategy = "publish_window_followup"
        scheduled_local = max(
            desired_local,
            now_local + MARGIN_RETRY_MIN_DELAY,
        )
        scheduled_utc = scheduled_local.astimezone(timezone.utc).replace(microsecond=0)
        delay_hours = round(
            max(
                0.0,
                (scheduled_utc - now_utc).total_seconds() / 3600.0,
            ),
            2,
        )
        return {
            "not_before": scheduled_utc.isoformat().replace("+00:00", "Z"),
            "delay_hours": delay_hours,
            "strategy": strategy,
            "timezone": "Asia/Shanghai",
            "publish_ready_local_time": desired_local.replace(microsecond=0).isoformat(),
        }

    def _resolve_margin_publish_ready_local(
        self,
        *,
        svc: _SchedulerDataDownloadServiceLike,
        trade_date: str,
    ) -> datetime | None:
        return resolve_margin_publish_ready_local(
            calendar=svc.calendar,
            trade_date=trade_date,
        )

    def _required_raw_snapshot_complete(self, day: str) -> tuple[bool, JsonDict]:
        ymd = str(day or "").replace("-", "")[:8]
        evidence: JsonDict = {
            "checked": False,
            "date": str(day),
            "yyyymmdd": ymd,
        }
        if len(ymd) != 8 or not ymd.isdigit():
            evidence["reason"] = "invalid_date"
            return False, evidence
        try:
            from zservices.preflight.raw_snapshot_coverage_audit_service import (
                generate_raw_snapshot_coverage_audit_report,
            )

            rep = generate_raw_snapshot_coverage_audit_report(
                end_day=ymd,
                lookback_years=0.01,
                write=False,
            )
            summ = _as_dict(rep.get("summary"))
            latest_expected = str(summ.get("latest_expected_open_day") or "")
            missing_latest = _int_or_default(
                summ.get("missing_required_latest_expected_total"),
                1,
            )
            complete = (
                str(rep.get("status") or "") == "success"
                and latest_expected == ymd
                and missing_latest == 0
            )
            evidence.update(
                {
                    "checked": True,
                    "status": str(rep.get("status") or ""),
                    "latest_expected_open_day": latest_expected,
                    "missing_required_latest_expected_total": missing_latest,
                    "datasets_missing_latest_expected": _string_list(
                        summ.get("datasets_missing_latest_expected")
                    ),
                    "complete": bool(complete),
                }
            )
            return bool(complete), evidence
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
            evidence.update({"checked": True, "error": str(exc), "complete": False})
            return False, evidence

    def _context_trace_id(self, context: TaskContext) -> object | None:
        try:
            return getattr(context, "metadata", {}).get("trace_id")
        except SCHEDULER_TRACE_ID_EXCEPTIONS:
            return None

    def _handle_global_snapshot_download_mode(
        self,
        *,
        task: DataUpdateTask,
        context: TaskContext,
        svc: _SchedulerDataDownloadServiceLike,
        mode: str,
    ) -> None:
        _ensure_scheduler_write_download_env()

        data_types_raw = task.metadata.get("data_types")
        if mode == "sector_snapshot" and (not isinstance(data_types_raw, list) or not data_types_raw):
            data_types_raw = [DataType.THS_INDEX.value, DataType.THS_MEMBER.value]

        selected_types = _parse_scheduler_data_types(data_types_raw, mode_label="global_snapshot")
        if selected_types is None:
            raise ValueError("global_snapshot requires metadata.data_types (list[str])")
        if not selected_types:
            raise ValueError("global_snapshot has no valid data types")

        years = _float_or_default(task.metadata.get("years"), 0.01)
        if years <= 0:
            years = 0.01

        trace_id = self._context_trace_id(context)
        result = svc.download_initial_data(years=years, data_types=selected_types)

        _metadata_section(task, "data_collection").update(
            {
                "mode": mode,
                "years": years,
                "selected_data_types": [dt.value for dt in selected_types],
                "status": result.get("status"),
                "global_results": result.get("global_results"),
                "trace_id": trace_id,
            }
        )

        if result.get("status") != "success":
            raise RuntimeError(f"global_snapshot failed: {result.get('error') or 'unknown'}")

    def _handle_initial_download_mode(
        self,
        *,
        task: DataUpdateTask,
        context: TaskContext,
        svc: _SchedulerDataDownloadServiceLike,
        mode: str,
    ) -> None:
        task.max_retries = 0
        _ensure_scheduler_write_download_env()

        years = _float_or_default(task.metadata.get("years"), 3.0)
        if years <= 0:
            raise ValueError("years must be positive for initial_download")

        data_types_raw = task.metadata.get("data_types")
        selected_types = _parse_scheduler_data_types(data_types_raw, mode_label="initial_download")
        trace_id = self._context_trace_id(context)

        def _progress(current: int, total: int, current_date: str) -> None:
            _metadata_section(task, "initial_download").update(
                {
                    "mode": mode,
                    "years": years,
                    "current": int(current),
                    "total": int(total),
                    "current_date": str(current_date),
                    "trace_id": trace_id,
                }
            )

        if selected_types is not None:
            result = svc.download_initial_data(
                years=years,
                data_types=selected_types,
                progress_callback=_progress,
            )
        else:
            result = svc.download_initial_data(
                years=years,
                progress_callback=_progress,
            )
        _metadata_section(task, "data_collection").update(
            {
                "mode": mode,
                "years": years,
                "selected_data_types": [dt.value for dt in selected_types]
                if selected_types
                else None,
                "status": result.get("status"),
                "total_days": result.get("total_days"),
                "success_days": result.get("success_days"),
                "failed_days": result.get("failed_days"),
                "global_results": result.get("global_results"),
                "trace_id": trace_id,
            }
        )

        if result.get("status") != "success":
            raise RuntimeError(
                f"initial_download failed: {result.get('error') or 'unknown'}"
            )

    def _handle_required_snapshot_repair(
        self, *, task: DataUpdateTask, svc: _SchedulerDataDownloadServiceLike
    ) -> None:
        # The health coordinator owns the bounded request retries.
        task.max_retries = 0
        date = str(task.metadata.get("date") or "")
        max_days = task.metadata.get("max_repair_days")
        if isinstance(max_days, bool) or not isinstance(max_days, int) or not 1 <= max_days <= 5:
            raise ValueError("invalid_required_snapshot_repair_max_days")
        if not bool(svc.calendar.is_trading_day(date)):
            raise ValueError("required_snapshot_repair_requires_open_day")
        _ensure_scheduler_write_download_env()
        task.check_timeout()
        resume = task.metadata.get("required_snapshot_repair_plan")

        def record_plan(rows: JsonRows) -> None:
            task.check_timeout()
            task.metadata["required_snapshot_repair_plan"] = rows
            persist = getattr(self, "persist_task_history", None)
            if not callable(persist):
                raise RuntimeError("required_snapshot_repair_history_unavailable")
            persist(task, strict=True)

        repair = svc.repair_recent_required_open_day_snapshot_gaps(
            end_date=date,
            lookback_years=0.2,
            max_repair_days=max_days,
            force=False,
            trace_id=str(task.metadata.get("request_id") or task.task_id),
            write_alerts=True,
            check_cancelled=task.check_timeout,
            resume_plan=_as_rows(resume) if isinstance(resume, list) else None,
            record_plan=record_plan,
        )
        task.check_timeout()
        task.metadata["required_open_day_snapshot_gap_repair"] = repair
        publication = _as_dict(repair.get("ssot_write"))
        published_or_retained = publication.get("ok") is True or publication.get("status") == "skipped_older_as_of"
        if (
            repair.get("status") != "success"
            or repair.get("end_day") != date.replace("-", "")
            or not published_or_retained
        ):
            raise RuntimeError(f"required_snapshot_repair_unverified:{repair.get('error') or repair.get('status')}")

    def _handle_quarterly_repair_mode(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        mode: str,
    ) -> None:
        """修复单个过期季报，结果不足时由 core 保留旧 SSOT。"""
        _ensure_scheduler_write_download_env()
        period = str(task.metadata.get("period") or "").replace("-", "").strip()
        if len(period) != 8 or not period.isdigit():
            raise ValueError("quarterly_repair requires period YYYYMMDD")
        result = svc.facade.service.core.repair_period_snapshot(
            data_type=DataType.FINA_INDICATOR,
            period=period,
            min_coverage_ratio=0.20,
        )
        _metadata_section(task, "quarterly_repair").update(
            {
                "mode": mode,
                "data_type": DataType.FINA_INDICATOR.value,
                "period": period,
                "status": getattr(getattr(result, "status", None), "value", None),
                "error": getattr(result, "error_message", None),
                "result": getattr(result, "metadata", None),
            }
        )
        if str(getattr(getattr(result, "status", None), "value", "")) != "completed":
            error_message = str(getattr(result, "error_message", None) or "unknown")
            if error_message in NON_RETRYABLE_QUARTERLY_REPAIR_ERRORS:
                task.max_retries = 0
                _metadata_section(task, "quarterly_repair").update(
                    {
                        "retryable": False,
                        "retry_blocked_reason": "deterministic_provider_response_conflict",
                    }
                )
            raise RuntimeError(
                f"quarterly_repair failed: {error_message}"
            )

    def _handle_weekly_redownload_mode(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        mode: str,
        daily_update_data_types: list[DataType],
    ) -> None:
        _ensure_scheduler_write_download_env()
        lookback = _int_or_default(
            task.metadata.get("weekly_lookback_trading_days"),
            5,
        )
        if lookback <= 0:
            raise ValueError("weekly_lookback_trading_days must be positive")

        today = datetime.now().strftime("%Y-%m-%d")
        start = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        trading_days = svc.calendar.get_trading_dates(start, today)
        last_days = trading_days[-lookback:] if len(trading_days) >= lookback else trading_days
        if not last_days:
            raise RuntimeError("no trading days found for weekly_redownload")

        weekly_results: JsonRows = []
        ok = 0
        failed_days: list[str] = []
        for day in last_days:
            result = svc.download_single_day(
                date=day,
                data_types=daily_update_data_types,
                force=True,
                post_process_symbol=True,
            )
            result_meta = _as_dict(result)
            weekly_results.append(result_meta)
            if _download_day_completed(result_meta):
                ok += 1
            else:
                failed_days.append(str(day))

        _metadata_section(task, "data_collection").update(
            {
                "mode": mode,
                "lookback_trading_days": lookback,
                "trading_days": last_days,
                "success": ok == len(last_days),
                "success_days": ok,
                "total_days": len(last_days),
            }
        )
        if failed_days:
            raise RuntimeError(
                "weekly_redownload_incomplete: failed_days=" + ",".join(failed_days)
            )

    def _resolve_previous_trading_days(
        self,
        *,
        svc: _SchedulerDataDownloadServiceLike,
        today: str,
    ) -> tuple[str | None, str | None, list[str]]:
        try:
            start = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=30)).strftime(
                "%Y-%m-%d"
            )
            trading_days = svc.calendar.get_trading_dates(start, today)
            prev_candidates = [day for day in trading_days if isinstance(day, str) and day < today]
            prev_day = prev_candidates[-1] if prev_candidates else None
            prev2_day = prev_candidates[-2] if len(prev_candidates) >= 2 else None
            return prev_day, prev2_day, prev_candidates
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS:
            return None, None, []

    def _run_auto_weekly_redownload_if_needed(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        prev_day: str | None,
        prev2_day: str | None,
        prev_candidates: list[str],
        daily_update_data_types: list[DataType],
    ) -> JsonDict:
        auto_weekly: JsonDict = {"attempted": False}
        already = (
            isinstance(task.metadata.get("data_collection"), dict)
            and isinstance(_metadata_section(task, "data_collection").get("auto_weekly_redownload"), dict)
            and bool(_as_dict(_metadata_section(task, "data_collection").get("auto_weekly_redownload")).get("attempted"))
        )
        if already or not (isinstance(prev_day, str) and prev_day and isinstance(prev2_day, str) and prev2_day):
            return auto_weekly
        try:
            from zservices.data.download_status_manager import DownloadStatusManager

            status_mgr = DownloadStatusManager()
            raw_snapshot_coverage_overrides: dict[str, JsonDict] = {}

            def _is_incomplete(day: str) -> bool:
                st = status_mgr.get_today_status(day)
                if not isinstance(st, dict) or not st:
                    return True
                failed = _int_or_default(st.get("failed_types"), 0) > 0
                status_value = st.get("status")
                unfinished = isinstance(status_value, str) and status_value != "completed"
                if not failed and not unfinished:
                    return False
                raw_complete, raw_evidence = self._required_raw_snapshot_complete(day)
                raw_snapshot_coverage_overrides[str(day)] = raw_evidence
                return not raw_complete

            p1_bad = _is_incomplete(prev_day)
            p2_bad = _is_incomplete(prev2_day)
            auto_weekly.update(
                {
                    "prev_day": prev_day,
                    "prev2_day": prev2_day,
                    "prev_day_incomplete": bool(p1_bad),
                    "prev2_day_incomplete": bool(p2_bad),
                    "raw_snapshot_coverage_overrides": dict(raw_snapshot_coverage_overrides),
                }
            )
            if bool(p1_bad) and bool(p2_bad):
                lookback = 5
                days = prev_candidates[-lookback:] if prev_candidates else []
                ok = 0
                results: JsonRows = []
                for day in days:
                    task.check_timeout()
                    rr = svc.download_single_day(
                        date=day,
                        data_types=daily_update_data_types,
                        force=True,
                        post_process_symbol=True,
                        check_cancelled=task.check_timeout,
                    )
                    rr_meta = _as_dict(rr)
                    results.append(rr_meta)
                    if _download_day_completed(rr_meta):
                        ok += 1
                auto_weekly.update(
                    {
                        "attempted": True,
                        "lookback_trading_days": lookback,
                        "trading_days": list(days),
                        "success": ok == len(days),
                        "success_days": ok,
                        "total_days": len(days),
                        "results": results,
                        "reason": "two_consecutive_incomplete_trading_days",
                    }
                )
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - best-effort fallback
            task.check_timeout()
            auto_weekly.update({"attempted": True, "success": False, "error": str(exc)})
        return auto_weekly

    def _run_previous_day_retry_if_needed(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        prev_day: str | None,
        auto_weekly: JsonDict,
        daily_update_data_types: list[DataType],
    ) -> JsonDict:
        prev_retry: JsonDict = {"attempted": False}
        if bool(auto_weekly.get("attempted")) and bool(auto_weekly.get("success")):
            prev_retry.update(
                {"attempted": False, "skipped": True, "reason": "auto_weekly_redownload"}
            )
            return prev_retry
        if not (isinstance(prev_day, str) and prev_day):
            return prev_retry
        try:
            from zservices.data.download_status_manager import DownloadStatusManager

            status_mgr = DownloadStatusManager()
            st = status_mgr.get_today_status(prev_day)
            prev_failed = True
            if isinstance(st, dict):
                failed_types = _int_or_default(st.get("failed_types"), 0) > 0
                status_value = st.get("status")
                unfinished = isinstance(status_value, str) and status_value != "completed"
                prev_failed = failed_types or unfinished
            raw_complete = False
            raw_evidence: JsonDict = {"checked": False}
            if bool(prev_failed):
                raw_complete, raw_evidence = self._required_raw_snapshot_complete(prev_day)
                if raw_complete:
                    prev_failed = False

            prev_retry.update(
                {
                    "date": prev_day,
                    "previous_failed": bool(prev_failed),
                    "raw_snapshot_coverage": raw_evidence,
                    "previous_failed_status_overridden_by_raw_coverage": bool(raw_complete),
                }
            )
            if bool(prev_failed):
                task.check_timeout()
                r_prev = svc.download_single_day(
                    date=prev_day,
                    data_types=daily_update_data_types,
                    force=True,
                    post_process_symbol=True,
                    check_cancelled=task.check_timeout,
                )
                prev_retry.update(
                    {
                        "attempted": True,
                        "result": r_prev,
                        "success": bool(_download_day_completed(_as_dict(r_prev))),
                    }
                )
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - depends on persistence state
            task.check_timeout()
            prev_retry.update({"date": prev_day, "error": str(exc)})
        return prev_retry

    def _apply_margin_retry_policy(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        result: object,
        today: str,
        trace_id: object | None,
        targeted_daily_retry: bool,
        margin_retry_attempt: int,
        blocking_failed_rows: JsonRows,
        selected_daily_type_values: set[str],
        day_ok: bool,
    ) -> tuple[bool, JsonDict]:
        margin_retry: JsonDict = {
            "scheduled": False,
            "attempt": int(margin_retry_attempt),
            "selected_data_types": sorted(selected_daily_type_values),
        }
        retryable_margin_failure = _find_retryable_margin_failure(result)
        if retryable_margin_failure is None:
            return day_ok, margin_retry
        margin_error = str(retryable_margin_failure.get("error") or "").strip().lower()
        if "margin_snapshot_trade_date_mismatch:" in margin_error:
            retry_reason = "margin_snapshot_trade_date_mismatch"
        elif "incomplete exchange coverage" in margin_error:
            retry_reason = "margin_exchange_coverage_partial"
        else:
            retry_reason = "empty_provider_result"
        if not targeted_daily_retry or margin_retry_attempt < 2:
            retry = self._schedule_margin_retry_request(
                task=task,
                svc=svc,
                trade_date=str(today),
                next_attempt=int(margin_retry_attempt) + 1 if targeted_daily_retry else 1,
                reason=f"{retry_reason}_{'followup' if targeted_daily_retry else 'initial'}",
                trace_id=str(trace_id) if trace_id else None,
            )
            # A deferred margin failure cannot hide other required failures.
            # Targeted repairs are successful only when their retry is queued.
            if targeted_daily_retry:
                day_ok = bool(retry.get("scheduled")) and not any(
                    str(row.get("data_type") or "").strip().lower() != DataType.MARGIN.value
                    for row in blocking_failed_rows
                )
            return day_ok, retry
        margin_retry.update(
            {
                "reason": "retry_limit_exhausted",
                "last_error": str(retryable_margin_failure.get("error") or ""),
            }
        )
        return day_ok, margin_retry

    def _run_daily_snapshot_repairs(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        today: str,
        trace_id: object | None,
        targeted_daily_retry: bool,
        selected_daily_type_values: set[str],
    ) -> bool:
        # Margin-only follow-ups are deliberately isolated from the regular
        # snapshot repair chain.  Other targeted retries (for example a
        # missing cyq_perf snapshot) must still re-run the required checks.
        margin_only_retry = targeted_daily_retry and selected_daily_type_values <= {
            DataType.MARGIN.value
        }
        if margin_only_retry:
            task.metadata["stock_daily_snapshot_gap_repair"] = {
                "status": "skipped",
                "reason": "targeted_daily_retry",
            }
            task.metadata["required_open_day_snapshot_gap_repair"] = {
                "status": "skipped",
                "reason": "targeted_daily_retry",
            }
            return True

        workflow_collection = bool(task.metadata.get("workflow_id"))
        stock_snapshot_ok = True
        task.check_timeout()
        try:
            lookback_td = _int_or_default(task.metadata.get("auto_repair_stock_daily_lookback_trading_days"), 10)
            if workflow_collection:
                lookback_td = min(lookback_td, 1)
            max_repair = _int_or_default(task.metadata.get("auto_repair_stock_daily_max_repair_days"), 5)
            enabled = task.metadata.get("auto_repair_stock_daily_enabled")
            enabled = True if enabled is None else bool(enabled)
            gap_diag = svc.repair_recent_stock_daily_snapshot_gaps(
                end_date=str(today),
                lookback_trading_days=int(lookback_td),
                max_repair_days=int(max_repair) if enabled else 0,
                force=False,
                trace_id=str(trace_id) if trace_id else None,
                write_alerts=True,
                check_cancelled=task.check_timeout,
            )
            task.metadata["stock_daily_snapshot_gap_repair"] = gap_diag
            if enabled and str(today) in _string_set(_as_dict(gap_diag).get("still_missing_after")):
                stock_snapshot_ok = False
                raise RuntimeError(f"stock_daily snapshot still missing for today={today}")
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
            task.metadata["stock_daily_snapshot_gap_repair"] = {"status": "failed", "error": str(exc)}

        task.check_timeout()
        required_repair_setting = task.metadata.get("auto_repair_required_open_day_enabled")
        required_repair_enabled = True if required_repair_setting is None else bool(required_repair_setting)
        try:
            max_repair = _int_or_default(task.metadata.get("auto_repair_required_open_day_max_repair_days"), 3)
            lookback_years = _float_or_default(task.metadata.get("auto_repair_required_open_day_lookback_years"), 0.2)
            req_diag = svc.repair_recent_required_open_day_snapshot_gaps(
                end_date=str(today),
                lookback_years=float(lookback_years),
                max_repair_days=int(max_repair) if required_repair_enabled else 0,
                force=False,
                trace_id=str(trace_id) if trace_id else None,
                write_alerts=True,
                check_cancelled=task.check_timeout,
                end_day_only=workflow_collection,
            )
            task.metadata["required_open_day_snapshot_gap_repair"] = req_diag
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
            req_diag = {"status": "failed", "error": str(exc)}
            task.metadata["required_open_day_snapshot_gap_repair"] = req_diag
        task.check_timeout()
        if required_repair_enabled:
            miss_keys = _string_set(req_diag.get("missing_required_end_day_keys"))
            if req_diag.get("status") == "failed" or miss_keys:
                return False
        return stock_snapshot_ok

    def _refresh_quarterly_snapshot_best_effort(
        self,
        *,
        task: DataUpdateTask,
        svc: _SchedulerDataDownloadServiceLike,
        today: str,
        targeted_daily_retry: bool,
        selected_daily_type_values: set[str],
    ) -> None:
        margin_only_retry = targeted_daily_retry and selected_daily_type_values <= {
            DataType.MARGIN.value
        }
        if margin_only_retry:
            task.metadata["quarterly_refresh"] = {
                "status": "skipped",
                "reason": "targeted_daily_retry",
            }
            return
        try:
            dt0 = datetime.strptime(today, "%Y-%m-%d")
            q_ends = [
                datetime(dt0.year, 3, 31),
                datetime(dt0.year, 6, 30),
                datetime(dt0.year, 9, 30),
                datetime(dt0.year, 12, 31),
            ]
            last_q = max([day for day in q_ends if day <= dt0] or [datetime(dt0.year - 1, 12, 31)])
            period = last_q.strftime("%Y%m%d")
            previous = _as_dict(task.metadata.get("quarterly_refresh"))
            task_day = str(task.metadata.get("date") or "").strip().replace("-", "")
            if (
                targeted_daily_retry
                and task_day == dt0.strftime("%Y%m%d")
                and previous.get("data_type") == DataType.FINA_INDICATOR.value
                and previous.get("period") == period
                and previous.get("status") == "completed"
                and previous.get("error") in (None, "")
            ):
                return
            q_res = svc.facade.service.core.download_period_snapshot(
                data_type=DataType.FINA_INDICATOR,
                period=period,
                force=False,
            )
            _metadata_section(task, "quarterly_refresh").update(
                {
                    "data_type": DataType.FINA_INDICATOR.value,
                    "period": period,
                    "status": getattr(getattr(q_res, "status", None), "value", None),
                    "error": getattr(q_res, "error_message", None),
                }
            )
        except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - best-effort
            _metadata_section(task, "quarterly_refresh").update({"error": str(exc)})

    def _handle_stock_price_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        logger.info("处理股票价格更新任务: %s", task.task_id)
        # Failure lists describe the current download attempt only.  Clear
        # stale values before any preflight/provider work so a retry that fails
        # earlier cannot accidentally reuse an older targeted scope.
        current_data_collection = _metadata_section(task, "data_collection")
        current_data_collection.pop("blocking_failed_types", None)
        current_data_collection.pop("non_blocking_failed_types", None)
        # Align scheduler download behavior with UI button flow:
        # - daily_workflow.data_collection: download today (incremental)
        # - weekly_redownload: force re-download last N trading days
        try:
            from config.data_download_config import (
                DAILY_UPDATE_DATA_TYPES,
                DAILY_UPDATE_NON_BLOCKING_DATA_TYPES,
                is_full_daily_download_scope,
            )
            raw_mode = task.metadata.get("download_mode", "daily")
            mode = str(raw_mode).strip()
            if mode not in SCHEDULER_DATA_DOWNLOAD_MODES:
                raise ValueError(f"unsupported scheduler download_mode: {mode or '(empty)'}")
            svc = _get_data_download_web_service()

            # Global-versioned snapshot archival (non-trading-day safe).
            # Rationale (人话): ths_index/ths_member 是 global_versioned，文件名按“下载当天版本”落盘，
            # 不应被“是否交易日”拦住。该模式用于 weekly 归档，降低历史 as_of 回放时取不到 <= 快照的概率。
            if mode in ("sector_snapshot", "global_snapshot"):
                self._handle_global_snapshot_download_mode(
                    task=task,
                    context=context,
                    svc=svc,
                    mode=mode,
                )
                return

            # 初始下载（后台任务）：复用与 UI 按钮一致的 download_initial_data，
            # 但运行在 DataUpdateScheduler 的线程池中，页面切换/脚本 rerun 不会中断。
            if mode == "initial_download":
                self._handle_initial_download_mode(
                    task=task,
                    context=context,
                    svc=svc,
                    mode=mode,
                )
                return

            if mode == "required_snapshot_repair":
                self._handle_required_snapshot_repair(task=task, svc=svc)
                return

            if mode == "quarterly_repair":
                self._handle_quarterly_repair_mode(
                    task=task,
                    svc=svc,
                    mode=mode,
                )
                return

            if mode == "weekly_redownload":
                selected_weekly_types = (
                    _parse_scheduler_data_types(
                        task.metadata.get("data_types"),
                        mode_label="weekly_redownload",
                    )
                    or list(DAILY_UPDATE_DATA_TYPES)
                )
                self._handle_weekly_redownload_mode(
                    task=task,
                    svc=svc,
                    mode=mode,
                    daily_update_data_types=selected_weekly_types,
                )
                return

            # Default: daily (today incremental)
            selected_daily_types = (
                _parse_scheduler_data_types(task.metadata.get("data_types"), mode_label="daily")
                or list(DAILY_UPDATE_DATA_TYPES)
            )
            selected_daily_type_values = {dt.value for dt in selected_daily_types}
            default_daily_type_values = {dt.value for dt in DAILY_UPDATE_DATA_TYPES}
            original_retry_types = current_data_collection.get("retry_original_data_types")
            original_retry_values = _string_set(original_retry_types) if isinstance(original_retry_types, list) else set()
            retry_from_full_scope = is_full_daily_download_scope(original_retry_values, default_daily_type_values)
            # A narrowed legacy retry can match the new default list exactly.
            targeted_daily_retry = (
                not is_full_daily_download_scope(selected_daily_type_values, default_daily_type_values)
                or (retry_from_full_scope and selected_daily_type_values < original_retry_values)
            )
            request_id = task.metadata.get("request_id")
            standalone_targeted_request = (
                targeted_daily_retry
                and isinstance(request_id, str)
                and bool(request_id.strip())
                and not task.metadata.get("workflow_id")
                and not retry_from_full_scope
            )
            non_blocking_daily_type_values = (
                {dt.value for dt in DAILY_UPDATE_NON_BLOCKING_DATA_TYPES}
                if not targeted_daily_retry
                else set()
            )
            margin_retry_attempt = _int_or_default(task.metadata.get("margin_retry_attempt"), 0)
            force_download = bool(task.metadata.get("force_download", False))
            today_raw = task.metadata.get("date")
            today = (
                str(today_raw).strip()
                if isinstance(today_raw, str) and str(today_raw).strip()
                else datetime.now().strftime("%Y-%m-%d")
            )
            # Requests may come from metadata/AI health checks in compact
            # YYYYMMDD form.  Normalize before calendar checks and provider
            # calls so a valid trading day is never mistaken for a weekend.
            compact_today = today.replace("-", "")
            if len(compact_today) == 8 and compact_today.isdigit():
                today = (
                    f"{compact_today[:4]}-{compact_today[4:6]}-{compact_today[6:8]}"
                )

            # Non-trading day: skip (do not count as failure). This avoids noisy
            # "snapshot file not found" failures for weekends/holidays.
            if not bool(svc.calendar.is_trading_day(today)):
                _metadata_section(task, "data_collection").update(
                    {
                        "mode": mode,
                        "date": today,
                        "skipped": True,
                        "reason": "non_trading_day",
                        "success": True,
                    }
                )
                task.metadata["skip_downstream"] = True
                return

            _ensure_scheduler_write_download_env()

            if not targeted_daily_retry and not task.metadata.get("workflow_id"):
                prev_day, prev2_day, prev_candidates = self._resolve_previous_trading_days(
                    svc=svc,
                    today=str(today),
                )
                auto_weekly = self._run_auto_weekly_redownload_if_needed(
                    task=task,
                    svc=svc,
                    prev_day=prev_day,
                    prev2_day=prev2_day,
                    prev_candidates=prev_candidates,
                    daily_update_data_types=DAILY_UPDATE_DATA_TYPES,
                )
                task.check_timeout()
                prev_retry = self._run_previous_day_retry_if_needed(
                    task=task,
                    svc=svc,
                    prev_day=prev_day,
                    auto_weekly=auto_weekly,
                    daily_update_data_types=DAILY_UPDATE_DATA_TYPES,
                )
            else:
                skip_reason = "targeted_daily_retry" if targeted_daily_retry else "daily_workflow_exact_date"
                prev_retry = {"attempted": False, "skipped": True, "reason": skip_reason}
                auto_weekly = {"attempted": False, "skipped": True, "reason": skip_reason}

            _metadata_section(task, "data_collection")["auto_weekly_redownload"] = dict(auto_weekly)

            task.check_timeout()
            if standalone_targeted_request:
                r = svc.download_single_day(
                    date=today,
                    data_types=selected_daily_types,
                    force=force_download,
                    post_process_symbol=True,
                    post_process_daily=False,
                    check_cancelled=task.check_timeout,
                )
            elif retry_from_full_scope and selected_daily_type_values < original_retry_values:
                r = svc.download_single_day(
                    date=today,
                    data_types=selected_daily_types,
                    force=force_download,
                    post_process_symbol=True,
                    retry_original_data_types=_parse_scheduler_data_types(original_retry_types, mode_label="daily retry"),
                    check_cancelled=task.check_timeout,
                )
            else:
                r = svc.download_single_day(
                    date=today,
                    data_types=selected_daily_types,
                    force=force_download,
                    post_process_symbol=True,
                    check_cancelled=task.check_timeout,
                )
            task.check_timeout()
            failed_rows = _extract_failed_rows(r)
            blocking_failed_rows = _blocking_failed_rows(
                failed_rows,
                non_blocking_values=non_blocking_daily_type_values,
            )
            day_ok = not blocking_failed_rows
            trace_id = self._context_trace_id(context)
            day_ok, margin_retry = self._apply_margin_retry_policy(
                task=task,
                svc=svc,
                result=r,
                today=str(today),
                trace_id=trace_id,
                targeted_daily_retry=targeted_daily_retry,
                margin_retry_attempt=margin_retry_attempt,
                blocking_failed_rows=blocking_failed_rows,
                selected_daily_type_values=selected_daily_type_values,
                day_ok=day_ok,
            )
            if standalone_targeted_request:
                for section in (
                    "stock_daily_snapshot_gap_repair",
                    "required_open_day_snapshot_gap_repair",
                    "quarterly_refresh",
                ):
                    task.metadata[section] = {"status": "skipped", "reason": "standalone_targeted_request"}
            else:
                repairs_ok = self._run_daily_snapshot_repairs(
                    task=task,
                    svc=svc,
                    today=str(today),
                    trace_id=trace_id,
                    targeted_daily_retry=targeted_daily_retry,
                    selected_daily_type_values=selected_daily_type_values,
                )
                if task.metadata.get("workflow_id") and blocking_failed_rows:
                    blocking_failed_rows = _unrepaired_daily_download_failures(
                        blocking_failed_rows, today=today,
                        repair=_as_dict(task.metadata.get("required_open_day_snapshot_gap_repair")),
                    )
                day_ok = repairs_ok and (day_ok or not blocking_failed_rows)
                self._refresh_quarterly_snapshot_best_effort(
                    task=task,
                    svc=svc,
                    today=str(today),
                    targeted_daily_retry=targeted_daily_retry,
                    selected_daily_type_values=selected_daily_type_values,
                )

            _metadata_section(task, "data_collection").update(
                {
                    "mode": mode,
                    "date": today,
                    # A queued margin follow-up can complete the task with data still missing.
                    "success": day_ok and not blocking_failed_rows,
                    "skipped": False,
                    "prev_trading_day_retry": prev_retry,
                    "auto_weekly_redownload": auto_weekly,
                    "selected_data_types": sorted(selected_daily_type_values),
                    "targeted_daily_retry": bool(targeted_daily_retry),
                    "force_download": bool(force_download),
                    "margin_delayed_retry": margin_retry,
                    "non_blocking_failed_types": [
                        str(row.get("data_type") or "")
                        for row in failed_rows
                        if str(row.get("data_type") or "").strip().lower()
                        in non_blocking_daily_type_values
                    ],
                    "blocking_failed_types": [
                        str(row.get("data_type") or "")
                        for row in blocking_failed_rows
                    ],
                }
            )
            task.metadata["margin_delayed_retry"] = dict(margin_retry)
            if not bool(day_ok):
                failed_preview = [
                    {
                        "data_type": str(row.get("data_type") or ""),
                        "error": str(row.get("error") or ""),
                    }
                    for row in blocking_failed_rows[:5]
                    if isinstance(row, dict)
                ]
                required_repair = _as_dict(task.metadata.get("required_open_day_snapshot_gap_repair"))
                required_error = required_repair.get("error")
                required_missing = _string_set(required_repair.get("missing_required_end_day_keys"))
                required_details = ""
                if required_error or required_missing:
                    required_details = f"; required_snapshot_repair={required_error or sorted(required_missing)}"
                raise RuntimeError(
                    "daily_data_collection_incomplete:"
                    f" date={today}; failed_types={len(blocking_failed_rows)}; preview={failed_preview}{required_details}"
                )
            margin_only_retry = targeted_daily_retry and selected_daily_type_values <= {
                DataType.MARGIN.value
            }
            if bool(day_ok) and not margin_only_retry and not standalone_targeted_request:
                task.check_timeout()
                self._refresh_stock_behavior_after_stock_price_update(
                    task=task,
                    today=str(today),
                )
                task.check_timeout()
                def _post_success() -> None:
                    self._schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update(
                        task=task,
                        today=str(today),
                    )
                    self._refresh_trad_data_asset_index_after_stock_price_update(
                        task=task,
                        today=str(today),
                    )
                    self._persist_task_history_best_effort(task)

                # Keep this handoff in memory; only the runner may confirm completion.
                context.metadata["stock_price_post_success"] = _post_success
        except (
            ImportError,
            OSError,
            TypeError,
            ValueError,
            AttributeError,
            RuntimeError,
        ) as e:  # pragma: no cover - depends on external services
            logger.error("STOCK_PRICE download failed: %s", e, exc_info=True)
            if not task.timed_out:
                task.error_message = str(e)
            raise

    def _handle_stock_basic_refresh(self, task: DataUpdateTask, context: TaskContext) -> None:
        """股票基本信息刷新任务（交易日收盘后日更归档）。"""
        logger.info("处理股票基本信息刷新任务: %s", task.task_id)
        try:
            from share.types import DataType
            from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
            from zservices.data.gap_analysis_service import get_gap_analysis_service

            task.check_timeout()
            core = UnifiedDataDownloadCore(gap_analysis_service=get_gap_analysis_service())
            result = core.download_global_versioned(DataType.STOCK_BASIC, force=True, check_cancelled=task.check_timeout)
            task.check_timeout()
            namechange_result = core.download_global_versioned(
                DataType.STOCK_NAMECHANGE, force=True, check_cancelled=task.check_timeout
            )
            task.check_timeout()

            meta = getattr(result, "metadata", None) or {}
            if not isinstance(meta, dict):
                meta = {}
            namechange_meta = getattr(namechange_result, "metadata", None) or {}
            if not isinstance(namechange_meta, dict):
                namechange_meta = {}

            _metadata_section(task, "stock_basic_refresh").update(
                {
                    "status": getattr(getattr(result, "status", None), "value", None),
                    "duration_seconds": getattr(result, "duration_seconds", None),
                    "relative_path": meta.get("relative_path"),
                    "file_path": meta.get("file_path"),
                    "record_count": meta.get("record_count"),
                    "namechange_status": getattr(getattr(namechange_result, "status", None), "value", None),
                    "namechange_record_count": namechange_meta.get("record_count"),
                }
            )
            result_status = str(getattr(getattr(result, "status", None), "value", ""))
            namechange_status = str(
                getattr(getattr(namechange_result, "status", None), "value", "")
            )
            if result_status != "completed" or namechange_status != "completed":
                failed_parts = []
                if result_status != "completed":
                    failed_parts.append(
                        f"stock_basic={result_status or 'unknown'}"
                        f":{getattr(result, 'error_message', None) or 'unknown'}"
                    )
                if namechange_status != "completed":
                    failed_parts.append(
                        f"stock_namechange={namechange_status or 'unknown'}"
                        f":{getattr(namechange_result, 'error_message', None) or 'unknown'}"
                    )
                raise RuntimeError(
                    "stock_basic_refresh_incomplete: " + "; ".join(failed_parts)
                )
        except (
            ImportError,
            OSError,
            TypeError,
            ValueError,
            AttributeError,
            RuntimeError,
        ) as e:  # pragma: no cover - depends on external services
            logger.error("STOCK_BASIC refresh failed: %s", e, exc_info=True)
            task.error_message = str(e)
            raise

    def _handle_share_capital_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        """保留旧任务类型，但不把空操作报告为完成。

        说明：
        - 股本（share_capital）数据已纳入统一“最近 N 天覆盖式下载”主线，默认由
          daily_workflow 等统一任务负责维护；
        - 为避免“第二路真相源”，默认调度配置中已移除 share_capital_update
          定时任务；
        - 本 handler 仅用于兼容可能存在的手工/脚本触发场景，不再推荐作为独立调度路径。
        """
        _mark_retired_data_task_skipped(
            task,
            reason="share_capital_is_managed_by_unified_daily_download",
        )

    def _handle_news_data_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        logger.info("处理新闻数据更新任务: %s", task.task_id)
        # NEWS/POLICY is out of scope for the current downloader contract.
        # Keep the legacy task type observable, but never report a no-op as completed.
        _mark_retired_data_task_skipped(
            task,
            reason="news_policy_excluded_from_data_downloader",
        )

    def _handle_index_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        _mark_retired_data_task_skipped(
            task,
            reason="index_data_is_managed_by_unified_daily_download",
        )

    def _handle_financial_data_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        _mark_retired_data_task_skipped(
            task,
            reason="financial_data_is_managed_by_unified_download",
        )

    def _handle_trading_calendar_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        """交易日历更新任务：调用 DataDownloadWebService 刷新稳定交易日历。

        语义：
        - 按月度计划刷新过去 N 年 + 未来 M 个月的交易日历；
        - 统一复用 DataDownloadWebService.refresh_trading_calendar 能力，避免再造下载路径；
        - 失败时抛出异常，由调度器统一标记任务失败并按配置重试。
        """
        logger.info("处理交易日历更新任务: %s", task.task_id)
        trace_id = getattr(getattr(context, "metadata", {}), "get", lambda *_: None)("trace_id")
        if not trace_id:
            from zinfra.base.audit import generate_trace_id

            trace_id = generate_trace_id()
        try:
            svc = _get_data_download_web_service()
            # 与历史设计对齐：回溯 5 年 + 未来 2 个月
            result = svc.refresh_trading_calendar(years_past=5.0, months_future=2)
            _metadata_section(task, "trading_calendar_refresh").update(
                {
                    "status": result.get("status"),
                    "row_count": result.get("row_count"),
                    "version_date": result.get("version_date"),
                    "time_range": result.get("time_range"),
                    "file_path": result.get("file_path"),
                    "source": result.get("source"),
                    "trace_id": trace_id,
                }
            )
            if result.get("status") != "success":
                msg = f"交易日历刷新失败: {result.get('error') or 'unknown error'}"
                logger.error("[%s] %s", trace_id, msg)
                task.error_message = msg
                # 抛出异常交由调度器错误处理/重试
                raise RuntimeError(msg)
            self._sync_trad_data_snapshot_after_trading_calendar_update(task=task)
            logger.info(
                "[%s] 交易日历刷新成功: rows=%s, version=%s, range=%s",
                trace_id,
                result.get("row_count"),
                result.get("version_date"),
                result.get("time_range"),
            )
        except (
            ImportError,
            OSError,
            TypeError,
            ValueError,
            AttributeError,
            RuntimeError,
        ) as e:  # pragma: no cover - 外部服务/环境相关错误统一兜底
            logger.error("交易日历更新任务执行失败: %s", e, exc_info=True)
            if not task.error_message:
                task.error_message = str(e)
            raise

    def _handle_daily_basic_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        _mark_retired_data_task_skipped(
            task,
            reason="daily_basic_is_managed_by_daily_workflow",
        )
