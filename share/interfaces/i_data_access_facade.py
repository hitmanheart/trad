#!/usr/bin/env python3
"""数据访问门面接口定义

定义统一的数据访问门面抽象接口，提供跨层级的数据访问能力。
通过接口抽象实现数据访问层与业务层的解耦，解决循环依赖问题。

设计原则：
1. 零依赖 - 不依赖任何具体实现
2. 抽象优先 - 面向接口编程
3. 类型安全 - 完整的类型注解
4. 统一访问 - 提供统一的数据访问接口

Author: AI Assistant
Date: 2024-12-19
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any


class IDataAccessFacade(ABC):
    """数据访问门面接口
    
    提供统一的数据访问抽象接口，支持：
    - 股票数据访问
    - 财务数据访问
    - 技术指标数据访问
    - 缓存管理
    - 数据验证
    """

    @abstractmethod
    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs,
    ) -> Any | None:
        """获取股票数据
        
        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率 (daily, 1min, 5min)
            **kwargs: 其他参数
            
        Returns:
            股票数据，失败返回None

        """

    @abstractmethod
    def get_financial_data(
        self,
        symbol: str,
        report_type: str = "annual",
        **kwargs,
    ) -> Any | None:
        """获取财务数据
        
        Args:
            symbol: 股票代码
            report_type: 报告类型 (annual, quarterly)
            **kwargs: 其他参数
            
        Returns:
            财务数据，失败返回None

        """

    @abstractmethod
    def get_technical_indicators(
        self,
        symbol: str,
        indicator_type: str,
        period: int,
        **kwargs,
    ) -> Any | None:
        """获取技术指标数据
        
        Args:
            symbol: 股票代码
            indicator_type: 指标类型 (sma, ema, rsi, etc.)
            period: 计算周期
            **kwargs: 其他参数
            
        Returns:
            技术指标数据，失败返回None

        """

    @abstractmethod
    def batch_get_data(
        self,
        symbols: list[str],
        data_types: list[str],
        start_date: str | datetime,
        end_date: str | datetime,
        **kwargs,
    ) -> dict[str, Any]:
        """批量获取数据
        
        Args:
            symbols: 股票代码列表
            data_types: 数据类型列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            批量数据结果字典

        """

    @abstractmethod
    def validate_data(self, data: Any, data_type: str) -> bool:
        """验证数据有效性
        
        Args:
            data: 待验证数据
            data_type: 数据类型
            
        Returns:
            是否有效

        """

    @abstractmethod
    def clear_cache(self, cache_key: str | None = None) -> bool:
        """清理缓存
        
        Args:
            cache_key: 缓存键，None表示清理所有缓存
            
        Returns:
            是否清理成功

        """

    @abstractmethod
    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息
        
        Returns:
            缓存统计信息字典

        """
