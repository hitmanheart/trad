"""
事件类型枚举定义

定义事件驱动回测框架中使用的所有事件类型。
基于 backtest_engine.py 与各测试文件的使用创建。
"""

from enum import Enum


class EventType(Enum):
    """事件类型枚举

    定义了事件驱动回测系统中的所有事件类型。
    """

    MARKET = "MARKET"  # 市场数据事件
    SIGNAL = "SIGNAL"  # 策略信号事件
    ORDER = "ORDER"  # 订单事件
    FILL = "FILL"  # 成交事件

    # 数据变更事件类型
    DATA_SAVE = "DATA_SAVE"  # 数据保存事件
    BATCH_OPERATION = "BATCH_OPERATION"  # 批量操作事件
    METADATA_UPDATE = "METADATA_UPDATE"  # 元数据更新事件

    # 缓存事件类型
    CACHE_INVALIDATE = "CACHE_INVALIDATE"  # 缓存失效事件
    CACHE_UPDATE = "CACHE_UPDATE"  # 缓存更新事件
    CACHE_CLEAR = "CACHE_CLEAR"  # 缓存清理事件
