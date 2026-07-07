"""
文件路径：zservices/preflight/distribution_t_track_backfill_service.py
文件名：distribution_t_track_backfill_service.py
文件职责：
- 为 `fix-yj-1 -> P2-T1 / P5-M1` 批量回放历史计划日，补 research-only 的 `T轨` 样本；
- 串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_plan_adjustment -> long_window_eval -> phase5_review`；
- 只写 research-only latest + history，不改正式交易主链、资金、订单、仓位或 RL 正式消费者。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict, cast

from zservices.preflight.distribution_phase5_gate_review_service import generate_distribution_phase5_gate_review
from zservices.preflight.distribution_risk_daily_snapshot_service import generate_distribution_risk_daily_snapshot_batch
from zservices.preflight.distribution_risk_fact_service import generate_distribution_risk_fact_report
from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_previous_open_day,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)
from zservices.preflight.distribution_t_track_formal_pre_review_service import (
    generate_distribution_t_track_formal_pre_review,
)
from zservices.preflight.distribution_t_track_long_window_eval_service import generate_distribution_t_track_long_window_eval
from zservices.preflight.distribution_t_track_plan_adjustment_service import generate_distribution_t_track_plan_adjustment
from zservices.trading.trading_plan_generation_shared import (
    resolve_workflow_visible_formal_team_plan_path,
)

SCHEMA_VERSION = "distribution_t_track_backfill_v1"
PRODUCER_VERSION = "distribution_t_track_backfill_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_PLAN_ROOT = Path("reports/trader_plans")
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_t_track"
DEFAULT_HISTORY_KEEP = 30
DEFAULT_MAX_PLAN_WINDOWS = 120
DEFAULT_CALENDAR_PATH = Path("trad_data/unified/trading_calendar.csv")

JsonObject = dict[str, object]


class DistributionTTrackPlanContextRow(TypedDict):
    plan_date: str
    previous_open_day: str
    watch_symbols: list[str]


class DistributionTTrackBackfillRunRow(TypedDict, total=False):
    plan_date: str
    status: str
    previous_open_day: str
    watch_symbol_count: int
    snapshot_status: str
    fact_status: str
    adjustment_status: str
    adjusted_count: int
    blocked_count: int
    no_adjustment_reason_codes: list[object]


class DistributionTTrackBackfillSummary(TypedDict):
    candidate_plan_date_count: int
    processed_plan_date_count: int
    skipped_missing_previous_open_day_count: int
    snapshot_ready_count: int
    fact_ready_count: int
    adjustment_ready_count: int
    baseline_only_count: int
    failed_closed_count: int
    final_fact_refresh_status: str
    final_fact_refresh_as_of_date: str
    long_window_replayed_window_count: int
    long_window_actionable_window_count: int
    long_window_evaluated_window_count: int
    phase5_t_track_promotion_view: str
    formal_pre_review_status: str


class DistributionTTrackBackfillArtifacts(TypedDict, total=False):
    last_path: str
    history_dir: str


class DistributionTTrackBackfillReport(TypedDict, total=False):
    schema_version: str
    producer_version: str
    generated_at: str
    status: str
    as_of_date: str
    research_only: bool
    formal_use_allowed: bool
    usage_boundary: str
    summary: DistributionTTrackBackfillSummary
    run_rows: list[DistributionTTrackBackfillRunRow]
    artifacts: DistributionTTrackBackfillArtifacts
    long_window_eval: JsonObject
    phase5_review: JsonObject
    formal_pre_review: JsonObject


def _resolve_candidate_plan_dates(*, plan_root: Path, as_of_date: str | None, max_plan_windows: int) -> list[str]:
    target_date = normalize_iso_date(as_of_date)
    dates: list[str] = []
    for path in sorted(plan_root.iterdir()) if plan_root.exists() else []:
        if not path.is_dir():
            continue
        date_text = normalize_iso_date(path.name)
        if len(date_text) != 10:
            continue
        if target_date and date_text > target_date:
            continue
        if resolve_workflow_visible_formal_team_plan_path(path) is None:
            continue
        dates.append(date_text)
    if int(max_plan_windows) > 0:
        dates = dates[-int(max_plan_windows) :]
    return dates


def _load_baseline_or_default_plan(plan_dir: Path) -> JsonObject | None:
    resolved = resolve_workflow_visible_formal_team_plan_path(plan_dir)
    if resolved is not None:
        payload = try_read_json(resolved)
        if isinstance(payload, dict):
            return cast(JsonObject, payload)
    return None


def _extract_watch_symbols(plan_payload: Mapping[str, object] | None) -> list[str]:
    if not isinstance(plan_payload, dict):
        return []
    signals = plan_payload.get("signals")
    if not isinstance(signals, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol or symbol in seen:
            continue
        seen.add(symbol)
        out.append(symbol)
    return out


def _dict_or_empty(value: object) -> JsonObject:
    return cast(JsonObject, value) if isinstance(value, dict) else {}


def _int_value(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def generate_distribution_t_track_backfill(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    plan_root: str | Path = DEFAULT_PLAN_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    max_plan_windows: int = DEFAULT_MAX_PLAN_WINDOWS,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> DistributionTTrackBackfillReport:
    runtime_root_path = Path(runtime_root)
    plan_root_path = Path(plan_root)
    repo_root_path = Path(repo_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_t_track_backfill_last.json"
    out_hist_dir = output_root_path / "distribution_t_track_backfill_history"
    effective_history_keep = max(int(history_keep), int(max_plan_windows), 1)

    plan_dates = _resolve_candidate_plan_dates(
        plan_root=plan_root_path,
        as_of_date=as_of_date,
        max_plan_windows=int(max_plan_windows),
    )
    plan_context_rows: list[DistributionTTrackPlanContextRow] = []
    previous_open_days: list[str] = []
    seen_previous_open_days: set[str] = set()
    for plan_date in plan_dates:
        previous_open_day = resolve_previous_open_day(
            calendar_path=repo_root_path / DEFAULT_CALENDAR_PATH,
            as_of_date=plan_date,
        )
        plan_payload = _load_baseline_or_default_plan(plan_root_path / plan_date)
        watch_symbols = _extract_watch_symbols(plan_payload)
        plan_context_rows.append(
            {
                "plan_date": plan_date,
                "previous_open_day": previous_open_day,
                "watch_symbols": watch_symbols,
            }
        )
        if previous_open_day and previous_open_day not in seen_previous_open_days:
            seen_previous_open_days.add(previous_open_day)
            previous_open_days.append(previous_open_day)

    snapshot_batch = _dict_or_empty(
        generate_distribution_risk_daily_snapshot_batch(
            input_root=runtime_root_path,
            output_root=runtime_root_path,
            as_of_dates=previous_open_days,
            write=write,
        )
    )
    snapshot_payloads_by_date = _dict_or_empty(snapshot_batch.get("payloads_by_date"))
    run_rows: list[DistributionTTrackBackfillRunRow] = []
    processed_plan_date_count = 0
    snapshot_ready_count = 0
    fact_ready_count = 0
    adjustment_ready_count = 0
    baseline_only_count = 0
    failed_closed_count = 0
    skipped_missing_previous_open_day_count = 0
    final_fact_refresh_status = ""
    final_fact_refresh_as_of_date = ""
    effective_date = plan_dates[-1] if plan_dates else normalize_iso_date(as_of_date)

    for row in plan_context_rows:
        plan_date = str(row.get("plan_date") or "")
        previous_open_day = str(row.get("previous_open_day") or "")
        if not previous_open_day:
            skipped_missing_previous_open_day_count += 1
            run_rows.append(
                {
                    "plan_date": plan_date,
                    "status": "skipped_missing_previous_open_day",
                    "previous_open_day": "",
                    "watch_symbol_count": 0,
                }
            )
            continue

        watch_symbols = [str(item) for item in list(row.get("watch_symbols") or []) if str(item).strip()]
        snapshot_payload = _dict_or_empty(snapshot_payloads_by_date.get(previous_open_day))
        fact_payload = _dict_or_empty(
            generate_distribution_risk_fact_report(
                input_root=runtime_root_path,
                output_root=runtime_root_path,
                as_of_date=previous_open_day,
                watch_list_symbols=watch_symbols,
                include_l2_second_stage_candidate_evidence=not bool(write),
                write=write,
            )
        )
        adjustment_payload = _dict_or_empty(
            generate_distribution_t_track_plan_adjustment(
                as_of_date=plan_date,
                runtime_root=runtime_root_path,
                plan_root=plan_root_path,
                repo_root=repo_root_path,
                watch_list_symbols=watch_symbols,
                write=write,
                history_keep=effective_history_keep,
            )
        )
        processed_plan_date_count += 1
        if str(snapshot_payload.get("status") or "") == "ready":
            snapshot_ready_count += 1
        if str(fact_payload.get("status") or "") == "ready":
            fact_ready_count += 1
        adjustment_status = str(adjustment_payload.get("status") or "")
        if adjustment_status == "ready":
            adjustment_ready_count += 1
        elif adjustment_status == "baseline_only":
            baseline_only_count += 1
        elif adjustment_status == "failed_closed_to_baseline":
            failed_closed_count += 1
        adjustment_summary = _dict_or_empty(adjustment_payload.get("summary"))
        plan_adjustment = _dict_or_empty(adjustment_payload.get("distribution_plan_adjustment"))
        diff_summary = _dict_or_empty(plan_adjustment.get("diff_summary"))
        no_adjustment_diagnostics = _dict_or_empty(diff_summary.get("no_adjustment_diagnostics"))
        reason_codes_raw = no_adjustment_diagnostics.get("reason_codes")
        no_adjustment_reason_codes = list(reason_codes_raw) if isinstance(reason_codes_raw, list) else []
        run_rows.append(
            {
                "plan_date": plan_date,
                "previous_open_day": previous_open_day,
                "watch_symbol_count": int(len(watch_symbols)),
                "snapshot_status": str(snapshot_payload.get("status") or ""),
                "fact_status": str(fact_payload.get("status") or ""),
                "adjustment_status": adjustment_status,
                "adjusted_count": _int_value(adjustment_summary.get("adjusted_count")),
                "blocked_count": _int_value(adjustment_summary.get("blocked_count")),
                "no_adjustment_reason_codes": no_adjustment_reason_codes,
            }
        )

    long_window_payload: JsonObject | None = None
    phase5_payload: JsonObject | None = None
    formal_pre_review_payload: JsonObject | None = None
    if write and processed_plan_date_count > 0 and previous_open_days:
        final_fact_refresh_as_of_date = str(previous_open_days[-1] or "")
        final_fact_refresh = generate_distribution_risk_fact_report(
            input_root=runtime_root_path,
            output_root=runtime_root_path,
            as_of_date=final_fact_refresh_as_of_date,
            include_l2_second_stage_candidate_evidence=True,
            write=True,
            history_keep=effective_history_keep,
        )
        final_fact_refresh_status = str(final_fact_refresh.get("status") or "")
    if write and processed_plan_date_count > 0:
        long_window_payload = _dict_or_empty(
            generate_distribution_t_track_long_window_eval(
                runtime_root=runtime_root_path,
                output_root=runtime_root_path / "research" / "distribution_t_track",
                repo_root=repo_root_path,
                as_of_date=effective_date,
                max_windows=int(max_plan_windows),
                write=True,
            )
        )
        phase5_payload = _dict_or_empty(
            generate_distribution_phase5_gate_review(
                runtime_root=runtime_root_path,
                output_root=runtime_root_path / "research" / "distribution_phase5",
                as_of_date=effective_date,
                write=True,
            )
        )
        formal_pre_review_payload = _dict_or_empty(
            generate_distribution_t_track_formal_pre_review(
                as_of_date=effective_date,
                runtime_root=runtime_root_path,
                plan_root=plan_root_path,
                repo_root=repo_root_path,
                output_root=runtime_root_path / "research" / "distribution_t_track",
                write=True,
            )
        )

    long_summary = _dict_or_empty(long_window_payload.get("summary") if long_window_payload is not None else None)
    phase5_track_reviews = _dict_or_empty(phase5_payload.get("track_reviews") if phase5_payload is not None else None)
    phase5_t_review = _dict_or_empty(phase5_track_reviews.get("t_track"))
    formal_review_summary = _dict_or_empty(
        formal_pre_review_payload.get("review_summary") if formal_pre_review_payload is not None else None
    )

    payload: DistributionTTrackBackfillReport = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if processed_plan_date_count > 0 else "insufficient_plan_history",
        "as_of_date": effective_date,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "summary": {
            "candidate_plan_date_count": int(len(plan_dates)),
            "processed_plan_date_count": int(processed_plan_date_count),
            "skipped_missing_previous_open_day_count": int(skipped_missing_previous_open_day_count),
            "snapshot_ready_count": int(snapshot_ready_count),
            "fact_ready_count": int(fact_ready_count),
            "adjustment_ready_count": int(adjustment_ready_count),
            "baseline_only_count": int(baseline_only_count),
            "failed_closed_count": int(failed_closed_count),
            "final_fact_refresh_status": final_fact_refresh_status,
            "final_fact_refresh_as_of_date": final_fact_refresh_as_of_date,
            "long_window_replayed_window_count": _int_value(long_summary.get("replayed_window_count")),
            "long_window_actionable_window_count": _int_value(long_summary.get("actionable_window_count")),
            "long_window_evaluated_window_count": _int_value(long_summary.get("evaluated_window_count")),
            "phase5_t_track_promotion_view": str(phase5_t_review.get("promotion_view") or ""),
            "formal_pre_review_status": str(formal_review_summary.get("review_status") or ""),
        },
        "run_rows": run_rows,
        "artifacts": {},
    }
    if isinstance(long_window_payload, dict):
        long_artifacts = _dict_or_empty(long_window_payload.get("artifacts"))
        payload["long_window_eval"] = {
            "status": str(long_window_payload.get("status") or ""),
            "summary": dict(long_summary),
            "artifact_path": str(long_artifacts.get("last_path") or ""),
        }
    if isinstance(phase5_payload, dict):
        phase5_artifacts = _dict_or_empty(phase5_payload.get("artifacts"))
        payload["phase5_review"] = {
            "status": str(phase5_payload.get("status") or ""),
            "t_track_review": dict(phase5_t_review),
            "artifact_path": str(phase5_artifacts.get("last_path") or ""),
        }
    if isinstance(formal_pre_review_payload, dict):
        formal_artifacts = _dict_or_empty(formal_pre_review_payload.get("artifacts"))
        payload["formal_pre_review"] = {
            "status": str(formal_pre_review_payload.get("status") or ""),
            "review_summary": dict(formal_review_summary),
            "artifact_path": str(formal_artifacts.get("last_path") or ""),
        }
    if write:
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_MAX_PLAN_WINDOWS",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_PLAN_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_t_track_backfill",
]
