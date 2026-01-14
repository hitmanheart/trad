"""
文件路径: tests/zinfra/test_exception_handlers_silent_evidence.py
文件名: test_exception_handlers_silent_evidence.py
主要功能/职责: 验证 exception_handler(strategy=SILENT) 在异常时保持返回值不变，并写入 best-effort 证据计数。
"""

from __future__ import annotations

import json

from zinfra.exception_handlers import ExceptionHandlingStrategy, exception_handler


def test_exception_handler_silent_strategy_records_evidence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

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
