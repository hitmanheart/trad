"""
文件路径：tests/unit/zservices/test_data_update_notifier.py
文件名：test_data_update_notifier.py
文件职责：验证 DataUpdateNotifier 使用正式日志并把更新事件发布给 publisher。
"""

from __future__ import annotations

import importlib.util
import logging
import sys
import types
from pathlib import Path
from typing import Protocol, cast

import pytest

from zservices.events.event_types import EventType


class _DataUpdateNotifierModule(Protocol):
    class DataUpdateNotifier:
        def __init__(self, *, source: str) -> None: ...

        def notify_data_updated(
            self,
            *,
            data_type: str,
            symbols: list[str],
            trace_id: str,
            metadata: dict[str, object],
        ) -> None: ...


class _EventPublisherModule(Protocol):
    EventPublisher: type[object]


def _load_data_update_notifier_module():
    module_name = "trad_data_update_notifier_test_module"
    module_path = Path(__file__).resolve().parents[3] / "zservices" / "events" / "data_update_notifier.py"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load data_update_notifier from {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_notify_data_updated_logs_and_publishes(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    published: list[dict[str, object]] = []

    class _FakeEventPublisher:
        def publish_event(self, *, event_type, data, trace_id) -> None:  # noqa: ANN001
            published.append(
                {
                    "event_type": event_type,
                    "data": data,
                    "trace_id": trace_id,
                }
            )

    fake_module = types.ModuleType("zservices.events.event_publisher")
    cast(_EventPublisherModule, fake_module).EventPublisher = _FakeEventPublisher
    monkeypatch.setitem(sys.modules, "zservices.events.event_publisher", fake_module)

    notifier_mod = cast(_DataUpdateNotifierModule, _load_data_update_notifier_module())
    notifier = notifier_mod.DataUpdateNotifier(source="unit-test")

    caplog.set_level(logging.INFO)

    notifier.notify_data_updated(
        data_type="stock",
        symbols=["000001.SZ", "000002.SZ"],
        trace_id="trace-1",
        metadata={"batch": "A"},
    )

    assert "发布数据更新事件: data_type=stock, symbols_count=2, trace_id=trace-1" in caplog.text
    assert published == [
        {
            "event_type": EventType.DATA_UPDATED,
            "data": {
                "data_type": "stock",
                "symbols": ["000001.SZ", "000002.SZ"],
                "symbol_count": 2,
                "source": "unit-test",
                "metadata": {"batch": "A"},
            },
            "trace_id": "trace-1",
        }
    ]
