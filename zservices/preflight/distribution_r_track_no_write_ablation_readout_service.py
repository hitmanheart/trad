"""
文件路径：zservices/preflight/distribution_r_track_no_write_ablation_readout_service.py
文件名：distribution_r_track_no_write_ablation_readout_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1` 生成 R轨 isolated/no-write ablation 代理读板；
- 复用 observation candidate / backfill / isolated ablation pre-review 的推荐特征包；
- 只写 research-only latest/history，不注册 runtime profile、不启动训练、不改正式 RL observation/reward/action/label/serving。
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

SCHEMA_VERSION = "distribution_r_track_no_write_ablation_readout_v1"
PRODUCER_VERSION = "distribution_r_track_no_write_ablation_readout_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_r_track"
DEFAULT_HISTORY_KEEP = 30
_MIN_RECOMMENDED_FEATURE_COUNT = 3
_MIN_CORE_FEATURE_COVERAGE = 0.95
_MIN_CANDIDATE_READY_WINDOWS = 10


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


def _resolve_track_payload(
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


def _feature_non_null_rate(
    *,
    feature_names: list[str],
    backfill_summary: dict[str, Any],
) -> dict[str, float | None]:
    rates = _safe_dict(backfill_summary.get("feature_non_null_rate"))
    out: dict[str, float | None] = {}
    for feature_name in feature_names:
        out[feature_name] = _coerce_float(rates.get(feature_name))
    return out


def _mean_rate(values: dict[str, float | None]) -> float | None:
    valid = [float(value) for value in values.values() if value is not None]
    if not valid:
        return None
    return float(sum(valid) / len(valid))


def _collect_sample_rows(
    *,
    candidate_payload: dict[str, Any],
    feature_names: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    by_trader = _safe_dict(candidate_payload.get("by_trader"))
    for trader, trader_payload_raw in by_trader.items():
        trader_payload = _safe_dict(trader_payload_raw)
        for row_raw in _safe_list(trader_payload.get("feature_rows")):
            row = _safe_dict(row_raw)
            features = _safe_dict(row.get("observation_candidate_features"))
            rows.append(
                {
                    "trader": str(trader),
                    "symbol": str(row.get("symbol") or ""),
                    "risk_level": str(row.get("risk_level") or ""),
                    "recommended_features": {
                        feature_name: features.get(feature_name) for feature_name in feature_names
                    },
                }
            )
            if len(rows) >= int(limit):
                return rows
    return rows


def generate_distribution_r_track_no_write_ablation_readout(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_r_track_no_write_ablation_readout_last.json"
    out_hist_dir = output_root_path / "distribution_r_track_no_write_ablation_readout_history"
    target_date = normalize_iso_date(as_of_date)

    candidate_payload, candidate_path = _resolve_track_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_observation_candidate",
        as_of_date=target_date,
    )
    backfill_payload, backfill_path = _resolve_track_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_backfill",
        as_of_date=target_date,
    )
    pre_review_payload, pre_review_path = _resolve_track_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_isolated_ablation_pre_review",
        as_of_date=target_date,
    )

    pre_review_summary = _safe_dict(pre_review_payload.get("review_summary"))
    recommended_pack = _safe_dict(pre_review_payload.get("recommended_feature_pack"))
    recommended_features = [
        str(item)
        for item in _safe_list(recommended_pack.get("feature_names"))
        if str(item or "").strip()
    ]
    deferred_features = [
        str(item)
        for item in _safe_list(recommended_pack.get("deferred_features"))
        if str(item or "").strip()
    ]
    backfill_summary = _safe_dict(backfill_payload.get("summary"))
    candidate_summary = _safe_dict(candidate_payload.get("summary"))
    feature_rates = _feature_non_null_rate(
        feature_names=recommended_features,
        backfill_summary=backfill_summary,
    )
    candidate_pack_coverage_mean = _mean_rate(feature_rates)
    distribution_score_rate = _coerce_float(feature_rates.get("distribution_risk_score"))
    confidence_score_rate = _coerce_float(feature_rates.get("confidence_score"))
    replayed_window_count = int(backfill_summary.get("replayed_window_count") or 0)
    candidate_ready_count = int(backfill_summary.get("candidate_ready_count") or 0)
    row_count_total = int(backfill_summary.get("row_count_total") or candidate_summary.get("row_count_total") or 0)
    high_or_critical_row_count = int(
        backfill_summary.get("high_or_critical_row_count")
        or candidate_summary.get("high_or_critical_row_count")
        or 0
    )
    ready_for_isolated_ablation_design = bool(
        pre_review_summary.get("ready_for_isolated_ablation_design") is True
    )

    blocker_reasons: list[str] = []
    if not ready_for_isolated_ablation_design:
        blocker_reasons.append("r_track_pre_review_not_ready")
    if len(recommended_features) < _MIN_RECOMMENDED_FEATURE_COUNT:
        blocker_reasons.append("r_track_recommended_feature_count_below_threshold")
    if distribution_score_rate is None or distribution_score_rate < _MIN_CORE_FEATURE_COVERAGE:
        blocker_reasons.append("distribution_risk_score_coverage_below_threshold")
    if confidence_score_rate is None or confidence_score_rate < _MIN_CORE_FEATURE_COVERAGE:
        blocker_reasons.append("confidence_score_coverage_below_threshold")
    if candidate_ready_count < _MIN_CANDIDATE_READY_WINDOWS:
        blocker_reasons.append("candidate_ready_window_count_below_threshold")

    worth_isolated_training_experiment = len(blocker_reasons) == 0
    verdict_status = (
        "worth_isolated_training_experiment"
        if worth_isolated_training_experiment
        else "stay_no_write_research_only"
    )

    effective_date = normalize_iso_date(
        candidate_payload.get("as_of_date")
        or backfill_payload.get("as_of_date")
        or pre_review_payload.get("as_of_date")
        or target_date
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if (candidate_payload and backfill_payload and pre_review_payload) else "missing_inputs",
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "claim_boundary": "no_write_proxy_ablation_readout_only",
        "as_of_date": effective_date,
        "baseline_contract": {
            "contract_name": "current_formal_rl_without_distribution_risk_features",
            "distribution_risk_feature_count": 0,
            "runtime_profile_changed": False,
            "training_started": False,
        },
        "candidate_contract": {
            "contract_name": "distribution_risk_low_dim_v1_candidate",
            "recommended_feature_names": recommended_features,
            "deferred_feature_names": deferred_features,
            "source_fact_version": str(recommended_pack.get("source_fact_version") or ""),
            "runtime_profile_registered": False,
            "training_dataset_written": False,
        },
        "observation_proxy_metrics": {
            "replayed_window_count": replayed_window_count,
            "candidate_ready_count": candidate_ready_count,
            "row_count_total": row_count_total,
            "high_or_critical_row_count": high_or_critical_row_count,
            "recommended_feature_count": int(len(recommended_features)),
            "recommended_feature_non_null_rate": feature_rates,
            "candidate_pack_coverage_mean": candidate_pack_coverage_mean,
            "distribution_risk_score_non_null_rate": distribution_score_rate,
            "confidence_score_non_null_rate": confidence_score_rate,
        },
        "proxy_metric_delta_rows": [
            {
                "metric": "distribution_risk_feature_count",
                "baseline": 0,
                "candidate": int(len(recommended_features)),
                "direction": "candidate_adds_research_only_features",
            },
            {
                "metric": "candidate_pack_coverage_mean",
                "baseline": None,
                "candidate": candidate_pack_coverage_mean,
                "direction": "coverage_readiness_only",
            },
            {
                "metric": "candidate_ready_count",
                "baseline": None,
                "candidate": candidate_ready_count,
                "direction": "sample_thickness_readiness_only",
            },
        ],
        "sample_rows": _collect_sample_rows(
            candidate_payload=candidate_payload,
            feature_names=recommended_features,
            limit=5,
        ),
        "verdict": {
            "status": verdict_status,
            "worth_isolated_training_experiment": worth_isolated_training_experiment,
            "readout_is_formal_ablation_result": False,
            "ready_for_training_run": False,
            "ready_for_runtime_profile": False,
            "blocking_reasons": blocker_reasons,
            "summary_line": (
                "R轨推荐特征包已通过 no-write 代理读板，可进入隔离训练实验设计；当前仍不允许改正式 RL。"
                if worth_isolated_training_experiment
                else "R轨推荐特征包仍应停在 no-write 研究层，先补齐 pre-review、覆盖率或样本厚度。"
            ),
        },
        "safety_floor": {
            "formal_consumers": [],
            "runtime_profile_registered": False,
            "training_started": False,
            "formal_observation_changed": False,
            "reward_action_label_changed": False,
            "latest_model_or_manifest_written": False,
        },
        "input_sources": {
            "distribution_r_track_observation_candidate": candidate_path,
            "distribution_r_track_backfill": backfill_path,
            "distribution_r_track_isolated_ablation_pre_review": pre_review_path,
        },
        "formal_consumers": [],
        "ready_for_training_run": False,
        "ready_for_runtime_profile": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_ablation_result",
            "formal_rl_observation_space",
            "formal_rl_training_dataset",
            "formal_rl_reward_change",
            "formal_rl_action_change",
            "formal_rl_label_change",
            "formal_rl_cutover",
            "model_promotion_gate",
        ],
        "next_actions": [
            "若 verdict.status=worth_isolated_training_experiment，下一步只能设计隔离训练实验，不允许直接切正式 observation。",
            "隔离实验必须单独比较 baseline RL 与 candidate RL，并保留 rollback 到当前正式 observation 的路径。",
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
    "generate_distribution_r_track_no_write_ablation_readout",
]
