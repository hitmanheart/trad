#!/usr/bin/env python3
"""数据下载服务模块

提供统一数据下载和数据服务接口。"""

from zinfra.persistence.services.base_data_download_service import BaseDataDownloadService


# 使用延迟导入避免对zservices的直接依赖
def get_unified_data_download_service():
    """获取统一数据下载服务实例"""
    try:
        from zinfra.di import get_container

        container = get_container()
        return container.resolve("IUnifiedDataDownloadService")
    except Exception:
        return None


__all__ = ["BaseDataDownloadService", "get_unified_data_download_service"]
