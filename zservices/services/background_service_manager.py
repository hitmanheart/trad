#!/usr/bin/env python3
"""
Background Service Manager Module

Provides centralized management for background services including:
- Service registration and lifecycle management
- Health monitoring and automatic restart
- Thread-safe singleton pattern implementation
- Service dependency management
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum

from share.types import ServiceLifecycleState
from share.types.config_types import RestartPolicy
from zinfra.logging import get_logger

# 配置读取口径（Phase 2 收口）：
# - 正式优先：config.unified_config_v2.get_config_value("background_services", {})
# - 兼容兜底：保留 legacy `services` / `default_services` 结构，避免旧测试/旧调用方立刻失效
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_value(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _int_value(value: object, default: int) -> int:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_value(value: object, default: float) -> float:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_config() -> JsonDict:
    try:
        from config.unified_config_v2 import get_config_value

        canonical = get_config_value("background_services", {})
        if isinstance(canonical, dict):
            return _dict_value(canonical)

        legacy = get_config_value("services", {})
        if isinstance(legacy, dict):
            return _dict_value(legacy)
    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        pass
    return {}


logger = get_logger(__name__)
_BACKGROUND_SERVICE_MANAGER_KEY = "zservices.services.background_service_manager.BackgroundServiceManager"
_BACKGROUND_SERVICE_MANAGER_LOCK = threading.RLock()
_background_service_manager_provider: Callable[[], BackgroundServiceManager] | None = None

BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class ServiceType(Enum):
    """Service type enumeration"""

    DATA_UPDATE_SCHEDULER = "data_update_scheduler"
    TRAINING_SCHEDULER = "training_scheduler"
    MONITORING_SERVICE = "monitoring_service"
    NOTIFICATION_SERVICE = "notification_service"
    CLEANUP_SERVICE = "cleanup_service"
    SYSTEM_MONITOR = "system_monitor"


# 向后兼容导入


@dataclass
class ServiceConfig:
    """Service configuration class"""

    service_id: str
    service_type: ServiceType
    display_name: str
    description: str = ""
    auto_start: bool = False
    restart_policy: RestartPolicy = RestartPolicy.ON_FAILURE
    max_restart_attempts: int = 3
    restart_delay: float = 5.0
    health_check_interval: float = 30.0
    timeout: float = 60.0
    dependencies: list[str] = field(default_factory=list)
    config: JsonDict = field(default_factory=dict)


@dataclass
class ServiceInfo:
    """Service information class"""

    config: ServiceConfig
    status: ServiceLifecycleState = ServiceLifecycleState.STOPPED
    last_start_time: float | None = None
    last_stop_time: float | None = None
    restart_count: int = 0
    error_message: str = ""
    pid: int | None = None
    _service_instance: object | None = None
    _thread: threading.Thread | None = None
    _stop_event: threading.Event | None = None

    def __init__(self, config: ServiceConfig) -> None:
        """Initialize ServiceInfo with config"""
        self.config = config
        self.status = ServiceLifecycleState.STOPPED
        self.last_start_time = None
        self.last_stop_time = None
        self.restart_count = 0
        self.error_message = ""
        self.pid = None
        self._service_instance = None
        self._thread = None
        self._stop_event = None

    def is_thread_alive(self) -> bool:
        """Return whether the managed service thread is alive."""
        return self._thread is not None and self._thread.is_alive()

    def set_service_instance(self, instance: object | None) -> None:
        """Store the concrete service instance associated with this service."""
        self._service_instance = instance

    def create_stop_event(self) -> threading.Event:
        """Create and store a stop event for the service thread."""
        self._stop_event = threading.Event()
        return self._stop_event

    def get_stop_event(self) -> threading.Event | None:
        """Return the current stop event."""
        return self._stop_event

    def start_thread(self, *, service_id: str, target: Callable[[str, ServiceInfo], object]) -> None:
        """Create and start the managed service thread."""
        self._thread = threading.Thread(
            target=target,
            args=(service_id, self),
            name=f"service-{service_id}",
            daemon=True,
        )
        self._thread.start()

    def signal_stop(self) -> None:
        """Signal the service thread to stop if a stop event exists."""
        if self._stop_event:
            self._stop_event.set()

    def join_thread(self, *, timeout: float) -> bool:
        """Wait for the service thread to finish and return whether it stopped."""
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        return not self.is_thread_alive()

    def clear_runtime_handles(self) -> None:
        """Clear thread and stop-event handles after service shutdown."""
        self._thread = None
        self._stop_event = None


class BackgroundServiceManager:
    """Background service manager."""

    def __init__(self) -> None:
        """Initialize background service manager"""
        self._initialized = True
        self._services: dict[str, ServiceInfo] = {}
        self._executor = ThreadPoolExecutor(max_workers=10, thread_name_prefix="service-")
        self._monitor_thread: threading.Thread | None = None
        self._monitor_stop_event = threading.Event()
        self._config = get_config()

        # Register default services (compat surface for tests/legacy callers)
        self._register_default_services()

        # Start monitoring thread
        self._start_monitor()

        logger.info("Background service manager initialized")

    def _register_default_services(self) -> None:
        """Register built-in services from config (no-op if none)."""
        for item in self._iter_service_config_items():
            if not isinstance(item, dict):
                continue
            try:
                service_id = item.get("service_id")
                service_type = item.get("service_type")
                display_name = item.get("display_name") or service_id or "service"
                if not service_id or not service_type:
                    continue

                config = ServiceConfig(
                    service_id=str(service_id),
                    service_type=self._coerce_service_type(service_id, service_type),
                    display_name=str(display_name),
                    description=str(item.get("description") or ""),
                    auto_start=bool(item.get("auto_start", False)),
                    restart_policy=self._coerce_restart_policy(
                        item.get("restart_policy", RestartPolicy.ON_FAILURE.value)
                    ),
                    max_restart_attempts=_int_value(item.get("max_restart_attempts"), 3),
                    restart_delay=_float_value(item.get("restart_delay"), 5.0),
                    health_check_interval=_float_value(item.get("health_check_interval"), 30.0),
                    timeout=_float_value(item.get("timeout"), 60.0),
                    dependencies=[
                        str(x)
                        for x in _list_value(item.get("dependencies"))
                        if x is not None
                    ],
                    config=_dict_value(item.get("config")),
                )
                self.register_service(config)
            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                logger.exception("Failed to register default service: %s", item)

    def _iter_service_config_items(self) -> JsonRows:
        """Yield normalized service config items from canonical or legacy config."""
        if not isinstance(self._config, dict):
            return []

        legacy_items = self._config.get("default_services")
        if isinstance(legacy_items, list):
            return [_dict_value(item) for item in legacy_items if isinstance(item, dict)]

        services_cfg = self._config.get("services")
        if not isinstance(services_cfg, dict):
            return []

        auto_start_set = {
            str(item) for item in _list_value(self._config.get("auto_start")) if isinstance(item, (str, int, float))
        }
        default_restart_policy = self._config.get("restart_policy", RestartPolicy.ON_FAILURE.value)
        default_health_check_interval = self._config.get("health_check_interval", 30.0)

        normalized: JsonRows = []
        for service_id, raw in services_cfg.items():
            if not isinstance(raw, dict):
                continue

            item = _dict_value(raw)
            item.setdefault("service_id", str(service_id))
            item.setdefault("service_type", raw.get("type") or str(service_id))
            item.setdefault("display_name", raw.get("display_name") or raw.get("name") or str(service_id))
            item.setdefault("description", raw.get("description") or "")
            item.setdefault("auto_start", str(service_id) in auto_start_set or bool(raw.get("auto_start", False)))
            item.setdefault("restart_policy", raw.get("restart_policy") or default_restart_policy)
            item.setdefault("max_restart_attempts", raw.get("max_restart_attempts", 3))
            item.setdefault("restart_delay", raw.get("restart_delay", 5.0))
            item.setdefault(
                "health_check_interval",
                raw.get("health_check_interval", default_health_check_interval),
            )
            item.setdefault("timeout", raw.get("timeout", raw.get("health_check_timeout", 60.0)))
            item.setdefault("dependencies", raw.get("dependencies") or [])
            item.setdefault("config", dict(raw))
            normalized.append(item)

        return normalized

    @staticmethod
    def _coerce_restart_policy(raw_value: object) -> RestartPolicy:
        value = str(raw_value or "").strip().lower()
        mapping = {
            "never": RestartPolicy.NEVER,
            "on_failure": RestartPolicy.ON_FAILURE,
            "unless_stopped": RestartPolicy.UNLESS_STOPPED,
            "always": RestartPolicy.ALWAYS,
            "exponential_backoff": RestartPolicy.ON_FAILURE,
        }
        return mapping.get(value, RestartPolicy.ON_FAILURE)

    @staticmethod
    def _coerce_service_type(service_id: object, raw_value: object) -> ServiceType:
        service_id_text = str(service_id or "").strip().lower()
        value = str(raw_value or "").strip().lower()

        direct_map = {member.value: member for member in ServiceType}
        if value in direct_map:
            return direct_map[value]

        if service_id_text == "training_scheduler" or value in {"training", "trainer"}:
            return ServiceType.TRAINING_SCHEDULER
        if service_id_text == "data_scheduler" or value in {"scheduler", "data_scheduler"}:
            return ServiceType.DATA_UPDATE_SCHEDULER
        if value in {"catalog_refresh", "catalog_refresh_service", "monitor", "monitoring"}:
            return ServiceType.MONITORING_SERVICE
        if value in {"notification", "notifier"}:
            return ServiceType.NOTIFICATION_SERVICE
        if value in {"cleanup", "cleanup_service"}:
            return ServiceType.CLEANUP_SERVICE
        if value in {"system_monitor", "system"}:
            return ServiceType.SYSTEM_MONITOR
        if "training" in service_id_text:
            return ServiceType.TRAINING_SCHEDULER
        if "catalog" in service_id_text or "monitor" in service_id_text:
            return ServiceType.MONITORING_SERVICE
        if "cleanup" in service_id_text:
            return ServiceType.CLEANUP_SERVICE
        if "notify" in service_id_text:
            return ServiceType.NOTIFICATION_SERVICE
        if "system" in service_id_text:
            return ServiceType.SYSTEM_MONITOR
        return ServiceType.DATA_UPDATE_SCHEDULER

    def _start_monitor(self) -> None:
        """Start service monitoring thread"""
        if self._monitor_thread is None or not self._monitor_thread.is_alive():
            self._monitor_thread = threading.Thread(
                target=self._monitor_services, name="service-monitor", daemon=True
            )
            self._monitor_thread.start()
            logger.info("Service monitor thread started")

    def _monitor_services(self) -> None:
        """Monitor services health and handle restarts"""
        while not self._monitor_stop_event.wait(10.0):  # Check every 10 seconds
            try:
                for service_id, service_info in list(self._services.items()):
                    self._check_service_health(service_id, service_info)
            except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
                logger.error("Error in service monitor: %s", e)

    def _check_service_health(self, service_id: str, service_info: ServiceInfo) -> None:
        """Check individual service health"""
        try:
            if service_info.status == ServiceLifecycleState.RUNNING:
                # Check if thread is still alive
                if not service_info.is_thread_alive():
                    logger.warning("Service %s thread died unexpectedly", service_id)
                    service_info.status = ServiceLifecycleState.ERROR
                    service_info.error_message = "Service thread died unexpectedly"

                    # Handle restart based on policy
                    if service_info.config.restart_policy != RestartPolicy.NEVER:
                        if service_info.restart_count < service_info.config.max_restart_attempts:
                            logger.info("Attempting to restart service %s", service_id)
                            self._restart_service(service_id, service_info)
                        else:
                            logger.error("Service %s exceeded max restart attempts", service_id)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error checking health for service %s: %s", service_id, e)

    def _restart_service(self, service_id: str, service_info: ServiceInfo) -> None:
        """Restart a failed service"""
        try:
            service_info.status = ServiceLifecycleState.RESTARTING
            service_info.restart_count += 1

            # Wait for restart delay
            time.sleep(service_info.config.restart_delay)

            # Attempt restart
            if self.start_service(service_id):
                logger.info("Service %s restarted successfully", service_id)
            else:
                logger.error("Failed to restart service %s", service_id)
                service_info.status = ServiceLifecycleState.ERROR

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error restarting service %s: %s", service_id, e)
            service_info.status = ServiceLifecycleState.ERROR
            service_info.error_message = str(e)

    def register_service(self, config: ServiceConfig) -> bool:
        """Register a new service"""
        try:
            if config.service_id in self._services:
                logger.warning("Service %s already registered", config.service_id)
                return False

            service_info = ServiceInfo(config)
            self._services[config.service_id] = service_info

            logger.info("Service %s registered successfully", config.service_id)
            return True

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error registering service %s: %s", config.service_id, e)
            return False

    def start_service(self, service_id: str) -> bool:
        """Start a service"""
        try:
            if service_id not in self._services:
                logger.error("Service %s not found", service_id)
                return False

            service_info = self._services[service_id]

            if service_info.status == ServiceLifecycleState.RUNNING:
                logger.info("Service %s is already running", service_id)
                return True

            # Check dependencies
            for dep_id in service_info.config.dependencies:
                if dep_id not in self._services:
                    logger.error("Dependency %s not found for service %s", dep_id, service_id)
                    return False

                dep_service = self._services[dep_id]
                if dep_service.status != ServiceLifecycleState.RUNNING:
                    logger.error("Dependency %s is not running for service %s", dep_id, service_id)
                    return False

            # Start service
            service_info.status = ServiceLifecycleState.STARTING
            service_info.last_start_time = time.time()
            service_info.error_message = ""

            # 创建/缓存具体服务实例（可在子类/扩展中覆盖）
            try:
                service_info.set_service_instance(self._create_service_instance(service_info))
            except AttributeError:
                # 默认情况下可能未实现，保持 None
                service_info.set_service_instance(None)

            # Create stop event
            service_info.create_stop_event()

            # Start service thread
            service_info.start_thread(service_id=service_id, target=self._run_service)

            # Wait a moment to check if service started successfully
            time.sleep(0.1)

            if service_info.status == ServiceLifecycleState.STARTING:
                service_info.status = ServiceLifecycleState.RUNNING

            logger.info("Service %s started successfully", service_id)
            return True

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error starting service %s: %s", service_id, e)
            if service_id in self._services:
                self._services[service_id].status = ServiceLifecycleState.ERROR
                self._services[service_id].error_message = str(e)
            return False

    def _run_service(self, service_id: str, service_info: ServiceInfo) -> None:
        """Run service in dedicated thread"""
        try:
            logger.info("Service %s thread started", service_id)

            # Simulate service work - in real implementation, this would
            # call the actual service logic
            stop_event = service_info.get_stop_event()
            if stop_event is None:
                logger.warning("Service %s has no stop event; exiting thread", service_id)
                return

            while not stop_event.wait(1.0):
                # Service main loop
                pass

            logger.info("Service %s thread stopped", service_id)

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error in service %s thread: %s", service_id, e)
            service_info.status = ServiceLifecycleState.ERROR
            service_info.error_message = str(e)

    def _create_service_instance(self, service_info: ServiceInfo) -> object | None:
        """Create underlying service instance（可被 patch/覆盖，默认占位返回 None）"""
        return None

    def stop_service(self, service_id: str) -> bool:
        """Stop a service"""
        try:
            if service_id not in self._services:
                logger.error("Service %s not found", service_id)
                return False

            service_info = self._services[service_id]

            if service_info.status != ServiceLifecycleState.RUNNING:
                logger.info("Service %s is not running", service_id)
                return True

            service_info.status = ServiceLifecycleState.STOPPING

            # Signal stop
            service_info.signal_stop()

            # Wait for thread to finish
            if not service_info.join_thread(timeout=service_info.config.timeout):
                logger.warning("Service %s thread did not stop gracefully", service_id)

            service_info.status = ServiceLifecycleState.STOPPED
            service_info.last_stop_time = time.time()
            service_info.clear_runtime_handles()

            logger.info("Service %s stopped successfully", service_id)
            return True

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error stopping service %s: %s", service_id, e)
            return False

    def restart_service(self, service_id: str) -> bool:
        """Restart a service"""
        try:
            if self.stop_service(service_id):
                time.sleep(1.0)  # Brief pause between stop and start
                return self.start_service(service_id)
            return False

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error restarting service %s: %s", service_id, e)
            return False

    def get_service_status(self, service_id: str) -> JsonDict | None:
        """Get service status information"""
        try:
            if service_id not in self._services:
                return None

            service_info = self._services[service_id]

            return {
                "service_id": service_id,
                "status": service_info.status.value,
                "display_name": service_info.config.display_name,
                "service_type": service_info.config.service_type.value,
                "last_start_time": service_info.last_start_time,
                "last_stop_time": service_info.last_stop_time,
                "restart_count": service_info.restart_count,
                "error_message": service_info.error_message,
                "auto_start": service_info.config.auto_start,
                "restart_policy": service_info.config.restart_policy.value,
            }

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error getting status for service %s: %s", service_id, e)
            return None

    def get_all_services_status(self) -> dict[str, JsonDict]:
        """Get status of all services"""
        try:
            result: dict[str, JsonDict] = {}
            for service_id in self._services:
                status = self.get_service_status(service_id)
                if status:
                    result[service_id] = status
            return result

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error getting all services status: %s", e)
            return {}

    def start_all_auto_services(self) -> dict[str, bool]:
        """Start all services with auto_start=True"""
        try:
            results = {}
            for service_id, service_info in self._services.items():
                if service_info.config.auto_start:
                    results[service_id] = self.start_service(service_id)
            return results

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error starting auto services: %s", e)
            return {}

    def stop_all_services(self) -> dict[str, bool]:
        """Stop all running services"""
        try:
            results = {}
            for service_id in self._services:
                # stop_service 本身对非运行状态返回 True，保证返回结构包含所有已注册服务
                results[service_id] = self.stop_service(service_id)
            return results

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error stopping all services: %s", e)
            return {}

    def shutdown(self) -> None:
        """Shutdown service manager"""
        try:
            logger.info("Shutting down background service manager")

            # Stop all services
            self.stop_all_services()

            # Stop monitor
            self._monitor_stop_event.set()
            if self._monitor_thread and self._monitor_thread.is_alive():
                self._monitor_thread.join(timeout=5.0)

            # Shutdown executor
            self._executor.shutdown(wait=True)

            logger.info("Background service manager shutdown complete")

        except BACKGROUND_SERVICE_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error during shutdown: %s", e)


def resolve_background_service_manager(
    manager: BackgroundServiceManager | None = None,
    *,
    owner: object | None = None,
) -> BackgroundServiceManager:
    """Return an explicitly supplied or composition-root configured manager."""
    if manager is not None:
        return manager

    if owner is not None:
        for attr_name in ("background_service_manager", "service_manager", "_background_service_manager"):
            candidate = getattr(owner, attr_name, None)
            if isinstance(candidate, BackgroundServiceManager):
                return candidate

    with _BACKGROUND_SERVICE_MANAGER_LOCK:
        provider = _background_service_manager_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "BackgroundServiceManager 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )


def configure_background_service_manager(
    provider: Callable[[], BackgroundServiceManager],
) -> None:
    """Configure the compatibility facade from the sole composition root."""
    global _background_service_manager_provider
    with _BACKGROUND_SERVICE_MANAGER_LOCK:
        _background_service_manager_provider = provider


def clear_configured_background_service_manager_for_tests() -> None:
    """Clear the configured provider for isolation tests only."""
    global _background_service_manager_provider
    with _BACKGROUND_SERVICE_MANAGER_LOCK:
        _background_service_manager_provider = None


def get_service_manager() -> BackgroundServiceManager:
    """Backward-compatible service manager getter.

    Returns:
        BackgroundServiceManager: Process singleton resolved by the main DI container
    """
    return resolve_background_service_manager()


# Export public interface
__all__ = [
    "BackgroundServiceManager",
    "ServiceConfig",
    "ServiceInfo",
    "ServiceLifecycleState",
    "ServiceType",
    "RestartPolicy",
    "get_service_manager",
    "resolve_background_service_manager",
    "configure_background_service_manager",
    "clear_configured_background_service_manager_for_tests",
]
