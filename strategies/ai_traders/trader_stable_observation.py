"""
文件路径：strategies/ai_traders/trader_stable_observation.py
文件名：trader_stable_observation.py
文件职责：
- 承载 RL observation 契约、特征清单与纯特征构造函数；
- 保持与 `rl_training_runtime.py` 共用同一口径，避免训练/解释/验收看到的字段慢慢漂移；
- 只承载纯函数，不直接参与训练调度或交易执行。
"""

from __future__ import annotations

from typing import NotRequired, TypedDict

import numpy as np
import pandas as pd

from share.contracts.distribution_risk_contracts import (
    DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS,
)
from share.contracts.market_env_contracts import (
    D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES,
    get_market_env_probe_feature_names,
)
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_BASE,
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW,
    RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR,
)
from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_RATE_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_STRENGTH_FEATURE_NAMES,
)

TRADING_ENV_OBSERVATION_SCHEMA_VERSION = RL_OBSERVATION_SCHEMA_VERSION_FORMAL
_ROLLING_STANDARDIZATION_EXCEPTIONS = (TypeError, ValueError)
_FAST_VIEW_NUMERIC_ARRAY_EXCEPTIONS = (TypeError, ValueError, KeyError)
_FAST_VIEW_DATE_ARRAY_EXCEPTIONS = (TypeError, ValueError)


class TradingEnvObservationContract(TypedDict):
    schema_version: str
    feature_set_id: str
    feature_names: list[str]
    feature_count: int
    feature_groups: dict[str, list[str]]
    feature_group_counts: dict[str, int]
    enable_sector_features: bool
    enable_sector_weak_moneyflow_features: bool
    enable_sector_raw_facts: bool
    enable_cyq_features: bool
    enable_market_env_features: bool
    enable_market_env_raw_facts: bool
    enable_market_env_raw_breadth: bool
    enable_stock_behavior_features: bool
    enable_distribution_risk_candidate_features: bool
    enable_market_env_probe_features: NotRequired[bool]


class SymbolPriceDateFastView(TypedDict):
    open_values: np.ndarray | None
    high_values: np.ndarray | None
    low_values: np.ndarray | None
    close_values: np.ndarray | None
    date_values: list[pd.Timestamp | None] | None
    volume_values: np.ndarray | None


class SymbolMarketStateMatrixView(TypedDict):
    market_state_matrix: np.ndarray
    feature_names: list[str]


class SymbolMarketObservationView(TypedDict):
    market_state: np.ndarray
    feature_names: list[str]
    row_idx: int


