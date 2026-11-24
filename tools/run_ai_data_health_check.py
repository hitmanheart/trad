#!/usr/bin/env python3
"""
文件路径：tools/run_ai_data_health_check.py
文件名：run_ai_data_health_check.py
文件职责：执行事实覆盖审计，经既有收件入口请求 scheduler 有界补缺。

本工具不是第二套下载器，也不参与交易、训练或模型裁决。AI 任务只负责触发本工具；
实际缺口判定和下载仍由现有 coverage service 与 DataDownloadWebService 完成。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path

from zinfra.utils.process_lock import ProcessLock, try_acquire_process_lock

LOCK_PATH = Path("runtime_data/tmp/locks/ai_data_health_check.lock")
RECEIPT_PATH = Path("ai_trading/runtime/automation/data_health_last.json")
MAX_HEALTH_REQUEST_ATTEMPTS = 3


def _json_dict(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _latest_calendar_day(*, now: datetime | None = None) -> str:
    path = Path("trad_data/unified/trading_calendar.csv")
    local_now = now.astimezone() if now is not None else datetime.now().astimezone()
    # The 21:00 task is intended to include the current session.  Before the
    # evening data-publish window, use the previous calendar date so a reboot
    # or manual run cannot enqueue repairs for an unfinished session.
    effective_date = local_now.date() if local_now.hour >= 20 else local_now.date() - timedelta(days=1)
    cutoff = effective_date.strftime("%Y%m%d")
    days: list[str] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            token = line.split(",", 1)[0].strip().replace("-", "")
            if len(token) == 8 and token.isdigit() and token <= cutoff:
                days.append(token)
    return max(days) if days else ""


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{datetime.now(timezone.utc).timestamp():.0f}.tmp")
    temporary.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _active_download_status(service: object) -> dict[str, object]:
    method = getattr(service, "get_active_data_download_runtime_status", None)
    if not callable(method):
        return {"status": "unknown", "has_active_download": None}
    try:
        return _json_dict(method())
    except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return {"status": "error", "has_active_download": None, "error": str(exc)}


def _shutdown_health_check_services() -> None:
    """Stop process-local background helpers created during one health run.

    ``StockPoolManager`` starts an APScheduler retry thread during DI bootstrap.
    A one-shot health command must release that thread before returning; the
    persistent scheduler process owns its own manager and is unaffected.
    """

    try:
        from trad_data.stock_pool_factory import get_stock_pool_manager_factory

        manager = get_stock_pool_manager_factory().get_existing_stock_pool_manager()
        stop_auto_retry = getattr(manager, "stop_auto_retry", None)
        if callable(stop_auto_retry):
            stop_auto_retry()
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
        # Health cleanup is best-effort; the audit result is already finalized.
        return


def _margin_coverage_issues(
    audit: Mapping[str, object],
    *,
    end_day: str | None = None,
    exclude_days: set[str] | None = None,
) -> list[str]:
    """Return recent margin dates whose file is missing or not exchange-complete."""

    datasets = audit.get("datasets")
    if not isinstance(datasets, list):
        return []
    issues: set[str] = set()
    for item in datasets:
        row = _json_dict(item)
        if str(row.get("key") or "") != "margin_detail_snapshot":
            continue
        statuses = row.get("trailing_coverage_status")
        if isinstance(statuses, Mapping):
            for day, status in statuses.items():
                if str(status or "") in {"missing_file", "partial", "unknown"}:
                    issues.add(str(day))
        # Backward-compatible fallback for audits generated before the per-day fields.
        if bool(row.get("missing_latest_expected_open_day")):
            latest = str(row.get("latest_expected_open_day") or "").strip()
            if latest:
                issues.add(latest)
        latest_status = str(row.get("latest_coverage_status") or "")
        if latest_status in {"partial", "unknown"}:
            latest = str(row.get("latest_present_day") or "").strip()
            if latest:
                issues.add(latest)
    cutoff = str(end_day or "").replace("-", "")[:8]
    excluded = {
        str(day).replace("-", "")[:8]
        for day in (exclude_days or set())
        if len(str(day).replace("-", "")[:8]) == 8
    }
    return sorted(
        day
        for day in issues
        if len(day) == 8
        and day.isdigit()
        and (not cutoff or day <= cutoff)
        and day not in excluded
    )[:5]


def _deferred_margin_days(
    *,
    resolved_end_day: str,
    current_local_day: str | None = None,
    service: object | None = None,
    now_utc: datetime | None = None,
) -> set[str]:
    """Defer a margin session until its governed supplier window is open."""

    current_day = current_local_day or datetime.now().astimezone().strftime("%Y%m%d")
    calendar = getattr(service, "calendar", None)
    if calendar is not None:
        try:
            iso_day = _iso_day(resolved_end_day)
            if iso_day not in calendar.get_trading_dates(iso_day, iso_day):
                return set()
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            pass
    if resolved_end_day == current_day:
        return {resolved_end_day}
    if service is not None:
        try:
            if _margin_repair_not_before(
                service=service,
                day=resolved_end_day,
                now_utc=now_utc,
            ):
                return {resolved_end_day}
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            pass
    return set()


def _iso_day(day: str) -> str:
    token = str(day).replace("-", "")[:8]
    if len(token) != 8 or not token.isdigit():
        raise ValueError("margin_repair_day_invalid")
    return f"{token[:4]}-{token[4:6]}-{token[6:8]}"


def _health_request_already_terminal(request_id: str) -> bool:
    """Return whether a request is complete and should not be retried.

    An ``accepted`` inbox receipt is not task completion: the scheduler may
    still be running the created download task.  The old implementation
    treated every receipt as terminal and therefore permanently suppressed a
    later repair after a transient provider/download failure.
    """

    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        TaskRequestPaths,
        get_task_request_execution_status,
    )

    paths = TaskRequestPaths.default()
    status = get_task_request_execution_status(request_id=request_id, paths=paths)
    if status is None:
        return False
    return bool(status.get("terminal"))


def _health_request_is_retryable_failure(request_id: str) -> bool:
    """Identify terminal task failures that may receive a bounded new id."""

    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        TaskRequestPaths,
        get_task_request_execution_status,
    )

    status = get_task_request_execution_status(
        request_id=request_id,
        paths=TaskRequestPaths.default(),
    )
    if not status or not bool(status.get("terminal")):
        return False
    tasks = status.get("tasks")
    if not isinstance(tasks, list):
        return False
    return any(
        isinstance(task, Mapping) and task.get("status") == "failed" and task.get("retryable") is not False
        for task in tasks
    )


def _resolve_health_request_id(base_request_id: str) -> tuple[str | None, str]:
    """Choose a bounded id, preserving idempotency while allowing task retries."""

    for attempt in range(1, MAX_HEALTH_REQUEST_ATTEMPTS + 1):
        candidate = (
            base_request_id
            if attempt == 1
            else f"{base_request_id}-retry{attempt}"
        )
        if not _health_request_already_terminal(candidate):
            from zservices.jobs.data_update_scheduler.task_request_inbox import (
                TaskRequestPaths,
                get_task_request_execution_status,
            )

            existing = get_task_request_execution_status(
                request_id=candidate,
                paths=TaskRequestPaths.default(),
            )
            if existing is not None:
                return candidate, "already_pending"
            return candidate, "available"
        if not _health_request_is_retryable_failure(candidate):
            return None, "already_terminal"
    return None, "retry_limit_reached"


def _pending_margin_request_ids(*, paths: object | None = None) -> dict[str, str]:
    """Return queued margin dates and their request ids before terminal handling."""

    from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths

    resolved_paths = paths if isinstance(paths, TaskRequestPaths) else TaskRequestPaths.default()
    pending: dict[str, str] = {}
    for directory in (resolved_paths.inbox_dir, resolved_paths.processing_dir):
        try:
            request_paths = sorted(directory.glob("*.json"))
        except OSError:
            continue
        for request_path in request_paths:
            try:
                raw = json.loads(request_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
                continue
            request = _json_dict(raw)
            if str(request.get("request_type") or "") != "data_download":
                continue
            payload = _json_dict(request.get("payload"))
            data_types = payload.get("data_types")
            if not isinstance(data_types, (list, tuple, set)):
                continue
            if "margin" not in {str(item).strip().lower() for item in data_types}:
                continue
            extra_metadata = _json_dict(payload.get("extra_metadata"))
            day = str(payload.get("date") or extra_metadata.get("date") or "").replace("-", "")[:8]
            if len(day) == 8 and day.isdigit():
                pending.setdefault(day, str(request.get("request_id") or request_path.stem))
    return pending


def _pending_margin_request_days(*, paths: object | None = None) -> set[str]:
    """Return margin dates already queued but not yet terminally handled."""

    return set(_pending_margin_request_ids(paths=paths))


def _margin_repair_not_before(
    *,
    service: object | None,
    day: str,
    now_utc: datetime | None = None,
) -> str | None:
    """Reuse the scheduler margin publication window for early health checks."""

    calendar = getattr(service, "calendar", None)
    if calendar is None:
        return None
    from zservices.jobs.data_update_scheduler.margin_retry_timing import (
        resolve_margin_publish_ready_local,
    )

    publish_ready_local = resolve_margin_publish_ready_local(
        calendar=calendar,
        trade_date=_iso_day(day),
    )
    if publish_ready_local is None:
        raise ValueError("margin_publish_window_unavailable:trading_calendar")
    resolved_now = now_utc or datetime.now(timezone.utc)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=timezone.utc)
    publish_ready_utc = publish_ready_local.astimezone(timezone.utc).replace(microsecond=0)
    if publish_ready_utc <= resolved_now.astimezone(timezone.utc):
        return None
    return publish_ready_utc.isoformat().replace("+00:00", "Z")


def _submit_margin_repairs(
    *,
    mode: str,
    days: list[str],
    service: object | None = None,
    now_utc: datetime | None = None,
) -> dict[str, object]:
    """Queue bounded margin repairs through the scheduler request inbox."""

    if not days:
        return {"status": "not_needed", "days": [], "requests": []}
    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request

    pending_request_ids = _pending_margin_request_ids()
    requests: list[dict[str, object]] = []
    for day in days:
        if day in pending_request_ids:
            requests.append(
                {
                    "request_id": pending_request_ids[day],
                    "status": "already_pending",
                    "day": day,
                }
            )
            continue
        base_request_id = f"ai-data-health-{mode}-margin-{day}-force"
        request_id, request_id_status = _resolve_health_request_id(base_request_id)
        if request_id is None:
            requests.append({"request_id": base_request_id, "status": request_id_status})
            continue
        if request_id_status == "already_pending":
            requests.append({"request_id": request_id, "status": request_id_status, "day": day})
            continue
        try:
            not_before = _margin_repair_not_before(
                service=service,
                day=day,
                now_utc=now_utc,
            )
            request = submit_task_request(
                request_type="data_download",
                payload={
                    "download_mode": "daily",
                    "date": _iso_day(day),
                    "data_types": ["margin"],
                    "extra_metadata": {
                        "force_download": True,
                        "margin_retry_reason": "ai_data_health_incomplete_exchange_coverage",
                        "source": "ai_data_health",
                        "health_request_attempt": 1
                        if request_id == base_request_id
                        else int(request_id.rsplit("retry", 1)[-1]),
                    },
                },
                source="ai:data_health",
                request_id=request_id,
                not_before=not_before,
            )
            requests.append({"request_id": request_id, "status": "submitted", "payload_hash": request.get("payload_hash")})
        except FileExistsError:
            requests.append({"request_id": request_id, "status": "already_submitted"})
        except (OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            requests.append({"request_id": request_id, "status": "failed", "error": str(exc)})
    failed = [item for item in requests if str(item.get("status") or "") == "failed"]
    submitted = any(str(item.get("status") or "") == "submitted" for item in requests)
    status = "partial" if failed else "submitted" if submitted else "already_pending"
    return {
        "status": status,
        "days": list(days),
        "requests": requests,
    }


def _fina_indicator_repair_period(audit: Mapping[str, object]) -> str | None:
    """Return the single due period that the period-aware repair chain may handle."""

    period_based = audit.get("period_based")
    if not isinstance(period_based, Mapping):
        return None
    row = _json_dict(period_based.get("fina_indicator"))
    if str(row.get("status") or "") not in {"missing", "empty", "partial"}:
        return None
    period = str(row.get("expected_period") or "").replace("-", "").strip()
    if len(period) != 8 or not period.isdigit() or period[4:] not in {"0331", "0630", "0930", "1231"}:
        return None
    return period


def _submit_fina_indicator_repair(*, mode: str, period: str) -> dict[str, object]:
    """Queue one bounded quarterly repair through the scheduler inbox."""

    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request

    base_request_id = f"ai-data-health-{mode}-fina-indicator-{period}-repair"
    request_id, request_id_status = _resolve_health_request_id(base_request_id)
    if request_id is None:
        return {
            "status": request_id_status,
            "period": period,
            "request_id": base_request_id,
        }
    if request_id_status == "already_pending":
        return {
            "status": request_id_status,
            "period": period,
            "request_id": request_id,
        }
    try:
        request = submit_task_request(
            request_type="data_download",
            payload={
                "download_mode": "quarterly_repair",
                "period": period,
                "data_types": ["fina_indicator"],
                "extra_metadata": {
                    "source": "ai_data_health",
                    "fina_indicator_repair_reason": "period_snapshot_partial_or_missing",
                    "health_request_attempt": 1
                    if request_id == base_request_id
                    else int(request_id.rsplit("retry", 1)[-1]),
                },
            },
            source="ai:data_health",
            request_id=request_id,
        )
        return {
            "status": "submitted",
            "period": period,
            "request_id": request_id,
            "payload_hash": request.get("payload_hash"),
        }
    except FileExistsError:
        return {"status": "already_submitted", "period": period, "request_id": request_id}
    except (OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return {"status": "failed", "period": period, "request_id": request_id, "error": str(exc)}


def _submit_required_snapshot_repair(
    *, end_day: str, max_repair_days: int, allow_initial: bool = True
) -> dict[str, object]:
    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        get_task_request_execution_status,
        submit_task_request,
    )

    base_id = f"ai-data-health-required-{end_day}-{max_repair_days}d"
    request_id = base_id
    for attempt in range(1, MAX_HEALTH_REQUEST_ATTEMPTS + 1):
        request_id = base_id if attempt == 1 else f"{base_id}-retry{attempt}"
        state = get_task_request_execution_status(request_id=request_id)
        if state is None:
            if attempt == 1 and not allow_initial:
                return {"status": "not_needed"}
            break
        if not state.get("terminal"):
            return {"status": "already_pending", "request_id": request_id}
        tasks = state.get("tasks")
        task = _json_dict(tasks[0]) if isinstance(tasks, list) and len(tasks) == 1 else {}
        if task.get("status") == "failed":
            continue
        if task.get("status") == "completed" or (attempt == 1 and not allow_initial):
            return {"status": "not_needed", "request_id": request_id}
        return {"status": "blocked", "request_id": request_id, "reason": "repair_did_not_complete"}
    else:
        return {"status": "retry_limit_reached", "request_id": request_id}

    try:
        submit_task_request(
            request_type="data_download",
            payload={
                "download_mode": "required_snapshot_repair",
                "date": _iso_day(end_day),
                "max_repair_days": max_repair_days,
                "health_request_attempt": attempt,
            },
            source="ai:data_health",
            request_id=request_id,
        )
    except FileExistsError:
        return {"status": "already_pending", "request_id": request_id}
    return {"status": "submitted", "request_id": request_id}


def _reconcile_required_snapshot_repair(
    *, summary: Mapping[str, object], end_day: str, max_repair_days: int, recent_missing: int
) -> dict[str, object]:
    # Use the same five trading days as the producer. The audit cutoff may fall
    # on a holiday, and a later audit must still see earlier unfinished attempts.
    current_day = str(summary.get("latest_expected_open_day") or end_day)
    trailing = summary.get("trailing_expected_open_days")
    days = [day for day in trailing if isinstance(day, str)] if isinstance(trailing, list) else []
    current = (current_day, max_repair_days)
    unresolved: dict[str, object] | None = None
    for day in days[-5:]:
        for cap in range(1, 6):
            if (day, cap) == current:
                continue
            prior = _submit_required_snapshot_repair(end_day=day, max_repair_days=cap, allow_initial=False)
            status = prior.get("status")
            if status in {"submitted", "already_pending"}:
                return prior
            if status != "not_needed" and unresolved is None:
                unresolved = prior

    repair = _submit_required_snapshot_repair(
        end_day=current_day, max_repair_days=max_repair_days, allow_initial=recent_missing > 0,
    )
    if unresolved is not None and repair.get("status") == "not_needed":
        return unresolved
    return repair


def run(*, mode: str, end_day: str, max_repair_days: int, dry_run: bool) -> dict[str, object]:
    if mode not in {"daily", "weekly"}:
        raise ValueError(f"invalid_mode:{mode}")
    resolved_end_day = end_day.replace("-", "").strip() or _latest_calendar_day()
    if len(resolved_end_day) != 8 or not resolved_end_day.isdigit():
        raise ValueError("end_day_invalid")

    lock: ProcessLock | None = None
    if not dry_run:
        lock = try_acquire_process_lock(path=str(LOCK_PATH))
    if not dry_run and lock is None:
        return {
            "status": "deferred",
            "reason": "health_check_already_running",
            "mode": mode,
            "end_day": resolved_end_day,
            "dry_run": dry_run,
        }

    started_at = datetime.now(timezone.utc).isoformat()
    try:
        from zservices.preflight.raw_snapshot_coverage_audit_service import (
            generate_raw_snapshot_coverage_audit_report,
        )

        # Service construction itself can purge old download status records;
        # a preview must not bootstrap DI, take a write lock or initialize it.
        service = None
        cyq_expected_symbols = None
        active_before: dict[str, object] = {"status": "not_checked_dry_run", "has_active_download": None}
        if not dry_run:
            from bootstrap_app_services import register_di_lifecycle_services
            from zinfra.di.bootstrap import get_container
            from zservices.data.data_download_web_service import get_web_service

            register_di_lifecycle_services(get_container())
            service = get_web_service()
            active_before = _active_download_status(service)
            load_cyq_symbols = getattr(service, "_load_base_stock_pool_symbols", None)
            cyq_expected_symbols = load_cyq_symbols() if callable(load_cyq_symbols) else None
        audit_before = _json_dict(
            generate_raw_snapshot_coverage_audit_report(
                end_day=resolved_end_day,
                lookback_years=0.2,
                # A preview must not replace the operational coverage SSOT.
                write=not dry_run,
                cyq_expected_symbols=cyq_expected_symbols,
            )
        )
        summary_before = _json_dict(audit_before.get("summary"))
        period_based_before = _json_dict(audit_before.get("period_based"))
        registered_data_types_before = _json_dict(audit_before.get("registered_data_types"))
        result: dict[str, object] = {
            "schema_version": "ai_data_health_receipt_v1",
            "status": "success",
            "mode": mode,
            "end_day": resolved_end_day,
            "started_at": started_at,
            "dry_run": dry_run,
            "active_download_before": active_before,
            "audit_before": {
                "status": audit_before.get("status"),
                "missing_required_total": summary_before.get("missing_required_total"),
                "missing_required_tail5_total": summary_before.get("missing_required_tail5_total"),
                "period_based": period_based_before,
                "registered_data_types": registered_data_types_before,
            },
            "repair": None,
            "optional_repairs": None,
        }

        current_local_day = datetime.now().astimezone().strftime("%Y%m%d")
        # Margin detail is published with a one-session lag.  A daily health
        # run after the evening workflow must not enqueue a repair for the
        # still-unpublished current session. The daily scheduler's explicit
        # margin retry requests own the next-session publish-window attempts.
        deferred_margin_days = (
            _deferred_margin_days(
                resolved_end_day=resolved_end_day,
                current_local_day=current_local_day,
                service=service,
            )
            if not dry_run
            else set()
        )
        margin_days = _margin_coverage_issues(
            audit_before,
            end_day=resolved_end_day,
            exclude_days=deferred_margin_days,
        )
        fina_period = _fina_indicator_repair_period(audit_before)
        if dry_run:
            result["optional_repairs"] = {
                "status": "audited" if margin_days else "not_needed",
                "reason": "dry_run_coverage_only_publication_window_not_checked",
                "margin_issue_days": margin_days,
                "deferred_current_day": sorted(deferred_margin_days),
                "fina_indicator_period": fina_period,
                "requests": [],
            }
        elif margin_days:
            optional_repairs = _submit_margin_repairs(
                mode=mode,
                days=margin_days,
                service=service,
            )
            result["optional_repairs"] = {
                "margin_issue_days": margin_days,
                "deferred_current_day": sorted(deferred_margin_days),
                **optional_repairs,
            }
            result["status"] = "partial"
        else:
            result["optional_repairs"] = {
                "status": "not_needed",
                "margin_issue_days": [],
                "deferred_current_day": sorted(deferred_margin_days),
                "requests": [],
            }

        if fina_period:
            if dry_run:
                result["period_repair"] = {"status": "audited", "period": fina_period, "requests": []}
            else:
                period_repair = _submit_fina_indicator_repair(mode=mode, period=fina_period)
                result["period_repair"] = period_repair
                if str(period_repair.get("status") or "") == "failed":
                    result["status"] = "partial"
        else:
            result["period_repair"] = {"status": "not_needed", "period": None, "requests": []}

        has_active = active_before.get("has_active_download")
        if not dry_run and has_active is False and service is not None:
            has_active = _active_download_status(service).get("has_active_download")
        if dry_run:
            result["status"] = "audited"
            result["repair"] = {"status": "skipped", "reason": "dry_run"}
        elif has_active is not False:
            result["status"] = "deferred"
            result["repair"] = {
                "status": "deferred",
                "reason": "formal_download_active" if has_active is True else "formal_download_status_unavailable",
            }
        else:
            missing = summary_before.get("missing_required_total")
            recent_missing = summary_before.get("missing_required_tail5_total")
            if (
                audit_before.get("status") != "success"
                or type(missing) is not int
                or type(recent_missing) is not int
            ):
                result["status"] = "failed"
                result["repair"] = {"status": "failed", "reason": "required_coverage_unavailable"}
            else:
                repair = _reconcile_required_snapshot_repair(
                    summary=summary_before,
                    end_day=resolved_end_day,
                    max_repair_days=max(1, min(int(max_repair_days), 5)),
                    recent_missing=recent_missing,
                )
                result["repair"] = repair
                if missing > 0 or repair.get("status") != "not_needed":
                    result["status"] = "partial"

        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        if not dry_run:
            _write_json(RECEIPT_PATH, result)
        return result
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        result = {
            "schema_version": "ai_data_health_receipt_v1",
            "status": "failed",
            "mode": mode,
            "end_day": resolved_end_day,
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "error": str(exc),
        }
        if not dry_run:
            _write_json(RECEIPT_PATH, result)
        return result
    finally:
        if not dry_run:
            _shutdown_health_check_services()
        if lock is not None:
            lock.release()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("daily", "weekly"), default="daily")
    parser.add_argument("--end-day", default="")
    parser.add_argument("--max-repair-days", type=int, default=5)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    payload = run(
        mode=str(args.mode),
        end_day=str(args.end_day),
        max_repair_days=int(args.max_repair_days),
        dry_run=bool(args.dry_run),
    )
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0 if str(payload.get("status")) in {"success", "audited", "deferred", "partial"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
