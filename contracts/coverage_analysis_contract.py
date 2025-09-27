#!/usr/bin/env python3
"""
覆盖率分析接口契约

定义准确的数据覆盖率分析接口规范，替代CatalogService中不准确的覆盖率计算。
新接口基于交易日历和数据基线，提供准确的业务分析结果。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class CoverageAccuracy(Enum):
    """覆盖率计算准确性级别"""
    
    BASIC = "basic"  # 基础文件扫描（不推荐）
    ACCURATE = "accurate"  # 基于交易日历的准确计算
    ENHANCED = "enhanced"  # 增强模式，包含预测和建议


@dataclass
class DateRange:
    """日期范围"""
    
    start: str  # YYYY-MM-DD
    end: str    # YYYY-MM-DD
    trading_days: int = 0  # 交易日天数
    calendar_days: int = 0  # 自然日天数
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "trading_days": self.trading_days,
            "calendar_days": self.calendar_days,
        }


@dataclass
class CoverageRange:
    """覆盖范围详情"""
    
    date_range: DateRange
    records_count: int
    file_count: int
    file_size_mb: float
    data_quality_score: float = 0.0  # 数据质量评分 0-1
    completeness_ratio: float = 0.0  # 完整性比例 0-1
    file_paths: list[str] = field(default_factory=list)
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "date_range": self.date_range.to_dict(),
            "records_count": self.records_count,
            "file_count": self.file_count,
            "file_size_mb": self.file_size_mb,
            "data_quality_score": self.data_quality_score,
            "completeness_ratio": self.completeness_ratio,
            "file_paths": self.file_paths,
        }


@dataclass
class GapInfo:
    """数据缺口信息"""
    
    date_range: DateRange
    gap_type: str  # "missing", "partial", "quality_issue"
    priority: str  # "low", "medium", "high", "critical"
    estimated_download_time_minutes: float = 0.0
    estimated_data_size_mb: float = 0.0
    business_impact: str = "unknown"  # "low", "medium", "high"
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "date_range": self.date_range.to_dict(),
            "gap_type": self.gap_type,
            "priority": self.priority,
            "estimated_download_time_minutes": self.estimated_download_time_minutes,
            "estimated_data_size_mb": self.estimated_data_size_mb,
            "business_impact": self.business_impact,
        }


@dataclass
class AccurateSymbolCoverage:
    """准确的标的覆盖率信息"""
    
    symbol: str
    data_type: str
    analysis_timestamp: datetime
    accuracy_level: CoverageAccuracy
    
    # 基础统计
    total_files: int
    total_size_mb: float
    total_records: int
    
    # 覆盖范围
    covered_ranges: list[CoverageRange]
    gaps: list[GapInfo]
    
    # 准确性指标
    expected_trading_days: int  # 基于交易日历的预期天数
    actual_trading_days: int    # 实际覆盖的交易日天数
    coverage_ratio: float       # 覆盖率 = actual / expected
    
    # 质量指标
    data_quality_score: float   # 整体数据质量评分 0-1
    completeness_score: float   # 完整性评分 0-1
    consistency_score: float    # 一致性评分 0-1
    
    # 业务指标
    business_readiness: str     # "ready", "partial", "insufficient"
    recommended_action: str     # "none", "download_gaps", "quality_check"
    
    # 元数据
    baseline_version: str = "unknown"
    calendar_source: str = "unknown"
    cache_hit: bool = False
    trace_id: str = ""
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "data_type": self.data_type,
            "analysis_timestamp": self.analysis_timestamp.isoformat(),
            "accuracy_level": self.accuracy_level.value,
            "total_files": self.total_files,
            "total_size_mb": self.total_size_mb,
            "total_records": self.total_records,
            "covered_ranges": [r.to_dict() for r in self.covered_ranges],
            "gaps": [g.to_dict() for g in self.gaps],
            "expected_trading_days": self.expected_trading_days,
            "actual_trading_days": self.actual_trading_days,
            "coverage_ratio": self.coverage_ratio,
            "data_quality_score": self.data_quality_score,
            "completeness_score": self.completeness_score,
            "consistency_score": self.consistency_score,
            "business_readiness": self.business_readiness,
            "recommended_action": self.recommended_action,
            "baseline_version": self.baseline_version,
            "calendar_source": self.calendar_source,
            "cache_hit": self.cache_hit,
            "trace_id": self.trace_id,
        }


@dataclass
class AccurateDataTypeCoverage:
    """准确的数据类型覆盖率信息"""
    
    data_type: str
    analysis_timestamp: datetime
    accuracy_level: CoverageAccuracy
    
    # 基础统计
    symbols_count: int
    total_files: int
    total_size_mb: float
    total_records: int
    
    # 符号级别覆盖
    symbol_coverage: dict[str, AccurateSymbolCoverage]
    
    # 聚合指标
    average_coverage_ratio: float
    min_coverage_ratio: float
    max_coverage_ratio: float
    
    # 质量指标
    overall_quality_score: float
    symbols_ready_count: int      # business_readiness = "ready" 的符号数
    symbols_partial_count: int    # business_readiness = "partial" 的符号数
    symbols_insufficient_count: int  # business_readiness = "insufficient" 的符号数
    
    # 缺口汇总
    total_gaps: int
    critical_gaps: int
    high_priority_gaps: int
    
    # 建议
    recommended_symbols_for_download: list[str]
    estimated_total_download_time_minutes: float
    estimated_total_download_size_mb: float
    
    # 元数据
    baseline_version: str = "unknown"
    calendar_source: str = "unknown"
    cache_hit: bool = False
    trace_id: str = ""
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "data_type": self.data_type,
            "analysis_timestamp": self.analysis_timestamp.isoformat(),
            "accuracy_level": self.accuracy_level.value,
            "symbols_count": self.symbols_count,
            "total_files": self.total_files,
            "total_size_mb": self.total_size_mb,
            "total_records": self.total_records,
            "symbol_coverage": {k: v.to_dict() for k, v in self.symbol_coverage.items()},
            "average_coverage_ratio": self.average_coverage_ratio,
            "min_coverage_ratio": self.min_coverage_ratio,
            "max_coverage_ratio": self.max_coverage_ratio,
            "overall_quality_score": self.overall_quality_score,
            "symbols_ready_count": self.symbols_ready_count,
            "symbols_partial_count": self.symbols_partial_count,
            "symbols_insufficient_count": self.symbols_insufficient_count,
            "total_gaps": self.total_gaps,
            "critical_gaps": self.critical_gaps,
            "high_priority_gaps": self.high_priority_gaps,
            "recommended_symbols_for_download": self.recommended_symbols_for_download,
            "estimated_total_download_time_minutes": self.estimated_total_download_time_minutes,
            "estimated_total_download_size_mb": self.estimated_total_download_size_mb,
            "baseline_version": self.baseline_version,
            "calendar_source": self.calendar_source,
            "cache_hit": self.cache_hit,
            "trace_id": self.trace_id,
        }


class AccurateCoverageAnalysisInterface:
    """准确覆盖率分析接口规范
    
    替代CatalogService中不准确的覆盖率计算方法，
    提供基于交易日历和数据基线的准确业务分析。
    """
    
    def get_accurate_symbol_coverage(
        self,
        symbol: str,
        data_type: str,
        start_date: str | None = None,
        end_date: str | None = None,
        accuracy_level: CoverageAccuracy = CoverageAccuracy.ACCURATE,
        include_gaps: bool = True,
        include_quality_metrics: bool = True,
    ) -> AccurateSymbolCoverage:
        """获取指定标的的准确数据覆盖状态
        
        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)，None表示使用数据基线起始日期
            end_date: 结束日期 (YYYY-MM-DD)，None表示使用当前日期
            accuracy_level: 准确性级别
            include_gaps: 是否包含缺口分析
            include_quality_metrics: 是否包含质量指标
            
        Returns:
            准确的标的覆盖率信息
            
        Raises:
            ValueError: 参数无效
            GapAnalysisException: 分析过程出错
        """
        raise NotImplementedError("子类必须实现此方法")
    
    def get_accurate_data_type_coverage(
        self,
        data_type: str,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        accuracy_level: CoverageAccuracy = CoverageAccuracy.ACCURATE,
        include_gaps: bool = True,
        include_quality_metrics: bool = True,
        max_symbols: int = 100,
    ) -> AccurateDataTypeCoverage:
        """获取数据类型的准确整体覆盖状态
        
        Args:
            data_type: 数据类型
            symbols: 指定标的列表，None表示所有标的
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            accuracy_level: 准确性级别
            include_gaps: 是否包含缺口分析
            include_quality_metrics: 是否包含质量指标
            max_symbols: 最大处理标的数量（防止超时）
            
        Returns:
            准确的数据类型覆盖率信息
            
        Raises:
            ValueError: 参数无效
            GapAnalysisException: 分析过程出错
        """
        raise NotImplementedError("子类必须实现此方法")
    
    def batch_analyze_coverage(
        self,
        requests: list[dict[str, Any]],
        accuracy_level: CoverageAccuracy = CoverageAccuracy.ACCURATE,
    ) -> dict[str, Any]:
        """批量分析覆盖率
        
        Args:
            requests: 分析请求列表，每个请求包含symbol、data_type等参数
            accuracy_level: 准确性级别
            
        Returns:
            批量分析结果
        """
        raise NotImplementedError("子类必须实现此方法")


# 错误处理规范
class CoverageAnalysisError(Exception):
    """覆盖率分析基础异常"""
    pass


class InvalidParameterError(CoverageAnalysisError):
    """无效参数异常"""
    pass


class DataBaselineUnavailableError(CoverageAnalysisError):
    """数据基线不可用异常"""
    pass


class CalendarServiceUnavailableError(CoverageAnalysisError):
    """交易日历服务不可用异常"""
    pass


class CoverageAnalysisTimeoutError(CoverageAnalysisError):
    """覆盖率分析超时异常"""
    pass


# 向后兼容性规范
@dataclass
class LegacyCoverageFormat:
    """旧版覆盖率格式（用于适配器）"""
    
    symbol: str
    data_type: str
    covered_ranges: list[dict[str, Any]]  # 简化的日期范围
    total_files: int
    file_size_mb: float
    total_records: int
    
    @classmethod
    def from_accurate_coverage(cls, accurate: AccurateSymbolCoverage) -> "LegacyCoverageFormat":
        """从准确覆盖率转换为旧格式"""
        legacy_ranges = []
        for coverage_range in accurate.covered_ranges:
            legacy_ranges.append({
                "start": coverage_range.date_range.start,
                "end": coverage_range.date_range.end,
                "records": coverage_range.records_count,
                "file_path": coverage_range.file_paths[0] if coverage_range.file_paths else "",
            })
        
        return cls(
            symbol=accurate.symbol,
            data_type=accurate.data_type,
            covered_ranges=legacy_ranges,
            total_files=accurate.total_files,
            file_size_mb=accurate.total_size_mb,
            total_records=accurate.total_records,
        )
    
    def to_dict(self) -> dict[str, Any]:
        """转换为字典（兼容旧接口）"""
        return {
            "symbol": self.symbol,
            "data_type": self.data_type,
            "covered_ranges": self.covered_ranges,
            "total_files": self.total_files,
            "file_size_mb": self.file_size_mb,
            "total_records": self.total_records,
        }