"""LoggerAdapter object contract tests."""

# 文件路径：tests/unit/zinfra/test_logger_adapter_object_contract.py
# 文件名：test_logger_adapter_object_contract.py
# 文件职责：验证 LoggerAdapter 开放上下文类型收窄后仍保持日志上下文行为。

import inspect
import logging

from zinfra.adapters.logger_adapter import LoggerAdapter


class CaptureHandler(logging.Handler):
    """Collect log records for behavior assertions."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _capture_adapter(name: str) -> tuple[LoggerAdapter, CaptureHandler]:
    adapter = LoggerAdapter(name=name, level="DEBUG")
    logger = logging.getLogger(name)
    logger.handlers.clear()
    logger.propagate = False
    handler = CaptureHandler()
    logger.addHandler(handler)
    return adapter, handler


def test_logger_adapter_kwargs_use_object_contract() -> None:
    methods = ("debug", "info", "warning", "error", "critical", "log", "set_context")

    for method_name in methods:
        kwargs_param = inspect.signature(getattr(LoggerAdapter, method_name)).parameters["kwargs"]

        assert kwargs_param.kind is inspect.Parameter.VAR_KEYWORD
        assert kwargs_param.annotation is object


def test_logger_adapter_merges_context_into_extra_fields() -> None:
    adapter, handler = _capture_adapter("test.logger_adapter.context")

    adapter.set_context(strategy="stable", score=0.7)
    adapter.info("trade context", symbol="SPY")

    record = handler.records[-1]
    assert record.strategy == "stable"
    assert record.score == 0.7
    assert record.symbol == "SPY"


def test_logger_adapter_keeps_exception_extra_fields() -> None:
    adapter, handler = _capture_adapter("test.logger_adapter.exception")
    error = RuntimeError("broken")

    adapter.error("failed", exception=error, stage="load")

    record = handler.records[-1]
    assert record.stage == "load"
    assert record.exception == "broken"
    assert record.exception_type == "RuntimeError"
    assert record.exc_info is not None
