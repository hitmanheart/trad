"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py
文件名：trading_plan_generation_service_trader_signals_snapshot.py
文件职责：
- 从 trading_plan_generation_service.py 拆分：基于 stock_selection_snapshot + 本地 OHLCV 生成 per-trader signals 的实现；
- 主文件保留稳定入口（thin wrapper），本模块仅被主文件调用/导入。

设计说明（Phase 2.5 Source/Data）：
- 允许从 trader prediction 可选透传学习字段（`local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / training_run_id / training_manifest_path`）；
- 默认只做 facts-only 透传与训练证据摘要；
- 若 learning-fields 已 ready 且 symbol 当前已有持仓，
  允许优先用 `local_intended_target_position_before_position_sizing` 决定 held 目标仓位；
- 训练证据只读本地 manifest，缺失时必须显式写明 blocked_reasons，避免“看起来像学习字段其实没有证据”。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, SupportsFloat, SupportsIndex

from strategies.ai_traders.trader_runtime_support import (
    compute_named_seat_current_position_ratio,
    extract_named_seat_state,
)
from zservices.trading.trading_plan_generation_shared import (
    select_dominant_counter_key as _select_dominant_counter_key,
    summarize_action_space_identity as _summarize_action_space_identity,
    summarize_bucket_action_usage as _summarize_bucket_action_usage,
    summarize_bucket_contract as _summarize_bucket_contract,
    summarize_buy_execution_diagnostics as _summarize_buy_execution_diagnostics,
    summarize_cash_reserve_diagnostics as _summarize_cash_reserve_diagnostics,
    summarize_registry_write_gate as _summarize_registry_write_gate,
    summarize_risk_response_diagnostics as _summarize_risk_response_diagnostics,
    summarize_sell_execution_diagnostics as _summarize_sell_execution_diagnostics,
)

__all__ = (
    "_build_trader_signals_from_stock_selection_snapshot", "_increment_counter", "_select_dominant_counter_key",
    "_summarize_action_space_identity", "_summarize_bucket_action_usage", "_summarize_bucket_contract",
    "_summarize_buy_execution_diagnostics", "_summarize_cash_reserve_diagnostics", "_summarize_registry_write_gate",
    "_summarize_risk_response_diagnostics", "_summarize_sell_execution_diagnostics",
)

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

MIN_TRAINING_EVAL_EPISODES = 15
MIN_TRAINING_EPISODE_METRICS = 1
_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}

JsonDict = dict[str, object]
SignalRows = dict[str, JsonDict]
ObjectCache = dict[str, object]


def _build_effective_selection_scores(
    *,
    symbols: list[str],
    scores_by_symbol: dict[str, float],
) -> tuple[dict[str, float], JsonDict]:
    """Normalize ranker raw scores into positive execution weights.

    人话：
    - 原始 ranker 分数常常全是负数，但相对排序仍然有信息；
    - 计划生成需要的是“正向可比较强度”，不是“raw score 必须 > 0”。
    """
    ordered_rows: list[tuple[str, float]] = []
    for sym in symbols:
        sym_s = str(sym or "").strip()
        if not sym_s:
            continue
        try:
            raw = float(scores_by_symbol.get(sym_s, 0.0) or 0.0)
        except (TypeError, ValueError, OverflowError):
            raw = 0.0
        ordered_rows.append((sym_s, float(raw)))
    if not ordered_rows:
        return {}, {"status": "missing_candidates", "method": "rank_shift_v1"}

    ordered_rows.sort(key=lambda item: (float(item[1]), str(item[0])), reverse=True)
    raw_values = [float(v) for _sym, v in ordered_rows]
    raw_min = float(min(raw_values))
    raw_max = float(max(raw_values))
    denom = float(raw_max - raw_min)
    total = int(len(ordered_rows))
    out: dict[str, float] = {}
    for idx, (sym_s, raw) in enumerate(ordered_rows):
        rank_component = float(total - idx) / float(total) if total > 0 else 0.0
        if denom > 1e-12:
            shifted_component = float(raw - raw_min) / float(denom)
        else:
            shifted_component = 1.0
        effective = float(max(1e-6, 0.7 * rank_component + 0.3 * shifted_component))
        out[sym_s] = effective
    return out, {
        "status": "ready",
        "method": "rank_shift_v1",
        "candidate_count": int(total),
        "raw_score_min": float(raw_min),
        "raw_score_max": float(raw_max),
        "all_raw_scores_non_positive": bool(raw_max <= 0.0),
    }


def _increment_counter(bucket: dict[str, int], key: object) -> None:
    try:
        k = str(key or "").strip()
    except (TypeError, ValueError):
        k = ""
    if not k:
        return
    bucket[k] = int(bucket.get(k, 0) or 0) + 1


def _held_learning_fields_current_position_ratio(
    *,
    trader_type: str,
    portfolio_context: Mapping[str, object] | None,
    symbol_position: Mapping[str, object] | None,
    held_reasoning_snapshot: Mapping[str, object] | None,
    last_price: float,
) -> float:
    snapshot = dict(held_reasoning_snapshot) if isinstance(held_reasoning_snapshot, Mapping) else {}
    try:
        current_ratio = snapshot.get("current_position_ratio")
        parsed_current_ratio = _try_float_or_none(current_ratio)
        if parsed_current_ratio is not None:
            return float(min(1.0, max(0.0, parsed_current_ratio)))
    except (TypeError, ValueError, OverflowError):
        pass
    seat_state = extract_named_seat_state(
        dict(portfolio_context) if isinstance(portfolio_context, Mapping) else {},
        str(trader_type),
    )
    return float(
        min(
            1.0,
            max(
                0.0,
                compute_named_seat_current_position_ratio(
                    current_symbol_position=(dict(symbol_position) if isinstance(symbol_position, Mapping) else {}),
                    seat_state=(dict(seat_state) if isinstance(seat_state, dict) else {}),
                    last_price=float(max(0.0, float(last_price or 0.0))),
                ),
            ),
        )
    )


