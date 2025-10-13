#!/usr/bin/env python3
"""统一服务注册表模块
提供统一的服务注册表实现，作为所有服务注册的核心组件。包括:
1. 统一的服务注册接口实现
2. 服务生命周期管理
3. 服务健康检查和监控
4. 服务发现和查询
5. 服务元数据管理

主要组件:
1. UnifiedServiceRegistry: 统一服务注册表实现
2. ServiceMetadata: 服务元数据模型
3. ServiceHealthChecker: 服务健康检查器

Author: AI Assistant
Date: 2024-12-19
"""

import logging
from datetime import datetime
from typing import Any

from zcore.registry.interfaces import IUnifiedServiceRegistry
from zcore.registry.models import ServiceLifecycleState, ServiceRegistration, ServiceType

from zcore.kernel.exceptions import ServiceRegistrationError

logger = logging.getLogger(__name__)


class UnifiedServiceRegistry(IUnifiedServiceRegistry[Any]):
    """统一服务注册表实现

    提供完整的服务注册、发现、管理功能
    支持服务生命周期管理和健康检查
    """

    def __init__(self, registry_name: str = "default"):
        """初始化统一服务注册表

        Args:
            registry_name: 注册表名称

        """
        self.registry_name = registry_name
        self._services: dict[str, ServiceRegistration[Any]] = {}
        self._service_types: dict[ServiceType, list[str]] = {}
        self._health_check_enabled = True
        self._created_at = datetime.now()
        logger.info(f"统一服务注册表初始化完成: {registry_name}")

    def register_service(self, registration: ServiceRegistration[Any]) -> bool:
        """注册服务

        Args:
            registration: 服务注册信息
        Returns:
            bool: 注册是否成功

        """
        try:
            service_id = registration.metadata.service_id
            service_type = registration.metadata.service_type

            # 检查服务是否已存在
            if service_id in self._services:
                logger.warning(f"服务已存在，将覆盖注册: {service_id}")

            # 注册服务
            self._services[service_id] = registration

            # 更新服务类型索引
            if service_type not in self._service_types:
                self._service_types[service_type] = []

            if service_id not in self._service_types[service_type]:
                self._service_types[service_type].append(service_id)

            # 设置服务状态为已注册
            registration.state = ServiceLifecycleState.REGISTERED
            registration.metadata.updated_at = datetime.now()

            logger.info(f"服务注册成功: {service_id} (类型: {service_type.value})")
            return True

        except Exception as e:
            logger.error(f"服务注册失败 {registration.metadata.service_id}: {e!s}")
            raise ServiceRegistrationError(f"Failed to register service: {e!s}") from e

    def unregister_service(self, service_id: str) -> bool:
        """注销服务

        Args:
            service_id: 服务ID
        Returns:
            bool: 注销是否成功

        """
        try:
            if service_id not in self._services:
                logger.warning(f"尝试注销不存在的服务: {service_id}")
                return False

            registration = self._services[service_id]
            service_type = registration.metadata.service_type

            # 从服务映射中移除
            del self._services[service_id]

            # 从服务类型索引中移除
            if service_type in self._service_types:
                if service_id in self._service_types[service_type]:
                    self._service_types[service_type].remove(service_id)

                # 如果该类型没有服务了，移除类型索引
                if not self._service_types[service_type]:
                    del self._service_types[service_type]

            logger.info(f"服务注销成功: {service_id}")
            return True

        except Exception as e:
            logger.error(f"服务注销失败 {service_id}: {e!s}")
            return False

    def get_service(self, service_id: str) -> ServiceRegistration[Any] | None:
        """获取服务注册信息

        Args:
            service_id: 服务ID
        Returns:
            ServiceRegistration: 服务注册信息，未找到则返回None

        """
        return self._services.get(service_id)

    def list_services(
        self,
        service_type: ServiceType | None = None,
    ) -> list[ServiceRegistration[Any]]:
        """列出服务

        Args:
            service_type: 服务类型过滤，None则返回所有服务
        Returns:
            List[ServiceRegistration]: 服务注册信息列表

        """
        if service_type is None:
            return list(self._services.values())

        # 根据服务类型过滤
        if service_type not in self._service_types:
            return []

        service_ids = self._service_types[service_type]
        return [
            self._services[service_id]
            for service_id in service_ids
            if service_id in self._services
        ]

    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新服务状态

        Args:
            service_id: 服务ID
            state: 新的服务状态
        Returns:
            bool: 更新是否成功

        """
        if service_id not in self._services:
            logger.warning(f"尝试更新不存在服务的状态: {service_id}")
            return False

        try:
            registration = self._services[service_id]
            old_state = registration.state
            registration.state = state
            registration.metadata.updated_at = datetime.now()

            logger.info(f"服务状态更新成功: {service_id} ({old_state.value} -> {state.value})")
            return True

        except Exception as e:
            logger.error(f"服务状态更新失败 {service_id}: {e!s}")
            return False

    def health_check(self, service_id: str) -> bool:
        """服务健康检查

        Args:
            service_id: 服务ID
        Returns:
            bool: 服务是否健康

        """
        if not self._health_check_enabled:
            return True

        if service_id not in self._services:
            return False

        registration = self._services[service_id]

        try:
            # 检查服务状态
            if registration.state not in [
                ServiceLifecycleState.READY,
                ServiceLifecycleState.RUNNING,
            ]:
                return False

            # 如果服务实例有健康检查方法，调用它
            service_instance = registration.service_instance
            if hasattr(service_instance, "health_check"):
                try:
                    return service_instance.health_check()
                except Exception as e:
                    logger.warning(f"服务健康检查方法调用失败 {service_id}: {e!s}")
                    return False

            # 如果服务实例有is_healthy方法，调用它
            if hasattr(service_instance, "is_healthy"):
                try:
                    return service_instance.is_healthy()
                except Exception as e:
                    logger.warning(f"服务健康检查方法调用失败 {service_id}: {e!s}")
                    return False

            # 默认认为服务健康
            return True

        except Exception as e:
            logger.error(f"服务健康检查失败 {service_id}: {e!s}")
            return False

    def clear_all(self) -> bool:
        """清空所有服务注册信息

        Returns:
            bool: 清空是否成功

        """
        try:
            service_count = len(self._services)
            self._services.clear()
            self._service_types.clear()

            logger.info(f"服务注册表已清空，共清理 {service_count} 个服务")
            return True

        except Exception as e:
            logger.error(f"清空服务注册表失败: {e!s}")
            return False

    def get_service_count(self) -> int:
        """获取已注册服务数量

        Returns:
            int: 服务数量

        """
        return len(self._services)

    def get_service_count_by_type(self) -> dict[ServiceType, int]:
        """按类型获取服务数量

        Returns:
            Dict[ServiceType, int]: 服务类型到数量的映射

        """
        return {
            service_type: len(service_ids)
            for service_type, service_ids in self._service_types.items()
        }

    def get_registry_info(self) -> dict[str, Any]:
        """获取注册表信息

        Returns:
            Dict[str, Any]: 注册表信息

        """
        return {
            "registry_name": self.registry_name,
            "created_at": self._created_at.isoformat(),
            "service_count": self.get_service_count(),
            "service_types": list(self._service_types.keys()),
            "service_count_by_type": {
                st.value: count
                for st, count in self.get_service_count_by_type().items()
            },
            "health_check_enabled": self._health_check_enabled,
        }

    def enable_health_check(self, enabled: bool = True) -> None:
        """启用或禁用健康检查

        Args:
            enabled: 是否启用健康检查

        """
        self._health_check_enabled = enabled
        logger.info(f"健康检查已{'启用' if enabled else '禁用'}")

    def get_services_by_state(self, state: ServiceLifecycleState) -> list[ServiceRegistration[Any]]:
        """根据状态获取服务列表

        Args:
            state: 服务状态
        Returns:
            List[ServiceRegistration]: 指定状态的服务列表

        """
        return [
            registration
            for registration in self._services.values()
            if registration.state == state
        ]

    def batch_update_state(
        self,
        service_ids: list[str],
        state: ServiceLifecycleState,
    ) -> dict[str, bool]:
        """批量更新服务状态

        Args:
            service_ids: 服务ID列表
            state: 新的服务状态
        Returns:
            Dict[str, bool]: 服务ID到更新结果的映射

        """
        results = {}
        for service_id in service_ids:
            results[service_id] = self.update_service_state(service_id, state)
        return results

    def batch_health_check(self, service_ids: list[str] | None = None) -> dict[str, bool]:
        """批量健康检查

        Args:
            service_ids: 服务ID列表，None则检查所有服务
        Returns:
            Dict[str, bool]: 服务ID到健康状态的映射

        """
        if service_ids is None:
            service_ids = list(self._services.keys())

        results = {}
        for service_id in service_ids:
            results[service_id] = self.health_check(service_id)

        return results
