"""
文件路径：zservices/preflight/distribution_d_track_formal_pre_review_service.py
文件名：distribution_d_track_formal_pre_review_service.py
文件职责：
- 为 `fix-yj-1 -> P2-D1` 生成 `D轨` 的最小正式化前复核只读产物；
- 读取 `distribution_d_track_exit_compare + distribution_d_track_backfill + distribution_phase5_gate_review`，判断当前是否具备进入人工正式复核的条件；
- 只做 pre-review，不自动生成正式 held/exit 动作，不替代人工签出。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_d_track_formal_pre_review_v1"
PRODUCER_VERSION = "distribution_d_track_formal_pre_review_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_d_track"
DEFAULT_HISTORY_KEEP = 30
_MIN_REPLAYED_WINDOWS = 120
_MIN_ACTIONABLE_WINDOWS = 10


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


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


def _resolve_payload(
    *,
    input_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any], str]:
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=input_root,
        stem=stem,
        as_of_date=as_of_date,
    )
    return _safe_dict(payload), str(path or "")


def build_distribution_d_track_formal_pre_review_summary(
    payload: dict[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "as_of_date": "",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only/pre_review",
            "claim_boundary": "formal_pre_review_only",
            "review_status": "missing",
            "ready_for_manual_formal_review": False,
            "ready_for_formal_execution": False,
            "manual_signoff_required": True,
            "recommended_usage_boundary": "research_only",
            "summary_line": "缺少 D轨 formal pre-review 只读产物。",
            "blocking_reasons": ["distribution_d_track_formal_pre_review_not_run"],
            "phase5_promotion_view": "missing",
            "replayed_window_count": 0,
            "actionable_window_count": 0,
            "delta_future_return_5d_mean": None,
            "medium_reduce_hint_dominant": False,
        }

    review_summary = _safe_dict(payload.get("review_summary"))
    readiness_checks = _safe_dict(payload.get("readiness_checks"))
    phase5_d_track = _safe_dict(readiness_checks.get("phase5_d_track"))
    long_window_thresholds = _safe_dict(readiness_checks.get("long_window_thresholds"))
    medium_hint_read = _safe_dict(readiness_checks.get("medium_hint_read"))
    return {
        "status": str(payload.get("status") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "research_only": bool(payload.get("research_only", True)),
        "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
        "usage_boundary": str(payload.get("usage_boundary") or "research_only/pre_review"),
        "claim_boundary": str(payload.get("claim_boundary") or "formal_pre_review_only"),
        "review_status": str(review_summary.get("review_status") or ""),
        "ready_for_manual_formal_review": bool(review_summary.get("ready_for_manual_formal_review", False)),
        "ready_for_formal_execution": bool(review_summary.get("ready_for_formal_execution", False)),
        "manual_signoff_required": bool(review_summary.get("manual_signoff_required", True)),
        "recommended_usage_boundary": str(review_summary.get("recommended_usage_boundary") or "research_only"),
        "summary_line": str(review_summary.get("summary_line") or ""),
        "blocking_reasons": [
            str(item)
            for item in payload.get("review_summary", {}).get("blocking_reasons", [])
            if str(item or "").strip()
        ]
        if isinstance(payload.get("review_summary"), dict)
        else [],
        "phase5_promotion_view": str(phase5_d_track.get("promotion_view") or "missing"),
        "replayed_window_count": int(long_window_thresholds.get("replayed_window_count") or 0),
        "actionable_window_count": int(long_window_thresholds.get("actionable_window_count") or 0),
        "delta_future_return_5d_mean": _coerce_float(long_window_thresholds.get("delta_future_return_5d_mean")),
        "medium_reduce_hint_dominant": bool(medium_hint_read.get("reduce_hint_dominant")),
    }


def generate_distribution_d_track_formal_pre_review(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_d_track_formal_pre_review_last.json"
    out_hist_dir = output_root_path / "distribution_d_track_formal_pre_review_history"
    target_date = normalize_iso_date(as_of_date)

    compare_payload, compare_path = _resolve_payload(
        input_root=runtime_root_path / "research" / "distribution_d_track",
        stem="distribution_d_track_exit_compare",
        as_of_date=target_date,
    )
    backfill_payload, backfill_path = _resolve_payload(
        input_root=runtime_root_path / "research" / "distribution_d_track",
        stem="distribution_d_track_backfill",
        as_of_date=target_date,
    )
    phase5_payload, phase5_path = _resolve_payload(
        input_root=runtime_root_path / "research" / "distribution_phase5",
        stem="distribution_phase5_gate_review",
        as_of_date=target_date,
    )

    compare_summary = _safe_dict(compare_payload.get("summary"))
    backfill_summary = _safe_dict(backfill_payload.get("summary"))
    phase5_review = _safe_dict(_safe_dict(phase5_payload.get("track_reviews")).get("d_track"))

    replayed_window_count = int(backfill_summary.get("replayed_window_count") or 0)
    actionable_window_count = int(backfill_summary.get("actionable_window_count") or 0)
    improved_window_count = int(backfill_summary.get("improved_window_count") or 0)
    held_exit_candidate_count = int(backfill_summary.get("held_exit_candidate_count") or 0)
    held_reduce_candidate_count = int(backfill_summary.get("held_reduce_candidate_count") or 0)
    medium_reduce_hint_count = int(backfill_summary.get("medium_held_reduce_hint_count") or 0)
    medium_observe_only_count = int(backfill_summary.get("medium_held_observe_only_count") or 0)
    delta_future_return_5d_mean = _coerce_float(backfill_summary.get("delta_future_return_5d_mean"))
    compare_delta = _coerce_float(compare_summary.get("delta_future_return_5d_mean"))
    phase5_promotion_view = str(phase5_review.get("promotion_view") or "")
    phase5_long_window_ready = (
        phase5_promotion_view == "positive_research_signal_with_long_window_support"
    )

    blocking_reasons: list[str] = []
    if not phase5_long_window_ready:
        blocking_reasons.append("d_track_phase5_not_long_window_ready")
    if replayed_window_count < _MIN_REPLAYED_WINDOWS:
        blocking_reasons.append("d_track_replayed_window_count_below_threshold")
    if actionable_window_count < _MIN_ACTIONABLE_WINDOWS:
        blocking_reasons.append("d_track_actionable_window_count_below_threshold")
    if delta_future_return_5d_mean is None or delta_future_return_5d_mean >= 0.0:
        blocking_reasons.append("d_track_long_window_delta_not_negative")
    if held_exit_candidate_count + held_reduce_candidate_count <= 0:
        blocking_reasons.append("d_track_no_actionable_candidates")
    if medium_reduce_hint_count <= 0:
        blocking_reasons.append("d_track_medium_reduce_hint_absent")

    ready_for_manual_formal_review = len(blocking_reasons) == 0
    review_status = (
        "ready_for_manual_formal_explanation_review"
        if ready_for_manual_formal_review
        else "stay_research_only"
    )
    if ready_for_manual_formal_review:
        summary_line = (
            "D轨已具备进入人工正式复核的只读条件：长窗样本、可动作窗口和后验走差方向都已形成。"
        )
    else:
        summary_line = "D轨当前仍应停留在 research-only 解释层，先补齐长窗样本、可动作窗口或后验方向证据。"

    effective_date = normalize_iso_date(
        compare_payload.get("as_of_date")
        or backfill_payload.get("as_of_date")
        or phase5_payload.get("as_of_date")
        or target_date
    )

    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if (compare_payload and backfill_payload and phase5_payload) else "missing_inputs",
        "track_id": "d_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only/pre_review",
        "claim_boundary": "formal_pre_review_only",
        "as_of_date": effective_date,
        "review_summary": {
            "review_status": review_status,
            "ready_for_manual_formal_review": ready_for_manual_formal_review,
            "ready_for_formal_execution": False,
            "manual_signoff_required": True,
            "recommended_usage_boundary": (
                "manual_formal_review_only" if ready_for_manual_formal_review else "research_only"
            ),
            "summary_line": summary_line,
            "blocking_reasons": blocking_reasons,
        },
        "readiness_checks": {
            "phase5_d_track": {
                "promotion_view": phase5_promotion_view,
                "summary_line": str(phase5_review.get("summary_line") or ""),
                "long_window_ready": phase5_long_window_ready,
                "source_path": phase5_path,
            },
            "long_window_thresholds": {
                "replayed_window_count": replayed_window_count,
                "replayed_window_threshold": _MIN_REPLAYED_WINDOWS,
                "actionable_window_count": actionable_window_count,
                "actionable_window_threshold": _MIN_ACTIONABLE_WINDOWS,
                "improved_window_count": improved_window_count,
                "held_exit_candidate_count": held_exit_candidate_count,
                "held_reduce_candidate_count": held_reduce_candidate_count,
                "delta_future_return_5d_mean": delta_future_return_5d_mean,
                "source_path": backfill_path,
            },
            "latest_compare_preview": {
                "status": str(compare_payload.get("status") or "missing"),
                "watch_list_count": int(compare_summary.get("watch_list_count") or 0),
                "held_symbol_count": int(compare_summary.get("held_symbol_count") or 0),
                "held_exit_candidate_count": int(compare_summary.get("held_exit_candidate_count") or 0),
                "held_reduce_candidate_count": int(compare_summary.get("held_reduce_candidate_count") or 0),
                "delta_future_return_5d_mean": compare_delta,
                "source_path": compare_path,
            },
            "medium_hint_read": {
                "medium_held_reduce_hint_count": medium_reduce_hint_count,
                "medium_held_observe_only_count": medium_observe_only_count,
                "reduce_hint_dominant": medium_reduce_hint_count > medium_observe_only_count,
                "source_path": backfill_path,
            },
        },
        "input_sources": {
            "distribution_d_track_exit_compare": compare_path,
            "distribution_d_track_backfill": backfill_path,
            "distribution_phase5_gate_review": phase5_path,
        },
        "formal_consumers": [],
        "ready_for_formal_execution": False,
        "ready_for_training_run": False,
        "ready_for_runtime_profile": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_sell_order",
            "formal_exit_gate",
            "formal_position_reduction",
            "formal_held_override",
            "formal_execution_signoff",
        ],
        "next_actions": [
            "若进入人工正式复核，当前也只允许把 D轨 作为解释层或 advisory 输入，不允许直接接正式 held/exit 执行链。",
            "若未来要让 D轨 真正影响正式动作，必须另立执行链契约、人工签出、回滚路径和 Docker 验收。",
        ],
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
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "build_distribution_d_track_formal_pre_review_summary",
    "generate_distribution_d_track_formal_pre_review",
]
