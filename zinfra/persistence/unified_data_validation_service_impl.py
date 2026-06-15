#!/usr/bin/env python3
"""统一数据验证服务实现
基于现有DataValidationFramework实现统一数据验证服务
提供可插拔的验证规则系统和缓存机制
"""

import hashlib
import json
import logging
import threading
import time
from collections import defaultdict
from typing import Any, Protocol, cast

import pandas as pd

# 直接导入接口，现在已移动到share.interfaces
from share.interfaces import IUnifiedDataValidationService
from share.interfaces.i_unified_data_validation_service import ValidationContext, ValidationRule
from share.types import (
    ValidationIssue,
    ValidationLevel,
    ValidationReport,
    ValidationSeverity,
)
from zinfra.persistence.data_validation_framework import DataValidationFramework


class ValidationRuleRegistry:
    """验证规则注册表"""

    def get_rules_for_data_type(self, data_type: str) -> list[ValidationRule]:
        """获取指定数据类型的验证规则"""
        return []


class ValidationPerformanceMonitor(Protocol):
    """验证性能监控回调协议。"""

    def record_validation_event(
        self,
        *,
        data_type: str,
        validation_time: float,
        is_cached: bool,
        success: bool,
        error: str | None = None,
    ) -> None:
        """记录一次数据验证事件。"""


class ValidationCache:
    """验证结果缓存"""

    def __init__(self, max_size: int = 1000, ttl_seconds: int = 3600):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self.cache: dict[str, dict[str, Any]] = {}
        self.access_times: dict[str, float] = {}
        self.lock = threading.RLock()

    def _generate_cache_key(self, data_hash: str, context: ValidationContext) -> str:
        """生成缓存键"""
        context_dict = {
            "data_type": context.data_type,
            "validation_level": (
                context.validation_level.value if context.validation_level else "NORMAL"
            ),
        }
        context_str = json.dumps(context_dict, sort_keys=True)
        return f"{data_hash}_{hashlib.md5(context_str.encode()).hexdigest()}"

    def get(self, data_hash: str, context: ValidationContext) -> ValidationReport | None:
        """获取缓存的验证结果"""
        cache_key = self._generate_cache_key(data_hash, context)

        with self.lock:
            if cache_key in self.cache:
                cached_item = self.cache[cache_key]
                if time.time() - cached_item["timestamp"] < self.ttl_seconds:
                    self.access_times[cache_key] = time.time()
                    return cast(ValidationReport, cached_item["report"])
                # 缓存过期，删除
                del self.cache[cache_key]
                del self.access_times[cache_key]

        return None

    def put(self, data_hash: str, context: ValidationContext, report: ValidationReport) -> None:
        """缓存验证结果"""
        cache_key = self._generate_cache_key(data_hash, context)

        with self.lock:
            # 如果缓存已满，删除最久未访问的项
            if len(self.cache) >= self.max_size:
                oldest_key = min(self.access_times.keys(), key=lambda k: self.access_times[k])
                del self.cache[oldest_key]
                del self.access_times[oldest_key]

            self.cache[cache_key] = {
                "report": report,
                "timestamp": time.time(),
            }
            self.access_times[cache_key] = time.time()


