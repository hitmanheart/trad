"""
文件路径：tests/unit/trad_data/test_data_mapper_logging.py
文件名：test_data_mapper_logging.py
文件职责：验证正式字段映射 owner DataFieldMapper 的关键日志与异常路径，防止旧 compat 壳删除后行为回退。
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pandas as pd
import pytest

from zcore.mapping.data_field_mapper import DataFieldMapper
from zcore.mapping.exceptions import MappingError, UnsupportedSourceError


def test_map_akshare_fields_logs_mapped_columns() -> None:
    mapper = DataFieldMapper()
    df = pd.DataFrame({"日期": ["2024-01-01"], "开盘": [1.0]})

    with patch("zcore.mapping.data_field_mapper.logger.info") as mock_info:
        out = mapper.map_akshare_fields(df)

    assert list(out.columns) == ["date", "open"]
    assert mock_info.call_args.args == (
        "成功映射 %s 字段, 映射类型: %s, 原始列数: %s, 映射后列数: %s",
        "akshare",
        "default",
        2,
        2,
    )


def test_map_tushare_fields_logs_error_when_rename_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    mapper = DataFieldMapper()
    df = Mock()
    error = TypeError("rename failed")
    monkeypatch.setattr(mapper, "_get_mapping_dict", Mock(side_effect=error))

    with patch("zcore.mapping.data_field_mapper.logger.error") as mock_error:
        with pytest.raises(MappingError):
            mapper.map_tushare_fields(df)

    mock_error.assert_called_once_with("映射 %s 字段失败: %s", "tushare", error)


def test_map_general_fields_raises_for_unsupported_source() -> None:
    mapper = DataFieldMapper()
    df = pd.DataFrame({"close": [1.0]})

    with patch("zcore.mapping.data_field_mapper.logger.error") as mock_error:
        with pytest.raises(UnsupportedSourceError):
            mapper.map_general_fields(df, "unknown")

    mock_error.assert_not_called()
