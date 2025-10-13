"""统一数据管理器工厂类

本模块提供统一的数据管理器创建和管理功能，遵循项目标准工厂模式。
继承SingletonFactory基类，确保架构一致性和线程安全。
"""

import logging
from threading import RLock

from zinfra.base.factory_base import SingletonFactory
from zinfra.persistence.unified_data_manager import UnifiedDataManager


class UnifiedDataManagerFactory(SingletonFactory[UnifiedDataManager]):
    """UnifiedDataManager工厂类

    基于SingletonFactory实现，支持：
    - 单例模式：默认返回单例实例
    - 多实例管理：通过instance_key参数管理命名实例
    - 强制新建：通过force_new参数强制创建新实例
    - 递归防护：防止循环创建导致的无限递归
    """

    # 类级别的多实例管理
    _managers: dict[str, UnifiedDataManager] = {}
    _managers_lock = RLock()

    # 递归防护机制
    _creating = False
    _creation_lock = RLock()

    def __init__(self, config: dict = None):
        """初始化工厂

        Args:
            config: 配置字典

        """
        super().__init__(config or {})
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.info(f"初始化{self.__class__.__name__}")

    def _create_instance(self, **kwargs) -> UnifiedDataManager:
        """创建UnifiedDataManager实例

        Args:
            **kwargs: 传递给UnifiedDataManager的参数

        Returns:
            UnifiedDataManager实例

        Raises:
            RuntimeError: 检测到递归创建时抛出

        """
        # 递归防护检查
        with self._creation_lock:
            if self._creating:
                error_msg = "检测到UnifiedDataManager递归创建，可能存在循环依赖。请检查初始化逻辑。"
                self.logger.error(error_msg)
                raise RuntimeError(error_msg)

            self._creating = True

        try:
            # 获取配置 - 如果是类方法调用，使用默认配置
            base_config = getattr(self, "config", {})
            merged_config = {**base_config, **kwargs.get("config", {})}
            kwargs["config"] = merged_config

            self.logger.info(f"创建UnifiedDataManager实例，配置: {merged_config}")
            return UnifiedDataManager(**kwargs)
        except Exception as e:
            self.logger.error(f"创建UnifiedDataManager实例失败: {e}")
            raise
        finally:
            # 确保在任何情况下都重置创建标志
            with self._creation_lock:
                self._creating = False

    @classmethod
    def get_instance(
        cls,
        instance_key: str = None,
        force_new: bool = False,
        **kwargs,
    ) -> UnifiedDataManager:
        """获取UnifiedDataManager实例

        支持单例模式和多实例模式:
        - 默认返回单例实例
        - 传入instance_key可获取命名实例
        - 传入force_new=True强制创建新实例

        Args:
            instance_key: 实例键名，用于多实例管理
            force_new: 是否强制创建新实例
            **kwargs: 传递给UnifiedDataManager的参数

        Returns:
            UnifiedDataManager实例

        """
        # 如果指定了实例键，使用多实例管理
        if instance_key:
            with cls._managers_lock:
                if not force_new and instance_key in cls._managers:
                    return cls._managers[instance_key]

                # 创建新的命名实例
                factory = cls()
                manager = factory._create_instance(**kwargs)
                cls._managers[instance_key] = manager
                return manager

        # 使用基类的单例机制
        if force_new:
            # 强制创建新实例时，先清除现有实例
            cls._instance = None

        return super().get_instance(**kwargs)

    @classmethod
    def clear_instances(cls) -> None:
        """清除所有实例（主要用于测试）"""
        with cls._managers_lock:
            cls._managers.clear()
            cls._instance = None
            # 重置递归防护标志
            with cls._creation_lock:
                cls._creating = False
            logging.getLogger(cls.__name__).info("清除所有UnifiedDataManager实例")

    @classmethod
    def get_instance_count(cls) -> int:
        """获取当前实例数量"""
        count = len(cls._managers)
        if cls._instance is not None:
            count += 1
        return count

    @classmethod
    def get_instance_keys(cls) -> list[str]:
        """获取所有实例键名"""
        return list(cls._managers.keys())


# 全局工厂实例管理
_factory_instance = None
_factory_lock = RLock()


def get_unified_data_manager_factory() -> UnifiedDataManagerFactory:
    """获取全局统一数据管理器工厂实例
    Returns:
        UnifiedDataManagerFactory实例
    """
    global _factory_instance
    if _factory_instance is None:
        with _factory_lock:
            if _factory_instance is None:
                _factory_instance = UnifiedDataManagerFactory()
    return _factory_instance


def reset_unified_data_manager_factory() -> None:
    """重置全局工厂实例（主要用于测试）"""
    global _factory_instance
    with _factory_lock:
        if _factory_instance:
            _factory_instance.clear_instances()
        _factory_instance = None
