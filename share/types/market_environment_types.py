#!/usr/bin/env python3
"""市场环境类型定义 - Share层基础类型
提供系统级的市场环境枚举、数据类型和常量定义
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class MarketEnvironment(Enum):
    """市场环境类型枚举"""

    # 趋势环境
    BULL_MARKET = "bull_market"  # 牛市
    BEAR_MARKET = "bear_market"  # 熊市
    TREND_UP = "trend_up"  # 上升趋势
    TREND_DOWN = "trend_down"  # 下降趋势

    # 震荡环境
    VOLATILE_SIDEWAYS = "volatile_sideways"  # 高波动震荡
    CALM_SIDEWAYS = "calm_sideways"  # 低波动震荡
    RANGE_BOUND = "range_bound"  # 区间震荡

    # 特殊环境
    HIGH_VOLATILITY = "high_volatility"  # 高波动
    LOW_VOLATILITY = "low_volatility"  # 低波动
    NEUTRAL = "neutral"  # 中性
    UNKNOWN = "unknown"  # 未知


class VolatilityState(Enum):
    """波动性状态枚举"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EXTREME = "extreme"


class TrendDirection(Enum):
    """趋势方向枚举"""

    UPWARD = "upward"
    DOWNWARD = "downward"
    SIDEWAYS = "sideways"


class MarketEnvTraderStyle(Enum):
    """MarketEnv 内部的交易风格画像（与系统 trader 角色不同维度）。"""

    TREND_FOLLOWER = "trend_follower"  # 趋势跟随者
    MEAN_REVERTER = "mean_reverter"  # 均值回归者
    MOMENTUM = "momentum"  # 动量交易者
    CONTRARIAN = "contrarian"  # 逆向交易者
    SWING = "swing"  # 摆动交易者
    SCALPER = "scalper"  # 剥头皮交易者


@dataclass
class MarketEnvironmentScore:
    """市场环境评分"""

    environment: MarketEnvironment
    confidence: float  # 置信度 [0, 1]
    probability_distribution: dict[MarketEnvironment, float]  # 概率分布
    volatility_state: VolatilityState
    trend_direction: TrendDirection
    trend_strength: float  # 趋势强度 [-1, 1]
    timestamp: datetime


@dataclass
class SectorHeatInfo:
    """板块热度信息（同花顺板块口径，SSOT：ths_daily）。"""

    ts_code: str  # 板块代码（如 885760.TI）
    heat_score: float  # 热度得分
    heat_level: str  # 热度等级: high/medium/low
    price_change_pct: float  # 涨跌幅
    volume_rank: float  # 成交量排名 [0, 1]
    trend_signal: str  # 趋势信号: bullish/bearish/neutral
    macd_signal: float | None = None  # MACD信号
    name: str | None = None  # 板块名称（来自 ths_index.name，展示用）


@dataclass
class MarketStateFeatures:
    """市场状态特征"""

    # 技术指标特征
    rsi: float | None = None
    macd: float | None = None
    bollinger_position: float | None = None
    ma20_ma60_cross: float | None = None
    ma60_slope_20d: float | None = None
    drawdown_from_60d_high: float | None = None
    rally_from_60d_low: float | None = None
    rsi_5d_change: float | None = None
    ma20_ma60_persistence_days: float | None = None
    ma20_ma60_cross_recency: float | None = None

    # 市场广度特征
    advance_decline_ratio: float | None = None
    new_high_low_ratio: float | None = None

    # 波动性特征
    historical_volatility: float | None = None
    parkinson_volatility: float | None = None
    realized_volatility: float | None = None
    volatility_ratio: float | None = None
    volatility_trend: float | None = None
    volatility_percentile: float | None = None

    # 成交量特征
    volume_ratio: float | None = None
    volume_trend: float | None = None
    volume_surge: float | None = None
    price_volume_correlation: float | None = None

    # 概念板块特征
    concept_heat_avg: float | None = None
    hot_concept_count: int | None = None
    concept_up_ratio: float | None = None
    concept_down_ratio: float | None = None
    concept_avg_change: float | None = None
    concept_change_std: float | None = None
    concept_rotation_strength: float | None = None
    concept_concentration: float | None = None
    # v2 alias（板块=概念/行业的统一口径），避免旧代码立刻改名导致大范围联动
    sector_heat_avg: float | None = None
    hot_sector_count: int | None = None


