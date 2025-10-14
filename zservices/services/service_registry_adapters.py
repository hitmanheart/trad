#!/usr/bin/env python3
"""
服务注册表适配器
提供现有服务注册表到统一接口的适配器实现
支持数据服务、UI服务等多种服务类型的统一管理
"""

import logging
from datetime import datetime
from typing import Any

from zservices.interfaces.i_unified_service_registry import (
    IUnifiedServiceRegistry,
    ServiceLifecycleState,
    ServiceRegistration,
    ServiceType,
)


# 创建一个简单的ServiceRegistrationError异常类
class ServiceRegistrationError(Exception):
    """服务注册错误异常"""

    pass


logger = logging.getLogger(__name__)


class DataServiceRegistryAdapter(IUnifiedServiceRegistry[Any]):
    """数据服务注册表适配器
    适配现有的DataServiceRegistry到统一接口。
    保持与现有数据服务代码的兼容性。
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

            # 如果有遗留注册表，同时注册到遗留注册表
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
            # 从遗留注册表注销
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
        """列出所有服务"""
        services = list(self._service_mappings.values())

        if service_type is not None:
            services = [s for s in services if s.metadata.service_type == service_type]

        return services

    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新服务状态"""
        if service_id in self._service_mappings:
            self._service_mappings[service_id].state = state
            self._service_mappings[service_id].metadata.updated_at = datetime.now()
            return True
        return False

    def health_check(self, service_id: str) -> bool:
        """服务健康检查"""
        if service_id not in self._service_mappings:
            return False

        registration = self._service_mappings[service_id]

        # 检查遗留注册表的健康状态
        if self._legacy_registry is not None:
            if hasattr(self._legacy_registry, "health_check"):
                return self._legacy_registry.health_check(service_id)
            if hasattr(self._legacy_registry, "is_service_healthy"):
                return self._legacy_registry.is_service_healthy(service_id)

        # 默认检查服务状态
        # 使用getattr安全访问枚举值
        ready_state = getattr(ServiceLifecycleState, "READY", None)
        running_state = getattr(ServiceLifecycleState, "RUNNING", None)

        if ready_state is not None and running_state is not None:
            return registration.state in [ready_state, running_state]
        # 如果无法访问枚举值，返回默认值
        return True

    def clear_all(self) -> bool:
        """清空所有服务注册信息"""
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


