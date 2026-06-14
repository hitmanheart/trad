"""
文件路径：tests/unit/trad_data/examples/test_daily_index_check_logging.py
文件名：test_daily_index_check_logging.py
文件职责：验证 trad_data.examples.daily_index_check 在失败路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from trad_data.examples import daily_index_check as daily_index_check_module


def test_daily_check_logs_exception_before_reraising() -> None:
    error = RuntimeError("boom")

    with (
        patch.object(daily_index_check_module.logging, "info", side_effect=[None, error]),
        patch.object(daily_index_check_module.logging, "exception") as mock_exception,
        pytest.raises(RuntimeError, match="boom"),
    ):
        daily_index_check_module.daily_check()

    mock_exception.assert_called_once_with("每日检查执行失败: %s", error)
