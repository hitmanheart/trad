"""Error handler type-boundary tests."""

# 文件路径：tests/unit/zinfra/test_error_handler_type_boundaries.py
# 文件名：test_error_handler_type_boundaries.py
# 文件职责：验证 zinfra.utils.error_handler 的 context/config/recovery payload 类型边界。

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

from zinfra.utils import error_handler as error_handler_module
from zinfra.utils.error_handler import ErrorHandler


def test_error_handler_annotations_do_not_regress() -> None:
    handle_hints = get_type_hints(ErrorHandler.handle_error)
    catch_hints = get_type_hints(ErrorHandler.catch_errors)
    retry_hints = get_type_hints(ErrorHandler.retry_on_error)
    configure_hints = get_type_hints(ErrorHandler.configure)
    recovery_hints = get_type_hints(error_handler_module.register_recovery_strategy)
    global_configure_hints = get_type_hints(error_handler_module.configure_error_handler)

    assert handle_hints["context"] == Mapping[str, object] | None
    assert catch_hints["context"] == Mapping[str, object] | None
    assert retry_hints["context"] == Mapping[str, object] | None
    assert configure_hints["config"] == Mapping[str, object]
    assert global_configure_hints["config"] == Mapping[str, object]
    assert "recovery_func" in recovery_hints


def test_error_handler_config_and_context_behavior(caplog) -> None:
    handler = ErrorHandler("test.error_handler")

    assert handler.configure({"enable_recovery": False, "log_stack_trace": False})
    assert handler.configure({"enable_logging": "yes"}) is False

    long_context = "x" * 120
    ok = handler.handle_error(
        ValueError("boom"),
        context={"token": long_context},
        operation="demo",
    )

    assert ok is True
    assert handler.get_error_stats()["total_errors"] == 1
    assert "xxxxxxxx" in caplog.text
    assert long_context not in caplog.text


def test_error_handler_recovery_strategy_receives_mapping_context() -> None:
    handler = ErrorHandler("test.error_handler.recovery")
    seen: dict[str, object] = {}

    def recover(error: Exception, context: Mapping[str, object] | None, operation: str | None) -> bool:
        seen["error"] = error
        seen["context"] = context
        seen["operation"] = operation
        return True

    handler.register_recovery_strategy(ValueError, recover)

    assert handler.handle_error(ValueError("recoverable"), {"symbol": "000001.SZ"}, "load")
    assert seen["context"] == {"symbol": "000001.SZ"}
    assert seen["operation"] == "load"
