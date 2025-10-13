"""具体统一数据下载器适配器实现"""

import logging
from datetime import datetime
from typing import Any

from zservices.governance.adapters.base_unified_data_downloader_adapter import (
    BaseUnifiedDataDownloaderAdapter,
)
from zservices.service_interfaces.unified_data_downloader import UnifiedDataDownloader

from zinfra.interfaces.i_config_manager import IConfigManager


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
        """收集详细的健康信息"""
        try:
            # 尝试获取下载器状态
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
        """执行关闭操作"""
        try:
            # 清理资源
            if self._downloader:
                # 如果下载器有关闭方法，调用它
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
