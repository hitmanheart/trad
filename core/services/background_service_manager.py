"""后台服务管理器

统一管理所有后台服务的生命周期, 包括:
- 数据更新调度器
- 训练调度器
- 其他后台任务服务

提供服务的启动、停止、重启、状态监控等功能.
"""

import logging
import threading
import time
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from config.unified_config import get_config

logger = logging.getLogger(__name__)


class ServiceStatus(Enum):
    """服务状态枚举"""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"
    UNKNOWN = "unknown"


class ServiceType(Enum):
    """服务类型枚举"""

    DATA_UPDATE_SCHEDULER = "data_update_scheduler"
    TRAINING_SCHEDULER = "training_scheduler"
    SYSTEM_MONITOR = "system_monitor"
    DATA_PROCESSOR = "data_processor"
    CUSTOM = "custom"


class RestartPolicy(Enum):
    """重启策略枚举"""

    NEVER = "never"  # 从不重启
    ON_FAILURE = "on_failure"  # 仅失败时重启
    ALWAYS = "always"  # 总是重启
    UNLESS_STOPPED = "unless_stopped"  # 除非手动停止, 否则重启


class ServiceConfig:
    """服务配置类"""

    def __init__(
        self,
        service_id: str,
        service_type: ServiceType,
        display_name: str,
        description: str = "",
        auto_start: bool = False,
        restart_policy: RestartPolicy = RestartPolicy.ON_FAILURE,
        max_restart_attempts: int = 3,
        restart_delay: int = 5,
        health_check_interval: int = 30,
        startup_timeout: int = 60,
        shutdown_timeout: int = 30,
        dependencies: list[str] | None = None,
        environment: dict[str, Any] | None = None,
    ):
        self.service_id = service_id
        self.service_type = service_type
        self.display_name = display_name
        self.description = description
        self.auto_start = auto_start
        self.restart_policy = restart_policy
        self.max_restart_attempts = max_restart_attempts
        self.restart_delay = restart_delay
        self.health_check_interval = health_check_interval
        self.startup_timeout = startup_timeout
        self.shutdown_timeout = shutdown_timeout
        self.dependencies = dependencies or []
        self.environment = environment or {}


class ServiceInfo:
    """服务信息类"""

    def __init__(self, config: ServiceConfig):
        self.config = config
        self.status = ServiceStatus.STOPPED
        self.pid: int | None = None
        self.started_at: datetime | None = None
        self.stopped_at: datetime | None = None
        self.last_success_time: datetime | None = None  # 最后成功执行时间
        self.restart_count = 0
        self.last_error: str | None = None
        self.health_status = "unknown"
        self.metrics: dict[str, Any] = {}
        self._service_instance: Any | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    @property
    def uptime(self) -> float | None:
        """获取服务运行时间（秒）"""
        if self.started_at and self.status == ServiceStatus.RUNNING:
            return (datetime.now() - self.started_at).total_seconds()
        return None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "service_id": self.config.service_id,
            "service_type": self.config.service_type.value,
            "display_name": self.config.display_name,
            "description": self.config.description,
            "status": self.status.value,
            "pid": self.pid,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "stopped_at": self.stopped_at.isoformat() if self.stopped_at else None,
            "last_success_time": self.last_success_time.isoformat()
            if self.last_success_time
            else None,  # 最后成功执行时间
            "uptime": self.uptime,
            "restart_count": self.restart_count,
            "last_error": self.last_error,
            "health_status": self.health_status,
            "metrics": self.metrics,
            "auto_start": self.config.auto_start,
            "restart_policy": self.config.restart_policy.value,
        }


