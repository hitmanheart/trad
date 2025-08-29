"""
具体事件类实现

定义事件驱动回测框架中使用的所有具体事件类。
基于 backtest_engine.py 中的实际使用和 README.md 中的架构规划设计。
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional

from .event_types import EventType


@dataclass
class Event:
    """
    事件基类

    所有事件的基础类，包含事件类型和时间戳。
    """

    type: EventType
    timestamp: datetime

    def __post_init__(self):
        """初始化后处理，确保timestamp是datetime对象"""
        if self.timestamp is None:
            self.timestamp = datetime.now()


@dataclass
class MarketEvent(Event):
    """
    市场数据事件

    包含新的市场数据（OHLCV），用于触发策略计算。
    基于 backtest_engine.py 中 MarketEvent(symbol, start_date) 的使用模式设计。
    """

    symbol: str
    data_date: datetime
    data: Optional[Dict[str, Any]] = None

    def __init__(self, symbol: str, data_date: datetime, data: Optional[Dict[str, Any]] = None):
        """
        初始化市场事件

        Args:
            symbol: 交易标的代码
            data_date: 数据日期
            data: 市场数据字典，包含OHLCV等信息
        """
        super().__init__(type=EventType.MARKET, timestamp=data_date)
        self.symbol = symbol
        self.data_date = data_date
        self.data = data or {}


@dataclass
class SignalEvent(Event):
    """
    策略信号事件

    包含策略生成的交易信号，用于触发订单生成。
    基于 backtest_engine.py 中的使用模式设计。
    """

    strategy_tag: str
    symbol: str
    signal_type: str  # 'BUY', 'SELL', 'HOLD'
    strength: float = 1.0
    target_position: Optional[float] = None
    metadata: Optional[Dict[str, Any]] = None

    def __init__(
        self,
        strategy_tag: str,
        symbol: str,
        signal_type: str,
        strength: float = 1.0,
        target_position: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
    ):
        """
        初始化信号事件

        Args:
            strategy_tag: 策略标签
            symbol: 交易标的代码
            signal_type: 信号类型 ('BUY', 'SELL', 'HOLD')
            strength: 信号强度 (0.0-1.0)
            target_position: 目标仓位比例
            metadata: 额外的元数据
            timestamp: 信号时间戳
        """
        super().__init__(type=EventType.SIGNAL, timestamp=timestamp or datetime.now())
        self.strategy_tag = strategy_tag
        self.symbol = symbol
        self.signal_type = signal_type
        self.strength = strength
        self.target_position = target_position
        self.metadata = metadata or {}


@dataclass
class OrderEvent(Event):
    """
    订单事件

    包含订单信息，用于执行交易。
    基于 backtest_engine.py 中的使用模式设计。
    """

    strategy_tag: str
    symbol: str
    order_type: str  # 'MARKET', 'LIMIT'
    quantity: int
    direction: str  # 'BUY', 'SELL'
    price: Optional[float] = None
    order_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

    def __init__(
        self,
        strategy_tag: str,
        symbol: str,
        order_type: str,
        quantity: int,
        direction: str,
        price: Optional[float] = None,
        order_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
    ):
        """
        初始化订单事件

        Args:
            strategy_tag: 策略标签
            symbol: 交易标的代码
            order_type: 订单类型 ('MARKET', 'LIMIT')
            quantity: 订单数量
            direction: 交易方向 ('BUY', 'SELL')
            price: 订单价格（限价单必须）
            order_id: 订单ID
            metadata: 额外的元数据
            timestamp: 订单时间戳
        """
        super().__init__(type=EventType.ORDER, timestamp=timestamp or datetime.now())
        self.strategy_tag = strategy_tag
        self.symbol = symbol
        self.order_type = order_type
        self.quantity = quantity
        self.direction = direction
        self.price = price
        self.order_id = order_id
        self.metadata = metadata or {}


@dataclass
class FillEvent(Event):
    """
    成交事件

    包含订单执行结果，用于更新投资组合状态。
    基于 backtest_engine.py 中的使用模式设计。
    """

    strategy_tag: str
    symbol: str
    quantity: int
    direction: str  # 'BUY', 'SELL'
    fill_price: float
    commission: float = 0.0
    order_id: Optional[str] = None
    fill_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

    def __init__(
        self,
        strategy_tag: str,
        symbol: str,
        quantity: int,
        direction: str,
        fill_price: float,
        commission: float = 0.0,
        order_id: Optional[str] = None,
        fill_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
    ):
        """
        初始化成交事件

        Args:
            strategy_tag: 策略标签
            symbol: 交易标的代码
            quantity: 成交数量
            direction: 交易方向 ('BUY', 'SELL')
            fill_price: 成交价格
            commission: 佣金
            order_id: 关联的订单ID
            fill_id: 成交ID
            metadata: 额外的元数据
            timestamp: 成交时间戳
        """
        super().__init__(type=EventType.FILL, timestamp=timestamp or datetime.now())
        self.strategy_tag = strategy_tag
        self.symbol = symbol
        self.quantity = quantity
        self.direction = direction
        self.fill_price = fill_price
        self.commission = commission
        self.order_id = order_id
        self.fill_id = fill_id
        self.metadata = metadata or {}
