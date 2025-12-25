"""市场相关类型定义

统一管理市场环境、行情数据等相关的字段和枚举。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from ..core.base_fields import MetricsFields


class MarketStatus(Enum):
    """市场状态枚举"""

    OPEN = "open"
    CLOSED = "closed"
    PRE_MARKET = "pre_market"
    AFTER_HOURS = "after_hours"
    HOLIDAY = "holiday"


class MarketTrend(Enum):
    """市场趋势枚举"""

    BULLISH = "bullish"
    BEARISH = "bearish"
    SIDEWAYS = "sideways"
    VOLATILE = "volatile"


@dataclass
class MarketEnvironmentFields:
    """市场环境字段"""

    market_status: MarketStatus
    trend: MarketTrend
    volatility: float = 0.0
    volume: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    indicators: dict[str, float] = field(default_factory=dict)
    metrics: MetricsFields = field(default_factory=MetricsFields)
