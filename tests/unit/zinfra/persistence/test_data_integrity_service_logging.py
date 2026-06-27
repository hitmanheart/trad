"""
文件路径：tests/unit/zinfra/persistence/test_data_integrity_service_logging.py
文件名：test_data_integrity_service_logging.py
文件职责：覆盖 zinfra.persistence.data_integrity_service 中本轮 G004 日志位点，确保依赖缺失与文件读取失败时的可观测语义保持稳定。
"""

from __future__ import annotations

import inspect
import logging
from unittest.mock import Mock

import pytest

from zinfra.persistence.data_integrity_service import DataIntegrityService


def test_data_integrity_service_uses_object_dependency_contract() -> None:
    init_signature = inspect.signature(DataIntegrityService)

    assert init_signature.parameters["config_manager"].annotation == object | None
    assert init_signature.parameters["gap_analysis_provider"].annotation == object | None


def test_data_integrity_service_logs_gap_analysis_unavailable(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.WARNING)
    service = DataIntegrityService(config_manager=Mock())
    container = Mock()
    container.try_resolve.side_effect = LookupError("service not found")
    monkeypatch.setattr("zinfra.di.get_container", lambda: container)

    out = service._get_data_validator()

    assert out is None
    assert "GapAnalysisService not available: service not found" in caplog.text


def test_data_integrity_service_logs_file_read_error(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.ERROR)
    service = DataIntegrityService(config_manager=Mock())
    monkeypatch.setattr(service, "_get_symbol_files", lambda symbol, data_dir: ["demo.csv"])
    monkeypatch.setattr("os.path.exists", lambda path: True)
    monkeypatch.setattr("pandas.read_csv", lambda path: (_ for _ in ()).throw(OSError("read boom")))

    report = service.check_data_integrity(["AAPL"], "stock", data_dir="test_data")

    assert report.summary["total_issues"] == 1
    assert report.issues[0].issue_type == "file_read_error"
    assert "读取文件失败: read boom" in caplog.text
