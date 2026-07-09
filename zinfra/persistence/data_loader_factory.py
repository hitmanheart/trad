"""数据加载器工厂类

本模块提供统一的数据加载器管理和创建功能，遵循项目标准工厂模式。继承SingletonFactory基类，确保架构一致性和线程安全。
"""

import logging
from collections.abc import Mapping
from threading import RLock
from typing import Protocol, cast, runtime_checkable

from zinfra.base import BaseDataLoader
from zinfra.base.factory_base import SingletonFactory

JsonDict = dict[str, object]


@runtime_checkable
class LoaderStatsProvider(Protocol):
    def get_cache_stats(self) -> Mapping[str, object]:
        ...


class DataLoaderFactoryLike(Protocol):
    def get_loader(
        self,
        name: str,
        config: Mapping[str, object] | None = None,
        force_new: bool = False,
    ) -> BaseDataLoader | None:
        ...

    def get_available_loaders(self) -> list[str]:
        ...


class DataLoaderFactory(SingletonFactory[BaseDataLoader]):
    """数据加载器工厂类

    继承SingletonFactory基类，提供统一的数据加载器创建和管理功能
    - 标准化单例模式管理加载器实例
    - 支持多种数据源的动态注册
    - 统一的配置管理
    - 线程安全的实例创建
    """

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        """初始化工厂"""
        super().__init__(self.__class__.__name__, config)
        self.logger = logging.getLogger(self.__class__.__name__)
        self._loaders: dict[str, BaseDataLoader] = {}
        self._loader_classes: dict[str, type[BaseDataLoader]] = {}
        self._default_configs: dict[str, JsonDict] = {}
        self._lock = RLock()

        # 注册默认的数据加载器类型
        self._register_default_loaders()

    def _create_instance(self, **kwargs: object) -> BaseDataLoader:
        """创建实例的抽象方法实现

        这个方法是SingletonFactory要求的，但DataLoaderFactory使用不同的创建模式
        通过get_loader方法创建具体的加载器实例

        Args:
            **kwargs: 创建参数

        Returns:
            BaseDataLoader实例

        Raises:
            NotImplementedError: 应该使用get_loader方法

        """
        raise NotImplementedError(
            "DataLoaderFactory使用get_loader方法创建具体的加载器实例，"
            "而不是通过_create_instance方法",
        )

    def _register_default_loaders(self) -> None:
        """注册默认的数据加载器类型"""
        try:
            # 注册AkShare加载器
            from trad_data.sources.akshare.akshare_loader import AkshareLoader

            self.register_loader_class("akshare", AkshareLoader)
        except ImportError:
            self.logger.debug("AkshareLoader不可用")

        try:
            # 注册BaoStock加载器
            from trad_data.sources.baostock.baostock_loader import BaostockLoader

            self.register_loader_class("baostock", BaostockLoader)
        except ImportError:
            self.logger.debug("BaostockLoader不可用")

        try:
            # 注册Tushare加载器
            from trad_data.sources.tushare.tushare_loader import TushareLoader

            self.register_loader_class("tushare", TushareLoader)
        except ImportError:
            self.logger.debug("TushareLoader不可用")

    def register_loader_class(
        self,
        name: str,
        loader_class: type[BaseDataLoader],
        default_config: Mapping[str, object] | None = None,
    ) -> None:
        """注册数据加载器类

        Args:
            name: 加载器名称
            loader_class: 加载器类
            default_config: 默认配置

        """
        with self._lock:
            self._loader_classes[name] = loader_class
            if default_config:
                self._default_configs[name] = dict(default_config)
            self.logger.info("注册数据加载器: %s -> %s", name, loader_class.__name__)

    def get_loader(
        self,
        name: str,
        config: Mapping[str, object] | None = None,
        force_new: bool = False,
    ) -> BaseDataLoader | None:
        """获取数据加载器实例
        Args:
            name: 加载器名称
            config: 配置字典
            force_new: 是否强制创建新实例
        Returns:
            数据加载器实例, 如果创建失败返回None
        """
        with self._lock:
            # 如果不强制创建新实例且已存在, 直接返回
            if not force_new and name in self._loaders:
                return self._loaders[name]

            # 检查是否已注册该类型的加载器
            if name not in self._loader_classes:
                self.logger.error("未注册的数据加载器类型: %s", name)
                return None

            try:
                # 合并配置
                final_config = self._default_configs.get(name, {}).copy()
                if config:
                    final_config.update(config)

                # 创建加载器实例
                loader_class = self._loader_classes[name]

                # 根据加载器类型传递正确的参数
                if name == "tushare":
                    # TushareLoader需要TushareConfig对象
                    from trad_data.sources.tushare.tushare_config import TushareConfig

                    tushare_config = TushareConfig.from_unified_config(final_config)
                    loader = loader_class(tushare_config)
                elif name == "akshare":
                    # AkshareLoader不接受任何参数
                    loader = loader_class()
                else:
                    # 其他加载器使用标准的config参数
                    loader = loader_class(config=final_config)

                # 缓存实例
                self._loaders[name] = loader

                self.logger.info("创建数据加载器实例: %s", name)
                return loader

            except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("创建数据加载器失败: %s: %s", name, e)
                return None

    def get_available_loaders(self) -> list[str]:
        """获取可用的数据加载器列表

        Returns:
            可用加载器名称列表

        """
        return list(self._loader_classes.keys())

    def remove_loader(self, name: str) -> bool:
        """移除数据加载器实例
        Args:
            name: 加载器名称
        Returns:
            移除成功返回True
        """
        with self._lock:
            if name in self._loaders:
                del self._loaders[name]
                self.logger.info("移除数据加载器实例: %s", name)
                return True
            return False

    def clear_all_loaders(self) -> None:
        """清空所有数据加载器实例"""
        with self._lock:
            self._loaders.clear()
            self.logger.info("清空所有数据加载器实例")

    def get_loader_stats(self) -> JsonDict:
        """获取所有加载器的统计信息
        Returns:
            统计信息字典
        """
        stats: JsonDict = {}
        with self._lock:
            for name, loader in self._loaders.items():
                try:
                    if isinstance(loader, LoaderStatsProvider):
                        stats[name] = dict(loader.get_cache_stats())
                    else:
                        stats[name] = {"status": "active"}
                except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                    stats[name] = {"error": str(e)}
        return stats

    def set_default_config(self, name: str, config: Mapping[str, object]) -> None:
        """设置默认配置

        Args:
            name: 加载器名称
            config: 配置字典

        """
        with self._lock:
            self._default_configs[name] = dict(config)
            self.logger.info("设置默认配置: %s", name)

    def get_default_config(self, name: str) -> JsonDict:
        """获取默认配置

        Args:
            name: 加载器名称
        Returns:
            默认配置字典

        """
        return self._default_configs.get(name, {}).copy()


