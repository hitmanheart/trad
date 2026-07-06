"""
文件路径：zservices/preflight/distribution_t_track_formal_pre_review_service.py
文件名：distribution_t_track_formal_pre_review_service.py
文件职责：
- 为 `fix-yj-1 -> P3-M1` 生成 `T轨` 的最小正式化前复核只读产物；
- 读取 `Phase 5` 的 `T轨` 长窗结论，并只读模拟 `formal_candidate / formal_active` 两档边界；
- 只回答"当前是否具备进入 formal_candidate 的人工复核条件"，不自动切 current formal。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import NotRequired, TypedDict

from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    utc_now_iso,
    utc_now_stamp,
)
from zservices.preflight.distribution_t_track_plan_adjustment_service import (
    generate_distribution_t_track_plan_adjustment,
)

SCHEMA_VERSION = "distribution_t_track_formal_pre_review_v1"
PRODUCER_VERSION = "distribution_t_track_formal_pre_review_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_PLAN_ROOT = Path("reports/trader_plans")
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_t_track"
DEFAULT_HISTORY_KEEP = 30
_MIN_REPLAYED_WINDOWS = 120
_MIN_ACTIONABLE_WINDOWS = 10


class DistributionTTrackPreviewSummary(TypedDict):
    status: str
    usage_boundary: str
    adjustment_status: str
    adjusted_count: int
    blocked_count: int
    baseline_plan_path: str
    final_plan_path: str
    adopted_formal_plan_path: str
    baseline_kept_as_adopted_formal: bool
    reason_summary: list[str]
    distribution_risk_fact_path: str
    distribution_risk_fact_snapshot_path: str


class DistributionTTrackPreReviewSummary(TypedDict):
    status: str
    as_of_date: str
    research_only: bool
    formal_use_allowed: bool
    usage_boundary: str
    claim_boundary: str
    review_status: str
    recommended_usage_boundary: str
    formal_candidate_ready: bool
    formal_active_ready: bool
    manual_signoff_required: bool
    summary_line: str
    blocking_reasons: list[str]
    candidate_preview_status: str
    candidate_preview_adjustment_status: str
    active_preview_status: str
    active_preview_adjustment_status: str


class DistributionTTrackReviewSummaryPayload(TypedDict):
    review_status: str
    recommended_usage_boundary: str
    formal_candidate_ready: bool
    formal_active_ready: bool
    manual_signoff_required: bool
    summary_line: str
    blocking_reasons: list[str]


class DistributionTTrackPhase5ReviewCheck(TypedDict):
    promotion_view: str
    summary_line: str
    long_window_positive: bool


class DistributionTTrackLongWindowThresholds(TypedDict):
    replayed_window_count: int
    replayed_window_threshold: int
    actionable_window_count: int
    actionable_window_threshold: int
    delta_plan_return_5d_proxy_mean: float | None


class DistributionTTrackFormalActiveSchedulerPath(TypedDict):
    status: str
    job_id: str
    usage_boundary: str
    auto_signoff_source: str
    human_read: str


class DistributionTTrackReadinessChecks(TypedDict):
    phase5_t_track: DistributionTTrackPhase5ReviewCheck
    long_window_thresholds: DistributionTTrackLongWindowThresholds
    formal_candidate_preview: DistributionTTrackPreviewSummary
    formal_active_preview: DistributionTTrackPreviewSummary
    formal_active_scheduler_path: DistributionTTrackFormalActiveSchedulerPath


class DistributionTTrackSourcePaths(TypedDict):
    distribution_phase5_gate_review: str | None
    distribution_t_track_long_window_eval: str | None


class DistributionTTrackArtifacts(TypedDict):
    last_path: NotRequired[str]
    history_dir: NotRequired[str]


class DistributionTTrackFormalPreReviewPayload(TypedDict):
    schema_version: str
    producer_version: str
    generated_at: str
    status: str
    as_of_date: str
    research_only: bool
    formal_use_allowed: bool
    usage_boundary: str
    claim_boundary: str
    review_summary: DistributionTTrackReviewSummaryPayload
    readiness_checks: DistributionTTrackReadinessChecks
    next_actions: list[str]
    source_paths: DistributionTTrackSourcePaths
    artifacts: DistributionTTrackArtifacts


def _safe_dict(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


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


def _build_preview_summary(payload: Mapping[str, object]) -> DistributionTTrackPreviewSummary:
    adjustment = _safe_dict(payload.get("distribution_plan_adjustment"))
    adjustment_metadata = _safe_dict(adjustment.get("metadata"))
    summary = _safe_dict(payload.get("summary"))
    input_sources = _safe_dict(payload.get("input_sources"))
    input_artifacts = _safe_dict(payload.get("input_artifacts"))
    reason_summary = [str(item) for item in _safe_list(adjustment.get("reason_summary")) if str(item).strip()]
    baseline_plan_path = str(adjustment.get("baseline_plan_path") or "")
    adopted_formal_plan_path = str(
        adjustment.get("adopted_formal_plan_path")
        or adjustment.get("default_plan_path_after_apply")
        or ""
    )
    return {
        "status": str(payload.get("status") or "missing"),
        "usage_boundary": str(payload.get("usage_boundary") or ""),
        "adjustment_status": str(adjustment.get("adjustment_status") or ""),
        "adjusted_count": _coerce_int(summary.get("adjusted_count")),
        "blocked_count": _coerce_int(summary.get("blocked_count")),
        "baseline_plan_path": baseline_plan_path,
        "final_plan_path": str(adjustment.get("final_plan_path") or ""),
        "adopted_formal_plan_path": adopted_formal_plan_path,
        "baseline_kept_as_adopted_formal": bool(
            baseline_plan_path
            and adopted_formal_plan_path
            and baseline_plan_path == adopted_formal_plan_path
        ),
        "reason_summary": reason_summary,
        "distribution_risk_fact_path": str(
            input_sources.get("distribution_risk_fact")
            or adjustment_metadata.get("distribution_risk_fact_path")
            or ""
        ),
        "distribution_risk_fact_snapshot_path": str(
            input_artifacts.get("distribution_risk_fact_snapshot")
            or adjustment_metadata.get("distribution_risk_fact_snapshot_path")
            or ""
        ),
    }


def _build_blockers(
    *,
    long_window_positive: bool,
    replayed_window_count: int,
    actionable_window_count: int,
    delta_mean: float | None,
    candidate_preview: DistributionTTrackPreviewSummary,
) -> list[str]:
    blockers: list[str] = []
    if not long_window_positive:
        blockers.append("t_track_long_window_not_positive")
    if replayed_window_count < _MIN_REPLAYED_WINDOWS:
        blockers.append("t_track_replayed_window_count_below_threshold")
    if actionable_window_count < _MIN_ACTIONABLE_WINDOWS:
        blockers.append("t_track_actionable_window_count_below_threshold")
    if delta_mean is None or delta_mean <= 0.0:
        blockers.append("t_track_delta_plan_return_not_positive")
    candidate_status = str(candidate_preview.get("status") or "")
    if candidate_status not in {"ready", "baseline_only"}:
        blockers.append("formal_candidate_preview_not_ready")
    if not bool(candidate_preview.get("baseline_kept_as_adopted_formal")):
        blockers.append("formal_candidate_baseline_boundary_not_protected")
    return blockers


def build_distribution_t_track_formal_pre_review_summary(
    payload: Mapping[str, object] | None,
) -> DistributionTTrackPreReviewSummary:
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "as_of_date": "",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "claim_boundary": "pre_review_only_manual_signoff_required",
            "review_status": "missing",
            "recommended_usage_boundary": "research_only",
            "formal_candidate_ready": False,
            "formal_active_ready": False,
            "manual_signoff_required": True,
            "summary_line": "缺少 T轨 formal pre-review 只读产物。",
            "blocking_reasons": ["distribution_t_track_formal_pre_review_not_run"],
            "candidate_preview_status": "missing",
            "candidate_preview_adjustment_status": "",
            "active_preview_status": "missing",
            "active_preview_adjustment_status": "",
        }

    review_summary = _safe_dict(payload.get("review_summary"))
    readiness_checks = _safe_dict(payload.get("readiness_checks"))
    candidate_preview = _safe_dict(readiness_checks.get("formal_candidate_preview"))
    active_preview = _safe_dict(readiness_checks.get("formal_active_preview"))
    return {
        "status": str(payload.get("status") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "research_only": bool(payload.get("research_only", True)),
        "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
        "usage_boundary": str(payload.get("usage_boundary") or "research_only"),
        "claim_boundary": str(payload.get("claim_boundary") or "pre_review_only_manual_signoff_required"),
        "review_status": str(review_summary.get("review_status") or ""),
        "recommended_usage_boundary": str(review_summary.get("recommended_usage_boundary") or "research_only"),
        "formal_candidate_ready": bool(review_summary.get("formal_candidate_ready", False)),
        "formal_active_ready": bool(review_summary.get("formal_active_ready", False)),
        "manual_signoff_required": bool(review_summary.get("manual_signoff_required", True)),
        "summary_line": str(review_summary.get("summary_line") or ""),
        "blocking_reasons": [
            str(item)
            for item in _safe_list(review_summary.get("blocking_reasons"))
            if str(item or "").strip()
        ],
        "candidate_preview_status": str(candidate_preview.get("status") or "missing"),
        "candidate_preview_adjustment_status": str(candidate_preview.get("adjustment_status") or ""),
        "active_preview_status": str(active_preview.get("status") or "missing"),
        "active_preview_adjustment_status": str(active_preview.get("adjustment_status") or ""),
    }


def generate_distribution_t_track_formal_pre_review(
    *,
    as_of_date: str | None = None,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    plan_root: str | Path = DEFAULT_PLAN_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> DistributionTTrackFormalPreReviewPayload:
    runtime_root_path = Path(runtime_root)
    plan_root_path = Path(plan_root)
    repo_root_path = Path(repo_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_t_track_formal_pre_review_last.json"
    out_hist_dir = output_root_path / "distribution_t_track_formal_pre_review_history"
    target_date = normalize_iso_date(as_of_date)

    phase5_payload, phase5_path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_phase5",
        stem="distribution_phase5_gate_review",
        as_of_date=target_date,
    )
    long_window_payload, long_window_path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_t_track",
        stem="distribution_t_track_long_window_eval",
        as_of_date=target_date,
    )

    phase5_t_review = _safe_dict(_safe_dict(_safe_dict(phase5_payload).get("track_reviews")).get("t_track"))
    phase5_metrics = _safe_dict(phase5_t_review.get("key_metrics"))
    long_window_summary = _safe_dict(_safe_dict(long_window_payload).get("summary"))
    effective_date = normalize_iso_date(
        _safe_dict(phase5_payload).get("as_of_date")
        or _safe_dict(long_window_payload).get("as_of_date")
        or target_date
    )

    replayed_window_count = _coerce_int(
        phase5_metrics.get("replayed_window_count")
        or long_window_summary.get("replayed_window_count")
    )
    actionable_window_count = _coerce_int(
        phase5_metrics.get("actionable_window_count")
        or long_window_summary.get("actionable_window_count")
    )
    delta_mean = _coerce_float(
        phase5_metrics.get("delta_plan_return_5d_proxy_mean")
        or long_window_summary.get("delta_plan_return_5d_proxy_mean")
    )
    promotion_view = str(phase5_t_review.get("promotion_view") or "")
    long_window_positive = promotion_view == "long_window_positive_but_still_research_only"

    formal_candidate_preview_payload = (
        generate_distribution_t_track_plan_adjustment(
            as_of_date=effective_date,
            runtime_root=runtime_root_path,
            plan_root=plan_root_path,
            repo_root=repo_root_path,
            usage_boundary="formal_candidate",
            write=False,
        )
        if effective_date
        else {}
    )
    formal_active_preview_payload = (
        generate_distribution_t_track_plan_adjustment(
            as_of_date=effective_date,
            runtime_root=runtime_root_path,
            plan_root=plan_root_path,
            repo_root=repo_root_path,
            usage_boundary="formal_active",
            write=False,
        )
        if effective_date
        else {}
    )
    formal_candidate_preview = _build_preview_summary(_safe_dict(formal_candidate_preview_payload))
    formal_active_preview = _build_preview_summary(_safe_dict(formal_active_preview_payload))

    blockers = _build_blockers(
        long_window_positive=long_window_positive,
        replayed_window_count=replayed_window_count,
        actionable_window_count=actionable_window_count,
        delta_mean=delta_mean,
        candidate_preview=formal_candidate_preview,
    )
    formal_candidate_ready = not blockers
    recommended_boundary = "formal_candidate" if formal_candidate_ready else "research_only"
    review_status = "ready_for_manual_formal_candidate_review" if formal_candidate_ready else "stay_research_only"
    summary_line = (
        "T轨已具备进入 formal_candidate 的人工复核条件；当前 09:00 scheduler-only formal_active 自动入口已固定接线，人工签出提示只服务手动受控入口。"
        if formal_candidate_ready
        else "T轨当前仍应停留在 research_only；先补齐长窗证据或修订当日 preview 阻断。"
    )

    payload: DistributionTTrackFormalPreReviewPayload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready",
        "as_of_date": effective_date,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "claim_boundary": "pre_review_only_manual_signoff_required",
        "review_summary": {
            "review_status": review_status,
            "recommended_usage_boundary": recommended_boundary,
            "formal_candidate_ready": formal_candidate_ready,
            "formal_active_ready": False,
            "manual_signoff_required": True,
            "summary_line": summary_line,
            "blocking_reasons": blockers,
        },
        "readiness_checks": {
            "phase5_t_track": {
                "promotion_view": promotion_view,
                "summary_line": str(phase5_t_review.get("summary_line") or ""),
                "long_window_positive": long_window_positive,
            },
            "long_window_thresholds": {
                "replayed_window_count": replayed_window_count,
                "replayed_window_threshold": _MIN_REPLAYED_WINDOWS,
                "actionable_window_count": actionable_window_count,
                "actionable_window_threshold": _MIN_ACTIONABLE_WINDOWS,
                "delta_plan_return_5d_proxy_mean": delta_mean,
            },
            "formal_candidate_preview": formal_candidate_preview,
            "formal_active_preview": formal_active_preview,
            "formal_active_scheduler_path": {
                "status": "wired_scheduler_only_formal_active",
                "job_id": "distribution_t_track_pre_open_adjustment",
                "usage_boundary": "formal_active",
                "auto_signoff_source": "scheduler_metadata",
                "human_read": "当前 09:00 自动任务已固定走 scheduler-only formal_active 入口；若 pre-review 或边界护栏不满足，执行端仍会自动降级。",
            },
        },
        "next_actions": (
            [
                "先用人工受控入口跑一次 formal_candidate，只读核对 baseline/final diff，并确认候选预览仍以 baseline 作为正式采用版本。",
                "当前 09:00 自动任务已按 scheduler-only formal_active 接线，后续重点是统一 pre-review 读法与真实执行边界。",
                "人工签出提示只作用于手动受控入口，不应被解读成 09:00 自动正式入口还未生效。",
            ]
            if formal_candidate_ready
            else [
                "继续停留在 research_only，先补足 T轨 长窗证据或消除 formal_candidate preview 阻断。",
                "不要把当前 pre-review 结果直接解释成 formal_active 放行结论；即使 09:00 自动入口已接线，边界护栏不满足时执行端也会自动降级。",
            ]
        ),
        "source_paths": {
            "distribution_phase5_gate_review": phase5_path,
            "distribution_t_track_long_window_eval": long_window_path,
        },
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
    "DEFAULT_PLAN_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "build_distribution_t_track_formal_pre_review_summary",
    "generate_distribution_t_track_formal_pre_review",
]