def _build_held_learning_fields_override(
    *,
    trader_type: str,
    portfolio_context: Mapping[str, object] | None,
    symbol_position: Mapping[str, object] | None,
    held_reasoning_snapshot: Mapping[str, object] | None,
    last_price: float,
    intended_target_position: float | None,
    confidence: float,
    urgency: float | None,
    training_evidence: Mapping[str, object] | None,
    raw_payload: Mapping[str, object] | None,
    base_reasoning: str,
) -> JsonDict | None:
    if not isinstance(symbol_position, Mapping) or not bool(symbol_position.get("has_position")):
        return None
    if not isinstance(training_evidence, Mapping) or not bool(training_evidence.get("ready_for_learned_fields")):
        return None
    intended = _try_float_or_none(intended_target_position)
    if intended is None:
        return None
    intended = float(min(1.0, max(0.0, intended)))
    current_ratio = _held_learning_fields_current_position_ratio(
        trader_type=str(trader_type),
        portfolio_context=portfolio_context,
        symbol_position=symbol_position,
        held_reasoning_snapshot=held_reasoning_snapshot,
        last_price=float(last_price),
    )
    delta = float(intended - current_ratio)
    if abs(delta) < 0.0025:
        return {
            "route": "keep",
            "target_position": float(intended),
            "reasoning": str(base_reasoning or "")
            or (
                "learning_fields_ready_hold("
                f"current_position_ratio={current_ratio:.4f},"
                f"intended_target_position={intended:.4f})"
            ),
        }

    seat_state = extract_named_seat_state(
        dict(portfolio_context) if isinstance(portfolio_context, Mapping) else {},
        str(trader_type),
    )
    approved_buying_power = float(_try_float_or_none((seat_state or {}).get("approved_buying_power")) or 0.0)
    deployable_cash = float(_try_float_or_none((seat_state or {}).get("deployable_cash")) or 0.0)
    confidence_effective = float(min(1.0, max(0.0, max(float(confidence or 0.0), float(urgency or 0.0)))))
    reasoning = (
        "learning_fields_ready_override("
        f"current_position_ratio={current_ratio:.4f},"
        f"intended_target_position={intended:.4f},"
        f"urgency={float(urgency or 0.0):.4f})"
    )
    if base_reasoning:
        reasoning = f"{reasoning}|fallback={str(base_reasoning)}"
    override_snapshot: JsonDict = {
        "reasoning_key": "learning_fields_ready_override",
        "style_metrics": {
            "current_position_ratio": float(current_ratio),
            "intended_target_position": float(intended),
            "local_urgency_before_rebalance_scheduler": (float(urgency) if urgency is not None else None),
        },
        "metric_sequence": [
            ("current_position_ratio", float(current_ratio), ".4f"),
            ("intended_target_position", float(intended), ".4f"),
            ("local_urgency_before_rebalance_scheduler", float(urgency or 0.0), ".4f"),
        ],
        "sellable_shares": float(_try_float_or_none(symbol_position.get("sellable_shares")) or 0.0),
        "locked_shares_today": float(_try_float_or_none(symbol_position.get("locked_shares_today")) or 0.0),
        "current_position_ratio": float(current_ratio),
        "avg_cost": float(_try_float_or_none(symbol_position.get("avg_cost")) or 0.0),
        "target_position_label": "intended_target_position",
        "target_position": float(intended),
        "approved_buying_power": float(max(0.0, approved_buying_power)),
        "deployable_cash": float(max(0.0, deployable_cash)),
        "fallback_reasoning_key": (
            str((held_reasoning_snapshot or {}).get("reasoning_key") or "").strip()
            if isinstance(held_reasoning_snapshot, Mapping)
            else None
        ),
    }
    if delta < 0.0:
        return {
            "route": "sell",
            "signal_action": ("sell" if intended <= 1e-9 else "reduce"),
            "target_position": float(intended),
            "confidence": float(confidence_effective),
            "reasoning": reasoning,
            "held_reasoning_snapshot": override_snapshot,
            "seat_action_mode": ("held_exit" if intended <= 1e-9 else "held_reduce"),
            "seat_state_applied": bool((raw_payload or {}).get("seat_state_applied")),
        }
    if approved_buying_power <= 0.0 or deployable_cash <= 0.0:
        return None
    return {
        "route": "buy",
        "signal_action": "buy",
        "target_position": float(intended),
        "confidence": float(confidence_effective),
        "reasoning": reasoning,
        "held_reasoning_snapshot": override_snapshot,
        "seat_action_mode": "active_buy",
        "seat_state_applied": True,
    }


