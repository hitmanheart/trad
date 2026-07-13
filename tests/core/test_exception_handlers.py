#!/usr/bin/env python3
"""Exception handler contract tests against the real implementation."""

from __future__ import annotations

import time
from collections.abc import Mapping

import pytest

from share.exceptions.core_exceptions import TimeoutError as ZinfraTimeoutError, ValidationError
from zinfra.exception_handlers import (
    ExceptionClassifier,
    ExceptionContext,
    ExceptionHandler,
    ExceptionHandlingStrategy,
    ExceptionRecoveryManager,
)


def _mapping_value(payload: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = payload[key]
    assert isinstance(value, Mapping)
    return value


def test_strategy_values_and_completeness() -> None:
    assert ExceptionHandlingStrategy.FAIL_FAST.value == "fail_fast"
    assert ExceptionHandlingStrategy.LOG_AND_CONTINUE.value == "log_and_continue"
    assert ExceptionHandlingStrategy.RETRY.value == "retry"
    assert ExceptionHandlingStrategy.FALLBACK.value == "fallback"
    assert {strategy.value for strategy in ExceptionHandlingStrategy} == {
        "fail_fast",
        "log_and_continue",
        "retry",
        "fallback",
        "silent",
    }


def test_context_creation_preserves_metadata() -> None:
    metadata = {"key1": "value1", "key2": "value2"}
    context = ExceptionContext(
        operation="test_operation",
        user_id="test_user",
        trace_id="test_trace_123",
        metadata=metadata,
    )

    assert context.operation == "test_operation"
    assert context.user_id == "test_user"
    assert context.trace_id == "test_trace_123"
    assert context.metadata == metadata
    assert context.timestamp <= time.time()


def test_classifier_contract() -> None:
    classifier = ExceptionClassifier()

    assert classifier.classify(ValidationError("test")) == "validation_error"
    assert classifier.classify(ConnectionError("test")) == "network_error"
    assert classifier.classify(ZinfraTimeoutError("test")) == "timeout_error"
    assert classifier.classify(RuntimeError("test")) == "unknown_error"

    assert classifier.get_severity(ConnectionError("test")) == "high"
    assert classifier.get_severity(ValidationError("test")) == "medium"
    assert classifier.get_severity(RuntimeError("test")) == "low"


def test_handler_returns_standard_error_payload() -> None:
    handler = ExceptionHandler()

    result = handler.handle(ValueError("test error"), {"operation": "unit_test"})

    assert result["success"] is False
    error = _mapping_value(result, "error")
    assert error["code"] == "INTERNAL_ERROR"
    assert error["message"] == "内部服务器错误"
    assert error["context"] == {"operation": "unit_test"}


def test_wrap_function_returns_error_payload_for_annotated_function() -> None:
    handler = ExceptionHandler()

    def raises_value_error() -> dict[str, object]:
        raise ValueError("bad input")

    wrapped = handler.wrap_function(raises_value_error)

    result = wrapped()

    assert result["success"] is False
    error = _mapping_value(result, "error")
    assert error["code"] == "INTERNAL_ERROR"


def test_wrap_function_reraises_without_return_annotation() -> None:
    handler = ExceptionHandler()

    def raises_value_error():
        raise ValueError("bad input")

    wrapped = handler.wrap_function(raises_value_error)

    with pytest.raises(ValueError, match="bad input"):
        wrapped()


def test_recovery_manager_contract() -> None:
    manager = ExceptionRecoveryManager()

    recoverable_exception = ConnectionError("network error")
    non_recoverable_exception = ValueError("validation error")

    assert manager.can_recover(recoverable_exception) is True
    assert manager.recover(recoverable_exception) is True
    assert manager.can_recover(non_recoverable_exception) is False
    assert len(manager.recovery_attempts) == 1
    assert manager.recovery_attempts[0]["success"] is True


def test_nested_exception_metadata_can_be_inspected() -> None:
    try:
        try:
            raise ValueError("inner error")
        except ValueError as exc:
            raise ConnectionError("outer error") from exc
    except ConnectionError as nested_exception:
        assert nested_exception.__cause__ is not None
        assert type(nested_exception.__cause__).__name__ == "ValueError"
        assert str(nested_exception.__cause__) == "inner error"


def test_exception_with_custom_attributes() -> None:
    class CustomException(Exception):
        def __init__(self, message: str, error_code: str, details: dict[str, str]) -> None:
            super().__init__(message)
            self.error_code = error_code
            self.details = details

    custom_exception = CustomException(
        "custom error",
        error_code="E001",
        details={"field": "value", "context": "test"},
    )
    handler = ExceptionHandler()

    result = handler.handle(custom_exception)

    assert result["success"] is False
    error = _mapping_value(result, "error")
    assert error["code"] == "INTERNAL_ERROR"


def test_exception_context_default_timestamp_is_current() -> None:
    before = time.time()

    context = ExceptionContext(operation="test_operation")

    assert before <= context.timestamp <= time.time()
