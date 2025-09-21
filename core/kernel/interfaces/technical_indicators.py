"""共享核心 - 技术指标接口
接口系统中技术指标计算对象的核心接口，实现数据管理器和指标模块的解耦。
作为共享核心的核心接口，任何技术指标模块都应该遵循此接口。
设计原则：
1. 接口稳定，保持向后兼容性
2. 低耦合，不依赖任何特定实现
3. 类型安全，使用抽象类确保契约一致性
4. 职责单一，一个接口负责一类计算
"""

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class ITechnicalIndicators(ABC):
    """技术指标接口
    接口系统中技术指标计算对象的核心接口，包括：
    - 单个指标计算
    - 批量指标计算
    - 缓存管理
    """

    @abstractmethod
    def calculate_indicators(
        self,
        data: pd.DataFrame,
        indicators: list[dict[str, Any]],
        symbol: str | None = None,
        use_cache: bool = True,
    ) -> pd.DataFrame:
        """
        为单个股票计算技术指标
        Args:
            data: 股票数据DataFrame，必须包含OHLCV字段
            indicators: 指标配置列表
            symbol: 股票代码，用于缓存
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
        批量计算多个股票的技术指标
        Args:
            symbols: 股票代码列表
            indicators: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期
            use_cache: 是否使用缓存
            max_workers: 最大并行数

        Returns:
            {symbol: DataFrame} 格式的嵌套字典
        """
        pass

    @abstractmethod
    def clear_cache(self, symbol: str | None = None) -> None:
        """
        清理缓存

        Args:
            symbol: 股票代码，None表示清理所有缓存
        """
        pass


class ITechnicalIndicatorsFactory(ABC):
    """技术指标工厂接口
    负责创建和管理技术指标实例，包括：
    - 实例创建和初始化
    - 单例模式管理
    - 资源注册管理
    """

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
            技术指标实例
        """
        pass

    @abstractmethod
    def get_singleton_indicators(self) -> ITechnicalIndicators:
        """
        获取单例技术指标实例
        Returns:
            技术指标单例实例
        """
        pass
