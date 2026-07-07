#!/usr/bin/env python3
"""
ERROR 状态处理服务

统一处理系统中 ERROR 状态的识别、统计、展示与修复建议：
1. 统一进行 ERROR 状态检测
2. 提供 ERROR 状态统计与分类
3. 生成修复建议与处理方案
4. 记录 ERROR 处理的操作日志
5. 支持不同数据类型的 ERROR 处理策略
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from typing import TypedDict

from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager

# 导入统一的错误枚举定义
from zcore.error_response import ErrorCategory, ErrorSeverity
from zinfra.base.audit import audit_logger, generate_trace_id
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

_ERROR_STATUS_RECOVERABLE_ERRORS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    KeyError,
)


JsonDict = dict[str, object]


class ErrorRecord(TypedDict):
    """ERROR 状态诊断行。"""

    symbol: str
    data_type: str
    category: str
    severity: str
    message: str
    file_path: str
    auto_fixable: bool
    suggestion: str
    timestamp: str


class RepairSuggestion(TypedDict):
    """ERROR 状态修复建议。"""

    type: str
    priority: str
    message: str
    actions: list[str]


@dataclass
class ErrorStatistics:
    """ 错误统计信息"""
    total_errors: int = 0
    critical_count: int = 0
    auto_fixable_count: int = 0
    by_category: defaultdict[ErrorCategory, int] = field(default_factory=lambda: defaultdict(int))
    by_severity: defaultdict[ErrorSeverity, int] = field(default_factory=lambda: defaultdict(int))
    by_data_type: defaultdict[DataType, int] = field(default_factory=lambda: defaultdict(int))
    by_symbol: defaultdict[str, int] = field(default_factory=lambda: defaultdict(int))

    def __post_init__(self) -> None:
        """保留 dataclass 初始化钩子，兼容旧调用方的实例化语义。"""


class ErrorStatusHandler(UnifiedBaseManager):
    """ERROR 状态处理服务
    统一处理系统中 ERROR 状态的识别、统计、展示与修复建议
    """

    def _initialize(self, **kwargs: object) -> None:
        """初始化错误状态处理服务"""
        # 不需要重新设置logger，UnifiedBaseManager已经提供了logger
        self.metadata_manager = MetadataManager(metadata_root="trad_data/unified/metadata")
        self.logger.info("ERROR 状态处理服务初始化完成")

    def analyze_error_status(
        self,
        data_types: list[DataType] | None = None,
        symbols: list[str] | None = None,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> JsonDict:
        """分析 ERROR 状态

        Args:
            data_types: 需要分析的数据类型列表；None 表示所有类型
            symbols: 需要分析的股票列表；None 表示所有标的
            force_refresh: 是否强制刷新缓存
            trace_id: 跟踪 ID

        Returns:
            JsonDict: 错误分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()
        try:
            # 确定需要分析的数据类型
            if data_types is None:
                data_types = list(DataType)
            # 收集错误信息
            all_errors: list[ErrorRecord] = []
            for data_type in data_types:
                errors = self._collect_errors_for_data_type(
                    data_type, symbols, force_refresh, trace_id
                )
                all_errors.extend(errors)
            # 生成统计信息
            statistics = self._generate_error_statistics(all_errors)
            # 生成修复建议
            repair_suggestions = self._generate_repair_suggestions(all_errors)
            # 记录操作日志
            audit_logger.log(
                stage="error_status_analysis",
                event="analysis_completed",
                data={
                    "data_types": [dt.value for dt in data_types],
                    "total_errors": len(all_errors),
                    "critical_errors": statistics.critical_count,
                    "auto_fixable_errors": statistics.auto_fixable_count,
                },
                trace_id=trace_id,
            )
            return {
                "status": "success",
                "total_errors": len(all_errors),
                "errors": all_errors,
                "statistics": statistics,
                "repair_suggestions": repair_suggestions,
                "analysis_timestamp": datetime.now().isoformat(),
                "trace_id": trace_id,
            }
        except _ERROR_STATUS_RECOVERABLE_ERRORS as e:
            self.logger.error("ERROR 状态分析失败: %s", e)
            audit_logger.log(
                stage="error_status_analysis",
                event="analysis_failed",
                data={"error": str(e)},
                trace_id=trace_id,
            )
            return {"status": "failed", "error": str(e), "trace_id": trace_id}

    def get_error_summary(self, data_types: list[DataType] | None = None) -> JsonDict:
        """ 获取错误摘要信息

        Args:
            data_types: 需要统计的数据类型列表

        Returns:
            JsonDict: 错误摘要
        """
        try:
            analysis_result = self.analyze_error_status(data_types=data_types)
            if analysis_result["status"] != "success":
                return {"status": "failed", "error": analysis_result.get("error", "未知错误")}
            statistics = analysis_result["statistics"]
            if not isinstance(statistics, ErrorStatistics):
                return {"status": "failed", "error": "错误统计结果类型无效"}
            return {
                "status": "success",
                "total_errors": statistics.total_errors,
                "critical_errors": statistics.critical_count,
                "auto_fixable_errors": statistics.auto_fixable_count,
                "top_categories": dict(
                    sorted(statistics.by_category.items(), key=lambda x: x[1], reverse=True)[:5]
                ),
                "affected_data_types": list(statistics.by_data_type.keys()),
                "has_critical_errors": statistics.critical_count > 0,
                "summary_timestamp": datetime.now().isoformat(),
            }
        except _ERROR_STATUS_RECOVERABLE_ERRORS as e:
            self.logger.error("获取错误摘要失败: %s", e)
            return {"status": "failed", "error": str(e)}

    def _collect_errors_for_data_type(
        self,
        data_type: DataType,
        symbols: list[str] | None,
        force_refresh: bool,
        trace_id: str,
    ) -> list[ErrorRecord]:
        """收集指定数据类型的错误信息
        Args:
            data_type: 数据类型
            symbols: 股票列表
            force_refresh: 是否强制刷新
            trace_id: 跟踪 ID

        Returns:
            list[ErrorRecord]: 错误信息列表
        """
        errors: list[ErrorRecord] = []
        try:
            # SSOT-only：错误状态统计仅用于 UI/诊断；B2 后不再支持 legacy 扫描器。
            file_status = 0
            try:
                meta_path = self.metadata_manager.metadata_root / f"{data_type.value.lower()}.meta.json"
                if meta_path.exists():
                    file_status = int(self.metadata_manager.get_file_count(data_type))
                else:
                    raise FileNotFoundError(str(meta_path))
            except (FileNotFoundError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(
                    "[%s] SSOT 读取 file_count 失败: data_type=%s, error=%s",
                    trace_id,
                    data_type.value,
                    e,
                )
                file_status = 0

            # 分析文件状态中的错误
            # 这里简化处理，实际应该调用具体的检查方法
            if isinstance(file_status, int) and file_status == 0:
                errors.append({
                    "symbol": "N/A",
                    "data_type": data_type.value,
                    "category": ErrorCategory.MISSING_FILES.value,
                    "severity": ErrorSeverity.HIGH.value,
                    "message": f"数据类型 {data_type.value} 没有数据文件",
                    "file_path": "",
                    "auto_fixable": True,
                    "suggestion": "重新下载数据",
                    "timestamp": datetime.now().isoformat(),
                })
        except _ERROR_STATUS_RECOVERABLE_ERRORS as e:
            self.logger.error("收集 %s 类型错误信息失败: %s", data_type.value, e)
            errors.append({
                "symbol": "N/A",
                "data_type": data_type.value,
                "category": ErrorCategory.OTHER.value,
                "severity": ErrorSeverity.HIGH.value,
                "message": f"收集错误信息失败: {str(e)}",
                "file_path": "",
                "auto_fixable": False,
                "suggestion": "检查系统日志",
                "timestamp": datetime.now().isoformat(),
            })

        return errors

    def _generate_error_statistics(self, errors: list[ErrorRecord]) -> ErrorStatistics:
        """ 生成错误统计信息

        Args:
            errors: 错误信息列表

        Returns:
            ErrorStatistics: 错误统计信息
        """
        stats = ErrorStatistics()
        stats.total_errors = len(errors)

        for error in errors:
            # 统计严重程度
            severity = error.get("severity", ErrorSeverity.INFO.value)
            stats.by_severity[ErrorSeverity(severity)] += 1

            # 统计错误类别
            category = error.get("category", ErrorCategory.OTHER.value)
            stats.by_category[ErrorCategory(category)] += 1

            # 统计数据类型
            data_type = error.get("data_type", "unknown")
            stats.by_data_type[DataType(data_type) if data_type in [dt.value for dt in DataType] else DataType.STOCK] += 1

            # 统计股票
            symbol = error.get("symbol", "unknown")
            stats.by_symbol[symbol] += 1

            # 统计关键错误和可自动修复错误
            if severity in [ErrorSeverity.CRITICAL.value, ErrorSeverity.HIGH.value]:
                stats.critical_count += 1
            if error.get("auto_fixable", False):
                stats.auto_fixable_count += 1

        return stats

    def _generate_repair_suggestions(self, errors: list[ErrorRecord]) -> list[RepairSuggestion]:
        """ 生成修复建议

        Args:
            errors: 错误信息列表

        Returns:
            list[RepairSuggestion]: 修复建议列表
        """
        suggestions: list[RepairSuggestion] = []
        critical_errors = [e for e in errors if e.get("severity") in [ErrorSeverity.CRITICAL.value, ErrorSeverity.HIGH.value]]

        if critical_errors:
            suggestions.append({
                "type": "critical_errors",
                "priority": "high",
                "message": f"发现 {len(critical_errors)} 个关键错误，需要立即处理",
                "actions": [
                    "1. 检查系统日志获取详细错误信息",
                    "2. 根据错误类型执行相应的修复操作",
                    "3. 验证修复结果"
                ]
            })

        # 按类别生成建议
        by_category: defaultdict[str, list[ErrorRecord]] = defaultdict(list)
        for error in errors:
            category = error.get("category", ErrorCategory.OTHER.value)
            by_category[category].append(error)

        for category, category_errors in by_category.items():
            if category == ErrorCategory.MISSING_FILES.value:
                suggestions.append({
                    "type": "missing_files",
                    "priority": "medium",
                    "message": f"发现 {len(category_errors)} 个文件缺失问题",
                    "actions": [
                        "使用数据下载服务重新获取缺失的文件",
                        "检查网络连接和数据源可用性",
                        "验证下载后的文件完整性"
                    ]
                })
            elif category == ErrorCategory.FILE_CORRUPTION.value:
                suggestions.append({
                    "type": "file_corruption",
                    "priority": "high",
                    "message": f"发现 {len(category_errors)} 个文件损坏问题",
                    "actions": [
                        "删除损坏的文件",
                        "重新下载相关数据",
                        "验证文件校验值"
                    ]
                })
            elif category == ErrorCategory.ENCODING_ERROR.value:
                suggestions.append({
                    "type": "encoding_error",
                    "priority": "medium",
                    "message": f"发现 {len(category_errors)} 个编码问题",
                    "actions": [
                        "将文件转换为UTF-8编码",
                        "验证转换后的文件内容",
                        "更新元数据信息"
                    ]
                })

        return suggestions

    def _get_default_config(self) -> JsonDict:
        """
        获取错误状态处理器的默认配置
        Returns:
            dict: 默认配置
        """
        return {
            "error_status_handler": {
                "max_errors_per_batch": 1000,
                "analysis_timeout_seconds": 300,
                "auto_fix_enabled": True,
                "critical_error_threshold": 10,
                "notification_enabled": True,
                "retry_attempts": 3,
                "cache_ttl_seconds": 1800,
                "enable_detailed_logging": True
            }
        }

@cache
def get_error_status_handler() -> ErrorStatusHandler:
    """获取错误状态处理服务实例"""
    return ErrorStatusHandler()
