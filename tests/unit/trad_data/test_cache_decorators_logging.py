"""
文件路径：tests/unit/trad_data/test_cache_decorators_logging.py
文件名：test_cache_decorators_logging.py
文件职责：验证 trad_data.cache_decorators 在异常和上下文路径使用参数化日志。
"""

from __future__ import annotations

from typing import get_type_hints
from unittest.mock import patch

import pytest

from trad_data import cache_decorators as cache_decorators_module


def test_cache_exception_handler_fallback_annotation_uses_object() -> None:
    hints = get_type_hints(cache_decorators_module.cache_exception_handler)

    assert hints["fallback_value"] is object


def test_cache_operation_monitor_logs_error_and_returns_none_for_get() -> None:
    error = RuntimeError("cache boom")

    @cache_decorators_module.cache_operation_monitor("get")
    def _broken_get() -> None:
        raise error

    with (
        patch.object(cache_decorators_module.logger, "error") as mock_error,
        patch.object(cache_decorators_module.time, "time", side_effect=[10.0, 10.25]),
    ):
        out = _broken_get()

    assert out is None
    mock_error.assert_called_once_with(
        "Cache %s operation failed: %s",
        "get",
        error,
        extra={
            "operation": "get",
            "duration": 0.25,
            "args_count": 0,
            "kwargs_keys": [],
        },
    )


def test_cache_exception_handler_logs_warning_and_returns_fallback() -> None:
    error = ValueError("bad cache")

    @cache_decorators_module.cache_exception_handler(fallback_value="fallback", log_errors=True)
    def _broken_op() -> str:
        raise error

    with patch.object(cache_decorators_module.logger, "warning") as mock_warning:
        out = _broken_op()

    assert out == "fallback"
    mock_warning.assert_called_once_with(
        "Cache operation %s failed, using fallback: %s",
        "_broken_op",
        error,
        extra={"function": "_broken_op", "error": "bad cache"},
    )


def test_cache_operation_context_logs_debug_on_success() -> None:
    with (
        patch.object(cache_decorators_module.logger, "debug") as mock_debug,
        patch.object(cache_decorators_module.time, "time", side_effect=[20.0, 20.5]),
    ):
        with cache_decorators_module.cache_operation_context("set", key="k1"):
            pass

    assert mock_debug.call_count == 2
    first_call = mock_debug.call_args_list[0]
    second_call = mock_debug.call_args_list[1]
    assert first_call.args == ("Starting cache %s", "set")
    assert first_call.kwargs == {"extra": {"operation": "set", "key": "k1"}}
    assert second_call.args == ("Cache %s completed in %.3fs", "set", 0.5)
    assert second_call.kwargs == {
        "extra": {"operation": "set", "key": "k1", "duration": 0.5}
    }


def test_cache_operation_context_logs_error_on_failure() -> None:
    error = OSError("write failed")

    with (
        patch.object(cache_decorators_module.logger, "debug"),
        patch.object(cache_decorators_module.logger, "error") as mock_error,
        patch.object(cache_decorators_module.time, "time", side_effect=[30.0, 30.75]),
        pytest.raises(OSError, match="write failed"),
    ):
        with cache_decorators_module.cache_operation_context("delete", key="k2"):
            raise error

    mock_error.assert_called_once_with(
        "Cache %s failed after %.3fs: %s",
        "delete",
        0.75,
        error,
        extra={
            "operation": "delete",
            "key": "k2",
            "duration": 0.75,
            "error": "write failed",
        },
    )
