#!/usr/bin/env python3
"""市场环境数据契约定义 - Share层契约
定义市场环境相关的数据契约，确保数据结构一致性和类型安全
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from share.types.market_environment_types import (
    MarketEnvironment,
    MarketEnvTraderStyle,
    TrendDirection,
    VolatilityState,
)

JsonDict = dict[str, object]
MarketEnvProbabilityMapping = (
    Mapping[str, object]
    | Mapping[MarketEnvironment, object]
    | Mapping[object, object]
)

MARKET_ENV_PROBABILITY_LABEL_ORDER: tuple[str, ...] = (
    "high_volatility",
    "low_volatility",
    "trend_up",
    "trend_down",
    "neutral",
)

MARKET_ENV_DIRECTION_AXIS_LABELS: tuple[str, ...] = ("trend_up", "trend_down", "neutral")
MARKET_ENV_VOLATILITY_AXIS_LABELS: tuple[str, ...] = ("high_volatility", "low_volatility")

D1_MARKET_ENV_PROBABILITY_CORE_FEATURE_NAMES: tuple[str, ...] = (
    "market_env_prob_high_volatility",
    "market_env_prob_low_volatility",
    "market_env_prob_trend_up",
    "market_env_prob_trend_down",
    "market_env_prob_neutral",
    # Compatibility diagnostics across all five labels. Business confidence is the
    # direction+volatility two-axis read in market_env_confidence.
    "market_env_probability_top1",
    "market_env_probability_top2_margin",
    "market_env_probability_entropy",
    "market_env_probability_missing_flag",
)

D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES: tuple[str, ...] = D1_MARKET_ENV_PROBABILITY_CORE_FEATURE_NAMES

D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "market_env_trend_axis_score_candidate",
    "market_env_volatility_axis_score_candidate",
    "market_env_location_axis_score_candidate",
    "market_env_transition_axis_score_candidate",
    "market_env_confidence_stability_axis_score_candidate",
)

D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES: tuple[str, ...] = (
    "market_index_ret_5d",
    "market_index_ret_20d",
    "market_index_vol_20d",
    "market_index_volume_ratio_20d",
    "market_index_above_ma20",
    "market_index_drawdown_60d",
    "market_index_rally_60d",
)

D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES: tuple[str, ...] = (
    "market_breadth_ratio",
    "market_breadth_5d_avg",
    "market_breadth_up_count",
    "market_breadth_down_count",
    "market_breadth_missing_flag",
)

D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES: tuple[str, ...] = (
    *D1_MARKET_ENV_PROBABILITY_CORE_FEATURE_NAMES,
    *D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES,
)

D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES: tuple[str, ...] = (
    *D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES,
    *D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES,
)

MARKET_ENV_PROBE_FEATURE_NAMES: tuple[str, ...] = (
    "volume_ratio",
    "volatility_percentile",
    "volatility_trend",
    "volume_trend",
)

def _safe_probability_float(value: object) -> float | None:
    try:
        if not isinstance(value, str | int | float):
            return None
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(out):
        return None
    return float(max(0.0, min(1.0, out)))


def _rank_probability_items(distribution: dict[str, float]) -> list[tuple[str, float]]:
    return sorted(
        [(str(label), float(distribution.get(label, 0.0) or 0.0)) for label in distribution],
        key=lambda item: (float(item[1]), str(item[0])),
        reverse=True,
    )


def _normalize_probability_mapping(
    probability_distribution: MarketEnvProbabilityMapping | None,
) -> dict[str, object]:
    if not isinstance(probability_distribution, Mapping):
        return {}
    return {
        str(key.value if isinstance(key, MarketEnvironment) else key): value
        for key, value in probability_distribution.items()
    }


def _axis_probability_top_read(
    distribution: dict[str, float],
    labels: tuple[str, ...],
) -> JsonDict:
    values = {label: float(distribution.get(label, 0.0) or 0.0) for label in labels}
    total = float(sum(values.values()))
    if total <= 0.0:
        return {
            "top1": "",
            "top1_probability": 0.0,
            "top2_margin": 0.0,
            "available": False,
        }
    normalized = {label: float(value / total) for label, value in values.items()}
    ranked = _rank_probability_items(normalized)
    top1_label, top1_probability = ranked[0]
    top2_probability = ranked[1][1] if len(ranked) > 1 else 0.0
    return {
        "top1": str(top1_label),
        "top1_probability": float(top1_probability),
        "top2_margin": float(max(0.0, top1_probability - top2_probability)),
        "available": True,
    }


def build_market_env_axis_probability_read(
    probability_distribution: MarketEnvProbabilityMapping | None,
) -> JsonDict:
    """Build a two-axis read from the existing MarketEnv probability vector.

    This is a readout helper only. It does not change formal probability features:
    the five-label Top1/Top2 values remain a legacy cross-axis compatibility read.
    """
    raw = _normalize_probability_mapping(probability_distribution)
    distribution: dict[str, float] = {}
    for label in MARKET_ENV_PROBABILITY_LABEL_ORDER:
        value = _safe_probability_float(raw.get(label))
        distribution[str(label)] = float(value or 0.0)
    if sum(distribution.values()) <= 0.0:
        return {
            "probability_axis_read_version": "market_env_probability_axis_read_v1",
            "probability_confidence_semantics": "direction_volatility_axis_combined",
            "probability_distribution": dict(distribution),
            "probability_market_top1": "",
            "probability_market_top1_probability": 0.0,
            "probability_market_top2_margin": 0.0,
            "probability_market_top2_margin_scope": "legacy_cross_axis_five_label_compatibility",
            "probability_direction_top1": "",
            "probability_direction_top1_probability": 0.0,
            "probability_direction_confidence": 0.0,
            "probability_direction_top2_margin": 0.0,
            "probability_volatility_top1": "",
            "probability_volatility_top1_probability": 0.0,
            "probability_volatility_confidence": 0.0,
            "probability_volatility_top2_margin": 0.0,
            "probability_combined_state": "",
            "probability_combined_confidence": 0.0,
            "probability_combined_margin": 0.0,
            "probability_axis_uncertain": True,
            "business_read": "direction_axis_plus_volatility_axis",
        }
    legacy_ranked = _rank_probability_items(distribution)
    legacy_top1 = str(legacy_ranked[0][0]) if legacy_ranked else ""
    legacy_top1_probability = float(legacy_ranked[0][1]) if legacy_ranked else 0.0
    legacy_top2_probability = float(legacy_ranked[1][1]) if len(legacy_ranked) > 1 else 0.0
    direction = _axis_probability_top_read(distribution, MARKET_ENV_DIRECTION_AXIS_LABELS)
    volatility = _axis_probability_top_read(distribution, MARKET_ENV_VOLATILITY_AXIS_LABELS)
    direction_top1 = str(direction.get("top1") or "")
    volatility_top1 = str(volatility.get("top1") or "")
    combined_state = (
        f"{direction_top1}+{volatility_top1}"
        if direction_top1 and volatility_top1
        else ""
    )
    direction_confidence = float(_safe_probability_float(direction.get("top1_probability")) or 0.0)
    volatility_confidence = float(_safe_probability_float(volatility.get("top1_probability")) or 0.0)
    direction_margin = float(_safe_probability_float(direction.get("top2_margin")) or 0.0)
    volatility_margin = float(_safe_probability_float(volatility.get("top2_margin")) or 0.0)
    combined_confidence = float(min(direction_confidence, volatility_confidence)) if combined_state else 0.0
    combined_margin = float(min(direction_margin, volatility_margin)) if combined_state else 0.0
    return {
        "probability_axis_read_version": "market_env_probability_axis_read_v1",
        "probability_confidence_semantics": "direction_volatility_axis_combined",
        "probability_distribution": dict(distribution),
        "probability_market_top1": legacy_top1,
        "probability_market_top1_probability": float(legacy_top1_probability),
        "probability_market_top2_margin": float(max(0.0, legacy_top1_probability - legacy_top2_probability)),
        "probability_market_top2_margin_scope": "legacy_cross_axis_five_label_compatibility",
        "probability_direction_top1": direction_top1,
        "probability_direction_top1_probability": direction_confidence,
        "probability_direction_confidence": direction_confidence,
        "probability_direction_top2_margin": direction_margin,
        "probability_volatility_top1": volatility_top1,
        "probability_volatility_top1_probability": volatility_confidence,
        "probability_volatility_confidence": volatility_confidence,
        "probability_volatility_top2_margin": volatility_margin,
        "probability_combined_state": combined_state,
        "probability_combined_confidence": combined_confidence,
        "probability_combined_margin": combined_margin,
        "probability_axis_uncertain": bool(combined_confidence < 0.65 or combined_margin < 0.10),
        "business_read": "direction_axis_plus_volatility_axis",
    }


def build_market_env_probability_observation_features(
    *,
    probability_distribution: MarketEnvProbabilityMapping | None,
    market_env_confidence: float | None = None,
    market_trend_direction: str | None = None,
    market_volatility_state: str | None = None,
    drawdown_from_60d_high: float | None = None,
    rally_from_60d_low: float | None = None,
    include_axis_candidates: bool = False,
) -> np.ndarray:
    distribution = _normalize_probability_mapping(probability_distribution)
    values: list[float] = []
    missing_probability = False
    ordered_probs: list[float] = []
    for label in MARKET_ENV_PROBABILITY_LABEL_ORDER:
        prob = _safe_probability_float(distribution.get(label))
        if prob is None:
            missing_probability = True
            prob = 0.0
        ordered_probs.append(float(prob))
        values.append(float(prob))

    sorted_probs = sorted(ordered_probs, reverse=True)
    top1 = float(sorted_probs[0]) if sorted_probs else 0.0
    top2 = float(sorted_probs[1]) if len(sorted_probs) > 1 else 0.0
    total = float(sum(ordered_probs))
    entropy = 0.0
    if total > 0.0:
        normalized = [float(item / total) for item in ordered_probs if item > 0.0]
        if normalized:
            denom = float(np.log(len(MARKET_ENV_PROBABILITY_LABEL_ORDER)))
            raw_entropy = -sum(float(p * np.log(p)) for p in normalized)
            entropy = float(raw_entropy / denom) if denom > 0.0 else 0.0
    values.extend(
        [
            top1,
            float(top1 - top2),
            float(max(0.0, min(1.0, entropy))),
            1.0 if missing_probability else 0.0,
        ]
    )

    if not bool(include_axis_candidates):
        return np.asarray(values, dtype=float)

    axis_read = build_market_env_axis_probability_read(distribution)
    trend_direction = str(market_trend_direction or "").strip().lower()
    volatility_state = str(market_volatility_state or "").strip().lower()
    trend_score = {"upward": 1.0, "sideways": 0.0, "downward": -1.0}.get(trend_direction, 0.0)
    volatility_score = {"low": -1.0, "medium": 0.0, "high": 1.0, "extreme": 2.0}.get(
        volatility_state,
        0.0,
    )
    try:
        drawdown = float(drawdown_from_60d_high or 0.0)
    except (TypeError, ValueError, OverflowError):
        drawdown = 0.0
    try:
        rally = float(rally_from_60d_low or 0.0)
    except (TypeError, ValueError, OverflowError):
        rally = 0.0
    try:
        confidence = float(market_env_confidence or 0.0)
    except (TypeError, ValueError, OverflowError):
        confidence = 0.0
    axis_confidence = _safe_probability_float(axis_read.get("probability_combined_confidence"))
    if axis_confidence is not None:
        confidence = float(axis_confidence)
    values.extend(
        [
            float(trend_score),
            float(volatility_score),
            float(rally - abs(drawdown)),
            0.0,
            float(confidence + (top1 - top2) - entropy),
        ]
    )
    return np.asarray(values, dtype=float)


def get_market_env_probe_feature_names(*, profile: str | None = None) -> tuple[str, ...]:
    _ = profile
    return tuple(MARKET_ENV_PROBE_FEATURE_NAMES)


@dataclass
class IndexDataContract:
    """指数数据契约"""

    # 必需字段
    trade_date: str  # 交易日期 YYYYMMDD
    close: float  # 收盘价
    open: float  # 开盘价
    high: float  # 最高价
    low: float  # 最低价
    volume: float  # 成交量

    # 可选字段
    pct_chg: float | None = None  # 涨跌幅
    amount: float | None = None  # 成交额
    pre_close: float | None = None  # 前收盘价

    def __post_init__(self) -> None:
        """数据验证"""
        if self.close <= 0:
            raise ValueError("收盘价必须大于0")
        if self.volume < 0:
            raise ValueError("成交量不能为负数")


#
# NOTE(SSOT):
# - 板块维度统一以 THS_*（ths_daily/ths_index/ths_member）为事实源；
# - legacy 概念/行业 DataFrame 口径已被全仓替换为“板块口径”，旧契约已删除（避免口径漂移）。


@dataclass
class MacroDataContract:
    """宏观数据契约"""

    # 必需字段
    trade_date: str  # 交易日期 YYYYMMDD
    indicator_name: str  # 指标名称
    value: float  # 指标值

    # 可选字段
    unit: str | None = None  # 单位
    source: str | None = None  # 数据源
    frequency: str | None = None  # 频率: daily/weekly/monthly

    def __post_init__(self) -> None:
        """数据验证"""
        if not self.indicator_name.strip():
            raise ValueError("指标名称不能为空")


# ==================== THS Sector (同花顺板块，SSOT) ====================


@dataclass
class ThsSectorDailyContract:
    """同花顺板块日行情契约（SSOT：ths_daily 原始字段）"""

    ts_code: str  # 板块代码（如 885760.TI）
    trade_date: str  # 交易日期 YYYYMMDD
    open: float
    high: float
    low: float
    close: float
    pre_close: float | None = None
    avg_price: float | None = None
    change: float | None = None
    pct_change: float | None = None
    vol: float | None = None
    turnover_rate: float | None = None
    total_mv: float | None = None
    float_mv: float | None = None

    def __post_init__(self) -> None:
        if not str(self.ts_code or "").strip():
            raise ValueError("ts_code 不能为空")
        if not str(self.trade_date or "").strip():
            raise ValueError("trade_date 不能为空")
        if self.close <= 0:
            raise ValueError("close 必须大于 0")


@dataclass
class ThsSectorIndexContract:
    """同花顺板块列表契约（SSOT：ths_index 原始字段）"""

    ts_code: str  # 板块代码
    name: str  # 板块名称
    count: int | None = None  # 成分股数量
    exchange: str | None = None
    list_date: str | None = None
    type: str | None = None  # 板块类型（N/I/TH/BB 等）

    def __post_init__(self) -> None:
        if not str(self.ts_code or "").strip():
            raise ValueError("ts_code 不能为空")
        if not str(self.name or "").strip():
            raise ValueError("name 不能为空")


@dataclass
class ThsSectorMemberContract:
    """同花顺板块成分股映射契约（SSOT：ths_member 原始字段）"""

    ts_code: str  # 板块代码
    con_code: str  # 成分股代码（如 000001.SZ）
    con_name: str | None = None
    is_new: str | None = None  # Y/N
    weight: float | None = None
    in_date: str | None = None
    out_date: str | None = None

    def __post_init__(self) -> None:
        if not str(self.ts_code or "").strip():
            raise ValueError("ts_code 不能为空")
        if not str(self.con_code or "").strip():
            raise ValueError("con_code 不能为空")


@dataclass
class MarketEnvJudgeInputContract:
    """MarketEnvJudge输入数据契约"""

    index_data: pd.DataFrame  # 指数数据
    sector_daily_data: pd.DataFrame | None = None  # 板块日行情（ths_daily）
    sector_index: pd.DataFrame | None = None  # 板块列表（ths_index）
    sector_member: pd.DataFrame | None = None  # 板块成分（ths_member）
    macro_data: pd.DataFrame | None = None  # 宏观数据
    timestamp: datetime | None = None  # 时间戳

    def __post_init__(self) -> None:
        """输入数据验证"""
        # 验证指数数据
        if self.index_data.empty:
            raise ValueError("指数数据不能为空")

        required_index_columns = ["trade_date", "close", "open", "high", "low", "volume"]
        missing_columns = [
            col for col in required_index_columns if col not in self.index_data.columns
        ]
        if missing_columns:
            raise ValueError(f"指数数据缺少必需列: {missing_columns}")

        # 验证板块数据（如果提供）
        if self.sector_daily_data is not None and not self.sector_daily_data.empty:
            required_sector_cols = ["ts_code", "trade_date", "close"]
            missing = [c for c in required_sector_cols if c not in self.sector_daily_data.columns]
            if missing:
                raise ValueError(f"板块日行情缺少必需列: {missing}")


@dataclass
class MarketEnvJudgeOutputContract:
    """MarketEnvJudge输出数据契约"""

    environment: MarketEnvironment  # 市场环境
    confidence: float  # 置信度 [0, 1]
    probability_distribution: dict[MarketEnvironment, float]  # 概率分布
    volatility_state: VolatilityState  # 波动性状态
    trend_direction: TrendDirection  # 趋势方向
    trend_strength: float  # 趋势强度 [-1, 1]
    timestamp: datetime  # 时间戳

    # 可选字段
    features: dict[str, float] | None = None  # 特征值
    model_version: str | None = None  # 模型版本
    processing_time_ms: float | None = None  # 处理时间（毫秒）

    def __post_init__(self) -> None:
        """输出数据验证"""
        if not (0 <= self.confidence <= 1):
            raise ValueError("置信度必须在[0, 1]范围内")

        if not (-1 <= self.trend_strength <= 1):
            raise ValueError("趋势强度必须在[-1, 1]范围内")

        # 验证概率分布
        if self.probability_distribution:
            total_prob = sum(self.probability_distribution.values())
            if not (0.99 <= total_prob <= 1.01):  # 允许小的浮点误差
                raise ValueError(f"概率分布总和必须为1，当前为{total_prob}")


@dataclass
class TraderAdaptationContract:
    """交易员适应性契约"""

    trader_type: MarketEnvTraderStyle  # 交易员类型（MarketEnv 风格画像）
    environment: MarketEnvironment  # 市场环境
    adaptation_score: float  # 适应性评分 [0, 1]
    performance_expectation: float  # 预期表现 [-1, 1]
    risk_level: str  # 风险等级
    recommended_position_size: float  # 建议仓位 [0, 1]
    timestamp: datetime  # 时间戳

    def __post_init__(self) -> None:
        """数据验证"""
        if not (0 <= self.adaptation_score <= 1):
            raise ValueError("适应性评分必须在[0, 1]范围内")

        if not (-1 <= self.performance_expectation <= 1):
            raise ValueError("预期表现必须在[-1, 1]范围内")

        if not (0 <= self.recommended_position_size <= 1):
            raise ValueError("建议仓位必须在[0, 1]范围内")

        if self.risk_level not in ["low", "medium", "high"]:
            raise ValueError("风险等级必须是low/medium/high之一")


@dataclass
class SectorHeatContract:
    """板块热度契约（SSOT：ths_daily）。"""

    ts_code: str  # 板块代码（ths_daily.ts_code）
    heat_score: float  # 热度得分
    heat_level: str  # 热度等级
    price_change_pct: float  # 涨跌幅
    volume_rank: float  # 成交量排名 [0, 1]
    trend_signal: str  # 趋势信号
    timestamp: datetime  # 时间戳

    # 可选字段
    macd_signal: float | None = None  # MACD信号
    ma_short: float | None = None  # 短期均线
    ma_long: float | None = None  # 长期均线
    name: str | None = None  # 板块名称（展示用）

    def __post_init__(self) -> None:
        """数据验证"""
        if not str(self.ts_code or "").strip():
            raise ValueError("ts_code 不能为空")

        if not (0 <= self.volume_rank <= 1):
            raise ValueError("成交量排名必须在[0, 1]范围内")

        if self.heat_level not in ["high", "medium", "low"]:
            raise ValueError("热度等级必须是high/medium/low之一")

        if self.trend_signal not in ["bullish", "bearish", "neutral"]:
            raise ValueError("趋势信号必须是bullish/bearish/neutral之一")


# I/O对齐矩阵定义
class IOAlignmentMatrix:
    """I/O对齐矩阵"""

    @staticmethod
    def get_input_schema() -> JsonDict:
        """获取输入数据Schema"""
        return {
            "index_data": {
                "type": "DataFrame",
                "required_columns": ["trade_date", "close", "open", "high", "low", "volume"],
                "optional_columns": ["pct_chg", "amount", "pre_close"],
                "data_types": {
                    "trade_date": "str",
                    "close": "float",
                    "open": "float",
                    "high": "float",
                    "low": "float",
                    "volume": "float",
                    "pct_chg": "float",
                    "amount": "float",
                    "pre_close": "float",
                },
            },
            "sector_daily_data": {
                "type": "DataFrame",
                "required": False,
                "required_columns": ["ts_code", "trade_date", "close"],
                "optional_columns": [
                    "open",
                    "high",
                    "low",
                    "pre_close",
                    "avg_price",
                    "change",
                    "pct_change",
                    "vol",
                    "turnover_rate",
                    "total_mv",
                    "float_mv",
                ],
            },
            "sector_index": {
                "type": "DataFrame",
                "required": False,
                "required_columns": ["ts_code", "name"],
                "optional_columns": ["count", "exchange", "list_date", "type"],
            },
            "sector_member": {
                "type": "DataFrame",
                "required": False,
                "required_columns": ["ts_code", "con_code"],
                "optional_columns": ["con_name", "is_new", "weight", "in_date", "out_date"],
            },
            "macro_data": {
                "type": "DataFrame",
                "required": False,
                "required_columns": ["trade_date", "indicator_name", "value"],
                "optional_columns": ["unit", "source", "frequency"],
            },
        }

    @staticmethod
    def get_output_schema() -> JsonDict:
        """获取输出数据Schema"""
        return {
            "environment": {
                "type": "MarketEnvironment",
                "enum_values": [e.value for e in MarketEnvironment],
            },
            "confidence": {
                "type": "float",
                "range": [0, 1],
            },
            "probability_distribution": {
                "type": "Dict[MarketEnvironment, float]",
                "constraint": "sum of values must equal 1.0",
            },
            "volatility_state": {
                "type": "VolatilityState",
                "enum_values": [e.value for e in VolatilityState],
            },
            "trend_direction": {
                "type": "TrendDirection",
                "enum_values": [e.value for e in TrendDirection],
            },
            "trend_strength": {
                "type": "float",
                "range": [-1, 1],
            },
            "timestamp": {
                "type": "datetime",
            },
        }