class UIServiceRegistryAdapter(IUnifiedServiceRegistry[Any]):
    """UI服务注册表适配器
    适配现有的UI服务注册表到统一接口。
    """

    def __init__(self, legacy_ui_registry=None):
        """初始化适配器
        Args:
            legacy_ui_registry: 现有的UI服务注册表实例
        """
        self._legacy_ui_registry = legacy_ui_registry
        self._service_mappings: dict[str, ServiceRegistration[Any]] = {}

        logger.info("UI服务注册表适配器初始化完成")

    def register_service(self, registration: ServiceRegistration[Any]) -> bool:
        """注册UI服务"""
        try:
            service_id = registration.metadata.service_id

            # 适配到遗留UI注册表
            if self._legacy_ui_registry is not None:
                if hasattr(self._legacy_ui_registry, "register_service"):
                    self._legacy_ui_registry.register_service(
                        service_id,
                        registration.service_instance,
                    )
                elif hasattr(self._legacy_ui_registry, "register"):
                    self._legacy_ui_registry.register(service_id, registration.service_instance)

            self._service_mappings[service_id] = registration

            logger.info(f"UI服务注册成功: {service_id}")
            return True

        except Exception as e:
            logger.error(f"UI服务注册失败 {registration.metadata.service_id}: {e!s}")
            raise ServiceRegistrationError(f"Failed to register UI service: {e!s}") from e

    def unregister_service(self, service_id: str) -> bool:
        """注销UI服务"""
        try:
            if self._legacy_ui_registry is not None:
                if hasattr(self._legacy_ui_registry, "unregister_service"):
                    self._legacy_ui_registry.unregister_service(service_id)
                elif hasattr(self._legacy_ui_registry, "unregister"):
                    self._legacy_ui_registry.unregister(service_id)

            if service_id in self._service_mappings:
                del self._service_mappings[service_id]
                logger.info(f"UI服务注销成功: {service_id}")
                return True

            return False

        except Exception as e:
            logger.error(f"UI服务注销失败 {service_id}: {e!s}")
            return False

    def get_service(self, service_id: str) -> ServiceRegistration[Any] | None:
        """获取UI服务注册信息"""
        return self._service_mappings.get(service_id)

    def list_services(
        self,
        service_type: ServiceType | None = None,
    ) -> list[ServiceRegistration[Any]]:
        """列出所有UI服务"""
        services = list(self._service_mappings.values())

        if service_type is not None:
            services = [s for s in services if s.metadata.service_type == service_type]

        return services

    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新UI服务状态"""
        if service_id in self._service_mappings:
            self._service_mappings[service_id].state = state
            self._service_mappings[service_id].metadata.updated_at = datetime.now()
            return True
        return False

    def health_check(self, service_id: str) -> bool:
        """UI服务健康检查"""
        if service_id not in self._service_mappings:
            return False

        registration = self._service_mappings[service_id]

        # 检查遗留UI注册表的健康状态
        if self._legacy_ui_registry is not None:
            if hasattr(self._legacy_ui_registry, "health_check"):
                return self._legacy_ui_registry.health_check(service_id)
            if hasattr(self._legacy_ui_registry, "is_service_available"):
                return self._legacy_ui_registry.is_service_available(service_id)

        # 默认检查服务状态
        # 使用getattr安全访问枚举值
        ready_state = getattr(ServiceLifecycleState, "READY", None)
        running_state = getattr(ServiceLifecycleState, "RUNNING", None)

        if ready_state is not None and running_state is not None:
            return registration.state in [ready_state, running_state]
        # 如果无法访问枚举值，返回默认值
        return True

    def clear_all(self) -> bool:
        """清空所有UI服务注册信息"""
        try:
            if self._legacy_ui_registry is not None and hasattr(
                self._legacy_ui_registry,
                "clear_all",
            ):
                self._legacy_ui_registry.clear_all()

            self._service_mappings.clear()
            logger.info("UI服务注册表已清空")
            return True

        except Exception as e:
            logger.error(f"清空UI服务注册表失败: {e!s}")
            return False

    def get_service_count(self) -> int:
        """获取已注册UI服务数量"""
        return len(self._service_mappings)


class StrategyRegistryAdapter(IUnifiedServiceRegistry[Any]):
    """策略注册表适配器
    适配现有的策略注册表到统一接口.
    """

    def __init__(self, legacy_strategy_registry=None):
        """初始化适配器
        Args:
            legacy_strategy_registry: 现有的策略注册表实例
        """
        self._legacy_strategy_registry = legacy_strategy_registry
        self._service_mappings: dict[str, ServiceRegistration[Any]] = {}

        logger.info("策略注册表适配器初始化完成")

    def register_service(self, registration: ServiceRegistration[Any]) -> bool:
        """注册策略服务"""
        try:
            service_id = registration.metadata.service_id

            # 适配到遗留策略注册表
            if self._legacy_strategy_registry is not None:
                if hasattr(self._legacy_strategy_registry, "register_strategy"):
                    self._legacy_strategy_registry.register_strategy(
                        service_id,
                        registration.service_instance,
                    )
                elif hasattr(self._legacy_strategy_registry, "register"):
                    self._legacy_strategy_registry.register(
                        service_id,
                        registration.service_instance,
                    )

            self._service_mappings[service_id] = registration

            logger.info(f"策略服务注册成功: {service_id}")
            return True

        except Exception as e:
            logger.error(f"策略服务注册失败 {registration.metadata.service_id}: {e!s}")
            raise ServiceRegistrationError(f"Failed to register strategy service: {e!s}") from e

    def unregister_service(self, service_id: str) -> bool:
        """注销策略服务"""
        try:
            if self._legacy_strategy_registry is not None:
                if hasattr(self._legacy_strategy_registry, "unregister_strategy"):
                    self._legacy_strategy_registry.unregister_strategy(service_id)
                elif hasattr(self._legacy_strategy_registry, "unregister"):
                    self._legacy_strategy_registry.unregister(service_id)

            if service_id in self._service_mappings:
                del self._service_mappings[service_id]
                logger.info(f"策略服务注销成功: {service_id}")
                return True

            return False

        except Exception as e:
            logger.error(f"策略服务注销失败 {service_id}: {e!s}")
            return False

    def get_service(self, service_id: str) -> ServiceRegistration[Any] | None:
        """获取策略服务注册信息"""
        return self._service_mappings.get(service_id)

    def list_services(
        self,
        service_type: ServiceType | None = None,
    ) -> list[ServiceRegistration[Any]]:
        """列出所有策略服务"""
        services = list(self._service_mappings.values())

        if service_type is not None:
            services = [s for s in services if s.metadata.service_type == service_type]

        return services

    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新策略服务状态"""
        if service_id in self._service_mappings:
            self._service_mappings[service_id].state = state
            self._service_mappings[service_id].metadata.updated_at = datetime.now()
            return True
        return False

    def health_check(self, service_id: str) -> bool:
        """策略服务健康检查"""
        if service_id not in self._service_mappings:
            return False

        registration = self._service_mappings[service_id]

        # 检查遗留策略注册表的健康状态
        if self._legacy_strategy_registry is not None:
            if hasattr(self._legacy_strategy_registry, "is_strategy_active"):
                return self._legacy_strategy_registry.is_strategy_active(service_id)
            if hasattr(self._legacy_strategy_registry, "health_check"):
                return self._legacy_strategy_registry.health_check(service_id)

        # 默认检查服务状态
        # 使用getattr安全访问枚举值
        ready_state = getattr(ServiceLifecycleState, "READY", None)
        running_state = getattr(ServiceLifecycleState, "RUNNING", None)

        if ready_state is not None and running_state is not None:
            return registration.state in [ready_state, running_state]
        # 如果无法访问枚举值，返回默认值
        return True

    def clear_all(self) -> bool:
        """清空所有策略服务注册信息"""
        try:
            if self._legacy_strategy_registry is not None and hasattr(
                self._legacy_strategy_registry,
                "clear_all",
            ):
                self._legacy_strategy_registry.clear_all()

            self._service_mappings.clear()
            logger.info("策略服务注册表已清空")
            return True

        except Exception as e:
            logger.error(f"清空策略服务注册表失败: {e!s}")
            return False

    def get_service_count(self) -> int:
        """获取已注册策略服务数量"""
        return len(self._service_mappings)


