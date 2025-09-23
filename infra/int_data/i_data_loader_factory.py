"""数据加载器工厂接口定义

定义数据加载器和管理器的工厂接口, 实现数据层的可扩展性.
"""

from abc import ABC, abstractmethod

# 延迟导入避免循环依赖
from typing import TYPE_CHECKING, Any, Optional

import pandas as pd

if TYPE_CHECKING:
    from .i_data_manager import IDataManager


class IDataLoader(ABC):
    """数据加载器接口
    定义数据加载的基本接口, 支持多种数据源的统一加载"""

    @abstractmethod
    def load_from_source(self, **kwargs) -> pd.DataFrame:
        """从数据源加载数据
        Args:
            **kwargs: 数据加载参数

        Returns:
            加载的数据DataFrame"""
        pass

    @abstractmethod
    def validate_data(self, data: pd.DataFrame) -> bool:
        """验证数据格式和完整性
        Args:
            data: 待验证的数据

        Returns:
            数据是否有效"""
        pass


class IDataLoaderFactory(ABC):
    """数据加载器工厂接口
    定义数据加载器的创建和管理接口, 支持    - 加载器注册和获取
    - 配置管理
    - 生命周期管理
    """

    @abstractmethod
    def register_loader(
        self,
        loader_type: str,
        loader_class: type[IDataLoader],
        config: dict[str, Any] | None = None,
    ) -> bool:
        """注册数据加载器
        Args:
            loader_type: 加载器类型标            loader_class: 加载器类
            config: 配置参数

        Returns:
            是否注册成功
        """
        pass

    @abstractmethod
    def get_loader(self, loader_type: str, **kwargs) -> IDataLoader | None:
        """获取数据加载器实例
        Args:
            loader_type: 加载器类            **kwargs: 实例化参
        Returns:
            加载器实例, 失败返回None
        """
        pass

    @abstractmethod
    def get_available_loaders(self) -> dict[str, type[IDataLoader]]:
        """获取可用的加载器类型

        Returns:
            加载器类型映射字"""
        pass

    @abstractmethod
    def configure_loader(self, loader_type: str, config: dict[str, Any]) -> bool:
        """配置加载器
        Args:
            loader_type: 加载器类            config: 配置参数

        Returns:
            是否配置成功
        """
        pass

    @abstractmethod
    def remove_loader(self, loader_type: str) -> bool:
        """移除加载器注
        Args:
            loader_type: 加载器类
        Returns:
            是否移除成功
        """
        pass


class IDataManagerFactory(ABC):
    """数据管理器工厂接口
    定义数据管理器的创建和管理接口"""

    @abstractmethod
    def create_data_manager(
        self, manager_type: str = "unified", config: dict[str, Any] | None = None, **kwargs
    ) -> Optional["IDataManager"]:
        """创建数据管理器实例
        Args:
            manager_type: 管理器类
            config: 配置参数
            **kwargs: 其他参数

        Returns:
            数据管理器实例"""
        pass

    @abstractmethod
    def get_singleton_manager(
        self, manager_type: str = "unified", **kwargs
    ) -> Optional["IDataManager"]:
        """获取单例数据管理器
        Args:
            manager_type: 管理器类
            **kwargs: 配置参数

        Returns:
            单例管理器实例"""
        pass

    @abstractmethod
    def configure_manager(self, manager_type: str, config: dict[str, Any]) -> bool:
        """配置数据管理器
        Args:
            manager_type: 管理器类            config: 配置参数

        Returns:
            是否配置成功
        """
        pass
