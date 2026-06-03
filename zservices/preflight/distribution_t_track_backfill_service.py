"""
文件路径：zservices/preflight/distribution_t_track_backfill_service.py
文件名：distribution_t_track_backfill_service.py
文件职责：
- 为 `fix-yj-1 -> P2-T1 / P5-M1` 批量回放历史计划日，补 research-only 的 `T轨` 样本；
- 串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_plan_adjustment -> long_window_eval -> phase5_review`；
- 只写 research-only latest + history，不改正式交易主链、资金、订单、仓位或 RL 正式消费者。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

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
    FORMAL_BASELINE_PLAN_FILE,
    _resolve_existing_formal_team_plan_path,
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
        if not ((path / FORMAL_BASELINE_PLAN_FILE).exists() or _resolve_existing_formal_team_plan_path(path) is not None):
            continue
        dates.append(date_text)
    if int(max_plan_windows) > 0:
        dates = dates[-int(max_plan_windows) :]
    return dates


def _load_baseline_or_default_plan(plan_dir: Path) -> dict[str, Any] | None:
    payload = try_read_json(plan_dir / FORMAL_BASELINE_PLAN_FILE)
    if isinstance(payload, dict):
        return payload
    resolved = _resolve_existing_formal_team_plan_path(plan_dir)
    if resolved is not None:
        payload = try_read_json(resolved)
        if isinstance(payload, dict):
            return payload
    return None


def _extract_watch_symbols(plan_payload: dict[str, Any] | None) -> list[str]:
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
) -> dict[str, Any]:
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
    plan_context_rows: list[dict[str, Any]] = []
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

    snapshot_batch = generate_distribution_risk_daily_snapshot_batch(
        input_root=runtime_root_path,
        output_root=runtime_root_path,
        as_of_dates=previous_open_days,
        write=write,
    )
    snapshot_payloads_by_date = (
        snapshot_batch.get("payloads_by_date")
        if isinstance(snapshot_batch.get("payloads_by_date"), dict)
        else {}
    )
    run_rows: list[dict[str, Any]] = []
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
        snapshot_payload = (
            dict(snapshot_payloads_by_date.get(previous_open_day) or {})
            if isinstance(snapshot_payloads_by_date.get(previous_open_day), dict)
            else {}
        )
        fact_payload = generate_distribution_risk_fact_report(
            input_root=runtime_root_path,
            output_root=runtime_root_path,
            as_of_date=previous_open_day,
            watch_list_symbols=watch_symbols,
            include_l2_second_stage_candidate_evidence=not bool(write),
            write=write,
        )
        adjustment_payload = generate_distribution_t_track_plan_adjustment(
            as_of_date=plan_date,
            runtime_root=runtime_root_path,
            plan_root=plan_root_path,
            repo_root=repo_root_path,
            watch_list_symbols=watch_symbols,
            write=write,
            history_keep=effective_history_keep,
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
        run_rows.append(
            {
                "plan_date": plan_date,
                "previous_open_day": previous_open_day,
                "watch_symbol_count": int(len(watch_symbols)),
                "snapshot_status": str(snapshot_payload.get("status") or ""),
                "fact_status": str(fact_payload.get("status") or ""),
                "adjustment_status": adjustment_status,
                "adjusted_count": int(((adjustment_payload.get("summary") or {}) if isinstance(adjustment_payload.get("summary"), dict) else {}).get("adjusted_count") or 0),
                "blocked_count": int(((adjustment_payload.get("summary") or {}) if isinstance(adjustment_payload.get("summary"), dict) else {}).get("blocked_count") or 0),
                "no_adjustment_reason_codes": list(
                    (
                        (
                            (
                                ((adjustment_payload.get("distribution_plan_adjustment") or {}))
                                if isinstance(adjustment_payload.get("distribution_plan_adjustment"), dict)
                                else {}
                            ).get("diff_summary")
                            or {}
                        ).get("no_adjustment_diagnostics", {})
                    ).get("reason_codes")
                    or []
                ),
            }
        )

    long_window_payload: dict[str, Any] | None = None
    phase5_payload: dict[str, Any] | None = None
    formal_pre_review_payload: dict[str, Any] | None = None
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
        long_window_payload = generate_distribution_t_track_long_window_eval(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_t_track",
            repo_root=repo_root_path,
            as_of_date=effective_date,
            max_windows=int(max_plan_windows),
            write=True,
        )
        phase5_payload = generate_distribution_phase5_gate_review(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_phase5",
            as_of_date=effective_date,
            write=True,
        )
        formal_pre_review_payload = generate_distribution_t_track_formal_pre_review(
            as_of_date=effective_date,
            runtime_root=runtime_root_path,
            plan_root=plan_root_path,
            repo_root=repo_root_path,
            output_root=runtime_root_path / "research" / "distribution_t_track",
            write=True,
        )

    long_summary = (
        (long_window_payload.get("summary") or {})
        if isinstance(long_window_payload, dict) and isinstance(long_window_payload.get("summary"), dict)
        else {}
    )
    phase5_t_review = (
        ((((phase5_payload.get("track_reviews") or {}) if isinstance(phase5_payload, dict) else {}).get("t_track") or {}))
        if isinstance((((phase5_payload.get("track_reviews") or {}) if isinstance(phase5_payload, dict) else {}).get("t_track") or {}), dict)
        else {}
    )

    payload = {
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
            "long_window_replayed_window_count": int(long_summary.get("replayed_window_count") or 0),
            "long_window_actionable_window_count": int(long_summary.get("actionable_window_count") or 0),
            "long_window_evaluated_window_count": int(long_summary.get("evaluated_window_count") or 0),
            "phase5_t_track_promotion_view": str(phase5_t_review.get("promotion_view") or ""),
            "formal_pre_review_status": str(
                ((formal_pre_review_payload.get("review_summary") or {}) if isinstance(formal_pre_review_payload, dict) else {}).get(
                    "review_status"
                )
                or ""
            ),
        },
        "run_rows": run_rows,
        "artifacts": {},
    }
    if isinstance(long_window_payload, dict):
        payload["long_window_eval"] = {
            "status": str(long_window_payload.get("status") or ""),
            "summary": dict(long_summary),
            "artifact_path": str(((long_window_payload.get("artifacts") or {}) if isinstance(long_window_payload.get("artifacts"), dict) else {}).get("last_path") or ""),
        }
    if isinstance(phase5_payload, dict):
        payload["phase5_review"] = {
            "status": str(phase5_payload.get("status") or ""),
            "t_track_review": dict(phase5_t_review),
            "artifact_path": str(((phase5_payload.get("artifacts") or {}) if isinstance(phase5_payload.get("artifacts"), dict) else {}).get("last_path") or ""),
        }
    if isinstance(formal_pre_review_payload, dict):
        payload["formal_pre_review"] = {
            "status": str(formal_pre_review_payload.get("status") or ""),
            "review_summary": dict(
                (formal_pre_review_payload.get("review_summary") or {})
                if isinstance(formal_pre_review_payload.get("review_summary"), dict)
                else {}
            ),
            "artifact_path": str(
                (
                    (formal_pre_review_payload.get("artifacts") or {})
                    if isinstance(formal_pre_review_payload.get("artifacts"), dict)
                    else {}
                ).get("last_path")
                or ""
            ),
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