_data_loader_factory: DataLoaderFactory | None = None
_factory_lock = RLock()


def get_data_loader_factory() -> DataLoaderFactory:
    """获取全局数据加载器工厂实例
    Returns:
        DataLoaderFactory实例
    """
    global _data_loader_factory
    if _data_loader_factory is None:
        with _factory_lock:
            if _data_loader_factory is None:
                _data_loader_factory = DataLoaderFactory()
    return _data_loader_factory


def resolve_data_loader_factory(
    data_loader_factory: DataLoaderFactoryLike | None = None,
    *,
    owner: object | None = None,
) -> DataLoaderFactoryLike:
    """Resolve data-loader factory: injected, owner, then legacy singleton getter."""
    if data_loader_factory is not None:
        return data_loader_factory

    if owner is not None:
        injected = getattr(owner, "data_loader_factory", None)
        if injected is not None:
            return cast(DataLoaderFactoryLike, injected)
        injected_private = getattr(owner, "_data_loader_factory", None)
        if injected_private is not None:
            return cast(DataLoaderFactoryLike, injected_private)

    return get_data_loader_factory()


def get_loader(
    name: str,
    config: Mapping[str, object] | None = None,
    force_new: bool = False,
) -> BaseDataLoader | None:
    """便捷函数: 获取数据加载器实例
    Args:
        name: 加载器名称
        config: 配置字典
        force_new: 是否强制创建新实例
    Returns:
        数据加载器实例
    """
    factory = get_data_loader_factory()
    return factory.get_loader(name, config, force_new)


def register_loader(
    name: str,
    loader_class: type[BaseDataLoader],
    default_config: Mapping[str, object] | None = None,
) -> None:
    """便捷函数: 注册数据加载器类

    Args:
        name: 加载器名称
        loader_class: 加载器类
        default_config: 默认配置

    """
    factory = get_data_loader_factory()
    factory.register_loader_class(name, loader_class, default_config)
