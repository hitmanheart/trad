#!/usr/bin/env python3
"""
Background Service Manager Module

Provides centralized management for background services including:
- Service registration and lifecycle management
- Health monitoring and automatic restart
- Thread-safe singleton pattern implementation
- Service dependency management
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

# 向后兼容导入
from share.types import ServiceLifecycleState
from share.types.config_types import RestartPolicy

# Use lightweight config approach to avoid heavy dependencies
try:
    # 延迟导入，避免启动时加载
    _config_cache = None

    def get_config():
        global _config_cache
        if _config_cache is None:
            from zinfra.config import get_config as _get_config

            # 获取服务相关配置，如果没有则返回空字典
            _config_cache = {}
            try:
                # 尝试获取服务配置
                services_config = _get_config("services", {})
                _config_cache.update(services_config)
            except Exception:
                pass
        return _config_cache
except ImportError:
    # Fallback to simple config if zinfra.config is not available
    def get_config():
        return {}


logger = logging.getLogger(__name__)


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
    config: dict[str, Any] = field(default_factory=dict)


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
    _service_instance: Any | None = None
    _thread: threading.Thread | None = None
    _stop_event: threading.Event | None = None

    def __init__(self, config: ServiceConfig):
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


class BackgroundServiceManager:
    """Background service manager with singleton pattern"""

    _instance: Optional["BackgroundServiceManager"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "BackgroundServiceManager":
        """Thread-safe singleton implementation"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """Initialize background service manager"""
        if hasattr(self, "_initialized"):
            return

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
        services_cfg = (
            self._config.get("default_services") if isinstance(self._config, dict) else None
        )
        if not isinstance(services_cfg, list):
            return

        for item in services_cfg:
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
                    service_type=ServiceType(str(service_type)),
                    display_name=str(display_name),
                    description=str(item.get("description") or ""),
                    auto_start=bool(item.get("auto_start", False)),
                    restart_policy=RestartPolicy(
                        str(item.get("restart_policy", RestartPolicy.ON_FAILURE.value))
                    ),
                    max_restart_attempts=int(item.get("max_restart_attempts", 3)),
                    restart_delay=float(item.get("restart_delay", 5.0)),
                    health_check_interval=float(item.get("health_check_interval", 30.0)),
                    timeout=float(item.get("timeout", 60.0)),
                    dependencies=[
                        str(x) for x in (item.get("dependencies") or []) if x is not None
                    ],
                    config=dict(item.get("config") or {}),
                )
                self.register_service(config)
            except Exception:
                logger.exception("Failed to register default service: %s", item)

    def _start_monitor(self):
        """Start service monitoring thread"""
        if self._monitor_thread is None or not self._monitor_thread.is_alive():
            self._monitor_thread = threading.Thread(
                target=self._monitor_services, name="service-monitor", daemon=True
            )
            self._monitor_thread.start()
            logger.info("Service monitor thread started")

    def _monitor_services(self):
        """Monitor services health and handle restarts"""
        while not self._monitor_stop_event.wait(10.0):  # Check every 10 seconds
            try:
                for service_id, service_info in list(self._services.items()):
                    self._check_service_health(service_id, service_info)
            except Exception as e:
                logger.error(f"Error in service monitor: {e}")

    def _check_service_health(self, service_id: str, service_info: ServiceInfo):
        """Check individual service health"""
        try:
            if service_info.status == ServiceLifecycleState.RUNNING:
                # Check if thread is still alive
                if service_info._thread and not service_info._thread.is_alive():
                    logger.warning(f"Service {service_id} thread died unexpectedly")
                    service_info.status = ServiceLifecycleState.ERROR
                    service_info.error_message = "Service thread died unexpectedly"

                    # Handle restart based on policy
                    if service_info.config.restart_policy != RestartPolicy.NEVER:
                        if service_info.restart_count < service_info.config.max_restart_attempts:
                            logger.info(f"Attempting to restart service {service_id}")
                            self._restart_service(service_id, service_info)
                        else:
                            logger.error(f"Service {service_id} exceeded max restart attempts")

        except Exception as e:
            logger.error(f"Error checking health for service {service_id}: {e}")

    def _restart_service(self, service_id: str, service_info: ServiceInfo):
        """Restart a failed service"""
        try:
            service_info.status = ServiceLifecycleState.RESTARTING
            service_info.restart_count += 1

            # Wait for restart delay
            time.sleep(service_info.config.restart_delay)

            # Attempt restart
            if self.start_service(service_id):
                logger.info(f"Service {service_id} restarted successfully")
            else:
                logger.error(f"Failed to restart service {service_id}")
                service_info.status = ServiceLifecycleState.ERROR

        except Exception as e:
            logger.error(f"Error restarting service {service_id}: {e}")
            service_info.status = ServiceLifecycleState.ERROR
            service_info.error_message = str(e)

    def register_service(self, config: ServiceConfig) -> bool:
        """Register a new service"""
        try:
            if config.service_id in self._services:
                logger.warning(f"Service {config.service_id} already registered")
                return False

            service_info = ServiceInfo(config)
            self._services[config.service_id] = service_info

            logger.info(f"Service {config.service_id} registered successfully")
            return True

        except Exception as e:
            logger.error(f"Error registering service {config.service_id}: {e}")
            return False

    def start_service(self, service_id: str) -> bool:
        """Start a service"""
        try:
            if service_id not in self._services:
                logger.error(f"Service {service_id} not found")
                return False

            service_info = self._services[service_id]

            if service_info.status == ServiceLifecycleState.RUNNING:
                logger.info(f"Service {service_id} is already running")
                return True

            # Check dependencies
            for dep_id in service_info.config.dependencies:
                if dep_id not in self._services:
                    logger.error(f"Dependency {dep_id} not found for service {service_id}")
                    return False

                dep_service = self._services[dep_id]
                if dep_service.status != ServiceLifecycleState.RUNNING:
                    logger.error(f"Dependency {dep_id} is not running for service {service_id}")
                    return False

            # Start service
            service_info.status = ServiceLifecycleState.STARTING
            service_info.last_start_time = time.time()
            service_info.error_message = ""

            # 创建/缓存具体服务实例（可在子类/扩展中覆盖）
            try:
                service_info._service_instance = self._create_service_instance(service_info)
            except AttributeError:
                # 默认情况下可能未实现，保持 None
                service_info._service_instance = None

            # Create stop event
            service_info._stop_event = threading.Event()

            # Start service thread
            service_info._thread = threading.Thread(
                target=self._run_service,
                args=(service_id, service_info),
                name=f"service-{service_id}",
                daemon=True,
            )
            service_info._thread.start()

            # Wait a moment to check if service started successfully
            time.sleep(0.1)

            if service_info.status == ServiceLifecycleState.STARTING:
                service_info.status = ServiceLifecycleState.RUNNING

            logger.info(f"Service {service_id} started successfully")
            return True

        except Exception as e:
            logger.error(f"Error starting service {service_id}: {e}")
            if service_id in self._services:
                self._services[service_id].status = ServiceLifecycleState.ERROR
                self._services[service_id].error_message = str(e)
            return False

    def _run_service(self, service_id: str, service_info: ServiceInfo):
        """Run service in dedicated thread"""
        try:
            logger.info(f"Service {service_id} thread started")

            # Simulate service work - in real implementation, this would
            # call the actual service logic
            stop_event = service_info._stop_event
            if stop_event is None:
                logger.warning(f"Service {service_id} has no stop event; exiting thread")
                return

            while not stop_event.wait(1.0):
                # Service main loop
                pass

            logger.info(f"Service {service_id} thread stopped")

        except Exception as e:
            logger.error(f"Error in service {service_id} thread: {e}")
            service_info.status = ServiceLifecycleState.ERROR
            service_info.error_message = str(e)

    def _create_service_instance(self, service_info: ServiceInfo) -> Any:
        """Create underlying service instance（可被 patch/覆盖，默认占位返回 None）"""
        return None

    def stop_service(self, service_id: str) -> bool:
        """Stop a service"""
        try:
            if service_id not in self._services:
                logger.error(f"Service {service_id} not found")
                return False

            service_info = self._services[service_id]

            if service_info.status != ServiceLifecycleState.RUNNING:
                logger.info(f"Service {service_id} is not running")
                return True

            service_info.status = ServiceLifecycleState.STOPPING

            # Signal stop
            if service_info._stop_event:
                service_info._stop_event.set()

            # Wait for thread to finish
            if service_info._thread and service_info._thread.is_alive():
                service_info._thread.join(timeout=service_info.config.timeout)

                if service_info._thread.is_alive():
                    logger.warning(f"Service {service_id} thread did not stop gracefully")

            service_info.status = ServiceLifecycleState.STOPPED
            service_info.last_stop_time = time.time()
            service_info._thread = None
            service_info._stop_event = None

            logger.info(f"Service {service_id} stopped successfully")
            return True

        except Exception as e:
            logger.error(f"Error stopping service {service_id}: {e}")
            return False

    def restart_service(self, service_id: str) -> bool:
        """Restart a service"""
        try:
            if self.stop_service(service_id):
                time.sleep(1.0)  # Brief pause between stop and start
                return self.start_service(service_id)
            return False

        except Exception as e:
            logger.error(f"Error restarting service {service_id}: {e}")
            return False

    def get_service_status(self, service_id: str) -> dict[str, Any] | None:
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

        except Exception as e:
            logger.error(f"Error getting status for service {service_id}: {e}")
            return None

    def get_all_services_status(self) -> dict[str, dict[str, Any]]:
        """Get status of all services"""
        try:
            result = {}
            for service_id in self._services:
                status = self.get_service_status(service_id)
                if status:
                    result[service_id] = status
            return result

        except Exception as e:
            logger.error(f"Error getting all services status: {e}")
            return {}

    def start_all_auto_services(self) -> dict[str, bool]:
        """Start all services with auto_start=True"""
        try:
            results = {}
            for service_id, service_info in self._services.items():
                if service_info.config.auto_start:
                    results[service_id] = self.start_service(service_id)
            return results

        except Exception as e:
            logger.error(f"Error starting auto services: {e}")
            return {}

    def stop_all_services(self) -> dict[str, bool]:
        """Stop all running services"""
        try:
            results = {}
            for service_id in self._services:
                # stop_service 本身对非运行状态返回 True，保证返回结构包含所有已注册服务
                results[service_id] = self.stop_service(service_id)
            return results

        except Exception as e:
            logger.error(f"Error stopping all services: {e}")
            return {}

    def shutdown(self):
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

        except Exception as e:
            logger.error(f"Error during shutdown: {e}")


# Global instance
_service_manager_instance: BackgroundServiceManager | None = None
_service_manager_lock = threading.Lock()


def get_service_manager() -> BackgroundServiceManager:
    """Get global service manager instance

    Returns:
        BackgroundServiceManager: Global service manager instance
    """
    global _service_manager_instance

    if _service_manager_instance is None:
        with _service_manager_lock:
            if _service_manager_instance is None:
                _service_manager_instance = BackgroundServiceManager()

    return _service_manager_instance


# Export public interface
__all__ = [
    "BackgroundServiceManager",
    "ServiceConfig",
    "ServiceInfo",
    "ServiceLifecycleState",
    "ServiceType",
    "RestartPolicy",
    "get_service_manager",
]
