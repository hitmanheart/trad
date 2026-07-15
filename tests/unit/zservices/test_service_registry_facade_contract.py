"""
文件路径：tests/unit/zservices/test_service_registry_facade_contract.py
文件名：test_service_registry_facade_contract.py
文件职责：验证服务注册门面只保存运行时状态，不提供服务实例定位。
"""

from zinfra.di.container import Container
from zservices.facade.service_registry_facade import ServiceRegistryFacade
from zservices.interfaces.i_unified_service_registry import ServiceType


def test_registry_facade_records_metadata_without_service_locator() -> None:
    facade = ServiceRegistryFacade(Container())

    assert facade.register_data_service("catalog", version="1") is True
    registrations = facade.list_all_services()[ServiceType.DATA_SERVICE]

    assert registrations[0].metadata.service_id == "catalog"
    assert not hasattr(registrations[0], "service_instance")
    assert not hasattr(facade, "get_service")
    assert not hasattr(facade, "get_service_by_type")
