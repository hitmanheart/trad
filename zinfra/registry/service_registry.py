"""服务注册表
负责服务的注册、解析和管理。与 core.app_config 中的分离式服务注册职责对齐"""

import logging
from typing import Protocol

from share.exceptions.core_exceptions import ValidationError


# 定义本地异常类，避免对zcore的直接依赖
class CircularDependencyError(Exception):
    """循环依赖错误"""

    pass


class ServiceContract:
    """简化的服务契约"""

    def __init__(self, name: str, dependencies: list[str] | None = None) -> None:
        self.name = name
        self.dependencies = dependencies or []


class _ServiceContractShare(Protocol):
    contracts: dict[str, ServiceContract]


class ServiceRegistry:
    """服务注册表

    负责：
    - 服务注册与解析
    - 依赖关系管理
    - 服务的生命周期管理
    """

    def __init__(self) -> None:
        self.logger = logging.getLogger(__name__)
        self._container: dict[str | type, object] = {}  # 简化的服务容器
        self._contracts: dict[str, ServiceContract] = {}
        self._share: _ServiceContractShare | None = None

    def register(self, service_type: type, implementation: object, name: str | None = None) -> None:
        """注册服务"""
        service_key = name or service_type.__name__

        if service_key in self._container:
            self.logger.warning("服务 %s 已存在，将覆盖", service_key)

        self._container[service_key] = implementation

        # 默认注册为自身类型
        if name is None:
            self._container[service_type] = implementation

        self.logger.debug("已注册服务: %s", service_key)

    def is_registered(self, service_type: type, name: str | None = None) -> bool:
        """是否已注册"""
        service_key = name or (
            service_type if isinstance(service_type, str) else service_type.__name__
        )
        return service_key in self._container

    def validate_dependencies(self) -> list[str]:
        """验证依赖关系"""
        errors = []

        # 使用容器的依赖验证
        container_errors: list[str] = []
        if hasattr(self._container, "validate_dependencies"):
            container_errors = self._container.validate_dependencies()
            errors.extend(container_errors)

        # 检查循环依赖
        try:
            self._check_circular_dependencies()
        except CircularDependencyError as e:
            errors.append(f"循环依赖错误: {e}")

        return errors

    def initialize_services(self, service_types: list[type] | None = None) -> None:
        """初始化服务

        Args:
            service_types: 需要初始化的服务类型列表，None表示初始化所有已注册的服务

        Raises:
            ValidationError: 初始化失败
        """
        # 获取所有已注册的服务类型
        if service_types is None:
            get_registration_specs = getattr(self._container, "get_registration_specs", None)
            if callable(get_registration_specs):
                service_types = get_registration_specs()
            else:
                service_types = [k for k in self._container.keys() if isinstance(k, type)]

        for service_type in service_types:
            try:
                if isinstance(service_type, tuple):
                    interface, registration_name = service_type
                    service = self.resolve(interface, registration_name)
                    service_label = registration_name or getattr(interface, "__name__", str(interface))
                else:
                    service = self.resolve(service_type)
                    service_label = getattr(service_type, "__name__", str(service_type))

                if hasattr(service, "initialize"):
                    service.initialize()
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                raise ValidationError(f"服务初始化失败: {service_label}: {e}") from e

    def resolve(self, service_type: type | str, name: str | None = None) -> object:
        """获取服务

        Args:
            service_type: 服务类型
            name: 服务名称（可选）

        Returns:
            服务实例
        """
        container_resolve = getattr(self._container, "resolve", None)
        if callable(container_resolve):
            return container_resolve(service_type, name)

        service_key = name or (
            service_type if isinstance(service_type, str) else service_type.__name__
        )

        if service_key not in self._container:
            raise KeyError(f"服务未注册: {service_key}")

        return self._container[service_key]

    def _check_circular_dependencies(self) -> None:
        """检查循环依赖

        Raises:
            CircularDependencyError: 发现循环依赖
        """
        # 简单的循环依赖检查算法
        # 实际需要更复杂的依赖解析算法
        visited: set[str] = set()

        for service_key in self._container:
            if not isinstance(service_key, str):
                continue
            if service_key not in visited:
                self._dfs_check(service_key, visited, set())

    def _dfs_check(self, service_key: str, visited: set[str], path: set[str]) -> None:
        """深度优先搜索检查循环依赖"""
        if service_key in path:
            raise CircularDependencyError(f"检测到循环依赖: {' -> '.join(path)} -> {service_key}")

        if service_key in visited:
            return

        path.add(service_key)

        # 检查依赖，这里简化处理
        # 实际需要检查所有依赖的解析过程

        path.remove(service_key)
        visited.add(service_key)

    def validate_contracts(self) -> list[str]:
        """验证服务契约"""
        if not self._share or not self._share.contracts:
            return []

        errors: list[str] = []
        for service_key, contract in self._share.contracts.items():
            if not contract.name:
                errors.append(f"服务契约名称缺失: {service_key}")
            for dep in contract.dependencies:
                if not self._check_dependency_satisfied(dep):
                    errors.append(f"服务契约依赖不满足: {service_key} -> {dep}")
        return errors

    def _check_dependency_satisfied(self, dependency: str) -> bool:
        """检查依赖是否满足

        Args:
            dependency: 依赖名称

        Returns:
            bool: 依赖是否满足
        """
        # 简单的依赖检查
        # 实际需要更复杂的依赖解析验证
        return True

    def get_initialization_order(self, service_types: list[type]) -> list[type]:
        """获取初始化顺序

        Args:
            service_types: 服务类型列表

        Returns:
            List[Type]: 初始化顺序
        """
        # 实际需要根据服务间的依赖关系排序
        return service_types

    @classmethod
    def create_service_registry(cls) -> "ServiceRegistry":
        """创建服务注册器实例

        Args:
            服务注册器实例
        """
        return cls()
