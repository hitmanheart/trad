"""统一数据管理器工厂

提供统一的数据管理器创建和配置接口, 简化依赖注入和实例管理.
支持多种创建模式: 单例、独立实例、测试实例等.
"""

import logging
from typing import Any

from core.unified_data_manager import UnifiedDataManager, get_unified_data_manager
from trad_data.loader.data_loader import DataLoader


class DataManagerFactory:
    """数据管理器工厂类

    统一管理所有数据管理器的创建和配置, 提供:
    - 单例模式管理
    - 测试实例创建
    - 配置注入
    - 依赖管理
    """

    _instances: dict[str, Any] = {}
    _logger = logging.getLogger(__name__)

    @classmethod
    def get_unified_data_manager(
        cls, singleton: bool = True, instance_key: str | None = None, **kwargs
    ) -> UnifiedDataManager:
        """获取统一数据管理器实例

        Args:
            singleton: 是否使用单例模式
            instance_key: 实例键名（用于命名实例）
            **kwargs: 传递给数据管理器的参数

        Returns:
            UnifiedDataManager实例
        """
        if singleton and not instance_key:
            # 使用全局单例
            return get_unified_data_manager(**kwargs)

        # 使用命名实例或创建新实例
        key = instance_key or f"unified_{id(kwargs)}"

        if key not in cls._instances:
            cls._instances[key] = UnifiedDataManager(**kwargs)
            cls._logger.info(f"创建新的统一数据管理器实例: {key}")

        return cls._instances[key]

    @classmethod
    def get_enhanced_data_manager(
        cls, singleton: bool = True, instance_key: str | None = None, **kwargs
    ) -> UnifiedDataManager:
        """获取增强数据管理器实例（已废弃, 请使用get_unified_data_manager）

        Args:
            singleton: 是否使用单例模式
            instance_key: 实例键名（用于命名实例）
            **kwargs: 传递给数据管理器的参数

        Returns:
            UnifiedDataManager实例
        """
        import warnings

        warnings.warn(
            "get_enhanced_data_manager() 已废弃, 请使用 get_unified_data_manager()",
            DeprecationWarning,
            stacklevel=2,
        )
        return cls.get_unified_data_manager(
            singleton=singleton, instance_key=instance_key, **kwargs
        )

    @classmethod
    def get_data_loader(
        cls, singleton: bool = True, instance_key: str | None = None, **kwargs
    ) -> DataLoader:
        """获取数据加载器实例

        Args:
            singleton: 是否使用单例模式
            instance_key: 实例键名
            **kwargs: 初始化参数

        Returns:
            DataLoader实例
        """
        if singleton and not instance_key:
            # 使用DataLoader的单例模式, 但需要处理source参数
            if kwargs:
                # 如果有参数（如source）, 需要重置实例以应用新参数
                DataLoader.reset_instance()
                DataLoader._instance = DataLoader(**kwargs)
            return DataLoader.get_instance()

        key = instance_key or f"data_loader_{id(kwargs)}"

        if key not in cls._instances:
            cls._instances[key] = DataLoader(**kwargs)
            cls._logger.info(f"创建新的数据加载器实例: {key}")

        return cls._instances[key]

    @classmethod
    def create_test_data_manager(
        cls, base_path: str | None = None, cache_dir: str | None = None, **kwargs
    ) -> UnifiedDataManager:
        """创建测试用数据管理器实例

        Args:
            base_path: 测试数据路径
            cache_dir: 测试缓存路径
            **kwargs: 其他初始化参数

        Returns:
            测试用UnifiedDataManager实例
        """
        test_config = {
            "base_path": base_path or "test_data",
            "cache_dir": cache_dir or "test_cache",
            "enable_cache": False,  # 测试时禁用缓存
            **kwargs,
        }

        return UnifiedDataManager(**test_config)

    @classmethod
    def create_configured_manager(
        cls, config: dict[str, Any], manager_type: str = "enhanced", **kwargs
    ) -> UnifiedDataManager | DataLoader:
        """根据配置创建数据管理器

        Args:
            config: 配置字典
            manager_type: 管理器类型 ('enhanced', 'loader')
            **kwargs: 额外参数

        Returns:
            配置好的数据管理器实例
        """
        merged_config = {**config, **kwargs}

        if manager_type == "enhanced":
            return cls.get_unified_data_manager(singleton=False, **merged_config)
        elif manager_type == "loader":
            return cls.get_data_loader(singleton=False, **merged_config)
        else:
            raise ValueError(f"不支持的管理器类型: {manager_type}")

    @classmethod
    def reset_instances(cls, instance_key: str | None = None) -> None:
        """重置实例缓存

        Args:
            instance_key: 要重置的实例键名, None表示重置所有
        """
        if instance_key:
            if instance_key in cls._instances:
                del cls._instances[instance_key]
                cls._logger.info(f"重置实例: {instance_key}")
        else:
            cls._instances.clear()
            cls._logger.info("重置所有实例")

    @classmethod
    def get_instance_info(cls) -> dict[str, str]:
        """获取当前实例信息

        Returns:
            实例信息字典
        """
        return {key: str(type(instance).__name__) for key, instance in cls._instances.items()}

    @classmethod
    def configure_for_testing(cls) -> None:
        """配置工厂用于测试环境

        重置所有实例并设置测试模式
        """
        cls.reset_instances()
        # 可以在这里添加测试特定的配置
        cls._logger.info("工厂已配置为测试模式")


# 便捷函数
def get_data_manager(singleton: bool = True, **kwargs) -> UnifiedDataManager:
    """获取数据管理器的便捷函数

    Args:
        singleton: 是否使用单例模式
        **kwargs: 初始化参数

    Returns:
        EnhancedDataManager实例
    """
    return DataManagerFactory.get_unified_data_manager(singleton=singleton, **kwargs)


def get_loader(singleton: bool = True, **kwargs) -> DataLoader:
    """获取数据加载器的便捷函数

    Args:
        singleton: 是否使用单例模式
        **kwargs: 初始化参数

    Returns:
        DataLoader实例
    """
    return DataManagerFactory.get_data_loader(singleton=singleton, **kwargs)


def create_test_manager(**kwargs) -> UnifiedDataManager:
    """创建测试数据管理器的便捷函数

    Args:
        **kwargs: 初始化参数

    Returns:
        测试用UnifiedDataManager实例
    """
    return DataManagerFactory.create_test_data_manager(**kwargs)
