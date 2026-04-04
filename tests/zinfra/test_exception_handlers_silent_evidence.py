"""
文件路径: tests/zinfra/test_exception_handlers_silent_evidence.py
文件名: test_exception_handlers_silent_evidence.py
主要功能/职责: 验证 exception_handler(strategy=SILENT) 在异常时保持返回值不变，并写入 best-effort 证据计数。
"""

from __future__ import annotations

import json
import threading

import pytest

import zinfra.exception_handlers as exception_handlers_module
from zinfra.exception_handlers import (
    ExceptionHandlingStrategy,
    _record_silent_fallback,
    exception_handler,
)


def test_exception_handler_silent_strategy_records_evidence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(exception_handlers_module, "_SILENT_FALLBACK_COUNTERS", {})

    @exception_handler(
        operation="unit_test_silent",
        module="unit",
        handler_type="test",
        strategy=ExceptionHandlingStrategy.SILENT,
        fallback_value="fallback",
    )
    def boom():
        raise RuntimeError("boom")

    assert boom() == "fallback"

    evidence_path = tmp_path / "runtime_data" / "legacy_fallback_counters.json"
    raw = json.loads(evidence_path.read_text(encoding="utf-8"))

    module_key = "zinfra.exception_handlers"
    assert raw["schema_version"] == 1
    assert module_key in raw["modules"]
    assert raw["modules"][module_key]["exception_handler_silent_strategy_exception"] >= 1


def test_record_silent_fallback_uses_snapshot_and_power_of_two_flush(monkeypatch):
    monkeypatch.setattr(exception_handlers_module, "_SILENT_FALLBACK_COUNTERS", {})

    writes: list[tuple[str, dict[str, int]]] = []

    def fake_write_fallback_evidence(*, module_key, counters):
        writes.append((module_key, dict(counters)))
        counters["writer_mutation"] = 1

    monkeypatch.setattr(
        exception_handlers_module,
        "write_fallback_evidence",
        fake_write_fallback_evidence,
    )

    for _ in range(4):
        _record_silent_fallback("counter_a")

    assert [item[0] for item in writes] == ["zinfra.exception_handlers"] * 3
    assert [item[1]["counter_a"] for item in writes] == [1, 2, 4]
    assert "writer_mutation" not in exception_handlers_module._SILENT_FALLBACK_COUNTERS


def test_record_silent_fallback_is_thread_safe(monkeypatch):
    class SlowCounterDict(dict):
        def get(self, key, default=None):
            import time

            time.sleep(0.0001)
            return super().get(key, default)

        def __setitem__(self, key, value):
            import time

            time.sleep(0.0001)
            return super().__setitem__(key, value)

    counters = SlowCounterDict()
    monkeypatch.setattr(exception_handlers_module, "_SILENT_FALLBACK_COUNTERS", counters)
    monkeypatch.setattr(
        exception_handlers_module,
        "write_fallback_evidence",
        lambda **kwargs: None,
    )

    worker_count = 16
    per_worker_calls = 40

    def worker():
        for _ in range(per_worker_calls):
            _record_silent_fallback("thread_safe_counter")

    threads = [threading.Thread(target=worker) for _ in range(worker_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert counters["thread_safe_counter"] == worker_count * per_worker_calls


def test_exception_handler_silent_strategy_raises_when_strict(monkeypatch):
    monkeypatch.setattr(exception_handlers_module, "_SILENT_FALLBACK_COUNTERS", {})
    monkeypatch.setattr(
        exception_handlers_module,
        "write_fallback_evidence",
        lambda **kwargs: None,
    )

    @exception_handler(
        operation="unit_test_silent_strict",
        module="unit",
        handler_type="test",
        strategy=ExceptionHandlingStrategy.SILENT,
        fallback_value="fallback",
        silent_strict=True,
    )
    def boom():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        boom()


def test_exception_handler_silent_strategy_raises_when_env_enabled(monkeypatch):
    monkeypatch.setattr(exception_handlers_module, "_SILENT_FALLBACK_COUNTERS", {})
    monkeypatch.setattr(
        exception_handlers_module,
        "write_fallback_evidence",
        lambda **kwargs: None,
    )
    monkeypatch.setenv("ZINFRA_SILENT_STRICT", "1")

    @exception_handler(
        operation="unit_test_silent_env_strict",
        module="unit",
        handler_type="test",
        strategy=ExceptionHandlingStrategy.SILENT,
        fallback_value="fallback",
    )
    def boom():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        boom()
