#!/usr/bin/env python3
"""
⚠️ DEPRECATED - 此模块已废弃,将在6个月后移除 (2025-04-18)

请迁移到新的分层架构:
- 简单使用: from zservices.data.download_facade import DataDownloadFacade
- 高级使用: from zservices.data.unified_download_service import UnifiedDataDownloadService

迁移指南:
    # 旧代码 (带MongoDB依赖)
    service = UnifiedDataDownloadService()
    result = await service.download_data(...)

    # 新代码 (可选MongoDB)
    from zservices.data.unified_download_service import UnifiedDataDownloadService
    service = UnifiedDataDownloadService(
        enable_task_management=True,
        enable_breakpoint_resume=True,  # 可选MongoDB后端
        breakpoint_backend="mongodb"  # 或 "file"
    )
    result = service.download_data(...)

查看 DOWNLOADER_REFACTORING_PLAN.md 获取完整迁移指南.

---

统一数据下载服务 (LEGACY)

提供真正统一的数据下载架构，支持股票、资金、新闻等所有数据类型，整合现有的DataGapPlanner、DataValidationFramework等核心能力。
核心特性：
- 数据类型注册器：支持动态扩展新数据类型
- 断点续传管理：基于MongoDB的状态持久化
- 数据验证管道：确保数据质量和完整性
- 进度跟踪器：实时监控下载进度
- 智能缺口分析：基于DataGapPlanner的缺口检测
"""
import warnings

# 发出运行时警告
warnings.warn(
    "UnifiedDataDownloadService (impl) is deprecated and will be removed in 6 months (2025-04-18). "
    "Please migrate to the new layered architecture. "
    "See DOWNLOADER_REFACTORING_PLAN.md for migration guide.",
    DeprecationWarning,
    stacklevel=2
)

import logging
from abc import abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Protocol

from pymongo import MongoClient

from share.types import DataType
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, mongo_db_name_from_env, mongo_uri_from_env
from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zservices.data.gap_analysis_service import GapAnalysisService

# DownloadMonitor 已移除，功能已集成到统一服务


class DownloadStatus(Enum):
    """下载状态"""

    PENDING = "pending"  # 等待开始
    RUNNING = "running"  # 正在下载
    PAUSED = "paused"  # 已暂停
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"  # 失败
    CANCELLED = "cancelled"  # 已取消

