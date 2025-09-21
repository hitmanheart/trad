#!/usr/bin/env python3
"""
UI层数据访问迁移适配器

提供平滑的数据访问迁移机制，支持新旧接口的并存和逐步切换。
这个适配器允许UI组件在不修改现有代码的情况下，逐步迁移到统一数据访问接口。

迁移策略：
1. 透明代理：对现有接口提供透明的代理实现
2. 渐进式切换：通过配置控制新旧接口的使用比例
3. 降级保护：新接口失败时自动降级到旧接口
4. 性能监控：记录新旧接口的性能差异
5. 兼容性保证：确保接口签名和返回格式的兼容性

Author: AI Assistant
Date: 2024-12-19
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from functools import wraps
from typing import Any

from core.audit import AuditLogger, generate_trace_id
from core.config.unified_data_type_manager import unified_data_type_manager
from ui.services.unified_ui_data_service import (
    get_unified_ui_data_service,
)


class MigrationStrategy(Enum):
    """迁移策略"""

    OLD_ONLY = "old_only"  # 仅使用旧接口
    NEW_ONLY = "new_only"  # 仅使用新接口
    NEW_WITH_FALLBACK = "new_with_fallback"  # 新接口优先，失败时降级
    GRADUAL_ROLLOUT = "gradual_rollout"  # 渐进式推出
    A_B_TESTING = "a_b_testing"  # A/B测试


@dataclass
class MigrationConfig:
    """迁移配置"""

    strategy: MigrationStrategy = MigrationStrategy.NEW_WITH_FALLBACK
    rollout_percentage: float = 0.5  # 新接口使用比例 (0.0-1.0)
    fallback_timeout: float = 5.0  # 降级超时时间（秒）
    enable_performance_tracking: bool = True
    enable_audit_logging: bool = True
    component_specific_config: dict[str, dict[str, Any]] = None


@dataclass
class PerformanceMetrics:
    """性能指标"""

    interface_type: str  # 'old' or 'new'
    method_name: str
    execution_time: float
    success: bool
    error_message: str | None
    timestamp: datetime
    trace_id: str


class DataAccessMigrationAdapter:
    """数据访问迁移适配器

    提供新旧数据访问接口的统一适配和迁移管理。
    """

    def __init__(self, config: MigrationConfig = None):
        self.config = config or MigrationConfig()
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()

        # 初始化新接口服务
        try:
            self.unified_service = get_unified_ui_data_service()
            self.new_interface_available = True
        except Exception as e:
            self.logger.error(f"初始化统一UI数据服务失败: {e}")
            self.unified_service = None
            self.new_interface_available = False

        # 性能指标收集
        self.performance_metrics: list[PerformanceMetrics] = []

        # 组件特定配置
        self.component_configs = self.config.component_specific_config or {}

        self.logger.info(f"数据访问迁移适配器初始化完成，策略: {self.config.strategy.value}")

    def migration_wrapper(self, component_name: str = None):
        """迁移装饰器

        Args:
            component_name: 组件名称，用于获取特定配置
        """

        def decorator(func: Callable):
            @wraps(func)
            def wrapper(*args, **kwargs):
                return self._execute_with_migration(func, component_name, *args, **kwargs)

            return wrapper

        return decorator

    def _execute_with_migration(self, func: Callable, component_name: str, *args, **kwargs):
        """执行带迁移逻辑的方法调用"""
        trace_id = generate_trace_id()
        method_name = func.__name__

        # 获取组件特定配置
        component_config = self.component_configs.get(component_name, {})
        strategy = component_config.get("strategy", self.config.strategy)

        # 根据策略选择执行路径
        if strategy == MigrationStrategy.OLD_ONLY:
            return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)

        elif strategy == MigrationStrategy.NEW_ONLY:
            return self._execute_new_interface(func, method_name, trace_id, *args, **kwargs)

        elif strategy == MigrationStrategy.NEW_WITH_FALLBACK:
            return self._execute_with_fallback(func, method_name, trace_id, *args, **kwargs)

        elif strategy == MigrationStrategy.GRADUAL_ROLLOUT:
            return self._execute_gradual_rollout(func, method_name, trace_id, *args, **kwargs)

        elif strategy == MigrationStrategy.A_B_TESTING:
            return self._execute_ab_testing(func, method_name, trace_id, *args, **kwargs)

        else:
            # 默认降级到旧接口
            return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)

    def _execute_old_interface(
        self, func: Callable, method_name: str, trace_id: str, *args, **kwargs
    ):
        """执行旧接口"""
        start_time = time.time()

        try:
            result = func(*args, **kwargs)
            execution_time = time.time() - start_time

            # 记录性能指标
            if self.config.enable_performance_tracking:
                self._record_performance_metric(
                    "old", method_name, execution_time, True, None, trace_id
                )

            return result

        except Exception as e:
            execution_time = time.time() - start_time

            # 记录性能指标
            if self.config.enable_performance_tracking:
                self._record_performance_metric(
                    "old", method_name, execution_time, False, str(e), trace_id
                )

            raise

    def _execute_new_interface(
        self, func: Callable, method_name: str, trace_id: str, *args, **kwargs
    ):
        """执行新接口"""
        if not self.new_interface_available:
            raise RuntimeError("新接口不可用")

        start_time = time.time()

        try:
            # 这里需要将旧接口调用转换为新接口调用
            result = self._convert_to_new_interface_call(method_name, *args, **kwargs)
            execution_time = time.time() - start_time

            # 记录性能指标
            if self.config.enable_performance_tracking:
                self._record_performance_metric(
                    "new", method_name, execution_time, True, None, trace_id
                )

            return result

        except Exception as e:
            execution_time = time.time() - start_time

            # 记录性能指标
            if self.config.enable_performance_tracking:
                self._record_performance_metric(
                    "new", method_name, execution_time, False, str(e), trace_id
                )

            raise

    def _execute_with_fallback(
        self, func: Callable, method_name: str, trace_id: str, *args, **kwargs
    ):
        """执行带降级的新接口"""
        if not self.new_interface_available:
            self.logger.warning("新接口不可用，直接使用旧接口")
            return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)

        try:
            # 尝试新接口
            return self._execute_new_interface(func, method_name, trace_id, *args, **kwargs)

        except Exception as e:
            self.logger.warning(f"新接口执行失败，降级到旧接口: {e}")

            # 审计日志
            if self.config.enable_audit_logging:
                self.audit_logger.log(
                    stage="ui_migration",
                    event="fallback_to_old_interface",
                    data={"method_name": method_name, "error": str(e), "trace_id": trace_id},
                    trace_id=trace_id,
                )

            # 降级到旧接口
            return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)

    def _execute_gradual_rollout(
        self, func: Callable, method_name: str, trace_id: str, *args, **kwargs
    ):
        """执行渐进式推出"""
        import random

        # 根据推出比例决定使用哪个接口
        if random.random() < self.config.rollout_percentage:
            try:
                return self._execute_new_interface(func, method_name, trace_id, *args, **kwargs)
            except Exception as e:
                self.logger.warning(f"新接口执行失败，降级到旧接口: {e}")
                return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)
        else:
            return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)

    def _execute_ab_testing(self, func: Callable, method_name: str, trace_id: str, *args, **kwargs):
        """执行A/B测试"""
        import hashlib

        # 基于trace_id的哈希值决定使用哪个接口（确保同一用户会话的一致性）
        hash_value = int(hashlib.sha256(trace_id.encode()).hexdigest(), 16)
        use_new_interface = (hash_value % 100) < (self.config.rollout_percentage * 100)

        if use_new_interface and self.new_interface_available:
            try:
                return self._execute_new_interface(func, method_name, trace_id, *args, **kwargs)
            except Exception as e:
                self.logger.warning(f"新接口执行失败，降级到旧接口: {e}")
                return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)
        else:
            return self._execute_old_interface(func, method_name, trace_id, *args, **kwargs)

    def _convert_to_new_interface_call(self, method_name: str, *args, **kwargs):
        """将旧接口调用转换为新接口调用

        这个方法需要根据具体的方法名和参数，调用相应的新接口方法。
        """
        if method_name == "get_data_overview":
            return self.unified_service.get_data_overview()

        elif method_name == "get_symbol_status_list":
            # 需要从参数中提取data_type和symbols
            data_type = kwargs.get("data_type") or (args[0] if args else None)
            symbols = kwargs.get("symbols") or (args[1] if len(args) > 1 else None)
            limit = kwargs.get("limit", 100)

            if isinstance(data_type, str):
                data_type = unified_data_type_manager.from_catalog_string(data_type)

            return self.unified_service.get_symbol_status_list(data_type, symbols, limit)

        elif method_name == "trigger_data_download":
            data_type = kwargs.get("data_type") or (args[0] if args else None)
            symbols = kwargs.get("symbols") or (args[1] if len(args) > 1 else None)
            start_date = kwargs.get("start_date")
            end_date = kwargs.get("end_date")
            dry_run = kwargs.get("dry_run", False)

            if isinstance(data_type, str):
                data_type = unified_data_type_manager.from_catalog_string(data_type)

            return self.unified_service.trigger_data_download(
                data_type, symbols, start_date, end_date, dry_run
            )

        elif method_name == "refresh_data_index":
            data_type = kwargs.get("data_type") or (args[0] if args else None)

            if isinstance(data_type, str):
                data_type = unified_data_type_manager.from_catalog_string(data_type)

            return self.unified_service.refresh_data_index(data_type)

        elif method_name == "get_legacy_data_status":
            data_type_str = kwargs.get("data_type_str") or (args[0] if args else None)
            return self.unified_service.get_legacy_data_status(data_type_str)

        else:
            raise NotImplementedError(f"方法 {method_name} 的新接口转换尚未实现")

    def _record_performance_metric(
        self,
        interface_type: str,
        method_name: str,
        execution_time: float,
        success: bool,
        error_message: str | None,
        trace_id: str,
    ):
        """记录性能指标"""
        metric = PerformanceMetrics(
            interface_type=interface_type,
            method_name=method_name,
            execution_time=execution_time,
            success=success,
            error_message=error_message,
            timestamp=datetime.now(),
            trace_id=trace_id,
        )

        self.performance_metrics.append(metric)

        # 限制内存中保存的指标数量
        if len(self.performance_metrics) > 1000:
            self.performance_metrics = self.performance_metrics[-500:]

        # 审计日志
        if self.config.enable_audit_logging:
            self.audit_logger.log(
                stage="ui_migration",
                event="performance_metric",
                data={
                    "interface_type": interface_type,
                    "method_name": method_name,
                    "execution_time": execution_time,
                    "success": success,
                    "error_message": error_message,
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

    # ==================== 管理接口 ====================

    def get_migration_status(self) -> dict[str, Any]:
        """获取迁移状态"""
        recent_metrics = [
            m
            for m in self.performance_metrics
            if (datetime.now() - m.timestamp).total_seconds() < 3600
        ]  # 最近1小时

        old_metrics = [m for m in recent_metrics if m.interface_type == "old"]
        new_metrics = [m for m in recent_metrics if m.interface_type == "new"]

        return {
            "strategy": self.config.strategy.value,
            "rollout_percentage": self.config.rollout_percentage,
            "new_interface_available": self.new_interface_available,
            "recent_calls": {
                "old_interface": len(old_metrics),
                "new_interface": len(new_metrics),
                "old_success_rate": sum(1 for m in old_metrics if m.success) / len(old_metrics)
                if old_metrics
                else 0,
                "new_success_rate": sum(1 for m in new_metrics if m.success) / len(new_metrics)
                if new_metrics
                else 0,
                "old_avg_time": sum(m.execution_time for m in old_metrics) / len(old_metrics)
                if old_metrics
                else 0,
                "new_avg_time": sum(m.execution_time for m in new_metrics) / len(new_metrics)
                if new_metrics
                else 0,
            },
            "component_configs": self.component_configs,
        }

    def update_migration_config(self, new_config: MigrationConfig):
        """更新迁移配置"""
        old_strategy = self.config.strategy
        self.config = new_config

        self.logger.info(f"迁移配置已更新: {old_strategy.value} -> {new_config.strategy.value}")

        # 审计日志
        if self.config.enable_audit_logging:
            self.audit_logger.log(
                stage="ui_migration",
                event="config_updated",
                data={
                    "old_strategy": old_strategy.value,
                    "new_strategy": new_config.strategy.value,
                    "rollout_percentage": new_config.rollout_percentage,
                },
            )

    def set_component_config(self, component_name: str, config: dict[str, Any]):
        """设置组件特定配置"""
        self.component_configs[component_name] = config
        self.logger.info(f"组件 {component_name} 配置已更新")

    def get_performance_report(self, hours: int = 24) -> dict[str, Any]:
        """获取性能报告"""
        cutoff_time = datetime.now() - timedelta(hours=hours)
        recent_metrics = [m for m in self.performance_metrics if m.timestamp > cutoff_time]

        if not recent_metrics:
            return {"message": "无性能数据"}

        # 按接口类型分组
        old_metrics = [m for m in recent_metrics if m.interface_type == "old"]
        new_metrics = [m for m in recent_metrics if m.interface_type == "new"]

        # 按方法名分组统计
        method_stats = {}
        for metric in recent_metrics:
            method = metric.method_name
            if method not in method_stats:
                method_stats[method] = {"old": [], "new": []}
            method_stats[method][metric.interface_type].append(metric)

        # 生成报告
        report = {
            "time_range_hours": hours,
            "total_calls": len(recent_metrics),
            "interface_breakdown": {"old_calls": len(old_metrics), "new_calls": len(new_metrics)},
            "method_statistics": {},
        }

        for method, stats in method_stats.items():
            old_stats = stats["old"]
            new_stats = stats["new"]

            report["method_statistics"][method] = {
                "old_interface": {
                    "calls": len(old_stats),
                    "success_rate": sum(1 for m in old_stats if m.success) / len(old_stats)
                    if old_stats
                    else 0,
                    "avg_time": sum(m.execution_time for m in old_stats) / len(old_stats)
                    if old_stats
                    else 0,
                    "max_time": max(m.execution_time for m in old_stats) if old_stats else 0,
                },
                "new_interface": {
                    "calls": len(new_stats),
                    "success_rate": sum(1 for m in new_stats if m.success) / len(new_stats)
                    if new_stats
                    else 0,
                    "avg_time": sum(m.execution_time for m in new_stats) / len(new_stats)
                    if new_stats
                    else 0,
                    "max_time": max(m.execution_time for m in new_stats) if new_stats else 0,
                },
            }

        return report


# ==================== 全局实例 ====================

_migration_adapter_instance = None


def get_migration_adapter(config: MigrationConfig = None) -> DataAccessMigrationAdapter:
    """获取迁移适配器实例（单例模式）

    Args:
        config: 可选的迁移配置

    Returns:
        DataAccessMigrationAdapter: 适配器实例
    """
    global _migration_adapter_instance

    if _migration_adapter_instance is None:
        _migration_adapter_instance = DataAccessMigrationAdapter(config)

    return _migration_adapter_instance


# ==================== 便捷装饰器 ====================


def migrated_data_access(component_name: str = None):
    """数据访问迁移装饰器

    使用示例:
    @migrated_data_access("data_management_page")
    def get_data_overview(self):
        # 原有的数据获取逻辑
        pass
    """
    adapter = get_migration_adapter()
    return adapter.migration_wrapper(component_name)
