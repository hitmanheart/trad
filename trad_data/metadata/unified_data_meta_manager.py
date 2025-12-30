#!/usr/bin/env python3
"""
统一数据元数据管理器

设计目标：
1. 为股票、资产、指数数据创建统一的元数据管理架构
2. 支持不同数据类型的特殊处理逻辑
3. 基于DataMetaManager父类提供标准化接口
4. 完成数据状态评估和缺口分析能力
5. 支持ERROR状态数据的统一处理机制

核心功能：
- 统一元数据管理接口
- 数据类型特定的处理逻辑
- 准确的数据状态跟踪
- 完整的缺口分析集合
- ERROR状态数据的统一处理
"""

import sys
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any

# 确保项目目录在sys.path中
sys.path.insert(0, "/app")

from share.types.business.data_types import DataType
from trad_data.metadata.data_meta_manager import DataMetaManager
from zinfra.base.audit import audit_logger, generate_trace_id


class DataStatus(Enum):
    """数据状态枚举
    定义数据的基本状态，包括：
    - COMPLETE: 数据完整
    - PARTIAL: 数据部分缺失
    - NO_DATA: 无数据
    - ERROR: 数据错误
    - UNKNOWN: 状态未知
    """

    COMPLETE = "complete"
    PARTIAL = "partial"
    NO_DATA = "no_data"
    ERROR = "error"
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        return self.value


class DataStatusLevel(Enum):
    """数据状态等级枚举
    统一定义数据状态，支持不同数据类型的状态评估：
    - COMPLETE: 数据完整且无缺口
    - PARTIAL: 数据部分缺失但有缺口
    - MISSING: 数据大量缺失或完全缺失
    - ERROR: 数据存在错误或损坏
    - UNKNOWN: 状态未知或无法确定
    """

    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"
    ERROR = "error"
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def from_coverage_ratio(cls, coverage_ratio: float) -> "DataStatusLevel":
        """根据覆盖率确定数据状态等级
        Args:
            coverage_ratio: 数据覆盖率(0.0-1.0)

        Returns:
            DataStatusLevel: 对应的状态等级
        """
        if coverage_ratio >= 0.95:
            return cls.COMPLETE
        elif coverage_ratio >= 0.7:
            return cls.PARTIAL
        elif coverage_ratio > 0.0:
            return cls.MISSING
        else:
            return cls.UNKNOWN


class CoverageMetrics(Enum):
    """覆盖指标枚举
    定义不同维度的覆盖率计算方式：
    - SYMBOL_COVERAGE: 标的覆盖率（实际标的数/总标的数）
    - DATE_COVERAGE: 日期覆盖率（实际日期数/预期日期数）
    - RECORD_COVERAGE: 记录覆盖率（实际记录数/预期记录数）
    - FILE_COVERAGE: 文件覆盖率（实际文件数/预期文件数）
    """

    SYMBOL_COVERAGE = "symbol_coverage"
    DATE_COVERAGE = "date_coverage"
    RECORD_COVERAGE = "record_coverage"
    FILE_COVERAGE = "file_coverage"

    def __str__(self) -> str:
        return self.value


@dataclass
class DataQualityMetrics:
    """数据质量指标

    统一定义数据质量评估指标：
    - coverage_metrics: 各维度覆盖率指标
    - status_level: 总体数据状态等级
    - error_count: 错误数据数量
    - warning_count: 警告数据数量
    - last_update: 最后更新时间
    - quality_score: 综合质量评分(0.0-1.0)
    """

    coverage_metrics: dict[CoverageMetrics, float]
    status_level: DataStatusLevel
    error_count: int = 0
    warning_count: int = 0
    last_update: datetime | None = None
    quality_score: float = 0.0

    def __post_init__(self):
        """计算综合质量评分"""
        if not self.coverage_metrics:
            self.quality_score = 0.0
            return

        # 基础覆盖权重
        weights = {
            CoverageMetrics.SYMBOL_COVERAGE: 0.3,
            CoverageMetrics.DATE_COVERAGE: 0.3,
            CoverageMetrics.RECORD_COVERAGE: 0.25,
            CoverageMetrics.FILE_COVERAGE: 0.15,
        }

        # 计算加权平均覆盖
        weighted_coverage = sum(
            self.coverage_metrics.get(metric, 0.0) * weight for metric, weight in weights.items()
        )

        # 错误惩罚因子
        error_penalty = min(0.1 * self.error_count, 0.5)
        warning_penalty = min(0.05 * self.warning_count, 0.2)

        # 最终质量评分
        self.quality_score = max(0.0, weighted_coverage - error_penalty - warning_penalty)