@dataclass
class DownloadTask:
    """下载任务"""

    task_id: str
    data_type: DataType
    symbols: list[str]
    start_date: datetime
    end_date: datetime
    status: DownloadStatus = DownloadStatus.PENDING
    progress: float = 0.0
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    error_message: str | None = None
    checkpoints: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """序列化为可落盘的 dict（供断点续传/审计存储）。"""
        return {
            "task_id": self.task_id,
            "data_type": self.data_type.value,
            "symbols": list(self.symbols),
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "status": self.status.value,
            "progress": float(self.progress),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "error_message": self.error_message,
            "checkpoints": dict(self.checkpoints),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DownloadTask":
        """从落盘 dict 反序列化为 DownloadTask（兼容旧字段/旧格式）。"""
        data_type_value = data.get("data_type", DataType.STOCK.value)
        try:
            data_type = DataType(str(data_type_value))
        except Exception:
            data_type = DataType.STOCK

        def _parse_dt(value: Any, *, default: datetime) -> datetime:
            if isinstance(value, datetime):
                return value
            if value is None:
                return default
            try:
                return datetime.fromisoformat(str(value))
            except Exception:
                return default

        start_dt = _parse_dt(data.get("start_date"), default=datetime.now())
        end_dt = _parse_dt(data.get("end_date"), default=start_dt)

        status_value = str(data.get("status", DownloadStatus.PENDING.value))
        try:
            status = DownloadStatus(status_value)
        except Exception:
            status = DownloadStatus.PENDING

        created_at = _parse_dt(data.get("created_at"), default=datetime.now())
        updated_at = _parse_dt(data.get("updated_at"), default=created_at)

        return cls(
            task_id=str(data.get("task_id", "")),
            data_type=data_type,
            symbols=[str(s) for s in data.get("symbols", []) if s is not None],
            start_date=start_dt,
            end_date=end_dt,
            status=status,
            progress=float(data.get("progress", 0.0) or 0.0),
            created_at=created_at,
            updated_at=updated_at,
            error_message=data.get("error_message"),
            checkpoints=dict(data.get("checkpoints", {}) or {}),
            metadata=dict(data.get("metadata", {}) or {}),
        )


@dataclass
class DownloadResult:
    """下载结果"""

    task_id: str
    status: DownloadStatus
    total_symbols: int
    completed_symbols: int
    downloaded_symbols: list[str] = field(default_factory=list)
    failed_symbols: list[str] = field(default_factory=list)
    validation_report: dict[str, Any] | None = None
    duration: float | None = None
    error_message: str | None = None


class DataHandler(Protocol):
    """数据处理器协议"""

    @abstractmethod
    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载数据"""
        pass

    @abstractmethod
    def validate_data(self, data_path: str) -> dict[str, Any]:
        """验证数据"""
        pass

    @abstractmethod
    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """获取数据缺口"""
        pass


class DataTypeRegistry:
    """数据类型注册表
    管理不同数据类型的处理器, 支持动态注册和扩展.
    """

    def __init__(self, download_service: Any | None = None):
        self.logger = logging.getLogger(__name__)
        self._handlers: dict[DataType, DataHandler] = {}
        self._download_service = download_service
        self._register_default_handlers()

    def _register_default_handlers(self):
        """注册默认的数据处理器"""
        # 导入新增的AI角色数据增强处理器
        from .handlers.dragon_tiger_handler import DragonTigerListHandler
        from .handlers.fund_data_handler import FundDataHandler
        from .handlers.index_data_handler import IndexDataHandler
        from .handlers.institutional_flow_handler import InstitutionalFlowHandler
        from .handlers.stock_data_handler import StockDataHandler

        # 注册原有处理器（注入 download_service 以避免递归构造）
        self._handlers[DataType.STOCK] = StockDataHandler(download_service=self._download_service)
        self._handlers[DataType.FUND_DATA] = FundDataHandler(download_service=self._download_service)
        self._handlers[DataType.INDEX_DAILY] = IndexDataHandler(download_service=self._download_service)
        # NEWS pipeline:
        # - 本仓库目前没有“真实可用”的新闻下载链路实现（历史上存在占位/伪实现风险）。
        # - 为避免“看起来支持但实际不可用”的假能力，故不默认注册 DataType.NEWS handler。
        # - 若未来补齐真实实现，应以明确的 SSOT + 契约测试方式接入，并在此处恢复注册。

        # 注册新增的AI角色数据增强处理器
        self._handlers[DataType.DRAGON_TIGER_LIST] = DragonTigerListHandler(download_service=self._download_service)
        self._handlers[DataType.INSTITUTIONAL_FLOW] = InstitutionalFlowHandler(download_service=self._download_service)

        self.logger.info(f"已注册{len(self._handlers)} 个数据处理器")

    def register_handler(self, data_type: DataType, handler: DataHandler):
        """注册数据处理器"""
        self._handlers[data_type] = handler
        self.logger.info(f"已注册{data_type.value} 数据处理器")

    def get_handler(self, data_type: DataType) -> DataHandler:
        """获取数据处理器"""
        if data_type not in self._handlers:
            raise ValueError(f"未找到{data_type.value} 数据处理器")
        return self._handlers[data_type]

    def get_supported_types(self) -> list[DataType]:
        """获取支持的数据类型"""
        return list(self._handlers.keys())


class BreakpointResumeManager:
    """断点续传管理器
    基于MongoDB的状态持久化, 支持任务级,批次级,文件级多层次断点保护
    """

    def __init__(
        self,
        mongo_client: MongoClient,
        db_name: str = "trading_data",
        collection_name: str = "download_tasks",
    ):
        self.logger = logging.getLogger(__name__)
        self.mongo_client = mongo_client
        self.db = mongo_client[db_name]
        self.collection = self.db[collection_name]

    async def save_task(self, task: DownloadTask) -> bool:
        """保存下载任务状态"""
        try:
            task.updated_at = datetime.now()
            task_dict = {
                "task_id": task.task_id,
                "data_type": task.data_type.value,
                "symbols": task.symbols,
                "start_date": task.start_date,
                "end_date": task.end_date,
                "status": task.status.value,
                "progress": task.progress,
                "created_at": task.created_at,
                "updated_at": task.updated_at,
                "error_message": task.error_message,
                "checkpoints": task.checkpoints,
                "metadata": task.metadata,
            }

            self.collection.replace_one({"task_id": task.task_id}, task_dict, upsert=True)
            return True

        except Exception as e:
            self.logger.error(f"保存任务状态失败: {e}")
            return False

    async def load_task(self, task_id: str) -> DownloadTask | None:
        """加载下载任务状态"""
        try:
            task_dict = self.collection.find_one({"task_id": task_id})

            if not task_dict:
                return None

            return DownloadTask(
                task_id=task_dict["task_id"],
                data_type=DataType(task_dict["data_type"]),
                symbols=task_dict["symbols"],
                start_date=task_dict["start_date"],
                end_date=task_dict["end_date"],
                status=DownloadStatus(task_dict["status"]),
                progress=task_dict["progress"],
                created_at=task_dict["created_at"],
                updated_at=task_dict["updated_at"],
                error_message=task_dict.get("error_message"),
                checkpoints=task_dict.get("checkpoints", {}),
                metadata=task_dict.get("metadata", {}),
            )

        except Exception as e:
            self.logger.error(f"加载任务状态失败: {e}")
            return None

    async def save_checkpoint(
        self, task_id: str, checkpoint_name: str, checkpoint_data: dict[str, Any]
    ) -> bool:
        """保存检查点"""
        try:
            self.collection.update_one(
                {"task_id": task_id},
                {
                    "$set": {
                        f"checkpoints.{checkpoint_name}": checkpoint_data,
                        "updated_at": datetime.now(),
                    }
                },
            )
            return True

        except Exception as e:
            self.logger.error(f"保存检查点失败: {e}")
            return False

    async def get_resumable_tasks(self) -> list[DownloadTask]:
        """获取可恢复的任务"""
        try:
            task_dicts = list(
                self.collection.find(
                    {"status": {"$in": [DownloadStatus.PAUSED.value, DownloadStatus.FAILED.value]}}
                )
            )

            tasks = []
            for task_dict in task_dicts:
                task = DownloadTask(
                    task_id=task_dict["task_id"],
                    data_type=DataType(task_dict["data_type"]),
                    symbols=task_dict["symbols"],
                    start_date=task_dict["start_date"],
                    end_date=task_dict["end_date"],
                    status=DownloadStatus(task_dict["status"]),
                    progress=task_dict["progress"],
                    created_at=task_dict["created_at"],
                    updated_at=task_dict["updated_at"],
                    error_message=task_dict.get("error_message"),
                    checkpoints=task_dict.get("checkpoints", {}),
                    metadata=task_dict.get("metadata", {}),
                )
                tasks.append(task)

            return tasks

        except Exception as e:
            self.logger.error(f"获取可恢复任务失败: {e}")
            return []


class UnifiedDataDownloadService(UnifiedBaseManager):
    """统一数据下载服务

    提供真正统一的数据下载架构,整合所有数据类型的下载,验证,断点续传功能.
    支持股票,基金,指数,新闻等多种数据类型的统一下载管理.
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        manager_name: str = "unified_data_download_service",
        **kwargs: Any,
    ) -> None:
        # UnifiedManager requires a `name` parameter; provide a stable default for legacy callers.
        super().__init__(name=manager_name, config=config or {}, **kwargs)

    def _initialize(self, *args, **kwargs) -> None:
        """初始化统一数据下载服务"""
        # Inject self to default handlers to avoid recursive construction
        self.data_type_registry = DataTypeRegistry(download_service=self)
        self.gap_analysis_service = GapAnalysisService()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)

        # 初始化MongoDB客户端
        mongodb_config = self.get_config_value("mongodb", {})
        env_mongo_uri = mongo_uri_from_env()
        mongo_uri = mongodb_config.get("uri") or env_mongo_uri or DEFAULT_MONGO_URI
        self.mongo_client: MongoClient = MongoClient(mongo_uri)

        # 初始化断点续传管理器
        env_db_name = mongo_db_name_from_env()
        db_name = mongodb_config.get("database") or env_db_name
        self.breakpoint_manager = (
            BreakpointResumeManager(self.mongo_client, db_name=db_name)
            if db_name
            else BreakpointResumeManager(self.mongo_client)
        )

        # 下载监控功能已集成到统一服务
        # 当前运行的任务
        self._running_tasks: dict[str, DownloadTask] = {}

        self.logger.info("统一数据下载服务初始化完成")

    async def download_data(
        self,
        data_types: list[str] | None = None,
        symbols: list[str] | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        data_type: DataType | str | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """统一数据下载接口

        Args:
            data_types: 数据类型列表（legacy 入口，默认只支持单一类型）
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            data_type: 单一数据类型（兼容入口，优先于 data_types）
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            if data_type is not None:
                data_type_str = data_type.value if isinstance(data_type, DataType) else str(data_type)
                data_types = [data_type_str]

            if symbols is None or start_date is None or end_date is None:
                raise TypeError("download_data 需要 symbols/start_date/end_date 参数")

            if not data_types:
                raise TypeError("download_data 需要 data_type 或 data_types 参数")

            # 目前只支持单一数据类型
            if len(data_types) != 1:
                raise ValueError("目前只支持单一数据类型下载")

            data_type_str = data_types[0]

            # dry_run 约束（测试/预演路径）：
            # - 仅做参数校验与返回格式适配；不创建任务、不触发下载、不做目录扫描验证；
            # - dry_run 不强制要求 data_type_str 可被 DataType 枚举解析（否则会在预演阶段
            #   产生误导性错误日志）。
            # - 明确标记 dry_run=true，避免“像真的”下载结果。
            if bool(kwargs.get("dry_run", False)):
                return {
                    "status": "dry_run",
                    "success": True,
                    "dry_run": True,
                    "task_id": None,
                    "symbols_count": len(symbols),
                    "completed_count": 0,
                    "downloaded_symbols": [],
                    "errors": [],
                    "download_results": {
                        data_type_str: {
                            "total": len(symbols),
                            "completed": 0,
                            "failed": 0,
                        }
                    },
                    "message": "dry_run: no task created, no download executed, no validation scan executed",
                }

            data_type = DataType(data_type_str)

            # 创建下载任务
            task_id = await self.create_download_task(
                data_type=data_type,
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )

            # 开始下载
            result = await self.start_download(task_id)

            # 适配返回格式
            return {
                "status": "completed" if result.status == DownloadStatus.COMPLETED else "failed",
                "task_id": task_id,
                "symbols_count": result.total_symbols,
                "completed_count": result.completed_symbols,
                "downloaded_symbols": result.downloaded_symbols,
                "errors": result.failed_symbols,
                "download_results": {
                    data_type_str: {
                        "total": result.total_symbols,
                        "completed": result.completed_symbols,
                        "failed": len(result.failed_symbols),
                    }
                },
            }

        except Exception as e:
            self.logger.error(f"统一数据下载失败: {e}")
            return {
                "status": "failed",
                "task_id": None,
                "symbols_count": len(symbols or []),
                "completed_count": 0,
                "errors": [str(e)],
                "download_results": {},
            }

    async def download_generic_data(
        self,
        *,
        data_type: str,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """迁移期兼容入口：为各类 handler 提供统一的泛型下载方法。"""
        return await self.download_data(
            data_types=[str(data_type)],
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            **kwargs,
        )

    async def create_download_task(
        self,
        data_type: DataType,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs,
    ) -> str:
        """创建下载任务

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            str: 任务ID
        """
        task_id = f"{data_type.value}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        task = DownloadTask(
            task_id=task_id,
            data_type=data_type,
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            metadata=kwargs,
        )

        # 保存任务状态
        await self.breakpoint_manager.save_task(task)

        self.logger.info(
            f"创建下载任务: {task_id}, 数据类型: {data_type.value}, 股票数量: {len(symbols)}"
        )
        return task_id

    async def download_fund_data(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        fund_types: list[str] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Legacy compatibility: fund handlers expect a dedicated API.

        Map fund download to the unified `download_data` entrypoint.
        """
        # 资金数据子类型（moneyflow/margin/...) 不是 share.types.DataType 的枚举值；
        # 统一任务口径以 FUND_DATA 为准，并把 fund_types 作为 metadata 传递给 handler。
        data_type = DataType.FUND_DATA.value
        return await self.download_data(
            data_types=[data_type],
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            fund_types=fund_types,
            **kwargs,
        )

    async def download_stock_data(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Legacy compatibility: stock handlers expect a dedicated API."""
        return await self.download_data(
            data_types=[DataType.STOCK.value],
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            **kwargs,
        )

    async def download_index_data(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Legacy compatibility: index handlers expect a dedicated API."""
        return await self.download_data(
            data_types=[DataType.INDEX_DAILY.value],
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            **kwargs,
        )

    async def start_download(self, task_id: str, resume: bool = False) -> DownloadResult:
        """开始下载任务

        Args:
            task_id: 任务ID
            resume: 是否从断点恢复
        Returns:
            DownloadResult: 下载结果
        """
        task: DownloadTask | None = None
        try:
            # 加载任务
            loaded_task = await self.breakpoint_manager.load_task(task_id)
            if loaded_task is None:
                raise ValueError(f"任务不存在: {task_id}")
            task = loaded_task

            # 检查任务状态
            if task.status == DownloadStatus.COMPLETED:
                self.logger.info(f"任务已完成: {task_id}")
                return DownloadResult(
                    task_id=task_id,
                    status=DownloadStatus.COMPLETED,
                    total_symbols=len(task.symbols),
                    completed_symbols=len(task.symbols),
                    downloaded_symbols=list(task.symbols),
                )

            # 更新任务状态
            task.status = DownloadStatus.RUNNING

            # 获取数据处理器
            handler = self.data_type_registry.get_handler(task.data_type)

            # 分析数据缺口（如果是恢复模式）
            symbols_to_download = task.symbols

            if resume and task.checkpoints:
                completed_symbols = task.checkpoints.get("completed_symbols", [])
                symbols_to_download = [s for s in task.symbols if s not in completed_symbols]
                self.logger.info(f"断点续传: 剩余 {len(symbols_to_download)} 个股票需要下载")

            # 开始下载（监控功能已集成）
            self.logger.info(f"开始下载{len(symbols_to_download)} 个标的数")

            # 执行下载
            start_time = datetime.now()
            completed_symbols = []
            failed_symbols = []

            for i, symbol in enumerate(symbols_to_download):
                try:
                    # 下载单个股票数据
                    # 防止 internal_call 在调用点被传递两次（显式参数 + metadata），导致 TypeError。
                    meta = dict(task.metadata or {})
                    meta.pop("internal_call", None)

                    await handler.download_data(
                        [symbol],
                        task.start_date,
                        task.end_date,
                        internal_call=True,  # 防止 handler 再次委托回统一下载服务导致递归
                        **meta,
                    )

                    completed_symbols.append(symbol)

                    # 更新进度
                    progress = (i + 1) / len(symbols_to_download) * 100
                    task.progress = progress

                    # 记录进度
                    self.logger.info(f"股票 {symbol} 下载完成, 进度: {progress:.1f}%")

                    # 保存检查点（每10个股票保存一次）
                    if (i + 1) % 10 == 0:
                        await self.breakpoint_manager.save_checkpoint(
                            task_id,
                            "completed_symbols",
                            task.checkpoints.get("completed_symbols", []) + completed_symbols,
                        )
                        completed_symbols = []  # 重置已完成列表
                        # 更新任务状态
                        await self.breakpoint_manager.save_task(task)

                except Exception as e:
                    self.logger.error(f"下载股票 {symbol} 失败: {e}")
                    failed_symbols.append(symbol)
                    # 记录失败
                    self.logger.error(f"股票 {symbol} 下载失败")

            # 保存最终检查点
            if completed_symbols:
                await self.breakpoint_manager.save_checkpoint(
                    task_id,
                    "completed_symbols",
                    task.checkpoints.get("completed_symbols", []) + completed_symbols,
                )

            # 完成下载
            duration = (datetime.now() - start_time).total_seconds()
            _ = "completed" if not failed_symbols else "failed"
            self.logger.info(
                f"下载完成, 耗时: {duration:.2f}秒 "
                f"成功: {len(symbols_to_download) - len(failed_symbols)}, "
                f"失败: {len(failed_symbols)}"
            )

            # 更新任务状态
            if not failed_symbols:
                task.status = DownloadStatus.COMPLETED
                task.progress = 100.0
            else:
                task.status = DownloadStatus.FAILED
                task.error_message = f"部分股票下载失败: {len(failed_symbols)} 个"

            await self.breakpoint_manager.save_task(task)

            # 数据验证
            validation_report = None
            if task.status == DownloadStatus.COMPLETED:
                try:
                    validation_report = handler.validate_data("")
                    self.logger.info("数据验证完成")
                except Exception as e:
                    self.logger.error(f"数据验证失败: {e}")

            # 清理运行任务
            if task_id in self._running_tasks:
                del self._running_tasks[task_id]

            return DownloadResult(
                task_id=task_id,
                status=task.status,
                total_symbols=len(task.symbols),
                completed_symbols=len(task.symbols) - len(failed_symbols),
                downloaded_symbols=[s for s in task.symbols if s not in failed_symbols],
                failed_symbols=failed_symbols,
                validation_report=validation_report,
                duration=duration,
            )

        except Exception as e:
            self.logger.error(f"下载任务执行失败: {e}")

            # 更新任务状态为失败（fail-fast，不静默吞错）
            total_symbols = 0
            if task is not None:
                task.status = DownloadStatus.FAILED
                task.error_message = str(e)
                await self.breakpoint_manager.save_task(task)
                total_symbols = len(task.symbols)

            # 清理运行任务
            if task_id in self._running_tasks:
                del self._running_tasks[task_id]

            return DownloadResult(
                task_id=task_id,
                status=DownloadStatus.FAILED,
                total_symbols=total_symbols,
                completed_symbols=0,
                downloaded_symbols=[],
                error_message=str(e),
            )

    async def pause_download(self, task_id: str) -> bool:
        """暂停下载任务"""
        if task_id not in self._running_tasks:
            return False

        task = self._running_tasks[task_id]
        task.status = DownloadStatus.PAUSED
        await self.breakpoint_manager.save_task(task)

        self.logger.info(f"暂停下载任务: {task_id}")
        return True

    async def cancel_download(self, task_id: str) -> bool:
        """取消下载任务"""
        task = await self.breakpoint_manager.load_task(task_id)
        if not task:
            return False

        task.status = DownloadStatus.CANCELLED
        await self.breakpoint_manager.save_task(task)

        # 清理运行任务
        if task_id in self._running_tasks:
            del self._running_tasks[task_id]

        self.logger.info(f"取消下载任务: {task_id}")
        return True

    async def get_task_status(self, task_id: str) -> DownloadTask | None:
        """获取任务状态"""
        return await self.breakpoint_manager.load_task(task_id)

    async def list_resumable_tasks(self) -> list[DownloadTask]:
        """列出可恢复的任务"""
        return await self.breakpoint_manager.get_resumable_tasks()

    async def analyze_data_gaps(
        self, data_type: DataType, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """分析数据缺口

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, List[tuple]]: 每个股票的缺口列表
        """
        handler = self.data_type_registry.get_handler(data_type)
        return handler.get_data_gaps(symbols, start_date, end_date)

    def get_service_status(self) -> dict[str, Any]:
        """获取服务状态

        Returns:
            Dict[str, Any]: 服务状态信息
        """
        # 获取当前运行的任务数量
        running_tasks = len(

            [
                task
                for task in self._running_tasks.values()
                if task.status == DownloadStatus.RUNNING
            ]
        )

        # 获取待处理任务数量
        pending_tasks = len(

            [
                task
                for task in self._running_tasks.values()
                if task.status == DownloadStatus.PENDING
            ]
        )

        # 获取已完成任务数量
        completed_tasks = len(

            [
                task
                for task in self._running_tasks.values()
                if task.status == DownloadStatus.COMPLETED
            ]
        )

        # 获取失败任务数量
        failed_tasks = len(

            [
                task
                for task in self._running_tasks.values()
                if task.status == DownloadStatus.FAILED
            ]
        )

        # 按状态统计任务
        by_status = {
            "running": running_tasks,
            "pending": pending_tasks,
            "completed": completed_tasks,
            "failed": failed_tasks,
        }

        return {
            "status": "running",
            "service_info": {
                "service_name": "UnifiedDataDownloadService",
                "registered_data_types": [dt.value for dt in self.get_supported_data_types()],
            },
            "task_info": {
                "active_tasks": running_tasks + pending_tasks,
                "total_tasks": len(self._running_tasks),
                "by_status": by_status,
            },
            "running_tasks": running_tasks,
            "pending_tasks": pending_tasks,
            "recent_completed": completed_tasks,
        }

    def get_service_status_with_error_handling(self) -> dict[str, Any]:
        """获取服务状态(带错误处理)"""
        try:
            return self.get_service_status()
        except Exception as e:
            self.logger.error(f"获取服务状态失败: {e}")
            return {
                "status": "error",
            "service_info": {
                "service_name": "UnifiedDataDownloadService",
                "registered_data_types": [],
            },
            "task_info": {
                "active_tasks": 0,
                "total_tasks": 0,
                "by_status": {"running": 0, "pending": 0, "completed": 0, "failed": 0},
            },
            "error": str(e),
            "running_tasks": 0,
            "pending_tasks": 0,
        }

    async def cleanup_completed_tasks(self, days: int = 30) -> int:
        """清理已完成的任务

        Args:
            days: 保留天数

        Returns:
            int: 清理的任务数量
        """
        cutoff_date = datetime.now() - timedelta(days=days)

        try:
            result = self.breakpoint_manager.collection.delete_many(
                {"status": DownloadStatus.COMPLETED.value, "updated_at": {"$lt": cutoff_date}}
            )

            deleted_count = result.deleted_count
            self.logger.info(f"清理了{deleted_count} 个已完成的任务")
            return deleted_count

        except Exception as e:
            self.logger.error(f"清理任务失败: {e}")
            return 0

    def get_supported_data_types(self) -> list[DataType]:
        """获取支持的数据类型"""
        return self.data_type_registry.get_supported_types()

    async def get_resumable_tasks(self) -> list[DownloadTask]:
        """获取可恢复的任务列表"""
        return await self.breakpoint_manager.get_resumable_tasks()

    async def get_task_history(self, limit: int = 100) -> list[DownloadTask]:
        """获取任务历史"""
        try:
            task_dicts = list(
                self.breakpoint_manager.collection.find({}).sort("created_at", -1).limit(limit)
            )

            tasks = []
            for task_dict in task_dicts:
                task = DownloadTask(
                    task_id=task_dict["task_id"],
                    data_type=DataType(task_dict["data_type"]),
                    symbols=task_dict["symbols"],
                    start_date=task_dict["start_date"],
                    end_date=task_dict["end_date"],
                    status=DownloadStatus(task_dict["status"]),
                    progress=task_dict["progress"],
                    created_at=task_dict["created_at"],
                    updated_at=task_dict["updated_at"],
                    error_message=task_dict.get("error_message"),
                    checkpoints=task_dict.get("checkpoints", {}),
                    metadata=task_dict.get("metadata", {}),
                )
                tasks.append(task)

            return tasks

        except Exception as e:
            self.logger.error(f"获取任务历史失败: {e}")
            return []

    def close(self):
        """关闭服务"""
        try:
            # 关闭MongoDB连接
            if hasattr(self.mongo_client, "close"):
                self.mongo_client.close()

            self.logger.info("统一数据下载服务已关闭")

        except Exception as e:
            self.logger.error(f"关闭服务失败: {e}")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        env_mongo_uri = mongo_uri_from_env()
        env_db_name = mongo_db_name_from_env()
        return {
            "mongodb": {
                "uri": env_mongo_uri or DEFAULT_MONGO_URI,
                # 保持向后兼容：沿用历史默认值
                "database": env_db_name or "trad_data",
                "collection": "download_tasks"
            },
            "download": {
                "max_concurrent_tasks": 5,
                "retry_attempts": 3,
                "timeout_seconds": 300,
                "batch_size": 100
            },
            "validation": {
                "level": "normal",
                "enable_data_quality_check": True,
                "enable_schema_validation": True
            },
            "breakpoint": {
                "enable_resume": True,
                "checkpoint_interval_seconds": 60,
                "max_checkpoint_age_hours": 24
            }
        }


def get_unified_download_service(config: dict[str, Any] | None = None) -> UnifiedDataDownloadService:
    """获取统一数据下载服务实例"""
    _ = config  # 预留兼容位，当前实现忽略传入配置
    return UnifiedDataDownloadService()
