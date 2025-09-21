"""事件驱动回测框架的核心事件系统

该模块实现了事件驱动回测框架所需的所有事件类型和事件队列,
以及数据变更事件系统的核心组件,
基于 README.md 和 temp_refactor_all_sections.py 中的架构规划设计.
"""

from .event_queue import EventQueue
from .event_types import EventType
from .events import (
    BatchOperationEvent,
    DataSaveEvent,
    Event,
    FillEvent,
    MarketEvent,
    MetadataUpdateEvent,
    OrderEvent,
    SignalEvent,
)
from .fingerprint_manager import FingerprintManager
from .unified_queue_processor import UnifiedQueueProcessor

__all__ = [
    "EventQueue",
    "EventType",
    "Event",
    "FillEvent",
    "MarketEvent",
    "OrderEvent",
    "SignalEvent",
    "DataSaveEvent",
    "BatchOperationEvent",
    "MetadataUpdateEvent",
    "UnifiedQueueProcessor",
    "FingerprintManager",
]
