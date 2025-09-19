#!/usr/bin/env python3
"""
UnifiedDataDownloader 具体实现适配器

提供UnifiedDataDownloaderAdapter的具体实现，解决抽象类实例化问题。
"""

from datetime import datetime
from typing import Any

from core.governance.adapters.unified_data_downloader_adapter import UnifiedDataDownloaderAdapter
from services.unified_data_downloader import UnifiedDataDownloader


class ConcreteUnifiedDataDownloaderAdapter(UnifiedDataDownloaderAdapter):
    """
    UnifiedDataDownloader 具体实现适配器

    实现所有抽象方法，提供完整的治理功能。
    """

    def _perform_health_check(self) -> dict[str, Any]:
        """执行健康检查"""
        try:
            # 检查下载器是否可用
            if self._downloader is None:
                self._ensure_downloader_initialized()

            # 基本健康检查
            health_info = {
                "status": "healthy",
                "downloader_initialized": self._downloader is not None,
                "last_check": datetime.now().isoformat(),
                "metrics": self._metrics.copy(),
            }

            # 如果有初始化错误，标记为不健康
            if self._initialization_error:
                health_info.update(
                    {"status": "unhealthy", "error": str(self._initialization_error)}
                )

            return health_info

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
                self.logger.info("UnifiedDataDownloader初始化成功")
            except Exception as e:
                self._initialization_error = e
                self.logger.error(f"UnifiedDataDownloader初始化失败: {e}")
                raise

    def get_downloader(self) -> UnifiedDataDownloader:
        """获取下载器实例"""
        self._ensure_downloader_initialized()
        return self._downloader
