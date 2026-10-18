from __future__ import annotations

import csv
import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

from .context_utils import dedup_keep_order, find_completed_task_metadata
from .snapshot_utils import get_runtime_dir, write_json
from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType

if TYPE_CHECKING:
    from .context_utils import CompletedTaskLike
else:
    try:
        from .context_utils import CompletedTaskLike as CompletedTaskLike
    except ImportError:
        # A long-running scheduler may still hold an older context_utils module in memory.
        CompletedTaskLike = object

BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
TRADE_EXECUTABILITY_SNAPSHOT_GATE_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
TRADER_PLAN_EXPORT_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
    json.JSONDecodeError,
)

JsonDict = dict[str, object]
JsonList = list[object]
JsonRows = list[JsonDict]
DistributionTTrackUsageBoundary = Literal["research_only", "formal_candidate", "formal_active"]


def _is_formal_plan_output_root(output_root: object) -> bool:
    requested_root = Path(str(output_root or "reports/trader_plans"))
    formal_root = Path("reports") / "trader_plans"
    return requested_root.resolve(strict=False) == formal_root.resolve(strict=False)


class _LoggerLike(Protocol):
    def info(self, msg: str, *args: object, **kwargs: object) -> object: ...

    def warning(self, msg: str, *args: object, **kwargs: object) -> object: ...

    def error(self, msg: str, *args: object, **kwargs: object) -> object: ...


class _SchedulerConfigLike(Protocol):
    history_dir: str


class _SchedulerLike(Protocol):
    logger: _LoggerLike
    config: _SchedulerConfigLike
    completed_tasks: Mapping[str, CompletedTaskLike]
    market_env_judge: object | None

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> object: ...


class _GenerateTradingPlanForDateFn(Protocol):
    def __call__(
        self,
        *,
        as_of_date: str,
        trader_types: list[str] | None,
        account_config: object | None,
        output_dir: str,
        plan_inputs: Mapping[str, object] | None,
        prefer_governed_output: bool,
        market_env_judge: object | None = None,
    ) -> object: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _json_rows(value: object) -> JsonRows:
    return [_dict_or_empty(item) for item in value] if isinstance(value, list) else []


def _execute_signal_generation(scheduler: _SchedulerLike, task: DataUpdateTask, trace_id: str) -> bool:
    execute = getattr(scheduler, "execute_signal_generation", None)
    if callable(execute):
        return bool(execute(task, trace_id))
    return bool(scheduler._execute_signal_generation(task, trace_id))  # noqa: SLF001 - compatibility with existing scheduler fakes


def _resolve_gate_version_id(metadata: Mapping[str, object]) -> str:
    return str(metadata.get("gate_version_id") or "gate_v1_preview")


def _resolve_trade_executability_snapshot_gate_required_keys(
    *,
    datasets_default: Iterable[object] | None,
) -> set[str]:
    """Resolve tradability snapshot gate required keys from UnifiedConfigManagerV2 (SSOT).

    Contract:
    - SSOT: config/config.json::trading_plan_generation.trade_executability_snapshot_gate.required_keys
    - Type: list[str]
    - Keys must be a subset of DatasetSpec.key in
      zservices.preflight.raw_snapshot_coverage_audit_service.DATASETS_DEFAULT
    - If not configured: default to {"stk_limit_snapshot", "suspend_snapshot"}.
    """

    default_required = {"stk_limit_snapshot", "suspend_snapshot"}
    allowlist = {str(getattr(s, "key", "")).strip() for s in (datasets_default or [])}
    allowlist = {k for k in allowlist if k}

    # Runtime import to keep module import light and keep tests monkeypatchable.
    from config.unified_config_v2 import get_config_value

    raw = get_config_value(
        "trading_plan_generation.trade_executability_snapshot_gate.required_keys",
        None,
    )
    if raw is None:
        return set(default_required)
    if not isinstance(raw, list):
        raise RuntimeError(
            "invalid_config: trading_plan_generation.trade_executability_snapshot_gate.required_keys "
            "must be a list[str]"
        )

    keys: list[str] = []
    for v in raw:
        if isinstance(v, str) and v.strip():
            keys.append(v.strip())
    if not keys:
        raise RuntimeError(
            "invalid_config: trading_plan_generation.trade_executability_snapshot_gate.required_keys is empty"
        )

    unknown = sorted({k for k in set(keys) if k not in allowlist})
    if unknown:
        raise RuntimeError(
            "invalid_config: tradability snapshot gate required_keys contains unknown keys: "
            f"{unknown}"
        )

    return set(keys)


def _safe_int(raw: object, default: int = 0) -> int:
    try:
        value = raw if raw is not None else default
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _safe_float(raw: object, default: float = 0.0) -> float:
    try:
        value = raw if raw is not None else default
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _summarize_trade_executability_snapshot_gate_report(
    *,
    rep: Mapping[str, object],
    required_keys: set[str],
) -> JsonDict:
    summ = _dict_or_empty(rep.get("summary"))
    missing_required_total = _safe_int(summ.get("missing_required_total"))
    missing_latest_total = _safe_int(
        summ.get("missing_required_latest_expected_total"),
        default=missing_required_total,
    )
    missing_tail5_total = _safe_int(summ.get("missing_required_tail5_total"))

    missing_latest_keys = [
        str(k)
        for k in _list_or_empty(summ.get("datasets_missing_latest_expected"))
        if str(k).strip()
    ]
    missing_tail5_keys = [
        str(k)
        for k in _list_or_empty(summ.get("datasets_missing_tail5"))
        if str(k).strip()
    ]

    dataset_diag_by_key: dict[str, JsonDict] = {}
    try:
        ds = _list_or_empty(rep.get("datasets"))
        for r in ds:
            if not isinstance(r, dict):
                continue
            k = str(r.get("key") or "")
            if not k:
                continue
            if bool(r.get("missing_latest_expected_open_day")):
                missing_latest_keys.append(k)
            if r.get("missing_trailing_open_days"):
                missing_tail5_keys.append(k)
            dataset_diag_by_key[k] = {
                "latest_expected_open_day": r.get("latest_expected_open_day"),
                "latest_present_day": r.get("latest_present_day"),
                "missing_latest_expected_open_day": r.get("missing_latest_expected_open_day"),
                "trailing_expected_open_days": r.get("trailing_expected_open_days"),
                "missing_trailing_open_days": r.get("missing_trailing_open_days"),
                "open_days_in_window": r.get("open_days_in_window"),
                "present_in_window": r.get("present_in_window"),
                "missing_in_window": r.get("missing_in_window"),
                "missing_sample": r.get("missing_sample"),
                "missing_tail_sample": r.get("missing_tail_sample"),
                "dir": r.get("dir"),
                "note": r.get("note"),
            }
    except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS:
        missing_latest_keys = []
        missing_tail5_keys = []

    missing_latest_keys = sorted({k for k in missing_latest_keys if k in required_keys})
    missing_tail5_keys = sorted({k for k in missing_tail5_keys if k in required_keys})
    return {
        "missing_required_total": int(missing_required_total),
        "missing_required_latest_expected_total": int(missing_latest_total),
        "missing_required_tail5_total": int(missing_tail5_total),
        "latest_expected_open_day": summ.get("latest_expected_open_day"),
        "trailing_expected_open_days": summ.get("trailing_expected_open_days"),
        "missing_latest_expected_keys": missing_latest_keys,
        "missing_tail5_keys": missing_tail5_keys,
        # Backward-compatible alias: hard-blocking missing keys only.
        "missing_keys": missing_latest_keys,
        "dataset_diag_by_key": dataset_diag_by_key,
    }


def _resolve_prefer_governed_output(metadata: Mapping[str, object]) -> bool:
    raw = metadata.get("prefer_governed_output")
    return False if raw is None else bool(raw)


def _resolve_accounting_health_gate_enabled(metadata: Mapping[str, object]) -> bool:
    raw = metadata.get("accounting_health_gate_enabled")
    return True if raw is None else bool(raw)


def _summarize_accounting_health_report(report: Mapping[str, object], *, as_of_date: str) -> JsonDict:
    summary = _dict_or_empty(report.get("summary"))
    paths = _dict_or_empty(report.get("paths"))
    return {
        "enabled": True,
        "status": str(report.get("status") or "fail"),
        "as_of_date": str(as_of_date),
        "snapshot_as_of_date": str(summary.get("as_of_date") or ""),
        "failures": [str(item) for item in _list_or_empty(report.get("failures"))],
        "warnings": [str(item) for item in _list_or_empty(report.get("warnings"))],
        "cash": summary.get("cash"),
        "current_portfolio_value": summary.get("current_portfolio_value"),
        "derived_holding_value": summary.get("derived_holding_value"),
        "priced_holding_value": summary.get("priced_holding_value"),
        "duplicate_official_physical_fill_count": summary.get("duplicate_official_physical_fill_count"),
        "account_snapshot_formal_missing_count": summary.get("account_snapshot_formal_missing_count"),
        "account_snapshot_has_seat_cash_by_id": summary.get("account_snapshot_has_seat_cash_by_id"),
        "snapshot_path": paths.get("snapshot"),
    }


def _run_accounting_health_gate(*, as_of_date: str) -> JsonDict:
    from tools.checks.accounting_health_check import build_accounting_health_report

    report = build_accounting_health_report(Path("."))
    if not isinstance(report, dict):
        raise RuntimeError("accounting_health_gate_failed: report_invalid")

    gate_summary = _summarize_accounting_health_report(report, as_of_date=str(as_of_date))
    failures = [str(item) for item in _list_or_empty(gate_summary.get("failures"))]
    snapshot_as_of_date = str(gate_summary.get("snapshot_as_of_date") or "")
    if snapshot_as_of_date and snapshot_as_of_date != str(as_of_date):
        failures.append(
            "account_snapshot_as_of_date_mismatch:"
            f"snapshot={snapshot_as_of_date},plan={as_of_date}"
        )
    if str(report.get("status") or "").lower() != "ok" or failures:
        gate_summary["status"] = "fail"
        gate_summary["failures"] = failures
        raise RuntimeError(
            "accounting_health_gate_failed: "
            f"as_of_date={as_of_date} failures={failures}"
        )
    gate_summary["status"] = "ok"
    return gate_summary


def _resolve_distribution_t_track_adjustment_enabled(metadata: Mapping[str, object]) -> bool:
    raw = metadata.get("distribution_t_track_adjustment_enabled")
    return False if raw is None else bool(raw)


def _resolve_distribution_t_track_usage_boundary(
    metadata: Mapping[str, object],
) -> DistributionTTrackUsageBoundary:
    raw = str(metadata.get("distribution_t_track_usage_boundary") or "research_only").strip().lower()
    if raw == "research_only":
        return "research_only"
    if raw == "formal_candidate":
        return "formal_candidate"
    if raw == "formal_active":
        return "formal_active"
    return "research_only"


