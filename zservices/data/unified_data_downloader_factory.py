"""统一数据下载器工厂（兼容入口）。

注意：legacy 实现 `zservices.data.unified_data_downloader` 处于废弃期，工厂返回的是
`zservices.service_interfaces.unified_data_downloader.UnifiedDataDownloader` shim。
"""

from zservices.service_interfaces.unified_data_downloader import UnifiedDataDownloader


def get_unified_downloader(**kwargs) -> UnifiedDataDownloader:
    """获取统一数据下载器实例
    Args:
        **kwargs: 传递给UnifiedDataDownloader的参数
    Returns:
        UnifiedDataDownloader: 统一数据下载器实例
    """
    return UnifiedDataDownloader(**kwargs)
