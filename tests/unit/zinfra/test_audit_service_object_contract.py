"""AuditService object contract tests."""

# 文件路径：tests/unit/zinfra/test_audit_service_object_contract.py
# 文件名：test_audit_service_object_contract.py
# 文件职责：验证正式 AuditService 开放审计载荷类型收窄后仍保持上下文读写契约。

import inspect
from collections.abc import Mapping

from share.types import AuditLevel
from zinfra.base.audit import AuditAction, AuditLogger, AuditService


def test_audit_service_open_payloads_use_object_contract() -> None:
    kwargs_methods = ("log_audit", "log_performance_audit", "log_security_audit", "set_audit_context")

    for method_name in kwargs_methods:
        kwargs_param = inspect.signature(getattr(AuditService, method_name)).parameters["kwargs"]

        assert kwargs_param.kind is inspect.Parameter.VAR_KEYWORD
        assert kwargs_param.annotation is object

    assert inspect.signature(AuditService.log).parameters["level"].annotation is object
    assert inspect.signature(AuditService.get_audit_context).return_annotation == dict[str, object]


def test_audit_logger_open_payloads_use_mapping_contract() -> None:
    mapping_payload_methods = (
        ("log", "details"),
        ("log", "data"),
        ("log_exception", "context"),
        ("log_event", "data"),
        ("log_error", "data"),
        ("log_analysis", "data"),
        ("log_selection", "data"),
        ("error", "data"),
        ("info", "data"),
        ("warning", "data"),
        ("audit_exception", "context"),
    )

    for method_name, param_name in mapping_payload_methods:
        annotation = inspect.signature(getattr(AuditLogger, method_name)).parameters[param_name].annotation
        assert "Mapping[str, object]" in str(annotation)


def test_audit_logger_keeps_legacy_stage_payload_shape() -> None:
    logger = AuditLogger(logger_name="test.audit_logger.object_contract")

    logger.log(stage="stage_a", event="event_a", trace_id="trace-1", data={"score": 0.7})
    record = logger.get_records()[-1].to_dict()
    details = record["details"]

    assert isinstance(details, Mapping)
    assert details["trace_id"] == "trace-1"
    assert details["event"] == "event_a"
    assert details["data"] == {"score": 0.7}


def test_audit_logger_copies_record_details() -> None:
    logger = AuditLogger(logger_name="test.audit_logger.details_copy")
    details = {"strategy": "stable"}

    logger.log(
        action=AuditAction.EXECUTE,
        resource="analysis",
        level=AuditLevel.INFO,
        details=details,
    )
    details["strategy"] = "changed"
    record_details = logger.get_records()[-1].details

    assert record_details["strategy"] == "stable"


def test_audit_service_context_returns_copy() -> None:
    service = AuditService(logger_name="test.audit_service.context")

    service.set_audit_context(strategy="stable", score=0.7)
    context = service.get_audit_context()
    context["strategy"] = "changed"

    assert service.get_audit_context()["strategy"] == "stable"
    assert service.get_audit_context()["score"] == 0.7