def _resolve_distribution_t_track_refresh_brief(metadata: Mapping[str, object]) -> bool:
    raw = metadata.get("distribution_t_track_refresh_trading_plan_brief")
    return False if raw is None else bool(raw)


def _resolve_distribution_t_track_refresh_signals(metadata: Mapping[str, object]) -> bool:
    raw = metadata.get("distribution_t_track_refresh_daily_signals")
    return False if raw is None else bool(raw)


def _resolve_distribution_t_track_formal_active_signoff(metadata: Mapping[str, object]) -> bool:
    raw = metadata.get("distribution_t_track_formal_active_manual_signoff_approved")
    return False if raw is None else bool(raw)


def _resolve_distribution_t_track_formal_active_auto_signoff(metadata: Mapping[str, object]) -> bool:
    raw = metadata.get("distribution_t_track_formal_active_auto_signoff_approved")
    return False if raw is None else bool(raw)


def _resolve_distribution_t_track_effective_usage_boundary(
    *,
    requested_usage_boundary: DistributionTTrackUsageBoundary,
    runtime_dir: Path,
    metadata: Mapping[str, object],
) -> tuple[DistributionTTrackUsageBoundary, JsonDict]:
    if requested_usage_boundary != "formal_active":
        return requested_usage_boundary, {
            "requested_usage_boundary": requested_usage_boundary,
            "effective_usage_boundary": requested_usage_boundary,
            "formal_active_signoff_required": False,
            "formal_active_allowed": requested_usage_boundary != "formal_active",
        }

    pre_review_path = runtime_dir / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json"
    pre_review_payload: JsonDict = {}
    try:
        if pre_review_path.exists():
            loaded = json.loads(pre_review_path.read_text(encoding="utf-8"))
            pre_review_payload = loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        pre_review_payload = {}

    review_summary = _dict_or_empty(pre_review_payload.get("review_summary"))
    manual_signoff_approved = _resolve_distribution_t_track_formal_active_signoff(metadata)
    auto_signoff_approved = _resolve_distribution_t_track_formal_active_auto_signoff(metadata)
    signoff_approved = bool(manual_signoff_approved or auto_signoff_approved)
    pre_review_ready = (
        str(review_summary.get("review_status") or "") == "ready_for_manual_formal_candidate_review"
        and str(review_summary.get("recommended_usage_boundary") or "") == "formal_candidate"
        and bool(review_summary.get("formal_candidate_ready"))
    )
    allowed = bool(signoff_approved and pre_review_ready)
    effective: DistributionTTrackUsageBoundary = "formal_active" if allowed else "formal_candidate"
    blockers: list[str] = []
    if not signoff_approved:
        blockers.append("formal_active_manual_signoff_missing")
    if not pre_review_ready:
        blockers.append("formal_pre_review_not_ready")
    return effective, {
        "requested_usage_boundary": requested_usage_boundary,
        "effective_usage_boundary": effective,
        "formal_active_signoff_required": True,
        "formal_active_allowed": allowed,
        "formal_active_manual_signoff_approved": manual_signoff_approved,
        "formal_active_auto_signoff_approved": auto_signoff_approved,
        "formal_active_signoff_source": (
            "manual"
            if manual_signoff_approved
            else "auto"
            if auto_signoff_approved
            else "missing"
        ),
        "formal_active_blocking_reasons": blockers,
        "formal_pre_review_path": pre_review_path.as_posix(),
        "formal_pre_review_status": str(review_summary.get("review_status") or ""),
    }


def _refresh_distribution_t_track_adjustment_after_plan_export(
    scheduler: _SchedulerLike,
    *,
    task: DataUpdateTask,
    trace_id: str,
    as_of_date: str,
) -> None:
    if not _resolve_distribution_t_track_adjustment_enabled(task.metadata):
        return

    trigger_reason = "trader_plan_export_plan_files_persisted"
    requested_usage_boundary = _resolve_distribution_t_track_usage_boundary(task.metadata)
    refresh_brief = _resolve_distribution_t_track_refresh_brief(task.metadata)
    refresh_signals = _resolve_distribution_t_track_refresh_signals(task.metadata)
    signal_output_root = str(task.metadata.get("distribution_t_track_signal_output_root") or "runtime_data/daily_signals")

    try:
        from zservices.preflight.distribution_t_track_plan_adjustment_service import (
            generate_distribution_t_track_plan_adjustment,
        )
        from zservices.preflight.trading_plan_briefing_service import (
            generate_trading_plan_briefing_report,
        )

        runtime_dir = get_runtime_dir(scheduler.config.history_dir)
        plan_root = str(task.metadata.get("plan_output_root") or "reports/trader_plans")
        usage_boundary, boundary_guard = _resolve_distribution_t_track_effective_usage_boundary(
            requested_usage_boundary=requested_usage_boundary,
            runtime_dir=runtime_dir,
            metadata=task.metadata,
        )
        payload = generate_distribution_t_track_plan_adjustment(
            as_of_date=str(as_of_date),
            runtime_root=runtime_dir.as_posix(),
            plan_root=plan_root,
            repo_root=".",
            usage_boundary=usage_boundary,
            write=True,
        )
        adjustment = _dict_or_empty(payload.get("distribution_plan_adjustment"))
        refresh_meta: JsonDict = {
            "status": str(payload.get("status") or ""),
            "trigger_reason": trigger_reason,
            "producer_task_type": "trader_plan_export",
            "producer_trace_id": str(trace_id or ""),
            "enabled": True,
            "requested_usage_boundary": requested_usage_boundary,
            "usage_boundary": usage_boundary,
            "boundary_guard": boundary_guard,
            "refresh_trading_plan_brief": refresh_brief,
            "refresh_daily_signals": refresh_signals,
            "adjustment_status": str(adjustment.get("adjustment_status") or ""),
            "baseline_plan_path": str(adjustment.get("baseline_plan_path") or ""),
            "final_plan_path": str(adjustment.get("final_plan_path") or ""),
            "adopted_formal_plan_path": str(
                adjustment.get("adopted_formal_plan_path")
                or adjustment.get("default_plan_path_after_apply")
                or ""
            ),
            "adjusted_symbol_count": int(len(_list_or_empty(adjustment.get("adjusted_symbols")))),
            "blocked_symbol_count": int(len(_list_or_empty(adjustment.get("blocked_symbols")))),
        }
        if refresh_brief:
            brief = generate_trading_plan_briefing_report(
                as_of_date=str(as_of_date),
                write=True,
                plan_root=plan_root,
                output_root=runtime_dir.as_posix(),
            )
            refresh_meta["trading_plan_brief_refresh"] = {
                "status": str(brief.get("status") or ""),
                "output_path": (runtime_dir / "trading_plan_brief_last.json").as_posix(),
            }
        if refresh_signals:
            signal_task = DataUpdateTask(
                task_id=f"{task.task_id}_distribution_t_track_signal",
                task_type=DataUpdateTaskType.SIGNAL_GENERATION,
                priority=task.priority,
                metadata={
                    "workflow_id": str(task.metadata.get("workflow_id") or ""),
                    "as_of_date": str(as_of_date),
                    "plan_output_root": plan_root,
                    "output_path": signal_output_root,
                    "primary_trader_type": "default",
                    "request_id": str(task.metadata.get("request_id") or ""),
                    "request_source": str(task.metadata.get("request_source") or ""),
                },
            )
            signal_ok = _execute_signal_generation(
                scheduler,
                signal_task,
                f"{trace_id}_distribution_t_track_signal",
            )
            signal_meta = signal_task.metadata.get("signal_generation")
            refresh_meta["daily_signals_refresh"] = {
                "ok": signal_ok,
                "status": (
                    str(signal_meta.get("status") or "")
                    if isinstance(signal_meta, dict)
                    else ""
                ),
                "output_path": (
                    str(signal_meta.get("output_path") or "")
                    if isinstance(signal_meta, dict)
                    else ""
                ),
                "reason": (
                    str(signal_meta.get("reason") or "")
                    if isinstance(signal_meta, dict)
                    else ""
                ),
            }
        task.metadata["distribution_t_track_adjustment_refresh"] = refresh_meta
    except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover - defensive
        task.metadata["distribution_t_track_adjustment_refresh"] = {
            "status": "distribution_t_track_adjustment_refresh_failed",
            "trigger_reason": trigger_reason,
            "producer_task_type": "trader_plan_export",
            "producer_trace_id": str(trace_id or ""),
            "enabled": True,
            "requested_usage_boundary": requested_usage_boundary,
            "usage_boundary": requested_usage_boundary,
            "refresh_trading_plan_brief": refresh_brief,
            "refresh_daily_signals": refresh_signals,
            "error": str(exc),
        }


def _refresh_held_action_score_shadow_after_plan_export(
    scheduler: _SchedulerLike,
    *,
    task: DataUpdateTask,
    trace_id: str,
    as_of_date: str,
    plan_files: list[str],
) -> None:
    trigger_reason = "trader_plan_export_plan_files_persisted"
    if not plan_files:
        task.metadata["held_action_score_refresh"] = {
            "status": "skipped_no_plan_files",
            "trigger_reason": trigger_reason,
            "producer_task_type": "trader_plan_export",
            "producer_trace_id": str(trace_id or ""),
            "formal_use_allowed": False,
        }
        return

    try:
        from pathlib import Path

        from zservices.preflight.held_action_score_report_service import (
            build_held_action_score_refresh_summary,
            generate_held_action_score_report,
        )

        runtime_dir = get_runtime_dir(scheduler.config.history_dir)
        reports_root = Path(
            str(task.metadata.get("plan_output_root") or "reports/trader_plans")
        )
        refresh_report = generate_held_action_score_report(
            input_root=runtime_dir,
            output_root=runtime_dir,
            reports_root=reports_root,
            as_of_date=str(as_of_date),
            write=True,
            producer_task_type="trader_plan_export",
            producer_trace_id=str(trace_id or ""),
        )
        refresh_summary = build_held_action_score_refresh_summary(refresh_report)
        refresh_summary["trigger_reason"] = trigger_reason
        refresh_summary["plan_files"] = int(len(plan_files))
        refresh_summary["reports_root"] = reports_root.as_posix()
        task.metadata["held_action_score_refresh"] = refresh_summary
    except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover - defensive
        task.metadata["held_action_score_refresh"] = {
            "status": "held_action_score_refresh_failed",
            "trigger_reason": trigger_reason,
            "producer_task_type": "trader_plan_export",
            "producer_trace_id": str(trace_id or ""),
            "formal_use_allowed": False,
            "error": str(exc),
        }


