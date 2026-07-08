"""
Path: zservices/facade/service_registry_facade.py
Role: ServiceRegistryFacade - zservices 侧统一服务注册门面（封装主 DI 容器）。
SSOT: zinfra.di.container.Container（主 DI）。

中文说明：提供服务注册门面；底层注册表对象存放在主 DI 容器中（避免多套注册机制并存）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from zinfra.di.bootstrap import get_container
from zinfra.di.container import Container
from zinfra.logging import get_logger
from zservices.interfaces.i_unified_service_registry import (
    ServiceLifecycleState,
    ServiceMetadata,
    ServiceRegistration,
    ServiceType,
)
from zservices.services.unified_service_registry import UnifiedServiceRegistry

logger = get_logger(__name__)

JsonDict = dict[str, object]

_REGISTRY_KEY_PREFIX = "zservices.services.unified_service_registry:"


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None


def _string_list_or_none(value: object) -> list[str] | None:
    if not isinstance(value, list | tuple | set):
        return None
    items = [str(item) for item in value if str(item)]
    return items or None


def _dict_or_none(value: object) -> JsonDict | None:
    if not isinstance(value, dict):
        return None
    payload: JsonDict = {str(key): item for key, item in value.items()}
    return payload or None


class ServiceRegistryFacade:
    """Unified facade (SSOT: zinfra.di.container.Container)."""

    def __init__(self, container: Container | None = None) -> None:
        self._container = container or get_container()

    def _registry_key(self, service_type: ServiceType) -> str:
        return f"{_REGISTRY_KEY_PREFIX}{service_type.value}"

    def _get_or_create_registry(self, service_type: ServiceType) -> UnifiedServiceRegistry:
        key = self._registry_key(service_type)
        if self._container.has(key):
            reg: object = self._container.resolve(key)
            if isinstance(reg, UnifiedServiceRegistry):
                return reg
            raise TypeError(f"global registry key already used: {key} -> {type(reg)}")

        reg = UnifiedServiceRegistry(registry_name=key)
        self._container.register_instance(key, reg, allow_override=True)
        return reg

    def register_data_service(self, service_id: str, service_instance: object, **kwargs: object) -> bool:
        return self.register_service(ServiceType.DATA_SERVICE, service_id, service_instance, **kwargs)

    def register_ui_service(self, service_id: str, service_instance: object, **kwargs: object) -> bool:
        return self.register_service(ServiceType.UI_SERVICE, service_id, service_instance, **kwargs)

    def register_strategy_service(self, service_id: str, service_instance: object, **kwargs: object) -> bool:
        return self.register_service(
            ServiceType.STRATEGY_SERVICE, service_id, service_instance, **kwargs
        )

    def register_background_service(self, service_id: str, service_instance: object, **kwargs: object) -> bool:
        return self.register_service(
            ServiceType.BACKGROUND_SERVICE, service_id, service_instance, **kwargs
        )

    def register_service(
        self,
        service_type: ServiceType,
        service_id: str,
        service_instance: object,
        **kwargs: object,
    ) -> bool:
        reg = self._get_or_create_registry(service_type)

        now = datetime.now()
        metadata = ServiceMetadata(
            service_id=service_id,
            service_type=service_type,
            name=str(kwargs.get("name") or service_id),
            description=_optional_str(kwargs.get("description")),
            version=_optional_str(kwargs.get("version")),
            tags=_string_list_or_none(kwargs.get("tags")),
            created_at=now,
            updated_at=now,
        )
        registration = ServiceRegistration(
            metadata=metadata,
            service_instance=service_instance,
            state=ServiceLifecycleState.INITIALIZING,
            health_check_url=_optional_str(kwargs.get("health_check_url")),
            dependencies=_string_list_or_none(kwargs.get("dependencies")),
            properties=_dict_or_none(kwargs.get("properties")),
        )
        return bool(reg.register_service(registration))

    def unregister_service(self, service_type: ServiceType, service_id: str) -> bool:
        reg = self._get_or_create_registry(service_type)
        return bool(reg.unregister_service(service_id))

    def get_service_by_type(self, service_type: ServiceType, service_id: str) -> object | None:
        reg = self._get_or_create_registry(service_type)
        found = reg.get_service(service_id)
        return None if found is None else found.service_instance

    def get_service(self, service_id: str) -> object | None:
        # Compatibility: search across existing registries when service_type is unknown.
        for service_type in ServiceType:
            key = self._registry_key(service_type)
            if not self._container.has(key):
                continue
            reg: object = self._container.resolve(key)
            if not isinstance(reg, UnifiedServiceRegistry):
                continue
            found = reg.get_service(service_id)
            if found is not None:
                return cast(object, found.service_instance)
        return None

    def list_all_services(self) -> dict[ServiceType, list[ServiceRegistration[Any]]]:
        grouped: dict[ServiceType, list[ServiceRegistration[Any]]] = {}
        for service_type in ServiceType:
            key = self._registry_key(service_type)
            if not self._container.has(key):
                continue
            reg: object = self._container.resolve(key)
            if not isinstance(reg, UnifiedServiceRegistry):
                continue
            grouped[service_type] = list(reg.list_services())
        return grouped

    def health_check_all(self) -> dict[str, bool]:
        result: dict[str, bool] = {}
        for service_type, registrations in self.list_all_services().items():
            reg = self._get_or_create_registry(service_type)
            for item in registrations:
                sid = item.metadata.service_id
                result[f"{service_type.value}:{sid}"] = bool(reg.health_check(sid))
        return result

    def health_check(self) -> JsonDict:
        all_checks = self.health_check_all()
        total = len(all_checks)
        ok = sum(1 for v in all_checks.values() if v)
        status = "healthy" if total == ok else "degraded"
        return {"status": status, "services": total, "healthy": ok, "unhealthy": total - ok}

    def get_service_count(self) -> int:
        return sum(len(v) for v in self.list_all_services().values())

    def clear_all(self) -> bool:
        ok = True
        for service_type in ServiceType:
            key = self._registry_key(service_type)
            if not self._container.has(key):
                continue
            reg: object = self._container.resolve(key)
            if isinstance(reg, UnifiedServiceRegistry):
                ok = bool(reg.clear_all()) and ok
        return ok

    def get_legacy_registry(self) -> JsonDict:
        # Migration-time compatibility: provide observable structure without importing UI layer objects.
        return {"ssot": "zinfra.di.container.Container", "registries": self.list_all_services()}
