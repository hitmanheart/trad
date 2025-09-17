from abc import ABC, abstractmethod

import pandas as pd


class DataInterface(ABC):
    """
    数据源接口，定义了所有数据加载器必须遵循的通用方法。
    """

    def __init__(self, cfg=None):
        self.cfg = cfg

    @abstractmethod
    def load_stock_daily(
        self, stock_code: str, start_date: str, end_date: str, **kwargs
    ) -> pd.DataFrame | None:
        """
        加载股票日线数据。
        """
        raise NotImplementedError

    @abstractmethod
    def load_stock_minute(self, stock_code: str, **kwargs) -> pd.DataFrame | None:
        """
        加载股票分钟线数据。
        """
        raise NotImplementedError

    @abstractmethod
    def load_index_daily(
        self, index_code: str, start_date: str, end_date: str, **kwargs
    ) -> pd.DataFrame | None:
        """
        加载指数日线数据。
        """
        raise NotImplementedError
