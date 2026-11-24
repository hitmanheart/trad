# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py
# 文件: trading_plan_generation_service_team_signals.py
# 职责: Team plan（Phase B3-2）信号融合：trader signals -> arbitration weights -> fused signals。
#
# 设计要点:
# - 运行期从 canonical 模块取依赖（svc.*），保持 tests monkeypatch 的稳定性。
# - 主文件保留 thin wrapper，不改变对外 import surface。

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

_RECOVERABLE_TEAM_SIGNAL_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
SignalsBySymbol = dict[str, JsonDict]
SignalsByTrader = dict[str, SignalsBySymbol]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


def _optional_dict(value: object) -> JsonDict | None:
    return _dict_or_empty(value) if isinstance(value, Mapping) else None


def _string_or_empty(value: object) -> str:
    return str(value or "")


def _int_or_zero(value: object) -> int:
    if value is None:
        return 0
    if not isinstance(value, (str, int, float)):
        value = str(value)
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _safe_float(value: object, default: float = 0.0) -> float:
    if value is None:
        return float(default)
    if isinstance(value, (str, int, float)):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return float(default)
    try:
        return float(str(value))
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _json_rows(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_dict_or_empty(row) for row in value if isinstance(row, Mapping)]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return [str(item) for item in value if str(item)]


def _meta_matches_trader(row: Mapping[str, object], trader: str) -> bool:
    trader_s = str(trader)
    return (
        str(row.get("owner_trader") or "") == trader_s
        or trader_s in _string_list(row.get("source_traders"))
    )


def _verify_module() -> ModuleType:
    return import_module(
        "zservices.trading.trading_plan_generation_service_modules."
        "trading_plan_generation_service_team_signals_verify"
    )


