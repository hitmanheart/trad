#!/usr/bin/env python3
"""
文件路径: zservices/registry/service_registry_adapters.py
文件名: service_registry_adapters.py
主要功能:
- 适配 `share.interfaces.i_unified_service_registry.IUnifiedServiceRegistry` 的契约；
- 以 `share.types.service_types.ServiceRegistration(factory)` 为 SSOT，提供注册/解析/状态管理；
- 对 legacy registry 做 best-effort 桥接（不引入新业务规则，不静默吞错）。

说明:
- 本模块属于 “share 风格”统一服务注册表（ServiceRegistration 包含 factory/metadata(dict)）。
- `zservices.interfaces.i_unified_service_registry` 是另一套“zservices 风格”契约（ServiceMetadata +
  service_instance/state）。两者不可混用；本模块严格对齐 share 风格契约，避免重复/脑裂。
"""

from __future__ import annotations

import logging
from typing import Any, Generic, TypeVar

from share.exceptions import ServiceRegistrationError
from share.interfaces.i_unified_service_registry import IUnifiedServiceRegistry
from share.types.service_types import ServiceLifecycleState, ServiceRegistration, ServiceType

logger = logging.getLogger(__name__)

T = TypeVar('T')


def _make_key(service_type: ServiceType, name: str | None) -> str:
    return f"{service_type.value}:{name or ''}"


def _service_id_from_registration(registration: ServiceRegistration[Any]) -> str:
    metadata = registration.metadata or {}
    candidate = metadata.get('service_id')
    if candidate is not None:
        return str(candidate)
    return _make_key(registration.service_type, registration.name)


class DataServiceRegistryAdapter(IUnifiedServiceRegistry[T], Generic[T]):
    """share 风格统一服务注册表适配器（factory/metadata(dict)）。"""

    def __init__(self, legacy_registry: Any | None = None):
        self._legacy_registry = legacy_registry
        self._registrations: dict[str, ServiceRegistration[T]] = {}
        self._instances: dict[str, T] = {}
        self._states: dict[str, ServiceLifecycleState] = {}
        logger.info('share 风格 DataServiceRegistryAdapter 初始化完成')

    # --- share.interfaces.i_unified_service_registry 契约实现 ---

    def register(self, registration: ServiceRegistration[T]) -> bool:
        try:
            key = _make_key(registration.service_type, registration.name)
            self._registrations[key] = registration
            self._states[key] = ServiceLifecycleState.REGISTERED
            return True
        except Exception as e:
            raise ServiceRegistrationError(f'Failed to register service: {e!s}') from e

    def unregister(self, service_type: ServiceType, name: str | None = None) -> bool:
        key = _make_key(service_type, name)
        registration = self._registrations.pop(key, None)
        self._instances.pop(key, None)
        self._states.pop(key, None)

        if registration is None:
            return False

        if self._legacy_registry is not None:
            service_id = _service_id_from_registration(registration)
            try:
                if hasattr(self._legacy_registry, 'unregister_service'):
                    self._legacy_registry.unregister_service(service_id)
                elif hasattr(self._legacy_registry, 'unregister'):
                    self._legacy_registry.unregister(service_id)
            except Exception as e:
                raise ServiceRegistrationError(
                    f'Failed to unregister legacy service: {service_id}: {e!s}'
                ) from e

        return True

    def resolve(self, service_type: ServiceType, name: str | None = None) -> T | None:
        key = _make_key(service_type, name)
        registration = self._registrations.get(key)
        if registration is None:
            return None

        if registration.singleton and key in self._instances:
            return self._instances[key]

        try:
            instance = registration.factory()
        except Exception as e:
            self._states[key] = ServiceLifecycleState.ERROR
            raise ServiceRegistrationError(
                f'Failed to create service instance: {service_type.value}:{name}: {e!s}'
            ) from e

        self._states[key] = ServiceLifecycleState.ACTIVE
        if registration.singleton:
            self._instances[key] = instance

        if self._legacy_registry is not None and registration.singleton:
            service_id = _service_id_from_registration(registration)
            try:
                if hasattr(self._legacy_registry, 'register_service'):
                    self._legacy_registry.register_service(service_id, instance)
                elif hasattr(self._legacy_registry, 'register'):
                    self._legacy_registry.register(service_id, instance)
            except Exception as e:
                raise ServiceRegistrationError(
                    f'Failed to register legacy service: {service_id}: {e!s}'
                ) from e

        return instance

    def get_registrations(
        self, service_type: ServiceType | None = None
    ) -> list[ServiceRegistration[T]]:
        registrations = list(self._registrations.values())
        if service_type is None:
            return registrations
        return [r for r in registrations if r.service_type == service_type]

    def get_state(
        self, service_type: ServiceType, name: str | None = None
    ) -> ServiceLifecycleState | None:
        return self._states.get(_make_key(service_type, name))

    def set_state(
        self,
        service_type: ServiceType,
        state: ServiceLifecycleState,
        name: str | None = None,
    ) -> bool:
        key = _make_key(service_type, name)
        if key not in self._registrations:
            return False
        self._states[key] = state
        return True

    def validate_dependencies(self) -> list[str]:
        errors: list[str] = []
        for key, registration in self._registrations.items():
            dependencies = registration.dependencies or {}
            for dep_name, dep_type in dependencies.items():
                dep_key = _make_key(dep_type, dep_name)
                if dep_key not in self._registrations:
                    errors.append(f'{key} missing dependency: {dep_type.value}:{dep_name}')
        return errors

    # --- 兼容 API：避免外部历史调用直接崩（薄委托，不新增规则） ---

    def register_service(self, registration: ServiceRegistration[T]) -> bool:
        return self.register(registration)

    def unregister_service(self, service_id: str) -> bool:
        for _key, registration in list(self._registrations.items()):
            if _service_id_from_registration(registration) == service_id:
                return self.unregister(registration.service_type, registration.name)
        return False
