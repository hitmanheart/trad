"""
文件路径：tests/unit/zinfra/persistence/test_data_integrity_service_logging.py
文件名：test_data_integrity_service_logging.py
文件职责：覆盖 zinfra.persistence.data_integrity_service 中本轮 G004 日志位点，确保依赖缺失与文件读取失败时的可观测语义保持稳定。
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable, Mapping
from typing import get_type_hints
from unittest.mock import Mock

import pandas as pd
import pytest

from zinfra.persistence.data_integrity_service import DataIntegrityService


def test_data_integrity_service_uses_object_dependency_contract() -> None:
    init_signature = inspect.signature(DataIntegrityService)

    assert init_signature.parameters["config_manager"].annotation == object | None
    assert init_signature.parameters["gap_analysis_provider"].annotation == Callable[[], object | None] | None


def test_data_integrity_service_annotations_do_not_regress() -> None:
    check_hints = get_type_hints(DataIntegrityService.check_data_integrity)
    alias_hints = get_type_hints(DataIntegrityService.check_integrity)

    assert check_hints["validation_rules"] == Mapping[str, object] | None
    assert alias_hints["validation_rules"] == Mapping[str, object] | None

    service = DataIntegrityService(config_manager=Mock())
    assert isinstance(service.default_config, dict)


def test_data_integrity_service_logs_gap_analysis_unavailable(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.WARNING)
    def _raise_lookup_error() -> object | None:
        raise LookupError("service not found")

    service = DataIntegrityService(
        config_manager=Mock(), gap_analysis_provider=_raise_lookup_error
    )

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


def test_data_integrity_service_validation_rules_are_json_like(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = DataIntegrityService(config_manager=Mock())
    monkeypatch.setattr(service, "_get_symbol_files", lambda symbol, data_dir: ["demo.csv"])
    monkeypatch.setattr("os.path.exists", lambda path: True)
    monkeypatch.setattr(
        "pandas.read_csv",
        lambda path: pd.DataFrame(
            {
                "date": ["2026-01-01", "2026-01-02"],
                "open": [1.0, 1.0],
                "high": [1.0, 1.0],
                "low": [1.0, 1.0],
                "close": [5.0, 20.0],
                "volume": [50, 200],
            },
        ),
    )

    report = service.check_data_integrity(
        ["AAPL"],
        "stock",
        data_dir="test_data",
        validation_rules={
            "price_range": {"min": 0.0, "max": 10.0},
            "volume_threshold": 100,
        },
    )

    validation_results = report.summary["validation_results"]
    assert isinstance(validation_results, dict)
    assert validation_results["rules_applied"] == ["price_range", "volume_threshold"]
    assert validation_results["issues"] == [
        {
            "symbol": "AAPL",
            "results": [
                {
                    "rule": "price_range",
                    "status": "failed",
                    "count": 1,
                    "bounds": (0.0, 10.0),
                },
                {
                    "rule": "volume_threshold",
                    "status": "failed",
                    "count": 1,
                    "threshold": 100.0,
                },
            ],
        },
    ]
