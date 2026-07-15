"""文件路径: tests/unit/test_zinfra_adapter_runtime_owners_governance.py
文件名: test_zinfra_adapter_runtime_owners_governance.py
文件职责: 约束当前 zinfra adapters 中仍承担正式接口桥接职责的实现不得被误删或误替换。
"""

from __future__ import annotations

from share.interfaces import IAuditService, IIndicatorCalculator, IMarketEnvJudge
from share.interfaces.i_logger import ILogger
from zinfra.base.audit import AuditService
from zinfra.di.bootstrap import get_container, initialize_services, reset_container
from zinfra.di.container import Container
from zinfra.di.service_bootstrap import ServiceBootstrap
from zinfra.logging.log_config import LoggerService


def test_initialize_services_registers_logger_service_for_ilogger() -> None:
    """完整初始化应注册 Logger 并标记应用容器就绪。"""
    reset_container()

    container = initialize_services()
    resolved = container.resolve(ILogger)

    assert isinstance(resolved, LoggerService)
    assert container.is_application_bootstrapped()
    assert container.resolve(IIndicatorCalculator) is not None
    assert container.is_registered(IMarketEnvJudge)


def test_reset_container_clears_unowned_container_singleton() -> None:
    """reset 不能遗漏尚未写入 bootstrap state 的 Container 单例。"""
    singleton = Container.get_instance()
    singleton.register("reset_probe", lambda: object())

    reset_container()

    reset = get_container()
    assert reset is not singleton
    assert not reset.is_registered("reset_probe")
    assert not reset.is_application_bootstrapped()


def test_complete_bootstrap_is_idempotent_for_resolved_core_singletons() -> None:
    """重复完整 bootstrap 不得替换已解析的核心 singleton。"""
    container = Container()
    bootstrap = ServiceBootstrap(container)
    bootstrap.register_all_services()
    audit_service = container.resolve(IAuditService)
    indicator_calculator = container.resolve(IIndicatorCalculator)

    ServiceBootstrap(container).register_all_services()

    assert container.is_application_bootstrapped()
    assert container.resolve(IAuditService) is audit_service
    assert container.resolve(IIndicatorCalculator) is indicator_calculator
    assert container.is_registered(IMarketEnvJudge)


def test_service_bootstrap_registers_audit_service_for_iaudit_service() -> None:
    """当前 ServiceBootstrap 应把 IAuditService 注册到正式 audit owner。"""
    Container.clear_instance()
    container = Container()

    ServiceBootstrap(container)._register_migrated_services()
    resolved = container.resolve(IAuditService)

    assert isinstance(resolved, AuditService)
