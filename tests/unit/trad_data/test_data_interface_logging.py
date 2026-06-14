"""
文件路径：tests/unit/trad_data/test_data_interface_logging.py
文件名：test_data_interface_logging.py
文件职责：验证 trad_data.data_interface 在标准化失败路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import patch

import pandas as pd

from trad_data import data_interface as data_interface_module
from trad_data.data_interface import StandardDataFormat


def test_standardize_data_logs_warning_when_rename_fails() -> None:
    df = pd.DataFrame({"symbol": ["000001.SZ"]})
    error = ValueError("bad mapping")

    with (
        patch.object(pd.DataFrame, "rename", side_effect=error),
        patch.object(data_interface_module.logger, "warning") as mock_warning,
    ):
        out = StandardDataFormat.standardize_data(df, {"symbol": "ticker"})

    assert list(out.columns) == ["symbol"]
    mock_warning.assert_called_once_with("Standardize data failed: %s", error)


def test_standardize_data_logs_warning_when_date_conversion_fails() -> None:
    df = pd.DataFrame({"date": ["bad-date"]})
    error = TypeError("bad date")

    with (
        patch.object(data_interface_module.pd, "to_datetime", side_effect=error),
        patch.object(data_interface_module.logger, "warning") as mock_warning,
    ):
        out = StandardDataFormat.standardize_data(df, {})

    assert list(out.columns) == ["date"]
    mock_warning.assert_called_once_with("Failed to convert %s to datetime: %s", "date", error)
