#!/usr/bin/env python3
"""健康监控模块

提供服务健康检查、监控和恢复功能

注意：HealthCheckStrategy 和 RecoveryAction 已迁移到 share.types.performance_types
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Event, Lock, Thread
from typing import TypedDict

from config.unified_config_v2 import config_manager as unified_config_manager
from share.types.performance_types import HealthCheckStrategy, RecoveryAction
from zinfra.base.audit import AuditAction, AuditLevel, audit_logger, generate_trace_id
from zinfra.logging import get_logger
from zservices.governance.service_base import ServiceHealthStatus

# 健康监控属于 zservices 治理域，依赖同域的 ServiceGovernanceFactory 实现。
from zservices.governance.service_factory import ServiceGovernanceFactory

# 提取ServiceHealthStatus的属性值，避免类型检查问题
HEALTHY_STATUS = ServiceHealthStatus.HEALTHY
DEGRADED_STATUS = ServiceHealthStatus.DEGRADED
UNHEALTHY_STATUS = ServiceHealthStatus.UNHEALTHY
UNKNOWN_STATUS = ServiceHealthStatus.UNKNOWN
HEALTH_MONITOR_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _as_service_health_status(value: object) -> ServiceHealthStatus:
    return value if isinstance(value, ServiceHealthStatus) else UNKNOWN_STATUS


# 注意：HealthCheckStrategy 和 RecoveryAction 已迁移到 share.types.performance_types
# 此处保留注释以说明迁移情况


class MonitorMetrics(TypedDict):
    total_checks: int
    healthy_checks: int
    unhealthy_checks: int
    recovery_attempts: int
    successful_recoveries: int
    failed_recoveries: int
    last_check_time: str | None


@dataclass
class HealthCheckResult:
    """健康检查结果"""

    service_name: str
    status: ServiceHealthStatus
    check_time: datetime
    details: JsonDict = field(default_factory=dict)
    metrics: JsonDict = field(default_factory=dict)
    error_message: str | None = None
    recovery_suggested: bool = False
    recovery_action: RecoveryAction = RecoveryAction.NONE


@dataclass
class HealthMonitorConfig:
    """健康监控配置"""

    check_interval: int = 300  # 检查间隔（秒）
    strategy: HealthCheckStrategy = HealthCheckStrategy.DETAILED
    enable_auto_recovery: bool = True
    max_recovery_attempts: int = 3
    recovery_cooldown: int = 600  # 恢复冷却时间（秒）
    alert_threshold: int = 2  # 连续失败次数告警阈值
    history_retention_days: int = 7  # 历史记录保留天数


class ServiceHealthMonitor:
    """服务健康监控器
    负责监控所有注册服务的健康状态, 提供自动恢复和告警功能
    """

    def __init__(
        self,
        service_factory: ServiceGovernanceFactory,
        config: HealthMonitorConfig | None = None,
        config_manager: object | None = None,
    ) -> None:
        """初始化健康监控器

        Args:
            service_factory: 服务工厂实例
            config: 监控配置
            config_manager: 配置管理器

        """
        self.service_factory = service_factory
        self.config = config or HealthMonitorConfig()
        self.config_manager = config_manager or unified_config_manager
        self.logger = get_logger("ServiceHealthMonitor")

        # 监控状态
        self._running = False
        self._monitor_thread: Thread | None = None
        self._stop_event = Event()
        self._lock = Lock()

        # 健康状态历史
        self._health_history: dict[str, list[HealthCheckResult]] = {}
        self._failure_counts: dict[str, int] = {}
        self._last_recovery_time: dict[str, datetime] = {}
        self._recovery_attempts: dict[str, int] = {}

        # 自定义恢复动作
        self._custom_recovery_actions: dict[str, Callable[[str], bool]] = {}

        # 监控指标
        self._monitor_metrics: MonitorMetrics = {
            "total_checks": 0,
            "healthy_checks": 0,
            "unhealthy_checks": 0,
            "recovery_attempts": 0,
            "successful_recoveries": 0,
            "failed_recoveries": 0,
            "last_check_time": None,
        }

        self._monitor_trace_id = generate_trace_id()

        # 审计监控器初始化
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="health_monitor",
            level=AuditLevel.INFO,
            details={
                "event": "monitor_initialized",
                "data": {
                    "initialization_time": datetime.now().isoformat(),
                    "config": {
                        "check_interval": self.config.check_interval,
                        "strategy": self.config.strategy.value,
                        "enable_auto_recovery": self.config.enable_auto_recovery,
                    },
                },
            },
        )

        self.logger.info("服务健康监控器初始化完成")

    def _dict_value(self, value: object) -> JsonDict:
        if not isinstance(value, dict):
            return {}
        return {str(key): item for key, item in value.items()}

    def start(self) -> None:
        """启动健康监控"""
        if self._running:
            self.logger.warning("健康监控器已在运行")
            return

        self._running = True
        self._stop_event.clear()

        # 启动监控线程
        self._monitor_thread = Thread(target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()

        # 审计监控启动
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="health_monitor",
            level=AuditLevel.INFO,
            details={
                "event": "monitor_started",
                "data": {
                    "start_time": datetime.now().isoformat(),
                    "check_interval": self.config.check_interval,
                },
            },
        )

        self.logger.info("服务健康监控器已启动")

    def stop(self) -> None:
        """停止健康监控"""
        if not self._running:
            return

        self._running = False
        self._stop_event.set()

        # 等待监控线程结束
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=10)

        # 审计监控停止
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="health_monitor",
            level=AuditLevel.INFO,
            details={
                "event": "monitor_stopped",
                "data": {
                    "stop_time": datetime.now().isoformat(),
                    "final_metrics": self._monitor_metrics.copy(),
                },
            },
        )

        self.logger.info("服务健康监控器已停止")

    def _monitor_loop(self):
        """监控主循环"""
        while self._running and not self._stop_event.is_set():
            try:
                # 执行健康检查
                self._perform_health_checks()

                # 清理过期历史记录
                self._cleanup_history()

                # 等待下次检查
                if self._stop_event.wait(timeout=self.config.check_interval):
                    break

            except HEALTH_MONITOR_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("监控循环异常: %s", e)

                # 审计监控异常
                audit_logger.log(
                    action=AuditAction.EXECUTE,
                    resource="health_monitor",
                    level=AuditLevel.ERROR,
                    details={
                        "event": "monitor_loop_exception",
                        "data": {
                            "error_message": str(e),
                            "error_type": type(e).__name__,
                        },
                    },
                )

                # 短暂等待后继续
                if self._stop_event.wait(timeout=60):
                    break

    def _perform_health_checks(self):
        """执行健康检查"""
        check_time = datetime.now()
        services = self.service_factory.list_services()

        if not services:
            return

        check_results = []

        for service_name in services:
            try:
                result = self._check_service_health(service_name, check_time)
                check_results.append(result)

                # 处理检查结果
                self._process_health_result(result)

            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.error("检查服务%s 健康状态失败 %s", service_name, e)

                # 创建失败结果
                result = HealthCheckResult(
                    service_name=service_name,
                    status=UNHEALTHY_STATUS,
                    check_time=check_time,
                    error_message=str(e),
                    recovery_suggested=True,
                    recovery_action=RecoveryAction.RESTART,
                )

                check_results.append(result)
                self._process_health_result(result)

        # 更新监控指标
        self._update_monitor_metrics(check_results)

        # 审计健康检查汇总
        self._audit_health_check_summary(check_results)

    def _check_service_health(self, service_name: str, check_time: datetime) -> HealthCheckResult:
        """检查单个服务的健康状态
        Args:
            service_name: 服务名称
            check_time: 检查时间
        Returns:
            健康检查结果
        """
        service = self.service_factory.get_service(service_name)
        if not service:
            return HealthCheckResult(
                service_name=service_name,
                status=UNHEALTHY_STATUS,
                check_time=check_time,
                error_message="服务实例不存在",
                recovery_suggested=True,
                recovery_action=RecoveryAction.RESTART,
            )

        # 执行健康检查
        health_info = service.check_health()

        # 根据策略获取额外信息
        if self.config.strategy in [
            HealthCheckStrategy.DETAILED,
            HealthCheckStrategy.COMPREHENSIVE,
        ]:
            # 获取性能指标
            if hasattr(service, "get_metrics"):
                try:
                    metrics = self._dict_value(service.get_metrics())
                    health_info["metrics"] = metrics
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                    self.logger.warning("获取服务 %s 性能指标失败: %s", service_name, e)

        details = self._dict_value(health_info.get("details"))
        error_raw = details.get("error_message")

        # 创建检查结果
        result = HealthCheckResult(
            service_name=service_name,
            status=_as_service_health_status(health_info.get("status")),
            check_time=check_time,
            details=details,
            metrics=self._dict_value(health_info.get("metrics")),
            error_message=str(error_raw) if error_raw is not None else None,
        )

        # 确定恢复建议
        if result.status in [UNHEALTHY_STATUS, DEGRADED_STATUS]:
            result.recovery_suggested = True
            result.recovery_action = self._determine_recovery_action(service_name, result)

        return result

    def _process_health_result(self, result: HealthCheckResult):
        """处理健康检查结果
        Args:
            result: 健康检查结果
        """
        with self._lock:
            service_name = result.service_name

            # 记录历史
            if service_name not in self._health_history:
                self._health_history[service_name] = []

            self._health_history[service_name].append(result)

            # 更新失败计数
            if result.status == HEALTHY_STATUS:
                self._failure_counts[service_name] = 0
            else:
                self._failure_counts[service_name] = self._failure_counts.get(service_name, 0) + 1

            # 检查是否需要告警
            if self._failure_counts[service_name] >= self.config.alert_threshold:
                self._trigger_alert(result)

            # 检查是否需要自动恢复
            if (
                self.config.enable_auto_recovery
                and result.recovery_suggested
                and self._should_attempt_recovery(service_name)
            ):
                self._attempt_recovery(result)

    def _determine_recovery_action(
        self,
        service_name: str,
        result: HealthCheckResult,
    ) -> RecoveryAction:
        """确定恢复动作

        Args:
            service_name: 服务名称
            result: 健康检查结果
        Returns:
            建议的恢复动作

        """
        # 检查是否有自定义恢复动作
        if service_name in self._custom_recovery_actions:
            return RecoveryAction.CUSTOM

        # 根据错误类型确定恢复动作
        if result.status == UNHEALTHY_STATUS:
            if "初始化失败" in (result.error_message or ""):
                return RecoveryAction.RESTART
            if "配置错误" in (result.error_message or ""):
                return RecoveryAction.RESET
            return RecoveryAction.RESTART
        if result.status == DEGRADED_STATUS:
            return RecoveryAction.RESET

        return RecoveryAction.NONE

    def _should_attempt_recovery(self, service_name: str) -> bool:
        """判断是否应该尝试恢复

        Args:
            service_name: 服务名称

        Returns:
            是否应该尝试恢复

        """
        # 检查恢复尝试次数
        attempts = self._recovery_attempts.get(service_name, 0)
        if attempts >= self.config.max_recovery_attempts:
            return False

        # 检查冷却时间
        last_recovery = self._last_recovery_time.get(service_name)
        if last_recovery:
            cooldown_end = last_recovery + timedelta(seconds=self.config.recovery_cooldown)
            if datetime.now() < cooldown_end:
                return False

        return True

    def _attempt_recovery(self, result: HealthCheckResult):
        """尝试恢复服务

        Args:
            result: 健康检查结果

        """
        service_name = result.service_name

        try:
            # 审计恢复开始
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="recovery_attempt_start",
                level=AuditLevel.INFO,
                details={
                    "service_name": service_name,
                    "recovery_action": result.recovery_action.value,
                    "failure_count": self._failure_counts.get(service_name, 0),
                    "attempt_number": self._recovery_attempts.get(service_name, 0) + 1,
                },
            )

            # 执行恢复动作
            success = False
            if result.recovery_action == RecoveryAction.RESTART:
                success = self._restart_service(service_name)
            elif result.recovery_action == RecoveryAction.RESET:
                success = self._reset_service(service_name)
            elif result.recovery_action == RecoveryAction.CUSTOM:
                success = self._execute_custom_recovery(service_name)

            # 更新恢复状态
            self._recovery_attempts[service_name] = self._recovery_attempts.get(service_name, 0) + 1
            self._last_recovery_time[service_name] = datetime.now()

            # 更新监控指标
            self._monitor_metrics["recovery_attempts"] += 1
            if success:
                self._monitor_metrics["successful_recoveries"] += 1
                # 重置失败计数
                self._failure_counts[service_name] = 0
                self._recovery_attempts[service_name] = 0
            else:
                self._monitor_metrics["failed_recoveries"] += 1

            # 审计恢复结果
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="recovery_attempt_complete",
                level=AuditLevel.INFO,
                details={
                    "service_name": service_name,
                    "recovery_action": result.recovery_action.value,
                    "success": success,
                    "total_attempts": self._recovery_attempts[service_name],
                },
            )

            if success:
                self.logger.info("服务 %s 恢复成功", service_name)
            else:
                self.logger.warning("服务 %s 恢复失败", service_name)

        except HEALTH_MONITOR_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("恢复服务 %s 时出错: %s", service_name, e)

            # 审计恢复异常
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="recovery_attempt_exception",
                level=AuditLevel.ERROR,
                details={
                    "service_name": service_name,
                    "error_message": str(e),
                    "error_type": type(e).__name__,
                },
            )

    def _restart_service(self, service_name: str) -> bool:
        """重启服务

        Args:
            service_name: 服务名称

        Returns:
            是否成功

        """
        try:
            service = self.service_factory.get_service(service_name)
            if service:
                # 关闭服务
                service.shutdown()

                # 重新创建服务（这里需要根据具体服务类型实现）
                # 暂时返回True, 实际实现需要根据服务工厂的能力
                return True

            return False

        except HEALTH_MONITOR_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("重启服务 %s 失败: %s", service_name, e)
            return False

    def _reset_service(self, service_name: str) -> bool:
        """重置服务状态
        Args:
            service_name: 服务名称

        Returns:
            是否成功

        """
        try:
            service = self.service_factory.get_service(service_name)
            if service and hasattr(service, "reset"):
                service.reset()
                return True

            return False

        except HEALTH_MONITOR_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("重置服务 %s 失败: %s", service_name, e)
            return False

    def _execute_custom_recovery(self, service_name: str) -> bool:
        """执行自定义恢复动作
        Args:
            service_name: 服务名称

        Returns:
            是否成功

        """
        try:
            recovery_func = self._custom_recovery_actions.get(service_name)
            if recovery_func:
                return recovery_func(service_name)

            return False

        except HEALTH_MONITOR_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("执行自定义恢复动作失败 %s", e)
            return False

    def _trigger_alert(self, result: HealthCheckResult):
        """触发告警

        Args:
            result: 健康检查结果

        """
        alert_data = {
            "service_name": result.service_name,
            "status": result.status,
            "failure_count": self._failure_counts.get(result.service_name, 0),
            "error_message": result.error_message,
            "alert_time": datetime.now().isoformat(),
        }

        # 审计告警
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="health_monitor",
            level=AuditLevel.WARNING,
            details={
                "event": "service_alert",
                "data": alert_data,
            },
        )

        self.logger.warning("服务告警: %s - %s", result.service_name, result.error_message)

    def _audit_health_check_summary(self, results: list[HealthCheckResult]):
        """审计健康检查汇总
        Args:
            results: 健康检查结果列表
        """
        summary = {
            "total_services": len(results),
            "healthy_count": sum(1 for r in results if r.status == HEALTHY_STATUS),
            "degraded_count": sum(1 for r in results if r.status == DEGRADED_STATUS),
            "unhealthy_count": sum(1 for r in results if r.status == UNHEALTHY_STATUS),
            "check_time": datetime.now().isoformat(),
        }

        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="health_monitor",
            level=AuditLevel.INFO,
            details={
                "event": "health_check_summary",
                "data": summary,
            },
        )

    def _update_monitor_metrics(self, results: list[HealthCheckResult]):
        """更新监控指标

        Args:
            results: 健康检查结果列表

        """
        self._monitor_metrics["total_checks"] += len(results)
        self._monitor_metrics["last_check_time"] = datetime.now().isoformat()

        for result in results:
            if result.status == HEALTHY_STATUS:
                self._monitor_metrics["healthy_checks"] += 1
            else:
                self._monitor_metrics["unhealthy_checks"] += 1

    def _cleanup_history(self):
        """清理过期的历史记录"""
        cutoff_time = datetime.now() - timedelta(days=self.config.history_retention_days)

        with self._lock:
            for service_name in list(self._health_history.keys()):
                history = self._health_history[service_name]
                # 保留未过期的记录
                self._health_history[service_name] = [
                    result for result in history if result.check_time > cutoff_time
                ]

                # 如果历史记录为空, 删除该服务的记录
                if not self._health_history[service_name]:
                    del self._health_history[service_name]

    def register_custom_recovery_action(
        self,
        service_name: str,
        recovery_func: Callable[[str], bool],
    ) -> None:
        """注册自定义恢复动作
        Args:
            service_name: 服务名称
            recovery_func: 恢复函数, 接收服务名称, 返回是否成功
        """
        self._custom_recovery_actions[service_name] = recovery_func
        self.logger.info("为服务%s 注册了自定义恢复动作", service_name)

    def get_health_summary(self) -> JsonDict:
        """获取健康状态摘要
        Returns:
            健康状态摘要
        """
        with self._lock:
            summary: JsonDict = {
                "monitor_status": "running" if self._running else "stopped",
                "total_services": len(self._health_history),
                "services_with_failures": len(
                    [s for s, c in self._failure_counts.items() if c > 0],
                ),
                "services_in_recovery": len(self._recovery_attempts),
                "monitor_metrics": self._monitor_metrics.copy(),
                "failure_counts": self._failure_counts.copy(),
                "last_check_time": self._monitor_metrics.get("last_check_time"),
            }

            return summary

    def get_service_health_history(
        self,
        service_name: str,
        limit: int = 100,
    ) -> JsonRows:
        """获取服务健康历史

        Args:
            service_name: 服务名称
            limit: 返回记录数限制
        Returns:
            健康历史记录列表

        """
        with self._lock:
            history = self._health_history.get(service_name, [])

            # 按时间倒序排列, 返回最新的记录
            sorted_history = sorted(history, key=lambda x: x.check_time, reverse=True)

            return [
                {
                    "status": result.status,
                    "check_time": result.check_time.isoformat(),
                    "error_message": result.error_message,
                    "recovery_suggested": result.recovery_suggested,
                }
                for result in sorted_history[:limit]
            ]
