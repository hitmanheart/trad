"""具体统一数据下载器适配器实现"""

import logging
from datetime import datetime
from typing import Any

from zservices.governance.adapters.base_unified_data_downloader_adapter import (
    BaseUnifiedDataDownloaderAdapter,
)
from zservices.data.download_facade import DataDownloadFacade

from zinfra.interfaces.i_config_manager import IConfigManager


class ConcreteUnifiedDataDownloaderAdapter(BaseUnifiedDataDownloaderAdapter):
    """具体统一数据下载器适配器"""

    def __init__(
        self, config_manager: IConfigManager, service_name: str = "unified_data_downloader",
    ):
        super().__init__(config_manager, service_name)
        self.logger = logging.getLogger(__name__)
        self._downloader: DataDownloadFacade | None = None
        self._initialization_error: Exception | None = None

    def _collect_detailed_health_info(self) -> dict[str, Any]:
        """收集详细的健康信息"""
        try:
            downloader_status = (
                {"type": type(self._downloader).__name__} if self._downloader is not None else "unavailable"
            )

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
                self._downloader = DataDownloadFacade()
                self.logger.info("DataDownloadFacade 初始化完成")
            except Exception as e:
                self._initialization_error = e
                self.logger.error(f"DataDownloadFacade 初始化失败: {e}")
                raise

    def get_downloader(self) -> DataDownloadFacade:
        """获取下载器实例"""
        self._ensure_downloader_initialized()
        return self._downloader
