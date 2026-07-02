"""
文件路径：zservices/market_env/validation_report_service.py
文件名：validation_report_service.py
文件职责：
- 生成 MarketEnv 验证闭环报告（facts-only）；
- 只读复用 `market_env_daily_facts` 与本地指数日线 SSOT；
- 输出 `runtime_data/market_env_validation_last.json`（+ history）。
"""

from __future__ import annotations

import json  # noqa: F401
import math
import pickle
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame  # noqa: F401
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4,
    get_market_env_model_feature_names,
)
from zservices.market_env.validation_archived_low_volatility_reviews import (
    build_low_volatility_shadow_candidate_research_payload,
    write_low_volatility_shadow_candidate_research_artifact,
)

if TYPE_CHECKING:
    from zservices.market_env.validation_report_low_volatility import (
        _build_low_volatility_boundary_feature_expression_review,
        _build_low_volatility_downtrend_annual_reversal_rootcause_review,
        _build_low_volatility_downtrend_boundary_shadow_replay_review,
        _build_low_volatility_label_governance_review,
        _build_low_volatility_rebuild_candidate_spec_review,
        _build_low_volatility_shadow_candidate_daily_rows_review,
        _build_low_volatility_shadow_candidate_history_validation_review,
        _build_low_volatility_taxonomy_consensus_review,
        _build_low_volatility_trend_down_neutral_boundary_review,
        _build_low_volatility_trend_label_boundary_repair_plan_review,
        _build_multi_index_low_volatility_boundary_confidence_review,
    )
    from zservices.market_env.validation_report_market_env_core import (
        _build_market_env_model_label_repair_design_review,
        _build_market_env_shadow_training_spec_review,
    )
    from zservices.market_env.validation_report_multi_index_axis import (
        _build_confidence_improvement_feasibility_review,
        _build_direction_axis_shadow_candidate_review,
        _build_market_env_four_axis_boundary_candidate_review,
        _build_market_state_axis_review,
        _build_multi_index_divergence,
        _build_multi_index_label_candidate_paired_review,
        _build_multi_index_transition_axis_review,
        _build_multi_index_weak_supervision_label_review,
        _build_trend_axis_top_mismatch_window_sample_review,
    )
    from zservices.market_env.validation_report_multi_index_axis_boundary_helpers import (
        _build_market_env_four_axis_repair_focus_review,
    )
    from zservices.market_env.validation_report_multi_index_axis_consensus_helpers import (
        _build_multi_index_axis_consensus_review,
    )
    from zservices.market_env.validation_report_multi_index_axis_contract_helpers import (
        _build_axis_observation_candidate_spec_review,
        _build_location_axis_rl_observation_contract_precheck_review,
        _build_transition_axis_miss_false_positive_profile_review,
    )
    from zservices.market_env.validation_report_multi_index_axis_location_helpers import (
        _build_location_axis_standalone_validation_review,
        _build_market_env_axis_accuracy_priority_review,
    )
    from zservices.market_env.validation_report_multi_index_axis_review_helpers import (
        _build_four_weak_axis_evaluation_method_review,
        _build_market_env_five_axis_acceptance_review,
        _build_market_env_trend_transition_mainline_review,
    )
    from zservices.market_env.validation_report_probability_confidence import (
        _build_confidence_calibration,
        _build_confidence_summary,
        _build_confidence_system_review,
        _build_low_confidence_high_position_detail,
        _build_multi_index_confidence_system_review,
    )
    from zservices.market_env.validation_report_probability_confidence_migration_helpers import (
        _build_market_env_axis_probability_contract_design_review,
        _build_market_env_input_probability_consistency_review,
        _build_market_env_probability_observation_candidate_rows_review,
        _build_market_env_probability_vs_label_offline_ablation_design_review,
        _build_probability_market_unification_migration_audit_review,
        _build_recent_probability_state_no_write_evaluation_review,
        _build_rl_observation_probability_candidate_feature_row,
        _build_rl_observation_probability_vs_legacy_offline_ablation_design_review,
        _build_rl_observation_probability_vs_legacy_offline_ablation_readout_review,
    )
    from zservices.market_env.validation_report_probability_confidence_review_helpers import (
        _build_confidence_probability_flatness_calibration_review,
        _build_confidence_probability_trace_precheck_review,
        _build_confidence_stability_axis_funnel_review,
        _build_confidence_stability_axis_repair_strategy_review,
    )
    from zservices.market_env.validation_report_semantic import (
        _build_label_quality_candidate_review,
        _build_probability_top1_label_semantic_boundary_candidate_review,
        _build_semantic_proxy,
        _build_trend_axis_semantic_mismatch_window_review,
    )
    from zservices.market_env.validation_report_utils import (
        _load_facts_frame,
        _load_index_daily_frame,
        _load_market_breadth_daily_snapshot,
        _load_pointer_payload,
        _load_sector_env_validation_snapshot,
        _mean_if_present,
        _normalize_candidate_semantic_label,
        _normalize_env_label,
        _normalize_trend_sign,
        _safe_float,
        _safe_write_json,
        _utc_now_iso,
    )

    def _summarize_low_confidence(
        frame: pd.DataFrame,
        *,
        actual_turn_dates: list[pd.Timestamp],
        config: ValidationConfig,
    ) -> dict[str, Any]: ...

    def _build_market_env_label_candidate_paired_review(
        *,
        frame: pd.DataFrame,
        predicted: pd.Series,
        proxy: pd.Series,
        horizons: tuple[int, ...],
        actual_turn_dates: list[pd.Timestamp],
        config: ValidationConfig,
    ) -> dict[str, Any]: ...

    def _build_market_env_probability_vs_label_offline_ablation_readout_review(
        *,
        frames_by_symbol: dict[str, pd.DataFrame],
        report: dict[str, Any],
        config: ValidationConfig,
    ) -> dict[str, Any]: ...

RUNTIME_DIR = Path("runtime_data")
INDEX_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "index" / "daily"
MARKET_ENV_DAILY_FACTS_LAST_PATH = RUNTIME_DIR / "market_env_daily_facts_last.json"
MARKET_ENV_VALIDATION_LAST_PATH = RUNTIME_DIR / "market_env_validation_last.json"
MARKET_ENV_VALIDATION_HISTORY_DIR = RUNTIME_DIR / "market_env_validation_history"
LOW_VOL_SHADOW_RESEARCH_LAST_NAME = "market_env_low_volatility_shadow_candidate_research_last.json"
LOW_VOL_SHADOW_RESEARCH_HISTORY_DIR_NAME = "market_env_low_volatility_shadow_candidate_research_history"
MARKET_ENV_SHADOW_TRAINING_DIR_NAME = "market_env_shadow_training"
MARKET_ENV_SHADOW_TRAINING_LAST_NAME = "market_env_shadow_training_manifest_last.json"
REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT = 0
REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES: tuple[str, ...] = ()
MARKET_ENV_SHADOW_TRAINING_HISTORY_DIR_NAME = "history"
RL_OBSERVATION_PROBABILITY_CANDIDATE_DIR_NAME = "rl_observation_probability_candidate"
RL_OBSERVATION_PROBABILITY_CANDIDATE_LAST_NAME = (
    "rl_observation_probability_candidate_export_last.json"
)
RL_OBSERVATION_PROBABILITY_CANDIDATE_HISTORY_DIR_NAME = "history"
MARKET_ENV_BOUNDARY_CANDIDATE_DIR_NAME = "market_env_boundary_candidate"
MARKET_ENV_BOUNDARY_CANDIDATE_POINTER_NAME = "market_env_boundary_candidate_pointer_last.json"
MARKET_ENV_VALIDATION_SCHEMA_VERSION = "market_env_validation_v1"
MARKET_BREADTH_DAILY_LAST_PATH = RUNTIME_DIR / "market_breadth_daily_last.json"
MARKET_BREADTH_DAILY_HISTORY_DIR = RUNTIME_DIR / "market_breadth_daily_history"
SECTOR_ENV_VALIDATION_LAST_PATH = RUNTIME_DIR / "sector_env_validation_last.json"
FEATURE_SOURCE_VERSION = "market_env_daily_facts_model_features_v1"

_UP_ENVS = {"bull_market", "trend_up"}
_DOWN_ENVS = {"bear_market", "trend_down"}
_HIGH_VOL_ENVS = {"high_volatility", "volatile_sideways"}
_LOW_VOL_ENVS = {"low_volatility", "calm_sideways"}
_NEUTRAL_ENVS = {"neutral", "range_bound"}
MARKET_ENV_PROBABILITY_LABEL_ORDER: tuple[str, ...] = (
    "high_volatility",
    "low_volatility",
    "trend_up",
    "trend_down",
    "neutral",
)


@dataclass(frozen=True)
class ValidationConfig:
    future_horizons: tuple[int, ...] = (5, 10, 20)
    candidate_lookback_trade_days: tuple[int, ...] = (60, 120, 252)
    candidate_min_window_samples: int = 40
    low_confidence_threshold: float = 0.35
    calibration_bin_edges: tuple[float, ...] = (0.0, 0.2, 0.4, 0.6, 0.8, 1.000001)
    calibration_gap_tolerance: float = 0.10
    turn_tolerance_days: int = 5
    trend_short_ma: int = 20
    trend_mid_ma: int = 60
    trend_long_ma: int = 120
    trend_slope_days: int = 20
    volatility_window: int = 20
    volatility_rank_window: int = 120
    volatility_rank_min_periods: int = 60
    low_volatility_rank_cap: float = 0.20
    high_volatility_rank_floor: float = 0.80
    calm_return_abs_cap: float = 0.03
    recommendation_semantic_agreement_floor: float = 0.55
    recommendation_turn_capture_floor: float = 0.45
    recommendation_divergence_floor: float = 0.35



from types import FunctionType

from zservices.market_env import (
    validation_report_low_volatility as _validation_report_low_volatility,
    validation_report_market_env_core as _validation_report_market_env_core,
    validation_report_multi_index_axis as _validation_report_multi_index_axis,
    validation_report_multi_index_axis_boundary_helpers as _validation_report_multi_index_axis_boundary_helpers,
    validation_report_multi_index_axis_consensus_helpers as _validation_report_multi_index_axis_consensus_helpers,
    validation_report_multi_index_axis_contract_helpers as _validation_report_multi_index_axis_contract_helpers,
    validation_report_multi_index_axis_location_helpers as _validation_report_multi_index_axis_location_helpers,
    validation_report_multi_index_axis_review_helpers as _validation_report_multi_index_axis_review_helpers,
    validation_report_probability_boundary_helpers as _validation_report_probability_boundary_helpers,
    validation_report_probability_confidence as _validation_report_probability_confidence,
    validation_report_probability_confidence_migration_helpers as _validation_report_probability_confidence_migration_helpers,
    validation_report_probability_confidence_review_helpers as _validation_report_probability_confidence_review_helpers,
    validation_report_semantic as _validation_report_semantic,
    validation_report_utils as _validation_report_utils,
)


def _bind_service_export(function: FunctionType) -> FunctionType:
    rebound = FunctionType(
        function.__code__,
        globals(),
        function.__name__,
        function.__defaults__,
        function.__closure__,
    )
    rebound.__kwdefaults__ = function.__kwdefaults__
    rebound.__annotations__ = dict(function.__annotations__)
    rebound.__doc__ = function.__doc__
    rebound.__module__ = __name__
    return rebound


def _install_service_exports(*modules: Any) -> None:
    for module in modules:
        for name in module.SERVICE_EXPORT_NAMES:
            value = getattr(module, name)
            globals()[name] = _bind_service_export(value) if isinstance(value, FunctionType) else value


