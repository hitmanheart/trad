"""服务工厂适配器

提供服务工厂的适配功能，支持不同服务实现的动态创建和管理。
"""

from typing import Any

from ..exceptions import ConfigurationError, ServiceCreationError
from ..interfaces.i_cache_manager import ICacheManager
from ..interfaces.i_config_manager import IConfigManager
from ..interfaces.i_data_manager import IDataManager


class ServiceFactoryAdapter:
    """服务工厂适配器

    提供统一的接口来创建和管理各种服务实例。
    """

    def __init__(self):
        self._service_registry = {}
        self._service_configs = {}
        self._service_instances = {}

    def register_service(self,
                        service_type: str,
                        service_class: type,
                        config: dict[str, Any] | None = None) -> None:
        """注册服务类型

        Args:
            service_type: 服务类型标识符
            service_class: 服务类
            config: 服务配置，默认为None

        Raises:
            ConfigurationError: 如果服务类型已存在
        """
        if service_type in self._service_registry:
            raise ConfigurationError(f"服务类型已存在: {service_type}")

        self._service_registry[service_type] = service_class

        if config:
            self._service_configs[service_type] = config

    def create_service(self,
                      service_type: str,
                      config: dict[str, Any] | None = None) -> Any:
        """创建服务实例

        Args:
            service_type: 服务类型标识符
            config: 服务配置，默认为None

        Returns:
            Any: 服务实例

        Raises:
            ServiceCreationError: 如果服务类型未注册或创建失败
        """
        if service_type not in self._service_registry:
            raise ServiceCreationError(f"服务类型未注册: {service_type}")

        try:
            service_class = self._service_registry[service_type]

            # 合并配置
            final_config = self._service_configs.get(service_type, {})
            if config:
                final_config.update(config)

            # 创建服务实例
            if final_config:
                service_instance = service_class(**final_config)
            else:
                service_instance = service_class()

            return service_instance

        except Exception as e:
            raise ServiceCreationError(
                f"创建服务失败: {service_type} -> {e}"
            ) from e

    def get_service(self,
                   service_type: str,
                   config: dict[str, Any] | None = None) -> Any:
        """获取服务实例（单例模式）

        Args:
            service_type: 服务类型标识符
            config: 服务配置，默认为None

        Returns:
            Any: 服务实例
        """
        # 检查是否已有实例
        if service_type in self._service_instances:
            return self._service_instances[service_type]

        # 创建新实例
        service_instance = self.create_service(service_type, config)
        self._service_instances[service_type] = service_instance

        return service_instance

    def unregister_service(self, service_type: str) -> None:
        """注销服务类型

        Args:
            service_type: 服务类型标识符
        """
        if service_type in self._service_registry:
            del self._service_registry[service_type]

        if service_type in self._service_configs:
            del self._service_configs[service_type]

        if service_type in self._service_instances:
            del self._service_instances[service_type]

    def list_services(self) -> dict[str, type]:
        """列出所有已注册的服务类型

        Returns:
            Dict[str, Type]: 服务类型映射
        """
        return self._service_registry.copy()

    def has_service(self, service_type: str) -> bool:
        """检查服务类型是否已注册

        Args:
            service_type: 服务类型标识符

        Returns:
            bool: 是否已注册
        """
        return service_type in self._service_registry

    def clear_services(self) -> None:
        """清除所有服务注册和实例
        """
        self._service_registry.clear()
        self._service_configs.clear()
        self._service_instances.clear()

    def create_data_manager(self,
                           config: dict[str, Any] | None = None) -> IDataManager:
        """创建数据管理器服务

        Args:
            config: 数据管理器配置，默认为None

        Returns:
            IDataManager: 数据管理器实例
        """
        return self.create_service('data_manager', config)

    def create_cache_manager(self,
                            config: dict[str, Any] | None = None) -> ICacheManager:
        """创建缓存管理器服务

        Args:
            config: 缓存管理器配置，默认为None

        Returns:
            ICacheManager: 缓存管理器实例
        """
        return self.create_service('cache_manager', config)

    def create_config_manager(self,
                             config: dict[str, Any] | None = None) -> IConfigManager:
        """创建配置管理器服务

        Args:
            config: 配置管理器配置，默认为None

        Returns:
            IConfigManager: 配置管理器实例
        """
        return self.create_service('config_manager', config)


# 全局服务工厂适配器实例
_default_service_factory_adapter = ServiceFactoryAdapter()


def register_service(service_type: str,
                    service_class: type,
                    config: dict[str, Any] | None = None) -> None:
    """全局注册服务类型

    Args:
        service_type: 服务类型标识符
        service_class: 服务类
        config: 服务配置，默认为None
    """
    _default_service_factory_adapter.register_service(service_type, service_class, config)


def create_service(service_type: str,
                   config: dict[str, Any] | None = None) -> Any:
    """全局创建服务实例

    Args:
        service_type: 服务类型标识符
        config: 服务配置，默认为None

    Returns:
        Any: 服务实例
    """
    return _default_service_factory_adapter.create_service(service_type, config)


def get_service(service_type: str,
                config: dict[str, Any] | None = None) -> Any:
    """全局获取服务实例（单例模式）

    Args:
        service_type: 服务类型标识符
        config: 服务配置，默认为None

    Returns:
        Any: 服务实例
    """
    return _default_service_factory_adapter.get_service(service_type, config)


def unregister_service(service_type: str) -> None:
    """全局注销服务类型

    Args:
        service_type: 服务类型标识符
    """
    _default_service_factory_adapter.unregister_service(service_type)


def list_services() -> dict[str, type]:
    """全局列出所有已注册的服务类型

    Returns:
        Dict[str, Type]: 服务类型映射
    """
    return _default_service_factory_adapter.list_services()


def has_service(service_type: str) -> bool:
    """全局检查服务类型是否已注册

    Args:
        service_type: 服务类型标识符

    Returns:
        bool: 是否已注册
    """
    return _default_service_factory_adapter.has_service(service_type)


def clear_services() -> None:
    """全局清除所有服务注册和实例
    """
    _default_service_factory_adapter.clear_services()


def create_data_manager(config: dict[str, Any] | None = None) -> IDataManager:
    """全局创建数据管理器服务

    Args:
        config: 数据管理器配置，默认为None

    Returns:
        IDataManager: 数据管理器实例
    """
    return _default_service_factory_adapter.create_data_manager(config)


def create_cache_manager(config: dict[str, Any] | None = None) -> ICacheManager:
    """全局创建缓存管理器服务

    Args:
        config: 缓存管理器配置，默认为None

    Returns:
        ICacheManager: 缓存管理器实例
    """
    return _default_service_factory_adapter.create_cache_manager(config)


def create_config_manager(config: dict[str, Any] | None = None) -> IConfigManager:
    """全局创建配置管理器服务

    Args:
        config: 配置管理器配置，默认为None

    Returns:
        IConfigManager: 配置管理器实例
    """
    return _default_service_factory_adapter.create_config_manager(config)