def _refresh_held_action_formal_candidate_evidence_after_plan_export(
    scheduler: _SchedulerLike,
    *,
    task: DataUpdateTask,
    trace_id: str,
    plan_files: list[str],
) -> None:
    trigger_reason = "trader_plan_export_plan_files_persisted"
    if not plan_files:
        task.metadata["held_action_formal_candidate_evidence_refresh"] = {
            "status": "skipped_no_plan_files",
            "trigger_reason": trigger_reason,
            "producer_task_type": "trader_plan_export",
            "producer_trace_id": str(trace_id or ""),
            "formal_use_allowed": False,
        }
        return

    try:
        from pathlib import Path

        from zservices.preflight.held_action_formal_candidate_evidence_service import (
            discover_formal_candidate_reports_roots,
            generate_held_action_formal_candidate_evidence,
        )

        runtime_dir = get_runtime_dir(scheduler.config.history_dir)
        reports_root = Path(
            str(task.metadata.get("plan_output_root") or "reports/trader_plans")
        )
        reports_roots = discover_formal_candidate_reports_roots(
            repo_root=Path.cwd(),
            runtime_dir=runtime_dir,
            include_replay=False,
        )
        if reports_root.exists():
            reports_roots = [reports_root, *[item for item in reports_roots if item.as_posix() != reports_root.as_posix()]]
        max_dates_per_root = _safe_int(
            task.metadata.get("held_formal_candidate_max_dates_per_root"),
            30,
        )
        evidence = generate_held_action_formal_candidate_evidence(
            input_root=runtime_dir,
            output_root=runtime_dir,
            reports_roots=reports_roots,
            max_dates_per_root=max_dates_per_root,
            write=True,
            history_keep=10,
            example_limit=20,
        )
        summary = _dict_or_empty(evidence.get("summary"))
        totals = _dict_or_empty(evidence.get("totals"))
        artifacts = _dict_or_empty(evidence.get("artifacts"))
        by_root = _list_or_empty(evidence.get("by_root"))
        source_kind_counts: dict[str, int] = {}
        for row in by_root:
            if not isinstance(row, dict):
                continue
            key = str(row.get("source_kind") or "unknown")
            source_kind_counts[key] = int(source_kind_counts.get(key) or 0) + 1
        task.metadata["held_action_formal_candidate_evidence_refresh"] = {
            "status": str(evidence.get("status") or ""),
            "trigger_reason": trigger_reason,
            "producer_task_type": "trader_plan_export",
            "producer_trace_id": str(trace_id or ""),
            "formal_use_allowed": False,
            "headline": str(summary.get("headline") or ""),
            "dates_scanned": _safe_int(totals.get("dates_scanned")),
            "held_action_count": _safe_int(totals.get("held_action_count")),
            "formal_candidate_allowed_count": _safe_int(totals.get("formal_candidate_allowed_count")),
            "reports_root_count": int(len(reports_roots)),
            "reports_root_source_kind_counts": source_kind_counts,
            "max_dates_per_root": int(max_dates_per_root),
            "last_path": str(artifacts.get("last_path") or ""),
        }
    except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover - defensive
        task.metadata["held_action_formal_candidate_evidence_refresh"] = {
            "status": "held_action_formal_candidate_evidence_refresh_failed",
            "trigger_reason": trigger_reason,
            "producer_task_type": "trader_plan_export",
            "producer_trace_id": str(trace_id or ""),
            "formal_use_allowed": False,
            "error": str(exc),
        }


def _plan_path_for(plan_dir: str, trader_type: str | None) -> str:
    if trader_type is None:
        from zservices.trading.trading_plan_generation_shared import plan_path_for

        return str(plan_path_for(plan_dir, None))
    name = f"trading_plan_{trader_type}.json"
    return os.path.join(plan_dir, name)


def _resolve_current_formal_team_plan_file(plan_dir: str) -> str | None:
    from zservices.trading.trading_plan_generation_shared import (
        resolve_current_formal_team_plan_path,
    )

    resolved = resolve_current_formal_team_plan_path(plan_dir)
    if resolved is None:
        return None
    return str(resolved)


def _load_default_plan_inputs_payload(plan_dir: str) -> JsonDict | None:
    path = _resolve_current_formal_team_plan_file(plan_dir)
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    plan_inputs = _dict_or_empty(payload.get("plan_inputs"))
    default_payload_obj = plan_inputs.get("default")
    if not isinstance(default_payload_obj, dict):
        return None
    default_payload = dict(default_payload_obj)
    return json.loads(json.dumps(default_payload, ensure_ascii=False))


def _build_plan_inputs_for_trader(
    *,
    as_of_date: str,
    trader_type: str,
    selected_symbols: list[str] | None,
    selected_symbols_by_trader: dict[str, list[str]] | None,
    excluded_symbols: list[str] | None = None,
    stock_selection_snapshot_paths: dict[str, str] | None = None,
    governance_by_trader: Mapping[str, Mapping[str, object]] | None = None,
) -> JsonDict | None:
    # Phase A: CandidatePool is NOT an order list. Legacy `candidate_symbols` plan_inputs
    # support is removed; trading plan generation must resolve candidates via CandidatePool facts.
    candidates: list[str] = []
    if selected_symbols_by_trader and trader_type in selected_symbols_by_trader:
        raw = selected_symbols_by_trader.get(trader_type) or []
        if isinstance(raw, list):
            candidates = [str(s) for s in raw if str(s)]
    elif selected_symbols:
        candidates = [str(s) for s in selected_symbols if str(s)]

    # Stage5(A) consistency: if per-trader governance is missing, fall back to default.
    gov_map = governance_by_trader or {}
    gov = gov_map.get(trader_type) or gov_map.get("default")

    # 关键：即使 candidates 暂时为空，只要有 stock_selection_snapshot_paths，
    # 也必须把 snapshot 路径写入 candidate_pool 以便下游按 SSOT 读取并派生信号
    # （避免 per-trader 计划落盘为空导致离线评估 empty_universe）。
    candidate_pool: JsonDict | None = None
    if candidates or stock_selection_snapshot_paths:
        candidate_pool = {"count": int(len(candidates)), "preview": candidates[:10]}
        if stock_selection_snapshot_paths:
            candidate_pool["stock_selection_snapshot_paths"] = dict(stock_selection_snapshot_paths)
        if excluded_symbols:
            candidate_pool["excluded_symbols"] = [str(s) for s in excluded_symbols if str(s)]
            candidate_pool["excluded_reason"] = "local_market_data_preflight.insufficient_history"

    return {
        trader_type: {
            "as_of_date": as_of_date,
            "trader_type": trader_type,
            "candidate_pool": candidate_pool,
            "governance": dict(gov) if isinstance(gov, dict) and gov else None,
        }
    }


def _build_plan_inputs_default(
    *,
    as_of_date: str,
    selected_symbols: list[str] | None,
    selected_symbols_by_trader: dict[str, list[str]] | None,
    excluded_symbols: list[str] | None = None,
    stock_selection_snapshot_paths: dict[str, str] | None = None,
    governance_by_trader: Mapping[str, Mapping[str, object]] | None = None,
) -> JsonDict | None:
    # Phase A: CandidatePool is NOT an order list. Legacy `candidate_symbols` plan_inputs
    # support is removed; trading plan generation must resolve candidates via CandidatePool facts.
    candidates: list[str] = [str(s) for s in (selected_symbols or []) if str(s)]
    if not candidates and selected_symbols_by_trader:
        merged = dedup_keep_order(
            [str(sym) for syms in selected_symbols_by_trader.values() for sym in syms]
        )
        candidates = [str(s) for s in merged if str(s)]
    if not candidates and not stock_selection_snapshot_paths:
        return None

    # 关键：默认计划也允许 `仅凭 snapshot paths` 生成（按 SSOT 读取），以避免因 plan_inputs
    # 合并逻辑缺失导致 default/team 计划无法定位 snapshot。
    candidate_pool: JsonDict = {"count": int(len(candidates)), "preview": candidates[:10]}
    if stock_selection_snapshot_paths:
        candidate_pool["stock_selection_snapshot_paths"] = dict(stock_selection_snapshot_paths)
    if excluded_symbols:
        candidate_pool["excluded_symbols"] = [str(s) for s in excluded_symbols if str(s)]
        candidate_pool["excluded_reason"] = "local_market_data_preflight.insufficient_history"

    gov_default = (governance_by_trader or {}).get("default") or {}
    return {
        "default": {
            "as_of_date": as_of_date,
            "trader_type": "default",
            "candidate_pool": candidate_pool,
            "governance": dict(gov_default) if isinstance(gov_default, dict) and gov_default else None,
        }
    }


def _collect_plan_files(
    *,
    plan_dir: str,
    mode: str,
    trader_types: list[str] | None,
    as_of_date: str,
    selected_symbols: list[str] | None,
    selected_symbols_by_trader: dict[str, list[str]] | None,
    excluded_symbols: list[str] | None,
    stock_selection_snapshot_paths: dict[str, str] | None,
    governance_by_trader: Mapping[str, Mapping[str, object]] | None,
    account_config: object | None,
    prefer_governed_output: bool,
    generate_trading_plan_for_date: _GenerateTradingPlanForDateFn,
    market_env_judge: object | None,
    trace_id: str,
    logger: _LoggerLike,
) -> list[str]:
    plan_files: list[str] = []

    def _ensure_exists(path: str) -> None:
        if os.path.exists(path):
            plan_files.append(path)

    if mode == "read_only":
        if trader_types:
            for tr_type in trader_types:
                _ensure_exists(_plan_path_for(plan_dir, tr_type))
        else:
            resolved_team_path = _resolve_current_formal_team_plan_file(plan_dir)
            if resolved_team_path:
                _ensure_exists(resolved_team_path)
        return plan_files

    if trader_types:
        team_plan_path = _resolve_current_formal_team_plan_file(plan_dir)
        if mode == "force_regenerate" or not team_plan_path:
            logger.info(
                "[%s] 先生成 team 计划，为 per-trader 计划复用统一 seat_state_snapshot "
                "[mode=%s, trader_type=default, canonical_path=%s]",
                trace_id,
                mode,
                _plan_path_for(plan_dir, None),
            )
            default_plan_inputs = _build_plan_inputs_default(
                as_of_date=as_of_date,
                selected_symbols=selected_symbols,
                selected_symbols_by_trader=selected_symbols_by_trader,
                excluded_symbols=excluded_symbols,
                stock_selection_snapshot_paths=stock_selection_snapshot_paths,
                governance_by_trader=governance_by_trader,
            )
            generate_trading_plan_for_date(
                as_of_date=as_of_date,
                trader_types=None,
                account_config=account_config,
                output_dir=plan_dir,
                plan_inputs=default_plan_inputs,
                prefer_governed_output=bool(prefer_governed_output),
                market_env_judge=market_env_judge,
            )
            team_plan_path = _resolve_current_formal_team_plan_file(plan_dir)
        if team_plan_path:
            _ensure_exists(team_plan_path)
        default_plan_payload = _load_default_plan_inputs_payload(plan_dir)

        for tr_type in trader_types:
            path = _plan_path_for(plan_dir, tr_type)
            if mode == "force_regenerate" or not os.path.exists(path):
                logger.info(
                    "[%s] 调用 generate_trading_plan_for_date 生成计划 "
                    "[mode=%s, trader_type=%s, path=%s]",
                    trace_id,
                    mode,
                    tr_type,
                    path,
                )
                plan_inputs = _build_plan_inputs_for_trader(
                    as_of_date=as_of_date,
                    trader_type=tr_type,
                    selected_symbols=selected_symbols,
                    selected_symbols_by_trader=selected_symbols_by_trader,
                    excluded_symbols=excluded_symbols,
                    stock_selection_snapshot_paths=stock_selection_snapshot_paths,
                    governance_by_trader=governance_by_trader,
                )
                if isinstance(default_plan_payload, dict) and default_plan_payload:
                    plan_inputs = dict(plan_inputs or {})
                    plan_inputs["default"] = json.loads(json.dumps(default_plan_payload, ensure_ascii=False))
                generate_trading_plan_for_date(
                    as_of_date=as_of_date,
                    trader_types=[tr_type],
                    account_config=account_config,
                    output_dir=plan_dir,
                    plan_inputs=plan_inputs,
                    prefer_governed_output=bool(prefer_governed_output),
                    market_env_judge=market_env_judge,
                )
            _ensure_exists(path)
        return plan_files

    canonical_path = _resolve_current_formal_team_plan_file(plan_dir)
    if mode == "force_regenerate" or not canonical_path:
        logger.info(
            "[%s] 调用 generate_trading_plan_for_date 生成计划 "
            "[mode=%s, trader_type=default, canonical_path=%s]",
            trace_id,
            mode,
            _plan_path_for(plan_dir, None),
        )
        plan_inputs = _build_plan_inputs_default(
            as_of_date=as_of_date,
            selected_symbols=selected_symbols,
            selected_symbols_by_trader=selected_symbols_by_trader,
            excluded_symbols=excluded_symbols,
            stock_selection_snapshot_paths=stock_selection_snapshot_paths,
            governance_by_trader=governance_by_trader,
        )
        generate_trading_plan_for_date(
            as_of_date=as_of_date,
            trader_types=None,
            account_config=account_config,
            output_dir=plan_dir,
            plan_inputs=plan_inputs,
            prefer_governed_output=bool(prefer_governed_output),
            market_env_judge=market_env_judge,
        )
        canonical_path = _resolve_current_formal_team_plan_file(plan_dir)
    if canonical_path:
        _ensure_exists(canonical_path)
    return plan_files


