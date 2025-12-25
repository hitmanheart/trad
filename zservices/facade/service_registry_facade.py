#!/usr/bin/env python3
"""
服务注册表门面实现
本模块实现了服务注册表门面接口，为应用层提供统一的服务注册表访问入口。
门面模式屏蔽了底层多个服务注册表的复杂性，提供简化的统一接口。

设计特点:
1. 统一接口: 为不同类型的服务提供统一的注册和访问方法
2. 类型路由: 根据服务类型自动路由到对应的注册表
3. 跨服务操作: 支持跨服务类型的批量操作
4. 向后兼容: 保持与现有代码的兼容性
5. 性能优化: 缓存常用查询结果

Author: AI Assistant
Date: 2024-12-19
"""

import logging
from typing import Any

from zinfra.exceptions import ServiceRegistrationError

from ..interfaces.i_unified_service_registry import (
    IServiceRegistryFacade,
    IUnifiedServiceRegistry,
    ServiceMetadata,
    ServiceRegistration,
    ServiceType,
)
from ..services.unified_service_registry import UnifiedServiceRegistry

logger = logging.getLogger(__name__)


class ServiceRegistryFacade(IServiceRegistryFacade):
    """服务注册表门面实现
    为应用层提供统一的服务注册表访问入口，内部管理多个特定类型的服务注册表。
    通过类型路由机制，将不同类型的服务请求分发到对应的注册表。
    """

    def __init__(self):
        """初始化服务注册表门面"""
        self._registries: dict[ServiceType, IUnifiedServiceRegistry] = {}
        self._service_cache: dict[str, ServiceRegistration] = {}
        self._cache_enabled = True

        # 初始化各类型的服务注册表
        self._initialize_registries()

        logger.info("服务注册表门面初始化完成")

    def _initialize_registries(self) -> None:
        """初始化各类型的服务注册表"""
        for service_type in ServiceType:
            registry_name = f"{service_type.value}_registry"
            self._registries[service_type] = UnifiedServiceRegistry(registry_name)
            logger.debug(f"初始化 {service_type.value} 服务注册表")

    def register_data_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册数据服务

        Args:
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        return self._register_service(
            ServiceType.DATA_SERVICE, service_id, service_instance, **kwargs
        )

    def register_ui_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册UI服务

        Args:
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        return self._register_service(
            ServiceType.UI_SERVICE, service_id, service_instance, **kwargs
        )

    def register_strategy_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册策略服务

        Args:
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        return self._register_service(
            ServiceType.STRATEGY_SERVICE, service_id, service_instance, **kwargs
        )

    def register_background_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册后台服务

        Args:
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        return self._register_service(
            ServiceType.BACKGROUND_SERVICE, service_id, service_instance, **kwargs
        )

    def register_adapter_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册适配器服务
        Args:
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        return self._register_service(
            ServiceType.ADAPTER_SERVICE, service_id, service_instance, **kwargs
        )

    def register_orchestration_service(
        self, service_id: str, service_instance: Any, **kwargs
    ) -> bool:
        """注册编排服务

        Args:
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        return self._register_service(
            ServiceType.ORCHESTRATION_SERVICE, service_id, service_instance, **kwargs
        )

    def _register_service(
        self, service_type: ServiceType, service_id: str, service_instance: Any, **kwargs
    ) -> bool:
        """通用服务注册方法

        Args:
            service_type: 服务类型
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        try:
            # 创建服务元数据
            metadata = ServiceMetadata(
                service_id=service_id,
                service_type=service_type,
                name=kwargs.get("name", service_id),
                description=kwargs.get("description"),
                version=kwargs.get("version"),
                tags=kwargs.get("tags"),
            )

            # 创建服务注册信息
            registration = ServiceRegistration(
                metadata=metadata,
                service_instance=service_instance,
                health_check_url=kwargs.get("health_check_url"),
                dependencies=kwargs.get("dependencies"),
                properties=kwargs.get("properties"),
            )

            # 获取对应的注册表并注册服务
            registry = self._registries[service_type]
            success = registry.register_service(registration)

            if success:
                # 更新缓存
                if self._cache_enabled:
                    cache_key = f"{service_type.value}:{service_id}"
                    self._service_cache[cache_key] = registration

                logger.info(f"成功注册 {service_type.value} 服务: {service_id}")

            return success

        except Exception as e:
            logger.error(f"注册 {service_type.value} 服务 {service_id} 失败: {str(e)}")
            raise ServiceRegistrationError(
                f"Failed to register {service_type.value} service {service_id}: {str(e)}"
            ) from e

    def get_service_by_type(self, service_type: ServiceType, service_id: str) -> Any | None:
        """根据类型获取服务实例

        Args:
            service_type: 服务类型
            service_id: 服务ID

        Returns:
            Optional[Any]: 服务实例，不存在时返回None
        """
        try:
            # 先检查缓存
            if self._cache_enabled:
                cache_key = f"{service_type.value}:{service_id}"
                if cache_key in self._service_cache:
                    return self._service_cache[cache_key].service_instance

            # 从注册表获取
            registry = self._registries.get(service_type)
            if registry is None:
                logger.warning(f"不支持的服务类型: {service_type.value}")
                return None

            registration = registry.get_service(service_id)
            if registration is None:
                return None

            # 更新缓存
            if self._cache_enabled:
                cache_key = f"{service_type.value}:{service_id}"
                self._service_cache[cache_key] = registration

            return registration.service_instance

        except Exception as e:
            logger.error(f"获取 {service_type.value} 服务 {service_id} 失败: {str(e)}")
            return None

    def get_service(self, service_id: str) -> Any | None:
        """获取服务实例（跨所有类型搜索）

        Args:
            service_id: 服务ID

        Returns:
            Optional[Any]: 服务实例, 不存在时返回None
        """
        for service_type in ServiceType:
            service = self.get_service_by_type(service_type, service_id)
            if service is not None:
                return service
        return None

    def unregister_service(
        self, service_id: str | ServiceType, service_type: ServiceType | str | None = None
    ) -> bool:
        """注销服务

        Args:
            service_id: 服务ID
            service_type: 可选的服务类型，如果不指定则在所有类型中搜索

        Returns:
            bool: 注销是否成功
        """
        # 兼容调用顺序：unregister_service(ServiceType, "service_id")
        if isinstance(service_id, ServiceType) and isinstance(service_type, str):
            service_id, service_type = service_type, service_id

        success = False

        if service_type is not None:
            # 指定类型的注销
            registry = self._registries.get(service_type)
            if registry is not None:
                success = registry.unregister_service(service_id)
                if success and self._cache_enabled:
                    cache_key = f"{service_type.value}:{service_id}"
                    self._service_cache.pop(cache_key, None)
        else:
            # 在所有类型中搜索并注销
            for stype, registry in self._registries.items():
                if registry.unregister_service(service_id):
                    success = True
                    if self._cache_enabled:
                        cache_key = f"{stype.value}:{service_id}"
                        self._service_cache.pop(cache_key, None)
                    break

        if success:
            logger.info(f"成功注销服务: {service_id}")
        else:
            logger.warning(f"注销服务失败，服务不存在: {service_id}")

        return success

    def list_all_services(self) -> dict[ServiceType, list[ServiceRegistration]]:
        """列出所有类型的服务

        Returns:
            Dict[ServiceType, List[ServiceRegistration]]: 按类型分组的服务列表
        """
        result = {}

        for service_type, registry in self._registries.items():
            services = registry.list_services()
            if services:
                result[service_type] = services

        return result

    def health_check_all(self) -> dict[str, bool]:
        """对所有服务进行健康检查
        Returns:
            Dict[str, bool]: 服务ID到健康状态的映射
        """
        health_status = {}

        for service_type, registry in self._registries.items():
            services = registry.list_services()
            for registration in services:
                service_id = registration.metadata.service_id
                is_healthy = registry.health_check(service_id)
                health_status[f"{service_type.value}:{service_id}"] = is_healthy

        return health_status

    def health_check(self) -> dict[str, bool]:
        """健康检查（兼容 ServiceRegistryManager / 测试期 facade API）。"""
        return self.health_check_all()

    def get_service_count_by_type(self) -> dict[ServiceType, int]:
        """获取各类型服务的数量统计

        Returns:
            Dict[ServiceType, int]: 服务类型到数量的映射
        """
        counts = {}

        for service_type, registry in self._registries.items():
            counts[service_type] = registry.get_service_count()

        return counts

    def clear_cache(self) -> None:
        """清空服务缓存"""
        self._service_cache.clear()
        logger.info("服务缓存已清空")

    def enable_cache(self, enabled: bool = True) -> None:
        """启用或禁用服务缓存
        Args:
            enabled: 是否启用缓存
        """
        self._cache_enabled = enabled
        if not enabled:
            self.clear_cache()
        logger.info(f"服务缓存已{'启用' if enabled else '禁用'}")

    def get_facade_info(self) -> dict[str, Any]:
        """获取门面统计信息

        Returns:
            Dict[str, Any]: 门面统计信息
        """
        registry_info = {}
        total_services = 0

        for service_type, registry in self._registries.items():
            if hasattr(registry, "get_registry_info"):
                registry_info[service_type.value] = registry.get_registry_info()
            else:
                registry_info[service_type.value] = {"total_services": registry.get_service_count()}
            total_services += registry.get_service_count()

        return {
            "total_services": total_services,
            "cache_enabled": self._cache_enabled,
            "cached_services": len(self._service_cache),
            "registries": registry_info,
        }
