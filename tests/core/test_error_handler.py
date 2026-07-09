#!/usr/bin/env python3
"""Error handler compatibility tests against the real implementation."""

from __future__ import annotations

import time

from zcore.error_response import ErrorCategory, ErrorSeverity
from zinfra.exception_handlers import (
    ErrorClassifier,
    ErrorContext,
    ErrorHandler,
    ErrorRecoveryStrategy,
)


def test_error_severity_values_and_members() -> None:
    assert ErrorSeverity.LOW.value == "low"
    assert ErrorSeverity.MEDIUM.value == "medium"
    assert ErrorSeverity.HIGH.value == "high"
    assert ErrorSeverity.CRITICAL.value == "critical"
    assert {item.value for item in ErrorSeverity} >= {"low", "medium", "high", "critical"}


def test_error_category_contract() -> None:
    assert ErrorCategory.VALIDATION.value == "VALIDATION"
    assert ErrorCategory.BUSINESS.value == "BUSINESS"
    assert ErrorCategory.SYSTEM.value == "SYSTEM"
    assert ErrorCategory.NETWORK.value == "NETWORK"


def test_error_context_creation() -> None:
    context = ErrorContext(
        operation="test_operation",
        user_id="test_user",
        timestamp=1234567890.0,
    )

    assert context.operation == "test_operation"
    assert context.user_id == "test_user"
    assert context.timestamp == 1234567890.0


def test_error_classifier_alias_uses_real_classifier() -> None:
    classifier = ErrorClassifier()

    assert classifier.classify(ConnectionError("network")) == "network_error"
    assert classifier.get_severity(ConnectionError("network")) == "high"
    assert classifier.classify(RuntimeError("other")) == "unknown_error"


def test_error_handler_alias_returns_standard_payload() -> None:
    handler = ErrorHandler()

    result = handler.handle(ValueError("test error"), {"operation": "data_processing"})

    assert result["success"] is False
    error_payload = result["error"]
    assert isinstance(error_payload, dict)
    assert error_payload["code"] == "INTERNAL_ERROR"
    assert error_payload["context"] == {"operation": "data_processing"}


def test_error_recovery_strategy_records_attempts() -> None:
    strategy = ErrorRecoveryStrategy()
    error = ConnectionError("network error")

    assert strategy.recover(error, ErrorContext(operation="download")) is True
    assert len(strategy.recovery_attempts) == 1
    assert strategy.recovery_attempts[0]["error"] is error
    assert strategy.recovery_attempts[0]["success"] is True


def test_full_error_handling_flow_uses_real_components() -> None:
    classifier = ErrorClassifier()
    handler = ErrorHandler()
    recovery = ErrorRecoveryStrategy()
    error = ConnectionError("network failure")

    result = {
        "category": classifier.classify(error),
        "handled": handler.handle(error)["success"] is False,
        "recovered": recovery.recover(error),
    }

    assert result == {
        "category": "network_error",
        "handled": True,
        "recovered": True,
    }


def test_error_context_default_timestamp_is_current() -> None:
    before = time.time()

    context = ErrorContext(operation="data_processing")

    assert before <= context.timestamp <= time.time()


def test_error_metadata_can_be_preserved_by_callers() -> None:
    error = ValueError("test error")
    payload = {
        "error_type": type(error).__name__,
        "error_message": str(error),
        "operation": "data_processing",
        "user_id": "user123",
        "handled_at": time.time(),
    }

    assert payload["error_type"] == "ValueError"
    assert payload["error_message"] == "test error"
    assert payload["operation"] == "data_processing"
    assert payload["user_id"] == "user123"
    handled_at = payload["handled_at"]
    assert isinstance(handled_at, float)
    assert handled_at <= time.time()
