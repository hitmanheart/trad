"""
事件类型枚举定义

定义事件驱动回测框架中使用的所有事件类型。
基于 backtest_engine.py 中的实际使用创建。
"""

from enum import Enum


class EventType(Enum):
    """
    事件类型枚举

    定义了事件驱动回测系统中的所有事件类型：
    - MARKET: 市场数据事件，包含新的OHLCV数据
    - SIGNAL: 策略信号事件，包含买卖信号
    - ORDER: 订单事件，包含订单信息
    - FILL: 成交事件，包含订单执行结果
    """

    MARKET = "MARKET"
    SIGNAL = "SIGNAL"
    ORDER = "ORDER"
    FILL = "FILL"
