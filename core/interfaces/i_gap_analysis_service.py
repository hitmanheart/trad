"""缺口分析服务接口定义

定义统一的缺口分析抽象接口，支持多种数据类型的缺口检测和分析。
通过接口抽象实现分析层与业务层的解耦，解决循环依赖问题。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any


class GateDecision(Enum):
    """Gate策略决策结果"""

    PASS = "pass"  # 通过，正常处理
    WARN = "warn"  # 警告，降级处理
    BLOCK = "block"  # 阻断，拒绝处理


class GapDataType(Enum):
    """缺口分析数据类型枚举"""

    STOCK_DAILY = "stock_daily"  # 股票日线数据
    STOCK_MINUTE = "stock_minute"  # 股票分钟数据
    STOCK_TECHNICAL = "stock_technical"  # 股票技术指标数据
    STOCK_FUNDAMENTAL = "stock_fundamental"  # 股票基本面数据
    FUND_DATA = "fund_data"  # 资金数据
    INDEX_DAILY = "index_daily"  # 指数日线数据
    NEWS_DATA = "news_data"  # 新闻数据（预留）
    FINANCIAL_DATA = "financial_data"  # 财报数据（预留）


@dataclass
class GapInfo:
    """标准化的缺口信息"""

    symbol: str
    data_type: str
    start_date: str  # YYYY-MM-DD格式
    end_date: str  # YYYY-MM-DD格式
    gap_days: int  # 缺口天数
    priority: str = "normal"  # normal, high, critical
    metadata: dict[str, Any] = None  # 额外的元数据信息


@dataclass
class UnifiedGapAnalysisResult:
    """统一的缺口分析结果 - 标准化接口"""

    data_type: str
    total_symbols: int
    total_gaps: int
    gaps: list[GapInfo]
    estimated_time_minutes: float
    estimated_volume_mb: int
    gate_decision: GateDecision
    gate_message: str
    diagnosis: dict[str, Any]
    trace_id: str
    analysis_timestamp: str
    cache_hit: bool = False
    source_service: str = "gap_analysis_service"  # 数据来源服务
    raw_result: Any = None  # 原始结果对象，用于向后兼容


class IGapAnalysisService(ABC):
    """缺口分析服务接口

    定义统一的缺口分析抽象，支持：
    - 多种数据类型的缺口检测
    - 智能缓存和刷新策略
    - Gate策略保护机制
    - 标准化的统计口径
    - 完整的审计追踪
    """

    @abstractmethod
    def analyze_gaps(
        self,
        symbols: list[str] | None = None,
        data_type: GapDataType = GapDataType.STOCK_DAILY,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> UnifiedGapAnalysisResult:
        """统一的缺口分析接口

        Args:
            symbols: 指定的标的代码列表，None时根据use_full_market决定范围
            data_type: 数据类型
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID，用于审计日志贯通
            start_date: 开始日期，YYYY-MM-DD格式
            end_date: 结束日期，YYYY-MM-DD格式

        Returns:
            标准化的缺口分析结果
        """
        pass

    @abstractmethod
    def get_symbol_gaps(
        self,
        symbol: str,
        data_type: GapDataType = GapDataType.STOCK_DAILY,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[GapInfo]:
        """获取单个标的的缺口信息

        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期，YYYY-MM-DD格式
            end_date: 结束日期，YYYY-MM-DD格式

        Returns:
            缺口信息列表
        """
        pass

    @abstractmethod
    def estimate_download_resources(
        self, gaps: list[GapInfo], data_type: GapDataType = GapDataType.STOCK_DAILY
    ) -> dict[str, int | float]:
        """估算下载资源需求

        Args:
            gaps: 缺口信息列表
            data_type: 数据类型

        Returns:
            资源估算字典，包含时间（分钟）、存储空间（MB）等
        """
        pass

    @abstractmethod
    def apply_gate_strategy(
        self, analysis_result: UnifiedGapAnalysisResult
    ) -> UnifiedGapAnalysisResult:
        """应用Gate策略

        Args:
            analysis_result: 原始分析结果

        Returns:
            应用Gate策略后的分析结果
        """
        pass

    @abstractmethod
    def get_gap_statistics(
        self, data_type: GapDataType = GapDataType.STOCK_DAILY, time_range_days: int = 30
    ) -> dict[str, Any]:
        """获取缺口统计信息

        Args:
            data_type: 数据类型
            time_range_days: 统计时间范围（天数）

        Returns:
            缺口统计信息字典
        """
        pass

    @abstractmethod
    def validate_gap_parameters(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """验证缺口分析参数

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            验证结果字典，包含is_valid和error_messages
        """
        pass

    @abstractmethod
    def clear_gap_cache(
        self, data_type: GapDataType | None = None, symbols: list[str] | None = None
    ) -> bool:
        """清理缺口分析缓存

        Args:
            data_type: 数据类型，None时清理所有类型
            symbols: 标的代码列表，None时清理所有标的

        Returns:
            是否成功清理
        """
        pass
