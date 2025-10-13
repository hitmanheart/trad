"""数据缺口分析服务接口

定义数据缺口分析的抽象接口，避免循环依赖。
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any


class IGapAnalysisService(ABC):
    """数据缺口分析服务接口"""

    @abstractmethod
    def analyze_gaps(
        self,
        symbols: list[str],
        data_type: str,
        start_date: datetime,
        end_date: datetime,
        **kwargs,
    ) -> dict[str, Any]:
        """分析数据缺口
        
        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            Dict[str, Any]: 缺口分析结果

        """

    @abstractmethod
    def get_missing_data_ranges(
        self,
        symbol: str,
        data_type: str,
        start_date: datetime,
        end_date: datetime,
    ) -> list[dict[str, Any]]:
        """获取缺失数据范围
        
        Args:
            symbol: 股票代码
            data_type: 数据类型
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            List[Dict[str, Any]]: 缺失数据范围列表

        """

    @abstractmethod
    def validate_data_completeness(
        self,
        symbols: list[str],
        data_type: str,
        date_range: tuple[datetime, datetime],
    ) -> dict[str, bool]:
        """验证数据完整性
        
        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            date_range: 日期范围
            
        Returns:
            Dict[str, bool]: 每个股票的完整性状态

        """

    @abstractmethod
    def get_data_quality_report(
        self,
        symbols: list[str],
        data_type: str,
        **kwargs,
    ) -> dict[str, Any]:
        """获取数据质量报告
        
        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            **kwargs: 其他参数
            
        Returns:
            Dict[str, Any]: 数据质量报告

        """
