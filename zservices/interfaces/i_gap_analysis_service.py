"""缺口分析服务接口定义

定义统一的缺口分析抽象接口，支持多种数据类型的缺口检测和分析。通过接口抽象实现分析层与业务层的解耦，解决循环依赖问题。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class GateDecision(Enum):
    """Gate策略决策结果"""

    PASS = "pass"  # 通过, 正常处理
    WARN = "warn"  # 警告, 特殊处理
    BLOCK = "block"  # 拒绝, 严格处理

class GapDataType(Enum):
    """缺口分析数据类型枚举"""

    STOCK_DAILY = "stock_daily"  # 股票日线数据
    STOCK_MINUTE = "stock_minute"  # 股票分钟数据
    FUND_DATA = "fund_data"  # 资金数据
    INDEX_DAILY = "index_daily"  # 指数日线数据
    NEWS_DATA = "news_data"  # 新闻数据（可选）
    FINANCIAL_DATA = "financial_data"  # 财报数据（可选）
    DRAGON_TIGER_LIST = "dragon_tiger_list"  # 龙虎榜数据
    ENHANCED_MONEY_FLOW = "enhanced_money_flow"  # 增强资金流数据
    INSTITUTIONAL_FLOW = "institutional_flow"  # 机构资金流数据

@dataclass
class GapInfo:
    """标准的缺口信息"""

    symbol: str
    data_type: str
    start_date: str  # YYYY-MM-DD 格式
    end_date: str  # YYYY-MM-DD 格式
    gap_days: int  # 缺口天数
    priority: str = "normal"  # normal, high, critical
    metadata: dict[str, Any] = field(default_factory=dict)  # 额外元数据信息
@dataclass
class GapAnalysisResult:
    """标准的缺口分析结果"""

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

class IGapAnalysisService(ABC):
    """数据缺口分析服务接口
    定义数据缺口分析服务的核心接口，负责分析数据的完整性和缺口情况。
    核心功能：1. 缺口分析 - 分析数据的缺失情况 2. 完整性检查 - 检查数据的完整性
    3. 数据质量 - 评估数据的质量指标 4. 修复建议 - 提供数据修复建议
    设计原则：- 支持多种分析算法 - 提供可配置的分析阈值 - 集成到数据管理框架
    - 确保分析结果的准确性和可靠性"""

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
    ) -> GapAnalysisResult:
        """统一分析接口

        Args:
            symbols: 指定标的代码列表, None时根据use_full_market决定范围
            data_type: 数据类型
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新, 忽略缓存
            trace_id: 追踪ID, 用于日志追踪
            start_date: 开始日期, YYYY-MM-DD 格式
            end_date: 结束日期, YYYY-MM-DD 格式

        Returns:
            标准的缺口分析结果

        """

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
            symbol: 标的的代码
            data_type: 数据类型
            start_date: 开始日期, YYYY-MM-DD 格式
            end_date: 结束日期, YYYY-MM-DD 格式

        Returns:
            缺口信息列表

        """

    @abstractmethod
    def estimate_download_resources(
        self,
        gaps: list[GapInfo],
        data_type: GapDataType = GapDataType.STOCK_DAILY,
    ) -> dict[str, int | float]:
        """估算下载资源

        Args:
            gaps: 缺口信息列表
            data_type: 数据类型

        Returns:
            资源估算字典，包含时间(分钟)、存储(MB)等

        """

    @abstractmethod
    def apply_gate_strategy(self, analysis_result: GapAnalysisResult) -> GapAnalysisResult:
        """应用Gate策略

        Args:
            analysis_result: 分析结果

        Returns:
            应用Gate策略后的分析结果

        """

    @abstractmethod
    def get_gap_statistics(
        self,
        data_type: GapDataType = GapDataType.STOCK_DAILY,
        time_range_days: int = 30,
    ) -> dict[str, Any]:
        """获取缺口统计信息

        Args:
            data_type: 数据类型
            time_range_days: 统计时间范围(天数)

        Returns:
            缺口统计信息字典

        """

    @abstractmethod
    def validate_gap_parameters(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """验证分析参数

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            验证结果字典, 包含is_valid和error_messages

        """

    @abstractmethod
    def clear_gap_cache(
        self,
        data_type: GapDataType | None = None,
        symbols: list[str] | None = None,
    ) -> bool:
        """清理缺口分析缓存

        Args:
            data_type: 数据类型, None时清理所有类型
            symbols: 标的代码列表, None时清理所有标的
        Returns:
            是否成功清理

        """
