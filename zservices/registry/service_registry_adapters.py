#!/usr/bin/env python3
"""服务注册表适配器模块
提供统一的服务注册表适配器，用于:
1. 适配现有的各种服务注册表实现
2. 提供统一的服务注册接口
3. 提供渐进式迁移路径
4. 维护服务生命周期管理的一致性

适配类型:
1. DataServiceRegistryAdapter: 适配现有数据服务注册表
2. UIServiceRegistryAdapter: 适配现有UI服务注册表
3. StrategyRegistryAdapter: 适配现有策略注册表
4. LegacyServiceRegistryAdapter: 适配遗留服务注册表

注意：这些不完全是适配器，而是服务架构统一的重要组件。

Author: AI Assistant
Date: 2024-12-19
"""

import logging
from typing import Any

from share.exceptions import ServiceRegistrationError
from share.interfaces import IUnifiedServiceRegistry

# 导入非泛型枚举
from share.types import ServiceLifecycleState, ServiceType

# 导入泛型版本的ServiceRegistration
from share.types.service_types import ServiceRegistration

logger = logging.getLogger(__name__)


class DataServiceRegistryAdapter(IUnifiedServiceRegistry[Any]):
    """数据服务注册表适配器

    适配现有DataServiceRegistry到统一接口
    保持与现有数据服务的兼容性
    """

    def __init__(self, legacy_registry=None):
        """初始化适配器

        Args:
            legacy_registry: 现有的数据服务注册表实例

        """
        self._legacy_registry = legacy_registry
        self._service_mappings: dict[str, ServiceRegistration[Any]] = {}
        logger.info("数据服务注册表适配器初始化完成")

    def register_service(self, registration: ServiceRegistration[Any]) -> bool:
        """注册服务

        Args:
            registration: 服务注册信息
        Returns:
            bool: 注册是否成功

        """
        try:
            service_id = registration.metadata.service_id
            # 如果存在旧注册表,同时注册到旧注册表
            if self._legacy_registry is not None:
                if hasattr(self._legacy_registry, "register_service"):
                    self._legacy_registry.register_service(
                        service_id,
                        registration.service_instance,
                    )
                elif hasattr(self._legacy_registry, "register"):
                    self._legacy_registry.register(service_id, registration.service_instance)

            # 存储到适配器映射中
            self._service_mappings[service_id] = registration
            logger.info(f"数据服务注册成功: {service_id}")
            return True
        except Exception as e:
            logger.error(f"数据服务注册失败 {registration.metadata.service_id}: {e!s}")
            raise ServiceRegistrationError(f"Failed to register data service: {e!s}") from e

    def unregister_service(self, service_id: str) -> bool:
        """注销服务"""
        try:
            # 从旧注册表注销
            if self._legacy_registry is not None:
                if hasattr(self._legacy_registry, "unregister_service"):
                    self._legacy_registry.unregister_service(service_id)
                elif hasattr(self._legacy_registry, "unregister"):
                    self._legacy_registry.unregister(service_id)

            # 从适配器映射中移除
            if service_id in self._service_mappings:
                del self._service_mappings[service_id]
                logger.info(f"数据服务注销成功: {service_id}")
                return True
            return False
        except Exception as e:
            logger.error(f"数据服务注销失败 {service_id}: {e!s}")
            return False

    def get_service(self, service_id: str) -> ServiceRegistration[Any] | None:
        """获取服务注册信息"""
        return self._service_mappings.get(service_id)

    def list_services(
        self,
        service_type: ServiceType | None = None,
    ) -> list[ServiceRegistration[Any]]:
        """列出服务"""
        services = list(self._service_mappings.values())
        if service_type is not None:
            services = [s for s in services if s.metadata.service_type == service_type]
        return services

    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新服务状态"""
        if service_id in self._service_mappings:
            self._service_mappings[service_id].state = state
            return True
        return False

    def health_check(self, service_id: str) -> bool:
        """服务健康检查"""
        if service_id not in self._service_mappings:
            return False
        registration = self._service_mappings[service_id]

        # 检查旧注册表的健康状态
        if self._legacy_registry is not None:
            if hasattr(self._legacy_registry, "health_check"):
                return self._legacy_registry.health_check(service_id)
            if hasattr(self._legacy_registry, "is_service_healthy"):
                return self._legacy_registry.is_service_healthy(service_id)

        # 默认检查服务状态
        return registration.state in [ServiceLifecycleState.READY, ServiceLifecycleState.RUNNING]

    def clear_all(self) -> bool:
        """清空服务注册信息"""
        try:
            if self._legacy_registry is not None and hasattr(self._legacy_registry, "clear_all"):
                self._legacy_registry.clear_all()
            self._service_mappings.clear()
            logger.info("数据服务注册表已清空")
            return True
        except Exception as e:
            logger.error(f"清空数据服务注册表失败: {e!s}")
            return False

    def get_service_count(self) -> int:
        """获取已注册服务数量"""
        return len(self._service_mappings)
