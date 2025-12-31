"""统一数据管理器接口定义

定义统一的数据管理抽象接口，整合多种数据类型的管理功能。
通过接口抽象实现数据管理层与业务层的解耦。
"""

from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


class IUnifiedDataManager(ABC):
    """统一数据管理器接口

    定义统一的数据管理接口，支持:
    - 股票数据管理
    - 指数数据管理
    - 基金数据管理
    - 缓存管理
    - 技术指标集成
    """

    @abstractmethod
    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        with_indicators: bool = False,
        indicator_configs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame | None:
        """获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            股票数据DataFrame

        """

    @abstractmethod
    def get_loader(self) -> Any:
        """Compatibility helper: expose underlying data loader when present."""

    @abstractmethod
    def load_equity_market_data(
        self,
        *,
        as_of_date: str,
        universe: list[str],
        **kwargs: Any,
    ) -> dict[str, pd.DataFrame | None]:
        """批量加载权益类行情快照（面向选股/评估等上层场景）。

        语义：
        - 以 as_of_date 作为快照日期（通常为交易日），对 universe 内股票批量获取当日/区间数据；
        - 返回 {symbol: DataFrame|None}，调用方自行决定如何处理缺失数据。
        """

    @abstractmethod
    def get_index_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame | None:
        """获取指数数据

        Args:
            index_code: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            指数数据DataFrame

        """

    @abstractmethod
    def get_fund_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any] | None:
        """获取资金数据（大单、融资融券、大宗交易、外资流向等）

        Args:
            fund_code: 基金代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            基金数据DataFrame

        """

    @abstractmethod
    def save_data(
        self,
        data: pd.DataFrame,
        symbol: str,
        data_type: str = "stock",
        format: str = "parquet",
        **kwargs: Any,
    ) -> bool:
        """保存数据

        Args:
            data: 数据DataFrame
            symbol: 代码
            data_type: 数据类型
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            是否保存成功

        """

    @abstractmethod
    def get_data_path(self, data_kind: str, asset_type: str, data_type: str) -> Path:
        """获取数据目录路径

        Args:
            symbol: 代码
            data_type: 数据类型
            frequency: 数据频率

        Returns:
            数据文件路径

        """

    @abstractmethod
    def clear_cache(self, pattern: str | None = None) -> int:
        """清理缓存

        Args:
            pattern: 清理模式

        Returns:
            清理的缓存数量

        """

    @abstractmethod
    def get_available_symbols(self, data_type: str) -> list[str]:
        """获取可用的代码列表

        Args:
            data_type: 数据类型

        Returns:
            代码列表

        """

    @abstractmethod
    def get_data_info(self, symbol: str, data_type: str) -> dict[str, Any]:
        """获取数据信息

        Args:
            symbol: 代码
            data_type: 数据类型

        Returns:
            数据信息字典

        """

    @abstractmethod
    def add_technical_indicators(
        self,
        data: pd.DataFrame,
        indicator_configs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """添加技术指标

        Args:
            data: 原始数据
            indicators: 指标列表
            **kwargs: 指标参数

        Returns:
            包含技术指标的数据

        """

    @abstractmethod
    def validate_data(self, data: pd.DataFrame, data_type: str) -> bool:
        """验证数据质量

        Args:
            data: 数据DataFrame
            data_type: 数据类型

        Returns:
            是否验证通过

        """

    @abstractmethod
    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值

        """

    @abstractmethod
    def set_config(self, key: str, value: Any) -> None:
        """设置配置

        Args:
            key: 配置键
            value: 配置值

        """
