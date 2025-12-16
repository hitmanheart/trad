"""统一数据管理器工厂类

本模块提供统一的数据管理器创建和管理功能，遵循项目标准工厂模式。
继承SingletonFactory基类，确保架构一致性和线程安全。
实现Share层IDataManagerFactory接口，解决循环依赖问题。
"""

import logging
from threading import RLock
from typing import Any

from share.interfaces.i_data_manager_factory import IDataManagerFactory
from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from zinfra.base.factory_base import SingletonFactory


class UnifiedDataManagerFactory(SingletonFactory[IUnifiedDataManager], IDataManagerFactory):
    """UnifiedDataManager工厂类

    基于SingletonFactory实现，支持：
    - 单例模式：默认返回单例实例
    - 多实例管理：通过instance_key参数管理命名实例
    - 强制新建：通过force_new参数强制创建新实例
    - 递归防护：防止循环创建导致的无限递归
    - Share层接口：实现IDataManagerFactory接口
    """

    # 类级别的多实例管理
    _managers: dict[str, IUnifiedDataManager] = {}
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

    def _create_instance(self, **kwargs) -> IUnifiedDataManager:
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
            # 延迟导入避免循环依赖
            from zinfra.persistence.unified_data_manager import UnifiedDataManager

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

    def get_instance(
        self, instance_key: str = "default", create_if_not_exists: bool = True, **kwargs
    ) -> IUnifiedDataManager:
        """获取UnifiedDataManager实例（实例方法）

        Args:
            instance_key: 实例键名，用于多实例管理
            create_if_not_exists: 如果不存在是否创建，默认为True
            **kwargs: 传递给UnifiedDataManager的参数

        Returns:
            IUnifiedDataManager: 数据管理器实例
        """
        with self._managers_lock:
            if instance_key in self._managers:
                return self._managers[instance_key]

            if create_if_not_exists:
                manager = self._create_instance(**kwargs)
                self._managers[instance_key] = manager
                return manager

            return None

    @classmethod
    def get_instance_static(
        cls,
        instance_key: str = "default",
        force_new: bool = False,
        **kwargs,
    ) -> IUnifiedDataManager:
        """静态方法获取实例

        Args:
            instance_key: 实例键，默认为"default"
            force_new: 是否强制创建新实例，默认为False
            **kwargs: 额外参数

        Returns:
            IUnifiedDataManager: 数据管理器实例
        """
        factory = cls._get_singleton()
        return factory.get_instance(instance_key, True, **kwargs)

    def create_instance(
        self,
        base_path: str | None = None,
        cache_dir: str | None = None,
        data_loader: Any = None,
        config: dict[str, Any] | None = None,
        **kwargs
    ) -> IUnifiedDataManager:
        """创建数据管理器实例（Share层接口实现）

        Args:
            base_path: 数据存储基础路径
            cache_dir: 缓存目录路径
            data_loader: 数据加载器实例
            config: 配置字典
            **kwargs: 其他参数

        Returns:
            新的数据管理器实例
        """
        create_kwargs = {
            "base_path": base_path,
            "cache_dir": cache_dir,
            "data_loader": data_loader,
            "config": config or {},
            **kwargs
        }
        return self._create_instance(**create_kwargs)

    def reset_factory(self) -> None:
        """重置工厂状态（Share层接口实现）"""
        self.clear_instances()

    def get_all_instances(self) -> dict[str, IUnifiedDataManager]:
        """获取所有管理的实例（Share层接口实现）

        Returns:
            实例字典，键为instance_key，值为实例
        """
        with self._managers_lock:
            result = dict(self._managers)
            if self._instance is not None:
                result["default"] = self._instance
            return result

    def remove_instance(self, instance_key: str = "default") -> bool:
        """移除指定实例（Share层接口实现）

        Args:
            instance_key: 实例标识键

        Returns:
            是否成功移除
        """
        if instance_key == "default":
            if self._instance is not None:
                self._instance = None
                return True
            return False

        with self._managers_lock:
            if instance_key in self._managers:
                del self._managers[instance_key]
                return True
            return False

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


def get_unified_data_manager_factory() -> IDataManagerFactory:
    """获取全局统一数据管理器工厂实例
    Returns:
        IDataManagerFactory实例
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
