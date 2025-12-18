"""统一数据下载器工厂（新下载管道入口）。

注意：工厂返回的是 `zservices.data.download_facade.DataDownloadFacade`。
"""

from zservices.data.download_facade import DataDownloadFacade


def get_unified_downloader(**kwargs) -> DataDownloadFacade:
    """获取统一数据下载门面实例
    Args:
        **kwargs: 传递给 DataDownloadFacade 的参数（可选）
    Returns:
        DataDownloadFacade: 统一数据下载门面实例
    """
    return DataDownloadFacade(**kwargs)
