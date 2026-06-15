"""AuditService object contract tests."""

# 文件路径：tests/unit/zinfra/test_audit_service_object_contract.py
# 文件名：test_audit_service_object_contract.py
# 文件职责：验证正式 AuditService 开放审计载荷类型收窄后仍保持上下文读写契约。

import inspect

from zinfra.base.audit import AuditService


def test_audit_service_open_payloads_use_object_contract() -> None:
    kwargs_methods = ("log_audit", "log_performance_audit", "log_security_audit", "set_audit_context")

    for method_name in kwargs_methods:
        kwargs_param = inspect.signature(getattr(AuditService, method_name)).parameters["kwargs"]

        assert kwargs_param.kind is inspect.Parameter.VAR_KEYWORD
        assert kwargs_param.annotation is object

    assert inspect.signature(AuditService.log).parameters["level"].annotation is object
    assert inspect.signature(AuditService.get_audit_context).return_annotation == dict[str, object]


def test_audit_service_context_returns_copy() -> None:
    service = AuditService(logger_name="test.audit_service.context")

    service.set_audit_context(strategy="stable", score=0.7)
    context = service.get_audit_context()
    context["strategy"] = "changed"

    assert service.get_audit_context()["strategy"] == "stable"
    assert service.get_audit_context()["score"] == 0.7