def _try_float_or_none(v: object) -> float | None:
    try:
        if v is None:
            return None
        if isinstance(v, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(v)
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_zero(value: object) -> int:
    try:
        if value is None:
            return 0
        if isinstance(value, (int, float, str, bytes, bytearray, SupportsIndex)):
            return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0
    return 0


def _clamp01_or_none(v: object) -> float | None:
    value = _try_float_or_none(v)
    if value is None:
        return None
    return float(max(0.0, min(1.0, value)))


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _try_str_or_none(v: object) -> str | None:
    try:
        s = str(v or "").strip()
    except (TypeError, ValueError):
        return None
    return s if s else None


def _normalize_optimization_lane(raw: object) -> str:
    lane = str(raw or "").strip().lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _build_optimization_summary_line(
    *,
    lane: object,
    pack_id: object,
    compare_baseline_run_id: object,
    compare_baseline_artifact_id: object,
) -> str | None:
    lane0 = _normalize_optimization_lane(lane)
    pack0 = _try_str_or_none(pack_id)
    baseline_run_id0 = _try_str_or_none(compare_baseline_run_id)
    baseline_artifact_id0 = _try_str_or_none(compare_baseline_artifact_id)
    if not pack0 and not baseline_run_id0 and not baseline_artifact_id0 and lane0 == "baseline":
        return None
    parts = [f"优化类型={_OPTIMIZATION_LANE_LABELS.get(lane0, '基线续训')}"]
    if pack0:
        parts.append(f"优化包={pack0}")
    if baseline_run_id0:
        parts.append(f"对照基线={baseline_run_id0}")
    elif baseline_artifact_id0:
        parts.append(f"对照基线工件={baseline_artifact_id0}")
    else:
        parts.append("对照基线=无 incumbent（首轮冷启动）")
    return "｜".join(parts)


def _load_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _resolve_training_manifest_path(*, training_run_id: str | None, training_manifest_path: str | None) -> Path | None:
    mp = _try_str_or_none(training_manifest_path)
    if mp:
        p = Path(mp)
        if not p.is_absolute():
            p = Path.cwd() / p
        return p
    rid = _try_str_or_none(training_run_id)
    if rid:
        return Path.cwd() / "runtime_data" / "training_runs" / str(rid) / "manifest.json"
    return None


def _resolve_learning_fields_shadow_path(*, manifest: Mapping[str, object], manifest_path: Path) -> Path:
    meta = _dict_or_empty(manifest.get("metadata"))
    hinted = str(meta.get("learned_fields_artifact_path") or "").strip()
    p = Path(hinted) if hinted else (manifest_path.parent / "learning_fields_shadow.json")
    if not p.is_absolute():
        p = Path.cwd() / p
    return p


def _summarize_required_open_day_repair_alignment(
    *,
    observation_preflight: Mapping[str, object],
) -> JsonDict:
    last_path = str((Path.cwd() / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json").as_posix())
    out: JsonDict = {
        "status": "not_needed",
        "last_found": False,
        "last_path": last_path,
        "target_trade_date": None,
        "relevant_dataset_keys": [],
        "relevant_source_names": [],
        "last_end_day": None,
        "last_status": None,
        "last_missing_end_day_keys": [],
        "relevant_attempted_dataset_keys": [],
        "relevant_pending_dataset_keys": [],
    }
    auto = _dict_or_empty(observation_preflight.get("auto_repair_hints"))
    req = _dict_or_empty(auto.get("required_open_day_repair"))
    if not isinstance(req, dict) or not bool(req.get("eligible")):
        return out

    target_trade_date = _try_str_or_none(req.get("target_trade_date"))
    dataset_keys = [str(x).strip() for x in _list_or_empty(req.get("dataset_keys")) if str(x).strip()]
    source_names = [str(x).strip() for x in _list_or_empty(req.get("source_names")) if str(x).strip()]
    out["target_trade_date"] = target_trade_date
    out["relevant_dataset_keys"] = list(dataset_keys)
    out["relevant_source_names"] = list(source_names)

    repair_last = _load_json_dict(Path(last_path))
    if not isinstance(repair_last, dict):
        out["status"] = "repair_evidence_missing"
        return out

    out["last_found"] = True
    out["last_status"] = _try_str_or_none(repair_last.get("status"))
    out["last_end_day"] = _try_str_or_none(repair_last.get("end_day")) or _try_str_or_none(repair_last.get("end_date"))
    missing_end_day_keys = [
        str(x).strip() for x in _list_or_empty(repair_last.get("missing_required_end_day_keys")) if str(x).strip()
    ]
    out["last_missing_end_day_keys"] = list(missing_end_day_keys)

    attempted = repair_last.get("attempted_repairs")
    attempted_dataset_keys: list[str] = []
    if isinstance(attempted, list):
        for item in attempted:
            if not isinstance(item, dict):
                continue
            dataset_key = str(item.get("dataset_key") or "").strip()
            day = str(item.get("day") or "").strip()
            if dataset_key and dataset_key in set(dataset_keys) and (not target_trade_date or day == target_trade_date):
                attempted_dataset_keys.append(dataset_key)
    out["relevant_attempted_dataset_keys"] = sorted(set(attempted_dataset_keys))

    pending = [key for key in dataset_keys if key in set(missing_end_day_keys)]
    out["relevant_pending_dataset_keys"] = list(pending)

    if target_trade_date and out["last_end_day"] and str(out["last_end_day"]) != str(target_trade_date):
        out["status"] = "repair_not_for_target_day"
        return out
    if pending:
        out["status"] = "still_missing_after_repair"
        return out
    out["status"] = "covered"
    return out


def _summarize_training_evidence(
    *,
    symbol: str | None,
    training_run_id: str | None,
    training_manifest_path: str | None,
    cache: dict[str, JsonDict],
) -> JsonDict | None:
    rid = _try_str_or_none(training_run_id)
    mp = _resolve_training_manifest_path(training_run_id=rid, training_manifest_path=training_manifest_path)
    if rid is None and mp is None:
        return None

    key = f"{rid or ''}|{str(mp) if mp is not None else ''}"
    if key in cache:
        return dict(cache[key])

    blocked_reasons: list[str] = []
    out: JsonDict = {
        "facts_only": True,
        "training_run_id": str(rid) if rid else None,
        "training_manifest_path": str(mp.as_posix()) if mp is not None else None,
        "manifest_found": False,
        "manifest_status": None,
        "quality_gate_passed": None,
        "quality_gate_reasons": [],
        "evidence_gate_passed": None,
        "eval_episodes": None,
        "episode_metrics_count": None,
        "stage1_timesteps": None,
        "stage2_timesteps": None,
        "ready_for_learned_fields": False,
        "shadow_artifact_found": False,
        "shadow_symbol_found": False,
        "shadow_action_name": None,
        "shadow_observation_builder_id": None,
        "observation_schema_version": None,
        "feature_set_id": None,
        "bucket_experiment_label": None,
        "seat_target_bucket_count_effective": 0,
        "seat_target_position_buckets_effective": [],
        "bucket_contract_summary_line": None,
        "action_space_family": None,
        "action_space_version": None,
        "action_space_projection_mode": None,
        "action_space_summary_found": False,
        "action_space_summary_line": None,
        "optimization_context_found": False,
        "optimization_lane": None,
        "optimization_pack_id": None,
        "compare_baseline_run_id": None,
        "compare_baseline_artifact_id": None,
        "compare_baseline_source": None,
        "optimization_summary_line": None,
        "registry_write_gate_found": False,
        "registry_write_gate_allowed": None,
        "registry_write_gate_status": None,
        "registry_write_gate_reason": None,
        "registry_write_gate_compare_summary_status": None,
        "registry_write_gate_summary_line": None,
        "observation_preflight_status": None,
        "observation_preflight_reason": None,
        "latest_complete_trade_date": None,
        "latest_date_based_complete_trade_date": None,
        "observation_latest_complete_trade_date_resolution_status": None,
        "observation_required_sources": [],
        "observation_source_latest_dates": {},
        "observation_cyq_missing_symbols_count": 0,
        "observation_cyq_missing_symbols_sample": [],
        "observation_cyq_missing_columns_by_symbol": {},
        "observation_cyq_suspend_exempt_symbol_count": 0,
        "observation_cyq_suspend_exempt_symbols_sample": [],
        "observation_cyq_tradability_context_missing_symbols_sample": [],
        "observation_sector_mapping_status": None,
        "observation_sector_mapping_missing_sector_codes_sample": [],
        "observation_auto_repair_required_open_day_eligible": False,
        "observation_auto_repair_required_open_day_dataset_keys": [],
        "observation_auto_repair_required_open_day_source_names": [],
        "observation_auto_repair_cyq_history_bootstrap_eligible": False,
        "observation_auto_repair_cyq_history_bootstrap_symbols_count": 0,
        "observation_auto_repair_cyq_history_bootstrap_symbols_sample": [],
        "observation_auto_repair_manual_investigation_required": False,
        "observation_auto_repair_manual_investigation_reasons": [],
        "observation_required_open_day_repair_alignment_status": None,
        "observation_required_open_day_repair_last_found": False,
        "observation_required_open_day_repair_last_status": None,
        "observation_required_open_day_repair_last_end_day": None,
        "observation_required_open_day_repair_relevant_dataset_keys": [],
        "observation_required_open_day_repair_relevant_source_names": [],
        "observation_required_open_day_repair_relevant_attempted_dataset_keys": [],
        "observation_required_open_day_repair_relevant_pending_dataset_keys": [],
        "enable_sector_features_effective": None,
        "enable_cyq_features_effective": None,
        "bucket_action_usage_found": False,
        "bucket_configured_count": 0,
        "bucket_distinct_bucket_count": 0,
        "bucket_edge_rate": None,
        "bucket_non_edge_rate": None,
        "bucket_avg_target_bucket_id": None,
        "bucket_avg_target_position_ratio": None,
        "bucket_dominant_bucket": None,
        "bucket_saturation_suspected": False,
        "bucket_action_usage_summary_line": None,
        "buy_execution_observed": False,
        "buy_reallocation_observed": False,
        "buy_request_count_mean": None,
        "buy_trade_count_mean": None,
        "buy_partial_fill_count_mean": None,
        "buy_fill_ratio_total_mean": None,
        "buy_reallocation_fill_count_mean": None,
        "buy_reallocated_value_total_mean": None,
        "buy_execution_summary_line": None,
        "cash_reserve_observed": False,
        "cash_reserve_step_count_mean": None,
        "cash_reserve_pressured_step_count_mean": None,
        "cash_reserve_ratio_mean": None,
        "reserved_cash_target_mean": None,
        "deployable_cash_target_hint_mean": None,
        "cash_reserve_summary_line": None,
        "sell_execution_observed": False,
        "sell_trade_count_mean": None,
        "sell_stop_loss_count_mean": None,
        "sell_take_profit_count_mean": None,
        "sell_rebalance_count_mean": None,
        "sell_realized_pnl_ratio_mean": None,
        "sell_stop_loss_realized_pnl_ratio_mean": None,
        "sell_take_profit_realized_pnl_ratio_mean": None,
        "sell_rebalance_realized_pnl_ratio_mean": None,
        "sell_execution_summary_line": None,
        "blocked_reasons": blocked_reasons,
    }

    if mp is None:
        blocked_reasons.append("missing_training_manifest_reference")
        cache[key] = dict(out)
        return dict(out)

    manifest = _load_json_dict(mp)
    if not isinstance(manifest, dict):
        blocked_reasons.append("training_manifest_not_found")
        cache[key] = dict(out)
        return dict(out)

    out["manifest_found"] = True
    out["manifest_status"] = str(manifest.get("status") or "") or None
    if rid and str(manifest.get("run_id") or "") and str(manifest.get("run_id")) != str(rid):
        blocked_reasons.append("training_run_id_mismatch")

    metrics = _dict_or_empty(manifest.get("metrics"))
    eval_metrics = _dict_or_empty(metrics.get("eval"))
    quality_gate = _dict_or_empty(metrics.get("quality_gate"))
    evidence_gate = _dict_or_empty(metrics.get("evidence_gate"))
    stages = _dict_or_empty(manifest.get("stages"))
    stage1 = _dict_or_empty(stages.get("stage1"))
    stage2 = _dict_or_empty(stages.get("stage2"))
    meta = _dict_or_empty(manifest.get("metadata"))
    observation_preflight = _dict_or_empty(meta.get("observation_preflight"))
    sector_meta = _dict_or_empty(meta.get("sector_features"))
    cyq_meta = _dict_or_empty(meta.get("cyq_features"))
    optimization_context = _dict_or_empty(meta.get("optimization_context"))

    out["quality_gate_passed"] = bool(quality_gate.get("passed")) if quality_gate else False
    quality_reasons = quality_gate.get("reasons") if isinstance(quality_gate, dict) else None
    if isinstance(quality_reasons, list):
        out["quality_gate_reasons"] = [str(x).strip() for x in quality_reasons if str(x).strip()]
    out["evidence_gate_passed"] = bool(evidence_gate.get("passed")) if evidence_gate else False
    out["eval_episodes"] = _int_or_zero(eval_metrics.get("episodes"))
    epm = eval_metrics.get("episode_metrics")
    out["episode_metrics_count"] = int(len(epm)) if isinstance(epm, list) else 0
    out["stage1_timesteps"] = _int_or_zero(stage1.get("timesteps"))
    out["stage2_timesteps"] = _int_or_zero(stage2.get("timesteps"))
    action_diagnostics = _dict_or_empty(eval_metrics.get("action_diagnostics"))
    bucket_usage = _dict_or_empty(action_diagnostics.get("bucket_action_usage"))
    risk_response_diagnostics = _dict_or_empty(eval_metrics.get("risk_response_diagnostics"))
    buy_execution_diagnostics = _dict_or_empty(eval_metrics.get("buy_execution_diagnostics"))
    cash_reserve_diagnostics = _dict_or_empty(eval_metrics.get("cash_reserve_diagnostics"))
    sell_execution_diagnostics = _dict_or_empty(eval_metrics.get("sell_execution_diagnostics"))
    out.update(_summarize_bucket_action_usage(bucket_usage))
    out.update(_summarize_bucket_contract(meta=meta, bucket_usage=bucket_usage))
    out.update(_summarize_action_space_identity(meta=meta, action_diagnostics=action_diagnostics))
    out.update(_summarize_registry_write_gate(meta=meta, metrics=metrics))
    out.update(_summarize_risk_response_diagnostics(risk_response_diagnostics))
    out.update(_summarize_buy_execution_diagnostics(buy_execution_diagnostics))
    out.update(_summarize_cash_reserve_diagnostics(cash_reserve_diagnostics))
    out.update(_summarize_sell_execution_diagnostics(sell_execution_diagnostics))
    out["observation_preflight_status"] = _try_str_or_none(observation_preflight.get("status"))
    out["observation_preflight_reason"] = _try_str_or_none(observation_preflight.get("reason"))
    out["latest_complete_trade_date"] = _try_str_or_none(meta.get("latest_complete_trade_date"))
    out["latest_date_based_complete_trade_date"] = _try_str_or_none(
        observation_preflight.get("latest_date_based_complete_trade_date")
    )
    resolution_status = _try_str_or_none(observation_preflight.get("latest_complete_trade_date_resolution_status"))
    if not resolution_status:
        latest_complete = _try_str_or_none(meta.get("latest_complete_trade_date"))
        latest_date_based = _try_str_or_none(observation_preflight.get("latest_date_based_complete_trade_date"))
        suspend_exempt_count = _int_or_zero(observation_preflight.get("cyq_suspend_exempt_symbol_count"))
        if latest_complete and latest_date_based and latest_complete != latest_date_based:
            resolution_status = "rolled_back_for_cyq_gap"
        elif suspend_exempt_count > 0 and latest_complete and latest_complete == latest_date_based:
            resolution_status = "exact_date_based_with_suspend_exemption"
        elif latest_complete and latest_complete == latest_date_based:
            resolution_status = "exact_date_based"
    out["observation_latest_complete_trade_date_resolution_status"] = resolution_status
    req_sources = observation_preflight.get("required_sources")
    if isinstance(req_sources, list):
        out["observation_required_sources"] = [str(x).strip() for x in req_sources if str(x).strip()]
    src_latest = observation_preflight.get("source_latest_dates")
    if isinstance(src_latest, dict):
        out["observation_source_latest_dates"] = {
            str(k).strip(): (_try_str_or_none(v) or None)
            for k, v in src_latest.items()
            if str(k).strip()
        }
    out["observation_cyq_missing_symbols_count"] = _int_or_zero(
        observation_preflight.get("cyq_missing_symbols_count")
    )
    cyq_missing_sample = observation_preflight.get("cyq_missing_symbols_sample")
    if isinstance(cyq_missing_sample, list):
        out["observation_cyq_missing_symbols_sample"] = [
            str(x).strip() for x in cyq_missing_sample if str(x).strip()
        ]
    cyq_missing_cols = observation_preflight.get("cyq_missing_columns_by_symbol")
    if isinstance(cyq_missing_cols, dict):
        out["observation_cyq_missing_columns_by_symbol"] = {
            str(k).strip(): [str(col).strip() for col in _list_or_empty(v) if str(col).strip()]
            for k, v in cyq_missing_cols.items()
            if str(k).strip()
        }
    out["observation_cyq_suspend_exempt_symbol_count"] = _int_or_zero(
        observation_preflight.get("cyq_suspend_exempt_symbol_count")
    )
    cyq_suspend_exempt_sample = observation_preflight.get("cyq_suspend_exempt_symbols_sample")
    if isinstance(cyq_suspend_exempt_sample, list):
        out["observation_cyq_suspend_exempt_symbols_sample"] = [
            str(x).strip() for x in cyq_suspend_exempt_sample if str(x).strip()
        ]
    tradability_context_missing = observation_preflight.get("cyq_tradability_context_missing_symbols_sample")
    if isinstance(tradability_context_missing, list):
        out["observation_cyq_tradability_context_missing_symbols_sample"] = [
            str(x).strip() for x in tradability_context_missing if str(x).strip()
        ]
    sector_mapping = observation_preflight.get("sector_mapping")
    if isinstance(sector_mapping, dict):
        out["observation_sector_mapping_status"] = _try_str_or_none(sector_mapping.get("status"))
        miss_codes = sector_mapping.get("missing_sector_codes_sample")
        if isinstance(miss_codes, list):
            out["observation_sector_mapping_missing_sector_codes_sample"] = [
                str(x).strip() for x in miss_codes if str(x).strip()
            ]
    auto_repair_hints = observation_preflight.get("auto_repair_hints")
    if isinstance(auto_repair_hints, dict):
        req_open_day = auto_repair_hints.get("required_open_day_repair")
        if isinstance(req_open_day, dict):
            out["observation_auto_repair_required_open_day_eligible"] = bool(req_open_day.get("eligible"))
            dataset_keys = req_open_day.get("dataset_keys")
            if isinstance(dataset_keys, list):
                out["observation_auto_repair_required_open_day_dataset_keys"] = [
                    str(x).strip() for x in dataset_keys if str(x).strip()
                ]
            source_names = req_open_day.get("source_names")
            if isinstance(source_names, list):
                out["observation_auto_repair_required_open_day_source_names"] = [
                    str(x).strip() for x in source_names if str(x).strip()
                ]
        cyq_bootstrap = auto_repair_hints.get("cyq_history_bootstrap")
        if isinstance(cyq_bootstrap, dict):
            out["observation_auto_repair_cyq_history_bootstrap_eligible"] = bool(cyq_bootstrap.get("eligible"))
            out["observation_auto_repair_cyq_history_bootstrap_symbols_count"] = int(
                cyq_bootstrap.get("symbols_count") or 0
            )
            symbols_sample = cyq_bootstrap.get("symbols_sample")
            if isinstance(symbols_sample, list):
                out["observation_auto_repair_cyq_history_bootstrap_symbols_sample"] = [
                    str(x).strip() for x in symbols_sample if str(x).strip()
                ]
        manual_hint = auto_repair_hints.get("manual_investigation")
        if isinstance(manual_hint, dict):
            out["observation_auto_repair_manual_investigation_required"] = bool(manual_hint.get("required"))
            reasons = manual_hint.get("reasons")
            if isinstance(reasons, list):
                out["observation_auto_repair_manual_investigation_reasons"] = [
                    str(x).strip() for x in reasons if str(x).strip()
                ]
    repair_alignment = _summarize_required_open_day_repair_alignment(observation_preflight=observation_preflight)
    out["observation_required_open_day_repair_alignment_status"] = _try_str_or_none(repair_alignment.get("status"))
    out["observation_required_open_day_repair_last_found"] = bool(repair_alignment.get("last_found"))
    out["observation_required_open_day_repair_last_status"] = _try_str_or_none(repair_alignment.get("last_status"))
    out["observation_required_open_day_repair_last_end_day"] = _try_str_or_none(repair_alignment.get("last_end_day"))
    out["observation_required_open_day_repair_relevant_dataset_keys"] = [
        str(x).strip() for x in _list_or_empty(repair_alignment.get("relevant_dataset_keys")) if str(x).strip()
    ]
    out["observation_required_open_day_repair_relevant_source_names"] = [
        str(x).strip() for x in _list_or_empty(repair_alignment.get("relevant_source_names")) if str(x).strip()
    ]
    out["observation_required_open_day_repair_relevant_attempted_dataset_keys"] = [
        str(x).strip()
        for x in _list_or_empty(repair_alignment.get("relevant_attempted_dataset_keys"))
        if str(x).strip()
    ]
    out["observation_required_open_day_repair_relevant_pending_dataset_keys"] = [
        str(x).strip()
        for x in _list_or_empty(repair_alignment.get("relevant_pending_dataset_keys"))
        if str(x).strip()
    ]
    out["observation_schema_version"] = _try_str_or_none(meta.get("observation_schema_version"))
    out["feature_set_id"] = _try_str_or_none(meta.get("feature_set_id"))
    out["optimization_lane"] = _try_str_or_none(
        optimization_context.get("optimization_lane") if isinstance(optimization_context, dict) else meta.get("optimization_lane")
    )
    if out.get("optimization_lane"):
        out["optimization_lane"] = _normalize_optimization_lane(out.get("optimization_lane"))
    out["optimization_pack_id"] = _try_str_or_none(
        optimization_context.get("optimization_pack_id") if isinstance(optimization_context, dict) else meta.get("optimization_pack_id")
    )
    out["compare_baseline_run_id"] = _try_str_or_none(
        optimization_context.get("compare_baseline_run_id")
        if isinstance(optimization_context, dict)
        else meta.get("compare_baseline_run_id")
    )
    out["compare_baseline_artifact_id"] = _try_str_or_none(
        optimization_context.get("compare_baseline_artifact_id")
        if isinstance(optimization_context, dict)
        else meta.get("compare_baseline_artifact_id")
    )
    out["compare_baseline_source"] = _try_str_or_none(
        optimization_context.get("compare_baseline_source")
        if isinstance(optimization_context, dict)
        else meta.get("compare_baseline_source")
    )
    out["optimization_summary_line"] = _try_str_or_none(
        optimization_context.get("optimization_summary_line")
        if isinstance(optimization_context, dict)
        else meta.get("optimization_summary_line")
    )
    if not out.get("optimization_summary_line"):
        out["optimization_summary_line"] = _build_optimization_summary_line(
            lane=out.get("optimization_lane"),
            pack_id=out.get("optimization_pack_id"),
            compare_baseline_run_id=out.get("compare_baseline_run_id"),
            compare_baseline_artifact_id=out.get("compare_baseline_artifact_id"),
        )
    out["optimization_context_found"] = bool(
        out.get("optimization_lane")
        or out.get("optimization_pack_id")
        or out.get("compare_baseline_run_id")
        or out.get("compare_baseline_artifact_id")
        or out.get("optimization_summary_line")
    )
    if sector_meta:
        out["enable_sector_features_effective"] = bool(sector_meta.get("enabled_effective"))
    if cyq_meta:
        out["enable_cyq_features_effective"] = bool(cyq_meta.get("enabled_effective"))

    if str(out.get("manifest_status") or "") != "completed":
        blocked_reasons.append("training_manifest_not_completed")
    if not bool(out.get("quality_gate_passed")):
        blocked_reasons.append("training_quality_gate_failed")
    if not bool(out.get("evidence_gate_passed")):
        blocked_reasons.append("training_evidence_gate_failed")
    if _int_or_zero(out.get("eval_episodes")) < int(MIN_TRAINING_EVAL_EPISODES):
        blocked_reasons.append("training_eval_episodes_insufficient")
    if _int_or_zero(out.get("episode_metrics_count")) < int(MIN_TRAINING_EPISODE_METRICS):
        blocked_reasons.append("training_episode_metrics_missing")
    if _int_or_zero(out.get("stage1_timesteps")) <= 0 or _int_or_zero(out.get("stage2_timesteps")) <= 0:
        blocked_reasons.append("training_stage_timesteps_missing")

    shadow_path = _resolve_learning_fields_shadow_path(manifest=manifest, manifest_path=mp)
    shadow_payload = _load_json_dict(shadow_path)
    if isinstance(shadow_payload, dict):
        out["shadow_artifact_found"] = True
        by_symbol = _dict_or_empty(shadow_payload.get("symbols"))
        sym = _try_str_or_none(symbol)
        row = by_symbol.get(sym) if sym else None
        if isinstance(row, dict):
            out["shadow_symbol_found"] = True
            out["shadow_action_name"] = str(row.get("action_name") or "") or None
            out["shadow_observation_builder_id"] = _try_str_or_none(row.get("observation_builder_id"))
            if not out.get("observation_schema_version"):
                out["observation_schema_version"] = _try_str_or_none(row.get("observation_schema_version"))
            if not out.get("feature_set_id"):
                out["feature_set_id"] = _try_str_or_none(row.get("feature_set_id"))
        else:
            blocked_reasons.append("shadow_symbol_not_found")
    else:
        blocked_reasons.append("shadow_artifact_not_found")

    blocked_reasons = list(dict.fromkeys([str(x) for x in blocked_reasons if str(x)]))
    out["blocked_reasons"] = blocked_reasons
    out["ready_for_learned_fields"] = not bool(blocked_reasons)
    cache[key] = dict(out)
    return dict(out)


def _build_trader_signals_from_stock_selection_snapshot(
    snapshot: Mapping[str, object],
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: object | None,
    history_cache: ObjectCache,
    plan_inputs: Mapping[str, object] | None = None,
    account_config: Mapping[str, object] | None = None,
) -> tuple[SignalRows, JsonDict]:
    """Phase B3-2: derive per-trader signals from local OHLCV (with observable fallback)."""
    import zservices.trading.trading_plan_generation_service as svc

    _extract_candidate_symbols_from_stock_selection_snapshot = svc.extract_candidate_symbols_from_stock_selection_snapshot
    _extract_scores_from_stock_selection_snapshot = svc.extract_scores_from_stock_selection_snapshot
    _select_eval_candidates = svc.select_eval_candidates
    _try_load_local_ohlcv = svc.try_load_local_ohlcv
    _date_minus_days = svc.date_minus_days

    def _load_owned_symbol_positions() -> dict[str, JsonDict]:
        if not isinstance(account_config, Mapping):
            return {}
        seats = _dict_or_empty(account_config.get("seats"))
        seat_row = _dict_or_empty(seats.get(str(trader_type)))
        positions = _dict_or_empty(seat_row.get("positions"))
        out: dict[str, JsonDict] = {}
        for symbol, row in positions.items():
            if not isinstance(row, dict):
                continue
            out[str(symbol)] = {
                "symbol": str(symbol),
                "owner_trader": str(row.get("owner_trader") or trader_type),
                "seat_id": str(trader_type),
                "shares_total": float(_try_float_or_none(row.get("shares_total")) or 0.0),
                "sellable_shares": float(_try_float_or_none(row.get("sellable_shares")) or 0.0),
                "locked_shares_today": float(_try_float_or_none(row.get("locked_shares_today")) or 0.0),
                "avg_cost": float(_try_float_or_none(row.get("avg_cost")) or 0.0),
                "purchase_lots": _list_or_empty(row.get("purchase_lots")),
                "has_position": bool(float(_try_float_or_none(row.get("shares_total")) or 0.0) > 0.0),
            }
        return out

    def _zero_learned_fields_summary() -> JsonDict:
        return {
            "hook_present": False,
            "learning_fields_emitted_symbol_count": 0,
            "local_intended_target_position_before_position_sizing_count": 0,
            "local_urgency_before_rebalance_scheduler_count": 0,
            "training_reference_count": 0,
            "training_evidence_ready_count": 0,
            "shadow_symbol_count": 0,
            "optimization_lane_counts": {},
            "optimization_pack_id_counts": {},
            "compare_baseline_run_id_counts": {},
            "optimization_summary_line_counts": {},
            "registry_write_gate_reason_counts": {},
            "registry_write_gate_summary_line_counts": {},
            "registry_write_gate_blocked_count": 0,
            "registry_write_gate_allowed_count": 0,
            "dominant_registry_write_gate_reason": None,
            "dominant_registry_write_gate_summary_line": None,
            "dominant_optimization_lane": None,
            "dominant_optimization_pack_id": None,
            "dominant_compare_baseline_run_id": None,
            "dominant_optimization_summary_line": None,
            "technical_feature_snapshot_count": 0,
            "sector_feature_snapshot_count": 0,
            "sector_feature_snapshot_missing_count": 0,
            "d1_sector_moneyflow_snapshot_count": 0,
            "d1_sector_moneyflow_snapshot_missing_count": 0,
            "d1_cyq_feature_snapshot_count": 0,
            "d1_cyq_feature_snapshot_missing_count": 0,
            "d1_observation_context_ready_count": 0,
            "d1_preflight_success_count": 0,
            "d1_preflight_blocked_count": 0,
            "d1_preflight_reason_counts": {},
        }

    shadow_rl_serving_summary: JsonDict | None = None

    def _attach_shadow_rl_serving_summary(diag: Mapping[str, object]) -> JsonDict:
        if isinstance(shadow_rl_serving_summary, dict) and shadow_rl_serving_summary:
            out_diag = dict(diag)
            out_diag["rl_serving_shadow"] = dict(shadow_rl_serving_summary)
            return out_diag
        return dict(diag)

    symbols = _extract_candidate_symbols_from_stock_selection_snapshot(snapshot, trader_type=trader_type)
    scores = _extract_scores_from_stock_selection_snapshot(snapshot, trader_type=trader_type)

    try:
        by_trader = _dict_or_empty(snapshot.get("stock_selection_by_trader"))
        payload = by_trader.get(str(trader_type))
        if isinstance(payload, dict):
            sc = payload.get("scores")
            if isinstance(sc, list) and sc and isinstance(sc[0], dict) and not scores:
                return {}, {
                    "reason": "snapshot_scores_schema_legacy_unmigrated",
                    "candidate_count": int(len(symbols)),
                    "migration_tool": "tools/migrate_stock_selection_snapshots_to_v2.py",
                    "learned_fields_summary": _zero_learned_fields_summary(),
                }
    except (AttributeError, TypeError, ValueError):
        pass

    default_plan_payload = _dict_or_empty(_dict_or_empty(plan_inputs).get("default"))
    portfolio_context = _dict_or_empty(default_plan_payload.get("portfolio_context"))
    research_experiment_flags = _dict_or_empty(default_plan_payload.get("research_experiment_flags"))
    owned_symbol_positions = _load_owned_symbol_positions()
    effective_scores, effective_score_diag = _build_effective_selection_scores(
        symbols=list(symbols),
        scores_by_symbol=dict(scores or {}),
    )

    scored_symbols: list[str] = []
    for sym in symbols:
        try:
            if float(effective_scores.get(sym, 0.0) or 0.0) > 0.0:
                scored_symbols.append(str(sym))
        except (TypeError, ValueError, OverflowError):
            continue
    held_eval_syms = [str(sym) for sym, row in owned_symbol_positions.items() if isinstance(row, dict) and bool(row.get("has_position"))]
    if not scored_symbols and not held_eval_syms:
        return {}, {
            "reason": "no_effective_candidate_scores",
            "candidate_count": int(len(symbols)),
            "selection_score_normalization": dict(effective_score_diag),
            "learned_fields_summary": _zero_learned_fields_summary(),
        }

    # Research-only selector controls may need to test the snapshot order itself.
    # The formal path keeps the historical effective-score ordering unless this
    # explicit flag is present in an isolated research plan input.
    research_target_source = str(
        research_experiment_flags.get("evaluation_target_source")
        if isinstance(research_experiment_flags, Mapping)
        else ""
    ).strip().lower()
    preserve_snapshot_order = bool(
        isinstance(research_experiment_flags, Mapping)
        and research_experiment_flags.get("preserve_selector_candidate_order_v1") is True
        and research_target_source
        in {"policy_raw_seat_local", "policy_raw_seat_local_after_budget"}
    )
    if preserve_snapshot_order:
        eval_syms = list(dict.fromkeys(scored_symbols))[: int(max(0, cfg.max_candidate_eval_per_trader))]
        effective_score_diag["candidate_order_mode"] = "snapshot_order_research_only_v1"
    else:
        eval_syms = _select_eval_candidates(scored_symbols, effective_scores, cap=int(cfg.max_candidate_eval_per_trader))
        effective_score_diag["candidate_order_mode"] = "effective_score_desc_v1"
    eval_syms = list(dict.fromkeys(list(eval_syms) + list(held_eval_syms)))
    if not eval_syms:
        return {}, {"reason": "no_eval_candidates", "candidate_count": int(len(symbols)), "learned_fields_summary": _zero_learned_fields_summary()}

    start_date = _date_minus_days(as_of_date, days=int(cfg.candidate_ohlcv_lookback_days))
    if data_manager is None:
        return {}, {
            "reason": "rl_serving_error",
            "fallback_blocked": True,
            "decision_source": "rl_error",
            "error": "data_manager_missing",
            "rl_serving_summary": {"status": "error", "error": "data_manager_missing"},
            "learned_fields_summary": _zero_learned_fields_summary(),
        }

    rl_symbol_to_df: ObjectCache = {}
    for sym in eval_syms:
        df = history_cache.get(sym)
        if df is None:
            df = _try_load_local_ohlcv(
                data_manager=data_manager,
                symbol=str(sym),
                start_date=start_date,
                end_date=str(as_of_date),
            )
            history_cache[sym] = df
        if df is None or getattr(df, "empty", True):
            continue
        rl_symbol_to_df[str(sym)] = df

    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving import (
        try_build_trader_signals_from_rl_serving,
    )

    rl_signals, rl_diag = try_build_trader_signals_from_rl_serving(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        cfg=cfg,
        ranked_symbols=list(eval_syms),
        selection_scores_raw=dict(scores or {}),
        effective_scores=dict(effective_scores or {}),
        symbol_to_df=dict(rl_symbol_to_df),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, dict) else None),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        data_manager=data_manager,
        research_experiment_flags=(
            dict(research_experiment_flags) if isinstance(research_experiment_flags, dict) else None
        ),
    )
    if isinstance(rl_diag, dict):
        rl_diag["selection_score_normalization"] = dict(effective_score_diag)
        rl_diag["candidate_order_mode"] = str(effective_score_diag.get("candidate_order_mode") or "")
        rl_diag["candidate_order_research_only"] = bool(preserve_snapshot_order)
    return rl_signals, rl_diag