def _resolve_trader_type_label(full_plan: Mapping[str, object], *, path: str) -> str:
    meta = _dict_or_empty(full_plan.get("plan_metadata"))
    trader_type_label = meta.get("trader_type")
    if trader_type_label:
        return str(trader_type_label)

    filename = os.path.basename(path)
    if filename.startswith("trading_plan_") and filename.endswith(".json"):
        return filename[len("trading_plan_") : -len(".json")]
    return "default"


def _load_orders_from_plan_files(
    *,
    plan_files: list[str],
    trace_id: str,
    logger: _LoggerLike,
) -> tuple[
    list[tuple[str, JsonDict, float]],
    float,
    int,
    int,
    int,
    int,
    str | None,
]:
    all_orders: list[tuple[str, JsonDict, float]] = []
    total_value = 0.0
    plan_count = 0
    empty_plan_count = 0
    error_plan_count = 0
    unknown_plan_status_count = 0

    accepted_statuses = {"success", "ok", "no_signals", "risk_blocked"}
    error_statuses = {"error", "failed", "fail"}

    for path in plan_files:
        try:
            with open(path, encoding="utf-8") as f:
                full_plan = json.load(f)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            msg = f"加载计划文件失败: {path}: {exc}"
            logger.error("[%s] %s", trace_id, msg, exc_info=True)
            return [], 0.0, 0, 0, 0, 0, msg

        plan_count += 1
        trader_type_label = _resolve_trader_type_label(full_plan, path=path)

        plan = _dict_or_empty(full_plan.get("trading_plan"))
        orders = _json_rows(plan.get("orders"))
        if not orders:
            empty_plan_count += 1

        plan_status = str(plan.get("status") or "").lower()
        if not plan_status:
            unknown_plan_status_count += 1
        elif plan_status in error_statuses:
            error_plan_count += 1
        elif plan_status not in accepted_statuses:
            unknown_plan_status_count += 1

        for order in orders:
            value = _safe_float(order.get("value"), 0.0)
            total_value += value
            all_orders.append((trader_type_label, order, value))

    if error_plan_count or unknown_plan_status_count:
        msg = (
            "plan_status_invalid: "
            f"error_plan_count={error_plan_count}, "
            f"unknown_plan_status_count={unknown_plan_status_count}"
        )
        logger.error("[%s] %s", trace_id, msg)
        return (
            all_orders,
            total_value,
            plan_count,
            empty_plan_count,
            error_plan_count,
            unknown_plan_status_count,
            msg,
        )

    return (
        all_orders,
        total_value,
        plan_count,
        empty_plan_count,
        error_plan_count,
        unknown_plan_status_count,
        None,
    )


def _aggregate_orders(
    all_orders: list[tuple[str, JsonDict, float]],
) -> dict[tuple[str, str], JsonDict]:
    groups: dict[tuple[str, str], JsonDict] = {}
    for trader_type_label, order, value in all_orders:
        action = order.get("action") or getattr(
            order.get("action_type"),
            "value",
            "unknown",
        )
        action_label = str(action or "unknown")
        key = (trader_type_label, action_label)
        grp = groups.setdefault(
            key,
            {
                "trader_type": trader_type_label,
                "action_type": action_label,
                "orders_count": 0,
                "total_value": 0.0,
            },
        )
        grp["orders_count"] = _safe_int(grp.get("orders_count")) + 1
        grp["total_value"] = _safe_float(grp.get("total_value")) + float(value)
    return groups


def _write_summary_csv(
    *,
    plan_dir: str,
    groups: Mapping[tuple[str, str], Mapping[str, object]],
) -> str:
    summary_path = os.path.join(plan_dir, "trading_plan_summary.csv")
    with open(summary_path, "w", encoding="utf-8", newline="") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(["trader_type", "action_type", "orders_count", "total_value"])
        for grp in groups.values():
            writer.writerow(
                [
                    grp["trader_type"],
                    grp["action_type"],
                    grp["orders_count"],
                    f"{_safe_float(grp.get('total_value'), 0.0):.2f}",
                ]
            )
    return summary_path


def _extract_stock_selection_from_completed_tasks(
    completed_tasks: Mapping[str, CompletedTaskLike],
    workflow_id: str,
) -> tuple[list[str] | None, dict[str, list[str]] | None, dict[str, str] | None]:
    selected_symbols: list[str] | None = None
    selected_symbols_by_trader: dict[str, list[str]] | None = None
    snapshot_paths: dict[str, str] | None = None
    completed_meta = find_completed_task_metadata(
        completed_tasks,
        workflow_id=workflow_id,
        task_type=DataUpdateTaskType.STOCK_SELECTION,
    )
    if not completed_meta:
        return selected_symbols, selected_symbols_by_trader, snapshot_paths

    selection_by_trader = completed_meta.get("stock_selection_by_trader") or {}
    if isinstance(selection_by_trader, dict) and selection_by_trader:
        selected_symbols_by_trader = {}
        for trader_type, payload in selection_by_trader.items():
            if not isinstance(payload, dict):
                continue
            symbols = payload.get("selected_symbols") or []
            if isinstance(symbols, list) and symbols:
                selected_symbols_by_trader[str(trader_type)] = [str(sym) for sym in symbols]

    selection_meta = completed_meta.get("stock_selection") or {}
    if isinstance(selection_meta, dict):
        symbols = selection_meta.get("selected_symbols") or []
        if isinstance(symbols, list) and symbols:
            selected_symbols = [str(sym) for sym in symbols]

    sp = completed_meta.get("stock_selection_snapshot_paths")
    if isinstance(sp, dict) and sp:
        snapshot_paths = {str(k): str(v) for k, v in sp.items()}

    return selected_symbols, selected_symbols_by_trader, snapshot_paths


def _extract_signal_governance_from_completed_tasks(
    completed_tasks: Mapping[str, CompletedTaskLike],
    workflow_id: str,
) -> dict[str, JsonDict]:
    completed_meta = find_completed_task_metadata(
        completed_tasks,
        workflow_id=workflow_id,
        task_type=DataUpdateTaskType.SIGNAL_GENERATION,
    )
    if not completed_meta:
        return {}

    meta = completed_meta.get("signal_generation") or {}
    if not isinstance(meta, dict):
        return {}

    out: dict[str, JsonDict] = {}

    gov = meta.get("governance") or {}
    if isinstance(gov, dict) and gov.get("cap_factor") is not None:
        out["default"] = {
            "grade": str(gov.get("grade", "")),
            "cap_factor": float(gov.get("cap_factor", 1.0) or 1.0),
            "governed_output_path": str(gov.get("governed_output_path", "")),
        }

    by_trader = meta.get("signal_generation_by_trader") or {}
    if isinstance(by_trader, dict):
        for tr_type, payload in by_trader.items():
            if not isinstance(payload, dict):
                continue
            gov2 = payload.get("governance") or {}
            if isinstance(gov2, dict) and gov2.get("cap_factor") is not None:
                out[str(tr_type)] = {
                    "grade": str(gov2.get("grade", "")),
                    "cap_factor": float(gov2.get("cap_factor", 1.0) or 1.0),
                    "governed_output_path": str(gov2.get("governed_output_path", "")),
                }

    return out


def _infer_unique_workflow_id_for_as_of_date(
    completed_tasks: Mapping[str, CompletedTaskLike],
    *,
    as_of_date: str,
    preferred_task_types: tuple[object, ...],
) -> str | None:
    """
    尝试在 workflow_id 缺失时，基于同一调度器实例已完成任务推断唯一 workflow_id。

    约束：只在 `可唯一确定` 时返回，避免把多个工作流误绑定到同一 {as_of_date}。
    """

    def _collect(task_types: tuple[object, ...]) -> list[str]:
        out: list[str] = []
        for t in completed_tasks.values():
            if task_types and getattr(t, "task_type", None) not in task_types:
                continue
            meta = getattr(t, "metadata", {}) or {}
            if not isinstance(meta, dict):
                continue
            if str(meta.get("as_of_date") or "") != str(as_of_date):
                continue
            wid = meta.get("workflow_id")
            if not wid:
                continue
            out.append(str(wid))
        return dedup_keep_order(out)

    # Pass-1：优先从 `会携带 as_of_date 且与 A/B 对照强相关` 的任务类型中推断
    preferred = _collect(preferred_task_types)
    if len(preferred) == 1:
        return preferred[0]

    # Pass-2：兜底，仅当整个 completed_tasks 中对该日期也能唯一确定时才绑定
    any_types = _collect(tuple())
    if len(any_types) == 1:
        return any_types[0]

    return None


def _build_trade_gate_pre_execution_paths(
    *,
    runtime_dir: object,
    as_of_date: str,
    workflow_id: str | None,
) -> dict[str, Path]:
    rt = Path(str(runtime_dir))
    wid = str(workflow_id or "daily_workflow")
    latest = rt / "trade_gate_pre_execution.json"
    history = rt / "trade_gate_pre_execution_history" / f"{as_of_date}_{wid}_trade_gate_pre_execution.json"

    return {
        "runtime_latest": latest,
        "runtime_history": history,
    }


