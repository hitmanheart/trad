"""可视化管理器工厂模块

提供可视化管理器的单例创建和配置管理�?
"""

from typing import TYPE_CHECKING, Any

from config.unified_config_v2 import UnifiedConfigManagerV2

if TYPE_CHECKING:
    from zinfra.base.factory_base import SingletonFactory
    from zinfra.base.unified_base_manager import ConfigManagerProtocol

    from .visualization_manager import VisualizationManager
else:
    from zinfra.base.factory_base import SingletonFactory
    ConfigManagerProtocol = None
    VisualizationManager = None


class VisualizationManagerFactory(SingletonFactory["VisualizationManager"]):
    """可视化管理器工厂
    
    继承自SingletonFactory，提供可视化管理器的单例创建，支持：
    - 配置驱动的管理器初始�?    - 依赖注入和配置管�?    - 管理器实例的生命周期管理
    """

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置�?
        Args:
            key: 配置�?            default: 默认�?            
        Returns:
            配置�?
        """
        if not hasattr(self, "_config") or self._config is None:
            return default
        return self._config.get(key, default)

    def _create_instance(self, **kwargs: Any) -> "VisualizationManager":
        """创建可视化管理器实例
        
        Args:
            **kwargs: 创建参数，支持：
                - config: 直接配置字典
                - config_manager: 配置管理器实�?                - 其他初始化参�?                
        Returns:
            可视化管理器实例
            
        Raises:
            Exception: 创建失败时抛出异�?

        """
        from .visualization_manager import VisualizationManager

        try:
            # 获取配置
            config = kwargs.get("config")
            config_manager = kwargs.get("config_manager")

            # 如果没有提供配置，尝试从工厂配置获取
            if config is None and hasattr(self, "_config"):
                config = self.get_manager_config()

            # 如果没有提供配置管理器，使用默认的
            if config_manager is None:
                config_manager = UnifiedConfigManagerV2.get_instance()

            # 创建可视化管理器实例
            manager = VisualizationManager(
                config=config,
                config_manager=config_manager,
                **{k: v for k, v in kwargs.items() if k not in ["config", "config_manager"]},
            )

            self._logger.info(
                "可视化管理器创建成功",
                extra={
                    "factory_name": self.__class__.__name__,
                    "manager_name": manager.manager_name,
                    "has_config": config is not None,
                    "has_config_manager": config_manager is not None,
                },
            )

            return manager

        except Exception as e:
            self._logger.error(f"创建可视化管理器失败: {e}")
            raise

    def get_manager_config(self) -> dict[str, Any]:
        """获取管理器配置
        
        Returns:
            Dict[str, Any]: 管理器配置

        """
        try:
            config_manager = UnifiedConfigManagerV2.get_instance()
            config = config_manager.get_config("visualization_manager", {})
            # 确保返回正确的类型
            if not isinstance(config, dict):
                return {}
            return config
        except Exception as e:
            self._logger.warning(f"获取管理器配置失败，使用默认配置: {e}")
            return self._get_default_manager_config()

    def validate_manager_config(self, config: dict[str, Any]) -> bool:
        """验证管理器配�?
        Args:
            config: 要验证的配置
            
        Returns:
            bool: 配置是否有效

        """
        try:
            # 基本配置验证
            if not isinstance(config, dict):
                return False

            # 验证必需的配置项
            required_keys = ["service_config", "performance_monitoring", "health_check"]
            for key in required_keys:
                if key not in config:
                    self._logger.warning(f"缺少必需的配置项: {key}")
                    return False

            return True
        except Exception as e:
            self._logger.error(f"配置验证失败: {e}")
            return False

    def reset_manager(self, clear_cache: bool = True) -> None:
        """重置管理器
        
        Args:
            clear_cache: 是否清理缓存

        """
        try:
            # 重置工厂实例
            VisualizationManagerFactory._instance = None

            if clear_cache:
                # 清理相关缓存
                self._logger.info("清理管理器相关缓存")

            self._logger.info("管理器重置完成")
        except Exception as e:
            self._logger.error(f"管理器重置失败: {e}")
            raise

    def _get_default_manager_config(self) -> dict[str, Any]:
        """获取默认管理器配�?
        Returns:
            Dict[str, Any]: 默认配置
        """
        return {
            "service_config": {
                "auto_initialize": True,
                "retry_attempts": 3,
                "timeout_seconds": 30,
            },
            "performance_monitoring": {
                "enabled": True,
                "metrics_interval": 60,
                "alert_thresholds": {
                    "response_time": 5.0,
                    "error_rate": 0.05,
                },
            },
            "health_check": {
                "enabled": True,
                "check_interval": 30,
                "failure_threshold": 3,
            },
            "cache_management": {
                "enabled": True,
                "cleanup_interval": 300,
                "max_cache_size": 1000,
            },
        }


# 便捷函数
def get_visualization_manager_factory() -> "VisualizationManagerFactory":
    """获取可视化管理器工厂实例
    
    Returns:
        可视化管理器工厂单例

    """
    factory: VisualizationManagerFactory = VisualizationManagerFactory.get_instance()
    return factory


def get_visualization_manager(
    config: dict[str, Any] | None = None,
    config_manager: Any | None = None,
    **kwargs: Any,
) -> "VisualizationManager":
    """获取可视化管理器实例
    
    Args:
        config: 直接配置字典
        config_manager: 配置管理器实�?        **kwargs: 其他初始化参�?        
    Returns:
        可视化管理器实例

    """
    factory = get_visualization_manager_factory()
    manager = factory.get_instance(
        config=config,
        config_manager=config_manager,
        **kwargs,
    )
    # 确保返回正确的类型
    if VisualizationManager is not None and not isinstance(manager, VisualizationManager):
        raise TypeError(f"Expected VisualizationManager, got {type(manager)}")
    return manager
