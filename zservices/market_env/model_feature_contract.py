# 文件路径：zservices/market_env/model_feature_contract.py
# 文件名：model_feature_contract.py
# 文件职责：统一 MarketEnv 训练侧 / 推理侧的入模特征契约、候选特征清单与特征向量构造，避免两边各写一套导致脑裂。

from __future__ import annotations

from typing import Any

import numpy as np

from share.contracts.market_env_contracts import (
    MARKET_ENV_PROBE_FEATURE_NAMES,
    get_market_env_probe_feature_names,
)
from share.types.market_environment_types import MarketStateFeatures

MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2 = "index_core_v2"
MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V3 = "index_core_v3"
MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4 = "index_core_v4"
MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5 = "index_core_v5"
MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW = (
    "index_core_v5_no_rsi_5d_change_shadow"
)
MARKET_ENV_ACTIVE_FEATURE_PROFILE = MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5

MARKET_ENV_MODEL_FEATURE_NAMES_V2: tuple[str, ...] = (
    "rsi",
    "macd",
    "bollinger_position",
    "historical_volatility",
    "parkinson_volatility",
    "realized_volatility",
    "volume_ratio",
    "volume_trend",
    "volatility_ratio",
    "volatility_trend",
    "volatility_percentile",
    "price_volume_correlation",
)

MARKET_ENV_MODEL_FEATURE_NAMES_V3: tuple[str, ...] = (
    *MARKET_ENV_MODEL_FEATURE_NAMES_V2,
    "ma20_ma60_cross",
    "ma60_slope_20d",
    "drawdown_from_60d_high",
    "rally_from_60d_low",
    "rsi_5d_change",
)

MARKET_ENV_MODEL_FEATURE_NAMES_V4: tuple[str, ...] = (
    *MARKET_ENV_MODEL_FEATURE_NAMES_V3,
    "ma20_ma60_persistence_days",
    "ma20_ma60_cross_recency",
)

MARKET_ENV_MODEL_FEATURE_NAMES_V5: tuple[str, ...] = (
    *MARKET_ENV_MODEL_FEATURE_NAMES_V2,
    "ma20_ma60_cross",
    "drawdown_from_60d_high",
    "rally_from_60d_low",
    "rsi_5d_change",
)

MARKET_ENV_MODEL_FEATURE_NAMES_V5_NO_RSI_5D_CHANGE_SHADOW: tuple[str, ...] = (
    *MARKET_ENV_MODEL_FEATURE_NAMES_V2,
    "ma20_ma60_cross",
    "drawdown_from_60d_high",
    "rally_from_60d_low",
)

MARKET_ENV_MODEL_FEATURE_NAMES = MARKET_ENV_MODEL_FEATURE_NAMES_V5

_FEATURE_NAMES_BY_PROFILE: dict[str, tuple[str, ...]] = {
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2: MARKET_ENV_MODEL_FEATURE_NAMES_V2,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V3: MARKET_ENV_MODEL_FEATURE_NAMES_V3,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4: MARKET_ENV_MODEL_FEATURE_NAMES_V4,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5: MARKET_ENV_MODEL_FEATURE_NAMES_V5,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW: (
        MARKET_ENV_MODEL_FEATURE_NAMES_V5_NO_RSI_5D_CHANGE_SHADOW
    ),
}


def normalize_market_env_feature_profile(raw: object) -> str:
    profile = str(raw or "").strip()
    if profile in _FEATURE_NAMES_BY_PROFILE:
        return profile
    return str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)


def get_market_env_model_feature_names(*, profile: str | None = None) -> tuple[str, ...]:
    normalized = normalize_market_env_feature_profile(profile)
    return tuple(_FEATURE_NAMES_BY_PROFILE.get(normalized, MARKET_ENV_MODEL_FEATURE_NAMES))


def infer_market_env_feature_profile(
    *,
    feature_names: list[str] | tuple[str, ...] | None = None,
    feature_count: int | None = None,
) -> str | None:
    if feature_names:
        names = tuple(str(name) for name in feature_names)
        for profile, expected_names in _FEATURE_NAMES_BY_PROFILE.items():
            if names == tuple(expected_names):
                return str(profile)
    if feature_count is not None:
        count = int(feature_count)
        matched_profiles = [
            str(profile)
            for profile, expected_names in _FEATURE_NAMES_BY_PROFILE.items()
            if len(expected_names) == count
        ]
        if len(matched_profiles) == 1:
            return matched_profiles[0]
    return None


def _coerce_float(value: object) -> float:
    if not isinstance(value, (str, bytes, bytearray, int, float, bool)):
        return 0.0
    try:
        if value is None or value == "":
            return 0.0
        out = float(value)
        if not np.isfinite(out):
            return 0.0
        return float(out)
    except (TypeError, ValueError):
        return 0.0


def market_state_features_to_vector(
    features: MarketStateFeatures,
    *,
    profile: str | None = None,
) -> np.ndarray:
    names = get_market_env_model_feature_names(profile=profile)
    values = [_coerce_float(getattr(features, name, 0.0)) for name in names]
    if not values:
        return np.zeros((1, 1), dtype=float)
    return np.asarray(values, dtype=float).reshape(1, -1)


def build_market_env_feature_inventory() -> list[dict[str, Any]]:
    candidate_names = (
        "rsi",
        "macd",
        "bollinger_position",
        "advance_decline_ratio",
        "new_high_low_ratio",
        "parkinson_volatility",
        "realized_volatility",
        "historical_volatility",
        "volatility_ratio",
        "volatility_trend",
        "volatility_percentile",
        "volume_ratio",
        "volume_trend",
        "volume_surge",
        "price_volume_correlation",
        "ma20_ma60_cross",
        "ma60_slope_20d",
        "drawdown_from_60d_high",
        "rally_from_60d_low",
        "rsi_5d_change",
        "ma20_ma60_persistence_days",
        "ma20_ma60_cross_recency",
        "hot_concept_count",
        "concept_heat_avg",
        "concept_up_ratio",
        "concept_down_ratio",
        "concept_avg_change",
        "concept_change_std",
        "concept_rotation_strength",
        "concept_concentration",
    )
    active = set(MARKET_ENV_MODEL_FEATURE_NAMES)
    inventory: list[dict[str, Any]] = []
    for name in candidate_names:
        inventory.append(
            {
                "feature_name": str(name),
                "in_active_model": bool(name in active),
            }
        )
    return inventory


__all__ = [
    "MARKET_ENV_ACTIVE_FEATURE_PROFILE",
    "MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2",
    "MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V3",
    "MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4",
    "MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5",
    "MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW",
    "MARKET_ENV_MODEL_FEATURE_NAMES",
    "MARKET_ENV_MODEL_FEATURE_NAMES_V2",
    "MARKET_ENV_MODEL_FEATURE_NAMES_V3",
    "MARKET_ENV_MODEL_FEATURE_NAMES_V4",
    "MARKET_ENV_MODEL_FEATURE_NAMES_V5",
    "MARKET_ENV_MODEL_FEATURE_NAMES_V5_NO_RSI_5D_CHANGE_SHADOW",
    "MARKET_ENV_PROBE_FEATURE_NAMES",
    "build_market_env_feature_inventory",
    "get_market_env_model_feature_names",
    "get_market_env_probe_feature_names",
    "infer_market_env_feature_profile",
    "market_state_features_to_vector",
    "normalize_market_env_feature_profile",
]