def _build_plan_summary_for_gate(
    *,
    plan_files: list[str],
) -> JsonDict:
    summary: JsonDict = {
        "plan_files": int(len(plan_files)),
        "total_orders": 0,
        "total_value": 0.0,
        "risk_blocked_count": 0,
        "error_plan_count": 0,
        "unknown_plan_status_count": 0,
        "plan_status_invalid": False,
        "by_trader": [],
    }

    accepted_statuses = {"success", "ok", "no_signals", "risk_blocked"}
    error_statuses = {"error", "failed", "fail"}

    by_trader: JsonRows = []
    for path in plan_files:
        try:
            with open(path, encoding="utf-8") as f:
                full_plan = json.load(f)
        except (OSError, json.JSONDecodeError):
            summary["error_plan_count"] = _safe_int(summary.get("error_plan_count")) + 1
            continue

        full_plan_payload = _dict_or_empty(full_plan)
        trader_type_label = _resolve_trader_type_label(full_plan_payload, path=path)
        plan = _dict_or_empty(full_plan_payload.get("trading_plan"))
        orders = _json_rows(plan.get("orders"))
        plan_status = str(plan.get("status") or "").lower()
        plan_reason = plan.get("reason") or full_plan_payload.get("reason") or ""

        v = 0.0
        for order in orders:
            v += _safe_float(order.get("value"), 0.0)

        summary["total_orders"] = _safe_int(summary.get("total_orders")) + int(len(orders))
        summary["total_value"] = _safe_float(summary.get("total_value")) + float(v)

        if not plan_status:
            summary["unknown_plan_status_count"] = _safe_int(summary.get("unknown_plan_status_count")) + 1
        elif plan_status in error_statuses:
            summary["error_plan_count"] = _safe_int(summary.get("error_plan_count")) + 1
        elif plan_status not in accepted_statuses:
            summary["unknown_plan_status_count"] = _safe_int(summary.get("unknown_plan_status_count")) + 1

        if plan_status == "risk_blocked":
            summary["risk_blocked_count"] = _safe_int(summary.get("risk_blocked_count")) + 1

        by_trader.append(
            {
                "trader_type": trader_type_label,
                "status": plan_status,
                "reason": str(plan_reason),
                "orders_count": int(len(orders)),
                "total_value": float(v),
                "path": str(path),
            }
        )

    summary["by_trader"] = by_trader
    summary["plan_status_invalid"] = bool(
        _safe_int(summary.get("error_plan_count")) > 0
        or _safe_int(summary.get("unknown_plan_status_count")) > 0
    )
    return summary


