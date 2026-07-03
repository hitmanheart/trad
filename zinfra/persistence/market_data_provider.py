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
    """市场数据提供者，包括K线和市场环境数据"""

    def __init__(self, data_manager: object | None = None, market_env_judge: object | None = None) -> None:
        self.logger = logging.getLogger(__name__)

        # 如果没有提供data_manager，使用统一数据管理器
        resolved_data_manager: object
        if data_manager is None:
            resolved_data_manager = get_unified_data_manager()
        else:
            resolved_data_manager = data_manager
        self.data_manager: object = resolved_data_manager

        # zinfra.persistence 只负责数据访问；市场环境判断能力必须由上层显式注入。
        self.market_env_judge = market_env_judge

    def get_all_data(self, symbols: list[str], start_date: str, end_date: str) -> pd.DataFrame:
        """获取指定代码和时间范围内的K线数据
        这是一个代理方法，调用内部DataManager
        """
        if not _has_stock_pool_data(self.data_manager):
            raise TypeError("data_manager must provide get_stock_pool_data")
        return self.data_manager.get_stock_pool_data(symbols, start_date, end_date)

    def get_market_env_history(self, start_date: str, end_date: str) -> pd.DataFrame:
        """获取指定时间范围内的市场环境历史数据

        Args:
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            一个包含市场环境数据的DataFrame

        """
        # 目前返回一个空DataFrame作为占位
        return pd.DataFrame()
