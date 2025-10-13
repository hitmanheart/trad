#!/usr/bin/env python3
"""市场环境数据契约定义 - Share层契约
定义市场环境相关的数据契约，确保数据结构一致性和类型安全
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd

from share.types.market_environment_types import (
    MarketEnvironment,
    TraderType,
    TrendDirection,
    VolatilityState,
)


@dataclass
class IndexDataContract:
    """指数数据契约"""

    # 必需字段
    trade_date: str                     # 交易日期 YYYYMMDD
    close: float                        # 收盘价
    open: float                         # 开盘价
    high: float                         # 最高价
    low: float                          # 最低价
    volume: float                       # 成交量

    # 可选字段
    pct_chg: float | None = None     # 涨跌幅
    amount: float | None = None      # 成交额
    pre_close: float | None = None   # 前收盘价

    def __post_init__(self):
        """数据验证"""
        if self.close <= 0:
            raise ValueError("收盘价必须大于0")
        if self.volume < 0:
            raise ValueError("成交量不能为负数")


@dataclass
class ConceptDataContract:
    """概念板块数据契约"""

    # 必需字段
    concept_name: str                   # 概念名称
    trade_date: str                     # 交易日期 YYYYMMDD
    close: float                        # 收盘价
    pct_chg: float                      # 涨跌幅
    volume: float                       # 成交量

    # 可选字段
    open: float | None = None        # 开盘价
    high: float | None = None        # 最高价
    low: float | None = None         # 最低价
    amount: float | None = None      # 成交额
    turnover_rate: float | None = None  # 换手率

    def __post_init__(self):
        """数据验证"""
        if not self.concept_name.strip():
            raise ValueError("概念名称不能为空")
        if self.close <= 0:
            raise ValueError("收盘价必须大于0")


@dataclass
class MacroDataContract:
    """宏观数据契约"""

    # 必需字段
    trade_date: str                     # 交易日期 YYYYMMDD
    indicator_name: str                 # 指标名称
    value: float                        # 指标值

    # 可选字段
    unit: str | None = None          # 单位
    source: str | None = None        # 数据源
    frequency: str | None = None     # 频率: daily/weekly/monthly

    def __post_init__(self):
        """数据验证"""
        if not self.indicator_name.strip():
            raise ValueError("指标名称不能为空")


@dataclass
class IndustryDataContract:
    """行业数据契约"""

    # 必需字段
    industry_name: str                  # 行业名称
    trade_date: str                     # 交易日期 YYYYMMDD
    close: float                        # 收盘价
    pct_chg: float                      # 涨跌幅
    volume: float                       # 成交量

    # 可选字段
    market_cap: float | None = None  # 市值
    pe_ratio: float | None = None    # 市盈率
    pb_ratio: float | None = None    # 市净率

    def __post_init__(self):
        """数据验证"""
        if not self.industry_name.strip():
            raise ValueError("行业名称不能为空")
        if self.close <= 0:
            raise ValueError("收盘价必须大于0")


@dataclass
class MarketEnvJudgeInputContract:
    """MarketEnvJudge输入数据契约"""

    index_data: pd.DataFrame            # 指数数据
    concept_data: pd.DataFrame | None = None  # 概念数据
    macro_data: pd.DataFrame | None = None    # 宏观数据
    industry_data: pd.DataFrame | None = None # 行业数据
    timestamp: datetime | None = None         # 时间戳

    def __post_init__(self):
        """输入数据验证"""
        # 验证指数数据
        if self.index_data.empty:
            raise ValueError("指数数据不能为空")

        required_index_columns = ["trade_date", "close", "open", "high", "low", "volume"]
        missing_columns = [
            col for col in required_index_columns
            if col not in self.index_data.columns
        ]
        if missing_columns:
            raise ValueError(f"指数数据缺少必需列: {missing_columns}")

        # 验证概念数据（如果提供）
        if self.concept_data is not None and not self.concept_data.empty:
            required_concept_columns = ["concept_name", "trade_date", "close", "pct_chg", "volume"]
            missing_columns = [
                col for col in required_concept_columns
                if col not in self.concept_data.columns
            ]
            if missing_columns:
                raise ValueError(f"概念数据缺少必需列: {missing_columns}")


@dataclass
class MarketEnvJudgeOutputContract:
    """MarketEnvJudge输出数据契约"""

    environment: MarketEnvironment      # 市场环境
    confidence: float                   # 置信度 [0, 1]
    probability_distribution: dict[MarketEnvironment, float]  # 概率分布
    volatility_state: VolatilityState   # 波动性状态
    trend_direction: TrendDirection     # 趋势方向
    trend_strength: float               # 趋势强度 [-1, 1]
    timestamp: datetime                 # 时间戳

    # 可选字段
    features: dict[str, float] | None = None  # 特征值
    model_version: str | None = None          # 模型版本
    processing_time_ms: float | None = None   # 处理时间（毫秒）

    def __post_init__(self):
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

    trader_type: TraderType             # 交易员类型
    environment: MarketEnvironment      # 市场环境
    adaptation_score: float             # 适应性评分 [0, 1]
    performance_expectation: float      # 预期表现 [-1, 1]
    risk_level: str                     # 风险等级
    recommended_position_size: float    # 建议仓位 [0, 1]
    timestamp: datetime                 # 时间戳

    def __post_init__(self):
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
class ConceptHeatContract:
    """概念热度契约"""

    concept_name: str                   # 概念名称
    heat_score: float                   # 热度得分
    heat_level: str                     # 热度等级
    price_change_pct: float             # 涨跌幅
    volume_rank: float                  # 成交量排名 [0, 1]
    trend_signal: str                   # 趋势信号
    timestamp: datetime                 # 时间戳

    # 可选字段
    macd_signal: float | None = None # MACD信号
    ma_short: float | None = None    # 短期均线
    ma_long: float | None = None     # 长期均线

    def __post_init__(self):
        """数据验证"""
        if not self.concept_name.strip():
            raise ValueError("概念名称不能为空")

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
    def get_input_schema() -> dict[str, Any]:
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
            "concept_data": {
                "type": "DataFrame",
                "required": False,
                "required_columns": ["concept_name", "trade_date", "close", "pct_chg", "volume"],
                "optional_columns": ["open", "high", "low", "amount", "turnover_rate"],
            },
            "macro_data": {
                "type": "DataFrame",
                "required": False,
                "required_columns": ["trade_date", "indicator_name", "value"],
                "optional_columns": ["unit", "source", "frequency"],
            },
            "industry_data": {
                "type": "DataFrame",
                "required": False,
                "required_columns": ["industry_name", "trade_date", "close", "pct_chg", "volume"],
                "optional_columns": ["market_cap", "pe_ratio", "pb_ratio"],
            },
        }

    @staticmethod
    def get_output_schema() -> dict[str, Any]:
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