_install_service_exports(
    _validation_report_utils,
    _validation_report_semantic,
    _validation_report_low_volatility,
    _validation_report_probability_confidence,
    _validation_report_probability_confidence_review_helpers,
    _validation_report_probability_confidence_migration_helpers,
    _validation_report_probability_boundary_helpers,
    _validation_report_multi_index_axis,
    _validation_report_multi_index_axis_location_helpers,
    _validation_report_multi_index_axis_review_helpers,
    _validation_report_multi_index_axis_contract_helpers,
    _validation_report_multi_index_axis_boundary_helpers,
    _validation_report_multi_index_axis_consensus_helpers,
    _validation_report_market_env_core,
)


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _dict_list_or_empty(value: object) -> list[dict[str, Any]]:
    return [dict(item) for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _float_delta(left: object, right: object) -> float | None:
    left_value = _safe_float(left)
    right_value = _safe_float(right)
    if left_value is None or right_value is None:
        return None
    return float(right_value - left_value)


def _mean_float(values: list[float | None]) -> float | None:
    nums = [float(value) for value in values if value is not None]
    return float(np.mean(nums)) if nums else None


def _build_market_breadth_confirmation(
    *,
    market_breadth: dict[str, Any] | None,
    source_path: str | None,
) -> dict[str, Any]:
    if not isinstance(market_breadth, dict):
        return {
            "status": "missing",
            "reason": "market_breadth_daily_missing",
            "facts_only": True,
            "no_behavior_change": True,
            "usage_boundary": "market_env_validation_readonly_confirmation_only",
        }
    crosscheck = _dict_or_empty(market_breadth.get("market_state_crosscheck"))
    signal = str(crosscheck.get("signal") or "")
    risk_note = str(crosscheck.get("risk_note") or "")
    return {
        "status": str(crosscheck.get("status") or market_breadth.get("status") or ""),
        "as_of_date": str(market_breadth.get("as_of_date") or ""),
        "source_trade_date": str(market_breadth.get("source_trade_date") or ""),
        "source_path": str(source_path or ""),
        "breadth": market_breadth.get("breadth"),
        "health_state": str(market_breadth.get("health_state") or ""),
        "crosscheck_signal": signal,
        "risk_note": risk_note,
        "index_direction": str(crosscheck.get("index_direction") or ""),
        "sector_direction": str(crosscheck.get("sector_direction") or ""),
        "stock_direction": str(crosscheck.get("stock_direction") or ""),
        "market_env_direction_confirmed": signal in {"GREEN", "DOWN"},
        "market_env_direction_warning": signal in {"YELLOW", "RED", "DIVERGENT"},
        "facts_only": True,
        "no_behavior_change": bool(market_breadth.get("no_behavior_change", True))
        and bool(crosscheck.get("no_behavior_change", True)),
        "usage_boundary": "market_env_validation_readonly_confirmation_only",
        "must_not_read_as": [
            "market_env_model_feature",
            "market_env_active_pointer_change",
            "rl_observation_input",
            "trading_plan_cap_factor",
            "order_or_position_gate",
        ],
    }


def _build_index_minute_30m_validation_read(*, as_of_date: str) -> dict[str, Any]:
    """指数 30 分钟 facts 已退役；保留只读诊断壳，避免调用方误读为可用。"""
    if not str(as_of_date or "").strip():
        return {
            "status": "skipped",
            "reason": "as_of_date_missing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "no_behavior_change": True,
        }

    return {
        "review_version": "index_minute_30m_validation_read_v1",
        "status": "retired",
        "reason": "idx_mins_permission_unavailable_retired",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "no_behavior_change": True,
        "as_of_date": str(as_of_date),
        "source_status": "retired",
        "ready_count": 0,
        "required_count": 0,
        "coverage_ready": False,
        "sample_gate": {
            "minimum_trade_days": 60,
            "requires_all_4_indices": True,
            "current_read_is_latest_session_only": True,
            "ready_for_incremental_power_conclusion": False,
            "blocking_reason": "idx_mins_permission_unavailable_retired",
        },
        "latest_session_by_index": {},
        "current_incremental_signals": {
            "status": "retired",
            "retired_continuous_fields": [
                "late_session_return_30m",
                "afternoon_return_30m",
                "intraday_max_drawdown_30m",
                "close_location_30m",
                "cyb_vs_hs300_late_return_spread",
            ],
            "reason": "local_history_review_found_low_confidence_or_noisy_continuous_30m_facts",
            "allowed_future_shape": "sparse_high_confidence_binary_flags_with_coverage_and_precision_only",
        },
        "minimum_metric_definitions": [
            {
                "metric_id": "intraday_panic_flush_rebound_candidate_precision",
                "candidate_signal": "sparse_extreme_panic_flush_flag",
                "target": "broad_5d_rebound_ge_2pct",
                "baseline": "daily_market_env_or_risk_facts_only",
            },
            {
                "metric_id": "intraday_panic_flush_rebound_fixed_threshold_stability",
                "candidate_signal": "thresholds_frozen_on_2023_2024_and_evaluated_on_2025_2026",
                "target": "precision_ge_0_60_with_minimum_10_hits",
                "baseline": "daily_multi_index_read",
            },
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_model_feature",
            "market_env_active_profile_change",
            "rl_observation_input",
            "trading_plan_cap_factor",
            "team_gate_or_position_sizing_signal",
            "order_or_position_gate",
        ],
    }


def _resolve_scaler_source(model_version_id: str) -> str:
    model_version = str(model_version_id or "").strip()
    if not model_version:
        return "missing_model_version_id"
    model_path = Path("models/registry/models") / f"{model_version}.pkl"
    if not model_path.exists():
        return f"missing:{model_path.as_posix()}"
    try:
        with model_path.open("rb") as fh:
            state = pickle.load(fh)
    except (OSError, pickle.PickleError, TypeError, ValueError, AttributeError) as exc:
        return f"load_failed:{model_path.as_posix()}:{exc}"
    scaler = state.get("scaler") if isinstance(state, dict) else None
    if scaler is None:
        return f"missing_scaler:{model_path.as_posix()}"
    return model_path.as_posix()


def _build_feature_contract(
    *,
    pointer_payload: dict[str, Any],
    symbol_payload: dict[str, Any] | None = None,
    facts_frame: pd.DataFrame | None = None,
) -> dict[str, Any]:
    feature_profile = str(pointer_payload.get("model_feature_profile") or MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    feature_names = list(get_market_env_model_feature_names(profile=feature_profile))
    model_feature_count = int(pointer_payload.get("model_feature_count") or len(feature_names))
    model_version_id = str((symbol_payload or {}).get("model_version_id") or pointer_payload.get("model_version_id") or "")
    missing_feature_names: list[str] = []
    feature_columns_present_count: int | None = None
    feature_columns_ready: bool | None = None
    if facts_frame is not None:
        facts_columns = {str(col) for col in facts_frame.columns}
        missing_feature_names = [str(name) for name in feature_names if str(name) not in facts_columns]
        feature_columns_present_count = int(len(feature_names) - len(missing_feature_names))
        feature_columns_ready = not missing_feature_names

    return {
        "feature_profile": feature_profile,
        "feature_names": feature_names,
        "model_feature_count": model_feature_count,
        "model_version_id": model_version_id,
        "scaler_source": _resolve_scaler_source(model_version_id),
        "feature_source_version": FEATURE_SOURCE_VERSION,
        "feature_columns_ready": feature_columns_ready,
        "feature_columns_present_count": feature_columns_present_count,
        "missing_feature_names": missing_feature_names,
    }


def _rolling_last_rank_pct(series: pd.Series, *, window: int, min_periods: int) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    out = np.full(len(values), np.nan, dtype=float)
    for idx, value in enumerate(values):
        if not math.isfinite(value):
            continue
        start = max(0, idx - int(window) + 1)
        window_values = values[start : idx + 1]
        valid = window_values[np.isfinite(window_values)]
        if valid.size < int(min_periods):
            continue
        out[idx] = float(np.sum(valid <= value) / float(valid.size))
    return pd.Series(out, index=series.index)


def _compute_forward_stats(close: pd.Series, *, horizons: tuple[int, ...]) -> pd.DataFrame:
    close_values = pd.to_numeric(close, errors="coerce").to_numpy(dtype=float)
    out: dict[str, list[float | None]] = {}
    for horizon in horizons:
        returns: list[float | None] = []
        max_drawdowns: list[float | None] = []
        volatilities: list[float | None] = []
        for idx, base in enumerate(close_values):
            end_idx = idx + int(horizon)
            if not math.isfinite(base) or end_idx >= len(close_values):
                returns.append(np.nan)
                max_drawdowns.append(np.nan)
                volatilities.append(np.nan)
                continue
            path = close_values[idx : end_idx + 1]
            if np.any(~np.isfinite(path)):
                returns.append(np.nan)
                max_drawdowns.append(np.nan)
                volatilities.append(np.nan)
                continue
            future = path[1:]
            total_return = float(future[-1] / base - 1.0)
            running_max = np.maximum.accumulate(path)
            drawdown = np.min(path / running_max - 1.0)
            ret_series = pd.Series(path).pct_change(fill_method=None).dropna()
            future_vol = float(ret_series.std(ddof=0) * np.sqrt(252.0)) if not ret_series.empty else 0.0
            returns.append(total_return)
            max_drawdowns.append(float(drawdown))
            volatilities.append(future_vol)
        out[f"future_{int(horizon)}d_return"] = returns
        out[f"future_{int(horizon)}d_max_drawdown"] = max_drawdowns
        out[f"future_{int(horizon)}d_volatility"] = volatilities
    return pd.DataFrame(out)


def _top_mismatches(predicted: pd.Series, proxy: pd.Series, *, limit: int = 5) -> list[dict[str, Any]]:
    subset = pd.DataFrame({"predicted": predicted, "proxy": proxy})
    subset = subset[(subset["predicted"] != subset["proxy"]) & subset["proxy"].notna()]
    if subset.empty:
        return []
    counts = (
        subset.groupby(["predicted", "proxy"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        .head(limit)
    )
    return [
        {
            "predicted": str(row["predicted"]),
            "proxy": str(row["proxy"]),
            "count": int(row["count"]),
        }
        for _, row in counts.iterrows()
    ]


def _detect_actual_turn_dates(frame: pd.DataFrame, config: ValidationConfig) -> list[pd.Timestamp]:
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma_short = close.rolling(config.trend_short_ma, min_periods=config.trend_short_ma).mean()
    ma_mid = close.rolling(config.trend_mid_ma, min_periods=config.trend_mid_ma).mean()
    diff = ma_short - ma_mid
    sign = np.sign(diff.to_numpy(dtype=float))
    dates: list[pd.Timestamp] = []
    prev_sign = 0
    for idx, current_sign in enumerate(sign):
        if not math.isfinite(current_sign) or current_sign == 0:
            continue
        current_sign = int(np.sign(current_sign))
        if prev_sign != 0 and current_sign != prev_sign:
            dates.append(pd.Timestamp(frame["trade_date"].iloc[idx]).normalize())
        prev_sign = current_sign
    return dates


def _detect_predicted_turn_dates(frame: pd.DataFrame) -> list[pd.Timestamp]:
    labels = _current_env_label_series(frame)
    env_signs = [
        _normalize_trend_sign(
            env,
            frame["market_trend_direction"].iloc[idx] if "market_trend_direction" in frame.columns else None,
        )
        for idx, env in enumerate(labels.tolist())
    ]
    dates: list[pd.Timestamp] = []
    prev_sign = 0
    for idx, current_sign in enumerate(env_signs):
        if current_sign == 0:
            continue
        if prev_sign != 0 and current_sign != prev_sign:
            dates.append(pd.Timestamp(frame["trade_date"].iloc[idx]).normalize())
        prev_sign = current_sign
    return dates


def _detect_candidate_label_turn_dates(frame: pd.DataFrame, labels: pd.Series) -> list[pd.Timestamp]:
    env_signs = [_normalize_trend_sign(_normalize_candidate_semantic_label(env), None) for env in labels.tolist()]
    dates: list[pd.Timestamp] = []
    prev_sign = 0
    for idx, current_sign in enumerate(env_signs):
        if current_sign == 0:
            continue
        if prev_sign != 0 and current_sign != prev_sign:
            dates.append(pd.Timestamp(frame["trade_date"].iloc[idx]).normalize())
        prev_sign = current_sign
    return dates


def _evaluate_turn_points(
    actual_dates: list[pd.Timestamp],
    predicted_dates: list[pd.Timestamp],
    *,
    tolerance_days: int,
) -> dict[str, Any]:
    actual = [pd.Timestamp(x).normalize() for x in actual_dates]
    predicted = [pd.Timestamp(x).normalize() for x in predicted_dates]
    matched_actual: set[int] = set()
    matched_predicted: set[int] = set()
    tolerance = pd.Timedelta(days=int(tolerance_days))

    for pred_idx, pred_date in enumerate(predicted):
        best_actual_idx: int | None = None
        best_delta: pd.Timedelta | None = None
        for actual_idx, actual_date in enumerate(actual):
            if actual_idx in matched_actual:
                continue
            delta = abs(actual_date - pred_date)
            if delta <= tolerance and (best_delta is None or delta < best_delta):
                best_delta = delta
                best_actual_idx = actual_idx
        if best_actual_idx is not None:
            matched_actual.add(best_actual_idx)
            matched_predicted.add(pred_idx)

    captured_count = int(len(matched_actual))
    actual_count = int(len(actual))
    predicted_count = int(len(predicted))
    false_positive_count = int(max(predicted_count - len(matched_predicted), 0))
    missed_count = int(max(actual_count - captured_count, 0))
    missed_samples: list[dict[str, Any]] = []
    for actual_idx, actual_date in enumerate(actual):
        if actual_idx in matched_actual:
            continue
        nearest_predicted: pd.Timestamp | None = None
        nearest_delta_days: int | None = None
        if predicted:
            for pred_date in predicted:
                if nearest_predicted is None:
                    nearest_predicted = pred_date
                    continue
                if abs(pred_date - actual_date) < abs(nearest_predicted - actual_date):
                    nearest_predicted = pred_date
            nearest_delta_days = int(abs(nearest_predicted - actual_date).days)
        missed_samples.append(
            {
                "actual_turn_date": str(actual_date.date()),
                "nearest_predicted_turn_date": (
                    str(nearest_predicted.date()) if nearest_predicted is not None else None
                ),
                "nearest_delta_days": nearest_delta_days,
            }
        )
    return {
        "actual_count": actual_count,
        "predicted_count": predicted_count,
        "captured_count": captured_count,
        "missed_count": missed_count,
        "false_positive_count": false_positive_count,
        "capture_rate": float(captured_count / actual_count) if actual_count > 0 else None,
        "false_positive_rate": float(false_positive_count / predicted_count) if predicted_count > 0 else None,
        "tolerance_days": int(tolerance_days),
        "actual_dates_sample": [str(x.date()) for x in actual[:10]],
        "predicted_dates_sample": [str(x.date()) for x in predicted[:10]],
        "missed_turn_samples": missed_samples[:10],
    }


def _build_turning_delta(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    left_turning = _dict_or_empty(left.get("turning_points"))
    right_turning = _dict_or_empty(right.get("turning_points"))
    left_missed_samples = _dict_list_or_empty(left_turning.get("missed_turn_samples"))
    right_missed_samples = _dict_list_or_empty(right_turning.get("missed_turn_samples"))
    left_missed_dates = {
        str(item.get("actual_turn_date") or "")
        for item in left_missed_samples
        if isinstance(item, dict) and item.get("actual_turn_date")
    }
    right_missed_dates = {
        str(item.get("actual_turn_date") or "")
        for item in right_missed_samples
        if isinstance(item, dict) and item.get("actual_turn_date")
    }
    return {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "left_candidate_id": left.get("candidate_id"),
        "right_candidate_id": right.get("candidate_id"),
        "meaning": "right_minus_left; positive missed_count_delta means smoothing lost extra actual turns",
        "capture_rate_delta": _float_delta(left_turning.get("capture_rate"), right_turning.get("capture_rate")),
        "captured_count_delta": int((right_turning.get("captured_count") or 0) - (left_turning.get("captured_count") or 0)),
        "missed_count_delta": int((right_turning.get("missed_count") or 0) - (left_turning.get("missed_count") or 0)),
        "predicted_count_delta": int(
            (right_turning.get("predicted_count") or 0) - (left_turning.get("predicted_count") or 0)
        ),
        "false_positive_rate_delta": _float_delta(
            left_turning.get("false_positive_rate"),
            right_turning.get("false_positive_rate"),
        ),
        "newly_missed_turn_samples": [
            item
            for item in right_missed_samples
            if isinstance(item, dict) and str(item.get("actual_turn_date") or "") not in left_missed_dates
        ][:10],
        "newly_recovered_turn_samples": [
            item
            for item in left_missed_samples
            if isinstance(item, dict) and str(item.get("actual_turn_date") or "") not in right_missed_dates
        ][:10],
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _compute_run_lengths(values: pd.Series) -> list[int]:
    if values.empty:
        return []
    runs: list[int] = []
    last_value = object()
    current_run = 0
    for value in values.tolist():
        if value == last_value:
            current_run += 1
            continue
        if current_run > 0:
            runs.append(current_run)
        last_value = value
        current_run = 1
    if current_run > 0:
        runs.append(current_run)
    return runs


def _summarize_run_lengths(values: pd.Series) -> dict[str, Any]:
    runs = _compute_run_lengths(values)
    if not runs:
        return {
            "run_count": 0,
            "avg_run_length_days": None,
            "median_run_length_days": None,
            "short_run_le_2d_rate": None,
            "max_run_length_days": None,
        }
    return {
        "run_count": int(len(runs)),
        "avg_run_length_days": float(np.mean(runs)),
        "median_run_length_days": float(np.median(runs)),
        "short_run_le_2d_rate": float(sum(1 for run in runs if run <= 2) / len(runs)),
        "max_run_length_days": int(max(runs)),
    }


def _compute_flip_rate(values: pd.Series) -> float | None:
    if len(values) <= 1:
        return None
    return float((values != values.shift(1)).iloc[1:].mean())


def _trailing_majority_smooth(values: pd.Series, *, window: int = 3) -> pd.Series:
    labels = [str(value) for value in values.tolist()]
    smoothed: list[str] = []
    for idx, label in enumerate(labels):
        start = max(0, idx - int(window) + 1)
        trailing = labels[start : idx + 1]
        counts = {item: trailing.count(item) for item in set(trailing)}
        best_count = max(counts.values()) if counts else 0
        winners = [item for item, count in counts.items() if count == best_count]
        if len(winners) == 1 and best_count >= 2:
            smoothed.append(str(winners[0]))
        else:
            smoothed.append(label)
    return pd.Series(smoothed, index=values.index, dtype="object")


def _is_trend_turn_risk(labels: pd.Series) -> pd.Series:
    normalized = labels.map(_normalize_candidate_semantic_label)
    signs = pd.Series(
        [_normalize_trend_sign(str(label), None) for label in normalized.tolist()],
        index=labels.index,
        dtype="int64",
    )
    previous = signs.shift(1).fillna(0).astype("int64")
    return (signs != previous) & ((signs != 0) | (previous != 0))


def _numeric_abs_change_exceeds(frame: pd.DataFrame, column: str, threshold: float) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(False, index=frame.index, dtype="bool")
    values = pd.to_numeric(frame[column], errors="coerce")
    return values.diff().abs().ge(float(threshold)).fillna(False)


def _is_60d_position_switch_risk(frame: pd.DataFrame) -> pd.Series:
    if "drawdown_from_60d_high" not in frame.columns or "rally_from_60d_low" not in frame.columns:
        return pd.Series(False, index=frame.index, dtype="bool")
    drawdown = pd.to_numeric(frame["drawdown_from_60d_high"], errors="coerce")
    rally = pd.to_numeric(frame["rally_from_60d_low"], errors="coerce")
    near_high = drawdown.ge(-0.03)
    near_low = rally.le(0.03)
    previous_near_high = near_high.shift(1, fill_value=False).astype("bool")
    previous_near_low = near_low.shift(1, fill_value=False).astype("bool")
    edge_switch = (near_high & previous_near_low) | (near_low & previous_near_high)
    fast_distance_change = drawdown.diff().abs().ge(0.08) | rally.diff().abs().ge(0.08)
    return (edge_switch | fast_distance_change).fillna(False)


def _turn_guard_mask(frame: pd.DataFrame, labels: pd.Series, config: ValidationConfig) -> tuple[pd.Series, dict[str, Any]]:
    trend_direction_change = _is_trend_turn_risk(labels)
    rsi_shock = _numeric_abs_change_exceeds(frame, "rsi_5d_change", 12.0)
    position_switch = _is_60d_position_switch_risk(frame)
    low_confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").lt(float(config.low_confidence_threshold)).fillna(False)
        if "market_env_confidence" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    volatility_state_change = (
        frame["market_volatility_state"].astype(str).ne(frame["market_volatility_state"].astype(str).shift(1)).fillna(False)
        if "market_volatility_state" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    turn_context = trend_direction_change | rsi_shock | position_switch | volatility_state_change
    low_confidence_turn_context = low_confidence & turn_context
    guard_mask = turn_context
    return guard_mask.astype("bool"), {
        "trend_direction_change_count": int(trend_direction_change.sum()),
        "rsi_shock_count": int(rsi_shock.sum()),
        "sixty_day_position_switch_count": int(position_switch.sum()),
        "low_confidence_count": int(low_confidence.sum()),
        "low_confidence_turn_context_count": int(low_confidence_turn_context.sum()),
        "volatility_state_change_count": int(volatility_state_change.sum()),
        "guarded_sample_count": int(guard_mask.sum()),
        "guarded_sample_rate": float(guard_mask.mean()) if len(guard_mask) else None,
        "rsi_abs_change_threshold": 12.0,
        "sixty_day_near_high_drawdown_floor": -0.03,
        "sixty_day_near_low_rally_cap": 0.03,
        "sixty_day_fast_distance_change_threshold": 0.08,
        "low_confidence_threshold": float(config.low_confidence_threshold),
    }


def _turn_guarded_trailing_majority_smooth(
    frame: pd.DataFrame,
    values: pd.Series,
    *,
    config: ValidationConfig,
    window: int = 3,
    base_candidate: str = "low_volatility_boundary_expression_readonly",
) -> tuple[pd.Series, dict[str, Any]]:
    smoothed = _trailing_majority_smooth(values, window=window)
    guard_mask, guard_summary = _turn_guard_mask(frame, values, config)
    guarded = smoothed.copy()
    guarded.loc[guard_mask] = values.loc[guard_mask]
    guard_summary.update(
        {
            "method": "trailing_3_day_majority_with_turn_guard_without_lookahead",
            "base_candidate": str(base_candidate),
            "changed_label_count": int((guarded != values).sum()),
            "changed_label_rate": float((guarded != values).mean()) if len(values) else None,
            "prevented_smoothing_count": int(((smoothed != values) & guard_mask).sum()),
        }
    )
    return guarded.astype("object"), guard_summary


def _distribution(series: pd.Series, *, limit: int = 8) -> dict[str, int]:
    if series.empty:
        return {}
    counts = series.astype(str).replace({"nan": "unknown"}).value_counts(dropna=False).head(limit)
    return {str(key): int(value) for key, value in counts.to_dict().items()}


def _rate_level(value: float | None) -> str:
    if value is None:
        return "unknown"
    if value >= 0.80:
        return "severe"
    if value >= 0.55:
        return "high"
    if value >= 0.35:
        return "medium"
    return "low"


def _short_run_context_mask(labels: pd.Series, *, max_run_length: int = 2) -> pd.Series:
    if labels.empty:
        return pd.Series(False, index=labels.index, dtype=bool)
    out = pd.Series(False, index=labels.index, dtype=bool)
    values = labels.tolist()
    start = 0
    for idx in range(1, len(values) + 1):
        if idx < len(values) and values[idx] == values[start]:
            continue
        if idx - start <= int(max_run_length):
            out.iloc[start:idx] = True
        start = idx
    return out


def _build_high_position_medium_neutral_detail(
    *,
    group: pd.DataFrame,
    medium_mask: pd.Series,
    near_high: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
    rsi_move: pd.Series,
) -> dict[str, Any]:
    sample_count = int(len(group))
    high_position_medium = medium_mask & near_high
    high_position_medium_count = int(high_position_medium.sum())
    if high_position_medium_count <= 0:
        return {
            "status": "not_enough_high_position_medium_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "high_position_medium_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_high_position_medium": {},
            "candidate_expression_counts": {},
            "dominant_high_position_read": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    low_confidence_high_position = high_position_medium & low_confidence
    turn_risk_high_position = high_position_medium & turn_context
    rsi_move_high_position = high_position_medium & rsi_move
    low_confidence_high_position_detail = _build_low_confidence_high_position_detail(
        group=group,
        low_confidence_high_position=low_confidence_high_position,
        turn_context=turn_context,
        short_run_context=short_run_context,
        rsi_move=rsi_move,
    )
    calm_high_position = (
        high_position_medium
        & ~low_confidence
        & ~turn_context
        & ~short_run_context
        & ~rsi_move
    )
    breakdown_counts = {
        "high_position_medium_with_low_confidence": int(low_confidence_high_position.sum()),
        "high_position_medium_with_turn_context": int(turn_risk_high_position.sum()),
        "high_position_medium_with_short_run_context": int(
            (high_position_medium & short_run_context).sum()
        ),
        "high_position_medium_with_rsi_move": int(rsi_move_high_position.sum()),
        "high_position_medium_with_low_confidence_and_rsi_move": int(
            (high_position_medium & low_confidence & rsi_move).sum()
        ),
        "high_position_medium_with_low_confidence_and_turn_context": int(
            (high_position_medium & low_confidence & turn_context).sum()
        ),
        "isolated_high_position_medium_without_low_confidence_turn_short_or_rsi": int(
            calm_high_position.sum()
        ),
    }
    candidate_expression_counts = {
        "low_confidence_high_position_boundary": int(low_confidence_high_position.sum()),
        "high_position_turn_risk_neutral": int(turn_risk_high_position.sum()),
        "high_position_rsi_move_neutral_boundary": int(rsi_move_high_position.sum()),
        "high_position_calm_neutral": int(calm_high_position.sum()),
    }
    dominant_high_position_read = max(
        candidate_expression_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    high_position_group = group.loc[high_position_medium]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "high_position_medium_count": high_position_medium_count,
        "drawdown_from_60d_high_floor": -0.03,
        "rsi_abs_move_threshold": 8.0,
        "market_env_confidence_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "market_env_confidence",
        ),
        "drawdown_from_60d_high_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "drawdown_from_60d_high",
        ),
        "rsi_5d_change_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "rsi_5d_change",
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_high_position_medium": {
            key: float(value / high_position_medium_count) for key, value in breakdown_counts.items()
        },
        "low_confidence_high_position_detail": low_confidence_high_position_detail,
        "candidate_expression_counts": candidate_expression_counts,
        "candidate_expression_rates_within_high_position_medium": {
            key: float(value / high_position_medium_count)
            for key, value in candidate_expression_counts.items()
        },
        "dominant_high_position_read": dominant_high_position_read,
        "business_question": "60日高位附近的 medium 波动 neutral 为什么被 low_volatility 吸收。",
        "human_read": (
            "高位 medium neutral 子画像：判断它更像低置信高位边界、变盘前震荡、"
            "RSI 变化边界，还是单纯高位平静中性。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_high_position_medium_neutral_detail(
    merged_counts: dict[str, int],
    *,
    merged_expression_counts: dict[str, int],
    low_confidence_high_position_detail: dict[str, Any] | None,
    high_position_medium_count: int,
    weighted_high_position_confidence_sum: float,
    weighted_high_position_confidence_weight: int,
    sample_count: int,
) -> dict[str, Any] | None:
    if not merged_counts and high_position_medium_count <= 0:
        return None
    dominant_high_position_read = (
        max(merged_expression_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if merged_expression_counts
        else None
    )
    sorted_counts = dict(sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0])))
    sorted_expression_counts = dict(
        sorted(merged_expression_counts.items(), key=lambda item: (-int(item[1]), item[0]))
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "high_position_medium_count": int(high_position_medium_count),
        "market_env_confidence_mean_within_high_position_medium": (
            float(weighted_high_position_confidence_sum / weighted_high_position_confidence_weight)
            if weighted_high_position_confidence_weight > 0
            else None
        ),
        "breakdown_counts": sorted_counts,
        "breakdown_rates_within_high_position_medium": {
            key: (float(value / high_position_medium_count) if high_position_medium_count > 0 else None)
            for key, value in sorted_counts.items()
        },
        "candidate_expression_counts": sorted_expression_counts,
        "candidate_expression_rates_within_high_position_medium": {
            key: (float(value / high_position_medium_count) if high_position_medium_count > 0 else None)
            for key, value in sorted_expression_counts.items()
        },
        "low_confidence_high_position_detail": low_confidence_high_position_detail,
        "dominant_high_position_read": dominant_high_position_read,
        "human_read": "跨指数高位 medium neutral 子画像：判断高位附近样本主要叠加低置信、RSI 变化还是转折风险。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _median_if_present(frame: pd.DataFrame, column: str) -> float | None:
    if column not in frame.columns:
        return None
    values = pd.to_numeric(frame[column], errors="coerce").dropna()
    return float(values.median()) if not values.empty else None


def _numeric_profile_delta(
    *,
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    keys: tuple[str, ...],
) -> dict[str, Any]:
    if not isinstance(left, dict) or not isinstance(right, dict):
        return {}
    out: dict[str, Any] = {}
    for key in keys:
        left_value = _safe_float(left.get(key))
        right_value = _safe_float(right.get(key))
        out[key] = {
            "left": left_value,
            "right": right_value,
            "delta_left_minus_right": (
                float(left_value - right_value) if left_value is not None and right_value is not None else None
            ),
        }
    return out


def _summarize_future_by_label(
    frame: pd.DataFrame,
    labels: pd.Series,
    horizons: tuple[int, ...],
) -> dict[str, Any]:
    labeled = frame.copy()
    labeled["candidate_environment"] = labels.reindex(frame.index).astype("object")
    out: dict[str, Any] = {}
    for env, group in labeled.groupby("candidate_environment", dropna=False):
        summary: dict[str, Any] = {"count": int(len(group))}
        for horizon in horizons:
            ret_col = f"future_{int(horizon)}d_return"
            dd_col = f"future_{int(horizon)}d_max_drawdown"
            vol_col = f"future_{int(horizon)}d_volatility"
            ret = pd.to_numeric(group[ret_col], errors="coerce").dropna()
            dd = pd.to_numeric(group[dd_col], errors="coerce").dropna()
            vol = pd.to_numeric(group[vol_col], errors="coerce").dropna()
            summary[f"future_{int(horizon)}d_return_mean"] = float(ret.mean()) if not ret.empty else None
            summary[f"future_{int(horizon)}d_return_median"] = float(ret.median()) if not ret.empty else None
            summary[f"future_{int(horizon)}d_max_drawdown_mean"] = float(dd.mean()) if not dd.empty else None
            summary[f"future_{int(horizon)}d_volatility_mean"] = float(vol.mean()) if not vol.empty else None
        out[str(env)] = summary
    return out


def _summarize_label_candidate(
    *,
    candidate_id: str,
    label_source: str,
    labels: pd.Series,
    proxy: pd.Series,
    frame: pd.DataFrame,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    normalized = labels.map(_normalize_candidate_semantic_label)
    semantic_rate = float((normalized == proxy).mean()) if len(frame) else None
    run_summary = _summarize_run_lengths(normalized)
    low_vol_mask = normalized == "low_volatility"
    low_vol_count = int(low_vol_mask.sum())
    candidate_frame = frame.copy()
    candidate_frame["market_environment"] = normalized.reindex(frame.index).astype("object")
    predicted_turn_dates = _detect_candidate_label_turn_dates(candidate_frame, normalized)
    return {
        "candidate_id": str(candidate_id),
        "label_source": str(label_source),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "usage_boundary": "market_env_label_candidate_readonly_diagnostic",
        "sample_count": int(len(frame)),
        "semantic_agreement_rate": semantic_rate,
        "flip_rate": _compute_flip_rate(normalized),
        "low_volatility_absorption_mismatch_rate": (
            float((proxy[low_vol_mask] != "low_volatility").mean()) if low_vol_count > 0 else None
        ),
        "run_lengths": run_summary,
        "turning_points": _evaluate_turn_points(
            actual_turn_dates,
            predicted_turn_dates,
            tolerance_days=config.turn_tolerance_days,
        ),
        "low_confidence_boundary_review": _summarize_low_confidence(
            candidate_frame,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "future_performance_by_environment": _summarize_future_by_label(frame, normalized, horizons),
        "candidate_expression_distribution": _distribution(labels),
        "must_not_read_as": [
            "market_env_primary_state_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "order_or_position_change",
            "team_gate_decision_change",
        ],
    }


def _build_weak_supervision_label_candidate_review(
    *,
    frame: pd.DataFrame,
    proxy: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    candidate = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_readonly",
        label_source="semantic_proxy_environment_trailing_kline_rules",
        labels=proxy,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    current = (
        frame["probability_top1_label"].map(_normalize_env_label)
        if "probability_top1_label" in frame.columns
        else pd.Series("unknown", index=frame.index, dtype=object)
    )
    normalized_proxy = proxy.map(_normalize_candidate_semantic_label)
    agreement = float((current == normalized_proxy).mean()) if len(frame) else None
    mismatch = current != normalized_proxy
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "candidate_id": "first_principles_kline_weak_label_readonly",
        "candidate_version": "market_env_weak_supervision_kline_rules_v1",
        "business_question": "如果未来重建 MarketEnv 标签，能否先用无前视长期K线规则生成更稳定、可解释的弱监督目标。",
        "label_source": "semantic_proxy_environment_trailing_kline_rules",
        "probability_top1_label_agreement_rate": agreement,
        "probability_top1_label_mismatch_rate": float(mismatch.mean()) if len(frame) else None,
        "probability_top1_label_top_mismatches": _top_mismatches(current, normalized_proxy),
        "candidate_summary": candidate,
        "training_alignment_check": {
            "status": "candidate_only_not_training_input",
            "train_target": "not_changed",
            "formal_eval_target": "not_changed",
            "business_goal": "more_stable_market_stage_facts_before_any_rl_or_trading_use",
            "main_alignment_risk": (
                "若未来训练仍学旧聚类标签、正式验证却按弱监督阶段考核，会出现训练目标和业务目标不一致。"
            ),
        },
        "design_rules": [
            "只用当日及过去K线事实，不使用未来收益生成当天标签。",
            "趋势、波动、低波、震荡先分轴定义，再合成候选阶段。",
            "未来收益、回撤、波动只用于事后验证分层价值，不反向生成标签。",
            "低置信和转折附近只能降低可用性，不能直接变成买入或加仓规则。",
        ],
        "promotion_requirements": [
            "跨指数语义一致率、转折捕获、短状态段比例必须稳定优于当前标签。",
            "高置信样本的正确性必须高于低置信样本。",
            "候选标签进入训练前必须有版本、manifest、latest/history、失败回退和消费者边界。",
            "不得直接接入 RL observation、reward、action、label、订单、仓位或 Team Gate。",
        ],
        "human_read": (
            "这是未来重建标签的只读样板：先用可解释K线事实定义市场阶段，再验证它是否稳定；"
            "不是把这个候选今天就换成正式标签。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _candidate_metric_delta(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    left_runs = _dict_or_empty(left.get("run_lengths"))
    right_runs = _dict_or_empty(right.get("run_lengths"))
    return {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "left_candidate_id": left.get("candidate_id"),
        "right_candidate_id": right.get("candidate_id"),
        "meaning": "right_minus_left; semantic_agreement higher is better, flip/short_run lower is usually more stable.",
        "semantic_agreement_rate_delta": _float_delta(
            left.get("semantic_agreement_rate"),
            right.get("semantic_agreement_rate"),
        ),
        "flip_rate_delta": _float_delta(left.get("flip_rate"), right.get("flip_rate")),
        "short_run_le_2d_rate_delta": _float_delta(
            left_runs.get("short_run_le_2d_rate"),
            right_runs.get("short_run_le_2d_rate"),
        ),
        "low_volatility_absorption_mismatch_rate_delta": _float_delta(
            left.get("low_volatility_absorption_mismatch_rate"),
            right.get("low_volatility_absorption_mismatch_rate"),
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_candidate_comparison_rows(
    *,
    frame: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    smoothed: pd.Series,
    low_vol_remapped: pd.Series,
    low_vol_boundary_expression: pd.Series,
    low_vol_boundary_expression_smoothed: pd.Series,
    low_vol_boundary_expression_turn_guarded: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> list[dict[str, Any]]:
    current_summary = _summarize_label_candidate(
        candidate_id="current_market_env_label",
        label_source="probability_top1_label",
        labels=predicted,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    probability_top1_summary = {
        **current_summary,
        "candidate_id": "probability_top1_label_current_readonly",
        "label_source": "probability_top1_label",
        "legacy_compatibility_alias": "current_market_env_label",
    }
    return [
        probability_top1_summary,
        current_summary,
        _summarize_label_candidate(
            candidate_id="trailing_3_day_majority_without_lookahead",
            label_source="candidate_smoothing",
            labels=smoothed,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_proxy_remap_readonly",
            label_source="diagnostic_semantic_proxy_remap",
            labels=low_vol_remapped,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_readonly",
            label_source="diagnostic_boundary_expression_candidate",
            labels=low_vol_boundary_expression,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_trailing_3d_readonly",
            label_source="diagnostic_boundary_expression_trailing_3d_candidate",
            labels=low_vol_boundary_expression_smoothed,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_turn_guarded_smoothing_readonly",
            label_source="diagnostic_boundary_expression_turn_guarded_smoothing_candidate",
            labels=low_vol_boundary_expression_turn_guarded,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
    ]


def _build_candidate_window_comparison(
    *,
    merged: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    smoothed: pd.Series,
    low_vol_remapped: pd.Series,
    low_vol_boundary_expression: pd.Series,
    low_vol_boundary_expression_smoothed: pd.Series,
    low_vol_boundary_expression_turn_guarded: pd.Series,
    config: ValidationConfig,
) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    total = int(len(merged))
    for lookback in config.candidate_lookback_trade_days:
        window_size = int(lookback)
        if window_size <= 0 or total < max(window_size, int(config.candidate_min_window_samples)):
            continue
        start = total - window_size
        frame_window = merged.iloc[start:].copy()
        predicted_window = predicted.iloc[start:]
        proxy_window = proxy.iloc[start:]
        smoothed_window = smoothed.iloc[start:]
        remapped_window = low_vol_remapped.iloc[start:]
        boundary_window = low_vol_boundary_expression.iloc[start:]
        boundary_smoothed_window = low_vol_boundary_expression_smoothed.iloc[start:]
        boundary_turn_guarded_window = low_vol_boundary_expression_turn_guarded.iloc[start:]
        actual_turn_dates = _detect_actual_turn_dates(frame_window, config)
        current_summary = _summarize_label_candidate(
            candidate_id="current_market_env_label",
            label_source="probability_top1_label",
            labels=predicted_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        probability_top1_summary = {
            **current_summary,
            "candidate_id": "probability_top1_label_current_readonly",
            "label_source": "probability_top1_label",
            "legacy_compatibility_alias": "current_market_env_label",
        }
        smoothed_summary = _summarize_label_candidate(
            candidate_id="trailing_3_day_majority_without_lookahead",
            label_source="candidate_smoothing",
            labels=smoothed_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        remapped_summary = _summarize_label_candidate(
            candidate_id="low_volatility_proxy_remap_readonly",
            label_source="diagnostic_semantic_proxy_remap",
            labels=remapped_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        boundary_summary = _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_readonly",
            label_source="diagnostic_boundary_expression_candidate",
            labels=boundary_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        boundary_smoothed_summary = _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_trailing_3d_readonly",
            label_source="diagnostic_boundary_expression_trailing_3d_candidate",
            labels=boundary_smoothed_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        boundary_turn_guarded_summary = _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_turn_guarded_smoothing_readonly",
            label_source="diagnostic_boundary_expression_turn_guarded_smoothing_candidate",
            labels=boundary_turn_guarded_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        current_flip = _safe_float(current_summary.get("flip_rate"))
        smoothed_flip = _safe_float(smoothed_summary.get("flip_rate"))
        current_short = _safe_float((current_summary.get("run_lengths") or {}).get("short_run_le_2d_rate"))
        smoothed_short = _safe_float((smoothed_summary.get("run_lengths") or {}).get("short_run_le_2d_rate"))
        current_semantic = _safe_float(current_summary.get("semantic_agreement_rate"))
        smoothed_semantic = _safe_float(smoothed_summary.get("semantic_agreement_rate"))
        boundary_semantic = _safe_float(boundary_summary.get("semantic_agreement_rate"))
        boundary_smoothed_semantic = _safe_float(boundary_smoothed_summary.get("semantic_agreement_rate"))
        boundary_flip = _safe_float(boundary_summary.get("flip_rate"))
        boundary_smoothed_flip = _safe_float(boundary_smoothed_summary.get("flip_rate"))
        boundary_short = _safe_float((boundary_summary.get("run_lengths") or {}).get("short_run_le_2d_rate"))
        boundary_smoothed_short = _safe_float(
            (boundary_smoothed_summary.get("run_lengths") or {}).get("short_run_le_2d_rate")
        )
        boundary_low_vol_mismatch = _safe_float(boundary_summary.get("low_volatility_absorption_mismatch_rate"))
        boundary_smoothed_low_vol_mismatch = _safe_float(
            boundary_smoothed_summary.get("low_volatility_absorption_mismatch_rate")
        )
        boundary_turn_guarded_semantic = _safe_float(boundary_turn_guarded_summary.get("semantic_agreement_rate"))
        boundary_turn_guarded_flip = _safe_float(boundary_turn_guarded_summary.get("flip_rate"))
        boundary_turn_guarded_short = _safe_float(
            (boundary_turn_guarded_summary.get("run_lengths") or {}).get("short_run_le_2d_rate")
        )
        boundary_turn_guarded_low_vol_mismatch = _safe_float(
            boundary_turn_guarded_summary.get("low_volatility_absorption_mismatch_rate")
        )
        windows.append(
            {
                "lookback_trade_days": window_size,
                "sample_count": int(len(frame_window)),
                "trade_date_min": str(pd.Timestamp(frame_window["trade_date"].min()).date()),
                "trade_date_max": str(pd.Timestamp(frame_window["trade_date"].max()).date()),
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "smoothing_delta_vs_current": {
                    "semantic_agreement_delta": (
                        float(smoothed_semantic - current_semantic)
                        if smoothed_semantic is not None and current_semantic is not None
                        else None
                    ),
                    "flip_rate_delta": (
                        float(smoothed_flip - current_flip)
                        if smoothed_flip is not None and current_flip is not None
                        else None
                    ),
                    "short_run_le_2d_rate_delta": (
                        float(smoothed_short - current_short)
                        if smoothed_short is not None and current_short is not None
                        else None
                    ),
                },
                "boundary_expression_trailing_3d_delta_vs_boundary_expression": {
                    "semantic_agreement_delta": (
                        float(boundary_smoothed_semantic - boundary_semantic)
                        if boundary_smoothed_semantic is not None and boundary_semantic is not None
                        else None
                    ),
                    "flip_rate_delta": (
                        float(boundary_smoothed_flip - boundary_flip)
                        if boundary_smoothed_flip is not None and boundary_flip is not None
                        else None
                    ),
                    "short_run_le_2d_rate_delta": (
                        float(boundary_smoothed_short - boundary_short)
                        if boundary_smoothed_short is not None and boundary_short is not None
                        else None
                    ),
                    "low_volatility_absorption_mismatch_rate_delta": (
                        float(boundary_smoothed_low_vol_mismatch - boundary_low_vol_mismatch)
                        if boundary_smoothed_low_vol_mismatch is not None and boundary_low_vol_mismatch is not None
                        else None
                    ),
                },
                "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression": {
                    "semantic_agreement_delta": (
                        float(boundary_turn_guarded_semantic - boundary_semantic)
                        if boundary_turn_guarded_semantic is not None and boundary_semantic is not None
                        else None
                    ),
                    "flip_rate_delta": (
                        float(boundary_turn_guarded_flip - boundary_flip)
                        if boundary_turn_guarded_flip is not None and boundary_flip is not None
                        else None
                    ),
                    "short_run_le_2d_rate_delta": (
                        float(boundary_turn_guarded_short - boundary_short)
                        if boundary_turn_guarded_short is not None and boundary_short is not None
                        else None
                    ),
                    "low_volatility_absorption_mismatch_rate_delta": (
                        float(boundary_turn_guarded_low_vol_mismatch - boundary_low_vol_mismatch)
                        if boundary_turn_guarded_low_vol_mismatch is not None
                        and boundary_low_vol_mismatch is not None
                        else None
                    ),
                },
            "candidates": [
                probability_top1_summary,
                current_summary,
                smoothed_summary,
                    remapped_summary,
                    boundary_summary,
                    boundary_smoothed_summary,
                    boundary_turn_guarded_summary,
                ],
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    return windows


def _build_primary_judgment_review(
    *,
    semantic_proxy: dict[str, Any],
    turning_points: dict[str, Any],
    label_review: dict[str, Any],
) -> dict[str, Any]:
    """Summarize MarketEnv's own job: accurate, clear, and stable environment judgment."""

    low_vol = label_review.get("low_volatility_absorption") or {}
    state = label_review.get("state_persistence") or {}
    smoothing = label_review.get("smoothing_candidate") or {}
    blockers: list[dict[str, Any]] = []
    agreement = _safe_float(semantic_proxy.get("agreement_rate"))
    turn_capture = _safe_float(turning_points.get("capture_rate"))
    low_vol_mismatch = _safe_float(low_vol.get("proxy_mismatch_rate_within_predicted_low_volatility"))
    short_run_rate = _safe_float(state.get("short_run_le_2d_rate"))
    smoothing_flip_delta = _safe_float(smoothing.get("flip_rate_delta"))

    if agreement is not None and agreement < 0.35:
        blockers.append(
            {
                "issue": "semantic_agreement_low",
                "value": agreement,
                "meaning": "环境标签与长期K线语义代理一致率偏低，主责准确性仍不足。",
            }
        )
    if turn_capture is not None and turn_capture < 0.20:
        blockers.append(
            {
                "issue": "turn_capture_weak",
                "value": turn_capture,
                "meaning": "市场阶段转折捕获偏弱，容易晚识别或漏识别趋势切换。",
            }
        )
    if low_vol_mismatch is not None and low_vol_mismatch > 0.50:
        blockers.append(
            {
                "issue": "low_volatility_absorption",
                "value": low_vol_mismatch,
                "meaning": "`low_volatility` 吸收了大量其他语义状态，表达不够清晰。",
            }
        )
    if short_run_rate is not None and short_run_rate > 0.40:
        blockers.append(
            {
                "issue": "short_state_runs",
                "value": short_run_rate,
                "meaning": "短状态段比例偏高，环境表达仍有碎片化噪声。",
            }
        )

    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "primary_role": "judge_market_environment_accuracy_clarity_stability",
        "primary_metrics": [
            "semantic_agreement_rate",
            "turn_capture_rate",
            "low_confidence_rate",
            "low_volatility_absorption_mismatch_rate",
            "short_run_le_2d_rate",
        ],
        "auxiliary_metrics_only": [
            "future_return",
            "future_max_drawdown",
            "future_volatility",
        ],
        "main_blockers": blockers,
        "candidate_next_actions": [
            "复核 low_volatility 标签映射，避免把趋势/高波/中性状态吸收到低波表达。",
            "补转折表达字段，例如环境持续天数、最近切换距离、MA结构持续性。",
            "继续只读观察 3 日无前视平滑，先证明降噪稳定，再讨论是否进入候选生成侧。",
        ],
        "smoothing_flip_rate_delta": smoothing_flip_delta,
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
        "facts_only": True,
    }


def _current_run_length(values: pd.Series) -> int:
    if values.empty:
        return 0
    last_value = values.iloc[-1]
    count = 0
    for value in reversed(values.tolist()):
        if value != last_value:
            break
        count += 1
    return int(count)


def _latest_value(frame: pd.DataFrame, column: str) -> object:
    if frame.empty or column not in frame.columns:
        return None
    value = frame[column].iloc[-1]
    if pd.isna(value):
        return None
    return value


def _days_since_latest(dates: list[pd.Timestamp], latest: pd.Timestamp) -> int | None:
    if not dates:
        return None
    past = [pd.Timestamp(item).normalize() for item in dates if pd.Timestamp(item).normalize() <= latest]
    if not past:
        return None
    return int((latest - max(past)).days)


def _build_market_sector_state_framework_review(
    *,
    by_index_symbol: dict[str, Any],
    market_breadth_confirmation: dict[str, Any],
) -> dict[str, Any]:
    axis_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        axis = _dict_or_empty(payload.get("market_state_axis_review"))
        state_axes = _dict_or_empty(axis.get("state_axes"))
        turn_axis = _dict_or_empty(state_axes.get("turn_risk_axis"))
        trend_axis = _dict_or_empty(state_axes.get("trend_direction_axis"))
        volatility_axis = _dict_or_empty(state_axes.get("volatility_axis"))
        confidence_axis = _dict_or_empty(state_axes.get("confidence_axis"))
        axis_rows.append(
            {
                "index_symbol": str(symbol),
                "probability_top1_label": trend_axis.get("probability_top1_label"),
                "semantic_proxy_environment": trend_axis.get("semantic_proxy_environment"),
                "market_volatility_state": volatility_axis.get("market_volatility_state"),
                "turn_risk_nearby": turn_axis.get("turn_risk_nearby"),
                "risk_reasons": turn_axis.get("risk_reasons"),
                "is_low_confidence": confidence_axis.get("is_low_confidence"),
            }
        )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "市场和板块状态应按多轴事实识别，而不是靠单一标签或最终收益倒推。",
        "market_state_axes_by_index": axis_rows,
        "sector_breadth_crosscheck": {
            "status": market_breadth_confirmation.get("status"),
            "crosscheck_signal": market_breadth_confirmation.get("crosscheck_signal"),
            "health_state": market_breadth_confirmation.get("health_state"),
            "index_direction": market_breadth_confirmation.get("index_direction"),
            "sector_direction": market_breadth_confirmation.get("sector_direction"),
            "stock_direction": market_breadth_confirmation.get("stock_direction"),
            "risk_note": market_breadth_confirmation.get("risk_note"),
            "source_path": market_breadth_confirmation.get("source_path"),
        },
        "axis_design": [
            "trend_direction: 先判断上行/下行/震荡方向",
            "trend_quality: 再判断趋势强弱和置信度",
            "volatility_state: 单独表达高波/低波/常态波动",
            "location: 单独表达距离60日高低位的位置",
            "turn_risk: 单独表达是否接近变盘或状态切换",
            "breadth_sector: 用市场宽度和板块方向做旁证，不替代 MarketEnv 标签",
        ],
        "next_action": (
            "先用这些只读轴复核 MarketEnv；只有当多轴事实稳定后，"
            "再评估是否为 SectorEnv 做独立候选对照。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _summarize_future_by_environment(frame: pd.DataFrame, horizons: tuple[int, ...]) -> dict[str, Any]:
    labels = _current_env_label_series(frame)
    return _summarize_future_by_label(frame, labels, horizons)


def _rank_environments_by_future_return(
    future_by_environment: dict[str, Any],
    *,
    horizon: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    key = f"future_{int(horizon)}d_return_mean"
    for env, payload in future_by_environment.items():
        if not isinstance(payload, dict):
            continue
        value = _safe_float(payload.get(key))
        if value is None:
            continue
        rows.append({"probability_top1_label": str(env), "value": float(value)})
    return sorted(rows, key=lambda item: item["value"], reverse=True)


def _build_turn_overlap_mask(
    frame: pd.DataFrame,
    *,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> pd.Series:
    turn_overlap_mask = pd.Series(False, index=frame.index, dtype=bool)
    if not actual_turn_dates:
        return turn_overlap_mask
    tolerance = pd.Timedelta(days=int(config.turn_tolerance_days))
    for idx, trade_date in enumerate(pd.to_datetime(frame["trade_date"], errors="coerce")):
        if pd.isna(trade_date):
            continue
        normalized_trade_date = pd.Timestamp(trade_date).normalize()
        if any(abs(normalized_trade_date - turn_date) <= tolerance for turn_date in actual_turn_dates):
            turn_overlap_mask.iloc[idx] = True
    return turn_overlap_mask


def _build_symbol_report(
    *,
    symbol: str,
    facts_path: Path,
    index_path: Path,
    pointer_payload: dict[str, Any],
    symbol_payload: dict[str, Any],
    config: ValidationConfig,
) -> tuple[dict[str, Any], pd.DataFrame]:
    facts = _load_facts_frame(facts_path)
    index_df = _load_index_daily_frame(symbol)
    merged = facts.merge(
        index_df[["trade_date", "open", "high", "low", "close", "volume"]],
        on="trade_date",
        how="inner",
    ).sort_values("trade_date").reset_index(drop=True)
    if merged.empty:
        raise ValueError(f"market_env_validation_empty_merge:{symbol}")

    merged = pd.concat(
        [
            merged,
            _compute_forward_stats(
                pd.to_numeric(merged["close"], errors="coerce"),
                horizons=config.future_horizons,
            ),
        ],
        axis=1,
    )
    merged["semantic_proxy_environment"] = _build_semantic_proxy(merged, config)
    current_env = _current_env_label_series(merged)
    analysis_frame = merged.copy()
    analysis_frame["probability_top1_label_current_read"] = current_env

    actual_turn_dates = _detect_actual_turn_dates(merged, config)
    predicted_turn_dates = _detect_predicted_turn_dates(merged)
    turning = _evaluate_turn_points(
        actual_turn_dates,
        predicted_turn_dates,
        tolerance_days=config.turn_tolerance_days,
    )

    semantic_match = current_env == merged["semantic_proxy_environment"]
    run_lengths = _compute_run_lengths(current_env)
    label_quality_candidate_review = _build_label_quality_candidate_review(analysis_frame, config)
    future_by_environment = _summarize_future_by_environment(analysis_frame, config.future_horizons)
    low_conf = _summarize_low_confidence(
        analysis_frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    confidence_summary = _build_confidence_summary(analysis_frame, config)
    confidence_calibration = _build_confidence_calibration(
        analysis_frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    flip_rate = None
    if len(merged) > 1:
        flip_rate = float((current_env != current_env.shift(1)).iloc[1:].mean())

    semantic_proxy = {
        "agreement_rate": float(semantic_match.mean()) if len(merged) else None,
        "mismatch_rate": float((~semantic_match).mean()) if len(merged) else None,
        "top_mismatches": _top_mismatches(
            current_env,
            merged["semantic_proxy_environment"],
        ),
    }
    report = {
        "status": "ok",
        "sample_count": int(len(merged)),
        "trade_date_min": str(pd.Timestamp(merged["trade_date"].min()).date()),
        "trade_date_max": str(pd.Timestamp(merged["trade_date"].max()).date()),
        "feature_contract": _build_feature_contract(
            pointer_payload=pointer_payload,
            symbol_payload=symbol_payload,
            facts_frame=facts,
        ),
        "semantic_proxy": dict(semantic_proxy),
        "turning_points": dict(turning),
        "stability": {
            "flip_rate": flip_rate,
            "avg_run_length_days": float(np.mean(run_lengths)) if run_lengths else None,
            "median_run_length_days": float(np.median(run_lengths)) if run_lengths else None,
        },
        "primary_judgment_review": _build_primary_judgment_review(
            semantic_proxy=semantic_proxy,
            turning_points=turning,
            label_review=label_quality_candidate_review,
        ),
        "market_state_axis_review": _build_market_state_axis_review(
            merged=analysis_frame,
            actual_turn_dates=actual_turn_dates,
            predicted_turn_dates=predicted_turn_dates,
            config=config,
        ),
        "label_quality_candidate_review": dict(label_quality_candidate_review),
        "low_confidence": dict(low_conf),
        "confidence_summary": dict(confidence_summary),
        "confidence_calibration": dict(confidence_calibration),
        "confidence_system_review": _build_confidence_system_review(
            frame=analysis_frame,
            actual_turn_dates=actual_turn_dates,
            config=config,
            confidence_summary=confidence_summary,
            confidence_calibration=confidence_calibration,
        ),
        "weak_supervision_label_candidate_review": _build_weak_supervision_label_candidate_review(
            frame=analysis_frame,
            proxy=merged["semantic_proxy_environment"],
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "market_env_label_candidate_paired_review": _build_market_env_label_candidate_paired_review(
            frame=analysis_frame,
            predicted=current_env,
            proxy=merged["semantic_proxy_environment"],
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "future_performance_by_environment": future_by_environment,
        "future_20d_return_ranking": _rank_environments_by_future_return(
            future_by_environment,
            horizon=20,
        ),
        "files": {
            "facts_csv": str(facts_path).replace("\\", "/"),
            "index_daily_csv": str(index_path).replace("\\", "/"),
        },
    }
    return report, analysis_frame


def _build_recommendations(
    by_symbol_report: dict[str, Any],
    multi_index_divergence: dict[str, Any],
    config: ValidationConfig,
) -> list[dict[str, str]]:
    recommendations: list[dict[str, str]] = []
    feature_profile = str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    for payload in by_symbol_report.values():
        if not isinstance(payload, dict):
            continue
        feature_contract = payload.get("feature_contract") or {}
        candidate_profile = str(feature_contract.get("feature_profile") or "").strip()
        if candidate_profile:
            feature_profile = candidate_profile
            break
    semantic_rates = [
        _safe_float((payload.get("semantic_proxy") or {}).get("agreement_rate"))
        for payload in by_symbol_report.values()
        if isinstance(payload, dict) and str(payload.get("status") or "") == "ok"
    ]
    semantic_rates = [value for value in semantic_rates if value is not None]
    turn_capture_rates = [
        _safe_float((payload.get("turning_points") or {}).get("capture_rate"))
        for payload in by_symbol_report.values()
        if isinstance(payload, dict) and str(payload.get("status") or "") == "ok"
    ]
    turn_capture_rates = [value for value in turn_capture_rates if value is not None]
    divergence = _safe_float(multi_index_divergence.get("daily_divergence_rate_mean"))

    semantic_rate_mean = _mean_float(semantic_rates)
    turn_capture_rate_mean = _mean_float(turn_capture_rates)
    if semantic_rate_mean is not None and semantic_rate_mean < config.recommendation_semantic_agreement_floor:
        semantic_reason = (
            "长期 K 线语义一致率偏低，优先补 `ma20_ma60_cross / ma60_slope_20d / 60d高低点距离` 这类低复杂度特征。"
        )
        if feature_profile == MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4:
            semantic_reason = (
                "长期 K 线语义一致率仍偏低，当前已补长周期结构与持续/切换特征；"
                "下一步优先复核标签映射、语义代理口径与长周期窗口边界，别继续重复堆同类特征。"
            )
        recommendations.append(
            {
                "priority": "P1",
                "title": "补长周期趋势特征",
                "reason": semantic_reason,
            }
        )
    if turn_capture_rate_mean is not None and turn_capture_rate_mean < config.recommendation_turn_capture_floor:
        turn_reason = "转折点捕获率偏弱，优先补“环境持续天数 / 最近切换距离 / RSI 5 日变化”，别急着先堆复杂模型。"
        if feature_profile == MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4:
            turn_reason = (
                "转折点捕获率仍偏弱，当前已补持续天数/切换新鲜度；"
                "下一步优先复核聚类标签映射、时间边界与低置信度口径，而不是继续重复堆同类特征。"
            )
        recommendations.append(
            {
                "priority": "P1",
                "title": "补转折点治理特征",
                "reason": turn_reason,
            }
        )
    if divergence is not None and divergence >= config.recommendation_divergence_floor:
        recommendations.append(
            {
                "priority": "P0",
                "title": "扩正式多指数覆盖",
                "reason": "多指数分歧率偏高，单指数视角容易偏，优先把 `000001.SH / 000300.SH / 000905.SH / 000852.SH` 纳入统一消费与验证。",
            }
        )
    if not recommendations:
        recommendations.append(
            {
                "priority": "P0",
                "title": "先持续周度观察",
                "reason": "当前报告未显示明显结构性缺口，先按周积累样本，再决定是否推进特征增强，避免过度设计。",
            }
        )
    return recommendations


def _metric_gap(value: float | None, *, target: float, higher_is_better: bool) -> float | None:
    if value is None:
        return None
    if higher_is_better:
        return max(0.0, min(1.0, (float(target) - float(value)) / max(float(target), 1e-9)))
    return max(0.0, min(1.0, float(value) / max(float(target), 1e-9)))


def _label_vs_proxy_metrics(
    *,
    labels: pd.Series,
    proxy: pd.Series,
    confidence: pd.Series,
    volatility: pd.Series,
    low_confidence_threshold: float,
    top2_margin: pd.Series | None = None,
) -> dict[str, Any]:
    aligned = pd.DataFrame(
        {
            "label": labels.map(_normalize_env_label),
            "proxy": proxy.map(_normalize_env_label),
            "confidence": pd.to_numeric(confidence, errors="coerce"),
            "volatility": volatility.astype(str).str.lower(),
        }
    ).dropna(subset=["label", "proxy"])
    if top2_margin is not None:
        aligned["top2_margin"] = pd.to_numeric(top2_margin, errors="coerce")
    sample_count = int(len(aligned))
    if sample_count <= 0:
        return {
            "sample_count": 0,
            "semantic_mismatch_rate": None,
            "semantic_agreement_rate": None,
            "low_confidence_rate": None,
            "medium_volatility_mismatch_rate": None,
            "short_run_le_2d_rate": None,
            "flip_rate": None,
            "top2_margin_mean": None,
        }
    mismatch = aligned["label"] != aligned["proxy"]
    low_conf = aligned["confidence"].lt(float(low_confidence_threshold)).fillna(False)
    medium = aligned["volatility"].eq("medium")
    run_lengths = _summarize_run_lengths(aligned["label"])
    return {
        "sample_count": sample_count,
        "semantic_mismatch_rate": float(mismatch.mean()),
        "semantic_agreement_rate": float(1.0 - mismatch.mean()),
        "low_confidence_rate": float(low_conf.mean()),
        "medium_volatility_mismatch_rate": float((medium & mismatch).mean()),
        "short_run_le_2d_rate": run_lengths.get("short_run_le_2d_rate"),
        "flip_rate": _compute_flip_rate(aligned["label"]),
        "top2_margin_mean": (
            float(aligned["top2_margin"].dropna().mean())
            if "top2_margin" in aligned.columns and not aligned["top2_margin"].dropna().empty
            else None
        ),
    }


def _metric_delta_row(
    *,
    metric_id: str,
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    prefer: str,
    axis_id: str,
) -> dict[str, Any]:
    left = _safe_float(baseline.get(metric_id))
    right = _safe_float(candidate.get(metric_id))
    delta = float(right - left) if left is not None and right is not None else None
    improved: bool | None
    if delta is None:
        improved = None
    elif prefer == "lower":
        improved = bool(delta < 0.0)
    elif prefer == "higher":
        improved = bool(delta > 0.0)
    else:
        improved = None
    return {
        "metric_id": metric_id,
        "axis_id": axis_id,
        "baseline_value": left,
        "candidate_value": right,
        "delta_candidate_minus_baseline": delta,
        "prefer": prefer,
        "candidate_improved": improved,
    }


def build_rl_observation_probability_candidate_export_payload(
    report: dict[str, Any],
) -> dict[str, Any]:
    migration = _dict_or_empty(report.get("probability_market_unification_migration_audit_review"))
    design = _dict_or_empty(migration.get("formal_consumer_migration_and_label_deletion_design"))
    precheck = _dict_or_empty(design.get("rl_observation_probability_schema_precheck"))
    candidate_contract = _dict_or_empty(precheck.get("candidate_contract"))
    candidate_rows_review = _dict_or_empty(report.get("market_env_probability_observation_candidate_rows_review"))
    coverage = _dict_or_empty(candidate_rows_review.get("coverage_read"))
    rollback_policy = _dict_or_empty(precheck.get("rollback_policy"))
    sample_rows = _dict_list_or_empty(candidate_rows_review.get("sample_rows"))
    feature_rows = [
        _build_rl_observation_probability_candidate_feature_row(
            row,
            candidate_contract=candidate_contract,
        )
        for row in sample_rows
    ]
    feature_names: list[str] = []
    for group_key in (
        "probability_fields",
        "probability_diagnostic_fields",
        "candidate_axis_fact_fields",
    ):
        feature_names.extend([str(name) for name in list(candidate_contract.get(group_key) or [])])
    missing_count = sum(1 for row in feature_rows if bool(row.get("probability_missing")))
    return {
        "export_version": "rl_observation_probability_candidate_export_v1",
        "generated_at_utc": _utc_now_iso(),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "source_report_run_id": report.get("run_id"),
        "source_precheck_review_version": precheck.get("review_version"),
        "candidate_observation_schema_version": candidate_contract.get(
            "candidate_observation_schema_version"
        ),
        "rollback_observation_schema_version": (
            rollback_policy.get("rollback_observation_schema_version")
        ),
        "feature_names": feature_names,
        "feature_count": int(len(feature_names)),
        "coverage_read": {
            "row_count_total": coverage.get("row_count_total"),
            "parsed_probability_count": coverage.get("parsed_probability_count"),
            "probability_distribution_available_rate": coverage.get(
                "probability_distribution_available_rate"
            ),
            "exported_sample_row_count": int(len(feature_rows)),
            "probability_missing_exported_count": int(missing_count),
        },
        "feature_rows": feature_rows,
        "write_policy": {
            "default_write_allowed": False,
            "explicit_tmp_write_only": True,
            "formal_latest_written": False,
            "formal_history_written": False,
            "runtime_profile_registered": False,
            "training_started": False,
        },
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_rl_observation_space",
            "runtime_profile_registered",
            "training_dataset",
            "training_run_started",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def write_rl_observation_probability_candidate_export_artifact(
    report: dict[str, Any],
    *,
    output_root: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(output_root) if output_root is not None else RUNTIME_DIR / "tmp"
    export_root = root / RL_OBSERVATION_PROBABILITY_CANDIDATE_DIR_NAME
    payload = build_rl_observation_probability_candidate_export_payload(report)
    run_id = str(report.get("run_id") or uuid.uuid4().hex[:12])
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    last_path = export_root / RL_OBSERVATION_PROBABILITY_CANDIDATE_LAST_NAME
    history_dir = export_root / RL_OBSERVATION_PROBABILITY_CANDIDATE_HISTORY_DIR_NAME
    history_path = history_dir / f"{stamp}_{run_id}_rl_observation_probability_candidate_export.json"
    payload["artifacts"] = {
        "last": str(last_path).replace("\\", "/"),
        "history": str(history_path).replace("\\", "/"),
        "history_dir": str(history_dir).replace("\\", "/"),
    }
    _safe_write_json(last_path, payload)
    _safe_write_json(history_path, payload)
    return payload


def _driver_level(rate: float | None) -> str:
    if rate is None:
        return "evidence_gap"
    if rate >= 0.70:
        return "P0"
    if rate >= 0.45:
        return "P1"
    if rate >= 0.20:
        return "P2"
    return "observe"


def _build_source_traceability_gap_review(report: dict[str, Any]) -> dict[str, Any]:
    by_symbol = _dict_or_empty(report.get("by_index_symbol"))
    by_index: list[dict[str, Any]] = []
    probability_rates: list[float] = []
    for symbol, payload in by_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        confidence = _dict_or_empty(payload.get("confidence_system_review"))
        trace = _dict_or_empty(confidence.get("confidence_traceability_review"))
        files = _dict_or_empty(payload.get("files"))
        trace_status = str(trace.get("status") or "source_trace_missing")
        probability_rate = _safe_float(trace.get("probability_distribution_available_rate"))
        if probability_rate is not None:
            probability_rates.append(float(probability_rate))
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": trace_status,
                "facts_csv": files.get("facts_csv"),
                "sample_count": trace.get("sample_count"),
                "persisted_confidence_column": trace.get("persisted_confidence_column"),
                "present_source_columns": trace.get("present_source_columns") or [],
                "present_probability_columns": trace.get("present_probability_columns") or [],
                "missing_trace_columns": trace.get("missing_trace_columns") or [],
                "prediction_source_distribution": trace.get("prediction_source_distribution") or {},
                "probability_distribution_available_rate": probability_rate,
                "next_minimal_action": trace.get("next_minimal_action"),
            }
        )

    index_count = int(len(by_index))
    complete_index_count = int(
        sum(1 for row in by_index if str(row.get("status") or "") == "complete")
    )
    missing_trace_index_count = int(index_count - complete_index_count)
    if index_count <= 0:
        status = "no_data"
        recommended_next_step = (
            "先确认 MarketEnv validation 是否成功读到 daily facts；没有指数行时不能判断 trace 完整性。"
        )
    elif missing_trace_index_count > 0:
        status = "source_trace_missing"
        recommended_next_step = (
            "先确认正式 daily facts 是否已在 trace 字段上线后刷新；未刷新前不要调模型、标签、RL 输入或交易规则。"
        )
    else:
        status = "complete"
        recommended_next_step = (
            "trace 已完整，可继续做 compressed_confidence_distribution 概率形态只读复核。"
        )

    return {
        "review_version": "source_traceability_gap_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "index_count": index_count,
        "complete_index_count": complete_index_count,
        "missing_trace_index_count": missing_trace_index_count,
        "probability_distribution_available_rate_mean": (
            float(np.mean(probability_rates)) if probability_rates else None
        ),
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板只复核 daily facts 是否有逐行来源和概率向量；"
            "trace 不完整时，后续概率过平结论没有足够证据。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _consensus_pair_rows(rows: list[Any], *, pair_key: str = "pair") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    total = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        count = int(row.get("sample_count") or 0)
        if count <= 0:
            continue
        total += count
    for row in rows:
        if not isinstance(row, dict):
            continue
        count = int(row.get("sample_count") or 0)
        if count <= 0:
            continue
        out.append(
            {
                pair_key: str(row.get(pair_key) or row.get("pair") or ""),
                "sample_count": count,
                "sample_share_within_listed_flat_pairs": float(count / total) if total > 0 else None,
            }
        )
    return out


def _profile_distribution_share(
    profile: dict[str, Any],
    distribution_key: str,
    value: str,
) -> float | None:
    distribution = profile.get(distribution_key)
    if not isinstance(distribution, dict):
        return None
    sample_count = int(profile.get("sample_count") or 0)
    if sample_count <= 0:
        return None
    return float(int(distribution.get(value) or 0) / sample_count)


def _profile_metric_value(profile: dict[str, Any], metric_id: str) -> float | None:
    if metric_id == "semantic_mismatch_rate":
        return _safe_float(profile.get("semantic_mismatch_rate"))
    if metric_id == "medium_volatility_boundary_share":
        return _profile_distribution_share(profile, "market_volatility_state_distribution", "medium")
    if metric_id == "turn_overlap_rate":
        transition = _dict_or_empty(profile.get("transition_axis_read"))
        return _safe_float(transition.get("turn_overlap_rate"))
    if metric_id == "low_confidence_rate":
        return _safe_float(profile.get("low_confidence_rate"))
    if metric_id == "top2_margin_mean":
        return _safe_float(profile.get("top2_margin_mean"))
    if metric_id == "short_state_run_rate":
        return _safe_float(profile.get("short_run_context_rate"))
    return None


def _current_env_label_series(frame: pd.DataFrame) -> pd.Series:
    if "probability_top1_label" in frame.columns:
        return frame["probability_top1_label"].map(_normalize_env_label)
    return pd.Series(["unknown"] * len(frame), index=frame.index, dtype="object")


def _metrics_by_candidate_id(metrics_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(row.get("shadow_candidate_id") or ""): row for row in metrics_rows if isinstance(row, dict)}


def _candidate_metric_from_summary(summary: dict[str, Any], candidate_id: str) -> dict[str, Any]:
    metrics = _dict_list_or_empty(summary.get("candidate_metrics"))
    for row in metrics:
        if isinstance(row, dict) and str(row.get("shadow_candidate_id") or "") == candidate_id:
            return row
    return {}


def _summarize_shadow_candidate_validation_window(
    *,
    frame: pd.DataFrame,
    window_id: str,
    window_type: str,
) -> dict[str, Any]:
    if frame.empty:
        return {
            "window_id": str(window_id),
            "window_type": str(window_type),
            "sample_count": 0,
            "trade_date_min": None,
            "trade_date_max": None,
            "candidate_label_distribution": {},
            "candidate_metrics": [],
        }
    rows: list[dict[str, Any]] = []
    for label, group in frame.groupby("shadow_candidate_label", dropna=False):
        ret_5 = pd.to_numeric(group["future_5d_return_validation_only"], errors="coerce").dropna()
        ret_20 = pd.to_numeric(group["future_20d_return_validation_only"], errors="coerce").dropna()
        dd_20 = pd.to_numeric(group["future_20d_max_drawdown_validation_only"], errors="coerce").dropna()
        rows.append(
            {
                "shadow_candidate_label": str(label),
                "sample_count": int(len(group)),
                "future_5d_return_mean": float(ret_5.mean()) if not ret_5.empty else None,
                "future_20d_return_mean": float(ret_20.mean()) if not ret_20.empty else None,
                "future_20d_max_drawdown_mean": float(dd_20.mean()) if not dd_20.empty else None,
                "turn_overlap_rate": float(group["turn_overlap"].mean()) if len(group) else None,
                "low_confidence_rate": (
                    float(group["low_confidence"].astype(bool).mean())
                    if "low_confidence" in group.columns and len(group)
                    else None
                ),
                "market_volatility_state_distribution": (
                    _distribution(group["market_volatility_state"])
                    if "market_volatility_state" in group.columns
                    else {}
                ),
            }
        )
    rows = sorted(rows, key=lambda item: int(item.get("sample_count") or 0), reverse=True)
    return {
        "window_id": str(window_id),
        "window_type": str(window_type),
        "sample_count": int(len(frame)),
        "trade_date_min": str(pd.Timestamp(frame["trade_date"].min()).date()),
        "trade_date_max": str(pd.Timestamp(frame["trade_date"].max()).date()),
        "candidate_label_distribution": _distribution(frame["shadow_candidate_label"]),
        "candidate_metrics": rows,
    }


def build_market_env_shadow_training_manifest_payload(report: dict[str, Any]) -> dict[str, Any]:
    spec_review = _dict_or_empty(report.get("market_env_shadow_training_spec_review"))
    shadow_spec = _dict_or_empty(spec_review.get("shadow_training_spec"))
    candidate_versions = _dict_or_empty(shadow_spec.get("candidate_versions"))
    data_policy = _dict_or_empty(spec_review.get("data_isolation_policy"))
    artifact_contract = _dict_or_empty(spec_review.get("candidate_artifact_contract"))
    validation_plan = _dict_or_empty(spec_review.get("shadow_validation_plan"))
    readiness = _dict_or_empty(spec_review.get("readiness"))
    return {
        "manifest_version": "market_env_shadow_training_manifest_v1",
        "generated_at_utc": _utc_now_iso(),
        "source_report_run_id": report.get("run_id"),
        "source_report_status": report.get("status"),
        "source_spec_review_version": spec_review.get("review_version"),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "training_executed": False,
        "model_artifact_written": False,
        "candidate_artifact_written_now": True,
        "formal_latest_written": False,
        "formal_history_written": False,
        "formal_manifest_written": False,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "manual_market_env_shadow_training_review",
            "fix-menv-1.md",
            "future_explicit_market_env_shadow_training_run",
        ],
        "candidate_versions": {
            "candidate_label_version": candidate_versions.get("candidate_label_version"),
            "candidate_feature_profile": candidate_versions.get("candidate_feature_profile"),
            "confidence_calibration_version": candidate_versions.get(
                "confidence_calibration_version"
            ),
            "candidate_manifest_schema_version": candidate_versions.get(
                "candidate_manifest_schema_version"
            ),
        },
        "training_spec_snapshot": {
            "spec_version": shadow_spec.get("spec_version"),
            "training_run_allowed_now": shadow_spec.get("training_run_allowed_now"),
            "trigger_policy": shadow_spec.get("trigger_policy"),
            "window_policy": shadow_spec.get("window_policy"),
            "model_should_learn": shadow_spec.get("model_should_learn"),
            "model_must_not_learn": shadow_spec.get("model_must_not_learn"),
        },
        "data_isolation_policy": {
            "write_policy": data_policy.get("write_policy"),
            "research_or_shadow_only_root_draft": data_policy.get(
                "research_or_shadow_only_root_draft"
            ),
            "must_not_write_paths": data_policy.get("must_not_write_paths"),
            "formal_data_pollution_guard": data_policy.get("formal_data_pollution_guard"),
        },
        "candidate_artifact_contract": {
            "candidate_latest_path_draft": artifact_contract.get("candidate_latest_path_draft"),
            "candidate_history_dir_draft": artifact_contract.get("candidate_history_dir_draft"),
            "candidate_model_path_draft": artifact_contract.get("candidate_model_path_draft"),
            "candidate_manifest_fields": artifact_contract.get("candidate_manifest_fields"),
        },
        "shadow_validation_plan": validation_plan,
        "readiness": {
            "ready_for_training_run": readiness.get("ready_for_training_run"),
            "ready_for_candidate_artifact_write": readiness.get(
                "ready_for_candidate_artifact_write"
            ),
            "ready_for_formal_promotion": readiness.get("ready_for_formal_promotion"),
            "blocking_reason": readiness.get("blocking_reason"),
        },
        "must_not_read_as": [
            "model_training_run",
            "model_artifact_written",
            "market_env_training_target_change",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def write_market_env_shadow_training_manifest_artifact(
    report: dict[str, Any],
    *,
    output_root: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(output_root) if output_root is not None else RUNTIME_DIR / "tmp"
    shadow_root = root / MARKET_ENV_SHADOW_TRAINING_DIR_NAME
    payload = build_market_env_shadow_training_manifest_payload(report)
    run_id = str(report.get("run_id") or uuid.uuid4().hex[:12])
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    last_path = shadow_root / MARKET_ENV_SHADOW_TRAINING_LAST_NAME
    history_dir = shadow_root / MARKET_ENV_SHADOW_TRAINING_HISTORY_DIR_NAME
    history_path = history_dir / f"{stamp}_{run_id}_market_env_shadow_training_manifest.json"
    payload["artifacts"] = {
        "last": str(last_path).replace("\\", "/"),
        "history": str(history_path).replace("\\", "/"),
        "history_dir": str(history_dir).replace("\\", "/"),
    }
    _safe_write_json(last_path, payload)
    _safe_write_json(history_path, payload)
    return payload


def generate_market_env_validation_report(
    *,
    index_symbols: list[str] | None = None,
    write: bool = True,
    config: ValidationConfig | None = None,
    pointer_path: str | Path | None = None,
) -> dict[str, Any]:
    cfg = config or ValidationConfig()
    resolved_pointer_path = Path(pointer_path) if pointer_path is not None else MARKET_ENV_DAILY_FACTS_LAST_PATH
    pointer_payload = _load_pointer_payload(resolved_pointer_path)
    files_by_index_symbol = _dict_or_empty(pointer_payload.get("files_by_index_symbol"))
    requested_symbols = [str(symbol).strip() for symbol in (index_symbols or []) if str(symbol).strip()]
    if not requested_symbols:
        requested_symbols = [str(symbol) for symbol in files_by_index_symbol.keys() if str(symbol)]

    report: dict[str, Any] = {
        "schema_version": MARKET_ENV_VALIDATION_SCHEMA_VERSION,
        "generated_at_utc": _utc_now_iso(),
        "run_id": uuid.uuid4().hex[:12],
        "status": "no_data",
        "inputs": {
            "daily_facts_pointer_path": str(resolved_pointer_path).replace("\\", "/"),
            "daily_facts_model_version_id": str(pointer_payload.get("model_version_id") or ""),
            "daily_facts_lookback_days": int(pointer_payload.get("lookback_days") or 0),
            "requested_index_symbols": list(requested_symbols),
            "feature_contract": _build_feature_contract(pointer_payload=pointer_payload),
            "config": asdict(cfg),
        },
        "truth_proxy_definition": {
            "semantic_proxy": {
                "goal": "用长期 K 线结构校验“当天环境判断”是否符合趋势/波动语义，不把它当绝对真理。",
                "rules": [
                    "高波动：20日波动率在过去120日滚动分位 >= 0.80 -> high_volatility",
                    "低波动：20日波动率滚动分位 <= 0.20 且20日收益绝对值 <= 3% -> low_volatility",
                    "趋势上行：MA20 > MA60 > MA120 且 close >= MA20 且 MA60 近20日斜率 > 0 -> trend_up",
                    "趋势下行：MA20 < MA60 < MA120 且 close <= MA20 且 MA60 近20日斜率 < 0 -> trend_down",
                    "其他情况 -> neutral",
                ],
            },
            "turning_points": {
                "actual_rule": "MA20 与 MA60 的符号切换视为真实转折点代理。",
                "predicted_rule": "market_trend_direction 或规范化 market_environment 的方向切换视为系统转折点。",
                "capture_rule": f"若系统切换点落在真实转折点 ±{int(cfg.turn_tolerance_days)} 天内，则记为捕获。",
            },
            "future_stratification": {
                "goal": "验证环境标签对后续 5/10/20 日收益、最大回撤、波动是否有分层价值。",
                "horizons": list(cfg.future_horizons),
            },
        },
        "by_index_symbol": {},
        "multi_index_divergence": {},
        "summary": {},
        "recommendations": [],
    }

    if not requested_symbols:
        if write:
            _safe_write_json(MARKET_ENV_VALIDATION_LAST_PATH, report)
        return report

    frames_by_symbol: dict[str, pd.DataFrame] = {}
    errors: list[dict[str, str]] = []
    by_index_symbol: dict[str, Any] = {}
    for symbol in requested_symbols:
        symbol_payload = files_by_index_symbol.get(str(symbol)) if isinstance(files_by_index_symbol, dict) else None
        if not isinstance(symbol_payload, dict):
            by_index_symbol[str(symbol)] = {"status": "facts_symbol_missing"}
            continue
        facts_path = Path(str(symbol_payload.get("path") or ""))
        index_path = INDEX_DAILY_DIR / f"{symbol}_daily.csv"
        try:
            symbol_report, merged_frame = _build_symbol_report(
                symbol=str(symbol),
                facts_path=facts_path,
                index_path=index_path,
                pointer_payload=pointer_payload,
                symbol_payload=symbol_payload,
                config=cfg,
            )
            by_index_symbol[str(symbol)] = symbol_report
            frames_by_symbol[str(symbol)] = merged_frame
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            by_index_symbol[str(symbol)] = {"status": "failed", "reason": str(exc)}
            errors.append({"index_symbol": str(symbol), "reason": str(exc)})

    multi_index_divergence = _build_multi_index_divergence(frames_by_symbol)
    report["by_index_symbol"] = by_index_symbol
    report["multi_index_divergence"] = multi_index_divergence

    ok_reports = [
        payload for payload in by_index_symbol.values() if isinstance(payload, dict) and str(payload.get("status") or "") == "ok"
    ]
    semantic_rates = [
        _safe_float((payload.get("semantic_proxy") or {}).get("agreement_rate"))
        for payload in ok_reports
    ]
    semantic_rates = [value for value in semantic_rates if value is not None]
    turn_capture_rates = [
        _safe_float((payload.get("turning_points") or {}).get("capture_rate"))
        for payload in ok_reports
    ]
    turn_capture_rates = [value for value in turn_capture_rates if value is not None]
    low_conf_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("rate"))
        for payload in ok_reports
    ]
    low_conf_rates = [value for value in low_conf_rates if value is not None]
    low_conf_harmful_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("harmful_rate"))
        for payload in ok_reports
    ]
    low_conf_harmful_rates = [value for value in low_conf_harmful_rates if value is not None]
    low_conf_turn_overlap_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("turn_overlap_rate"))
        for payload in ok_reports
    ]
    low_conf_turn_overlap_rates = [value for value in low_conf_turn_overlap_rates if value is not None]
    low_conf_proxy_mismatch_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("proxy_mismatch_rate"))
        for payload in ok_reports
    ]
    low_conf_proxy_mismatch_rates = [value for value in low_conf_proxy_mismatch_rates if value is not None]
    calibrated_low_conf_rates = [
        _safe_float((payload.get("confidence_calibration") or {}).get("calibrated_low_confidence_rate"))
        for payload in ok_reports
    ]
    calibrated_low_conf_rates = [value for value in calibrated_low_conf_rates if value is not None]
    confidence_ece_proxies = [
        _safe_float((payload.get("confidence_calibration") or {}).get("ece_proxy"))
        for payload in ok_reports
    ]
    confidence_ece_proxies = [value for value in confidence_ece_proxies if value is not None]
    confidence_overconfidence_rates = [
        _safe_float((payload.get("confidence_calibration") or {}).get("overconfidence_rate"))
        for payload in ok_reports
    ]
    confidence_overconfidence_rates = [value for value in confidence_overconfidence_rates if value is not None]
    confidence_underconfidence_rates = [
        _safe_float((payload.get("confidence_calibration") or {}).get("underconfidence_rate"))
        for payload in ok_reports
    ]
    confidence_underconfidence_rates = [value for value in confidence_underconfidence_rates if value is not None]
    low_vol_absorption_rates = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("low_volatility_absorption") or {}).get(
                "proxy_mismatch_rate_within_predicted_low_volatility"
            )
        )
        for payload in ok_reports
    ]
    low_vol_absorption_rates = [value for value in low_vol_absorption_rates if value is not None]
    short_run_rates = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("state_persistence") or {}).get(
                "short_run_le_2d_rate"
            )
        )
        for payload in ok_reports
    ]
    short_run_rates = [value for value in short_run_rates if value is not None]
    smoothing_semantic_deltas = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("smoothing_candidate") or {}).get(
                "semantic_agreement_delta"
            )
        )
        for payload in ok_reports
    ]
    smoothing_semantic_deltas = [value for value in smoothing_semantic_deltas if value is not None]
    smoothing_flip_deltas = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("smoothing_candidate") or {}).get(
                "flip_rate_delta"
            )
        )
        for payload in ok_reports
    ]
    smoothing_flip_deltas = [value for value in smoothing_flip_deltas if value is not None]
    as_of_candidates = [
        str(payload.get("trade_date_max") or "")
        for payload in ok_reports
        if str(payload.get("trade_date_max") or "")
    ]

    report["summary"] = {
        "index_count_requested": int(len(requested_symbols)),
        "index_count_ready": int(len(ok_reports)),
        "index_symbols_ready": [str(symbol) for symbol, payload in by_index_symbol.items() if str(payload.get("status") or "") == "ok"],
        "as_of_date_max": max(as_of_candidates) if as_of_candidates else "",
        "semantic_agreement_rate_mean": _mean_float(semantic_rates),
        "turn_capture_rate_mean": _mean_float(turn_capture_rates),
        "low_confidence_rate_mean": _mean_float(low_conf_rates),
        "low_confidence_harmful_rate_mean": _mean_float(low_conf_harmful_rates),
        "low_confidence_turn_overlap_rate_mean": _mean_float(low_conf_turn_overlap_rates),
        "low_confidence_proxy_mismatch_rate_mean": _mean_float(low_conf_proxy_mismatch_rates),
        "calibrated_low_confidence_rate_mean": _mean_float(calibrated_low_conf_rates),
        "confidence_ece_proxy_mean": _mean_float(confidence_ece_proxies),
        "confidence_overconfidence_rate_mean": _mean_float(confidence_overconfidence_rates),
        "confidence_underconfidence_rate_mean": _mean_float(confidence_underconfidence_rates),
        "label_quality_low_volatility_absorption_mismatch_rate_mean": _mean_float(low_vol_absorption_rates),
        "label_quality_short_run_le_2d_rate_mean": _mean_float(short_run_rates),
        "label_quality_smoothing_semantic_delta_mean": _mean_float(smoothing_semantic_deltas),
        "label_quality_smoothing_flip_rate_delta_mean": _mean_float(smoothing_flip_deltas),
        "multi_index_divergence_rate_mean": _safe_float(multi_index_divergence.get("daily_divergence_rate_mean")),
        "error_count": int(len(errors)),
    }
    report["index_minute_30m_validation_read"] = _build_index_minute_30m_validation_read(
        as_of_date=str(report["summary"].get("as_of_date_max") or "")
    )
    minute_validation = report["index_minute_30m_validation_read"]
    if isinstance(minute_validation, dict):
        report["summary"]["index_minute_30m_validation_status"] = minute_validation.get("status")
        report["summary"]["index_minute_30m_ready_count"] = minute_validation.get("ready_count")
        report["summary"]["index_minute_30m_required_count"] = minute_validation.get("required_count")
    market_breadth, market_breadth_path = _load_market_breadth_daily_snapshot(
        as_of_date=str(report["summary"].get("as_of_date_max") or "")
    )
    market_breadth_confirmation = _build_market_breadth_confirmation(
        market_breadth=market_breadth,
        source_path=market_breadth_path,
    )
    sector_env_validation, sector_env_validation_path = _load_sector_env_validation_snapshot()
    report["market_breadth_confirmation"] = market_breadth_confirmation
    report["summary"]["market_breadth_crosscheck_signal"] = market_breadth_confirmation.get("crosscheck_signal")
    report["summary"]["market_breadth_health_state"] = market_breadth_confirmation.get("health_state")
    report["summary"]["market_breadth_direction_warning"] = market_breadth_confirmation.get(
        "market_env_direction_warning"
    )
    report["market_sector_state_framework_review"] = _build_market_sector_state_framework_review(
        by_index_symbol=by_index_symbol,
        market_breadth_confirmation=market_breadth_confirmation,
    )
    report["multi_index_axis_consensus_review"] = _build_multi_index_axis_consensus_review(by_index_symbol)
    report["confidence_system_review"] = _build_multi_index_confidence_system_review(by_index_symbol)
    confidence_system_summary = report["confidence_system_review"]
    if isinstance(confidence_system_summary, dict):
        report["summary"]["probability_top2_margin_mean"] = confidence_system_summary.get(
            "probability_top2_margin_mean"
        )
        report["summary"]["probability_flat_distribution_rate_mean"] = (
            confidence_system_summary.get("probability_flat_distribution_rate_mean")
        )
        report["summary"]["probability_normalized_entropy_mean"] = (
            confidence_system_summary.get("probability_normalized_entropy_mean")
        )
        report["summary"]["axis_direction_unclear_rate_lt_0_10_mean"] = (
            confidence_system_summary.get("axis_direction_unclear_rate_lt_0_10_mean")
        )
        report["summary"]["axis_volatility_unclear_rate_lt_0_10_mean"] = (
            confidence_system_summary.get("axis_volatility_unclear_rate_lt_0_10_mean")
        )
        report["summary"]["axis_legacy_cross_axis_flat_rate_lt_0_10_mean"] = (
            confidence_system_summary.get("axis_legacy_cross_axis_flat_rate_lt_0_10_mean")
        )
        report["summary"]["axis_formal_two_axis_uncertain_rate_mean"] = (
            confidence_system_summary.get("axis_formal_two_axis_uncertain_rate_mean")
        )
        report["summary"]["axis_formal_legacy_allows_axis_blocks_rate_mean"] = (
            confidence_system_summary.get("axis_formal_legacy_allows_axis_blocks_rate_mean")
        )
        report["summary"]["axis_formal_legacy_blocks_axis_allows_rate_mean"] = (
            confidence_system_summary.get("axis_formal_legacy_blocks_axis_allows_rate_mean")
        )
    report["weak_supervision_label_candidate_review"] = _build_multi_index_weak_supervision_label_review(
        by_index_symbol
    )
    report["market_env_label_candidate_paired_review"] = _build_multi_index_label_candidate_paired_review(
        by_index_symbol
    )
    report["transition_axis_weak_label_review"] = _build_multi_index_transition_axis_review(by_index_symbol)
    report["low_volatility_boundary_confidence_review"] = (
        _build_multi_index_low_volatility_boundary_confidence_review(by_index_symbol)
    )
    report["low_volatility_taxonomy_consensus_review"] = _build_low_volatility_taxonomy_consensus_review(
        by_index_symbol
    )
    report["low_volatility_label_governance_review"] = (
        _build_low_volatility_label_governance_review(report)
    )
    report["low_volatility_rebuild_candidate_spec_review"] = (
        _build_low_volatility_rebuild_candidate_spec_review(report)
    )
    report["location_axis_standalone_validation_review"] = (
        _build_location_axis_standalone_validation_review(frames_by_symbol=frames_by_symbol)
    )
    report["market_env_axis_accuracy_priority_review"] = _build_market_env_axis_accuracy_priority_review(report)
    report["market_env_trend_transition_mainline_review"] = (
        _build_market_env_trend_transition_mainline_review(report)
    )
    report["trend_axis_semantic_mismatch_window_review"] = (
        _build_trend_axis_semantic_mismatch_window_review(report)
    )
    report["trend_axis_top_mismatch_window_sample_review"] = (
        _build_trend_axis_top_mismatch_window_sample_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
        )
    )
    report["direction_axis_shadow_candidate_review"] = (
        _build_direction_axis_shadow_candidate_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["confidence_improvement_feasibility_review"] = (
        _build_confidence_improvement_feasibility_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["probability_top1_label_semantic_boundary_candidate_review"] = (
        _build_probability_top1_label_semantic_boundary_candidate_review(report)
    )
    report["transition_axis_miss_false_positive_profile_review"] = (
        _build_transition_axis_miss_false_positive_profile_review(report)
    )
    report["axis_observation_candidate_spec_review"] = _build_axis_observation_candidate_spec_review(report)
    report["location_axis_rl_observation_contract_precheck_review"] = (
        _build_location_axis_rl_observation_contract_precheck_review(report)
    )
    report["confidence_stability_axis_funnel_review"] = _build_confidence_stability_axis_funnel_review(report)
    report["market_env_five_axis_acceptance_review"] = (
        _build_market_env_five_axis_acceptance_review(report)
    )
    report["recent_probability_state_no_write_evaluation_review"] = (
        _build_recent_probability_state_no_write_evaluation_review(report)
    )
    report["four_weak_axis_evaluation_method_review"] = (
        _build_four_weak_axis_evaluation_method_review(report)
    )
    report["source_traceability_gap_review"] = _build_source_traceability_gap_review(report)
    report["confidence_stability_axis_repair_strategy_review"] = (
        _build_confidence_stability_axis_repair_strategy_review(report)
    )
    report["confidence_probability_trace_precheck_review"] = (
        _build_confidence_probability_trace_precheck_review(report)
    )
    report["confidence_probability_flatness_calibration_review"] = (
        _build_confidence_probability_flatness_calibration_review(report)
    )
    report["market_env_four_axis_repair_focus_review"] = (
        _build_market_env_four_axis_repair_focus_review(report)
    )
    report["market_env_four_axis_boundary_candidate_review"] = (
        _build_market_env_four_axis_boundary_candidate_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
            sector_env_validation=sector_env_validation,
            sector_env_validation_source_path=sector_env_validation_path,
        )
    )
    report["market_env_model_label_repair_design_review"] = (
        _build_market_env_model_label_repair_design_review(report)
    )
    report["market_env_input_probability_consistency_review"] = (
        _build_market_env_input_probability_consistency_review(report)
    )
    report["market_env_axis_probability_contract_design_review"] = (
        _build_market_env_axis_probability_contract_design_review(report)
    )
    report["market_env_probability_observation_candidate_rows_review"] = (
        _build_market_env_probability_observation_candidate_rows_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
        )
    )
    report["market_env_probability_vs_label_offline_ablation_design_review"] = (
        _build_market_env_probability_vs_label_offline_ablation_design_review(report)
    )
    report["market_env_probability_vs_label_offline_ablation_readout_review"] = (
        _build_market_env_probability_vs_label_offline_ablation_readout_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["probability_market_unification_migration_audit_review"] = (
        _build_probability_market_unification_migration_audit_review(report)
    )
    report["rl_observation_probability_vs_legacy_offline_ablation_design_review"] = (
        _build_rl_observation_probability_vs_legacy_offline_ablation_design_review(report)
    )
    report["rl_observation_probability_vs_legacy_offline_ablation_readout_review"] = (
        _build_rl_observation_probability_vs_legacy_offline_ablation_readout_review(report)
    )
    report["market_env_shadow_training_spec_review"] = (
        _build_market_env_shadow_training_spec_review(report)
    )
    report["low_volatility_trend_down_neutral_boundary_review"] = (
        _build_low_volatility_trend_down_neutral_boundary_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["low_volatility_boundary_feature_expression_review"] = (
        _build_low_volatility_boundary_feature_expression_review(report)
    )
    report["low_volatility_trend_label_boundary_repair_plan_review"] = (
        _build_low_volatility_trend_label_boundary_repair_plan_review(report)
    )
    report["low_volatility_downtrend_boundary_shadow_replay_review"] = (
        _build_low_volatility_downtrend_boundary_shadow_replay_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["low_volatility_downtrend_annual_reversal_rootcause_review"] = (
        _build_low_volatility_downtrend_annual_reversal_rootcause_review(report)
    )
    report["low_volatility_shadow_candidate_daily_rows_review"] = (
        _build_low_volatility_shadow_candidate_daily_rows_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["low_volatility_shadow_candidate_history_validation_review"] = (
        _build_low_volatility_shadow_candidate_history_validation_review(
            report["low_volatility_shadow_candidate_daily_rows_review"]
        )
    )
    report["recommendations"] = _build_recommendations(by_index_symbol, multi_index_divergence, cfg)
    if errors:
        report["errors"] = errors

    if ok_reports and not errors:
        report["status"] = "ok"
    elif ok_reports:
        report["status"] = "attention"
    else:
        report["status"] = "no_data"

    if write:
        MARKET_ENV_VALIDATION_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        history_day = str(report["summary"].get("as_of_date_max") or "unknown")
        history_path = MARKET_ENV_VALIDATION_HISTORY_DIR / f"{history_day}_{report['run_id']}_market_env_validation.json"
        report["artifacts"] = {
            "last": str(MARKET_ENV_VALIDATION_LAST_PATH).replace("\\", "/"),
            "history": str(history_path).replace("\\", "/"),
        }
        _safe_write_json(MARKET_ENV_VALIDATION_LAST_PATH, report)
        _safe_write_json(history_path, report)

    return report


__all__ = [
    "MARKET_ENV_VALIDATION_HISTORY_DIR",
    "MARKET_ENV_VALIDATION_LAST_PATH",
    "MARKET_ENV_VALIDATION_SCHEMA_VERSION",
    "ValidationConfig",
    "build_rl_observation_probability_candidate_export_payload",
    "build_market_env_shadow_training_manifest_payload",
    "build_low_volatility_shadow_candidate_research_payload",
    "generate_market_env_validation_report",
    "write_rl_observation_probability_candidate_export_artifact",
    "write_market_env_shadow_training_manifest_artifact",
    "write_low_volatility_shadow_candidate_research_artifact",
]
