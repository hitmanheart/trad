import logging
from typing import Protocol, TypeGuard

import pandas as pd

from zinfra.persistence.unified_data_manager import get_unified_data_manager


class _StockPoolDataManager(Protocol):
    def get_stock_pool_data(
        self, symbols: list[str], start_date: str, end_date: str
    ) -> pd.DataFrame: ...


def _has_stock_pool_data(value: object) -> TypeGuard[_StockPoolDataManager]:
    return callable(getattr(value, "get_stock_pool_data", None))


class MarketDataProvider:
    """市场 K 线数据提供者。"""

    def __init__(self, data_manager: object | None = None) -> None:
        self.logger = logging.getLogger(__name__)

        # 如果没有提供data_manager，使用统一数据管理器
        resolved_data_manager: object
        if data_manager is None:
            resolved_data_manager = get_unified_data_manager()
        else:
            resolved_data_manager = data_manager
        self.data_manager: object = resolved_data_manager

    def get_all_data(self, symbols: list[str], start_date: str, end_date: str) -> pd.DataFrame:
        """获取指定代码和时间范围内的K线数据
        这是一个代理方法，调用内部DataManager
        """
        if not _has_stock_pool_data(self.data_manager):
            raise TypeError("data_manager must provide get_stock_pool_data")
        return self.data_manager.get_stock_pool_data(symbols, start_date, end_date)
