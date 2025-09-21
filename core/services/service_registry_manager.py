#!/usr/bin/env python3
"""
服务注册表管理器

本模块提供了全局的服务注册表管理功能, 作为应用层的统一入口.
管理器负责协调各种服务注册表实现, 提供统一的服务发现和管理接口.

核心功能:
1. 全局服务注册表实例管理
2. 服务注册表的初始化和配置
3. 服务的统一注册、发现和管理
4. 向后兼容性支持
5. 服务健康监控和状态管理

Author: AI Assistant
Date: 2024-12-19
"""

import logging
import threading
from datetime import datetime
from typing import Any

from ..exceptions import ServiceRegistrationError
from ..facade.service_registry_facade import ServiceRegistryFacade
from ..interfaces.i_unified_service_registry import (
    IServiceRegistryFacade,
    ServiceRegistration,
    ServiceType,
)
from .service_registry_adapters import (
    DataServiceRegistryAdapter,
    LegacyServiceRegistryAdapter,
    StrategyRegistryAdapter,
    UIServiceRegistryAdapter,
)

logger = logging.getLogger(__name__)


class ServiceRegistryManager:
    """服务注册表管理器

    全局单例管理器, 负责协调和管理所有类型的服务注册表.
    提供统一的服务注册、发现和管理接口.
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        """单例模式实现"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """初始化服务注册表管理器"""
        if hasattr(self, "_initialized"):
            return

        self._initialized = True
        self._facade: IServiceRegistryFacade | None = None
        self._legacy_registries: dict[str, Any] = {}
        self._adapters: dict[ServiceType, Any] = {}
        self._migration_mode = False
        self._health_check_interval = 60  # 秒
        self._last_health_check = None

        logger.info("服务注册表管理器初始化完成")

    def initialize(self, migration_mode: bool = False) -> None:
        """初始化管理器

        Args:
            migration_mode: 是否启用迁移模式, 启用时会同时支持新旧接口
        """
        try:
            self._migration_mode = migration_mode

            # 初始化服务注册表门面
            self._facade = ServiceRegistryFacade()

            # 如果启用迁移模式, 初始化适配器
            if migration_mode:
                self._initialize_adapters()

            logger.info(f"服务注册表管理器初始化完成 (迁移模式: {migration_mode})")

        except Exception as e:
            logger.error(f"服务注册表管理器初始化失败: {str(e)}")
            raise ServiceRegistrationError(
                f"Failed to initialize service registry manager: {str(e)}"
            ) from e

    def _initialize_adapters(self) -> None:
        """初始化各种适配器"""
        try:
            # 尝试导入和初始化现有的服务注册表
            self._initialize_data_service_adapter()
            self._initialize_ui_service_adapter()
            self._initialize_strategy_service_adapter()

            logger.info("服务注册表适配器初始化完成")

        except Exception as e:
            logger.warning(f"适配器初始化部分失败: {str(e)}")

    def _initialize_data_service_adapter(self) -> None:
        """初始化数据服务适配器"""
        try:
            # 尝试导入现有的数据服务注册表
            from ...data.services.data_service_registry import DataServiceRegistry

            # 获取现有实例或创建新实例
            legacy_registry = None
            try:
                # 尝试获取全局实例
                from ...data import get_data_service_registry

                legacy_registry = get_data_service_registry()
            except ImportError:
                # 如果没有全局实例, 创建新的
                legacy_registry = DataServiceRegistry()

            # 创建适配器
            adapter = DataServiceRegistryAdapter(legacy_registry)
            self._adapters[ServiceType.DATA_SERVICE] = adapter
            self._legacy_registries["data_service"] = legacy_registry

            logger.info("数据服务适配器初始化成功")

        except ImportError as e:
            logger.warning(f"数据服务注册表不存在, 跳过适配器初始化: {str(e)}")
        except Exception as e:
            logger.error(f"数据服务适配器初始化失败: {str(e)}")

    def _initialize_ui_service_adapter(self) -> None:
        """初始化UI服务适配器"""
        try:
            # 尝试导入现有的UI服务注册表
            # 获取全局UI服务注册表实例
            from ...ui.base.ui_base import service_registry

            # 创建适配器
            adapter = UIServiceRegistryAdapter(service_registry)
            self._adapters[ServiceType.UI_SERVICE] = adapter
            self._legacy_registries["ui_service"] = service_registry

            logger.info("UI服务适配器初始化成功")

        except ImportError as e:
            logger.warning(f"UI服务注册表不存在, 跳过适配器初始化: {str(e)}")
        except Exception as e:
            logger.error(f"UI服务适配器初始化失败: {str(e)}")

    def _initialize_strategy_service_adapter(self) -> None:
        """初始化策略服务适配器"""
        try:
            # 尝试导入现有的策略注册表
            from ...strategies.strategy_registry import StrategyRegistry

            # 获取或创建策略注册表实例
            legacy_registry = StrategyRegistry()

            # 创建适配器
            adapter = StrategyRegistryAdapter(legacy_registry)
            self._adapters[ServiceType.STRATEGY_SERVICE] = adapter
            self._legacy_registries["strategy_service"] = legacy_registry

            logger.info("策略服务适配器初始化成功")

        except ImportError as e:
            logger.warning(f"策略注册表不存在, 跳过适配器初始化: {str(e)}")
        except Exception as e:
            logger.error(f"策略服务适配器初始化失败: {str(e)}")

    def register_service(
        self, service_type: ServiceType, service_id: str, service_instance: Any, **kwargs
    ) -> bool:
        """注册服务

        Args:
            service_type: 服务类型
            service_id: 服务ID
            service_instance: 服务实例
            **kwargs: 额外的服务元数据

        Returns:
            bool: 注册是否成功
        """
        if self._facade is None:
            raise ServiceRegistrationError("Service registry manager not initialized")

        try:
            # 根据服务类型调用相应的注册方法
            if service_type == ServiceType.DATA_SERVICE:
                return self._facade.register_data_service(service_id, service_instance, **kwargs)
            elif service_type == ServiceType.UI_SERVICE:
                return self._facade.register_ui_service(service_id, service_instance, **kwargs)
            elif service_type == ServiceType.STRATEGY_SERVICE:
                return self._facade.register_strategy_service(
                    service_id, service_instance, **kwargs
                )
            elif service_type == ServiceType.BACKGROUND_SERVICE:
                return self._facade.register_background_service(
                    service_id, service_instance, **kwargs
                )
            elif service_type == ServiceType.ADAPTER_SERVICE:
                return self._facade.register_adapter_service(service_id, service_instance, **kwargs)
            elif service_type == ServiceType.ORCHESTRATION_SERVICE:
                return self._facade.register_orchestration_service(
                    service_id, service_instance, **kwargs
                )
            else:
                raise ServiceRegistrationError(f"Unsupported service type: {service_type}")

        except Exception as e:
            logger.error(f"注册服务失败 {service_type.value}:{service_id}: {str(e)}")
            raise ServiceRegistrationError(f"Failed to register service: {str(e)}") from e

    def get_service(self, service_id: str, service_type: ServiceType | None = None) -> Any | None:
        """获取服务实例

        Args:
            service_id: 服务ID
            service_type: 可选的服务类型, 如果指定则只在该类型中搜索

        Returns:
            Optional[Any]: 服务实例, 不存在时返回None
        """
        if self._facade is None:
            raise ServiceRegistrationError("Service registry manager not initialized")

        try:
            if service_type is not None:
                return self._facade.get_service_by_type(service_type, service_id)
            else:
                return self._facade.get_service(service_id)

        except Exception as e:
            logger.error(f"获取服务失败 {service_id}: {str(e)}")
            return None

    def unregister_service(self, service_id: str, service_type: ServiceType | None = None) -> bool:
        """注销服务

        Args:
            service_id: 服务ID
            service_type: 可选的服务类型

        Returns:
            bool: 注销是否成功
        """
        if self._facade is None:
            raise ServiceRegistrationError("Service registry manager not initialized")

        try:
            return self._facade.unregister_service(service_id, service_type)

        except Exception as e:
            logger.error(f"注销服务失败 {service_id}: {str(e)}")
            return False

    def list_services(
        self, service_type: ServiceType | None = None
    ) -> list[ServiceRegistration] | dict[ServiceType, list[ServiceRegistration]]:
        """列出服务

        Args:
            service_type: 可选的服务类型过滤条件

        Returns:
            Union[List[ServiceRegistration], Dict[ServiceType, List[ServiceRegistration]]]:
                服务列表或按类型分组的服务字典
        """
        if self._facade is None:
            raise ServiceRegistrationError("Service registry manager not initialized")

        try:
            if service_type is not None:
                # 返回特定类型的服务列表
                all_services = self._facade.list_all_services()
                return all_services.get(service_type, [])
            else:
                # 返回所有服务
                return self._facade.list_all_services()

        except Exception as e:
            logger.error(f"列出服务失败: {str(e)}")
            return {} if service_type is None else []

    def health_check_all(self) -> dict[str, bool]:
        """对所有服务进行健康检查

        Returns:
            Dict[str, bool]: 服务健康状态映射
        """
        if self._facade is None:
            return {}

        try:
            health_status = self._facade.health_check_all()
            self._last_health_check = datetime.now()
            return health_status

        except Exception as e:
            logger.error(f"健康检查失败: {str(e)}")
            return {}

    def get_service_statistics(self) -> dict[str, Any]:
        """获取服务统计信息

        Returns:
            Dict[str, Any]: 服务统计信息
        """
        if self._facade is None:
            return {}

        try:
            # 获取门面统计信息
            facade_info = {}
            if hasattr(self._facade, "get_facade_info"):
                facade_info = self._facade.get_facade_info()

            # 获取服务数量统计
            service_counts = {}
            if hasattr(self._facade, "get_service_count_by_type"):
                service_counts = self._facade.get_service_count_by_type()

            # 获取健康检查信息
            health_info = {
                "last_health_check": self._last_health_check.isoformat()
                if self._last_health_check
                else None,
                "health_check_interval": self._health_check_interval,
            }

            return {
                "facade_info": facade_info,
                "service_counts": {k.value: v for k, v in service_counts.items()},
                "health_info": health_info,
                "migration_mode": self._migration_mode,
                "legacy_registries": list(self._legacy_registries.keys()),
                "adapters": [t.value for t in self._adapters.keys()],
            }

        except Exception as e:
            logger.error(f"获取服务统计信息失败: {str(e)}")
            return {}

    def register_legacy_registry(
        self, name: str, registry: Any, service_type: ServiceType = ServiceType.ADAPTER_SERVICE
    ) -> bool:
        """注册遗留服务注册表

        Args:
            name: 注册表名称
            registry: 遗留注册表实例
            service_type: 服务类型

        Returns:
            bool: 注册是否成功
        """
        try:
            # 创建遗留适配器
            adapter = LegacyServiceRegistryAdapter(registry, service_type)

            # 存储适配器和遗留注册表
            self._adapters[service_type] = adapter
            self._legacy_registries[name] = registry

            logger.info(f"遗留注册表注册成功: {name} (类型: {service_type.value})")
            return True

        except Exception as e:
            logger.error(f"注册遗留注册表失败 {name}: {str(e)}")
            return False

    def get_legacy_registry(self, name: str) -> Any | None:
        """获取遗留注册表实例

        Args:
            name: 注册表名称

        Returns:
            Optional[Any]: 遗留注册表实例
        """
        return self._legacy_registries.get(name)

    def enable_migration_mode(self, enabled: bool = True) -> None:
        """启用或禁用迁移模式

        Args:
            enabled: 是否启用迁移模式
        """
        self._migration_mode = enabled

        if enabled and not self._adapters:
            self._initialize_adapters()

        logger.info(f"迁移模式已{'启用' if enabled else '禁用'}")

    def shutdown(self) -> None:
        """关闭服务注册表管理器"""
        try:
            # 清理资
            if self._facade is not None:
                if hasattr(self._facade, "clear_cache"):
                    self._facade.clear_cache()

            self._adapters.clear()
            self._legacy_registries.clear()

            logger.info("服务注册表管理器已关闭")

        except Exception as e:
            logger.error(f"关闭服务注册表管理器失败: {str(e)}")


# 全局服务注册表管理器实例
_service_registry_manager = None
_manager_lock = threading.Lock()


def get_service_registry_manager() -> ServiceRegistryManager:
    """获取全局服务注册表管理器实例

    Returns:
        ServiceRegistryManager: 全局管理器实例
    """
    global _service_registry_manager

    if _service_registry_manager is None:
        with _manager_lock:
            if _service_registry_manager is None:
                _service_registry_manager = ServiceRegistryManager()

    return _service_registry_manager


def initialize_service_registry(migration_mode: bool = False) -> ServiceRegistryManager:
    """初始化全局服务注册表管理器

    Args:
        migration_mode: 是否启用迁移模式

    Returns:
        ServiceRegistryManager: 初始化后的管理器实例
    """
    manager = get_service_registry_manager()
    manager.initialize(migration_mode)
    return manager


# 便捷函数
def register_service(
    service_type: ServiceType, service_id: str, service_instance: Any, **kwargs
) -> bool:
    """注册服务的便捷函数"""
    manager = get_service_registry_manager()
    return manager.register_service(service_type, service_id, service_instance, **kwargs)


def get_service(service_id: str, service_type: ServiceType | None = None) -> Any | None:
    """获取服务的便捷函数"""
    manager = get_service_registry_manager()
    return manager.get_service(service_id, service_type)


def unregister_service(service_id: str, service_type: ServiceType | None = None) -> bool:
    """注销服务的便捷函数"""
    manager = get_service_registry_manager()
    return manager.unregister_service(service_id, service_type)
