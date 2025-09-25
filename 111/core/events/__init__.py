"""事件驱动回测框架的核心事件系统

该模块实现了事件驱动回测框架所需的所有事件类型和事件队列，
基于 README.md 和 temp_refactor_all_sections.py 中的架构规划设计。
"""

from .event_queue import EventQueue
from .event_types import EventType
from .events import Event, FillEvent, MarketEvent, OrderEvent, SignalEvent

__all__ = [
    "EventQueue",
    "EventType",
    "Event",
    "FillEvent",
    "MarketEvent",
    "OrderEvent",
    "SignalEvent",
]
