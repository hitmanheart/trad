"""技术指标接口定义
定义技术指标计算的抽象接口, 实现数据管理器与技术指标模块的解耦."""

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class ITechnicalIndicators(ABC):
    """技术指标计算接口"""

    @abstractmethod
    def calculate_indicators(
        self,
        data: pd.DataFrame,
        indicators: list[dict[str, Any]],
        symbol: str | None = None,
        use_cache: bool = True,
    ) -> pd.DataFrame:
        """
        为单个标的计算技术指
        Args:
            data: 股票数据DataFrame, 必须包含OHLCV字段
            indicators: 指标配置列表
            symbol: 股票代码（用于缓存）
            use_cache: 是否使用缓存

        Returns:
            包含技术指标的DataFrame
        """
        pass

    @abstractmethod
    def calculate_batch_indicators(
        self,
        symbols: list[str],
        indicators: list[dict[str, Any]],
        start_date: str | None = None,
        end_date: str | None = None,
        use_cache: bool = True,
        max_workers: int = 4,
    ) -> dict[str, pd.DataFrame]:
        """
        批量计算多个标的的技术指
        Args:
            symbols: 股票代码列表
            indicators: 指标配置列表
            start_date: 开始日            end_date: 结束日期
            use_cache: 是否使用缓存
            max_workers: 最大并发数

        Returns:
            {symbol: DataFrame} 格式的结果字"""
        pass

    @abstractmethod
    def clear_cache(self, symbol: str | None = None) -> None:
        """
        清理缓存

        Args:
            symbol: 股票代码, None表示清理所有缓"""
        pass


class ITechnicalIndicatorsFactory(ABC):
    """技术指标工厂接口"""

    @abstractmethod
    def create_technical_indicators(
        self, cache_dir: str = "cache/indicators", enable_cache: bool = True
    ) -> ITechnicalIndicators:
        """
        创建技术指标实例
        Args:
            cache_dir: 缓存目录
            enable_cache: 是否启用缓存

        Returns:
            技术指标实例"""
        pass

    @abstractmethod
    def get_singleton_indicators(self) -> ITechnicalIndicators:
        """
        获取单例技术指标实例
        Returns:
            技术指标单例实例"""
        pass
