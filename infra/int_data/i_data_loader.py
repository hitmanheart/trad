"""数据加载器接口定义

定义数据加载器的抽象接口, 实现工厂与具体实现的解耦.
"""

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class IDataLoader(ABC):
    """数据加载器接口"""

    @abstractmethod
    def get_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        **kwargs,
    ) -> pd.DataFrame:
        """
        获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            股票数据DataFrame
        """
        pass

    @abstractmethod
    def get_index_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        **kwargs,
    ) -> pd.DataFrame:
        """
        获取指数数据

        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            指数数据DataFrame
        """
        pass

    @abstractmethod
    def get_available_symbols(self, data_type: str = "stock") -> list[str]:
        """
        获取可用的股票/指数代码列表

        Args:
            data_type: 数据类型 ("stock", "index", "fund")

        Returns:
            代码列表
        """
        pass

    @abstractmethod
    def clear_cache(self, symbol: str | None = None) -> None:
        """
        清理缓存

        Args:
            symbol: 股票代码, None表示清理所有缓存
        """
        pass

    @abstractmethod
    def get_cache_info(self) -> dict[str, Any]:
        """
        获取缓存信息

        Returns:
            缓存统计信息
        """
        pass


class IDataLoaderFactory(ABC):
    """数据加载器工厂接口"""

    @abstractmethod
    def create_data_loader(self, source: str | None = None, **kwargs) -> IDataLoader:
        """
        创建数据加载器实例

        Args:
            source: 数据
            **kwargs: 其他参数

        Returns:
            数据加载器实例
        """
        pass

    @abstractmethod
    def get_singleton_loader(self, source: str | None = None, **kwargs) -> IDataLoader:
        """
        获取单例数据加载器实例

        Args:
            source: 数据
            **kwargs: 其他参数

        Returns:
            数据加载器单例实例
        """
        pass

    @abstractmethod
    def reset_singleton(self) -> None:
        """重置单例实例"""
        pass
