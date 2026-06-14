"""
文件路径：tests/unit/trad_data/test_data_utils_logging.py
文件名：test_data_utils_logging.py
文件职责：验证 trad_data.data_utils 在日期格式化失败时使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import patch

from trad_data import data_utils as data_utils_module
from trad_data.data_utils import format_date


def test_format_date_logs_debug_and_returns_original_on_failure() -> None:
    with patch.object(data_utils_module.logger, "debug") as mock_debug:
        out = format_date("bad-date", input_format="%Y-%m-%d", output_format="%Y%m%d")

    assert out == "bad-date"
    mock_debug.assert_called_once_with(
        "Date formatting failed for '%s' with format '%s'. Returning original.",
        "bad-date",
        "%Y-%m-%d",
    )
