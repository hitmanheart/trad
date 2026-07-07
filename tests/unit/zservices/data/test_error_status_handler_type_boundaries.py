"""
文件路径：tests/unit/zservices/data/test_error_status_handler_type_boundaries.py
文件名：test_error_status_handler_type_boundaries.py
文件职责：验证 ErrorStatusHandler 的错误行、统计摘要和修复建议类型边界。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import cast

from share.types import DataType
from zcore.error_response import ErrorCategory, ErrorSeverity
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.error_status_handler import ErrorRecord, ErrorStatusHandler


class _MetadataManagerStub:
    def __init__(self, metadata_root: Path) -> None:
        self.metadata_root = metadata_root

    def get_file_count(self, data_type: DataType) -> int:
        return 0


def _handler(tmp_path: Path) -> ErrorStatusHandler:
    handler = ErrorStatusHandler(auto_initialize=False)
    handler.metadata_manager = cast(MetadataManager, _MetadataManagerStub(tmp_path))
    handler.logger = logging.getLogger("tests.error_status_handler")
    return handler


def _error_record(
    *,
    category: ErrorCategory = ErrorCategory.MISSING_FILES,
    severity: ErrorSeverity = ErrorSeverity.HIGH,
    auto_fixable: bool = True,
    symbol: str = "000001.SZ",
) -> ErrorRecord:
    return {
        "symbol": symbol,
        "data_type": DataType.STOCK.value,
        "category": category.value,
        "severity": severity.value,
        "message": "missing",
        "file_path": "",
        "auto_fixable": auto_fixable,
        "suggestion": "重新下载数据",
        "timestamp": "2026-01-01T00:00:00",
    }


def test_generate_error_statistics_uses_typed_error_records(tmp_path: Path) -> None:
    handler = _handler(tmp_path)

    stats = handler._generate_error_statistics(
        [
            _error_record(severity=ErrorSeverity.HIGH, auto_fixable=True),
            _error_record(severity=ErrorSeverity.LOW, auto_fixable=False, symbol="000002.SZ"),
        ]
    )

    assert stats.total_errors == 2
    assert stats.critical_count == 1
    assert stats.auto_fixable_count == 1
    assert stats.by_category[ErrorCategory.MISSING_FILES] == 2
    assert stats.by_data_type[DataType.STOCK] == 2


def test_generate_repair_suggestions_returns_stable_payload(tmp_path: Path) -> None:
    handler = _handler(tmp_path)

    suggestions = handler._generate_repair_suggestions(
        [
            _error_record(category=ErrorCategory.MISSING_FILES, severity=ErrorSeverity.HIGH),
            _error_record(category=ErrorCategory.FILE_CORRUPTION, severity=ErrorSeverity.MEDIUM),
        ]
    )

    assert suggestions[0]["type"] == "critical_errors"
    assert suggestions[0]["priority"] == "high"
    assert suggestions[1]["type"] == "missing_files"
    assert suggestions[2]["type"] == "file_corruption"
    assert all(isinstance(item["actions"], list) for item in suggestions)


def test_collect_errors_for_missing_metadata_returns_typed_error_row(tmp_path: Path) -> None:
    handler = _handler(tmp_path)

    errors = handler._collect_errors_for_data_type(
        DataType.STOCK,
        symbols=None,
        force_refresh=False,
        trace_id="trace-1",
    )

    assert errors == [
        {
            "symbol": "N/A",
            "data_type": DataType.STOCK.value,
            "category": ErrorCategory.MISSING_FILES.value,
            "severity": ErrorSeverity.HIGH.value,
            "message": f"数据类型 {DataType.STOCK.value} 没有数据文件",
            "file_path": "",
            "auto_fixable": True,
            "suggestion": "重新下载数据",
            "timestamp": errors[0]["timestamp"],
        }
    ]


def test_error_summary_wraps_statistics_without_exposing_any_payload(tmp_path: Path) -> None:
    handler = _handler(tmp_path)

    summary = handler.get_error_summary(data_types=[DataType.STOCK])

    assert summary["status"] == "success"
    assert summary["total_errors"] == 1
    assert summary["critical_errors"] == 1
    assert summary["auto_fixable_errors"] == 1
    assert summary["has_critical_errors"] is True
