"""Business Types Module

业务相关的枚举类型定义，包括交易、策略、市场、算法等核心业务概念。

注意：
- 所有枚举必须在此文件中定义，禁止在其他文件中重复定义
- 新增枚举前必须检查是否已存在相似定义
- 枚举值必须具有明确的业务语义
"""

from enum import Enum

# 导出列表
__all__ = [
    # 策略相关
    "StrategyStatus",
    "StrategyType",
    # 交易相关
    "TraderType",
    "OrderType",
    "TimeInForce",
    "OrderStatus",
    # 市场相关
    "MarketEnvironment",
    "MarketPhase",
    # 专家系统相关
    "ExpertType",
    "ActionType",
    # 数据相关
    "DownloadMode",
    "DataTypeEnum",
    "NewsType",
    # 合约相关
    "ValidationLevel",
    "ContractStatus",
]


# ===== 策略相关枚举 =====
class StrategyStatus(Enum):
    """策略状态枚举 - 统一版本，合并所有状态"""

    PENDING = "pending"  # 待审核
    REGISTERED = "registered"  # 已注册
    READY = "ready"  # 准备就绪
    RUNNING = "running"  # 运行中
    ACTIVE = "active"  # 活跃中
    PAUSED = "paused"  # 暂停
    SUSPENDED = "suspended"  # 暂停使用
    RETIRED = "retired"  # 已退役
    FAILED = "failed"  # 错误失败
    UNKNOWN = "unknown"  # 未知状态


class StrategyType(Enum):
    """策略类型枚举 - 统一版本"""

    MANUAL = "manual"  # 人工策略
    GENERATED = "generated"  # 自动生成
    HYBRID = "hybrid"  # 混合策略
    EXPERIMENTAL = "experimental"  # 实验性策略


# ===== 交易相关枚举 =====
class TraderType(Enum):
    """交易员类型枚举"""

    STABLE = "stable"  # 稳健型交易员
    TREND = "trend"  # 趋势型交易员
    OPPORTUNISTIC = "opportunistic"  # 机会型交易员
    EXPLORER = "explorer"  # 探索型交易员
    RL = "rl"  # 强化学习型（性能/演示用）

    def __str__(self) -> str:
        return self.value

    @classmethod
    def from_string(cls, value: str) -> "TraderType":
        """从字符串创建TraderType实例"""
        for trader_type in cls:
            if trader_type.value == value.lower():
                return trader_type
        raise ValueError(f"Unknown trader type: {value}")


class OrderType(Enum):
    """订单类型枚举"""

    MARKET = "MARKET"
    LIMIT = "LIMIT"


class TimeInForce(Enum):
    """订单时效枚举"""

    GTC = "GTC"  # Good 'Til Canceled
    IOC = "IOC"  # Immediate or Cancel
    FOK = "FOK"  # Fill or Kill


class OrderStatus(Enum):
    """订单状态枚举"""

    PENDING = "PENDING"  # 订单已创建但尚未发送到交易系统
    OPEN = "OPEN"  # 订单已在交易系统激活等待成交
    PARTIALLY_FILLED = "PARTIALLY_FILLED"  # 订单部分成交
    FILLED = "FILLED"  # 订单完全成交
    CANCELED = "CANCELED"  # 订单已被系统取消
    REJECTED = "REJECTED"  # 订单被交易所拒绝


# ===== 市场相关枚举 =====
class MarketEnvironment(Enum):
    """市场环境类型"""

    BULL_MARKET = "bull_market"  # 牛市 - 持续上涨趋势
    BEAR_MARKET = "bear_market"  # 熊市 - 持续下跌趋势
    SIDEWAYS_MARKET = "sideways"  # 震荡市 - 横盘整理
    HIGH_VOLATILITY = "high_vol"  # 高波动 - 价格剧烈波动
    LOW_VOLATILITY = "low_vol"  # 低波动 - 价格相对稳定

    def __str__(self) -> str:
        return self.value

    @property
    def environment(self) -> str:
        """获取环境值，向后兼容属性"""
        return self.value

    @classmethod
    def from_string(cls, value: str) -> "MarketEnvironment":
        """从字符串创建MarketEnvironment实例"""
        for env_type in cls:
            if env_type.value == value.lower():
                return env_type
        raise ValueError(f"Unknown market environment: {value}")


class MarketPhase(Enum):
    """市场阶段枚举"""

    PRE_MARKET = "pre_market"
    MARKET_OPEN = "market_open"
    MARKET_CLOSE = "market_close"
    AFTER_HOURS = "after_hours"


# ===== 专家系统相关枚举 =====
class ExpertType(Enum):
    """专家类型枚举"""

    TREND_FOLLOWER = "trend_follower"
    MEAN_REVERTER = "mean_reverter"
    MOMENTUM = "momentum"
    VOLATILITY = "volatility"
    VOLUME = "volume"


class ActionType(Enum):
    """动作类型枚举"""

    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"


# ===== 数据相关枚举 =====
class DownloadMode(Enum):
    """下载模式枚举"""

    INCREMENTAL = "incremental"
    FULL = "full"
    DELTA = "delta"


class DataTypeEnum(Enum):
    """数据类型枚举"""

    KLINE = "kline"
    TICK = "tick"
    ORDER_BOOK = "order_book"
    TRADE = "trade"


class NewsType(Enum):
    """新闻类型枚举"""

    MARKET_NEWS = "market_news"
    COMPANY_NEWS = "company_news"
    ECONOMIC_DATA = "economic_data"
    ANALYST_REPORT = "analyst_report"


# ===== 合约相关枚举 =====
class ValidationLevel(Enum):
    """验证级别枚举"""

    STRICT = "strict"
    NORMAL = "normal"
    LOOSE = "loose"


class ContractStatus(Enum):
    """合约状态枚举"""

    DRAFT = "draft"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    EXPIRED = "expired"
