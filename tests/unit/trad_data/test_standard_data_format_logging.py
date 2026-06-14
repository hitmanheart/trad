"""
文件路径：tests/unit/trad_data/test_standard_data_format_logging.py
文件名：test_standard_data_format_logging.py
文件职责：验证 StandardDataFormat 在日期转换失败时使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import patch

import pandas as pd

from trad_data import standard_data_format as standard_data_format_module
from trad_data.standard_data_format import StandardDataFormat


def test_standardize_data_logs_warning_for_date_conversion_failure() -> None:
    df = pd.DataFrame({"date": ["bad-date"]})
    error = ValueError("bad date")

    with (
        patch.object(
            standard_data_format_module.pd,
            "to_datetime",
            side_effect=error,
        ),
        patch.object(standard_data_format_module.logger, "warning") as mock_warning,
    ):
        out = StandardDataFormat.standardize_data(df, {"date": "date"})

    assert list(out.columns) == ["date"]
    mock_warning.assert_called_once_with(
        "Failed to convert date column to datetime: %s",
        error,
    )


def test_standardize_data_logs_warning_for_report_date_conversion_failure() -> None:
    df = pd.DataFrame({"report_date": ["bad-report-date"]})
    error = TypeError("bad report date")

    with (
        patch.object(
            standard_data_format_module.pd,
            "to_datetime",
            side_effect=error,
        ),
        patch.object(standard_data_format_module.logger, "warning") as mock_warning,
    ):
        out = StandardDataFormat.standardize_data(df, {"report_date": "report_date"})

    assert list(out.columns) == ["report_date"]
    mock_warning.assert_called_once_with(
        "Failed to convert report_date column to datetime: %s",
        error,
    )
