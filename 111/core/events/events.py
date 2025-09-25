from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional

from .event_types import EventType


@dataclass
class Event:
    """
    事件基类
    所有事件的基础类，包含事件类型。
    """

    type: EventType = field(init=False)


@dataclass
class MarketEvent(Event):
    """
    市场数据事件
    包含新的市场数据（OHLCV），用于触发策略计算。
    基于 backtest_engine.py 中 MarketEvent(symbol, start_date) 的使用模式设计。
    """

    # 必须提供的字段（无默认值）
    symbol: str
    data_date: datetime
    # 可选字段（有默认值）
    data: Dict[str, Any] = field(default_factory=dict)
    # 初始化后生成的字段
    timestamp: datetime = field(init=False)

    def __post_init__(self):
        self.type = EventType.MARKET
        self.timestamp = self.data_date


@dataclass
class SignalEvent(Event):
    """
    策略信号事件
    包含策略生成的交易信号，用于触发订单生成。
    基于 backtest_engine.py 与测试中的使用模式设计。
    """

    # 必须提供的字段（无默认值）
    strategy_tag: str
    symbol: str
    signal_type: str
    # 可选字段（有默认值）
    strength: float = 1.0
    target_position: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.SIGNAL


@dataclass
class OrderEvent(Event):
    """
    订单事件
    包含订单信息，用于执行交易。
    基于 backtest_engine.py 与测试中的使用模式设计。
    """

    # 必须提供的字段（无默认值）
    strategy_tag: str
    symbol: str
    order_type: str
    quantity: int
    direction: str
    # 可选字段（有默认值）
    price: Optional[float] = None
    order_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.ORDER


@dataclass
class FillEvent(Event):
    """
    成交事件
    包含订单执行结果，用于更新投资组合状态。
    基于 backtest_engine.py 中的使用模式设计。
    """

    # 必须提供的字段（无默认值）
    strategy_tag: str
    symbol: str
    quantity: int
    direction: str
    fill_price: float
    # 可选字段（有默认值）
    commission: float = 0.0
    order_id: Optional[str] = None
    fill_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.FILL
