#!/usr/bin/env python3
"""数据下载服务模块。

当前只保留统一数据下载服务定位入口；旧 BaseDataDownloadService 已退役。
"""


# 使用延迟导入避免对zservices的直接依赖
def get_unified_data_download_service():
    """获取统一数据下载服务实例"""
    try:
        from zinfra.di import get_container
        from zinfra.di.container import DependencyResolutionError

        container = get_container()
        return container.resolve("IUnifiedDataDownloadService")
    except (
        ImportError,
        DependencyResolutionError,
        RuntimeError,
        LookupError,
        TypeError,
        AttributeError,
    ):
        return None


__all__ = ["get_unified_data_download_service"]
