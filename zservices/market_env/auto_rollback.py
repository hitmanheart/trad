#!/usr/bin/env python3
"""
MarketEnvJudge Auto Rollback Mechanism

冻结说明（2026-04-03）：
- 当前定位为历史运维/人工审批保护层，不属于 `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md` 对应的 market/sector facts-only 主线；
- 短期保留仅为安全兜底、审计留痕与既有测试稳定性服务，默认不再继续扩展；
- 若未来重开，必须先在 README / docs / `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md` 明确重新立项。

Based on accuracy monitoring results, automatically trigger model version rollback
to ensure production environment stability.
Core functions:
1. Accuracy threshold monitoring - Real-time monitoring of model accuracy metrics
2. Auto rollback triggering - Automatically trigger rollback when accuracy falls below threshold
3. Version management integration - Integration with model version management system
4. Rollback strategy configuration - Support for multiple rollback strategies and conditions
5. Monitoring alert integration - Integration with existing monitoring system

Design principles:
- Reuse existing RollbackManager infrastructure
- Minimize production environment impact
- Provide complete audit trail
- Support manual intervention and override
"""

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from types import TracebackType
from typing import Any

from zinfra.logging import get_logger
from zinfra.web_performance.contracts.i_performance_monitor import IPerformanceMonitor
from zservices.market_env.accuracy_monitor import MarketEnvAccuracyMonitor
from zservices.market_env.model_management import ModelRegistry
from zservices.market_env.rollback_manager import (
    RollbackConfig,
    RollbackManager,
    RollbackStrategy,
)

logger = get_logger(__name__)
_RECOVERABLE_AUTO_ROLLBACK_READONLY_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
_RECOVERABLE_AUTO_ROLLBACK_CALLBACK_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)


class AutoRollbackTrigger(Enum):
    """Auto rollback trigger conditions"""

    ACCURACY_THRESHOLD = "accuracy_threshold"  # Accuracy threshold
    CONSECUTIVE_FAILURES = "consecutive_failures"  # Consecutive failure count
    ERROR_RATE_SPIKE = "error_rate_spike"  # Error rate spike
    PERFORMANCE_DEGRADATION = "performance_degradation"  # Performance degradation
    MANUAL_TRIGGER = "manual_trigger"  # Manual trigger


class AutoRollbackStatus(Enum):
    """Auto rollback status"""

    MONITORING = "monitoring"  # Monitoring
    TRIGGERED = "triggered"  # Triggered
    ROLLING_BACK = "rolling_back"  # Rolling back
    COMPLETED = "completed"  # Completed
    FAILED = "failed"  # Failed
    DISABLED = "disabled"  # Disabled


@dataclass
class AutoRollbackConfig:
    """Auto rollback configuration"""

    # Trigger conditions
    accuracy_threshold: float = 0.7  # Accuracy threshold
    consecutive_failure_limit: int = 5  # Consecutive failure limit
    error_rate_threshold: float = 0.1  # Error rate threshold
    performance_degradation_threshold: float = 0.2  # Performance degradation threshold

    # Monitoring parameters
    monitoring_interval_seconds: int = 60  # Monitoring interval (seconds)
    evaluation_window_minutes: int = 30  # Evaluation window (minutes)
    min_samples_for_evaluation: int = 10  # Minimum samples for evaluation

    # Rollback strategy
    rollback_strategy: RollbackStrategy = RollbackStrategy.GRACEFUL
    enable_auto_rollback: bool = True
    # Hard constraint (赚钱业务/证据链路): operational actions (switch/restart) must not be
    # "mocked as success". Until rollback execution is wired to real ops, default
    # to manual approval so we only record facts and require a human to act.
    require_manual_approval: bool = True  # Whether manual approval is required
    max_rollback_attempts: int = 3  # Maximum rollback attempts

    # Cooldown period
    rollback_cooldown_minutes: int = 60  # Rollback cooldown (minutes)

    # Notification configuration
    enable_alerts: bool = True
    alert_channels: list[str] = field(default_factory=list)  # Alert channels

    # Safety configuration
    # Dry-run is not considered a successful rollback; keep it off by default to
    # avoid confusing "simulated success" with real operational effects.
    enable_dry_run: bool = False  # Enable dry run
    backup_before_rollback: bool = True  # Backup before rollback
    verify_rollback_success: bool = True  # Verify rollback success


