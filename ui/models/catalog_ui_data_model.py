#!/usr/bin/env python3
"""
Catalog UI数据模型

基于Catalog服务的统一UI数据模型，用于数据状态页面展示。
设计原则：
1. 以Catalog为唯一数据源
2. 按股票×天数、资金×4类型×天数、指数×天数的标准口径
3. 整合GapAnalysis信息提供完整的数据状态视图
4. 支持高效的UI渲染和用户交互
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum

from services.gap_analysis_service import GapInfo, UnifiedGapAnalysisResult
from trad_data.data_type_definitions import DataType


class DataStatusLevel(Enum):
    """数据状态级别"""

    COMPLETE = "complete"  # 完整
    PARTIAL = "partial"  # 部分
    MISSING = "missing"  # 缺失
    ERROR = "error"  # 错误


class CoverageMetrics(Enum):
    """覆盖率指标类型"""

    SYMBOL_COUNT = "symbol_count"  # 标的数量
    DATE_RANGE = "date_range"  # 日期范围
    RECORD_COUNT = "record_count"  # 记录数量
    FILE_SIZE = "file_size"  # 文件大小
    COMPLETENESS = "completeness"  # 完整度百分比


@dataclass
class DataCoverageInfo:
    """数据覆盖信息"""

    data_type: DataType
    symbol: str
    date_start: date | None = None
    date_end: date | None = None
    record_count: int = 0
    file_size: int = 0
    last_updated: datetime | None = None
    status: DataStatusLevel = DataStatusLevel.MISSING

    # 计算属性
    @property
    def date_span_days(self) -> int:
        """日期跨度天数"""
        if self.date_start and self.date_end:
            return (self.date_end - self.date_start).days + 1
        return 0

    @property
    def is_current(self) -> bool:
        """是否为最新数据（基于最后更新时间）"""
        if not self.last_updated:
            return False
        # 简单判断：24小时内更新的认为是最新的
        return (datetime.now() - self.last_updated).total_seconds() < 86400


@dataclass
class DataTypeStatistics:
    """数据类型统计信息"""

    data_type: DataType
    total_symbols: int = 0
    covered_symbols: int = 0
    total_expected_records: int = 0
    actual_records: int = 0
    total_file_size: int = 0
    date_range_start: date | None = None
    date_range_end: date | None = None

    # Gap分析结果
    gap_info: GapInfo | None = None

    @property
    def symbol_coverage_rate(self) -> float:
        """标的覆盖率"""
        if self.total_symbols == 0:
            return 0.0
        return self.covered_symbols / self.total_symbols

    @property
    def record_coverage_rate(self) -> float:
        """记录覆盖率"""
        if self.total_expected_records == 0:
            return 0.0
        return min(1.0, self.actual_records / self.total_expected_records)

    @property
    def overall_status(self) -> DataStatusLevel:
        """整体状态评估"""
        symbol_rate = self.symbol_coverage_rate
        record_rate = self.record_coverage_rate

        if symbol_rate >= 0.95 and record_rate >= 0.95:
            return DataStatusLevel.COMPLETE
        elif symbol_rate >= 0.8 and record_rate >= 0.8:
            return DataStatusLevel.PARTIAL
        elif symbol_rate > 0 or record_rate > 0:
            return DataStatusLevel.PARTIAL
        else:
            return DataStatusLevel.MISSING

    @property
    def name(self) -> str:
        """数据类型显示名称（兼容性属性）"""
        # 根据数据类型返回中文显示名称
        name_mapping = {
            DataType.STOCK: "股票数据",
            DataType.STOCK_DAILY: "股票日线数据",
            DataType.FUND_DATA: "基金数据",
            DataType.INDEX_DAILY: "指数数据",
            DataType.INDEX_DAILY: "指数日线数据",
        }
        return name_mapping.get(self.data_type, str(self.data_type.value))

    @property
    def total_files(self) -> int:
        """总文件数（兼容性属性，基于covered_symbols估算）"""
        # 简单估算：每个标的对应一个文件
        return self.covered_symbols

    @property
    def status_level(self) -> DataStatusLevel:
        """状态级别（兼容性属性，等同于overall_status）"""
        return self.overall_status


@dataclass
class FundDataStatistics:
    """资金数据统计（统一使用FUND_DATA类型）"""

    # 使用统一的FUND_DATA类型
    fund_data: DataTypeStatistics = field(
        default_factory=lambda: DataTypeStatistics(DataType.FUND_DATA)
    )

    @property
    def total_records(self) -> int:
        """总记录数"""
        return self.fund_data.actual_records

    @property
    def total_missing(self) -> int:
        """总缺失数"""
        return max(0, self.fund_data.total_expected_records - self.fund_data.actual_records)

    @property
    def coverage_rate(self) -> float:
        """总覆盖率"""
        if self.fund_data.total_expected_records == 0:
            return 0.0
        return self.fund_data.actual_records / self.fund_data.total_expected_records

    @property
    def all_fund_types(self) -> list[DataTypeStatistics]:
        """所有资金类型统计"""
        return [self.fund_data]

    @property
    def overall_status(self) -> DataStatusLevel:
        """资金数据整体状态"""
        return self.fund_data.overall_status

    @property
    def total_coverage_rate(self) -> float:
        """资金数据总体覆盖率"""
        return self.fund_data.record_coverage_rate


@dataclass
class StockStatistics:
    """股票数据统计模型"""

    total_symbols: int = 0
    covered_symbols: int = 0
    total_expected_records: int = 0
    actual_records: int = 0
    total_file_size: int = 0
    date_range_start: date | None = None
    date_range_end: date | None = None
    gap_info: GapInfo | None = None

    @property
    def coverage_percentage(self) -> float:
        """覆盖率百分比"""
        if self.total_expected_records == 0:
            return 0.0
        return min(100.0, (self.actual_records / self.total_expected_records) * 100)

    @property
    def symbol_coverage_rate(self) -> float:
        """标的覆盖率"""
        if self.total_symbols == 0:
            return 0.0
        return self.covered_symbols / self.total_symbols

    @property
    def status(self) -> DataStatusLevel:
        """数据状态"""
        coverage = self.coverage_percentage
        if coverage >= 95:
            return DataStatusLevel.COMPLETE
        elif coverage >= 80:
            return DataStatusLevel.PARTIAL
        elif coverage > 0:
            return DataStatusLevel.PARTIAL
        else:
            return DataStatusLevel.MISSING


@dataclass
class FundStatistics:
    """基金数据统计模型"""

    fund_types: list[str] = field(default_factory=list)
    total_funds: int = 0
    covered_funds: int = 0
    total_expected_records: int = 0
    actual_records: int = 0
    total_file_size: int = 0
    date_range_start: date | None = None
    date_range_end: date | None = None
    gap_info: GapInfo | None = None

    @property
    def coverage_percentage(self) -> float:
        """覆盖率百分比"""
        if self.total_expected_records == 0:
            return 0.0
        return min(100.0, (self.actual_records / self.total_expected_records) * 100)

    @property
    def fund_coverage_rate(self) -> float:
        """基金覆盖率"""
        if self.total_funds == 0:
            return 0.0
        return self.covered_funds / self.total_funds

    @property
    def status(self) -> DataStatusLevel:
        """数据状态"""
        coverage = self.coverage_percentage
        if coverage >= 95:
            return DataStatusLevel.COMPLETE
        elif coverage >= 80:
            return DataStatusLevel.PARTIAL
        elif coverage > 0:
            return DataStatusLevel.PARTIAL
        else:
            return DataStatusLevel.MISSING


@dataclass
class IndexStatistics:
    """指数数据统计模型"""

    total_indices: int = 0
    covered_indices: int = 0
    total_expected_records: int = 0
    actual_records: int = 0
    total_file_size: int = 0
    date_range_start: date | None = None
    date_range_end: date | None = None
    gap_info: GapInfo | None = None

    @property
    def coverage_percentage(self) -> float:
        """覆盖率百分比"""
        if self.total_expected_records == 0:
            return 0.0
        return min(100.0, (self.actual_records / self.total_expected_records) * 100)

    @property
    def index_coverage_rate(self) -> float:
        """指数覆盖率"""
        if self.total_indices == 0:
            return 0.0
        return self.covered_indices / self.total_indices

    @property
    def status(self) -> DataStatusLevel:
        """数据状态"""
        coverage = self.coverage_percentage
        if coverage >= 95:
            return DataStatusLevel.COMPLETE
        elif coverage >= 80:
            return DataStatusLevel.PARTIAL
        elif coverage > 0:
            return DataStatusLevel.PARTIAL
        else:
            return DataStatusLevel.MISSING


@dataclass
class CatalogUIDataModel:
    """Catalog UI数据模型 - 统一的数据状态展示模型"""

    # 基础信息
    generated_at: datetime = field(default_factory=datetime.now)
    catalog_version: str = ""  # Catalog版本/指纹

    # 三大数据类型统计 - 按标准口径
    stock_statistics: DataTypeStatistics = field(
        default_factory=lambda: DataTypeStatistics(DataType.STOCK)
    )
    fund_statistics: FundDataStatistics = field(default_factory=FundDataStatistics)
    index_statistics: DataTypeStatistics = field(
        default_factory=lambda: DataTypeStatistics(DataType.STOCK)
    )  # 暂时使用STOCK，后续可扩展

    # 详细覆盖信息（按需加载）
    detailed_coverage: dict[DataType, list[DataCoverageInfo]] = field(default_factory=dict)

    # Gap分析汇总
    gap_analysis_summary: UnifiedGapAnalysisResult | None = None

    # 下载任务状态（如果有正在进行的下载）
    active_download_tasks: list[str] = field(default_factory=list)

    @property
    def all_data_statistics(self) -> list[DataTypeStatistics]:
        """所有数据类型统计（扁平化）"""
        result = [self.stock_statistics, self.index_statistics]
        result.extend(self.fund_statistics.all_fund_types)
        return result

    @property
    def data_types(self) -> list[DataTypeStatistics]:
        """数据类型列表（兼容性属性，等同于all_data_statistics）"""
        return self.all_data_statistics

    @property
    def overall_system_status(self) -> DataStatusLevel:
        """系统整体数据状态"""
        all_stats = self.all_data_statistics
        statuses = [stat.overall_status for stat in all_stats]

        if all(s == DataStatusLevel.COMPLETE for s in statuses):
            return DataStatusLevel.COMPLETE
        elif any(s == DataStatusLevel.ERROR for s in statuses):
            return DataStatusLevel.ERROR
        elif any(s in [DataStatusLevel.COMPLETE, DataStatusLevel.PARTIAL] for s in statuses):
            return DataStatusLevel.PARTIAL
        else:
            return DataStatusLevel.MISSING

    @property
    def system_coverage_summary(self) -> dict[str, float]:
        """系统覆盖率汇总"""
        return {
            "stock_coverage": self.stock_statistics.record_coverage_rate,
            "fund_coverage": self.fund_statistics.total_coverage_rate,
            "index_coverage": self.index_statistics.record_coverage_rate,
            "overall_coverage": sum(
                [
                    self.stock_statistics.record_coverage_rate,
                    self.fund_statistics.total_coverage_rate,
                    self.index_statistics.record_coverage_rate,
                ]
            )
            / 3,
        }

    def get_coverage_for_data_type(self, data_type: DataType) -> list[DataCoverageInfo]:
        """获取指定数据类型的详细覆盖信息"""
        return self.detailed_coverage.get(data_type, [])

    def add_coverage_info(self, coverage_info: DataCoverageInfo) -> None:
        """添加覆盖信息"""
        data_type = coverage_info.data_type
        if data_type not in self.detailed_coverage:
            self.detailed_coverage[data_type] = []
        self.detailed_coverage[data_type].append(coverage_info)

    def get_statistics_for_data_type(self, data_type: DataType) -> DataTypeStatistics | None:
        """获取指定数据类型的统计信息"""
        if data_type == DataType.STOCK:
            return self.stock_statistics
        elif data_type == DataType.INDEX_DAILY:
            return self.index_statistics
        elif data_type == DataType.FUND_DATA:
            return self.fund_statistics.fund_data
        return None


@dataclass
class UIDisplayConfig:
    """UI显示配置"""

    show_detailed_gaps: bool = True
    show_file_sizes: bool = True
    show_record_counts: bool = True
    show_last_updated: bool = True
    max_symbols_per_page: int = 50

    # 状态颜色配置
    status_colors: dict[DataStatusLevel, str] = field(
        default_factory=lambda: {
            DataStatusLevel.COMPLETE: "green",
            DataStatusLevel.PARTIAL: "orange",
            DataStatusLevel.MISSING: "red",
            DataStatusLevel.ERROR: "darkred",
        }
    )

    # 状态图标配置
    status_icons: dict[DataStatusLevel, str] = field(
        default_factory=lambda: {
            DataStatusLevel.COMPLETE: "✅",
            DataStatusLevel.PARTIAL: "⚠️",
            DataStatusLevel.MISSING: "❌",
            DataStatusLevel.ERROR: "🚫",
        }
    )


# 工厂函数和辅助方法
def create_empty_ui_data_model() -> CatalogUIDataModel:
    """创建空的UI数据模型"""
    return CatalogUIDataModel()


def format_file_size(size_bytes: int) -> str:
    """格式化文件大小显示"""
    if size_bytes == 0:
        return "0 B"

    size_names = ["B", "KB", "MB", "GB", "TB"]
    import math

    i = int(math.floor(math.log(size_bytes, 1024)))
    p = math.pow(1024, i)
    s = round(size_bytes / p, 2)
    return f"{s} {size_names[i]}"


def format_coverage_percentage(rate: float) -> str:
    """格式化覆盖率百分比显示"""
    return f"{rate * 100:.1f}%"