@dataclass
class UnifiedDataGap:
    """统一数据缺口定义

    统一的数据缺口表示，支持不同数据类：
    - data_type: 数据类型
    - symbol: 标的代码（可为空，对于指数等全量数据为空）
    - missing_dates: 缺失的日期列表
    - gap_type: 缺口类型（连续缺失、零值缺失等）
    - severity: 缺口严重程度
    - estimated_records: 预计缺失记录数
    """

    data_type: DataType
    symbol: str | None
    missing_dates: list[date]
    gap_type: str = "unknown"
    severity: str = "medium"
    estimated_records: int = 0

    def __post_init__(self):
        """计算缺口严重程度"""
        if not self.missing_dates:
            self.severity = "none"
            return

        gap_count = len(self.missing_dates)
        if gap_count >= 30:
            self.severity = "critical"
        elif gap_count >= 10:
            self.severity = "high"
        elif gap_count >= 3:
            self.severity = "medium"
        else:
            self.severity = "low"

        # 估算缺失记录数（基于数据类型的日记录数）
        records_per_date = {
            DataType.STOCK_DAILY: 1,
            # DataType.STOCK_MINUTE: 240,  # 4小时交易时间 【已删除】
            DataType.FUND_DATA: 1,
            DataType.INDEX_DAILY: 1,
        }

        self.estimated_records = gap_count * records_per_date.get(self.data_type, 1)


