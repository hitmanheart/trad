"""股票基础信息服务接口定义"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

import pandas as pd


class CacheStrategy(Enum):
    """缓存策略枚举"""

    MEMORY_ONLY = "memory_only"  # 仅内存缓存
    FILE_ONLY = "file_only"  # 仅文件缓存
    MEMORY_AND_FILE = "memory_and_file"  # 内存+文件双层缓存


@dataclass
class StockBasicInfo:
    """股票基础信息数据类"""

    symbol: str
    name: str
    exchange: str
    list_date: str | None = None
    delist_date: str | None = None
    status: str = "L"  # L-上市 D-退市 P-暂停


@dataclass
class CacheMetrics:
    """缓存性能指标"""

    total_requests: int = 0
    cache_hits: int = 0
    api_calls: int = 0
    avg_response_time: float = 0.0
    cache_hit_rate: float = 0.0


class IStockBasicInfoService(ABC):
    """股票基础信息服务接口"""

    @abstractmethod
    def get_all_stocks(
        self,
        exchange: str = "",
        list_status: str = "L",
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """获取所有股票基础信息"""
        pass

    @abstractmethod
    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:
        """按交易所获取股票信息"""
        pass

    @abstractmethod
    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """刷新缓存"""
        pass

    @abstractmethod
    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """清空缓存"""
        pass

    @abstractmethod
    def get_cache_metrics(self) -> CacheMetrics:
        """获取缓存性能指标"""
        pass

    @abstractmethod
    def validate_data_consistency(self) -> bool:
        """验证数据一致性"""
        pass