def _load_team_learned_fields_verify_summary(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().load_team_learned_fields_verify_summary
    return _dict_or_empty(helper(*args, **kwargs))


def _attach_phase25_observation_context(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().attach_phase25_observation_context
    return _dict_or_empty(helper(*args, **kwargs))


def _extract_phase25_observation_note(*args: object, **kwargs: object) -> str:
    helper = _verify_module().extract_phase25_observation_note
    return _string_or_empty(helper(*args, **kwargs))


def _append_business_note(*args: object, **kwargs: object) -> str:
    helper = _verify_module().append_business_note
    return _string_or_empty(helper(*args, **kwargs))


def _build_phase25_verify_business_readout(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().build_phase25_verify_business_readout
    return _dict_or_empty(helper(*args, **kwargs))


def _load_team_promotion_verify_summary(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().load_team_promotion_verify_summary
    return _dict_or_empty(helper(*args, **kwargs))


def _build_promotion_verify_readout(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().build_promotion_verify_readout
    return _dict_or_empty(helper(*args, **kwargs))


def _load_team_training_sufficiency_summary(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().load_team_training_sufficiency_summary
    return _dict_or_empty(helper(*args, **kwargs))


def _build_training_sufficiency_readout(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().build_training_sufficiency_readout
    return _dict_or_empty(helper(*args, **kwargs))


def _build_verify_business_readout_from_counts(*args: object, **kwargs: object) -> JsonDict:
    helper = _verify_module().build_verify_business_readout_from_counts
    return _dict_or_empty(helper(*args, **kwargs))


def _read_json_dict(*args: object, **kwargs: object) -> JsonDict | None:
    helper = _verify_module().read_json_dict
    return _optional_dict(helper(*args, **kwargs))


def _quantile_nearest_rank(sorted_vals: list[float], q: float) -> float | None:
    """Deterministic quantile helper (facts-only, monitoring-only).

    说明：
    - 避免引入 numpy 依赖；
    - 避免插值带来的浮动（监控口径优先稳定/可复现）。
    """
    if not sorted_vals:
        return None
    qq = float(min(1.0, max(0.0, q)))
    idx = int(qq * float(len(sorted_vals) - 1))
    try:
        return float(sorted_vals[idx])
    except (IndexError, TypeError, ValueError):
        return None


def _raw_strength_stats_from_signals(signals: Mapping[str, Mapping[str, object]]) -> JsonDict:
    """监控口径：统计单 trader 输出 signals 的 raw_strength 分布（facts-only）。"""
    vals: list[float] = []
    for row in (signals or {}).values():
        if not isinstance(row, dict):
            continue
        try:
            v = float(row.get("raw_strength") or 0.0)
        except (TypeError, ValueError):
            v = 0.0
        if v > 0.0:
            vals.append(float(v))

    if not vals:
        return {"count": 0, "facts_only": True}

    vals_sorted = sorted(vals)
    n = float(len(vals_sorted))
    mean = float(sum(vals_sorted)) / n if n > 0 else 0.0
    return {
        "count": int(len(vals_sorted)),
        "min": float(vals_sorted[0]),
        "max": float(vals_sorted[-1]),
        "mean": float(mean),
        "p50": _quantile_nearest_rank(vals_sorted, 0.50),
        "p90": _quantile_nearest_rank(vals_sorted, 0.90),
        "p95": _quantile_nearest_rank(vals_sorted, 0.95),
        "p99": _quantile_nearest_rank(vals_sorted, 0.99),
        "facts_only": True,
    }


def _is_rank_based_effective_score_signal(row: Mapping[str, object]) -> bool:
    return str(row.get("effective_selection_score_source") or "").strip() == "rank_based_effective_score_v1"


def _resolve_team_behavior_strength(row: Mapping[str, object]) -> float:
    if _is_rank_based_effective_score_signal(row) and row.get("team_behavior_strength") is not None:
        source_value = row.get("team_behavior_strength")
    else:
        source_value = row.get("raw_strength", 0.0)
    return float(max(0.0, _safe_float(source_value)))


def _resolve_team_policy_entry_score(row: Mapping[str, object]) -> float:
    if _is_rank_based_effective_score_signal(row) and row.get("team_behavior_confidence") is not None:
        source_value = row.get("team_behavior_confidence")
    else:
        source_value = row.get("confidence", 0.0)
    return float(min(1.0, max(0.0, _safe_float(source_value))))


def _aggregate_team_learned_fields_summary(per_trader_diag: Mapping[str, object]) -> JsonDict:
    """聚合 team/default 视角的 learning-fields 摘要（facts-only）。"""
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot import (
        _increment_counter,
        _select_dominant_counter_key,
    )

    by_trader: JsonDict = {}
    traders_total = 0
    traders_with_hook = 0
    traders_with_learning_fields_emitted = 0
    traders_with_ready_training_evidence = 0
    traders_with_shadow_symbol = 0
    local_intended_target_position_before_position_sizing_count_total = 0
    local_urgency_before_rebalance_scheduler_count_total = 0
    training_reference_count_total = 0
    training_evidence_ready_count_total = 0
    shadow_symbol_count_total = 0
    technical_feature_snapshot_count_total = 0
    sector_feature_snapshot_count_total = 0
    sector_feature_snapshot_missing_count_total = 0
    d1_sector_moneyflow_snapshot_count_total = 0
    d1_sector_moneyflow_snapshot_missing_count_total = 0
    d1_cyq_feature_snapshot_count_total = 0
    d1_cyq_feature_snapshot_missing_count_total = 0
    d1_observation_context_ready_count_total = 0
    d1_preflight_success_count_total = 0
    d1_preflight_blocked_count_total = 0
    d1_preflight_reason_counts_total: dict[str, int] = {}
    observation_schema_version_counts_total: dict[str, int] = {}
    feature_set_id_counts_total: dict[str, int] = {}
    shadow_observation_builder_id_counts_total: dict[str, int] = {}
    seat_target_bucket_count_counts_total: dict[str, int] = {}
    bucket_experiment_label_counts_total: dict[str, int] = {}
    action_space_family_counts_total: dict[str, int] = {}
    action_space_version_counts_total: dict[str, int] = {}
    action_space_projection_mode_counts_total: dict[str, int] = {}
    action_space_summary_line_counts_total: dict[str, int] = {}
    optimization_lane_counts_total: dict[str, int] = {}
    optimization_pack_id_counts_total: dict[str, int] = {}
    compare_baseline_run_id_counts_total: dict[str, int] = {}
    optimization_summary_line_counts_total: dict[str, int] = {}
    traders_with_observation_contract = 0

    for trader_type, diag in (per_trader_diag or {}).items():
        if str(trader_type) == "data_manager":
            continue
        tt = str(trader_type)
        item = diag if isinstance(diag, dict) else {}
        lfs = _dict_or_empty(item.get("learned_fields_summary"))
        hook_present = bool(lfs.get("hook_present"))
        emitted = _int_or_zero(lfs.get("learning_fields_emitted_symbol_count"))
        learned_tp = _int_or_zero(lfs.get("local_intended_target_position_before_position_sizing_count"))
        urgency = _int_or_zero(lfs.get("local_urgency_before_rebalance_scheduler_count"))
        training_ref = _int_or_zero(lfs.get("training_reference_count"))
        ready = _int_or_zero(lfs.get("training_evidence_ready_count"))
        shadow = _int_or_zero(lfs.get("shadow_symbol_count"))
        technical_feature_snapshot = _int_or_zero(lfs.get("technical_feature_snapshot_count"))
        sector_feature_snapshot = _int_or_zero(lfs.get("sector_feature_snapshot_count"))
        sector_feature_snapshot_missing = _int_or_zero(lfs.get("sector_feature_snapshot_missing_count"))
        d1_sector_moneyflow_snapshot = _int_or_zero(lfs.get("d1_sector_moneyflow_snapshot_count"))
        d1_sector_moneyflow_snapshot_missing = _int_or_zero(lfs.get("d1_sector_moneyflow_snapshot_missing_count"))
        d1_cyq_feature_snapshot = _int_or_zero(lfs.get("d1_cyq_feature_snapshot_count"))
        d1_cyq_feature_snapshot_missing = _int_or_zero(lfs.get("d1_cyq_feature_snapshot_missing_count"))
        d1_observation_context_ready = _int_or_zero(lfs.get("d1_observation_context_ready_count"))
        d1_preflight_success = _int_or_zero(lfs.get("d1_preflight_success_count"))
        d1_preflight_blocked = _int_or_zero(lfs.get("d1_preflight_blocked_count"))
        d1_preflight_reason_counts = _dict_or_empty(lfs.get("d1_preflight_reason_counts"))
        observation_schema_version_counts = _dict_or_empty(lfs.get("observation_schema_version_counts"))
        feature_set_id_counts = _dict_or_empty(lfs.get("feature_set_id_counts"))
        shadow_observation_builder_id_counts = _dict_or_empty(lfs.get("shadow_observation_builder_id_counts"))
        seat_target_bucket_count_counts = _dict_or_empty(lfs.get("seat_target_bucket_count_counts"))
        bucket_experiment_label_counts = _dict_or_empty(lfs.get("bucket_experiment_label_counts"))
        action_space_family_counts = _dict_or_empty(lfs.get("action_space_family_counts"))
        action_space_version_counts = _dict_or_empty(lfs.get("action_space_version_counts"))
        action_space_projection_mode_counts = _dict_or_empty(lfs.get("action_space_projection_mode_counts"))
        action_space_summary_line_counts = _dict_or_empty(lfs.get("action_space_summary_line_counts"))
        optimization_lane_counts = _dict_or_empty(lfs.get("optimization_lane_counts"))
        optimization_pack_id_counts = _dict_or_empty(lfs.get("optimization_pack_id_counts"))
        compare_baseline_run_id_counts = _dict_or_empty(lfs.get("compare_baseline_run_id_counts"))
        optimization_summary_line_counts = _dict_or_empty(lfs.get("optimization_summary_line_counts"))
        dominant_observation_schema_version = str(lfs.get("dominant_observation_schema_version") or "").strip() or None
        dominant_feature_set_id = str(lfs.get("dominant_feature_set_id") or "").strip() or None
        dominant_shadow_observation_builder_id = str(lfs.get("dominant_shadow_observation_builder_id") or "").strip() or None
        dominant_seat_target_bucket_count = str(lfs.get("dominant_seat_target_bucket_count") or "").strip() or None
        dominant_bucket_experiment_label = str(lfs.get("dominant_bucket_experiment_label") or "").strip() or None
        dominant_action_space_family = str(lfs.get("dominant_action_space_family") or "").strip() or None
        dominant_action_space_version = str(lfs.get("dominant_action_space_version") or "").strip() or None
        dominant_action_space_projection_mode = str(lfs.get("dominant_action_space_projection_mode") or "").strip() or None
        dominant_action_space_summary_line = str(lfs.get("dominant_action_space_summary_line") or "").strip() or None
        dominant_optimization_lane = str(lfs.get("dominant_optimization_lane") or "").strip() or None
        dominant_optimization_pack_id = str(lfs.get("dominant_optimization_pack_id") or "").strip() or None
        dominant_compare_baseline_run_id = str(lfs.get("dominant_compare_baseline_run_id") or "").strip() or None
        dominant_optimization_summary_line = str(lfs.get("dominant_optimization_summary_line") or "").strip() or None
        by_trader[tt] = {
            "hook_present": bool(hook_present),
            "learning_fields_emitted_symbol_count": int(emitted),
            "local_intended_target_position_before_position_sizing_count": int(learned_tp),
            "local_urgency_before_rebalance_scheduler_count": int(urgency),
            "training_reference_count": int(training_ref),
            "training_evidence_ready_count": int(ready),
            "shadow_symbol_count": int(shadow),
            "technical_feature_snapshot_count": int(technical_feature_snapshot),
            "sector_feature_snapshot_count": int(sector_feature_snapshot),
            "sector_feature_snapshot_missing_count": int(sector_feature_snapshot_missing),
            "d1_sector_moneyflow_snapshot_count": int(d1_sector_moneyflow_snapshot),
            "d1_sector_moneyflow_snapshot_missing_count": int(d1_sector_moneyflow_snapshot_missing),
            "d1_cyq_feature_snapshot_count": int(d1_cyq_feature_snapshot),
            "d1_cyq_feature_snapshot_missing_count": int(d1_cyq_feature_snapshot_missing),
            "d1_observation_context_ready_count": int(d1_observation_context_ready),
            "d1_preflight_success_count": int(d1_preflight_success),
            "d1_preflight_blocked_count": int(d1_preflight_blocked),
            "d1_preflight_reason_counts": dict(d1_preflight_reason_counts),
            "observation_schema_version_counts": dict(observation_schema_version_counts),
            "feature_set_id_counts": dict(feature_set_id_counts),
            "shadow_observation_builder_id_counts": dict(shadow_observation_builder_id_counts),
            "seat_target_bucket_count_counts": dict(seat_target_bucket_count_counts),
            "bucket_experiment_label_counts": dict(bucket_experiment_label_counts),
            "action_space_family_counts": dict(action_space_family_counts),
            "action_space_version_counts": dict(action_space_version_counts),
            "action_space_projection_mode_counts": dict(action_space_projection_mode_counts),
            "action_space_summary_line_counts": dict(action_space_summary_line_counts),
            "optimization_lane_counts": dict(optimization_lane_counts),
            "optimization_pack_id_counts": dict(optimization_pack_id_counts),
            "compare_baseline_run_id_counts": dict(compare_baseline_run_id_counts),
            "optimization_summary_line_counts": dict(optimization_summary_line_counts),
            "dominant_observation_schema_version": dominant_observation_schema_version,
            "dominant_feature_set_id": dominant_feature_set_id,
            "dominant_shadow_observation_builder_id": dominant_shadow_observation_builder_id,
            "dominant_seat_target_bucket_count": dominant_seat_target_bucket_count,
            "dominant_bucket_experiment_label": dominant_bucket_experiment_label,
            "dominant_action_space_family": dominant_action_space_family,
            "dominant_action_space_version": dominant_action_space_version,
            "dominant_action_space_projection_mode": dominant_action_space_projection_mode,
            "dominant_action_space_summary_line": dominant_action_space_summary_line,
            "dominant_optimization_lane": dominant_optimization_lane,
            "dominant_optimization_pack_id": dominant_optimization_pack_id,
            "dominant_compare_baseline_run_id": dominant_compare_baseline_run_id,
            "dominant_optimization_summary_line": dominant_optimization_summary_line,
            "reason": str(item.get("reason") or "") or None,
        }
        traders_total += 1
        local_intended_target_position_before_position_sizing_count_total += int(learned_tp)
        local_urgency_before_rebalance_scheduler_count_total += int(urgency)
        training_reference_count_total += int(training_ref)
        training_evidence_ready_count_total += int(ready)
        shadow_symbol_count_total += int(shadow)
        technical_feature_snapshot_count_total += int(technical_feature_snapshot)
        sector_feature_snapshot_count_total += int(sector_feature_snapshot)
        sector_feature_snapshot_missing_count_total += int(sector_feature_snapshot_missing)
        d1_sector_moneyflow_snapshot_count_total += int(d1_sector_moneyflow_snapshot)
        d1_sector_moneyflow_snapshot_missing_count_total += int(d1_sector_moneyflow_snapshot_missing)
        d1_cyq_feature_snapshot_count_total += int(d1_cyq_feature_snapshot)
        d1_cyq_feature_snapshot_missing_count_total += int(d1_cyq_feature_snapshot_missing)
        d1_observation_context_ready_count_total += int(d1_observation_context_ready)
        d1_preflight_success_count_total += int(d1_preflight_success)
        d1_preflight_blocked_count_total += int(d1_preflight_blocked)
        for key, value in d1_preflight_reason_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(d1_preflight_reason_counts_total, key)
        for key, value in observation_schema_version_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(observation_schema_version_counts_total, key)
        for key, value in feature_set_id_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(feature_set_id_counts_total, key)
        for key, value in shadow_observation_builder_id_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(shadow_observation_builder_id_counts_total, key)
        for key, value in seat_target_bucket_count_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(seat_target_bucket_count_counts_total, key)
        for key, value in bucket_experiment_label_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(bucket_experiment_label_counts_total, key)
        for key, value in action_space_family_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(action_space_family_counts_total, key)
        for key, value in action_space_version_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(action_space_version_counts_total, key)
        for key, value in action_space_projection_mode_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(action_space_projection_mode_counts_total, key)
        for key, value in action_space_summary_line_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(action_space_summary_line_counts_total, key)
        for key, value in optimization_lane_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(optimization_lane_counts_total, key)
        for key, value in optimization_pack_id_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(optimization_pack_id_counts_total, key)
        for key, value in compare_baseline_run_id_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(compare_baseline_run_id_counts_total, key)
        for key, value in optimization_summary_line_counts.items():
            for _ in range(_int_or_zero(value)):
                _increment_counter(optimization_summary_line_counts_total, key)
        if dominant_observation_schema_version or dominant_feature_set_id:
            traders_with_observation_contract += 1
        if hook_present:
            traders_with_hook += 1
        if emitted > 0:
            traders_with_learning_fields_emitted += 1
        if ready > 0:
            traders_with_ready_training_evidence += 1
        if shadow > 0:
            traders_with_shadow_symbol += 1

    return {
        "facts_only": True,
        "traders_total": int(traders_total),
        "traders_with_hook": int(traders_with_hook),
        "traders_with_learning_fields_emitted": int(traders_with_learning_fields_emitted),
        "traders_with_ready_training_evidence": int(traders_with_ready_training_evidence),
        "traders_with_shadow_symbol": int(traders_with_shadow_symbol),
        "local_intended_target_position_before_position_sizing_count_total": int(local_intended_target_position_before_position_sizing_count_total),
        "local_urgency_before_rebalance_scheduler_count_total": int(local_urgency_before_rebalance_scheduler_count_total),
        "training_reference_count_total": int(training_reference_count_total),
        "training_evidence_ready_count_total": int(training_evidence_ready_count_total),
        "shadow_symbol_count_total": int(shadow_symbol_count_total),
        "technical_feature_snapshot_count_total": int(technical_feature_snapshot_count_total),
        "sector_feature_snapshot_count_total": int(sector_feature_snapshot_count_total),
        "sector_feature_snapshot_missing_count_total": int(sector_feature_snapshot_missing_count_total),
        "d1_sector_moneyflow_snapshot_count_total": int(d1_sector_moneyflow_snapshot_count_total),
        "d1_sector_moneyflow_snapshot_missing_count_total": int(d1_sector_moneyflow_snapshot_missing_count_total),
        "d1_cyq_feature_snapshot_count_total": int(d1_cyq_feature_snapshot_count_total),
        "d1_cyq_feature_snapshot_missing_count_total": int(d1_cyq_feature_snapshot_missing_count_total),
        "d1_observation_context_ready_count_total": int(d1_observation_context_ready_count_total),
        "d1_preflight_success_count_total": int(d1_preflight_success_count_total),
        "d1_preflight_blocked_count_total": int(d1_preflight_blocked_count_total),
        "d1_preflight_reason_counts_total": dict(d1_preflight_reason_counts_total),
        "traders_with_observation_contract": int(traders_with_observation_contract),
        "observation_schema_version_counts_total": dict(observation_schema_version_counts_total),
        "feature_set_id_counts_total": dict(feature_set_id_counts_total),
        "shadow_observation_builder_id_counts_total": dict(shadow_observation_builder_id_counts_total),
        "seat_target_bucket_count_counts_total": dict(seat_target_bucket_count_counts_total),
        "bucket_experiment_label_counts_total": dict(bucket_experiment_label_counts_total),
        "action_space_family_counts_total": dict(action_space_family_counts_total),
        "action_space_version_counts_total": dict(action_space_version_counts_total),
        "action_space_projection_mode_counts_total": dict(action_space_projection_mode_counts_total),
        "action_space_summary_line_counts_total": dict(action_space_summary_line_counts_total),
        "optimization_lane_counts_total": dict(optimization_lane_counts_total),
        "optimization_pack_id_counts_total": dict(optimization_pack_id_counts_total),
        "compare_baseline_run_id_counts_total": dict(compare_baseline_run_id_counts_total),
        "optimization_summary_line_counts_total": dict(optimization_summary_line_counts_total),
        "dominant_observation_schema_version": _select_dominant_counter_key(observation_schema_version_counts_total),
        "dominant_feature_set_id": _select_dominant_counter_key(feature_set_id_counts_total),
        "dominant_shadow_observation_builder_id": _select_dominant_counter_key(shadow_observation_builder_id_counts_total),
        "dominant_seat_target_bucket_count": _select_dominant_counter_key(seat_target_bucket_count_counts_total),
        "dominant_bucket_experiment_label": _select_dominant_counter_key(bucket_experiment_label_counts_total),
        "dominant_action_space_family": _select_dominant_counter_key(action_space_family_counts_total),
        "dominant_action_space_version": _select_dominant_counter_key(action_space_version_counts_total),
        "dominant_action_space_projection_mode": _select_dominant_counter_key(action_space_projection_mode_counts_total),
        "dominant_action_space_summary_line": _select_dominant_counter_key(action_space_summary_line_counts_total),
        "dominant_optimization_lane": _select_dominant_counter_key(optimization_lane_counts_total),
        "dominant_optimization_pack_id": _select_dominant_counter_key(optimization_pack_id_counts_total),
        "dominant_compare_baseline_run_id": _select_dominant_counter_key(compare_baseline_run_id_counts_total),
        "dominant_optimization_summary_line": _select_dominant_counter_key(optimization_summary_line_counts_total),
        "by_trader": by_trader,
    }


def _build_offline_eval_verify_readout(*, report_found: bool, status: str, traders_total: int, beat_eq_count: int) -> JsonDict:
    if not report_found:
        return {
            "facts_only": True,
            "headline": "尚无 offline_eval 验收报告",
            "claim_boundary": "当前不能根据团队计划回放宣称赚钱性已通过验收",
            "next_focus": "先补最新 offline_eval 报告，再看收益是否不回退",
        }
    if status == "data_blocked_empty_universe":
        return {
            "facts_only": True,
            "headline": "offline_eval 当前被本地数据覆盖阻塞",
            "claim_boundary": "当前不能把这期回放结果当成策略赚钱或不赚钱的有效结论",
            "next_focus": "先补齐本地行情覆盖，再重跑 scheduled offline_eval",
        }
    if status != "ok":
        return {
            "facts_only": True,
            "headline": "offline_eval 当前没有形成有效赚钱结论",
            "claim_boundary": "当前最多只能作为研发观察，不能宣称收益验证通过",
            "next_focus": "先补齐可成功回放的 trader/horizon，再比较是否跑赢 equal_weight",
        }
    if beat_eq_count <= 0:
        return {
            "facts_only": True,
            "headline": "offline_eval 已有窗口，但当前收益仍未证明不回退",
            "claim_boundary": "当前不能宣称 RL 在业务上已证明更赚钱",
            "next_focus": "继续看 preferred horizon 下谁跑赢 equal_weight、谁仍回退",
        }
    if beat_eq_count < traders_total:
        return {
            "facts_only": True,
            "headline": "offline_eval 仅部分 trader 显示收益不回退",
            "claim_boundary": "当前最多只能按 trader 分开讨论业务有效性，不能外推到全队",
            "next_focus": "优先补当前仍跑输 equal_weight 的 trader",
        }
    return {
        "facts_only": True,
        "headline": "offline_eval 当前窗口内各 trader 均未回退",
        "claim_boundary": "这仍只是当前窗口证据，不等于长期稳定赚钱已被证明",
        "next_focus": "继续看多窗口稳定性、扣费后净收益与换手解释",
    }



def _trader_held_add_label(trader_type: str) -> str:
    return {
        "stable": "稳健席位",
        "trend": "趋势席位",
        "opportunistic": "机会席位",
        "explorer": "探索席位",
    }.get(str(trader_type or "").strip().lower(), str(trader_type or "未知 trader").strip() or "未知 trader")



def _load_trader_c2_gate_snapshot(
    *,
    trader_type: str,
    preferred_horizon: int,
    candidate_max_drawdown: float | None,
    candidate_turnover: float | None,
    promotion_evidence_path: Path | None = None,
) -> JsonDict:
    trader_key = str(trader_type or "").strip().lower()
    report_path = Path(promotion_evidence_path) if promotion_evidence_path is not None else (Path("runtime_data") / "promotion_evidence_last.json")
    payload = _read_json_dict(report_path)
    required_windows = 3
    required_trading_days = 60
    out: JsonDict = {
        "facts_only": True,
        "scope": f"{trader_key}_held_add_c2",
        "report_found": False,
        "report_path": str(report_path.as_posix()) if report_path is not None else "",
        "required_windows": int(required_windows),
        "required_trading_days": int(required_trading_days),
        "observed_project_real_weekly_windows": 0,
        "observed_project_unique_windows": 0,
        "project_preferred_horizon": _int_or_zero(preferred_horizon),
        "sample_gate_status": "evidence_missing",
        "sample_gate_scope": "project_level_only",
        "risk_gate_status": "baseline_compare_missing",
        "max_drawdown_worsen_limit": 0.10,
        "turnover_worsen_limit": 0.20,
        "current_window_max_drawdown": float(candidate_max_drawdown) if candidate_max_drawdown is not None else None,
        "current_window_turnover": float(candidate_turnover) if candidate_turnover is not None else None,
        "governance_decision": None,
        "governance_reason": None,
        "profitability_gate_status": None,
        "execution_sanity_status": None,
    }
    if not isinstance(payload, dict):
        return out

    inputs = _dict_or_empty(payload.get("inputs"))
    weekly = _dict_or_empty(inputs.get("weekly_evidence_sources"))
    profitability_gate = _dict_or_empty(inputs.get("profitability_gate"))
    rec = _dict_or_empty(payload.get("recommendation"))
    gate_key = f"{trader_key}_held_add_gate"
    trader_gate = _dict_or_empty(payload.get(gate_key))
    if trader_gate:
        out.update({k: v for k, v in trader_gate.items() if k not in {"facts_only", "scope"}})

    real_weekly = _int_or_zero(weekly.get("real_weekly_unique_window_ends"))
    total_windows = _int_or_zero(weekly.get("unique_window_ends_total"))
    project_horizon = _int_or_zero(inputs.get("preferred_horizon") or preferred_horizon)
    sample_gate_status = "project_level_ready"
    if real_weekly < required_windows:
        sample_gate_status = "insufficient_project_windows"
    elif project_horizon < required_trading_days:
        sample_gate_status = "insufficient_project_horizon"

    out.update(
        {
            "report_found": True,
            "promotion_generated_at": payload.get("generated_at"),
            "offline_eval_window_end": inputs.get("offline_eval_window_end"),
            "observed_project_real_weekly_windows": int(real_weekly),
            "observed_project_unique_windows": int(total_windows),
            "project_preferred_horizon": int(project_horizon),
            "sample_gate_status": str(sample_gate_status),
            "governance_decision": rec.get("decision"),
            "governance_reason": rec.get("reason"),
            "profitability_gate_status": rec.get("profitability_gate_status") or profitability_gate.get("status"),
            "execution_sanity_status": rec.get("execution_sanity_status"),
            "risk_gate_status": str(trader_gate.get("risk_gate_status") or out.get("risk_gate_status") or "baseline_compare_missing"),
        }
    )
    return out


def _resolve_promotion_evidence_path_from_offline_eval(*, offline_eval_report_path: Path) -> Path:
    report_path = Path(offline_eval_report_path)
    parent = report_path.parent
    candidates: list[Path] = [
        parent / "promotion_evidence_last.json",
        parent / "runtime_data" / "promotion_evidence_last.json",
    ]
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate.resolve()) if candidate.is_absolute() else str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.exists():
            return candidate
    return candidates[0]



def _resolve_trader_c2_gate_readout(
    *, trader_type: str, c2_gate_snapshot: Mapping[str, object] | None, trader_decision: str
) -> tuple[str, str, str, str, str]:
    trader_key = str(trader_type or "").strip().lower()
    trader_label = _trader_held_add_label(trader_key)
    snapshot = c2_gate_snapshot if isinstance(c2_gate_snapshot, dict) else {}
    gate_decision = str(snapshot.get("gate_decision") or "").strip().lower()
    gate_headline = str(snapshot.get("gate_headline") or "").strip()
    gate_claim_boundary = str(snapshot.get("gate_claim_boundary") or "").strip()
    gate_next_focus = str(snapshot.get("gate_next_focus") or "").strip()
    gate_reason = str(snapshot.get("gate_reason") or "").strip().lower()
    if gate_decision in {"pass", "defer", "fail"} and gate_headline:
        return (
            gate_decision,
            gate_headline,
            gate_claim_boundary,
            gate_next_focus,
            gate_reason or "gate_from_promotion_evidence",
        )

    if str(trader_decision or "").strip().lower() == "fail":
        return (
            "fail",
            f"{trader_label} 当前不建议补 held_add",
            "正式 C2 gate 缺失，当前仅按离线回放失败做保守处理",
            f"先补齐 {trader_key} 的 promotion_evidence，再判断是否值得进入 held_add 实验",
            "missing_formal_gate_after_fail",
        )

    return (
        "defer",
        f"{trader_label} 当前可继续观察，不建议立即补 held_add",
        "正式 C2 gate 缺失，当前仅按保守默认提示展示",
        f"先补齐 {trader_key} 的 promotion_evidence，再决定是否进入 held_add 实验",
        "missing_formal_gate",
    )



def _build_trader_held_add_compare_note(compare_preview: JsonRows | None) -> str:
    rows = compare_preview if isinstance(compare_preview, list) else []
    selected: JsonDict | None = None
    for row in rows:
        if not isinstance(row, dict):
            continue
        if selected is None:
            selected = row
        if _safe_float(row.get("delta_target_position")) > 0.0:
            selected = row
            break
    if not isinstance(selected, dict) or not selected:
        return ""

    def _fmt_pct(value: object) -> str:
        if value is None:
            return "N/A"
        return f"{_safe_float(value) * 100.0:.1f}%"

    def _label_action(action: object, *, baseline_target: object, experiment_target: object) -> str:
        key = str(action or "").strip().lower()
        baseline_value = _safe_float(baseline_target)
        experiment_value = _safe_float(experiment_target)
        if key == "buy":
            return "保守加仓" if experiment_value > baseline_value else "买入"
        if key == "sell":
            return "清仓" if experiment_value <= 0.0 else "减仓"
        return "继续观察"

    symbol = str(selected.get("symbol") or "").strip() or "未知标的"
    baseline_target = selected.get("baseline_target_position")
    experiment_target = selected.get("experiment_target_position")
    raw_delta_target = selected.get("delta_target_position")
    delta_target = (
        _safe_float(raw_delta_target)
        if raw_delta_target is not None
        else _safe_float(experiment_target) - _safe_float(baseline_target)
    )
    baseline_label = _label_action(selected.get("baseline_action"), baseline_target=baseline_target, experiment_target=baseline_target)
    experiment_label = _label_action(selected.get("experiment_action"), baseline_target=baseline_target, experiment_target=experiment_target)
    delta_text = f"{float(delta_target) * 100.0:+.1f}%" if delta_target is not None else "N/A"
    return (
        f"实验对照={symbol}：基线{baseline_label}/{_fmt_pct(baseline_target)}，"
        f"实验{experiment_label}/{_fmt_pct(experiment_target)}，差值={delta_text}"
    )


def _build_offline_eval_trader_verify_readout(
    *,
    trader_type: str,
    preferred_horizon: int,
    candidate_success: bool,
    equal_weight_success: bool,
    candidate_total_return: float | None,
    equal_weight_total_return: float | None,
    delta_total_return: float | None,
    candidate_reason: str,
    window_end: str | None,
    plan_coverage_ratio: object,
    candidate_max_drawdown: float | None = None,
    candidate_turnover: float | None = None,
    candidate_sharpe_ratio: float | None = None,
    candidate_win_rate: float | None = None,
    candidate_profit_factor: float | None = None,
    held_add_compare_preview: JsonRows | None = None,
    promotion_evidence_path: Path | None = None,
) -> JsonDict:
    trader_label = {
        "stable": "稳健席位",
        "trend": "趋势席位",
        "opportunistic": "机会席位",
        "explorer": "探索席位",
    }.get(str(trader_type or "").strip(), str(trader_type or "未知 trader").strip() or "未知 trader")

    def _fmt_pct(value: float | None) -> str:
        try:
            if value is None:
                return "N/A"
            return f"{float(value) * 100.0:.1f}%"
        except (TypeError, ValueError, OverflowError):
            return "N/A"

    note_bits: list[str] = [f"窗口={int(preferred_horizon)}TD"]
    coverage_ratio: float | None = None
    if str(window_end or "").strip():
        note_bits.append(f"window_end={str(window_end)}")
    try:
        if plan_coverage_ratio is not None:
            coverage_ratio = _safe_float(plan_coverage_ratio)
            note_bits.append(f"计划覆盖={coverage_ratio * 100.0:.1f}%")
    except (TypeError, ValueError, OverflowError):
        coverage_ratio = None
    if candidate_total_return is not None:
        note_bits.append(f"candidate={_fmt_pct(candidate_total_return)}")
    if equal_weight_total_return is not None:
        note_bits.append(f"equal_weight={_fmt_pct(equal_weight_total_return)}")
    if delta_total_return is not None:
        note_bits.append(f"delta={_fmt_pct(delta_total_return)}")
    try:
        if candidate_sharpe_ratio is not None:
            note_bits.append(f"sharpe={float(candidate_sharpe_ratio):.2f}")
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        if candidate_win_rate is not None:
            note_bits.append(f"win_rate={float(candidate_win_rate) * 100.0:.1f}%")
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        if candidate_profit_factor is not None:
            note_bits.append(f"profit_factor={float(candidate_profit_factor):.2f}")
    except (TypeError, ValueError, OverflowError):
        pass

    decision = "defer"
    headline = ""
    claim_boundary = ""
    next_focus = ""
    trader_key = str(trader_type or "").strip().lower()
    is_explorer = trader_key == "explorer"
    supports_held_add_gate = trader_key in {"explorer", "trend", "opportunistic"}
    c2_gate_snapshot = _load_trader_c2_gate_snapshot(
        trader_type=trader_key,
        preferred_horizon=int(preferred_horizon),
        candidate_max_drawdown=candidate_max_drawdown,
        candidate_turnover=candidate_turnover,
        promotion_evidence_path=promotion_evidence_path,
    ) if supports_held_add_gate else None
    show_c2_note = bool(is_explorer or (supports_held_add_gate and isinstance(c2_gate_snapshot, dict) and bool(c2_gate_snapshot.get("report_found")) and bool(c2_gate_snapshot.get("gate_headline"))))
    if show_c2_note:
        if isinstance(c2_gate_snapshot, dict) and bool(c2_gate_snapshot.get("report_found")):
            note_bits.append(
                "C2样本(项目级)="
                f"{_int_or_zero(c2_gate_snapshot.get('observed_project_real_weekly_windows'))}/"
                f"{_int_or_zero(c2_gate_snapshot.get('required_windows'))}"
            )
        elif is_explorer:
            note_bits.append("C2样本=promotion_evidence缺失")
        compare_summary = str((c2_gate_snapshot or {}).get("compare_summary") or "").strip()
        if compare_summary:
            note_bits.append("C2对照=" + compare_summary)
        project_compare_status = str((c2_gate_snapshot or {}).get("project_compare_status") or "").strip().lower()
        project_compare_summary = str((c2_gate_snapshot or {}).get("project_compare_summary") or "").strip()
        if trader_key == "opportunistic" and project_compare_summary and project_compare_status not in {"", "ready"}:
            note_bits.append("C2多窗=" + project_compare_summary)
        compare_note = _build_trader_held_add_compare_note(held_add_compare_preview)
        if compare_note:
            note_bits.append(compare_note)
    if candidate_reason == "empty_universe":
        decision = "fail"
        headline = f"{trader_label} 当前先卡在本地数据覆盖"
        claim_boundary = "当前不能把 empty_universe 回放结果当成赚钱或亏钱结论"
        next_focus = "先补齐该 trader 的本地行情覆盖，再重跑 offline_eval"
        if is_explorer:
            headline = f"{trader_label} 当前先卡在本地数据覆盖，当前不建议补 held_add"
            claim_boundary = "当前不能把 empty_universe 回放结果当成赚钱或亏钱结论，更不能据此进入 held_add 实验"
            next_focus = "先补齐 explorer 的本地行情覆盖，再重跑 offline_eval；在数据缺口消除前不进入 held_add 编码"
    elif not candidate_success:
        decision = "fail"
        headline = f"{trader_label} 当前回放未成功，暂时不能判断是否更赚钱"
        claim_boundary = "当前最多只能把它当成研发排查线索，不能宣称已通过业务验收"
        next_focus = "先补齐可成功回放的计划与数据，再比较是否跑赢 equal_weight"
        if is_explorer:
            headline = f"{trader_label} 当前回放未成功，当前不建议补 held_add"
            claim_boundary = "当前最多只能把它当成研发排查线索，不能据此宣称 explorer 已值得进入 held_add 实验"
            next_focus = "先补齐 explorer 可成功回放的计划与数据，再比较是否跑赢 equal_weight"
    elif not equal_weight_success or delta_total_return is None:
        decision = "defer"
        headline = f"{trader_label} 已有回放，但暂时还不能和 equal_weight 稳定对比"
        claim_boundary = "当前不能把单边回放结果直接外推成更赚钱"
        next_focus = "先补齐 baseline 成功回放，再看同窗口收益差"
        if is_explorer:
            headline = f"{trader_label} 已有回放，但暂时还不能判断是否值得补 held_add"
            claim_boundary = "当前缺少稳定基线对照，不能把单边回放结果直接外推成 explorer 值得进入 held_add 实验"
            next_focus = "先补齐 equal_weight 对照与更多完整窗口，再看是否值得进入最小 held_add 实验"
    elif float(delta_total_return) > 0.0:
        decision = "pass"
        headline = f"{trader_label} 在 {int(preferred_horizon)} 交易日窗口内暂时跑赢 equal_weight"
        claim_boundary = "这仍只是当前窗口证据，不等于长期稳定赚钱已被证明"
        next_focus = "继续看多窗口、扣费后净收益与换手是否还能站住"
        if is_explorer:
            headline = f"{trader_label} 在 {int(preferred_horizon)} 交易日窗口内暂时跑赢 equal_weight，可继续推进 held_add 准入评估"
            claim_boundary = "当前只说明 explorer 在这个窗口相对 equal_weight 偏正向，不表示已满足 3 窗口/60TD、风险与解释性准入"
            next_focus = "继续补足至少 3 个独立窗口，并核对回撤/换手后，再决定是否进入最小 held_add 实验"
    else:
        decision = "defer"
        headline = f"{trader_label} 在 {int(preferred_horizon)} 交易日窗口内仍未跑赢 equal_weight"
        claim_boundary = "当前不能宣称这个 trader 已在业务上证明更赚钱"
        next_focus = "优先复盘它的买点、减仓与清仓是否真的减少回撤或提升收益"
        if is_explorer:
            headline = f"{trader_label} 在 {int(preferred_horizon)} 交易日窗口内仍未跑赢 equal_weight，当前不建议立即补 held_add"
            claim_boundary = "当前不能宣称 explorer 补 held_add 值得进入主链；现阶段保持 keep/reduce/exit 更稳妥"
            next_focus = "继续补更多完整窗口回放，重点看 explorer 是否真能减少回撤或提升净收益"

    if show_c2_note:
        _c2_gate_decision, c2_gate_headline, _c2_gate_claim_boundary, _c2_gate_next_focus, _c2_gate_reason = _resolve_trader_c2_gate_readout(
            trader_type=trader_key,
            c2_gate_snapshot=c2_gate_snapshot,
            trader_decision=str(decision),
        )
        note_bits.append("C2结论=" + str(c2_gate_headline or "").replace(_trader_held_add_label(trader_key) + " ", ""))
    if decision == "pass" and (not str(window_end or "").strip() or delta_total_return is None):
        decision = "defer"
        headline = f"{trader_label} 当前证据窗口信息还不完整，先继续观察"
        claim_boundary = "当前缺少完整 window_end 或收益差摘要，不能宣称已通过赚钱验收"
        next_focus = "先补齐 window_end 与 delta_vs_equal_weight，再决定是否继续推进"
        note_bits.append("通过降级=关键证据缺失")
    return {
        "facts_only": True,
        "decision": str(decision),
        "headline": str(headline),
        "claim_boundary": str(claim_boundary),
        "next_focus": str(next_focus),
        "note": "；".join(note_bits),
        "evidence_snapshot": {
            "preferred_horizon": int(preferred_horizon),
            "window_end": str(window_end or "") or None,
            "coverage_ratio": float(coverage_ratio) if coverage_ratio is not None else None,
            "candidate_total_return": float(candidate_total_return) if candidate_total_return is not None else None,
            "equal_weight_total_return": float(equal_weight_total_return) if equal_weight_total_return is not None else None,
            "delta_vs_equal_weight": float(delta_total_return) if delta_total_return is not None else None,
            "max_drawdown": float(candidate_max_drawdown) if candidate_max_drawdown is not None else None,
            "turnover": float(candidate_turnover) if candidate_turnover is not None else None,
            "sharpe_ratio": float(candidate_sharpe_ratio) if candidate_sharpe_ratio is not None else None,
            "win_rate": float(candidate_win_rate) if candidate_win_rate is not None else None,
            "profit_factor": float(candidate_profit_factor) if candidate_profit_factor is not None else None,
            "c2_eval_scope": "held_add_gate" if show_c2_note else None,
        },
    }


def _extract_trader_bucket_contract_context(per_trader_diag_item: Mapping[str, object] | None) -> JsonDict:
    item = per_trader_diag_item if isinstance(per_trader_diag_item, dict) else {}
    lfs = _dict_or_empty(item.get("learned_fields_summary"))
    bucket_count = str(lfs.get("dominant_seat_target_bucket_count") or "").strip()
    bucket_label = str(lfs.get("dominant_bucket_experiment_label") or "").strip()
    if not bucket_count and not bucket_label:
        return {
            "bucket_contract_found": False,
            "seat_target_bucket_count": None,
            "bucket_experiment_label": None,
            "bucket_contract_summary_line": None,
        }
    summary_line = None
    if bucket_count:
        summary_line = f"动作桶={bucket_count}档"
        if bucket_label:
            summary_line += f"（{bucket_label}）"
    elif bucket_label:
        summary_line = f"动作桶实验={bucket_label}"
    return {
        "bucket_contract_found": True,
        "seat_target_bucket_count": int(bucket_count) if bucket_count.isdigit() else None,
        "bucket_experiment_label": bucket_label or None,
        "bucket_contract_summary_line": summary_line,
    }


def _extract_trader_action_space_context(per_trader_diag_item: Mapping[str, object] | None) -> JsonDict:
    item = per_trader_diag_item if isinstance(per_trader_diag_item, dict) else {}
    lfs = _dict_or_empty(item.get("learned_fields_summary"))
    family = str(lfs.get("dominant_action_space_family") or "").strip() or None
    version = str(lfs.get("dominant_action_space_version") or "").strip() or None
    projection_mode = str(lfs.get("dominant_action_space_projection_mode") or "").strip() or None
    summary_line = str(lfs.get("dominant_action_space_summary_line") or "").strip() or None
    found = bool(family or version or projection_mode or summary_line)
    if not summary_line and family and version and projection_mode:
        summary_line = f"动作空间={family}({version})｜投影={projection_mode}"
    return {
        "action_space_found": bool(found),
        "action_space_family": family,
        "action_space_version": version,
        "action_space_projection_mode": projection_mode,
        "action_space_summary_line": summary_line,
    }


def _extract_trader_optimization_context(per_trader_diag_item: Mapping[str, object] | None) -> JsonDict:
    item = per_trader_diag_item if isinstance(per_trader_diag_item, dict) else {}
    lfs = _dict_or_empty(item.get("learned_fields_summary"))
    lane = str(lfs.get("dominant_optimization_lane") or "").strip() or None
    pack_id = str(lfs.get("dominant_optimization_pack_id") or "").strip() or None
    compare_baseline_run_id = str(lfs.get("dominant_compare_baseline_run_id") or "").strip() or None
    summary_line = str(lfs.get("dominant_optimization_summary_line") or "").strip() or None
    found = bool(lane or pack_id or compare_baseline_run_id or summary_line)
    return {
        "optimization_context_found": bool(found),
        "optimization_lane": lane,
        "optimization_pack_id": pack_id,
        "compare_baseline_run_id": compare_baseline_run_id,
        "optimization_summary_line": summary_line,
    }


def _build_d1_v2_gate_context(
    *,
    bucket_contract_context: Mapping[str, object] | None,
    delta_total_return: float | None,
) -> JsonDict:
    payload = bucket_contract_context if isinstance(bucket_contract_context, dict) else {}
    if not bool(payload.get("bucket_contract_found")):
        return {
            "d1_v2_gate_found": False,
            "d1_v2_gate_decision": None,
            "d1_v2_gate_summary_line": None,
        }
    bucket_count = payload.get("seat_target_bucket_count")
    try:
        bucket_count_int = int(bucket_count) if bucket_count is not None else None
    except (TypeError, ValueError, OverflowError):
        bucket_count_int = None
    bucket_label = str(payload.get("bucket_experiment_label") or "").strip()
    bucket_text = f"{bucket_count_int}档" if isinstance(bucket_count_int, int) and bucket_count_int > 0 else "当前动作桶"
    if bucket_label:
        bucket_text += f"（{bucket_label}）"

    if isinstance(bucket_count_int, int) and bucket_count_int > 5:
        if delta_total_return is not None and float(delta_total_return) > 0.0:
            return {
                "d1_v2_gate_found": True,
                "d1_v2_gate_decision": "finer_bucket_keep_observing",
                "d1_v2_gate_summary_line": f"D1-V2结论={bucket_text} 当前窗口更值钱，可继续观察是否值得升默认",
            }
        return {
            "d1_v2_gate_found": True,
            "d1_v2_gate_decision": "finer_bucket_stop_and_consider_d2",
            "d1_v2_gate_summary_line": f"D1-V2结论={bucket_text} 当前未证明更值钱，不建议继续长期细桶，可转 D2 评估",
        }

    if delta_total_return is not None and float(delta_total_return) > 0.0:
        return {
            "d1_v2_gate_found": True,
            "d1_v2_gate_decision": "default_bucket_keep",
            "d1_v2_gate_summary_line": f"D1-V2结论={bucket_text} 当前已能跑赢基线，暂不建议仅凭动作精度继续升级",
        }
    return {
        "d1_v2_gate_found": True,
        "d1_v2_gate_decision": "default_bucket_validate_finer",
        "d1_v2_gate_summary_line": f"D1-V2结论={bucket_text} 当前尚未证明更赚钱，可继续做更细桶最小验证",
    }


def load_team_offline_eval_verify_summary(
    *,
    cfg: TradingPlanGenerationConfig,
    per_trader_diag: Mapping[str, object],
) -> JsonDict:
    trader_types = [str(k) for k in (per_trader_diag or {}).keys() if str(k) != "data_manager"]
    preferred_horizon = int(getattr(cfg, "offline_eval_horizon", 60) or 60)
    configured_report_path = str(cfg.offline_eval_report_path or "").strip()
    report_path: Path | None = Path(configured_report_path) if configured_report_path else None
    source_meta: JsonDict = {}
    payload: JsonDict | None = None
    if report_path is None:
        try:
            from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
                resolve_current_research_fair25d_evidence,
            )

            source_meta = resolve_current_research_fair25d_evidence(
                as_of_date=date.today().isoformat(),
                trader_types=list(trader_types),
                evaluation_target_source="formal_current",
                horizon=int(preferred_horizon),
                primary_reason="team_offline_eval_verify_summary",
            )
            if str(source_meta.get("status") or "") == "ok":
                resolved_path = str(source_meta.get("offline_eval_report_path") or "").strip()
                report_path = Path(resolved_path) if resolved_path else None
                candidate_payload = source_meta.get("offline_eval_payload")
                if isinstance(candidate_payload, dict):
                    payload = dict(candidate_payload)
        except _RECOVERABLE_TEAM_SIGNAL_DIAGNOSTIC_EXCEPTIONS:
            source_meta = {
                "status": "missing",
                "reason": "current_fair25d_resolver_error",
            }
    if payload is None:
        payload = _read_json_dict(report_path) if report_path is not None else None
    promotion_evidence_path = _resolve_promotion_evidence_path_from_offline_eval(
        offline_eval_report_path=report_path or Path("runtime_data/research_current_incumbents_fair25d_missing.json")
    )
    if not isinstance(payload, dict):
        return {
            "facts_only": True,
            "status": "report_missing",
            "report_found": False,
            "report_path": str(report_path.as_posix()) if report_path is not None else "",
            "source_meta": source_meta,
            "preferred_horizon": int(preferred_horizon),
            "traders_total": len(trader_types),
            "traders_with_candidate_success": 0,
            "traders_beating_equal_weight": 0,
            "traders_lagging_equal_weight": list(trader_types),
            "traders_blocked_by_empty_universe": [],
            "by_trader": {},
            "business_readout": _build_offline_eval_verify_readout(
                report_found=False,
                status="report_missing",
                traders_total=len(trader_types),
                beat_eq_count=0,
            ),
        }

    results = _dict_or_empty(payload.get("results"))
    by_trader: JsonDict = {}
    success_count = 0
    beat_eq_count = 0
    lagging: list[str] = []
    blocked_empty: list[str] = []
    missing: list[str] = []

    for tt in trader_types:
        key = f"{tt}__{preferred_horizon}"
        item = _dict_or_empty(results.get(key))
        if not isinstance(item, dict):
            missing.append(str(tt))
            continue
        trader_diag_item = per_trader_diag.get(str(tt)) if isinstance(per_trader_diag.get(str(tt)), dict) else {}
        bucket_contract_context = _extract_trader_bucket_contract_context(trader_diag_item if isinstance(trader_diag_item, dict) else {})
        action_space_context = _extract_trader_action_space_context(trader_diag_item if isinstance(trader_diag_item, dict) else {})
        optimization_context = _extract_trader_optimization_context(
            trader_diag_item if isinstance(trader_diag_item, dict) else {}
        )
        candidate = _dict_or_empty(item.get("candidate"))
        cand_metrics = _dict_or_empty(candidate.get("metrics"))
        baselines = _dict_or_empty(item.get("baselines"))
        equal_weight = _dict_or_empty(baselines.get("equal_weight"))
        eq_metrics = _dict_or_empty(equal_weight.get("metrics"))
        cand_success = bool(cand_metrics.get("success"))
        eq_success = bool(eq_metrics.get("success"))
        cand_ret = None
        eq_ret = None
        delta_ret = None
        try:
            if cand_success:
                cand_ret = _safe_float(cand_metrics.get("total_return"))
        except (TypeError, ValueError, OverflowError):
            cand_ret = None
        try:
            if eq_success:
                eq_ret = _safe_float(eq_metrics.get("total_return"))
        except (TypeError, ValueError, OverflowError):
            eq_ret = None
        if cand_ret is not None and eq_ret is not None:
            delta_ret = float(cand_ret - eq_ret)
        cand_reason = str(cand_metrics.get("reason") or "")
        if cand_success:
            success_count += 1
        elif cand_reason == "empty_universe":
            blocked_empty.append(str(tt))
        if delta_ret is not None and delta_ret > 0.0:
            beat_eq_count += 1
        else:
            lagging.append(str(tt))
        cand_max_drawdown = None
        try:
            if cand_success and cand_metrics.get("max_drawdown") is not None:
                cand_max_drawdown = _safe_float(cand_metrics.get("max_drawdown"))
        except (TypeError, ValueError, OverflowError):
            cand_max_drawdown = None
        cand_turnover = None
        try:
            cand_exec = _dict_or_empty(candidate.get("execution_diagnostics"))
            cand_cost = _dict_or_empty(cand_exec.get("cost"))
            if isinstance(cand_cost, dict) and cand_cost.get("turnover") is not None:
                cand_turnover = _safe_float(cand_cost.get("turnover"))
        except (AttributeError, TypeError, ValueError, OverflowError):
            cand_turnover = None
        cand_sharpe_ratio = None
        cand_win_rate = None
        cand_profit_factor = None
        try:
            if cand_success and cand_metrics.get("sharpe_ratio") is not None:
                cand_sharpe_ratio = _safe_float(cand_metrics.get("sharpe_ratio"))
        except (TypeError, ValueError, OverflowError):
            cand_sharpe_ratio = None
        try:
            if cand_success and cand_metrics.get("win_rate") is not None:
                cand_win_rate = _safe_float(cand_metrics.get("win_rate"))
        except (TypeError, ValueError, OverflowError):
            cand_win_rate = None
        try:
            if cand_success and cand_metrics.get("profit_factor") is not None:
                cand_profit_factor = _safe_float(cand_metrics.get("profit_factor"))
        except (TypeError, ValueError, OverflowError):
            cand_profit_factor = None
        held_add_experiment = _dict_or_empty(item.get("candidate_held_add_experiment"))
        held_add_compare_preview = _json_rows(held_add_experiment.get("target_position_compare_preview"))
        trader_readout = _build_offline_eval_trader_verify_readout(
            trader_type=str(tt),
            preferred_horizon=int(preferred_horizon),
            candidate_success=bool(cand_success),
            equal_weight_success=bool(eq_success),
            candidate_total_return=cand_ret,
            equal_weight_total_return=eq_ret,
            delta_total_return=delta_ret,
            candidate_reason=cand_reason,
            window_end=str(item.get("window_end") or payload.get("window_end") or "") or None,
            plan_coverage_ratio=item.get("plan_coverage_ratio"),
            candidate_max_drawdown=cand_max_drawdown,
            candidate_turnover=cand_turnover,
            candidate_sharpe_ratio=cand_sharpe_ratio,
            candidate_win_rate=cand_win_rate,
            candidate_profit_factor=cand_profit_factor,
            held_add_compare_preview=held_add_compare_preview,
            promotion_evidence_path=promotion_evidence_path,
        )
        d1_v2_gate_context = _build_d1_v2_gate_context(
            bucket_contract_context=bucket_contract_context,
            delta_total_return=delta_ret,
        )
        bucket_contract_summary_line = str(bucket_contract_context.get("bucket_contract_summary_line") or "").strip()
        if bucket_contract_summary_line:
            trader_readout = dict(trader_readout)
            note0 = str(trader_readout.get("note") or "").strip()
            trader_readout["note"] = "；".join([x for x in [note0, bucket_contract_summary_line] if str(x).strip()])
        action_space_summary_line = str(action_space_context.get("action_space_summary_line") or "").strip()
        if action_space_summary_line:
            trader_readout = dict(trader_readout)
            note_action = str(trader_readout.get("note") or "").strip()
            trader_readout["note"] = "；".join([x for x in [note_action, action_space_summary_line] if str(x).strip()])
        optimization_summary_line = str(optimization_context.get("optimization_summary_line") or "").strip()
        if optimization_summary_line:
            trader_readout = dict(trader_readout)
            note_opt = str(trader_readout.get("note") or "").strip()
            trader_readout["note"] = "；".join([x for x in [note_opt, optimization_summary_line] if str(x).strip()])
        d1_v2_gate_summary_line = str(d1_v2_gate_context.get("d1_v2_gate_summary_line") or "").strip()
        if d1_v2_gate_summary_line:
            trader_readout = dict(trader_readout)
            note1 = str(trader_readout.get("note") or "").strip()
            trader_readout["note"] = "；".join([x for x in [note1, d1_v2_gate_summary_line] if str(x).strip()])
        by_trader[str(tt)] = {
            "candidate_success": bool(cand_success),
            "equal_weight_success": bool(eq_success),
            "candidate_total_return": cand_ret,
            "equal_weight_total_return": eq_ret,
            "candidate_minus_equal_weight_total_return": delta_ret,
            "candidate_reason": cand_reason or None,
            "window_end": str(item.get("window_end") or payload.get("window_end") or "") or None,
            "plan_coverage_ratio": item.get("plan_coverage_ratio"),
            "decision": str(trader_readout.get("decision") or ""),
            "evidence_snapshot": (
                dict(
                    dict(
                        dict(_dict_or_empty(trader_readout.get("evidence_snapshot")), **bucket_contract_context),
                        **action_space_context,
                    ),
                    **dict(dict(d1_v2_gate_context), **optimization_context),
                )
                if isinstance(trader_readout.get("evidence_snapshot"), dict)
                else dict(dict(dict(bucket_contract_context), **action_space_context), **dict(dict(d1_v2_gate_context), **optimization_context))
            ),
            "business_readout": trader_readout,
        }

    status = "ok"
    if len(blocked_empty) == len(trader_types) and trader_types:
        status = "data_blocked_empty_universe"
    elif success_count <= 0:
        status = "no_successful_candidate"
    elif missing:
        status = "partial"

    return {
        "facts_only": True,
        "status": str(status),
        "report_found": True,
        "report_path": str(report_path.as_posix()) if report_path is not None else "",
        "report_generated_at": payload.get("generated_at"),
        "window_end": str(payload.get("window_end") or "") or None,
        "preferred_horizon": int(preferred_horizon),
        "traders_total": len(trader_types),
        "traders_with_candidate_success": int(success_count),
        "traders_beating_equal_weight": int(beat_eq_count),
        "traders_lagging_equal_weight": list(lagging),
        "traders_blocked_by_empty_universe": list(blocked_empty),
        "traders_missing_from_report": list(missing),
        "by_trader": by_trader,
        "business_readout": _build_offline_eval_verify_readout(
            report_found=True,
            status=str(status),
            traders_total=len(trader_types),
            beat_eq_count=int(beat_eq_count),
        ),
    }


def _load_team_phase25_verify_summary(
    *,
    cfg: TradingPlanGenerationConfig,
    per_trader_diag: Mapping[str, object],
) -> JsonDict:
    training_summary = _load_team_training_sufficiency_summary(per_trader_diag)
    shadow_summary = _load_team_learned_fields_verify_summary(per_trader_diag)
    offline_summary = load_team_offline_eval_verify_summary(cfg=cfg, per_trader_diag=per_trader_diag)
    promotion_summary = _load_team_promotion_verify_summary()
    out = {
        "facts_only": True,
        "training_sufficiency_summary": training_summary,
        "shadow_verify_summary": shadow_summary,
        "offline_eval_verify_summary": offline_summary,
        "promotion_verify_summary": promotion_summary,
        "business_readout": _build_phase25_verify_business_readout(
            training_summary=training_summary,
            shadow_summary=shadow_summary,
            offline_summary=offline_summary,
            promotion_summary=promotion_summary,
        ),
    }
    return _attach_phase25_observation_context(
        phase25_summary=out,
        shadow_summary=shadow_summary,
    )


def _pick_owner_and_supporting_traders(items: list[tuple[str, float, float]]) -> tuple[str | None, list[str]]:
    ranked: list[tuple[float, str]] = []
    for trader, raw_score, trader_weight in list(items or []):
        try:
            weighted = float(max(0.0, float(raw_score))) * float(trader_weight)
        except (TypeError, ValueError, OverflowError):
            weighted = 0.0
        ranked.append((float(weighted), str(trader)))
    ranked.sort(key=lambda x: (-float(x[0]), str(x[1])))
    if not ranked:
        return None, []
    owner = str(ranked[0][1])
    supporting = [str(trader) for _score, trader in ranked[1:] if str(trader) and str(trader) != owner]
    return owner, list(dict.fromkeys(supporting))


def _build_seat_ownership_summary(*, signals: Mapping[str, Mapping[str, object]]) -> JsonDict:
    owned_symbols: list[str] = []
    shared_symbols: list[str] = []
    for sym, row in (signals or {}).items():
        if not isinstance(row, dict):
            continue
        symbol = str(sym)
        owner = str(row.get("owner_trader") or "").strip()
        supporting = row.get("supporting_traders") if isinstance(row.get("supporting_traders"), list) else []
        if owner:
            owned_symbols.append(symbol)
        if supporting:
            shared_symbols.append(symbol)
    return {
        "owned_symbols": list(dict.fromkeys(owned_symbols)),
        "shared_symbols": list(dict.fromkeys(shared_symbols)),
        "legacy_unassigned_symbols": [],
        "owner_assignment_method": "team_contribution_max_v1",
    }


def _copy_rl_owner_metadata(*, target: JsonDict, source: Mapping[str, object] | None) -> None:
    src = source if isinstance(source, dict) else {}
    if str(src.get("decision_source") or "").strip():
        target["decision_source"] = str(src.get("decision_source") or "").strip()
    if str(src.get("training_run_id") or "").strip():
        target["training_run_id"] = str(src.get("training_run_id") or "").strip()
    if str(src.get("training_manifest_path") or "").strip():
        target["training_manifest_path"] = str(src.get("training_manifest_path") or "").strip()
    if str(src.get("rl_manifest_path") or "").strip():
        target["rl_manifest_path"] = str(src.get("rl_manifest_path") or "").strip()
    if str(src.get("rl_artifact_id") or "").strip():
        target["rl_artifact_id"] = str(src.get("rl_artifact_id") or "").strip()
    rl_signature_summary = src.get("rl_signature_summary")
    if isinstance(rl_signature_summary, dict) and rl_signature_summary:
        target["rl_signature_summary"] = dict(rl_signature_summary)
    if src.get("seat_budget_ok") is not None:
        target["seat_budget_ok"] = bool(src.get("seat_budget_ok"))
    if str(src.get("budget_block_reason") or "").strip():
        target["budget_block_reason"] = str(src.get("budget_block_reason") or "").strip()
    if src.get("approved_buying_power") is not None:
        target["approved_buying_power"] = float(src.get("approved_buying_power") or 0.0)
    if src.get("deployable_cash") is not None:
        target["deployable_cash"] = float(src.get("deployable_cash") or 0.0)
    if src.get("cash_reserve_ratio_hint") is not None:
        target["cash_reserve_ratio_hint"] = float(src.get("cash_reserve_ratio_hint") or 0.0)
    if src.get("current_position") is not None:
        target["current_position"] = float(src.get("current_position") or 0.0)
    if isinstance(src.get("current_symbol_position"), dict):
        target["current_symbol_position"] = dict(src.get("current_symbol_position") or {})
    if src.get("delta_target_position") is not None:
        target["delta_target_position"] = float(src.get("delta_target_position") or 0.0)
    if src.get("local_intended_target_position_before_position_sizing") is not None:
        target["local_intended_target_position_before_position_sizing"] = float(
            src.get("local_intended_target_position_before_position_sizing") or 0.0
        )
    if str(src.get("local_intended_target_position_source") or "").strip():
        target["local_intended_target_position_source"] = str(src.get("local_intended_target_position_source") or "").strip()
    if src.get("local_urgency_before_rebalance_scheduler") is not None:
        target["local_urgency_before_rebalance_scheduler"] = float(src.get("local_urgency_before_rebalance_scheduler") or 0.0)
    if str(src.get("local_urgency_source") or "").strip():
        target["local_urgency_source"] = str(src.get("local_urgency_source") or "").strip()
    if str(src.get("local_action_intent_before_h3_team_gate_orders") or "").strip():
        target["local_action_intent_before_h3_team_gate_orders"] = str(
            src.get("local_action_intent_before_h3_team_gate_orders") or ""
        ).strip()
    if str(src.get("local_action_intent_source") or "").strip():
        target["local_action_intent_source"] = str(src.get("local_action_intent_source") or "").strip()


def _ensure_team_local_intent_for_owner_action(
    *,
    target: JsonDict,
    action: str,
    target_position: float,
) -> None:
    action_name = str(action or "").strip().lower()
    if action_name not in {"sell", "reduce", "hold", "keep"}:
        return
    source = f"team_{action_name}_owner_signal_compat_v1"
    if target.get("local_intended_target_position_before_position_sizing") is None:
        target["local_intended_target_position_before_position_sizing"] = float(target_position)
        target["local_intended_target_position_source"] = source
    if not str(target.get("local_action_intent_before_h3_team_gate_orders") or "").strip():
        if action_name == "sell":
            target["local_action_intent_before_h3_team_gate_orders"] = "exit"
        elif action_name == "reduce":
            target["local_action_intent_before_h3_team_gate_orders"] = "reduce"
        else:
            target["local_action_intent_before_h3_team_gate_orders"] = "keep"
        target["local_action_intent_source"] = source


def _extract_trader_rl_serving_context(per_trader_diag_item: Mapping[str, object] | None) -> JsonDict:
    item = per_trader_diag_item if isinstance(per_trader_diag_item, dict) else {}
    rl_summary = _dict_or_empty(item.get("rl_serving_summary"))
    decision_source = str(
        rl_summary.get("decision_source")
        or item.get("decision_source")
        or ""
    ).strip() or None
    artifact_id = str(
        rl_summary.get("artifact_id")
        or item.get("rl_artifact_id")
        or ""
    ).strip() or None
    signature_summary = rl_summary.get("signature_summary")
    if not isinstance(signature_summary, dict):
        signature_summary = {}
    rl_manifest_path = str(
        rl_summary.get("rl_manifest_path")
        or rl_summary.get("manifest_path")
        or item.get("rl_manifest_path")
        or item.get("training_manifest_path")
        or ""
    ).strip() or None
    return {
        "decision_source": decision_source,
        "rl_artifact_id": artifact_id,
        "rl_manifest_path": rl_manifest_path,
        "rl_signature_summary": dict(signature_summary),
    }


def _build_trader_rl_serving_summary(per_trader_diag: Mapping[str, object]) -> JsonDict:
    per_trader_decision_source: dict[str, str | None] = {}
    per_trader_rl_artifact_id: dict[str, str | None] = {}
    per_trader_signature_summary: dict[str, JsonDict] = {}
    decision_source_counts: dict[str, int] = {}

    for trader_type, diag in (per_trader_diag or {}).items():
        tt = str(trader_type)
        if tt == "data_manager":
            continue
        context = _extract_trader_rl_serving_context(diag if isinstance(diag, dict) else {})
        decision_source = context.get("decision_source")
        artifact_id = context.get("rl_artifact_id")
        signature_summary = _dict_or_empty(context.get("rl_signature_summary"))
        per_trader_decision_source[tt] = str(decision_source) if decision_source is not None else None
        per_trader_rl_artifact_id[tt] = str(artifact_id) if artifact_id is not None else None
        per_trader_signature_summary[tt] = dict(signature_summary)
        counter_key = str(decision_source or "missing")
        decision_source_counts[counter_key] = int(decision_source_counts.get(counter_key, 0)) + 1

    return {
        "facts_only": True,
        "per_trader_decision_source": dict(per_trader_decision_source),
        "per_trader_rl_artifact_id": dict(per_trader_rl_artifact_id),
        "per_trader_signature_summary": dict(per_trader_signature_summary),
        "decision_source_counts": dict(decision_source_counts),
    }


def _build_team_signals_from_trader_models(
    snapshot: JsonDict,
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    market_env_trader_suggestions: JsonDict | None = None,
    plan_inputs: JsonDict | None = None,
    account_config: JsonDict | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    """Phase B3-2: team plan = trader signals -> arbitration weights -> fused signals."""
    import zservices.trading.trading_plan_generation_service as svc

    _get_unified_data_manager = svc.get_unified_data_manager
    _build_trader_signals_from_stock_selection_snapshot = svc.build_trader_signals_from_stock_selection_snapshot
    _build_fixed_equal_seat_weights = svc.build_fixed_equal_seat_weights
    _redistribute_target_positions = svc.redistribute_target_positions
    _compute_team_contribution_summary = svc.compute_team_contribution_summary
    _compute_team_signal_homogeneity = svc.compute_team_signal_homogeneity

    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict) or not by_trader:
        return {}, {"reason": "missing_stock_selection_by_trader"}

    try:
        data_manager = _get_unified_data_manager()
        dm_reason = "ok"
    except _RECOVERABLE_TEAM_SIGNAL_DIAGNOSTIC_EXCEPTIONS as exc:
        data_manager = None
        dm_reason = f"data_manager_load_error: {exc}"

    history_cache: JsonDict = {}
    per_trader_signals: SignalsByTrader = {}
    per_trader_diag: dict[str, JsonDict] = {"data_manager": {"reason": dm_reason}}

    for tr in sorted(str(k) for k in by_trader.keys()):
        sigs, diag = _build_trader_signals_from_stock_selection_snapshot(
            snapshot,
            trader_type=str(tr),
            as_of_date=str(as_of_date),
            cfg=cfg,
            data_manager=data_manager,
            history_cache=history_cache,
            plan_inputs=plan_inputs,
            account_config=account_config,
        )
        # Monitoring-only: record signal strength distribution to detect scale drift across traders.
        # Do NOT use this field for production decisions; it is facts-only diagnostics for review.
        diag_payload = _dict_or_empty(diag)
        try:
            diag_payload["raw_strength_stats"] = _raw_strength_stats_from_signals(sigs)
        except _RECOVERABLE_TEAM_SIGNAL_DIAGNOSTIC_EXCEPTIONS:  # pragma: no cover
            pass
        per_trader_diag[str(tr)] = diag_payload
        if sigs:
            per_trader_signals[str(tr)] = sigs

    if not per_trader_signals:
        # C1 fail-fast: do NOT synthesize signals from candidate scores.
        # If we cannot derive trader signals from local OHLCV + snapshot, the correct behavior is
        # to output `no_signals` (or `error`) rather than produce plans that look tradable.
        return {}, {
            "reason": "no_trader_signals",
            "per_trader": per_trader_diag,
            "learned_fields_team_summary": _aggregate_team_learned_fields_summary(per_trader_diag),
            "learned_fields_verify_summary": _load_team_learned_fields_verify_summary(per_trader_diag),
            "phase25_verify_summary": _load_team_phase25_verify_summary(cfg=cfg, per_trader_diag=per_trader_diag),
            "fail_fast": True,
        }

    # Seat identity comes from the daily selector snapshot. A HOLD, empty action
    # set, or serving error must not remove that seat from the durable weight SSOT.
    trader_types = sorted(str(trader_type) for trader_type in by_trader)
    weights_by_trader, weights_diag = _build_fixed_equal_seat_weights(
        cfg=cfg,
        trader_types=trader_types,
    )

    contribs: dict[str, list[tuple[str, float, float]]] = {}
    sell_contribs: dict[str, list[tuple[str, float, float]]] = {}
    sell_meta_by_symbol: dict[str, JsonRows] = {}
    reduce_contribs: dict[str, list[tuple[str, float, float]]] = {}
    reduce_meta_by_symbol: dict[str, JsonRows] = {}
    keep_contribs: dict[str, list[tuple[str, float, float]]] = {}
    keep_meta_by_symbol: dict[str, JsonRows] = {}
    for tr, sigs in per_trader_signals.items():
        tw = float(weights_by_trader.get(tr, 1.0))
        for sym, sig in (sigs or {}).items():
            row = sig if isinstance(sig, dict) else {}
            action = str(row.get("signal_action") or "").strip().lower()
            seat_action_mode = str(row.get("seat_action_mode") or "").strip().lower()
            rs = _resolve_team_behavior_strength(row)
            if action in {"sell", "reduce"}:
                sell_score = float(max(0.0, rs))
                if sell_score <= 0.0:
                    sell_score = float(max(0.0, _safe_float(row.get("confidence"))))
                if sell_score > 0.0:
                    if action == "sell":
                        sell_contribs.setdefault(str(sym), []).append((str(tr), float(sell_score), tw))
                        sell_meta_by_symbol.setdefault(str(sym), []).append(dict(row))
                    else:
                        reduce_contribs.setdefault(str(sym), []).append((str(tr), float(sell_score), tw))
                        reduce_meta_by_symbol.setdefault(str(sym), []).append(dict(row))
                continue
            if (action in {"hold", "keep"} or seat_action_mode == "held_keep") and (
                bool(row.get("has_position")) or seat_action_mode == "held_keep"
            ):
                keep_score = float(max(0.0, rs))
                if keep_score <= 0.0:
                    keep_score = float(max(0.0, _safe_float(row.get("confidence"))))
                if keep_score <= 0.0:
                    keep_score = 1e-9
                keep_contribs.setdefault(str(sym), []).append((str(tr), float(keep_score), tw))
                keep_meta_by_symbol.setdefault(str(sym), []).append(dict(row))
                continue
            if rs <= 0.0:
                continue
            contribs.setdefault(str(sym), []).append((str(tr), rs, tw))

    forced_sell_symbols = {str(sym) for sym, items in sell_contribs.items() if items}
    reduce_symbols = {str(sym) for sym, items in reduce_contribs.items() if items and str(sym) not in forced_sell_symbols}
    keep_symbols = {
        str(sym)
        for sym, items in keep_contribs.items()
        if items and str(sym) not in forced_sell_symbols and str(sym) not in reduce_symbols
    }

    ranked: list[tuple[str, float, int, float]] = []
    for sym, items in contribs.items():
        if not items or str(sym) in forced_sell_symbols or str(sym) in reduce_symbols:
            continue
        weighted_vals = [float(max(0.0, s) * w) for _t, s, w in items]
        max_score = max(weighted_vals) if weighted_vals else 0.0
        sum_score = float(sum(weighted_vals)) if weighted_vals else 0.0
        ranked.append((str(sym), float(max_score), int(len(items)), float(sum_score)))

    ranked.sort(key=lambda x: (x[1], x[2], x[3]), reverse=True)
    cap = int(max(0, cfg.max_orders_per_trader))
    chosen = [sym for sym, _mx, _cnt, _sum in ranked[:cap] if sym]
    if not chosen and not forced_sell_symbols and not reduce_symbols and not keep_symbols:
        return {}, {
            "reason": "no_team_candidates_after_ranking",
            "per_trader": per_trader_diag,
            "learned_fields_team_summary": _aggregate_team_learned_fields_summary(per_trader_diag),
            "learned_fields_verify_summary": _load_team_learned_fields_verify_summary(per_trader_diag),
            "phase25_verify_summary": _load_team_phase25_verify_summary(cfg=cfg, per_trader_diag=per_trader_diag),
        }

    max_pos = float(cfg.max_position_size)
    target = float(cfg.target_gross_exposure)
    weights_by_symbol: dict[str, float] = {}
    for sym in chosen:
        items = contribs.get(sym) or []
        ss = 0.0
        for _tr, sc, tw in items:
            try:
                ss += max(0.0, float(sc)) * float(tw)
            except (TypeError, ValueError, OverflowError):
                continue
        weights_by_symbol[str(sym)] = float(ss)

    total_w = float(sum(weights_by_symbol.values()))
    if total_w <= 0.0 and not forced_sell_symbols and not reduce_symbols and not keep_symbols:
        return {}, {
            "reason": "no_positive_scores",
            "per_trader": per_trader_diag,
            "learned_fields_team_summary": _aggregate_team_learned_fields_summary(per_trader_diag),
            "learned_fields_verify_summary": _load_team_learned_fields_verify_summary(per_trader_diag),
            "phase25_verify_summary": _load_team_phase25_verify_summary(cfg=cfg, per_trader_diag=per_trader_diag),
        }

    alloc: dict[str, float] = {}
    alloc_diag: JsonDict = {
        "requested_target_exposure": float(target),
        "allocated_target_exposure": 0.0,
        "capped_symbols": [],
        "uncapped_symbols": [],
        "allocation_mode": "sell_only",
    }
    if total_w > 0.0:
        alloc, alloc_diag = _redistribute_target_positions(
            weights_by_symbol=dict(weights_by_symbol),
            target_exposure=float(target),
            max_position_size=float(max_pos),
        )

    signals: SignalsBySymbol = {}
    for sym in sorted(forced_sell_symbols):
        items = sell_contribs.get(str(sym)) or []
        if not items:
            continue
        src = [t for t, _sc, _tw in items]
        score_by_trader = {t: float(sc) for t, sc, _tw in items}
        trader_weights_used = {t: float(tw) for t, _sc, tw in items}
        conf_by_trader = {}
        meta_list = sell_meta_by_symbol.get(str(sym)) or []
        for t, _sc, _tw in items:
            meta = next((row for row in meta_list if _meta_matches_trader(row, str(t))), {})
            try:
                conf = _resolve_team_policy_entry_score(meta or {})
            except (TypeError, ValueError, OverflowError):
                conf = 0.0
            conf_by_trader[str(t)] = float(conf)
        owner_trader, supporting_traders = _pick_owner_and_supporting_traders(items)
        first_meta = _dict_or_empty(meta_list[0]) if meta_list else {}
        signals[str(sym)] = {
            "target_position": 0.0,
            "signal_strength": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "confidence": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "policy_entry_score": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "policy_entry_score_source": "team_force_sell_confidence",
            "policy_entry_score_by_trader": dict(conf_by_trader),
            "source_traders": src,
            "owner_trader": str(owner_trader) if owner_trader else None,
            "seat_id": str(owner_trader) if owner_trader else None,
            "supporting_traders": list(supporting_traders),
            "team_score": float(max([float(max(0.0, sc) * tw) for _t, sc, tw in items]) if items else 0.0),
            "score_by_trader": score_by_trader,
            "trader_weights": trader_weights_used,
            "rank_reason": "team_force_sell(owner_sell_signal_preserved)",
            "signal_action": "sell",
            "sellable_shares": _safe_float(first_meta.get("sellable_shares")),
            "locked_shares_today": _safe_float(first_meta.get("locked_shares_today")),
            "avg_cost": _safe_float(first_meta.get("avg_cost")),
            "has_position": bool((first_meta or {}).get("has_position")),
            "reasoning": str((first_meta or {}).get("reasoning") or "") or None,
        }
        _copy_rl_owner_metadata(target=signals[str(sym)], source=first_meta)
        _ensure_team_local_intent_for_owner_action(
            target=signals[str(sym)],
            action="sell",
            target_position=0.0,
        )

    for sym in sorted(reduce_symbols):
        items = reduce_contribs.get(str(sym)) or []
        if not items:
            continue
        src = [t for t, _sc, _tw in items]
        score_by_trader = {t: float(sc) for t, sc, _tw in items}
        trader_weights_used = {t: float(tw) for t, _sc, tw in items}
        conf_by_trader = {}
        meta_list = reduce_meta_by_symbol.get(str(sym)) or []
        for t, _sc, _tw in items:
            meta = next((row for row in meta_list if _meta_matches_trader(row, str(t))), {})
            try:
                conf = _resolve_team_policy_entry_score(meta or {})
            except (TypeError, ValueError, OverflowError):
                conf = 0.0
            conf_by_trader[str(t)] = float(conf)
        owner_trader, supporting_traders = _pick_owner_and_supporting_traders(items)
        first_meta = _dict_or_empty(meta_list[0]) if meta_list else {}
        reduce_targets: list[float] = []
        for row in meta_list:
            target_position = _safe_float(row.get("target_position"))
            if target_position > 0.0:
                reduce_targets.append(float(target_position))
        if not reduce_targets:
            continue
        signals[str(sym)] = {
            "target_position": float(min(reduce_targets)),
            "signal_strength": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "confidence": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "policy_entry_score": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "policy_entry_score_source": "team_reduce_confidence",
            "policy_entry_score_by_trader": dict(conf_by_trader),
            "source_traders": src,
            "owner_trader": str(owner_trader) if owner_trader else None,
            "seat_id": str(owner_trader) if owner_trader else None,
            "supporting_traders": list(supporting_traders),
            "team_score": float(max([float(max(0.0, sc) * tw) for _t, sc, tw in items]) if items else 0.0),
            "score_by_trader": score_by_trader,
            "trader_weights": trader_weights_used,
            "rank_reason": "team_reduce(owner_reduce_signal_preserved)",
            "signal_action": "reduce",
            "sellable_shares": _safe_float(first_meta.get("sellable_shares")),
            "locked_shares_today": _safe_float(first_meta.get("locked_shares_today")),
            "avg_cost": _safe_float(first_meta.get("avg_cost")),
            "has_position": bool((first_meta or {}).get("has_position")),
            "reasoning": str((first_meta or {}).get("reasoning") or "") or None,
        }
        _copy_rl_owner_metadata(target=signals[str(sym)], source=first_meta)
        _ensure_team_local_intent_for_owner_action(
            target=signals[str(sym)],
            action="reduce",
            target_position=float(min(reduce_targets)),
        )

    for sym in sorted(keep_symbols):
        items = keep_contribs.get(str(sym)) or []
        if not items:
            continue
        src = [t for t, _sc, _tw in items]
        score_by_trader = {t: float(sc) for t, sc, _tw in items}
        trader_weights_used = {t: float(tw) for t, _sc, tw in items}
        conf_by_trader = {}
        meta_list = keep_meta_by_symbol.get(str(sym)) or []
        for t, _sc, _tw in items:
            meta = next(
                (
                    row
                    for row in meta_list
                    if _meta_matches_trader(row, str(t))
                ),
                {},
            )
            try:
                conf = _resolve_team_policy_entry_score(meta or {})
            except (TypeError, ValueError, OverflowError):
                conf = 0.0
            conf_by_trader[str(t)] = float(conf)
        owner_trader, supporting_traders = _pick_owner_and_supporting_traders(items)
        owner_meta_raw = (
            ((per_trader_signals.get(str(owner_trader)) or {}).get(str(sym)) or {})
            if owner_trader
            else {}
        )
        owner_meta = _dict_or_empty(owner_meta_raw)
        if not owner_meta:
            owner_meta = _dict_or_empty(meta_list[0]) if meta_list else {}
        owner_target_position = _safe_float(owner_meta.get("target_position"))
        if owner_target_position <= 0.0:
            owner_target_position = _safe_float(owner_meta.get("current_position"))
        signals[str(sym)] = {
            "target_position": float(max(0.0, owner_target_position)),
            "signal_strength": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "confidence": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "policy_entry_score": float(max(conf_by_trader.values())) if conf_by_trader else 0.0,
            "policy_entry_score_source": "team_hold_confidence",
            "policy_entry_score_by_trader": dict(conf_by_trader),
            "source_traders": src,
            "owner_trader": str(owner_trader) if owner_trader else None,
            "seat_id": str(owner_trader) if owner_trader else None,
            "supporting_traders": list(supporting_traders),
            "team_score": float(
                max([float(max(0.0, sc) * tw) for _t, sc, tw in items]) if items else 0.0
            ),
            "score_by_trader": score_by_trader,
            "trader_weights": trader_weights_used,
            "rank_reason": "team_hold(owner_hold_signal_preserved)",
            "signal_action": "hold",
            "sellable_shares": _safe_float(owner_meta.get("sellable_shares")),
            "locked_shares_today": _safe_float(owner_meta.get("locked_shares_today")),
            "avg_cost": _safe_float(owner_meta.get("avg_cost")),
            "has_position": bool((owner_meta or {}).get("has_position")),
            "reasoning": str((owner_meta or {}).get("reasoning") or "") or None,
        }
        if owner_meta.get("selection_score") is not None:
            signals[str(sym)]["selection_score"] = _safe_float(owner_meta.get("selection_score"))
        if owner_meta.get("selection_score_raw") is not None:
            signals[str(sym)]["selection_score_raw"] = _safe_float(owner_meta.get("selection_score_raw"))
        if owner_meta.get("effective_selection_score") is not None:
            signals[str(sym)]["effective_selection_score"] = _safe_float(owner_meta.get("effective_selection_score"))
        if str(owner_meta.get("seat_action_mode") or "").strip():
            signals[str(sym)]["seat_action_mode"] = str(owner_meta.get("seat_action_mode") or "").strip()
        if owner_meta.get("seat_state_applied") is not None:
            signals[str(sym)]["seat_state_applied"] = bool(owner_meta.get("seat_state_applied"))
        _copy_rl_owner_metadata(target=signals[str(sym)], source=owner_meta)
        _ensure_team_local_intent_for_owner_action(
            target=signals[str(sym)],
            action="hold",
            target_position=float(max(0.0, owner_target_position)),
        )

    for sym in chosen:
        w = float(weights_by_symbol.get(str(sym), 0.0))
        weight = float(w) / total_w if total_w > 0 else 0.0
        items = contribs.get(sym) or []
        src = [t for t, _sc, _tw in items]
        score_by_trader = {t: float(sc) for t, sc, _tw in items}
        trader_weights_used = {t: float(tw) for t, _sc, tw in items}

        # Contract: For TradingPolicy entry threshold, use a comparable score scale.
        # Team fused signals default to "max per-trader confidence" as the policy entry score.
        # (raw_strength / selection_score scale is ~1e-3~1e-2 and will be rejected by policy thresholds)
        conf_by_trader = {}
        for t, _sc, _tw in items:
            try:
                meta = (per_trader_signals.get(str(t)) or {}).get(str(sym)) or {}
                conf = _resolve_team_policy_entry_score(meta)
            except (AttributeError, TypeError, ValueError, OverflowError):
                conf = 0.0
            conf_by_trader[str(t)] = float(conf)
        policy_entry_score = float(max(conf_by_trader.values())) if conf_by_trader else 0.0

        owner_trader, supporting_traders = _pick_owner_and_supporting_traders(items)
        owner_meta = ((per_trader_signals.get(str(owner_trader)) or {}).get(str(sym)) or {}) if owner_trader else {}
        if not isinstance(owner_meta, dict) or not owner_meta:
            owner_meta = ((per_trader_signals.get(str(src[0])) or {}).get(str(sym)) or {}) if src else {}
        signals[str(sym)] = {
            "target_position": float(alloc.get(str(sym), 0.0)),
            "signal_strength": float(weight),
            "confidence": float(min(1.0, max(0.0, weight))),
            "policy_entry_score": float(policy_entry_score),
            "policy_entry_score_source": "team_max_trader_confidence",
            "policy_entry_score_by_trader": dict(conf_by_trader),
            "source_traders": src,
            "owner_trader": str(owner_trader) if owner_trader else None,
            "seat_id": str(owner_trader) if owner_trader else None,
            "supporting_traders": list(supporting_traders),
            "team_score": float(
                max([float(max(0.0, sc) * tw) for _t, sc, tw in items]) if items else 0.0
            ),
            "score_by_trader": score_by_trader,
            "trader_weights": trader_weights_used,
            "rank_reason": "rank_by(max_weighted,consensus,sum_weighted)",
        }
        if owner_meta.get("selection_score") is not None:
            signals[str(sym)]["selection_score"] = _safe_float(owner_meta.get("selection_score"))
        if owner_meta.get("selection_score_raw") is not None:
            signals[str(sym)]["selection_score_raw"] = _safe_float(owner_meta.get("selection_score_raw"))
        if owner_meta.get("effective_selection_score") is not None:
            signals[str(sym)]["effective_selection_score"] = _safe_float(owner_meta.get("effective_selection_score"))
        if str(owner_meta.get("reasoning") or "").strip():
            signals[str(sym)]["reasoning"] = str(owner_meta.get("reasoning") or "").strip()
        if str(owner_meta.get("seat_action_mode") or "").strip():
            signals[str(sym)]["seat_action_mode"] = str(owner_meta.get("seat_action_mode") or "").strip()
        if owner_meta.get("seat_state_applied") is not None:
            signals[str(sym)]["seat_state_applied"] = bool(owner_meta.get("seat_state_applied"))
        if owner_meta.get("sellable_shares") is not None:
            signals[str(sym)]["sellable_shares"] = _safe_float(owner_meta.get("sellable_shares"))
        if owner_meta.get("locked_shares_today") is not None:
            signals[str(sym)]["locked_shares_today"] = _safe_float(owner_meta.get("locked_shares_today"))
        if owner_meta.get("avg_cost") is not None:
            signals[str(sym)]["avg_cost"] = _safe_float(owner_meta.get("avg_cost"))
        if owner_meta.get("has_position") is not None:
            signals[str(sym)]["has_position"] = bool(owner_meta.get("has_position"))
        _copy_rl_owner_metadata(target=signals[str(sym)], source=owner_meta)

    rl_serving_summary = _build_trader_rl_serving_summary(per_trader_diag)

    diagnostics: JsonDict = {
        "fallback_mode": "trader_models",
        "per_trader": per_trader_diag,
        "learned_fields_team_summary": _aggregate_team_learned_fields_summary(per_trader_diag),
        "learned_fields_verify_summary": _load_team_learned_fields_verify_summary(per_trader_diag),
        "phase25_verify_summary": _load_team_phase25_verify_summary(cfg=cfg, per_trader_diag=per_trader_diag),
        "trader_rl_serving_summary": dict(rl_serving_summary),
        "per_trader_decision_source": _dict_or_empty(rl_serving_summary.get("per_trader_decision_source")),
        "per_trader_rl_artifact_id": _dict_or_empty(rl_serving_summary.get("per_trader_rl_artifact_id")),
        "per_trader_signature_summary": _dict_or_empty(rl_serving_summary.get("per_trader_signature_summary")),
        "decision_source_counts": _dict_or_empty(rl_serving_summary.get("decision_source_counts")),
        "arbitration_weights": weights_diag,
        # Team gate (facts-only): a compact, stable view of "why we listened to whom".
        # Scope guard: it only affects the fused default/team plan; per-trader plans remain untouched.
        "team_gate": {
            "facts_only": True,
            "scope": "default_team_only",
            "weights_by_trader": (
                dict(weights_by_trader)
                if isinstance(weights_by_trader, dict) and weights_by_trader
                else {str(tr): 1.0 / float(len(trader_types)) for tr in trader_types}
            ),
            "weights_source_mode": (weights_diag.get("mode") if isinstance(weights_diag, dict) else None),
        },
        "position_budget": dict(alloc_diag),
        # Facts-only: explain "why we listened to whom" for today's chosen symbols.
        "team_contributions": _compute_team_contribution_summary(
            contribs={**contribs, **sell_contribs, **keep_contribs},
            chosen=list(dict.fromkeys([*sorted(forced_sell_symbols), *sorted(keep_symbols), *chosen])),
            weights_by_trader=weights_by_trader,
        ),
        "seat_ownership_summary": _build_seat_ownership_summary(signals=signals),
        # Facts-only: detect whether trader outputs are too similar (low diversification benefit).
        "signal_homogeneity": _compute_team_signal_homogeneity(
            per_trader_signals=per_trader_signals,
            ranked=ranked,
            chosen=chosen,
        ),
        "ranked": [
            {"symbol": sym, "max_score": mx, "consensus_count": cnt, "sum_score": sm}
            for sym, mx, cnt, sm in ranked
        ],
    }

    # Preserve each accepted seat's target before symbol-level aggregation loses it.
    # Values use account NAV units, already converted by the seat serving path.
    for symbol in forced_sell_symbols | reduce_symbols:
        seat_targets = {
            seat: 0.0 for seat, _score, _weight in sell_contribs.get(symbol, [])
        }
        for seat, _score, _weight in reduce_contribs.get(symbol, []):
            row = per_trader_signals[seat][symbol]
            target = _safe_float(row.get("target_position"), -1.0)
            if 0.0 < target <= 1.0:
                seat_targets[seat] = target
        if seat_targets and symbol in signals:
            signals[symbol]["seat_sell_targets"] = seat_targets
    return signals, diagnostics
