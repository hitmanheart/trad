"""
文件路径: tests/unit/test_di_public_diagnostics_contract.py
文件名: test_di_public_diagnostics_contract.py
文件职责: 锁定 DI 诊断接口的公开契约，避免外围模块再次直接访问容器私有属性。
"""

from __future__ import annotations

from typing import Any, cast

from zinfra.di.container import Container, LifecycleScope
from zinfra.di.service_bootstrap import ServiceBootstrap
from zinfra.registry.service_registry import ServiceRegistry


class _DemoService:
    def __init__(self) -> None:
        self.initialized = False

    def initialize(self) -> None:
        self.initialized = True


def test_service_bootstrap_registry_info_uses_public_diagnostics() -> None:
    container = cast(Any, Container)()
    container.register(_DemoService, _DemoService, scope=LifecycleScope.SINGLETON)

    bootstrap = ServiceBootstrap(container)
    info = bootstrap.get_service_registry_info()

    assert info["total_registered"] == 1
    assert len(info["services"]) == 1


def test_service_registry_can_initialize_from_container_public_specs() -> None:
    container = cast(Any, Container)()
    service = _DemoService()
    container.register_instance(_DemoService, service)

    registry = cast(Any, ServiceRegistry)()
    registry._container = container
    registry.initialize_services()

    assert service.initialized is True