def _persist_trader_plan_summary_snapshot(
    scheduler: _SchedulerLike,
    *,
    as_of_date: str,
    summary: Mapping[str, object],
    trace_id: str,
    logger: _LoggerLike,
) -> None:
    try:
        runtime_dir = get_runtime_dir(scheduler.config.history_dir)
        write_json(
            runtime_dir / "trader_plan_summary.json",
            {
                "as_of_date": as_of_date,
                "summary": summary,
            },
        )
    except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover - 观测增强兜底
        logger.warning(
            "[%s] 写入 Trader 计划汇总状态快照失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )


def _prepare_ai_trading_decision_shadow_after_plan_export(
    scheduler: _SchedulerLike,
    *,
    task: DataUpdateTask,
    trace_id: str,
    as_of_date: str,
    output_root: object,
    formal_plan_path: str | None,
) -> None:
    """Best-effort prepare the unique A-track AI decision day after formal export succeeds."""
    logger = scheduler.logger
    metadata: JsonDict = {
        "status": "unavailable",
        "as_of_date": str(as_of_date),
        "track_id": "A",
        "research_only": True,
    }
    task.metadata["ai_trading_decision_shadow"] = metadata
    if not _is_formal_plan_output_root(output_root):
        metadata["status"] = "skipped"
        metadata["reason"] = "non_formal_plan_output_root"
        return
    project_root = Path.cwd()
    research_root_raw = task.metadata.get("ai_trading_decision_research_root")
    research_root = (
        str(research_root_raw)
        if str(research_root_raw or "").strip()
        else "ai_trading/runtime"
    )
    try:
        from zservices.preflight.ai_trading_decision_exchange_service import (
            DEFAULT_POLICY_PATH,
            DEFAULT_RESEARCH_ROOT,
            load_ai_trading_decision_policy,
        )
        from zservices.preflight.ai_trading_decision_shadow_service import (
            AI_SHADOW_PREPARE_STAGE,
            persist_ai_trading_decision_prepare_incident,
            prepare_ai_trading_decision_shadow_day,
        )

        policy_path_raw = task.metadata.get("ai_trading_decision_policy_path")
        policy_path = (
            str(policy_path_raw)
            if str(policy_path_raw or "").strip()
            else DEFAULT_POLICY_PATH
        )
        policy = load_ai_trading_decision_policy(
            project_root=project_root,
            policy_path=policy_path,
        )
        if policy.get("enabled") is not True:
            metadata["status"] = "disabled"
            metadata["policy_version"] = str(policy.get("policy_version") or "")
            return

        if not str(formal_plan_path or "").strip():
            metadata["blockers"] = ["formal_plan_missing_or_invalid"]
            logger.info(
                "[%s] AI research shadow 未准备：正式计划缺失 blockers=%s",
                trace_id,
                metadata["blockers"],
            )
            return

        selector_snapshot_path_raw = task.metadata.get(
            "ai_trading_decision_selector_snapshot_path"
        )
        selector_snapshot_path = (
            str(selector_snapshot_path_raw)
            if str(selector_snapshot_path_raw or "").strip()
            else (
                Path("runtime_data")
                / "stock_selection_history"
                / f"{as_of_date}_stock_selection_by_trader.json"
            ).as_posix()
        )
        market_breadth_path_raw = task.metadata.get(
            "ai_trading_decision_market_breadth_path"
        )
        research_root = (
            str(research_root_raw)
            if str(research_root_raw or "").strip()
            else DEFAULT_RESEARCH_ROOT.as_posix()
        )
        seed_account_root_raw = task.metadata.get(
            "ai_trading_decision_seed_account_root"
        )
        seed_account_root = (
            str(seed_account_root_raw)
            if str(seed_account_root_raw or "").strip()
            else "runtime_data/accounting"
        )
        rl_registry_raw = task.metadata.get(
            "ai_trading_decision_trader_rl_serving_registry_path"
        )
        prepared = prepare_ai_trading_decision_shadow_day(
            as_of_date=str(as_of_date),
            selector_snapshot_path=selector_snapshot_path,
            seed_account_root=seed_account_root,
            project_root=project_root,
            policy_path=policy_path,
            research_root=research_root,
            formal_plan_path=str(formal_plan_path),
            market_breadth_path=(
                str(market_breadth_path_raw)
                if str(market_breadth_path_raw or "").strip()
                else None
            ),
            trader_rl_serving_registry_path=(
                str(rl_registry_raw)
                if str(rl_registry_raw or "").strip()
                else None
            ),
        )
        metadata.update(prepared)
        prepared_status = str(prepared.get("status") or "")
        if prepared_status in {"failed", "input_unavailable"} and not prepared.get(
            "outbox"
        ):
            blockers = prepared.get("blockers")
            blocker_text = ",".join(
                str(item).strip()
                for item in blockers
                if str(item).strip()
            ) if isinstance(blockers, list) else ""
            incident = persist_ai_trading_decision_prepare_incident(
                project_root=project_root,
                research_root=research_root,
                as_of_date=str(as_of_date),
                stage=AI_SHADOW_PREPARE_STAGE,
                error=ValueError(
                    f"shadow_prepare_{prepared_status}"
                    + (f":{blocker_text}" if blocker_text else "")
                ),
                source="scheduler_trader_plan_export",
                formal_plan_path=formal_plan_path,
                trace_id=trace_id,
            )
            metadata["incident_id"] = str(incident.get("incident_id") or "")
            metadata["incident_path"] = str(incident.get("incident_path") or "")
            metadata["incident_sha256"] = str(incident.get("incident_sha256") or "")
    except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:
        metadata["status"] = "failed"
        metadata["error"] = str(exc)
        try:
            from zservices.preflight.ai_trading_decision_shadow_service import (
                AI_SHADOW_PREPARE_STAGE,
                persist_ai_trading_decision_prepare_incident,
            )

            incident = persist_ai_trading_decision_prepare_incident(
                project_root=project_root,
                research_root=research_root,
                as_of_date=str(as_of_date),
                stage=AI_SHADOW_PREPARE_STAGE,
                error=exc,
                source="scheduler_trader_plan_export",
                formal_plan_path=formal_plan_path,
                trace_id=trace_id,
            )
            metadata["incident_id"] = str(incident.get("incident_id") or "")
            metadata["incident_path"] = str(incident.get("incident_path") or "")
            metadata["incident_sha256"] = str(
                incident.get("incident_sha256") or ""
            )
        except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as incident_exc:
            logger.warning(
                "[%s] AI research shadow 故障事件写入失败: %s",
                trace_id,
                incident_exc,
                exc_info=True,
            )
        logger.warning(
            "[%s] AI research shadow 准备失败（不影响正式计划）: %s",
            trace_id,
            exc,
            exc_info=True,
        )


def execute_trader_plan_export(scheduler: _SchedulerLike, task: DataUpdateTask, trace_id: str) -> bool:
    """执行 Trader 计划导出任务。

    当前版本实现:
    - 调用统一入口 `generate_trading_plan_for_date` 生成/更新当日计划文件;
    - 从标准路径加载 full_plan, 按 Trader 类型和操作类型做简单聚合;
    - 输出 CSV 汇总报表, 并在 metadata 中记录摘要信息。

    注意:
    - 不在此处直接调用 PaperTradingVenue 或下单逻辑;
    - 仅消费计划文件, 由上游 RL/Trader/选股主线逻辑负责保证计划质量;
    - 不在本任务中自行做选股或再造一套 Trader 决策逻辑, 避免在 TP-2/TP-3 层
      形成第二条 `隐形选股/决策主线`。
    """
    logger = scheduler.logger
    try:
        import datetime

        from zservices.trading.trading_plan_generation_service import (
            generate_trading_plan_for_date,
        )

        logger.info("[%s] 开始 Trader 计划导出任务...", trace_id)

        requested_as_of_date = str(task.metadata.get("as_of_date") or datetime.date.today().isoformat())
        as_of_date: str = str(requested_as_of_date)
        trader_types_raw = task.metadata.get("trader_types")
        trader_types: list[str] | None = (
            [str(item) for item in trader_types_raw if str(item)]
            if isinstance(trader_types_raw, list)
            else None
        )
        generation_cfg = _dict_or_empty(task.metadata.get("plan_generation"))
        mode = generation_cfg.get("mode", "generate_if_missing")

        gate_version_id = _resolve_gate_version_id(task.metadata)
        task.metadata["gate_version_id"] = gate_version_id

        # NOTE:
        # - `gate_version_id` controls TradeGate *facts* (preview/governed/enforce).
        # - `prefer_governed_output` controls which plan artifact becomes canonical
        #   when governance cap is present (position sizing governance), and must
        #   not be implicitly coupled to gate evolution.
        prefer_governed_output = _resolve_prefer_governed_output(task.metadata)
        task.metadata["prefer_governed_output"] = prefer_governed_output

        # 尝试基于同一工作流中的智能选股结果构造统一候选池（仅作为 TP-2 的只读约束输入）。
        # 说明：
        # - 若当前 DataUpdateScheduler 实例中存在 task_type=STOCK_SELECTION、且
        #   metadata.workflow_id 与本任务一致的已完成任务，则优先使用其中的
        #   stock_selection.selected_symbols 作为 candidate_symbols；
        # - 未找到或构造失败时，不传入 plan_inputs，TP-2 将保持当前行为不变。
        selected_symbols: list[str] | None = None
        selected_symbols_by_trader: dict[str, list[str]] | None = None
        stock_selection_snapshot_paths: dict[str, str] | None = None
        governance_by_trader: dict[str, JsonDict] | None = None

        # Contract-first: if the task already carries explicit snapshot paths (UI/CLI request),
        # prefer them and avoid inferring workflow_id/as_of_date from in-memory completed_tasks.
        explicit_snapshot_paths = task.metadata.get("stock_selection_snapshot_paths")
        has_explicit_snapshot_paths = bool(isinstance(explicit_snapshot_paths, dict) and explicit_snapshot_paths)
        if isinstance(explicit_snapshot_paths, dict) and explicit_snapshot_paths:
            stock_selection_snapshot_paths = {
                str(k): str(v) for k, v in explicit_snapshot_paths.items() if str(v)
            }
            task.metadata["stock_selection_snapshot_paths_source"] = "task_metadata"
            task.metadata["workflow_id_source"] = "skipped_due_to_explicit_snapshot_paths"

        workflow_id = task.metadata.get("workflow_id") if not has_explicit_snapshot_paths else None
        if not has_explicit_snapshot_paths and not workflow_id:
            inferred = _infer_unique_workflow_id_for_as_of_date(
                scheduler.completed_tasks,
                as_of_date=str(as_of_date),
                preferred_task_types=(
                    DataUpdateTaskType.SIGNAL_GENERATION,
                    DataUpdateTaskType.STOCK_SELECTION,
                ),
            )
            if inferred:
                workflow_id = inferred
                # 仅在缺失场景下补齐，降低 A/B 对照 join 不上的风险
                task.metadata["workflow_id"] = str(workflow_id)
                task.metadata["workflow_id_source"] = "inferred_from_completed_tasks"
            else:
                task.metadata["workflow_id_source"] = "missing"

        # Align as_of_date with upstream STOCK_SELECTION effective date (SSOT),
        # otherwise plan generation may see empty local market_data (intraday lag).
        if not has_explicit_snapshot_paths and workflow_id:
            sel_meta = find_completed_task_metadata(
                scheduler.completed_tasks,
                workflow_id=str(workflow_id),
                task_type=DataUpdateTaskType.STOCK_SELECTION,
            )
            if isinstance(sel_meta, dict):
                sel_as_of = sel_meta.get("as_of_date_effective") or sel_meta.get("as_of_date")
                if sel_as_of:
                    as_of_date = str(sel_as_of)
                    task.metadata["as_of_date"] = str(as_of_date)
                    task.metadata["as_of_date_resolution"] = {
                        "requested_as_of_date": str(requested_as_of_date),
                        "effective_as_of_date": str(as_of_date),
                        "source": "stock_selection_task",
                    }

        # Try to extract stock selection snapshots/symbols as early as possible, so we can:
        # - align as_of_date to upstream effective date (SSOT);
        # - run local market data preflight before generating plans (fail-fast).
        if not has_explicit_snapshot_paths and workflow_id:
            try:
                (
                    selected_symbols,
                    selected_symbols_by_trader,
                    stock_selection_snapshot_paths,
                ) = _extract_stock_selection_from_completed_tasks(
                    scheduler.completed_tasks,
                    str(workflow_id),
                )
                if selected_symbols_by_trader:
                    logger.info(
                        "[%s] 从已完成的智能选股任务中获取到 "
                        "candidate_symbols_by_trader, traders=%d",
                        trace_id,
                        len(selected_symbols_by_trader),
                    )
                elif selected_symbols:
                    logger.info(
                        "[%s] 从已完成的智能选股任务中获取到 candidate_symbols, size=%d",
                        trace_id,
                        len(selected_symbols),
                    )

                governance_by_trader = _extract_signal_governance_from_completed_tasks(
                    scheduler.completed_tasks,
                    str(workflow_id),
                )
            except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover - 防御性兜底
                logger.warning(
                    "[%s] 从已完成任务中提取选股结果失败, 将不传入 plan_inputs: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )

        # Align as_of_date with snapshot as_of_date (SSOT), even when workflow_id is missing
        # (e.g., UI/CLI passes explicit snapshot paths).
        from pathlib import Path

        from zservices.preflight.local_data_coverage_service import (
            LocalMarketDataCoverageError,
            ensure_local_stock_daily_covers_trading_day_window,
            extract_stock_selection_snapshot_symbols_and_as_of_date,
            resolve_effective_as_of_date_from_snapshot_paths,
        )

        if stock_selection_snapshot_paths:
            effective_as_of, snap_diag = resolve_effective_as_of_date_from_snapshot_paths(
                snapshot_paths=dict(stock_selection_snapshot_paths),
            )
            task.metadata["stock_selection_snapshot_as_of_date_resolution"] = dict(snap_diag)
            if (
                isinstance(snap_diag, dict)
                and str(snap_diag.get("status") or "").lower() == "error"
            ):
                raise RuntimeError(f"stock_selection_snapshot_as_of_date_mismatch: {snap_diag}")
            if effective_as_of and str(effective_as_of) != str(as_of_date):
                as_of_date = str(effective_as_of)
                task.metadata["as_of_date"] = str(as_of_date)
                task.metadata["as_of_date_resolution"] = {
                    "requested_as_of_date": str(requested_as_of_date),
                    "effective_as_of_date": str(as_of_date),
                    "source": "stock_selection_snapshot",
                }

        # Local market data preflight (fail-fast): verify local stock_daily covers the effective as_of_date.
        # Build a relevant symbol list for preflight (prefer completed_tasks extraction).
        preflight_symbols: list[str] = []
        if isinstance(selected_symbols_by_trader, dict) and selected_symbols_by_trader:
            # IMPORTANT:
            # - Plan generation only evaluates a bounded number of candidates per trader
            #   (TradingPlanGenerationConfig.max_candidate_eval_per_trader).
            # - Stock selection may intentionally emit a larger "explorer" list for training/compare lanes.
            # - Preflight must align with what the trading-plan generator will actually consume; otherwise we either:
            #   (a) silently sample (sample_limit=200) and miss real issues, or
            #   (b) fail-fast due to symbols that are never evaluated by plan generation.
            try:
                from zservices.trading.trading_plan_generation_service import (
                    try_build_trading_plan_generation_config_from_ssot,
                )

                per_trader_cap = int(
                    try_build_trading_plan_generation_config_from_ssot().max_candidate_eval_per_trader
                )
            except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
                per_trader_cap = 60  # fallback to config default (facts-only)

            task.metadata["local_market_data_preflight_symbol_cap_per_trader"] = int(
                max(0, per_trader_cap)
            )
            for _k, syms in selected_symbols_by_trader.items():
                if isinstance(syms, list):
                    clipped = [str(x) for x in syms if str(x)]
                    if per_trader_cap and per_trader_cap > 0:
                        clipped = clipped[: int(per_trader_cap)]
                    preflight_symbols.extend(clipped)
        elif isinstance(selected_symbols, list) and selected_symbols:
            preflight_symbols = [str(x) for x in selected_symbols if str(x)]
        elif stock_selection_snapshot_paths:
            # Fallback: extract symbols directly from snapshot JSONs.
            for _k, p in stock_selection_snapshot_paths.items():
                try:
                    obj = json.loads(Path(str(p)).read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(obj, dict):
                    continue
                syms, _ = extract_stock_selection_snapshot_symbols_and_as_of_date(payload=obj)
                preflight_symbols.extend([str(x) for x in syms if str(x)])

        # Dedup keep order to keep diagnostics stable.
        deduped: list[str] = []
        seen: set[str] = set()
        for s in preflight_symbols:
            sym = str(s).strip()
            if not sym or sym in seen:
                continue
            seen.add(sym)
            deduped.append(sym)
        preflight_symbols = deduped

        try:
            max_h = _safe_int(task.metadata.get("offline_eval_max_horizon_trading_days"), 60)
            # Plan-generation signal evidence uses a calendar-day lookback (local OHLCV window).
            # Keep preflight conservative: require local stock_daily to cover the earliest of:
            # - trading-day horizon window (offline eval replay)
            # - calendar lookback (plan generation evidence)
            cal_lb = task.metadata.get("local_market_data_preflight_calendar_lookback_days")
            if cal_lb is None:
                try:
                    from zservices.trading.trading_plan_generation_service import (
                        try_build_trading_plan_generation_config_from_ssot,
                    )

                    cal_lb = int(
                        try_build_trading_plan_generation_config_from_ssot().candidate_ohlcv_lookback_days
                    )
                except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
                    cal_lb = 0
            cal_lb = _safe_int(cal_lb, 0)
            preflight_diag = ensure_local_stock_daily_covers_trading_day_window(
                symbols=preflight_symbols,
                window_end=str(as_of_date),
                horizon_trading_days=max_h,
                calendar_lookback_days=cal_lb,
                max_insufficient_history_symbols=_safe_int(
                    task.metadata.get("local_market_data_preflight_max_insufficient_history_symbols"),
                    2,
                ),
                max_behind_symbols=_safe_int(task.metadata.get("local_market_data_preflight_max_behind_symbols"), 2),
                sample_limit=200,
                use_cache=True,
                write_report=_is_formal_plan_output_root(
                    task.metadata.get("plan_output_root") or "reports/trader_plans"
                ),
            )
            task.metadata["local_market_data_preflight"] = dict(preflight_diag)
        except LocalMarketDataCoverageError as exc:
            task.metadata["local_market_data_preflight"] = dict(exc.diag)
            diag = exc.diag or {}
            max_date_global = diag.get("max_date_global")
            missing_files = diag.get("missing_files")
            behind_count = diag.get("behind_count")
            insufficient_history = diag.get("insufficient_history")
            hint = (
                "Hint: run UI/data_download(daily) to update local raw snapshots, "
                "then retry TRADER_PLAN_EXPORT."
            )
            try:
                if (
                    _safe_int(missing_files) == 0
                    and _safe_int(behind_count) == 0
                    and _safe_int(insufficient_history) > 0
                ):
                     hint = (
                         "Hint: local history is insufficient for the configured lookback window. "
                         "Consider running UI/data_download(initial_download) to backfill history "
                         "(weekly_redownload is emergency re-download for recent days only; no cron), "
                         "or reduce the candidate universe / adjust thresholds, then retry."
                     )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                pass
            raise RuntimeError(
                "local_market_data_preflight_failed: "
                f"as_of_date={as_of_date} "
                f"max_date_global={max_date_global} "
                f"missing_files={missing_files} "
                f"behind_count={behind_count} "
                f"insufficient_history={insufficient_history}. "
                f"{hint}"
            ) from exc

        # Trade executability snapshot gate (fail-fast; facts-only).
        # Motivation: avoid generating plans when "non-tradable" evidence is missing.
        if bool(task.metadata.get("trade_executability_snapshot_gate_enabled")):
            try:
                from zservices.preflight.raw_snapshot_coverage_audit_service import (
                    DATASETS_DEFAULT,
                    DatasetSpec,
                    generate_raw_snapshot_coverage_audit_report,
                )

                required_keys = _resolve_trade_executability_snapshot_gate_required_keys(
                    datasets_default=DATASETS_DEFAULT,
                )
                specs: list[DatasetSpec] = []
                for dataset_spec in DATASETS_DEFAULT:
                    if str(getattr(dataset_spec, "key", "")) in required_keys:
                        specs.append(
                            DatasetSpec(
                                key=str(dataset_spec.key),
                                rel_dir=str(dataset_spec.rel_dir),
                                filename_regex=str(dataset_spec.filename_regex),
                                required_each_open_day=True,
                                note=str(dataset_spec.note),
                            )
                        )
                out_last = Path("runtime_data") / "trade_executability_snapshot_gate_last.json"
                out_last_posix = out_last.as_posix()
                rep = generate_raw_snapshot_coverage_audit_report(
                    end_day=str(as_of_date),
                    lookback_years=0.0,
                    write=True,
                    out_last=out_last,
                    datasets=specs,
                    readiness_dataset_specs=list(DATASETS_DEFAULT),
                )
                gate_summary = _summarize_trade_executability_snapshot_gate_report(
                    rep=rep if isinstance(rep, dict) else {},
                    required_keys=set(required_keys),
                )
                missing_total = _safe_int(gate_summary.get("missing_required_total"))
                missing_latest_total = _safe_int(gate_summary.get("missing_required_latest_expected_total"))
                missing_keys = _list_or_empty(gate_summary.get("missing_keys"))
                hint = (
                    "Hint: run UI/data_download(daily) to update local raw snapshots "
                    "for stk_limit/suspend, then retry TRADER_PLAN_EXPORT. "
                    f"See report: {out_last_posix}"
                )
                task.metadata["trade_executability_snapshot_gate"] = {
                    "enabled": True,
                    "output_path": out_last_posix,
                    "status": str(rep.get("status") or "") if isinstance(rep, dict) else "error",
                    "missing_required_total": int(missing_total),
                    "missing_required_latest_expected_total": int(missing_latest_total),
                    "missing_required_tail5_total": _safe_int(gate_summary.get("missing_required_tail5_total")),
                    "latest_expected_open_day": gate_summary.get("latest_expected_open_day"),
                    "trailing_expected_open_days": gate_summary.get("trailing_expected_open_days"),
                    "missing_latest_expected_keys": _list_or_empty(gate_summary.get("missing_latest_expected_keys")),
                    "missing_tail5_keys": _list_or_empty(gate_summary.get("missing_tail5_keys")),
                    "missing_keys": missing_keys,
                    "required_keys": sorted([k for k in required_keys if k]),
                    "as_of_date": str(as_of_date),
                    "dataset_diag_by_key": gate_summary.get("dataset_diag_by_key") or {},
                    "hint": hint,
                }
                trade_executability_snapshot_gate = _dict_or_empty(
                    task.metadata.get("trade_executability_snapshot_gate")
                )
                if str(trade_executability_snapshot_gate.get("status") or "") != "success":
                    raise RuntimeError("trade_executability_snapshot_gate_error")
                if missing_latest_total > 0:
                    raise RuntimeError(
                        "trade_executability_snapshot_gate_failed: "
                        f"as_of_date={as_of_date} "
                        f"missing_required_latest_expected_total={missing_latest_total} "
                        f"missing_keys={missing_keys}. "
                        f"{hint}"
                    )
            except TRADE_EXECUTABILITY_SNAPSHOT_GATE_EXCEPTIONS as exc:
                if "trade_executability_snapshot_gate" not in (task.metadata or {}):
                    task.metadata["trade_executability_snapshot_gate"] = {
                        "enabled": True,
                        "error": str(exc),
                    }
                raise

        # Now create output dir based on the final effective as_of_date.
        output_root = task.metadata.get("plan_output_root") or "reports/trader_plans"
        plan_dir = os.path.join(str(output_root), str(as_of_date))
        os.makedirs(plan_dir, exist_ok=True)

        excluded_symbols: list[str] = []
        try:
            pre = task.metadata.get("local_market_data_preflight") or {}
            if isinstance(pre, dict):
                excluded_symbols = [str(s) for s in (pre.get("excluded_symbols") or []) if str(s)]
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            excluded_symbols = []

        # Only the canonical formal plan root may advance the formal account, and
        # read_only inspection must never materialize ledger events.  Research and
        # custom exports share this handler but remain ledger-isolated.
        requested_root = Path(str(output_root))
        if _is_formal_plan_output_root(output_root) and mode != "read_only":
            from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date

            formal_execution = execute_formal_plan_for_date(execution_date=str(as_of_date))
        elif _is_formal_plan_output_root(output_root) and mode == "read_only":
            formal_execution = {
                "status": "skipped",
                "reason": "read_only_plan_generation",
                "execution_date": str(as_of_date),
                "plan_output_root": requested_root.as_posix(),
            }
        else:
            formal_execution = {
                "status": "skipped",
                "reason": "non_formal_plan_output_root",
                "execution_date": str(as_of_date),
                "plan_output_root": requested_root.as_posix(),
            }
        task.metadata["formal_daily_execution"] = {
            key: value
            for key, value in formal_execution.items()
            if key != "account_config"
        }

        # Account snapshot (SSOT) -> account_config (optional).
        # If UI/operator did not provide account_config in task metadata, try to
        # derive it from the local ledger (manual fill receipts + deposits/withdraws).
        supplied_account_config = task.metadata.get("account_config")
        account_config = dict(supplied_account_config) if isinstance(supplied_account_config, dict) else None
        is_formal_root = _is_formal_plan_output_root(output_root)
        if mode == "read_only":
            # Inspection mode must not resolve or materialize the formal account
            # snapshot.  In particular, do not create snapshot history files.
            account_config = None
            task.metadata["account_config_resolution"] = {
                "source": "read_only_inspection",
                "as_of_date": str(as_of_date),
            }
        elif is_formal_root:
            executed_account = formal_execution.get("account_config")
            account_config = dict(executed_account) if isinstance(executed_account, dict) else None
            if account_config is not None:
                if account_config.get("as_of_date") != str(as_of_date):
                    raise RuntimeError("formal_daily_execution_account_config_date_mismatch")
                task.metadata["account_config"] = account_config
                task.metadata["account_config_resolution"] = {
                    "source": "formal_daily_execution_account",
                    "as_of_date": str(as_of_date),
                }
        if mode != "read_only" and is_formal_root and account_config is None:
            try:
                from zservices.accounting.account_snapshot_service import (
                    get_account_snapshot_service,
                )

                svc = get_account_snapshot_service()
                account_config = svc.try_build_account_config(as_of_date=str(as_of_date))
                if isinstance(account_config, dict):
                    task.metadata["account_config"] = account_config
                    task.metadata["account_config_resolution"] = {
                        "source": "existing_account_snapshot_ssot",
                        "as_of_date": str(as_of_date),
                    }
                    logger.info(
                        "[%s] 已直接复用本地 SSOT 账户快照派生 account_config, source=%s",
                        trace_id,
                        str(account_config.get("source") or ""),
                    )
            except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover - best-effort
                logger.warning(
                    "[%s] 从正式账户 SSOT 派生 account_config 失败（随后按 account_config_missing fail-closed）: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )
        elif mode != "read_only" and not is_formal_root and account_config is not None:
            task.metadata["account_config_resolution"] = {
                "source": "explicit_isolated_research_account_config",
                "as_of_date": str(as_of_date),
            }
        # Formal sizing must consume the account snapshot derived from the event ledger.
        # The paper replay report is monitoring/execution evidence, not a fallback wallet.
        # This prevents silent default sizing (e.g., 100000) that would mislead the operator.
        if mode != "read_only" and account_config is None:
            raise RuntimeError(
                f"account_config_missing: as_of_date={as_of_date}; "
                + (
                    "formal_account_snapshot unavailable (check runtime_data/accounting/account_snapshot_last.json; "
                    "paper_trading_last is monitoring-only)"
                    if is_formal_root
                    else "custom/research export requires explicit isolated account_config"
                )
            )

        if mode == "read_only":
            task.metadata["accounting_health_gate"] = {
                "enabled": False,
                "status": "skipped_read_only",
                "as_of_date": str(as_of_date),
            }
        elif _resolve_accounting_health_gate_enabled(task.metadata):
            try:
                task.metadata["accounting_health_gate"] = _run_accounting_health_gate(
                    as_of_date=str(as_of_date),
                )
            except TRADER_PLAN_EXPORT_TASK_EXCEPTIONS as exc:
                if "accounting_health_gate" not in task.metadata:
                    task.metadata["accounting_health_gate"] = {
                        "enabled": True,
                        "status": "fail",
                        "as_of_date": str(as_of_date),
                        "error": str(exc),
                    }
                raise
        else:
            task.metadata["accounting_health_gate"] = {
                "enabled": False,
                "status": "skipped_by_task_metadata",
                "as_of_date": str(as_of_date),
            }

        plan_files = _collect_plan_files(
            plan_dir=plan_dir,
            mode=str(mode),
            trader_types=trader_types,
            as_of_date=as_of_date,
            selected_symbols=selected_symbols,
            selected_symbols_by_trader=selected_symbols_by_trader,
            excluded_symbols=excluded_symbols,
            stock_selection_snapshot_paths=stock_selection_snapshot_paths,
            governance_by_trader=governance_by_trader,
            account_config=account_config,
            prefer_governed_output=prefer_governed_output,
            generate_trading_plan_for_date=generate_trading_plan_for_date,
            market_env_judge=getattr(scheduler, "market_env_judge", None),
            trace_id=trace_id,
            logger=logger,
        )

        # Phase B: ensure a current-formal team plan exists as the primary consumable artifact,
        # even when per-trader plans are requested.
        resolved_team_plan_path = _resolve_current_formal_team_plan_file(plan_dir)
        if trader_types and (
            not resolved_team_plan_path or resolved_team_plan_path not in plan_files
        ):
            default_files = _collect_plan_files(
                plan_dir=plan_dir,
                mode=str(mode),
                trader_types=None,
                as_of_date=as_of_date,
                selected_symbols=selected_symbols,
                selected_symbols_by_trader=selected_symbols_by_trader,
                excluded_symbols=excluded_symbols,
                stock_selection_snapshot_paths=stock_selection_snapshot_paths,
                governance_by_trader=governance_by_trader,
                account_config=account_config,
                prefer_governed_output=prefer_governed_output,
                generate_trading_plan_for_date=generate_trading_plan_for_date,
                market_env_judge=getattr(scheduler, "market_env_judge", None),
                trace_id=trace_id,
                logger=logger,
            )
            for p in default_files:
                if p not in plan_files:
                    plan_files.append(p)

        if mode == "read_only":
            # A read-only export is an inspection of existing artifacts only:
            # no ledger, reports, governance snapshots, paper reports, or AI
            # requests may be produced as a side effect.
            task.metadata["trader_plan_summary"] = {
                "read_only": True,
                "has_plan": bool(plan_files),
                "plan_files": len(plan_files),
                "plan_paths": list(plan_files),
            }
            # 研究侧 A 产物是正式计划的只读派生物；它不写正式账本或订单，
            # 因此不能因本任务的 read_only 模式而静默跳过 prepare。
            _prepare_ai_trading_decision_shadow_after_plan_export(
                scheduler,
                task=task,
                trace_id=trace_id,
                as_of_date=str(as_of_date),
                output_root=output_root,
                formal_plan_path=_resolve_current_formal_team_plan_file(plan_dir),
            )
            return True

        _refresh_distribution_t_track_adjustment_after_plan_export(
            scheduler,
            task=task,
            trace_id=trace_id,
            as_of_date=str(as_of_date),
        )
        _refresh_held_action_score_shadow_after_plan_export(
            scheduler,
            task=task,
            trace_id=trace_id,
            as_of_date=str(as_of_date),
            plan_files=list(plan_files),
        )
        _refresh_held_action_formal_candidate_evidence_after_plan_export(
            scheduler,
            task=task,
            trace_id=trace_id,
            plan_files=list(plan_files),
        )

        # The whole-window paper report is monitoring/research evidence only.
        # Formal fills were already handled by the single-day execution step above.
        try:
            from pathlib import Path

            from zservices.accounting.account_snapshot_service import get_account_snapshot_service
            from zservices.preflight.paper_trading_feedback_service import (
                OUT_LAST_DEFAULT as PAPER_FEEDBACK_LAST,
                generate_paper_trading_feedback_report,
            )
            from zservices.trading.trading_plan_offline_evaluation_service import (
                generate_paper_trading_last_report,
            )

            last_path = Path("runtime_data") / "paper_trading_last.json"
            should_run = True
            if last_path.exists():
                try:
                    payload = json.loads(last_path.read_text(encoding="utf-8"))
                    if (
                        isinstance(payload, dict)
                        and str(payload.get("window_end") or "") == str(as_of_date)
                        and str(payload.get("status") or "").lower() == "ok"
                    ):
                        should_run = False
                except (OSError, json.JSONDecodeError):
                    should_run = True

            if should_run:
                _ = generate_paper_trading_last_report(
                    plan_root="reports/trader_plans",
                    trader_type="default",
                    window_end=str(as_of_date),
                    horizon=260,
                    retention_days=90,
                    write=True,
                )
            # Always (re)write a small feedback summary SSOT for governance consumption.
            _ = generate_paper_trading_feedback_report(write=True)
            task.metadata["paper_trading_feedback"] = {
                "generated": True,
                "output_path": str(PAPER_FEEDBACK_LAST).replace("\\", "/"),
            }
        except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover - best-effort only
            logger.warning(
                "[%s] paper_trading 监控产物生成失败（将忽略，不影响主流程）: %s",
                trace_id,
                exc,
                exc_info=True,
            )
            task.metadata["paper_trading_feedback"] = {
                "generated": False,
                "error": str(exc),
            }

        # 读取 full_plan 进行汇总
        if not plan_files:
            msg = f"计划文件不存在: {plan_dir} 下未找到任何 trading_plan_*.json"
            logger.error("[%s] %s", trace_id, msg)
            summary_payload = {
                "has_plan": False,
                "reason": "plan_file_missing",
                "total_orders": 0,
                "total_value": 0.0,
                "summary_path": "",
                "plan_files": 0,
                "empty_plan_count": 0,
                "error_plan_count": 0,
                "groups": [],
            }
            task.metadata["trader_plan_summary"] = summary_payload

            # 即便没有计划文件, 也写入 runtime 快照, 方便在内省页区分 `未生成 vs 生成失败`
            _persist_trader_plan_summary_snapshot(
                scheduler,
                as_of_date=as_of_date,
                summary=summary_payload,
                trace_id=trace_id,
                logger=logger,
            )
            task.error_message = f"plan_file_missing: {plan_dir}"
            return False

        # Final SSOT (pre-execution): TradeGate facts derived from plan snapshot (preview only)
        try:
            from zservices.trading.trade_gate_service import get_trade_gate_service_factory

            runtime_dir = get_runtime_dir(scheduler.config.history_dir)
            gate_paths = _build_trade_gate_pre_execution_paths(
                runtime_dir=runtime_dir,
                as_of_date=str(as_of_date),
                workflow_id=str(workflow_id) if workflow_id else None,
            )
            plan_summary_for_gate = _build_plan_summary_for_gate(plan_files=plan_files)
            trade_gate_service = get_trade_gate_service_factory().create(gate_version_id=gate_version_id)
            resolved_team_plan_path = _resolve_current_formal_team_plan_file(plan_dir)
            decision = trade_gate_service.decide(
                as_of_date=str(as_of_date),
                trader_type=(
                    "default"
                    if resolved_team_plan_path and resolved_team_plan_path in plan_files
                    else str((trader_types or ["default"])[0])
                ),
                selected_symbols=list(selected_symbols or []),
                plan_summary=plan_summary_for_gate,
                trace_id=str(trace_id),
                workflow_id=str(workflow_id) if workflow_id else None,
            )
            payload = {
                "as_of_date": str(as_of_date),
                "workflow_id": str(workflow_id) if workflow_id else None,
                "trade_gate_pre_execution": decision,
                "plan_summary": plan_summary_for_gate,
            }
            write_json(gate_paths["runtime_latest"], payload)
            write_json(gate_paths["runtime_history"], payload)
            task.metadata["trade_gate_pre_execution"] = {
                "generated": True,
                "gate_version_id": str(gate_version_id),
                "output_path": str(gate_paths["runtime_latest"]).replace("\\", "/"),
                "history_path": str(gate_paths["runtime_history"]).replace("\\", "/"),
            }
        except BEST_EFFORT_PLAN_EXPORT_EXCEPTIONS as exc:  # pragma: no cover
            logger.warning(
                "[%s] 写入 trade_gate_pre_execution 预览事实失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )
            task.metadata["trade_gate_pre_execution"] = {
                "generated": False,
                "gate_version_id": str(gate_version_id),
                "error": str(exc),
            }

        (
            all_orders,
            total_value,
            plan_count,
            empty_plan_count,
            error_plan_count,
            unknown_plan_status_count,
            error_message,
        ) = _load_orders_from_plan_files(plan_files=plan_files, trace_id=trace_id, logger=logger)

        if error_message:
            task.error_message = error_message
            groups = _aggregate_orders(all_orders)
            summary_payload = {
                "has_plan": True,
                "reason": error_message,
                "total_orders": len(all_orders),
                "total_value": total_value,
                "summary_path": "",
                "plan_files": plan_count,
                "empty_plan_count": empty_plan_count,
                "error_plan_count": error_plan_count,
                "unknown_plan_status_count": unknown_plan_status_count,
                "groups": list(groups.values()),
            }
            task.metadata["trader_plan_summary"] = summary_payload
            _persist_trader_plan_summary_snapshot(
                scheduler,
                as_of_date=as_of_date,
                summary=summary_payload,
                trace_id=trace_id,
                logger=logger,
            )
            return False

        if not all_orders:
            logger.info("[%s] 计划中无订单, 输出空汇总。", trace_id)
            summary = {
                "has_plan": True,
                "total_orders": 0,
                "total_value": 0.0,
                "summary_path": "",
                "plan_files": plan_count,
                "empty_plan_count": empty_plan_count,
                "error_plan_count": error_plan_count,
                "unknown_plan_status_count": unknown_plan_status_count,
                "groups": [],
            }
            task.metadata["trader_plan_summary"] = summary

            # 写入 runtime_data 快照, 让内省页可以看到 `计划存在但为空` 的状态
            _persist_trader_plan_summary_snapshot(
                scheduler,
                as_of_date=as_of_date,
                summary=summary,
                trace_id=trace_id,
                logger=logger,
            )
            _prepare_ai_trading_decision_shadow_after_plan_export(
                scheduler,
                task=task,
                    trace_id=trace_id,
                    as_of_date=str(as_of_date),
                    output_root=output_root,
                    formal_plan_path=_resolve_current_formal_team_plan_file(plan_dir),
                )
            return True

        groups = _aggregate_orders(all_orders)
        summary_path = _write_summary_csv(plan_dir=plan_dir, groups=groups)

        # total_orders 需要统计所有计划文件中的订单数量, 而不是最后一个文件的 orders 数量
        summary_payload = {
            "has_plan": True,
            "total_orders": len(all_orders),
            "total_value": total_value,
            "summary_path": summary_path,
            # 辅助诊断字段：计划文件数、其中空计划/错误计划数
            "plan_files": plan_count,
            "empty_plan_count": empty_plan_count,
            "error_plan_count": error_plan_count,
            "unknown_plan_status_count": unknown_plan_status_count,
            "groups": list(groups.values()),
        }
        task.metadata["trader_plan_summary"] = summary_payload

        # 写入 runtime_data 快照, 供 System Introspection / Overview 消费
        _persist_trader_plan_summary_snapshot(
            scheduler,
            as_of_date=as_of_date,
            summary=summary_payload,
            trace_id=trace_id,
            logger=logger,
        )

        logger.info(
            "[%s] Trader 计划导出完成: orders=%s, total_value=%.2f, summary=%s",
            trace_id,
            len(all_orders),
            total_value,
            summary_path,
        )
        _prepare_ai_trading_decision_shadow_after_plan_export(
            scheduler,
            task=task,
                trace_id=trace_id,
                as_of_date=str(as_of_date),
                output_root=output_root,
                formal_plan_path=_resolve_current_formal_team_plan_file(plan_dir),
            )
        return True

    except TRADER_PLAN_EXPORT_TASK_EXCEPTIONS as e:  # pragma: no cover - 防御性兜底
        logger.error("[%s] Trader 计划导出任务执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False
