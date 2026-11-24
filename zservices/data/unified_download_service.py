"""统一数据下载服务 (组合层)

组合 Core + Extensions,提供灵活的功能组合.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, TypeAlias, cast

from share.types import DataType
from zinfra.logging import get_logger
from zinfra.persistence.data_validation_framework import ValidationLevel
from zservices.data.core import (
    DownloadResult,
    DownloadStatus,
    GapAnalysisResult,
    ValidationReport,
)

if TYPE_CHECKING:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.data.gap_analysis_service import GapAnalysisService
    from zservices.data.extensions import (
        AsyncDownloadExtension,
        AsyncDownloadResult,
        BreakpointResumeExtension,
        Checkpoint,
        DownloadRequest,
        DownloadStatistics,
        ProgressInfo,
        ProgressTracker,
        ProgressTrackingExtension,
        TaskInfo,
        TaskManagementExtension,
    )

    _DataDownloadExtension: TypeAlias = (
        TaskManagementExtension
        | BreakpointResumeExtension
        | AsyncDownloadExtension
        | ProgressTrackingExtension
    )
else:
    from zservices.data.core import UnifiedDataDownloadCore

    _DataDownloadExtension: TypeAlias = object

JsonDict = dict[str, object]


class UnifiedDataDownloadService:
    """统一数据下载服务

    = Core + 可选 Extensions

    使用示例:
        # 最小配置 (仅Core)
        service = UnifiedDataDownloadService()

        # 启用任务管理
        service = UnifiedDataDownloadService(
            enable_task_management=True
        )

        # 启用全部功能
        service = UnifiedDataDownloadService(
            enable_task_management=True,
            enable_breakpoint_resume=True,
            enable_async=True,
            enable_progress_tracking=True
        )

    设计原则:
    - 核心功能始终可用
    - 扩展功能按需启用
    - 扩展之间松耦合
    - 向后兼容
    """

    def __init__(
        self,
        config_manager: str | None = None,
        enable_task_management: bool = False,
        enable_breakpoint_resume: bool = False,
        enable_async: bool = False,
        enable_progress_tracking: bool = False,
        breakpoint_backend: str = "file",  # "file" | "mongodb"
        gap_analysis_service: "GapAnalysisService | None" = None,
    ) -> None:
        """初始化服务

        Args:
            config_manager: 兼容旧参数名；作为 UnifiedDataDownloadCore 的 name 透传。
            enable_task_management: 启用任务管理扩展
            enable_breakpoint_resume: 启用断点续传扩展
            enable_async: 启用异步下载扩展
            enable_progress_tracking: 启用进度跟踪扩展
            breakpoint_backend: 断点续传后端 ("file" | "mongodb")
        """
        self.logger = get_logger(__name__)

        # 1. 初始化核心 (始终启用)
        if gap_analysis_service is None:
            from zservices.data.gap_analysis_service import get_gap_analysis_service

            gap_analysis_service = get_gap_analysis_service()
        self.core = UnifiedDataDownloadCore(
            name=config_manager,
            gap_analysis_service=gap_analysis_service,
        )
        self.core.initialize()  # ⚠️ 关键修复：必须显式调用initialize()才能初始化核心组件

        # 2. 初始化扩展 (可选)
        self.extensions: dict[str, _DataDownloadExtension] = {}

        if enable_task_management:
            self._enable_task_management()

        if enable_breakpoint_resume:
            self._enable_breakpoint_resume(breakpoint_backend)

        if enable_async:
            self._enable_async()

        if enable_progress_tracking:
            self._enable_progress_tracking()

        self.logger.info(
            "UnifiedDataDownloadService initialized with extensions: %s",
            list(self.extensions.keys()),
        )

    # ==================== Extension Initialization ====================

    def _enable_task_management(self) -> None:
        """启用任务管理扩展"""
        try:
            from zservices.data.extensions import TaskManagementExtension

            self.extensions["task_management"] = TaskManagementExtension()
            self.logger.info("TaskManagementExtension enabled")
        except ImportError as e:
            self.logger.error(f"Failed to enable TaskManagementExtension: {e}")

    def _enable_breakpoint_resume(self, backend: str) -> None:
        """启用断点续传扩展"""
        try:
            from zservices.data.extensions import BreakpointResumeExtension

            self.extensions["breakpoint_resume"] = BreakpointResumeExtension(
                backend=backend
            )
            self.logger.info(f"BreakpointResumeExtension enabled (backend={backend})")
        except ImportError as e:
            self.logger.error(f"Failed to enable BreakpointResumeExtension: {e}")

    def _enable_async(self) -> None:
        """启用异步下载扩展"""
        try:
            from zservices.data.extensions import AsyncDownloadExtension

            extension = AsyncDownloadExtension()
            extension.set_core_downloader(self.core)

            self.extensions["async_download"] = extension
            self.logger.info("AsyncDownloadExtension enabled")
        except ImportError as e:
            self.logger.error(f"Failed to enable AsyncDownloadExtension: {e}")

    def _enable_progress_tracking(self) -> None:
        """启用进度跟踪扩展"""
        try:
            from zservices.data.extensions import ProgressTrackingExtension

            self.extensions["progress_tracking"] = ProgressTrackingExtension()
            self.logger.info("ProgressTrackingExtension enabled")
        except ImportError as e:
            self.logger.error(f"Failed to enable ProgressTrackingExtension: {e}")

    # ==================== Core 接口 (始终可用) ====================

    def analyze_gaps(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        trace_id: str | None = None,
    ) -> GapAnalysisResult:
        """分析数据缺口 (Core功能)

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            use_full_market: 是否使用全量市场数据
            trace_id: 追踪ID

        Returns:
            GapAnalysisResult: 缺口分析结果
        """
        return self.core.analyze_gaps(
            data_type=data_type,
            symbols=symbols,
            use_full_market=use_full_market,
            trace_id=trace_id
        )

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None = None,
        *,
        check_cancelled: Callable[[], None] | None = None,
        **kwargs: object,
    ) -> DownloadResult:
        """下载数据 (Core功能)

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            date_range: 日期范围
            check_cancelled: 当前下载任务的取消检查
            **kwargs: 其他参数

        Returns:
            DownloadResult: 下载结果
        """
        return self.core.download_data(
            data_type=data_type,
            symbols=symbols,
            date_range=date_range,
            check_cancelled=check_cancelled,
            **kwargs
        )

    def validate_data(
        self,
        data_type: DataType,
        validation_level: ValidationLevel = ValidationLevel.NORMAL
    ) -> ValidationReport:
        """验证数据 (Core功能)

        Args:
            data_type: 数据类型
            validation_level: 验证级别

        Returns:
            ValidationReport: 验证报告
        """
        return self.core.validate_data(
            data_type=data_type,
            validation_level=validation_level
        )

    def set_error_handling_mode(self, fail_fast: bool = True) -> None:
        """设置错误处理模式 (Core功能)

        Args:
            fail_fast: True=快速失败, False=容错继续
        """
        self.core.set_error_handling_mode(fail_fast)

    # ==================== Extension 接口 (条件可用) ====================

    # --- Task Management ---

    def create_task(self, task_type: str, data_type: str, symbols: list[str], **params: object) -> str:
        """创建任务 (需要 TaskManagementExtension)

        Args:
            task_type: 任务类型
            data_type: 数据类型
            symbols: 股票代码列表
            **params: 其他参数

        Returns:
            str: 任务ID

        Raises:
            RuntimeError: 如果扩展未启用
        """
        return self._task_management_extension().create_task(
            task_type=task_type,
            data_type=data_type,
            symbols=symbols,
            **params
        )

    def start_task(self, task_id: str) -> DownloadStatus:
        """启动任务 (需要 TaskManagementExtension)"""
        return self._task_management_extension().start_task(task_id)

    def pause_task(self, task_id: str) -> bool:
        """暂停任务 (需要 TaskManagementExtension)"""
        return self._task_management_extension().pause_task(task_id)

    def cancel_task(self, task_id: str) -> bool:
        """取消任务 (需要 TaskManagementExtension)"""
        return self._task_management_extension().cancel_task(task_id)

    def get_task_status(self, task_id: str) -> TaskInfo | None:
        """获取任务状态 (需要 TaskManagementExtension)"""
        return self._task_management_extension().get_task_status(task_id)

    def list_tasks(self) -> list[TaskInfo]:
        """列出所有任务 (需要 TaskManagementExtension)"""
        return self._task_management_extension().list_tasks()

    # --- Breakpoint Resume ---

    def save_checkpoint(
        self,
        task_id: str,
        *,
        data_type: str,
        symbols: list[str],
        completed_symbols: list[str],
        failed_symbols: list[str],
        current_index: int,
        status: DownloadStatus,
        metadata: JsonDict | None = None,
    ) -> bool:
        """保存检查点 (需要 BreakpointResumeExtension)"""
        return self._breakpoint_resume_extension().save_checkpoint(
            task_id=task_id,
            data_type=data_type,
            symbols=symbols,
            completed_symbols=completed_symbols,
            failed_symbols=failed_symbols,
            current_index=current_index,
            status=status,
            metadata=metadata,
        )

    def load_checkpoint(self, task_id: str) -> Checkpoint | None:
        """加载检查点 (需要 BreakpointResumeExtension)"""
        return self._breakpoint_resume_extension().load_checkpoint(task_id)

    def can_resume(self, task_id: str) -> bool:
        """检查是否可以恢复 (需要 BreakpointResumeExtension)"""
        return self._breakpoint_resume_extension().can_resume(task_id)

    def get_resume_info(self, task_id: str) -> JsonDict | None:
        """获取恢复信息 (需要 BreakpointResumeExtension)"""
        return self._breakpoint_resume_extension().get_resume_info(task_id)

    # --- Async Download ---

    async def async_download(
        self,
        data_type: DataType,
        symbols: list[str],
        max_concurrent: int = 10,
        batch_size: int = 100,
        **kwargs: object,
    ) -> AsyncDownloadResult:
        """异步下载 (需要 AsyncDownloadExtension)"""
        return await self._async_download_extension().async_download(
            data_type=data_type,
            symbols=symbols,
            max_concurrent=max_concurrent,
            batch_size=batch_size,
            **kwargs
        )

    async def batch_download(self, download_requests: list[DownloadRequest]) -> list[DownloadResult]:
        """批量下载 (需要 AsyncDownloadExtension)"""
        return await self._async_download_extension().batch_download(
            download_requests
        )

    # --- Progress Tracking ---

    def track_progress(
        self,
        task_id: str,
        total_items: int,
        progress_callback: Callable[[ProgressInfo], None] | None = None,
    ) -> ProgressTracker:
        """跟踪进度 (需要 ProgressTrackingExtension)"""
        return self._progress_tracking_extension().track_progress(
            task_id=task_id,
            total_items=total_items,
            progress_callback=progress_callback
        )

    def get_progress(self, task_id: str) -> ProgressInfo | None:
        """获取进度 (需要 ProgressTrackingExtension)"""
        return self._progress_tracking_extension().get_progress(task_id)

    def get_statistics(self, task_id: str) -> DownloadStatistics | None:
        """获取统计 (需要 ProgressTrackingExtension)"""
        return self._progress_tracking_extension().get_statistics(task_id)

    # ==================== Helper Methods ====================

    def _require_extension(self, extension_name: str) -> None:
        """检查扩展是否已启用

        Args:
            extension_name: 扩展名称

        Raises:
            RuntimeError: 如果扩展未启用
        """
        if extension_name not in self.extensions:
            raise RuntimeError(
                f"Extension '{extension_name}' not enabled. "
                f"Initialize with enable_{extension_name}=True"
            )

    def _task_management_extension(self) -> TaskManagementExtension:
        self._require_extension("task_management")
        return cast("TaskManagementExtension", self.extensions["task_management"])

    def _breakpoint_resume_extension(self) -> BreakpointResumeExtension:
        self._require_extension("breakpoint_resume")
        return cast("BreakpointResumeExtension", self.extensions["breakpoint_resume"])

    def _async_download_extension(self) -> AsyncDownloadExtension:
        self._require_extension("async_download")
        return cast("AsyncDownloadExtension", self.extensions["async_download"])

    def _progress_tracking_extension(self) -> ProgressTrackingExtension:
        self._require_extension("progress_tracking")
        return cast("ProgressTrackingExtension", self.extensions["progress_tracking"])

    def has_extension(self, extension_name: str) -> bool:
        """检查是否有某扩展

        Args:
            extension_name: 扩展名称

        Returns:
            bool: 是否已启用
        """
        return extension_name in self.extensions

    def list_extensions(self) -> list[str]:
        """列出所有已启用的扩展

        Returns:
            list[str]: 扩展名称列表
        """
        return list(self.extensions.keys())
