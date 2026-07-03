"""LoggerService object contract tests."""

# 文件路径：tests/unit/zinfra/test_logger_service_object_contract.py
# 文件名：test_logger_service_object_contract.py
# 文件职责：验证正式 LoggerService 开放上下文类型收窄后仍保持日志上下文行为。

import inspect
import logging

from zinfra.logging.log_config import LoggerService


class CaptureHandler(logging.Handler):
    """Collect log records for behavior assertions."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _capture_service(name: str) -> tuple[LoggerService, CaptureHandler]:
    service = LoggerService(name=name, level="DEBUG")
    logger = logging.getLogger(name)
    logger.handlers.clear()
    logger.propagate = False
    handler = CaptureHandler()
    logger.addHandler(handler)
    return service, handler


def test_logger_service_kwargs_use_object_contract() -> None:
    methods = ("debug", "info", "warning", "error", "critical", "log", "set_context")

    for method_name in methods:
        method = getattr(LoggerService, method_name)
        kwargs_param = inspect.signature(method).parameters["kwargs"]
        annotations = inspect.get_annotations(method, eval_str=True)

        assert kwargs_param.kind is inspect.Parameter.VAR_KEYWORD
        assert annotations["kwargs"] is object


def test_logger_service_merges_context_into_extra_fields() -> None:
    service, handler = _capture_service("test.logger_service.context")

    service.set_context(strategy="stable", score=0.7)
    service.info("trade context", symbol="SPY")

    record = handler.records[-1]
    assert record.__dict__["strategy"] == "stable"
    assert record.__dict__["score"] == 0.7
    assert record.__dict__["symbol"] == "SPY"


def test_logger_service_keeps_exception_extra_fields() -> None:
    service, handler = _capture_service("test.logger_service.exception")
    error = RuntimeError("broken")

    service.error("failed", exception=error, stage="load")

    record = handler.records[-1]
    assert record.__dict__["stage"] == "load"
    assert record.__dict__["exception"] == "broken"
    assert record.__dict__["exception_type"] == "RuntimeError"
    assert record.exc_info is not None
