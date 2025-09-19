#!/usr/bin/env python3
"""
ERROR状态数据处理服务

统一处理系统中ERROR状态数据的识别、统计、展示和修复建议：
1. 统一ERROR状态识别标准
2. 提供ERROR状态统计和分析
3. 生成修复建议和自动修复选项
4. 记录ERROR处理的审计日志
5. 支持不同数据类型的ERROR处理策略
"""

import logging
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from core.audit import audit_logger, generate_trace_id
from core.base.unified_base_manager import UnifiedBaseManager
from trad_data.data_type_definitions import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory
from trad_data.metadata.unified_data_meta_manager import UnifiedDataMetaManager


class ErrorSeverity(Enum):
    """错误严重程度枚举"""

    CRITICAL = "critical"  # 关键错误，影响核心功能
    HIGH = "high"  # 高级错误，影响重要功能
    MEDIUM = "medium"  # 中级错误，影响部分功能
    LOW = "low"  # 低级错误，影响较小
    INFO = "info"  # 信息级别，仅提示


class ErrorCategory(Enum):
    """错误类别枚举"""

    FILE_CORRUPTION = "file_corruption"  # 文件损坏
    MISSING_FILES = "missing_files"  # 文件缺失
    DATA_FORMAT_ERROR = "data_format_error"  # 数据格式错误
    ENCODING_ERROR = "encoding_error"  # 编码错误
    PERMISSION_ERROR = "permission_error"  # 权限错误
    NETWORK_ERROR = "network_error"  # 网络错误
    PARSING_ERROR = "parsing_error"  # 解析错误
    VALIDATION_ERROR = "validation_error"  # 验证错误
    SYSTEM_ERROR = "system_error"  # 系统错误
    OTHER = "other"  # 其他错误


@dataclass
class ErrorInfo:
    """错误信息数据类"""

    error_id: str  # 错误唯一标识
    data_type: DataType  # 数据类型
    symbol: str | None = None  # 标的代码（如适用）
    category: ErrorCategory = ErrorCategory.OTHER  # 错误类别
    severity: ErrorSeverity = ErrorSeverity.MEDIUM  # 严重程度
    message: str = ""  # 错误消息
    details: dict[str, Any] | None = None  # 错误详情
    file_path: str | None = None  # 相关文件路径
    timestamp: datetime = None  # 发生时间
    trace_id: str | None = None  # 追踪ID
    auto_fixable: bool = False  # 是否可自动修复
    fix_suggestion: str | None = None  # 修复建议

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()
        if self.error_id is None:
            self.error_id = f"{self.data_type.value}_{self.timestamp.strftime('%Y%m%d_%H%M%S')}"


@dataclass
class ErrorStatistics:
    """错误统计信息"""

    total_errors: int = 0  # 总错误数
    by_severity: dict[ErrorSeverity, int] = None  # 按严重程度统计
    by_category: dict[ErrorCategory, int] = None  # 按类别统计
    by_data_type: dict[DataType, int] = None  # 按数据类型统计
    critical_count: int = 0  # 关键错误数
    auto_fixable_count: int = 0  # 可自动修复错误数
    recent_errors: list[ErrorInfo] = None  # 最近错误列表

    def __post_init__(self):
        if self.by_severity is None:
            self.by_severity = {severity: 0 for severity in ErrorSeverity}
        if self.by_category is None:
            self.by_category = {category: 0 for category in ErrorCategory}
        if self.by_data_type is None:
            self.by_data_type = {}
        if self.recent_errors is None:
            self.recent_errors = []


@dataclass
class RepairSuggestion:
    """修复建议"""

    suggestion_id: str  # 建议ID
    error_category: ErrorCategory  # 错误类别
    title: str  # 建议标题
    description: str  # 详细描述
    action_steps: list[str]  # 操作步骤
    priority: ErrorSeverity  # 优先级
    auto_fixable: bool = False  # 是否可自动修复
    estimated_time_minutes: int = 0  # 预估修复时间（分钟）
    affected_data_types: list[DataType] = None  # 影响的数据类型

    def __post_init__(self):
        if self.affected_data_types is None:
            self.affected_data_types = []


