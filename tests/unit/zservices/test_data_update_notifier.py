"""
文件路径：tests/unit/zservices/test_data_update_notifier.py
文件名：test_data_update_notifier.py
文件职责：验证 DataUpdateNotifier 使用正式日志并把更新事件发布给 publisher。
"""

from __future__ import annotations

import logging

import pytest

from zservices.events import EventPublisher as ExportedEventPublisher
from zservices.events.data_update_notifier import DataUpdateNotifier
from zservices.events.event_publisher import EventPublisher
from zservices.events.event_types import EventType


def test_notify_data_updated_logs_and_publishes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    publisher = EventPublisher()
    notifier = DataUpdateNotifier(source="unit-test", publisher=publisher)

    caplog.set_level(logging.INFO)

    notifier.notify_data_updated(
        data_type="stock",
        symbols=["000001.SZ", "000002.SZ"],
        trace_id="trace-1",
        metadata={"batch": "A"},
    )

    assert "发布数据更新事件: data_type=stock, symbols_count=2, trace_id=trace-1" in caplog.text
    assert publisher.published_events[0].event_type == EventType.DATA_UPDATED
    assert publisher.published_events[0].data == {
        "data_type": "stock",
        "symbols": ["000001.SZ", "000002.SZ"],
        "symbol_count": 2,
        "source": "unit-test",
        "metadata": {"batch": "A"},
    }
    assert publisher.published_events[0].trace_id == "trace-1"


def test_event_publisher_records_events() -> None:
    publisher = EventPublisher()

    event = publisher.publish_event(
        event_type=EventType.DATA_UPDATED,
        data={"data_type": "stock"},
        trace_id="trace-2",
    )

    assert event.event_type == EventType.DATA_UPDATED
    assert event.data == {"data_type": "stock"}
    assert event.trace_id == "trace-2"
    assert publisher.published_events == (event,)


def test_event_publisher_is_exported_from_events_package() -> None:
    assert ExportedEventPublisher is EventPublisher