def resolve_trading_env_schema_version(
    *,
    enable_stock_behavior_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
) -> str:
    if bool(enable_market_env_raw_breadth) and bool(enable_sector_raw_facts):
        return str(RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW)
    if bool(enable_market_env_raw_breadth):
        return str(RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH)
    if bool(enable_market_env_raw_facts) and bool(enable_stock_behavior_features):
        return str(RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    if bool(enable_market_env_raw_facts):
        return str(RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS)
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
    "volume_ratio_10d",
    "relative_strength_20d",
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
D1_SECTOR_RAW_FACT_FEATURE_NAMES: tuple[str, ...] = (
    "sector_pct_change",
    "sector_turnover_rate",
    "sector_count",
    "sector_heat_strength",
    "sector_heat_persistence",
    "sector_breadth_ratio",
    "sector_concentration_hhi",
)


def resolve_d1_sector_feature_names(
    *,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
) -> tuple[str, ...]:
    if bool(enable_sector_raw_facts):
        return D1_SECTOR_RAW_FACT_FEATURE_NAMES
    if bool(enable_sector_weak_moneyflow_features):
        return D1_SECTOR_FEATURE_NAMES_LEGACY
    return D1_SECTOR_FEATURE_NAMES
D1_CYQ_FEATURE_NAMES: tuple[str, ...] = (
    "cyq_winner_rate",
    "cyq_cost_50pct",
    "cyq_cost_band_width",
    "cyq_price_to_cost50",
)
D1_MARKET_ENV_PROBE_FEATURE_NAMES: tuple[str, ...] = get_market_env_probe_feature_names()
D1_STOCK_BEHAVIOR_FEATURE_NAMES: tuple[str, ...] = (
    "amplitude_mean_20d",
    "turnover_spike_freq_20d",
    "return_skew_20d",
    "crash_tail_ratio_20d",
    "gap_up_freq_20d",
)
D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    *DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS,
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


def resolve_d1_market_env_feature_names(
    *,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
) -> tuple[str, ...]:
    if bool(enable_market_env_raw_breadth):
        return D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES
    if bool(enable_market_env_raw_facts):
        return D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    return D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES


def _ensure_technical_extension_features(frame: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return frame
    out = frame.copy()
    if "volume_ratio_10d" not in out.columns:
        volume = pd.to_numeric(out.get("volume", pd.Series(np.nan, index=out.index)), errors="coerce")
        volume_ma10 = pd.to_numeric(out.get("volume_ma10", volume.rolling(window=10, min_periods=2).mean()), errors="coerce")
        out["volume_ratio_10d"] = (volume / volume_ma10.replace(0.0, np.nan)).astype(float)
    if "relative_strength_20d" not in out.columns:
        close = pd.to_numeric(out.get("close", pd.Series(np.nan, index=out.index)), errors="coerce")
        stock_ret_20d = close.pct_change(20)
        market_ret_20d = pd.to_numeric(
            out.get("market_index_ret_20d", pd.Series(0.0, index=out.index)),
            errors="coerce",
        )
        out["relative_strength_20d"] = (stock_ret_20d - market_ret_20d).astype(float)
    return out


def build_trading_env_feature_names(
    *,
    fundamental_features: list[str] | tuple[str, ...] | None = None,
    enable_sector_features: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
) -> list[str]:
    feature_names = list(TECHNICAL_FEATURE_NAMES)
    if fundamental_features:
        feature_names.extend(list(fundamental_features))
    if enable_sector_features:
        feature_names.extend(
            list(
                resolve_d1_sector_feature_names(
                    enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
                    enable_sector_raw_facts=enable_sector_raw_facts,
                )
            )
        )
    if enable_cyq_features:
        feature_names.extend(list(D1_CYQ_FEATURE_NAMES))
    if enable_market_env_features:
        feature_names.extend(
            list(
                resolve_d1_market_env_feature_names(
                    enable_market_env_raw_facts=enable_market_env_raw_facts,
                    enable_market_env_raw_breadth=enable_market_env_raw_breadth,
                )
            )
        )
    if enable_market_env_probe_features:
        feature_names.extend(list(D1_MARKET_ENV_PROBE_FEATURE_NAMES))
    if enable_stock_behavior_features:
        feature_names.extend(list(D1_STOCK_BEHAVIOR_FEATURE_NAMES))
    if enable_distribution_risk_candidate_features:
        feature_names.extend(list(D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES))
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
    enable_distribution_risk_candidate_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
) -> str:
    schema_version = resolve_trading_env_schema_version(
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_sector_raw_facts=bool(enable_sector_raw_facts),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
    )
    fundamental_count = len(list(fundamental_features or []))
    sector_count = (
        len(resolve_d1_sector_feature_names(
            enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
            enable_sector_raw_facts=enable_sector_raw_facts,
        ))
        if enable_sector_features
        else 0
    )
    cyq_count = len(D1_CYQ_FEATURE_NAMES) if enable_cyq_features else 0
    market_env_count = (
        len(
            resolve_d1_market_env_feature_names(
                enable_market_env_raw_facts=enable_market_env_raw_facts,
                enable_market_env_raw_breadth=enable_market_env_raw_breadth,
            )
        )
        if enable_market_env_features
        else 0
    )
    stock_behavior_count = len(D1_STOCK_BEHAVIOR_FEATURE_NAMES) if enable_stock_behavior_features else 0
    distribution_risk_candidate_count = (
        len(D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES) if enable_distribution_risk_candidate_features else 0
    )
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
    if enable_distribution_risk_candidate_features:
        feature_set_id = feature_set_id.replace(
            f"__portfolio{len(PORTFOLIO_FEATURE_NAMES)}",
            (
                f"__drisk{distribution_risk_candidate_count}"
                f"__portfolio{len(PORTFOLIO_FEATURE_NAMES)}"
            ),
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
    enable_distribution_risk_candidate_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
) -> TradingEnvObservationContract:
    feature_names = build_trading_env_feature_names(
        fundamental_features=fundamental_features,
        enable_sector_features=enable_sector_features,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
        enable_market_env_raw_facts=enable_market_env_raw_facts,
        enable_market_env_raw_breadth=enable_market_env_raw_breadth,
    )
    sector_feature_names = resolve_d1_sector_feature_names(
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
    )
    groups: dict[str, list[str]] = {
        "technical": list(TECHNICAL_FEATURE_NAMES),
        "fundamental": list(fundamental_features or []),
        "sector": list(sector_feature_names) if enable_sector_features else [],
        "cyq": list(D1_CYQ_FEATURE_NAMES) if enable_cyq_features else [],
        "market_env": (
            list(
                resolve_d1_market_env_feature_names(
                    enable_market_env_raw_facts=enable_market_env_raw_facts,
                    enable_market_env_raw_breadth=enable_market_env_raw_breadth,
                )
            )
            if enable_market_env_features
            else []
        ),
        "stock_behavior": list(D1_STOCK_BEHAVIOR_FEATURE_NAMES) if enable_stock_behavior_features else [],
        "distribution_risk_candidate": (
            list(D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES)
            if enable_distribution_risk_candidate_features
            else []
        ),
        "portfolio": list(PORTFOLIO_FEATURE_NAMES),
    }
    if enable_market_env_probe_features:
        groups["market_env_probe"] = list(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    contract: TradingEnvObservationContract = {
        "schema_version": str(
            resolve_trading_env_schema_version(
                enable_stock_behavior_features=bool(enable_stock_behavior_features),
                enable_market_env_probe_features=bool(enable_market_env_probe_features),
                enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
                enable_sector_raw_facts=bool(enable_sector_raw_facts),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
        ),
        "feature_set_id": build_trading_env_feature_set_id(
            fundamental_features=fundamental_features,
            enable_sector_features=enable_sector_features,
            enable_cyq_features=enable_cyq_features,
            enable_market_env_features=enable_market_env_features,
            enable_market_env_probe_features=enable_market_env_probe_features,
            enable_stock_behavior_features=enable_stock_behavior_features,
            enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
            enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
            enable_sector_raw_facts=enable_sector_raw_facts,
            enable_market_env_raw_facts=enable_market_env_raw_facts,
            enable_market_env_raw_breadth=enable_market_env_raw_breadth,
        ),
        "feature_names": list(feature_names),
        "feature_count": int(len(feature_names)),
        "feature_groups": groups,
        "feature_group_counts": {k: int(len(v)) for k, v in groups.items()},
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_sector_raw_facts": bool(enable_sector_raw_facts),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
        "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
        "enable_distribution_risk_candidate_features": bool(enable_distribution_risk_candidate_features),
    }
    if enable_market_env_probe_features:
        contract["enable_market_env_probe_features"] = True
    return contract


def _coerce_numeric_feature_frame(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
) -> pd.DataFrame:
    if not cols:
        return pd.DataFrame(index=data.index)
    frame = data.copy()
    for col in cols:
        if col not in frame.columns:
            frame[col] = float("nan")
    return frame[list(cols)].replace([np.inf, -np.inf], np.nan).astype(float)


def _build_window_feature_state(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
    *,
    row_idx: int,
    window_size: int,
    state_standardization_mode: str,
) -> np.ndarray:
    if not cols:
        return np.zeros(0, dtype=float)
    frame = _coerce_numeric_feature_frame(data, cols)
    mode = str(state_standardization_mode or "window").strip().lower()
    if mode in ("window", "rolling", "per_window"):
        try:
            rolling_mean = frame.rolling(window=int(window_size), min_periods=1).mean()
            rolling_std = frame.rolling(window=int(window_size), min_periods=1).std(ddof=0)
            frame = (frame - rolling_mean) / (rolling_std + 1e-6)
        except _ROLLING_STANDARDIZATION_EXCEPTIONS:
            pass
    idx = max(0, min(int(row_idx), int(len(frame.index)) - 1))
    row = np.asarray(frame.iloc[idx], dtype=float)
    return np.nan_to_num(row, nan=0.0, posinf=0.0, neginf=0.0)


def _build_window_feature_state_matrix(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
    *,
    window_size: int,
    state_standardization_mode: str,
) -> np.ndarray:
    if not cols:
        return np.zeros((0, 0), dtype=np.float32)
    frame = _coerce_numeric_feature_frame(data, cols)
    mode = str(state_standardization_mode or "window").strip().lower()
    if mode in ("window", "rolling", "per_window"):
        try:
            rolling_mean = frame.rolling(window=int(window_size), min_periods=1).mean()
            rolling_std = frame.rolling(window=int(window_size), min_periods=1).std(ddof=0)
            frame = (frame - rolling_mean) / (rolling_std + 1e-6)
        except _ROLLING_STANDARDIZATION_EXCEPTIONS:
            pass
    values = np.asarray(frame, dtype=np.float32)
    return np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)


def _build_raw_feature_state(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
    *,
    row_idx: int,
) -> np.ndarray:
    if not cols:
        return np.zeros(0, dtype=float)
    frame = _coerce_numeric_feature_frame(data, cols).fillna(0.0)
    idx = max(0, min(int(row_idx), int(len(frame.index)) - 1))
    row = np.asarray(frame.iloc[idx], dtype=float)
    return np.nan_to_num(row, nan=0.0, posinf=0.0, neginf=0.0)


def build_trading_env_market_env_state(
    *,
    data: pd.DataFrame,
    current_step: int,
    window_size: int,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
) -> np.ndarray:
    """Return the raw MarketEnv facts for one seat-level canonical slot."""
    frame = _ensure_technical_extension_features(
        data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame()
    )
    names = resolve_d1_market_env_feature_names(
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
    )
    row_idx = int(max(0, int(current_step)) + max(1, int(window_size)) - 1)
    return _build_raw_feature_state(frame, names, row_idx=row_idx).astype(np.float32)


def _build_raw_feature_state_matrix(
    data: pd.DataFrame,
    cols: list[str] | tuple[str, ...],
) -> np.ndarray:
    if not cols:
        return np.zeros((0, 0), dtype=np.float32)
    frame = _coerce_numeric_feature_frame(data, cols).fillna(0.0)
    values = np.asarray(frame, dtype=np.float32)
    return np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)


def build_symbol_price_date_fast_view(*, data: pd.DataFrame) -> SymbolPriceDateFastView:
    """Build seat-native close/date arrays for price and trade-date lookup."""
    frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame()
    close_values: np.ndarray | None = None
    date_values: list[pd.Timestamp | None] | None = None
    open_values: np.ndarray | None = None
    high_values: np.ndarray | None = None
    low_values: np.ndarray | None = None
    volume_values: np.ndarray | None = None
    try:
        if "close" in getattr(frame, "columns", []):
            close_values = np.asarray(frame["close"], dtype=np.float32).reshape(-1)
    except _FAST_VIEW_NUMERIC_ARRAY_EXCEPTIONS:
        close_values = None
    try:
        raw_date_values: object
        if "date" in getattr(frame, "columns", []):
            raw_date_values = frame["date"]
        else:
            raw_date_values = list(getattr(frame, "index", []))
        raw_dates = pd.to_datetime(raw_date_values, errors="coerce")
        date_values = [
            (pd.Timestamp(item) if not pd.isna(item) else None)
            for item in list(raw_dates)
        ]
    except _FAST_VIEW_DATE_ARRAY_EXCEPTIONS:
        date_values = None
    try:
        if "open" in getattr(frame, "columns", []):
            # The T+1 venue check needs the original open, including exact limit prices.
            open_values = np.array(frame["open"], dtype=np.float64, copy=True).reshape(-1)
    except _FAST_VIEW_NUMERIC_ARRAY_EXCEPTIONS:
        open_values = None
    try:
        if "high" in getattr(frame, "columns", []):
            high_values = np.asarray(frame["high"], dtype=np.float32).reshape(-1)
    except _FAST_VIEW_NUMERIC_ARRAY_EXCEPTIONS:
        high_values = None
    try:
        if "low" in getattr(frame, "columns", []):
            low_values = np.asarray(frame["low"], dtype=np.float32).reshape(-1)
    except _FAST_VIEW_NUMERIC_ARRAY_EXCEPTIONS:
        low_values = None
    try:
        if "volume" in getattr(frame, "columns", []):
            volume_values = np.asarray(frame["volume"], dtype=np.float32).reshape(-1)
    except _FAST_VIEW_NUMERIC_ARRAY_EXCEPTIONS:
        volume_values = None
    return {
        "open_values": open_values,
        "high_values": high_values,
        "low_values": low_values,
        "close_values": close_values,
        "date_values": date_values,
        "volume_values": volume_values,
    }


def build_symbol_market_state_matrix(
    *,
    data: pd.DataFrame,
    window_size: int,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    state_standardization_mode: str = "window",
) -> SymbolMarketStateMatrixView:
    frame = _ensure_technical_extension_features(data if isinstance(data, pd.DataFrame) else pd.DataFrame())
    sector_features = (
        list(
            resolve_d1_sector_feature_names(
                enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
                enable_sector_raw_facts=bool(enable_sector_raw_facts),
            )
        )
        if bool(enable_sector_features)
        else []
    )
    cyq_features = list(D1_CYQ_FEATURE_NAMES) if bool(enable_cyq_features) else []
    market_env_features = (
        list(
            resolve_d1_market_env_feature_names(
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
        )
        if bool(enable_market_env_features)
        else []
    )
    market_env_probe_features = (
        list(D1_MARKET_ENV_PROBE_FEATURE_NAMES) if bool(enable_market_env_probe_features) else []
    )
    stock_behavior_features = (
        list(D1_STOCK_BEHAVIOR_FEATURE_NAMES) if bool(enable_stock_behavior_features) else []
    )
    distribution_risk_candidate_features = (
        list(D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES)
        if bool(enable_distribution_risk_candidate_features)
        else []
    )
    parts: list[np.ndarray] = [
        _build_window_feature_state_matrix(
            frame,
            list(TECHNICAL_FEATURE_NAMES),
            window_size=int(window_size),
            state_standardization_mode=state_standardization_mode,
        )
    ]
    if sector_features:
        parts.append(
            _build_window_feature_state_matrix(
                frame,
                sector_features,
                window_size=int(window_size),
                state_standardization_mode=state_standardization_mode,
            )
        )
    if cyq_features:
        parts.append(
            _build_window_feature_state_matrix(
                frame,
                cyq_features,
                window_size=int(window_size),
                state_standardization_mode=state_standardization_mode,
            )
        )
    if market_env_features:
        parts.append(_build_raw_feature_state_matrix(frame, market_env_features))
    if market_env_probe_features:
        parts.append(_build_raw_feature_state_matrix(frame, market_env_probe_features))
    if stock_behavior_features:
        parts.append(
            _build_window_feature_state_matrix(
                frame,
                stock_behavior_features,
                window_size=int(window_size),
                state_standardization_mode=state_standardization_mode,
            )
        )
    if distribution_risk_candidate_features:
        parts.append(_build_raw_feature_state_matrix(frame, distribution_risk_candidate_features))
    matrix = np.concatenate(parts, axis=1) if len(parts) > 1 else parts[0]
    feature_names = build_trading_env_feature_names(
        fundamental_features=[],
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_sector_raw_facts=bool(enable_sector_raw_facts),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
    )
    market_feature_names = feature_names[: -len(PORTFOLIO_FEATURE_NAMES)]
    if matrix.shape[1] < len(market_feature_names):
        matrix = np.concatenate(
            [
                matrix,
                np.zeros((matrix.shape[0], len(market_feature_names) - matrix.shape[1]), dtype=np.float32),
            ],
            axis=1,
        )
    elif matrix.shape[1] > len(market_feature_names):
        matrix = matrix[:, : len(market_feature_names)]
    return {
        "market_state_matrix": np.asarray(matrix, dtype=np.float32),
        "feature_names": list(market_feature_names),
    }


def build_symbol_market_observation_view(
    *,
    data: pd.DataFrame,
    current_step: int,
    window_size: int,
    fundamental_features: list[str] | tuple[str, ...] | None = None,
    fundamental_values: list[float] | tuple[float, ...] | np.ndarray | None = None,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    state_standardization_mode: str = "window",
    precomputed_market_state_matrix: np.ndarray | None = None,
) -> SymbolMarketObservationView:
    """Build the per-symbol market-state prefix used by the seat env.

    This excludes portfolio features, reward, trade info, and action-space behavior.
    """
    frame = _ensure_technical_extension_features(data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame())
    end = int(current_step) + int(window_size)
    row_idx = int(end) - 1
    sector_features = (
        list(
            resolve_d1_sector_feature_names(
                enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
                enable_sector_raw_facts=bool(enable_sector_raw_facts),
            )
        )
        if bool(enable_sector_features)
        else []
    )
    cyq_features = list(D1_CYQ_FEATURE_NAMES) if bool(enable_cyq_features) else []
    market_env_features = (
        list(
            resolve_d1_market_env_feature_names(
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
        )
        if bool(enable_market_env_features)
        else []
    )
    market_env_probe_features = (
        list(D1_MARKET_ENV_PROBE_FEATURE_NAMES) if bool(enable_market_env_probe_features) else []
    )
    stock_behavior_features = (
        list(D1_STOCK_BEHAVIOR_FEATURE_NAMES) if bool(enable_stock_behavior_features) else []
    )
    distribution_risk_candidate_features = (
        list(D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES)
        if bool(enable_distribution_risk_candidate_features)
        else []
    )
    fundamental_names = list(fundamental_features or [])

    feature_names = build_trading_env_feature_names(
        fundamental_features=fundamental_names,
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_sector_raw_facts=bool(enable_sector_raw_facts),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
    )
    prefix_feature_names = list(feature_names[: -len(PORTFOLIO_FEATURE_NAMES)])
    if fundamental_names:
        non_fundamental_feature_names = [
            name for name in prefix_feature_names if name not in set(fundamental_names)
        ]
    else:
        non_fundamental_feature_names = list(prefix_feature_names)
    parts: list[np.ndarray] = []
    if precomputed_market_state_matrix is not None and fundamental_names:
        row_idx_clamped = (
            int(max(0, min(int(row_idx), int(precomputed_market_state_matrix.shape[0]) - 1)))
            if int(getattr(precomputed_market_state_matrix, "shape", (0,))[0] or 0) > 0
            else 0
        )
        precomputed_row = np.asarray(precomputed_market_state_matrix[row_idx_clamped], dtype=float)
    elif precomputed_market_state_matrix is not None:
        row_idx_clamped = (
            int(max(0, min(int(row_idx), int(precomputed_market_state_matrix.shape[0]) - 1)))
            if int(getattr(precomputed_market_state_matrix, "shape", (0,))[0] or 0) > 0
            else 0
        )
        market_state = np.asarray(precomputed_market_state_matrix[row_idx_clamped], dtype=float)
    else:
        precomputed_row = None
        row_idx_clamped = int(max(0, min(int(row_idx), int(len(frame.index)) - 1))) if len(frame.index) else 0
    if precomputed_market_state_matrix is None:
        parts.append(
            _build_window_feature_state(
                frame,
                list(TECHNICAL_FEATURE_NAMES),
                row_idx=row_idx,
                window_size=int(window_size),
                state_standardization_mode=state_standardization_mode,
            )
        )
        if sector_features:
            parts.append(
                _build_window_feature_state(
                    frame,
                    sector_features,
                    row_idx=row_idx,
                    window_size=int(window_size),
                    state_standardization_mode=state_standardization_mode,
                )
            )
        if cyq_features:
            parts.append(
                _build_window_feature_state(
                    frame,
                    cyq_features,
                    row_idx=row_idx,
                    window_size=int(window_size),
                    state_standardization_mode=state_standardization_mode,
                )
            )
        if market_env_features:
            parts.append(_build_raw_feature_state(frame, market_env_features, row_idx=row_idx))
        if market_env_probe_features:
            parts.append(_build_raw_feature_state(frame, market_env_probe_features, row_idx=row_idx))
        if stock_behavior_features:
            parts.append(
                _build_window_feature_state(
                    frame,
                    stock_behavior_features,
                    row_idx=row_idx,
                    window_size=int(window_size),
                    state_standardization_mode=state_standardization_mode,
                )
            )
        if distribution_risk_candidate_features:
            parts.append(_build_raw_feature_state(frame, distribution_risk_candidate_features, row_idx=row_idx))
        market_state = np.concatenate(parts) if len(parts) > 1 else parts[0]
    elif fundamental_names:
        parts.append(np.asarray(precomputed_row, dtype=float))
    if fundamental_names:
        if fundamental_values is None:
            raw_fundamental = np.zeros(len(fundamental_names), dtype=float)
        else:
            raw_fundamental = np.asarray(list(fundamental_values), dtype=float).reshape(-1)
        if raw_fundamental.size < len(fundamental_names):
            raw_fundamental = np.concatenate(
                [raw_fundamental, np.zeros(len(fundamental_names) - int(raw_fundamental.size), dtype=float)]
            )
        parts.append(np.nan_to_num(raw_fundamental[: len(fundamental_names)], nan=0.0, posinf=0.0, neginf=0.0))
        market_state = np.concatenate(parts) if len(parts) > 1 else parts[0]
        precomputed_len = len(precomputed_row) if precomputed_row is not None else 0
        market_feature_names = list(non_fundamental_feature_names[:precomputed_len]) if precomputed_market_state_matrix is not None else list(non_fundamental_feature_names)
        rebuilt_feature_names = []
        non_fund_idx = 0
        fund_idx = 0
        fundamental_set = set(fundamental_names)
        for name in prefix_feature_names:
            if name in fundamental_set:
                rebuilt_feature_names.append(fundamental_names[fund_idx])
                fund_idx += 1
            else:
                rebuilt_feature_names.append(market_feature_names[non_fund_idx])
                non_fund_idx += 1
        market_feature_names = rebuilt_feature_names
    else:
        market_feature_names = list(prefix_feature_names)
    row_idx_clamped = int(max(0, min(int(row_idx), int(len(frame.index)) - 1))) if len(frame.index) else 0
    return {
        "market_state": np.nan_to_num(market_state, nan=0.0, posinf=0.0, neginf=0.0).astype(float),
        "feature_names": list(market_feature_names),
        "row_idx": row_idx_clamped,
    }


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
