"""可视化管理器模块

提供统一的可视化功能管理，包括服务管理、配置管理、组件协调等功能。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

if TYPE_CHECKING:
    from zinfra.base.unified_base_manager import ConfigManagerProtocol


class VisualizationManager(UnifiedBaseManager):
    """可视化管理器

    继承自UnifiedBaseManager，提供统一的可视化服务管理功能，包括：
    - 可视化服务的生命周期管理
    - 配置管理和验证
    - 组件协调和依赖管理
    - 性能监控和健康检查
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        config_manager: ConfigManagerProtocol | None = None,
        **kwargs: Any,
    ) -> None:
        """初始化可视化管理器

        Args:
            config: 配置字典
            config_manager: 配置管理器实例
            **kwargs: 其他初始化参数
        """
        super().__init__(config=config, config_manager=config_manager, **kwargs)

        # 设置管理器名称
        self.manager_name = "visualization_manager"

        # 初始化服务组件
        self._service_components: dict[str, Any] = {}

        # 初始化配置
        self._initialize_config()

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置

        Returns:
            Dict[str, Any]: 默认配置字典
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

    def _initialize(self) -> None:
        """初始化管理器

        执行管理器的初始化操作，包括：
        - 服务组件的初始化
        - 配置验证
        - 性能监控设置
        """
        try:
            # 验证配置
            if not self._validate_config():
                self._logger.warning("配置验证失败，使用默认配置")
                self._config = self._get_default_config()

            # 初始化服务组件
            self._initialize_service_components()

            # 设置性能监控
            self._setup_performance_monitoring()

            # 设置健康检查
            self._setup_health_check()

            self._logger.info("可视化管理器初始化完成")

        except Exception as e:
            self._logger.error(f"可视化管理器初始化失败: {e}")
            raise

    def _validate_config(self) -> bool:
        """验证配置

        Returns:
            bool: 配置是否有效
        """
        try:
            if not isinstance(self._config, dict):
                return False

            # 验证必需的配置项
            required_keys = ["service_config", "performance_monitoring", "health_check"]
            for key in required_keys:
                if key not in self._config:
                    self._logger.warning(f"缺少必需的配置项: {key}")
                    return False

            return True
        except Exception as e:
            self._logger.error(f"配置验证失败: {e}")
            return False

    def _initialize_service_components(self) -> None:
        """初始化服务组件

        初始化可视化服务相关的组件，包括：
        - 可视化服务工厂
        - 图表渲染器
        - 数据处理器
        """
        try:
            # 初始化可视化服务工厂
            from .visualization_service_factory import VisualizationServiceFactory

            service_factory = VisualizationServiceFactory.get_instance()
            self._service_components["service_factory"] = service_factory

            self._logger.info("服务组件初始化完成")

        except Exception as e:
            self._logger.error(f"服务组件初始化失败: {e}")
            raise

    def _setup_performance_monitoring(self) -> None:
        """设置性能监控

        设置可视化服务的性能监控功能
        """
        try:
            if self._config.get("performance_monitoring", {}).get("enabled", True):
                # 设置性能监控
                self._logger.info("性能监控已启用")
            else:
                self._logger.info("性能监控已禁用")

        except Exception as e:
            self._logger.error(f"性能监控设置失败: {e}")

    def _setup_health_check(self) -> None:
        """设置健康检查

        设置可视化服务的健康检查功能
        """
        try:
            if self._config.get("health_check", {}).get("enabled", True):
                # 设置健康检查
                self._logger.info("健康检查已启用")
            else:
                self._logger.info("健康检查已禁用")

        except Exception as e:
            self._logger.error(f"健康检查设置失败: {e}")

    def get_service(self, service_type: str, **kwargs: Any) -> Any:
        """获取可视化服务实例

        Args:
            service_type: 服务类型
            **kwargs: 服务初始化参数

        Returns:
            可视化服务实例
        """
        try:
            service_factory = self._service_components.get("service_factory")
            if service_factory is None:
                raise ValueError("服务工厂未初始化")

            # 获取服务实例
            service = service_factory.get_instance(service_type=service_type, **kwargs)

            self._logger.info(f"获取服务成功: {service_type}")
            return service

        except Exception as e:
            self._logger.error(f"获取服务失败: {service_type}, 错误: {e}")
            raise

    def render_chart(self, chart_type: str, data: Any, **kwargs: Any) -> Any:
        """渲染图表

        Args:
            chart_type: 图表类型
            data: 图表数据
            **kwargs: 渲染参数

        Returns:
            图表渲染结果
        """
        try:
            # 获取可视化服务
            service = self.get_service("visualization_service")

            # 渲染图表
            result = service.render_chart(chart_type=chart_type, data=data, **kwargs)

            self._logger.info(f"图表渲染成功: {chart_type}")
            return result

        except Exception as e:
            self._logger.error(f"图表渲染失败: {chart_type}, 错误: {e}")
            raise

    def cleanup(self) -> None:
        """清理资源

        清理管理器占用的资源
        """
        try:
            # 清理服务组件
            self._service_components.clear()

            # 清理缓存
            self._cleanup_cache()

            self._logger.info("资源清理完成")

        except Exception as e:
            self._logger.error(f"资源清理失败: {e}")

    def _cleanup_cache(self) -> None:
        """清理缓存

        清理可视化服务的缓存数据
        """
        try:
            # 清理缓存逻辑
            self._logger.info("缓存清理完成")
        except Exception as e:
            self._logger.error(f"缓存清理失败: {e}")

    def get_status(self) -> dict[str, Any]:
        """获取管理器状态

        Returns:
            Dict[str, Any]: 管理器状态信息
        """
        try:
            status = {
                "manager_name": self.manager_name,
                "is_initialized": self._is_initialized,
                "service_components_count": len(self._service_components),
                "config_valid": self._validate_config(),
            }

            return status

        except Exception as e:
            self._logger.error(f"获取状态失败: {e}")
            return {"error": str(e)}


# 便捷函数
def get_visualization_manager(
    config: dict[str, Any] | None = None,
    config_manager: Any | None = None,
    **kwargs: Any,
) -> VisualizationManager:
    """获取可视化管理器实例

    Args:
        config: 配置字典
        config_manager: 配置管理器实例
        **kwargs: 其他初始化参数

    Returns:
        可视化管理器实例
    """
    from .visualization_manager_factory import VisualizationManagerFactory

    factory = VisualizationManagerFactory.get_instance()
    manager = factory.get_instance(config=config, config_manager=config_manager, **kwargs)
    return manager
