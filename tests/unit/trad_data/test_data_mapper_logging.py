"""
文件路径：tests/unit/trad_data/test_data_mapper_logging.py
文件名：test_data_mapper_logging.py
文件职责：验证 trad_data.data_mapper 在字段映射成功、回退与异常路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pandas as pd

from trad_data.data_mapper import DataSourceMapper


def test_map_akshare_fields_logs_mapped_columns() -> None:
    mapper = DataSourceMapper()
    df = pd.DataFrame({"日期": ["2024-01-01"], "开盘": [1.0]})

    with patch("trad_data.data_mapper.logger.info") as mock_info:
        out = mapper.map_akshare_fields(df)

    assert list(out.columns) == ["date", "open"]
    first_call = mock_info.call_args_list[0]
    assert first_call.args == ("Mapped akshare fields. Columns after mapping: %s", ["date", "open"])


def test_map_akshare_fields_logs_fallback_date_column_detection() -> None:
    mapper = DataSourceMapper()
    df = pd.DataFrame({"foo_date": ["2024-01-01"], "开盘": [1.0]})

    with patch("trad_data.data_mapper.logger.info") as mock_info:
        out = mapper.map_akshare_fields(df)

    assert "date" in out.columns
    assert mock_info.call_args_list[1].args == ("Found potential date column: %s", "foo_date")
    assert mock_info.call_args_list[2].args == ("Successfully renamed '%s' to 'date'", "foo_date")


def test_map_tushare_fields_logs_error_when_rename_fails() -> None:
    mapper = DataSourceMapper()
    df = Mock()
    error = TypeError("rename failed")
    df.rename.side_effect = error

    with patch("trad_data.data_mapper.logger.error") as mock_error:
        out = mapper.map_tushare_fields(df)

    assert out is df
    mock_error.assert_called_once_with("Error mapping tushare fields: %s", error)


def test_map_general_fields_logs_warning_for_unsupported_source() -> None:
    mapper = DataSourceMapper()
    df = pd.DataFrame({"close": [1.0]})

    with patch("trad_data.data_mapper.logger.warning") as mock_warning:
        out = mapper.map_general_fields(df, "unknown")

    assert out is df
    mock_warning.assert_called_once_with("Unsupported data source for mapping: %s", "unknown")

