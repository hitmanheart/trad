"""
文件路径：tests/unit/trad_data/test_data_interface_logging.py
文件名：test_data_interface_logging.py
文件职责：验证 trad_data.data_interface 在标准化失败路径使用参数化日志。
"""

from __future__ import annotations

from typing import get_type_hints
from unittest.mock import patch

import pandas as pd

from trad_data import data_interface as data_interface_module
from trad_data.data_interface import DataQualityStandards, ShareCapitalValidationResult, StandardDataFormat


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


def test_share_capital_validation_uses_typed_readout_contract() -> None:
    hints = get_type_hints(DataQualityStandards.validate_share_capital_data)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "date": ["2026-01-01", "2026-01-02"],
            "total_shares": [100.0, 120.0],
            "float_shares": [80.0, 90.0],
            "total_market_value": [1000.0, 1200.0],
            "float_market_value": [800.0, 900.0],
        }
    )

    result = DataQualityStandards.validate_share_capital_data(df)

    assert hints["return"] is ShareCapitalValidationResult
    assert result["is_valid"] is True
    assert result["statistics"]["total_records"] == 2
    assert result["issues"] == []
