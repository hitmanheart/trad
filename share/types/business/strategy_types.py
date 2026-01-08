"""策略相关类型定义

统一管理策略、交易、回测等业务相关的字段和枚举。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from ..core.base_enums import TaskStatus
from ..core.base_fields import BaseEntity, MetricsFields


class StrategyStatus(Enum):
    """策略状态枚举"""

    ACTIVE = "active"
    INACTIVE = "inactive"
    TESTING = "testing"
    DEPRECATED = "deprecated"


class StrategyType(Enum):
    """策略类型枚举"""

    MOMENTUM = "momentum"
    MEAN_REVERSION = "mean_reversion"
    ARBITRAGE = "arbitrage"
    ML_BASED = "ml_based"
    HYBRID = "hybrid"


class StrategyRiskProfile(Enum):
    """策略/交易的风险画像（与系统 TraderType=团队角色不同维度）。"""

    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"
    ADAPTIVE = "adaptive"


@dataclass
class StrategyFields(BaseEntity):
    """策略字段"""

    name: str = field(default="")
    strategy_type: StrategyType | None = field(default=None)
    status: StrategyStatus = StrategyStatus.INACTIVE
    parameters: dict[str, Any] = field(default_factory=dict)
    performance_metrics: MetricsFields = field(default_factory=MetricsFields)


@dataclass
class TradingFields:
    """交易字段"""

    trader_type: StrategyRiskProfile
    position_size: float = 0.0
    risk_level: float = 0.5
    trading_status: TaskStatus = TaskStatus.PENDING
    last_trade_time: datetime | None = None
