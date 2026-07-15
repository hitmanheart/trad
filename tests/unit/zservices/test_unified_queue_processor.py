"""
文件路径：tests/unit/zservices/test_unified_queue_processor.py
文件名：test_unified_queue_processor.py
文件职责：验证 UnifiedQueueProcessor 将生产路径中的异常/WAL 恢复输出收口到正式日志体系，而不是 print。
"""

from __future__ import annotations

import inspect
import json
import logging
from pathlib import Path

import pytest

from zinfra.di.bootstrap import reset_container
from zservices.events.event_queue import EventQueue
from zservices.events.event_types import EventType
from zservices.events.events import Event
from zservices.events.unified_queue_processor import (
    UnifiedQueueProcessor,
    get_unified_queue_processor,
    resolve_unified_queue_processor,
    set_unified_queue_processor,
)


def test_write_wal_entry_logs_error_when_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    processor = UnifiedQueueProcessor(
        event_queue=EventQueue(),
        wal_file_path=(tmp_path / "metadata_update.wal").as_posix(),
    )

    def _raise_makedirs(*_args, **_kwargs) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("zservices.events.unified_queue_processor.os.makedirs", _raise_makedirs)

    caplog.set_level(logging.ERROR)

    processor._write_wal_entry(  # noqa: SLF001
        {
            "timestamp": "2026-07-06T14:34:00",
            "batch_id": "batch_1",
            "tasks": [],
        }
    )

    assert "WAL write failed: disk full" in caplog.text


def test_write_wal_entry_persists_typed_json_line(tmp_path: Path) -> None:
    wal_path = tmp_path / "metadata_update.wal"
    processor = UnifiedQueueProcessor(
        event_queue=EventQueue(),
        wal_file_path=wal_path.as_posix(),
    )

    processor._write_wal_entry(  # noqa: SLF001
        {
            "timestamp": "2026-07-06T14:35:00",
            "batch_id": "batch_2",
            "tasks": [
                {
                    "file_path": "runtime_data/foo.json",
                    "event_type": EventType.DATA_SAVE.value,
                    "fingerprint": "fp",
                    "data_type": "stock_data",
                    "metadata": {"source": "test"},
                }
            ],
        }
    )

    rows = [json.loads(line) for line in wal_path.read_text(encoding="utf-8").splitlines()]
    assert rows == [
        {
            "timestamp": "2026-07-06T14:35:00",
            "batch_id": "batch_2",
            "tasks": [
                {
                    "file_path": "runtime_data/foo.json",
                    "event_type": EventType.DATA_SAVE.value,
                    "fingerprint": "fp",
                    "data_type": "stock_data",
                    "metadata": {"source": "test"},
                }
            ],
        }
    ]


def test_recover_from_wal_logs_recovery_completion(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    wal_path = tmp_path / "metadata_update.wal"
    wal_path.write_text(
        json.dumps(
            {
                "batch_id": "batch_1",
                "tasks": [
                    {
                        "file_path": "runtime_data/foo.json",
                        "event_type": EventType.DATA_SAVE.value,
                        "data_type": "stock_data",
                        "metadata": {"source": "test"},
                    }
                ],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    processor = UnifiedQueueProcessor(
        event_queue=EventQueue(),
        wal_file_path=wal_path.as_posix(),
    )
    seen: list[tuple[int, str | None]] = []

    def _processor(events, batch_id: str | None) -> None:  # noqa: ANN001
        seen.append((len(events), batch_id))

    processor.register_processor(EventType.DATA_SAVE, _processor)

    caplog.set_level(logging.INFO)

    recovered_count = processor._recover_from_wal()  # noqa: SLF001

    assert recovered_count == 1
    assert seen == [(1, "batch_1")]
    assert wal_path.read_text(encoding="utf-8") == ""
    assert "Recovered WAL entry: batch_1 (1 events)" in caplog.text
    assert "WAL recovery completed, recovered 1 batches" in caplog.text


def test_recover_from_wal_skips_unknown_event_type(tmp_path: Path) -> None:
    wal_path = tmp_path / "metadata_update.wal"
    wal_path.write_text(
        json.dumps(
            {
                "batch_id": "batch_bad",
                "tasks": [{"file_path": "runtime_data/foo.json", "event_type": "UNKNOWN"}],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    processor = UnifiedQueueProcessor(
        event_queue=EventQueue(),
        wal_file_path=wal_path.as_posix(),
    )

    assert processor._recover_from_wal() == 0  # noqa: SLF001


def test_queue_processor_lifecycle_methods_use_none_return_contract(
    tmp_path: Path,
) -> None:
    processor = UnifiedQueueProcessor(
        event_queue=EventQueue(),
        wal_file_path=(tmp_path / "metadata_update.wal").as_posix(),
    )

    def _processor(events: list[Event], batch_id: str | None) -> None:
        assert events == []
        assert batch_id is None

    assert inspect.signature(UnifiedQueueProcessor.__init__).return_annotation == "None"
    assert inspect.signature(processor.register_processor).return_annotation == "None"
    assert inspect.signature(processor.start).return_annotation == "None"
    assert inspect.signature(processor.stop).return_annotation == "None"
    assert inspect.signature(processor.is_running).return_annotation == "bool"
    assert inspect.signature(processor.clear_fingerprint_cache).return_annotation == "None"

    processor.register_processor(EventType.DATA_SAVE, _processor)
    processor._processed_fingerprints.add("fingerprint")  # noqa: SLF001

    processor.clear_fingerprint_cache()

    assert processor._processors[EventType.DATA_SAVE] is _processor  # noqa: SLF001
    assert processor._processed_fingerprints == set()  # noqa: SLF001
    assert processor.is_running() is False


def test_queue_processor_registry_uses_container_without_default_creation(
    tmp_path: Path,
) -> None:
    set_unified_queue_processor(None)
    reset_container()
    processor = UnifiedQueueProcessor(
        event_queue=EventQueue(),
        wal_file_path=(tmp_path / "metadata_update.wal").as_posix(),
    )

    try:
        assert get_unified_queue_processor() is None
        assert resolve_unified_queue_processor() is None

        set_unified_queue_processor(processor)

        assert get_unified_queue_processor() is processor
        assert resolve_unified_queue_processor() is processor
        assert resolve_unified_queue_processor(processor) is processor

        owner = type("Owner", (), {"unified_queue_processor": processor})()
        assert resolve_unified_queue_processor(owner=owner) is processor

        set_unified_queue_processor(None)
        assert get_unified_queue_processor() is None
    finally:
        processor.stop()
        reset_container()
