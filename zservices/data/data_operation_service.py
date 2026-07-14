#!/usr/bin/env python3
"""
统一数据操作服务

整合 trigger_unified_download.py 的数据下载逻辑，提供统一的数据获取、更新和管理接口。
核心功能：
- 统一的数据获取
- 异步任务调度
- 进度跟踪
- 错误处理
- 性能决策（缓存）增强数据状态检查、Dry-run 模式
"""

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from datetime import datetime, timedelta
from threading import RLock
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from typing import TYPE_CHECKING, Callable, Protocol

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from trad_data.stock_pool_manager import StockPoolManager
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.base.unified_base_manager import UnifiedManager
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.logging import get_logger
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.config.path_settings import DEFAULT_DATA_DIR, resolve_data_dir
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.interfaces.i_data_operation_service import (
    IDataOperationService,
    OperationType,
    TaskStatus,
)

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.persistence.unified_data_manager import (
    get_unified_data_manager,
)
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zservices.data.data_operation_service_orchestration_mixin import DataOperationServiceOrchestrationMixin
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zservices.jobs.task_queue_manager import TaskQueueManagerLike, resolve_task_queue_manager
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zservices.monitoring.data_status_checker import DataStatusChecker

if TYPE_CHECKING:
    from trad_data.loader.base_loader import BaseLoader as DataLoader
else:
    DataLoader = object


class ServiceOrchestrator(Protocol):
    def stop(self) -> None: ...


logger = get_logger(__name__)


JsonDict = dict[str, object]




def _int_value(value: object, default: int = 0) -> int:
    try:
        if isinstance(value, (str, bytes, bytearray, int, float)):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default



