"""统一数据下载器工厂
负责创建和管理各种数据下载器实例，支持股票、基金、指数等多种数据类型。
核心功能：1. 数据下载器实例管理 - 统一创建和缓存下载器实例 2. 多数据源支持 - 支持多种数据源和格式
3. 下载策略配置 - 支持不同的下载策略和参数配置 4. 错误处理和重试机制 - 提供完善的错误处理机制
设计原则：- 工厂模式，统一管理数据下载器 - 支持插件化扩展新的数据源 - 提供配置化的下载策略
- 集成到现有的数据管道和监控系统"""

from .unified_data_downloader import UnifiedDataDownloader


def get_unified_downloader(**kwargs) -> UnifiedDataDownloader:
    """获取统一数据下载器实例
    Args:
        **kwargs: 传递给UnifiedDataDownloader的参数
    Returns:
        UnifiedDataDownloader: 统一数据下载器实例
    """
    return UnifiedDataDownloader(**kwargs)
