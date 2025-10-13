"""Catalog UI 数据模型

用于Catalog服务系统中UI数据模型，适用于数据状态的可视化展示。设计要点：
1. 以Catalog为唯一数据源
2. 整合股票、基金、指数等数据类型的准确度量标准
3. 结合GapAnalysis信息，提供完整数据状态
4. 支持高效UI渲染，使用流式交互
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from zinfra.logging import get_logger

logger = get_logger(__name__)


class DataStatusLevel(Enum):
    """数据状态暂定义"""

    COMPLETE = "complete"  # 完整
    PARTIAL = "partial"  # 部分
    MISSING = "missing"  # 缺失
    ERROR = "error"  # 错误


class CoverageMetricType(Enum):
    """覆盖指标类型"""

    DATE_RANGE = "date_range"  # 日期范围
    RECORD_COUNT = "record_count"  # 记录数量
    COMPLETENESS = "completeness"  # 完整度百分比


@dataclass
class DataCoverageInfo:
    """数据覆盖信息"""

    symbol: str  # 股票代码或标识符
    data_type: str  # 数据类型
    start_date: datetime | None = None  # 开始日期
    end_date: datetime | None = None  # 结束日期
    record_count: int = 0  # 记录数量
    file_size: int = 0  # 文件大小（字节）
    last_updated: datetime | None = None  # 最后更新时间
    status: DataStatusLevel = DataStatusLevel.MISSING  # 数据状态

    @property
    def date_span_days(self) -> int:
        """日期跨度天数"""
        if self.start_date and self.end_date:
            return (self.end_date - self.start_date).days
        return 0

    @property
    def is_recent(self) -> bool:
        """是否为最新数据（相对于更新时间）"""
        if not self.last_updated:
            return False
        # 简单判断：24小时内更新的认为是最新的
        return (datetime.now() - self.last_updated).total_seconds() < 86400


@dataclass
class DataTypeStatistics:
    """数据类型统计信息"""

    data_type: str  # 数据类型名称
    total_symbols: int = 0  # 总符号数量
    total_records: int = 0  # 总记录数量
    total_file_size: int = 0  # 总文件大小
    last_updated: datetime | None = None  # 最后更新时间

    # 覆盖率相关
    symbols_with_data: int = 0  # 有数据的符号数量
    complete_symbols: int = 0  # 完整数据的符号数量

    @property
    def symbol_coverage(self) -> float:
        """股票的覆盖率"""
        if self.total_symbols == 0:
            return 0.0
        return self.symbols_with_data / self.total_symbols

    @property
    def record_coverage(self) -> float:
        """记录覆盖率"""
        # 这里需要根据实际业务逻辑计算
        # 暂时返回符号覆盖率作为近似值
        return self.symbol_coverage

    @property
    def overall_status(self) -> DataStatusLevel:
        """总体状态评估"""
        coverage = self.symbol_coverage
        if coverage >= 0.95:
            return DataStatusLevel.COMPLETE
        if coverage >= 0.7 or coverage > 0:
            return DataStatusLevel.PARTIAL
        return DataStatusLevel.MISSING


# 数据类型枚举（与Catalog保持一致）
class DataType(Enum):
    """数据类型显示名称"""

    STOCK = "stock"
    FUND_DATA = "fund_data"
    INDEX_DAILY = "index_daily"
    NEWS = "news"
    POLICY = "policy"

    # 规定Bakan数据类型返回中文显示名称
    name_mapping = {
        "stock": "股票数据类型",
        "fund_data": "基金数据",
        "index_daily": "指数日线",
        "news": "新闻数据",
        "policy": "政策数据",
    }

    def display_name(self) -> str:
        """获取显示名称"""
        return self.name_mapping.get(self.value, self.value)


@dataclass
class FundTypeStatistics:
    """基金类型统计"""

    fund_type: str  # 基金类型
    count: int = 0  # 数量
    coverage: float = 0.0  # 覆盖率

    @property
    def status(self) -> DataStatusLevel:
        """状态评估"""
        if self.coverage >= 0.95:
            return DataStatusLevel.COMPLETE
        if self.coverage >= 0.5:
            return DataStatusLevel.PARTIAL
        return DataStatusLevel.MISSING


@dataclass
class FundDataStatistics(DataTypeStatistics):
    """所有基金类型统计"""

    # 基金子类型统计
    fund_types: list[FundTypeStatistics] = field(default_factory=list)

    @property
    def total_coverage(self) -> float:
        """总覆盖度"""
        if not self.fund_types:
            return 0.0
        return sum(ft.coverage for ft in self.fund_types) / len(self.fund_types)


@dataclass
class CatalogUIDataModel:
    """Catalog UI数据模型"""

    # Catalog版本标识
    catalog_version: str = ""  # Catalog 版本标识
    # 三大数据类型统计 - 标准接口
    stock_statistics: DataTypeStatistics = field(
        default_factory=lambda: DataTypeStatistics(
            data_type="stock",
            total_symbols=0,
            symbols_with_data=0,
            complete_symbols=0,
        ),
    )  # 临时使用STOCK 后续可扩展
    # 详细覆盖信息 按载入
    detailed_coverage: dict[DataType, list[DataCoverageInfo]] = field(default_factory=dict)

    # 基金数据统计（扩展）
    fund_data_statistics: FundDataStatistics = field(default_factory=FundDataStatistics)

    # 下载任务列表（如果正在进行的下载）
    active_download_tasks: list[str] = field(default_factory=list)

    @property
    def data_statistics(self) -> dict[str, DataTypeStatistics]:
        """数据统计（含基金）"""
        return {
            "stock": self.stock_statistics,
            "fund_data": self.fund_data_statistics,
        }

    @property
    def overall_coverage_summary(self) -> dict[str, float]:
        """整体覆盖率摘要"""
        return {
            "stock_coverage": self.stock_statistics.symbol_coverage,
            "fund_coverage": self.fund_data_statistics.total_coverage,
            "index_coverage": 0.0,  # 待实现
            "overall_coverage": (
                self.stock_statistics.symbol_coverage +
                self.fund_data_statistics.total_coverage
            ) / 2,
        }

    @property
    def overall_status(self) -> DataStatusLevel:
        """整体数据状态"""
        overall_coverage = self.overall_coverage_summary["overall_coverage"]
        if overall_coverage >= 0.9:
            return DataStatusLevel.COMPLETE
        if overall_coverage >= 0.6 or overall_coverage > 0:
            return DataStatusLevel.PARTIAL
        return DataStatusLevel.MISSING

    def get_coverage_for_type(self, data_type: DataType) -> list[DataCoverageInfo]:
        """获取指定类型的覆盖信息"""
        return self.detailed_coverage.get(data_type, [])

    def add_coverage_info(self, data_type: DataType, coverage_info: DataCoverageInfo) -> None:
        """添加覆盖信息"""
        if data_type not in self.detailed_coverage:
            self.detailed_coverage[data_type] = []
        self.detailed_coverage[data_type].append(coverage_info)

    def get_active_downloads(self) -> list[str]:
        """获取活跃下载任务"""
        return self.active_download_tasks.copy()

    def add_download_task(self, task_name: str) -> None:
        """添加下载任务"""
        if task_name not in self.active_download_tasks:
            self.active_download_tasks.append(task_name)

    def remove_download_task(self, task_name: str) -> None:
        """移除下载任务"""
        if task_name in self.active_download_tasks:
            self.active_download_tasks.remove(task_name)


# 状态图标映射
STATUS_ICONS = {
    DataStatusLevel.COMPLETE: "✅",
    DataStatusLevel.PARTIAL: "⚠️",
    DataStatusLevel.MISSING: "❌",
    DataStatusLevel.ERROR: "💥",
}


# 工具函数辅助方法
def create_empty_ui_data_model() -> CatalogUIDataModel:
    """创建空的UI数据模型"""
    return CatalogUIDataModel(
        catalog_version="unknown",
        stock_statistics=DataTypeStatistics(
            data_type="stock",
            total_symbols=0,
            symbols_with_data=0,
            complete_symbols=0,
        ),
        fund_data_statistics=FundDataStatistics(
            data_type="fund_data",
            total_symbols=0,
            symbols_with_data=0,
            complete_symbols=0,
        ),
    )


def format_coverage_percentage(coverage: float) -> str:
    """格式化覆盖率百分比显示"""
    return f"{coverage:.1%}"


def format_file_size(size_bytes: int) -> str:
    """格式化文件大小显示"""
    if size_bytes == 0:
        return "0 B"

    size_names = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    while size_bytes >= 1024 and i < len(size_names) - 1:
        size_bytes /= 1024.0
        i += 1

    return f"{size_bytes:.1f} {size_names[i]}"


def get_status_icon(status: DataStatusLevel) -> str:
    """获取状态图标"""
    return STATUS_ICONS.get(status, "❓")


def get_status_color(status: DataStatusLevel) -> str:
    """获取状态颜色"""
    color_mapping = {
        DataStatusLevel.COMPLETE: "green",
        DataStatusLevel.PARTIAL: "orange",
        DataStatusLevel.MISSING: "red",
        DataStatusLevel.ERROR: "purple",
    }
    return color_mapping.get(status, "gray")


# 导出所有公共类和函数
__all__ = [
    "STATUS_ICONS",
    "CatalogUIDataModel",
    "CoverageMetricType",
    "DataCoverageInfo",
    "DataStatusLevel",
    "DataType",
    "DataTypeStatistics",
    "FundDataStatistics",
    "FundTypeStatistics",
    "create_empty_ui_data_model",
    "format_coverage_percentage",
    "format_file_size",
    "get_status_color",
    "get_status_icon",
]
