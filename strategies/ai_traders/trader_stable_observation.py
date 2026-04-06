"""
文件路径：strategies/ai_traders/trader_stable_observation.py
文件名：trader_stable_observation.py
文件职责：
- 收口 `trader_stable.py` 的 observation 契约、特征清单与纯特征构造函数；
- 保持与 `rl_training_runtime.py` 共用同一口径，避免训练/解释/验收看到的字段慢慢漂移；
- 只承载纯函数，不直接参与训练调度或交易执行。
"""

from __future__ import annotations

from typing import Any

import numpy as np
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_BASE,
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
    RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR,
)
from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_RATE_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_STRENGTH_FEATURE_NAMES,
)
from zservices.market_env.model_feature_contract import get_market_env_probe_feature_names

TRADING_ENV_OBSERVATION_SCHEMA_VERSION = RL_OBSERVATION_SCHEMA_VERSION_FORMAL


def resolve_trading_env_schema_version(
    *,
    enable_stock_behavior_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
) -> str:
    if bool(enable_market_env_probe_features) and bool(enable_stock_behavior_features):
        return str(RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4)
    if bool(enable_market_env_probe_features):
        return str(RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE)
    if bool(enable_stock_behavior_features):
        if bool(enable_sector_weak_moneyflow_features):
            return str(RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR)
        return str(RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    return str(RL_OBSERVATION_SCHEMA_VERSION_BASE)
TECHNICAL_FEATURE_NAMES: tuple[str, ...] = (
    "open",
    "high",
    "low",
    "close",
    "volume",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "macd",
    "macdsignal",
    "macdhist",
    "rsi14",
    "slowk",
    "slowd",
    "fastj",
    "upperband",
    "middleband",
    "lowerband",
    "volume_ma5",
    "volume_ma10",
)
D1_SECTOR_FEATURE_NAMES_LEGACY: tuple[str, ...] = (
    "sector_pct_change",
    "sector_turnover_rate",
    "sector_count",
    "industry_net_amount",
    SECTOR_WEAK_MONEYFLOW_RATE_FEATURE_NAMES[0],
    "concept_net_amount",
    SECTOR_WEAK_MONEYFLOW_RATE_FEATURE_NAMES[1],
    "sector_heat_level_code",
    "sector_heat_strength",
    "sector_heat_persistence",
    "sector_breadth_ratio",
    "sector_concentration_hhi",
    *SECTOR_WEAK_MONEYFLOW_STRENGTH_FEATURE_NAMES,
)
D1_SECTOR_FEATURE_NAMES: tuple[str, ...] = (
    "sector_pct_change",
    "sector_turnover_rate",
    "sector_count",
    "industry_net_amount",
    "concept_net_amount",
    *SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    "sector_heat_level_code",
    "sector_heat_strength",
    "sector_heat_persistence",
    "sector_breadth_ratio",
    "sector_concentration_hhi",
)


def resolve_d1_sector_feature_names(*, enable_sector_weak_moneyflow_features: bool = False) -> tuple[str, ...]:
    if bool(enable_sector_weak_moneyflow_features):
        return D1_SECTOR_FEATURE_NAMES_LEGACY
    return D1_SECTOR_FEATURE_NAMES
D1_CYQ_FEATURE_NAMES: tuple[str, ...] = (
    "cyq_winner_rate",
    "cyq_cost_50pct",
    "cyq_cost_band_width",
    "cyq_price_to_cost50",
)
D1_MARKET_ENV_FEATURE_NAMES: tuple[str, ...] = (
    "market_environment_code",
    "market_env_confidence",
    "market_risk_level_code",
    "market_trend_direction_code",
    "market_trend_strength",
    "market_volatility_state_code",
)
D1_MARKET_ENV_PROBE_FEATURE_NAMES: tuple[str, ...] = get_market_env_probe_feature_names()
D1_STOCK_BEHAVIOR_FEATURE_NAMES: tuple[str, ...] = (
    "amplitude_mean_20d",
    "turnover_spike_freq_20d",
    "return_skew_20d",
    "crash_tail_ratio_20d",
    "gap_up_freq_20d",
)
PORTFOLIO_FEATURE_NAMES: tuple[str, ...] = (
    "has_position",
    "position_ratio",
    "cash_ratio",
    "max_position_size",
    "position_room_ratio",
)
FUNDAMENTAL_FEATURE_NAMES: tuple[str, ...] = (
    "pe_ratio",
    "pb_ratio",
    "ps_ratio",
    "fundamental_score",
)
_MARKET_ENVIRONMENT_CODE_MAP: dict[str, float] = {
    "unknown": 0.0,
    "neutral": 0.1,
    "low_volatility": 0.2,
    "calm_sideways": 0.3,
    "range_bound": 0.4,
    "volatile_sideways": 0.5,
    "high_volatility": 0.6,
    "trend_up": 0.75,
    "bull_market": 1.0,
    "trend_down": -0.75,
    "bear_market": -1.0,
}
_MARKET_RISK_LEVEL_CODE_MAP: dict[str, float] = {
    "low": -1.0,
    "medium": 0.0,
    "high": 1.0,
}
_MARKET_TREND_DIRECTION_CODE_MAP: dict[str, float] = {
    "downward": -1.0,
    "sideways": 0.0,
    "upward": 1.0,
}
_MARKET_VOLATILITY_STATE_CODE_MAP: dict[str, float] = {
    "low": -1.0,
    "medium": 0.0,
    "high": 1.0,
    "extreme": 2.0,
}


def build_trading_env_feature_names(
    *,
    fundamental_features: list[str] | tuple[str, ...] | None = None,
    enable_sector_features: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
) -> list[str]:
    feature_names = list(TECHNICAL_FEATURE_NAMES)
    if fundamental_features:
        feature_names.extend(list(fundamental_features))
    if enable_sector_features:
        feature_names.extend(
            list(
                resolve_d1_sector_feature_names(
                    enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features
                )
            )
        )
    if enable_cyq_features:
        feature_names.extend(list(D1_CYQ_FEATURE_NAMES))
    if enable_market_env_features:
        feature_names.extend(list(D1_MARKET_ENV_FEATURE_NAMES))
    if enable_market_env_probe_features:
        feature_names.extend(list(D1_MARKET_ENV_PROBE_FEATURE_NAMES))
    if enable_stock_behavior_features:
        feature_names.extend(list(D1_STOCK_BEHAVIOR_FEATURE_NAMES))
    feature_names.extend(list(PORTFOLIO_FEATURE_NAMES))
    return feature_names


def build_trading_env_feature_set_id(
    *,
    fundamental_features: list[str] | tuple[str, ...] | None = None,
    enable_sector_features: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
) -> str:
    schema_version = resolve_trading_env_schema_version(
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
    )
    fundamental_count = len(list(fundamental_features or []))
    sector_count = (
        len(resolve_d1_sector_feature_names(enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features))
        if enable_sector_features
        else 0
    )
    cyq_count = len(D1_CYQ_FEATURE_NAMES) if enable_cyq_features else 0
    market_env_count = len(D1_MARKET_ENV_FEATURE_NAMES) if enable_market_env_features else 0
    stock_behavior_count = len(D1_STOCK_BEHAVIOR_FEATURE_NAMES) if enable_stock_behavior_features else 0
    feature_set_id = (
        f"{schema_version}"
        f"__tech{len(TECHNICAL_FEATURE_NAMES)}"
        f"__fund{fundamental_count}"
        f"__sector{sector_count}"
        f"__cyq{cyq_count}"
        f"__market{market_env_count}"
        f"__portfolio{len(PORTFOLIO_FEATURE_NAMES)}"
    )
    if enable_market_env_probe_features:
        feature_set_id = feature_set_id.replace(
            f"__portfolio{len(PORTFOLIO_FEATURE_NAMES)}",
            f"__marketprobe{len(D1_MARKET_ENV_PROBE_FEATURE_NAMES)}__portfolio{len(PORTFOLIO_FEATURE_NAMES)}",
        )
    if enable_stock_behavior_features:
        feature_set_id = feature_set_id.replace(
            f"__portfolio{len(PORTFOLIO_FEATURE_NAMES)}",
            f"__behavior{stock_behavior_count}__portfolio{len(PORTFOLIO_FEATURE_NAMES)}",
        )
    return feature_set_id


def build_trading_env_observation_contract(
    *,
    fundamental_features: list[str] | tuple[str, ...] | None = None,
    enable_sector_features: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
) -> dict[str, Any]:
    feature_names = build_trading_env_feature_names(
        fundamental_features=fundamental_features,
        enable_sector_features=enable_sector_features,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
    )
    sector_feature_names = resolve_d1_sector_feature_names(
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features
    )
    groups = {
        "technical": list(TECHNICAL_FEATURE_NAMES),
        "fundamental": list(fundamental_features or []),
        "sector": list(sector_feature_names) if enable_sector_features else [],
        "cyq": list(D1_CYQ_FEATURE_NAMES) if enable_cyq_features else [],
        "market_env": list(D1_MARKET_ENV_FEATURE_NAMES) if enable_market_env_features else [],
        "stock_behavior": list(D1_STOCK_BEHAVIOR_FEATURE_NAMES) if enable_stock_behavior_features else [],
        "portfolio": list(PORTFOLIO_FEATURE_NAMES),
    }
    if enable_market_env_probe_features:
        groups["market_env_probe"] = list(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    contract = {
        "schema_version": str(
            resolve_trading_env_schema_version(
                enable_stock_behavior_features=bool(enable_stock_behavior_features),
                enable_market_env_probe_features=bool(enable_market_env_probe_features),
                enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
            )
        ),
        "feature_set_id": build_trading_env_feature_set_id(
            fundamental_features=fundamental_features,
            enable_sector_features=enable_sector_features,
            enable_cyq_features=enable_cyq_features,
            enable_market_env_features=enable_market_env_features,
            enable_market_env_probe_features=enable_market_env_probe_features,
            enable_stock_behavior_features=enable_stock_behavior_features,
            enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        ),
        "feature_names": list(feature_names),
        "feature_count": int(len(feature_names)),
        "feature_groups": groups,
        "feature_group_counts": {k: int(len(v)) for k, v in groups.items()},
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
    }
    if enable_market_env_probe_features:
        contract["enable_market_env_probe_features"] = True
    return contract


def build_market_env_observation_features(
    *,
    market_environment: str | None,
    market_env_confidence: float | None,
    market_risk_level: str | None,
    market_trend_direction: str | None,
    market_trend_strength: float | None,
    market_volatility_state: str | None,
) -> np.ndarray:
    env_code = float(
        _MARKET_ENVIRONMENT_CODE_MAP.get(str(market_environment or "").strip().lower(), 0.0)
    )
    risk_code = float(
        _MARKET_RISK_LEVEL_CODE_MAP.get(str(market_risk_level or "").strip().lower(), 0.0)
    )
    trend_code = float(
        _MARKET_TREND_DIRECTION_CODE_MAP.get(
            str(market_trend_direction or "").strip().lower(),
            0.0,
        )
    )
    vol_code = float(
        _MARKET_VOLATILITY_STATE_CODE_MAP.get(
            str(market_volatility_state or "").strip().lower(),
            0.0,
        )
    )
    try:
        confidence = float(market_env_confidence or 0.0)
    except Exception:
        confidence = 0.0
    try:
        trend_strength = float(market_trend_strength or 0.0)
    except Exception:
        trend_strength = 0.0
    confidence = float(max(0.0, min(1.0, confidence)))
    trend_strength = float(max(-1.0, min(1.0, trend_strength)))
    return np.asarray(
        [
            env_code,
            confidence,
            risk_code,
            trend_code,
            trend_strength,
            vol_code,
        ],
        dtype=float,
    )


def build_portfolio_observation_features(
    *,
    cash: float,
    shares_held: float,
    close0: float,
    max_position_size: float,
    total_portfolio_value: float | None = None,
) -> np.ndarray:
    cash0 = float(max(0.0, float(cash or 0.0)))
    sh0 = float(max(0.0, float(shares_held or 0.0)))
    close_px = float(max(0.0, float(close0 or 0.0)))
    max_pos = float(max(0.0, min(1.0, float(max_position_size or 0.0))))

    pos_val = float(sh0 * close_px)
    pv = float(total_portfolio_value) if total_portfolio_value is not None else float(cash0 + pos_val)
    pv = float(max(0.0, pv))

    if pv <= 0.0:
        return np.asarray([0.0, 0.0, 1.0, max_pos, max_pos], dtype=float)

    has_position = 1.0 if sh0 > 0.0 else 0.0
    position_ratio = float(max(0.0, min(1.0, pos_val / pv)))
    cash_ratio = float(max(0.0, min(1.0, cash0 / pv)))
    position_room_ratio = float(max(0.0, min(1.0, max_pos - position_ratio)))
    return np.asarray(
        [has_position, position_ratio, cash_ratio, max_pos, position_room_ratio],
        dtype=float,
    )
