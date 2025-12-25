"""
迁移监控模块
提供系统迁移过程的监控和告警功能,包括数据迁移、配置迁移、服务迁移等。监控迁移进度、性能指标和异常情况,及时发出告警通知。
核心组件:
- MigrationMonitor: 迁移监控器
- AlertRule: 告警规则
- MigrationStatus: 迁移状态
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class MigrationStage(Enum):
    """迁移阶段枚举"""

    PREPARATION = "preparation"  # 准备阶段
    VALIDATION = "validation"  # 验证阶段
    MIGRATION = "migration"  # 迁移阶段
    VERIFICATION = "verification"  # 验证阶段
    ROLLBACK = "rollback"  # 回滚阶段
    COMPLETED = "completed"  # 完成阶段
    FAILED = "failed"  # 失败阶段


class AlertLevel(Enum):
    """告警级别枚举"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class AlertRule:
    """告警规则"""

    name: str
    condition: str
    level: AlertLevel
    threshold: float
    description: str = ""
    enabled: bool = True
    cooldown_seconds: int = 300
    last_triggered: datetime | None = None

    def can_trigger(self) -> bool:
        """检查是否可以触发告警"""
        if not self.enabled:
            return False
        if self.last_triggered is None:
            return True
        time_since_trigger = datetime.now() - self.last_triggered
        return time_since_trigger.total_seconds() >= self.cooldown_seconds

    def trigger(self) -> None:
        """触发告警"""
        self.last_triggered = datetime.now()


@dataclass
class MigrationMetrics:
    """迁移指标"""

    total_items: int = 0
    processed_items: int = 0
    failed_items: int = 0
    success_rate: float = 0.0
    processing_rate: float = 0.0  # 每秒处理数量
    elapsed_time: float = 0.0
    estimated_remaining_time: float = 0.0
    memory_usage_mb: float = 0.0
    cpu_usage_percent: float = 0.0

    def update_progress(self) -> None:
        """更新进度相关指标"""
        if self.total_items > 0:
            self.success_rate = (self.processed_items - self.failed_items) / self.total_items
        if self.elapsed_time > 0:
            self.processing_rate = self.processed_items / self.elapsed_time
            remaining_items = self.total_items - self.processed_items
            if self.processing_rate > 0:
                self.estimated_remaining_time = remaining_items / self.processing_rate

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "total_items": self.total_items,
            "processed_items": self.processed_items,
            "failed_items": self.failed_items,
            "success_rate": self.success_rate,
            "processing_rate": self.processing_rate,
            "elapsed_time": self.elapsed_time,
            "estimated_remaining_time": self.estimated_remaining_time,
            "memory_usage_mb": self.memory_usage_mb,
            "cpu_usage_percent": self.cpu_usage_percent,
        }


@dataclass
class MigrationStatus:
    """迁移状态"""

    migration_id: str
    stage: MigrationStage
    status: str
    metrics: MigrationMetrics = field(default_factory=MigrationMetrics)
    start_time: datetime | None = None
    end_time: datetime | None = None
    error_message: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def is_active(self) -> bool:
        """检查迁移是否正在进行"""
        return self.stage not in [MigrationStage.COMPLETED, MigrationStage.FAILED]

    def get_duration(self) -> timedelta | None:
        """获取迁移持续时间"""
        if self.start_time is None:
            return None
        end_time = self.end_time or datetime.now()
        return end_time - self.start_time

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        duration = self.get_duration()
        return {
            "migration_id": self.migration_id,
            "stage": self.stage.value,
            "status": self.status,
            "metrics": self.metrics.to_dict(),
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": duration.total_seconds() if duration else None,
            "error_message": self.error_message,
            "details": self.details,
        }


