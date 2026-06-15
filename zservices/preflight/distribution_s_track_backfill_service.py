"""
文件路径：zservices/preflight/distribution_s_track_backfill_service.py
文件名：distribution_s_track_backfill_service.py
文件职责：
- 为 `fix-yj-1 -> P2-S1 / P5-M1` 批量回放历史选股日，补 research-only 的 `S轨` 长窗样本；
- 串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_s_track_selector_compare -> phase5_review`；
- 只写 research-only latest + history，不改正式 selector、交易计划、资金、订单、仓位或 RL 正式主链。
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
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)
from zservices.preflight.distribution_s_track_selector_compare_service import generate_distribution_s_track_selector_compare

SCHEMA_VERSION = "distribution_s_track_backfill_v1"
PRODUCER_VERSION = "distribution_s_track_backfill_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_s_track"
DEFAULT_HISTORY_KEEP = 30
DEFAULT_MAX_WINDOWS = 120

_SELECTION_SNAPSHOT_SUFFIX = "_stock_selection_by_trader.json"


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


def _resolve_candidate_selection_dates(
    *,
    runtime_root: Path,
    as_of_date: str | None,
    max_windows: int,
) -> list[str]:
    hist_dir = runtime_root / "stock_selection_history"
    target_date = normalize_iso_date(as_of_date)
    out: list[str] = []
    if not hist_dir.exists():
        return out
    for path in sorted(hist_dir.glob(f"*{_SELECTION_SNAPSHOT_SUFFIX}")):
        prefix = path.name[: -len(_SELECTION_SNAPSHOT_SUFFIX)]
        date_text = normalize_iso_date(prefix)
        if date_text != prefix:
            continue
        if target_date and date_text > target_date:
            continue
        out.append(date_text)
    if int(max_windows) > 0:
        out = out[-int(max_windows) :]
    return out


def _load_selection_snapshot(runtime_root: Path, trade_date: str) -> dict[str, Any] | None:
    path = runtime_root / "stock_selection_history" / f"{trade_date}{_SELECTION_SNAPSHOT_SUFFIX}"
    payload = try_read_json(path)
    return payload if isinstance(payload, dict) else None


def _extract_watch_symbols(selection_snapshot: dict[str, Any] | None) -> list[str]:
    if not isinstance(selection_snapshot, dict):
        return []
    root = (
        selection_snapshot.get("stock_selection_by_trader")
        if isinstance(selection_snapshot.get("stock_selection_by_trader"), dict)
        else {}
    )
    out: list[str] = []
    seen: set[str] = set()
    for trader_payload in root.values():
        if not isinstance(trader_payload, dict):
            continue
        selected = trader_payload.get("selected_symbols")
        if not isinstance(selected, list):
            continue
        for item in selected:
            symbol = str(item or "").strip()
            if not symbol or symbol in seen:
                continue
            seen.add(symbol)
            out.append(symbol)
    return out


def _weighted_mean(rows: list[dict[str, Any]], *, mean_key: str, weight_key: str) -> float | None:
    weighted_total = 0.0
    total_weight = 0.0
    for row in rows:
        mean_value = _coerce_float(row.get(mean_key))
        weight_value = _coerce_float(row.get(weight_key))
        if mean_value is None or weight_value is None or weight_value <= 0.0:
            continue
        weighted_total += float(mean_value) * float(weight_value)
        total_weight += float(weight_value)
    if total_weight <= 0.0:
        return None
    return float(weighted_total / total_weight)


def generate_distribution_s_track_backfill(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    max_windows: int = DEFAULT_MAX_WINDOWS,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    repo_root_path = Path(repo_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_s_track_backfill_last.json"
    out_hist_dir = output_root_path / "distribution_s_track_backfill_history"
    effective_history_keep = max(int(history_keep), int(max_windows), 1)

    selection_dates = _resolve_candidate_selection_dates(
        runtime_root=runtime_root_path,
        as_of_date=as_of_date,
        max_windows=int(max_windows),
    )
    snapshot_batch = generate_distribution_risk_daily_snapshot_batch(
        input_root=runtime_root_path,
        output_root=runtime_root_path,
        as_of_dates=selection_dates,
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
    downweighted_actionable_window_count = 0
    downweighted_improved_window_count = 0
    missing_future_return_window_count = 0
    status_counts: dict[str, int] = {}
    run_rows: list[dict[str, Any]] = []
    compare_rows_for_agg: list[dict[str, Any]] = []
    final_fact_refresh_status = ""
    final_fact_refresh_as_of_date = ""

    effective_date = selection_dates[-1] if selection_dates else normalize_iso_date(as_of_date)

    for trade_date in selection_dates:
        selection_snapshot = _load_selection_snapshot(runtime_root_path, trade_date)
        watch_symbols = _extract_watch_symbols(selection_snapshot)
        snapshot_payload = (
            dict(snapshot_payloads_by_date.get(trade_date) or {})
            if isinstance(snapshot_payloads_by_date.get(trade_date), dict)
            else {}
        )
        fact_payload = generate_distribution_risk_fact_report(
            input_root=runtime_root_path,
            output_root=runtime_root_path,
            as_of_date=trade_date,
            watch_list_symbols=watch_symbols,
            include_l2_second_stage_candidate_evidence=not bool(write),
            write=write,
            history_keep=effective_history_keep,
        )
        compare_payload = generate_distribution_s_track_selector_compare(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_s_track",
            repo_root=repo_root_path,
            as_of_date=trade_date,
            watch_list_symbols=watch_symbols,
            write=write,
            history_keep=effective_history_keep,
        )
        processed_window_count += 1
        if str(snapshot_payload.get("status") or "") == "ready":
            snapshot_ready_count += 1
        if str(fact_payload.get("status") or "") == "ready":
            fact_ready_count += 1
        compare_status = str(compare_payload.get("status") or "")
        status_counts[compare_status] = int(status_counts.get(compare_status) or 0) + 1
        compare_summary = compare_payload.get("summary") if isinstance(compare_payload.get("summary"), dict) else {}
        delta = _coerce_float(compare_summary.get("delta_future_return_5d_mean"))
        downweighted_delta = _coerce_float(compare_summary.get("delta_downweighted_vs_baseline_future_return_5d_mean"))
        dropped_count = int(compare_summary.get("dropped_high_risk_count") or 0)
        baseline_count = int(compare_summary.get("baseline_candidate_count") or 0)
        adjusted_count = int(compare_summary.get("adjusted_candidate_count") or 0)
        risk_downweighted_count = int(compare_summary.get("risk_downweighted_symbol_count") or 0)
        downweighted_count = int(compare_summary.get("downweighted_candidate_count") or 0)
        downweighted_effective_count = _coerce_float(compare_summary.get("downweighted_effective_candidate_count")) or 0.0
        if compare_status == "ready":
            compare_ready_count += 1
            compare_rows_for_agg.append(
                {
                    "baseline_candidate_count": baseline_count,
                    "adjusted_candidate_count": adjusted_count,
                    "dropped_high_risk_count": dropped_count,
                    "risk_downweighted_symbol_count": risk_downweighted_count,
                    "downweighted_candidate_count": downweighted_count,
                    "downweighted_effective_candidate_count": downweighted_effective_count,
                    "baseline_future_return_5d_mean": compare_summary.get("baseline_future_return_5d_mean"),
                    "adjusted_future_return_5d_mean": compare_summary.get("adjusted_future_return_5d_mean"),
                    "dropped_high_risk_future_return_5d_mean": compare_summary.get("dropped_high_risk_future_return_5d_mean"),
                    "downweighted_future_return_5d_mean": compare_summary.get("downweighted_future_return_5d_mean"),
                    "delta_future_return_5d_mean": delta,
                    "delta_downweighted_vs_baseline_future_return_5d_mean": downweighted_delta,
                }
            )
        if compare_status == "ready" and dropped_count > 0 and delta is not None:
            actionable_window_count += 1
            if delta > 0.0:
                improved_window_count += 1
        if compare_status == "ready" and risk_downweighted_count > 0 and downweighted_delta is not None:
            downweighted_actionable_window_count += 1
            if downweighted_delta > 0.0:
                downweighted_improved_window_count += 1
        if compare_status == "ready" and delta is None and baseline_count > 0:
            missing_future_return_window_count += 1
        run_rows.append(
            {
                "as_of_date": trade_date,
                "watch_symbol_count": int(len(watch_symbols)),
                "snapshot_status": str(snapshot_payload.get("status") or ""),
                "fact_status": str(fact_payload.get("status") or ""),
                "compare_status": compare_status,
                "baseline_candidate_count": baseline_count,
                "adjusted_candidate_count": adjusted_count,
                "dropped_high_risk_count": dropped_count,
                "risk_downweighted_symbol_count": risk_downweighted_count,
                "downweighted_candidate_count": downweighted_count,
                "downweighted_effective_candidate_count": downweighted_effective_count,
                "delta_future_return_5d_mean": delta,
                "delta_downweighted_vs_baseline_future_return_5d_mean": downweighted_delta,
            }
        )

    baseline_mean = _weighted_mean(
        compare_rows_for_agg,
        mean_key="baseline_future_return_5d_mean",
        weight_key="baseline_candidate_count",
    )
    adjusted_mean = _weighted_mean(
        compare_rows_for_agg,
        mean_key="adjusted_future_return_5d_mean",
        weight_key="adjusted_candidate_count",
    )
    dropped_mean = _weighted_mean(
        compare_rows_for_agg,
        mean_key="dropped_high_risk_future_return_5d_mean",
        weight_key="dropped_high_risk_count",
    )
    downweighted_mean = _weighted_mean(
        compare_rows_for_agg,
        mean_key="downweighted_future_return_5d_mean",
        weight_key="downweighted_effective_candidate_count",
    )
    delta_mean = None
    if baseline_mean is not None and adjusted_mean is not None:
        delta_mean = float(adjusted_mean - baseline_mean)
    downweighted_delta_mean = None
    if baseline_mean is not None and downweighted_mean is not None:
        downweighted_delta_mean = float(downweighted_mean - baseline_mean)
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
        "status": "ready" if processed_window_count > 0 else "missing_selection_snapshot_history",
        "track_id": "s_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "as_of_date": effective_date,
        "summary": {
            "replayed_window_count": int(len(selection_dates)),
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
            "downweighted_actionable_window_count": int(downweighted_actionable_window_count),
            "downweighted_improved_window_count": int(downweighted_improved_window_count),
            "downweighted_improved_window_rate": (
                None
                if downweighted_actionable_window_count <= 0
                else float(downweighted_improved_window_count / downweighted_actionable_window_count)
            ),
            "missing_future_return_window_count": int(missing_future_return_window_count),
            "final_fact_refresh_status": final_fact_refresh_status,
            "final_fact_refresh_as_of_date": final_fact_refresh_as_of_date,
            "status_counts": status_counts,
            "baseline_candidate_count": int(sum(int(row.get("baseline_candidate_count") or 0) for row in compare_rows_for_agg)),
            "adjusted_candidate_count": int(sum(int(row.get("adjusted_candidate_count") or 0) for row in compare_rows_for_agg)),
            "dropped_high_risk_count": int(sum(int(row.get("dropped_high_risk_count") or 0) for row in compare_rows_for_agg)),
            "risk_downweighted_symbol_count": int(sum(int(row.get("risk_downweighted_symbol_count") or 0) for row in compare_rows_for_agg)),
            "downweighted_candidate_count": int(sum(int(row.get("downweighted_candidate_count") or 0) for row in compare_rows_for_agg)),
            "downweighted_effective_candidate_count": float(
                sum(float(row.get("downweighted_effective_candidate_count") or 0.0) for row in compare_rows_for_agg)
            ),
            "baseline_future_return_5d_mean": baseline_mean,
            "adjusted_future_return_5d_mean": adjusted_mean,
            "dropped_high_risk_future_return_5d_mean": dropped_mean,
            "downweighted_future_return_5d_mean": downweighted_mean,
            "delta_future_return_5d_mean": delta_mean,
            "delta_downweighted_vs_baseline_future_return_5d_mean": downweighted_delta_mean,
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
        safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
        prune_history(out_hist_dir, int(history_keep))
        phase5_payload = (
            generate_distribution_phase5_gate_review(
                runtime_root=runtime_root_path,
                output_root=runtime_root_path / "research" / "distribution_phase5",
                as_of_date=effective_date,
                write=True,
            )
            if processed_window_count > 0
            else None
        )
        if isinstance(phase5_payload, dict):
            payload["phase5_review"] = {
                "status": str(phase5_payload.get("status") or ""),
                "artifact_path": str(
                    (
                        phase5_payload.get("artifacts")
                        if isinstance(phase5_payload.get("artifacts"), dict)
                        else {}
                    ).get("last_path")
                    or ""
                ),
            }
        safe_write_json(out_last, payload)
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_MAX_WINDOWS",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_s_track_backfill",
]
