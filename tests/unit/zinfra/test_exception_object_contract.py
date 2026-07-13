"""Exception object contract tests."""

# 文件路径：tests/unit/zinfra/test_exception_object_contract.py
# 文件名：test_exception_object_contract.py
# 文件职责：验证 zinfra 异常基础设施开放载荷类型收窄为 object 后仍保持详情透传。

import inspect
from collections.abc import Mapping

from share.exceptions.core_exceptions import ConfigurationError, InfrastructureError, ValidationError
from zinfra.exception_handlers import ExceptionHandler, exception_handler


def _mapping_value(payload: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = payload[key]
    assert isinstance(value, Mapping)
    return value


def test_exception_details_use_object_contract() -> None:
    assert inspect.signature(InfrastructureError).parameters["details"].annotation == object | None
    assert inspect.signature(ValidationError).parameters["field_value"].annotation is object
    assert inspect.signature(ConfigurationError).parameters["config_value"].annotation is object


def test_exception_handler_fallback_and_details_use_object_contract() -> None:
    assert inspect.signature(ExceptionHandler.create_error_response).parameters["details"].annotation == (
        object | None
    )
    assert inspect.signature(exception_handler).parameters["fallback_value"].annotation is object


def test_exception_details_still_pass_through_response() -> None:
    details = {"symbols": ["SPY"], "threshold": 0.7}
    error = InfrastructureError("bad input", details=details)
    response = ExceptionHandler(enable_traceback=False).create_error_response(
        error.error_code,
        str(error),
        error.details,
        {"stage": "unit"},
    )

    error_payload = _mapping_value(response, "error")
    assert error_payload["details"] is details
    assert error_payload["context"] == {"stage": "unit"}
