"""
文件路径：zservices/preflight/distribution_r_track_backfill_service.py
文件名：distribution_r_track_backfill_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1 / P5-M1` 批量回放历史选股日，补 research-only 的 `R轨` 长窗覆盖率样本；
- 串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_r_track_observation_candidate -> phase5_review`；
- 只写 research-only latest + history，不改正式 RL observation/reward/action/label/serving。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.preflight.distribution_phase5_gate_review_service import generate_distribution_phase5_gate_review
from zservices.preflight.distribution_r_track_isolated_ablation_pre_review_service import (
    generate_distribution_r_track_isolated_ablation_pre_review,
)
from zservices.preflight.distribution_r_track_isolated_training_spec_review_service import (
    generate_distribution_r_track_isolated_training_spec_review,
)
from zservices.preflight.distribution_r_track_no_write_ablation_readout_service import (
    generate_distribution_r_track_no_write_ablation_readout,
)
from zservices.preflight.distribution_r_track_observation_candidate_service import (
    generate_distribution_r_track_observation_candidate,
)
from zservices.preflight.distribution_risk_daily_snapshot_service import (
    generate_distribution_risk_daily_snapshot_batch,
)
from zservices.preflight.distribution_risk_fact_service import generate_distribution_risk_fact_report
from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_r_track_backfill_v1"
PRODUCER_VERSION = "distribution_r_track_backfill_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_r_track"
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


def generate_distribution_r_track_backfill(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    max_windows: int = DEFAULT_MAX_WINDOWS,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_r_track_backfill_last.json"
    out_hist_dir = output_root_path / "distribution_r_track_backfill_history"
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
    candidate_ready_count = 0
    high_or_critical_window_count = 0
    status_counts: dict[str, int] = {}
    feature_non_null_totals: dict[str, int] = {}
    row_count_total = 0
    high_or_critical_row_count = 0
    rolling_sample_count_total = 0
    max_rolling_sample_count = 0
    run_rows: list[dict[str, Any]] = []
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
        candidate_payload = generate_distribution_r_track_observation_candidate(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_r_track",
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
        candidate_status = str(candidate_payload.get("status") or "")
        status_counts[candidate_status] = int(status_counts.get(candidate_status) or 0) + 1
        candidate_summary = candidate_payload.get("summary") if isinstance(candidate_payload.get("summary"), dict) else {}
        feature_non_null = (
            candidate_summary.get("feature_non_null_count")
            if isinstance(candidate_summary.get("feature_non_null_count"), dict)
            else {}
        )
        current_row_count = int(candidate_summary.get("row_count_total") or 0)
        current_high_count = int(candidate_summary.get("high_or_critical_row_count") or 0)
        if candidate_status == "ready":
            candidate_ready_count += 1
        if current_high_count > 0:
            high_or_critical_window_count += 1
        row_count_total += current_row_count
        high_or_critical_row_count += current_high_count
        for key, value in feature_non_null.items():
            feature_non_null_totals[str(key)] = int(feature_non_null_totals.get(str(key)) or 0) + int(value or 0)
        by_trader = candidate_payload.get("by_trader") if isinstance(candidate_payload.get("by_trader"), dict) else {}
        rolling_counts: list[int] = []
        for trader_payload in by_trader.values():
            feature_rows = trader_payload.get("feature_rows") if isinstance(trader_payload, dict) and isinstance(trader_payload.get("feature_rows"), list) else []
            for row in feature_rows:
                if not isinstance(row, dict):
                    continue
                rolling_count = int(row.get("rolling_window_sample_count") or 0)
                rolling_counts.append(rolling_count)
                rolling_sample_count_total += rolling_count
                if rolling_count > max_rolling_sample_count:
                    max_rolling_sample_count = rolling_count
        run_rows.append(
            {
                "as_of_date": trade_date,
                "watch_symbol_count": int(len(watch_symbols)),
                "snapshot_status": str(snapshot_payload.get("status") or ""),
                "fact_status": str(fact_payload.get("status") or ""),
                "candidate_status": candidate_status,
                "row_count_total": current_row_count,
                "high_or_critical_row_count": current_high_count,
                "max_rolling_window_sample_count": max(rolling_counts) if rolling_counts else 0,
            }
        )

    feature_non_null_rate: dict[str, float | None] = {}
    for key, total in feature_non_null_totals.items():
        feature_non_null_rate[key] = None if row_count_total <= 0 else float(total / row_count_total)
    mean_rolling_sample_count = None if row_count_total <= 0 else float(rolling_sample_count_total / row_count_total)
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
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "as_of_date": effective_date,
        "summary": {
            "replayed_window_count": int(len(selection_dates)),
            "processed_window_count": int(processed_window_count),
            "snapshot_ready_count": int(snapshot_ready_count),
            "fact_ready_count": int(fact_ready_count),
            "candidate_ready_count": int(candidate_ready_count),
            "high_or_critical_window_count": int(high_or_critical_window_count),
            "final_fact_refresh_status": final_fact_refresh_status,
            "final_fact_refresh_as_of_date": final_fact_refresh_as_of_date,
            "status_counts": status_counts,
            "row_count_total": int(row_count_total),
            "high_or_critical_row_count": int(high_or_critical_row_count),
            "feature_non_null_count": feature_non_null_totals,
            "feature_non_null_rate": feature_non_null_rate,
            "rolling_window_sample_count_mean": mean_rolling_sample_count,
            "rolling_window_sample_count_max": int(max_rolling_sample_count),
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
    ablation_pre_review_payload: dict[str, Any] | None = None
    no_write_ablation_readout_payload: dict[str, Any] | None = None
    isolated_training_spec_review_payload: dict[str, Any] | None = None
    if write and processed_window_count > 0:
        phase5_payload = generate_distribution_phase5_gate_review(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_phase5",
            as_of_date=effective_date,
            write=True,
        )
        ablation_pre_review_payload = generate_distribution_r_track_isolated_ablation_pre_review(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_r_track",
            as_of_date=effective_date,
            write=True,
        )
        no_write_ablation_readout_payload = generate_distribution_r_track_no_write_ablation_readout(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_r_track",
            as_of_date=effective_date,
            write=True,
        )
        isolated_training_spec_review_payload = generate_distribution_r_track_isolated_training_spec_review(
            runtime_root=runtime_root_path,
            output_root=runtime_root_path / "research" / "distribution_r_track",
            as_of_date=effective_date,
            write=True,
        )

    phase5_r_review = (
        ((((phase5_payload.get("track_reviews") or {}) if isinstance(phase5_payload, dict) else {}).get("r_track") or {}))
        if isinstance((((phase5_payload.get("track_reviews") or {}) if isinstance(phase5_payload, dict) else {}).get("r_track") or {}), dict)
        else {}
    )
    if isinstance(phase5_payload, dict):
        payload["phase5_review"] = {
            "status": str(phase5_payload.get("status") or ""),
            "r_track_review": dict(phase5_r_review),
            "artifact_path": str(
                (
                    phase5_payload.get("artifacts")
                    if isinstance(phase5_payload.get("artifacts"), dict)
                    else {}
                ).get("last_path")
                or ""
            ),
        }
    if isinstance(ablation_pre_review_payload, dict):
        payload["isolated_ablation_pre_review"] = {
            "status": str(ablation_pre_review_payload.get("status") or ""),
            "review_status": str(
                (
                    ablation_pre_review_payload.get("review_summary")
                    if isinstance(ablation_pre_review_payload.get("review_summary"), dict)
                    else {}
                ).get("review_status")
                or ""
            ),
            "artifact_path": str(
                (
                    ablation_pre_review_payload.get("artifacts")
                    if isinstance(ablation_pre_review_payload.get("artifacts"), dict)
                    else {}
                ).get("last_path")
                or ""
            ),
        }
    if isinstance(no_write_ablation_readout_payload, dict):
        verdict = (
            no_write_ablation_readout_payload.get("verdict")
            if isinstance(no_write_ablation_readout_payload.get("verdict"), dict)
            else {}
        )
        payload["no_write_ablation_readout"] = {
            "status": str(no_write_ablation_readout_payload.get("status") or ""),
            "verdict_status": str(verdict.get("status") or ""),
            "artifact_path": str(
                (
                    no_write_ablation_readout_payload.get("artifacts")
                    if isinstance(no_write_ablation_readout_payload.get("artifacts"), dict)
                    else {}
                ).get("last_path")
                or ""
            ),
        }
    if isinstance(isolated_training_spec_review_payload, dict):
        payload["isolated_training_spec_review"] = {
            "status": str(isolated_training_spec_review_payload.get("status") or ""),
            "ready_for_isolated_training_spec": bool(
                (
                    isolated_training_spec_review_payload.get("readiness")
                    if isinstance(isolated_training_spec_review_payload.get("readiness"), dict)
                    else {}
                ).get("ready_for_isolated_training_spec")
            ),
            "artifact_path": str(
                (
                    isolated_training_spec_review_payload.get("artifacts")
                    if isinstance(isolated_training_spec_review_payload.get("artifacts"), dict)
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
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_r_track_backfill",
]
