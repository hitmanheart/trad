"""
Path: zservices/facade/service_registry_facade.py
Role: ServiceRegistryFacade used by zservices.services.service_registry_manager.
SSOT: share.di.get_global_registry().

中文说明：提供服务注册门面；底层注册表对象从 share 层获取（避免 zservices 反向依赖 zui）。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from share.di.service_registry import ServiceNotFoundError, ServiceRegistry, get_global_registry
from zservices.interfaces.i_unified_service_registry import (
    ServiceLifecycleState,
    ServiceMetadata,
    ServiceRegistration,
    ServiceType,
)
from zservices.services.unified_service_registry import UnifiedServiceRegistry

logger = logging.getLogger(__name__)

_REGISTRY_KEY_PREFIX = "zservices.services.unified_service_registry:"


class ServiceRegistryFacade:
    """Unified facade (SSOT: share.di global registry)."""

    def __init__(self) -> None:
        self._global_registry: ServiceRegistry = get_global_registry()

    def _registry_key(self, service_type: ServiceType) -> str:
        return f"{_REGISTRY_KEY_PREFIX}{service_type.value}"

    def _get_or_create_registry(self, service_type: ServiceType) -> UnifiedServiceRegistry:
        key = self._registry_key(service_type)
        if self._global_registry.has_service(key):
            reg = self._global_registry.get_service(key)
            if isinstance(reg, UnifiedServiceRegistry):
                return reg
            raise TypeError(f"global registry key already used: {key} -> {type(reg)}")

        reg = UnifiedServiceRegistry(registry_name=key)
        self._global_registry.register_service(key, reg, singleton=True)
        return reg

    def register_data_service(self, service_id: str, service_instance: Any, **kwargs: Any) -> bool:
        return self.register_service(ServiceType.DATA_SERVICE, service_id, service_instance, **kwargs)

    def register_ui_service(self, service_id: str, service_instance: Any, **kwargs: Any) -> bool:
        return self.register_service(ServiceType.UI_SERVICE, service_id, service_instance, **kwargs)

    def register_strategy_service(self, service_id: str, service_instance: Any, **kwargs: Any) -> bool:
        return self.register_service(
            ServiceType.STRATEGY_SERVICE, service_id, service_instance, **kwargs
        )

    def register_background_service(self, service_id: str, service_instance: Any, **kwargs: Any) -> bool:
        return self.register_service(
            ServiceType.BACKGROUND_SERVICE, service_id, service_instance, **kwargs
        )

    def register_service(
        self,
        service_type: ServiceType,
        service_id: str,
        service_instance: Any,
        **kwargs: Any,
    ) -> bool:
        reg = self._get_or_create_registry(service_type)

        now = datetime.now()
        metadata = ServiceMetadata(
            service_id=service_id,
            service_type=service_type,
            name=str(kwargs.get("name") or service_id),
            description=kwargs.get("description"),
            version=kwargs.get("version"),
            tags=list(kwargs.get("tags") or []) or None,
            created_at=now,
            updated_at=now,
        )
        registration = ServiceRegistration(
            metadata=metadata,
            service_instance=service_instance,
            state=ServiceLifecycleState.INITIALIZING,
            health_check_url=kwargs.get("health_check_url"),
            dependencies=list(kwargs.get("dependencies") or []) or None,
            properties=dict(kwargs.get("properties") or {}) or None,
        )
        return bool(reg.register_service(registration))

    def unregister_service(self, service_type: ServiceType, service_id: str) -> bool:
        reg = self._get_or_create_registry(service_type)
        return bool(reg.unregister_service(service_id))

    def get_service_by_type(self, service_type: ServiceType, service_id: str) -> Any | None:
        reg = self._get_or_create_registry(service_type)
        found = reg.get_service(service_id)
        return None if found is None else found.service_instance

    def get_service(self, service_id: str) -> Any | None:
        # Compatibility: search across existing registries when service_type is unknown.
        for service_type in ServiceType:
            key = self._registry_key(service_type)
            try:
                reg = self._global_registry.get_service(key)
            except ServiceNotFoundError:
                continue
            if not isinstance(reg, UnifiedServiceRegistry):
                continue
            found = reg.get_service(service_id)
            if found is not None:
                return found.service_instance
        return None

    def list_all_services(self) -> dict[ServiceType, list[ServiceRegistration[Any]]]:
        grouped: dict[ServiceType, list[ServiceRegistration[Any]]] = {}
        for service_type in ServiceType:
            key = self._registry_key(service_type)
            try:
                reg = self._global_registry.get_service(key)
            except ServiceNotFoundError:
                continue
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

    def health_check(self) -> dict[str, Any]:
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
            try:
                reg = self._global_registry.get_service(key)
            except ServiceNotFoundError:
                continue
            if isinstance(reg, UnifiedServiceRegistry):
                ok = bool(reg.clear_all()) and ok
        return ok

    def get_legacy_registry(self) -> dict[str, Any]:
        # Migration-time compatibility: provide observable structure without importing UI layer objects.
        return {"ssot": "share.di.get_global_registry", "registries": self.list_all_services()}