class DataOperationService(DataOperationServiceOrchestrationMixin, UnifiedManager, IDataOperationService):
    """统一数据操作服务

    提供数据获取、更新、管理等核心功能
    支持Web界面和命令行两种调用方式
    继承BaseManager以统一配置管理和初始化模式
    """

    def __init__(
        self,
        config: JsonDict | None = None,
        manager_name: str = "DataOperationService",
        **kwargs: object,
    ):
        """初始化数据操作服务"""
        # UnifiedManager需要name参数
        super().__init__(name=manager_name, config=config or {})

        # 任务管理
        self._running_tasks: dict[str, JsonDict] = {}
        self._task_counter = 0
        self.task_manager: TaskQueueManagerLike | None = None

        # 服务编排器（延迟初始化）
        self._service_orchestrator: ServiceOrchestrator | None = None

    def _initialize(self, **kwargs: object) -> None:
        """数据操作服务特定的初始化逻辑

        Args:
            **kwargs: 其他初始化参数
        """
        # 使用服务编排器替代SystemStatus和TaskManager
        self.service_orchestrator: ServiceOrchestrator | None = None

        # 从配置中获取数据目录（路径 SSOT：zinfra.config.path_settings）
        data_dir = self.get_config_value(
            "data_dir",
            resolve_data_dir(default=DEFAULT_DATA_DIR),
        )
        self.data_status_checker = DataStatusChecker(str(data_dir), self.config_manager)

        # 组件延迟实例缓存
        self._dsm: IUnifiedDataManager | None = None
        self._spm: StockPoolManager | None = None
        self._data_loader: DataLoader | None = None

        self.logger.info("数据操作服务初始化完成")

    def _initialize_components(
        self,
    ) -> tuple[IUnifiedDataManager, StockPoolManager, DataLoader | None]:
        """初始化核心组件（延迟初始化模式）

        Returns:
            Tuple[EnhancedDataManager, StockPoolManager, DataLoader]: 初始化的组件实例
        """
        if not self._dsm:
            self._dsm = get_unified_data_manager()
            self._spm = StockPoolManager(self.config_manager)
            # 不直接使用get_loader 而是通过UnifiedDataManager 获取数据
            # preferred_source = get_preferred_data_source("stock_basic")
            # self._data_loader = get_loader(singleton=True, source=preferred_source)
            self.logger.info("DataOperationService使用统一数据管理器")

            # 向后兼容：使用统一数据管理器的内部数据加载器
            # self._dsm.set_data_loader(self._data_loader)
            self._data_loader = getattr(self._dsm, "data_loader", None)
            if self._data_loader is not None:
                self._spm.set_data_loader(self._data_loader)

            logger.debug("核心组件初始化完成")

        if self._dsm is None or self._spm is None:
            raise RuntimeError("DataOperationService核心组件初始化失败")
        return self._dsm, self._spm, self._data_loader

    def _get_default_config(self) -> JsonDict:
        """获取默认配置

        Returns:
            默认配置字典
        """
        return {
            "data_dir": DEFAULT_DATA_DIR,
            "cache_enabled": True,
            "max_retry_attempts": 3,
            "timeout_seconds": 30,
            "batch_size": 100,
            "enable_integrity_check": True,
            "use_cache": False,
            "dry_run": False,
        }

    def _ensure_service_orchestrator(self) -> ServiceOrchestrator:
        """确保服务编排器已初始化。

        Returns:
            ServiceOrchestrator: 服务编排器实例
        """
        if not self.service_orchestrator:
            from zservices.governance.service_factory import resolve_service_factory
            from zservices.governance.service_orchestrator import ServiceOrchestrator

            self.service_orchestrator = ServiceOrchestrator(
                service_factory=resolve_service_factory(),
                config_manager=self.config_manager,
            )
            self.logger.debug("服务编排器初始化完成")

        return self.service_orchestrator

    def _ensure_task_manager(self) -> TaskQueueManagerLike:
        """确保任务队列管理器已初始化（任务落盘 SSOT）。"""
        if self.task_manager is None:
            self.task_manager = resolve_task_queue_manager(owner=self)
        return self.task_manager

    def check_data_status(self) -> JsonDict:
        """检查当前数据状态。"""
        try:
            status = _json_dict(self.data_status_checker.check())
            logger.info(f"数据状态检查完成 {status.get('message', '未知状态')}")
            return status
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            logger.error(f"数据状态检查失败 {exc}")
            return {
                "has_data": False,
                "message": f"状态检查失败 {str(exc)}",
                "latest_date": None,
                "error": str(exc),
            }

    def download_data(self, dry_run: bool = False, trace_id: str | None = None) -> JsonDict:
        """兼容入口：统一触发数据下载（契约/迁移期别名）。

        约束：薄别名，仅委托到 `trigger_unified_download`，不发明新业务规则。
        """
        return self.trigger_unified_download(dry_run=dry_run, trace_id=trace_id)

    def get_stock_symbols(self, use_full_market: bool = True) -> list[str]:
        """获取股票代码列表。"""
        try:
            from share.contracts.symbol_service_contracts import SymbolServiceConfig
            from zservices.data.unified_symbol_service import get_unified_symbol_service

            _ = use_full_market  # reserved for backward-compatible call sites
            config = SymbolServiceConfig(
                filter_st_stocks=True,
                config_manager=self.config_manager,
            )
            symbol_service = get_unified_symbol_service()
            result = symbol_service.get_stock_symbols(config)

            logger.info(f"获取股票代码列表成功: {result.total_count}只股票")
            return result.symbols
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            logger.error(f"获取股票代码列表失败: {exc}")
            return []

    def trigger_full_load_async(self, years: int = 3) -> bool:
        """触发异步全量数据加载

        Args:
            years: 获取数据的年数，默认3年
        Returns:
            bool: 是否成功启动任务
        """
        try:
            logger.info(f"开始触发{years}年的全量数据加载")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票列表
            symbols = self.get_stock_symbols()
            if not symbols:
                logger.error("无法获取股票列表")
                return False

            # 计算时间范围
            today = datetime.now()
            start_date = (today - timedelta(days=years * 365)).strftime("%Y-%m-%d")
            end_date = today.strftime("%Y-%m-%d")

            # 添加批量数据加载任务
            task_manager.add_task(
                "batch_data_loading",
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
            )

            logger.info(f"全量数据加载任务已启动 {len(symbols)}只股票，{start_date} 至 {end_date}")
            return True

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"全量数据加载失败: {e}")
            return False

    def trigger_incremental_update_async(self, data_status: JsonDict | None = None) -> bool:
        """触发异步增量数据更新

        Args:
            data_status: 数据状态信息，如果为None则自动检查
        Returns:
            bool: 是否成功启动任务
        """
        try:
            logger.info("开始触发增量数据更新")

            # 获取数据状态
            if not data_status:
                data_status = self.check_data_status()

            latest_date_value = data_status.get("latest_date")
            if not latest_date_value:
                logger.error("无法确定最新数据日期，请考虑全量更新")
                return False

            # 检查是否需要更新
            latest_date = datetime.strptime(str(latest_date_value), "%Y-%m-%d")
            today = datetime.now()

            if latest_date.date() >= today.date():
                logger.info("数据已是最新，无需更新")
                return True

            # 计算增量更新时间范围
            start_date = (latest_date + timedelta(days=1)).strftime("%Y-%m-%d")
            end_date = today.strftime("%Y-%m-%d")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票列表
            symbols = self.get_stock_symbols()
            if not symbols:
                logger.error("无法获取股票列表")
                return False

            # 添加增量更新任务
            task_manager.add_task(
                "batch_data_loading",
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
            )

            logger.info(f"增量数据更新任务已启动 {len(symbols)}只股票，{start_date} 至 {end_date}")
            return True

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"增量数据更新失败: {e}")
            return False


    def check_task_status(self, task_id: str | None = None) -> JsonDict:
        """检查当前任务状态

        Returns:
            任务状态信息
        """
        try:
            task_manager = self._ensure_task_manager()
            counts = _json_dict(task_manager.get_task_counts())

            if task_id:
                task = task_manager.get_task(task_id)
                if not task:
                    return {"has_task": False, "message": "未找到指定任务", "task_id": task_id}
                task_payload = _json_dict(task)
                return {
                    "has_task": True,
                    "task_id": task_id,
                    "status": task_payload.get("status", "unknown"),
                    "progress": task_payload.get("progress", 0),
                    "current_task": task_payload.get("current_step", ""),
                    "task": task_payload,
                }

            running_tasks = _int_value(counts.get("running", 0))
            pending_tasks = _int_value(counts.get("pending", 0))
            if running_tasks == 0 and pending_tasks == 0:
                return {"has_task": False, "message": "当前无运行中的数据加载任务"}

            return {
                "has_task": True,
                "status": "running" if running_tasks > 0 else "pending",
                "running_tasks": running_tasks,
                "pending_tasks": pending_tasks,
                "counts": counts,
            }

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"检查任务状态失败 {e}")
            return {"has_task": False, "message": f"状态检查失败 {str(e)}", "error": str(e)}

    def stop_service_orchestrator(self) -> None:
        """停止服务编排器

        主要用于命令行模式下的资源清理
        """
        if self.service_orchestrator:
            try:
                self.service_orchestrator.stop()
                logger.info("服务编排器已停止")
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error(f"停止服务编排器失败 {e}")
            finally:
                self.service_orchestrator = None


    # UnifiedManager抽象方法实现
    def _post_stop(self) -> None:
        """停止后处理"""
        pass



    # ========== IDataOperationService 接口实现 ==========

    def check_data_status_interface(self) -> JsonDict:
        """IDataOperationService 接口实现：检查数据状态

        Returns:
            数据状态信息字典
        """
        return self.check_data_status()

    def trigger_unified_download_interface(
        self,
        operation_type: OperationType = OperationType.INCREMENTAL,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> JsonDict:
        """IDataOperationService 接口实现：触发统一下载

        Args:
            operation_type: 操作类型
            dry_run: 是否为Dry-run模式
            trace_id: 跟踪ID

        Returns:
            操作结果字典
        """
        return self.trigger_unified_download(dry_run=dry_run, trace_id=trace_id)

    def get_stock_symbols_interface(self) -> list[str]:
        """IDataOperationService 接口实现：获取股票代码列表

        Returns:
            股票代码列表
        """
        return self.get_stock_symbols()

    def check_task_status_interface(self) -> JsonDict:
        """IDataOperationService 接口实现：检查任务状态

        Returns:
            任务状态信息字典
        """
        task_status = self.check_task_status()

        # 转换为标准定义的状态格式
        status_mapping = {
            "idle": TaskStatus.IDLE,
            "running": TaskStatus.RUNNING,
            "completed": TaskStatus.COMPLETED,
            "failed": TaskStatus.FAILED,
            "cancelled": TaskStatus.CANCELLED,
        }

        current_status = str(task_status.get("status", "idle"))
        mapped_status = status_mapping.get(current_status, TaskStatus.IDLE)

        return {
            "status": mapped_status,
            "progress": task_status.get("progress", 0),
            "current_task": task_status.get("current_task", ""),
            "total_tasks": task_status.get("total_tasks", 0),
            "completed_tasks": task_status.get("completed_tasks", 0),
            "error_count": task_status.get("error_count", 0),
            "last_update": task_status.get("last_update", ""),
        }

    def stop_task_manager_interface(self) -> bool:
        """IDataOperationService 接口实现：停止任务管理器

        Returns:
            是否成功停止
        """
        try:
            # 停止所有运行中的任务
            for task_id in list(self._running_tasks.keys()):
                self._running_tasks[task_id]["status"] = "stopped"

            # 清空任务列表
            self._running_tasks.clear()

            return True
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"停止任务管理器失败: {e}")
            return False

    def orchestrate_data_analysis_interface(
        self,
        stock_symbols: list[str],
        index_symbols: list[str] | None = None,
        enable_integrity_check: bool = True,
        use_cache: bool = False,
    ) -> JsonDict:
        """IDataOperationService 接口实现：编排数据分析与下载

        Args:
            stock_symbols: 股票代码列表
            index_symbols: 指数代码列表
            enable_integrity_check: 是否启用完整性检查
            use_cache: 是否使用缓存

        Returns:
            编排结果字典
        """
        if index_symbols is None:
            index_symbols = []

        return self.orchestrate_unified_data_analysis_and_download(
            stock_symbols=stock_symbols,
            index_symbols=index_symbols,
            enable_integrity_check=enable_integrity_check,
            use_cache=use_cache,
        )


    def stop_task(self, task_id: str | None = None) -> bool:
        """停止任务

        Args:
            task_id: 任务ID, None时停止当前活跃任务
        Returns:
            是否成功停止
        """
        try:
            task_manager = self._ensure_task_manager()
            if task_id:
                updated = task_manager.update_task_status(
                    task_id=task_id, status="failed", error="stopped"
                )
                task_manager.stop()
                return bool(updated)

            for running_task in task_manager.get_running_tasks():
                running_id = str(running_task.get("_id", ""))
                if running_id:
                    task_manager.update_task_status(
                        task_id=running_id, status="failed", error="stopped"
                    )
            task_manager.stop()
            return True
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"停止任务失败: {e}")
            return False

    def validate_operation_parameters(
        self, operation_type: OperationType, parameters: JsonDict
    ) -> JsonDict:
        """验证操作参数

        Args:
            operation_type: 操作类型
            parameters: 参数字典

        Returns:
            验证结果字典，包含is_valid和error_messages
        """
        error_messages = []

        # 基本参数验证
        if operation_type == OperationType.FULL_LOAD:
            years = parameters.get("years", 3)
            if not isinstance(years, int) or years <= 0:
                error_messages.append("years 参数必须是正整数")

        elif operation_type == OperationType.INCREMENTAL:
            # 增量更新暂无特殊参数需要验证
            pass

        elif operation_type == OperationType.UNIFIED_DOWNLOAD:
            dry_run = parameters.get("dry_run", False)
            if not isinstance(dry_run, bool):
                error_messages.append("dry_run 参数必须是布尔值")

        return {"is_valid": len(error_messages) == 0, "error_messages": error_messages}

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现

        验证必要的配置项
        """
        if not self._config:
            return

        # 可以添加更多配置验证逻辑
        logger.debug("数据操作服务配置验证通过")

    def _on_config_updated(self, config_updates: JsonDict) -> None:
        """配置更新回调

        Args:
            config_updates: 配置更新字典
        """
        logger.info(f"数据操作服务配置已更新: {list(config_updates.keys())}")

    def _perform_health_check(self) -> JsonDict:
        """执行健康检查

        Returns:
            健康检查结果字典
        """
        health_info: JsonDict = {
            "data_status_checker": "ok"
            if hasattr(self, "data_status_checker") and self.data_status_checker
            else "error",
            "service_orchestrator": "ok"
            if hasattr(self, "service_orchestrator")
            else "not_initialized",
        }

        return health_info

    def __del__(self):
        """析构函数，确保资源清理"""
        try:
            if hasattr(self, "stop_task_manager_interface"):
                self.stop_task_manager_interface()
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
            # 忽略析构时的异常，避免影响程序退出
            pass


_DATA_OPERATION_SERVICE_LOCK = RLock()
_configured_data_operation_service_provider: "Callable[[], DataOperationService] | None" = None


def configure_data_operation_service(
    provider: Callable[[], DataOperationService],
) -> None:
    """由组合根注入唯一 IDataOperationService singleton 的 provider。"""
    global _configured_data_operation_service_provider

    with _DATA_OPERATION_SERVICE_LOCK:
        _configured_data_operation_service_provider = provider


def clear_configured_data_operation_service_for_tests() -> None:
    """仅供测试隔离组合根注入的 facade。"""
    global _configured_data_operation_service_provider

    with _DATA_OPERATION_SERVICE_LOCK:
        _configured_data_operation_service_provider = None


def get_data_operation_service(
    config: JsonDict | None = None,
    config_manager: object | None = None,
) -> DataOperationService:
    """返回由组合根配置的唯一数据操作服务，不再模块内构造。"""
    _ = config, config_manager

    with _DATA_OPERATION_SERVICE_LOCK:
        provider = _configured_data_operation_service_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "DataOperationService 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )
