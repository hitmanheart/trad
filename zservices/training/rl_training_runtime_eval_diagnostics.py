"""
文件路径：zservices/training/rl_training_runtime_eval_diagnostics.py
文件名：rl_training_runtime_eval_diagnostics.py
文件职责：
- 承接 `rl_training_runtime.py` 中 post-eval 只读门禁输入与 compare 诊断 helper；
- 不调整 promotion decision、compare score、reward 主计算或 registry/manifest 写入语义。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Protocol

import numpy as np

from share.utils.json_mapping import as_json_dict as _json_dict
from zservices.training.rl_training_runtime_eval import (
    _build_position_holding_days_payload,
)

JsonDict = dict[str, object]


class _WarningLogger(Protocol):
    def warning(self, msg: str, *args: object) -> None: ...


class _ManifestWithMetadata(Protocol):
    metadata: JsonDict


class _PredictModel(Protocol):
    def predict(self, observation: object, deterministic: bool = True) -> tuple[object, object]: ...


class _FundamentalAnalyzer(Protocol):
    pass


def _float_or_default(value: object, default: float = 0.0) -> float:
    if not isinstance(value, str | bytes | int | float):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _int_or_default(value: object, default: int = 0) -> int:
    if not isinstance(value, str | bytes | int | float):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _iso_date_or_empty(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        return date.fromisoformat(raw).isoformat()
    except (TypeError, ValueError):
        return ""




def _json_list(value: object) -> list[object]:
    if isinstance(value, list | tuple):
        return list(value)
    return []


def _compute_equivalent_return_for_trading_days(
    *,
    total_return: object,
    full_window_trading_days: int,
    target_trading_days: int,
) -> float | None:
    if not isinstance(total_return, str | bytes | int | float):
        return None
    try:
        total = float(total_return)
        full_days = int(full_window_trading_days)
        target_days = int(target_trading_days)
    except (TypeError, ValueError, OverflowError):
        return None
    if full_days <= 0 or target_days <= 0 or total <= -1.0:
        return None
    try:
        return float((1.0 + total) ** (float(target_days) / float(full_days)) - 1.0)
    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
        return None


def _resolve_window_profitability_proxy(
    window_summary: Mapping[str, object] | None,
    *,
    window_key: str,
) -> tuple[float | None, str]:
    node = _json_dict(window_summary)
    profitability_after_fee = node.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), f"trader_window_eval_summaries.{window_key}.profitability_after_fee"
    return None, ""


def _resolve_band_profitability_proxy(
    band_summary: Mapping[str, object] | None,
    *,
    band_key: str,
) -> tuple[float | None, str]:
    node = _json_dict(band_summary)
    profitability_after_fee = node.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), f"trader_window_band_eval_summaries.{band_key}.profitability_after_fee"
    return None, ""


def _build_quality_gate_payload(
    *,
    eval_metrics: Mapping[str, object],
    min_profitability: float,
    min_win_rate: float,
) -> tuple[bool, list[str], JsonDict]:
    profitability_mean = _float_or_default(eval_metrics.get("profitability_mean"))
    win_rate_mean = _float_or_default(eval_metrics.get("win_rate_mean"))
    quality_reasons: list[str] = []
    if profitability_mean < float(min_profitability):
        quality_reasons.append("profitability_below_min")
    if win_rate_mean < float(min_win_rate):
        quality_reasons.append("win_rate_below_min")
    quality_passed = profitability_mean >= float(min_profitability) and win_rate_mean >= float(min_win_rate)
    positive_day_rate_raw = eval_metrics.get("positive_day_rate_mean")
    positive_day_rate_mean = (
        _float_or_default(positive_day_rate_raw)
        if positive_day_rate_raw is not None
        else win_rate_mean
    )
    trade_win_rate_mean = _float_or_default(eval_metrics.get("trade_win_rate_mean"))
    return quality_passed, quality_reasons, {
        "passed": bool(quality_passed),
        "reasons": list(quality_reasons),
        "profitability_mean": float(profitability_mean),
        "win_rate_mean": float(win_rate_mean),
        "win_rate_metric_name": "positive_day_rate",
        "positive_day_rate_mean": float(positive_day_rate_mean),
        "trade_win_rate_mean": float(trade_win_rate_mean),
        "thresholds": {
            "min_profitability": float(min_profitability),
            "min_win_rate": float(min_win_rate),
        },
    }


def _build_sector_evidence_gate_payload(*, meta: Mapping[str, object]) -> tuple[JsonDict, bool, bool]:
    sector_features = _json_dict(meta.get("sector_features"))
    sector_cov = _json_dict(sector_features.get("coverage"))
    member_snapshot_fallback_used = bool(sector_cov.get("member_snapshot_fallback_used", False))
    member_snapshot_earliest_anchor_used = bool(sector_cov.get("member_snapshot_earliest_anchor_used", False))
    evidence_reasons: list[str] = []
    if member_snapshot_fallback_used:
        evidence_reasons.append("sector_member_snapshot_fallback_used")
    if member_snapshot_earliest_anchor_used:
        evidence_reasons.append("sector_member_snapshot_earliest_anchor_used")
    market_env_features = _json_dict(meta.get("market_env_features"))
    market_env_enabled = bool(
        market_env_features.get("enabled_effective")
        or meta.get("enable_market_env_features") is True
    )
    market_env_preflight = _json_dict(market_env_features.get("preflight"))
    market_env_pit_status = "not_applicable"
    market_env_model_end = ""
    if market_env_enabled:
        market_env_model_end = _iso_date_or_empty(
            market_env_preflight.get("model_training_sample_end_date")
            or meta.get("market_env_model_training_sample_end_date")
        )
        as_of_date = _iso_date_or_empty(meta.get("as_of_date"))
        if not market_env_model_end or not as_of_date:
            market_env_pit_status = "unavailable_missing_training_cutoff"
            evidence_reasons.append("market_env_pit_cutoff_unavailable")
        elif market_env_model_end > as_of_date:
            market_env_pit_status = "failed_model_fit_after_as_of"
            evidence_reasons.append("market_env_model_fit_after_as_of")
        else:
            market_env_pit_status = "passed"
    return {
        "facts_only": True,
        "passed": (not evidence_reasons),
        "reasons": list(evidence_reasons),
        "market_env_pit_status": market_env_pit_status,
        "market_env_model_training_sample_end_date": market_env_model_end,
        "market_env_as_of_date": str(meta.get("as_of_date") or "").strip(),
    }, member_snapshot_fallback_used, member_snapshot_earliest_anchor_used


def _build_post_eval_gate_and_compare_payloads(
    *,
    eval_metrics: Mapping[str, object],
    recent_eval_metrics: Mapping[str, object] | None,
    trader_window_eval_metrics: Mapping[str, object] | None,
    trader_window_band_eval_metrics: Mapping[str, object] | None = None,
    trader_type: str | None,
    meta: Mapping[str, object],
    compare_cfg: Mapping[str, object],
    min_profitability: float,
    min_win_rate: float,
    build_eval_compare_summary_fn: Callable[..., JsonDict],
    compute_compare_score_fn: Callable[..., float],
    build_eval_summary_payload_fn: Callable[..., JsonDict],
    curriculum_plan: Mapping[str, object] | None = None,
) -> tuple[bool, list[str], JsonDict, JsonDict, bool, bool, JsonDict, float]:
    quality_passed, quality_reasons, quality_gate_payload = _build_quality_gate_payload(
        eval_metrics=eval_metrics,
        min_profitability=float(min_profitability),
        min_win_rate=float(min_win_rate),
    )
    evidence_gate, member_snapshot_fallback_used, member_snapshot_earliest_anchor_used = _build_sector_evidence_gate_payload(
        meta=meta,
    )
    challenger_compare_summary = build_eval_compare_summary_fn(
        eval_metrics=eval_metrics,
        quality_passed=bool(quality_passed),
        evidence_gate=dict(evidence_gate),
    )
    challenger_compare_summary["evaluation_engine_family"] = "sb3_rollout_env"
    challenger_compare_summary["production_reference_engine_family"] = (
        "unified_training_evaluator_real_daily_backtest"
    )
    challenger_compare_summary["policy_raw_compare"] = {
        "status": "pending_contract_generation",
        "reason": "research_only_policy_raw_compare_sidecar_contract_pending",
        "engine_family": "unified_training_evaluator_real_daily_backtest",
        "source": "pending_sidecar_contract",
        "facts_only": True,
    }
    challenger_compare_summary["evaluation_alignment_review"] = {
        "status": "production_reference_pending",
        "facts_only": True,
        "current_eval_engine_family": "sb3_rollout_env",
        "current_eval_engine_scope": "training_post_eval_and_challenger_compare_summary",
        "current_eval_engine_detail": "stable_baselines3.model.predict + training_env.step",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "production_reference_engine_scope": "formal_offline_eval_and_production_aligned_replay",
        "production_reference_engine_detail": "UnifiedTrainingEvaluator(EvaluationRequest) + real_daily_backtest(T+1 open)",
        "policy_raw_compare_status": "pending_contract_generation",
        "policy_raw_compare_reason": "research_only_policy_raw_compare_sidecar_contract_pending",
        "sorting_guidance": "do_not_read_sb3_rollout_compare_score_as_policy_raw_money_equivalent",
        "next_action": "generate_and_execute_research_only_policy_raw_compare_sidecar",
    }
    challenger_compare_summary["trader_type"] = str(trader_type or meta.get("trader_type") or "")
    recent_compare_summary = build_eval_compare_summary_fn(
        eval_metrics=(recent_eval_metrics if isinstance(recent_eval_metrics, Mapping) else eval_metrics),
        quality_passed=bool(quality_passed),
        evidence_gate=dict(evidence_gate),
    )
    challenger_compare_summary["recent_profitability_mean"] = recent_compare_summary.get("profitability_mean")
    challenger_compare_summary["recent_profitability_after_fee"] = recent_compare_summary.get("profitability_after_fee")
    challenger_compare_summary["recent_profitability_after_fee_source"] = str(
        recent_compare_summary.get("profitability_after_fee_source") or ""
    )
    challenger_compare_summary["recent_compare_status"] = str(recent_compare_summary.get("status") or "")
    recent_prepared_identity = (
        recent_eval_metrics.get("prepared_training_data_identity")
        if isinstance(recent_eval_metrics, Mapping)
        else None
    )
    if isinstance(recent_prepared_identity, Mapping):
        challenger_compare_summary["recent_prepared_training_data_identity"] = dict(
            recent_prepared_identity
        )
    trader_window_eval_metrics = (
        dict(trader_window_eval_metrics)
        if isinstance(trader_window_eval_metrics, Mapping)
        else {}
    )
    trader_window_eval_summaries: JsonDict = {}
    for key, payload in trader_window_eval_metrics.items():
        if not isinstance(payload, Mapping):
            continue
        trader_window_eval_summaries[str(key)] = build_eval_summary_payload_fn(
            eval_metrics=_json_dict(payload.get("metrics")),
            window_days=_int_or_default(payload.get("window_days")),
            label=str(payload.get("label") or str(key)),
        )
    challenger_compare_summary["trader_window_eval_summaries"] = dict(trader_window_eval_summaries)
    trader_window_band_eval_metrics = (
        dict(trader_window_band_eval_metrics)
        if isinstance(trader_window_band_eval_metrics, Mapping)
        else {}
    )
    trader_window_band_eval_summaries: JsonDict = {}
    for key, payload in trader_window_band_eval_metrics.items():
        if not isinstance(payload, Mapping):
            continue
        trader_window_band_eval_summaries[str(key)] = build_eval_summary_payload_fn(
            eval_metrics=_json_dict(payload.get("metrics")),
            window_days=_int_or_default(payload.get("window_days")),
            label=str(payload.get("label") or str(key)),
        )
        band_summary = _json_dict(trader_window_band_eval_summaries.get(str(key)))
        if band_summary:
            band_summary["min_window_days"] = _int_or_default(payload.get("min_window_days"))
            band_summary["max_window_days"] = _int_or_default(payload.get("max_window_days"))
            band_summary["member_window_days"] = _json_list(payload.get("member_window_days"))
            trader_window_band_eval_summaries[str(key)] = band_summary
    challenger_compare_summary["trader_window_band_eval_summaries"] = dict(trader_window_band_eval_summaries)
    raw_band_20d_summary = trader_window_band_eval_summaries.get("band_20d")
    band_20d_summary = dict(raw_band_20d_summary) if isinstance(raw_band_20d_summary, dict) else {}
    approx_window_profitability_after_fee_20d, approx_window_profitability_after_fee_20d_source = (
        _resolve_band_profitability_proxy(
            band_20d_summary,
            band_key="band_20d",
        )
    )
    challenger_compare_summary["approx_window_profitability_after_fee_20d"] = approx_window_profitability_after_fee_20d
    challenger_compare_summary["approx_window_profitability_after_fee_20d_source"] = str(
        approx_window_profitability_after_fee_20d_source
    )
    challenger_compare_summary["approx_window_profitability_after_fee_20d_window_min_days"] = int(
        band_20d_summary.get("min_window_days") or 18
    )
    challenger_compare_summary["approx_window_profitability_after_fee_20d_window_max_days"] = int(
        band_20d_summary.get("max_window_days") or 22
    )
    position_holding_days_payload = (
        eval_metrics.get("position_holding_days")
        if isinstance(eval_metrics.get("position_holding_days"), Mapping)
        else {}
    )
    if not position_holding_days_payload:
        episode_metrics = eval_metrics.get("episode_metrics")
        if isinstance(episode_metrics, list):
            position_holding_days_payload = _build_position_holding_days_payload(
                metrics_list=[_json_dict(item) for item in episode_metrics if isinstance(item, Mapping)]
            )
    challenger_compare_summary["position_holding_days"] = _json_dict(position_holding_days_payload)
    if str(recent_compare_summary.get("status") or "") != "ready":
        challenger_compare_summary["status"] = "degraded"
        errors = _json_list(challenger_compare_summary.get("errors"))
        errors.append("recent_compare_summary_not_ready")
        challenger_compare_summary["errors"] = errors
        notes = _json_list(challenger_compare_summary.get("notes"))
        notes.append(f"recent_compare_status={recent_compare_summary.get('status')}")
        challenger_compare_summary["notes"] = notes
    challenger_compare_score = compute_compare_score_fn(challenger_compare_summary, compare_cfg)
    return (
        bool(quality_passed),
        list(quality_reasons),
        dict(quality_gate_payload),
        dict(evidence_gate),
        bool(member_snapshot_fallback_used),
        bool(member_snapshot_earliest_anchor_used),
        dict(challenger_compare_summary),
        float(challenger_compare_score),
    )


def _log_post_eval_gate_warnings(
    *,
    logger: _WarningLogger,
    member_snapshot_fallback_used: bool,
    member_snapshot_earliest_anchor_used: bool,
    quality_passed: bool,
    quality_gate_payload: Mapping[str, object],
) -> None:
    if member_snapshot_fallback_used:
        logger.warning(
            "板块成分口径发生 fallback（member_snapshot_fallback_used=true）："
            "本次训练的板块特征使用了“最新可用快照”近似历史成分；"
            "为避免误导晋升/结论，本次结果应标记为近似口径（facts-only）。"
        )
    if member_snapshot_earliest_anchor_used:
        logger.warning(
            "板块成分口径发生 earliest-anchor（member_snapshot_earliest_anchor_used=true）："
            "目标窗口早于本地最早 ths_member 快照，当前已固定锚定到最早可用快照；"
            "该结果可用于排障/观察，但默认不作为发布级晋升证据。"
        )
    if not quality_passed:
        logger.warning(
            "模型质量门禁未通过 (profitability=%.6f, win_rate=%.6f)，"
            "模型仍保存但标记为 staging，不会被 Expert 加载",
            _float_or_default(quality_gate_payload.get("profitability_mean")),
            _float_or_default(quality_gate_payload.get("win_rate_mean")),
        )


def _build_promotion_compare_window_payload(
    *,
    as_of_date: str,
    window_days: int,
    selection_mode: str,
    curriculum_plan: Mapping[str, object],
) -> JsonDict:
    return {
        "as_of_date": str(as_of_date),
        "window_days": int(window_days),
        "selection_mode": str(selection_mode),
        "curriculum_window_plan": dict(curriculum_plan),
    }


def _resolve_learning_fields_shadow_readiness(
    *,
    quality_passed: bool,
    evidence_gate: Mapping[str, object],
) -> tuple[bool, list[str]]:
    ready_for_learned_fields = bool(quality_passed and bool(evidence_gate.get("passed")))
    blocked_reasons: list[str] = []
    if not bool(quality_passed):
        blocked_reasons.append("quality_gate_failed")
    if not bool(evidence_gate.get("passed")):
        blocked_reasons.extend([str(x) for x in _json_list(evidence_gate.get("reasons")) if str(x)])
        if not blocked_reasons:
            blocked_reasons.append("evidence_gate_failed")
    return bool(ready_for_learned_fields), list(blocked_reasons)


def _build_learning_fields_shadow_error_summary(
    *,
    out_path: Path,
    error: BaseException,
) -> JsonDict:
    return {
        "status": "error",
        "path": str(out_path.as_posix()),
        "symbol_count": 0,
        "ready_for_learned_fields": False,
        "error": str(error),
    }


def _raise_if_learning_fields_shadow_failed(
    *,
    meta: JsonDict,
    manifest: _ManifestWithMetadata,
    learning_fields_shadow_summary: Mapping[str, object],
) -> None:
    summary = _json_dict(learning_fields_shadow_summary)
    if str(summary.get("status") or "") != "error":
        return
    meta["learning_fields_shadow"] = dict(summary)
    manifest.metadata = dict(meta)
    raise RuntimeError(
        "learning_fields_shadow_build_failed:"
        f"{str(summary.get('error') or 'unknown_error')}"
    )


def _build_learning_fields_shadow_symbol_payload(
    *,
    action_id: int | None,
    probs: list[float] | None,
    target_position_ratio_raw: float | None,
    risk_meta: Mapping[str, object],
    observation_contract: Mapping[str, object],
    env_family_effective: str,
    action_space_family_effective: str,
    seat_env_family_id: str,
    seat_continuous_action_space_family_id: str,
    target_buckets: tuple[float, ...],
    active_symbols: list[str],
    obs_builder_id: str,
) -> JsonDict:
    max_pos = _float_or_default(risk_meta.get("max_position_size"), default=0.8)
    buy_step = _float_or_default(risk_meta.get("buy_step_ratio"), default=0.1)
    action_probs_payload: dict[str, float] | None = None
    bucket_probs: dict[str, float] | None = None

    if str(env_family_effective) == str(seat_env_family_id):
        if str(action_space_family_effective) == str(seat_continuous_action_space_family_id):
            intended_target = float(max(0.0, min(1.0, max_pos * float(target_position_ratio_raw or 0.0))))
        else:
            action_id0 = int(action_id or 0)
            bucket_ratio = float(target_buckets[max(0, min(action_id0, len(target_buckets) - 1))])
            intended_target = float(max(0.0, min(1.0, max_pos * bucket_ratio)))
            probs0 = list(probs or [])
            bucket_probs = {
                f"bucket_{idx}": float(probs0[idx]) if idx < len(probs0) else 0.0
                for idx in range(len(target_buckets))
            }
        current_ratio = 0.0
        urgency = float(max(0.0, min(1.0, abs(intended_target - current_ratio) / max(1e-6, max_pos))))
        if intended_target > current_ratio + 1e-6:
            action_name = "buy"
        elif intended_target < current_ratio - 1e-6:
            action_name = "sell"
        else:
            action_name = "hold"
        if str(action_space_family_effective) != str(seat_continuous_action_space_family_id):
            bucket_probs0 = bucket_probs if isinstance(bucket_probs, dict) else {}
            buy_prob = float(
                sum(
                    bucket_probs0.get(f"bucket_{idx}", 0.0)
                    for idx, ratio in enumerate(target_buckets)
                    if float(ratio) > 0.0
                )
            )
            hold_prob = float(bucket_probs0.get("bucket_0", 0.0))
            action_probs_payload = {
                "hold": float(hold_prob),
                "buy": float(buy_prob),
                "sell": 0.0,
            }
    else:
        probs0 = list(probs or [])
        p_hold = float(probs0[0]) if len(probs0) > 0 else 0.0
        p_buy = float(probs0[1]) if len(probs0) > 1 else 0.0
        p_sell = float(probs0[2]) if len(probs0) > 2 else 0.0
        if int(action_id or 0) == 1:
            intended_target = float(min(max_pos, max(buy_step, max_pos * max(0.0, p_buy))))
            urgency = float(min(1.0, max(0.0, p_buy)))
            action_name = "buy"
        elif int(action_id or 0) == 2:
            intended_target = 0.0
            urgency = float(min(1.0, max(0.0, p_sell)))
            action_name = "sell"
        else:
            intended_target = 0.0
            urgency = 0.0
            action_name = "hold"
        action_probs_payload = {"hold": float(p_hold), "buy": float(p_buy), "sell": float(p_sell)}

    payload: JsonDict = {
        "local_intended_target_position_before_position_sizing": float(max(0.0, min(1.0, intended_target))),
        "local_urgency_before_rebalance_scheduler": float(max(0.0, min(1.0, urgency))),
        "action_name": str(action_name),
        "max_position_size": float(max_pos),
        "buy_step_ratio": float(buy_step),
        "observation_builder_id": str(observation_contract.get("observation_builder_id") or obs_builder_id),
        "observation_schema_version": str(observation_contract.get("schema_version") or ""),
        "feature_set_id": str(observation_contract.get("feature_set_id") or ""),
        "env_family": str(env_family_effective),
        "shadow_context_symbols": list(active_symbols),
    }
    if action_probs_payload is not None:
        payload["action_probs"] = dict(action_probs_payload)
    if action_id is not None:
        payload["action_id"] = int(action_id)
    if bucket_probs is not None:
        action_id0 = int(action_id or 0)
        payload["action_bucket_probs"] = dict(bucket_probs)
        payload["target_bucket_id"] = int(action_id0)
        payload["target_bucket_ratio"] = float(target_buckets[max(0, min(action_id0, len(target_buckets) - 1))])
    elif str(env_family_effective) == str(seat_env_family_id) and str(action_space_family_effective) == str(
        seat_continuous_action_space_family_id
    ):
        payload["target_position_ratio_raw"] = float(max(0.0, min(1.0, float(target_position_ratio_raw or 0.0))))
    return payload


def _build_learning_fields_shadow_artifact(
    *,
    model: _PredictModel,
    symbol_to_df: Mapping[str, object],
    trader_type: str,
    run_id: str,
    as_of_date: str | None,
    manifest_path: Path,
    out_path: Path,
    artifact_id: str,
    initial_balance: float,
    window_size: int,
    risk_params_override: Mapping[str, object] | None,
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_market_env_global_once: bool = False,
    enable_holding_age_context: bool = False,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: _FundamentalAnalyzer | None,
    fundamental_config: Mapping[str, object] | None,
    state_standardization_mode: str,
    ready_for_learned_fields: bool,
    blocked_reasons: list[str],
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    seat_target_position_buckets: list[float] | tuple[float, ...] | None,
    normalize_seat_target_position_buckets_fn: Callable[[object], tuple[float, ...]],
    build_runtime_observation_contract_fn: Callable[..., Mapping[str, object]],
    normalize_env_family_id_fn: Callable[[object], str],
    normalize_action_space_family_id_fn: Callable[..., str],
    build_latest_seat_shadow_observation_fn: Callable[..., tuple[object | None, dict[str, float], list[str]]],
    assert_observation_vector_matches_contract_fn: Callable[..., None],
    normalize_predicted_target_position_ratio_for_slot_fn: Callable[..., float],
    normalize_predicted_action_id_for_slot_fn: Callable[..., int],
    normalize_predicted_action_id_fn: Callable[[object], int],
    try_predict_action_probs_for_slot_fn: Callable[..., list[float] | None],
    try_predict_action_probs_fn: Callable[..., list[float] | None],
    utc_now_iso_fn: Callable[[], str],
    obs_builder_id: str,
    seat_env_family_id: str,
    seat_continuous_action_space_family_id: str,
) -> JsonDict:
    target_buckets = normalize_seat_target_position_buckets_fn(seat_target_position_buckets)
    observation_contract = build_runtime_observation_contract_fn(
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_sector_raw_facts=bool(enable_sector_raw_facts),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        enable_market_env_global_once=bool(enable_market_env_global_once),
        enable_holding_age_context=bool(enable_holding_age_context),
        enable_execution_lot_context=bool(enable_execution_lot_context),
        enable_execution_quantity_context=bool(enable_execution_quantity_context),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(target_buckets),
    )
    symbols_payload: JsonDict = {}
    env_family_effective = normalize_env_family_id_fn(env_family)
    action_space_family_effective = normalize_action_space_family_id_fn(
        action_space_family,
        env_family=env_family_effective,
    )
    for symbol, df in sorted((symbol_to_df or {}).items()):
        if df is None or getattr(df, "empty", True):
            continue
        active_symbols: list[str] = [str(symbol)]
        if env_family_effective == seat_env_family_id:
            obs, risk_meta, active_symbols = build_latest_seat_shadow_observation_fn(
                symbol_to_df=dict(symbol_to_df or {}),
                target_symbol=str(symbol),
                seat_symbol_count=int(seat_symbol_count),
                action_space_family=str(action_space_family_effective),
                target_position_buckets=list(target_buckets),
                window_size=int(window_size),
                initial_balance=float(initial_balance),
                trader_id=f"{str(trader_type)}_rl_shadow_reader",
                risk_params_override=dict(risk_params_override or {}),
                disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
                enable_fundamental=bool(enable_fundamental),
                enable_sector_features=bool(enable_sector_features),
                enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
                enable_sector_raw_facts=bool(enable_sector_raw_facts),
                enable_cyq_features=bool(enable_cyq_features),
                enable_market_env_features=bool(enable_market_env_features),
                enable_market_env_probe_features=bool(enable_market_env_probe_features),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
                enable_market_env_global_once=bool(enable_market_env_global_once),
                enable_holding_age_context=bool(enable_holding_age_context),
                enable_execution_lot_context=bool(enable_execution_lot_context),
                enable_execution_quantity_context=bool(enable_execution_quantity_context),
                enable_stock_behavior_features=bool(enable_stock_behavior_features),
                enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
                fundamental_analyzer=fundamental_analyzer,
                fundamental_config=fundamental_config,
                state_standardization_mode=str(state_standardization_mode or "window"),
            )
        else:
            raise ValueError(f"legacy_learning_fields_shadow_env_family_retired:{env_family_effective}")
        if obs is None:
            continue
        assert_observation_vector_matches_contract_fn(
            stage=f"learning_fields_shadow:{str(symbol)}",
            observation_contract=observation_contract,
            observation=obs,
            source="shadow_observation_builder",
        )
        action, _ = model.predict(obs, deterministic=True)
        target_position_ratio_raw: float | None = None
        if env_family_effective == seat_env_family_id:
            if action_space_family_effective == seat_continuous_action_space_family_id:
                target_position_ratio_raw = normalize_predicted_target_position_ratio_for_slot_fn(
                    action,
                    slot_index=0,
                )
                action_id = None
                probs = None
            else:
                action_id = normalize_predicted_action_id_for_slot_fn(
                    action,
                    slot_index=0,
                    max_action_id=int(len(target_buckets) - 1),
                )
                probs = try_predict_action_probs_for_slot_fn(model=model, obs=obs, slot_index=0) or [0.0] * int(
                    len(target_buckets)
                )
        else:
            action_id = normalize_predicted_action_id_fn(action)
            probs = try_predict_action_probs_fn(model=model, obs=obs) or [0.0, 0.0, 0.0]

        symbols_payload[str(symbol)] = _build_learning_fields_shadow_symbol_payload(
            action_id=action_id,
            probs=probs,
            target_position_ratio_raw=target_position_ratio_raw,
            risk_meta=dict(risk_meta),
            observation_contract=dict(observation_contract),
            env_family_effective=str(env_family_effective),
            action_space_family_effective=str(action_space_family_effective),
            seat_env_family_id=seat_env_family_id,
            seat_continuous_action_space_family_id=seat_continuous_action_space_family_id,
            target_buckets=tuple(target_buckets),
            active_symbols=list(active_symbols),
            obs_builder_id=obs_builder_id,
        )

    payload = {
        "schema_version": 1,
        "facts_only": True,
        "mode": "shadow",
        "generated_at_utc": utc_now_iso_fn(),
        "trader_type": str(trader_type),
        "run_id": str(run_id),
        "as_of_date": str(as_of_date or ""),
        "manifest_path": str(manifest_path.as_posix()),
        "model_artifact_id": str(artifact_id),
        "ready_for_learned_fields": bool(ready_for_learned_fields),
        "blocked_reasons": [str(x) for x in list(blocked_reasons or []) if str(x)],
        "observation_contract": dict(observation_contract),
        "symbols": symbols_payload,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": "success",
        "path": str(out_path.as_posix()),
        "symbol_count": int(len(symbols_payload)),
        "ready_for_learned_fields": bool(ready_for_learned_fields),
    }


def _build_reward_decomposition_report_payload(
    *,
    eval_metrics: Mapping[str, object],
    reward_mode_effective: str,
    state_standardization_mode_effective: str,
    turnover_penalty_coef: float,
    invalid_action_penalty: float,
    utc_now_iso_fn: Callable[[], str],
    reward_mode_uses_rate_only_fee_reward_fn: Callable[[str], bool],
) -> JsonDict:
    ad0 = _json_dict(eval_metrics.get("action_diagnostics"))
    raw_ad0_state = ad0.get("diagnostics_state")
    ad0_state = _json_dict(raw_ad0_state)
    te0 = _json_dict(ad0.get("trade_execution"))
    raw_cost_diag0 = eval_metrics.get("cost_diagnostics")
    cost_diag0 = _json_dict(raw_cost_diag0)
    cost_diag_status = str(cost_diag0.get("status") or ("missing" if not cost_diag0 else "ready"))
    action_diag_status = str(ad0_state.get("status") or ad0.get("status") or ("missing" if not ad0 else "ready"))
    reward_report_notes: list[str] = []
    if cost_diag_status not in {"ready", "not_applicable"}:
        reward_report_notes.append(f"cost_diagnostics_status={cost_diag_status}")
    if action_diag_status not in {"ready", "not_applicable"}:
        reward_report_notes.append(f"action_diagnostics_status={action_diag_status}")
    positive_day_rate_raw = eval_metrics.get("positive_day_rate_mean")
    positive_day_rate_mean = (
        _float_or_default(positive_day_rate_raw)
        if positive_day_rate_raw is not None
        else _float_or_default(eval_metrics.get("win_rate_mean"))
    )
    reward_mode_eff = str(reward_mode_effective)
    fee_reward_enabled = bool(reward_mode_uses_rate_only_fee_reward_fn(reward_mode_eff))
    buy_execution = _json_dict(te0.get("buy"))
    sell_execution = _json_dict(te0.get("sell"))
    sell_block_reasons = _json_dict(sell_execution.get("block_reasons"))
    return {
        "facts_only": True,
        "status": ("degraded" if reward_report_notes else "ready"),
        "computed_at_utc": utc_now_iso_fn(),
        "reward_mode_effective": reward_mode_eff,
        "state_standardization_mode_effective": str(state_standardization_mode_effective),
        "notes": list(reward_report_notes),
        "diagnostics_state": {
            "cost_diagnostics_status": str(cost_diag_status),
            "action_diagnostics_status": str(action_diag_status),
        },
        "cost_proxy": {
            "turnover_proxy": {
                "executed_total": _int_or_default(buy_execution.get("executed"))
                + _int_or_default(sell_execution.get("executed")),
                "coef": float(turnover_penalty_coef),
            },
            "fee_proxy": {
                "enabled": fee_reward_enabled,
                "model": "broker_min5_v1" if fee_reward_enabled else "disabled",
            },
            "invalid_action": {
                "blocked_total": _int_or_default(buy_execution.get("blocked"))
                + _int_or_default(sell_execution.get("blocked")),
                "sell_no_position_count": _int_or_default(sell_block_reasons.get("no_position")),
                "coef": float(invalid_action_penalty),
            },
        },
        "eval_summary": {
            "profitability_mean": _float_or_default(eval_metrics.get("profitability_mean")),
            "risk_adjusted_return_mean": _float_or_default(eval_metrics.get("risk_adjusted_return_mean")),
            "max_drawdown_mean": _float_or_default(eval_metrics.get("max_drawdown_mean")),
            "win_rate_mean": _float_or_default(eval_metrics.get("win_rate_mean")),
            "positive_day_rate_mean": float(positive_day_rate_mean),
            "trade_win_rate_mean": _float_or_default(eval_metrics.get("trade_win_rate_mean")),
            "episodes": _int_or_default(eval_metrics.get("episodes")),
            "collected": _int_or_default(eval_metrics.get("collected")),
        },
        "gate_aligned_metrics": {
            "profitability_mean": _float_or_default(eval_metrics.get("profitability_mean")),
            "risk_adjusted_return_mean": _float_or_default(eval_metrics.get("risk_adjusted_return_mean")),
            "max_drawdown_mean": _float_or_default(eval_metrics.get("max_drawdown_mean")),
            "positive_day_rate_mean": float(positive_day_rate_mean),
            "trade_win_rate_mean": _float_or_default(eval_metrics.get("trade_win_rate_mean")),
            "notes": "facts-only: risk_adjusted_return_mean is Sharpe-like; used as gate-aligned proxy",
        },
        "realistic_cost_estimate": eval_metrics.get("cost_diagnostics"),
        "limits": {
            "note": "Phase1 minimal report: based on eval metrics + trade_execution counts; not a full per-step reward component trace.",
        },
    }


def _build_reward_knob_influence_audit_payload(
    *,
    reward_decomposition_report: Mapping[str, object],
    eval_metrics: Mapping[str, object],
    reward_params_effective: Mapping[str, object],
    algo_cfg_effective: Mapping[str, object],
    utc_now_iso_fn: Callable[[], str],
) -> JsonDict:
    reward_report0 = _json_dict(reward_decomposition_report)
    reward_params0 = _json_dict(reward_params_effective)
    algo_cfg0 = _json_dict(algo_cfg_effective)
    raw_cost_proxy0 = reward_report0.get("cost_proxy")
    cost_proxy0 = _json_dict(raw_cost_proxy0)
    raw_turnover_proxy0 = cost_proxy0.get("turnover_proxy")
    turnover_proxy0 = _json_dict(raw_turnover_proxy0)
    raw_invalid_proxy0 = cost_proxy0.get("invalid_action")
    invalid_proxy0 = _json_dict(raw_invalid_proxy0)
    raw_episode_metrics0 = eval_metrics.get("episode_metrics")
    episode_metrics0 = list(raw_episode_metrics0) if isinstance(raw_episode_metrics0, list) else []
    raw_risk_response0 = eval_metrics.get("risk_response_diagnostics")
    risk_response0 = _json_dict(raw_risk_response0)

    def _episode_metric_mean(metric_key: str) -> float | None:
        vals: list[float] = []
        for row in episode_metrics0:
            if not isinstance(row, Mapping):
                continue
            try:
                val = row.get(metric_key)
                if val is None:
                    continue
                vals.append(float(val))
            except (TypeError, ValueError, OverflowError):
                continue
        return float(np.mean(vals)) if vals else None

    def _approx_ratio(value: float | None, *, anchor_abs: float) -> float | None:
        if value is None:
            return None
        if not np.isfinite(anchor_abs) or float(anchor_abs) <= 1e-9:
            return None
        return float(value) / float(anchor_abs)

    def _fmt_ratio(value: float | None) -> str:
        if value is None:
            return "-"
        try:
            return f"{float(value):.3f}x"
        except (TypeError, ValueError, OverflowError):
            return "-"

    profitability_mean_anchor = _float_or_default(eval_metrics.get("profitability_mean"))
    profitability_mean_abs = float(abs(profitability_mean_anchor))
    ent_coef_eff = _float_or_default(algo_cfg0.get("ent_coef"))
    episode_count = max(
        len(episode_metrics0),
        _int_or_default(eval_metrics.get("episodes")),
        _int_or_default(eval_metrics.get("collected")),
        1,
    )
    turnover_proxy_total_estimate = _float_or_default(turnover_proxy0.get("executed_total")) * _float_or_default(
        turnover_proxy0.get("coef")
    )
    invalid_action_proxy_total_estimate = _float_or_default(invalid_proxy0.get("blocked_total")) * _float_or_default(
        invalid_proxy0.get("coef")
    )
    # The reward anchor is an episode mean, so aggregate proxy totals must be normalized first.
    turnover_proxy_estimate = float(turnover_proxy_total_estimate) / float(episode_count)
    invalid_action_proxy_estimate = float(invalid_action_proxy_total_estimate) / float(episode_count)
    holding_penalty_last_mean = _episode_metric_mean("holding_style_last_penalty")
    risk_pressure_last_reward_adjustment_mean = _episode_metric_mean("risk_pressure_last_reward_adjustment")
    risk_pressure_last_reward_adjustment_raw_mean = _episode_metric_mean("risk_pressure_last_reward_adjustment_raw")
    risk_pressure_last_stop_loss_count_mean = _episode_metric_mean("risk_pressure_last_stop_loss_count")
    risk_pressure_last_take_profit_count_mean = _episode_metric_mean("risk_pressure_last_take_profit_count")

    ratio_payload = {
        "turnover_proxy_estimate_vs_profitability_abs": _approx_ratio(
            turnover_proxy_estimate,
            anchor_abs=profitability_mean_abs,
        ),
        "invalid_action_proxy_estimate_vs_profitability_abs": _approx_ratio(
            invalid_action_proxy_estimate,
            anchor_abs=profitability_mean_abs,
        ),
        "holding_count_penalty_last_mean_vs_profitability_abs": _approx_ratio(
            holding_penalty_last_mean,
            anchor_abs=profitability_mean_abs,
        ),
        "risk_pressure_last_reward_adjustment_mean_vs_profitability_abs": _approx_ratio(
            risk_pressure_last_reward_adjustment_mean,
            anchor_abs=profitability_mean_abs,
        ),
    }
    limitations = [
        "近似影响占比审计：锚点使用 |profitability_mean|，用于回答“旋钮大概打到多大力度”，不是逐步精确 reward 分解。",
        "turnover / invalid_action 基于现有 proxy 统计，不代表真实逐步奖励轨迹。",
        "holding_count / risk_pressure 当前优先使用 episode 末端近似值与行为激活强度，不得误读成逐步精确占比。",
    ]
    if profitability_mean_abs <= 1e-9:
        limitations.append("profitability_mean 过小，relative ratio 可能为空或参考价值有限。")
    reward_report_status = str(reward_report0.get("status") or "ready")
    return {
        "facts_only": True,
        "status": ("degraded" if reward_report_status in {"degraded", "error"} else "ready"),
        "computed_at_utc": utc_now_iso_fn(),
        "summary_line": (
            "anchor=|profitability_mean| "
            f"turnover_episode~{_fmt_ratio(ratio_payload.get('turnover_proxy_estimate_vs_profitability_abs'))} "
            f"invalid_episode~{_fmt_ratio(ratio_payload.get('invalid_action_proxy_estimate_vs_profitability_abs'))} "
            f"holding_last~{_fmt_ratio(ratio_payload.get('holding_count_penalty_last_mean_vs_profitability_abs'))} "
            f"risk_last~{_fmt_ratio(ratio_payload.get('risk_pressure_last_reward_adjustment_mean_vs_profitability_abs'))} "
            f"ent={ent_coef_eff:.4f}"
        ),
        "anchor_metric": {
            "name": "profitability_mean_abs",
            "profitability_mean": float(profitability_mean_anchor),
            "anchor_abs": float(profitability_mean_abs),
            "episodes": _int_or_default(eval_metrics.get("episodes")),
            "collected": _int_or_default(eval_metrics.get("collected")),
        },
        "knob_snapshot": {
            "ent_coef": float(ent_coef_eff),
            "turnover_penalty_coef": _float_or_default(reward_params0.get("turnover_penalty_coef")),
            "invalid_action_penalty": _float_or_default(reward_params0.get("invalid_action_penalty")),
            "holding_count_penalty_coef": _float_or_default(reward_params0.get("holding_count_penalty_coef")),
            "risk_pressure_reward_scale": _float_or_default(reward_params0.get("risk_pressure_reward_scale")),
        },
        "influence_estimates": {
            "turnover_proxy_estimate": float(turnover_proxy_estimate),
            "turnover_proxy_total_estimate": float(turnover_proxy_total_estimate),
            "invalid_action_proxy_estimate": float(invalid_action_proxy_estimate),
            "invalid_action_proxy_total_estimate": float(invalid_action_proxy_total_estimate),
            "proxy_normalization": {
                "unit": "mean_per_evaluation_episode",
                "episode_count": int(episode_count),
                "reason": "profitability_mean is an episode mean; aggregate proxy totals are normalized before comparison",
            },
            "holding_count_penalty_last_mean": (
                float(holding_penalty_last_mean) if holding_penalty_last_mean is not None else None
            ),
            "risk_pressure_last_reward_adjustment_mean": (
                float(risk_pressure_last_reward_adjustment_mean)
                if risk_pressure_last_reward_adjustment_mean is not None
                else None
            ),
            "risk_pressure_last_reward_adjustment_raw_mean": (
                float(risk_pressure_last_reward_adjustment_raw_mean)
                if risk_pressure_last_reward_adjustment_raw_mean is not None
                else None
            ),
            "risk_pressure_last_stop_loss_count_mean": (
                float(risk_pressure_last_stop_loss_count_mean)
                if risk_pressure_last_stop_loss_count_mean is not None
                else None
            ),
            "risk_pressure_last_take_profit_count_mean": (
                float(risk_pressure_last_take_profit_count_mean)
                if risk_pressure_last_take_profit_count_mean is not None
                else None
            ),
            "risk_response_activity": dict(risk_response0),
        },
        "relative_ratio_vs_profitability_abs": dict(ratio_payload),
        "limitations": list(limitations),
    }


def _build_post_eval_reward_diagnostic_payloads(
    *,
    eval_metrics: Mapping[str, object],
    reward_mode_effective: str,
    state_standardization_mode_effective: str,
    turnover_penalty_coef: float,
    invalid_action_penalty: float,
    reward_params_effective: Mapping[str, object],
    algo_cfg_effective: Mapping[str, object],
    utc_now_iso_fn: Callable[[], str],
    reward_mode_uses_rate_only_fee_reward_fn: Callable[[str], bool],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[JsonDict, JsonDict]:
    try:
        reward_decomposition_report = _build_reward_decomposition_report_payload(
            eval_metrics=eval_metrics,
            reward_mode_effective=str(reward_mode_effective),
            state_standardization_mode_effective=str(state_standardization_mode_effective),
            turnover_penalty_coef=float(turnover_penalty_coef),
            invalid_action_penalty=float(invalid_action_penalty),
            utc_now_iso_fn=utc_now_iso_fn,
            reward_mode_uses_rate_only_fee_reward_fn=reward_mode_uses_rate_only_fee_reward_fn,
        )
    except diagnostic_exceptions as exc:
        reward_decomposition_report = {
            "facts_only": True,
            "status": "error",
            "computed_at_utc": utc_now_iso_fn(),
            "error": str(exc),
        }

    try:
        reward_knob_influence_audit = _build_reward_knob_influence_audit_payload(
            reward_decomposition_report=reward_decomposition_report,
            eval_metrics=eval_metrics,
            reward_params_effective=reward_params_effective,
            algo_cfg_effective=algo_cfg_effective,
            utc_now_iso_fn=utc_now_iso_fn,
        )
    except diagnostic_exceptions as exc:
        reward_knob_influence_audit = {
            "facts_only": True,
            "status": "error",
            "computed_at_utc": utc_now_iso_fn(),
            "error": str(exc),
            "limitations": [
                "reward_knob_influence_audit 生成失败；请先检查 reward_decomposition_report / episode_metrics 是否完整。"
            ],
        }
    return _json_dict(reward_decomposition_report), _json_dict(reward_knob_influence_audit)


def _apply_post_eval_reward_diagnostics_metadata(
    *,
    manifest_metadata: JsonDict,
    eval_metrics: Mapping[str, object],
    reward_mode_effective: str,
    state_standardization_mode_effective: str,
    turnover_penalty_coef: float,
    invalid_action_penalty: float,
    reward_params_effective: Mapping[str, object],
    algo_cfg_effective: Mapping[str, object],
    utc_now_iso_fn: Callable[[], str],
    reward_mode_uses_rate_only_fee_reward_fn: Callable[[str], bool],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[JsonDict, JsonDict]:
    reward_decomposition_report, reward_knob_influence_audit = _build_post_eval_reward_diagnostic_payloads(
        eval_metrics=eval_metrics,
        reward_mode_effective=str(reward_mode_effective),
        state_standardization_mode_effective=str(state_standardization_mode_effective),
        turnover_penalty_coef=float(turnover_penalty_coef),
        invalid_action_penalty=float(invalid_action_penalty),
        reward_params_effective=reward_params_effective,
        algo_cfg_effective=algo_cfg_effective,
        utc_now_iso_fn=utc_now_iso_fn,
        reward_mode_uses_rate_only_fee_reward_fn=reward_mode_uses_rate_only_fee_reward_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    manifest_metadata["reward_decomposition_report"] = dict(reward_decomposition_report)
    manifest_metadata["reward_knob_influence_audit"] = dict(reward_knob_influence_audit)
    return dict(reward_decomposition_report), dict(reward_knob_influence_audit)