class ErrorStatusHandler(UnifiedBaseManager):
    """ERROR状态处理服务

    统一处理系统中ERROR状态数据的识别、统计、展示和修复建议
    """

    def __init__(self):
        super().__init__()

    def _initialize(self, **kwargs) -> None:
        """初始化ERROR状态处理服务

        Args:
            **kwargs: 其他初始化参数
        """
        self.logger = logging.getLogger(__name__)
        self.meta_factory = MetaManagerFactory()
        self._error_cache: dict[str, list[ErrorInfo]] = {}
        self._cache_timestamp: dict[str, datetime] = {}
        self._cache_ttl_minutes = 5  # 缓存5分钟

        # 错误分类规则
        self._error_classification_rules = self._init_classification_rules()

        # 修复建议模板
        self._repair_suggestion_templates = self._init_repair_templates()

    def _init_classification_rules(self) -> dict[str, ErrorCategory]:
        """初始化错误分类规则"""
        return {
            "corruption": ErrorCategory.FILE_CORRUPTION,
            "corrupt": ErrorCategory.FILE_CORRUPTION,
            "damaged": ErrorCategory.FILE_CORRUPTION,
            "missing": ErrorCategory.MISSING_FILES,
            "not found": ErrorCategory.MISSING_FILES,
            "file not exist": ErrorCategory.MISSING_FILES,
            "format": ErrorCategory.DATA_FORMAT_ERROR,
            "invalid format": ErrorCategory.DATA_FORMAT_ERROR,
            "parse": ErrorCategory.PARSING_ERROR,
            "parsing": ErrorCategory.PARSING_ERROR,
            "decode": ErrorCategory.ENCODING_ERROR,
            "encoding": ErrorCategory.ENCODING_ERROR,
            "utf-8": ErrorCategory.ENCODING_ERROR,
            "permission": ErrorCategory.PERMISSION_ERROR,
            "access denied": ErrorCategory.PERMISSION_ERROR,
            "network": ErrorCategory.NETWORK_ERROR,
            "connection": ErrorCategory.NETWORK_ERROR,
            "timeout": ErrorCategory.NETWORK_ERROR,
            "validation": ErrorCategory.VALIDATION_ERROR,
            "invalid": ErrorCategory.VALIDATION_ERROR,
        }

    def _init_repair_templates(self) -> dict[ErrorCategory, RepairSuggestion]:
        """初始化修复建议模板"""
        templates = {}

        templates[ErrorCategory.FILE_CORRUPTION] = RepairSuggestion(
            suggestion_id="repair_file_corruption",
            error_category=ErrorCategory.FILE_CORRUPTION,
            title="修复文件损坏问题",
            description="检测到数据文件损坏，建议重新下载或从备份恢复",
            action_steps=[
                "1. 备份当前损坏的文件",
                "2. 删除损坏的文件",
                "3. 重新下载数据文件",
                "4. 验证新文件的完整性",
            ],
            priority=ErrorSeverity.HIGH,
            auto_fixable=True,
            estimated_time_minutes=10,
        )

        templates[ErrorCategory.MISSING_FILES] = RepairSuggestion(
            suggestion_id="repair_missing_files",
            error_category=ErrorCategory.MISSING_FILES,
            title="补充缺失文件",
            description="检测到数据文件缺失，建议下载缺失的文件",
            action_steps=[
                "1. 识别缺失的文件列表",
                "2. 检查数据源可用性",
                "3. 下载缺失的文件",
                "4. 验证下载文件的完整性",
            ],
            priority=ErrorSeverity.HIGH,
            auto_fixable=True,
            estimated_time_minutes=15,
        )

        templates[ErrorCategory.DATA_FORMAT_ERROR] = RepairSuggestion(
            suggestion_id="repair_format_error",
            error_category=ErrorCategory.DATA_FORMAT_ERROR,
            title="修复数据格式错误",
            description="检测到数据格式错误，可能需要更新解析逻辑",
            action_steps=[
                "1. 分析数据格式变更",
                "2. 更新数据解析逻辑",
                "3. 重新处理相关数据",
                "4. 验证处理结果",
            ],
            priority=ErrorSeverity.MEDIUM,
            auto_fixable=False,
            estimated_time_minutes=30,
        )

        return templates

    def analyze_error_status(
        self,
        data_types: list[DataType] | None = None,
        symbols: list[str] | None = None,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """分析ERROR状态

        Args:
            data_types: 要分析的数据类型列表，None表示所有类型
            symbols: 要分析的标的列表，None表示所有标的
            force_refresh: 是否强制刷新缓存
            trace_id: 追踪ID

        Returns:
            Dict[str, Any]: 错误分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        try:
            # 确定要分析的数据类型
            if data_types is None:
                data_types = list(DataType)

            # 收集所有错误信息
            all_errors = []
            for data_type in data_types:
                errors = self._collect_errors_for_data_type(
                    data_type, symbols, force_refresh, trace_id
                )
                all_errors.extend(errors)

            # 生成统计信息
            statistics = self._generate_error_statistics(all_errors)

            # 生成修复建议
            repair_suggestions = self._generate_repair_suggestions(all_errors)

            # 记录审计日志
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

        except Exception as e:
            self.logger.error(f"ERROR状态分析失败: {e}")
            audit_logger.log(
                stage="error_status_analysis",
                event="analysis_failed",
                data={"error": str(e)},
                trace_id=trace_id,
            )
            return {"status": "failed", "error": str(e), "trace_id": trace_id}

    def _collect_errors_for_data_type(
        self, data_type: DataType, symbols: list[str] | None, force_refresh: bool, trace_id: str
    ) -> list[ErrorInfo]:
        """收集指定数据类型的错误信息"""
        cache_key = f"{data_type.value}_{hash(tuple(symbols) if symbols else 'all')}"

        # 检查缓存
        if not force_refresh and self._is_cache_valid(cache_key):
            return self._error_cache.get(cache_key, [])

        errors = []

        try:
            # 获取统一元数据管理器
            manager = self.meta_factory.get_manager(data_type)
            if not isinstance(manager, UnifiedDataMetaManager):
                self.logger.warning(f"数据类型 {data_type.value} 不支持统一错误分析")
                return errors

            # 获取ERROR状态处理结果
            error_result = manager.handle_error_status_data(trace_id)

            # 转换为ErrorInfo对象
            for issue in error_result.get("error_issues", []):
                error_info = self._convert_to_error_info(issue, data_type, trace_id)
                if error_info:
                    errors.append(error_info)

            # 更新缓存
            self._error_cache[cache_key] = errors
            self._cache_timestamp[cache_key] = datetime.now()

        except Exception as e:
            self.logger.error(f"收集数据类型 {data_type.value} 的错误信息失败: {e}")
            # 创建系统错误信息
            error_info = ErrorInfo(
                error_id=f"system_error_{data_type.value}_{int(datetime.now().timestamp())}",
                data_type=data_type,
                category=ErrorCategory.SYSTEM_ERROR,
                severity=ErrorSeverity.HIGH,
                message=f"收集错误信息失败: {str(e)}",
                trace_id=trace_id,
            )
            errors.append(error_info)

        return errors

    def _convert_to_error_info(
        self, issue: dict[str, Any], data_type: DataType, trace_id: str
    ) -> ErrorInfo | None:
        """将质量问题转换为ErrorInfo对象"""
        try:
            # 分类错误
            category = self._classify_error(issue.get("message", ""), issue.get("type", ""))

            # 确定严重程度
            severity = self._determine_severity(issue, category)

            # 生成修复建议
            fix_suggestion = self._generate_fix_suggestion(category, issue)

            return ErrorInfo(
                error_id=issue.get("id", f"error_{int(datetime.now().timestamp())}"),
                data_type=data_type,
                symbol=issue.get("symbol"),
                category=category,
                severity=severity,
                message=issue.get("message", "未知错误"),
                details=issue.get("details"),
                file_path=issue.get("file_path"),
                timestamp=datetime.fromisoformat(issue["timestamp"])
                if issue.get("timestamp")
                else datetime.now(),
                trace_id=trace_id,
                auto_fixable=category
                in [ErrorCategory.FILE_CORRUPTION, ErrorCategory.MISSING_FILES],
                fix_suggestion=fix_suggestion,
            )

        except Exception as e:
            self.logger.error(f"转换错误信息失败: {e}")
            return None

    def _classify_error(self, message: str, error_type: str) -> ErrorCategory:
        """分类错误"""
        text = f"{message} {error_type}".lower()

        for keyword, category in self._error_classification_rules.items():
            if keyword in text:
                return category

        return ErrorCategory.OTHER

    def _determine_severity(self, issue: dict[str, Any], category: ErrorCategory) -> ErrorSeverity:
        """确定错误严重程度"""
        # 基于错误类别的默认严重程度
        category_severity_map = {
            ErrorCategory.FILE_CORRUPTION: ErrorSeverity.HIGH,
            ErrorCategory.MISSING_FILES: ErrorSeverity.HIGH,
            ErrorCategory.DATA_FORMAT_ERROR: ErrorSeverity.MEDIUM,
            ErrorCategory.ENCODING_ERROR: ErrorSeverity.MEDIUM,
            ErrorCategory.PERMISSION_ERROR: ErrorSeverity.HIGH,
            ErrorCategory.NETWORK_ERROR: ErrorSeverity.MEDIUM,
            ErrorCategory.PARSING_ERROR: ErrorSeverity.MEDIUM,
            ErrorCategory.VALIDATION_ERROR: ErrorSeverity.LOW,
            ErrorCategory.SYSTEM_ERROR: ErrorSeverity.CRITICAL,
            ErrorCategory.OTHER: ErrorSeverity.LOW,
        }

        # 检查是否有显式的严重程度信息
        if "severity" in issue:
            try:
                return ErrorSeverity(issue["severity"])
            except ValueError:
                pass

        return category_severity_map.get(category, ErrorSeverity.MEDIUM)

    def _generate_fix_suggestion(self, category: ErrorCategory, issue: dict[str, Any]) -> str:
        """生成修复建议"""
        template = self._repair_suggestion_templates.get(category)
        if template:
            return template.description

        return "请检查错误详情并采取相应的修复措施"

    def _generate_error_statistics(self, errors: list[ErrorInfo]) -> ErrorStatistics:
        """生成错误统计信息"""
        stats = ErrorStatistics()
        stats.total_errors = len(errors)

        # 按严重程度统计
        for error in errors:
            stats.by_severity[error.severity] += 1
            stats.by_category[error.category] += 1

            if error.data_type not in stats.by_data_type:
                stats.by_data_type[error.data_type] = 0
            stats.by_data_type[error.data_type] += 1

            if error.severity == ErrorSeverity.CRITICAL:
                stats.critical_count += 1

            if error.auto_fixable:
                stats.auto_fixable_count += 1

        # 最近错误（按时间排序，取前10个）
        stats.recent_errors = sorted(errors, key=lambda x: x.timestamp, reverse=True)[:10]

        return stats

    def _generate_repair_suggestions(self, errors: list[ErrorInfo]) -> list[RepairSuggestion]:
        """生成修复建议列表"""
        suggestions = []
        category_counts = defaultdict(int)

        # 统计各类别错误数量
        for error in errors:
            category_counts[error.category] += 1

        # 为每个错误类别生成建议
        for category, count in category_counts.items():
            if count > 0:
                template = self._repair_suggestion_templates.get(category)
                if template:
                    # 复制模板并更新信息
                    suggestion = RepairSuggestion(
                        suggestion_id=f"{template.suggestion_id}_{int(datetime.now().timestamp())}",
                        error_category=category,
                        title=f"{template.title} ({count}个错误)",
                        description=template.description,
                        action_steps=template.action_steps.copy(),
                        priority=template.priority,
                        auto_fixable=template.auto_fixable,
                        estimated_time_minutes=template.estimated_time_minutes
                        * min(count, 5),  # 最多按5个计算
                        affected_data_types=list(
                            set(error.data_type for error in errors if error.category == category)
                        ),
                    )
                    suggestions.append(suggestion)

        # 按优先级排序
        priority_order = {
            ErrorSeverity.CRITICAL: 0,
            ErrorSeverity.HIGH: 1,
            ErrorSeverity.MEDIUM: 2,
            ErrorSeverity.LOW: 3,
            ErrorSeverity.INFO: 4,
        }

        suggestions.sort(key=lambda x: priority_order.get(x.priority, 999))

        return suggestions

    def _is_cache_valid(self, cache_key: str) -> bool:
        """检查缓存是否有效"""
        if cache_key not in self._cache_timestamp:
            return False

        cache_time = self._cache_timestamp[cache_key]
        return (datetime.now() - cache_time).total_seconds() < self._cache_ttl_minutes * 60

    def get_error_summary(self, data_types: list[DataType] | None = None) -> dict[str, Any]:
        """获取错误摘要信息

        Args:
            data_types: 要统计的数据类型列表

        Returns:
            Dict[str, Any]: 错误摘要
        """
        try:
            analysis_result = self.analyze_error_status(data_types=data_types)

            if analysis_result["status"] != "success":
                return {"status": "failed", "error": analysis_result.get("error", "未知错误")}

            statistics = analysis_result["statistics"]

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

        except Exception as e:
            self.logger.error(f"获取错误摘要失败: {e}")
            return {"status": "failed", "error": str(e)}

    def clear_error_cache(self):
        """清空错误缓存"""
        self._error_cache.clear()
        self._cache_timestamp.clear()
        self.logger.info("错误缓存已清空")


# 单例模式
_error_status_handler_instance = None


def get_error_status_handler() -> ErrorStatusHandler:
    """获取ERROR状态处理服务实例（单例模式）"""
    global _error_status_handler_instance
    if _error_status_handler_instance is None:
        _error_status_handler_instance = ErrorStatusHandler()
    return _error_status_handler_instance
