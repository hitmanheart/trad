"""
文件路径：zservices/preflight/distribution_r_track_isolated_ablation_pre_review_service.py
文件名：distribution_r_track_isolated_ablation_pre_review_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1` 生成 `R轨` isolated ablation 前置只读复核产物；
- 统一读取 `R轨 observation candidate + backfill + phase5`，给出推荐特征包与阻塞项；
- 只写 `runtime_data/research/distribution_r_track/` latest + history，不接正式 RL observation/reward/action/label/serving。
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

SCHEMA_VERSION = "distribution_r_track_isolated_ablation_pre_review_v1"
PRODUCER_VERSION = "distribution_r_track_isolated_ablation_pre_review_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_r_track"
DEFAULT_HISTORY_KEEP = 30
_MIN_REPLAYED_WINDOWS = 120
_MIN_CANDIDATE_READY_WINDOWS = 10
_MIN_RECOMMENDED_FEATURE_COVERAGE = 0.95
_MIN_MINIMUM_FEATURE_COVERAGE = 0.80


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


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
    runtime_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any], str]:
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root / "research" / "distribution_r_track",
        stem=stem,
        as_of_date=as_of_date,
    )
    return _safe_dict(payload), str(path or "")


def _build_feature_rows(
    *,
    feature_names: list[str],
    feature_rates: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str], list[str], list[str]]:
    rows: list[dict[str, Any]] = []
    recommended: list[str] = []
    usable_but_not_recommended: list[str] = []
    blocked: list[str] = []
    for feature_name in feature_names:
        rate = _coerce_float(feature_rates.get(feature_name))
        if rate is None:
            status = "missing_rate"
            blocked.append(feature_name)
        elif rate >= _MIN_RECOMMENDED_FEATURE_COVERAGE:
            status = "recommended"
            recommended.append(feature_name)
        elif rate >= _MIN_MINIMUM_FEATURE_COVERAGE:
            status = "usable_but_not_recommended"
            usable_but_not_recommended.append(feature_name)
        else:
            status = "blocked_low_coverage"
            blocked.append(feature_name)
        rows.append(
            {
                "feature_name": feature_name,
                "non_null_rate": rate,
                "status": status,
            }
        )
    return rows, recommended, usable_but_not_recommended, blocked


def generate_distribution_r_track_isolated_ablation_pre_review(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_r_track_isolated_ablation_pre_review_last.json"
    out_hist_dir = output_root_path / "distribution_r_track_isolated_ablation_pre_review_history"
    target_date = normalize_iso_date(as_of_date)

    candidate_payload, candidate_path = _resolve_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_observation_candidate",
        as_of_date=target_date,
    )
    backfill_payload, backfill_path = _resolve_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_backfill",
        as_of_date=target_date,
    )
    phase5_payload, phase5_path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_phase5",
        stem="distribution_phase5_gate_review",
        as_of_date=target_date,
    )
    phase5_payload = _safe_dict(phase5_payload)
    phase5_review = _safe_dict(_safe_dict(phase5_payload.get("track_reviews")).get("r_track"))
    backfill_summary = _safe_dict(backfill_payload.get("summary"))
    feature_contract = _safe_dict(candidate_payload.get("feature_contract"))
    feature_names = [str(item) for item in _safe_list(feature_contract.get("feature_names")) if str(item).strip()]
    feature_rates = _safe_dict(backfill_summary.get("feature_non_null_rate"))
    feature_rows, recommended_features, usable_features, blocked_features = _build_feature_rows(
        feature_names=feature_names,
        feature_rates=feature_rates,
    )

    replayed_window_count = int(backfill_summary.get("replayed_window_count") or 0)
    candidate_ready_count = int(backfill_summary.get("candidate_ready_count") or 0)
    row_count_total = int(backfill_summary.get("row_count_total") or 0)
    high_or_critical_row_count = int(backfill_summary.get("high_or_critical_row_count") or 0)
    rolling_window_sample_count_mean = _coerce_float(backfill_summary.get("rolling_window_sample_count_mean"))
    rolling_window_sample_count_max = int(backfill_summary.get("rolling_window_sample_count_max") or 0)
    phase5_promotion_view = str(phase5_review.get("promotion_view") or "")
    long_window_ready = phase5_promotion_view == "candidate_ready_for_isolated_ablation_with_long_window_support"

    blocking_reasons: list[str] = []
    if not long_window_ready:
        blocking_reasons.append("r_track_phase5_not_long_window_ready")
    if replayed_window_count < _MIN_REPLAYED_WINDOWS:
        blocking_reasons.append("r_track_replayed_window_count_below_threshold")
    if candidate_ready_count < _MIN_CANDIDATE_READY_WINDOWS:
        blocking_reasons.append("r_track_candidate_ready_count_below_threshold")
    if not recommended_features:
        blocking_reasons.append("r_track_no_recommended_feature_pack")

    ready_for_isolated_ablation_design = len(blocking_reasons) == 0
    review_status = (
        "ready_for_isolated_ablation_design"
        if ready_for_isolated_ablation_design
        else "stay_coverage_only"
    )
    if ready_for_isolated_ablation_design:
        summary_line = (
            "R轨已具备进入隔离 ablation 设计的只读条件：样本厚度、候选窗口与低维特征覆盖率都已够用。"
        )
    else:
        summary_line = "R轨当前仍应停留在覆盖率观察层，先补齐长窗样本或推荐特征覆盖率。"

    effective_date = normalize_iso_date(
        candidate_payload.get("as_of_date")
        or backfill_payload.get("as_of_date")
        or phase5_payload.get("as_of_date")
        or target_date
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if (candidate_payload or backfill_payload or phase5_payload) else "missing_inputs",
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "claim_boundary": "isolated_ablation_pre_review_only",
        "as_of_date": effective_date,
        "review_summary": {
            "review_status": review_status,
            "ready_for_isolated_ablation_design": ready_for_isolated_ablation_design,
            "ready_for_training_run": False,
            "ready_for_runtime_profile": False,
            "summary_line": summary_line,
            "blocking_reasons": blocking_reasons,
        },
        "readiness_checks": {
            "phase5_r_track": {
                "promotion_view": phase5_promotion_view,
                "summary_line": str(phase5_review.get("summary_line") or ""),
                "long_window_ready": long_window_ready,
                "source_path": str(phase5_path or ""),
            },
            "long_window_thresholds": {
                "replayed_window_count": replayed_window_count,
                "replayed_window_threshold": _MIN_REPLAYED_WINDOWS,
                "candidate_ready_count": candidate_ready_count,
                "candidate_ready_threshold": _MIN_CANDIDATE_READY_WINDOWS,
                "row_count_total": row_count_total,
                "high_or_critical_row_count": high_or_critical_row_count,
                "rolling_window_sample_count_mean": rolling_window_sample_count_mean,
                "rolling_window_sample_count_max": rolling_window_sample_count_max,
            },
            "feature_pack_preview": {
                "minimum_feature_coverage_threshold": _MIN_MINIMUM_FEATURE_COVERAGE,
                "recommended_feature_coverage_threshold": _MIN_RECOMMENDED_FEATURE_COVERAGE,
                "recommended_features": recommended_features,
                "usable_but_not_recommended_features": usable_features,
                "blocked_features": blocked_features,
                "feature_rows": feature_rows,
                "source_path": backfill_path,
            },
        },
        "recommended_feature_pack": {
            "pack_name": "distribution_risk_low_dim_v1",
            "feature_names": recommended_features,
            "deferred_features": usable_features + blocked_features,
            "source_fact_version": str(feature_contract.get("source_fact_version") or ""),
            "feature_contract_version": str(candidate_payload.get("schema_version") or ""),
        },
        "input_sources": {
            "distribution_r_track_observation_candidate": candidate_path,
            "distribution_r_track_backfill": backfill_path,
            "distribution_phase5_gate_review": str(phase5_path or ""),
        },
        "formal_consumers": [],
        "ready_for_training_run": False,
        "ready_for_runtime_profile": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_rl_observation_space",
            "formal_rl_training_dataset",
            "formal_rl_reward_change",
            "formal_rl_action_change",
            "formal_rl_label_change",
            "formal_rl_cutover",
        ],
        "next_actions": [
            "只允许基于 recommended_feature_pack 做 isolated/no-write ablation，不允许接正式 RL observation。",
            "先验证 recommended_feature_pack 的离线对照价值，再决定是否补第二轮事实特征。",
            "dragon_tiger_sell_pressure_score 与 market_confirmation_score 当前覆盖率不足，先保持 deferred，不要硬接训练入口。",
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
    "generate_distribution_r_track_isolated_ablation_pre_review",
]