@dataclass
class UnifiedMarketFeatures:
    """统一市场特征仓库 - 标准化所有市场环境特征"""

    # 基础行情特征（必需字段）
    technical_indicators: dict[str, float]
    volatility_metrics: dict[str, float]
    volume_metrics: dict[str, float]
    concept_heat_metrics: dict[str, float]

    # 元数据（必需字段）
    timestamp: datetime
    data_completeness: dict[str, bool]  # 标记各数据源可用性

    # 可选特征（有默认值的字段）
    concept_rotation_strength: float | None = None
    concept_concentration: float | None = None
    fund_flow_metrics: dict[str, float] | None = None
    news_sentiment_score: float | None = None
    policy_impact_score: float | None = None
    macro_indicators: dict[str, float] | None = None
    industry_metrics: dict[str, float] | None = None
    feature_version: str = "1.0"  # 特征版本号

    def get_completeness_score(self) -> float:
        """获取数据完整性评分"""
        if not self.data_completeness:
            return 0.0
        return sum(self.data_completeness.values()) / len(self.data_completeness)

    def is_news_available(self) -> bool:
        """检查新闻数据是否可用"""
        return self.data_completeness.get("news", False)

    def is_concept_available(self) -> bool:
        """检查概念数据是否可用"""
        return self.data_completeness.get("concept", False)


@dataclass
class FeatureCacheConfig:
    """特征缓存配置"""

    enable_cache: bool = True
    cache_ttl_minutes: int = 30  # 缓存生存时间（分钟）
    max_cache_size: int = 1000  # 最大缓存条目数
    news_optional: bool = True  # 新闻数据是否可选
    concept_optional: bool = True  # 概念数据是否可选
    macro_optional: bool = True  # 宏观数据是否可选
    industry_optional: bool = True  # 行业数据是否可选


@dataclass
class TraderEnvironmentAdaptation:
    """交易员环境适应性"""

    trader_type: MarketEnvTraderStyle
    environment: MarketEnvironment
    adaptation_score: float  # 适应性评分 [0, 1]
    performance_expectation: float  # 预期表现 [-1, 1]
    risk_level: str  # 风险等级: low/medium/high
    recommended_position_size: float  # 建议仓位 [0, 1]


# 常量定义
DEFAULT_MARKET_ENVIRONMENT = MarketEnvironment.NEUTRAL
DEFAULT_VOLATILITY_STATE = VolatilityState.MEDIUM
DEFAULT_TREND_DIRECTION = TrendDirection.SIDEWAYS

# 环境适应性映射表
TRADER_ENVIRONMENT_ADAPTATION_MAP = {
    MarketEnvTraderStyle.TREND_FOLLOWER: {
        MarketEnvironment.BULL_MARKET: 0.9,
        MarketEnvironment.BEAR_MARKET: 0.9,
        MarketEnvironment.TREND_UP: 0.8,
        MarketEnvironment.TREND_DOWN: 0.8,
        MarketEnvironment.VOLATILE_SIDEWAYS: 0.3,
        MarketEnvironment.CALM_SIDEWAYS: 0.2,
        MarketEnvironment.RANGE_BOUND: 0.2,
        MarketEnvironment.HIGH_VOLATILITY: 0.4,
        MarketEnvironment.LOW_VOLATILITY: 0.6,
        MarketEnvironment.NEUTRAL: 0.5,
        MarketEnvironment.UNKNOWN: 0.5,
    },
    MarketEnvTraderStyle.MEAN_REVERTER: {
        MarketEnvironment.BULL_MARKET: 0.3,
        MarketEnvironment.BEAR_MARKET: 0.3,
        MarketEnvironment.TREND_UP: 0.2,
        MarketEnvironment.TREND_DOWN: 0.2,
        MarketEnvironment.VOLATILE_SIDEWAYS: 0.8,
        MarketEnvironment.CALM_SIDEWAYS: 0.9,
        MarketEnvironment.RANGE_BOUND: 0.9,
        MarketEnvironment.HIGH_VOLATILITY: 0.7,
        MarketEnvironment.LOW_VOLATILITY: 0.8,
        MarketEnvironment.NEUTRAL: 0.7,
        MarketEnvironment.UNKNOWN: 0.5,
    },
    # 其他交易员类型的适应性映射...
}

# 时间窗口常量
TIME_WINDOWS = {
    "1min": 1,
    "5min": 5,
    "15min": 15,
    "30min": 30,
    "1hour": 60,
    "1day": 1440,
}

# 默认配置
DEFAULT_CONFIG = {
    "lookback_period": 20,
    "volatility_window": 10,
    "confidence_threshold": 0.6,
    "kmeans_clusters": 5,
    "feature_importance_threshold": 0.1,
}
