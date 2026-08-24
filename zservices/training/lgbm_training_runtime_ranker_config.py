"""
文件路径：zservices/training/lgbm_training_runtime_ranker_config.py
文件名：lgbm_training_runtime_ranker_config.py
文件职责：承接 LGBM ranker 训练的特征契约、特征范围、训练窗口与样本权重规划逻辑。
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, TypedDict

import numpy as np

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN,
    STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DESIGN_VERSION,
    STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_FORMAL_TRAINING_HORIZON_DAYS_BY_TRADER,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
    STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
)
from share.utils.json_mapping import as_json_dict as _json_dict
from share.utils.stock_selection_feature_builders import (
    ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES,
    LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES,
    SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES,
    STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE,
    STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
    STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES,
)
from zinfra.logging import get_logger

LGBM_RUNTIME_MARKET_ENV_HELPER_EXCEPTIONS = (
    AttributeError,
    IndexError,
    KeyError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RUNTIME_PROGRESS_EMIT_EXCEPTIONS = (TypeError, ValueError)
LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS = (
    AttributeError,
    FloatingPointError,
    RuntimeError,
    TypeError,
    ValueError,
)
_STABLE_ONLY_MARKET_HEAT_FEATURE_NAMES = ("relative_strength_20d", "volume_ratio_10d")
logger = get_logger(__name__)
JsonDict = dict[str, object]

LGBM_TARGET_ENCODING_DEFAULT = "per_group_quantile_0_4"
LGBM_TARGET_ENCODING_EQUAL_FREQUENCY_V1 = "per_group_equal_frequency_0_4_v1"
_LGBM_RECIPE_IDENTITY_SCHEMA_VERSION = "lgbm_formal_recipe_identity_v2_target_encoding"
_LGBM_RECIPE_IDENTITY_FIELDS = (
    "target_encoding",
    "risk_adjusted_label",
    "risk_adjusted_epsilon",
    "industry_neutral_label",
    "train_window_months",
    "val_window_months",
    "test_window_months",
    "feature_warmup_trading_days",
    "sample_time_decay_enabled",
    "sample_time_decay_half_life_days",
    "sample_time_decay_weight_min",
    "sample_time_decay_weight_max",
    "market_state_weight_enabled",
    "market_state_weight_profile",
    "training_profile_id",
    "excluded_feature_groups",
    "excluded_features",
    "feature_scope_spec_by_trader",
    "label_spec_overrides_by_trader",
    "new_feature_coverage_gate_mode",
    "allow_experimental_research_label_families",
    "feature_set_version_override",
    "feature_cols_override",
    "lgbm_ranker_overrides",
    "lgbm_ranker_overrides_by_trader",
)


def build_lgbm_recipe_identity(payload: Mapping[str, object] | None) -> JsonDict:
    """Return one canonical identity for the immutable formal training recipe.

    Date ranges and deployment refit markers are deliberately excluded: they
    describe the evaluation/deployment window, while this identity protects
    the recipe that the paired OOS comparison is meant to authorize.
    """
    raw = dict(payload or {})
    snapshot = raw.get("training_parameter_snapshot")
    snapshot_payload = dict(snapshot) if isinstance(snapshot, Mapping) else {}
    merged = {**raw, **snapshot_payload}
    if "feature_scope_spec_by_trader" not in merged:
        merged["feature_scope_spec_by_trader"] = merged.get("feature_scope_by_trader", {})
    defaults: JsonDict = {
        "target_encoding": LGBM_TARGET_ENCODING_DEFAULT,
        "risk_adjusted_label": False,
        "risk_adjusted_epsilon": 0.005,
        "industry_neutral_label": True,
        "train_window_months": 6,
        "val_window_months": 1,
        "test_window_months": 1,
        "feature_warmup_trading_days": 80,
        "sample_time_decay_enabled": False,
        "sample_time_decay_half_life_days": 42,
        "sample_time_decay_weight_min": 0.35,
        "sample_time_decay_weight_max": 1.0,
        "market_state_weight_enabled": False,
        "market_state_weight_profile": "",
        "training_profile_id": "",
        "excluded_feature_groups": [],
        "excluded_features": [],
        "feature_scope_spec_by_trader": {},
        "label_spec_overrides_by_trader": {},
        "new_feature_coverage_gate_mode": "strict",
        "allow_experimental_research_label_families": False,
        "feature_set_version_override": None,
        "feature_cols_override": None,
        "lgbm_ranker_overrides": {},
        "lgbm_ranker_overrides_by_trader": {},
    }
    fields = {key: merged.get(key, default) for key, default in defaults.items()}
    canonical = json.dumps(fields, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str)
    return {
        "schema_version": _LGBM_RECIPE_IDENTITY_SCHEMA_VERSION,
        "identity_scope": "canonical_formal_recipe_sha256_v1",
        "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "fields": fields,
    }


def encode_rank_labels_legacy_0_4(values: list[float]) -> list[int]:
    """Preserve the historical singleton-top relevance encoding exactly."""
    size = len(values)
    if size <= 0:
        return []
    if size == 1:
        return [0]
    order = sorted(range(size), key=lambda index: (float(values[index]), index))
    encoded = [0] * size
    denominator = float(size - 1)
    for rank_position, original_index in enumerate(order):
        encoded[original_index] = int(min(4, max(0, int(float(rank_position) / denominator * 4.0 + 1e-9))))
    return encoded


def encode_rank_labels_equal_frequency_0_4_v1(values: list[float]) -> list[int]:
    """Encode deterministic rank positions into five equal-frequency buckets."""
    size = len(values)
    if size <= 0:
        return []
    if size == 1:
        return [0]
    order = sorted(range(size), key=lambda index: (float(values[index]), index))
    encoded = [0] * size
    for rank_position, original_index in enumerate(order):
        encoded[original_index] = min(4, int(rank_position * 5 // size))
    return encoded


def resolve_lgbm_target_encoder(target_encoding: str | None) -> Callable[[list[float]], list[int]]:
    """Resolve one stable target-encoding identity or fail closed."""
    encoding_id = str(target_encoding or LGBM_TARGET_ENCODING_DEFAULT).strip()
    encoders: dict[str, Callable[[list[float]], list[int]]] = {
        LGBM_TARGET_ENCODING_DEFAULT: encode_rank_labels_legacy_0_4,
        LGBM_TARGET_ENCODING_EQUAL_FREQUENCY_V1: encode_rank_labels_equal_frequency_0_4_v1,
    }
    try:
        return encoders[encoding_id]
    except KeyError as exc:
        raise ValueError(f"unknown_lgbm_target_encoding:{encoding_id}") from exc


class LgbmFeatureContract(TypedDict):
    feature_set_version: str
    feature_cols: list[str]
    feature_contract_source: str


class LgbmTrainWindow(TypedDict):
    train_month_start: int
    train_month_end: int
    val_month_start: int
    val_month_end: int
    test_month_start: int
    test_month_end: int
    train_window_months: int
    val_window_months: int
    test_window_months: int
    start_yyyymmdd: str
    end_yyyymmdd: str


class MarketState(TypedDict, total=False):
    anchor_as_of_date: str
    market_env_probability_vector: list[float]
    market_env_confidence: float


class FeatureScopeSpecNormalized(TypedDict):
    by_trader: dict[str, JsonDict]
    scope_evidence_run_ids: list[str]
    scope_decision_note: str
    paired_control_run_id: str
    paired_control_role: str


class FeatureScopeResolved(TypedDict):
    feature_cols: list[str]
    excluded_feature_groups: list[str]
    excluded_features: list[str]
    resolved_excluded_feature_names: list[str]
    feature_scope_signature: str


class FeatureScopeTracking(TypedDict, total=False):
    feature_scope_by_trader: dict[str, str]
    feature_scope_signature_by_trader: dict[str, str]
    feature_scope_details_by_trader: dict[str, JsonDict]
    scope_evidence_run_ids: list[str]
    scope_decision_note: str
    paired_control_run_id: str
    paired_control_role: str
    aggregate_feature_scope_signature: str


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    if isinstance(value, list):
        return list(value)
    if isinstance(value, tuple):
        return list(value)
    return []


def _int_or_zero(value: object) -> int:
    try:
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return int(value) if math.isfinite(value) else 0
        if isinstance(value, str):
            return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0
    return 0


def _float_or_zero(value: object) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return 0.0
        result = float(value)
        return float(result) if math.isfinite(result) else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _array_list_parts_or_none(value: object) -> dict[str, list[np.ndarray]] | None:
    if not isinstance(value, Mapping):
        return None
    out: dict[str, list[np.ndarray]] = {}
    for key, raw_items in value.items():
        if not isinstance(raw_items, list):
            continue
        out[str(key)] = [np.asarray(item) for item in raw_items]
    return out


class _EnsureStockBehaviorRangeReady(Protocol):
    def __call__(
        self,
        *,
        start_date: str,
        end_date: str,
        allow_refresh: bool = True,
        refresh_reason: str = "",
    ) -> Mapping[str, object]: ...


class _RankerDatasetConfigLike(Protocol):
    @property
    def feature_cols(self) -> tuple[str, ...] | list[str]: ...


class _FeatureCoverageGateFn(Protocol):
    def __call__(
        self,
        *,
        X: np.ndarray,
        feature_cols: tuple[str, ...],
        base_feature_cols: tuple[str, ...],
        min_non_nan_ratio: float,
        feature_supply_registry: Mapping[str, Mapping[str, object]],
    ) -> Mapping[str, object]: ...


class _RankerPredictModelLike(Protocol):
    def predict(self, X: np.ndarray) -> np.ndarray: ...


class _FutureReturnDiagnosticsFn(Protocol):
    def __call__(
        self,
        *,
        scores: np.ndarray,
        group_sizes: list[int],
        future_return_parts: dict[str, list[np.ndarray]] | None,
        future_max_drawdown_parts: dict[str, list[np.ndarray]] | None,
        group_symbols_parts: list[object] | None,
        group_as_of_dates: list[str],
        runtime_dir: str | Path | None,
    ) -> Mapping[str, object]: ...


class _AsPosixPathLike(Protocol):
    def as_posix(self) -> str: ...


def _default_lgbm_trader_horizon_days() -> dict[str, int]:
    return dict(STOCK_SELECTION_LGBM_FORMAL_TRAINING_HORIZON_DAYS_BY_TRADER)


def _default_lgbm_ranker_feature_cols() -> list[str]:
    return [
        # v2 (OHLCV)
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
        # A1: fundamental (daily_basic snapshot)
        "pe_ttm",
        "pb",
        "ps_ttm",
        "dv_ttm",
        "turnover_rate_f",
        "total_mv_log",
        "circ_mv_log",
        # A2: industry
        "industry_code",
        # A3: margin
        "margin_balance_ratio",
        "margin_buy_chg_5d",
        # A4: fina_indicator (quarterly PIT)
        "roe",
        "gross_margin",
        "debt_to_assets",
        "ocf_to_or",
        "current_ratio",
        # v5: 趋势结构 / 风险收益比
        "ma_spread_5_20",
        "ma_spread_20_60",
        "trend_persistence_10d",
        "pullback_from_20d_high",
        "upside_capture_5d",
        "downside_capture_5d",
        "mfe_5d",
        "mae_5d",
        "profit_loss_asymmetry_5d",
        # v6: 板块热度 / Top3 资金流
        "sector_pct_change",
        "sector_turnover_rate",
        "sector_count",
        "industry_net_amount",
        "industry_flow_balance_ratio",
        "industry_net_amount_per_company",
        "concept_net_amount",
        "concept_flow_balance_ratio",
        "sector_heat_strength",
        "sector_heat_persistence",
        "sector_breadth_ratio",
        "sector_concentration_hhi",
        # v7: MarketEnv 概率市场表达（只保留概率核心；五轴候选字段已降级为诊断专用）
        "market_env_prob_high_volatility",
        "market_env_prob_low_volatility",
        "market_env_prob_trend_up",
        "market_env_prob_trend_down",
        "market_env_prob_neutral",
        "market_env_probability_top1",
        "market_env_probability_top2_margin",
        "market_env_probability_entropy",
        "market_env_probability_missing_flag",
        # v5: 股性
        "amplitude_mean_20d",
        "gap_up_freq_20d",
        "limit_up_like_freq_60d",
        "long_upper_shadow_freq_20d",
        "long_lower_shadow_freq_20d",
        "turnover_spike_freq_20d",
        "return_skew_20d",
        "crash_tail_ratio_20d",
    ]


def _resolve_lgbm_ranker_feature_contract(
    *,
    requested_feature_set_version: str | None = None,
    requested_feature_cols: list[str] | tuple[str, ...] | None = None,
) -> LgbmFeatureContract:
    base_feature_cols = _default_lgbm_ranker_feature_cols()
    feature_set_version = str(requested_feature_set_version or STOCK_SELECTION_LGBM_FEATURE_SET_VERSION).strip()
    if not feature_set_version:
        feature_set_version = STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
    if requested_feature_cols is not None:
        feature_cols = [str(item) for item in list(requested_feature_cols or []) if str(item).strip()]
        if not feature_cols:
            raise ValueError("feature_cols_override_empty")
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": feature_cols,
            "feature_contract_source": "explicit_override",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v7_sector_resonance_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v8_large_order_flow_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v9_structure_intent_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v10_1_market_heat_plus_structure_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v10_2a_market_heat_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v10_2b_structure_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "formal_v11_structure_stable_heat",
        }
    if feature_set_version in {
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    }:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": (
                "formal_v11_1_energy_profile_trader_specific"
                if feature_set_version
                in {
                    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
                    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
                }
                else "candidate_v11_1_energy_profile_preset"
            ),
        }
    if feature_set_version != STOCK_SELECTION_LGBM_FEATURE_SET_VERSION:
        raise ValueError(f"unsupported_lgbm_feature_set_version:{feature_set_version}")
    return {
        "feature_set_version": STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
        "feature_cols": base_feature_cols,
        "feature_contract_source": "formal_default",
    }


def _base_v2_lgbm_ranker_feature_cols() -> tuple[str, ...]:
    return (
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
    )


def _emit_lgbm_ranker_progress(payload: Mapping[str, object]) -> None:
    try:
        logger.info(
            "lgbm_ranker_progress %s",
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
        )
    except LGBM_RUNTIME_PROGRESS_EMIT_EXCEPTIONS:
        return


def _shift_yyyymm(yyyymm: int, delta_months: int) -> int:
    year = int(yyyymm) // 100
    month = int(yyyymm) % 100
    month_index = year * 12 + (month - 1) + int(delta_months)
    new_year = month_index // 12
    new_month = month_index % 12 + 1
    return int(new_year * 100 + new_month)


def _yyyymm_to_first_day(yyyymm: int) -> str:
    year = int(yyyymm) // 100
    month = int(yyyymm) % 100
    return f"{year:04d}{month:02d}01"


def _resolve_lgbm_train_window(
    *,
    max_month: int,
    max_date_yyyymmdd: str,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
) -> LgbmTrainWindow:
    train_window = int(train_window_months)
    val_window = int(val_window_months)
    test_window = int(test_window_months)
    if train_window < int(val_window + test_window + 2):
        raise ValueError("train_window_months_too_small_for_val_test")
    train_span = int(train_window - val_window - test_window)
    test_end = int(max_month)
    test_start = _shift_yyyymm(test_end, -(test_window - 1))
    val_end = _shift_yyyymm(test_start, -1)
    val_start = _shift_yyyymm(val_end, -(val_window - 1))
    train_end = _shift_yyyymm(val_start, -1)
    train_start = _shift_yyyymm(train_end, -(train_span - 1))
    return {
        "train_month_start": int(train_start),
        "train_month_end": int(train_end),
        "val_month_start": int(val_start),
        "val_month_end": int(val_end),
        "test_month_start": int(test_start),
        "test_month_end": int(test_end),
        "train_window_months": int(train_window),
        "val_window_months": int(val_window),
        "test_window_months": int(test_window),
        "start_yyyymmdd": _yyyymm_to_first_day(train_start),
        "end_yyyymmdd": str(max_date_yyyymmdd),
    }


def _safe_market_code(value: object) -> int | None:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return None
        x = float(value)
        if not math.isfinite(x):
            return None
        return int(round(x))
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_group_market_state(*, X_group: np.ndarray, feature_index: dict[str, int]) -> MarketState | None:
    try:
        if X_group is None or getattr(X_group, "shape", (0, 0))[0] <= 0:
            return None
        row = X_group[0]
        prob_names = [
            "market_env_prob_high_volatility",
            "market_env_prob_low_volatility",
            "market_env_prob_trend_up",
            "market_env_prob_trend_down",
            "market_env_prob_neutral",
        ]
        probs: list[float] = []
        for name in prob_names:
            if name not in feature_index:
                return None
            try:
                value = float(row[feature_index[name]])
            except (IndexError, TypeError, ValueError, OverflowError):
                value = 0.0
            probs.append(float(value) if math.isfinite(value) else 0.0)
        if not any(value > 0.0 for value in probs):
            return None
        top2_margin = 0.0
        if "market_env_probability_top2_margin" in feature_index:
            try:
                top2_margin = float(row[feature_index["market_env_probability_top2_margin"]])
            except (IndexError, TypeError, ValueError, OverflowError):
                top2_margin = 0.0
        confidence = float(max(0.0, min(1.0, top2_margin if math.isfinite(top2_margin) else 0.0)))
        return {
            "market_env_probability_vector": probs,
            "market_env_confidence": confidence,
        }
    except LGBM_RUNTIME_MARKET_ENV_HELPER_EXCEPTIONS:
        return None


def _resolve_anchor_market_state(
    *,
    group_as_of_dates: dict[str, list[str]],
    parts_X: dict[str, list[np.ndarray]],
    feature_cols: list[str],
    anchor_splits: Sequence[str] = ("train",),
) -> MarketState | None:
    feature_index = {str(col): idx for idx, col in enumerate(list(feature_cols or []))}
    latest_date = ""
    latest_state: MarketState | None = None
    for split in anchor_splits:
        dates = list((group_as_of_dates or {}).get(split) or [])
        groups = list((parts_X or {}).get(split) or [])
        for as_of_date, X_group in zip(dates, groups, strict=False):
            day = str(as_of_date or "")
            if not day or day < latest_date:
                continue
            state = _extract_group_market_state(X_group=X_group, feature_index=feature_index)
            if state is None:
                continue
            latest_date = day
            latest_state = {"anchor_as_of_date": day, **state}
    return latest_state


def _resolve_latest_group_as_of_date(
    group_as_of_dates: Mapping[str, object],
    *,
    anchor_splits: Sequence[str] = ("train",),
) -> str:
    """Return the latest valid group date without depending on MarketEnv coverage."""

    latest_date = ""
    for split in anchor_splits:
        raw_dates = group_as_of_dates.get(split) if isinstance(group_as_of_dates, Mapping) else None
        for raw_date in _list_or_empty(raw_dates):
            day = str(raw_date or "")
            try:
                datetime.strptime(day, "%Y-%m-%d")
            except ValueError:
                continue
            if day > latest_date:
                latest_date = day
    return latest_date


def _calc_time_decay_multiplier(
    *,
    as_of_date: str,
    anchor_as_of_date: str,
    enabled: bool,
    half_life_days: int,
    weight_min: float,
    weight_max: float,
) -> float:
    if not bool(enabled):
        return 1.0
    try:
        base_dt = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
        anchor_dt = datetime.strptime(str(anchor_as_of_date), "%Y-%m-%d").date()
        age_days = max(0, int((anchor_dt - base_dt).days))
    except ValueError:
        return 1.0
    hl = max(1, int(half_life_days))
    raw = float(2.0 * math.exp(-math.log(2.0) * float(age_days) / float(hl)))
    return float(min(float(weight_max), max(float(weight_min), raw)))


def _calc_market_state_multiplier(
    *,
    sample_state: Mapping[str, object] | None,
    anchor_state: Mapping[str, object] | None,
    enabled: bool,
    profile: str,
) -> tuple[float, str]:
    if not bool(enabled):
        return 1.0, "disabled"
    if str(profile or "") != "market_state_soft_v1":
        return 1.0, "unsupported_profile"
    if not isinstance(sample_state, Mapping) or not isinstance(anchor_state, Mapping):
        return 1.0, "missing_state"

    sample_probs = [_float_or_zero(item) for item in _list_or_empty(sample_state.get("market_env_probability_vector"))]
    anchor_probs = [_float_or_zero(item) for item in _list_or_empty(anchor_state.get("market_env_probability_vector"))]
    if len(sample_probs) != len(anchor_probs) or not sample_probs:
        return 1.0, "missing_state"
    l1_distance = sum(abs(lhs - rhs) for lhs, rhs in zip(sample_probs, anchor_probs, strict=True))
    sim = float(max(0.0, min(1.0, 1.0 - l1_distance / 2.0)))
    confidence = min(
        _float_or_zero(sample_state.get("market_env_confidence")),
        _float_or_zero(anchor_state.get("market_env_confidence")),
    )
    confidence = float(max(0.0, min(1.0, confidence)))
    if sim >= 0.84:
        base = 1.22
        bucket = "high"
    elif sim >= 0.55:
        base = 1.08
        bucket = "mid"
    else:
        base = 0.92
        bucket = "low"
    weight = float(1.0 + (float(base) - 1.0) * confidence)
    return weight, bucket


def _build_sample_weights_for_ranker(
    *,
    group_as_of_dates: dict[str, list[str]],
    parts_X: dict[str, list[np.ndarray]],
    group_sizes: dict[str, list[int]],
    feature_cols: list[str],
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    anchor_splits: Sequence[str] = ("train",),
    anchor_policy: str = STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
) -> tuple[dict[str, np.ndarray], JsonDict]:
    resolved_anchor_splits = tuple(str(split).strip() for split in anchor_splits)
    if not resolved_anchor_splits or len(set(resolved_anchor_splits)) != len(resolved_anchor_splits) or any(split not in {"train", "val", "test"} for split in resolved_anchor_splits):
        raise ValueError("invalid_sample_weight_anchor_splits")
    anchor_state = _resolve_anchor_market_state(
        group_as_of_dates=group_as_of_dates,
        parts_X=parts_X,
        feature_cols=feature_cols,
        anchor_splits=resolved_anchor_splits,
    )
    # Recency is a property of the dated training groups, not of MarketEnv
    # availability. A missing MarketEnv vector may disable only its own soft
    # multiplier; it must not flatten the configured time-decay curve.
    anchor_as_of_date = _resolve_latest_group_as_of_date(
        group_as_of_dates,
        anchor_splits=resolved_anchor_splits,
    )
    feature_index = {str(col): idx for idx, col in enumerate(list(feature_cols or []))}
    weights_by_split: dict[str, np.ndarray] = {}
    split_summary: JsonDict = {}
    total_group_count = 0
    effective_market_state_group_count = 0
    for split in ("train", "val", "test"):
        split_weights: list[np.ndarray] = []
        time_terms: list[float] = []
        market_terms: list[float] = []
        bucket_counts = {"high": 0, "mid": 0, "low": 0, "disabled": 0, "missing_state": 0, "unsupported_profile": 0}
        dates = list((group_as_of_dates or {}).get(split) or [])
        groups = list((parts_X or {}).get(split) or [])
        sizes = list((group_sizes or {}).get(split) or [])
        if len(dates) != len(groups) or len(groups) != len(sizes):
            raise ValueError(f"sample_weight_group_alignment_invalid:{split}")
        for as_of_date, X_group, sz in zip(dates, groups, sizes, strict=True):
            group_size = int(sz or 0)
            if group_size <= 0:
                raise ValueError(f"sample_weight_group_size_invalid:{split}")
            if int(getattr(X_group, "shape", (0,))[0]) != group_size:
                raise ValueError(f"sample_weight_group_row_count_mismatch:{split}")
            time_mult = _calc_time_decay_multiplier(
                as_of_date=str(as_of_date or ""),
                anchor_as_of_date=str(anchor_as_of_date or as_of_date or ""),
                enabled=bool(sample_time_decay_enabled),
                half_life_days=int(sample_time_decay_half_life_days),
                weight_min=float(sample_time_decay_weight_min),
                weight_max=float(sample_time_decay_weight_max),
            )
            sample_state = _extract_group_market_state(X_group=X_group, feature_index=feature_index)
            market_mult, bucket = _calc_market_state_multiplier(
                sample_state=sample_state,
                anchor_state=anchor_state,
                enabled=bool(market_state_weight_enabled),
                profile=str(market_state_weight_profile or ""),
            )
            bucket_counts[str(bucket)] = int(bucket_counts.get(str(bucket), 0)) + 1
            if split in resolved_anchor_splits:
                total_group_count += 1
                if str(bucket) in {"high", "mid", "low"}:
                    effective_market_state_group_count += 1
            final_weight = float(time_mult * market_mult)
            split_weights.append(np.full(group_size, final_weight, dtype=float))
            time_terms.append(float(time_mult))
            market_terms.append(float(market_mult))
        weights = np.concatenate(split_weights) if split_weights else np.asarray([], dtype=float)
        weights_by_split[split] = weights
        split_summary[split] = {
            "rows": int(weights.size),
            "groups": int(len(split_weights)),
            "weight_min": float(weights.min()) if weights.size > 0 else None,
            "weight_mean": float(weights.mean()) if weights.size > 0 else None,
            "weight_max": float(weights.max()) if weights.size > 0 else None,
            "time_decay_mean": float(sum(time_terms) / len(time_terms)) if time_terms else None,
            "market_state_weight_mean": float(sum(market_terms) / len(market_terms)) if market_terms else None,
            "market_state_bucket_counts": {k: int(v) for k, v in bucket_counts.items() if int(v) > 0},
        }
    return weights_by_split, {
        "sample_weight_anchor_policy": str(anchor_policy),
        "sample_weight_anchor_splits": list(resolved_anchor_splits),
        "anchor_market_state": _json_dict(anchor_state),
        "time_decay_anchor_as_of_date": str(anchor_as_of_date),
        "sample_time_decay_enabled": bool(sample_time_decay_enabled),
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
        "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
        "market_state_weight_enabled": bool(market_state_weight_enabled),
        "market_state_weight_profile": str(market_state_weight_profile or ""),
        "market_state_total_group_count": int(total_group_count),
        "market_state_effective_group_count": int(effective_market_state_group_count),
        "market_state_weight_effective": bool(market_state_weight_enabled and effective_market_state_group_count > 0),
        "market_state_weight_fallback_reason": (
            "training_groups_missing_state" if market_state_weight_enabled and total_group_count > 0 and effective_market_state_group_count < total_group_count else ""
        ),
        "split_summary": split_summary,
    }


def _resolve_lgbm_training_profile_id(
    *,
    explicit_profile_id: str | None,
    design_version: str,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    feature_scope_signature: str = "",
) -> tuple[str, str]:
    explicit = str(explicit_profile_id or "").strip()
    if explicit:
        return explicit, "cli_explicit"
    is_default = (
        str(design_version) == STOCK_SELECTION_LGBM_DESIGN_VERSION
        and int(train_window_months) == int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS)
        and int(val_window_months) == int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS)
        and int(test_window_months) == int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS)
        and bool(sample_time_decay_enabled) == bool(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED)
        and int(sample_time_decay_half_life_days) == int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS)
        and abs(float(sample_time_decay_weight_min) - float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN)) <= 1e-9
        and abs(float(sample_time_decay_weight_max) - float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX)) <= 1e-9
        and bool(market_state_weight_enabled) == bool(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED)
        and str(market_state_weight_profile or "") == str(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE)
        and not str(feature_scope_signature or "").strip()
    )
    if is_default:
        return STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID, "contract_default"
    derived = (
        f"{str(design_version)}__"
        f"tw{int(train_window_months)}_vw{int(val_window_months)}_te{int(test_window_months)}__"
        f"td{'on' if sample_time_decay_enabled else 'off'}_{int(sample_time_decay_half_life_days)}_"
        f"{float(sample_time_decay_weight_min):.2f}_{float(sample_time_decay_weight_max):.2f}__"
        f"msw{'on' if market_state_weight_enabled else 'off'}_{str(market_state_weight_profile or 'none')}"
    )
    if str(feature_scope_signature or "").strip():
        derived = f"{derived}__{str(feature_scope_signature).strip()}"
    return derived, "derived_from_params"


def _normalize_feature_scope_items(values: object) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in _list_or_empty(values):
        item = str(raw or "").strip().lower()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _build_feature_scope_signature(
    *,
    excluded_feature_groups: list[str],
    excluded_features: list[str],
) -> str:
    tokens: list[str] = []
    if excluded_feature_groups:
        tokens.append(f"fgx_{'_'.join(excluded_feature_groups)}")
    if excluded_features:
        tokens.append(f"fx_{'_'.join(excluded_features)}")
    return "__".join(tokens)


def _build_feature_scope_tracking_by_trader(
    *,
    trader_types: list[str],
    feature_scope_signature: str,
) -> FeatureScopeTracking:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    scope_id = str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
    scope_signature = str(feature_scope_signature or "").strip() or scope_id
    return {
        "feature_scope_by_trader": {str(trader_type): scope_id for trader_type in normalized_traders},
        "feature_scope_signature_by_trader": {str(trader_type): scope_signature for trader_type in normalized_traders},
        "scope_evidence_run_ids": [],
        "scope_decision_note": ("compat_default_shared_scope_all_traders; per-trader factor scope not formally enabled yet"),
    }


def _normalize_feature_scope_spec_by_trader(
    *,
    trader_types: list[str],
    feature_scope_spec_by_trader: Mapping[str, object] | None,
) -> FeatureScopeSpecNormalized:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    payload = _mapping_or_empty(feature_scope_spec_by_trader)
    raw_by_trader_value = payload.get("by_trader")
    raw_by_trader = _mapping_or_empty(raw_by_trader_value)
    normalized_by_trader: dict[str, JsonDict] = {}
    for trader_type in normalized_traders:
        raw_node_value = raw_by_trader.get(trader_type)
        raw_node = _mapping_or_empty(raw_node_value)
        normalized_by_trader[str(trader_type)] = {
            "scope_id": str(raw_node.get("scope_id") or "").strip(),
            "excluded_feature_groups": _normalize_feature_scope_items(raw_node.get("excluded_feature_groups")) if "excluded_feature_groups" in raw_node else None,
            "excluded_features": _normalize_feature_scope_items(raw_node.get("excluded_features")) if "excluded_features" in raw_node else None,
            "fit_reason": str(raw_node.get("fit_reason") or "").strip(),
            "expected_money_improvement": str(raw_node.get("expected_money_improvement") or "").strip(),
            "risk_guardrail": str(raw_node.get("risk_guardrail") or "").strip(),
        }
    return {
        "by_trader": normalized_by_trader,
        "scope_evidence_run_ids": [str(item).strip() for item in _list_or_empty(payload.get("scope_evidence_run_ids")) if str(item).strip()],
        "scope_decision_note": str(payload.get("scope_decision_note") or "").strip(),
        "paired_control_run_id": str(payload.get("paired_control_run_id") or "").strip(),
        "paired_control_role": str(payload.get("paired_control_role") or "").strip(),
    }


def _default_formal_v11_feature_scope_spec_by_trader(
    *,
    trader_types: list[str],
    feature_set_version: str = STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
) -> FeatureScopeSpecNormalized:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    is_v11_1_formal = str(feature_set_version) in {
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    }
    by_trader: dict[str, JsonDict] = {}
    for trader_type in normalized_traders:
        if str(trader_type) == "stable" and is_v11_1_formal:
            by_trader[str(trader_type)] = {
                "scope_id": "stable_v11_1_structure_plus_market_heat_no_energy_v1",
                "excluded_features": list(ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES),
                "fit_reason": "v11.1 shared paired-control 显示 energy profile 明显伤害 stable，因此 stable 保留 v11 结构 + 热度个性边界并排除 energy 字段。",
                "expected_money_improvement": "保留 stable 已验证的 relative_strength_20d / volume_ratio_10d 收益，同时避免 energy profile 对 stable 前排质量的负向扰动。",
                "risk_guardrail": "stable 不消费 amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality。",
            }
        elif str(trader_type) == "stable":
            by_trader[str(trader_type)] = {
                "scope_id": "stable_v11_structure_plus_market_heat_v1",
                "excluded_features": [],
                "fit_reason": "stable paired-control 证据显示 relative_strength_20d / volume_ratio_10d 大幅改善前排真钱质量，并明显降低 60d 伤害。",
                "expected_money_improvement": "stable 在共享结构字段基础上额外使用热度/量能事实，优先改善 5/10/20d 前排收益，并减少 60d 严重负向暴露。",
                "risk_guardrail": "该热度增强只给 stable，避免共享接入伤害 explorer。",
            }
        elif is_v11_1_formal:
            by_trader[str(trader_type)] = {
                "scope_id": f"{trader_type}_v11_1_structure_plus_energy_v1",
                "excluded_features": list(_STABLE_ONLY_MARKET_HEAT_FEATURE_NAMES),
                "fit_reason": "v11.1 shared paired-control 已显示 energy profile 对 trend/opportunistic/explorer 为正向信号，按 trader-specific 个性因子接入。",
                "expected_money_improvement": "保留 B 组结构字段收益，并让非 stable trader 使用放量确认、放量滞涨风险、缩量回调质量等量能画像字段。",
                "risk_guardrail": "trend/opportunistic/explorer 仍不消费 stable 专用 relative_strength_20d / volume_ratio_10d，避免重放 v10.2A 共享伤害。",
            }
        else:
            by_trader[str(trader_type)] = {
                "scope_id": f"{trader_type}_v11_structure_only_v1",
                "excluded_features": list(_STABLE_ONLY_MARKET_HEAT_FEATURE_NAMES),
                "fit_reason": "v10.2A 共享实验显示热度/量能字段伤害 explorer；非 stable 默认只使用 v10.2B 已验证的结构字段。",
                "expected_money_improvement": "保留 B 组共享结构字段收益，避免把 stable 专用热度增强扩散到其他 trader。",
                "risk_guardrail": "trend/opportunistic/explorer 不应消费 relative_strength_20d / volume_ratio_10d，除非后续单独 paired-control 证明有效。",
            }
    return {
        "by_trader": by_trader,
        "scope_evidence_run_ids": [
            "selector_quality_repair__20260515T180157Z",
            "selector_quality_repair__20260515T203719Z",
        ],
        "scope_decision_note": (
            "formal_v11_1: B structure fields are shared for all traders; A market heat fields are stable-only; energy profile fields are trend/opportunistic/explorer-only."
            if is_v11_1_formal
            else ("formal_v11: B structure fields are shared for all traders; A market heat fields are stable-only based on paired-control evidence.")
        ),
        "paired_control_run_id": "",
        "paired_control_role": "",
    }


def _merge_feature_scope_spec_with_formal_baseline(
    *,
    trader_types: list[str],
    formal_baseline: Mapping[str, object],
    experiment_overlay: Mapping[str, object],
) -> FeatureScopeSpecNormalized:
    """Apply a scope experiment as an additive delta to the current formal scope."""
    normalized_traders = _normalize_feature_scope_items(trader_types)
    baseline = _normalize_feature_scope_spec_by_trader(
        trader_types=normalized_traders,
        feature_scope_spec_by_trader=formal_baseline,
    )
    overlay = _normalize_feature_scope_spec_by_trader(
        trader_types=normalized_traders,
        feature_scope_spec_by_trader=experiment_overlay,
    )
    baseline_by_trader = _mapping_or_empty(baseline.get("by_trader"))
    overlay_by_trader = _mapping_or_empty(overlay.get("by_trader"))
    merged_by_trader: dict[str, JsonDict] = {}
    for trader_type in normalized_traders:
        baseline_node = _json_dict(baseline_by_trader.get(trader_type))
        overlay_node = _json_dict(overlay_by_trader.get(trader_type))
        merged_node = dict(baseline_node)
        for field_name in ("excluded_feature_groups", "excluded_features"):
            baseline_values = _normalize_feature_scope_items(baseline_node.get(field_name))
            overlay_value = overlay_node.get(field_name)
            overlay_values = _normalize_feature_scope_items(overlay_value) if overlay_value is not None else []
            merged_node[field_name] = _normalize_feature_scope_items([*baseline_values, *overlay_values])
        for field_name in (
            "scope_id",
            "fit_reason",
            "expected_money_improvement",
            "risk_guardrail",
        ):
            overlay_value = str(overlay_node.get(field_name) or "").strip()
            if overlay_value:
                merged_node[field_name] = overlay_value
        merged_by_trader[trader_type] = merged_node
    return {
        "by_trader": merged_by_trader,
        "scope_evidence_run_ids": _normalize_feature_scope_items(
            [
                *_list_or_empty(baseline.get("scope_evidence_run_ids")),
                *_list_or_empty(overlay.get("scope_evidence_run_ids")),
            ]
        ),
        "scope_decision_note": str(overlay.get("scope_decision_note") or baseline.get("scope_decision_note") or "").strip(),
        "paired_control_run_id": str(overlay.get("paired_control_run_id") or baseline.get("paired_control_run_id") or "").strip(),
        "paired_control_role": str(overlay.get("paired_control_role") or baseline.get("paired_control_role") or "").strip(),
    }


def _resolve_feature_scope_plan_for_traders(
    *,
    trader_types: list[str],
    base_feature_cols: list[str],
    feature_supply_registry: Mapping[str, Mapping[str, object]],
    excluded_feature_groups: list[str] | None,
    excluded_features: list[str] | None,
    feature_scope_spec_by_trader: Mapping[str, object] | None,
) -> FeatureScopeTracking:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    normalized_spec = _normalize_feature_scope_spec_by_trader(
        trader_types=list(normalized_traders),
        feature_scope_spec_by_trader=feature_scope_spec_by_trader,
    )
    feature_scope_by_trader: dict[str, str] = {}
    feature_scope_signature_by_trader: dict[str, str] = {}
    feature_scope_details_by_trader: dict[str, JsonDict] = {}
    normalized_by_trader = _mapping_or_empty(normalized_spec.get("by_trader"))
    for trader_type in normalized_traders:
        override = _json_dict(normalized_by_trader.get(trader_type))
        resolved_scope = _resolve_feature_scope_for_lgbm_training(
            feature_cols=list(base_feature_cols),
            feature_supply_registry=feature_supply_registry,
            excluded_feature_groups=(
                [str(item) for item in _list_or_empty(override.get("excluded_feature_groups"))]
                if "excluded_feature_groups" in override and override.get("excluded_feature_groups") is not None
                else list(excluded_feature_groups or [])
            ),
            excluded_features=(
                [str(item) for item in _list_or_empty(override.get("excluded_features"))]
                if "excluded_features" in override and override.get("excluded_features") is not None
                else list(excluded_features or [])
            ),
        )
        scope_signature = str(resolved_scope.get("feature_scope_signature") or "").strip() or str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        explicit_scope_id = str(override.get("scope_id") or "").strip()
        scope_id = explicit_scope_id or scope_signature
        if not explicit_scope_id and not resolved_scope["excluded_feature_groups"] and not resolved_scope["excluded_features"]:
            scope_id = str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
            scope_signature = str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        feature_scope_by_trader[str(trader_type)] = str(scope_id)
        feature_scope_signature_by_trader[str(trader_type)] = str(scope_signature)
        feature_scope_details_by_trader[str(trader_type)] = {
            "scope_id": str(scope_id),
            "feature_scope_signature": str(scope_signature),
            "excluded_feature_groups": list(resolved_scope["excluded_feature_groups"]),
            "excluded_features": list(resolved_scope["excluded_features"]),
            "resolved_excluded_feature_names": list(resolved_scope["resolved_excluded_feature_names"]),
            "feature_cols": list(resolved_scope["feature_cols"]),
            "fit_reason": str(override.get("fit_reason") or "").strip(),
            "expected_money_improvement": str(override.get("expected_money_improvement") or "").strip(),
            "risk_guardrail": str(override.get("risk_guardrail") or "").strip(),
        }
    unique_scope_signatures = [str(feature_scope_signature_by_trader.get(str(trader)) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID) for trader in normalized_traders]
    unique_scope_signature_set = {sig for sig in unique_scope_signatures if sig}
    if len(unique_scope_signature_set) == 1:
        only_signature = next(iter(unique_scope_signature_set))
        aggregate_signature = "" if only_signature == str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID) else str(only_signature)
    else:
        aggregate_signature = "__".join(f"{str(trader)}:{str(feature_scope_signature_by_trader.get(str(trader)) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)}" for trader in normalized_traders)
    scope_decision_note = str(normalized_spec.get("scope_decision_note") or "").strip()
    if not scope_decision_note:
        scope_decision_note = "compat_default_shared_scope_all_traders" if not aggregate_signature else "per_trader_feature_scope_experiment"
    return {
        "feature_scope_by_trader": feature_scope_by_trader,
        "feature_scope_signature_by_trader": feature_scope_signature_by_trader,
        "feature_scope_details_by_trader": feature_scope_details_by_trader,
        "scope_evidence_run_ids": list(normalized_spec.get("scope_evidence_run_ids") or []),
        "scope_decision_note": str(scope_decision_note),
        "paired_control_run_id": str(normalized_spec.get("paired_control_run_id") or ""),
        "paired_control_role": str(normalized_spec.get("paired_control_role") or ""),
        "aggregate_feature_scope_signature": str(aggregate_signature),
    }


def _resolve_feature_scope_for_lgbm_training(
    *,
    feature_cols: list[str],
    feature_supply_registry: Mapping[str, Mapping[str, object]],
    excluded_feature_groups: list[str] | None,
    excluded_features: list[str] | None,
) -> FeatureScopeResolved:
    normalized_groups = _normalize_feature_scope_items(excluded_feature_groups)
    normalized_features = _normalize_feature_scope_items(excluded_features)
    available_groups = {
        str((spec or {}).get("source_provider") or "").strip().lower() for spec in dict(feature_supply_registry or {}).values() if str((spec or {}).get("source_provider") or "").strip()
    }
    registry_keys = {str(key or "").strip().lower() for key in dict(feature_supply_registry or {}).keys()}

    unknown_groups = [name for name in normalized_groups if name not in available_groups]
    if unknown_groups:
        raise ValueError(f"unknown_feature_groups:{','.join(unknown_groups)}")
    unknown_features = [name for name in normalized_features if name not in registry_keys]
    if unknown_features:
        raise ValueError(f"unknown_features:{','.join(unknown_features)}")

    selected_feature_cols: list[str] = []
    resolved_excluded_feature_names: list[str] = []
    for col in list(feature_cols or []):
        feature_name = str(col or "")
        feature_key = feature_name.strip().lower()
        spec = _mapping_or_empty(dict(feature_supply_registry or {}).get(feature_name))
        source_provider = str(spec.get("source_provider") or "").strip().lower()
        if feature_key in normalized_features or source_provider in normalized_groups:
            resolved_excluded_feature_names.append(feature_name)
            continue
        selected_feature_cols.append(feature_name)

    if not selected_feature_cols:
        raise ValueError("feature_scope_excludes_all_features")

    return {
        "feature_cols": list(selected_feature_cols),
        "excluded_feature_groups": list(normalized_groups),
        "excluded_features": list(normalized_features),
        "resolved_excluded_feature_names": list(resolved_excluded_feature_names),
        "feature_scope_signature": _build_feature_scope_signature(
            excluded_feature_groups=list(normalized_groups),
            excluded_features=list(normalized_features),
        ),
    }


def _build_lgbm_ranker_failure_payload(
    *,
    error: str,
    design_version: str,
    feature_set_version: str,
    label_family_version: str,
    training_profile_id: str,
    training_profile_source: str,
    training_parameter_snapshot: Mapping[str, object],
    label_spec_overrides_by_trader: Mapping[str, object],
    feature_scope_tracking: Mapping[str, object],
    paired_control_run_id: str = "",
    paired_control_role: str = "",
    shared_dataset_build_reuse: Mapping[str, object] | None = None,
    stock_behavior_preflight: Mapping[str, object] | None = None,
    extra: Mapping[str, object] | None = None,
) -> JsonDict:
    payload: JsonDict = {
        "success": False,
        "error": str(error),
        "models": [],
        "design_version": design_version,
        "feature_set_version": feature_set_version,
        "label_family_version": label_family_version,
        "training_profile_id": str(training_profile_id),
        "training_profile_source": str(training_profile_source),
        "training_parameter_snapshot": dict(training_parameter_snapshot),
        "label_spec_overrides_by_trader": dict(label_spec_overrides_by_trader),
        "feature_scope_by_trader": _json_dict(feature_scope_tracking.get("feature_scope_by_trader")),
        "feature_scope_signature_by_trader": _json_dict(feature_scope_tracking.get("feature_scope_signature_by_trader")),
        "feature_scope_details_by_trader": _json_dict(feature_scope_tracking.get("feature_scope_details_by_trader")),
        "scope_evidence_run_ids": _list_or_empty(feature_scope_tracking.get("scope_evidence_run_ids")),
        "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
        "paired_control_run_id": str(paired_control_run_id),
        "paired_control_role": str(paired_control_role),
        "shared_dataset_build_reuse": _json_dict(shared_dataset_build_reuse),
        "stock_behavior_preflight": _json_dict(stock_behavior_preflight),
        "stock_selection_quality_snapshot_path": "",
        "stock_selection_quality_frozen_snapshot_path": "",
        "stock_selection_quality_history_path": "",
        "stock_selection_quality_summary_by_trader": {},
        "market_state_slice_diagnostics_by_trader": {},
        "label_distribution_by_trader": {},
    }
    if isinstance(extra, Mapping):
        payload.update(extra)
    return payload


def _build_lgbm_training_parameter_snapshot(
    *,
    resolved_training_profile_id: str,
    training_profile_source: str,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
    feature_warmup_trading_days: int,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    max_date_yyyymmdd: str,
    max_date_source: str,
    new_feature_coverage_gate_mode: str,
    allow_experimental_research_label_families: bool,
    target_encoding: str,
    excluded_feature_groups: list[str] | None,
    excluded_features: list[str] | None,
    feature_scope_tracking: Mapping[str, object],
    lgbm_ranker_overrides: Mapping[str, object] | None = None,
    lgbm_ranker_overrides_by_trader: Mapping[str, object] | None = None,
) -> JsonDict:
    resolved_excluded_feature_names: list[str] = []
    seen_resolved_excluded: set[str] = set()
    feature_scope_details = _mapping_or_empty(feature_scope_tracking.get("feature_scope_details_by_trader"))
    for trader_scope in list(feature_scope_details.values()):
        if not isinstance(trader_scope, Mapping):
            continue
        for item in list(trader_scope.get("resolved_excluded_feature_names") or []):
            text = str(item or "")
            if not text or text in seen_resolved_excluded:
                continue
            seen_resolved_excluded.add(text)
            resolved_excluded_feature_names.append(text)

    return {
        "training_profile_id": str(resolved_training_profile_id),
        "training_profile_source": str(training_profile_source),
        "train_window_months": int(train_window_months),
        "val_window_months": int(val_window_months),
        "test_window_months": int(test_window_months),
        "feature_warmup_trading_days": int(feature_warmup_trading_days),
        "sample_time_decay_enabled": bool(sample_time_decay_enabled),
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
        "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
        "market_state_weight_enabled": bool(market_state_weight_enabled),
        "market_state_weight_profile": str(market_state_weight_profile or ""),
        "max_date_yyyymmdd": str(max_date_yyyymmdd),
        "max_date_source": str(max_date_source),
        "new_feature_coverage_gate_mode": str(new_feature_coverage_gate_mode or "strict"),
        "allow_experimental_research_label_families": bool(allow_experimental_research_label_families),
        "target_encoding": str(target_encoding or LGBM_TARGET_ENCODING_DEFAULT),
        "excluded_feature_groups": list(excluded_feature_groups or []),
        "excluded_features": list(excluded_features or []),
        "resolved_excluded_feature_names": list(resolved_excluded_feature_names),
        "feature_scope_signature": str(feature_scope_tracking.get("aggregate_feature_scope_signature") or ""),
        "feature_scope_by_trader": _json_dict(feature_scope_tracking.get("feature_scope_by_trader")),
        "feature_scope_signature_by_trader": _json_dict(feature_scope_tracking.get("feature_scope_signature_by_trader")),
        "feature_scope_details_by_trader": _json_dict(feature_scope_tracking.get("feature_scope_details_by_trader")),
        "scope_evidence_run_ids": _list_or_empty(feature_scope_tracking.get("scope_evidence_run_ids")),
        "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
        "label_spec_overrides_by_trader": {},
        "lgbm_ranker_overrides": _json_dict(lgbm_ranker_overrides),
        "lgbm_ranker_overrides_by_trader": _json_dict(lgbm_ranker_overrides_by_trader),
    }


def _run_lgbm_stock_behavior_preflight_if_needed(
    *,
    job_id: str,
    as_of_date: str,
    total_traders: int,
    total_started_at: float,
    feature_scope_tracking: Mapping[str, object],
    trader_runtime_specs: Mapping[str, Mapping[str, object]],
    stock_behavior_feature_columns: list[str] | tuple[str, ...],
    ensure_stock_behavior_range_ready: _EnsureStockBehaviorRangeReady,
    allow_refresh: bool,
    required_end_date_override: str = "",
) -> JsonDict:
    stock_behavior_feature_set = set(stock_behavior_feature_columns)
    feature_scope_details = _mapping_or_empty(feature_scope_tracking.get("feature_scope_details_by_trader"))
    all_feature_cols = {str(col) for scope in list(feature_scope_details.values()) if isinstance(scope, Mapping) for col in list(scope.get("feature_cols") or [])}
    if not any(str(col) in stock_behavior_feature_set for col in all_feature_cols):
        return {}

    cfg_nodes = [spec.get("cfg") for spec in trader_runtime_specs.values()]
    range_start = min(str(getattr(cfg, "start_yyyymmdd", "")) for cfg in cfg_nodes)
    range_end = max(str(getattr(cfg, "end_yyyymmdd", "")) for cfg in cfg_nodes)
    exact_test_end = str(required_end_date_override or "").strip().replace("-", "")
    if len(exact_test_end) == 8 and exact_test_end.isdigit():
        # Exact-split OOS needs point-in-time features only through its test
        # date. Later prices may still be read for mature labels, but later
        # stock-behavior facts are neither an input nor a readiness condition.
        range_end = exact_test_end
    _emit_lgbm_ranker_progress(
        {
            "job_id": str(job_id),
            "as_of_date": str(as_of_date),
            "trader_type": "shared",
            "trader_index": 0,
            "trader_total": int(total_traders),
            "phase": "stock_behavior_preflight_start",
            "phase_progress_pct": 0.0,
            "overall_progress_pct_est": 0.0,
            "elapsed_min": 0.0,
            "eta_min_est": None,
            "required_start_date": str(range_start),
            "required_end_date": str(range_end),
        }
    )
    stock_behavior_preflight = dict(
        ensure_stock_behavior_range_ready(
            start_date=str(range_start),
            end_date=str(range_end),
            allow_refresh=bool(allow_refresh),
            refresh_reason="lgbm_training_preflight",
        )
    )
    stock_behavior_preflight["allow_refresh"] = bool(allow_refresh)
    _emit_lgbm_ranker_progress(
        {
            "job_id": str(job_id),
            "as_of_date": str(as_of_date),
            "trader_type": "shared",
            "trader_index": 0,
            "trader_total": int(total_traders),
            "phase": "stock_behavior_preflight_done",
            "phase_progress_pct": 100.0,
            "overall_progress_pct_est": 2.0,
            "elapsed_min": round(float(max(0.0, time.time() - total_started_at) / 60.0), 2),
            "eta_min_est": None,
            "required_start_date": str(range_start),
            "required_end_date": str(range_end),
            "expected_days": _int_or_zero(stock_behavior_preflight.get("expected_days")),
            "ready_days": _int_or_zero(stock_behavior_preflight.get("ready_days")),
            "missing_days": _int_or_zero(stock_behavior_preflight.get("missing_days")),
            "refreshed_days": _int_or_zero(stock_behavior_preflight.get("refreshed_days")),
        }
    )
    return _json_dict(stock_behavior_preflight)


def _prepare_lgbm_ranker_training_inputs(
    *,
    trader_type: str,
    cfg: _RankerDatasetConfigLike,
    parts_X: dict[str, list[np.ndarray]],
    parts_y: dict[str, list[np.ndarray]],
    group_sizes: dict[str, list[int]],
    group_as_of_dates: dict[str, list[str]],
    label_version: str,
    label_family: str,
    horizon_days: int,
    ds_stats: Mapping[str, object] | None,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    evaluate_new_feature_coverage_gate: _FeatureCoverageGateFn,
    base_feature_cols: tuple[str, ...],
    min_new_feature_non_nan_ratio: float,
    feature_supply_registry: Mapping[str, Mapping[str, object]],
    new_feature_coverage_gate_mode: str,
) -> JsonDict:
    if not group_sizes["train"] or not group_sizes["val"]:
        return {
            "success": False,
            "model": {
                "trader_type": str(trader_type),
                "success": False,
                "error": "insufficient_groups_for_split",
                "label_version": str(label_version),
                "label_family": str(label_family),
                "horizon_days": int(horizon_days),
                "train_group_count": int(len(group_sizes["train"])),
                "val_group_count": int(len(group_sizes["val"])),
                "test_group_count": int(len(group_sizes["test"])),
            },
            "ds_stats": _json_dict(ds_stats) if isinstance(ds_stats, Mapping) else None,
            "quality_inputs": {},
        }

    x_train = np.vstack(parts_X["train"]).astype(float, copy=False)
    y_train = np.concatenate(parts_y["train"]).astype(int, copy=False)
    g_train = list(group_sizes["train"])

    x_val = np.vstack(parts_X["val"]).astype(float, copy=False)
    y_val = np.concatenate(parts_y["val"]).astype(int, copy=False)
    g_val = list(group_sizes["val"])
    effective_feature_cols = list(cfg.feature_cols)
    effective_parts_x = {
        "train": list(parts_X.get("train") or []),
        "val": list(parts_X.get("val") or []),
        "test": list(parts_X.get("test") or []),
    }
    weights_by_split, dataset_weight_summary = _build_sample_weights_for_ranker(
        group_as_of_dates=group_as_of_dates,
        parts_X=parts_X,
        group_sizes=group_sizes,
        feature_cols=list(cfg.feature_cols),
        sample_time_decay_enabled=bool(sample_time_decay_enabled),
        sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
        sample_time_decay_weight_min=float(sample_time_decay_weight_min),
        sample_time_decay_weight_max=float(sample_time_decay_weight_max),
        market_state_weight_enabled=bool(market_state_weight_enabled),
        market_state_weight_profile=str(market_state_weight_profile or ""),
        anchor_splits=("train",),
        anchor_policy=STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
    )
    dataset_weight_summary["market_env_daily_facts_binding"] = _json_dict((ds_stats or {}).get("market_env_daily_facts_binding"))
    if (
        bool(market_state_weight_enabled)
        and _int_or_zero(dataset_weight_summary.get("market_state_total_group_count")) > 0
        and _int_or_zero(dataset_weight_summary.get("market_state_effective_group_count")) < _int_or_zero(dataset_weight_summary.get("market_state_total_group_count"))
    ):
        return {
            "success": False,
            "model": {
                "trader_type": str(trader_type),
                "success": False,
                "error": "market_state_weight_enabled_but_training_groups_missing_state",
                "label_version": str(label_version),
                "label_family": str(label_family),
                "horizon_days": int(horizon_days),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "test_group_count": int(len(group_sizes["test"])),
                "dataset_weight_summary": dict(dataset_weight_summary),
            },
            "ds_stats": _json_dict(ds_stats) if isinstance(ds_stats, Mapping) else None,
            "quality_inputs": {},
        }

    w_train = weights_by_split.get("train")
    w_val = weights_by_split.get("val")
    if not isinstance(w_train, np.ndarray) or w_train.size != y_train.size or not isinstance(w_val, np.ndarray) or w_val.size != y_val.size:
        return {
            "success": False,
            "model": {
                "trader_type": str(trader_type),
                "success": False,
                "error": "sample_weight_row_count_mismatch",
                "label_version": str(label_version),
                "label_family": str(label_family),
                "horizon_days": int(horizon_days),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "test_group_count": int(len(group_sizes["test"])),
                "dataset_weight_summary": dict(dataset_weight_summary),
            },
            "ds_stats": _json_dict(ds_stats) if isinstance(ds_stats, Mapping) else None,
            "quality_inputs": {},
        }

    try:
        dq_train = evaluate_new_feature_coverage_gate(
            X=x_train,
            feature_cols=tuple(cfg.feature_cols),
            base_feature_cols=tuple(base_feature_cols),
            min_non_nan_ratio=float(min_new_feature_non_nan_ratio),
            feature_supply_registry=feature_supply_registry,
        )
        dq_val = evaluate_new_feature_coverage_gate(
            X=x_val,
            feature_cols=tuple(cfg.feature_cols),
            base_feature_cols=tuple(base_feature_cols),
            min_non_nan_ratio=float(min_new_feature_non_nan_ratio),
            feature_supply_registry=feature_supply_registry,
        )
        data_quality: JsonDict = {"train": dict(dq_train), "val": dict(dq_val)}
    except LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS as exc:
        data_quality = {"error": f"data_quality_gate_eval_failed:{exc}"}

    train_quality = _json_dict(data_quality.get("train"))
    if train_quality:
        if not bool(train_quality.get("passed", False)):
            gate_mode = str(new_feature_coverage_gate_mode or "strict").strip().lower()
            failing_train_features = [
                str(item.get("feature") or "") for item in _list_or_empty(train_quality.get("failing_new_features")) if isinstance(item, Mapping) and str(item.get("feature") or "").strip()
            ]
            failing_train_feature_set = set(failing_train_features)
            if gate_mode == "repair_soft_drop" and failing_train_feature_set:
                keep_indices = [idx for idx, feature_name in enumerate(effective_feature_cols) if str(feature_name) not in failing_train_feature_set]
                soft_dropped_features = [str(feature_name) for feature_name in effective_feature_cols if str(feature_name) in failing_train_feature_set]
                if not keep_indices:
                    return {
                        "success": False,
                        "model": {
                            "trader_type": str(trader_type),
                            "success": False,
                            "error": "data_quality_gate_failed:no_effective_features_after_soft_drop",
                            "label_version": str(label_version),
                            "label_family": str(label_family),
                            "horizon_days": int(horizon_days),
                            "train_group_count": int(len(g_train)),
                            "val_group_count": int(len(g_val)),
                            "test_group_count": int(len(group_sizes["test"])),
                            "data_quality": dict(data_quality),
                        },
                        "ds_stats": _json_dict(ds_stats) if isinstance(ds_stats, Mapping) else None,
                        "quality_inputs": {},
                    }
                effective_feature_cols = [str(effective_feature_cols[idx]) for idx in keep_indices]
                effective_parts_x = {split: [np.asarray(arr, dtype=float)[:, keep_indices].astype(float, copy=False) for arr in list(parts_X.get(split) or [])] for split in ("train", "val", "test")}
                x_train = np.vstack(effective_parts_x["train"]).astype(float, copy=False)
                x_val = np.vstack(effective_parts_x["val"]).astype(float, copy=False)
                data_quality["gate_mode"] = "repair_soft_drop"
                data_quality["soft_dropped_features"] = list(soft_dropped_features)
                data_quality["soft_drop_reason"] = "new_features_insufficient_coverage"
                try:
                    data_quality["effective_train"] = dict(
                        evaluate_new_feature_coverage_gate(
                            X=x_train,
                            feature_cols=tuple(effective_feature_cols),
                            base_feature_cols=tuple(base_feature_cols),
                            min_non_nan_ratio=float(min_new_feature_non_nan_ratio),
                            feature_supply_registry=feature_supply_registry,
                        )
                    )
                    data_quality["effective_val"] = dict(
                        evaluate_new_feature_coverage_gate(
                            X=x_val,
                            feature_cols=tuple(effective_feature_cols),
                            base_feature_cols=tuple(base_feature_cols),
                            min_non_nan_ratio=float(min_new_feature_non_nan_ratio),
                            feature_supply_registry=feature_supply_registry,
                        )
                    )
                except LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS as exc:
                    data_quality["effective_eval_error"] = f"data_quality_gate_eval_failed_after_soft_drop:{exc}"
            else:
                return {
                    "success": False,
                    "model": {
                        "trader_type": str(trader_type),
                        "success": False,
                        "error": "data_quality_gate_failed:new_features_insufficient_coverage",
                        "label_version": str(label_version),
                        "label_family": str(label_family),
                        "horizon_days": int(horizon_days),
                        "train_group_count": int(len(g_train)),
                        "val_group_count": int(len(g_val)),
                        "test_group_count": int(len(group_sizes["test"])),
                        "data_quality": dict(data_quality),
                    },
                    "ds_stats": _json_dict(ds_stats) if isinstance(ds_stats, Mapping) else None,
                    "quality_inputs": {},
                }

    return {
        "success": True,
        "X_train": x_train,
        "y_train": y_train,
        "g_train": g_train,
        "X_val": x_val,
        "y_val": y_val,
        "g_val": g_val,
        "effective_feature_cols": list(effective_feature_cols),
        "effective_parts_X": effective_parts_x,
        "w_train": w_train,
        "w_val": w_val,
        "w_test": weights_by_split.get("test"),
        "dataset_weight_summary": dict(dataset_weight_summary),
        "data_quality": dict(data_quality),
    }


def _split_scores_by_group_sizes(*, scores: np.ndarray, group_sizes: list[int]) -> list[np.ndarray]:
    out: list[np.ndarray] = []
    idx = 0
    for raw_size in list(group_sizes or []):
        size = int(raw_size or 0)
        if size <= 0:
            continue
        out.append(np.asarray(scores[idx : idx + size], dtype=float))
        idx += size
    return out


def _compute_lgbm_ranker_post_fit_diagnostics(
    *,
    model: _RankerPredictModelLike,
    X_val: np.ndarray,
    y_val: np.ndarray,
    g_val: list[int],
    group_sizes: dict[str, list[int]],
    group_as_of_dates: dict[str, list[str]],
    future_return_parts: Mapping[str, object],
    shared_parts: Mapping[str, object],
    effective_feature_cols: list[str],
    effective_parts_X: dict[str, list[np.ndarray]],
    runtime_dir: str | Path | None,
    compute_future_return_diagnostics_fn: _FutureReturnDiagnosticsFn,
    model_diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    ranking_metrics: JsonDict = {}
    try:
        ev = getattr(model, "evals_result_", None) or {}
        v0 = (ev or {}).get("valid_0") or (ev or {}).get("eval") or {}
        ndcg10 = None
        for key in ("ndcg@10", "ndcg@10.0"):
            if key in v0 and isinstance(v0.get(key), list) and v0.get(key):
                ndcg10 = float(v0[key][-1])
                break
        if ndcg10 is not None:
            ranking_metrics["val_ndcg@10"] = float(ndcg10)
            ranking_metrics["source"] = "lightgbm.evals_result_"
    except model_diagnostic_exceptions:
        ranking_metrics = {}
    if "val_ndcg@10" not in ranking_metrics:
        try:
            scores = model.predict(X_val)

            def _ndcg_at_k(rels: list[int], preds: list[float], k: int = 10) -> float:
                order = list(sorted(range(len(preds)), key=lambda i: float(preds[i]), reverse=True))
                k2 = int(min(max(1, k), len(order)))
                dcg = 0.0
                for rank, idx in enumerate(order[:k2], start=1):
                    dcg += (2.0 ** float(rels[idx]) - 1.0) / math.log2(float(rank) + 1.0)
                ideal = sorted([float(rel) for rel in rels], reverse=True)
                idcg = 0.0
                for rank, rel in enumerate(ideal[:k2], start=1):
                    idcg += (2.0 ** float(rel) - 1.0) / math.log2(float(rank) + 1.0)
                return float(dcg / idcg) if idcg > 0.0 else 0.0

            idx = 0
            ndcgs: list[float] = []
            for size in g_val:
                group_size = int(size)
                rels = [int(x) for x in y_val[idx : idx + group_size].tolist()]
                preds = [float(x) for x in scores[idx : idx + group_size].tolist()]
                ndcgs.append(_ndcg_at_k(rels, preds, k=10))
                idx += group_size
            ranking_metrics["val_ndcg@10"] = float(sum(ndcgs) / max(1, len(ndcgs)))
            ranking_metrics["source"] = "self_calc(pred+group)"
        except model_diagnostic_exceptions:
            pass

    future_return_diagnostics: JsonDict = {}
    raw_future_max_drawdown_parts = shared_parts.get(
        "future_max_drawdown_parts"
    )
    future_max_drawdown_by_split = (
        raw_future_max_drawdown_parts
        if isinstance(raw_future_max_drawdown_parts, Mapping)
        else {}
    )
    raw_group_symbols = shared_parts.get("group_symbols")
    group_symbols_by_split = (
        raw_group_symbols if isinstance(raw_group_symbols, Mapping) else {}
    )
    try:
        scores = np.asarray(model.predict(X_val), dtype=float)
        future_return_diagnostics["val"] = compute_future_return_diagnostics_fn(
            scores=scores,
            group_sizes=list(g_val),
            future_return_parts=_array_list_parts_or_none(future_return_parts.get("val")),
            future_max_drawdown_parts=_array_list_parts_or_none(
                future_max_drawdown_by_split.get("val")
            ),
            group_symbols_parts=_list_or_empty(
                group_symbols_by_split.get("val")
            ),
            group_as_of_dates=list((group_as_of_dates or {}).get("val") or []),
            runtime_dir=runtime_dir,
        )
    except model_diagnostic_exceptions:
        future_return_diagnostics = {}
    try:
        test_group_sizes = list(group_sizes.get("test") or [])
        test_parts_x = list(effective_parts_X.get("test") or [])
        if test_group_sizes and test_parts_x:
            x_test = np.vstack(test_parts_x).astype(float, copy=False)
            test_scores = np.asarray(model.predict(x_test), dtype=float)
            future_return_diagnostics["test"] = compute_future_return_diagnostics_fn(
                scores=test_scores,
                group_sizes=test_group_sizes,
                future_return_parts=_array_list_parts_or_none(future_return_parts.get("test")),
                future_max_drawdown_parts=_array_list_parts_or_none(
                    future_max_drawdown_by_split.get("test")
                ),
                group_symbols_parts=_list_or_empty(
                    group_symbols_by_split.get("test")
                ),
                group_as_of_dates=list((group_as_of_dates or {}).get("test") or []),
                runtime_dir=runtime_dir,
            )
    except model_diagnostic_exceptions:
        # Keep validation evidence intact. Prequential OOS will explicitly report
        # a missing test metric instead of treating it as a return regression.
        pass

    score_parts: JsonDict = {}
    quality_payload: JsonDict = {
        "feature_cols": list(effective_feature_cols),
        "parts_X": effective_parts_X,
        "group_symbols": (shared_parts.get("group_symbols") if isinstance(shared_parts.get("group_symbols"), Mapping) else {}),
        "group_sizes": group_sizes,
        "group_as_of_dates": group_as_of_dates,
        "future_return_parts": future_return_parts,
        "future_max_drawdown_parts": (shared_parts.get("future_max_drawdown_parts") if isinstance(shared_parts.get("future_max_drawdown_parts"), Mapping) else {}),
        "score_parts": score_parts,
    }
    try:
        val_scores = np.asarray(model.predict(X_val), dtype=float)
        score_parts["val"] = [np.asarray(x, dtype=float) for x in _split_scores_by_group_sizes(scores=val_scores, group_sizes=list(g_val))]
    except model_diagnostic_exceptions:
        score_parts["val"] = []
    try:
        if group_sizes["test"] and effective_parts_X["test"]:
            x_test = np.vstack(effective_parts_X["test"]).astype(float, copy=False)
            test_scores = np.asarray(model.predict(x_test), dtype=float)
            score_parts["test"] = [np.asarray(x, dtype=float) for x in _split_scores_by_group_sizes(scores=test_scores, group_sizes=list(group_sizes["test"]))]
    except model_diagnostic_exceptions:
        score_parts["test"] = []

    return {
        "ranking_metrics": dict(ranking_metrics),
        "future_return_diagnostics": dict(future_return_diagnostics),
        "quality_payload": dict(quality_payload),
    }


def _build_lgbm_ranker_model_artifact_payload(
    *,
    model: object,
    trader_type: str,
    effective_feature_cols: list[str],
    design_version: str,
    feature_set_version: str,
    label_family_version: str,
    resolved_training_profile_id: str,
    training_profile_source: str,
    training_parameter_snapshot: Mapping[str, object],
    ds_stats: Mapping[str, object] | None,
    label_version: str,
    label_family: str,
    risk_adjusted_label: bool,
    label_epsilon: float,
    tail_risk_threshold: float,
    entry_delay_days: int,
    horizon_days: int,
    commission: float,
    slippage: float,
    cost_source: str,
    target_encoding: str,
    train_group_count: int,
    val_group_count: int,
    test_group_count: int,
    ranking_metrics: Mapping[str, object],
    future_return_diagnostics: Mapping[str, object],
    data_quality: Mapping[str, object],
    dataset_weight_summary: Mapping[str, object],
    price_input_identity: Mapping[str, object] | None = None,
) -> JsonDict:
    dataset_config = _json_dict((ds_stats or {}).get("config"))
    market_env_binding = _json_dict((ds_stats or {}).get("market_env_daily_facts_binding"))
    return {
        "model": model,
        "trader_type": str(trader_type),
        "feature_cols": list(effective_feature_cols),
        "design_version": str(design_version),
        "feature_set_version": str(feature_set_version),
        "price_adjustment_semantics": str(training_parameter_snapshot.get("price_adjustment_semantics") or "raw_ohlcv_v1"),
        "price_input_identity": dict(price_input_identity or {}),
        "label_family_version": str(label_family_version),
        "training_profile_id": str(resolved_training_profile_id),
        "training_profile_source": str(training_profile_source),
        "training_parameter_snapshot": dict(training_parameter_snapshot),
        # Universe membership is a separate training-recipe axis. Keep it out
        # of the feature contract so a pool threshold change cannot masquerade
        # as a feature-set change when this artifact is inspected later.
        "universe_policy_id": str(dataset_config.get("universe_policy_id") or "all_tradable_v1"),
        "stock_pool_thresholds": _json_dict(dataset_config.get("stock_pool_thresholds")),
        "industry_code_map": (ds_stats or {}).get("industry_code_map", {}),
        "trained_at": datetime.now().isoformat(),
        "label_version": str(label_version),
        "label_family": str(label_family),
        "risk_adjusted_label": bool(risk_adjusted_label),
        "risk_adjusted_epsilon": float(label_epsilon),
        "tail_risk_threshold": float(tail_risk_threshold),
        "entry_delay_days": int(entry_delay_days),
        "horizon_days": int(horizon_days),
        "commission": float(commission),
        "slippage": float(slippage),
        "cost_model_source": str(cost_source),
        "target_encoding": str(target_encoding),
        "group_key": "as_of_date",
        "dataset_source": "ssot_stock_daily_daily_snapshots",
        "train_group_count": int(train_group_count),
        "val_group_count": int(val_group_count),
        "test_group_count": int(test_group_count),
        "ranking_metrics": dict(ranking_metrics),
        "future_return_diagnostics": dict(future_return_diagnostics),
        "data_quality": _json_dict(data_quality),
        "dataset_weight_summary": dict(dataset_weight_summary),
        "market_env_model_version_id": str(market_env_binding.get("model_version_id") or ""),
        "market_env_daily_facts_binding": dict(market_env_binding),
    }


def _build_lgbm_ranker_model_result_payload(
    *,
    trader_type: str,
    model_path: _AsPosixPathLike,
    label_version: str,
    label_family: str,
    risk_adjusted_label: bool,
    label_epsilon: float,
    industry_neutral_label: bool,
    tail_risk_threshold: float,
    entry_delay_days: int,
    horizon_days: int,
    commission: float,
    slippage: float,
    cost_source: str,
    target_encoding: str,
    design_version: str,
    feature_set_version: str,
    feature_contract_source: str,
    label_family_version: str,
    resolved_training_profile_id: str,
    training_profile_source: str,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    train_group_count: int,
    val_group_count: int,
    test_group_count: int,
    ranking_metrics: Mapping[str, object],
    future_return_diagnostics: Mapping[str, object],
    data_quality: Mapping[str, object],
    dataset_weight_summary: Mapping[str, object],
    effective_feature_cols: list[str],
) -> JsonDict:
    market_env_binding = _json_dict(dataset_weight_summary.get("market_env_daily_facts_binding"))
    return {
        "trader_type": str(trader_type),
        "success": True,
        "error": "",
        "model_path": str(model_path.as_posix()),
        "label_version": str(label_version),
        "label_family": str(label_family),
        "risk_adjusted_label": bool(risk_adjusted_label),
        "risk_adjusted_epsilon": float(label_epsilon),
        "industry_neutral_label": bool(industry_neutral_label),
        "tail_risk_threshold": float(tail_risk_threshold),
        "entry_delay_days": int(entry_delay_days),
        "horizon_days": int(horizon_days),
        "commission": float(commission),
        "slippage": float(slippage),
        "cost_model_source": str(cost_source),
        "target_encoding": str(target_encoding),
        "group_key": "as_of_date",
        "design_version": str(design_version),
        "feature_set_version": str(feature_set_version),
        "feature_contract_source": str(feature_contract_source),
        "label_family_version": str(label_family_version),
        "training_profile_id": str(resolved_training_profile_id),
        "training_profile_source": str(training_profile_source),
        "train_window_months": int(train_window_months),
        "val_window_months": int(val_window_months),
        "test_window_months": int(test_window_months),
        "sample_time_decay_enabled": bool(sample_time_decay_enabled),
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
        "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
        "market_state_weight_enabled": bool(market_state_weight_enabled),
        "market_state_weight_profile": str(market_state_weight_profile or ""),
        "train_group_count": int(train_group_count),
        "val_group_count": int(val_group_count),
        "test_group_count": int(test_group_count),
        "dataset_source": "ssot_stock_daily_daily_snapshots",
        "ranking_metrics": dict(ranking_metrics),
        "future_return_diagnostics": dict(future_return_diagnostics),
        "data_quality": _json_dict(data_quality),
        "dataset_weight_summary": dict(dataset_weight_summary),
        "market_env_model_version_id": str(market_env_binding.get("model_version_id") or ""),
        "market_env_daily_facts_binding": dict(market_env_binding),
        "effective_feature_cols": list(effective_feature_cols),
    }