@dataclass
class AutoRollbackEvent:
    """Auto rollback event"""

    event_id: str
    trigger_type: AutoRollbackTrigger
    triggered_at: datetime
    current_version: str
    target_version: str
    trigger_data: dict[str, Any]
    status: AutoRollbackStatus

    # Execution information
    execution_start: datetime | None = None
    execution_end: datetime | None = None
    rollback_result: dict[str, Any] | None = None
    error_message: str | None = None

    # Audit information
    triggered_by: str = "system"  # Triggered by
    approval_status: str | None = None  # Approval status
    approval_by: str | None = None  # Approved by


class MarketEnvAutoRollback:
    """MarketEnvJudge Auto Rollback Manager"""

    def __init__(
        self,
        accuracy_monitor: MarketEnvAccuracyMonitor,
        model_registry: ModelRegistry,
        performance_monitor: IPerformanceMonitor,
        config: AutoRollbackConfig | None = None,
    ) -> None:
        """Initialize auto rollback manager

        Args:
            accuracy_monitor: Accuracy monitor
            model_registry: Model registry
            performance_monitor: Performance monitor
            config: Auto rollback configuration
        """
        self.accuracy_monitor = accuracy_monitor
        self.model_registry = model_registry
        self.performance_monitor = performance_monitor
        self.config = config or AutoRollbackConfig()

        # Initialize rollback manager
        rollback_config = RollbackConfig(
            strategy=self.config.rollback_strategy,
            enable_monitoring=True,
            alert_on_failure=True,
            dry_run_first=self.config.enable_dry_run,
        )
        self.rollback_manager = RollbackManager(".", rollback_config)

        # Status management
        self.status = AutoRollbackStatus.DISABLED
        self.current_event: AutoRollbackEvent | None = None
        self.rollback_history: list[AutoRollbackEvent] = []
        self.last_rollback_time: datetime | None = None

        # Thread management
        self.monitoring_thread: threading.Thread | None = None
        self.executor = ThreadPoolExecutor(max_workers=2)
        self._stop_event = threading.Event()
        self.rollback_lock = threading.Lock()

        # Callback functions
        self.rollback_callbacks: list[Callable[[AutoRollbackEvent], None]] = []

        logger.info("MarketEnvAutoRollback initialization completed")

    def start_monitoring(self) -> None:
        """Start auto rollback monitoring"""
        if not self.config.enable_auto_rollback:
            logger.info("Auto rollback is disabled, skipping monitoring startup")
            return

        if self.status == AutoRollbackStatus.MONITORING:
            logger.warning("Auto rollback monitoring is already running")
            return

        logger.info("Starting auto rollback monitoring...")

        self.status = AutoRollbackStatus.MONITORING
        self._stop_event.clear()

        # Start monitoring thread
        self.monitoring_thread = threading.Thread(
            target=self._monitoring_loop, name="MarketEnvAutoRollback-Monitor", daemon=True
        )
        self.monitoring_thread.start()

        logger.info("Auto rollback monitoring enabled")

    def stop_monitoring(self) -> None:
        """Stop auto rollback monitoring"""
        logger.info("Stopping auto rollback monitoring...")

        self._stop_event.set()
        self.status = AutoRollbackStatus.DISABLED

        if self.monitoring_thread and self.monitoring_thread.is_alive():
            self.monitoring_thread.join(timeout=10)

        logger.info("Auto rollback monitoring stopped")

    def trigger_manual_rollback(
        self, target_version: str, reason: str, triggered_by: str = "manual"
    ) -> str:
        """Manual trigger rollback

        Args:
            target_version: Target version
            reason: Rollback reason
            triggered_by: Trigger
        Returns:
            Event ID
        """
        logger.info("Manual trigger rollback to version %s", target_version)

        current_version = self.model_registry.get_current_version("MarketEnvJudge")
        if not current_version:
            raise ValueError("Unable to get current model version")

        # Create rollback event
        event = AutoRollbackEvent(
            event_id=self._generate_event_id(),
            trigger_type=AutoRollbackTrigger.MANUAL_TRIGGER,
            triggered_at=datetime.now(),
            current_version=current_version.version_id,
            target_version=target_version,
            trigger_data={"reason": reason},
            status=AutoRollbackStatus.TRIGGERED,
            triggered_by=triggered_by,
        )

        # Execute rollback
        self._execute_rollback(event)

        return event.event_id

    def add_rollback_callback(self, callback: Callable[[AutoRollbackEvent], None]) -> None:
        """Add rollback callback

        Args:
            callback: Callback function, receive AutoRollbackEvent parameter
        """
        self.rollback_callbacks.append(callback)

    def get_rollback_status(self) -> dict[str, Any]:
        """Get rollback status

        Returns:
            Rollback status information
        """
        return {
            "status": self.status.value,
            "config": {
                "enable_auto_rollback": self.config.enable_auto_rollback,
                "accuracy_threshold": self.config.accuracy_threshold,
                "monitoring_interval": self.config.monitoring_interval_seconds,
                "rollback_strategy": self.config.rollback_strategy.value,
            },
            "current_event": {
                "event_id": self.current_event.event_id,
                "status": self.current_event.status.value,
                "trigger_type": self.current_event.trigger_type.value,
                "triggered_at": self.current_event.triggered_at.isoformat(),
            }
            if self.current_event
            else None,
            "last_rollback_time": (
                self.last_rollback_time.isoformat() if self.last_rollback_time else None
            ),
            "rollback_history_count": len(self.rollback_history),
        }

    def get_rollback_history(self, limit: int = 10) -> list[dict[str, Any]]:
        """Get rollback history

        Args:
            limit: Return records limit

        Returns:
            Rollback history records
        """
        history = sorted(self.rollback_history, key=lambda x: x.triggered_at, reverse=True)

        return [
            {
                "event_id": event.event_id,
                "trigger_type": event.trigger_type.value,
                "triggered_at": event.triggered_at.isoformat(),
                "current_version": event.current_version,
                "target_version": event.target_version,
                "status": event.status.value,
                "triggered_by": event.triggered_by,
                "execution_duration": (
                    (event.execution_end - event.execution_start).total_seconds()
                    if event.execution_start and event.execution_end
                    else None
                ),
                "success": event.status == AutoRollbackStatus.COMPLETED,
                "error_message": event.error_message,
            }
            for event in history[:limit]
        ]

    def _monitoring_loop(self) -> None:
        """Monitor loop"""
        logger.info("Auto rollback monitoring loop started")

        while not self._stop_event.is_set():
            try:
                # Check if in cooldown
                if self._is_in_cooldown():
                    time.sleep(self.config.monitoring_interval_seconds)
                    continue

                # Check trigger conditions
                trigger_result = self._check_trigger_conditions()

                if trigger_result:
                    trigger_type, trigger_data = trigger_result
                    logger.warning("Detected rollback trigger condition: %s", trigger_type.value)

                    # Create rollback event
                    event = self._create_rollback_event(trigger_type, trigger_data)

                    # Execute rollback
                    if self.config.require_manual_approval:
                        self._request_manual_approval(event)
                    else:
                        self._execute_rollback(event)

                # Wait for next check
                time.sleep(self.config.monitoring_interval_seconds)

            except _RECOVERABLE_AUTO_ROLLBACK_READONLY_EXCEPTIONS as e:
                logger.error("Monitor loop exception: %s", e)
                time.sleep(self.config.monitoring_interval_seconds)

        logger.info("Auto rollback monitoring loop ended")

    def _check_trigger_conditions(self) -> tuple[AutoRollbackTrigger, dict[str, Any]] | None:
        """Check trigger conditions"""
        # Get latest accuracy report
        report = self.accuracy_monitor.generate_accuracy_report()

        if report is None:
            return None

        # Check accuracy threshold
        overall_accuracy = float(getattr(report, "overall_accuracy", 1.0))
        if overall_accuracy < self.config.accuracy_threshold:
            return (
                AutoRollbackTrigger.ACCURACY_THRESHOLD,
                {
                    "current_accuracy": overall_accuracy,
                    "threshold": self.config.accuracy_threshold,
                    "sample_count": report.total_predictions,
                },
            )

        # Check consecutive failures
        consecutive_failures = self._count_consecutive_failures()
        if consecutive_failures >= self.config.consecutive_failure_limit:
            return (
                AutoRollbackTrigger.CONSECUTIVE_FAILURES,
                {
                    "consecutive_failures": consecutive_failures,
                    "limit": self.config.consecutive_failure_limit,
                },
            )

        # Check error rate spike
        error_rate = self._calculate_error_rate()
        if error_rate > self.config.error_rate_threshold:
            return (
                AutoRollbackTrigger.ERROR_RATE_SPIKE,
                {"current_error_rate": error_rate, "threshold": self.config.error_rate_threshold},
            )

        return None

    def _create_rollback_event(
        self, trigger_type: AutoRollbackTrigger, trigger_data: dict[str, Any]
    ) -> AutoRollbackEvent:
        """Create rollback event"""
        current_version = self.model_registry.get_current_version("MarketEnvJudge")
        if not current_version:
            raise ValueError("Unable to get current model version")

        # Find best history version
        best_version = self.model_registry.get_best_version(
            model_type="MarketEnvJudge", metric="accuracy", evaluation_type="production"
        )

        if not best_version or best_version.version_id == current_version.version_id:
            raise ValueError("No better version to rollback")

        event = AutoRollbackEvent(
            event_id=self._generate_event_id(),
            trigger_type=trigger_type,
            triggered_at=datetime.now(),
            current_version=current_version.version_id,
            target_version=best_version.version_id,
            trigger_data=trigger_data,
            status=AutoRollbackStatus.TRIGGERED,
        )

        return event

    def _execute_rollback(self, event: AutoRollbackEvent) -> None:
        """Execute rollback"""
        with self.rollback_lock:
            if self.current_event and self.current_event.status == AutoRollbackStatus.ROLLING_BACK:
                logger.warning("Already rolling back, skipping new rollback request")
                return

            self.current_event = event

        logger.info("Starting rollback %s", event.event_id)

        try:
            event.status = AutoRollbackStatus.ROLLING_BACK
            event.execution_start = datetime.now()

            # Record rollback start event
            self.performance_monitor.increment_counter(
                name="market_env_judge_auto_rollback_started",
                tags={
                    "trigger_type": event.trigger_type.value,
                    "from_version": event.current_version,
                    "to_version": event.target_version,
                },
            )

            # Create rollback point (if needed)
            if self.config.backup_before_rollback:
                rollback_point_id = self.rollback_manager.create_rollback_point(
                    description=f"Auto rollback backup before {event.event_id}",
                    migration_state={
                        "event_id": event.event_id,
                        "trigger_type": event.trigger_type.value,
                        "current_version": event.current_version,
                    },
                )
                logger.info("Created rollback point %s", rollback_point_id)

            # Execute model version switch
            success = self.switch_model_version(event.current_version, event.target_version)

            if success:
                event.status = AutoRollbackStatus.COMPLETED
                event.rollback_result = {"success": True}
                self.last_rollback_time = datetime.now()

                # Verify rollback success
                if self.config.verify_rollback_success:
                    verification_result = self.verify_rollback_success(event.target_version)
                    event.rollback_result["verification"] = verification_result

                logger.info("Rollback success: %s", event.event_id)

                # Record success event
                self.performance_monitor.increment_counter(
                    name="market_env_judge_auto_rollback_success",
                    tags={
                        "trigger_type": event.trigger_type.value,
                        "to_version": event.target_version,
                    },
                )
            else:
                event.status = AutoRollbackStatus.FAILED
                event.error_message = "Model version switch failed"

                logger.error("Rollback failed: %s", event.event_id)

                # Record failure event
                self.performance_monitor.increment_counter(
                    name="market_env_judge_auto_rollback_failed",
                    tags={
                        "trigger_type": event.trigger_type.value,
                        "error": "version_switch_failed",
                    },
                )

        except _RECOVERABLE_AUTO_ROLLBACK_READONLY_EXCEPTIONS as e:
            event.status = AutoRollbackStatus.FAILED
            event.error_message = str(e)

            logger.error("Rollback execution exception: %s, %s", event.event_id, e)

            # Record exception event
            self.performance_monitor.increment_counter(
                name="market_env_judge_auto_rollback_error",
                tags={"trigger_type": event.trigger_type.value, "error": "execution_exception"},
            )

        finally:
            event.execution_end = datetime.now()

            # Add to history
            self.rollback_history.append(event)

            # Execute callback
            for callback in self.rollback_callbacks:
                try:
                    callback(event)
                except _RECOVERABLE_AUTO_ROLLBACK_CALLBACK_EXCEPTIONS as e:
                    logger.error("Rollback callback execution failed: %s", e)

            # Clean current event
            with self.rollback_lock:
                if self.current_event and self.current_event.event_id == event.event_id:
                    self.current_event = None

    def switch_model_version(self, from_version: str, to_version: str) -> bool:
        """Switch model version"""
        # Hard constraint: do NOT claim a version switch succeeded unless we actually
        # updated the runtime service and the registry "current version" mark.
        # Until the operational hooks are implemented, fail-fast.
        _ = from_version
        _ = to_version
        logger.error(
            "AutoRollback version switch is not implemented (refusing to mock success). "
            "Keep require_manual_approval=true (default) and perform ops manually."
        )
        return False

    def verify_rollback_success(self, target_version: str) -> dict[str, Any]:
        """Verify rollback success"""
        try:
            # Verify current version
            current_version = self.model_registry.get_current_version("MarketEnvJudge")
            version_match = current_version and current_version.version_id == target_version

            # Verify model availability
            # model_available = self._test_model_availability()
            # Hard constraint: do not claim "model_available=True" without a real load/probe.
            # Keep conservative until a real health-check exists.
            model_available = False
            return {
                "version_match": version_match,
                "model_available": model_available,
                "verification_time": datetime.now().isoformat(),
                "success": version_match and model_available,
            }

        except _RECOVERABLE_AUTO_ROLLBACK_READONLY_EXCEPTIONS as e:
            logger.error("Rollback verification failed: %s", e)
            return {
                "success": False,
                "error": str(e),
                "verification_time": datetime.now().isoformat(),
            }

    def _is_in_cooldown(self) -> bool:
        """Check if in cooldown"""
        if not self.last_rollback_time:
            return False

        cooldown_end = self.last_rollback_time + timedelta(
            minutes=self.config.rollback_cooldown_minutes
        )

        return datetime.now() < cooldown_end

    def _count_consecutive_failures(self) -> int:
        """Count consecutive failures"""
        # Here should be based on actual monitoring data uniform
        # Simplified implementation, return 0
        return 0

    def _calculate_error_rate(self) -> float:
        """Calculate error rate"""
        # Here should be based on actual monitoring data count
        # Simplified implementation, return 0
        return 0.0

    def _request_manual_approval(self, event: AutoRollbackEvent) -> None:
        """Request manual approval"""
        logger.info("Request manual approval rollback: %s", event.event_id)

        # Here should implement actual approval flow
        # For example sending notification, creating approval tasks etc.

        # Record pending status
        event.approval_status = "pending"

        # 落盘 SSOT: 让 Web UI / 运维可以看到"待人工审批"的真实事实（避免只在日志里）
        try:
            import json
            import os

            runtime_dir = os.path.join("runtime_data")
            os.makedirs(runtime_dir, exist_ok=True)
            last_path = os.path.join(runtime_dir, "market_env_auto_rollback_last.json")

            hist_dir = os.path.join(runtime_dir, "market_env_auto_rollback_history")
            os.makedirs(hist_dir, exist_ok=True)
            triggered_date = event.triggered_at.date().isoformat()
            hist_path = os.path.join(
                hist_dir,
                f"{triggered_date}_{event.event_id}_market_env_auto_rollback.json",
            )

            payload = {
                "event_id": event.event_id,
                "approval_status": event.approval_status,
                "requested_at": datetime.now().replace(microsecond=0).isoformat(),
                "trigger_type": event.trigger_type.value,
                "status": event.status.value,
                "current_version": event.current_version,
                "target_version": event.target_version,
                "trigger_data": dict(event.trigger_data or {}),
                "triggered_by": event.triggered_by,
            }
            with open(last_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.write("\n")
            with open(hist_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.write("\n")
        except (OSError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
            logger.warning(
                "Persisting market_env manual approval snapshot failed: %s",
                exc,
                exc_info=True,
            )

        # Send alert
        if self.config.enable_alerts:
            self._send_rollback_alert(event, "approval_required")

    def _send_rollback_alert(self, event: AutoRollbackEvent, alert_type: str) -> None:
        """Send rollback alert"""
        # Record alert metrics
        self.performance_monitor.increment_counter(
            name="market_env_judge_rollback_alert",
            tags={"alert_type": alert_type, "trigger_type": event.trigger_type.value},
        )

        logger.info("Send rollback alert %s, event: %s", alert_type, event.event_id)

    def _generate_event_id(self) -> str:
        """Generate event ID"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"rollback_{timestamp}"

    def __enter__(self) -> "MarketEnvAutoRollback":
        """Context manager entry"""
        self.start_monitoring()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Context manager exit"""
        self.stop_monitoring()
