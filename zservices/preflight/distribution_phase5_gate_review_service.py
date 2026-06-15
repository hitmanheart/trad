"""
文件路径：zservices/preflight/distribution_phase5_gate_review_service.py
文件名：distribution_phase5_gate_review_service.py
文件职责：
- 为 `fix-yj-1 -> P5-M1` 生成 research-only 的分轨门槛评估摘要；
- 统一读取 `T/S/R/D` 四轨当前 latest/history 研究产物，输出最小只读结论；
- 只写 `runtime_data/research/distribution_phase5/` latest + history，不接正式资金、订单、仓位或 RL 主链。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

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


def _resolve_track_latest_or_history_payload(
    *,
    input_root: Path,
    last_name: str,
    history_dir_name: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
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
    payload: dict[str, Any] | None,
) -> dict[str, Any]:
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

    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    reviews = payload.get("track_reviews") if isinstance(payload.get("track_reviews"), dict) else {}
    track_review_summaries: list[dict[str, str]] = []
    for track_id in ("t_track", "s_track", "r_track", "d_track"):
        review = reviews.get(track_id) if isinstance(reviews.get(track_id), dict) else {}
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
        "positive_tracks": [str(item) for item in (summary.get("positive_tracks") or []) if str(item).strip()],
        "insufficient_tracks": [str(item) for item in (summary.get("insufficient_tracks") or []) if str(item).strip()],
        "blocker_tracks": [str(item) for item in (summary.get("blocker_tracks") or []) if str(item).strip()],
        "caution_tracks": [str(item) for item in (summary.get("caution_tracks") or []) if str(item).strip()],
        "ready_for_manual_review_tracks": [
            str(item) for item in (summary.get("ready_for_manual_review_tracks") or []) if str(item).strip()
        ],
        "formal_promotion_allowed": bool(summary.get("formal_promotion_allowed", False)),
        "track_review_summaries": track_review_summaries,
    }


def _build_t_track_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any]:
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
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    adjusted_count = int(summary.get("adjusted_count") or 0)
    blocked_count = int(summary.get("blocked_count") or 0)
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


def _build_t_track_long_window_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    replayed_window_count = int(summary.get("replayed_window_count") or 0)
    evaluated_window_count = int(summary.get("evaluated_window_count") or 0)
    actionable_window_count = int(summary.get("actionable_window_count") or evaluated_window_count)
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


def _build_s_track_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "track_id": "s_track",
            "status": "missing_research_artifact",
            "promotion_view": "insufficient_evidence",
            "summary_line": "S轨研究产物缺失，无法判断高风险候选降权是否改善候选质量。",
            "key_metrics": {},
            "source_path": path,
        }
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    delta = _coerce_float(summary.get("delta_future_return_5d_mean"))
    downweighted_delta = _coerce_float(summary.get("delta_downweighted_vs_baseline_future_return_5d_mean"))
    dropped = int(summary.get("dropped_high_risk_count") or 0)
    downweighted = int(summary.get("risk_downweighted_symbol_count") or 0)
    baseline_count = int(summary.get("baseline_candidate_count") or 0)
    effective_delta = downweighted_delta if downweighted_delta is not None else delta
    effective_action_count = downweighted if downweighted_delta is not None else dropped
    evidence_mode = "soft_downweight" if downweighted_delta is not None else "drop_high_critical"
    if effective_delta is not None and effective_delta > 0.0 and effective_action_count > 0:
        promotion_view = "positive_research_signal_but_sample_thin"
        summary_line = (
            "S轨当前样本里，soft downweight 后 5日后验收益均值改善，方向是正的。"
            if evidence_mode == "soft_downweight"
            else "S轨当前样本里，剔除 high/critical 风险候选后 5日后验收益均值改善，方向是正的。"
        )
    elif effective_delta is not None and effective_delta <= 0.0:
        promotion_view = "negative_or_no_gain"
        summary_line = "S轨当前样本里，风险候选降权后没有看到 5日候选质量改善。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "S轨已有最小 compare，但当前样本或收益读数不足，不能下正式接线结论。"
    return {
        "track_id": "s_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "baseline_candidate_count": baseline_count,
            "dropped_high_risk_count": dropped,
            "risk_downweighted_symbol_count": downweighted,
            "delta_future_return_5d_mean": delta,
            "delta_downweighted_vs_baseline_future_return_5d_mean": downweighted_delta,
            "effective_delta_future_return_5d_mean": effective_delta,
            "evidence_mode": evidence_mode,
        },
        "source_path": path,
    }


def _build_s_track_backfill_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    replayed_window_count = int(summary.get("replayed_window_count") or 0)
    actionable_window_count = int(summary.get("actionable_window_count") or 0)
    improved_window_count = int(summary.get("improved_window_count") or 0)
    improved_window_rate = _coerce_float(summary.get("improved_window_rate"))
    delta = _coerce_float(summary.get("delta_future_return_5d_mean"))
    dropped = int(summary.get("dropped_high_risk_count") or 0)
    downweighted_actionable_window_count = int(summary.get("downweighted_actionable_window_count") or 0)
    downweighted_improved_window_count = int(summary.get("downweighted_improved_window_count") or 0)
    downweighted_improved_window_rate = _coerce_float(summary.get("downweighted_improved_window_rate"))
    downweighted_delta = _coerce_float(summary.get("delta_downweighted_vs_baseline_future_return_5d_mean"))
    downweighted = int(summary.get("risk_downweighted_symbol_count") or 0)
    effective_delta = downweighted_delta if downweighted_delta is not None else delta
    effective_actionable_window_count = (
        downweighted_actionable_window_count if downweighted_delta is not None else actionable_window_count
    )
    evidence_mode = "soft_downweight" if downweighted_delta is not None else "drop_high_critical"
    if (
        replayed_window_count >= 120
        and effective_actionable_window_count >= 10
        and effective_delta is not None
        and effective_delta > 0.0
    ):
        promotion_view = "positive_research_signal_with_long_window_support"
        summary_line = (
            "S轨已具备长窗 research-only 证据：soft downweight 后，整体 5日后验方向为正。"
            if evidence_mode == "soft_downweight"
            else "S轨已具备长窗 research-only 证据：剔除高风险候选后，整体 5日后验方向为正。"
        )
    elif effective_actionable_window_count > 0 and effective_delta is not None and effective_delta > 0.0:
        promotion_view = "positive_research_signal_but_sample_thin"
        summary_line = (
            "S轨当前长窗样本里，soft downweight 后 5日后验收益均值改善，方向是正的。"
            if evidence_mode == "soft_downweight"
            else "S轨当前长窗样本里，剔除高风险候选后 5日后验收益均值改善，方向是正的。"
        )
    elif replayed_window_count > 0 and effective_actionable_window_count == 0:
        promotion_view = "insufficient_evidence"
        summary_line = "S轨已回放历史窗口，但当前几乎没有实际风险候选被降权或剔除，证据仍偏薄。"
    elif replayed_window_count > 0 and effective_delta is not None and effective_delta <= 0.0:
        promotion_view = "negative_or_no_gain"
        summary_line = "S轨已有长窗样本，但风险候选降权后没有看到稳定的 5日候选质量改善。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "S轨已有长窗产物，但当前样本还不足以支持正式 selector 接线判断。"
    return {
        "track_id": "s_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "replayed_window_count": replayed_window_count,
            "actionable_window_count": actionable_window_count,
            "improved_window_count": improved_window_count,
            "improved_window_rate": improved_window_rate,
            "dropped_high_risk_count": dropped,
            "risk_downweighted_symbol_count": downweighted,
            "downweighted_actionable_window_count": downweighted_actionable_window_count,
            "downweighted_improved_window_count": downweighted_improved_window_count,
            "downweighted_improved_window_rate": downweighted_improved_window_rate,
            "delta_future_return_5d_mean": delta,
            "delta_downweighted_vs_baseline_future_return_5d_mean": downweighted_delta,
            "effective_actionable_window_count": effective_actionable_window_count,
            "effective_delta_future_return_5d_mean": effective_delta,
            "evidence_mode": evidence_mode,
        },
        "source_path": path,
    }


def _build_r_track_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "track_id": "r_track",
            "status": "missing_research_artifact",
            "promotion_view": "insufficient_evidence",
            "summary_line": "R轨研究产物缺失，无法判断 observation 候选特征是否具备进入隔离 RL 研究的条件。",
            "key_metrics": {},
            "source_path": path,
        }
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    coverage = summary.get("feature_non_null_count") if isinstance(summary.get("feature_non_null_count"), dict) else {}
    row_count = int(summary.get("row_count_total") or 0)
    core_feature_count = int(coverage.get("distribution_risk_score") or 0)
    if row_count > 0 and core_feature_count > 0:
        promotion_view = "candidate_ready_for_isolated_ablation"
        summary_line = "R轨已能稳定导出低维风险事实特征，可进入隔离 ablation 或只读离线分析。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "R轨当前特征覆盖不足，还不能支持下一步隔离 RL 研究。"
    return {
        "track_id": "r_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "row_count_total": row_count,
            "distribution_risk_score_non_null_count": core_feature_count,
            "ready_for_training_run": bool(payload.get("ready_for_training_run", False)),
        },
        "source_path": path,
    }


def _build_r_track_backfill_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    replayed_window_count = int(summary.get("replayed_window_count") or 0)
    candidate_ready_count = int(summary.get("candidate_ready_count") or 0)
    row_count_total = int(summary.get("row_count_total") or 0)
    high_row_count = int(summary.get("high_or_critical_row_count") or 0)
    non_null_rate = summary.get("feature_non_null_rate") if isinstance(summary.get("feature_non_null_rate"), dict) else {}
    score_rate = _coerce_float(non_null_rate.get("distribution_risk_score"))
    rolling_rate = _coerce_float(non_null_rate.get("rolling_3d_distribution_risk_score_mean"))
    if (
        replayed_window_count >= 120
        and candidate_ready_count >= 10
        and row_count_total > 0
        and score_rate is not None
        and score_rate >= 0.8
    ):
        promotion_view = "candidate_ready_for_isolated_ablation_with_long_window_support"
        summary_line = "R轨已具备长窗 research-only 覆盖率证据，可进入隔离 ablation 或只读离线分析。"
    elif candidate_ready_count > 0 and row_count_total > 0 and score_rate is not None and score_rate >= 0.8:
        promotion_view = "candidate_ready_for_isolated_ablation"
        summary_line = "R轨当前长窗样本里，核心低维风险特征覆盖稳定，可进入下一步隔离分析。"
    elif replayed_window_count > 0 and row_count_total > 0:
        promotion_view = "insufficient_evidence"
        summary_line = "R轨已有长窗样本，但当前覆盖率或样本厚度还不足以支撑下一步隔离训练判断。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "R轨已有长窗产物，但当前还没有形成可用的覆盖率证据。"
    return {
        "track_id": "r_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "replayed_window_count": replayed_window_count,
            "candidate_ready_count": candidate_ready_count,
            "row_count_total": row_count_total,
            "high_or_critical_row_count": high_row_count,
            "distribution_risk_score_non_null_rate": score_rate,
            "rolling_3d_distribution_risk_score_mean_non_null_rate": rolling_rate,
        },
        "source_path": path,
    }


def _build_r_track_no_write_ablation_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    verdict = payload.get("verdict") if isinstance(payload.get("verdict"), dict) else {}
    metrics = payload.get("observation_proxy_metrics") if isinstance(payload.get("observation_proxy_metrics"), dict) else {}
    candidate_contract = payload.get("candidate_contract") if isinstance(payload.get("candidate_contract"), dict) else {}
    verdict_status = str(verdict.get("status") or "")
    feature_count = int(metrics.get("recommended_feature_count") or 0)
    coverage_mean = _coerce_float(metrics.get("candidate_pack_coverage_mean"))
    candidate_ready_count = int(metrics.get("candidate_ready_count") or 0)
    if verdict_status == "worth_isolated_training_experiment":
        promotion_view = "isolated_no_write_ablation_positive_readout"
        summary_line = "R轨 no-write 代理消融读板已完成，推荐特征包具备进入隔离训练实验设计的条件。"
    else:
        promotion_view = "no_write_research_only_not_ready"
        summary_line = "R轨 no-write 代理消融读板已完成，但仍应停在研究层，先补齐阻塞项。"
    return {
        "track_id": "r_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "verdict_status": verdict_status,
            "recommended_feature_count": feature_count,
            "candidate_pack_coverage_mean": coverage_mean,
            "candidate_ready_count": candidate_ready_count,
            "ready_for_training_run": bool(payload.get("ready_for_training_run", False)),
            "ready_for_runtime_profile": bool(payload.get("ready_for_runtime_profile", False)),
        },
        "candidate_contract": {
            "contract_name": str(candidate_contract.get("contract_name") or ""),
            "recommended_feature_names": [
                str(item) for item in (candidate_contract.get("recommended_feature_names") or []) if str(item).strip()
            ],
        },
        "source_path": path,
    }


def _build_d_track_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "track_id": "d_track",
            "status": "missing_research_artifact",
            "promotion_view": "insufficient_evidence",
            "summary_line": "D轨研究产物缺失，无法判断 held/exit 风险命中后是否更容易走差。",
            "key_metrics": {},
            "source_path": path,
        }
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    delta = _coerce_float(summary.get("delta_future_return_5d_mean"))
    exit_count = int(summary.get("held_exit_candidate_count") or 0)
    reduce_count = int(summary.get("held_reduce_candidate_count") or 0)
    if delta is not None and delta < 0.0 and (exit_count > 0 or reduce_count > 0):
        promotion_view = "positive_research_signal_but_sample_thin"
        summary_line = "D轨当前样本里，被标成 exit/reduce 的票后续 5日表现更差，方向上支持解释层继续研究。"
    elif delta is not None and delta >= 0.0:
        promotion_view = "negative_or_no_gain"
        summary_line = "D轨当前样本里，exit/reduce 候选后续并没有更差，暂不支持继续强化下游接线。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "D轨已有最小 compare，但当前还不足以支持更强的 held/exit 研究结论。"
    return {
        "track_id": "d_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "held_exit_candidate_count": exit_count,
            "held_reduce_candidate_count": reduce_count,
            "delta_future_return_5d_mean": delta,
        },
        "source_path": path,
    }


def _build_d_track_backfill_review(payload: dict[str, Any] | None, path: str | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    replayed_window_count = int(summary.get("replayed_window_count") or 0)
    actionable_window_count = int(summary.get("actionable_window_count") or 0)
    improved_window_count = int(summary.get("improved_window_count") or 0)
    improved_window_rate = _coerce_float(summary.get("improved_window_rate"))
    exit_count = int(summary.get("held_exit_candidate_count") or 0)
    reduce_count = int(summary.get("held_reduce_candidate_count") or 0)
    delta = _coerce_float(summary.get("delta_future_return_5d_mean"))
    if replayed_window_count >= 120 and actionable_window_count >= 10 and delta is not None and delta < 0.0:
        promotion_view = "positive_research_signal_with_long_window_support"
        summary_line = "D轨已具备长窗 research-only 证据：被标成 exit/reduce 的票，后续 5日表现整体更差。"
    elif actionable_window_count > 0 and delta is not None and delta < 0.0:
        promotion_view = "positive_research_signal_but_sample_thin"
        summary_line = "D轨当前长窗样本里，被标成 exit/reduce 的票后续 5日表现更差，方向上支持继续研究。"
    elif replayed_window_count > 0 and actionable_window_count == 0:
        promotion_view = "insufficient_evidence"
        summary_line = "D轨已回放历史持仓窗口，但当前几乎没有实际 exit/reduce 命中，证据仍偏薄。"
    elif replayed_window_count > 0 and delta is not None and delta >= 0.0:
        promotion_view = "negative_or_no_gain"
        summary_line = "D轨已有长窗样本，但 exit/reduce 候选后续并没有更差，暂不支持继续强化下游接线。"
    else:
        promotion_view = "insufficient_evidence"
        summary_line = "D轨已有长窗产物，但当前样本还不足以支持更强的 held/exit 研究结论。"
    return {
        "track_id": "d_track",
        "status": str(payload.get("status") or "unknown"),
        "promotion_view": promotion_view,
        "summary_line": summary_line,
        "key_metrics": {
            "replayed_window_count": replayed_window_count,
            "actionable_window_count": actionable_window_count,
            "improved_window_count": improved_window_count,
            "improved_window_rate": improved_window_rate,
            "held_exit_candidate_count": exit_count,
            "held_reduce_candidate_count": reduce_count,
            "delta_future_return_5d_mean": delta,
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
) -> dict[str, Any]:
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
    s_backfill_payload, s_backfill_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_s_track",
        last_name="distribution_s_track_backfill_last.json",
        history_dir_name="distribution_s_track_backfill_history",
        as_of_date=target_date,
    )
    s_payload, s_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_s_track",
        last_name="distribution_s_track_selector_compare_last.json",
        history_dir_name="distribution_s_track_selector_compare_history",
        as_of_date=target_date,
    )
    r_payload, r_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_r_track",
        last_name="distribution_r_track_observation_candidate_last.json",
        history_dir_name="distribution_r_track_observation_candidate_history",
        as_of_date=target_date,
    )
    r_backfill_payload, r_backfill_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_r_track",
        last_name="distribution_r_track_backfill_last.json",
        history_dir_name="distribution_r_track_backfill_history",
        as_of_date=target_date,
    )
    r_no_write_payload, r_no_write_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_r_track",
        last_name="distribution_r_track_no_write_ablation_readout_last.json",
        history_dir_name="distribution_r_track_no_write_ablation_readout_history",
        as_of_date=target_date,
    )
    d_payload, d_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_d_track",
        last_name="distribution_d_track_exit_compare_last.json",
        history_dir_name="distribution_d_track_exit_compare_history",
        as_of_date=target_date,
    )
    d_backfill_payload, d_backfill_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_d_track",
        last_name="distribution_d_track_backfill_last.json",
        history_dir_name="distribution_d_track_backfill_history",
        as_of_date=target_date,
    )
    t_long_payload, t_long_path = _resolve_track_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_t_track",
        last_name="distribution_t_track_long_window_eval_last.json",
        history_dir_name="distribution_t_track_long_window_eval_history",
        as_of_date=target_date,
    )

    effective_date = normalize_iso_date(
        (t_long_payload or {}).get("as_of_date")
        or (t_payload or {}).get("as_of_date")
        or (s_payload or {}).get("as_of_date")
        or (r_payload or {}).get("as_of_date")
        or (d_payload or {}).get("as_of_date")
        or target_date
    )
    t_review = _build_t_track_long_window_review(t_long_payload, t_long_path) or _build_t_track_review(t_payload, t_path)
    reviews = {
        "t_track": t_review,
        "s_track": _build_s_track_backfill_review(s_backfill_payload, s_backfill_path)
        or _build_s_track_review(s_payload, s_path),
        "r_track": (
            _build_r_track_no_write_ablation_review(r_no_write_payload, r_no_write_path)
            or _build_r_track_backfill_review(r_backfill_payload, r_backfill_path)
            or _build_r_track_review(r_payload, r_path)
        ),
        "d_track": (
            _build_d_track_backfill_review(d_backfill_payload, d_backfill_path)
            or _build_d_track_review(d_payload, d_path)
        ),
    }
    positive_tracks = [
        track_id
        for track_id, review in reviews.items()
        if str(review.get("promotion_view") or "").startswith("positive_research_signal")
        or str(review.get("promotion_view") or "") == "candidate_ready_for_isolated_ablation"
        or str(review.get("promotion_view") or "") == "candidate_ready_for_isolated_ablation_with_long_window_support"
        or str(review.get("promotion_view") or "") == "isolated_no_write_ablation_positive_readout"
        or str(review.get("promotion_view") or "") == "long_window_positive_but_still_research_only"
    ]
    insufficient_tracks = [
        track_id
        for track_id, review in reviews.items()
        if str(review.get("promotion_view") or "") == "insufficient_evidence"
        or str(review.get("promotion_view") or "") == "needs_long_window_replay"
    ]
    blocker_tracks = [
        track_id
        for track_id, review in reviews.items()
        if str(review.get("promotion_view") or "") in _BLOCKER_PROMOTION_VIEWS
    ]
    caution_tracks = [
        track_id
        for track_id, review in reviews.items()
        if str(review.get("promotion_view") or "") in _CAUTION_PROMOTION_VIEWS
    ]
    ready_for_manual_review_tracks = [
        track_id
        for track_id, review in reviews.items()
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
    payload = {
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
            "formal_promotion_allowed": False,
            "decision_hint": decision_hint,
            "summary_line": "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。",
        },
        "track_reviews": reviews,
        "next_actions": [
            "T轨：按 09:00 scheduler-only formal_active 已接线处理，后续只统一读板文案与手动入口边界。",
            "S轨：120窗 soft downweight 当前未证实整体改善，先停留 research-only，不推进 formal_candidate。",
            "R轨：4 trader 已齐但 multi-seed 仍不足，下一步补至少第二轮 seed 的 baseline vs candidate 同窗对照。",
            "D轨：扩大命中票窗口，确认 exit/reduce 候选后验走差是否稳定成立。",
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
