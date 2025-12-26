#!/usr/bin/env python3
"""统一服务注册表基础实现

本模块提供了统一服务注册表接口的基础实现, 作为基础设施层的核心组件.
实现了线程安全的服务注册、注销、查询等基本功能.

特性:
1. 线程安全: 使用读写锁保证并发访问安全
2. 类型安全: 支持泛型, 确保类型一致性
3. 生命周期管理: 完整的服务状态跟踪
4. 健康检查: 支持自定义健康检查逻辑
5. 事件通知: 服务状态变更时发送事件
Author: AI Assistant
Date: 2024-12-19
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any

from zinfra.exceptions import ServiceRegistrationError

from ..interfaces.i_unified_service_registry import (
    IUnifiedServiceRegistry,
    ServiceLifecycleState,
    ServiceRegistration,
    ServiceType,
)

logger = logging.getLogger(__name__)


class UnifiedServiceRegistry(IUnifiedServiceRegistry[Any]):
    """统一服务注册表基础实现

    提供线程安全的服务注册表功能, 支持服务的注册、注销、查询和状态管理.
    使用读写锁机制保证并发访问的安全性.
    """

    def __init__(self, registry_name: str = "default"):
        """初始化服务注册表

        Args:
            registry_name: 注册表名称, 用于日志和调试

        """
        self._registry_name = registry_name
        self._services: dict[str, ServiceRegistration[Any]] = {}
        self._lock = threading.RLock()  # 使用可重入锁
        self._health_checkers: dict[str, Callable[[Any], bool]] = {}
        self._event_listeners: list[Callable[[str, str, ServiceLifecycleState], None]] = []

        logger.info(f"初始化服务注册表: {registry_name}")

    def register_service(self, registration: ServiceRegistration[Any]) -> bool:
        """注册服务

        Args:
            registration: 服务注册信息

        Returns:
            bool: 注册是否成功

        Raises:
            ServiceRegistrationError: 服务注册失败时抛出

        """
        service_id = registration.metadata.service_id

        try:
            with self._lock:
                # 检查服务是否已存在
                if service_id in self._services:
                    logger.warning(f"服务 {service_id} 已存在, 将覆盖原有注册信息")

                # 更新注册时间
                registration.metadata.updated_at = datetime.now()
                registration.state = ServiceLifecycleState.READY

                # 注册服务
                self._services[service_id] = registration

                logger.info(
                    f"成功注册服务: {service_id} "
                    f"(类型: {registration.metadata.service_type.value})",
                )

                # 发送事件通知
                self._notify_state_change(service_id, "register", ServiceLifecycleState.READY)

                return True

        except Exception as e:
            logger.error(f"注册服务 {service_id} 失败: {e!s}")
            raise ServiceRegistrationError(
                f"Failed to register service {service_id}: {e!s}",
            ) from e

    def unregister_service(self, service_id: str) -> bool:
        """注销服务

        Args:
            service_id: 服务ID

        Returns:
            bool: 注销是否成功

        """
        try:
            with self._lock:
                if service_id not in self._services:
                    logger.warning(f"尝试注销不存在的服务: {service_id}")
                    return False

                # 更新服务状态为停止
                registration = self._services[service_id]
                registration.state = ServiceLifecycleState.STOPPED

                # 移除服务
                del self._services[service_id]

                # 移除健康检查器
                if service_id in self._health_checkers:
                    del self._health_checkers[service_id]

                logger.info(f"成功注销服务: {service_id}")

                # 发送事件通知
                self._notify_state_change(service_id, "unregister", ServiceLifecycleState.STOPPED)

                return True

        except Exception as e:
            logger.error(f"注销服务 {service_id} 失败: {e!s}")
            return False

    def get_service(self, service_id: str) -> ServiceRegistration[Any] | None:
        """获取服务注册信息

        Args:
            service_id: 服务ID

        Returns:
            Optional[ServiceRegistration[Any]]: 服务注册信息, 不存在时返回None

        """
        with self._lock:
            return self._services.get(service_id)

    def list_services(
        self,
        service_type: ServiceType | None = None,
    ) -> list[ServiceRegistration[Any]]:
        """列出所有服务
        Args:
            service_type: 可选的服务类型过滤条件

        Returns:
            List[ServiceRegistration[Any]]: 服务注册信息列表

        """
        with self._lock:
            services = list(self._services.values())

            if service_type is not None:
                services = [s for s in services if s.metadata.service_type == service_type]

            return services

    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新服务状态
        Args:
            service_id: 服务ID
            state: 新的服务状态
        Returns:
            bool: 更新是否成功
        """
        try:
            with self._lock:
                if service_id not in self._services:
                    logger.warning(f"尝试更新不存在服务的状态: {service_id}")
                    return False

                old_state = self._services[service_id].state
                self._services[service_id].state = state
                self._services[service_id].metadata.updated_at = datetime.now()

                logger.debug(f"服务 {service_id} 状态从 {old_state.value} 更新到 {state.value}")

                # 发送事件通知
                self._notify_state_change(service_id, "state_change", state)

                return True

        except Exception as e:
            logger.error(f"更新服务 {service_id} 状态失败: {e!s}")
            return False

    def health_check(self, service_id: str) -> bool:
        """服务健康检查
        Args:
            service_id: 服务ID

        Returns:
            bool: 服务是否健康

        """
        with self._lock:
            if service_id not in self._services:
                return False

            registration = self._services[service_id]

            # 如果有自定义健康检查器, 使用它
            if service_id in self._health_checkers:
                try:
                    return self._health_checkers[service_id](registration.service_instance)
                except Exception as e:
                    logger.error(f"自定义健康检查失败 {service_id}: {e!s}")
                    return False

            # 默认健康检查: 检查服务状态
            return registration.state in [
                ServiceLifecycleState.READY,
                ServiceLifecycleState.RUNNING,
            ]

    def clear_all(self) -> bool:
        """清空所有服务注册信息

        Returns:
            bool: 操作是否成功

        """
        try:
            with self._lock:
                service_count = len(self._services)
                self._services.clear()
                self._health_checkers.clear()
                logger.info(f"清空了 {service_count} 个服务注册信息")
                return True
        except Exception as e:
            logger.error(f"清空服务注册信息失败: {e!s}")
            return False

    def get_service_count(self) -> int:
        """获取已注册服务数量

        Returns:
            int: 已注册服务数量

        """
        with self._lock:
            return len(self._services)

    def register_health_checker(self, service_id: str, checker: Callable[[Any], bool]) -> bool:
        """注册服务健康检查器

        Args:
            service_id: 服务ID
            checker: 健康检查函数

        Returns:
            bool: 注册是否成功

        """
        try:
            with self._lock:
                if service_id not in self._services:
                    logger.warning(f"尝试为不存在的服务注册健康检查器: {service_id}")
                    return False

                self._health_checkers[service_id] = checker
                logger.info(f"为服务 {service_id} 注册了健康检查器")
                return True
        except Exception as e:
            logger.error(f"注册健康检查器失败 {service_id}: {e!s}")
            return False

    def add_event_listener(
        self,
        listener: Callable[[str, str, ServiceLifecycleState], None],
    ) -> bool:
        """添加事件监听器

        Args:
            listener: 事件监听器函数

        Returns:
            bool: 添加是否成功

        """
        try:
            with self._lock:
                self._event_listeners.append(listener)
                logger.info("添加了事件监听器")
                return True
        except Exception as e:
            logger.error(f"添加事件监听器失败: {e!s}")
            return False

    def remove_event_listener(
        self,
        listener: Callable[[str, str, ServiceLifecycleState], None],
    ) -> bool:
        """移除事件监听器

        Args:
            listener: 事件监听器函数

        Returns:
            bool: 移除是否成功

        """
        try:
            with self._lock:
                if listener in self._event_listeners:
                    self._event_listeners.remove(listener)
                    logger.info("移除了事件监听器")
                    return True
                logger.warning("尝试移除不存在的事件监听器")
                return False
        except Exception as e:
            logger.error(f"移除事件监听器失败: {e!s}")
            return False

    def _notify_state_change(
        self,
        service_id: str,
        event_type: str,
        state: ServiceLifecycleState,
    ) -> None:
        """通知服务状态变更

        Args:
            service_id: 服务ID
            event_type: 事件类型
            state: 服务状态

        """
        try:
            # 创建事件监听器副本以避免在迭代时修改列表
            listeners = self._event_listeners.copy()

            for listener in listeners:
                try:
                    listener(service_id, event_type, state)
                except Exception as e:
                    logger.error(f"事件监听器执行失败: {e!s}")
        except Exception as e:
            logger.error(f"通知状态变更失败: {e!s}")

    def get_stats(self) -> dict[str, Any]:
        """获取注册表统计信息

        Returns:
            dict: 统计信息字典

        """
        with self._lock:
            service_types: dict[str, int] = {}
            for registration in self._services.values():
                service_type = registration.metadata.service_type.value
                service_types[service_type] = service_types.get(service_type, 0) + 1

            return {
                "registry_name": self._registry_name,
                "total_services": len(self._services),
                "service_types": service_types,
                "health_checkers": len(self._health_checkers),
                "event_listeners": len(self._event_listeners),
            }
