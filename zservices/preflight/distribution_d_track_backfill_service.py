"""
文件路径：zservices/preflight/distribution_d_track_backfill_service.py
文件名：distribution_d_track_backfill_service.py
文件职责：
- 为 `fix-yj-1 -> P2-D1 / P5-M1` 批量回放历史持仓日，补 research-only 的 `D轨` 长窗样本；
- 串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_d_track_exit_compare -> phase5_review`；
- 只写 research-only latest + history，不改正式 held/exit、订单、仓位、资金或 scheduler 主循环。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.preflight.distribution_d_track_exit_compare_service import (
    generate_distribution_d_track_exit_compare,
)
from zservices.preflight.distribution_d_track_formal_pre_review_service import (
    generate_distribution_d_track_formal_pre_review,
)
from zservices.preflight.distribution_phase5_gate_review_service import generate_distribution_phase5_gate_review
from zservices.preflight.distribution_risk_daily_snapshot_service import (
    generate_distribution_risk_daily_snapshot_batch,
)
from zservices.preflight.distribution_risk_fact_service import generate_distribution_risk_fact_report
from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    safe_write_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_d_track_backfill_v2"
PRODUCER_VERSION = "distribution_d_track_backfill_service_v2"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_d_track"
DEFAULT_HISTORY_KEEP = 30
DEFAULT_MAX_WINDOWS = 120
DEFAULT_INCLUDE_RESET_ARCHIVES = True

_ACCOUNT_SNAPSHOT_SUFFIX = "_account_snapshot.json"


def _coerce_float(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _mean_or_none(values: list[float]) -> float | None:
    valid = [float(item) for item in values]
    if not valid:
        return None
    return float(sum(valid) / len(valid))


def _resolve_account_snapshot_history_dir(root: str | Path) -> Path:
    path = Path(root)
    if path.name == "account_snapshot_history":
        return path
    candidate = path / "account_snapshot_history"
    if candidate.exists():
        return candidate
    return path


def _iter_candidate_account_snapshot_roots(
    *,
    runtime_root: Path,
    include_reset_archives: bool,
    extra_account_snapshot_roots: list[str | Path] | None,
) -> list[dict[str, str]]:
    roots: list[dict[str, str]] = []
    formal_root = runtime_root / "accounting" / "account_snapshot_history"
    if formal_root.exists():
        roots.append(
            {
                "source_kind": "formal_runtime",
                "source_label": "formal_runtime/accounting/account_snapshot_history",
                "snapshot_root": formal_root.as_posix(),
            }
        )
    if include_reset_archives:
        reset_archives_root = runtime_root / "reset_archives"
        if reset_archives_root.exists():
            for candidate in sorted(reset_archives_root.glob("trading_reset_*/runtime_data__accounting/account_snapshot_history")):
                roots.append(
                    {
                        "source_kind": "reset_archive",
                        "source_label": candidate.parent.parent.name,
                        "snapshot_root": candidate.as_posix(),
                    }
                )
    for raw_root in extra_account_snapshot_roots or []:
        text = str(raw_root or "").strip()
        if not text:
            continue
        resolved = _resolve_account_snapshot_history_dir(text)
        if not resolved.exists():
            continue
        entry = {
            "source_kind": "explicit_extra_root",
            "source_label": str(Path(text).name or "extra_root"),
            "snapshot_root": resolved.as_posix(),
        }
        if entry["snapshot_root"] not in {item["snapshot_root"] for item in roots}:
            roots.append(entry)
    return roots


def _resolve_candidate_account_windows(
    *,
    runtime_root: Path,
    as_of_date: str | None,
    max_windows: int,
    include_reset_archives: bool,
    extra_account_snapshot_roots: list[str | Path] | None = None,
) -> list[dict[str, str]]:
    target_date = normalize_iso_date(as_of_date)
    roots = _iter_candidate_account_snapshot_roots(
        runtime_root=runtime_root,
        include_reset_archives=include_reset_archives,
        extra_account_snapshot_roots=extra_account_snapshot_roots,
    )
    windows_by_date: dict[str, dict[str, str]] = {}
    for root_meta in roots:
        hist_dir = Path(root_meta["snapshot_root"])
        if not hist_dir.exists():
            continue
        for path in sorted(hist_dir.glob(f"*{_ACCOUNT_SNAPSHOT_SUFFIX}")):
            prefix = path.name[: -len(_ACCOUNT_SNAPSHOT_SUFFIX)]
            date_text = normalize_iso_date(prefix)
            if date_text != prefix:
                continue
            if target_date and date_text > target_date:
                continue
            if date_text in windows_by_date:
                continue
            windows_by_date[date_text] = {
                "as_of_date": date_text,
                "snapshot_root": hist_dir.as_posix(),
                "source_kind": root_meta["source_kind"],
                "source_label": root_meta["source_label"],
            }
    out = [windows_by_date[day] for day in sorted(windows_by_date)]
    if int(max_windows) > 0:
        out = out[-int(max_windows) :]
    return out


def generate_distribution_d_track_backfill(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    max_windows: int = DEFAULT_MAX_WINDOWS,
    include_reset_archives: bool = DEFAULT_INCLUDE_RESET_ARCHIVES,
    extra_account_snapshot_roots: list[str | Path] | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    repo_root_path = Path(repo_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_d_track_backfill_last.json"
    out_hist_dir = output_root_path / "distribution_d_track_backfill_history"
    effective_history_keep = max(int(history_keep), int(max_windows), 1)

    account_windows = _resolve_candidate_account_windows(
        runtime_root=runtime_root_path,
        as_of_date=as_of_date,
        max_windows=int(max_windows),
        include_reset_archives=bool(include_reset_archives),
        extra_account_snapshot_roots=extra_account_snapshot_roots,
    )
    account_dates = [str(item.get("as_of_date") or "") for item in account_windows if str(item.get("as_of_date") or "").strip()]
    snapshot_batch = generate_distribution_risk_daily_snapshot_batch(
        input_root=runtime_root_path,
        output_root=runtime_root_path,
        as_of_dates=account_dates,
        write=write,
        history_keep=effective_history_keep,
    )
    snapshot_payloads_by_date = (
        snapshot_batch.get("payloads_by_date")
        if isinstance(snapshot_batch.get("payloads_by_date"), dict)
        else {}
    )

    processed_window_count = 0
    snapshot_ready_count = 0
    fact_ready_count = 0
    compare_ready_count = 0
    actionable_window_count = 0
    improved_window_count = 0
    missing_future_return_window_count = 0
    status_counts: dict[str, int] = {}
    account_snapshot_source_counts: dict[str, int] = {}
    exit_like_returns: list[float] = []
    observe_returns: list[float] = []
    run_rows: list[dict[str, Any]] = []
    final_fact_refresh_status = ""
    final_fact_refresh_as_of_date = ""

    effective_date = account_dates[-1] if account_dates else normalize_iso_date(as_of_date)

    for window_meta in account_windows:
        trade_date = str(window_meta.get("as_of_date") or "")
        snapshot_root = str(window_meta.get("snapshot_root") or "")
        source_label = str(window_meta.get("source_label") or "")
        source_kind = str(window_meta.get("source_kind") or "")
        snapshot_payload = (
            dict(snapshot_payloads_by_date.get(trade_date) or {})
            if isinstance(snapshot_payloads_by_date.get(trade_date), dict)
            else {}
        )
        fact_payload = generate_distribution_risk_fact_report(
            input_root=runtime_root_path,
            output_root=runtime_root_path,
            as_of_date=trade_date,
            include_l2_second_stage_candidate_evidence=not bool(write),
            write=write,
            history_keep=effective_history_keep,
        )
        compare_payload = generate_distribution_d_track_exit_compare(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_d_track",
            repo_root=repo_root_path,
            as_of_date=trade_date,
            account_snapshot_root=snapshot_root,
            write=bool(write and trade_date == effective_date),
            history_keep=effective_history_keep,
        )
        processed_window_count += 1
        account_snapshot_source_counts[source_label] = int(account_snapshot_source_counts.get(source_label) or 0) + 1
        if str(snapshot_payload.get("status") or "") == "ready":
            snapshot_ready_count += 1
        if str(fact_payload.get("status") or "") == "ready":
            fact_ready_count += 1
        compare_status = str(compare_payload.get("status") or "")
        status_counts[compare_status] = int(status_counts.get(compare_status) or 0) + 1
        compare_summary = compare_payload.get("summary") if isinstance(compare_payload.get("summary"), dict) else {}
        delta = _coerce_float(compare_summary.get("delta_future_return_5d_mean"))
        exit_count = int(compare_summary.get("held_exit_candidate_count") or 0)
        reduce_count = int(compare_summary.get("held_reduce_candidate_count") or 0)
        medium_reduce_hint_count = int(compare_summary.get("medium_held_reduce_hint_count") or 0)
        medium_observe_only_count = int(compare_summary.get("medium_held_observe_only_count") or 0)
        compare_rows = compare_payload.get("symbol_rows") if isinstance(compare_payload.get("symbol_rows"), list) else []
        if compare_status == "ready":
            compare_ready_count += 1
        for row in compare_rows:
            if not isinstance(row, dict):
                continue
            future_ret = _coerce_float(row.get("future_return_5d_after_fee"))
            if future_ret is None:
                continue
            action = str(row.get("suggested_research_action") or "")
            if action in {"held_exit_candidate", "held_reduce_candidate"}:
                exit_like_returns.append(future_ret)
            else:
                observe_returns.append(future_ret)
        if compare_status == "ready" and (exit_count > 0 or reduce_count > 0) and delta is not None:
            actionable_window_count += 1
            if delta < 0.0:
                improved_window_count += 1
        if compare_status == "ready" and delta is None and (exit_count > 0 or reduce_count > 0):
            missing_future_return_window_count += 1
        run_rows.append(
            {
                "as_of_date": trade_date,
                "snapshot_status": str(snapshot_payload.get("status") or ""),
                "fact_status": str(fact_payload.get("status") or ""),
                "compare_status": compare_status,
                "account_snapshot_source_kind": source_kind,
                "account_snapshot_source_label": source_label,
                "account_snapshot_root": snapshot_root,
                "watch_list_count": int(compare_summary.get("watch_list_count") or 0),
                "held_symbol_count": int(compare_summary.get("held_symbol_count") or 0),
                "held_exit_candidate_count": exit_count,
                "held_reduce_candidate_count": reduce_count,
                "medium_held_reduce_hint_count": medium_reduce_hint_count,
                "medium_held_observe_only_count": medium_observe_only_count,
                "delta_future_return_5d_mean": delta,
            }
        )

    exit_like_mean = _mean_or_none(exit_like_returns)
    observe_mean = _mean_or_none(observe_returns)
    delta_mean = None
    if exit_like_mean is not None and observe_mean is not None:
        delta_mean = float(exit_like_mean - observe_mean)
    if write and processed_window_count > 0 and effective_date:
        final_fact_refresh_as_of_date = str(effective_date or "")
        final_fact_refresh = generate_distribution_risk_fact_report(
            input_root=runtime_root_path,
            output_root=runtime_root_path,
            as_of_date=final_fact_refresh_as_of_date,
            include_l2_second_stage_candidate_evidence=True,
            write=True,
            history_keep=effective_history_keep,
        )
        final_fact_refresh_status = str(final_fact_refresh.get("status") or "")

    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if processed_window_count > 0 else "missing_account_snapshot_history",
        "track_id": "d_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "as_of_date": effective_date,
        "input_scope": {
            "include_reset_archives": bool(include_reset_archives),
            "extra_account_snapshot_roots": [str(item).replace("\\", "/") for item in (extra_account_snapshot_roots or []) if str(item or "").strip()],
            "account_snapshot_window_source_counts": account_snapshot_source_counts,
        },
        "summary": {
            "replayed_window_count": int(len(account_dates)),
            "processed_window_count": int(processed_window_count),
            "snapshot_ready_count": int(snapshot_ready_count),
            "fact_ready_count": int(fact_ready_count),
            "compare_ready_count": int(compare_ready_count),
            "actionable_window_count": int(actionable_window_count),
            "improved_window_count": int(improved_window_count),
            "improved_window_rate": (
                None
                if actionable_window_count <= 0
                else float(improved_window_count / actionable_window_count)
            ),
            "missing_future_return_window_count": int(missing_future_return_window_count),
            "final_fact_refresh_status": final_fact_refresh_status,
            "final_fact_refresh_as_of_date": final_fact_refresh_as_of_date,
            "status_counts": status_counts,
            "held_exit_candidate_count": int(
                sum(int(row.get("held_exit_candidate_count") or 0) for row in run_rows)
            ),
            "held_reduce_candidate_count": int(
                sum(int(row.get("held_reduce_candidate_count") or 0) for row in run_rows)
            ),
            "medium_held_reduce_hint_count": int(
                sum(int(row.get("medium_held_reduce_hint_count") or 0) for row in run_rows)
            ),
            "medium_held_observe_only_count": int(
                sum(int(row.get("medium_held_observe_only_count") or 0) for row in run_rows)
            ),
            "exit_like_future_return_5d_mean": exit_like_mean,
            "observe_future_return_5d_mean": observe_mean,
            "delta_future_return_5d_mean": delta_mean,
        },
        "run_rows": run_rows,
        "artifacts": {},
    }
    if write:
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        safe_write_json(out_last, payload)

    phase5_payload: dict[str, Any] | None = None
    formal_pre_review_payload: dict[str, Any] | None = None
    if write and processed_window_count > 0:
        phase5_payload = generate_distribution_phase5_gate_review(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_phase5",
            as_of_date=effective_date,
            write=True,
        )
        formal_pre_review_payload = generate_distribution_d_track_formal_pre_review(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_d_track",
            as_of_date=effective_date,
            write=True,
        )

    phase5_d_review = (
        ((((phase5_payload.get("track_reviews") or {}) if isinstance(phase5_payload, dict) else {}).get("d_track") or {}))
        if isinstance((((phase5_payload.get("track_reviews") or {}) if isinstance(phase5_payload, dict) else {}).get("d_track") or {}), dict)
        else {}
    )
    if isinstance(phase5_payload, dict):
        payload["phase5_review"] = {
            "status": str(phase5_payload.get("status") or ""),
            "d_track_review": dict(phase5_d_review),
            "artifact_path": str(
                (
                    phase5_payload.get("artifacts")
                    if isinstance(phase5_payload.get("artifacts"), dict)
                    else {}
                ).get("last_path")
                or ""
            ),
        }
    if isinstance(formal_pre_review_payload, dict):
        payload["formal_pre_review"] = {
            "status": str(formal_pre_review_payload.get("status") or ""),
            "review_status": str(
                (
                    formal_pre_review_payload.get("review_summary")
                    if isinstance(formal_pre_review_payload.get("review_summary"), dict)
                    else {}
                ).get("review_status")
                or ""
            ),
            "artifact_path": str(
                (
                    formal_pre_review_payload.get("artifacts")
                    if isinstance(formal_pre_review_payload.get("artifacts"), dict)
                    else {}
                ).get("last_path")
                or ""
            ),
        }
    if write:
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_MAX_WINDOWS",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_d_track_backfill",
]