class UnifiedDataValidationServiceImpl(IUnifiedDataValidationService):
    """统一数据验证服务实现"""

    def __init__(
        self,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        enable_cache: bool = True,
        cache_max_size: int = 1000,
        cache_ttl_seconds: int = 3600,
        cache_manager: object | None = None,
        performance_monitor: ValidationPerformanceMonitor | None = None,
    ):
        self.validation_framework = DataValidationFramework()
        self.validation_level = validation_level
        self.enable_cache = enable_cache
        self._cache_manager = cache_manager
        self._performance_monitor = performance_monitor

        # 初始化缓存
        self.cache: ValidationCache | None = (
            ValidationCache(cache_max_size, cache_ttl_seconds) if enable_cache else None
        )

        # 初始化规则注册表
        self.rule_registry = ValidationRuleRegistry()

        # 性能统计
        self.performance_stats: defaultdict[str, list[float]] = defaultdict(list)
        self.stats_lock = threading.RLock()

        self.logger = logging.getLogger(__name__)

    def _calculate_data_hash(self, data: pd.DataFrame) -> str:
        """计算数据哈希值"""
        if data.empty:
            return "empty_dataframe"

        # 使用数据的形状、列名和部分数据计算哈希
        shape_str = f"{data.shape[0]}x{data.shape[1]}"
        columns_str = "_".join(sorted(data.columns.astype(str)))

        # 取前几行和后几行的数据计算哈希
        sample_size = min(5, len(data))
        if sample_size > 0:
            head_data = data.head(sample_size).to_string()
            tail_data = data.tail(sample_size).to_string()
            data_sample = head_data + tail_data
        else:
            data_sample = ""

        hash_input = f"{shape_str}_{columns_str}_{data_sample}"
        return hashlib.md5(hash_input.encode()).hexdigest()

    def _apply_custom_rules(
        self,
        data: pd.DataFrame,
        context: ValidationContext,
    ) -> list[ValidationIssue]:
        """应用自定义验证规则"""
        issues: list[ValidationIssue] = []

        # 示例：检查数据是否为空
        if data.empty:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="数据为空",
                    details={"data_type": context.data_type},
                ),
            )

        return issues

    def validate_dataframe(
        self,
        data: pd.DataFrame,
        context: ValidationContext,
    ) -> ValidationReport:
        """验证DataFrame数据"""
        start_time = time.time()
        data_type = context.data_type or "unknown"

        try:
            # 计算数据哈希
            data_hash = self._calculate_data_hash(data)

            # 检查缓存
            if self.enable_cache and self.cache:
                cached_report = self.cache.get(data_hash, context)
                if cached_report:
                    self.logger.debug("使用缓存的验证结果 %s", data_type)

                    # 记录缓存命中的性能监控事件
                    if self._performance_monitor:
                        validation_time = time.time() - start_time
                        self._performance_monitor.record_validation_event(
                            data_type=data_type,
                            validation_time=validation_time,
                            is_cached=True,
                            success=True,
                        )

                    return cached_report

            # 执行验证
            validation_result = self.validation_framework.validate_dataframe_report(
                data,
                validation_level=self.validation_level,
            )

            # 应用自定义规则
            custom_issues = self._apply_custom_rules(data, context)

            # 合并验证结果
            all_issues = validation_result.issues + custom_issues

            # 创建验证报告
            # 计算错误和警告数量
            error_count = len(
                [issue for issue in all_issues if issue.level == ValidationSeverity.ERROR]
            )
            warning_count = len(
                [issue for issue in all_issues if issue.level == ValidationSeverity.WARNING]
            )

            report = ValidationReport(
                total_files=1,
                passed_files=0 if error_count > 0 else 1,
                warning_files=1 if (error_count == 0 and warning_count > 0) else 0,
                error_files=1 if error_count > 0 else 0,
                issues=all_issues,
                summary={
                    "total_issues": len(all_issues),
                    "errors": error_count,
                    "warnings": warning_count,
                    "data_type": data_type,
                    "validation_time": time.time() - start_time,
                    "data_shape": data.shape,
                    "data_hash": data_hash,
                },
            )

            # 缓存结果
            if self.enable_cache and self.cache:
                self.cache.put(data_hash, context, report)

            # 更新性能统计
            validation_time = time.time() - start_time
            self._update_performance_metrics(data_type, validation_time)

            # 记录性能监控事件
            if self._performance_monitor:
                self._performance_monitor.record_validation_event(
                    data_type=data_type,
                    validation_time=validation_time,
                    is_cached=False,
                    success=True,
                )

            return report

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("数据验证失败: %s", e)

            # 记录失败的性能监控事件
            if self._performance_monitor:
                validation_time = time.time() - start_time
                self._performance_monitor.record_validation_event(
                    data_type=data_type,
                    validation_time=validation_time,
                    is_cached=False,
                    success=False,
                    error=str(e),
                )

            # 返回错误报告
            return ValidationReport(
                total_files=1,
                passed_files=0,
                warning_files=0,
                error_files=1,
                issues=[
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message=f"验证过程中发生错误 {e!s}",
                        details={"exception_type": type(e).__name__},
                    ),
                ],
                summary={
                    "total_issues": 1,
                    "errors": 1,
                    "warnings": 0,
                    "data_type": data_type,
                    "validation_time": time.time() - start_time,
                    "error": str(e),
                },
            )

    def _update_performance_metrics(self, data_type: str, validation_time: float):
        """更新性能统计"""
        with self.stats_lock:
            self.performance_stats[data_type].append(validation_time)

            # 保持最多100次的统计
            if len(self.performance_stats[data_type]) > 100:
                self.performance_stats[data_type] = self.performance_stats[data_type][-100:]

    def get_performance_stats(self) -> dict[str, Any]:
        """获取性能统计信息"""
        with self.stats_lock:
            stats = {}
            for data_type, times in self.performance_stats.items():
                if times:
                    stats[data_type] = {
                        "count": len(times),
                        "avg_time": sum(times) / len(times),
                        "min_time": min(times),
                        "max_time": max(times),
                        "total_time": sum(times),
                    }
            return stats

    def clear_cache(self) -> None:
        """清空验证缓存"""
        if self.cache:
            with self.cache.lock:
                self.cache.cache.clear()
                self.cache.access_times.clear()
            self.logger.info("验证缓存已清空")

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        if not self.cache:
            return {"enabled": False}

        with self.cache.lock:
            return {
                "enabled": True,
                "size": len(self.cache.cache),
                "max_size": self.cache.max_size,
                "ttl_seconds": self.cache.ttl_seconds,
                "hit_rate": self._calculate_cache_hit_rate(),
            }

    def _calculate_cache_hit_rate(self) -> float:
        """计算缓存命中率"""
        # 这里需要实现缓存命中率的计算逻辑
        # 暂时返回0.0，实际实现需要跟踪命中和未命中次数
        return 0.0
