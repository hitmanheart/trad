from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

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
    data: dict[str, Any] = field(default_factory=dict)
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
    target_position: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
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
    price: float | None = None
    order_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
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
    order_id: str | None = None
    fill_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.FILL


@dataclass
class DataSaveEvent(Event):
    """
    数据保存事件
    当数据文件被保存时触发，用于通知元数据更新系统。
    """

    # 必须提供的字段
    file_path: str  # 保存的文件路径
    data_type: str  # 数据类型：stock_data, news_data等
    symbol: str | None = None  # 股票代码（如果适用）
    # 可选字段
    file_size: int | None = None  # 文件大小
    record_count: int | None = None  # 记录数量
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.DATA_SAVE


@dataclass
class BatchOperationEvent(Event):
    """
    批量操作事件
    当开始或结束批量数据操作时触发，用于优化元数据更新策略。
    """

    # 必须提供的字段
    operation_id: str  # 批量操作唯一标识
    operation_type: str  # 操作类型：batch_start, batch_end
    # 可选字段
    expected_file_count: int | None = None  # 预期文件数量
    actual_file_count: int | None = None  # 实际处理文件数量
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.BATCH_OPERATION


@dataclass
class MetadataUpdateEvent(Event):
    """
    元数据更新事件
    当元数据索引需要更新时触发。
    """

    # 必须提供的字段
    update_type: str  # 更新类型：incremental, full_rebuild
    target_paths: list[str]  # 需要更新的路径列表
    # 可选字段
    batch_id: str | None = None  # 批次标识
    priority: str = "normal"  # 优先级：high, normal, low
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.METADATA_UPDATE


@dataclass
class CacheInvalidateEvent(Event):
    """
    缓存失效事件
    当数据更新需要使相关缓存失效时触发。
    """

    # 必须提供的字段
    cache_key: str  # 缓存键
    cache_type: str  # 缓存类型：data_type, symbol, query等
    # 可选字段
    affected_keys: list[str] = field(default_factory=list)  # 受影响的相关缓存键
    invalidation_reason: str = "data_update"  # 失效原因
    cascade: bool = True  # 是否级联失效
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.CACHE_INVALIDATE


@dataclass
class CacheUpdateEvent(Event):
    """
    缓存更新事件
    当缓存内容需要主动更新时触发。
    """

    # 必须提供的字段
    cache_key: str  # 缓存键
    cache_type: str  # 缓存类型
    # 可选字段
    new_value: Any = None  # 新的缓存值
    ttl: int | None = None  # 生存时间（秒）
    priority: str = "normal"  # 更新优先级：high, normal, low
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.CACHE_UPDATE


@dataclass
class CacheClearEvent(Event):
    """
    缓存清理事件
    当需要清理特定范围的缓存时触发。
    """

    # 必须提供的字段
    clear_scope: str  # 清理范围：all, pattern, type等
    # 可选字段
    pattern: str | None = None  # 清理模式（如果scope为pattern）
    cache_type: str | None = None  # 缓存类型（如果scope为type）
    force: bool = False  # 是否强制清理
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        self.type = EventType.CACHE_CLEAR