class LegacyServiceRegistryAdapter(IUnifiedServiceRegistry[Any]):
    """遗留服务注册表适配器
    通用的遗留服务注册表适配器。可以适配任何现有的服务注册表实现.
    """

    def __init__(
        self,
        legacy_registry=None,
        service_type: ServiceType = ServiceType.ADAPTER_SERVICE,
    ):
        """初始化适配器
        Args:
            legacy_registry: 遗留服务注册表实例
            service_type: 默认服务类型
        """
        self._legacy_registry = legacy_registry
        self._default_service_type = service_type
        self._service_mappings: dict[str, ServiceRegistration[Any]] = {}

        logger.info(f"遗留服务注册表适配器初始化完成 (类型: {service_type.value})")

    def register_service(self, registration: ServiceRegistration[Any]) -> bool:
        """注册服务到遗留注册表"""
        try:
            service_id = registration.metadata.service_id

            # 尝试多种可能的注册方法
            if self._legacy_registry is not None:
                registration_methods = ["register_service", "register", "add_service", "add"]

                registered = False
                for method_name in registration_methods:
                    if hasattr(self._legacy_registry, method_name):
                        method = getattr(self._legacy_registry, method_name)
                        try:
                            method(service_id, registration.service_instance)
                            registered = True
                            break
                        except Exception as e:
                            logger.debug(f"尝试使用 {method_name} 注册失败: {e!s}")
                            continue

                if not registered:
                    logger.warning(f"无法找到合适的注册方法, 仅在适配器中注册: {service_id}")

            self._service_mappings[service_id] = registration

            logger.info(f"遗留服务注册成功: {service_id}")
            return True

        except Exception as e:
            logger.error(f"遗留服务注册失败 {registration.metadata.service_id}: {e!s}")
            raise ServiceRegistrationError(f"Failed to register legacy service: {e!s}") from e

    def unregister_service(self, service_id: str) -> bool:
        """从遗留注册表注销服务"""
        try:
            # 尝试多种可能的注销方法
            if self._legacy_registry is not None:
                unregister_methods = [
                    "unregister_service",
                    "unregister",
                    "remove_service",
                    "remove",
                ]

                for method_name in unregister_methods:
                    if hasattr(self._legacy_registry, method_name):
                        method = getattr(self._legacy_registry, method_name)
                        try:
                            method(service_id)
                            break
                        except Exception as e:
                            logger.debug(f"尝试使用 {method_name} 注销失败: {e!s}")
                            continue

            if service_id in self._service_mappings:
                del self._service_mappings[service_id]
                logger.info(f"遗留服务注销成功: {service_id}")
                return True

            return False

        except Exception as e:
            logger.error(f"遗留服务注销失败 {service_id}: {e!s}")
            return False

    def get_service(self, service_id: str) -> ServiceRegistration[Any] | None:
        """获取遗留服务注册信息"""
        return self._service_mappings.get(service_id)

    def list_services(
        self,
        service_type: ServiceType | None = None,
    ) -> list[ServiceRegistration[Any]]:
        """列出所有遗留服务"""
        services = list(self._service_mappings.values())

        if service_type is not None:
            services = [s for s in services if s.metadata.service_type == service_type]

        return services

    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新遗留服务状态"""
        if service_id in self._service_mappings:
            self._service_mappings[service_id].state = state
            self._service_mappings[service_id].metadata.updated_at = datetime.now()
            return True
        return False

    def health_check(self, service_id: str) -> bool:
        """遗留服务健康检查"""
        if service_id not in self._service_mappings:
            return False

        registration = self._service_mappings[service_id]

        # 尝试调用遗留注册表的健康检查方法
        if self._legacy_registry is not None:
            health_check_methods = [
                "health_check",
                "is_service_healthy",
                "is_service_available",
                "check_service",
            ]

            for method_name in health_check_methods:
                if hasattr(self._legacy_registry, method_name):
                    method = getattr(self._legacy_registry, method_name)
                    try:
                        return method(service_id)
                    except Exception as e:
                        logger.debug(f"健康检查方法 {method_name} 执行失败: {e!s}")
                        continue

        # 默认检查服务状态
        # 使用getattr安全访问枚举值
        ready_state = getattr(ServiceLifecycleState, "READY", None)
        running_state = getattr(ServiceLifecycleState, "RUNNING", None)

        if ready_state is not None and running_state is not None:
            return registration.state in [ready_state, running_state]
        # 如果无法访问枚举值，返回默认值
        return True

    def clear_all(self) -> bool:
        """清空所有遗留服务注册信息"""
        try:
            if self._legacy_registry is not None:
                clear_methods = ["clear_all", "clear", "reset"]

                for method_name in clear_methods:
                    if hasattr(self._legacy_registry, method_name):
                        method = getattr(self._legacy_registry, method_name)
                        try:
                            method()
                            break
                        except Exception as e:
                            logger.debug(f"清空方法 {method_name} 执行失败: {e!s}")
                            continue

            self._service_mappings.clear()
            logger.info("遗留服务注册表已清空")
            return True

        except Exception as e:
            logger.error(f"清空遗留服务注册表失败: {e!s}")
            return False

    def get_service_count(self) -> int:
        """获取已注册遗留服务数量"""
        return len(self._service_mappings)
