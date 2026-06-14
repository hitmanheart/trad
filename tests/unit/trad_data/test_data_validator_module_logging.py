"""
文件路径：tests/unit/trad_data/test_data_validator_module_logging.py
文件名：test_data_validator_module_logging.py
文件职责：验证 trad_data.data_validator_module 在告警与调试路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import Mock, PropertyMock, patch

import pandas as pd

from trad_data.data_validator_module import DataValidator


def test_validate_data_logs_warning_for_empty_input() -> None:
    validator = DataValidator()
    validator.logger = Mock()

    out = validator.validate_data(pd.DataFrame(), "daily")

    assert out["is_valid"] is True
    validator.logger.warning.assert_called_once_with(
        "DataValidator: 输入数据为空 data_type=%s",
        "daily",
    )


def test_validate_data_logs_warnings_for_quality_issues() -> None:
    validator = DataValidator()
    validator.logger = Mock()
    df = pd.DataFrame(
        {
            "open": [1.0, -1.0, 100.0],
            "high": [1.0, 2.0, 3.0],
            "low": [1.0, 1.0, 1.0],
            "close": [1.0, 1.0, 1.0],
            "volume": [100, 100, 100],
            "bad_null": [None, None, 1.0],
            "trade_date": ["2024-01-03", "2024-01-01", "2024-01-02"],
        }
    )

    with patch.object(pd.Series, "quantile", return_value=10.0):
        out = validator.validate_data(df, "daily")

    assert out["is_valid"] is False
    warning_calls = validator.logger.warning.call_args_list
    assert warning_calls[0].args == ("DataValidator[%s]: 高空值率列 %s", "daily", ["bad_null"])
    assert warning_calls[1].args == ("DataValidator[%s]: %s 存在 %s 个非正值", "daily", "open", 1)
    assert warning_calls[2].args == ("DataValidator[%s]: %s 存在 %s 个极值", "daily", "open", 1)
    assert warning_calls[3].args == ("DataValidator[%s]: 时间序列非单调递增", "daily")


def test_validate_data_quality_logs_debug_when_monotonicity_check_fails() -> None:
    validator = DataValidator()
    validator.logger = Mock()
    df = pd.DataFrame({"event_time": ["2024-01-01", "2024-01-02"]})
    error = TypeError("not comparable")

    with patch.object(
        pd.Series,
        "is_monotonic_increasing",
        new_callable=PropertyMock,
        side_effect=error,
    ):
        out = validator.validate_data_quality(df)

    assert out["time_series_issues"] == []
    validator.logger.debug.assert_called_once_with(
        "Could not check monotonicity for column %s: %s",
        "event_time",
        error,
    )
