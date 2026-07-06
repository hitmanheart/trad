"""
文件路径：zui/services/data_download_operations.py
文件名：data_download_operations.py
文件职责：为 Web UI 页面提供数据下载 Web 服务 facade，避免页面直接依赖 zservices.data 下载实现。
"""

from __future__ import annotations

from zservices.data.data_download_web_service import DataDownloadWebService, get_web_service

__all__ = ["DataDownloadWebService", "get_web_service"]