class MigrationMonitor:
    """迁移监控器"""

    def __init__(self, alert_callback: Callable | None = None):
        """初始化迁移监控器"""
        """
        Args:
            alert_callback: 告警回调函数
        """
        self.alert_callback = alert_callback
        self._migrations: dict[str, MigrationStatus] = {}
        self._alert_rules: dict[str, AlertRule] = {}
        self._monitoring_thread: threading.Thread | None = None
        self._stop_monitoring = threading.Event()
        self._lock = threading.Lock()
        self._setup_default_alert_rules()
        logger.info("迁移监控器初始化完成")

    def _setup_default_alert_rules(self) -> None:
        """设置默认告警规则"""
        self._alert_rules = {
            "low_success_rate": AlertRule(
                "低成功率告警",
                condition="success_rate < threshold",
                level=AlertLevel.WARNING,
                threshold=0.95,
                description="迁移成功率低于95%",
            ),
            "high_failure_rate": AlertRule(
                "高失败率告警",
                condition="failed_items / processed_items > threshold",
                level=AlertLevel.ERROR,
                threshold=0.05,
                description="迁移失败率高于5%",
            ),
            "slow_processing": AlertRule(
                "处理速度慢告警",
                condition="processing_rate < threshold",
                level=AlertLevel.WARNING,
                threshold=10.0,
                description="处理速度低于每秒10",
            ),
            "high_memory_usage": AlertRule(
                "高内存使用告警",
                condition="memory_usage_mb > threshold",
                level=AlertLevel.WARNING,
                threshold=1000.0,
                description="内存使用超过1GB",
            ),
            "migration_timeout": AlertRule(
                "迁移超时告警",
                condition="elapsed_time > threshold",
                level=AlertLevel.ERROR,
                threshold=3600.0,
                description="迁移时间超过1小时",
            ),
        }

    def start_monitoring(self, migration_id: str, total_items: int = 0) -> None:
        """开始监控迁移"""
        """
        Args:
            migration_id: 迁移任务ID
            total_items: 总项目数
        """
        with self._lock:
            status = MigrationStatus(
                migration_id=migration_id,
                stage=MigrationStage.PREPARATION,
                status="started",
                start_time=datetime.now(),
            )
            status.metrics.total_items = total_items
            self._migrations[migration_id] = status
        # 启动监控线程
        if self._monitoring_thread is None or not self._monitoring_thread.is_alive():
            self._stop_monitoring.clear()
            self._monitoring_thread = threading.Thread(target=self._monitoring_loop, daemon=True)
            self._monitoring_thread.start()
        logger.info(f"开始监控迁移任务 {migration_id}")

    def update_progress(
        self, migration_id: str, processed_items: int, failed_items: int = 0, **kwargs
    ) -> None:
        """更新迁移进度"""
        """
        Args:
            migration_id: 迁移任务ID
            processed_items: 已处理项目数
            failed_items: 失败项目数
            **kwargs: 其他指标
        """
        with self._lock:
            if migration_id not in self._migrations:
                logger.warning(f"未找到迁移任务 {migration_id}")
                return
            status = self._migrations[migration_id]
            status.metrics.processed_items = processed_items
            status.metrics.failed_items = failed_items
            # 更新其他指标
            for key, value in kwargs.items():
                if hasattr(status.metrics, key):
                    setattr(status.metrics, key, value)
            # 更新计算指标
            if status.start_time:
                status.metrics.elapsed_time = (datetime.now() - status.start_time).total_seconds()
            status.metrics.update_progress()

    def update_stage(
        self, migration_id: str, stage: MigrationStage, status: str = "", **details
    ) -> None:
        """更新迁移阶段"""
        """
        Args:
            migration_id: 迁移任务ID
            stage: 迁移阶段
            status: 状态描述
            **details: 详细信息
        """
        with self._lock:
            if migration_id not in self._migrations:
                logger.warning(f"未找到迁移任务 {migration_id}")
                return
            migration_status = self._migrations[migration_id]
            migration_status.stage = stage
            if status:
                migration_status.status = status
            migration_status.details.update(details)
            # 设置结束时间
            if stage in [MigrationStage.COMPLETED, MigrationStage.FAILED]:
                migration_status.end_time = datetime.now()
        logger.info(f"迁移任务 {migration_id} 进入阶段 {stage.value}")

    def report_error(self, migration_id: str, error_message: str) -> None:
        """报告迁移错误"""
        """
        Args:
            migration_id: 迁移任务ID
            error_message: 错误信息
        """
        with self._lock:
            if migration_id not in self._migrations:
                logger.warning(f"未找到迁移任务 {migration_id}")
                return
            migration_status = self._migrations[migration_id]
            migration_status.error_message = error_message
            migration_status.stage = MigrationStage.FAILED
            migration_status.status = "failed"
            migration_status.end_time = datetime.now()
        logger.error(f"迁移任务 {migration_id} 失败: {error_message}")
        # 触发错误告警
        if self.alert_callback:
            self.alert_callback(
                {
                    "level": "error",
                    "migration_id": migration_id,
                    "message": f"迁移失败: {error_message}",
                    "timestamp": datetime.now().isoformat(),
                }
            )

    def complete_migration(self, migration_id: str) -> None:
        """完成迁移"""
        """
        Args:
            migration_id: 迁移任务ID
        """
        with self._lock:
            if migration_id not in self._migrations:
                logger.warning(f"未找到迁移任务 {migration_id}")
                return
            migration_status = self._migrations[migration_id]
            migration_status.stage = MigrationStage.COMPLETED
            migration_status.status = "completed"
            migration_status.end_time = datetime.now()
        logger.info(f"迁移任务 {migration_id} 完成")

    def get_migration_status(self, migration_id: str) -> MigrationStatus | None:
        """获取迁移状态"""
        """
        Args:
            migration_id: 迁移任务ID
        Returns:
            迁移状态，如果不存在则返回None
        """
        with self._lock:
            return self._migrations.get(migration_id)

    def get_all_migrations(self) -> dict[str, MigrationStatus]:
        """获取所有迁移状态"""
        """
        Returns:
            迁移状态字典
        """
        with self._lock:
            return self._migrations.copy()

    def get_active_migrations(self) -> dict[str, MigrationStatus]:
        """获取活动的迁移任务"""
        """
        Returns:
            活动迁移状态字典
        """
        with self._lock:
            return {
                migration_id: status
                for migration_id, status in self._migrations.items()
                if status.is_active()
            }

    def _monitoring_loop(self) -> None:
        """监控循环"""
        while not self._stop_monitoring.is_set():
            try:
                self._check_alerts()
                time.sleep(10)  # 10秒检查一次
            except Exception as e:
                logger.error(f"监控循环出现异常: {e}")

    def _check_alerts(self) -> None:
        """检查告警条件"""
        with self._lock:
            for migration_id, status in self._migrations.items():
                if not status.is_active():
                    continue
                metrics = status.metrics
                # 检查各个告警规则
                for rule_name, rule in self._alert_rules.items():
                    if not rule.can_trigger():
                        continue
                    should_alert = False
                    if rule_name == "low_success_rate":
                        should_alert = metrics.success_rate < rule.threshold
                    elif rule_name == "high_failure_rate":
                        if metrics.processed_items > 0:
                            failure_rate = metrics.failed_items / metrics.processed_items
                            should_alert = failure_rate > rule.threshold
                    elif rule_name == "slow_processing":
                        should_alert = metrics.processing_rate < rule.threshold
                    elif rule_name == "high_memory_usage":
                        should_alert = metrics.memory_usage_mb > rule.threshold
                    elif rule_name == "migration_timeout":
                        should_alert = metrics.elapsed_time > rule.threshold
                    if should_alert:
                        rule.trigger()
                        self._send_alert(migration_id, rule, metrics)

    def _send_alert(self, migration_id: str, rule: AlertRule, metrics: MigrationMetrics) -> None:
        """发送告警"""
        """
        Args:
            migration_id: 迁移任务ID
            rule: 告警规则
            metrics: 迁移指标
        """
        alert_data = {
            "rule_name": rule.name,
            "level": rule.level.value,
            "migration_id": migration_id,
            "message": rule.description,
            "metrics": metrics.to_dict(),
            "timestamp": datetime.now().isoformat(),
        }
        logger.warning(f"迁移告警 - {rule.name}: {rule.description} (任务: {migration_id})")
        if self.alert_callback:
            try:
                self.alert_callback(alert_data)
            except Exception as e:
                logger.error(f"告警回调执行失败: {e}")

    def add_alert_rule(self, rule: AlertRule) -> None:
        """添加告警规则"""
        """
        Args:
            rule: 告警规则
        """
        self._alert_rules[rule.name] = rule
        logger.info(f"添加告警规则: {rule.name}")

    def remove_alert_rule(self, rule_name: str) -> None:
        """移除告警规则"""
        """
        Args:
            rule_name: 规则名称
        """
        if rule_name in self._alert_rules:
            del self._alert_rules[rule_name]
            logger.info(f"移除告警规则: {rule_name}")

    def stop_monitoring(self) -> None:
        """停止监控"""
        self._stop_monitoring.set()
        if self._monitoring_thread and self._monitoring_thread.is_alive():
            self._monitoring_thread.join()
        logger.info("迁移监控已停止")

    def get_monitoring_summary(self) -> dict[str, Any]:
        """获取监控摘要"""
        """
        Returns:
            监控摘要信息
        """
        with self._lock:
            total_migrations = len(self._migrations)
            active_migrations = len(self.get_active_migrations())
            completed_migrations = sum(
                1
                for status in self._migrations.values()
                if status.stage == MigrationStage.COMPLETED
            )
            failed_migrations = sum(
                1 for status in self._migrations.values() if status.stage == MigrationStage.FAILED
            )
            return {
                "total_migrations": total_migrations,
                "active_migrations": active_migrations,
                "completed_migrations": completed_migrations,
                "failed_migrations": failed_migrations,
                "success_rate": completed_migrations / total_migrations
                if total_migrations > 0
                else 0,
                "active_alert_rules": len([r for r in self._alert_rules.values() if r.enabled]),
                "monitoring_active": not self._stop_monitoring.is_set(),
            }


# ==================== 工厂函数 ====================
def create_migration_monitor(alert_callback: Callable | None = None) -> MigrationMonitor:
    """创建迁移监控器实例"""
    """
    Args:
        alert_callback: 告警回调函数
    Returns:
        MigrationMonitor实例
    """
    return MigrationMonitor(alert_callback)


# ==================== 导出接口 ====================
__all__ = [
    "MigrationMonitor",
    "MigrationStatus",
    "MigrationMetrics",
    "AlertRule",
    "MigrationStage",
    "AlertLevel",
    "create_migration_monitor",
]