class BackgroundServiceManager:
    """后台服务管理器

    统一管理所有后台服务的生命周期, 提供:
    1. 服务注册和配置管理
    2. 服务启动、停止、重启控制
    3. 服务状态监控和健康检查
    4. 服务依赖管理
    5. 自动重启和故障恢复
    6. 日志记录和审计
    """

    _instance: Optional["BackgroundServiceManager"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "BackgroundServiceManager":
        """单例模式"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """初始化服务管理器"""
        if hasattr(self, "_initialized"):
            return

        self._initialized = True
        self._services: dict[str, ServiceInfo] = {}
        self._monitor_thread: threading.Thread | None = None
        self._monitor_stop_event = threading.Event()
        self._startup_order: list[str] = []
        self._shutdown_order: list[str] = []

        # 加载配置
        self._load_service_configs()

        # 启动监控线程
        self._start_monitor()

        logger.info("后台服务管理器已初始化")

    def _load_service_configs(self) -> None:
        """加载服务配置"""
        try:
            # 从统一配置系统获取后台服务配置
            config = get_config("background_services", {})

            # 如果统一配置中没有, 使用默认配置
            if not config:
                config = {
                    "auto_start": [],
                    "restart_policy": "on_failure",
                    "health_check_interval": 30,
                    "log_retention_days": 7,
                    "auto_start_with_system": False,
                }

            # 注册默认服务
            self._register_default_services()

            # 应用配置覆盖
            for service_id, service_config in config.items():
                if service_id in self._services:
                    self._apply_config_override(service_id, service_config)

        except Exception as e:
            logger.error(f"加载服务配置失败: {e}")

    def save_service_config(self, service_id: str, config_updates: dict[str, Any]) -> bool:
        """保存单个服务配置

        Args:
            service_id: 服务ID
            config_updates: 配置更新项

        Returns:
            bool: 保存是否成功
        """
        try:
            if service_id not in self._services:
                logger.error(f"服务不存在: {service_id}")
                return False

            # 更新服务配置
            service_info = self._services[service_id]
            config = service_info.config

            if "auto_start" in config_updates:
                config.auto_start = bool(config_updates["auto_start"])
            if "restart_policy" in config_updates:
                config.restart_policy = RestartPolicy(config_updates["restart_policy"])
            if "max_restart_attempts" in config_updates:
                config.max_restart_attempts = int(config_updates["max_restart_attempts"])
            if "restart_delay" in config_updates:
                config.restart_delay = int(config_updates["restart_delay"])
            if "health_check_interval" in config_updates:
                config.health_check_interval = int(config_updates["health_check_interval"])

            # 保存到统一配置文件
            return self.save_all_services_config()

        except Exception as e:
            logger.error(f"保存服务配置失败: {service_id}, 错误: {e}")
            return False

    def save_all_services_config(self) -> bool:
        """保存所有服务配置到统一配置文件

        Returns:
            bool: 保存是否成功
        """
        try:
            from config.unified_config import get_config_manager

            config_manager = get_config_manager()
            current_config = config_manager.get_config()

            # 构建后台服务配置
            services_config = {}
            for service_id, service_info in self._services.items():
                config = service_info.config
                services_config[service_id] = {
                    "auto_start": config.auto_start,
                    "restart_policy": config.restart_policy.value,
                    "max_restart_attempts": config.max_restart_attempts,
                    "restart_delay": config.restart_delay,
                    "health_check_interval": config.health_check_interval,
                }

            # 更新配置
            if "background_services" not in current_config:
                current_config["background_services"] = {}

            current_config["background_services"]["services"] = services_config

            # 保存配置
            config_manager.save_config()
            logger.info("后台服务配置已保存")
            return True

        except Exception as e:
            logger.error(f"保存服务配置失败: {e}")
            return False

    def apply_config_from_data(self, config_data: dict[str, Any]) -> dict[str, bool]:
        """从配置数据应用服务配置

        Args:
            config_data: 配置数据

        Returns:
            dict[str, bool]: 各服务应用结果
        """
        results = {}

        try:
            services_config = config_data.get("services", {})

            for service_id, service_data in services_config.items():
                if service_id in self._services:
                    # 提取配置更新项
                    config_updates = {}
                    if "auto_start" in service_data:
                        config_updates["auto_start"] = service_data["auto_start"]
                    if "restart_policy" in service_data:
                        config_updates["restart_policy"] = service_data["restart_policy"]
                    if "max_restart_attempts" in service_data:
                        config_updates["max_restart_attempts"] = service_data[
                            "max_restart_attempts"
                        ]
                    if "restart_delay" in service_data:
                        config_updates["restart_delay"] = service_data["restart_delay"]
                    if "health_check_interval" in service_data:
                        config_updates["health_check_interval"] = service_data[
                            "health_check_interval"
                        ]

                    # 应用配置（不立即保存，批量保存）
                    self._apply_config_override(service_id, config_updates)
                    results[service_id] = True
                    logger.info(f"已应用服务配置: {service_id}")
                else:
                    results[service_id] = False
                    logger.warning(f"服务不存在，跳过配置应用: {service_id}")

            # 批量保存配置
            if any(results.values()):
                self.save_all_services_config()

        except Exception as e:
            logger.error(f"应用配置数据失败: {e}")

        return results

    def _register_default_services(self) -> None:
        """注册默认服务"""
        # 数据更新调度器
        data_scheduler_config = ServiceConfig(
            service_id="data_update_scheduler",
            service_type=ServiceType.DATA_UPDATE_SCHEDULER,
            display_name="数据更新调度器",
            description="定期更新股票数据、基本面数据等",
            auto_start=True,
            restart_policy=RestartPolicy.UNLESS_STOPPED,
            max_restart_attempts=5,
            restart_delay=10,
            health_check_interval=60,
        )
        self.register_service(data_scheduler_config)

        # 训练调度器
        training_scheduler_config = ServiceConfig(
            service_id="training_scheduler",
            service_type=ServiceType.TRAINING_SCHEDULER,
            display_name="训练调度器",
            description="定期执行模型训练和优化任务",
            auto_start=False,
            restart_policy=RestartPolicy.ON_FAILURE,
            max_restart_attempts=3,
            restart_delay=30,
            health_check_interval=120,
        )
        self.register_service(training_scheduler_config)

        # 数据目录刷新服务
        catalog_refresh_config = ServiceConfig(
            service_id="catalog_refresh_service",
            service_type=ServiceType.DATA_PROCESSOR,
            display_name="数据目录刷新服务",
            description="定期刷新数据目录和元数据",
            auto_start=True,
            restart_policy=RestartPolicy.UNLESS_STOPPED,
            max_restart_attempts=3,
            restart_delay=15,
            health_check_interval=90,
        )
        self.register_service(catalog_refresh_config)

    def _apply_config_override(self, service_id: str, config_override: dict[str, Any]) -> None:
        """应用配置覆盖"""
        if service_id not in self._services:
            return

        service_info = self._services[service_id]
        config = service_info.config

        # 更新可配置的属性
        if "auto_start" in config_override:
            config.auto_start = config_override["auto_start"]
        if "restart_policy" in config_override:
            config.restart_policy = RestartPolicy(config_override["restart_policy"])
        if "max_restart_attempts" in config_override:
            config.max_restart_attempts = config_override["max_restart_attempts"]
        if "restart_delay" in config_override:
            config.restart_delay = config_override["restart_delay"]
        if "health_check_interval" in config_override:
            config.health_check_interval = config_override["health_check_interval"]

        logger.info(f"已应用服务配置覆盖: {service_id}")

    def register_service(self, config: ServiceConfig) -> None:
        """注册服务

        Args:
            config: 服务配置
        """
        service_info = ServiceInfo(config)
        self._services[config.service_id] = service_info

        # 更新启动和关闭顺序
        self._update_service_order()

        logger.info(f"已注册服务: {config.service_id} ({config.display_name})")

    def _update_service_order(self) -> None:
        """更新服务启动和关闭顺序（基于依赖关系）"""
        # 简单的拓扑排序实现
        visited = set()
        temp_visited = set()
        startup_order = []

        def visit(service_id: str):
            if service_id in temp_visited:
                raise ValueError(f"检测到循环依赖: {service_id}")
            if service_id in visited:
                return

            temp_visited.add(service_id)

            if service_id in self._services:
                for dep in self._services[service_id].config.dependencies:
                    visit(dep)

            temp_visited.remove(service_id)
            visited.add(service_id)
            startup_order.append(service_id)

        try:
            for service_id in self._services.keys():
                visit(service_id)

            self._startup_order = startup_order
            self._shutdown_order = list(reversed(startup_order))

        except ValueError as e:
            logger.error(f"更新服务顺序失败: {e}")
            # 使用默认顺序
            self._startup_order = list(self._services.keys())
            self._shutdown_order = list(reversed(self._startup_order))

    def start_service(self, service_id: str) -> bool:
        """启动服务

        Args:
            service_id: 服务ID

        Returns:
            bool: 启动是否成功
        """
        if service_id not in self._services:
            logger.error(f"服务不存在: {service_id}")
            return False

        service_info = self._services[service_id]

        if service_info.status == ServiceStatus.RUNNING:
            logger.warning(f"服务已在运行: {service_id}")
            return True

        if service_info.status == ServiceStatus.STARTING:
            logger.warning(f"服务正在启动: {service_id}")
            return False

        # 检查依赖服务
        for dep_id in service_info.config.dependencies:
            if not self._is_service_ready(dep_id):
                logger.error(f"依赖服务未就绪: {dep_id}")
                return False

        try:
            service_info.status = ServiceStatus.STARTING
            service_info.last_error = None

            # 创建服务实例
            service_instance = self._create_service_instance(service_id)
            if service_instance is None:
                raise Exception(f"无法创建服务实例: {service_id}")

            service_info._service_instance = service_instance

            # 在单独线程中启动服务
            service_info._stop_event.clear()
            service_info._thread = threading.Thread(
                target=self._run_service,
                args=(service_id,),
                name=f"Service-{service_id}",
                daemon=True,
            )
            service_info._thread.start()

            # 等待服务启动
            timeout = service_info.config.startup_timeout
            start_time = time.time()

            while (time.time() - start_time) < timeout:
                if service_info.status == ServiceStatus.RUNNING:
                    service_info.started_at = datetime.now()
                    logger.info(f"服务启动成功: {service_id}")
                    return True
                elif service_info.status == ServiceStatus.ERROR:
                    break
                time.sleep(0.5)

            # 启动超时
            service_info.status = ServiceStatus.ERROR
            service_info.last_error = "启动超时"
            logger.error(f"服务启动超时: {service_id}")
            return False

        except Exception as e:
            service_info.status = ServiceStatus.ERROR
            service_info.last_error = str(e)
            logger.error(f"启动服务失败: {service_id}, 错误: {e}")
            return False

    def stop_service(self, service_id: str, force: bool = False) -> bool:
        """停止服务

        Args:
            service_id: 服务ID
            force: 是否强制停止

        Returns:
            bool: 停止是否成功
        """
        if service_id not in self._services:
            logger.error(f"服务不存在: {service_id}")
            return False

        service_info = self._services[service_id]

        if service_info.status == ServiceStatus.STOPPED:
            logger.warning(f"服务已停止: {service_id}")
            return True

        if service_info.status == ServiceStatus.STOPPING:
            logger.warning(f"服务正在停止: {service_id}")
            return False

        try:
            service_info.status = ServiceStatus.STOPPING

            # 设置停止事件
            service_info._stop_event.set()

            # 调用服务的停止方法
            if service_info._service_instance and hasattr(service_info._service_instance, "stop"):
                service_info._service_instance.stop()

            # 等待线程结束
            if service_info._thread and service_info._thread.is_alive():
                timeout = service_info.config.shutdown_timeout if not force else 5
                service_info._thread.join(timeout=timeout)

                if service_info._thread.is_alive() and force:
                    logger.warning(f"强制终止服务线程: {service_id}")
                    # 注意: Python没有直接终止线程的方法, 这里只是标记

            service_info.status = ServiceStatus.STOPPED
            service_info.stopped_at = datetime.now()
            service_info._service_instance = None
            service_info._thread = None

            logger.info(f"服务停止成功: {service_id}")
            return True

        except Exception as e:
            service_info.status = ServiceStatus.ERROR
            service_info.last_error = str(e)
            logger.error(f"停止服务失败: {service_id}, 错误: {e}")
            return False

    def restart_service(self, service_id: str) -> bool:
        """重启服务

        Args:
            service_id: 服务ID

        Returns:
            bool: 重启是否成功
        """
        logger.info(f"重启服务: {service_id}")

        # 先停止服务
        if not self.stop_service(service_id):
            logger.error(f"停止服务失败, 无法重启: {service_id}")
            return False

        # 等待一段时间
        time.sleep(2)

        # 重新启动服务
        if self.start_service(service_id):
            if service_id in self._services:
                self._services[service_id].restart_count += 1
            return True

        return False

    def get_service_status(self, service_id: str) -> dict[str, Any] | None:
        """获取服务状态

        Args:
            service_id: 服务ID

        Returns:
            Optional[Dict[str, Any]]: 服务状态信息
        """
        if service_id not in self._services:
            return None

        return self._services[service_id].to_dict()

    def get_all_services_status(self) -> dict[str, dict[str, Any]]:
        """获取所有服务状态

        Returns:
            Dict[str, Dict[str, Any]]: 所有服务的状态信息
        """
        return {
            service_id: service_info.to_dict()
            for service_id, service_info in self._services.items()
        }

    def get_service_instance(self, service_id: str) -> Any | None:
        """获取服务实例

        Args:
            service_id: 服务ID

        Returns:
            Optional[Any]: 服务实例, 如果服务不存在或未启动则返回None
        """
        if service_id not in self._services:
            return None

        service_info = self._services[service_id]
        return service_info._service_instance

    def start_all_auto_services(self) -> dict[str, bool]:
        """启动所有自动启动的服务

        Returns:
            Dict[str, bool]: 各服务启动结果
        """
        results = {}

        for service_id in self._startup_order:
            if service_id in self._services:
                service_info = self._services[service_id]
                if service_info.config.auto_start:
                    results[service_id] = self.start_service(service_id)
                    # 服务间启动间隔
                    time.sleep(1)

        return results

    def stop_all_services(self, force: bool = False) -> dict[str, bool]:
        """停止所有服务

        Args:
            force: 是否强制停止

        Returns:
            Dict[str, bool]: 各服务停止结果
        """
        results = {}

        for service_id in self._shutdown_order:
            if service_id in self._services:
                results[service_id] = self.stop_service(service_id, force)
                # 服务间停止间隔
                time.sleep(0.5)

        return results

    def _is_service_ready(self, service_id: str) -> bool:
        """检查服务是否就绪

        Args:
            service_id: 服务ID

        Returns:
            bool: 服务是否就绪
        """
        if service_id not in self._services:
            return False

        service_info = self._services[service_id]
        return service_info.status == ServiceStatus.RUNNING

    def _create_service_instance(self, service_id: str) -> Any | None:
        """创建服务实例

        Args:
            service_id: 服务ID

        Returns:
            Optional[Any]: 服务实例
        """
        if service_id not in self._services:
            return None

        service_info = self._services[service_id]
        service_type = service_info.config.service_type

        try:
            if service_type == ServiceType.DATA_UPDATE_SCHEDULER:
                from infra.jobs.data_update_scheduler import DataUpdateScheduler

                return DataUpdateScheduler()

            elif service_type == ServiceType.TRAINING_SCHEDULER:
                from core.training.unified_training_coordinator import UnifiedTrainingCoordinator

                return UnifiedTrainingCoordinator()

            elif service_type == ServiceType.DATA_PROCESSOR:
                if service_info.config.service_id == "catalog_refresh_service":
                    from core.data.catalog_refresh_service import CatalogRefreshService

                    return CatalogRefreshService()
                else:
                    logger.error(f"未知的数据处理服务: {service_info.config.service_id}")
                    return None

            else:
                logger.error(f"未知的服务类型: {service_type}")
                return None

        except Exception as e:
            logger.error(f"创建服务实例失败: {service_id}, 错误: {e}")
            return None

    def _run_service(self, service_id: str) -> None:
        """运行服务

        Args:
            service_id: 服务ID
        """
        if service_id not in self._services:
            return

        service_info = self._services[service_id]

        try:
            service_instance = service_info._service_instance
            if service_instance is None:
                raise Exception("服务实例为空")

            # 标记服务为运行状态
            service_info.status = ServiceStatus.RUNNING
            service_info.pid = threading.get_ident()

            # 启动服务
            if hasattr(service_instance, "start"):
                service_instance.start()

            # 保持服务运行
            while not service_info._stop_event.is_set():
                # 检查服务健康状态
                if hasattr(service_instance, "is_healthy"):
                    if not service_instance.is_healthy():
                        raise Exception("服务健康检查失败")

                time.sleep(1)

        except Exception as e:
            service_info.status = ServiceStatus.ERROR
            service_info.last_error = str(e)
            logger.error(f"服务运行异常: {service_id}, 错误: {e}")

            # 根据重启策略决定是否重启
            self._handle_service_failure(service_id)

    def _handle_service_failure(self, service_id: str) -> None:
        """处理服务失败

        Args:
            service_id: 服务ID
        """
        if service_id not in self._services:
            return

        service_info = self._services[service_id]
        restart_policy = service_info.config.restart_policy

        # 检查是否应该重启
        should_restart = False

        if restart_policy == RestartPolicy.ALWAYS:
            should_restart = True
        elif restart_policy == RestartPolicy.ON_FAILURE:
            should_restart = service_info.status == ServiceStatus.ERROR
        elif restart_policy == RestartPolicy.UNLESS_STOPPED:
            should_restart = service_info.status != ServiceStatus.STOPPED

        # 检查重启次数限制
        if (
            should_restart
            and service_info.restart_count >= service_info.config.max_restart_attempts
        ):
            logger.error(f"服务重启次数超限, 停止重启: {service_id}")
            should_restart = False

        if should_restart:
            logger.info(f"准备重启失败的服务: {service_id}")
            # 延迟重启
            threading.Timer(
                service_info.config.restart_delay, lambda: self.restart_service(service_id)
            ).start()

    def _start_monitor(self) -> None:
        """启动监控线程"""
        if self._monitor_thread and self._monitor_thread.is_alive():
            return

        self._monitor_stop_event.clear()
        self._monitor_thread = threading.Thread(
            target=self._monitor_services, name="ServiceMonitor", daemon=True
        )
        self._monitor_thread.start()

        logger.info("服务监控线程已启动")

    def _monitor_services(self) -> None:
        """监控服务状态"""
        while not self._monitor_stop_event.is_set():
            try:
                for service_id, service_info in self._services.items():
                    if service_info.status == ServiceStatus.RUNNING:
                        # 执行健康检查
                        self._perform_health_check(service_id)

                        # 更新服务指标
                        self._update_service_metrics(service_id)

                # 监控间隔
                self._monitor_stop_event.wait(30)

            except Exception as e:
                logger.error(f"服务监控异常: {e}")
                time.sleep(10)

    def _perform_health_check(self, service_id: str) -> None:
        """执行健康检查

        Args:
            service_id: 服务ID
        """
        if service_id not in self._services:
            return

        service_info = self._services[service_id]

        try:
            # 检查线程是否存活
            if service_info._thread and not service_info._thread.is_alive():
                service_info.health_status = "thread_dead"
                service_info.status = ServiceStatus.ERROR
                service_info.last_error = "服务线程已死亡"
                return

            # 调用服务的健康检查方法
            if service_info._service_instance and hasattr(
                service_info._service_instance, "health_check"
            ):
                health_result = service_info._service_instance.health_check()
                service_info.health_status = "healthy" if health_result else "unhealthy"

                if health_result:
                    # 健康检查成功, 更新最后成功执行时间
                    service_info.last_success_time = datetime.now()
                else:
                    service_info.status = ServiceStatus.ERROR
                    service_info.last_error = "健康检查失败"
            else:
                service_info.health_status = "no_check"

        except Exception as e:
            service_info.health_status = "check_error"
            service_info.last_error = f"健康检查异常: {e}"
            logger.error(f"健康检查异常: {service_id}, 错误: {e}")

    def _update_service_metrics(self, service_id: str) -> None:
        """更新服务指标

        Args:
            service_id: 服务ID
        """
        if service_id not in self._services:
            return

        service_info = self._services[service_id]

        try:
            # 更新基础指标
            service_info.metrics.update(
                {
                    "uptime": service_info.uptime,
                    "restart_count": service_info.restart_count,
                    "last_check": datetime.now().isoformat(),
                }
            )

            # 获取服务特定指标
            if service_info._service_instance and hasattr(
                service_info._service_instance, "get_metrics"
            ):
                custom_metrics = service_info._service_instance.get_metrics()
                if isinstance(custom_metrics, dict):
                    service_info.metrics.update(custom_metrics)

        except Exception as e:
            logger.error(f"更新服务指标异常: {service_id}, 错误: {e}")

    def shutdown(self) -> None:
        """关闭服务管理器"""
        logger.info("正在关闭后台服务管理器...")

        # 停止监控线程
        self._monitor_stop_event.set()
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=5)

        # 停止所有服务
        self.stop_all_services(force=True)

        logger.info("后台服务管理器已关闭")


# 全局服务管理器实例
_service_manager: BackgroundServiceManager | None = None


def get_service_manager() -> BackgroundServiceManager:
    """获取全局服务管理器实例

    Returns:
        BackgroundServiceManager: 服务管理器实例
    """
    global _service_manager
    if _service_manager is None:
        _service_manager = BackgroundServiceManager()
    return _service_manager
