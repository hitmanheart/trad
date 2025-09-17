"""事件驱动架构模块

提供事件发布、订阅和处理的基础设施。
"""

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class EventType(Enum):
    """事件类型枚举"""

    DATA_UPDATED = "data_updated"
    DOWNLOAD_COMPLETED = "download_completed"
    ERROR_OCCURRED = "error_occurred"
    SYSTEM_STARTED = "system_started"
    SYSTEM_STOPPED = "system_stopped"


@dataclass
class Event:
    """事件基类"""

    event_id: str
    event_type: EventType
    timestamp: datetime
    source: str
    data: dict[str, Any]
    trace_id: str | None = None

    @classmethod
    def create(
        cls,
        event_type: EventType,
        source: str,
        data: dict[str, Any],
        trace_id: str | None = None,
    ) -> "Event":
        """创建事件实例"""
        return cls(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            timestamp=datetime.now(),
            source=source,
            data=data,
            trace_id=trace_id,
        )


class EventHandler(ABC):
    """事件处理器抽象基类"""

    @abstractmethod
    def handle(self, event: Event) -> None:
        """处理事件"""
        pass

    @abstractmethod
    def can_handle(self, event_type: EventType) -> bool:
        """检查是否能处理指定类型的事件"""
        pass


class EventBus:
    """事件总线"""

    def __init__(self):
        self._handlers: dict[EventType, list[EventHandler]] = {}
        self._event_history: list[Event] = []

    def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """订阅事件"""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """取消订阅"""
        if event_type in self._handlers:
            self._handlers[event_type].remove(handler)

    def publish(self, event: Event) -> None:
        """发布事件"""
        self._event_history.append(event)

        if event.event_type in self._handlers:
            for handler in self._handlers[event.event_type]:
                try:
                    handler.handle(event)
                except Exception as e:
                    # 记录处理错误但不中断其他处理器
                    print(f"Error handling event {event.event_id}: {e}")

    def get_event_history(self, event_type: EventType | None = None) -> list[Event]:
        """获取事件历史"""
        if event_type is None:
            return self._event_history.copy()
        return [e for e in self._event_history if e.event_type == event_type]


class EventPublisher:
    """事件发布器"""

    def __init__(self, event_bus: EventBus, source: str):
        self._event_bus = event_bus
        self._source = source

    def publish_event(
        self, event_type: EventType, data: dict[str, Any], trace_id: str | None = None
    ) -> None:
        """发布事件"""
        event = Event.create(event_type, self._source, data, trace_id)
        self._event_bus.publish(event)


class EventAggregator:
    """事件聚合器"""

    def __init__(self, event_bus: EventBus):
        self._event_bus = event_bus
        self._aggregated_events: dict[str, list[Event]] = {}

    def aggregate_events(self, correlation_key: str, events: list[Event]) -> None:
        """聚合事件"""
        if correlation_key not in self._aggregated_events:
            self._aggregated_events[correlation_key] = []
        self._aggregated_events[correlation_key].extend(events)

    def get_aggregated_events(self, correlation_key: str) -> list[Event]:
        """获取聚合的事件"""
        return self._aggregated_events.get(correlation_key, [])

    def clear_aggregated_events(self, correlation_key: str) -> None:
        """清除聚合的事件"""
        if correlation_key in self._aggregated_events:
            del self._aggregated_events[correlation_key]


# 全局事件总线实例
event_bus = EventBus()
event_aggregator = EventAggregator(event_bus)
