"""文件路径：tests/unit/test_news_audit_trail.py
文件名：test_news_audit_trail.py
文件职责：验证 NewsAuditTrail 的日志记录、数据库写入与文件落盘主路径。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from news.news_audit_trail import AuditEvent, NewsAuditTrail


class _Collection:
    def __init__(self) -> None:
        self.events: list[Mapping[str, object]] = []

    def insert_one(self, event: Mapping[str, object]) -> None:
        self.events.append(event)


class _Connection:
    def __init__(self, collection: _Collection) -> None:
        self._collection = collection

    def get_collection(self, name: str) -> _Collection:
        assert name == "audit_trails"
        return self._collection


def test_news_audit_trail_logs_event_and_persists_to_collection() -> None:
    collection = _Collection()
    trail = NewsAuditTrail("trace-1", db_connection=_Connection(collection))

    trail.log_event(
        stage="fetch",
        status="SUCCESS",
        details={"count": 3},
        event_time=datetime(2026, 1, 2, 3, 4, 5),
    )

    logs = trail.get_logs()
    assert len(logs) == 1
    assert logs[0]["trace_id"] == "trace-1"
    assert logs[0]["timestamp"] == "2026-01-02T03:04:05"
    assert len(collection.events) == 1
    assert collection.events[0]["stage"] == "fetch"


def test_news_audit_trail_accepts_collection_like_connection() -> None:
    collection = _Collection()
    trail = NewsAuditTrail("trace-2", db_connection=collection)

    trail.log_event(stage="analyze", status="INFO", details={"ok": True})

    assert len(collection.events) == 1
    assert collection.events[0]["trace_id"] == "trace-2"


def test_news_audit_trail_save_to_file_writes_json(tmp_path: Path) -> None:
    trail = NewsAuditTrail("trace-3")
    trail.log_event(stage="decision", status="INFO", details={"signal": "HOLD"})
    output = tmp_path / "audit.json"

    trail.save_to_file(str(output))

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert len(payload) == 1
    assert payload[0]["details"]["signal"] == "HOLD"


def test_news_audit_trail_annotations_are_not_any() -> None:
    assert NewsAuditTrail.log_event.__annotations__["details"] == dict[str, object]
    assert NewsAuditTrail.get_logs.__annotations__["return"] == list[AuditEvent]
