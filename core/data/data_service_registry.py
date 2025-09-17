#!/usr/bin/env python3
"""
数据服务注册表实现

提供服务注册、发现、生命周期管理的具体实现。
支持依赖注入、健康检查、服务优先级等高级特性。
"""

import logging
import time

from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Type, Union

from core.interfaces import IDataService, IDataServiceRegistry, ServiceLifecycleState, ServiceRegistrationInfo
from trad_data.data_type_definitions import DataType


class DataServiceRegistry(IDataServiceRegistry):
    """数据服务注册表实现

    提供完整的服务注册、发现、生命周期管理功能。
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self._services: Dict[str, ServiceRegistrationInfo] = {}
        self._services_by_type: Dict[str, List[str]] = defaultdict(list)
        self._services_by_data_type: Dict[DataType, List[str]] = defaultdict(list)
        self._dependency_graph: Dict[str, List[str]] = {}
        self._reverse_dependency_graph: Dict[str, List[str]] = defaultdict(list)

        self.logger.info("数据服务注册表初始化完成")

    def register_service(
        self,
        service_id: str,
        service_type: str,
        data_types: List[DataType],
        service_factory: Union[Type, Callable],
        config: Optional[Dict[str, Any]] = None,
        dependencies: Optional[List[str]] = None,
        priority: int = 0,
    ) -> bool:
        """注册服务"""
        try:
            if service_id in self._services:
                self.logger.warning(f"服务 {service_id} 已存在，将覆盖注册")
                self._cleanup_service_references(service_id)

            # 创建服务注册信息
            registration_info = ServiceRegistrationInfo(
                service_id=service_id,
                service_type=service_type,
                data_types=data_types,
                service_factory=service_factory,
                config=config,
                dependencies=dependencies,
                priority=priority,
            )
            registration_info.registration_time = time.time()

            # 存储服务信息
            self._services[service_id] = registration_info

            # 更新索引
            self._services_by_type[service_type].append(service_id)
            for data_type in data_types:
                self._services_by_data_type[data_type].append(service_id)

            # 更新依赖图
            if dependencies:
                self._dependency_graph[service_id] = dependencies.copy()
                for dep in dependencies:
                    self._reverse_dependency_graph[dep].append(service_id)

            # 按优先级排序
            self._services_by_type[service_type].sort(key=lambda sid: self._services[sid].priority, reverse=True)

            for data_type in data_types:
                self._services_by_data_type[data_type].sort(key=lambda sid: self._services[sid].priority, reverse=True)

            self.logger.info(f"服务 {service_id} ({service_type}) 注册成功")
            return True

        except Exception as e:
            self.logger.error(f"注册服务 {service_id} 失败: {e}")
            return False

    def unregister_service(self, service_id: str) -> bool:
        """注销服务"""
        try:
            if service_id not in self._services:
                self.logger.warning(f"服务 {service_id} 不存在")
                return False

            registration_info = self._services[service_id]

            # 检查是否有其他服务依赖此服务
            dependents = self._reverse_dependency_graph.get(service_id, [])
            if dependents:
                self.logger.error(f"无法注销服务 {service_id}，存在依赖服务: {dependents}")
                return False

            # 关闭服务实例
            if registration_info.instance:
                try:
                    if hasattr(registration_info.instance, "shutdown"):
                        registration_info.instance.shutdown()
                except Exception as e:
                    self.logger.warning(f"关闭服务实例 {service_id} 时出错: {e}")

            # 清理引用
            self._cleanup_service_references(service_id)

            # 删除服务
            del self._services[service_id]

            self.logger.info(f"服务 {service_id} 注销成功")
            return True

        except Exception as e:
            self.logger.error(f"注销服务 {service_id} 失败: {e}")
            return False

    def get_service(
        self, service_type: str, data_type: Optional[DataType] = None, service_id: Optional[str] = None
    ) -> Optional[IDataService]:
        """获取服务实例"""
        try:
            if service_id:
                # 获取特定服务
                if service_id not in self._services:
                    return None
                return self._get_or_create_service_instance(service_id)

            # 根据类型和数据类型查找服务
            candidate_services = []

            if data_type:
                # 优先从支持特定数据类型的服务中查找
                for sid in self._services_by_data_type.get(data_type, []):
                    if self._services[sid].service_type == service_type:
                        candidate_services.append(sid)

            if not candidate_services:
                # 从所有该类型的服务中查找
                candidate_services = self._services_by_type.get(service_type, [])

            # 返回优先级最高的健康服务
            for service_id in candidate_services:
                instance = self._get_or_create_service_instance(service_id)
                if instance and instance.is_healthy():
                    return instance

            return None

        except Exception as e:
            self.logger.error(f"获取服务失败 (type={service_type}, data_type={data_type}): {e}")
            return None

    def get_services(self, service_type: str, data_type: Optional[DataType] = None) -> List[IDataService]:
        """获取多个服务实例"""
        try:
            services = []
            candidate_services = []

            if data_type:
                # 从支持特定数据类型的服务中查找
                for sid in self._services_by_data_type.get(data_type, []):
                    if self._services[sid].service_type == service_type:
                        candidate_services.append(sid)
            else:
                # 获取所有该类型的服务
                candidate_services = self._services_by_type.get(service_type, [])

            # 获取所有健康的服务实例
            for service_id in candidate_services:
                instance = self._get_or_create_service_instance(service_id)
                if instance and instance.is_healthy():
                    services.append(instance)

            return services

        except Exception as e:
            self.logger.error(f"获取服务列表失败 (type={service_type}, data_type={data_type}): {e}")
            return []

    def list_services(
        self,
        service_type: Optional[str] = None,
        data_type: Optional[DataType] = None,
        state: Optional[ServiceLifecycleState] = None,
    ) -> List[ServiceRegistrationInfo]:
        """列出服务信息"""
        services = []

        for service_info in self._services.values():
            # 应用过滤条件
            if service_type and service_info.service_type != service_type:
                continue
            if data_type and data_type not in service_info.data_types:
                continue
            if state and service_info.state != state:
                continue

            services.append(service_info)

        # 按优先级排序
        services.sort(key=lambda s: s.priority, reverse=True)
        return services

    def get_service_info(self, service_id: str) -> Optional[ServiceRegistrationInfo]:
        """获取服务注册信息"""
        return self._services.get(service_id)

    def check_service_health(self, service_id: str) -> bool:
        """检查服务健康状态"""
        try:
            if service_id not in self._services:
                return False

            registration_info = self._services[service_id]

            if not registration_info.instance:
                # 尝试创建实例
                instance = self._get_or_create_service_instance(service_id)
                if not instance:
                    return False

            is_healthy = registration_info.instance.is_healthy()
            registration_info.last_health_check = time.time()

            # 更新状态
            if is_healthy:
                if registration_info.state == ServiceLifecycleState.ERROR:
                    registration_info.state = ServiceLifecycleState.ACTIVE
                    registration_info.error_message = None
            else:
                registration_info.state = ServiceLifecycleState.ERROR
                registration_info.error_message = "Health check failed"

            return is_healthy

        except Exception as e:
            self.logger.error(f"检查服务 {service_id} 健康状态失败: {e}")
            if service_id in self._services:
                self._services[service_id].state = ServiceLifecycleState.ERROR
                self._services[service_id].error_message = str(e)
            return False

    def check_all_services_health(self) -> Dict[str, bool]:
        """检查所有服务健康状态"""
        health_status = {}

        for service_id in self._services:
            health_status[service_id] = self.check_service_health(service_id)

        return health_status

    def get_supported_data_types(self) -> List[DataType]:
        """获取所有已注册服务支持的数据类型"""
        return list(self._services_by_data_type.keys())

    def get_service_types(self) -> List[str]:
        """获取所有已注册的服务类型"""
        return list(self._services_by_type.keys())

    def initialize_services(self) -> Dict[str, bool]:
        """初始化所有已注册的服务"""
        results = {}

        # 按依赖关系排序
        initialization_order = self._get_initialization_order()

        for service_id in initialization_order:
            try:
                instance = self._get_or_create_service_instance(service_id)
                results[service_id] = instance is not None
            except Exception as e:
                self.logger.error(f"初始化服务 {service_id} 失败: {e}")
                results[service_id] = False

        return results

    def shutdown_services(self) -> Dict[str, bool]:
        """关闭所有服务"""
        results = {}

        # 按依赖关系逆序关闭
        shutdown_order = list(reversed(self._get_initialization_order()))

        for service_id in shutdown_order:
            try:
                registration_info = self._services.get(service_id)
                if registration_info and registration_info.instance:
                    if hasattr(registration_info.instance, "shutdown"):
                        registration_info.instance.shutdown()
                    registration_info.instance = None
                    registration_info.state = ServiceLifecycleState.UNREGISTERED
                results[service_id] = True
            except Exception as e:
                self.logger.error(f"关闭服务 {service_id} 失败: {e}")
                results[service_id] = False

        return results

    def get_registry_status(self) -> Dict[str, Any]:
        """获取注册表状态"""
        return {
            "total_services": len(self._services),
            "service_types": list(self._services_by_type.keys()),
            "supported_data_types": [dt.value for dt in self.get_supported_data_types()],
            "services_by_state": self._get_services_by_state(),
            "health_status": self.check_all_services_health(),
        }

    def _cleanup_service_references(self, service_id: str):
        """清理服务引用"""
        if service_id not in self._services:
            return

        registration_info = self._services[service_id]

        # 从类型索引中移除
        if service_id in self._services_by_type[registration_info.service_type]:
            self._services_by_type[registration_info.service_type].remove(service_id)

        # 从数据类型索引中移除
        for data_type in registration_info.data_types:
            if service_id in self._services_by_data_type[data_type]:
                self._services_by_data_type[data_type].remove(service_id)

        # 从依赖图中移除
        if service_id in self._dependency_graph:
            del self._dependency_graph[service_id]

        if service_id in self._reverse_dependency_graph:
            del self._reverse_dependency_graph[service_id]

        # 从其他服务的依赖中移除
        for deps in self._reverse_dependency_graph.values():
            if service_id in deps:
                deps.remove(service_id)

    def _get_or_create_service_instance(self, service_id: str) -> Optional[IDataService]:
        """获取或创建服务实例"""
        if service_id not in self._services:
            return None

        registration_info = self._services[service_id]

        # 如果实例已存在，直接返回
        if registration_info.instance:
            return registration_info.instance

        try:
            # 检查依赖是否满足
            if not self._check_dependencies(service_id):
                self.logger.error(f"服务 {service_id} 的依赖未满足")
                return None

            registration_info.state = ServiceLifecycleState.INITIALIZING

            # 创建服务实例
            if callable(registration_info.service_factory):
                if registration_info.config:
                    instance = registration_info.service_factory(**registration_info.config)
                else:
                    instance = registration_info.service_factory()
            else:
                # 假设是类
                if registration_info.config:
                    instance = registration_info.service_factory(**registration_info.config)
                else:
                    instance = registration_info.service_factory()

            registration_info.instance = instance
            registration_info.state = ServiceLifecycleState.ACTIVE

            self.logger.info(f"服务 {service_id} 实例创建成功")
            return instance

        except Exception as e:
            self.logger.error(f"创建服务 {service_id} 实例失败: {e}")
            registration_info.state = ServiceLifecycleState.ERROR
            registration_info.error_message = str(e)
            return None

    def _check_dependencies(self, service_id: str) -> bool:
        """检查服务依赖是否满足"""
        dependencies = self._dependency_graph.get(service_id, [])

        for dep_id in dependencies:
            if dep_id not in self._services:
                self.logger.error(f"依赖服务 {dep_id} 未注册")
                return False

            dep_info = self._services[dep_id]
            if not dep_info.instance:
                # 尝试创建依赖服务实例
                dep_instance = self._get_or_create_service_instance(dep_id)
                if not dep_instance:
                    return False

        return True

    def _get_initialization_order(self) -> List[str]:
        """获取服务初始化顺序（拓扑排序）"""
        # 简单的拓扑排序实现
        visited = set()
        temp_visited = set()
        order = []

        def visit(service_id: str):
            if service_id in temp_visited:
                raise ValueError(f"检测到循环依赖，涉及服务: {service_id}")
            if service_id in visited:
                return

            temp_visited.add(service_id)

            # 先访问依赖
            for dep_id in self._dependency_graph.get(service_id, []):
                if dep_id in self._services:
                    visit(dep_id)

            temp_visited.remove(service_id)
            visited.add(service_id)
            order.append(service_id)

        for service_id in self._services:
            if service_id not in visited:
                visit(service_id)

        return order

    def _get_services_by_state(self) -> Dict[str, int]:
        """获取各状态的服务数量"""
        state_counts = defaultdict(int)

        for service_info in self._services.values():
            state_counts[service_info.state.value] += 1

        return dict(state_counts)

    def get_services_by_interface(self, interface_class) -> Dict[str, Any]:
        """根据接口类型获取服务实例

        Args:
            interface_class: 接口类

        Returns:
            服务名称到服务实例的映射字典
        """
        services = {}

        try:
            for service_id, _service_info in self._services.items():
                # 获取服务实例并检查是否实现了指定接口
                instance = self._get_or_create_service_instance(service_id)
                if instance and instance.is_healthy():
                    # 检查实例是否实现了指定接口
                    if isinstance(instance, interface_class):
                        services[service_id] = instance

            return services

        except Exception as e:
            self.logger.error(f"根据接口获取服务失败 ({interface_class.__name__}): {e}")
            return {}

    def get_all_services(self) -> Dict[str, ServiceRegistrationInfo]:
        """获取所有已注册的服务信息

        Returns:
            服务ID到服务注册信息的映射字典
        """
        return self._services.copy()


# 创建全局实例
data_service_registry = DataServiceRegistry()
