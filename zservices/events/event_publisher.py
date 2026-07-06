"""
文件路径：zservices/events/event_publisher.py
文件名：event_publisher.py
文件职责：提供事件发布器的最小本地实现，补齐 DataUpdateNotifier 的真实发布入口。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from zservices.events.event_types import EventType


@dataclass(frozen=True)
class PublishedEvent:
    """In-process record for a published event."""

    event_type: EventType
    data: dict[str, object]
    trace_id: str | None = None
    published_at: datetime = field(default_factory=datetime.now)


class EventPublisher:
    """Minimal in-process event publisher.

    The current notifier only needs a stable publish_event surface. This class
    records events locally so tests and lightweight callers can inspect what was
    published without introducing a second event queue or external dependency.
    """

    def __init__(self) -> None:
        self._published_events: list[PublishedEvent] = []

    @property
    def published_events(self) -> tuple[PublishedEvent, ...]:
        return tuple(self._published_events)

    def publish_event(
        self,
        *,
        event_type: EventType,
        data: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> PublishedEvent:
        event = PublishedEvent(
            event_type=event_type,
            data=dict(data or {}),
            trace_id=trace_id,
        )
        self._published_events.append(event)
        return event
