"""数据管理器接口定义

定义统一的数据访问接口, 实现数据层与业务层的解耦.
"""

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class IDataManager(ABC):
    """数据管理器接口"""

    @abstractmethod
    def get_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """获取股票数据"""
        pass

    @abstractmethod
    def get_index_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """获取指数数据"""
        pass

    @abstractmethod
    def get_available_symbols(self, data_type: str = "stock") -> list[str]:
        """获取可用的股票/指数代码列表"""
        pass

    @abstractmethod
    def clear_cache(self, symbol: str | None = None) -> None:
        """清理缓存"""
        pass

    @abstractmethod
    def get_cache_info(self) -> dict[str, Any]:
        """获取缓存信息"""
        pass
