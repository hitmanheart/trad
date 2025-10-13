#!/usr/bin/env python3
"""可视化服务工厂类

提供可视化服务的单例工厂实现，遵循项目统一架构设计，支持配置驱动的服务创建和依赖注入。
核心功能:
1. 单例模式的可视化服务创建
2. 配置驱动的服务初始化
3. 统一的工厂基础设施集成
4. 服务生命周期管理
"""

from typing import TYPE_CHECKING, Any, TypeVar

from zinfra.base.factory_base import SingletonFactory
from zinfra.logging import get_logger

if TYPE_CHECKING:
    from .visualization_service import VisualizationService

T = TypeVar("T", bound="VisualizationService")
logger = get_logger(__name__)


class VisualizationServiceFactory(SingletonFactory[T]):  # type: ignore
    """可视化服务工厂类
    
    继承 SingletonFactory 基类，提供可视化服务的单例创建功能。
    支持配置驱动的服务初始化和依赖注入。
    """

    def __init__(self) -> None:
        """初始化可视化服务工厂"""
        super().__init__()
        self.logger = logger

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置
        
        Args:
            key: 配置键
            default: 默认值
            
        Returns:
            配置值

        """
        if not hasattr(self, "_config") or self._config is None:
            return default
        return self._config.get(key, default)

    def _create_instance(self, **kwargs: Any) -> T:
        """创建可视化服务实例
        
        Args:
            **kwargs: 额外的创建参数
            
        Returns:
            T: 可视化服务实例
            
        Raises:
            ImportError: 当可视化服务类无法导入时
            Exception: 当服务创建失败时

        """
        try:
            # 延迟导入避免循环依赖
            from .visualization_service import VisualizationService

            # 获取可视化配置
            config = self.get_config("visualization", {})

            # 创建服务实例
            service = VisualizationService(
                service_name="visualization_service",
                config_manager=None,  # 使用默认配置管理器
                **kwargs,
            )

            self.logger.info(
                f"可视化服务创建成功: {service.service_name}",
                extra={
                    "factory_name": self.__class__.__name__,
                    "service_type": "VisualizationService",
                    "config_keys": list(config.keys()) if config else [],
                },
            )

            return service

        except ImportError as e:
            self.logger.error(f"无法导入可视化服务类: {e}")
            raise ImportError(f"可视化服务类导入失败: {e}") from e
        except Exception as e:
            self.logger.error(f"可视化服务创建失败: {e}")
            raise Exception(f"可视化服务创建失败: {e}") from e

    def get_service_config(self) -> dict[str, Any]:
        """获取服务配置
        
        Returns:
            dict: 可视化服务配置

        """
        config = self.get_config("visualization", {})
        if isinstance(config, dict):
            return config
        return {}

    def validate_service_config(self) -> bool:
        """验证服务配置
        
        Returns:
            bool: 配置是否有效

        """
        try:
            config = self.get_service_config()

            # 基本配置验证
            required_sections = ["evolution_visualization", "system_visualization"]
            for section in required_sections:
                if section not in config:
                    self.logger.warning(f"缺少必需的配置节: {section}")
                    return False

            # 进化可视化配置验证
            evolution_config = config.get("evolution_visualization", {})
            if not isinstance(evolution_config.get("chart_config"), dict):
                self.logger.warning("进化可视化图表配置无效")
                return False

            # 系统可视化配置验证
            system_config = config.get("system_visualization", {})
            if not isinstance(system_config.get("theme"), dict):
                self.logger.warning("系统可视化主题配置无效")
                return False

            self.logger.info("可视化服务配置验证通过")
            return True

        except Exception as e:
            self.logger.error(f"配置验证失败: {e}")
            return False

    def reset_service(self) -> "VisualizationServiceFactory[T]":
        """重置服务实例
        
        清除当前服务实例，下次获取时将重新创建。
        
        Returns:
            VisualizationServiceFactory: 返回工厂实例以支持方法链式调用

        """
        self.reset_instance()
        self.logger.info("可视化服务实例已重置")
        return self


# 全局工厂实例获取函数
def get_visualization_service_factory() -> VisualizationServiceFactory["VisualizationService"]:
    """获取可视化服务工厂实例
    
    Returns:
        VisualizationServiceFactory: 工厂实例

    """
    factory: VisualizationServiceFactory[VisualizationService] = (
        VisualizationServiceFactory.get_instance()
    )
    return factory


# 便捷函数：直接获取可视化服务
def get_visualization_service() -> "VisualizationService":
    """获取可视化服务实例
    
    Returns:
        VisualizationService: 可视化服务实例

    """
    factory = get_visualization_service_factory()
    service: VisualizationService = factory.get_instance()
    return service


__all__ = [
    "VisualizationServiceFactory",
    "get_visualization_service",
    "get_visualization_service_factory",
]
