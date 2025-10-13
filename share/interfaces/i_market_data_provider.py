"""市场数据提供者接口定义

定义统一的市场数据获取抽象接口，支持股票、指数、期货等多种金融数据的获取。
通过接口抽象实现市场数据提供者与业务层的解耦。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

import pandas as pd


class DataFrequency(Enum):
    """数据频率枚举"""

    TICK = "tick"
    MINUTE_1 = "1min"
    MINUTE_5 = "5min"
    MINUTE_15 = "15min"
    MINUTE_30 = "30min"
    HOUR_1 = "1h"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class MarketType(Enum):
    """市场类型枚举"""

    STOCK = "stock"
    INDEX = "index"
    FUTURE = "future"
    OPTION = "option"
    BOND = "bond"
    FUND = "fund"
    CRYPTO = "crypto"


@dataclass
class MarketDataRequest:
    """市场数据请求"""

    symbols: list[str]
    start_date: str
    end_date: str
    frequency: DataFrequency = DataFrequency.DAILY
    market_type: MarketType = MarketType.STOCK
    fields: list[str] | None = None
    adjust: bool = True
    metadata: dict[str, Any] = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}
        if self.fields is None:
            self.fields = ["open", "high", "low", "close", "volume"]


@dataclass
class MarketDataResponse:
    """市场数据响应"""

    request_id: str
    data: pd.DataFrame
    symbols: list[str]
    start_date: str
    end_date: str
    frequency: DataFrequency
    market_type: MarketType
    total_records: int
    created_at: datetime
    metadata: dict[str, Any]


class IMarketDataProvider(ABC):
    """市场数据提供者接口
    
    定义统一的市场数据获取接口，支持:
    - 多种金融产品数据获取
    - 多种数据频率和时间范围
    - 数据质量检查和验证
    - 缓存和性能优化
    """

    @abstractmethod
    def get_data(self, request: MarketDataRequest) -> MarketDataResponse:
        """获取市场数据
        
        Args:
            request: 市场数据请求
            
        Returns:
            市场数据响应

        """

    @abstractmethod
    def get_stock_data(self, symbols: list[str], start_date: str, end_date: str,
                      frequency: DataFrequency = DataFrequency.DAILY,
                      adjust: bool = True) -> pd.DataFrame:
        """获取股票数据
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            adjust: 是否复权
            
        Returns:
            股票数据DataFrame

        """

    @abstractmethod
    def get_index_data(self, symbols: list[str], start_date: str, end_date: str,
                      frequency: DataFrequency = DataFrequency.DAILY) -> pd.DataFrame:
        """获取指数数据
        
        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            
        Returns:
            指数数据DataFrame

        """

    @abstractmethod
    def get_all_data(self, symbols: list[str], start_date: str, end_date: str,
                    market_type: MarketType = MarketType.STOCK,
                    frequency: DataFrequency = DataFrequency.DAILY) -> pd.DataFrame:
        """获取所有类型数据
        
        Args:
            symbols: 代码列表
            start_date: 开始日期
            end_date: 结束日期
            market_type: 市场类型
            frequency: 数据频率
            
        Returns:
            市场数据DataFrame

        """

    @abstractmethod
    def get_market_calendar(self, start_date: str, end_date: str) -> list[str]:
        """获取交易日历
        
        Args:
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            交易日期列表

        """

    @abstractmethod
    def get_symbol_info(self, symbols: list[str]) -> dict[str, dict[str, Any]]:
        """获取标的信息
        
        Args:
            symbols: 标的代码列表
            
        Returns:
            标的信息字典

        """

    @abstractmethod
    def validate_symbols(self, symbols: list[str], market_type: MarketType) -> dict[str, bool]:
        """验证标的代码
        
        Args:
            symbols: 标的代码列表
            market_type: 市场类型
            
        Returns:
            验证结果字典

        """

    @abstractmethod
    def get_latest_data(self, symbols: list[str],
                       market_type: MarketType = MarketType.STOCK) -> pd.DataFrame:
        """获取最新数据
        
        Args:
            symbols: 标的代码列表
            market_type: 市场类型
            
        Returns:
            最新数据DataFrame

        """

    @abstractmethod
    def check_data_availability(
        self, symbols: list[str], start_date: str, end_date: str,
        market_type: MarketType = MarketType.STOCK,
    ) -> dict[str, dict[str, Any]]:
        """检查数据可用性
        
        Args:
            symbols: 标的代码列表
            start_date: 开始日期
            end_date: 结束日期
            market_type: 市场类型
            
        Returns:
            数据可用性信息

        """

    @abstractmethod
    def get_supported_frequencies(self, market_type: MarketType) -> list[DataFrequency]:
        """获取支持的数据频率
        
        Args:
            market_type: 市场类型
            
        Returns:
            支持的频率列表

        """
