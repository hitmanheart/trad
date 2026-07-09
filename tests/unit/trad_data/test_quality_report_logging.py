"""
文件路径：tests/unit/trad_data/test_quality_report_logging.py
文件名：test_quality_report_logging.py
文件职责：验证 trad_data.quality_report 在保存报告时使用正式日志而不是 stdout。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import get_type_hints
from unittest.mock import patch

from trad_data import quality_report as quality_report_module
from trad_data.quality_report import DataQualityReport, JsonDict


def test_save_logs_info_when_report_written(tmp_path) -> None:
    report = DataQualityReport(
        data_type="stock",
        config={"enabled": True, "path": str(tmp_path), "format": "json"},
    )

    with patch.object(quality_report_module.logger, "info") as mock_info:
        report.save()

    assert (tmp_path / "stock_").exists()
    mock_info.assert_called_once_with(
        "[DataQualityReport] Report saved to %s",
        str(tmp_path / "stock_"),
    )


def test_save_logs_error_when_open_fails(tmp_path) -> None:
    report = DataQualityReport(
        data_type="stock",
        config={"enabled": True, "path": str(tmp_path), "format": "json"},
    )
    error = OSError("disk full")

    with (
        patch("builtins.open", side_effect=error),
        patch.object(quality_report_module.logger, "error") as mock_error,
    ):
        report.save()

    mock_error.assert_called_once_with(
        "[DataQualityReport] Error saving report to %s: %s",
        str(tmp_path / "stock_"),
        error,
    )


def test_save_logs_exception_when_json_dump_fails(tmp_path) -> None:
    report = DataQualityReport(
        data_type="stock",
        config={"enabled": True, "path": str(tmp_path), "format": "json"},
    )
    error = ValueError("bad json")

    with (
        patch.object(quality_report_module.json, "dump", side_effect=error),
        patch.object(quality_report_module.logger, "exception") as mock_exception,
    ):
        report.save()

    mock_exception.assert_called_once_with(
        "[DataQualityReport] An unexpected error occurred while saving report: %s",
        error,
    )


def test_quality_report_public_annotations_use_json_like_payloads() -> None:
    init_hints = get_type_hints(DataQualityReport.__init__)
    summary_hints = get_type_hints(DataQualityReport.get_summary)
    outlier_hints = get_type_hints(DataQualityReport.record_outliers)

    assert init_hints["config"] == Mapping[str, object]
    assert summary_hints["return"] == JsonDict
    assert outlier_hints["outlier_info"] == Mapping[str, Sequence[object]]
