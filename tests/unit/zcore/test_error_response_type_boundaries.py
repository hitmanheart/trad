"""
文件路径：tests/unit/zcore/test_error_response_type_boundaries.py
文件名：test_error_response_type_boundaries.py
文件职责：保护 zcore.error_response 的错误响应 payload 不退回开放 Any 边界。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_args, get_origin, get_type_hints

from zcore.error_response import (
    ErrorCategory,
    ErrorResponse,
    ErrorResponseBuilder,
    JsonDict,
    create_error_response,
    format_api_error,
)


def _assert_optional_mapping_str_object(annotation: object) -> None:
    args = get_args(annotation)

    assert type(None) in args
    mapping_hint = next(arg for arg in args if arg is not type(None))
    assert get_origin(mapping_hint) is Mapping
    assert get_args(mapping_hint) == (str, object)


def test_error_response_public_annotations_use_json_boundaries() -> None:
    init_hints = get_type_hints(ErrorResponse.__init__)
    to_dict_hints = get_type_hints(ErrorResponse.to_dict)
    builder_hints = get_type_hints(ErrorResponseBuilder.system_error)
    create_hints = get_type_hints(create_error_response)
    format_hints = get_type_hints(format_api_error)

    _assert_optional_mapping_str_object(init_hints["details"])
    _assert_optional_mapping_str_object(builder_hints["details"])
    _assert_optional_mapping_str_object(create_hints["details"])
    assert to_dict_hints["return"] == JsonDict
    assert format_hints["return"] == JsonDict


def test_error_response_payload_preserves_details_and_trace_id() -> None:
    response = ErrorResponse(
        error_code="VAL_001",
        message="bad input",
        category=ErrorCategory.VALIDATION,
        details={"field": "symbol", "count": 2},
        trace_id="trace-1",
        timestamp="2026-07-09T10:38:00",
    )

    payload = response.to_dict()

    assert payload["error"] == {
        "code": "VAL_001",
        "message": "bad input",
        "category": "VALIDATION",
        "details": {"field": "symbol", "count": 2},
        "trace_id": "trace-1",
        "timestamp": "2026-07-09T10:38:00",
    }


def test_format_api_error_removes_stack_trace_by_default() -> None:
    response = ErrorResponse(
        error_code="SYS_001",
        message="boom",
        category=ErrorCategory.SYSTEM,
        details={"stack_trace": "hidden", "operation": "load"},
        trace_id="trace-2",
    )

    payload = format_api_error(response)

    assert payload["http_status"] == 500
    error_payload = payload["error"]
    assert isinstance(error_payload, dict)
    assert error_payload["details"] == {"operation": "load"}
