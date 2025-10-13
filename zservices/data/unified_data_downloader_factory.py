"""统一数据下载器工厂函�?
提供get_unified_downloader函数，用于创建UnifiedDataDownloader实例
"""

from .unified_data_downloader import UnifiedDataDownloader


def get_unified_downloader(**kwargs) -> UnifiedDataDownloader:
    """获取统一数据下载器实�?    
    Args:
        **kwargs: 传递给UnifiedDataDownloader的参�?        
    Returns:
        UnifiedDataDownloader: 统一数据下载器实�?    """
    return UnifiedDataDownloader(**kwargs)
