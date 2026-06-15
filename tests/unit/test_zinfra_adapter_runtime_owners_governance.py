"""文件路径: tests/unit/test_zinfra_adapter_runtime_owners_governance.py
文件名: test_zinfra_adapter_runtime_owners_governance.py
文件职责: 约束当前 zinfra adapters 中仍承担正式接口桥接职责的实现不得被误删或误替换。
"""

from __future__ import annotations

from share.interfaces import IAuditService
from share.interfaces.i_logger import ILogger
from zinfra.base.audit import AuditService
from zinfra.di.bootstrap import initialize_services, reset_container
from zinfra.di.container import Container
from zinfra.di.service_bootstrap import ServiceBootstrap
from zinfra.logging.log_config import LoggerService


def test_initialize_services_registers_logger_service_for_ilogger() -> None:
    """当前基础 bootstrap 应把 ILogger 注册到正式 logging owner。"""
    reset_container()

    container = initialize_services()
    resolved = container.resolve(ILogger)

    assert isinstance(resolved, LoggerService)


def test_service_bootstrap_registers_audit_service_for_iaudit_service() -> None:
    """当前 ServiceBootstrap 应把 IAuditService 注册到正式 audit owner。"""
    Container.clear_instance()
    container = Container()

    ServiceBootstrap(container)._register_migrated_services()
    resolved = container.resolve(IAuditService)

    assert isinstance(resolved, AuditService)
