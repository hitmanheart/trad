"""ServiceFactoryAdapter object contract tests."""

# 文件路径：tests/unit/zinfra/test_service_factory_adapter_object_contract.py
# 文件名：test_service_factory_adapter_object_contract.py
# 文件职责：验证服务工厂开放配置与动态返回收窄为 object 后仍保持创建和单例行为。

import inspect

from zinfra.adapters.service_factory_adapter import ServiceFactoryAdapter


class DemoService:
    """Small service class used to verify factory behavior."""

    def __init__(self, host: str = "localhost", retries: int = 0) -> None:
        self.host = host
        self.retries = retries


def test_service_factory_returns_object_contract() -> None:
    create_signature = inspect.signature(ServiceFactoryAdapter.create_service)
    get_signature = inspect.signature(ServiceFactoryAdapter.get_service)

    assert create_signature.return_annotation is object
    assert get_signature.return_annotation is object


def test_service_factory_creates_service_with_merged_config() -> None:
    factory = ServiceFactoryAdapter()
    factory.register_service("demo", DemoService, {"host": "127.0.0.1"})

    service = factory.create_service("demo", {"retries": 3})

    assert isinstance(service, DemoService)
    assert service.host == "127.0.0.1"
    assert service.retries == 3


def test_service_factory_get_service_keeps_singleton_instance() -> None:
    factory = ServiceFactoryAdapter()
    factory.register_service("demo", DemoService)

    first = factory.get_service("demo")
    second = factory.get_service("demo")

    assert first is second
