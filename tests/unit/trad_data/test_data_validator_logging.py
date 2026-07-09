"""
文件路径：tests/unit/trad_data/test_data_validator_logging.py
文件名：test_data_validator_logging.py
文件职责：验证 trad_data.data_validator 在跳过、空输入、完成与告警路径使用参数化日志。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from trad_data.data_validator import DataValidator
from trad_data.missing_value_handler import FillValue, MissingValueHandler
from trad_data.outlier_detector import OutlierDetector


def test_validate_logs_debug_when_validator_disabled() -> None:
    validator = DataValidator("daily", {"enabled": False})
    df = pd.DataFrame({"close": [1.0]})

    with patch("trad_data.data_validator.logger.debug") as mock_debug:
        out_df, out_report = validator.validate(df, "000001.SZ")

    assert out_df is df
    assert out_report is validator.report
    mock_debug.assert_called_once_with(
        "[DataValidator] Validation skipped for '%s' as it is disabled.",
        "daily",
    )


def test_validate_logs_warning_for_empty_dataframe() -> None:
    validator = DataValidator("daily", {"enabled": True})
    validator.report = Mock()

    with patch("trad_data.data_validator.logger.warning") as mock_warning:
        out_df, out_report = validator.validate(pd.DataFrame(), "000001.SZ")

    assert out_df.empty
    assert out_report is validator.report
    mock_warning.assert_called_once_with(
        "[DataValidator] Input DataFrame for '%s' is empty. Skipping validation.",
        "daily",
    )


def test_validate_logs_start_and_completion_for_happy_path() -> None:
    validator = DataValidator("daily", {"enabled": True})
    validator.report = Mock()
    validator.report.get_summary.return_value = {
        "total_missing_ratio": 0.0,
        "total_outlier_ratio": 0.0,
    }
    df = pd.DataFrame({"close": [1.0]})

    with patch("trad_data.data_validator.logger.info") as mock_info:
        out_df, _ = validator.validate(df, "000001.SZ")

    assert list(out_df.columns) == ["close"]
    assert mock_info.call_args_list[0].args == ("Starting data validation for '%s'...", "daily")
    assert mock_info.call_args_list[1].args == ("Data validation for '%s' completed.", "daily")


def test_check_and_warn_logs_parameterized_alerts() -> None:
    validator = DataValidator(
        "daily",
        {
            "enabled": True,
            "alert_thresholds": {
                "missing_value_ratio": 0.05,
                "outlier_ratio": 0.01,
            },
        },
    )
    report = Mock()
    report.get_summary.return_value = {
        "total_missing_ratio": 0.125,
        "total_outlier_ratio": 0.034,
    }

    with patch("trad_data.data_validator.logger.warning") as mock_warning:
        validator._check_and_warn(report, "000001.SZ")

    assert mock_warning.call_args_list[0].args == (
        "DATA_QUALITY_ALERT for %s: Missing value ratio (%.2f%%) exceeds threshold (%.2f%%)",
        "000001.SZ",
        12.5,
        5.0,
    )
    assert mock_warning.call_args_list[1].args == (
        "DATA_QUALITY_ALERT for %s: Outlier ratio (%.2f%%) exceeds threshold (%.2f%%)",
        "000001.SZ",
        pytest.approx(3.4),
        1.0,
    )


def test_quality_tool_config_annotations_use_mapping_boundaries() -> None:
    validator_hints = get_type_hints(DataValidator.__init__)
    missing_hints = get_type_hints(MissingValueHandler.__init__)
    strategy_hints = get_type_hints(MissingValueHandler._get_strategy_for_col)
    outlier_hints = get_type_hints(OutlierDetector.__init__)

    assert validator_hints["config"] == Mapping[str, object]
    assert missing_hints["config"] == Mapping[str, object]
    assert outlier_hints["config"] == Mapping[str, object]
    assert strategy_hints["return"] == tuple[str, FillValue]
