from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class DataInterface(ABC):
    """
    数据源接口，定义了所有数据加载器必须遵循的通用方法。
    统一使用symbol参数，支持股票和指数代码格式（如：000001.SZ, 000001.SH）
    """

    def __init__(self, cfg: Any = None) -> None:
        self.cfg = cfg

    @abstractmethod
    def load_stock_daily(
        self, symbol: str, start_date: str, end_date: str, **kwargs: Any
    ) -> pd.DataFrame | None:
        """
        加载股票日线数据。
        
        Args:
            symbol: 股票代码，支持格式：000001.SZ, 000001.SH 或 6位数字
            start_date: 开始日期，格式：YYYY-MM-DD
            end_date: 结束日期，格式：YYYY-MM-DD
            **kwargs: 其他参数
            
        Returns:
            包含symbol字段的DataFrame或None
        """
        raise NotImplementedError

    @abstractmethod
    def load_stock_minute(self, symbol: str, **kwargs: Any) -> pd.DataFrame | None:
        """
        加载股票分钟线数据。
        
        Args:
            symbol: 股票代码，支持格式：000001.SZ, 000001.SH 或 6位数字
            **kwargs: 其他参数
            
        Returns:
            包含symbol字段的DataFrame或None
        """
        raise NotImplementedError

    @abstractmethod
    def load_index_daily(
        self, symbol: str, start_date: str, end_date: str, **kwargs: Any
    ) -> pd.DataFrame | None:
        """
        加载指数日线数据。
        
        Args:
            symbol: 指数代码，支持格式：000001.SH, 399001.SZ 等
            start_date: 开始日期，格式：YYYY-MM-DD
            end_date: 结束日期，格式：YYYY-MM-DD
            **kwargs: 其他参数
            
        Returns:
            包含symbol字段的DataFrame或None
        """
        raise NotImplementedError
