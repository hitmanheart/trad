"""股票基础信息服务接口定义

统一的股票基础信息获取抽象接口, 解决重复获取问题采用单一数据架构, 提供高性能缓存机制"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

import pandas as pd


class CacheStrategy(Enum):
    """缓存策略枚举"""

    MEMORY_ONLY = "memory_only"  # 仅内存缓存
    FILE_ONLY = "file_only"  # 仅文件缓存
    MEMORY_FILE = "memory_file"  # 内存+文件双层缓存


@dataclass
class StockBasicInfo:
    """股票基础信息数据模型"""

    symbol: str  # 股票代码
    name: str  # 股票名称
    exchange: str  # 交易所
    market: str  # 市场类型
    list_date: str | None = None  # 上市日期
    delist_date: str | None = None  # 退市日期
    industry: str | None = None  # 行业
    area: str | None = None  # 地区
    status: str = "L"  # 上市状态: L上市, D退市, P暂停


@dataclass
class CacheMetrics:
    """缓存性能指标"""

    hit_rate: float  # 缓存命中率
    total_requests: int  # 总请求数
    cache_hits: int  # 缓存命中数
    cache_misses: int  # 缓存未命中数
    last_update: datetime  # 最后更新时间
    cache_size: int  # 缓存大小


class IStockBasicInfoService(ABC):
    """股票基础信息服务接口

    提供统一的股票基础信息获取功能, 支持:
    - 高性能双层缓存（内存+文件）
    - 多数据源备用机制
    - 缓存性能监控
    - 数据一致性保证
    """

    @abstractmethod
    def get_all_stocks(
        self,
        exchange: str = "",
        list_status: str = "L",
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """获取所有股票基础信息

        Args:
            exchange: 交易所代码, 空表示所有交易所
            list_status: 上市状态, L上市, D退市, P暂停, 默认L
            use_cache: 是否使用缓存, 默认True
            force_refresh: 是否强制刷新缓存, 默认False

        Returns:
            股票基础信息DataFrame

        Raises:
            DataSourceError: 数据获取失败
            CacheError: 缓存操作失败
        """
        pass

    @abstractmethod
    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:
        """获取单只股票基础信息

        Args:
            symbol: 股票代码
            use_cache: 是否使用缓存, 默认True

        Returns:
            股票基础信息对象, 不存在返回None
        """
        pass

    @abstractmethod
    def refresh_cache(self, symbols: list[str] | None = None) -> bool:
        """刷新缓存

        Args:
            symbols: 指定股票代码列表, None表示全部刷新

        Returns:
            是否刷新成功
        """
        pass

    @abstractmethod
    def get_cache_metrics(self) -> CacheMetrics:
        """获取缓存性能指标

        Returns:
            缓存性能指标对象
        """
        pass

    @abstractmethod
    def clear_cache(self) -> bool:
        """清空缓存

        Returns:
            是否清空成功
        """
        pass

    @abstractmethod
    def validate_data_consistency(self) -> dict[str, Any]:
        """验证数据一致性

        Returns:
            一致性检查结果字典
        """
        pass