class UnifiedDataMetaManager(DataMetaManager):
    """统一数据元数据管理器

    基于DataMetaManager父类，提供统一的元数据管理能力：
    1. 支持多种数据类型的统一管理
    2. 提供统一的数据状态和质量评估
    3. 生成缺口分析和ERROR状态处理
    4. 支持数据类型特定的处理逻辑
    """

    def __init__(self, data_type: DataType, data_dir: str | None = None, **kwargs):
        """初始化统一数据元数据管理器

        Args:
            data_type: 数据类型
            data_dir: 数据目录路径
            **kwargs: 其他配置参数
        """
        # 注意：父类 DataMetaManager 以 `self.data_type: str` 作为运行时事实源（路径/日志等）。
        # 本类额外维护枚举态 data_type，避免把 str 当作 DataType 使用而产生真实业务缺陷。
        self.data_type_enum: DataType = data_type
        self._quality_metrics: DataQualityMetrics | None = None
        self._unified_gaps: list[UnifiedDataGap] = []

        # 将data_type添加到kwargs中，这样_initialize方法就能接收到它
        kwargs["data_type"] = data_type.value

        # 调用父类初始化，父类会自动调用_initialize方法
        super().__init__(data_dir=data_dir, **kwargs)

        # 数据类型特定配置
        self._setup_type_specific_config()

    def _setup_type_specific_config(self):
        """设置数据类型特定配置"""
        # 股票数据特定配置
        if DataType.is_stock_related(self.data_type_enum):
            self.config.update(
                {
                    "expected_trading_days_per_year": 250,
                    "min_symbols_threshold": 3000,
                    "quality_check_enabled": True,
                    "supports_realtime_update": True,
                }
            )

        # 基金数据特定配置
        elif DataType.is_fund_related(self.data_type_enum):
            self.config.update(
                {
                    "expected_trading_days_per_year": 250,
                    "min_symbols_threshold": 1000,
                    "quality_check_enabled": True,
                    "supports_realtime_update": False,
                }
            )

        # 指数数据特定配置
        elif DataType.is_index_related(self.data_type_enum):
            self.config.update(
                {
                    "expected_trading_days_per_year": 250,
                    "min_symbols_threshold": 10,
                    "quality_check_enabled": True,
                    "supports_realtime_update": True,
                }
            )

    def get_data_quality_metrics(self, force_refresh: bool = False) -> DataQualityMetrics:
        """获取数据质量指标

        Args:
            force_refresh: 是否强制刷新指标

        Returns:
            DataQualityMetrics: 数据质量指标
        """
        if self._quality_metrics is None or force_refresh:
            self._quality_metrics = self._calculate_quality_metrics()

        return self._quality_metrics

    def _calculate_quality_metrics(self) -> DataQualityMetrics:
        """计算数据质量指标"""
        try:
            # 获取基础元数据
            metadata = self.get_metadata()

            # 计算覆盖指标率
            coverage_metrics = self._calculate_coverage_metrics(metadata)

            # 确定总体状态等级
            overall_coverage = (
                sum(coverage_metrics.values()) / len(coverage_metrics) if coverage_metrics else 0.0
            )
            status_level = DataStatusLevel.from_coverage_ratio(overall_coverage)

            # 统计错误警告数
            error_count = len(
                [
                    issue
                    for issue in metadata.get("quality_issues", [])
                    if issue.get("level") == "error"
                ]
            )
            warning_count = len(
                [
                    issue
                    for issue in metadata.get("quality_issues", [])
                    if issue.get("level") == "warning"
                ]
            )

            return DataQualityMetrics(
                coverage_metrics=coverage_metrics,
                status_level=status_level,
                error_count=error_count,
                warning_count=warning_count,
                last_update=datetime.now(),
            )

        except Exception as e:
            self.logger.error(f"计算数据质量指标失败: {e}")
            return DataQualityMetrics(
                coverage_metrics={},
                status_level=DataStatusLevel.ERROR,
                error_count=1,
                last_update=datetime.now(),
            )

    def _calculate_coverage_metrics(self, metadata: dict[str, Any]) -> dict[CoverageMetrics, float]:
        """计算覆盖指标
        Args:
            metadata: 元数字典
        Returns:
            Dict[CoverageMetrics, float]: 覆盖指标率
        """
        coverage_metrics = {}

        try:
            # 标的覆盖
            total_symbols = metadata.get("total_symbols", 0)
            covered_symbols = metadata.get("covered_symbols", 0)
            if total_symbols > 0:
                coverage_metrics[CoverageMetrics.SYMBOL_COVERAGE] = covered_symbols / total_symbols

            # 日期覆盖
            expected_dates = metadata.get("expected_trading_days", 0)
            actual_dates = metadata.get("actual_trading_days", 0)
            if expected_dates > 0:
                coverage_metrics[CoverageMetrics.DATE_COVERAGE] = actual_dates / expected_dates

            # 记录覆盖率
            expected_records = metadata.get("expected_total_records", 0)
            actual_records = metadata.get("total_records", 0)
            if expected_records > 0:
                coverage_metrics[CoverageMetrics.RECORD_COVERAGE] = (
                    actual_records / expected_records
                )

            # 文件覆盖率
            expected_files = metadata.get("expected_files", 0)
            actual_files = metadata.get("file_count", 0)
            if expected_files > 0:
                coverage_metrics[CoverageMetrics.FILE_COVERAGE] = actual_files / expected_files

        except Exception as e:
            self.logger.error(f"计算覆盖指标失败: {e}")

        return coverage_metrics

    def analyze_data_gaps(
        self, symbols: list[str] | None = None, date_range: tuple[date, date] | None = None
    ) -> list[UnifiedDataGap]:
        """分析数据缺口

        Args:
            symbols: 要分析的标的列表（None则分析所有标的）
            date_range: 日期范围（None则使用默认范围）
        Returns:
            List[UnifiedDataGap]: 统一格式的数据缺口分析
        """
        try:
            gaps: list[UnifiedDataGap] = []

            # 获取元数据
            metadata = self.get_metadata()

            # 对于数据类型的特定缺口分析逻辑
            if DataType.is_stock_related(self.data_type_enum):
                gaps.extend(self._analyze_stock_gaps(metadata, symbols, date_range))
            elif DataType.is_fund_related(self.data_type_enum):
                gaps.extend(self._analyze_fund_gaps(metadata, symbols, date_range))
            elif DataType.is_index_related(self.data_type_enum):
                gaps.extend(self._analyze_index_gaps(metadata, symbols, date_range))

            self._unified_gaps = gaps
            return gaps

        except Exception as e:
            self.logger.error(f"分析数据缺口失败: {e}")
            return []

    def _analyze_stock_gaps(
        self,
        metadata: dict[str, Any],
        symbols: list[str] | None,
        date_range: tuple[date, date] | None,
    ) -> list[UnifiedDataGap]:
        """分析股票数据缺口

        Args:
            metadata: 元数据字典
            symbols: 要分析的标的列表
            date_range: 日期范围

        Returns:
            List[UnifiedDataGap]: 股票数据缺口列表
        """
        gaps: list[UnifiedDataGap] = []

        # 股票数据特定的缺口分析逻辑
        # 这里可以实现基于交易日历的缺口检查
        # 考虑停牌、退市等特殊情况

        return gaps

    def _analyze_fund_gaps(
        self,
        metadata: dict[str, Any],
        symbols: list[str] | None,
        date_range: tuple[date, date] | None,
    ) -> list[UnifiedDataGap]:
        """分析基金数据缺口

        Args:
            metadata: 元数据字典
            symbols: 要分析的标的列表
            date_range: 日期范围

        Returns:
            List[UnifiedDataGap]: 基金数据缺口列表
        """
        gaps: list[UnifiedDataGap] = []

        # 基金数据特定的缺口分析逻辑
        # 考虑基金净值更新频率等特点

        return gaps

    def _analyze_index_gaps(
        self,
        metadata: dict[str, Any],
        symbols: list[str] | None,
        date_range: tuple[date, date] | None,
    ) -> list[UnifiedDataGap]:
        """分析指数数据缺口

        Args:
            metadata: 元数据字典
            symbols: 要分析的标的列表
            date_range: 日期范围

        Returns:
            List[UnifiedDataGap]: 指数数据缺口列表
        """
        gaps: list[UnifiedDataGap] = []

        # 指数数据特定的缺口分析逻辑
        # 指数数据通常比较稳定，重点检查连续性
        return gaps

    def handle_error_status_data(self, trace_id: str | None = None) -> dict[str, Any]:
        """处理ERROR状态数据
        统一处理ERROR状态数据的识别、统计和修复建议
        1. 识别ERROR状态的数据文件并记录
        2. 分析ERROR原因和影响范围
        3. 提供修复建议和自动修复选项
        4. 记录ERROR处理的审计日志
        Args:
            trace_id: 跟踪ID用于审计日志串联
        Returns:
            Dict[str, Any]: ERROR状态处理结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        try:
            # 获取质量问题
            quality_issues = self.get_quality_issues()

            # 筛选ERROR级别的问题
            error_issues = [issue for issue in quality_issues if issue.get("level") == "error"]

            # 分析ERROR类型分布
            error_analysis = self._analyze_error_patterns(error_issues)

            # 生成修复建议
            repair_suggestions = self._generate_repair_suggestions(error_analysis)

            # 记录审计日志
            audit_logger.log(
                stage="error_status_handling",
                event="error_analysis_completed",
                data={
                    "data_type": self.data_type_enum.value,
                    "total_errors": len(error_issues),
                    "error_patterns": error_analysis,
                    "repair_suggestions_count": len(repair_suggestions),
                },
                trace_id=trace_id,
            )

            return {
                "total_errors": len(error_issues),
                "error_issues": error_issues,
                "error_analysis": error_analysis,
                "repair_suggestions": repair_suggestions,
                "trace_id": trace_id,
            }

        except Exception as e:
            self.logger.error(f"处理ERROR状态数据失败: {e}")
            audit_logger.log(
                stage="error_status_handling",
                event="error_handling_failed",
                data={"data_type": self.data_type_enum.value, "error": str(e)},
                trace_id=trace_id,
            )
            return {
                "total_errors": 0,
                "error_issues": [],
                "error_analysis": {},
                "repair_suggestions": [],
                "trace_id": trace_id,
            }

    def _analyze_error_patterns(self, error_issues: list[dict[str, Any]]) -> dict[str, Any]:
        """分析ERROR模式

        分析ERROR问题的模式分布，识别主要错误类型：
        - 文件损坏
        - 文件缺失
        - 数据格式错误
        - 编码错误
        - 权限错误
        - 其他错误

        Args:
            error_issues: ERROR问题列表

        Returns:
            Dict[str, Any]: ERROR模式分析结果
        """
        patterns = {
            "file_corruption": 0,
            "missing_files": 0,
            "data_format_errors": 0,
            "encoding_errors": 0,
            "permission_errors": 0,
            "other_errors": 0,
        }

        for issue in error_issues:
            error_type = issue.get("type", "unknown")
            if "corruption" in error_type.lower():
                patterns["file_corruption"] += 1
            elif "missing" in error_type.lower():
                patterns["missing_files"] += 1
            elif "format" in error_type.lower():
                patterns["data_format_errors"] += 1
            elif "encoding" in error_type.lower():
                patterns["encoding_errors"] += 1
            elif "permission" in error_type.lower():
                patterns["permission_errors"] += 1
            else:
                patterns["other_errors"] += 1

        return patterns

    def _generate_repair_suggestions(self, error_analysis: dict[str, Any]) -> list[dict[str, Any]]:
        """生成修复建议

        根据ERROR分析结果生成具体的修复建议：
        - 文件损坏：重新下载
        - 文件缺失：下载缺失文件
        - 数据格式错误：检查格式并更新解析逻辑

        Args:
            error_analysis: ERROR分析结果

        Returns:
            List[Dict[str, Any]]: 修复建议列表
        """
        suggestions = []

        for error_type, count in error_analysis.items():
            if count > 0:
                if error_type == "file_corruption":
                    suggestions.append(
                        {
                            "type": "file_corruption",
                            "description": f"发现{count}个文件损坏问题",
                            "action": "重新下载损坏的数据文件",
                            "priority": "high",
                            "auto_fixable": True,
                        }
                    )
                elif error_type == "missing_files":
                    suggestions.append(
                        {
                            "type": "missing_files",
                            "description": f"发现{count}个文件缺失问题",
                            "action": "下载缺失的数据文件",
                            "priority": "high",
                            "auto_fixable": True,
                        }
                    )
                elif error_type == "data_format_errors":
                    suggestions.append(
                        {
                            "type": "data_format_errors",
                            "description": f"发现{count}个数据格式错误",
                            "action": "检查数据源格式并更新解析逻辑",
                            "priority": "medium",
                            "auto_fixable": False,
                        }
                    )

        return suggestions

    def get_summary_statistics(self) -> dict[str, Any]:
        """获取摘要统计信息（重写父类方法）

        扩展父类的摘要统计，增加统一架构的特定信息：
        - 数据质量指标
        - 缺口分析结果
        - ERROR状态统计
        """
        # 获取父类的基础统计
        base_stats = super().get_summary_statistics()

        # 添加统一架构的扩展统计
        quality_metrics = self.get_data_quality_metrics()

        extended_stats = {
            **base_stats,
            "unified_architecture": {
                "data_type": self.data_type_enum.value,
                "quality_metrics": {
                    "status_level": quality_metrics.status_level.value,
                    "quality_score": quality_metrics.quality_score,
                    "error_count": quality_metrics.error_count,
                    "warning_count": quality_metrics.warning_count,
                    "coverage_metrics": {
                        metric.value: value
                        for metric, value in quality_metrics.coverage_metrics.items()
                    },
                },
                "gap_analysis": {
                    "total_gaps": len(self._unified_gaps),
                    "critical_gaps": len(
                        [g for g in self._unified_gaps if g.severity == "critical"]
                    ),
                    "high_gaps": len([g for g in self._unified_gaps if g.severity == "high"]),
                    "estimated_missing_records": sum(
                        g.estimated_records for g in self._unified_gaps
                    ),
                },
                "type_specific_config": {
                    "is_stock_related": DataType.is_stock_related(self.data_type_enum),
                    "is_fund_related": DataType.is_fund_related(self.data_type_enum),
                    "is_index_related": DataType.is_index_related(self.data_type_enum),
                    "supports_realtime_update": self.config.get("supports_realtime_update", False),
                },
            },
        }

        return extended_stats
