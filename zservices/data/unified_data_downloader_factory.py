"""统一数据下载器工厂（新下载管道入口）。

注意：工厂返回的是 `zservices.data.download_facade.DataDownloadFacade`。
"""

from zservices.data.download_facade import DataDownloadFacade
from zservices.data.unified_download_service import UnifiedDataDownloadService


def create_isolated_unified_data_download_service(
    *,
    enable_task_management: bool = True,
    enable_progress_tracking: bool = True,
    enable_breakpoint_resume: bool = False,
    enable_async: bool = False,
) -> UnifiedDataDownloadService:
    """为显式扩展配置创建单次调用专用的下载服务。"""
    return UnifiedDataDownloadService(
        enable_task_management=enable_task_management,
        enable_progress_tracking=enable_progress_tracking,
        enable_breakpoint_resume=enable_breakpoint_resume,
        enable_async=enable_async,
    )


def get_unified_downloader(**kwargs) -> DataDownloadFacade:
    """获取统一数据下载门面实例
    Args:
        **kwargs: 传递给 DataDownloadFacade 的参数（可选）
    Returns:
        DataDownloadFacade: 统一数据下载门面实例
    """
    if not kwargs:
        return DataDownloadFacade()
    return DataDownloadFacade(
        service=create_isolated_unified_data_download_service(**kwargs)
    )
