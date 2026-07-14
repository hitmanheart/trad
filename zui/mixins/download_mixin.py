"""下载功能混入类
提供统一的相关下载校验、状态判断和刷新逻辑，供UI层各页面复用，避免重复代码，
符合fix-2.md第二阶段：逻辑统一 - 统一下载入口 逻辑需求
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from zinfra.logging import get_logger

# 导入服务模块
_imported_unified_status_query_service: "UnifiedStatusQueryService | None" = None
try:
    from zui.services.unified_status_query_service import (
        unified_status_query_service as _loaded_unified_status_query_service,
    )
except ImportError:
    pass
else:
    _imported_unified_status_query_service = _loaded_unified_status_query_service

_unified_status_query_service = _imported_unified_status_query_service

_imported_unified_data_status_service: "Callable[[], UnifiedDataStatusService] | None" = None
try:
    from zservices.data.unified_data_status_service import (
        get_unified_data_status_service as _loaded_unified_data_status_service,
    )
except ImportError:
    pass
else:
    _imported_unified_data_status_service = _loaded_unified_data_status_service

_get_unified_data_status_service = _imported_unified_data_status_service

if TYPE_CHECKING:
    from zservices.data.unified_data_status_service import UnifiedDataStatusService
    from zui.services.unified_status_query_service import UnifiedStatusQueryService

unified_status_query_service: "UnifiedStatusQueryService | None" = _unified_status_query_service
unified_data_status_service: "UnifiedDataStatusService | None" = None

DOWNLOAD_MIXIN_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _resolve_unified_data_status_service() -> "UnifiedDataStatusService | None":
    if unified_data_status_service is not None:
        return unified_data_status_service
    if _get_unified_data_status_service is None:
        return None
    try:
        return _get_unified_data_status_service()
    except DOWNLOAD_MIXIN_RECOVERABLE_EXCEPTIONS:
        return None


@dataclass
class DownloadValidationResult:
    """下载校验结果数据类"""

    success: bool
    message: str
    can_proceed: bool
    errors: list[str] | None = None

    def __post_init__(self) -> None:
        if self.errors is None:
            self.errors = []


class DownloadMixin:
    """下载功能混入类

    提供统一的下载相关校验、状态判断和缓存逻辑，供UI层各页面复用，避免重复代码。
    符合fix-2.md 要求二：逻辑统一 - 统一下载入口逻辑要求。

    设计原则：
    1. 统一下载前校验逻辑
    2. 统一任务状态检查
    3. 统一缓存刷新机制
    4. 提供可复用的下载状态管理

    使用方式：
        class MyPage(DownloadMixin):
            def __init__(self) -> None:
                super().__init__()
                # ... 其他初始化
    """

    def __init__(self) -> None:
        """初始化下载混入"""
        # BasePage defines a read-only `logger` property; avoid clobbering it.
        self._download_logger = get_logger(__name__)

    def _validate_download_adapter(self) -> DownloadValidationResult:
        """检查data_adapter是否已初始化且可用

        Returns:
            DownloadValidationResult: 校验结果，包含成功状态、消息和是否可继续

        """
        try:
            # 检查适配器是否存在
            if not hasattr(self, "data_adapter") or self.data_adapter is None:
                return DownloadValidationResult(
                    success=False,
                    message="Data download adapter not initialized",
                    can_proceed=False,
                )

            # 检查适配器是否可用（如果有is_ready方法）
            if hasattr(self.data_adapter, "is_ready"):
                if not self.data_adapter.is_ready():
                    return DownloadValidationResult(
                        success=False,
                        message="Data download adapter not ready",
                        can_proceed=False,
                    )

            return DownloadValidationResult(
                success=True,
                message="Adapter validation passed",
                can_proceed=True,
            )

        except DOWNLOAD_MIXIN_RECOVERABLE_EXCEPTIONS as e:
            self._download_logger.error("适配器校验异常: %s", e)
            return DownloadValidationResult(
                success=False,
                message=f"Adapter validation exception: {e!s}",
                can_proceed=False,
            )

    def _is_any_download_running(self) -> bool:
        """检查是否有任何下载任务正在运行

        Returns:
            bool: True表示有任务运行，False表示没有

        """
        try:
            if unified_status_query_service is None:
                self._download_logger.warning("统一状态查询服务不可用")
                return False

            # 查询系统状态
            result = unified_status_query_service.query_system_status()
            if result and hasattr(result, "success") and result.success:
                data = getattr(result, "data", {})
                return data.get("has_running_downloads", False)

            return False

        except DOWNLOAD_MIXIN_RECOVERABLE_EXCEPTIONS as e:
            self._download_logger.error("检查下载状态异常: %s", e)
            return False

    def _refresh_download_caches(self) -> list[bool]:
        """刷新下载相关的缓存

        Returns:
            list[bool]: 各个缓存刷新的结果列表

        """
        results = []

        # 刷新数据状态服务缓存
        try:
            status_service = _resolve_unified_data_status_service()
            if status_service is not None:
                results.append(bool(status_service.clear_cache()))
            else:
                self._download_logger.warning("统一数据状态服务不可用")
                results.append(False)
        except DOWNLOAD_MIXIN_RECOVERABLE_EXCEPTIONS as e:
            self._download_logger.error("刷新数据状态缓存失败: %s", e)
            results.append(False)

        # 刷新状态查询服务缓存
        try:
            if unified_status_query_service is not None:
                unified_status_query_service.invalidate_cache()
                results.append(True)
            else:
                self._download_logger.warning("统一状态查询服务不可用")
                results.append(False)
        except DOWNLOAD_MIXIN_RECOVERABLE_EXCEPTIONS as e:
            self._download_logger.error("刷新状态查询缓存失败: %s", e)
            results.append(False)

        return results

    def _pre_download_validation(self, download_type: str = "数据") -> DownloadValidationResult:
        """下载前的预校验

        Args:
            download_type: 下载类型描述，用于错误消息

        Returns:
            DownloadValidationResult: 校验结果

        """
        # 1. 校验适配器
        adapter_result = self._validate_download_adapter()
        if not adapter_result.success:
            return adapter_result

        # 2. 检查是否有任务运行
        if self._is_any_download_running():
            return DownloadValidationResult(
                success=False,
                message=f"{download_type} tasks are already running",
                can_proceed=False,
            )

        return DownloadValidationResult(
            success=True,
            message=f"{download_type} pre-validation passed",
            can_proceed=True,
        )

    def _prepare_download(self, download_type: str = "数据") -> DownloadValidationResult:
        """准备下载任务

        Args:
            download_type: 下载类型描述

        Returns:
            DownloadValidationResult: 准备结果

        """
        # 执行预校验
        validation_result = self._pre_download_validation(download_type)
        if not validation_result.success:
            return validation_result

        # 如果校验通过，返回准备就绪状态
        return DownloadValidationResult(
            success=True,
            message=f"{download_type} ready",
            can_proceed=True,
        )
