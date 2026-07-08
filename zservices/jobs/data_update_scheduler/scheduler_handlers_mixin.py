"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py
文件名：scheduler_handlers_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""
import os
import threading
from collections.abc import Iterable, Mapping
from datetime import datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, cast
from zoneinfo import ZoneInfo

from share.tasks.task_scheduler import TaskContext
from zinfra.logging import get_logger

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
SCHEDULER_MARGIN_RETRY_TZ = ZoneInfo("Asia/Shanghai")
SCHEDULER_MARGIN_RETRY_FIRST_ATTEMPT_TIME = dt_time(hour=8, minute=45)
SCHEDULER_MARGIN_RETRY_SECOND_ATTEMPT_DELAY = timedelta(hours=1)
SCHEDULER_MARGIN_RETRY_MIN_DELAY = timedelta(minutes=15)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _Closeable(Protocol):
    def close(self) -> object: ...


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
    return str(result.get("status") or "") == "completed" and all(
        str(row.get("status") or "") == "success" for row in _as_rows(result.get("results"))
    )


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
        )
        sync_meta = _as_dict(sync_result)
        if not sync_meta:
            sync_meta = {"status": "invalid_snapshot_sync_result"}
        task.metadata["trad_data_snapshot_sync"] = sync_meta
        status = str(sync_meta.get("status") or "").strip()
        is_ready = status in {"ready", "ready_after_refresh", "ready_after_wait"}
        sync_meta["blocking_scope"] = "daily_workflow_data_collection" if strict else "post_success_best_effort"
        sync_meta["non_blocking_for_downstream"] = not strict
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
        )
        sync_meta = _as_dict(sync_result)
        if not sync_meta:
            sync_meta = {"status": "invalid_snapshot_sync_result"}
        task.metadata["trad_data_snapshot_sync"] = sync_meta
        status = str(sync_meta.get("status") or "").strip()
        if status not in {"ready", "ready_after_refresh", "ready_after_wait"}:
            raise RuntimeError(
                f"trad_data snapshot not ready after trading calendar update: {status or 'unknown'}"
            )
        return sync_meta

    def _handle_stock_price_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        logger.info("处理股票价格更新任务: %s", task.task_id)
        # Align scheduler download behavior with UI button flow:
        # - daily_workflow.data_collection: download today (incremental)
        # - weekly_redownload: force re-download last N trading days
        try:
            from config.data_download_config import (
                DAILY_UPDATE_DATA_TYPES,
                DAILY_UPDATE_NON_BLOCKING_DATA_TYPES,
            )
            from share.types import DataType
            from zservices.data.data_download_web_service import DataDownloadWebService

            svc = DataDownloadWebService()
            mode = str(task.metadata.get("download_mode", "daily"))

            def _parse_data_types(raw_values: object, *, mode_label: str) -> list[DataType] | None:
                if not isinstance(raw_values, list) or not raw_values:
                    return None
                parsed: list[DataType] = []
                for raw in raw_values:
                    if not isinstance(raw, str) or not raw.strip():
                        continue
                    try:
                        parsed.append(DataType(raw.strip()))
                    except SCHEDULER_DATA_TYPE_PARSE_EXCEPTIONS as exc:
                        raise ValueError(f"unknown data type for {mode_label}: {raw!r}") from exc
                return parsed or None

            def _ensure_write_download_env() -> None:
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
                return [
                    row for row in rows
                    if str(row.get("data_type") or "").strip().lower() not in non_blocking_values
                ]

            def _find_retryable_margin_failure(result: object) -> JsonDict | None:
                for row in _extract_failed_rows(result):
                    if str(row.get("data_type") or "").strip().lower() != DataType.MARGIN.value:
                        continue
                    err = str(row.get("error") or "").strip().lower()
                    if "empty provider result" in err or "returned empty" in err:
                        return dict(row)
                return None

            def _schedule_margin_retry_request(
                *,
                trade_date: str,
                next_attempt: int,
                reason: str,
                trace_id: str | None,
            ) -> JsonDict:
                from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request

                retry_plan = _resolve_margin_retry_plan(
                    trade_date=str(trade_date),
                    next_attempt=int(next_attempt),
                )
                not_before = str(retry_plan.get("not_before") or "").strip()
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
                    not_before=not_before,
                )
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
                *,
                trade_date: str,
                next_attempt: int,
            ) -> JsonDict:
                now_utc = datetime.now(timezone.utc)
                now_local = now_utc.astimezone(SCHEDULER_MARGIN_RETRY_TZ)
                publish_ready_local = (
                    _resolve_margin_publish_ready_local(trade_date=str(trade_date))
                    or datetime.combine(
                        (now_local + timedelta(days=1)).date(),
                        SCHEDULER_MARGIN_RETRY_FIRST_ATTEMPT_TIME,
                        tzinfo=SCHEDULER_MARGIN_RETRY_TZ,
                    )
                )
                desired_local = publish_ready_local
                strategy = "next_trading_day_publish_window"
                if int(next_attempt) >= 2:
                    desired_local = publish_ready_local + SCHEDULER_MARGIN_RETRY_SECOND_ATTEMPT_DELAY
                    strategy = "publish_window_followup"
                scheduled_local = max(
                    desired_local,
                    now_local + SCHEDULER_MARGIN_RETRY_MIN_DELAY,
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

            def _resolve_margin_publish_ready_local(trade_date: str) -> datetime | None:
                raw_trade_date = str(trade_date or "").strip()
                if not raw_trade_date:
                    return None
                try:
                    parsed_trade_date = datetime.strptime(raw_trade_date, "%Y-%m-%d").date()
                except ValueError:
                    return None
                try:
                    trading_days = svc.calendar.get_trading_dates(
                        raw_trade_date,
                        (parsed_trade_date + timedelta(days=10)).isoformat(),
                    )
                except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS:
                    trading_days = []
                next_trading_day = next(
                    (
                        str(day).strip()
                        for day in trading_days
                        if str(day).strip() > raw_trade_date
                    ),
                    "",
                )
                if not next_trading_day:
                    next_day = parsed_trade_date + timedelta(days=1)
                else:
                    try:
                        next_day = datetime.strptime(next_trading_day, "%Y-%m-%d").date()
                    except ValueError:
                        next_day = parsed_trade_date + timedelta(days=1)
                return datetime.combine(
                    next_day,
                    SCHEDULER_MARGIN_RETRY_FIRST_ATTEMPT_TIME,
                    tzinfo=SCHEDULER_MARGIN_RETRY_TZ,
                )

            def _required_raw_snapshot_complete(day: str) -> tuple[bool, JsonDict]:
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

            # Global-versioned snapshot archival (non-trading-day safe).
            # Rationale (人话): ths_index/ths_member 是 global_versioned，文件名按“下载当天版本”落盘，
            # 不应被“是否交易日”拦住。该模式用于 weekly 归档，降低历史 as_of 回放时取不到 <= 快照的概率。
            if mode in ("sector_snapshot", "global_snapshot"):
                _ensure_write_download_env()

                data_types_raw = task.metadata.get("data_types")
                if mode == "sector_snapshot" and (not isinstance(data_types_raw, list) or not data_types_raw):
                    data_types_raw = [DataType.THS_INDEX.value, DataType.THS_MEMBER.value]

                selected_types = _parse_data_types(data_types_raw, mode_label="global_snapshot")
                if selected_types is None:
                    raise ValueError("global_snapshot requires metadata.data_types (list[str])")
                if not selected_types:
                    raise ValueError("global_snapshot has no valid data types")

                years = _float_or_default(task.metadata.get("years"), 0.01)
                if years <= 0:
                    years = 0.01

                trace_id = None
                try:
                    trace_id = getattr(context, "metadata", {}).get("trace_id")
                except SCHEDULER_TRACE_ID_EXCEPTIONS:
                    trace_id = None

                result = svc.download_initial_data(years=years, data_types=selected_types)

                task.metadata.setdefault("data_collection", {})
                task.metadata["data_collection"].update(
                    {
                        "mode": mode,
                        "years": years,
                        "selected_data_types": [dt.value for dt in selected_types],
                        "status": result.get("status"),
                        # Only global_versioned types are expected; keep evidence explicit.
                        "global_results": result.get("global_results"),
                        "trace_id": trace_id,
                    }
                )

                if result.get("status") != "success":
                    raise RuntimeError(f"global_snapshot failed: {result.get('error') or 'unknown'}")
                return

            # 初始下载（后台任务）：复用与 UI 按钮一致的 download_initial_data，
            # 但运行在 DataUpdateScheduler 的线程池中，页面切换/脚本 rerun 不会中断。
            if mode == "initial_download":
                # 初始下载是长任务：失败后不应自动重试（避免重复覆盖写盘+重复请求）。
                task.max_retries = 0
                _ensure_write_download_env()

                years = _float_or_default(task.metadata.get("years"), 3.0)
                if years <= 0:
                    raise ValueError("years must be positive for initial_download")

                # Optional: UI may pass a restricted set of data types to avoid
                # re-downloading everything (e.g. backfill fund_data only).
                data_types_raw = task.metadata.get("data_types")
                selected_types = _parse_data_types(data_types_raw, mode_label="initial_download")

                trace_id = None
                try:
                    trace_id = getattr(context, "metadata", {}).get("trace_id")
                except SCHEDULER_TRACE_ID_EXCEPTIONS:
                    trace_id = None

                def _progress(current: int, total: int, current_date: str) -> None:
                    task.metadata.setdefault("initial_download", {})
                    task.metadata["initial_download"].update(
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
                task.metadata.setdefault("data_collection", {})
                task.metadata["data_collection"].update(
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
                        # global_versioned（例如 stock_basic/macro）只会触发一次；
                        # macro 复用该入口但落盘为年度分区。把结果显式挂在任务 metadata 便于 UI 展示。
                        "global_results": result.get("global_results"),
                        "trace_id": trace_id,
                    }
                )

                if result.get("status") != "success":
                    raise RuntimeError(
                        f"initial_download failed: {result.get('error') or 'unknown'}"
                    )
                return

            if mode == "weekly_redownload":
                _ensure_write_download_env()
                lookback = _int_or_default(
                    task.metadata.get("weekly_lookback_trading_days"),
                    5,
                )
                if lookback <= 0:
                    raise ValueError("weekly_lookback_trading_days must be positive")

                # Get recent trading days window and take last N.
                today = datetime.now().strftime("%Y-%m-%d")
                start = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
                trading_days = svc.calendar.get_trading_dates(start, today)
                last_days = trading_days[-lookback:] if len(trading_days) >= lookback else trading_days
                if not last_days:
                    raise RuntimeError("no trading days found for weekly_redownload")

                weekly_results: JsonRows = []
                ok = 0
                for d in last_days:
                    r = svc.download_single_day(
                        date=d,
                        data_types=DAILY_UPDATE_DATA_TYPES,
                        force=True,
                        post_process_symbol=True,
                    )
                    r_meta = _as_dict(r)
                    weekly_results.append(r_meta)
                    if _download_day_completed(r_meta):
                        ok += 1

                task.metadata.setdefault("data_collection", {})
                task.metadata["data_collection"].update(
                    {
                        "mode": mode,
                        "lookback_trading_days": lookback,
                        "trading_days": last_days,
                        "success": ok == len(last_days),
                        "success_days": ok,
                        "total_days": len(last_days),
                    }
                )
                return

            # Default: daily (today incremental)
            selected_daily_types = (
                _parse_data_types(task.metadata.get("data_types"), mode_label="daily")
                or list(DAILY_UPDATE_DATA_TYPES)
            )
            selected_daily_type_values = {dt.value for dt in selected_daily_types}
            default_daily_type_values = {dt.value for dt in DAILY_UPDATE_DATA_TYPES}
            targeted_daily_retry = selected_daily_type_values != default_daily_type_values
            non_blocking_daily_type_values = (
                {dt.value for dt in DAILY_UPDATE_NON_BLOCKING_DATA_TYPES}
                if not targeted_daily_retry
                else set()
            )
            margin_retry_attempt = _int_or_default(task.metadata.get("margin_retry_attempt"), 0)
            today_raw = task.metadata.get("date")
            today = (
                str(today_raw).strip()
                if isinstance(today_raw, str) and str(today_raw).strip()
                else datetime.now().strftime("%Y-%m-%d")
            )

            # Non-trading day: skip (do not count as failure). This avoids noisy
            # "snapshot file not found" failures for weekends/holidays.
            if not bool(svc.calendar.is_trading_day(today)):
                task.metadata.setdefault("data_collection", {})
                task.metadata["data_collection"].update(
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

            _ensure_write_download_env()

            prev_retry: JsonDict = {"attempted": False}
            auto_weekly: JsonDict = {"attempted": False}
            if not targeted_daily_retry:
                try:
                    start = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=30)).strftime(
                        "%Y-%m-%d"
                    )
                    trading_days = svc.calendar.get_trading_dates(start, today)
                    prev_candidates = [d for d in trading_days if isinstance(d, str) and d < today]
                    prev_day = prev_candidates[-1] if prev_candidates else None
                    prev2_day = prev_candidates[-2] if len(prev_candidates) >= 2 else None
                except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS:
                    prev_day = None
                    prev2_day = None
                    prev_candidates = []
            else:
                prev_day = None
                prev2_day = None
                prev_candidates = []
                prev_retry = {"attempted": False, "skipped": True, "reason": "targeted_daily_retry"}
                auto_weekly = {"attempted": False, "skipped": True, "reason": "targeted_daily_retry"}

            already = (
                isinstance(task.metadata.get("data_collection"), dict)
                and isinstance(task.metadata["data_collection"].get("auto_weekly_redownload"), dict)
                and bool(task.metadata["data_collection"]["auto_weekly_redownload"].get("attempted"))
            )
            if (
                (not targeted_daily_retry)
                and (not already)
                and isinstance(prev_day, str)
                and prev_day
                and isinstance(prev2_day, str)
                and prev2_day
            ):
                try:
                    from zservices.data.download_status_manager import DownloadStatusManager

                    status_mgr = DownloadStatusManager()
                    raw_snapshot_coverage_overrides: dict[str, JsonDict] = {}

                    def _is_incomplete(day: str) -> bool:
                        st = status_mgr.get_today_status(day)
                        if not isinstance(st, dict) or not st:
                            return True
                        failed = _int_or_default(st.get("failed_types"), 0) > 0
                        if not failed:
                            return False
                        raw_complete, raw_evidence = _required_raw_snapshot_complete(day)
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
                        for d in days:
                            rr = svc.download_single_day(
                                date=d,
                                data_types=DAILY_UPDATE_DATA_TYPES,
                                force=True,
                                post_process_symbol=True,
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
                    auto_weekly.update({"attempted": True, "success": False, "error": str(exc)})

            task.metadata.setdefault("data_collection", {})
            if isinstance(task.metadata.get("data_collection"), dict):
                task.metadata["data_collection"]["auto_weekly_redownload"] = dict(auto_weekly)

            if bool(auto_weekly.get("attempted")) and bool(auto_weekly.get("success")):
                prev_retry.update(
                    {"attempted": False, "skipped": True, "reason": "auto_weekly_redownload"}
                )
            elif (not targeted_daily_retry) and isinstance(prev_day, str) and prev_day:
                try:
                    from zservices.data.download_status_manager import DownloadStatusManager

                    status_mgr = DownloadStatusManager()
                    st = status_mgr.get_today_status(prev_day)
                    prev_failed = True
                    if isinstance(st, dict):
                        prev_failed = _int_or_default(st.get("failed_types"), 0) > 0
                    raw_complete = False
                    raw_evidence: JsonDict = {"checked": False}
                    if bool(prev_failed):
                        raw_complete, raw_evidence = _required_raw_snapshot_complete(prev_day)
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
                        r_prev = svc.download_single_day(
                            date=prev_day,
                            data_types=DAILY_UPDATE_DATA_TYPES,
                            force=True,
                            post_process_symbol=True,
                        )
                        prev_ok = _download_day_completed(_as_dict(r_prev))
                        prev_retry.update(
                            {
                                "attempted": True,
                                "result": r_prev,
                                "success": bool(prev_ok),
                            }
                        )
                except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - depends on persistence state
                    prev_retry.update({"date": prev_day, "error": str(exc)})

            r = svc.download_single_day(
                date=today,
                data_types=selected_daily_types,
                force=False,
                post_process_symbol=True,
            )
            failed_rows = _extract_failed_rows(r)
            blocking_failed_rows = _blocking_failed_rows(
                failed_rows,
                non_blocking_values=non_blocking_daily_type_values,
            )
            day_ok = not blocking_failed_rows
            trace_id = None
            try:
                trace_id = getattr(context, "metadata", {}).get("trace_id")
            except SCHEDULER_TRACE_ID_EXCEPTIONS:
                trace_id = None
            margin_retry = {
                "scheduled": False,
                "attempt": int(margin_retry_attempt),
                "selected_data_types": sorted(selected_daily_type_values),
            }
            retryable_margin_failure = _find_retryable_margin_failure(r)
            if retryable_margin_failure is not None:
                if targeted_daily_retry and margin_retry_attempt < 2:
                    margin_retry = _schedule_margin_retry_request(
                        trade_date=str(today),
                        next_attempt=int(margin_retry_attempt) + 1,
                        reason="empty_provider_result_followup",
                        trace_id=str(trace_id) if trace_id else None,
                    )
                    day_ok = True
                elif (
                    (not targeted_daily_retry)
                    and not blocking_failed_rows
                    and len(failed_rows) == 1
                ):
                    margin_retry = _schedule_margin_retry_request(
                        trade_date=str(today),
                        next_attempt=1,
                        reason="empty_provider_result_initial",
                        trace_id=str(trace_id) if trace_id else None,
                    )
                    day_ok = True
                else:
                    margin_retry = {
                        **margin_retry,
                        "reason": "retry_limit_exhausted" if targeted_daily_retry else "not_margin_only_failure",
                        "last_error": str(retryable_margin_failure.get("error") or ""),
                    }

            # Facts-only: detect and best-effort repair recent stock_daily snapshot gaps.
            # Why: a single missing trading day snapshot (e.g. scheduler downtime) can break
            # autogen/eval windows and force clamping end_date, even if most data is present.
            # Guardrails:
            # - Always uses the core downloader (no second truth source).
            # - Default is bounded to recent trading days only.
            if not targeted_daily_retry:
                try:
                    lookback_td = _int_or_default(
                        task.metadata.get("auto_repair_stock_daily_lookback_trading_days"),
                        10,
                    )
                    max_repair = _int_or_default(
                        task.metadata.get("auto_repair_stock_daily_max_repair_days"),
                        5,
                    )
                    enabled = task.metadata.get("auto_repair_stock_daily_enabled")
                    if enabled is None:
                        enabled = True
                    enabled = bool(enabled)

                    gap_diag = svc.repair_recent_stock_daily_snapshot_gaps(
                        end_date=str(today),
                        lookback_trading_days=int(lookback_td),
                        max_repair_days=int(max_repair) if enabled else 0,
                        force=False,
                        trace_id=str(trace_id) if trace_id else None,
                        write_alerts=True,
                    )
                    task.metadata["stock_daily_snapshot_gap_repair"] = gap_diag

                    gap_diag_meta = _as_dict(gap_diag)
                    if enabled and str(today) in _string_set(gap_diag_meta.get("still_missing_after")):
                        day_ok = False
                        raise RuntimeError(f"stock_daily snapshot still missing for today={today}")
                except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
                    task.metadata["stock_daily_snapshot_gap_repair"] = {
                        "status": "failed",
                        "error": str(exc),
                    }
            else:
                task.metadata["stock_daily_snapshot_gap_repair"] = {
                    "status": "skipped",
                    "reason": "targeted_daily_retry",
                }

            # Facts-only: detect/repair tail gaps for required open-day datasets
            # (fundamental/share_capital/index/moneyflow, etc.) using the SSOT audit.
            # This helps evidence/promotion chains avoid getting stuck in "pause" due to a single missing day.
            if not targeted_daily_retry:
                try:
                    enabled = task.metadata.get("auto_repair_required_open_day_enabled")
                    if enabled is None:
                        enabled = True
                    enabled = bool(enabled)
                    max_repair = _int_or_default(
                        task.metadata.get("auto_repair_required_open_day_max_repair_days"),
                        3,
                    )
                    lookback_years = _float_or_default(
                        task.metadata.get("auto_repair_required_open_day_lookback_years"),
                        0.2,
                    )

                    req_diag = svc.repair_recent_required_open_day_snapshot_gaps(
                        end_date=str(today),
                        lookback_years=float(lookback_years),
                        max_repair_days=int(max_repair) if enabled else 0,
                        force=False,
                        trace_id=str(trace_id) if trace_id else None,
                        write_alerts=True,
                    )
                    task.metadata["required_open_day_snapshot_gap_repair"] = req_diag

                    req_diag_meta = _as_dict(req_diag)
                    miss_keys = _string_set(req_diag_meta.get("missing_required_end_day_keys"))
                    if enabled and miss_keys:
                        day_ok = False
                        raise RuntimeError(f"required open-day snapshots still missing for today={today}: {sorted(list(miss_keys))}")
                except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
                    task.metadata["required_open_day_snapshot_gap_repair"] = {
                        "status": "failed",
                        "error": str(exc),
                    }
            else:
                task.metadata["required_open_day_snapshot_gap_repair"] = {
                    "status": "skipped",
                    "reason": "targeted_daily_retry",
                }

            # Best-effort: quarterly data refresh (period_based). This must NOT
            # block daily workflow. Default semantics: download if missing; do not
            # force overwrite to avoid daily network churn.
            if not targeted_daily_retry:
                try:
                    dt0 = datetime.strptime(today, "%Y-%m-%d")
                    q_ends = [
                        datetime(dt0.year, 3, 31),
                        datetime(dt0.year, 6, 30),
                        datetime(dt0.year, 9, 30),
                        datetime(dt0.year, 12, 31),
                    ]
                    last_q = max([d for d in q_ends if d <= dt0] or [datetime(dt0.year - 1, 12, 31)])
                    period = last_q.strftime("%Y%m%d")

                    q_res = svc.facade.service.core.download_period_snapshot(
                        data_type=DataType.FINA_INDICATOR,
                        period=period,
                        force=False,
                    )
                    task.metadata.setdefault("quarterly_refresh", {})
                    task.metadata["quarterly_refresh"].update(
                        {
                            "data_type": DataType.FINA_INDICATOR.value,
                            "period": period,
                            "status": getattr(getattr(q_res, "status", None), "value", None),
                            "error": getattr(q_res, "error_message", None),
                        }
                    )
                except SCHEDULER_AUTO_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - best-effort
                    task.metadata.setdefault("quarterly_refresh", {})
                    task.metadata["quarterly_refresh"].update({"error": str(exc)})
            else:
                task.metadata["quarterly_refresh"] = {
                    "status": "skipped",
                    "reason": "targeted_daily_retry",
                }

            task.metadata.setdefault("data_collection", {})
            task.metadata["data_collection"].update(
                {
                    "mode": mode,
                    "date": today,
                    "success": bool(day_ok),
                    "skipped": False,
                    "prev_trading_day_retry": prev_retry,
                    "auto_weekly_redownload": auto_weekly,
                    "selected_data_types": sorted(selected_daily_type_values),
                    "targeted_daily_retry": bool(targeted_daily_retry),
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
            if not bool(day_ok) and not bool(margin_retry.get("scheduled")):
                failed_preview = [
                    {
                        "data_type": str(row.get("data_type") or ""),
                        "error": str(row.get("error") or ""),
                    }
                    for row in blocking_failed_rows[:5]
                    if isinstance(row, dict)
                ]
                raise RuntimeError(
                    "daily_data_collection_incomplete:"
                    f" date={today}; failed_types={len(blocking_failed_rows)}; preview={failed_preview}"
                )
            if bool(day_ok) and not targeted_daily_retry:
                self._refresh_stock_behavior_after_stock_price_update(
                    task=task,
                    today=str(today),
                )
                self._schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update(
                    task=task,
                    today=str(today),
                )
                self._refresh_trad_data_asset_index_after_stock_price_update(
                    task=task,
                    today=str(today),
                )
        except (
            ImportError,
            OSError,
            TypeError,
            ValueError,
            AttributeError,
            RuntimeError,
        ) as e:  # pragma: no cover - depends on external services
            logger.error("STOCK_PRICE download failed: %s", e, exc_info=True)
            task.error_message = str(e)
            raise

    def _handle_stock_basic_refresh(self, task: DataUpdateTask, context: TaskContext) -> None:
        """股票基本信息刷新任务（weekly）。"""
        logger.info("处理股票基本信息刷新任务: %s", task.task_id)
        try:
            from share.types import DataType
            from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

            core = UnifiedDataDownloadCore()
            result = core.download_global_versioned(DataType.STOCK_BASIC, force=True)

            meta = getattr(result, "metadata", None) or {}
            if not isinstance(meta, dict):
                meta = {}

            task.metadata.setdefault("stock_basic_refresh", {})
            task.metadata["stock_basic_refresh"].update(
                {
                    "status": getattr(getattr(result, "status", None), "value", None),
                    "duration_seconds": getattr(result, "duration_seconds", None),
                    "relative_path": meta.get("relative_path"),
                    "file_path": meta.get("file_path"),
                    "record_count": meta.get("record_count"),
                }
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
        """股本更新任务占位实现。

        说明：
        - 股本（share_capital）数据已纳入统一“最近 N 天覆盖式下载”主线，默认由
          daily_workflow 等统一任务负责维护；
        - 为避免“第二路真相源”，默认调度配置中已移除 share_capital_update
          定时任务；
        - 本 handler 仅用于兼容可能存在的手工/脚本触发场景，不再推荐作为独立调度路径。
        """
        logger.info("接收到股本更新任务: %s（当前仅记录日志，不执行独立下载）", task.task_id)
        threading.Event().wait(1)

    def _handle_news_data_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        logger.info("处理新闻数据更新任务: %s", task.task_id)
        # NEWS/POLICY is out of scope for the current downloader contract.
        # Disable by default to avoid accidental production writes or confusion.
        task.metadata.setdefault("news_data_collection", {})
        task.metadata["news_data_collection"].update(
            {
                "success": True,
                "disabled": True,
                "reason": "news_data_update disabled (NEWS/POLICY excluded)",
            }
        )
        return

    def _handle_index_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        logger.info("处理指数数据更新任务: %s", task.task_id)
        threading.Event().wait(2)

    def _handle_financial_data_update(self, task: DataUpdateTask, context: TaskContext) -> None:
        logger.info("处理财务数据更新任务: %s", task.task_id)
        threading.Event().wait(3)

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
            from zservices.data.data_download_web_service import DataDownloadWebService

            svc = DataDownloadWebService()
            # 与历史设计对齐：回溯 5 年 + 未来 2 个月
            result = svc.refresh_trading_calendar(years_past=5.0, months_future=2)
            task.metadata.setdefault("trading_calendar_refresh", {})
            task.metadata["trading_calendar_refresh"].update(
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
        logger.info("处理基本面数据更新任务: %s", task.task_id)
        # 每日工作流的具体执行由 daily_workflow 任务链承担，
        # 此处暂不再通过 ServiceOrchestrator 触发“隐式工作流”。
        logger.warning("daily_basic_update 当前不再隐式触发每日工作流，仅保留数据更新占位")
