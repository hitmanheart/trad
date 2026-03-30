# 文件路径：zservices/market_env/model_feature_contract.py
# 文件名：model_feature_contract.py
# 文件职责：统一 MarketEnv 训练侧 / 推理侧的入模特征契约、候选特征清单与特征向量构造，避免两边各写一套导致脑裂。

from __future__ import annotations

from typing import Any

import numpy as np

from share.types.market_environment_types import MarketStateFeatures

MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2 = "index_core_v2"
MARKET_ENV_ACTIVE_FEATURE_PROFILE = MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2

MARKET_ENV_MODEL_FEATURE_NAMES: tuple[str, ...] = (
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

MARKET_ENV_PROBE_FEATURE_NAMES: tuple[str, ...] = (
    "volume_ratio",
    "volatility_percentile",
    "volatility_trend",
    "volume_trend",
)


def normalize_market_env_feature_profile(raw: Any) -> str:
    _ = raw
    return str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)


def get_market_env_model_feature_names(*, profile: str | None = None) -> tuple[str, ...]:
    _ = profile
    return tuple(MARKET_ENV_MODEL_FEATURE_NAMES)


def get_market_env_probe_feature_names(*, profile: str | None = None) -> tuple[str, ...]:
    _ = profile
    return tuple(MARKET_ENV_PROBE_FEATURE_NAMES)


def _coerce_float(value: Any) -> float:
    try:
        if value is None or value == "":
            return 0.0
        out = float(value)
        if not np.isfinite(out):
            return 0.0
        return float(out)
    except Exception:
        return 0.0


def market_state_features_to_vector(
    features: MarketStateFeatures,
    *,
    profile: str | None = None,
) -> np.ndarray:
    _ = profile
    names = get_market_env_model_feature_names()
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
