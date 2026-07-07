"""
文件路径：zservices/preflight/distribution_phase5_gate_review_service.py
文件名：distribution_phase5_gate_review_service.py
文件职责：
- 为 `fix-yj-1 -> P5-M1` 生成 research-only 的分轨门槛评估摘要；
- 统一读取 `T` 轨活跃研究产物，输出最小只读结论；
- `S/R/D` 轨已退役或冻结为 retired-candidate 标记，不再读取或聚合其历史产物；
- 只写 `runtime_data/research/distribution_phase5/` latest + history，不接正式资金、订单、仓位或 RL 主链。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_phase5_gate_review_v1"
PRODUCER_VERSION = "distribution_phase5_gate_review_service_v1"
JsonDict = dict[str, object]
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_phase5"
DEFAULT_HISTORY_KEEP = 30
_T_TRACK_MIN_ACTIONABLE_WINDOWS_FOR_PROMOTION = 10
_BLOCKER_PROMOTION_VIEWS = {
    "insufficient_evidence",
    "negative_or_no_gain",
    "no_positive_research_signal_yet",
    "no_write_research_only_not_ready",
    "missing_research_artifact",
}
_CAUTION_PROMOTION_VIEWS = {
    "needs_long_window_replay",
    "positive_research_signal_but_sample_thin",
    "candidate_ready_for_isolated_ablation",
}
_READY_FOR_MANUAL_REVIEW_PROMOTION_VIEWS = {
    "positive_research_signal_with_long_window_support",
    "candidate_ready_for_isolated_ablation_with_long_window_support",
    "isolated_no_write_ablation_positive_readout",
    "long_window_positive_but_still_research_only",
}
_TRACK_IDS = ("t_track",)
_ACTIVE_GATE_TRACK_IDS = ("t_track",)
_OPTIONAL_RETIRED_CANDIDATE_TRACK_IDS = ("s_track", "r_track", "d_track")


def _coerce_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, str) and value == "":
            return None
        if not isinstance(value, (str, bytes, int, float)):
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _coerce_int(value: object) -> int:
    try:
        if value is None or (isinstance(value, str) and value == ""):
            return 0
        if not isinstance(value, (str, bytes, int, float)):
            return 0
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _dict_or_empty(value: object) -> JsonDict:
    if isinstance(value, dict):
        return dict(value)
    return {}


def _list_or_empty(value: object) -> list[object]:
    if isinstance(value, list):
        return value
    return []


def _resolve_track_latest_or_history_payload(
    *,
    input_root: Path,
    last_name: str,
    history_dir_name: str,
    as_of_date: str | None,
) -> tuple[JsonDict | None, str | None]:
    target_date = normalize_iso_date(as_of_date)
    hist_dir = input_root / history_dir_name
    if target_date and hist_dir.exists():
        candidates = sorted(hist_dir.glob(f"{target_date}__*.json"))
        if candidates:
            payload = try_read_json(candidates[-1])
            if isinstance(payload, dict):
                return payload, candidates[-1].as_posix()
    last_path = input_root / last_name
    payload = try_read_json(last_path)
    if isinstance(payload, dict):
        return payload, last_path.as_posix()
    return None, None


def build_distribution_phase5_gate_review_summary(
    payload: Mapping[str, object] | None,
) -> JsonDict:
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "as_of_date": "",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "claim_boundary": "phase5_gate_review_only",
            "summary_line": "缺少 Phase 5 分轨门槛读板只读产物。",
            "decision_hint": "missing_phase5_gate_review",
            "positive_tracks": [],
            "insufficient_tracks": [],
            "blocker_tracks": [],
            "caution_tracks": [],
            "ready_for_manual_review_tracks": [],
            "formal_promotion_allowed": False,
            "track_review_summaries": [],
        }

    summary = _dict_or_empty(payload.get("summary"))
    reviews = _dict_or_empty(payload.get("track_reviews"))
    active_track_ids = set(_TRACK_IDS)
    track_review_summaries: list[dict[str, str]] = []
    for track_id in _TRACK_IDS:
        review = _dict_or_empty(reviews.get(track_id))
        track_review_summaries.append(
            {
                "track_id": track_id,
                "promotion_view": str(review.get("promotion_view") or "insufficient_evidence"),
                "summary_line": str(review.get("summary_line") or ""),
            }
        )
    return {
        "status": str(payload.get("status") or "missing"),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "research_only": bool(payload.get("research_only", True)),
        "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
        "usage_boundary": str(payload.get("usage_boundary") or "research_only"),
        "claim_boundary": str(payload.get("claim_boundary") or "phase5_gate_review_only"),
        "summary_line": str(summary.get("summary_line") or ""),
        "decision_hint": str(summary.get("decision_hint") or ""),
        "positive_tracks": [
            str(item)
            for item in _list_or_empty(summary.get("positive_tracks"))
            if str(item).strip() in active_track_ids
        ],
        "insufficient_tracks": [
            str(item)
            for item in _list_or_empty(summary.get("insufficient_tracks"))
            if str(item).strip() in active_track_ids
        ],
        "blocker_tracks": [
            str(item)
            for item in _list_or_empty(summary.get("blocker_tracks"))
            if str(item).strip() in active_track_ids
        ],
        "caution_tracks": [
            str(item)
            for item in _list_or_empty(summary.get("caution_tracks"))
            if str(item).strip() in active_track_ids
        ],
        "ready_for_manual_review_tracks": [
            str(item)
            for item in _list_or_empty(summary.get("ready_for_manual_review_tracks"))
            if str(item).strip() in active_track_ids
        ],
        "optional_retired_candidate_tracks": [
            str(item) for item in _list_or_empty(summary.get("optional_retired_candidate_tracks")) if str(item).strip()
        ],
        "formal_promotion_allowed": bool(summary.get("formal_promotion_allowed", False)),
        "track_review_summaries": track_review_summaries,
    }


def _build_t_track_review(payload: Mapping[str, object] | None, path: str | None) -> JsonDict:
    if not isinstance(payload, dict):
        return {
            "track_id": "t_track",
            "status": "missing_research_artifact",
            "promotion_view": "insufficient_evidence",
            "summary_line": "T轨研究产物缺失，无法判断是否值得进入正式盘前修订。",
            "key_metrics": {},
            "source_path": path,
        }
    status = str(payload.get("status") or "")
    summary = _dict_or_empty(payload.get("summary"))
    adjusted_count = _coerce_int(summary.get("adjusted_count"))
    blocked_count = _coerce_int(summary.get("blocked_count"))
    if status == "ready" and adjusted_count > 0:
        promotion_view = "needs_long_window_replay"
        summary_line = "T轨已能产出 research-only 修订结果，但还缺 120 交易日级别的长窗回放证据。"
    elif status in {"baseline_only", "failed_closed_to_baseline"}:
        promotion_view = "no_positive_research_signal_yet"
        summary_line = "T轨当前主要表现为回退或无调整，暂时看不到可用于正式切换的正向研究信号。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "T轨已有最小产物，但当前还不足以支持是否进入正式 default 切换判断。"
    return {
        "track_id": "t_track",
        "status": status or "unknown",
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "adjusted_count": adjusted_count,
            "blocked_count": blocked_count,
            "research_only": bool(payload.get("research_only", True)),
        },
        "source_path": path,
    }


def _build_t_track_long_window_review(payload: Mapping[str, object] | None, path: str | None) -> JsonDict | None:
    if not isinstance(payload, dict):
        return None
    summary = _dict_or_empty(payload.get("summary"))
    replayed_window_count = _coerce_int(summary.get("replayed_window_count"))
    evaluated_window_count = _coerce_int(summary.get("evaluated_window_count"))
    actionable_window_count = _coerce_int(summary.get("actionable_window_count")) or evaluated_window_count
    delta_mean = _coerce_float(summary.get("delta_plan_return_5d_proxy_mean"))
    negative_improved_rate = _coerce_float(summary.get("negative_return_improved_rate"))
    if (
        replayed_window_count >= 120
        and actionable_window_count >= _T_TRACK_MIN_ACTIONABLE_WINDOWS_FOR_PROMOTION
        and delta_mean is not None
        and delta_mean > 0.0
    ):
        promotion_view = "long_window_positive_but_still_research_only"
        summary_line = "T轨已具备 120 窗以上的正向长窗 research-only 证据，可进入正式化前复核。"
    elif replayed_window_count > 0 and actionable_window_count > 0 and delta_mean is not None and delta_mean > 0.0:
        promotion_view = "positive_research_signal_but_sample_thin"
        summary_line = "T轨长窗回放方向为正，但当前仍是小样本研究证据，不能据此放行正式切换。"
    elif replayed_window_count > 0 and actionable_window_count == 0:
        promotion_view = "insufficient_evidence"
        summary_line = "T轨已有长窗回放，但当前窗口里几乎没有实际修订动作，证据仍偏薄。"
    elif replayed_window_count > 0:
        promotion_view = "negative_or_no_gain"
        summary_line = "T轨已有长窗代理评估，但当前没有看到修订优于 baseline 的稳定方向。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "T轨长窗评估产物存在，但还没有形成可用窗口证据。"
    return {
        "track_id": "t_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "replayed_window_count": replayed_window_count,
            "evaluated_window_count": evaluated_window_count,
            "actionable_window_count": actionable_window_count,
            "delta_plan_return_5d_proxy_mean": delta_mean,
            "negative_return_improved_rate": negative_improved_rate,
        },
        "source_path": path,
    }


def generate_distribution_phase5_gate_review(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> JsonDict:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_phase5_gate_review_last.json"
    out_hist_dir = output_root_path / "distribution_phase5_gate_review_history"
    target_date = normalize_iso_date(as_of_date)

    t_payload, t_path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root_path,
        stem="distribution_plan_adjustment",
        as_of_date=target_date,
    )
    t_long_payload, t_long_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_t_track",
        last_name="distribution_t_track_long_window_eval_last.json",
        history_dir_name="distribution_t_track_long_window_eval_history",
        as_of_date=target_date,
    )

    t_payload_dict = _dict_or_empty(t_payload)
    t_long_payload_dict = _dict_or_empty(t_long_payload)
    effective_date = normalize_iso_date(
        t_long_payload_dict.get("as_of_date")
        or t_payload_dict.get("as_of_date")
        or target_date
    )
    t_review = _build_t_track_long_window_review(t_long_payload, t_long_path) or _build_t_track_review(t_payload, t_path)
    reviews = {
        "t_track": t_review,
    }
    active_reviews = {track_id: reviews[track_id] for track_id in _ACTIVE_GATE_TRACK_IDS}
    positive_tracks = [
        track_id
        for track_id, review in active_reviews.items()
        if str(review.get("promotion_view") or "").startswith("positive_research_signal")
        or str(review.get("promotion_view") or "") == "candidate_ready_for_isolated_ablation"
        or str(review.get("promotion_view") or "") == "candidate_ready_for_isolated_ablation_with_long_window_support"
        or str(review.get("promotion_view") or "") == "isolated_no_write_ablation_positive_readout"
        or str(review.get("promotion_view") or "") == "long_window_positive_but_still_research_only"
    ]
    insufficient_tracks = [
        track_id
        for track_id, review in active_reviews.items()
        if str(review.get("promotion_view") or "") == "insufficient_evidence"
        or str(review.get("promotion_view") or "") == "needs_long_window_replay"
    ]
    blocker_tracks = [
        track_id
        for track_id, review in active_reviews.items()
        if str(review.get("promotion_view") or "") in _BLOCKER_PROMOTION_VIEWS
    ]
    caution_tracks = [
        track_id
        for track_id, review in active_reviews.items()
        if str(review.get("promotion_view") or "") in _CAUTION_PROMOTION_VIEWS
    ]
    ready_for_manual_review_tracks = [
        track_id
        for track_id, review in active_reviews.items()
        if str(review.get("promotion_view") or "") in _READY_FOR_MANUAL_REVIEW_PROMOTION_VIEWS
    ]
    if blocker_tracks:
        decision_hint = "still_research_only_blockers_present"
    elif caution_tracks:
        decision_hint = "still_research_only_wait_more_evidence"
    elif ready_for_manual_review_tracks:
        decision_hint = "ready_for_track_specific_manual_review_only"
    else:
        decision_hint = "still_research_only"
    payload: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready",
        "as_of_date": effective_date,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "summary": {
            "positive_tracks": positive_tracks,
            "insufficient_tracks": insufficient_tracks,
            "blocker_tracks": blocker_tracks,
            "caution_tracks": caution_tracks,
            "ready_for_manual_review_tracks": ready_for_manual_review_tracks,
            "optional_retired_candidate_tracks": list(_OPTIONAL_RETIRED_CANDIDATE_TRACK_IDS),
            "formal_promotion_allowed": False,
            "decision_hint": decision_hint,
            "summary_line": "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。",
        },
        "track_reviews": reviews,
        "next_actions": [
            "T轨：按 09:00 scheduler-only formal_active 已接线处理，后续只统一读板文案与手动入口边界。",
            "S/R/D轨：降级为 optional retired-candidate 历史证据，不再作为 Phase 5 活跃门槛或 formal_candidate 推进项。",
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
    "build_distribution_phase5_gate_review_summary",
    "generate_distribution_phase5_gate_review",
]
