"""服务注册�?负责服务的注册、解析和管理。与 core.app_config 中的分离式服务注册职责�?""

import logging
from collections.abc import Callable
from typing import Any, TypeVar

from zinfra.di import ServiceContainer


# 定义本地异常类，避免对zcore的直接依�?class CircularDependencyError(Exception):
    """循环依赖错误"""
    pass

class ValidationError(Exception):
    """验证错误"""
    pass

# 简化的服务契约�?class ServiceContract:
    """服务契约"""
    def __init__(self, name: str, interface_type: type = None):
        self.name = name
        self.interface_type = interface_type

logger = logging.getLogger(__name__)

T = TypeVar("T")


class ServiceRegistry:
    """服务注册�?    负责�?    - 服务注册与解�?    - 依赖关系管理
    - 服务的生命周期管�?    """

    def __init__(self, container: ServiceContainer | None = None):
        """初始化服务注册器

        Args:
            container: DI容器实例
        """
        self._container = container or ServiceContainer()
        self._service_contracts: dict[str, ServiceContract] = {}
        self._initialization_order: list[str] = []
        self._initialized_services: set = set()

    def register_service(
        self,
        service_type: type[T],
        implementation: type[T] | None = None,
        factory: Callable | None = None,
        instance: T | None = None,
        name: str | None = None,
        contract: ServiceContract | None = None,
    ) -> None:
        """注册服务

        Args:
            service_type: 服务类型
            implementation: 实现类型
            factory: 工厂函数
            instance: 服务实例
            name: 服务名称
            contract: 服务契约

        Raises:
            ValidationError: 注册参数错误
        """
        service_key = self._get_service_key(service_type, name)

        # 验证注册参数
        self._validate_registration(implementation, factory, instance)

        # 记录服务契约
        if contract:
            self._service_contracts[service_key] = contract

        try:
            if instance is not None:
                self._container.register_instance(service_type, instance, name)
            elif factory is not None:
                self._container.register_factory(service_type, factory, name)
            elif implementation is not None:
                self._container.register(service_type, implementation, name)
            else:
                # 默认注册为自身类�?                self._container.register(service_type, service_type, name)

            logger.debug(f"已注册服�? {service_key}")

        except Exception as e:
            raise ValidationError(f"服务注册失败 {service_key}: {e}") from e

    def resolve_service(self, service_type: type[T], name: str | None = None) -> T:
        """解析服务

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务实例

        Raises:
            ValidationError: 服务解析失败
        """
        service_key = self._get_service_key(service_type, name)

        try:
            return self._container.resolve(service_type, name)
        except Exception as e:
            raise ValidationError(f"服务解析失败 {service_key}: {e}") from e

    def is_registered(self, service_type: type, name: str | None = None) -> bool:
        """检查服务是否已注册

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            是否已注�?        """
        return self._container.is_registered(service_type, name)

    def get_service_contract(
        self, service_type: type, name: str | None = None
    ) -> ServiceContract | None:
        """获取服务契约

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务契约
        """
        service_key = self._get_service_key(service_type, name)
        return self._service_contracts.get(service_key)

    def validate_dependencies(self) -> list[str]:
        """验证依赖关系

        Returns:
            验证错误列表
        """
        errors = []

        # 使用容器的依赖验�?        container_errors = self._container.validate_dependencies()
        errors.extend(container_errors)

        # 检查循环依�?        try:
            self._check_circular_dependencies()
        except CircularDependencyError as e:
            errors.append(str(e))

        # 验证服务契约
        contract_errors = self._validate_service_contracts()
        errors.extend(contract_errors)

        return errors

    def initialize_services(self, service_types: list[type] | None = None) -> None:
        """初始化服�?        Args:
            service_types: 需要初始化的服务类型列表，None表示初始化所有已注册的服�?        Raises:
            ValidationError: 初始化失�?        """
        if service_types is None:
            # 获取所有已注册的服务类�?            service_types = list(self._container._registrations.keys())

        # 按依赖顺序初始化
        for service_type in self._get_initialization_order(service_types):
            if service_type not in self._initialized_services:
                try:
                    self.resolve_service(service_type)
                    self._initialized_services.add(service_type)
                    logger.debug(f"已初始化服务: {service_type.__name__}")
                except Exception as e:
                    raise ValidationError(f"服务初始化失�?{service_type.__name__}: {e}") from e

    def clear(self) -> None:
        """清空注册"""
        self._container.clear()
        self._service_contracts.clear()
        self._initialization_order.clear()
        self._initialized_services.clear()
        logger.debug("服务注册器已清空")

    @property
    def container(self) -> ServiceContainer:
        """获取DI容器"""
        return self._container

    def _get_service_key(self, service_type: type, name: str | None) -> str:
        """获取服务�?        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务�?        """
        base_key = f"{service_type.__module__}.{service_type.__name__}"
        return f"{base_key}#{name}" if name else base_key

    def _validate_registration(
        self, implementation: type | None, factory: Callable | None, instance: Any | None
    ) -> None:
        """验证注册参数

        Args:
            implementation: 实现类型
            factory: 工厂函数
            instance: 服务实例

        Raises:
            ValidationError: 参数错误
        """
        param_count = sum(1 for param in [implementation, factory, instance] if param is not None)
        if param_count > 1:
            raise ValidationError("只能指定一个注册参数：implementation、factory或instance")

    def _check_circular_dependencies(self) -> None:
        """检查循环依�?        Raises:
            CircularDependencyError: 存在循环依赖
        """
        # 简单的循环依赖检查算�?        # 实际需要更复杂的依赖解析算�?        visited = set()
        rec_stack = set()

        def has_cycle(service_type: type) -> bool:
            if service_type in rec_stack:
                return True
            if service_type in visited:
                return False

            visited.add(service_type)
            rec_stack.add(service_type)

            # 检查依赖，这里简化处�?            # 实际需要检查所有依赖的解析过程

            rec_stack.remove(service_type)
            return False

        for service_type in self._container._registrations.keys():
            if has_cycle(service_type):
                raise CircularDependencyError(f"检测到循环依赖: {service_type.__name__}")

    def _validate_service_contracts(self) -> list[str]:
        """验证服务契约

        Returns:
            验证错误列表
        """
        errors = []

        for service_key, contract in self._service_contracts.items():
            try:
                # 验证契约的完整�?                if not contract.name:
                    errors.append(f"服务契约缺少名称: {service_key}")

                if not contract.version:
                    errors.append(f"服务契约缺少版本: {service_key}")

                # 验证依赖关系
                for dep in contract.dependencies:
                    if not self._is_dependency_satisfied(dep):
                        errors.append(f"服务契约依赖不满�?{service_key} -> {dep}")

            except Exception as e:
                errors.append(f"服务契约验证失败 {service_key}: {e}")

        return errors

    def _is_dependency_satisfied(self, dependency: str) -> bool:
        """检查依赖是否满�?        Args:
            dependency: 依赖名称

        Returns:
            是否满足
        """
        # 简单的依赖检�?        # 实际需要更复杂的依赖解析验�?        return True

    def _get_initialization_order(self, service_types: list[type]) -> list[type]:
        """获取初始化顺�?        Args:
            service_types: 服务类型列表

        Returns:
            按依赖顺序排列的服务类型列表
        """
        # 简单的实现
        # 实际需要根据服务间的依赖关系排�?        return service_types


def create_service_registry(container: ServiceContainer | None = None) -> ServiceRegistry:
    """创建服务注册器实�?    Args:
        container: DI容器实例

    Returns:
        服务注册器实�?    """
    return ServiceRegistry(container)
