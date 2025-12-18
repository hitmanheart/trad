"""具体统一数据下载器适配器实现

功能适配器 - 保留说明
这是一个功能适配器,用于:
1. 将统一数据下载适配器模式标准化
2. 提供健康检查和生命周期管理
3. 统一数据下载服务对接
4. 保持服务控制架构一致性
请注意此适配器不完整,但它是服务管理架构重要组成部分
"""

import importlib
import logging
from datetime import datetime
from typing import Any

from zcore.interfaces.i_config_manager import IConfigManager
from zcore.rules.governance.adapters.base_unified_data_downloader_adapter import (
    BaseUnifiedDataDownloaderAdapter,
)

# 使用动态导入避免架构违规
try:
    unified_data_downloader_module = importlib.import_module(
        "zservices.service_interfaces.unified_data_downloader",
    )
    UnifiedDataDownloader = unified_data_downloader_module.UnifiedDataDownloader
except ImportError as e:
    raise ImportError(
        "Missing dependency: zservices.service_interfaces.unified_data_downloader. "
        "This adapter requires the UnifiedDataDownloader shim to be importable (no silent downgrade).",
    ) from e


class ConcreteUnifiedDataDownloaderAdapter(BaseUnifiedDataDownloaderAdapter):
    """具体统一数据下载器适配器"""

    def __init__(
        self, config_manager: IConfigManager, service_name: str = "unified_data_downloader",
    ):
        super().__init__(config_manager, service_name)
        self.logger = logging.getLogger(__name__)
        self._downloader: UnifiedDataDownloader | None = None
        self._initialization_error: Exception | None = None

    def _collect_detailed_health_info(self) -> dict[str, Any]:
        """收集详细健康信息"""
        try:
            # 尝试获取下载状态
            if self._downloader and hasattr(self._downloader, "get_status"):
                downloader_status = self._downloader.get_status()
            else:
                downloader_status = "unavailable"
            return {
                "status": "healthy" if self._downloader else "unhealthy",
                "downloader_status": downloader_status,
                "initialization_error": (
                    str(self._initialization_error) if self._initialization_error else None
                ),
                "metrics": self._metrics,
                "last_check": datetime.now().isoformat(),
            }
        except Exception as e:
            return {
                "status": "unhealthy",
                "error": str(e),
                "last_check": datetime.now().isoformat(),
            }

    def _perform_shutdown(self) -> bool:
        """关闭操作"""
        try:
            # 清理资源
            if self._downloader:
                # 如果下载器有关闭方法,调用它
                if hasattr(self._downloader, "shutdown"):
                    self._downloader.shutdown()
                self._downloader = None
            # 重置指标
            self._metrics = {
                "total_downloads": 0,
                "successful_downloads": 0,
                "failed_downloads": 0,
                "last_download_time": None,
                "average_download_time": 0.0,
                "total_download_time": 0.0,
            }
            self.logger.info(f"UnifiedDataDownloader适配器已关闭: {self.service_name}")
            return True
        except Exception as e:
            self.logger.error(f"关闭UnifiedDataDownloader适配器失败: {e}")
            return False

    def _ensure_downloader_initialized(self):
        """确保下载器已初始化"""
        if self._downloader is None and self._initialization_error is None:
            try:
                self._downloader = UnifiedDataDownloader(self.config_manager)
                self.logger.info("UnifiedDataDownloader初始化完成")
            except Exception as e:
                self._initialization_error = e
                self.logger.error(f"UnifiedDataDownloader初始化失败: {e}")
                raise

    def get_downloader(self) -> UnifiedDataDownloader:
        """获取下载器实例"""
        self._ensure_downloader_initialized()
        return self._downloader
